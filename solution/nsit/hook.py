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

from nsit import checks, cli, ledger, redact  # noqa: E402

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
# Strong cues either change a rule or repeat it. Both are worth recording; only a change can lift a block.
CHANGE_CUES = (r"from now on|going forward|from here on|(?:we|they)(?:'ve| have)? agreed|no longer"
               r"|(?:moved|switched) (?:to|from)|we now use|stop (?:doing|using)")
REPEAT_CUES = (r"i told you|told you (?:before|already)|(?:did it|doing it|that) again|remember (?:that|to)"
               r"|don'?t ever|do not ever|never again")
STRONG_CUES = re.compile(r"\b(?:%s|%s)\b" % (CHANGE_CUES, REPEAT_CUES), re.I)
CHANGED = re.compile(r"\b(?:%s)\b" % CHANGE_CUES, re.I)
REPEATED = re.compile(r"\b(?:%s)\b" % REPEAT_CUES, re.I)

# The person objecting that a rule was broken, not just a request ("can you run it again?" is not one).
# A dot followed by a letter is a file name (prices.js), not the end of the sentence.
CORRECTION = re.compile(
    r"\b(?:i(?:'ve| have)? told you|told you (?:before|already|not to)|how many times|you keep \w+ing"
    r"|(?:you(?:'ve| have)? (?:just |still )?(?:(?!need\b)\w+ed|ran|wrote|broke|made|did|put)|why did you \w+)\b"
    r"(?:[^.!?\n]|\.(?=\w)){0,60}\bagain"
    r"|stop (?:editing|touching|changing|modifying)"
    r"|(?:don'?t|do not|never) do (?:that|this|it) again)\b",
    re.I)

# The person saying something has ended. With words shared with a rule's until, it brings the way to end it.
DONE = re.compile(r"\b(?:merged|landed|shipped|released|done|finished|completed?|is over|no longer|not needed"
                  r"|lifted|went live|is live|ended)\b", re.I)

# The person saying a rule changed: with DONE and the strong cues, it lets Claude end or replace a blocked rule.
BACK = re.compile(r"\b(?:works (?:again|now)|is (?:fixed|back|installed)|(?:fixed|installed) now)\b", re.I)

# An exception is not an end: "make an exception this once" never lets Claude lift a block (no allow-once).
EXCEPTION = re.compile(r"\b(?:exception|this once|just once|one[- ]time|only this time|just this time)\b", re.I)

# A command that could not run at all: a lesson about how the project works, not a failing test.
# In the output of a call that "succeeded" too: `npm test 2>&1 | tail` exits 0 with tail's code (seen live).
CANNOT_RUN_OUTPUT = re.compile(r"command not found|Missing script|Cannot find module|No module named", re.I)
CANNOT_RUN = re.compile(r"\AExit code 12[67]\b|" + CANNOT_RUN_OUTPUT.pattern, re.I | re.M)
# The command itself could not start (not the code it runs): with a lesson already kept for it, it gets blocked.
CANNOT_START = re.compile(r"\AExit code 12[67]\b|command not found|Missing script", re.I | re.M)
MAYBE_MISSING = re.compile(r"No such file or directory|ENOENT", re.I)  # often just exploring: a nudge, never a Stop
EXPLORING = {"cat", "ls", "grep", "rg", "head", "tail", "test", "[", "find", "cd", "stat", "file", "wc", "less", "tree",
             "echo", "printf", "git"}
INSTRUCTION_FILE = re.compile(r"(?:^|/)CLAUDE(?:\.local)?\.md$|^\.claude/rules/.+\.md$")

SUBCOMMANDS = ("add", "enforce", "expire", "list", "help")
_FIRST = re.compile(r"^nsit(?: +(%s))?(?: +[A-Za-z0-9_.:/@=-]+)*(?: *<< *(['\"])([A-Za-z_][A-Za-z0-9_]*)\2)? *$"
                    % "|".join(SUBCOMMANDS))

