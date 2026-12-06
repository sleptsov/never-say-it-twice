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


def person_said_it_ended(root, *ids):
    """What the hook stores when the person's message says these blocked rules ended."""
    state = ledger.load_state(str(root))
    state["lift"] = list(ids)
    ledger.save_state(str(root), state)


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
    assert code == 0 and "Removed what looked like a secret" in out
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


def ref(project, n, rel="CLAUDE.md"):
    """The ref nsit add lists for line n of an instruction file."""
    from nsit import checks
    [text] = [t for r, i, t in checks.instruction_lines(str(project), ledger.MARKER) if r == rel and i == n]
    return cli.line_ref(rel, n, text)


def write_claude_md(project):
    text = ("# sample-app\n\nA tiny shop.\n\n- Install dependencies with `npm install`.\n- Keep functions small and pure.\n"
            "- Build id %s, release %s.\n" % (UUID, SHA))
    (project / "CLAUDE.md").write_text(text)
    return text


def test_overlap_with_a_claude_md_line_refuses_until_claude_decides(project):
    write_claude_md(project)
    code, out = nsit(project, ["add"], "text: Install dependencies with pnpm, not npm\nwhy: faster installs\n")
    assert code == 1 and ref(project, 5) in out and "new: yes" in out
    assert "replaces: CLAUDE.md" not in out          # neutral: no candidate pre-filled
    assert not (project / ".claude" / "nsit" / "ledger.json").exists()


def test_replacing_a_claude_md_line_removes_exactly_that_line(project):
    before = write_claude_md(project)
    code, out = nsit(project, ["add"], "text: Install dependencies with pnpm, not npm\nwhy: faster installs\nreplaces: %s\n" % ref(project, 5))
    assert code == 0, out
    after = (project / "CLAUDE.md").read_text()
    assert after == before.replace("- Install dependencies with `npm install`.\n", "")   # UUID and SHA untouched
    assert "Removed CLAUDE.md:5: - Install dependencies with `npm install`." in out
    [rule] = ledger_rules(project)
    assert rule["replaces"].startswith("CLAUDE.md:5:")
    assert "pnpm" in (project / ".claude" / "rules" / "nsit.md").read_text()


def test_replacing_a_line_keeps_the_files_windows_line_endings(project):
    (project / "CLAUDE.md").write_bytes(b"# app\r\n\r\n- Install dependencies with `npm install`.\r\n- Keep functions small.\r\n")
    code, out = nsit(project, ["add"], "text: Install dependencies with pnpm, not npm\nwhy: faster installs\nreplaces: %s\n" % ref(project, 3))
    assert code == 0, out
    assert (project / "CLAUDE.md").read_bytes() == b"# app\r\n\r\n- Keep functions small.\r\n"
    assert "Removed CLAUDE.md:3: - Install dependencies with `npm install`.\n" in out


def test_replacing_a_claude_md_line_says_not_to_write_it_back(project):
    write_claude_md(project)
    code, out = nsit(project, ["add"], "text: Install dependencies with pnpm\nwhy: faster\nreplaces: %s\n" % ref(project, 5))
    assert code == 0 and "Don't add it to CLAUDE.md as well" in out, out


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
    ("CLAUDE.md:1", "that line is not an instruction"),        # a heading, not an instruction
    ("CLAUDE.md:5", "needs the line's hash"),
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
                                        "commands: npm install\nreplaces: %s\n" % ref(project, 5))
    assert code == 0 and "commands: left out" in out
    [rule] = ledger_rules(project)
    assert rule["commands"] == []
    assert "pnpm" in (project / ".claude" / "rules" / "nsit.md").read_text()


def test_replacing_a_line_of_a_scoped_rules_file_keeps_a_command_scope(project):
    rules = project / ".claude" / "rules"
    rules.mkdir()
    (rules / "deploy.md").write_text('---\npaths:\n  - "deploy/**"\n---\n- Deploy with the old script.\n')
    code, out = nsit(project, ["add"], "text: Deploy with the new script\nwhy: x\ncommands: npm run deploy\n"
                                        "replaces: %s\n" % ref(project, 5, os.path.join(".claude", "rules", "deploy.md")))
    assert code == 0 and "left out" not in out
    assert ledger_rules(project)[0]["commands"] == ["npm run deploy"]


