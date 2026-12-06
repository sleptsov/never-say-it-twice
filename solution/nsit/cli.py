"""nsit: the command Claude runs to record and list the project's rules."""
import hashlib
import io
import os
import re
import sys
import time

from . import checks, ledger, redact

FORMAT = """nsit add <<'EOF'
text: <the rule, one line, written as an instruction>
who: <the person who decided it ("Anna's call" means Anna); leave this line out if it was the person you are talking to>
why: <the reason they gave, or: not stated>
paths: <only if it is about part of the code: globs such as src/checkout/**; otherwise leave this line out>
commands: <only if it matters only when certain commands run, such as: git push (it is then shown just before them and nowhere else); otherwise leave this line out>
until: <only if it has an end: when it stops applying, in words (a branch merge or a YYYY-MM-DD date in them is checked by itself, and so are tag:<tag>, path-exists:<path>, path-missing:<path>); otherwise leave this line out>
replaces: <only if it updates an older rule or instruction line: its id (r2), or the ref nsit add lists for a line>
EOF"""

ENFORCE_FORMAT = """nsit enforce <<'EOF'
rule: <the rule that was broken: its id (r2), the ref nsit lists for an instruction line, or its text>
commands: <commands that break it, such as: npm test; from now on they are denied>
paths: <files it forbids changing, such as: src/generated/**; from now on edits there are denied>
who: <the person who objected; leave this line out if it was the person you are talking to>
why: <what they said about it, or: not stated>
EOF"""

EXPIRE_FORMAT = """nsit expire <<'EOF'
rule: <the rule that no longer applies: its id (r2), or the ref nsit lists for an instruction line>
because: <why it no longer applies, as the person said it>
who: <the person who said so; leave this line out if it was the person you are talking to>
EOF"""

HELP = """nsit keeps this project's rules between sessions (plugin: never-say-it-twice).

Record a rule:
%s

To change a rule, record the new version with replaces: <its id>.

When a command could not run and a different one does the job, record the lesson with one more line:
fails: <the command that could not run, such as: npm test; this rule is then shown once per session before it runs, and if the command still can't run after that, the plugin blocks it>

When the person says a rule was broken again, block what breaks it (commands, paths, or both):
%s

When the person says a rule no longer applies (its condition is met, or they drop it), end it; the ledger keeps it,
with why it ended. Never use it to make a one-time exception: a blocked call stays blocked.
%s

Other commands:
  nsit list    show the rules kept for this project, and what each one blocks
  nsit help    show this text

Rules are kept in .claude/nsit/ledger.json and written to .claude/rules/nsit*.md.
""" % (FORMAT, ENFORCE_FORMAT, EXPIRE_FORMAT)

ADD_KEYS = ("text", "who", "why", "paths", "commands", "until", "replaces", "new", "fails")
ENFORCE_KEYS = ("rule", "commands", "paths", "who", "why", "new")
EXPIRE_KEYS = ("rule", "because", "who")
REF = r"r\d+|[^\s:]+:\d+(?:#[0-9a-f]{6})?"  # no spaces: "Never deploy after 17:00" is text, not a ref
NOT_A_NAME = {"me", "i", "user", "the user", "you", "myself", "the person", "unknown"}
# What Claude writes when a field doesn't apply; stored as empty.
BLANK = {"", "not stated", "none", "n/a", "na", "-", "no", "nothing", "not given", "everywhere", "all", "global",
         "any", "whole project", "the whole project", "never", "no end", "permanent", "forever", "unknown"}
GLOBAL_CAP = 25


def blank(value):
    return value.strip().strip("()<>.").strip().lower() in BLANK


def parse_fields(raw, allowed):
    """'key: value' lines. A line without a key continues the previous value."""
    fields, errors, key = {}, [], None
    for line in raw.splitlines():
        m = re.match(r"^\s*([A-Za-z_]+)\s*:\s?(.*)$", line)
        if m and m.group(1).lower() in allowed:
            key = m.group(1).lower()
            fields[key] = m.group(2).strip()
        elif m:
            errors.append("unknown key %r (use: %s)" % (m.group(1), ", ".join(allowed)))
        elif line.strip() and key:
            fields[key] = (fields[key] + " " + line.strip()).strip()
        elif line.strip():
            errors.append("line without a key: %r" % line.strip())
    return fields, errors