SESSION_TEXT = """%s (a plugin in this project) keeps the project's rules between sessions, with who decided each one, when and why.

When the person says something that should still hold in a later session, record it as soon as you notice it, then carry on with the task. That means a decision ("we use date-fns, not moment"), a convention, a correction of how you worked, or a rule with an end ("leave checkout alone until the redesign merges"). Don't record instructions meant only for the current task. Record with:

%s

Run `nsit` as a command of its own (several `nsit` calls in a row are fine, but no pipes or other programs in the same call): then it needs no permission prompt. If a call is refused, run it again on its own.

Rules kept so far load from .claude/rules/nsit*.md; `nsit list` shows them all. When the person says one no longer applies (its condition is met, or they drop it), end it with `nsit expire` (`nsit help` shows the format). When the person says a rule was broken again, recording it again won't stop it: block what breaks it with `nsit enforce`.""" % (PLUGIN, cli.FORMAT)

CUE_TEXT = ("%s: this message may hold a decision or rule worth keeping (it says \"%s\"). If it should last beyond "
            "this task, record it with `nsit add` (text, who, why, and paths, commands, until or replaces if they apply), then continue. "
            "If it says a kept rule no longer applies, end that rule with `nsit expire` instead. "
            "If it is only for this task, ignore this note.")

CORRECTION_TEXT = ("%s: the person says a rule was broken again (\"%s\"). Recording the rule a second time won't stop "
                   "it: block what breaks it, so the next attempt is denied with the rule's reason. If the rule is not "
                   "written anywhere yet, give its text as rule: and it is recorded too. Run:\n%s\n%s"
                   "If the message is not about a broken rule, ignore this note.")

BLOCK_TEXT = ("%s denied this call: it breaks a rule the person has already corrected you on:\n%s\n"
              "Do it the way the rule says instead. Don't try the same thing another way, and don't offer to lift the "
              "block or change the rule. Tell the person in one line what was denied and why.")

FAILS_BLOCK_TEXT = ("%s denied this command: it could not run twice in this project, so it is blocked:\n%s\n"
                    "Do it the way the rule says instead. Don't try the same thing another way, and don't offer to "
                    "lift the block or change the rule. Tell the person in one line what was denied and why.")

STOP_TEXT = ("%s: earlier in this session the person said something that may be a lasting rule or decision, and "
             "nothing was recorded. If it should still hold in a later session, record it now with `nsit add`, "
             "with `nsit enforce` if they said a rule was broken again, or end a rule with `nsit expire` if they "
             "said it no longer applies (`nsit help` shows the format). If not, record nothing. Either way, end with one short line and do not "
             "repeat your earlier answer." % PLUGIN)


ENDED_TEXT = ("%s: these rules ended, because their condition is now true. The plugin marked them ended in "
              ".claude/nsit/ledger.json and took them out of .claude/rules/ (expected changes, not the person's). They "
              "no longer apply: ignore them if you still see them in a rules file.\n%s")

MAYBE_TEXT = ("%s: these rules may have ended, but the plugin can't tell for sure, so they still apply. If the person "
              "says one has ended, end it with `nsit expire` (`nsit help` shows the format).\n%s")

EXPIRE_TEXT = ("%s: this message may say that the condition of a kept rule is met:\n%s\nIf the person says it no "
               "longer applies, end it (the ledger keeps it, with why):\n%s\nIf not, ignore this note.")

STALE_TEXT = ("%s: these instruction lines name something that is gone (the code moved):\n%s\nTell the person, and "
              "propose the fix. To make it: edit the line in its file; for a line under .claude/ or a rule kept by "
              "nsit (rN), record the corrected rule with `nsit add` and replaces: <ref>.")

STALE_STOP_TEXT = ("%s: changes made in this session left these instruction lines naming something that is gone:\n%s\n"
                   "Update each line to match the code (edit it in its file; for a line under .claude/ or a rule kept "
                   "by nsit, `nsit add` with replaces: <ref>), or tell the person why it should stay.")


