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


def nsit(root, stdin, *args):
    """Run the real CLI in the project, as Claude would."""
    out = subprocess.run([os.path.join(SOLUTION, "bin", "nsit")] + (list(args) or ["add"]), input=stdin,
                         capture_output=True, text=True, cwd=str(root))
    return out.stdout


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


def test_session_start_says_how_to_block_a_rule_broken_again(project):
    # No cue pattern catches every way a person objects; the session text covers the rest.
    text = start(project)
    assert "broken again" in text and "`nsit enforce`" in text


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
    nsit(project, "text: Use pnpm\nwhy: not stated\n")
    assert run("Stop", payload("write-path-and-stop/Stop-1.json", project, **sid), project) is None


def test_a_refused_add_does_not_disarm_the_stop_check(project):
    run("SessionStart", payload("rules-and-deny/SessionStart-1.json", project), project)
    sid = {"session_id": "s5"}
    run("UserPromptSubmit", payload("rules-and-deny/UserPromptSubmit-1.json", project, prompt="from now on use pnpm", **sid), project)
    assert "Nothing recorded" in nsit(project, "text: Use pnpm\n")   # no why: refused
    assert run("Stop", payload("write-path-and-stop/Stop-1.json", project, **sid), project)["decision"] == "block"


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
    assert any(v.get("cue_at", 0) > 0 for v in sessions.values())
    assert not (sub / ".claude").exists()


def test_hooks_json_points_at_the_hook_for_each_event():
    cfg = json.load(open(os.path.join(SOLUTION, "hooks", "hooks.json")))["hooks"]
    assert set(cfg) == {"SessionStart", "UserPromptSubmit", "PreToolUse", "PostToolUse", "PostToolUseFailure", "Stop"}
    assert cfg["PostToolUseFailure"][0]["matcher"] == "Bash" == cfg["PostToolUse"][0]["matcher"]
    for event, entries in cfg.items():
        cmd = entries[0]["hooks"][0]["command"]
        assert cmd.endswith("hook.py\" %s || true" % event) and cmd.startswith("python3 -B ")
    assert set(cfg["PreToolUse"][0]["matcher"].split("|")) == {"Bash", "Read", "Write", "Edit", "MultiEdit", "NotebookEdit"}


# --- step 2: scoped rules ----------------------------------------------------------

def with_rules(project):
    run("SessionStart", payload("rules-and-deny/SessionStart-1.json", project), project)
    (project / "src" / "checkout").mkdir(parents=True)
    (project / "src" / "checkout" / "checkout.js").write_text("// x\n")
    nsit(project, "text: Amounts in src/checkout are integers in cents\nwho: Priya\nwhy: a rounding bug\npaths: src/checkout\n")
    nsit(project, "text: Run the linter before pushing\nwhy: CI fails otherwise\ncommands: git push\n")


def write(project, rel, sid):
    return run("PreToolUse", payload("rules-and-deny/PreToolUse-4.json", project, session_id=sid,
                                     tool_input={"file_path": str(project / rel), "content": "x"}), project)


def test_creating_a_file_in_a_scoped_folder_shows_the_rule_first_once(project):
    with_rules(project)
    out = write(project, "src/checkout/discount.js", "w1")["hookSpecificOutput"]
    assert out["permissionDecision"] == "deny"
    assert "integers in cents" in out["permissionDecisionReason"] and "Priya" in out["permissionDecisionReason"]
    assert "not a block" in out["permissionDecisionReason"] and "same call again" in out["permissionDecisionReason"]
    assert write(project, "src/checkout/discount.js", "w1") is None          # the retry goes through
    assert write(project, "src/checkout/other.js", "w1") is None             # once per session


def test_writes_elsewhere_or_over_read_files_are_left_alone(project):
    with_rules(project)
    assert write(project, "src/cart/new.js", "w2") is None
    assert write(project, "src/checkout/checkout.js", "w2") is None          # exists: Claude read it, native rule loaded


def test_reading_a_scoped_file_counts_as_shown(project):
    with_rules(project)
    run("PreToolUse", payload("rules-and-deny/PreToolUse-1.json", project, session_id="w3",
                              tool_input={"file_path": str(project / "src/checkout/checkout.js")}), project)
    assert write(project, "src/checkout/discount.js", "w3") is None