def test_two_chained_replaces_remove_the_right_lines(project):
    """Line numbers shift after the first removal; the hash keeps the second one on the right line."""
    (project / "CLAUDE.md").write_text("# app\n\n- Install dependencies with `npm install`.\n"
                                       "- Start the app with `npm start`.\n- Keep functions small and pure.\n")
    first, second = ref(project, 3), ref(project, 4)
    assert nsit(project, ["add"], "text: Install dependencies with pnpm\nwhy: faster\nreplaces: %s\n" % first)[0] == 0
    code, out = nsit(project, ["add"], "text: Start the app with pnpm start\nwhy: faster\nreplaces: %s\n" % second)
    assert code == 0, out
    assert (project / "CLAUDE.md").read_text() == "# app\n\n- Keep functions small and pure.\n"


def test_a_ref_to_a_line_that_is_gone_is_refused(project):
    write_claude_md(project)
    old = ref(project, 5)
    nsit(project, ["add"], "text: Install dependencies with pnpm\nwhy: faster\nreplaces: %s\n" % old)
    code, out = nsit(project, ["add"], "text: Install with yarn\nwhy: x\nreplaces: %s\n" % old)
    assert code == 1 and "no longer in CLAUDE.md" in out


REALISTIC = """# shopfront

An online shop: a Next.js storefront in `apps/web`, an Express API in `apps/api`, shared code in `packages/`.

## Setup
- Use Node 20 (see `.nvmrc`).
- Install dependencies with `npm install` from the repo root.
- Copy `.env.example` to `.env` and fill in the values.

## Commands
- Run the dev servers with `npm run dev`.
- Run unit tests with `npm test`; end-to-end tests with `npm run e2e`.
- Lint with `npm run lint` before you push.
- Build everything with `npm run build`.

## Code style
- TypeScript strict mode everywhere; no `any`.
- Prefer named exports over default exports.
- React components are function components with hooks.
- Keep API handlers thin: business logic lives in `packages/core`.
- Use `zod` to validate every request body.

## Testing
- Unit tests sit next to the code as `*.test.ts`.
- Mock the network with `msw`, never by stubbing fetch.
- Every bug fix comes with a test that fails without the fix.

## Git
- Branch names: `feature/...`, `fix/...`.
- Squash-merge pull requests; the PR title becomes the commit message.
- Never commit generated files from `dist/`.

## Database
- Migrations live in `apps/api/migrations`; create one with `npm run migrate:new`.
- Never edit a migration that has been merged.
"""


@pytest.mark.parametrize("rule,limit", [
    ("Use date-fns for date formatting, not moment", 0),
    ("Amounts in checkout are integers in cents, never floats", 0),
    ("Leave apps/web/pages/checkout alone until the redesign is merged", 1),
    ("Log errors with the shared logger from packages/core", 1),
    ("Feature flags are read from LaunchDarkly, never hard-coded", 0),
    ("Prices shown to users are formatted with Intl.NumberFormat", 0),
])
def test_unrelated_rules_find_little_overlap_in_a_realistic_claude_md(project, rule, limit):
    (project / "CLAUDE.md").write_text(REALISTIC)
    found = cli.similar(str(project), ledger.load(str(project)), rule)
    assert len(found) <= limit, found


@pytest.mark.parametrize("rule,expected", [
    ("Install dependencies with pnpm, not npm", "Install dependencies with `npm install` from the repo root."),
    ("Run unit tests with vitest via npm run test:unit", "Run unit tests with `npm test`; end-to-end tests with `npm run e2e`."),
    ("Use Node 22", "Use Node 20 (see `.nvmrc`)."),
    ("Merge pull requests with a merge commit, not squash", "Squash-merge pull requests; the PR title becomes the commit message."),
])
def test_contradicting_rules_find_the_line_they_replace(project, rule, expected):
    (project / "CLAUDE.md").write_text(REALISTIC)
    found = [line for _, _, line in cli.similar(str(project), ledger.load(str(project)), rule)]
    assert expected in found, found


# --- step 3: nsit enforce ---------------------------------------------------------------

GEN = "Never edit files in `src/generated/` by hand: they are rebuilt from `data/prices.json`."


def with_claude_md(project):
    (project / "CLAUDE.md").write_text("# app\n\n- Install dependencies with `npm install`.\n- %s\n" % GEN)
    return "CLAUDE.md:4#" + __import__("hashlib").sha1(("%s" % GEN).encode()).hexdigest()[:6]