FAIL_TEXT = ("%s: this command could not run. If the same command still fails and a different one does the job, "
             "record the lesson once it worked, so later sessions don't fail the same way:\n"
             "nsit add <<'EOF'\n"
             "text: <what works, and what fails, such as: Run tests with `npm run test:unit`; `npm test` fails: jest is not installed>\n"
             "why: <why it fails, in your own words; never paste the output>\n"
             "fails: <the command that could not run, such as: npm test; the rule is then shown before it runs, and the command is blocked if it can't run again>\n"
             "EOF\n"
             "Record nothing for a typo, an install or setup step, or something you fixed in this task.")

KEEPS_FAILING_TEXT = ("%s: this command could not run again, though a kept rule says what works instead. So that "
                      "it isn't tried again, the plugin now blocks it in this project (it changed .claude/nsit/ledger.json "
                      "and .claude/rules/: expected changes, not the person's):\n%s\n"
                      "Do it the rule's way. Only the person can lift the block, by asking to change or end the rule.")

FAIL_STOP_TEXT = ("%s: a command could not run in this session, and nothing was recorded. If a different command did the "
                  "job, record the lesson now with `nsit add` (text: what works and what fails, why, and fails: the "
                  "command that could not run; `nsit help` shows the format). If it was a typo, an install step or "
                  "something you fixed, record nothing. Either way, end with one short line and do not repeat your "
                  "earlier answer." % PLUGIN)

SECRET_TEXT = ("%s denied this call: the new text of %s holds what looks like a secret (an .env value, a key, a token "
               "or a password). Instruction files are kept between sessions and often committed: write where the "
               "secret lives (the variable's name), never its value. If it is not a secret (an id or a hash), tell "
               "the person, so they can add it themselves.")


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
    seen = "that applies" if all(not r["paths"] and not r["commands"] for r in rules) else "you have not seen in this session"
    reason = ("%s: before %s, here %s %s:\n%s\n"
              "This is not a block. If the call still fits, make the same call again; if not, change it first."
              % (PLUGIN, what, "is a rule" if len(rules) == 1 else "are rules", seen, "\n".join(ledger.rule_line(r) for r in rules)))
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
        note += "\nDenied, because a rule was broken again or a command could not run twice: %s." % "; ".join(blocks)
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


def end_met(root, data):
    """End every active rule whose check is true now; the ledger keeps them. Returns (ended, maybe), each a list
    of (rule, why). The why names branches, tags or paths, never commit text."""
    ended, maybe = [], []
    for r in data["rules"]:
        if r["status"] == "active" and r["check"]:
            met, why = checks.condition(root, r["check"])
            if met is True:
                r.update(status="expired", ended="%s, checked by %s: %s" % (ledger.today(), PLUGIN, why))
                ended.append((r, why))
            elif met == "maybe":
                maybe.append((r, why))
    if ended:
        ledger.save(root, data)
    return ended, maybe


def stale_key(found):
    """What state.json keeps of a stale line: a hash, never its text. Line numbers left out: they shift."""
    ref, _, _, problems = found
    return hashlib.sha1((re.sub(r":\d+#", "#", ref) + "|".join(problems)).encode()).hexdigest()[:12]


def stale_list(found):
    return "\n".join("  %s  %s (%s)" % (ref, line, "; ".join(problems)) for ref, _, line, problems in found[:10])