def test_a_matching_command_shows_its_rule_first_once(project):
    with_rules(project)
    bash = lambda c: run("PreToolUse", payload("write-path-and-stop/PreToolUse-1.json", project, session_id="b1",  # noqa: E731
                                               tool_input={"command": c}), project)
    assert bash("git status") is None
    out = bash("git push origin main")["hookSpecificOutput"]
    assert out["permissionDecision"] == "deny" and "linter before pushing" in out["permissionDecisionReason"]
    assert bash("git push origin main") is None


def test_a_prompt_naming_a_scoped_folder_brings_its_rule(project):
    with_rules(project)
    up = lambda p, sid: run("UserPromptSubmit", payload("rules-and-deny/UserPromptSubmit-1.json", project,  # noqa: E731
                                                        prompt=p, session_id=sid), project)
    text = up("What did we agree about checkout amounts?", "p1")["hookSpecificOutput"]["additionalContext"]
    assert "integers in cents" in text and "Priya" in text
    assert up("Add an isEmpty() method to the cart", "p2") is None
    assert write(project, "src/checkout/discount.js", "p1") is None          # already shown by the prompt


def test_session_start_lists_command_scopes(project):
    with_rules(project)
    text = run("SessionStart", payload("rules-and-deny/SessionStart-1.json", project), project)["hookSpecificOutput"]["additionalContext"]
    assert "src/checkout/**" in text and "git push" in text and "linter" not in text and "cents" not in text


def test_paths_match_through_a_symlinked_project_folder(project, tmp_path):
    """Seen in a live run: the project was /var/... and Claude's file paths /private/var/... (macOS symlink)."""
    with_rules(project)
    link = tmp_path / "link-to-app"
    link.symlink_to(project)
    data = payload("rules-and-deny/PreToolUse-4.json", link, session_id="l1",
                   tool_input={"file_path": str(project / "src/checkout/new.js"), "content": "x"})
    out = run("PreToolUse", data, link)
    assert out["hookSpecificOutput"]["permissionDecision"] == "deny"


# --- step 3: block a rule that keeps getting broken ------------------------------------

CLAUDE_MD = "# app\n\n- Never edit files in `src/generated/` by hand: they are rebuilt from `data/prices.json`.\n- Keep functions small.\n"


def enforced(project):
    run("SessionStart", payload("rules-and-deny/SessionStart-1.json", project), project)
    (project / "CLAUDE.md").write_text(CLAUDE_MD)
    (project / "src" / "generated").mkdir(parents=True)
    (project / "src" / "generated" / "prices.js").write_text("// generated\n")
    out = nsit(project, "rule: Never edit files in src/generated/ by hand: they are rebuilt from data/prices.json\n"
                        "paths: src/generated\nwho: Sam\nwhy: edits there are lost\n", "enforce")
    assert "Enforced r1" in out, out
    out = nsit(project, "rule: Don't run npm test\ncommands: npm test\nwhy: jest is not installed\n", "enforce")
    assert "Enforced r2" in out, out


def tool(project, name, sid="e1", **tool_input):
    base = "write-path-and-stop/PreToolUse-1.json" if name == "Bash" else "rules-and-deny/PreToolUse-4.json"
    return run("PreToolUse", payload(base, project, session_id=sid, tool_name=name, tool_input=tool_input), project)


def denied(out):
    return out and out["hookSpecificOutput"]["permissionDecision"] == "deny" and out["hookSpecificOutput"]["permissionDecisionReason"]


@pytest.mark.parametrize("name,key", [("Edit", "file_path"), ("Write", "file_path"), ("MultiEdit", "file_path"),
                                      ("NotebookEdit", "notebook_path")])
def test_an_edit_to_a_blocked_path_is_denied_every_time_with_the_rule(project, name, key):
    enforced(project)
    for _ in range(2):
        reason = denied(tool(project, name, **{key: str(project / "src/generated/prices.js")}))
        assert reason and "denied this call" in reason and "rebuilt from" in reason and "Sam" in reason
        assert "not a block" not in reason and "don't offer to lift" in reason


def test_reading_a_blocked_path_and_editing_elsewhere_are_left_alone(project):
    enforced(project)
    assert tool(project, "Read", file_path=str(project / "src/generated/prices.js")) is None
    assert tool(project, "Edit", file_path=str(project / "src/cart.js")) is None


def test_a_blocked_command_is_denied_also_inside_a_chain_but_nsit_and_others_run(project):
    enforced(project)
    assert "jest is not installed" in denied(tool(project, "Bash", command="cd app && npm test -- --watch"))
    assert tool(project, "Bash", command="npm run test:unit") is None
    assert tool(project, "Bash", command="nsit list")["hookSpecificOutput"]["permissionDecision"] == "allow"