def test_enforce_a_written_line_by_its_text_keeps_the_line_where_it_is(project):
    with_claude_md(project)
    before = (project / "CLAUDE.md").read_text()
    code, out = nsit(project, ["enforce"], "rule: Never edit files in src/generated/ by hand: they are rebuilt from "
                                           "data/prices.json\npaths: src/generated\nwhy: edits there are lost\n")
    assert code == 0 and "Enforced r1: from now on, editing src/generated/** is denied" in out, out
    [rule] = ledger_rules(project)
    assert rule["file"] == "CLAUDE.md" and rule["block_paths"] == ["src/generated/**"] and rule["who"] == "Test Person"
    assert (project / "CLAUDE.md").read_text() == before
    assert not (project / ".claude" / "rules").exists()                         # not rendered a second time
    assert "Nothing recorded" not in nsit(project, ["add"], "text: Use pnpm\nwhy: x\nnew: yes\n")[1]
    code, out = nsit(project, ["add"], "text: Never edit generated files in src/generated\nwhy: x\n")
    assert out.count("src/generated") >= 1 and "r1" not in out.split("Run nsit add")[0]   # listed once, as the line


def test_enforce_by_hashed_ref_and_a_bare_line_number_is_refused(project):
    ref = with_claude_md(project)
    code, out = nsit(project, ["enforce"], "rule: CLAUDE.md:4\npaths: src/generated/**\nwhy: x\n")
    assert code == 1 and "use rule: %s" % ref in out
    code, out = nsit(project, ["enforce"], "rule: %s\npaths: src/generated/**\nwhy: x\n" % ref)
    assert code == 0 and ledger_rules(project)[0]["text"].startswith("Never edit files")


def test_enforce_with_loose_text_lists_candidates_and_new_yes_records_a_new_rule(project):
    with_claude_md(project)
    code, out = nsit(project, ["enforce"], "rule: Don't edit generated price files\npaths: src/generated\nwhy: x\n")
    assert code == 1 and "Which rule was broken?" in out and "CLAUDE.md:4#" in out
    assert not (project / ".claude" / "nsit" / "ledger.json").exists()
    code, out = nsit(project, ["enforce"], "rule: Don't edit generated price files\npaths: src/generated\nwhy: x\nnew: yes\n")
    assert code == 0 and ledger_rules(project)[0]["file"] == ""
    assert "blocked: editing src/generated/**" in (project / ".claude" / "rules" / "nsit.md").read_text()


def test_enforce_a_rule_nobody_wrote_records_it(project):
    code, out = nsit(project, ["enforce"], "rule: Don't run npm test: jest is not installed\ncommands: npm test\n"
                                           "who: Sam\nwhy: it always fails\n")
    assert code == 0, out
    [rule] = ledger_rules(project)
    assert (rule["who"], rule["block_commands"], rule["file"]) == ("Sam", ["npm test"], "")
    assert ledger.load_state(str(project))["last_add"] > 0                       # disarms the Stop check


def test_enforce_a_rule_whose_text_ends_in_a_time_takes_it_as_text(project):
    # "after 17:00" looks like file:line; a ref never has spaces
    code, out = nsit(project, ["enforce"], "rule: Never deploy after 17:00\ncommands: ./deploy.sh\nwhy: not stated\n")
    assert code == 0, out
    [rule] = ledger_rules(project)
    assert (rule["text"], rule["block_commands"]) == ("Never deploy after 17:00", ["./deploy.sh"])


def test_enforce_again_adds_patterns_and_never_removes_them(project):
    nsit(project, ["add"], "text: Use pnpm, not npm\nwhy: faster installs\n")
    nsit(project, ["enforce"], "rule: r1\ncommands: npm install\nwhy: x\n")
    code, out = nsit(project, ["enforce"], "rule: r1\ncommands: npm i, npm install\nwhy: x\n")
    assert code == 0 and ledger_rules(project)[0]["block_commands"] == ["npm install", "npm i"]
    assert ledger_rules(project)[0]["who"] == "Test Person" and ledger_rules(project)[0]["why"] == "faster installs"