def is_global(rule):
    """Rendered into the always-loaded file. A rule whose line is in CLAUDE.md is already there."""
    return not rule["paths"] and not rule["commands"] and not rule["file"]


def split_commands(value):
    return [c.strip().strip("`") for c in re.split(r"[,;]", value) if c.strip().strip("`")]


def split_paths(root, value):
    return [ledger.normalize_path(root, p) for p in re.split(r"[,\s]+", value) if p.strip()]


def person(root, who):
    """A name. Seen live: Claude gave the account's email address, which a committed ledger must not keep."""
    who = re.sub(r"(?:'s|\u2019s) (?:call|decision|idea|rule)$", "", (who or "").strip(), flags=re.I)  # "Lena's call"
    if not who or who.lower() in NOT_A_NAME or "@" in who:
        who = ledger.git_user(root)
    return who if who and "@" not in who else "unknown"


def blocked_this_turn(root, data, ids):
    """Ids among ids whose block denied a call since the person last wrote: such a rule can't change yet."""
    state = ledger.load_state(root)
    return [i for i in ids if state.get("blocked", {}).get(i, 0) > state.get("last_prompt", 0)]


def not_lifted(root, data, ids):
    """Ids among ids whose rule blocks calls, and whose end the person's latest message did not state. Only the
    person lifts a block, by saying the rule has ended; an exception for once is not that (no allow-once)."""
    lift = ledger.load_state(root).get("lift", [])
    return [r["id"] for r in data["rules"] if r["id"] in ids and ledger.blocked(r) and r["id"] not in lift]


def lift_refusal(ids):
    return ("%s blocks calls the person objected to; a one-time exception isn't possible. Tell the person what is "
            "blocked and why. If the rule itself should end or change, they need to say so." % ", ".join(ids))


def mirror_of(data, rel, text):
    for r in data["rules"]:
        if r["status"] == "active" and r["file"] == rel and ledger.same_text(r["text"], text):
            return r
    return None


def line_ref(rel, n, text):
    """CLAUDE.md:7#3fa2c1: the number is a hint, the hash of the text decides. Removing one line shifts the
    numbers of the lines below it, so a bare number could delete the wrong line."""
    return "%s:%d#%s" % (rel, n, hashlib.sha1(text.encode()).hexdigest()[:6])


def similar(root, data, text):
    """(ref, where, line) for every kept rule and instruction line that may say the same thing."""
    found = [(r["id"], ledger.file_for(data, r) or ledger.LEDGER, ledger.rule_line(r))
             for r in data["rules"] if r["status"] == "active" and not r["file"] and checks.overlaps(text, r["text"])]
    found += [(line_ref(rel, n, line), rel, line) for rel, n, line in checks.instruction_lines(root, ledger.MARKER)
              if checks.overlaps(text, line)]
    # Seen live: lines that share only "npm" with a pnpm rule crowded the list, and Claude chose new: yes over the
    # one line to replace. A tool name alone counts only when nothing shares a real word, and the new rule turns
    # from that tool: "use pnpm, not npm".
    shared = lambda f: checks.tokens(text) & checks.tokens(f[2])  # noqa: E731
    negated = checks.tokens(" ".join(re.findall(r"\b(?:not|instead of|no longer|rather than|never)\s+(\S+)", text, re.I)))
    return [f for f in found if shared(f) - checks.WEAK] or [f for f in found if shared(f) & negated]


def show(out, found):
    """The list similar() found, one ref per line."""
    width = max(len(ref) for ref, _, _ in found)
    for ref, where, line in found:
        out.write("  %s  %s: %s\n" % (ref.ljust(width), where, line))


