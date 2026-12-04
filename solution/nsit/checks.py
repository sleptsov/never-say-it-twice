"""Matching: which rules apply to a file, a command or a prompt, and which instruction lines say the same thing."""
import os
import re

# --- scope ----------------------------------------------------------------------

def _glob_re(glob):
    out, i = "", 0
    while i < len(glob):
        if glob.startswith("**/", i):
            out, i = out + "(?:.*/)?", i + 3
        elif glob.startswith("**", i):
            out, i = out + ".*", i + 2
        elif glob[i] == "*":
            out, i = out + "[^/]*", i + 1
        elif glob[i] == "?":
            out, i = out + "[^/]", i + 1
        else:
            out, i = out + re.escape(glob[i]), i + 1
    return re.compile(out + r"\Z")


def path_matches(globs, rel):
    """rel is a path relative to the project root, with forward slashes."""
    return any(_glob_re(g).match(rel) for g in globs)


def command_matches(patterns, command):
    """A pattern is words that must appear in a row, at the start of a command or after a separator; * is any word part."""
    for p in patterns:
        words = [re.escape(w).replace(r"\*", r"\S*") for w in p.split()]
        if words and re.search(r"(?:^|[\s;&|(`])" + r"\s+".join(words) + r"(?=$|[\s;&|)`])", command):
            return True
    return False


# A block pattern must never stop everyday reading and looking around.
_EVERYDAY = ["ls", "ls -la", "pwd", "cd src", "cat README.md", "echo ok", "git status", "git diff", "git log",
             "grep -r x .", "head -n 5 x", "nsit list"]


def too_broad_command(pattern):
    return command_matches([pattern], "") or any(command_matches([pattern], c) for c in _EVERYDAY)


def too_broad_path(glob):
    """True for a glob that matches about everything, such as ** or **/*."""
    return all(path_matches([glob], p) for p in ("package.json", "src/index.js", "docs/guide/intro.md"))


GENERIC_FOLDERS = {"src", "lib", "app", "apps", "packages", "source", "test", "tests", "spec", "specs", "docs",
                   "components", "modules", "pkg", "internal", "cmd", "main", "public", "static", "assets", "index"}


def folder_words(globs):
    """The word a person would use for a scoped area: src/checkout/** -> checkout."""
    words = set()
    for g in globs:
        parts = [p for p in g.split("/") if p and not any(c in p for c in "*?[")]
        for part in reversed(parts):
            name = os.path.splitext(part)[0].lower()
            if name not in GENERIC_FOLDERS and len(name) >= 3:
                words.add(name)
                break
    return words


def mentioned(words, text):
    return {w for w in words if re.search(r"\b%s\b" % re.escape(w), text, re.I)}


# --- lines that say the same thing ------------------------------------------------

_STOP = set("""a an the and or not no nor but if then else when while for to of in on at by with from into as is are was
were be been being it its this that these those there here we our us you your i me my they them their he she his her
use uses using used should must never always don dont do does did can cannot will would shall may might keep make sure
only all any each every instead prefer rather than also just please now new old project code file files folder rule
rules thing things way src lib app apps packages pkg""".split())


def tokens(text):
    out = set()
    for w in re.findall(r"[a-z0-9]+(?:[-_][a-z0-9]+)*", text.lower()):
        if w in _STOP or (len(w) < 3 and not any(c.isdigit() for c in w)):
            continue
        if len(w) > 4 and w.endswith("s") and not w.endswith("ss"):
            w = w[:-1]
        out.add(w)
    return out


def overlaps(a, b):
    ta, tb = tokens(a), tokens(b)
    shared = ta & tb
    return bool(shared) and (len(shared) >= 2 or len(shared) / min(len(ta), len(tb)) >= 0.5)


_SKIP_DIRS = {".git", "node_modules", ".venv", "venv", "vendor", "dist", "build", "target", "__pycache__", ".next"}


def instruction_files(root, marker, depth=3):
    """The project's own instruction files (relative paths). Files this plugin generates are left out:
    their rules are in the ledger."""
    found = []
    for name in ("CLAUDE.md", "CLAUDE.local.md", os.path.join(".claude", "CLAUDE.md")):
        if os.path.isfile(os.path.join(root, name)):
            found.append(name)
    rules_dir = os.path.join(root, ".claude", "rules")
    for here, dirs, files in os.walk(rules_dir):
        for f in sorted(files):
            path = os.path.join(here, f)
            if f.endswith(".md") and marker not in open(path, encoding="utf-8", errors="replace").read():
                found.append(os.path.relpath(path, root))
    for here, dirs, files in os.walk(root):
        rel = os.path.relpath(here, root)
        dirs[:] = sorted(d for d in dirs if d not in _SKIP_DIRS and not d.startswith("."))
        if rel != "." and rel.count(os.sep) + 1 >= depth:
            dirs[:] = []
        if rel != "." and "CLAUDE.md" in files:
            found.append(os.path.join(rel, "CLAUDE.md"))
    return found


def instruction_lines(root, marker):
    """(file, line number, text) for every instruction line: not headings, code, comments or frontmatter."""
    out = []
    for rel in instruction_files(root, marker):
        lines = open(os.path.join(root, rel), encoding="utf-8", errors="replace").read().splitlines()
        fenced = front = False
        for n, line in enumerate(lines, 1):
            s = line.strip()
            if n == 1 and s == "---":
                front = True
                continue
            if front:
                front = s != "---"
                continue
            if s.startswith(("```", "~~~")):
                fenced = not fenced
                continue
            if fenced or not s or s.startswith(("#", "<!--", "|", ">")) or set(s) <= set("-=*_ "):
                continue
            out.append((rel, n, re.sub(r"^(?:[-*+]|\d+[.)])\s+", "", s)))
    return out
