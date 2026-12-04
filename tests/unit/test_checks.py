"""Matching scopes, and finding instruction lines that say the same thing."""
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "solution"))
from nsit import checks  # noqa: E402

MARK = "<!-- generated -->"


@pytest.mark.parametrize("glob,path,hit", [
    ("src/checkout/**", "src/checkout/checkout.js", True),
    ("src/checkout/**", "src/checkout/deep/a.js", True),
    ("src/checkout/**", "src/cart/cart.js", False),
    ("src/checkout/**", "src/checkouts/a.js", False),
    ("**/*.test.js", "tests/checkout.test.js", True),
    ("**/*.test.js", "checkout.test.js", True),
    ("src/*.js", "src/index.js", True),
    ("src/*.js", "src/cart/cart.js", False),
    ("package.json", "package.json", True),
])
def test_path_globs(glob, path, hit):
    assert checks.path_matches([glob], path) is hit


@pytest.mark.parametrize("pattern,command,hit", [
    ("git push", "git push origin main", True),
    ("git push", "cd app && git push", True),
    ("git push", "git pushx", False),
    ("git push", "echo git-push", False),
    ("npm run deploy*", "npm run deploy:prod", True),
    ("prisma migrate", "npx prisma migrate dev", True),
    ("npm test", "npm test -- --watch", True),
    ("npm test", "npm run test:unit", False),
])
def test_command_patterns(pattern, command, hit):
    assert checks.command_matches([pattern], command) is hit


def test_folder_words_skip_generic_folders():
    assert checks.folder_words(["src/checkout/**"]) == {"checkout"}
    assert checks.folder_words(["src/**"]) == set()
    assert checks.folder_words(["packages/billing/src/**", "lib/payments/*.ts"]) == {"billing", "payments"}
    assert checks.mentioned({"checkout"}, "What did we agree about Checkout?") == {"checkout"}
    assert checks.mentioned({"checkout"}, "the checkouts page") == set()


@pytest.mark.parametrize("a,b,hit", [
    ("Use pnpm, not npm", "Install dependencies with `npm install`.", True),
    ("Install dependencies with pnpm", "Install dependencies with `npm install`.", True),
    ("Use date-fns, not moment", "Start the app with `npm start`.", False),
    ("In src/checkout, amounts are integers in cents", "A tiny shop: `src/cart/` holds the cart, `src/checkout/` computes totals.", False),
    ("Run tests with npm run test:unit", "Tests run with `npm run test:unit`", True),
    ("Keep functions small and pure.", "Use date-fns, not moment", False),
])
def test_overlap(a, b, hit):
    assert checks.overlaps(a, b) is hit


def test_instruction_lines_skip_headings_code_comments_frontmatter_and_our_files(tmp_path):
    (tmp_path / "CLAUDE.md").write_text("# Title\n\nA tiny shop.\n\n- Use npm.\n```\nnpm run x\n```\n<!-- note -->\n| a | b |\n")
    rules = tmp_path / ".claude" / "rules"
    rules.mkdir(parents=True)
    (rules / "style.md").write_text("---\npaths:\n  - \"src/**\"\n---\n1. Tabs, not spaces.\n")
    (rules / "nsit.md").write_text("# ours\n" + MARK + "\n- Kept rule\n")
    sub = tmp_path / "packages" / "api"
    sub.mkdir(parents=True)
    (sub / "CLAUDE.md").write_text("Use fastify.\n")
    (tmp_path / "node_modules" / "x").mkdir(parents=True)
    (tmp_path / "node_modules" / "x" / "CLAUDE.md").write_text("ignored\n")
    lines = checks.instruction_lines(str(tmp_path), MARK)
    assert lines == [("CLAUDE.md", 3, "A tiny shop."), ("CLAUDE.md", 5, "Use npm."),
                     (os.path.join(".claude", "rules", "style.md"), 5, "Tabs, not spaces."),
                     (os.path.join("packages", "api", "CLAUDE.md"), 1, "Use fastify.")]