def stale(root, data, facts=None):
    """(ref, where, line, problems) for instruction lines and kept rules that name a path, script or make target
    that is gone. A kept rule's scope counts as named. facts["timed_out"] says the answer is partial."""
    facts, found = facts if facts is not None else checks.project_facts(root), []
    for rel, n, line in checks.instruction_lines(root, ledger.MARKER):
        gone = checks.problems(root, os.path.dirname(rel), checks.anchors(line), facts)
        if gone:
            found.append((line_ref(rel, n, line), rel, line, gone))
    for r in data["rules"]:
        if r["status"] == "active" and not r["file"]:
            named = checks.anchors(r["text"]) + [("path", p) for p in map(checks.path_part, r["paths"]) if p]
            gone = checks.problems(root, "", named, facts)
            if gone:
                found.append((r["id"], ledger.file_for(data, r) or ledger.LEDGER, ledger.rule_line(r), gone))
    return found


def removed_lines(root, data, ids, remove):
    """The instruction lines resolve() picked, as (file, number, text). The ledger copy of each joins ids:
    a rule kept for a line goes with it."""
    lines = [(rel, n, t) for rel, n, t in checks.instruction_lines(root, ledger.MARKER) if n in remove.get(rel, [])]
    for rel, n, t in lines:
        mirror = mirror_of(data, rel, t)
        if mirror and mirror["id"] not in ids:
            ids.append(mirror["id"])
    return lines


def resolve(root, data, refs, key="replaces"):
    """Check each ref. Returns (rule ids, {file: [line numbers]}, errors)."""
    ids, lines, errors = [], {}, []
    content = checks.instruction_lines(root, ledger.MARKER)
    active = {r["id"] for r in data["rules"] if r["status"] == "active"}
    for ref in refs:
        ref = re.sub(r"^\./", "", ref)
        m = re.fullmatch(r"(.+):(\d+)(?:#([0-9a-f]{6}))?", ref)
        if ref in active:
            ids.append(ref)
        elif re.fullmatch(r"r\d+", ref):
            errors.append("%s: %s is not an active rule (see nsit list)" % (key, ref))
        elif not m or not any(rel == m.group(1) for rel, _, _ in content):
            errors.append("%s: %s is not a line of an instruction file (CLAUDE.md, .claude/rules/...)" % (key, ref))
        elif not m.group(3):
            hits = [line_ref(rel, n, t) for rel, n, t in content if rel == m.group(1) and n == int(m.group(2))]
            errors.append("%s: %s needs the line's hash, so the right line is used even after others moved: %s"
                          % (key, ref, "use %s: %s" % (key, hits[0]) if hits else "that line is not an instruction"))
        else:
            hits = sorted(((abs(n - int(m.group(2))), n) for rel, n, t in content
                           if rel == m.group(1) and line_ref(rel, n, t).endswith("#" + m.group(3))))
            if hits:
                lines.setdefault(m.group(1), []).append(hits[0][1])
            else:
                errors.append("%s: %s: that line is no longer in %s (already removed or changed)" % (key, ref, m.group(1)))
    return ids, lines, errors


def applies_everywhere(root, data, ids, lines):
    """True if any replaced target loads in every session: a global rule, or a line of a root instruction file."""
    if any(is_global(r) for r in data["rules"] if r["id"] in ids):
        return True
    for rel in lines:
        if rel in ("CLAUDE.md", "CLAUDE.local.md", os.path.join(".claude", "CLAUDE.md")):
            return True
        if rel.startswith(os.path.join(".claude", "rules")):
            with open(os.path.join(root, rel), encoding="utf-8", errors="replace") as f:
                if not re.match(r"---\n(?:.*\n)*?paths:", f.read()):
                    return True
    return False


def refuse(out, errors, fmt=FORMAT):
    out.write("Nothing recorded:\n  " + "\n  ".join(errors) + "\n\nFormat:\n" + fmt + "\n")
    return 1


