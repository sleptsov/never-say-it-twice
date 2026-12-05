"""Matching: which rules apply to a file, a command or a prompt, and which instruction lines say the same thing."""
import datetime
import json
import os
import re
import subprocess
import time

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


# Words that tie lines together without saying they agree or clash: "npm start" and "pnpm install" share only npm.
WEAK = set("npm pnpm yarn npx bun run git pip uv make cargo docker".split())  # not node or python: versions clash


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


# --- when a rule ends (until) -----------------------------------------------------

CHECK_RE = re.compile(r"\b(date|tag|merged|path-exists|path-missing):\s?([^\s,;()]+)", re.I)


def git(root, *args, timeout=5):
    """stdout of a git command in the project, or None if it failed (no git, not a repository, a no answer)."""
    try:
        p = subprocess.run(["git", "-C", root] + list(args), capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError):
        return None
    return p.stdout.strip() if p.returncode == 0 else None


def _refs(root, *refs):
    out = git(root, "for-each-ref", "--format=%(refname)", *refs) or ""
    return [r for r in out.splitlines() if r in refs]


def main_refs(root):
    """The refs a branch gets merged into: the default branch, here and on origin."""
    head = git(root, "symbolic-ref", "-q", "refs/remotes/origin/HEAD") or ""
    names = [head[len("refs/remotes/origin/"):]] if head.startswith("refs/remotes/origin/") else []
    names = list(dict.fromkeys(names + ["main", "master"]))
    return _refs(root, *["refs/%s/%s" % (where, n) for n in names for where in ("heads", "remotes/origin")])


def merged(root, branch):
    """(True | "maybe" | False | None, why) for until merged:<branch>. Compared with main or master, never HEAD:
    with the branch checked out, HEAD contains it at once."""
    targets = main_refs(root)
    if not targets:
        return None, "there is no main or master branch to merge into"
    tips = [t for t in _refs(root, "refs/heads/" + branch, "refs/remotes/origin/" + branch) if t not in targets]
    short = lambda ref: re.sub(r"^refs/(heads|remotes)/", "", ref)  # noqa: E731
    for tip in tips:
        for target in targets:
            if git(root, "merge-base", "--is-ancestor", tip, target) is not None:
                return True, "%s is merged into %s" % (branch, short(target))
    for tip in tips:
        for target in targets:
            base = git(root, "merge-base", tip, target)
            files = (git(root, "diff", "--name-only", base, tip) or "").splitlines() if base else []
            if files and git(root, "diff", "--quiet", tip, target, "--", *files) is not None:
                return "maybe", "%s's changes are all in %s, but it was not merged (a squash merge?)" % (branch, short(target))
    if tips:
        return False, "%s is not merged yet" % branch
    subjects = git(root, "log", "--merges", "--format=%s", "-n", "2000", *targets) or ""
    b = re.escape(branch)
    if re.search(r"^Merge (?:remote-tracking )?branch '(?:origin/)?%s'|^Merge pull request #\d+ from [^/\s]+/%s$" % (b, b),
                 subjects, re.M):
        return True, "%s was merged (its merge commit is in the history) and the branch is gone" % branch
    return "maybe", "the branch %s is gone: deleted after a merge, or never here" % branch


def condition(root, check):
    """Whether a rule's check holds now: (True, why), ("maybe", why), (False, why), or (None, why) when it
    can't be checked here. date:D ends the rule on day D."""
    m = CHECK_RE.fullmatch(check.strip())
    if not m:
        return None, "%s is not a check" % check
    kind, value = m.group(1).lower(), m.group(2)
    if kind == "date":
        try:
            day = datetime.date.fromisoformat(value)
        except ValueError:
            return None, "%s is not a date (YYYY-MM-DD)" % value
        return datetime.date.today() >= day, "it is %s" % datetime.date.today().isoformat()
    if kind in ("path-exists", "path-missing"):
        exists = os.path.exists(os.path.join(root, value))
        return exists == (kind == "path-exists"), "%s %s" % (value, "exists" if exists else "does not exist")
    if git(root, "rev-parse", "--verify", "-q", "HEAD") is None:
        return None, "not a git repository with commits"
    if kind == "tag":
        found = git(root, "rev-parse", "--verify", "-q", "refs/tags/" + value) is not None
        return found, "tag %s %s" % (value, "exists" if found else "does not exist yet")
    return merged(root, value)


def infer_check(root, until):
    """The check an until: names, or "". A check written out (merged:redesign, tag:v2) is used as it is; in words,
    a YYYY-MM-DD date, or "merged" with the name of a branch that exists ("the redesign branch is merged")."""
    m = CHECK_RE.search(until)
    if m:
        return "%s:%s" % (m.group(1).lower(), m.group(2).strip("`'\".").rstrip("/"))
    date = re.search(r"\b\d{4}-\d{2}-\d{2}\b", until)
    if date:
        return "date:" + date.group(0)
    if re.search(r"\bmerg", until, re.I):
        out = git(root, "for-each-ref", "--format=%(refname:short)", "refs/heads", "refs/remotes/origin") or ""
        branches = {re.sub(r"^origin/", "", b) for b in out.splitlines()} - {"main", "master", "HEAD", "origin"}
        for word in re.findall(r"[A-Za-z0-9][\w./-]*", until):
            if word.rstrip(".") in branches:
                return "merged:" + word.rstrip(".")
    return ""


