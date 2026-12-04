"""nsit add / list, the ledger and the rules files rendered from it."""
import io
import json
import os
import subprocess
import sys

import pytest

SOLUTION = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "solution"))
sys.path.insert(0, SOLUTION)
from nsit import cli, ledger  # noqa: E402


@pytest.fixture
def project(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    root = tmp_path / "work" / "app"
    (root / "src" / "checkout").mkdir(parents=True)
    (root / "src" / "cart").mkdir(parents=True)
    (root / ".claude" / "nsit").mkdir(parents=True)
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    subprocess.run(["git", "-C", str(root), "config", "user.name", "Test Person"], check=True)
    return root


def nsit(root, args, stdin="", cwd=None):
    out = io.StringIO()
    code = cli.main(args, stdin=io.StringIO(stdin), out=out, cwd=str(cwd or root))
    return code, out.getvalue()


def ledger_rules(root):
    return json.loads((root / ".claude" / "nsit" / "ledger.json").read_text())["rules"]


def test_add_global_rule_keeps_who_when_why_and_renders_it(project):
    code, out = nsit(project, ["add"], "text: Use date-fns, not moment\nwho: Anna\nwhy: moment is too heavy for the bundle\n")
    assert code == 0, out
    [rule] = ledger_rules(project)
    assert (rule["id"], rule["who"], rule["why"], rule["paths"]) == ("r1", "Anna", "moment is too heavy for the bundle", [])
    assert rule["when"] == ledger.today() and rule["status"] == "active"
    assert set(rule) == set(ledger.FIELDS)
    rendered = (project / ".claude" / "rules" / "nsit.md").read_text()
    assert "- Use date-fns, not moment (Anna, %s, because moment is too heavy for the bundle) [r1]" % ledger.today() in rendered
    assert ledger.MARKER in rendered
    assert "nsit.md" in out and "every session" in out


def test_add_scoped_rule_normalises_a_folder_and_writes_paths_frontmatter(project):
    code, out = nsit(project, ["add"], "text: Leave checkout alone until the redesign is merged\n"
                                        "why: because it conflicts with the redesign\npaths: ./src/checkout\n"
                                        "until: the redesign branch is merged\n")
    assert code == 0, out
    [rule] = ledger_rules(project)
    assert rule["paths"] == ["src/checkout/**"] and rule["who"] == "Test Person"
    text = (project / ".claude" / "rules" / "nsit-src-checkout.md").read_text()
    assert text.startswith('---\npaths:\n  - "src/checkout/**"\n---\n')
    assert "because it conflicts with the redesign; until the redesign branch is merged) [r1]" in text
    assert not (project / ".claude" / "rules" / "nsit.md").exists()


def test_who_falls_back_to_git_user_when_it_names_the_person_talking(project):
    nsit(project, ["add"], "text: Keep functions pure\nwho: me\nwhy: not stated\n")
    [rule] = ledger_rules(project)
    assert rule["who"] == "Test Person"
    assert "(Test Person, %s, no reason given) [r1]" % ledger.today() in (project / ".claude" / "rules" / "nsit.md").read_text()


def test_fields_that_do_not_apply_are_stored_empty(project):
    """Seen in a live run: Claude wrote `paths: not stated`, which became the globs not/** and stated/**."""
    code, out = nsit(project, ["add"], "text: Use date-fns\nwho: the user\nwhy: not stated\npaths: not stated\nuntil: none\n")
    assert code == 0, out
    [rule] = ledger_rules(project)
    assert (rule["paths"], rule["until"], rule["who"]) == ([], "", "Test Person")
    assert (project / ".claude" / "rules" / "nsit.md").exists()


def test_exact_duplicate_adds_nothing(project):
    nsit(project, ["add"], "text: Use date-fns, not moment\nwhy: bundle size\n")
    code, out = nsit(project, ["add"], "text: use date-fns,  not moment.\nwhy: smaller bundle\n")
    assert code == 0 and "Already recorded as r1" in out
    assert len(ledger_rules(project)) == 1


@pytest.mark.parametrize("stdin,error", [
    ("why: no text\n", "text: is required"),
    ("text: no reason\n", "why: is required"),
    ("text: x\nwhy: y\nreason: z\n", "unknown key 'reason'"),
    ("just a sentence\n", "line without a key"),
])
def test_bad_input_records_nothing_and_shows_the_format(project, stdin, error):
    code, out = nsit(project, ["add"], stdin)
    assert code == 1 and error in out and "nsit add <<'EOF'" in out
    assert not (project / ".claude" / "nsit" / "ledger.json").exists()


def test_a_secret_in_a_rule_is_removed_everywhere_and_reported(project):
    (project / ".env").write_text("DB_PASSWORD=plum-tart-77\n")
    code, out = nsit(project, ["add"], "text: Connect with password plum-tart-77 and token " + "ghp_" + "Ab3" * 12 + "\nwhy: not stated\n")
    assert code == 0 and "A secret was removed" in out
    for f in (project / ".claude").rglob("*"):
        if f.is_file():
            assert "plum-tart-77" not in f.read_text() and "ghp_" not in f.read_text(), f


def test_render_removes_only_files_it_generated(project):
    rules = project / ".claude" / "rules"
    rules.mkdir()
    (rules / "nsit-notes.md").write_text("my own notes, not generated\n")
    (rules / "nsit-old.md").write_text("---\n---\n" + ledger.MARKER + "\n- stale\n")
    nsit(project, ["add"], "text: Keep functions pure\nwhy: not stated\n")
    assert sorted(p.name for p in rules.iterdir()) == ["nsit-notes.md", "nsit.md"]


def test_same_glob_sets_share_a_file_and_different_ones_do_not_collide(project):
    nsit(project, ["add"], "text: A\nwhy: x\npaths: src/checkout/**\n")
    nsit(project, ["add"], "text: B\nwhy: x\npaths: src/checkout\n")
    nsit(project, ["add"], "text: C\nwhy: x\npaths: src/checkout/**, src/cart/**\n")
    names = sorted(p.name for p in (project / ".claude" / "rules").iterdir())
    assert len(names) == 2
    first = (project / ".claude" / "rules" / "nsit-src-checkout.md").read_text()
    assert "[r1]" in first and "[r2]" in first and "[r3]" not in first


def test_cli_finds_the_project_from_a_subfolder(project):
    code, _ = nsit(project, ["add"], "text: A\nwhy: x\n", cwd=project / "src" / "cart")
    assert code == 0 and (project / ".claude" / "nsit" / "ledger.json").exists()
    assert not (project / "src" / "cart" / ".claude").exists()


def test_never_uses_the_home_folder(tmp_path, monkeypatch):
    home = tmp_path / "home"
    (home / ".claude" / "nsit").mkdir(parents=True)
    (home / "loose").mkdir()
    monkeypatch.setenv("HOME", str(home))
    assert ledger.find_root(str(home / "loose")) == os.path.realpath(str(home / "loose"))
    code, out = nsit(home, ["list"])
    assert code == 1 and "home folder" in out


def test_list(project):
    assert nsit(project, ["list"]) == (0, "No rules recorded yet.\n")
    nsit(project, ["add"], "text: A\nwhy: x\npaths: src/cart\n")
    code, out = nsit(project, ["list"])
    assert code == 0 and "- A (" in out and "[r1] [src/cart/**]" in out


def test_bin_nsit_runs_as_a_command(project):
    out = subprocess.run([os.path.join(SOLUTION, "bin", "nsit"), "add"], input="text: A\nwhy: x\n",
                         capture_output=True, text=True, cwd=str(project), env=dict(os.environ, HOME=os.environ["HOME"]))
    assert out.returncode == 0 and "Recorded r1" in out.stdout
    assert not list(project.rglob("__pycache__")) and not list(project.rglob("*.pyc"))


# --- step 2: overlap, replace, scopes ---------------------------------------------

UUID = "f09b415a-233b-45ac-9003-f6da83777578"
SHA = "dea90b7" + "3c1f0a2b4d5e6f708192a3b4c5d6e7f8091a2b3"


def write_claude_md(project):
    text = ("# sample-app\n\nA tiny shop.\n\n- Install dependencies with `npm install`.\n- Keep functions small and pure.\n"
            "- Build id %s, release %s.\n" % (UUID, SHA))
    (project / "CLAUDE.md").write_text(text)
    return text


def test_overlap_with_a_claude_md_line_refuses_until_claude_decides(project):
    write_claude_md(project)
    code, out = nsit(project, ["add"], "text: Install dependencies with pnpm, not npm\nwhy: faster installs\n")
    assert code == 1 and "CLAUDE.md:5" in out and "replaces: CLAUDE.md:5" in out and "new: yes" in out
    assert not (project / ".claude" / "nsit" / "ledger.json").exists()


def test_replacing_a_claude_md_line_removes_exactly_that_line(project):
    before = write_claude_md(project)
    code, out = nsit(project, ["add"], "text: Install dependencies with pnpm, not npm\nwhy: faster installs\nreplaces: CLAUDE.md:5\n")
    assert code == 0, out
    after = (project / "CLAUDE.md").read_text()
    assert after == before.replace("- Install dependencies with `npm install`.\n", "")   # UUID and SHA untouched
    assert "Removed CLAUDE.md:5: - Install dependencies with `npm install`." in out
    [rule] = ledger_rules(project)
    assert rule["replaces"].startswith("CLAUDE.md:5:")
    assert "pnpm" in (project / ".claude" / "rules" / "nsit.md").read_text()


def test_replacing_a_kept_rule(project):
    nsit(project, ["add"], "text: Use npm for installs\nwhy: not stated\n")
    code, out = nsit(project, ["add"], "text: Use pnpm for installs\nwhy: faster\n")
    assert code == 1 and "r1" in out
    code, out = nsit(project, ["add"], "text: Use pnpm for installs\nwhy: faster\nreplaces: r1\n")
    assert code == 0 and "Replaced r1." in out
    assert [r["status"] for r in ledger_rules(project)] == ["replaced", "active"]
    rendered = (project / ".claude" / "rules" / "nsit.md").read_text()
    assert "pnpm" in rendered and "Use npm for installs" not in rendered


def test_new_yes_adds_beside_an_overlap(project):
    write_claude_md(project)
    code, out = nsit(project, ["add"], "text: Install dependencies offline in CI with npm ci\nwhy: flaky network\nnew: yes\n")
    assert code == 0, out
    assert "npm install" in (project / "CLAUDE.md").read_text()


@pytest.mark.parametrize("ref,error", [
    ("src/index.js:1", "not a line of an instruction file"),
    ("CLAUDE.md:1", "not a line of an instruction file"),     # a heading, not an instruction
    ("r9", "not an active rule"),
])
def test_replaces_only_takes_kept_rules_or_instruction_lines(project, ref, error):
    write_claude_md(project)
    (project / "src" / "index.js").write_text("console.log(1)\n")
    code, out = nsit(project, ["add"], "text: Install with pnpm\nwhy: x\nreplaces: %s\n" % ref)
    assert code == 1 and error in out
    assert (project / "src" / "index.js").read_text() == "console.log(1)\n"


def test_a_line_already_in_claude_md_is_not_added_again(project):
    write_claude_md(project)
    code, out = nsit(project, ["add"], "text: keep functions small and pure\nwhy: not stated\n")
    assert code == 0 and "Already in CLAUDE.md:6" in out
    assert not (project / ".claude" / "nsit" / "ledger.json").exists()


def test_global_file_is_capped(project, monkeypatch):
    monkeypatch.setattr(cli, "GLOBAL_CAP", 2)
    nsit(project, ["add"], "text: Alpha rule about apples\nwhy: x\n")
    nsit(project, ["add"], "text: Beta rule about bananas\nwhy: x\n")
    code, out = nsit(project, ["add"], "text: Gamma rule about cherries\nwhy: x\n")
    assert code == 1 and "full" in out
    code, out = nsit(project, ["add"], "text: Gamma rule about cherries\nwhy: x\npaths: src/cart\n")
    assert code == 0, out


def test_command_rules_stay_out_of_always_loaded_files(project):
    code, out = nsit(project, ["add"], "text: Run the linter before pushing\nwhy: CI fails otherwise\ncommands: git push\n")
    assert code == 0 and "before a command matching git push" in out
    [rule] = ledger_rules(project)
    assert rule["commands"] == ["git push"]
    assert not (project / ".claude" / "rules").exists() or not list((project / ".claude" / "rules").iterdir())
    assert "when running: git push" in nsit(project, ["list"])[1]


def test_successful_add_records_the_time_for_the_stop_check(project):
    nsit(project, ["add"], "text: A\nwhy: x\n")
    assert json.loads((project / ".claude" / "nsit" / "state.json").read_text())["last_add"] > 0


def test_replacing_an_always_loaded_line_keeps_the_rule_always_loaded(project):
    """Seen in a live run: the replacement of CLAUDE.md's install line came with commands: npm install, so it
    would only have shown before npm install ran, and the next session never knew about pnpm."""
    write_claude_md(project)
    code, out = nsit(project, ["add"], "text: Install dependencies with pnpm, not npm\nwhy: faster\n"
                                        "commands: npm install\nreplaces: CLAUDE.md:5\n")
    assert code == 0 and "commands: left out" in out
    [rule] = ledger_rules(project)
    assert rule["commands"] == []
    assert "pnpm" in (project / ".claude" / "rules" / "nsit.md").read_text()


def test_replacing_a_line_of_a_scoped_rules_file_keeps_a_command_scope(project):
    rules = project / ".claude" / "rules"
    rules.mkdir()
    (rules / "deploy.md").write_text('---\npaths:\n  - "deploy/**"\n---\n- Deploy with the old script.\n')
    code, out = nsit(project, ["add"], "text: Deploy with the new script\nwhy: x\ncommands: npm run deploy\n"
                                        "replaces: .claude/rules/deploy.md:5\n")
    assert code == 0 and "left out" not in out
    assert ledger_rules(project)[0]["commands"] == ["npm run deploy"]
