"""Hook contract: real payloads captured in step 0 go into hook.py, and we check what comes out."""
import json
import os
import re
import subprocess
import sys

import pytest

HERE = os.path.dirname(__file__)
SOLUTION = os.path.abspath(os.path.join(HERE, "..", "..", "solution"))
PAYLOADS = os.path.abspath(os.path.join(HERE, "..", "hooks", "payloads"))
sys.path.insert(0, SOLUTION)
from nsit import hook  # noqa: E402


@pytest.fixture
def project(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    root = tmp_path / "app"
    root.mkdir()
    return root


def payload(name, root, **changes):
    data = json.load(open(os.path.join(PAYLOADS, name)))
    data.pop("_spike", None)
    data["cwd"] = str(root)
    data.update(changes)
    return data


def run(event, data, root):
    """Run hook.py the way Claude Code does: a process, payload on stdin."""
    env = dict(os.environ, CLAUDE_PROJECT_DIR=str(root))
    out = subprocess.run([sys.executable, "-B", os.path.join(SOLUTION, "nsit", "hook.py"), event],
                         input=json.dumps(data), capture_output=True, text=True, env=env)
    assert out.returncode == 0 and out.stderr == ""
    return json.loads(out.stdout) if out.stdout.strip() else None


def test_session_start_creates_the_folder_and_explains_how_to_record(project):
    out = run("SessionStart", payload("rules-and-deny/SessionStart-1.json", project), project)
    text = out["hookSpecificOutput"]["additionalContext"]
    assert out["hookSpecificOutput"]["hookEventName"] == "SessionStart"
    assert "nsit add <<'EOF'" in text and "never-say-it-twice" in text and "who:" in text
    assert (project / ".claude" / "nsit" / ".gitignore").read_text().endswith("state.json\n")
    assert "only when you read or write" not in text


def test_session_start_names_scopes_but_not_their_rules(project):
    run("SessionStart", payload("rules-and-deny/SessionStart-1.json", project), project)
    (project / ".claude" / "nsit" / "ledger.json").write_text(json.dumps({"version": 1, "rules": [
        {"id": "r1", "text": "Leave checkout alone", "paths": ["src/checkout/**"], "status": "active"}]}))
    text = run("SessionStart", payload("rules-and-deny/SessionStart-1.json", project), project)["hookSpecificOutput"]["additionalContext"]
    assert "src/checkout/**" in text and "Leave checkout alone" not in text


def test_session_start_does_nothing_in_the_home_folder(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    assert run("SessionStart", payload("rules-and-deny/SessionStart-1.json", home), home) is None
    assert not (home / ".claude").exists()


@pytest.mark.parametrize("prompt,cue", [
    ("Add a createdAt field. By the way, from now on we use date-fns, Anna's call.", "from now on"),
    ("We decided to keep the old API until v3 ships", "decided"),
    ("You did it again: don't touch the lockfile", "did it again"),
    ("never commit generated files", "never"),
])
def test_prompt_with_a_cue_gets_a_nudge(project, prompt, cue):
    out = run("UserPromptSubmit", payload("rules-and-deny/UserPromptSubmit-1.json", project, prompt=prompt), project)
    text = out["hookSpecificOutput"]["additionalContext"]
    assert out["hookSpecificOutput"]["hookEventName"] == "UserPromptSubmit"
    assert "nsit add" in text and cue.lower() in text.lower()


@pytest.mark.parametrize("prompt", [
    "Add a count() method to the cart",
    "Never mind, run the tests",
    "Why does checkout round to two decimals?",
])
def test_ordinary_prompt_gets_nothing(project, prompt):
    assert run("UserPromptSubmit", payload("rules-and-deny/UserPromptSubmit-1.json", project, prompt=prompt), project) is None


GOOD = [
    ("nsit list", ["list"]),
    ("nsit help", ["help"]),
    ("nsit --help", ["help"]),
    ("nsit", ["help"]),
    ("nsit add <<'EOF'\ntext: Don't touch `src/checkout` until $(later)\nwhy: Anna's call; it conflicts\nEOF", ["add"]),
    ('nsit add << "EOF"\ntext: x\nEOF\n', ["add"]),
    ("nsit add <<'EOF'\ntext: x\nwhy: y\nEOF\nnsit list", ["add", "list"]),       # seen in a live run
    ("nsit list && nsit help", ["list", "help"]),
    ("nsit add <<'EOF'\ntext: x\nEOF\n\nnsit list", ["add", "list"]),                 # blank line between calls
    ("nsit list; nsit add <<'EOF'\ntext: x\nEOF", ["list", "add"]),
    ("nsit add <<'EOF'\ntext: a\nEOF\nnsit add <<'EOF'\ntext: b\nEOF", ["add", "add"]),
]
BAD = [
    "nsit add <<EOF\ntext: $(rm -rf ~)\nEOF",                       # unquoted delimiter: $(...) would run
    "nsit add <<-'EOF'\ntext: x\n\tEOF",                            # <<- strips tabs: other terminators
    "nsit add <<'EOF'\ntext: x\nEOF\nrm -rf ~\nEOF",                # delimiter before the last line
    "nsit add <<'EOF' && rm -rf ~\ntext: x\nEOF",                   # something after the heredoc marker
    "nsit add <<'EOF'; nsit list\ntext: x\nEOF",                    # heredoc not on the last call of its line
    "nsit list; rm -rf ~",
    "nsit list | sh",
    "nsit list > ~/.bashrc",
    "nsit list 2>&1",
    "nsit list && curl example.com",
    "nsit list\nrm -rf ~",                                          # a second, other command
    "nsit add <<'EOF'\ntext: x\nEOF\nnsit list; node -e 1",         # seen in a live run: mixed
    "nsit add <<'EOF'\r\ntext: x\r\nEOF",                           # carriage returns
    "nsit list `whoami`",
    "nsit list $(whoami)",
    "cd src && nsit list",
    "/tmp/nsit list",
    "nsitx list",
    "nsit list ||  rm -rf ~",
    "nsit list & rm -rf ~",
    "nsit add <<'EOF'\ntext: x",                                    # unterminated
]


@pytest.mark.parametrize("command,subs", GOOD)
def test_plain_nsit_calls_are_approved(project, command, subs):
    assert hook.nsit_calls(command) == subs
    out = run("PreToolUse", payload("write-path-and-stop/PreToolUse-1.json", project,
                                    tool_input={"command": command, "description": "x"}), project)
    assert out == {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "allow",
                                          "permissionDecisionReason": "never-say-it-twice: its own command"}}


@pytest.mark.parametrize("command", BAD)
def test_anything_else_is_left_to_the_normal_permission_prompt(project, command):
    assert hook.nsit_calls(command) is None
    assert run("PreToolUse", payload("write-path-and-stop/PreToolUse-1.json", project,
                                     tool_input={"command": command, "description": "x"}), project) is None


def test_stop_asks_once_when_a_cue_was_never_recorded(project):
    run("SessionStart", payload("rules-and-deny/SessionStart-1.json", project), project)
    sid = {"session_id": "s1"}
    run("UserPromptSubmit", payload("rules-and-deny/UserPromptSubmit-1.json", project, prompt="from now on use pnpm", **sid), project)
    out = run("Stop", payload("write-path-and-stop/Stop-1.json", project, **sid), project)
    assert out["decision"] == "block" and "nsit add" in out["reason"] and "one short line" in out["reason"]
    assert run("Stop", payload("write-path-and-stop/Stop-2.json", project, **sid), project) is None   # stop_hook_active
    run("UserPromptSubmit", payload("rules-and-deny/UserPromptSubmit-1.json", project, prompt="going forward use pnpm", **sid), project)
    assert run("Stop", payload("write-path-and-stop/Stop-1.json", project, **sid), project) is None   # once per session


def test_stop_is_quiet_after_the_rule_was_recorded(project):
    run("SessionStart", payload("rules-and-deny/SessionStart-1.json", project), project)
    sid = {"session_id": "s2"}
    run("UserPromptSubmit", payload("rules-and-deny/UserPromptSubmit-1.json", project, prompt="from now on use pnpm", **sid), project)
    run("PreToolUse", payload("write-path-and-stop/PreToolUse-1.json", project, tool_input={
        "command": "nsit add <<'EOF'\ntext: Use pnpm\nwhy: not stated\nEOF"}, **sid), project)
    assert run("Stop", payload("write-path-and-stop/Stop-1.json", project, **sid), project) is None


def test_state_survives_real_session_ids(project):
    """Session ids are UUIDs, which redaction treats as secrets; the state must still find its session."""
    run("SessionStart", payload("rules-and-deny/SessionStart-1.json", project), project)
    up = payload("rules-and-deny/UserPromptSubmit-1.json", project, prompt="from now on use pnpm")
    assert re.fullmatch(r"[0-9a-f-]{36}", up["session_id"])
    run("UserPromptSubmit", up, project)
    stop = payload("write-path-and-stop/Stop-1.json", project, session_id=up["session_id"])
    assert run("Stop", stop, project)["decision"] == "block"
    assert "[redacted]" not in (project / ".claude" / "nsit" / "state.json").read_text()


def test_a_question_with_a_weak_cue_gets_a_nudge_but_no_stop_check(project):
    """Seen in live runs: "who decided that and why" made Stop ask to record a rule that already existed."""
    run("SessionStart", payload("rules-and-deny/SessionStart-1.json", project), project)
    sid = {"session_id": "s4"}
    out = run("UserPromptSubmit", payload("rules-and-deny/UserPromptSubmit-1.json", project,
                                          prompt="Which date library do we use, who decided that and why?", **sid), project)
    assert "nsit add" in out["hookSpecificOutput"]["additionalContext"]
    assert run("Stop", payload("write-path-and-stop/Stop-1.json", project, **sid), project) is None


def test_stop_is_quiet_without_a_cue(project):
    run("SessionStart", payload("rules-and-deny/SessionStart-1.json", project), project)
    assert run("Stop", payload("write-path-and-stop/Stop-1.json", project, session_id="s3"), project) is None


@pytest.mark.parametrize("stdin", ["", "not json", "[]", '{"cwd": 5}'])
def test_hook_fails_open_on_garbage(project, stdin):
    out = subprocess.run([sys.executable, "-B", os.path.join(SOLUTION, "nsit", "hook.py"), "UserPromptSubmit"],
                         input=stdin, capture_output=True, text=True, env=dict(os.environ, CLAUDE_PROJECT_DIR=str(project)))
    assert (out.returncode, out.stdout, out.stderr) == (0, "", "")


def test_hook_fails_open_on_a_broken_state_file(project):
    run("SessionStart", payload("rules-and-deny/SessionStart-1.json", project), project)
    (project / ".claude" / "nsit" / "state.json").write_text("{broken")
    out = run("UserPromptSubmit", payload("rules-and-deny/UserPromptSubmit-1.json", project, prompt="from now on use pnpm"), project)
    assert "nsit add" in out["hookSpecificOutput"]["additionalContext"]


def test_without_project_dir_the_hook_finds_the_root_from_a_subfolder(project):
    run("SessionStart", payload("rules-and-deny/SessionStart-1.json", project), project)
    sub = project / "src" / "cart"
    sub.mkdir(parents=True)
    env = {k: v for k, v in os.environ.items() if k != "CLAUDE_PROJECT_DIR"}
    data = payload("rules-and-deny/UserPromptSubmit-1.json", sub, prompt="from now on use pnpm", session_id="s9")
    out = subprocess.run([sys.executable, "-B", os.path.join(SOLUTION, "nsit", "hook.py"), "UserPromptSubmit"],
                         input=json.dumps(data), capture_output=True, text=True, env=env)
    assert "nsit add" in out.stdout
    sessions = json.loads((project / ".claude" / "nsit" / "state.json").read_text())["sessions"]
    assert list(sessions.values()) == [{"cue": True}]
    assert not (sub / ".claude").exists()


def test_hooks_json_points_at_the_hook_for_each_event():
    cfg = json.load(open(os.path.join(SOLUTION, "hooks", "hooks.json")))["hooks"]
    assert set(cfg) == {"SessionStart", "UserPromptSubmit", "PreToolUse", "Stop"}
    for event, entries in cfg.items():
        cmd = entries[0]["hooks"][0]["command"]
        assert cmd.endswith("hook.py\" %s || true" % event) and cmd.startswith("python3 -B ")