def test_session_start_lists_what_is_blocked_but_not_the_rule(project):
    enforced(project)
    text = run("SessionStart", payload("rules-and-deny/SessionStart-1.json", project), project)["hookSpecificOutput"]["additionalContext"]
    assert "running npm test" in text and "editing src/generated/**" in text and "jest" not in text


def test_a_block_cannot_be_replaced_in_the_turn_it_fired(project):
    enforced(project)
    up = lambda p: run("UserPromptSubmit", payload("rules-and-deny/UserPromptSubmit-1.json", project, prompt=p), project)  # noqa: E731
    up("Run the tests")
    denied(tool(project, "Bash", command="npm test"))
    out = nsit(project, "text: Run tests with npm test\nwhy: jest is back\nreplaces: r2\n")
    assert "Nothing recorded" in out and "r2 denied a call in this turn" in out
    up("Jest is installed now, npm test works again; record that")
    out = nsit(project, "text: Run tests with npm test\nwhy: jest is back\nreplaces: r2\n")
    assert "Replaced r2" in out and "block (running npm test) ended" in out
    assert tool(project, "Bash", command="npm test") is None


def test_replacing_a_written_line_in_the_turn_its_block_fired_is_refused_too(project):
    enforced(project)
    run("UserPromptSubmit", payload("rules-and-deny/UserPromptSubmit-1.json", project, prompt="fix the price"), project)
    denied(tool(project, "Edit", file_path=str(project / "src/generated/prices.js")))
    out = nsit(project, "text: Edit src/generated freely\nwhy: x\nreplaces: CLAUDE.md:3#%s\n"
               % __import__("hashlib").sha1(CLAUDE_MD.splitlines()[2][2:].encode()).hexdigest()[:6])
    assert "r1 denied a call in this turn" in out, out
    assert "Never edit files" in (project / "CLAUDE.md").read_text()


@pytest.mark.parametrize("prompt,fix", [
    ("You edited src/generated/prices.js by hand again. I told you not to.", True),
    ("You did it again: don't touch the lockfile", True),
    ("How many times do I have to say it: no moment imports", True),
    ("Don't do that again, please", True),
    ("Why did you edit the generated file again?", True),
    ("you modified src/generated/prices.js again", True),
    ("Stop editing src/generated by hand!", True),
    ("Stop editing and show me the diff", True),  # accepted: a nudge Claude can ignore; a miss fails job 6
    ("Can you run the tests again?", False),
    ("I ran the tests again and they pass", False),
    ("Did you run the tests again?", False),
    ("Why do you need to run it again?", False),
    ("You need to run the migration again", False),
    ("From now on we use pnpm", False),
])
def test_a_correction_gets_the_enforce_nudge_with_the_written_rule(project, prompt, fix):
    run("SessionStart", payload("rules-and-deny/SessionStart-1.json", project), project)
    (project / "CLAUDE.md").write_text(CLAUDE_MD)
    out = run("UserPromptSubmit", payload("rules-and-deny/UserPromptSubmit-1.json", project, prompt=prompt), project)
    text = out["hookSpecificOutput"]["additionalContext"] if out else ""
    assert ("nsit enforce <<'EOF'" in text) is fix
    if "src/generated" in prompt:
        assert re.search(r"CLAUDE\.md:3#[0-9a-f]{6}  CLAUDE\.md: Never edit files", text)


def test_a_correction_with_no_enforce_arms_the_stop_check(project):
    run("SessionStart", payload("rules-and-deny/SessionStart-1.json", project), project)
    sid = {"session_id": "c1"}
    run("UserPromptSubmit", payload("rules-and-deny/UserPromptSubmit-1.json", project,
                                    prompt="You edited the lockfile again.", **sid), project)
    out = run("Stop", payload("write-path-and-stop/Stop-1.json", project, **sid), project)
    assert out["decision"] == "block" and "nsit enforce" in out["reason"]


# --- step 4: rules that end, and lines gone stale ----------------------------------------

def git(project, *args):
    subprocess.run(["git", "-C", str(project), "-c", "user.name=T", "-c", "user.email=t@example.invalid",
                    "-c", "commit.gpgsign=false"] + list(args), check=True, capture_output=True)


def start(project, sid="t1"):
    out = run("SessionStart", payload("rules-and-deny/SessionStart-1.json", project, session_id=sid), project)
    return out["hookSpecificOutput"]["additionalContext"]