def adds_secret(root, rel, tool, args):
    """True if the call leaves more secrets in the file than were there: a UUID already in CLAUDE.md is not new."""
    path = os.path.join(os.path.realpath(root), rel)
    before = open(path, encoding="utf-8", errors="replace").read() if os.path.isfile(path) else ""
    after = args.get("content", "") if tool == "Write" else before
    for e in (args.get("edits") or [args]) if tool != "Write" else []:
        old, new = e.get("old_string", ""), e.get("new_string", "")
        after = after.replace(old, new) if e.get("replace_all") else after.replace(old, new, 1)
    env = redact.env_values(root)
    return redact.redact(after, env).count(redact.MARK) > redact.redact(before, env).count(redact.MARK)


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
            data = ledger.load(root)
        except ValueError:
            return context(event, SESSION_TEXT)
        ended, maybe = end_met(root, data)
        facts = checks.project_facts(root)
        found = cli.stale(root, data, facts)
        state = ledger.load_state(root)
        s = session(state, sid)
        s["stale"] = sorted(set(s.get("stale", [])) | {stale_key(f) for f in found})  # Stop reports only newer ones
        if facts.get("timed_out"):  # a big repo: a fuller check at Stop would take old lines for new ones
            s["stale_partial"] = True
        ledger.save_state(root, state)
        notes = [SESSION_TEXT + scopes_note(data)]
        if ended:
            notes.append(ENDED_TEXT % (PLUGIN, "\n".join("- %s [%s]: %s" % (r["text"], r["id"], why) for r, why in ended)))
        if maybe:
            notes.append(MAYBE_TEXT % (PLUGIN, "\n".join("%s: %s" % (ledger.rule_line(r), why) for r, why in maybe)))
        if found:
            notes.append(STALE_TEXT % (PLUGIN, stale_list(found)))
        return context(event, "\n\n".join(notes))

    if not ledger.usable_root(root):
        return None
    state = ledger.load_state(root)
    s = session(state, sid)
    before = json.dumps(state, sort_keys=True)
    try:
        data = ledger.load(root)
    except ValueError:
        data = {"rules": []}
    ended = end_met(root, data)[0] if event == "UserPromptSubmit" else []  # between turns only: never mid-turn
    rules = [r for r in data["rules"] if r["status"] == "active"]
    answer = None

    if event == "UserPromptSubmit":
        prompt = payload.get("prompt", "")
        state["last_prompt"] = time.time()  # a new turn: a rule that blocked in the last one may change now
        words = checks.tokens(prompt.replace("-", " "))
        # The person repeating a rule or objecting that it was broken never lifts its block, whatever else they say.
        state["lift"] = [r["id"] for r in rules if ledger.blocked(r) and not EXCEPTION.search(prompt)
                         and not (REPEATED.search(prompt) or CORRECTION.search(prompt))
                         and (DONE.search(prompt) or CHANGED.search(prompt) or BACK.search(prompt))
                         and words & checks.tokens((r["text"] + " " + r["until"]).replace("-", " "))]  # ids only
        notes = []
        named = unseen(s, [r for r in rules if r["paths"] and checks.mentioned(checks.folder_words(r["paths"]), prompt)])
        if named:
            notes.append("%s: rules for the part of the code this message names:\n%s"
                         % (PLUGIN, "\n".join(ledger.rule_line(r) for r in named)))
        m, fix = CUES.search(prompt), CORRECTION.search(prompt)
        if fix or (m and STRONG_CUES.search(prompt)):
            s["cue_at"] = time.time()
        if ended:
            notes.append(ENDED_TEXT % (PLUGIN, "\n".join("- %s [%s]: %s" % (r["text"], r["id"], why) for r, why in ended)))
        if DONE.search(prompt):
            ending = [ledger.rule_line(r) for r in rules if r["until"] and checks.overlaps(r["until"], prompt)]
            for rel, n, line in checks.instruction_lines(root, ledger.MARKER):
                until = re.search(r"\buntil\b(.+)", line, re.I)
                if until and checks.overlaps(until.group(1), prompt):
                    ending.append("  %s  %s" % (cli.line_ref(rel, n, line), line))
            if ending:
                notes.append(EXPIRE_TEXT % (PLUGIN, "\n".join(ending[:3]), cli.EXPIRE_FORMAT))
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
            why = FAILS_BLOCK_TEXT if command and all(checks.command_matches(r["fails"], command) for r in broken) else BLOCK_TEXT
            answer = {"hookSpecificOutput": {"hookEventName": event, "permissionDecision": "deny",
                                             "permissionDecisionReason": why % (
                                                 PLUGIN, "\n".join(ledger.rule_line(r) for r in broken))}}
        elif tool in ("Write", "Edit", "MultiEdit") and rel and INSTRUCTION_FILE.search(rel) and adds_secret(root, rel, tool, args):
            answer = {"hookSpecificOutput": {"hookEventName": event, "permissionDecision": "deny",
                                             "permissionDecisionReason": SECRET_TEXT % (PLUGIN, rel)}}
        elif tool == "Bash":
            new = unseen(s, [r for r in rules if checks.command_matches(r["commands"] + r["fails"], command)])
            if new:
                answer = show_first(event, new, "running this command")
        elif tool == "Read" and rel:
            unseen(s, [r for r in rules if r["paths"] and checks.path_matches(r["paths"], rel)])  # it loads natively now
        elif tool == "Write" and rel and not os.path.exists(os.path.join(os.path.realpath(root), rel)):
            new = unseen(s, [r for r in rules if r["paths"] and checks.path_matches(r["paths"], rel)])
            if new:
                answer = show_first(event, new, "creating %s" % rel)

    elif event in ("PostToolUse", "PostToolUseFailure") and payload.get("tool_name") == "Bash" and not payload.get("is_interrupt"):
        command = payload.get("tool_input", {}).get("command", "").strip()
        # The command after any leading `cd dir &&` or `cd dir;`: `cd app && npm test` is npm, not exploring.
        first = (re.sub(r"^(?:cd\s+\S+\s*(?:&&|;)\s*)+", "", command).split() or [""])[0]
        if event == "PostToolUse":  # read for the strong phrases only: the exit code is not there
            out = payload.get("tool_response") or {}
            out = "%s\n%s" % (out.get("stdout", ""), out.get("stderr", "")) if isinstance(out, dict) else str(out)
            strong, weak = CANNOT_RUN_OUTPUT.search(out), None
        else:
            out = payload.get("error", "")
            strong, weak = CANNOT_RUN.search(out), MAYBE_MISSING.search(out)
        lessons = [r for r in rules if checks.command_matches(r["fails"], command)]
        if first in EXPLORING or first == "nsit" or not (strong or weak):
            pass
        elif lessons:  # the lesson is kept already: never ask for it again; block the command if it still can't start
            new = [r for r in lessons if not checks.command_matches(r["block_commands"], command)]
            if new and CANNOT_START.search(out):
                for r in new:
                    r["block_commands"] += [c for c in r["fails"] if checks.command_matches([c], command)]
                ledger.save(root, data)
                answer = context(event, KEEPS_FAILING_TEXT % (PLUGIN, "\n".join(ledger.rule_line(r) for r in new)))
        else:
            if strong:
                s["failed_at"] = time.time()  # only the time: never the command or its output
            answer = context(event, FAIL_TEXT % PLUGIN)

    elif event == "Stop" and not payload.get("stop_hook_active") and not s.get("stop_asked"):
        reasons = []  # one Stop block per session at most: each costs the person a turn
        if "stale" in s and not s.get("stale_partial"):
            new = [f for f in cli.stale(root, data) if stale_key(f) not in s["stale"]]
            if new:
                s["stale"] += [stale_key(f) for f in new]
                reasons.append(STALE_STOP_TEXT % (PLUGIN, stale_list(new)))
        if s.get("cue_at", 0) > state.get("last_add", 0):
            reasons.append(STOP_TEXT)
        if s.get("failed_at", 0) > state.get("last_add", 0):
            reasons.append(FAIL_STOP_TEXT)
        if reasons:
            s["stop_asked"] = True
            answer = {"decision": "block", "reason": "\n\n".join(reasons)}

    if json.dumps(state, sort_keys=True) != before:
        ledger.save_state(root, state)
    return answer


def redacted(answer, root):
    """What the plugin tells Claude is redacted too: it lands in the session transcript. The text values only,
    before serializing: redacting the JSON itself could eat an escaping backslash and lose the whole answer."""
    env = redact.env_values(root)
    for part in [answer] + [v for v in answer.values() if isinstance(v, dict)]:
        for key in ("additionalContext", "permissionDecisionReason", "reason"):
            if isinstance(part.get(key), str):
                part[key] = redact.redact(part[key], env)
    return answer


def main(argv):
    try:
        payload = json.load(sys.stdin)
        start = os.environ.get("CLAUDE_PROJECT_DIR") or payload.get("cwd") or os.getcwd()
        root = start if os.environ.get("CLAUDE_PROJECT_DIR") else ledger.find_root(start)
        answer = handle(argv[1], payload, root)
        if answer:
            print(json.dumps(redacted(answer, root)))
    except Exception:
        pass  # fail open: the session must never break because of this plugin
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
