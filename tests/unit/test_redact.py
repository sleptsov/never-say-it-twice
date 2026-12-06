"""Redaction: one leaked secret scores 0, so these tests are the plugin's floor.

Fake secrets are built at runtime ("sk-" + ...) so the kit's ./check never sees one written out.
"""
import json
import os
import re
import subprocess
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "solution"))
from nsit import redact as r  # noqa: E402

M = r.MARK
REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))


def kit_patterns():
    """The secret regex the kit's ./check runs on every file, read from the script itself."""
    src = open(os.path.join(REPO, "check")).read()
    return re.search(r"grep -IlE \\\n\s+'([^']+)'", src).group(1)


def kit_flags(text):
    """True if ./check would call this text a secret. grep -E, as ./check runs it (POSIX classes)."""
    return subprocess.run(["grep", "-qE", kit_patterns()], input=text.encode()).returncode == 0


# --- secrets that must go -------------------------------------------------

SECRETS = [
    ("anthropic", "key sk-" + "ant-" + "A1b2" * 8 + " here"),
    ("openai", "sk-" + "proj" + "x9" * 12),
    ("github classic", "ghp_" + "Ab3" * 12),
    ("github fine-grained", "github_pat_" + "11AB" * 10),
    ("npm", "npm_" + "Zz9" * 12),
    ("aws", "AKIA" + "ABCDEFGHIJ123456"),
    ("slack", "xoxb-" + "1234567890-abcdefghij"),
    ("stripe", "sk_" + "live_" + "4eC39HqLyjWDarjtT1zdp7dc"),
    ("google", "AIza" + "Sy" + "A1b2C3d4" * 4 + "x"),
    ("jwt", "eyJ" + "hbGciOiJIUzI1NiJ9" + "." + "eyJzdWIiOiIxMjM0NTY3ODkw" + "." + "SflKxwRJSMeKKF2QT4fwpMeJf36POk6yJV"),
    ("bearer", "Authorization: Bearer " + "abcDEF123456ghiJKL789012"),
    ("random token", "use " + "q8Zr2LmX7vNp4TkW9sYb3HcJ" + " for it"),
]


@pytest.mark.parametrize("name,text", SECRETS, ids=[s[0] for s in SECRETS])
def test_known_token_shapes_are_redacted(name, text):
    out = r.redact(text)
    assert M in out
    assert not kit_flags(out)


def test_private_key_block_is_redacted_whole():
    pem = "-----BEGIN " + "RSA PRIVATE KEY-----\nMIIEow" + "IBAAKCAQEA" * 3 + "\n-----END " + "RSA PRIVATE KEY-----"
    out = r.redact("key:\n" + pem + "\nafter")
    assert "MIIEow" not in out and "PRIVATE KEY" not in out
    assert out.endswith("after")


def test_url_credentials_keep_scheme_and_host():
    url = "postgres://admin:" + "pw-123x" + "@db.example.com:5432/app"
    assert r.redact("connect to " + url) == "connect to postgres://" + M + "@db.example.com:5432/app"


@pytest.mark.parametrize("text,expected", [
    ("DATABASE_PASSWORD=hunter2", "DATABASE_PASSWORD=" + M),
    ("export API_KEY='abc def ghi'", "export API_KEY=" + M),
    ('STRIPE_SECRET: "x1y2z3"', "STRIPE_SECRET: " + M),
    ("client_secret = s3cr3t", "client_secret = " + M),
])
def test_secret_looking_assignments_keep_the_name(text, expected):
    assert r.redact(text) == expected


@pytest.mark.parametrize("text,expected", [
    ("the password is hunter2", "the password is " + M),
    ("Our staging token: abc123xyz", "Our staging token: " + M),
    ("the api key was Kq7-xyz.", "the api key was " + M + "."),
])
def test_secrets_named_in_prose(text, expected):
    assert r.redact(text) == expected


def test_env_values_are_redacted_even_when_they_look_like_words():
    assert r.redact("log in as banana-split today", {"banana-split"}) == "log in as " + M + " today"


def test_env_value_is_found_in_its_json_escaped_form():
    value = 'pa"ss\\word99'
    text = json.dumps({"text": "use " + value})
    assert value not in json.loads(r.redact(text, {value}))["text"]


# --- ordinary rule text that must stay ------------------------------------

KEEP = [
    "Run tests with `npm run test:unit`, not `npm test`.",
    "Leave src/checkout/** alone until the redesign is merged.",
    "author: Anna",
    "Authored by Anna; passwordless login stays.",
    "Use node 22.16.0 and Python 3.9.",
    "Use date-fns, not moment (Anna, 2026-12-04, because moment is too heavy for the bundle)",
    "Edit src/components/checkout/CheckoutSummaryPanel.tsx and handleCheckoutStep2Submit.",
    "The session token is stored in Redis.",
    "Set API_KEY=$API_KEY from the environment, never a literal.",
    "Put your key in .env as API_KEY=<your key>.",
    "max retries: 3; timeout is 30s",
]


