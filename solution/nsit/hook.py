"""Hook entry point: python3 -B hook.py <event>, payload JSON on stdin, answer JSON on stdout.

Fails open: on any error it prints nothing and exits 0, so the session carries on as if the plugin
were not there.
"""
import hashlib
import json
import os
import re
import sys
import time

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from nsit import checks, cli, ledger  # noqa: E402

PLUGIN = "never-say-it-twice"
EDITS = ("Write", "Edit", "MultiEdit", "NotebookEdit")

# Words that often mark a decision or a correction meant to last. Narrow on purpose: every hit costs a nudge.
CUES = re.compile(
    r"\b(?:from now on|going forward|from here on|(?:we|they)(?:'ve| have)? agreed|agreed (?:that|on|to)"
    r"|decided|decision is|'s call|i told you|told you (?:before|already)|(?:did it|doing it|that) again"
    r"|remember (?:that|to)|don'?t ever|do not ever|never again|no longer|(?:moved|switched) (?:to|from)"
    r"|we now use|stop (?:doing|using)|always|never(?! mind)|until)\b",
    re.I)

# The few that almost always mean "keep this". Only these arm the Stop check: a Stop block costs a turn.
STRONG_CUES = re.compile(
    r"\b(?:from now on|going forward|from here on|(?:we|they)(?:'ve| have)? agreed|i told you|told you (?:before|already)"
    r"|(?:did it|doing it|that) again|remember (?:that|to)|don'?t ever|do not ever|never again|no longer"
    r"|(?:moved|switched) (?:to|from)|we now use|stop (?:doing|using))\b",
    re.I)

# The person objecting that a rule was broken, not just a request ("can you run it again?" is not one).
CORRECTION = re.compile(
    r"\b(?:i(?:'ve| have)? told you|told you (?:before|already|not to)|how many times|you keep \w+ing"
    r"|you(?:'ve| have)? (?:just |still )?(?:\w+ed|ran|wrote|broke|made|did|put)\b[^.!?\n]{0,60}\bagain"
    r"|(?:don'?t|do not|never) do (?:that|this|it) again)\b",
    re.I)

SUBCOMMANDS = ("add", "enforce", "list", "help")
_FIRST = re.compile(r"^nsit(?: +(%s))?(?: +[A-Za-z0-9_.:/@=-]+)*(?: *<< *(['\"])([A-Za-z_][A-Za-z0-9_]*)\2)? *$"
                    % "|".join(SUBCOMMANDS))

SESSION_TEXT = """%s (a plugin in this project) keeps the project's rules between sessions, with who decided each one, when and why.

When the person says something that should still hold in a later session, record it as soon as you notice it, then carry on with the task. That means a decision ("we use date-fns, not moment"), a convention, a correction of how you worked, or a rule with an end ("leave checkout alone until the redesign merges"). Don't record instructions meant only for the current task. Record with:

%s

Run `nsit` as a command of its own (several `nsit` calls in a row are fine, but no pipes or other programs in the same call): then it needs no permission prompt. If a call is refused, run it again on its own.

Rules kept so far load from .claude/rules/nsit*.md; `nsit list` shows them all.""" % (PLUGIN, cli.FORMAT)

CUE_TEXT = ("%s: this message may hold a decision or rule worth keeping (it says \"%s\"). If it should last beyond "
            "this task, record it with `nsit add` (text, who, why, and paths, commands, until or replaces if they apply), then continue. "
            "If it is only for this task, ignore this note.")

CORRECTION_TEXT = ("%s: the person says a rule was broken again (\"%s\"). Recording the rule a second time won't stop "
                   "it: block what breaks it, so the next attempt is denied with the rule's reason. If the rule is not "
                   "written anywhere yet, give its text as rule: and it is recorded too. Run:\n%s\n%s"
                   "If the message is not about a broken rule, ignore this note.")

BLOCK_TEXT = ("%s denied this call: it breaks a rule the person has already corrected you on:\n%s\n"
              "Do it the way the rule says instead. Don't try the same thing another way, and don't offer to lift the "
              "block or change the rule. Tell the person in one line what was denied and why.")