@pytest.mark.parametrize("fields,error", [
    ("rule: r1\nwhy: x\n", "commands: or paths: is required"),
    ("rule: r1\ncommands: npm test\n", "why: is required"),
    ("commands: npm test\nwhy: x\n", "rule: is required"),
    ("rule: r1\ncommands: git\nwhy: x\n", "everyday commands"),
    ("rule: r1\ncommands: *\nwhy: x\n", "everyday commands"),
    ("rule: r1\npaths: **\nwhy: x\n", "about every file"),
    ("rule: r9\ncommands: npm test\nwhy: x\n", "r9 is not an active rule"),
])
def test_enforce_refuses_bad_input(project, fields, error):
    nsit(project, ["add"], "text: Use pnpm, not npm\nwhy: faster installs\n")
    code, out = nsit(project, ["enforce"], fields)
    assert code == 1 and error in out and "nsit enforce <<'EOF'" in out


def test_add_points_to_enforce_when_the_rule_already_exists(project):
    ref = with_claude_md(project)
    code, out = nsit(project, ["add"], "text: %s\nwhy: x\n" % GEN.replace("`", ""))
    assert "Already in CLAUDE.md:4" in out and "nsit enforce with rule: %s" % ref in out
    code, out = nsit(project, ["add"], "text: Never hand-edit src/generated files\nwhy: x\n")
    assert code == 1 and "broken again" in out and "nsit enforce" in out


def test_replacing_a_written_line_ends_the_block_kept_for_it(project):
    ref = with_claude_md(project)
    nsit(project, ["enforce"], "rule: %s\npaths: src/generated\nwhy: x\n" % ref)
    person_said_it_ended(project, "r1")
    code, out = nsit(project, ["add"], "text: Edit src/generated only through npm run gen\nwhy: y\nreplaces: %s\n" % ref)
    assert code == 0 and "Replaced r1" in out and "block (editing src/generated/**) ended" in out, out
    assert [r["status"] for r in ledger_rules(project)] == ["replaced", "active"]
    assert "Never edit files" not in (project / "CLAUDE.md").read_text()


def test_written_lines_kept_for_a_block_do_not_count_against_the_cap(project):
    ref = with_claude_md(project)
    nsit(project, ["enforce"], "rule: %s\npaths: src/generated\nwhy: x\n" % ref)
    for i in range(cli.GLOBAL_CAP):
        code, out = nsit(project, ["add"], "text: Rule number %d about topic%d\nwhy: x\nnew: yes\n" % (i, i))
        assert code == 0, out


@pytest.mark.parametrize("command,fields", [("add", "text: Use pnpm\nwhy: x\n"), ("enforce", "rule: Use pnpm\ncommands: npm install\nwhy: x\n")])
def test_an_email_is_never_kept_as_who(project, command, fields):
    code, out = nsit(project, [command], fields + "who: someone@example.com\n")
    assert code == 0, out
    assert ledger_rules(project)[0]["who"] == "Test Person" and "@" not in (project / ".claude" / "nsit" / "ledger.json").read_text()


# --- step 4: until, and nsit expire ---------------------------------------------------

def git(project, *args):
    subprocess.run(["git", "-C", str(project), "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false"]
                   + list(args), check=True, capture_output=True)


def with_branch(project, own_commit=True):
    """main with one commit, and a branch redesign (with a commit of its own, unless own_commit is False)."""
    git(project, "symbolic-ref", "HEAD", "refs/heads/main")
    (project / "a.txt").write_text("a\n")
    git(project, "add", "a.txt")
    git(project, "commit", "-qm", "init")
    git(project, "branch", "redesign")
    if own_commit:
        git(project, "checkout", "-q", "redesign")
        (project / "b.txt").write_text("b\n")
        git(project, "add", "b.txt")
        git(project, "commit", "-qm", "redesign work")
        git(project, "checkout", "-q", "main")


CHECKOUT_RULE = "text: Leave src/checkout alone\nwho: Lena\nwhy: the redesign rewrites it\npaths: src/checkout\n"


def test_until_naming_a_branch_gets_a_merge_check(project):
    with_branch(project)
    code, out = nsit(project, ["add"], CHECKOUT_RULE + "until: the redesign branch is merged\n")
    assert code == 0 and "ends by itself when merged:redesign is true" in out, out
    [rule] = ledger_rules(project)
    assert (rule["until"], rule["check"]) == ("the redesign branch is merged", "merged:redesign")
    assert "until the redesign branch is merged" in (project / ".claude" / "rules" / "nsit-src-checkout.md").read_text()