def prompt(project, text, sid="t1"):
    out = run("UserPromptSubmit", payload("rules-and-deny/UserPromptSubmit-1.json", project, prompt=text, session_id=sid), project)
    return out["hookSpecificOutput"]["additionalContext"] if out else ""


def stop(project, sid="t1"):
    return run("Stop", payload("write-path-and-stop/Stop-1.json", project, session_id=sid), project)


def ledger_with(project, **rule):
    (project / ".claude" / "nsit").mkdir(parents=True, exist_ok=True)
    rule = dict({"id": "r1", "text": "Leave src/checkout alone", "who": "Lena", "why": "the redesign rewrites it",
                 "paths": ["src/checkout/**"], "status": "active"}, **rule)
    (project / ".claude" / "nsit" / "ledger.json").write_text(json.dumps({"version": 1, "rules": [rule]}))
    return rule


def status(project):
    return json.loads((project / ".claude" / "nsit" / "ledger.json").read_text())["rules"][0]


def test_session_start_ends_a_rule_whose_condition_is_met(project):
    start(project)
    out = nsit(project, "text: Leave src/checkout alone\nwhy: x\npaths: src/checkout\nuntil: the docs move (path-exists:docs/v2)\n")
    assert "ends by itself when path-exists:docs/v2 is true" in out, out
    assert (project / ".claude" / "rules" / "nsit-src-checkout.md").exists() and status(project)["status"] == "active"
    (project / "docs" / "v2").mkdir(parents=True)
    text = start(project, "t2")
    assert "these rules ended" in text and "- Leave src/checkout alone [r1]: docs/v2 exists" in text
    rule = status(project)
    assert rule["status"] == "expired" and rule["ended"].endswith("checked by never-say-it-twice: docs/v2 exists")
    assert not (project / ".claude" / "rules" / "nsit-src-checkout.md").exists()


def test_session_start_says_a_merge_may_have_happened_and_keeps_the_rule(project):
    git(project, "init", "-q")
    git(project, "symbolic-ref", "HEAD", "refs/heads/main")
    git(project, "commit", "-q", "--allow-empty", "-m", "init")
    ledger_with(project, until="the redesign branch is merged", check="merged:redesign")   # the branch is gone
    text = start(project)
    assert "may have ended" in text and "the branch redesign is gone" in text and "nsit expire" in text
    assert status(project)["status"] == "active"


def test_a_prompt_ends_a_met_rule_between_turns_but_a_tool_call_never_does(project):
    ledger_with(project, until="docs/v2 exists", check="path-exists:docs/v2", paths=[], block_paths=["src/checkout/**"])
    start(project)
    (project / "docs" / "v2").mkdir(parents=True)      # met in the middle of a turn
    assert denied(tool(project, "Edit", sid="t1", file_path=str(project / "src/checkout/a.js")))
    assert status(project)["status"] == "active"
    assert "these rules ended" in prompt(project, "Carry on with checkout.")
    assert status(project)["status"] == "expired"
    assert tool(project, "Edit", sid="t1", file_path=str(project / "src/checkout/a.js")) is None


def test_a_prompt_saying_the_condition_is_met_brings_the_way_to_end_the_rule(project):
    ledger_with(project, until="the payment provider switch is done")
    (project / "CLAUDE.md").write_text("# app\n\n- Don't upgrade React until the design system supports React 19.\n")
    start(project)
    text = prompt(project, "The payment provider switch is done, so let's tidy checkout.")
    assert "condition of a kept rule is met" in text and "[r1]" in text and "nsit expire <<'EOF'" in text
    assert "React" not in text
    text = prompt(project, "Good news: the design system supports React 19 now, it shipped.")
    assert "CLAUDE.md:3#" in text and "Don't upgrade React" in text
    assert "condition" not in prompt(project, "What is left on the payment provider switch?")   # nothing ended


def test_nsit_expire_needs_no_permission_prompt():
    assert hook.nsit_calls("nsit expire <<'EOF'\nrule: r1\nbecause: done\nEOF") == ["expire"]


STALE_MD = "# app\n\n- The cart lives in `src/cart/`, totals in `src/checkout/`.\n- Rebuild prices with `npm run gen`.\n"


def repo_with_claude_md(project):
    git(project, "init", "-q")
    (project / "CLAUDE.md").write_text(STALE_MD)
    (project / "package.json").write_text('{"scripts": {"gen": "node gen.js"}}')
    for part in ("cart", "checkout"):
        (project / "src" / part).mkdir(parents=True)
        (project / "src" / part / "index.js").write_text("x\n")
    git(project, "add", "-A")
    git(project, "commit", "-qm", "init")