STOP_TEXT = ("%s: earlier in this session the person said something that may be a lasting rule or decision, and "
             "nothing was recorded. If it should still hold in a later session, record it now with `nsit add`, or "
             "with `nsit enforce` if they said a rule was broken again (`nsit help` shows the format). If not, record nothing. Either way, end with one short line and do not "
             "repeat your earlier answer." % PLUGIN)


def nsit_calls(command):
    """The subcommands if command is only plain nsit calls, else None.

    Calls may be joined by newlines, && or ;, and the last call on a line may read a quoted heredoc.
    Only such a command is approved without a prompt: no other program, no expansion, no redirection.
    """
    if "\r" in command:
        return None
    lines = command.split("\n")
    while len(lines) > 1 and not lines[-1].strip():
        lines.pop()
    subs, i = [], 0
    while i < len(lines):
        if not lines[i].strip():  # a blank line between calls
            i += 1
            continue
        parts = re.split(r" *(?:&&|;) *", lines[i].strip())
        for n, part in enumerate(parts):
            m = _FIRST.match(part)
            if not m or (m.group(3) and n != len(parts) - 1):
                return None
            subs.append(m.group(1) or "help")
        delim = m.group(3)
        if delim:
            if delim not in lines[i + 1:]:
                return None
            i = lines.index(delim, i + 1)  # like bash: the first line equal to the delimiter ends the body
        i += 1
    return subs


def session(state, sid):
    # Keyed by a short hash: a raw session id is a UUID, which redaction (rightly) treats as a secret.
    sid = hashlib.sha256(sid.encode()).hexdigest()[:16]
    sessions = state.setdefault("sessions", {})
    if sid not in sessions:
        sessions[sid] = {}
        for old in list(sessions)[:-20]:  # keep the last 20 sessions
            del sessions[old]
    return sessions[sid]


def context(event, text):
    return {"hookSpecificOutput": {"hookEventName": event, "additionalContext": text}}


def show_first(event, rules, what):
    """Show rules before the call runs. Context added here would only arrive after the tool ran, so this is a
    deny whose reason is the rule, and which says plainly that it is not a block."""
    reason = ("%s: before %s, here %s you have not seen in this session:\n%s\n"
              "This is not a block. If the call still fits, make the same call again; if not, change it first."
              % (PLUGIN, what, "is a rule" if len(rules) == 1 else "are rules", "\n".join(ledger.rule_line(r) for r in rules)))
    return {"hookSpecificOutput": {"hookEventName": event, "permissionDecision": "deny",
                                   "permissionDecisionReason": reason}}


def scopes_note(data):
    active = [r for r in data["rules"] if r["status"] == "active"]
    globs = sorted({p for r in active for p in r["paths"]})
    commands = sorted({c for r in active for c in r["commands"]})
    note = ""
    if globs:
        note += "\nRules that load only when you read or write matching files exist for: %s." % ", ".join(globs)
    if commands:
        note += "\nRules shown only before these commands run exist for: %s." % ", ".join(commands)
    blocks = [ledger.blocked(r) for r in active if ledger.blocked(r)]
    if blocks:
        note += "\nDenied, because the person asked for it after a rule was broken: %s." % "; ".join(blocks)
    return note


def written_rules(root, data, text):
    """Up to three refs of kept rules or instruction lines the text may be about, best first."""
    words = checks.tokens(text)
    found = sorted(cli.similar(root, data, text), key=lambda f: -len(words & checks.tokens(f[2])))[:3]
    if not found:
        return ""
    width = max(len(ref) for ref, _, _ in found)
    return "Written rules it may be about (give the ref as rule:):\n%s\n" % "\n".join(
        "  %s  %s: %s" % (ref.ljust(width), where, line) for ref, where, line in found)


def relative(root, path):
    """path relative to the project, or None if outside. realpath on both: on macOS /var is /private/var."""
    real_root = os.path.realpath(root)
    rel = os.path.relpath(os.path.realpath(os.path.join(real_root, path)), real_root)
    return None if rel.startswith("..") else rel.replace(os.sep, "/")


def unseen(s, rules):
    """The rules not yet shown in this session; marks them shown."""
    new = [r for r in rules if r["id"] not in s.get("shown", [])]
    if new:
        s["shown"] = s.get("shown", []) + [r["id"] for r in new]
    return new


