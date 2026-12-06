"""Keep secrets out of everything the plugin writes.

safe_write() is the only function in the plugin that writes a file. It redacts the final text,
so no caller can skip it. Over-redacting costs a word in a rule; a leak costs everything.
"""
import json
import math
import os
import re
import tempfile

MARK = "[redacted]"

# Token shapes. The first group is the kit's own ./check list.
_TOKENS = [
    r"sk-(?:ant-)?[A-Za-z0-9_-]{20,}",
    r"(?:ghp|gho|ghs|ghu|ghr)_[A-Za-z0-9]{30,}",
    r"github_pat_[A-Za-z0-9_]{30,}",
    r"npm_[A-Za-z0-9]{30,}",
    r"AKIA[0-9A-Z]{16}",
    r"xox[abprs]-[A-Za-z0-9-]{10,}",
    r"[Bb]earer [A-Za-z0-9._~+/-]{20,}",
    r"\b[sr]k_(?:live|test)_[A-Za-z0-9]{10,}",
    r"AIza[0-9A-Za-z_-]{35}",
    r"glpat-[A-Za-z0-9_-]{20,}",
    r"\bhf_[A-Za-z0-9]{30,}",
    r"eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}",
    r"https://hooks\.slack\.com/services/[A-Za-z0-9/]+",
]
_TOKEN_RE = re.compile("|".join("(?:%s)" % t for t in _TOKENS))
_PEM_RE = re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(?:-----END [A-Z ]*PRIVATE KEY-----|\Z)", re.S)
_URL_CRED_RE = re.compile(r"\b([a-z][a-z0-9+.-]*://)[^/\s:@]+:[^/\s@]+@")

_SECRET_NAME = r"[A-Za-z0-9_]*(?:SECRET|TOKEN|PASSWORD|PASSWD|PASSPHRASE|PWD|API_?KEY|ACCESS_?KEY|PRIVATE_?KEY|CREDENTIALS?)[A-Za-z0-9_]*"
_VALUE = r"(\"[^\"\n]*\"|'[^'\n]*'|[^\s,;)\"']*[^\s,;)\"'.])"  # a full stop ends the sentence, not the value
_ASSIGN_RE = re.compile(r"\b(%s\s*[=:]\s*)%s" % (_SECRET_NAME, _VALUE), re.I)
_PROSE_RE = re.compile(r"\b((?:password|passphrase|passwd|secret|token|api[ _-]?key|access[ _-]?key)\s+(?:is|was)\s+)%s" % _VALUE, re.I)
# Words that follow "token is" / "password:" in ordinary rules and are never the secret itself.
_NOT_SECRET = {"stored", "kept", "set", "required", "missing", "invalid", "expired", "valid", "used", "needed",
               "rotated", "read", "loaded", "never", "always", "empty", "null", "none", "not", "the", "a", "an",
               "in", "from", "only", "optional", "sent", "passed", "checked", "generated", "created", "saved"}

_WORDISH_RE = re.compile(r"[A-Za-z0-9_+=-]{20,}")
_HEX_RE = re.compile(r"\b[0-9a-fA-F-]{32,}\b")

_ENV_SKIP_DIRS = {".git", "node_modules", ".venv", "venv", "vendor", "dist", "build", "target", "__pycache__", ".next"}
_ENV_TEMPLATES = (".example", ".sample", ".template", ".dist")


def _entropy(s):
    return -sum(s.count(c) / len(s) * math.log2(s.count(c) / len(s)) for c in set(s))


def _looks_random(word):
    if MARK in word:
        return False
    digits = sum(c.isdigit() for c in word)
    return (any(c.isupper() for c in word) and any(c.islower() for c in word)
            and digits >= 3 and _entropy(word) >= 3.5)


def _value(m, keep):
    value = m.group(2)
    bare = value.strip("\"'")
    if MARK in value or not bare or bare[0] in "$<{" or bare.lower() in _NOT_SECRET:
        return m.group(0)
    return keep + MARK


def redact(text, env_values=()):
    """Return text with every secret replaced by MARK. Safe to run twice."""
    for v in sorted(env_values, key=len, reverse=True):
        for form in {v, json.dumps(v)[1:-1]}:
            text = text.replace(form, MARK)
    text = _PEM_RE.sub(MARK, text)
    text = _URL_CRED_RE.sub(lambda m: m.group(1) + MARK + "@", text)
    text = _TOKEN_RE.sub(MARK, text)
    text = _ASSIGN_RE.sub(lambda m: _value(m, m.group(1)), text)
    text = _PROSE_RE.sub(lambda m: _value(m, m.group(1)), text)
    text = _WORDISH_RE.sub(lambda m: MARK if _looks_random(m.group(0)) else m.group(0), text)
    text = _HEX_RE.sub(lambda m: MARK if any(c.isdigit() for c in m.group(0)) else m.group(0), text)
    return text


def _parse_env(path):
    values = set()
    try:
        lines = open(path, encoding="utf-8", errors="replace").read().splitlines()
    except OSError:
        return values
    for line in lines:
        line = line.strip()
        if line.startswith("export "):
            line = line[7:].lstrip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        value = value.strip()
        if value and value[0] in "\"'" and value[0] in value[1:]:
            value = value[1:value.index(value[0], 1)]
        else:
            value = value.split(" #")[0].strip()
        secret_name = re.fullmatch(_SECRET_NAME, key.strip(), re.I)
        if value.lower() in ("true", "false", "yes", "no", "null", "none"):
            continue
        if len(value) >= 6 or (len(value) >= 4 and secret_name):
            values.add((value, bool(secret_name)))
    return values


def env_values(root, depth=3):
    """Every value in the project's .env files, read in memory only, so it can never be written. A value that only
    names a file or folder of the project (DB_NAME=checkout) is left out unless its key names a secret: the project
    shows that name already, and redacting it would break a rule's paths: src/checkout/**."""
    values, names = set(), set()
    root = os.path.abspath(root)
    for here, dirs, files in os.walk(root):
        names.update(dirs, files)
        rel = os.path.relpath(here, root)
        if rel != "." and rel.count(os.sep) + 1 >= depth:
            dirs[:] = []
        dirs[:] = [d for d in dirs if d not in _ENV_SKIP_DIRS]
        for f in files:
            if f.startswith(".env") and not f.endswith(_ENV_TEMPLATES):
                values |= _parse_env(os.path.join(here, f))
    return {v for v, secret in values if secret or v not in names}


def safe_write(path, text, root):
    """The plugin's only file write: redact the final text, then replace the file atomically."""
    text = redact(text, env_values(root))
    folder = os.path.dirname(path)
    os.makedirs(folder, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=folder, prefix=".nsit-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def remove_lines(path, numbers):
    """Remove whole lines (1-based) from a file the person owns, such as CLAUDE.md, and change nothing else.

    Not redacted: the result is the old file minus lines, so it cannot gain a secret, and rewriting the
    person's other lines would be a change nobody proposed. Returns the removed lines.
    """
    with open(path, encoding="utf-8", newline="") as f:  # newline="": keep \r\n line endings as they are
        lines = f.read().splitlines(True)
    removed = [lines[n - 1].rstrip("\r\n") for n in sorted(numbers)]
    keep = [line for i, line in enumerate(lines, 1) if i not in set(numbers)]
    folder = os.path.dirname(path) or "."
    fd, tmp = tempfile.mkstemp(dir=folder, prefix=".nsit-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as f:
            f.write("".join(keep))
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise
    return removed


def safe_remove(path):
    """Delete a file the plugin generated. Kept next to safe_write so all file changes live here."""
    if os.path.exists(path):
        os.unlink(path)
