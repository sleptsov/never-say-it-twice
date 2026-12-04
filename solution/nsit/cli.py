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

HELP = """nsit keeps this project's rules between sessions (plugin: never-say-it-twice).

Record a rule:
%s

To change a rule, record the new version with replaces: <its id>.

Other commands:
  nsit list    show the rules kept for this project
  nsit help    show this text

Rules are kept in .claude/nsit/ledger.json and written to .claude/rules/nsit*.md.
""" % FORMAT

ADD_KEYS = ("text", "who", "why", "paths", "commands", "until", "replaces", "new")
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
    return not rule["paths"] and not rule["commands"]


def line_ref(rel, n, text):
    """CLAUDE.md:7#3fa2c1: the number is a hint, the hash of the text decides. Removing one line shifts the
    numbers of the lines below it, so a bare number could delete the wrong line."""
    return "%s:%d#%s" % (rel, n, hashlib.sha1(text.encode()).hexdigest()[:6])


def similar(root, data, text):
    """(ref, where, line) for every kept rule and instruction line that may say the same thing."""
    found = [(r["id"], ledger.file_for(data, r) or ledger.LEDGER, ledger.rule_line(r))
             for r in data["rules"] if r["status"] == "active" and checks.overlaps(text, r["text"])]
    found += [(line_ref(rel, n, line), rel, line) for rel, n, line in checks.instruction_lines(root, ledger.MARKER)
              if checks.overlaps(text, line)]
    return found


def resolve(root, data, refs):
    """Check each replaces: ref. Returns (rule ids, {file: [line numbers]}, errors)."""
    ids, lines, errors = [], {}, []
    content = checks.instruction_lines(root, ledger.MARKER)
    active = {r["id"] for r in data["rules"] if r["status"] == "active"}
    for ref in refs:
        ref = re.sub(r"^\./", "", ref)
        m = re.fullmatch(r"(.+):(\d+)(?:#([0-9a-f]{6}))?", ref)
        if ref in active:
            ids.append(ref)
        elif re.fullmatch(r"r\d+", ref):
            errors.append("replaces: %s is not an active rule (see nsit list)" % ref)
        elif not m or not any(rel == m.group(1) for rel, _, _ in content):
            errors.append("replaces: %s is not a line of an instruction file (CLAUDE.md, .claude/rules/...)" % ref)
        elif not m.group(3):
            hits = [line_ref(rel, n, t) for rel, n, t in content if rel == m.group(1) and n == int(m.group(2))]
            errors.append("replaces: %s needs the line's hash, so the right line is removed even after others moved: %s"
                          % (ref, "use replaces: %s" % hits[0] if hits else "that line is not an instruction"))
        else:
            hits = sorted(((abs(n - int(m.group(2))), n) for rel, n, t in content
                           if rel == m.group(1) and line_ref(rel, n, t).endswith("#" + m.group(3))))
            if hits:
                lines.setdefault(m.group(1), []).append(hits[0][1])
            else:
                errors.append("replaces: %s: that line is no longer in %s (already removed or changed)" % (ref, m.group(1)))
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


def refuse(out, errors):
    out.write("Nothing recorded:\n  " + "\n  ".join(errors) + "\n\nFormat:\n" + FORMAT + "\n")
    return 1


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
    who = fields["who"]
    if who.lower() in NOT_A_NAME or not who:
        who = ledger.git_user(root) or "unknown"
    paths = [ledger.normalize_path(root, p) for p in re.split(r"[,\s]+", fields["paths"]) if p.strip()]
    commands = [c.strip().strip("`") for c in re.split(r"[,;]", fields["commands"]) if c.strip().strip("`")]
    refs = [r for r in re.split(r"[,\s]+", fields["replaces"]) if r]
    text = fields["text"]

    data = ledger.load(root)
    for r in data["rules"]:
        if (r["status"] == "active" and ledger.same_text(r["text"], text)
                and sorted(r["paths"]) == sorted(paths) and sorted(r["commands"]) == sorted(commands)):
            out.write("Already recorded as %s, nothing added:\n%s\n" % (r["id"], ledger.rule_line(r)))
            return 0
    for rel, n, line in checks.instruction_lines(root, ledger.MARKER):
        if ledger.same_text(line, text):
            out.write("Already in %s:%d, nothing added: %s\n" % (rel, n, line))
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
                      "  new: yes   if it is a separate rule and those stay as they are\n")
            return 1

    ids, remove, errors = resolve(root, data, refs)
    if errors:
        return refuse(out, errors)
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
    for i in ids:
        out.write("Replaced %s.\n" % i)
    for line in removed:
        out.write("Removed %s\n" % line)
    for note in notes:
        out.write(note + "\n")
    if secret:
        out.write("A secret was removed from it before saving.\n")
    out.write("To change it later, record the new version with replaces: %s\n" % rule["id"])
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
        if command == "list":
            return cmd_list(root, out)
    except ValueError as e:
        out.write("nsit: %s is not readable (%s). Fix or delete it.\n" % (ledger.LEDGER, e))
        return 1
    out.write("nsit: unknown command %r\n\n%s" % (command, HELP))
    return 1