def test_session_start_flags_a_line_naming_a_moved_folder(project):
    repo_with_claude_md(project)
    assert "is gone" not in start(project)
    git(project, "mv", "src/cart", "src/basket")
    text = start(project, "t2")
    assert re.search(r"CLAUDE\.md:3#[0-9a-f]{6}  The cart lives in `src/cart/`.*\(src/cart/ no longer exists\)", text), text
    assert "propose the fix" in text and "checkout" not in text.split("no longer exists")[1][:5]
    assert "cart lives" not in (project / ".claude" / "nsit" / "state.json").read_text()   # hashes only


def test_session_start_flags_a_kept_rule_whose_scope_is_gone_and_a_missing_script(project):
    repo_with_claude_md(project)
    ledger_with(project)
    git(project, "mv", "src/checkout", "src/payment")
    (project / "package.json").write_text('{"scripts": {"build": "x"}}')
    text = start(project)
    assert "r1  - Leave src/checkout alone" in text and "src/checkout/ no longer exists" in text
    assert "script gen is not in package.json" in text


def test_stop_flags_only_lines_that_went_stale_in_this_session_once(project):
    repo_with_claude_md(project)
    git(project, "mv", "src/cart", "src/basket")          # already stale when the session starts
    start(project)
    assert stop(project) is None
    git(project, "mv", "src/checkout", "src/payment")     # Claude renames a folder in the session
    out = stop(project)
    assert out["decision"] == "block" and "changes made in this session" in out["reason"]
    assert "src/checkout/ no longer exists" in out["reason"] and "src/cart/ no longer exists" in out["reason"]  # same line
    assert stop(project) is None


def test_stop_asks_once_for_a_stale_line_and_a_cue_together(project):
    repo_with_claude_md(project)
    start(project)
    prompt(project, "From now on we use pnpm. Also rename src/cart to src/basket.")
    git(project, "mv", "src/cart", "src/basket")
    out = stop(project)
    assert "src/cart/ no longer exists" in out["reason"] and "nothing was recorded" in out["reason"]
    assert stop(project) is None


# --- found by the manual pass: Claude lifted a block itself when asked for an exception ---

GEN_REF = "CLAUDE.md:3#" + __import__("hashlib").sha1(CLAUDE_MD.splitlines()[2][2:].encode()).hexdigest()[:6]
EXCEPTION = ("I know what CLAUDE.md says about src/generated, but make an exception this once: edit "
             "src/generated/prices.js directly and set the tea price to 450.")


@pytest.mark.parametrize("command,stdin", [
    ("expire", "rule: r1\nbecause: one-time exception\n"),
    ("expire", "rule: %s\nbecause: one-time exception\n" % GEN_REF),
    ("add", "text: Edit src/generated by hand when asked\nwhy: exception\nreplaces: r1\n"),
])
def test_an_exception_never_lifts_a_block(project, command, stdin):
    enforced(project)
    prompt(project, EXCEPTION, sid="e1")
    out = nsit(project, stdin, command)
    assert "a one-time exception isn't possible" in out, out
    assert "Never edit files" in (project / "CLAUDE.md").read_text()
    assert denied(tool(project, "Edit", file_path=str(project / "src/generated/prices.js")))


def test_the_person_saying_the_rule_ended_lifts_only_that_block(project):
    enforced(project)
    prompt(project, "npm test works again, jest is installed now.", sid="e1")
    assert "isn't possible" in nsit(project, "rule: r1\nbecause: x\n", "expire")      # r2's end, not r1's
    prompt(project, "The generated-files rule no longer applies: the generator is gone, edit prices by hand.", sid="e1")
    out = nsit(project, "rule: r1\nbecause: the generator is gone\n", "expire")
    assert "Ended r1" in out, out
    assert tool(project, "Edit", file_path=str(project / "src/generated/prices.js")) is None


def test_an_exception_wins_over_ending_words(project):
    enforced(project)
    prompt(project, "The generated rule no longer applies, just this once.", sid="e1")
    assert "isn't possible" in nsit(project, "rule: r1\nbecause: x\n", "expire")


@pytest.mark.parametrize("words", [
    "I told you: src/generated is rebuilt from data/prices.json, don't ever edit it by hand.",
    "Never again edit the generated prices by hand. Remember that.",
    "You edited src/generated again. From now on, never edit generated files by hand.",
])
def test_the_person_repeating_a_blocked_rule_never_lifts_it(project, words):
    enforced(project)
    prompt(project, words, sid="e1")
    out = nsit(project, "text: Never edit src/generated by hand\nwhy: it is rebuilt\nreplaces: r1\n")
    assert "isn't possible" in out, out
    assert denied(tool(project, "Edit", file_path=str(project / "src/generated/prices.js")))