# --- lines gone stale (the code moved) ----------------------------------------------

_EXTS = set("js jsx ts tsx mjs cjs json md mdx py rb go rs java kt swift c h cc cpp cs php vue svelte css scss html "
            "yml yaml toml ini cfg sh sql txt lock xml gradle".split())
_SCRIPT_RE = re.compile(r"(?:npm|pnpm|yarn|bun) run ([\w:.-]+)|(npm|pnpm|yarn) ([\w:.-]+)")
_PM_BUILTINS = {"install", "i", "add", "remove", "rm", "ci", "exec", "dlx", "x", "init", "create", "update", "up",
                "upgrade", "outdated", "audit", "why", "list", "ls", "link", "publish", "help", "config", "store",
                "dedupe", "prune", "import", "global", "info", "version", "pack", "login", "whoami"}


# A path named to say it is absent or old is not stale: "there is no `pyproject.toml`", "(was `lib/api/`)".
_ABSENT_BEFORE = re.compile(r"\b(?:no|not|never|without|instead of|rather than|replaced|replaces|was|were|old|legacy|"
                            r"formerly|removed|deleted|dropped)\s+(?:a |an |the |any )?$", re.I)
_ABSENT_AFTER = re.compile(r"^\s*(?:is |was |are |were |has been |have been )?(?:gone|removed|deleted|no longer)\b", re.I)


def anchors(text):
    """What a line names that must exist: [(kind, name)] for its backticked paths, package scripts and make targets."""
    found = []
    for m in re.finditer(r"`([^`\n]+)`", text):
        span = m.group(1).strip()
        if _ABSENT_BEFORE.search(text[:m.start()]) or _ABSENT_AFTER.match(text[m.end():]):
            continue
        m = _SCRIPT_RE.match(span)
        if m and (m.group(1) or m.group(3) in ("test", "start") or (m.group(2) != "npm" and m.group(3) not in _PM_BUILTINS)):
            found.append(("script", m.group(1) or m.group(3)))
        elif re.match(r"make [\w.-]+$", span):
            found.append(("make", span.split()[1]))
        elif not m and not span.startswith("make "):
            path = path_part(span)
            if path:
                found.append(("path", path))
    return found


def path_part(span):
    """The part of a backticked span that must exist if it is a path: src/cart/ for `src/cart/**`, else ""."""
    s = re.sub(r"^\./", "", span)
    if re.search(r"\s|:|//|[{}<>$~@]", s) or s.startswith(("/", "-")):
        return ""
    if re.search(r"[*?\[]", s):
        s = re.split(r"[*?\[]", s)[0]
        s = s[:s.rfind("/") + 1]
    named_file = "." in s and s.rsplit(".", 1)[1].lower() in _EXTS and not s.startswith(".")
    return s if s and ("/" in s.rstrip("/") or s.endswith("/") or named_file) else ""


def project_facts(root):
    """What anchors are checked against, read once: package.json scripts, Makefile targets, whether git works."""
    facts = {"scripts": None, "targets": None, "deadline": time.time() + 3,
             "git": git(root, "rev-parse", "--verify", "-q", "HEAD") is not None}
    try:
        with open(os.path.join(root, "package.json"), encoding="utf-8") as f:
            facts["scripts"] = set(json.load(f).get("scripts") or {})
    except (OSError, ValueError, AttributeError):
        pass
    try:
        with open(os.path.join(root, "Makefile"), encoding="utf-8", errors="replace") as f:
            facts["targets"] = set(re.findall(r"^([\w.-]+)\s*::?(?!=)", f.read(), re.M))
    except OSError:
        pass
    return facts


def problems(root, here, named, facts):
    """Why a line is stale: what it names that is gone. here: the folder of its instruction file.
    A path counts only if git knows it from history: never-built folders and package subpaths are not stale."""
    out = []
    for kind, name in named:
        if kind == "script" and facts["scripts"] is not None and name not in facts["scripts"]:
            out.append("script %s is not in package.json" % name)
        elif kind == "make" and facts["targets"] is not None and name not in facts["targets"]:
            out.append("make target %s is not in the Makefile" % name)
        elif kind == "path" and facts["git"] and time.time() >= facts["deadline"]:
            facts["timed_out"] = True  # a partial answer: the caller must not compare it with a full one
        elif kind == "path" and facts["git"]:
            paths = list(dict.fromkeys([name.rstrip("/"), os.path.join(here, name).rstrip("/")]))
            if not any(os.path.exists(os.path.join(root, p)) for p in paths) and \
                    git(root, "rev-list", "-1", "HEAD", "--", *paths, timeout=2):
                out.append("%s no longer exists" % name)
    return out