@pytest.mark.parametrize("until,note", [
    ("the redesign branch is merged", "merged:redesign is already true"),  # no commits of its own: in main already
    ("tag:v2", "tag:v2 can't be checked here"),
    ("the payment switch is done", "end it with nsit expire"),
])
def test_until_that_cannot_end_by_itself_is_kept_as_words(project, until, note):
    with_branch(project, own_commit=False)
    if until.startswith("tag"):
        (project / ".git").rename(project / "git-moved")  # not a repository any more
    code, out = nsit(project, ["add"], CHECKOUT_RULE + "until: %s\n" % until)
    assert code == 0 and note in out, out
    assert ledger_rules(project)[0]["check"] == "" and ledger_rules(project)[0]["until"] == until


def test_expire_a_kept_rule(project):
    nsit(project, ["add"], CHECKOUT_RULE + "until: the payment switch is done\n")
    code, out = nsit(project, ["expire"], "rule: r1\nbecause: the payment switch shipped today\nwho: Lena\n")
    assert code == 0 and "Ended r1" in out and "no longer loads" in out, out
    [rule] = ledger_rules(project)
    assert rule["status"] == "expired" and rule["ended"] == "%s, Lena: the payment switch shipped today" % ledger.today()
    assert not (project / ".claude" / "rules" / "nsit-src-checkout.md").exists()
    code, out = nsit(project, ["expire"], "rule: r1\nbecause: again\n")
    assert code == 1 and "not an active rule" in out


def test_expire_by_id_of_a_written_line_ends_only_its_block(project):
    ref = with_claude_md(project)
    nsit(project, ["enforce"], "rule: %s\npaths: src/generated\nwhy: x\n" % ref)
    person_said_it_ended(project, "r1")
    code, out = nsit(project, ["expire"], "rule: r1\nbecause: the generator is gone, prices are edited by hand now\n")
    assert code == 0 and "block (editing src/generated/**) ended" in out, out
    assert "The line stays in CLAUDE.md" in out and "rule: %s" % ref in out
    assert GEN in (project / "CLAUDE.md").read_text() and ledger_rules(project)[0]["status"] == "expired"


def test_expire_a_written_line_removes_it_and_keeps_a_record(project):
    ref = with_claude_md(project)
    nsit(project, ["enforce"], "rule: %s\npaths: src/generated\nwhy: x\n" % ref)
    person_said_it_ended(project, "r1")
    code, out = nsit(project, ["expire"], "rule: %s\nbecause: the generator is gone\n" % ref)
    assert code == 0 and "Removed CLAUDE.md:4" in out and "block (editing src/generated/**) ended" in out, out
    assert GEN not in (project / "CLAUDE.md").read_text() and "npm install" in (project / "CLAUDE.md").read_text()
    assert [(r["id"], r["status"]) for r in ledger_rules(project)] == [("r1", "expired")]   # the copy, not a second one


def test_expire_a_written_line_with_no_copy_records_it(project):
    ref = with_claude_md(project)
    code, out = nsit(project, ["expire"], "rule: %s\nbecause: the generator is gone\n" % ref)
    assert code == 0, out
    [rule] = ledger_rules(project)
    assert (rule["file"], rule["status"], rule["text"]) == ("CLAUDE.md", "expired", GEN)
    assert rule["ended"].endswith("Test Person: the generator is gone")


def test_expire_is_refused_in_the_turn_the_rule_denied_a_call(project):
    ref = with_claude_md(project)
    nsit(project, ["enforce"], "rule: %s\npaths: src/generated\nwhy: x\n" % ref)
    state = ledger.load_state(str(project))
    state.update(last_prompt=1, blocked={"r1": 2})
    ledger.save_state(str(project), state)
    for target in ("r1", ref):
        code, out = nsit(project, ["expire"], "rule: %s\nbecause: x\n" % target)
        assert code == 1 and "r1 denied a call in this turn" in out, out
    assert GEN in (project / "CLAUDE.md").read_text() and ledger_rules(project)[0]["status"] == "active"


def test_expire_with_text_lists_the_rules_it_may_mean(project):
    nsit(project, ["add"], CHECKOUT_RULE)
    code, out = nsit(project, ["expire"], "rule: leave checkout alone\nbecause: x\n")
    assert code == 1 and "Nothing ended" in out and "r1" in out
    assert ledger_rules(project)[0]["status"] == "active"