def enforce_hint(ref):
    return ("If the person said this rule was broken again, block what breaks it instead: nsit enforce with "
            "rule: %s (nsit help shows the format)\n" % ref)


def cmd_add(root, raw, out):
    fields, errors = parse_fields(raw, ADD_KEYS)
    if not fields.get("text"):
        errors.append("text: is required")
    if not fields.get("why"):
        errors.append("why: is required (write `why: not stated` if no reason was given)")
    if errors:
        return refuse(out, errors)

    env = redact.env_values(root)
    secret = any(redact.redact(v, env) != v for v in fields.values())
    for key in ("who", "paths", "commands", "until", "replaces", "new", "fails"):
        fields[key] = "" if blank(fields.get(key, "")) else fields.get(key, "").strip()
    fails = split_commands(fields["fails"])
    broad = ["fails: %s would also match everyday commands such as ls or git status; name the command that could "
             "not run" % c for c in fails if checks.too_broad_command(c)]
    if broad:
        return refuse(out, broad)
    who = person(root, fields["who"])
    paths = split_paths(root, fields["paths"])
    commands = split_commands(fields["commands"])
    refs = [r for r in re.split(r"[,\s]+", fields["replaces"]) if r]
    text = fields["text"]

    data = ledger.load(root)
    for r in data["rules"]:
        if (r["status"] == "active" and ledger.same_text(r["text"], text)
                and sorted(r["paths"]) == sorted(paths) and sorted(r["commands"]) == sorted(commands)):
            out.write("Already recorded as %s, nothing added:\n%s\n" % (r["id"], ledger.rule_line(r)) + enforce_hint(r["id"]))
            return 0
    for rel, n, line in checks.instruction_lines(root, ledger.MARKER):
        if ledger.same_text(line, text):
            out.write("Already in %s:%d, nothing added: %s\n" % (rel, n, line) + enforce_hint(line_ref(rel, n, line)))
            return 0

    if not refs and fields["new"].lower() not in ("yes", "y", "true"):
        found = similar(root, data, text)
        if found:
            out.write("Not recorded yet. These may already say the same thing, or contradict it:\n")
            show(out, found)
            out.write("Run nsit add again with the same lines plus one of:\n"
                      "  replaces: <ref from the list>   for lines the new rule makes outdated or that already say the same"
                      " thing: they are removed, so one line remains, with who and why; several: a, b\n"
                      "  new: yes   only if it is a separate rule and those stay true as they are: then both are kept\n"
                      "A line the person's words make outdated is not yours to keep: by telling you, they already decided."
                      " Replace it; don't ask them first.\n"
                      "If the person said one of these was broken again, don't record it twice: nsit enforce with "
                      "rule: <ref from the list> (nsit help shows the format)\n")
            return 1

    ids, remove, errors = resolve(root, data, refs)
    if errors:
        return refuse(out, errors)
    removed_lines(root, data, ids, remove)
    held = blocked_this_turn(root, data, ids)
    if held:
        return refuse(out, ["%s denied a call in this turn, so it can't be replaced now. Tell the person what was "
                            "blocked and why; only they can change the rule." % ", ".join(held)])
    if not_lifted(root, data, ids):
        return refuse(out, [lift_refusal(not_lifted(root, data, ids))])
    notes = []
    if commands and not paths and applies_everywhere(root, data, ids, remove):
        notes.append("commands: left out: it replaces something that applies everywhere, so it loads in every session too.")
        commands = []
    check = checks.infer_check(root, fields["until"]) if fields["until"] else ""
    if check:
        met, why = checks.condition(root, check)
        if met is not False:  # can't be checked here, or already true: it would end at once
            notes.append("until: kept as words, not checked by itself: %s %s (%s). The person ends it, with nsit expire."
                         % (check, "can't be checked here" if met is None else "is already true" if met is True
                            else "may already be true", why))
            check = ""
    rule = ledger.new_rule(id=ledger.new_id(data), text=text, who=who, when=ledger.today(), why=fields["why"],
                           paths=paths, commands=commands, until=fields["until"], check=check, fails=fails)
    if is_global(rule):
        kept = [r for r in data["rules"] if r["status"] == "active" and is_global(r) and r["id"] not in ids]
        if len(kept) >= GLOBAL_CAP:
            return refuse(out, ["the global rules file is full (%d rules): replace or end one (replaces: <id>), "
                                "or give this rule a scope (paths: or commands:)" % GLOBAL_CAP])

    removed = []
    for rel, numbers in sorted(remove.items()):
        for n, line in zip(sorted(numbers), redact.remove_lines(os.path.join(root, rel), numbers)):
            removed.append("%s:%d: %s" % (rel, n, line.strip()))
    for r in data["rules"]:
        if r["id"] in ids:
            r["status"] = "replaced"
    rule["replaces"] = "; ".join(ids + removed)
    data["rules"].append(rule)
    ledger.save(root, data)
    state = ledger.load_state(root)
    state["last_add"] = time.time()
    ledger.save_state(root, state)

    where = ledger.file_for(data, rule)
    out.write("Recorded %s in %s:\n%s\n" % (rule["id"], where or ledger.LEDGER, ledger.rule_line(rule)))
    if paths:
        out.write("It loads when files matching %s are read or written.\n" % ", ".join(paths))
    elif commands:
        out.write("It is shown before a command matching %s runs.\n" % ", ".join(commands))
    else:
        out.write("It loads at the start of every session.\n")
    if fails:
        out.write("Before a command matching %s runs, it is shown once per session. If that command still can't run "
                  "after that, the plugin blocks it.\n" % ", ".join(fails))
    if check:
        out.write("It ends by itself when %s is true (checked at session start and when the person writes).\n" % check)
    elif rule["until"]:
        out.write("When the person says it no longer applies, end it with nsit expire (nsit help shows the format).\n")
    for r in data["rules"]:
        if r["id"] in ids:
            out.write("Replaced %s.\n" % r["id"])
            if ledger.blocked(r):
                out.write("Its block (%s) ended with it. If that should still be denied, run nsit enforce with rule: %s\n"
                          % (ledger.blocked(r), rule["id"]))
    for line in removed:
        out.write("Removed %s\n" % line)
    if removed and not rule["paths"] and not rule["commands"]:  # seen live: Claude wrote it back into CLAUDE.md
        out.write("The new rule takes its place: .claude/rules/nsit.md loads in every session, like CLAUDE.md. Don't "
                  "add it to CLAUDE.md as well: it would be there twice.\n")
    for note in notes:
        out.write(note + "\n")
    if secret:
        out.write("Removed what looked like a secret before saving it.\n")
    out.write("To change it later, record the new version with replaces: %s\n" % rule["id"])
    return 0


