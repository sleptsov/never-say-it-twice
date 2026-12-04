"""Hook entry point: python3 -B hook.py <event>, payload JSON on stdin, answer JSON on stdout.

Fails open: on any error it prints nothing and exits 0, so the session carries on as if the plugin
were not there.
"""
import hashlib
import json
import os
import re
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from nsit import cli, ledger  # noqa: E402

PLUGIN = "never-say-it-twice"

# Words that often mark a decision or a correction meant to last. Narrow on purpose: every hit costs a nudge.
CUES = re.compile(
    r"\b(?:from now on|going forward|from here on|(?:we|they)(?:'ve| have)? agreed|agreed (?:that|on|to)"
    r"|decided|decision is|'s call|i told you|told you (?:before|already)|(?:did it|doing it|that) again"
    r"|remember (?:that|to)|don'?t ever|do not ever|never again|no longer|(?:moved|switched) (?:to|from)"
    r"|we now use|stop (?:doing|using)|always|never(?! mind)|until)\b",
    re.I)

SUBCOMMANDS = ("add", "list", "help")
_FIRST = re.compile(r"^nsit(?: +(%s))?(?: +[A-Za-z0-9_.:/@=-]+)*(?: *<< *(['\"])([A-Za-z_][A-Za-z0-9_]*)\2)? *$"
                    % "|".join(SUBCOMMANDS))

SESSION_TEXT = """%s (a plugin in this project) keeps the project's rules between sessions, with who decided each one, when and why.

When the person says something that should still hold in a later session, record it as soon as you notice it, then carry on with the task. That means a decision ("we use date-fns, not moment"), a convention, a correction of how you worked, or a rule with an end ("leave checkout alone until the redesign merges"). Don't record instructions meant only for the current task. Record with:

%s

Rules kept so far load from .claude/rules/nsit*.md; `nsit list` shows them all.""" % (PLUGIN, cli.FORMAT)

CUE_TEXT = ("%s: this message may hold a decision or rule worth keeping (it says \"%s\"). If it should last beyond "
            "this task, record it with `nsit add` (text, who, why, and paths or until if they apply), then continue. "
            "If it is only for this task, ignore this note.")

STOP_TEXT = ("%s: earlier in this session the person said something that may be a lasting rule or decision, and "
             "nothing was recorded. If it should still hold in a later session, record it now with `nsit add` "
             "(`nsit help` shows the format). If not, record nothing. Either way, end with one short line and do not "
             "repeat your earlier answer." % PLUGIN)


def nsit_call(command):
    """The subcommand if command is exactly one plain nsit call, optionally fed by a quoted heredoc; else None.

    Only such a call is approved without a prompt: no other command, no expansion, nothing after the heredoc.
    """
    if "\r" in command:
        return None
    lines = command.split("\n")
    while len(lines) > 1 and not lines[-1].strip():
        lines.pop()
    m = _FIRST.match(lines[0])
    if not m:
        return None
    sub, delim = m.group(1) or "help", m.group(3)
    if delim is None:
        return sub if len(lines) == 1 else None
    body = lines[1:-1]
    if len(lines) < 2 or lines[-1] != delim or delim in body:
        return None
    return sub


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


def scopes_note(root):
    try:
        data = ledger.load(root)
    except ValueError:
        return ""
    globs = sorted({p for r in data["rules"] if r["status"] == "active" for p in r["paths"]})
    if not globs:
        return ""
    return "\nRules that load only when you read or write matching files exist for: %s." % ", ".join(globs)


def handle(event, payload, root):
    """The answer for one hook event, or None."""
    sid = payload.get("session_id", "")

    if event == "SessionStart":
        if not ledger.ensure_dir(root):
            return None
        return context(event, SESSION_TEXT + scopes_note(root))

    if not ledger.usable_root(root):
        return None
    state = ledger.load_state(root)
    s = session(state, sid)

    if event == "UserPromptSubmit":
        m = CUES.search(payload.get("prompt", ""))
        if not m:
            return None
        s["cue"] = True
        ledger.save_state(root, state)
        return context(event, CUE_TEXT % (PLUGIN, m.group(0)))

    if event == "PreToolUse" and payload.get("tool_name") == "Bash":
        sub = nsit_call(payload.get("tool_input", {}).get("command", ""))
        if not sub:
            return None
        if sub == "add" and s.get("cue"):
            s["cue"] = False
            ledger.save_state(root, state)
        return {"hookSpecificOutput": {"hookEventName": event, "permissionDecision": "allow",
                                       "permissionDecisionReason": "%s: its own command" % PLUGIN}}

    if event == "Stop":
        if payload.get("stop_hook_active") or not s.get("cue") or s.get("stop_asked"):
            return None
        s["cue"], s["stop_asked"] = False, True
        ledger.save_state(root, state)
        return {"decision": "block", "reason": STOP_TEXT}

    return None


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