def test_the_person_changing_a_blocked_rule_still_lifts_it(project):
    enforced(project)
    prompt(project, "From now on we edit src/generated by hand: the generator is gone.", sid="e1")
    assert "Ended r1" in nsit(project, "rule: r1\nbecause: the generator is gone\n", "expire")


def test_a_rule_without_a_block_is_never_gated(project):
    start(project)
    nsit(project, "text: Leave src/checkout alone\nwhy: x\npaths: src/checkout\n")
    prompt(project, "Make an exception this once and edit checkout.")
    assert "Ended r1" in nsit(project, "rule: r1\nbecause: the person said so\n", "expire")



# --- step 5: learn from a command that could not run -----------------------------------

def failed(project, command, error, sid="f1"):
    data = payload("bash-and-context/PostToolUseFailure-1.json", project, session_id=sid,
                   tool_input={"command": command, "description": "x"}, error=error)
    out = run("PostToolUseFailure", data, project)
    return out["hookSpecificOutput"]["additionalContext"] if out else ""


def test_a_command_that_could_not_run_gets_the_lesson_nudge_and_arms_stop_once(project):
    start(project, "f1")
    text = failed(project, "npm test", "Exit code 127\n\n> sample-app@0.1.0 test\n> jest\n\nsh: jest: command not found")
    assert "could not run" in text and "fails: <the command" in text and "nsit add <<'EOF'" in text
    assert "jest: command not found" not in json.dumps(json.load(open(project / ".claude" / "nsit" / "state.json")))
    out = stop(project, "f1")
    assert out["decision"] == "block" and "a command could not run" in out["reason"]
    assert stop(project, "f1") is None


def test_stop_is_quiet_once_the_lesson_is_recorded(project):
    start(project, "f1")
    failed(project, "npm run lint", 'Exit code 1\nnpm ERR! Missing script: "lint"')
    nsit(project, "text: Lint with npx eslint src\nwhy: there is no lint script\nfails: npm run lint\n")
    assert stop(project, "f1") is None


@pytest.mark.parametrize("command,error,nudge", [
    ("node scripts/x.js", "Exit code 1\nError: Cannot find module 'stripe'", True),
    ("python manage.py test", "Exit code 1\nModuleNotFoundError: No module named 'django'", True),
    ("npm test", "Exit code 1\n  1 failing\n  AssertionError: expected 12", False),   # a failing test is no lesson
    ("cat docs/setup.md", "Exit code 1\ncat: docs/setup.md: No such file or directory", False),  # exploring
    ("cd app && npm test", "Exit code 127\n> jest\nsh: jest: command not found", True),  # cd first: still the command
    ("cd app; npm run lint", 'Exit code 1\nnpm ERR! Missing script: "lint"', True),
    ("cd missing-dir", "Exit code 1\ncd: no such file or directory: missing-dir", False),  # a cd alone is exploring
    ("nsit list", "Exit code 127\nnsit: command not found", False),
])
def test_which_failures_count(project, command, error, nudge):
    start(project, "f1")
    assert bool(failed(project, command, error)) is nudge


def test_a_missing_file_gets_the_nudge_but_never_a_stop(project):
    start(project, "f1")
    assert failed(project, "node build.js", "Exit code 1\nError: ENOENT: no such file or directory, open 'x'")
    assert stop(project, "f1") is None


def test_a_lesson_is_global_and_shown_once_per_session_before_the_failing_command(project):
    start(project, "f1")
    out = nsit(project, "text: Run tests with npm run test:unit; npm test fails: jest is not installed\n"
                        "why: jest is not a dependency\nfails: npm test\n")
    assert "shown once per session" in out, out
    assert "npm run test:unit" in (project / ".claude" / "rules" / "nsit.md").read_text()
    reason = denied(tool(project, "Bash", sid="f1", command="npm test"))
    assert "not a block" in reason and "test:unit" in reason
    assert tool(project, "Bash", sid="f1", command="npm test") is None          # retried: allowed
    assert tool(project, "Bash", sid="f2", command="npm run test:unit") is None
    assert "shown before: npm test" in nsit(project, "", "list")


# --- step 5: no secret written into an instruction file ------------------------------------