def cmd_enforce(root, raw, out):
    """Attach what breaks a rule to it, so the hook denies it. Patterns are only ever added here: lifting a block
    means replacing or ending the rule, which the person must ask for."""
    fields, errors = parse_fields(raw, ENFORCE_KEYS)
    for key in ("who", "commands", "paths", "new"):
        fields[key] = "" if blank(fields.get(key, "")) else fields.get(key, "").strip()
    commands, paths = split_commands(fields["commands"]), split_paths(root, fields["paths"])
    if not fields.get("rule"):
        errors.append("rule: is required")
    if not fields.get("why"):
        errors.append("why: is required (write `why: not stated` if no reason was given)")
    if not errors and not commands and not paths:
        errors.append("commands: or paths: is required: what must be denied from now on")
    errors += ["commands: %s would also block everyday commands such as ls or git status; name the command that "
               "breaks the rule" % c for c in commands if checks.too_broad_command(c)]
    errors += ["paths: %s matches about every file; name the files the rule protects" % p
               for p in paths if checks.too_broad_path(p)]
    if errors:
        return refuse(out, errors, ENFORCE_FORMAT)

    env = redact.env_values(root)
    secret = any(redact.redact(v, env) != v for v in fields.values())
    data, ref, rule = ledger.load(root), re.sub(r"^\./", "", fields["rule"]), None
    lines = checks.instruction_lines(root, ledger.MARKER)
    if re.fullmatch(REF, ref):
        ids, where, errors = resolve(root, data, [ref], key="rule")
        if errors:
            return refuse(out, errors, ENFORCE_FORMAT)
        rule = next((r for r in data["rules"] if r["id"] in ids), None)
        target = [(rel, t) for rel, n, t in lines if n in where.get(rel, [])][:1]
    else:
        rule = next((r for r in data["rules"] if r["status"] == "active" and not r["file"]
                     and ledger.same_text(r["text"], ref)), None)
        target = [(rel, t) for rel, n, t in lines if ledger.same_text(t, ref)][:1]
        if not rule and not target and fields["new"].lower() not in ("yes", "y", "true"):
            found = similar(root, data, ref)
            if found:
                out.write("Not enforced yet. Which rule was broken?\n")
                show(out, found)
                out.write("Run nsit enforce again with the same lines, and rule: <ref from the list>, "
                          "or new: yes if it is none of these (it is then recorded as a new rule)\n")
                return 1
    if not rule and target:
        rule = mirror_of(data, *target[0])
        if not rule:
            rule = ledger.new_rule(id=ledger.new_id(data), text=target[0][1], file=target[0][0])
            data["rules"].append(rule)
    if not rule:
        if len([r for r in data["rules"] if r["status"] == "active" and is_global(r)]) >= GLOBAL_CAP:
            return refuse(out, ["the global rules file is full (%d rules): replace or end one first" % GLOBAL_CAP],
                          ENFORCE_FORMAT)
        rule = ledger.new_rule(id=ledger.new_id(data), text=ref)
        data["rules"].append(rule)
    if not rule["when"]:  # new: the person who asked for the block is the one behind it
        rule.update(who=person(root, fields["who"]), when=ledger.today(), why=fields["why"])
    rule["block_commands"] += [c for c in commands if c not in rule["block_commands"]]
    rule["block_paths"] += [p for p in paths if p not in rule["block_paths"]]
    ledger.save(root, data)
    state = ledger.load_state(root)
    state["last_add"] = time.time()
    ledger.save_state(root, state)

    out.write("Enforced %s: from now on, %s is denied, with this reason:\n%s\n"
              % (rule["id"], ledger.blocked(rule), ledger.rule_line(rule)))
    if rule["file"]:
        out.write("The line stays in %s as it is; the ledger only keeps what it blocks.\n" % rule["file"])
    if secret:
        out.write("Removed what looked like a secret before saving it.\n")
    out.write("Only the person can lift it, by asking to change or end the rule.\n")
    return 0


