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