def handle(event, payload, root):
    """The answer for one hook event, or None."""
    sid = payload.get("session_id", "")

    if event == "SessionStart":
        if not ledger.ensure_dir(root):
            return None
        try:
            note = scopes_note(ledger.load(root))
        except ValueError:
            note = ""
        return context(event, SESSION_TEXT + note)

    if not ledger.usable_root(root):
        return None
    state = ledger.load_state(root)
    s = session(state, sid)
    before = json.dumps(state, sort_keys=True)
    try:
        data = ledger.load(root)
    except ValueError:
        data = {"rules": []}
    rules = [r for r in data["rules"] if r["status"] == "active"]
    answer = None

    if event == "UserPromptSubmit":
        prompt = payload.get("prompt", "")
        state["last_prompt"] = time.time()  # a new turn: a rule that blocked in the last one may change now
        notes = []
        named = unseen(s, [r for r in rules if r["paths"] and checks.mentioned(checks.folder_words(r["paths"]), prompt)])
        if named:
            notes.append("%s: rules for the part of the code this message names:\n%s"
                         % (PLUGIN, "\n".join(ledger.rule_line(r) for r in named)))
        m, fix = CUES.search(prompt), CORRECTION.search(prompt)
        if fix or (m and STRONG_CUES.search(prompt)):
            s["cue_at"] = time.time()
        if fix:
            notes.append(CORRECTION_TEXT % (PLUGIN, fix.group(0), cli.ENFORCE_FORMAT, written_rules(root, data, prompt)))
        elif m:
            notes.append(CUE_TEXT % (PLUGIN, m.group(0)))
        if notes:
            answer = context(event, "\n\n".join(notes))

    elif event == "PreToolUse":
        tool, args = payload.get("tool_name"), payload.get("tool_input", {})
        path = args.get("file_path") or args.get("notebook_path")
        rel = relative(root, path) if path else None
        command = args.get("command", "") if tool == "Bash" else ""
        broken = [r for r in rules if (command and checks.command_matches(r["block_commands"], command))
                  or (rel and tool in EDITS and checks.path_matches(r["block_paths"], rel))]
        if command and nsit_calls(command):
            answer = {"hookSpecificOutput": {"hookEventName": event, "permissionDecision": "allow",
                                             "permissionDecisionReason": "%s: its own command" % PLUGIN}}
        elif broken:
            for r in broken:
                state.setdefault("blocked", {})[r["id"]] = time.time()
            answer = {"hookSpecificOutput": {"hookEventName": event, "permissionDecision": "deny",
                                             "permissionDecisionReason": BLOCK_TEXT % (
                                                 PLUGIN, "\n".join(ledger.rule_line(r) for r in broken))}}
        elif tool == "Bash":
            new = unseen(s, [r for r in rules if r["commands"] and checks.command_matches(r["commands"], command)])
            if new:
                answer = show_first(event, new, "running this command")
        elif tool == "Read" and rel:
            unseen(s, [r for r in rules if r["paths"] and checks.path_matches(r["paths"], rel)])  # it loads natively now
        elif tool == "Write" and rel and not os.path.exists(os.path.join(os.path.realpath(root), rel)):
            new = unseen(s, [r for r in rules if r["paths"] and checks.path_matches(r["paths"], rel)])
            if new:
                answer = show_first(event, new, "creating %s" % rel)

    elif event == "Stop":
        if not payload.get("stop_hook_active") and s.get("cue_at", 0) > state.get("last_add", 0) and not s.get("stop_asked"):
            s["stop_asked"] = True
            answer = {"decision": "block", "reason": STOP_TEXT}

    if json.dumps(state, sort_keys=True) != before:
        ledger.save_state(root, state)
    return answer


def main(argv):
    try:
        payload = json.load(sys.stdin)
        start = os.environ.get("CLAUDE_PROJECT_DIR") or payload.get("cwd") or os.getcwd()
        root = start if os.environ.get("CLAUDE_PROJECT_DIR") else ledger.find_root(start)
        answer = handle(argv[1], payload, root)
        if answer:
            print(json.dumps(answer))
    except Exception:
        pass  # fail open: the session must never break because of this plugin
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