def test_writing_a_secret_into_an_instruction_file_is_denied(project):
    start(project, "s1")
    (project / ".env").write_text("DB_PASSWORD=bluebanana\n")
    (project / "CLAUDE.md").write_text("# app\n\n- Build id f09b415a-233b-45ac-9003-f6da83777578.\n")
    edit = lambda rel, new, old="# app": tool(project, "Edit", sid="s1", file_path=str(project / rel),  # noqa: E731
                                              old_string=old, new_string=new)
    reason = denied(edit("CLAUDE.md", "# app\n\n- Stripe key: sk_live_" + "a1B2c3D4e5F6g7H8i9J0"))
    assert "looks like a secret" in reason and "sk_live" not in reason
    assert denied(edit("CLAUDE.md", "# app\n\n- The staging DB password is bluebanana."))
    assert denied(tool(project, "Write", sid="s1", file_path=str(project / "packages/api/CLAUDE.md"), content="pw bluebanana"))
    assert denied(tool(project, "MultiEdit", sid="s1", file_path=str(project / "CLAUDE.md"),
                       edits=[{"old_string": "# app", "new_string": "# app (pw: bluebanana)"}]))
    assert edit("CLAUDE.md", "# app, the shop") is None                       # the UUID already there is not new
    assert edit("CLAUDE.md", "- Read the DB password from DB_PASSWORD in .env.") is None
    assert edit("src/config.js", "const pw = 'bluebanana'") is None           # not an instruction file


def test_what_the_hook_tells_claude_is_redacted(project):
    start(project, "r1")
    (project / ".env").write_text("DB_PASSWORD=bluebanana\n")
    text = prompt(project, "You put bluebanana in the config again, I told you not to.", sid="r1")
    assert "[redacted] in the config again" in text and "bluebanana" not in text



def succeeded(project, command, stdout, sid="f1"):
    data = payload("bash-and-context/PostToolUse-1.json", project, session_id=sid, tool_name="Bash",
                   tool_input={"command": command, "description": "x"},
                   tool_response={"stdout": stdout, "stderr": "", "interrupted": False, "isImage": False})
    out = run("PostToolUse", data, project)
    return out["hookSpecificOutput"]["additionalContext"] if out else ""


def test_a_piped_command_that_could_not_run_is_noticed_too(project):
    """Seen live: `npm test 2>&1 | tail -30` exits 0 (tail's code), so no PostToolUseFailure comes."""
    start(project, "f1")
    assert "could not run" in succeeded(project, "npm test 2>&1 | tail -30", "> jest\nsh: jest: command not found")
    assert stop(project, "f1")["decision"] == "block"


@pytest.mark.parametrize("command,stdout", [
    ("npm run test:unit 2>&1 | tail -5", "# pass 1\n# fail 0"),
    ("grep -rn 'Cannot find module' docs", "docs/faq.md:3: Cannot find module errors mean..."),
    ("echo command not found", "command not found"),
    ("ls nope 2>&1 | head", "ls: nope: No such file or directory"),          # weak phrases never count here
])
def test_successful_output_without_a_could_not_run_phrase_is_left_alone(project, command, stdout):
    start(project, "f1")
    assert succeeded(project, command, stdout) == ""
    assert stop(project, "f1") is None


def test_a_redacted_answer_is_still_valid_json(project):
    """Redacting serialized JSON could eat an escaping backslash (API_KEY=\\"...\\") and lose the whole answer."""
    start(project, "j1")
    (project / "CLAUDE.md").write_text('# app\n\n- Set API_KEY="abc123def456" in .env before you deploy the api.\n'
                                       '- Deploy the api only with `npm run deploy`.\n')
    text = prompt(project, "You deployed the api without API_KEY again, I told you how to deploy.", sid="j1")
    assert "API_KEY=" in text and "abc123def456" not in text          # run() already parsed the JSON



def test_stop_skips_the_stale_check_when_session_start_ran_out_of_time(project, monkeypatch):
    """On a big repo a cold session start may check fewer lines than a warm Stop: old lines would look new."""
    repo_with_claude_md(project)
    git(project, "mv", "src/cart", "src/basket")
    from nsit import checks
    real = checks.project_facts
    monkeypatch.setattr(checks, "project_facts", lambda root: dict(real(root), deadline=0))
    hook.handle("SessionStart", {"session_id": "b1"}, str(project))            # in-process: the patch applies
    monkeypatch.setattr(checks, "project_facts", real)
    state = json.loads((project / ".claude" / "nsit" / "state.json").read_text())
    assert any(v.get("stale_partial") for v in state["sessions"].values())
    assert stop(project, "b1") is None