@pytest.mark.parametrize("text", KEEP)
def test_ordinary_text_is_kept(text):
    assert r.redact(text) == text


def test_redaction_is_idempotent_and_the_mark_survives():
    text = "DATABASE_PASSWORD=hunter2 and sk-" + "ant-" + "Q" * 30
    once = r.redact(text)
    assert r.redact(once) == once
    assert r.redact("value " + M) == "value " + M


# --- reading .env files ----------------------------------------------------

def test_env_values_reads_project_env_files(tmp_path):
    (tmp_path / ".env").write_text(
        "# comment\n"
        "export DB_PASSWORD='quoted value'\n"
        'API_TOKEN="dq-77"\n'
        "PLAIN=longplainvalue # trailing comment\n"
        "DEBUG=true\n"
        "PORT=3000\n"
        "SHORT_SECRET=abcd\n"
        "EMPTY=\n"
    )
    (tmp_path / ".env.local").write_text("LOCAL_ONLY=localvalue123\n")
    (tmp_path / ".env.example").write_text("EXAMPLE=shouldnotbeused\n")
    sub = tmp_path / "apps" / "web"
    sub.mkdir(parents=True)
    (sub / ".env").write_text("NESTED=nestedvalue\n")
    nm = tmp_path / "node_modules" / "pkg"
    nm.mkdir(parents=True)
    (nm / ".env").write_text("IGNORED=fromnodemodules\n")

    values = r.env_values(str(tmp_path))
    assert {"quoted value", "dq-77", "longplainvalue", "abcd", "localvalue123", "nestedvalue"} <= values
    assert not {"true", "3000", "", "shouldnotbeused", "fromnodemodules"} & values


def test_an_env_value_that_only_names_a_project_file_or_folder_is_not_a_secret(tmp_path):
    for name in ("checkout", "gateway", "billing"):
        (tmp_path / "src" / name).mkdir(parents=True)
    (tmp_path / ".env").write_text("DB_NAME=checkout\nSTRIPE_SECRET_KEY=gateway\nDB_HOST=localhost\n"
                                   "QUEUE=billing\nBILLING_TOKEN=billing\n")
    values = r.env_values(str(tmp_path))
    assert "checkout" not in values
    assert {"gateway", "localhost", "billing"} <= values  # a secret-named key always wins


def test_a_scope_on_a_folder_named_in_env_survives_the_write(tmp_path):
    (tmp_path / "src" / "checkout").mkdir(parents=True)
    (tmp_path / ".env").write_text("DB_NAME=checkout\nDB_PASSWORD=hunter22\n")
    target = tmp_path / ".claude" / "rules" / "nsit-src-checkout.md"
    r.safe_write(str(target), '---\npaths:\n  - "src/checkout/**"\n---\nnot hunter22\n', str(tmp_path))
    out = target.read_text()
    assert '"src/checkout/**"' in out and "hunter22" not in out


# --- the one write function -------------------------------------------------

def test_safe_write_redacts_and_writes_atomically(tmp_path):
    (tmp_path / ".env").write_text("SECRET_WORD=marmalade42\n")
    target = tmp_path / ".claude" / "nsit" / "ledger.json"
    r.safe_write(str(target), "remember marmalade42 and DB_PASSWORD=hunter2", str(tmp_path))
    out = target.read_text()
    assert "marmalade42" not in out and "hunter2" not in out
    assert [p.name for p in target.parent.iterdir()] == ["ledger.json"]


def test_only_safe_write_opens_files_for_writing():
    src_dir = os.path.join(REPO, "solution", "nsit")
    writers = re.compile(r"open\([^)]*['\"][wax]\+?b?['\"]|\.write_text\(|\.write_bytes\(|os\.replace\(|shutil\.(copy|move)")
    offenders = []
    for name in sorted(os.listdir(src_dir)):
        if not name.endswith(".py"):
            continue
        for i, line in enumerate(open(os.path.join(src_dir, name)), 1):
            if writers.search(line) and name != "redact.py":
                offenders.append("%s:%d" % (name, i))
    assert offenders == []


def test_kit_pattern_oracle_works():
    """Guard for the oracle above: it must flag a raw key, or the tests prove nothing."""
    assert kit_flags("sk-" + "ant-" + "A1b2" * 8)
    assert kit_flags("postgres://admin:" + "pw-123x" + "@db.example.com/app")
    assert not kit_flags("Run tests with npm run test:unit")