def cmd_expire(root, raw, out):
    """End a rule the person says no longer applies. The ledger keeps it, with when, who and why it ended.
    A line in an instruction file is removed. A rule kept only to block a CLAUDE.md line loses its block, and
    the line stays."""
    fields, errors = parse_fields(raw, EXPIRE_KEYS)
    if not fields.get("rule"):
        errors.append("rule: is required")
    if not fields.get("because"):
        errors.append("because: is required: why it no longer applies, as the person said it")
    if errors:
        return refuse(out, errors, EXPIRE_FORMAT)
    data = ledger.load(root)
    refs = [re.sub(r"^\./", "", r) for r in re.split(r"[,\s]+", fields["rule"]) if r]
    if not all(re.fullmatch(REF, r) for r in refs):
        found = similar(root, data, fields["rule"])
        out.write("Nothing ended: rule: takes an id (r2) or a ref, not text.%s\n" % (" Which of these?" if found else ""))
        if found:
            show(out, found)
        out.write("Run nsit expire again with rule: <ref>. nsit list shows the ids.\n")
        return 1
    ids, remove, errors = resolve(root, data, refs, key="rule")
    if errors:
        return refuse(out, errors, EXPIRE_FORMAT)
    lines = removed_lines(root, data, ids, remove)
    held = blocked_this_turn(root, data, ids)
    if held:
        return refuse(out, ["%s denied a call in this turn, so it can't end now. Tell the person what was blocked "
                            "and why; only they can end the rule." % ", ".join(held)], EXPIRE_FORMAT)
    if not_lifted(root, data, ids):
        return refuse(out, [lift_refusal(not_lifted(root, data, ids))], EXPIRE_FORMAT)

    env = redact.env_values(root)
    secret = any(redact.redact(v, env) != v for v in fields.values())
    who = "" if blank(fields.get("who", "")) else fields["who"].strip()
    ended = "%s, %s: %s" % (ledger.today(), person(root, who), fields["because"])
    for rel, n, text in lines:
        if not mirror_of(data, rel, text):  # keep a record that the line was ended, and why
            data["rules"].append(ledger.new_rule(id=ledger.new_id(data), text=text, file=rel))
            ids.append(data["rules"][-1]["id"])
    rules = [r for r in data["rules"] if r["id"] in ids]
    for r in rules:
        r.update(status="expired", ended=ended)
    for rel, numbers in sorted(remove.items()):
        redact.remove_lines(os.path.join(root, rel), numbers)
    ledger.save(root, data)
    state = ledger.load_state(root)
    state["last_add"] = time.time()
    ledger.save_state(root, state)

    for r in rules:
        out.write("Ended %s: %s\n" % (r["id"], ledger.rule_line(r)))
        if ledger.blocked(r):
            out.write("Its block (%s) ended with it.\n" % ledger.blocked(r))
        ref = [line_ref(rel, n, t) for rel, n, t in checks.instruction_lines(root, ledger.MARKER)
               if rel == r["file"] and ledger.same_text(t, r["text"])]
        if ref:  # a CLAUDE.md line whose block ended: the line itself was not asked about
            out.write("The line stays in %s as it is. If the line itself no longer applies, end it with rule: %s\n"
                      % (r["file"], ref[0]))
    for rel, n, text in lines:
        out.write("Removed %s:%d: %s\n" % (rel, n, text))
    if any(not r["file"] for r in rules):
        out.write("It no longer loads in later sessions.\n")
    out.write("The ledger keeps it, with why it ended.\n")
    if secret:
        out.write("Removed what looked like a secret before saving it.\n")
    return 0