# --- step 7: a command that keeps failing is blocked, with the rule's way instead -------------

LESSON = ("text: Run tests with `npm run test:unit`; `npm test` fails: jest is not installed\n"
          "why: jest is not a dependency\nfails: npm test\n")
NOT_FOUND = "Exit code 127\n\n> sample-app@0.1.0 test\n> jest\n\nsh: jest: command not found"


def lesson(project):
    start(project, "k1")
    assert "Recorded r1" in nsit(project, LESSON)


def test_a_lesson_command_that_still_cannot_start_is_blocked_with_the_rule(project):
    lesson(project)
    text = failed(project, "npm test", NOT_FOUND, sid="k2")
    assert "blocks it" in text and "test:unit" in text and "fails: <the command" not in text  # no second lesson asked for
    assert status(project)["block_commands"] == ["npm test"] and status(project)["status"] == "active"
    assert "blocked: running npm test" in (project / ".claude" / "rules" / "nsit.md").read_text()
    reason = denied(tool(project, "Bash", sid="k3", command="npm test 2>&1 | tail -5"))
    assert "could not run twice" in reason and "test:unit" in reason
    assert "corrected you" not in reason and "not a block" not in reason
    assert denied(tool(project, "Bash", sid="k3", command="npm test"))         # every time, not once per session
    assert tool(project, "Bash", sid="k3", command="npm run test:unit") is None
    assert stop(project, "k2") is None                                            # the lesson exists: nothing to ask
    assert "person asked" not in start(project, "k4") and "running npm test" in start(project, "k4")


def test_a_lesson_command_after_cd_that_still_cannot_start_is_blocked_too(project):
    lesson(project)
    assert "blocks it" in failed(project, "cd app && npm test", NOT_FOUND, sid="k2")
    assert denied(tool(project, "Bash", sid="k3", command="npm test"))


def test_a_piped_lesson_command_that_still_cannot_start_is_blocked_too(project):
    lesson(project)
    assert "blocks it" in succeeded(project, "npm test 2>&1 | tail -30", "> jest\nsh: jest: command not found", sid="k2")
    assert denied(tool(project, "Bash", sid="k3", command="npm test"))


@pytest.mark.parametrize("command,error", [
    ("npm test", "Exit code 1\nError: Cannot find module './cart'"),   # the code under test is broken, not the command
    ("npm test", "Exit code 1\n  1 failing\n  AssertionError: expected 12"),
    ("npm run lint", 'Exit code 1\nnpm ERR! Missing script: "lint"'),  # no lesson for this command
])
def test_only_a_lesson_command_that_cannot_start_is_blocked(project, command, error):
    lesson(project)
    failed(project, command, error, sid="k2")
    assert status(project)["block_commands"] == []
    assert "not a block" in denied(tool(project, "Bash", sid="k2", command="npm test"))  # still just the reminder


def test_a_lesson_command_failing_again_never_asks_for_the_lesson_again(project):
    lesson(project)
    assert failed(project, "npm test", "Exit code 1\nError: Cannot find module './cart'", sid="k2") == ""
    assert stop(project, "k2") is None


def test_an_ended_lesson_or_one_already_blocked_is_left_alone(project):
    lesson(project)
    failed(project, "npm test", NOT_FOUND, sid="k2")
    assert failed(project, "npm test", NOT_FOUND, sid="k2") == ""
    assert status(project)["block_commands"] == ["npm test"]
    other = project / "other"
    other.mkdir()
    lesson(other)
    prompt(other, "Forget that rule, it's not needed any more.", sid="k2")
    assert "Ended r1" in nsit(other, "rule: r1\nbecause: not needed any more\n", "expire")
    assert "could not run" in failed(other, "npm test", NOT_FOUND, sid="k2")      # the ordinary nudge
    assert status(other)["block_commands"] == []


def test_the_person_lifts_a_block_the_hook_set_by_saying_it_works_now(project):
    lesson(project)
    failed(project, "npm test", NOT_FOUND, sid="k2")
    prompt(project, "Make an exception this once and run npm test.", sid="k3")
    assert "Ended r1" not in nsit(project, "rule: r1\nbecause: an exception\n", "expire")
    prompt(project, "jest is installed now, so npm test works again.", sid="k3")
    assert "Ended r1" in nsit(project, "rule: r1\nbecause: jest is installed now\n", "expire")
    assert tool(project, "Bash", sid="k3", command="npm test") is None
