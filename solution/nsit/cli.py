"""nsit: the command Claude runs to record and list the project's rules."""
import hashlib
import os
import re
import sys
import time

from . import checks, ledger, redact

FORMAT = """nsit add <<'EOF'
text: <the rule, one line, written as an instruction>
who: <the person who decided it; leave this line out if it was the person you are talking to>
why: <the reason they gave, or: not stated>
paths: <only if it is about part of the code: globs such as src/checkout/**; otherwise leave this line out>
commands: <only if it matters only when certain commands run, such as: git push (it is then shown just before them and nowhere else); otherwise leave this line out>
until: <only if it has an end: when it stops applying; otherwise leave this line out>
replaces: <only if it updates an older rule or instruction line: its id (r2), or the ref nsit add lists for a line>
EOF"""

ENFORCE_FORMAT = """nsit enforce <<'EOF'
rule: <the rule that was broken: its id (r2), the ref nsit lists for an instruction line, or its text>
commands: <commands that break it, such as: npm test; from now on they are denied>
paths: <files it forbids changing, such as: src/generated/**; from now on edits there are denied>
who: <the person who objected; leave this line out if it was the person you are talking to>
why: <what they said about it, or: not stated>
EOF"""

HELP = """nsit keeps this project's rules between sessions (plugin: never-say-it-twice).

Record a rule:
%s

To change a rule, record the new version with replaces: <its id>.

When the person says a rule was broken again, block what breaks it (commands, paths, or both):
%s

Other commands:
  nsit list    show the rules kept for this project, and what each one blocks
  nsit help    show this text

Rules are kept in .claude/nsit/ledger.json and written to .claude/rules/nsit*.md.
""" % (FORMAT, ENFORCE_FORMAT)

ADD_KEYS = ("text", "who", "why", "paths", "commands", "until", "replaces", "new")
ENFORCE_KEYS = ("rule", "commands", "paths", "who", "why", "new")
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
    if not who or who.lower() in NOT_A_NAME or "@" in who:
        who = ledger.git_user(root)
    return who if who and "@" not in who else "unknown"


def blocked_this_turn(root, data, ids):
    """Ids among ids whose block denied a call since the person last wrote: such a rule can't change yet."""
    state = ledger.load_state(root)
    return [i for i in ids if state.get("blocked", {}).get(i, 0) > state.get("last_prompt", 0)]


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
    return found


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
    for key in ("who", "paths", "commands", "until", "replaces", "new"):
        fields[key] = "" if blank(fields.get(key, "")) else fields.get(key, "").strip()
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
            width = max(len(ref) for ref, _, _ in found)
            out.write("Not recorded yet. These may already say the same thing, or contradict it:\n")
            for ref, where, line in found:
                out.write("  %s  %s: %s\n" % (ref.ljust(width), where, line))
            out.write("Run nsit add again with the same lines plus one of:\n"
                      "  replaces: <ref from the list>   only for lines the new rule makes outdated: they are removed;"
                      " several: a, b\n"
                      "  new: yes   if it is a separate rule and those stay as they are\n"
                      "If the person said one of these was broken again, don't record it twice: nsit enforce with "
                      "rule: <ref from the list> (nsit help shows the format)\n")
            return 1

    ids, remove, errors = resolve(root, data, refs)
    if errors:
        return refuse(out, errors)
    for rel, n, line in checks.instruction_lines(root, ledger.MARKER):  # a rule kept for a removed line goes with it
        mirror = mirror_of(data, rel, line) if n in remove.get(rel, []) else None
        if mirror and mirror["id"] not in ids:
            ids.append(mirror["id"])
    held = blocked_this_turn(root, data, ids)
    if held:
        return refuse(out, ["%s denied a call in this turn, so it can't be replaced now. Tell the person what was "
                            "blocked and why; only they can change the rule." % ", ".join(held)])
    notes = []
    if commands and not paths and applies_everywhere(root, data, ids, remove):
        notes.append("commands: left out: it replaces something that applies everywhere, so it loads in every session too.")
        commands = []
    rule = ledger.new_rule(id=ledger.new_id(data), text=text, who=who, when=ledger.today(), why=fields["why"],
                           paths=paths, commands=commands, until=fields["until"])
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
    for r in data["rules"]:
        if r["id"] in ids:
            out.write("Replaced %s.\n" % r["id"])
            if ledger.blocked(r):
                out.write("Its block (%s) ended with it. If that should still be denied, run nsit enforce with rule: %s\n"
                          % (ledger.blocked(r), rule["id"]))
    for line in removed:
        out.write("Removed %s\n" % line)
    for note in notes:
        out.write(note + "\n")
    if secret:
        out.write("A secret was removed from it before saving.\n")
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
    if re.fullmatch(r"r\d+|.+:\d+(#[0-9a-f]{6})?", ref):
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
                width = max(len(r) for r, _, _ in found)
                out.write("Not enforced yet. Which rule was broken?\n")
                for r, w, line in found:
                    out.write("  %s  %s: %s\n" % (r.ljust(width), w, line))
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
        out.write("A secret was removed from it before saving.\n")
    out.write("Only the person can lift it, by asking to change or end the rule.\n")
    return 0


def cmd_list(root, out):
    rules = [r for r in ledger.load(root)["rules"] if r["status"] == "active"]
    if not rules:
        out.write("No rules recorded yet.\n")
    for r in rules:
        scope = r["paths"] + ["when running: %s" % c for c in r["commands"]]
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
    try:
        if command == "add":
            raw = "" if stdin.isatty() else stdin.read()
            return cmd_add(root, raw, out)
        if command == "enforce":
            return cmd_enforce(root, "" if stdin.isatty() else stdin.read(), out)
        if command == "list":
            return cmd_list(root, out)
    except ValueError as e:
        out.write("nsit: %s is not readable (%s). Fix or delete it.\n" % (ledger.LEDGER, e))
        return 1
    out.write("nsit: unknown command %r\n\n%s" % (command, HELP))
    return 1