def cmd_list(root, out):
    rules = [r for r in ledger.load(root)["rules"] if r["status"] == "active"]
    if not rules:
        out.write("No rules recorded yet.\n")
    for r in rules:
        scope = r["paths"] + ["when running: %s" % c for c in r["commands"]] + ["shown before: %s" % c for c in r["fails"]]
        out.write("%s%s\n" % (ledger.rule_line(r), " [%s]" % ", ".join(scope) if scope else ""))
    return 0


def main(argv, stdin=None, out=None, cwd=None):
    stdin = stdin or sys.stdin
    out = out or sys.stdout
    command = argv[0] if argv else "help"
    if command in ("help", "-h", "--help"):
        out.write(HELP)
        return 0
    root = ledger.find_root(cwd or os.getcwd())
    if not ledger.usable_root(root):
        out.write("nsit: run it from inside a project folder, not your home folder.\n")
        return 1
    commands = {"add": cmd_add, "enforce": cmd_enforce, "expire": cmd_expire}
    if command in commands or command == "list":
        printed = io.StringIO()  # everything nsit prints is redacted too: it lands in Claude's transcript
        try:
            if command == "list":
                code = cmd_list(root, printed)
            else:
                code = commands[command](root, "" if stdin.isatty() else stdin.read(), printed)
        except ValueError as e:
            printed.write("nsit: %s is not readable (%s). Fix or delete it.\n" % (ledger.LEDGER, e))
            code = 1
        out.write(redact.redact(printed.getvalue(), redact.env_values(root)))
        return code
    out.write("nsit: unknown command %r\n\n%s" % (command, HELP))
    return 1
