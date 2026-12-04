"""nsit: the command Claude runs to record and list the project's rules."""
import os
import re
import sys

from . import ledger, redact

FORMAT = """nsit add <<'EOF'
text: <the rule, one line, written as an instruction>
who: <the person who decided it; leave this line out if it was the person you are talking to>
why: <the reason they gave, or: not stated>
paths: <only if it is about part of the code: globs such as src/checkout/**; otherwise leave this line out>
until: <only if it has an end: when it stops applying; otherwise leave this line out>
EOF"""

HELP = """nsit keeps this project's rules between sessions (plugin: never-say-it-twice).

Record a rule:
%s

Other commands:
  nsit list    show the rules kept for this project
  nsit help    show this text

Rules are kept in .claude/nsit/ledger.json and written to .claude/rules/nsit*.md.
""" % FORMAT

ADD_KEYS = ("text", "who", "why", "paths", "until")
NOT_A_NAME = {"me", "i", "user", "the user", "you", "myself", "the person", "unknown"}
# What Claude writes when a field doesn't apply; stored as empty.
BLANK = {"", "not stated", "none", "n/a", "na", "-", "no", "nothing", "not given", "everywhere", "all", "global",
         "any", "whole project", "the whole project", "never", "no end", "permanent", "forever", "unknown"}


def blank(value):
    return value.strip().strip("()<>.").strip().lower() in BLANK


def parse_fields(raw, allowed):
    """'key: value' lines. A line without a known key continues the previous value."""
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


def cmd_add(root, raw, out):
    fields, errors = parse_fields(raw, ADD_KEYS)
    if not fields.get("text"):
        errors.append("text: is required")
    if not fields.get("why"):
        errors.append("why: is required (write `why: not stated` if no reason was given)")
    if errors:
        out.write("Nothing recorded:\n  " + "\n  ".join(errors) + "\n\nFormat:\n" + FORMAT + "\n")
        return 1

    env = redact.env_values(root)
    secret = any(redact.redact(v, env) != v for v in fields.values())
    for key in ("who", "paths", "until"):
        if blank(fields.get(key, "")):
            fields[key] = ""
    who = fields["who"]
    if who.lower() in NOT_A_NAME or not who:
        who = ledger.git_user(root) or "unknown"
    paths = [ledger.normalize_path(root, p) for p in re.split(r"[,\s]+", fields["paths"]) if p.strip()]

    data = ledger.load(root)
    for r in data["rules"]:
        if r["status"] == "active" and ledger.same_text(r["text"], fields["text"]) and sorted(r["paths"]) == sorted(paths):
            out.write("Already recorded as %s, nothing added:\n%s\n" % (r["id"], ledger.rule_line(r)))
            return 0

    rule = ledger.new_rule(id=ledger.new_id(data), text=fields["text"], who=who, when=ledger.today(),
                           why=fields["why"], paths=paths, until=fields["until"])
    data["rules"].append(rule)
    ledger.save(root, data)
    where = ledger.file_for(data, rule)
    out.write("Recorded %s in %s:\n%s\n" % (rule["id"], where, ledger.rule_line(rule)))
    if paths:
        out.write("It loads when files matching %s are read or written.\n" % ", ".join(paths))
    else:
        out.write("It loads at the start of every session.\n")
    if secret:
        out.write("A secret was removed from it before saving.\n")
    return 0


def cmd_list(root, out):
    rules = [r for r in ledger.load(root)["rules"] if r["status"] == "active"]
    if not rules:
        out.write("No rules recorded yet.\n")
    for r in rules:
        scope = " [%s]" % ", ".join(r["paths"]) if r["paths"] else ""
        out.write("%s%s\n" % (ledger.rule_line(r), scope))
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