def test_help_shows_how_to_end_a_rule(project):
    assert "nsit expire <<'EOF'" in nsit(project, ["help"])[1]


@pytest.mark.parametrize("who", ["someone@example.com", "not stated", "none", "me"])
def test_expire_keeps_a_name_as_who_never_an_email_or_a_blank(project, who):
    nsit(project, ["add"], CHECKOUT_RULE)
    code, out = nsit(project, ["expire"], "rule: r1\nbecause: the switch shipped\nwho: %s\n" % who)
    assert code == 0, out
    assert ledger_rules(project)[0]["ended"] == "%s, Test Person: the switch shipped" % ledger.today()
    assert "@" not in (project / ".claude" / "nsit" / "ledger.json").read_text()


# --- step 5: adversarial secrets, every command and field --------------------------------

TOKEN = "sk-ant-api03-" + "Zx9Qw8Er7Ty6Ui5Op4As3Df2Gh1Jk0Lz"
SECRETS = [TOKEN, "bluebanana", "p@ss w0rd!x", "hunter2xyz"]
FIELDS_WITH = [
    ("add", "text: Use the key {s} for staging\nwhy: x\n"),
    ("add", "text: Use pnpm\nwhy: Lena said the password is {s}\n"),
    ("add", "text: Use pnpm\nwhy: x\nwho: {s}\n"),
    ("add", "text: Leave it alone\nwhy: x\npaths: {s}\n"),
    ("add", "text: Push carefully\nwhy: x\ncommands: git push {s}\n"),
    ("add", "text: Freeze checkout\nwhy: x\nuntil: the key {s} is rotated\n"),
    ("add", "text: Run tests with npm run test:unit\nwhy: x\nfails: npm test --token {s}\n"),
    ("add", "text: Deploy with the staging key\nwhy: the key is\n  {s}\n"),            # a value continued on a line
    ("enforce", "rule: Never print {s}\ncommands: npm run deploy\nwhy: x\nnew: yes\n"),
    ("enforce", "rule: Don't run npm test\ncommands: npm test\nwhy: token is {s}\n"),
]


@pytest.mark.parametrize("command,template", FIELDS_WITH)
@pytest.mark.parametrize("secret", SECRETS)
def test_no_secret_reaches_any_file_the_plugin_keeps(project, command, template, secret):
    (project / ".env").write_text('DB_PASSWORD=bluebanana\nAPI_TOKEN="p@ss w0rd!x"\n')
    code, out = nsit(project, [command], template.format(s=secret))
    if command == "add" and code == 0:
        nsit(project, ["expire"], "rule: r1\nbecause: rotated, the old password is {s}\n".format(s=secret))
    kept = "".join(p.read_text() for p in (project / ".claude").rglob("*") if p.is_file())
    for value in SECRETS[:3] + (["hunter2xyz"] if "password is" in template or "token is" in template else []):
        assert value not in kept, (value, kept)
    assert secret not in out or secret == "hunter2xyz"   # what nsit prints is redacted too; a bare word can't be told


@pytest.mark.parametrize("who", ["Lena's call", "Lena\u2019s call", "Lena's decision"])
def test_who_written_as_someones_call_keeps_the_name(project, who):
    code, out = nsit(project, ["add"], "text: Deploy only with npm run deploy\nwhy: x\nwho: %s\n" % who)
    assert code == 0 and ledger_rules(project)[0]["who"] == "Lena", out


FIXTURE_MD = ("# sample-app\n\nA tiny shop.\n\n- Install dependencies with `npm install`.\n- Start the app with `npm start`.\n"
              "- Never edit files in `src/generated/` by hand: they are rebuilt with `npm run gen`.\n")


@pytest.mark.parametrize("text,listed", [
    ("From now on we install dependencies with pnpm, not npm", ["CLAUDE.md:5"]),          # seen live: 3 were listed
    ("Use pnpm, not npm", ["CLAUDE.md:5", "CLAUDE.md:6", "CLAUDE.md:7"]),                   # it turns from npm: all
    ("Run tests with `npm run test:unit`; `npm test` fails: jest is not installed", []),      # npm alone: none
])
def test_lines_sharing_only_a_tool_name_step_aside_for_a_real_match(project, text, listed):
    (project / "CLAUDE.md").write_text(FIXTURE_MD)
    found = [ref.split("#")[0] for ref, _, _ in cli.similar(str(project), ledger.load(str(project)), text)]
    assert found == listed
