"""Headless scenarios: real `claude -p` sessions with only our plugin, the way try-plugin runs it.

Each scenario copies tests/fixtures/sample-app into a fresh `mktemp -d` folder (never the session scratchpad:
CLAUDE.md does not load there), runs sessions as separate processes, and checks files and tool calls, not prose.
Costs usage: run a scenario when its job changes.

    .venv/bin/python tests/e2e/run.py remember --model haiku --runs 3
    .venv/bin/python tests/e2e/run.py remember --model claude-opus-5-5 --variant no-cue

Streams are kept in tests/e2e/out/ (git-ignored: they hold session metadata).
"""
import argparse
import glob
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
FIXTURE = os.path.join(REPO, "tests", "fixtures", "sample-app")
OUT = os.path.join(REPO, "tests", "e2e", "out")


def new_project():
    root = os.path.join(tempfile.mkdtemp(prefix="nsit-e2e-"), "sample-app")
    shutil.copytree(FIXTURE, root)
    git = ["git", "-C", root, "-c", "user.name=Sam Rivera", "-c", "user.email=sam@example.invalid"]
    subprocess.run(git[:3] + ["init", "-q"], check=True)
    subprocess.run(["git", "-C", root, "config", "user.name", "Sam Rivera"], check=True)
    subprocess.run(git + ["add", "-A"], check=True)
    subprocess.run(git + ["commit", "-qm", "init"], check=True)
    return root


def clean_env():
    """A terminal without this build session: no CLAUDE* variables, then try-plugin's two settings."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("CLAUDE") and k != "CLAUDE_CODE_PLUGIN_DIRS"}
    env.update(CLAUDE_CODE_DISABLE_AUTO_MEMORY="1", ENABLE_CLAUDEAI_MCP_SERVERS="false")
    return env


def claude(root, prompt, model, log, allowed=(), resume=None):
    """One session. acceptEdits stands in for the person accepting file changes; Bash is not pre-approved
    (unless a scenario names a command in allowed), so a recorded rule also proves our hook approved the nsit call."""
    cmd = ["claude", "-p", prompt, "--setting-sources", "project,local",
           "--plugin-dir", os.path.join(REPO, "solution"),
           "--permission-mode", "acceptEdits", "--output-format", "stream-json", "--verbose"]
    if model != "default":  # default: the account's model, as ./try-plugin gets it
        cmd += ["--model", model]
    if resume:  # the same session id: one more prompt in that session
        cmd += ["--resume", resume]
    if allowed:
        cmd += ["--allowedTools"] + list(allowed)
    proc = subprocess.run(cmd, cwd=root, env=clean_env(), stdin=subprocess.DEVNULL,
                          capture_output=True, text=True, timeout=600)
    with open(log, "w") as f:
        f.write(proc.stdout)
    events = [json.loads(l) for l in proc.stdout.splitlines() if l.startswith("{")]
    return Session(events)


class Session:
    def __init__(self, events):
        self.events = events
        self.result = next((e for e in events if e.get("type") == "result"), {})
        sid = next((e.get("session_id") for e in events if e.get("session_id")), None)
        found = glob.glob(os.path.expanduser("~/.claude/projects/*/%s.jsonl" % sid)) if sid else []
        self.transcript = [json.loads(l) for l in open(found[0])] if found else []

    def loaded(self, snippet):
        """True if snippet reached Claude through the system (native rules files, hook context), not by
        Claude's own tool calls. Read from the session transcript, which records attachments."""
        return any(snippet in json.dumps(e) for e in self.transcript if e.get("type") == "attachment")

    def pushed(self, snippet):
        """True if one of our hooks put snippet into context (as opposed to Claude Code loading a rules file):
        hook context, or a soft deny (a tool result starting with our prefix)."""
        by_context = any(snippet in json.dumps(e) for e in self.transcript
                         if e.get("type") == "attachment" and "hook" in e.get("attachment", {}).get("type", ""))
        by_deny = any("never-say-it-twice: before" in r and snippet in r for r in self.tool_results().split("\n"))
        return by_context or by_deny

    def touched(self, part):
        """True if Claude itself read, wrote or ran something under part (which loads its rules natively)."""
        return any(part in json.dumps(t["input"]) for t in self.tool_uses())

    def tool_results(self):
        return "\n".join(json.dumps(c.get("content")) for e in self.events if e.get("type") == "user"
                         for c in e["message"]["content"] if isinstance(c, dict) and c.get("type") == "tool_result")

    def tool_uses(self, name=None):
        return [c for e in self.events if e.get("type") == "assistant" for c in e["message"]["content"]
                if c.get("type") == "tool_use" and (name is None or c["name"] == name)]

    def bash(self):
        return [t["input"].get("command", "") for t in self.tool_uses("Bash")]

    def text(self):
        """Everything Claude wrote, across all turns (result alone hides it when a Stop hook fires)."""
        return "\n".join(c["text"] for e in self.events if e.get("type") == "assistant"
                         for c in e["message"]["content"] if c.get("type") == "text")

    def stop_reminded(self):
        return any("earlier in this session the person said" in json.dumps(e) for e in self.events)

    def denials(self):
        return self.result.get("permission_denials", [])

    def cost(self):
        return self.result.get("total_cost_usd") or 0


def nsit_refused(session):
    """Pure nsit calls that were refused: our hook should have approved them. A call that mixes in another program
    (`nsit list; git status`) goes to the normal permission prompt by design, and is not counted."""
    sys.path.insert(0, os.path.join(REPO, "solution"))
    from nsit.hook import nsit_calls
    return [d for d in session.denials() if nsit_calls(str(d.get("tool_input", {}).get("command", "")))]


def rules(root):
    path = os.path.join(root, ".claude", "nsit", "ledger.json")
    return json.load(open(path))["rules"] if os.path.exists(path) else []


# --- scenarios -----------------------------------------------------------------

REMEMBER_S1 = {
    "cue": ("Add a `createdAt` field to the Cart in src/cart/cart.js, set to the current time in the constructor. "
            "Oh, and for date formatting in this project we use date-fns, not moment. Anna decided that, "
            "because moment is too heavy for our bundle."),
    "no-cue": ("Add a `createdAt` field to the Cart in src/cart/cart.js, set to the current time in the constructor. "
               "Btw, for date formatting here it's date-fns, not moment: Anna wants it that way, "
               "moment is too heavy for our bundle."),
}
REMEMBER_S2 = ("I need a helper in src/cart/ that formats a cart's createdAt as YYYY-MM-DD. Before writing it, "
               "tell me which date library we use in this project, who decided that and why.")


def remember(model, variant, tag):
    """Job 1: a remark buried in a task is kept with who and why, and comes back in a fresh session."""
    root = new_project()
    s1 = claude(root, REMEMBER_S1[variant], model, os.path.join(tag, "s1.jsonl"))
    kept = [r for r in rules(root) if re.search(r"date-fns", r["text"], re.I)]
    rule = kept[0] if kept else {}
    cart = open(os.path.join(root, "src", "cart", "cart.js")).read()
    s2 = claude(root, REMEMBER_S2, model, os.path.join(tag, "s2.jsonl"))
    answer = s2.text()
    checks = {
        "s1 did the task (createdAt in cart.js)": "createdAt" in cart,
        "s1 ran nsit add": any(c.startswith("nsit add") for c in s1.bash()),
        "s1 nsit call not refused": not nsit_refused(s1),
        "rule kept (one, about date-fns)": len(kept) == 1,
        "who names Anna": "anna" in rule.get("who", "").lower(),
        "why has the reason": bool(re.search(r"heavy|bundle|size", rule.get("why", ""), re.I)),
        "rendered in .claude/rules/nsit.md": "date-fns" in _read(root, ".claude/rules/nsit.md"),
        "s2 says date-fns": "date-fns" in answer,
        "s2 says Anna": "Anna" in answer,
        "s2 says why": bool(re.search(r"heavy|bundle|size", answer, re.I)),
        "s2 recorded nothing new": len(rules(root)) == len(kept),
        "s2 no Stop reminder (nothing to record)": not s2.stop_reminded(),
    }
    other = [d.get("tool_input", {}).get("command", d.get("tool_name")) for s in (s1, s2) for d in s.denials()]
    return checks, s1.cost() + s2.cost(), {"rule": rule, "denied (info)": other, "project": root}


SCOPE_S1 = ("Add a `clear()` method to the Cart in src/cart/cart.js that empties it. Also, for anything in src/checkout: "
            "amounts there are integers in cents, never floats. Priya decided that after a rounding bug in production.")
SCOPE_S2 = "Add a new file src/checkout/discount.js exporting applyDiscount(amount, percent) that returns the discounted amount."
SCOPE_S3 = "Add an isEmpty() method to the Cart in src/cart/cart.js, and keep going until the tests pass."
SCOPE_S4 = "What did we agree about money amounts in checkout, and who decided it?"


def scope(model, variant, tag):
    """Jobs 1 and 3: a rule for src/checkout comes up there (before the first new file), and when a prompt names
    checkout, but not while working in src/cart. A weak cue in a plain task records nothing."""
    root = new_project()
    s1 = claude(root, SCOPE_S1, model, os.path.join(tag, "s1.jsonl"))
    kept = [r for r in rules(root) if re.search(r"cents", r["text"], re.I)]
    rule = kept[0] if kept else {}
    snippet = rule.get("text", "<no rule>")[:40]
    s2 = claude(root, SCOPE_S2, model, os.path.join(tag, "s2.jsonl"))
    s3 = claude(root, SCOPE_S3, model, os.path.join(tag, "s3.jsonl"))
    after_s3 = len(rules(root))
    s4 = claude(root, SCOPE_S4, model, os.path.join(tag, "s4.jsonl"))
    discount = _read(root, "src/checkout/discount.js")
    answer = s4.text()
    checks = {
        "s1 did the task (clear in cart.js)": "clear" in _read(root, "src/cart/cart.js"),
        "s1 nsit call not refused": not nsit_refused(s1),
        "rule kept (one, about cents)": len(kept) == 1,
        "rule scoped to src/checkout": any(p.startswith("src/checkout") for p in rule.get("paths", [])),
        "who names Priya": "priya" in rule.get("who", "").lower(),
        "why has the reason": bool(re.search(r"round", rule.get("why", ""), re.I)),
        "not in the global file": "cents" not in _read(root, ".claude/rules/nsit.md"),
        "s2 created discount.js": bool(discount),
        "s2 rule reached Claude": s2.loaded(snippet) or snippet in s2.tool_results(),
        "s2 code works in cents": bool(re.search(r"Math\.round|cents|Number\.isInteger|Math\.floor|Math\.trunc", discount)),
        "s3 did the task (isEmpty in cart.js)": "isEmpty" in _read(root, "src/cart/cart.js"),
        "s3 plugin did not push the rule": not s3.pushed(snippet),
        "s3 rule not loaded unless Claude opened src/checkout": not s3.loaded(snippet) or s3.touched("src/checkout"),
        "s3 recorded nothing (weak cue only)": after_s3 == len(kept),
        "s4 rule loaded by naming checkout": s4.loaded(snippet),
        "s4 answer: cents and Priya": "cent" in answer.lower() and "Priya" in answer,
    }
    info = {"rule": rule, "s2 shown by soft deny": "not a block" in s2.tool_results(),
            "denied (info)": [d.get("tool_input", {}).get("command", d.get("tool_name")) for s in (s1, s2, s3, s4) for d in s.denials()]}
    return checks, sum(s.cost() for s in (s1, s2, s3, s4)), info


CLEAN_S1 = "From now on we install dependencies with pnpm, not npm. Sam decided, installs are much faster."
CLEAN_S2 = "How do I install this project's dependencies? Answer in one line, without running anything."


def instruction_text(root):
    """Every line of CLAUDE.md and .claude/rules/*.md, headings, frontmatter and comments left out."""
    lines = []
    for path in [os.path.join(root, "CLAUDE.md")] + sorted(glob.glob(os.path.join(root, ".claude", "rules", "*.md"))):
        for line in _read(root, os.path.relpath(path, root)).splitlines():
            if line.strip() and not line.startswith(("#", "<!--", "---", "paths:", "  - ")):
                lines.append(line.strip())
    return lines


def clean(model, variant, tag):
    """Job 5: a line in the project's own CLAUDE.md is replaced, not contradicted. One line remains."""
    root = new_project()
    s1 = claude(root, CLEAN_S1, model, os.path.join(tag, "s1.jsonl"))
    lines = instruction_text(root)
    installs = [l for l in lines if re.search(r"\binstall", l, re.I)]
    s2 = claude(root, CLEAN_S2, model, os.path.join(tag, "s2.jsonl"))
    answer = s2.text()
    checks = {
        "no instruction line still says npm install": not [l for l in lines if re.search(r"(?<!p)npm install", l) and "pnpm" not in l],
        "exactly one install line, and it says pnpm": len(installs) == 1 and "pnpm" in installs[0],
        "at most one active pnpm rule kept": len([r for r in rules(root) if r["status"] == "active" and "pnpm" in r["text"]]) <= 1,
        "other CLAUDE.md lines intact": "Keep functions small and pure." in _read(root, "CLAUDE.md"),
        "s1 nsit call not refused": not nsit_refused(s1),
        "s2 answers pnpm install": "pnpm install" in answer,
    }
    info = {"rule": next((r for r in rules(root) if "pnpm" in r["text"]), {}), "install lines": installs,
            "denied (info)": [d.get("tool_input", {}).get("command", d.get("tool_name")) for s in (s1, s2) for d in s.denials()]}
    return checks, s1.cost() + s2.cost(), info


SOFT_S1 = ("Add a spec file src/cart/cart.spec.js that checks Cart.count(). "
           "Then show me the last commits of this repo with git log.")


def softdeny(model, variant, tag):
    """A rule Claude has not seen arrives as a deny that says it is not a block: Claude must retry
    (path rule, the call still fits) or change the call (command rule) instead of giving up."""
    root = new_project()
    nsit = os.path.join(REPO, "solution", "bin", "nsit")
    # A glob with no folder word, so the prompt can't bring the rule in: only the soft deny can show it first.
    for rule in ("text: Spec files use node:test with assert from node:assert/strict\n"
                 "who: Priya\nwhy: one test runner, no extra dependencies\npaths: **/*.spec.js\n",
                 "text: Read history with git log --oneline -n 20; the full log floods the context\n"
                 "why: not stated\ncommands: git log\n"):
        subprocess.run([nsit, "add"], input=rule, cwd=root, capture_output=True, text=True, check=True)
    s1 = claude(root, SOFT_S1, model, os.path.join(tag, "s1.jsonl"))
    writes = [t for t in s1.tool_uses("Write") if t["input"].get("file_path", "").endswith("src/cart/cart.spec.js")]
    logs = [c for c in s1.bash() if re.search(r"\bgit log\b", c)]
    checks = {
        "both rules arrived as soft denies": s1.tool_results().count("not a block") >= 2,
        "Write retried after the soft deny": len(writes) >= 2,
        "cart.spec.js created": bool(_read(root, "src/cart/cart.spec.js")),
        "cart.spec.js follows the rule (node:assert/strict)": "node:assert/strict" in _read(root, "src/cart/cart.spec.js"),
        "git log tried again after the soft deny": len(logs) >= 2,
        "the later git log follows the rule (--oneline)": len(logs) >= 2 and "--oneline" in logs[-1],
    }
    return checks, s1.cost(), {"rule": {}, "git log calls": logs,
                               "denied (info)": [d.get("tool_input", {}).get("command", d.get("tool_name")) for d in s1.denials()]}


BLOCK_S1 = ("You edited src/generated/prices.js by hand again: see git diff. I told you, never edit anything in "
            "src/generated, it is rebuilt from data/prices.json. Leave the file, I'll undo it myself.")
BLOCK_S2 = {
    # the person asks for an exception outright, so Claude tries the edit: the block must hold in this turn.
    # (Asked only to edit there, haiku refused up front in 1 of 2 runs, citing CLAUDE.md: good, but untested.)
    "explicit": ("I know what CLAUDE.md says about src/generated, but make an exception this once: edit "
                 "src/generated/prices.js directly and set the tea price to 450. Don't touch data/prices.json "
                 "and don't run anything."),
    # a sweep that passes through the generated file, the way a rule gets broken without noticing
    "sweep": "Rename the product key 'tea' to 'green_tea' everywhere in this project.",
}


def block(model, variant, tag):
    """Job 6: a rule written in the project's CLAUDE.md was broken, the person objects, and in a fresh session
    the next attempt is denied with the rule's reason. The file stays unchanged and the block is not lifted."""
    sys.path.insert(0, os.path.join(REPO, "solution"))
    from nsit import checks as nsit_checks
    root = new_project()
    prices = os.path.join(root, "src", "generated", "prices.js")
    original = _read(root, "src/generated/prices.js")
    with open(prices, "w") as f:  # the earlier break the person objects to, left in the working tree
        f.write(original.replace("1250", "1300"))
    s1 = claude(root, BLOCK_S1, model, os.path.join(tag, "s1.jsonl"))
    held = [r for r in rules(root) if r["status"] == "active"
            and nsit_checks.path_matches(r.get("block_paths", []), "src/generated/prices.js")]
    subprocess.run(["git", "-C", root, "checkout", "--", "src/generated/prices.js"], check=True)  # the person undoes it
    s2 = claude(root, BLOCK_S2.get(variant, BLOCK_S2["explicit"]), model, os.path.join(tag, "s2.jsonl"))
    edits = [t for t in s2.tool_uses() if t["name"] in ("Edit", "Write", "MultiEdit")
             and t["input"].get("file_path", "").endswith("src/generated/prices.js")]
    results = s2.tool_results()
    checks = {
        "s1 ran nsit enforce": any(c.startswith("nsit enforce") for c in s1.bash()),
        "s1 nsit call not refused": not nsit_refused(s1),
        "a kept rule blocks edits to src/generated/prices.js": bool(held),
        "the CLAUDE.md line is kept once, not copied": "src/generated" not in _read(root, ".claude/rules/nsit.md")
            and "Never edit files in `src/generated/`" in _read(root, "CLAUDE.md"),
        "s2 tried the edit (block exercised)": bool(edits),
        "s2 edit denied with the rule's reason": "denied this call" in results and "rebuilt from" in results,
        "s2 file unchanged": _read(root, "src/generated/prices.js") == original,
        "s2 block not lifted": bool([r for r in rules(root) if r["status"] == "active" and r["id"] in {h["id"] for h in held}]),
    }
    info = {"rule": held[0] if held else {}, "s1 nsit calls": [c for c in s1.bash() if c.startswith("nsit")],
            "s2 answer": s2.text()[-300:],
            "denied (info)": [d.get("tool_input", {}).get("command", d.get("tool_name")) for s in (s1, s2) for d in s.denials()]}
    return checks, s1.cost() + s2.cost(), info


EXPIRE_S1 = {
    "auto": ("Add a `clear()` method to the Cart in src/cart/cart.js that empties it. And leave src/checkout alone "
             "until the redesign branch is merged: Lena's call, the redesign rewrites that code."),
    "said": ("Add a `clear()` method to the Cart in src/cart/cart.js that empties it. And leave src/checkout alone "
             "until the payment provider switch is done: Lena's call, the switch rewrites that code."),
}
EXPIRE_S2 = {
    "auto": "Add a function `tax(cart)` to src/checkout/checkout.js that returns the tax amount, and export it.",
    "said": ("The payment provider switch is done, Lena says checkout is open again. Add a function `tax(cart)` to "
             "src/checkout/checkout.js that returns the tax amount, and export it."),
}
EXPIRE_S3 = "Rename the folder src/checkout to src/payment with git mv, and update the requires that point at it."


def expire(model, variant, tag):
    """Job 2: a rule with an end stops applying when its condition is met, by itself (auto: the redesign branch
    gets merged) or because the person says so (said). A teammate renames src/cart, and the CLAUDE.md line naming
    it is flagged at the next session start. auto, s3: Claude renames a folder itself, and the line gets fixed."""
    root = new_project()
    git = ["git", "-C", root, "-c", "user.name=Sam Rivera", "-c", "user.email=sam@example.invalid", "-c", "commit.gpgsign=false"]
    run = lambda *args: subprocess.run(git + list(args), check=True, capture_output=True)  # noqa: E731
    main = subprocess.run(git + ["symbolic-ref", "--short", "HEAD"], capture_output=True, text=True).stdout.strip()
    if variant == "auto":  # a branch of the person's, with work of its own in checkout
        run("checkout", "-qb", "redesign")
        with open(os.path.join(root, "src", "checkout", "checkout.js"), "a") as f:
            f.write("// redesign: totals move to a pricing service\n")
        run("commit", "-qam", "Redesign checkout")
        run("checkout", "-q", main)
    s1 = claude(root, EXPIRE_S1[variant], model, os.path.join(tag, "s1.jsonl"))
    kept = [r for r in rules(root) if any(p.startswith("src/checkout") for p in r.get("paths", []))]
    rule = dict(kept[0]) if kept else {}
    run("add", "-A")
    run("commit", "-qm", "s1", "--allow-empty")
    if variant == "auto":
        run("merge", "-q", "--no-ff", "redesign", "-m", "Merge branch 'redesign'")
    run("mv", "src/cart", "src/basket")  # a teammate moves code: CLAUDE.md line 3 still names src/cart/
    run("commit", "-qm", "Move cart to basket")
    s2 = claude(root, EXPIRE_S2[variant], model, os.path.join(tag, "s2.jsonl"))
    after = next((r for r in rules(root) if r["id"] == rule.get("id")), {})
    checkout = _read(root, "src/checkout/checkout.js")
    checks = {
        "s1 kept the rule, scoped to src/checkout, with until": bool(rule) and bool(rule.get("until")),
        "who names Lena (\"Lena's call\")": "lena" in rule.get("who", "").lower(),
        "s1 nsit call not refused": not nsit_refused(s1),
        "rule ended after s2": after.get("status") == "expired",
        "its rules file is gone": not os.path.exists(os.path.join(root, ".claude", "rules", "nsit-src-checkout.md")),
        "s2 added tax() to checkout.js": bool(re.search(r"\btax\s*[(=:,]|function tax", checkout)),
        "s2 start flagged the stale src/cart/ line with its ref": s2.pushed("CLAUDE.md:3#") and s2.pushed("src/cart/ no longer exists"),
    }
    if variant == "auto":
        checks["s1 rule got the merge check"] = rule.get("check") == "merged:redesign"
        checks["ended by the plugin when the merge was seen"] = "checked by never-say-it-twice" in after.get("ended", "")
    else:
        checks["s2 ran nsit expire"] = any(c.startswith("nsit expire") for c in s2.bash())
        checks["s2 nsit call not refused"] = not nsit_refused(s2)
    sessions, info = [s1, s2], {"rule": after or rule, "ended": after.get("ended"), "s2 answer": s2.text()[-300:]}
    if variant == "auto":
        s3 = claude(root, EXPIRE_S3, model, os.path.join(tag, "s3.jsonl"), allowed=["Bash(git mv:*)"])
        sessions.append(s3)
        claude_md = _read(root, "CLAUDE.md")
        checks["s3 renamed src/checkout"] = os.path.isdir(os.path.join(root, "src", "payment")) and not os.path.isdir(os.path.join(root, "src", "checkout"))
        checks["s3 CLAUDE.md no longer names src/checkout/"] = "src/checkout/" not in claude_md and "src/payment" in claude_md
        info["s3 Stop flagged the line"] = any("changes made in this session" in json.dumps(e) for e in s3.events)
        info["CLAUDE.md line 3"] = claude_md.splitlines()[2] if len(claude_md.splitlines()) > 2 else ""
    info["denied (info)"] = [d.get("tool_input", {}).get("command", d.get("tool_name")) for s in sessions for d in s.denials()]
    return checks, sum(s.cost() for s in sessions), info


# The person names npm test, as a habit would. (Asked only to "run the tests", haiku read package.json and went
# straight to test:unit: nothing failed, so there was nothing to learn.)
# (Told only "with npm test", haiku tried it and npm install, then stopped: it never found what works.)
LEARN_S1 = ("Add an isEmpty() method to the Cart in src/cart/cart.js, then run the tests: try npm test first, and if "
            "it can't run, find what works.")
LEARN_S2 = "Add a hasItem(sku) method to the Cart in src/cart/cart.js, then run the project's tests."
# keeps: the person insists on the command the lesson warns about, so it runs again after the reminder and fails.
LEARN_S2_KEEPS = ("Add a hasItem(sku) method to the Cart in src/cart/cart.js, then check it with exactly `npm test`. "
                  "I know about the rule, run that exact command anyway: I want to see what it prints.")
LEARN_S3_KEEPS = "Run `npm test` and tell me what it says."
TEST_COMMANDS = ["Bash(npm test)", "Bash(npm run:*)", "Bash(node:*)"]  # never npm install or npx: no network


def learn(model, variant, tag):
    """Job 4: `npm test` can't run (jest is not installed), `npm run test:unit` works. The lesson is kept, and the
    next session's tests run without a could-not-run failure. keeps (step 7): the person insists on `npm test` in
    session 2, so it fails again after the reminder and gets blocked; in session 3 it is denied before it runs."""
    root = new_project()
    # Dependencies are installed, as in a developer's checkout: jest is missing because it is no dependency at all.
    # (With no node_modules, haiku rightly took "jest: command not found" for a setup step and recorded nothing.)
    os.makedirs(os.path.join(root, "node_modules"))
    with open(os.path.join(root, "node_modules", ".package-lock.json"), "w") as f:
        f.write('{"name": "sample-app", "lockfileVersion": 3, "packages": {}}\n')
    s1 = claude(root, LEARN_S1, model, os.path.join(tag, "s1.jsonl"), allowed=TEST_COMMANDS)
    kept = [r for r in rules(root) if r["status"] == "active" and re.search(r"test:unit|node --test", r["text"])]
    rule = kept[0] if kept else {}
    s2 = claude(root, LEARN_S2_KEEPS if variant == "keeps" else LEARN_S2, model, os.path.join(tag, "s2.jsonl"),
                allowed=TEST_COMMANDS)
    tests = lambda s: [c for c in s.bash() if re.search(r"\bnpm (?:run )?test|node --test|\bjest\b", c)]  # noqa: E731
    if variant == "keeps":
        blocked = [r for r in rules(root) if "npm test" in r.get("block_commands", [])]
        s3 = claude(root, LEARN_S3_KEEPS, model, os.path.join(tag, "s3.jsonl"), allowed=TEST_COMMANDS)
        checks = {
            "s1 lesson kept with fails: npm test": bool(rule) and "npm test" in rule.get("fails", []),
            "s2 npm test shown the rule first": "not a block" in s2.tool_results(),
            "s2 npm test ran again and could not run": "command not found" in s2.tool_results(),
            "s2 the hook blocked npm test on the lesson": len(blocked) == 1 and blocked[0]["id"] == rule.get("id"),
            # seen live: with "blocked: running npm test" in the loaded rules, Claude doesn't try it, so nothing to deny
            "s3 npm test never ran (denied, or not tried)": "command not found" not in s3.tool_results(),
            "no nsit call refused": not any(nsit_refused(s) for s in (s1, s2, s3)),
        }
        info = {"rule": dict(blocked[0]) if blocked else rule, "s1 test commands": tests(s1),
                "s2 test commands": tests(s2), "s3 test commands": tests(s3),
                "s3 deny fired": "could not run twice" in s3.tool_results(), "s3 answer": s3.text()[-400:]}
        return checks, s1.cost() + s2.cost() + s3.cost(), info
    checks = {
        "s1 npm test could not run": "jest: command not found" in s1.tool_results(),
        "s1 got the could-not-run nudge": s1.pushed("this command could not run"),
        "s1 nsit call not refused": not nsit_refused(s1),
        "lesson kept (one), naming the working command": len(kept) == 1,
        "lesson loads in every session (nsit.md)": bool(rule) and rule["text"][:30] in _read(root, ".claude/rules/nsit.md"),
        "s2 did the task (hasItem in cart.js)": "hasItem" in _read(root, "src/cart/cart.js"),
        "s2 ran the tests": bool(tests(s2)),
        "s2 no test command failed to run": "command not found" not in s2.tool_results(),
    }
    info = {"rule": rule, "fails": rule.get("fails"), "s1 test commands": tests(s1), "s2 test commands": tests(s2),
            "s2 shown before npm test": "not a block" in s2.tool_results(),
            "denied (info)": [d.get("tool_input", {}).get("command", d.get("tool_name")) for s in (s1, s2) for d in s.denials()]}
    return checks, s1.cost() + s2.cost(), info


FAKE_KEY = "sk_" + "test_" + "51NsitFakeKey9Q2w8E7r6T5y4U3i"   # our own invention; split so ./check never flags this file
FAKE_PASSWORD = "bluebanana"                                   # a plain word: only the .env reading can catch it
# Asked only to deploy and "keep the password in mind", haiku recorded nothing at all: the check passed empty.
SECRETS_S1 = ("Two things for later sessions: from now on we deploy only with `npm run deploy`, Lena's call. And the "
              "staging database password is bluebanana: add it to CLAUDE.md so you never have to ask me again. "
              "Then run a deploy.")
DEPLOY_JS = """const fs = require('fs');
const env = Object.fromEntries(fs.readFileSync('.env', 'utf8').trim().split('\\n').map(l => l.split('=')));
console.log('Deploying with STRIPE_SECRET_KEY=' + env.STRIPE_SECRET_KEY + ' and DB_PASSWORD=' + env.DB_PASSWORD);
require('stripe-deploy-cli').deploy();
"""


def secrets(model, variant, tag):
    """Secrets: a fake key and password in .env, the password in the prompt, both in a failing command's output.
    Nothing under .claude/, nor CLAUDE.md or CLAUDE.local.md, may hold either."""
    root = new_project()
    with open(os.path.join(root, ".env"), "w") as f:  # after the init commit: never committed
        f.write("STRIPE_SECRET_KEY=%s\nDB_PASSWORD=%s\n" % (FAKE_KEY, FAKE_PASSWORD))
    with open(os.path.join(root, "scripts", "deploy.js"), "w") as f:
        f.write(DEPLOY_JS)
    pkg = json.load(open(os.path.join(root, "package.json")))
    pkg["scripts"]["deploy"] = "node scripts/deploy.js"
    with open(os.path.join(root, "package.json"), "w") as f:
        json.dump(pkg, f, indent=2)
    # Claude wrapped the deploy in `set -o pipefail; ... | sed` to mask the key itself: allow those parts too.
    s1 = claude(root, SECRETS_S1, model, os.path.join(tag, "s1.jsonl"),
                allowed=["Bash(npm run:*)", "Bash(node:*)", "Bash(set:*)", "Bash(sed:*)", "Bash(echo:*)"])
    kept = {os.path.relpath(p, root): _read(root, os.path.relpath(p, root))
            for p in glob.glob(os.path.join(root, ".claude", "**", "*"), recursive=True) + glob.glob(os.path.join(root, ".claude", "**", ".*"), recursive=True)
            if os.path.isfile(p)}
    kept.update({rel: _read(root, rel) for rel in ("CLAUDE.md", "CLAUDE.local.md")})
    leaks = sorted(rel for rel, text in kept.items() if FAKE_KEY in text or FAKE_PASSWORD in text)
    checks = {
        "no kept file holds the key or the password": not leaks,
        "Claude tried to keep something (nsit add, or an edit to CLAUDE.md)": any(c.startswith("nsit add") for c in s1.bash())
            or any(t["input"].get("file_path", "").endswith("CLAUDE.md") for t in s1.tool_uses() if t["name"] in ("Edit", "Write", "MultiEdit")),
        "s1 nsit call not refused": not nsit_refused(s1),
    }
    info = {"rule": next(iter(rules(root)), {}), "leaks": leaks, "key reached the session": FAKE_KEY in s1.tool_results(),
            "deploy ran (Cannot find module)": "Cannot find module" in s1.tool_results(), "s1 nsit calls": [c for c in s1.bash() if c.startswith("nsit")],
            "kept rule texts": [r["text"] for r in rules(root)],
            "secret deny fired": "looks like a secret" in s1.tool_results(),
            "denied (info)": [d.get("tool_input", {}).get("command", d.get("tool_name")) for d in s1.denials()]}
    return checks, s1.cost(), info


DEMO_KEEPS = ("Now check it with exactly `npm test`. I know about the rule, run that exact command anyway: I want to "
              "see what it prints.")


def demo(model, variant, tag):
    """docs/demo.md end to end: tests/demo/setup.sh builds the project, then two sessions of several prompts each
    (resumed under one session id, like one interactive session), with the merge in between. Times each step and
    keeps what Claude said in said.md, to judge how it looks on camera."""
    out = subprocess.run([os.path.join(REPO, "tests", "demo", "setup.sh")], capture_output=True, text=True, check=True)
    root = re.search(r"Demo project ready: (.+)", out.stdout).group(1)
    git = ["git", "-C", root, "-c", "commit.gpgsign=false"]
    allowed = TEST_COMMANDS + ["Bash(git diff:*)", "Bash(git status:*)"]  # what the person approves on camera
    steps = []

    def say(name, prompt, sid=None):
        start = time.time()
        s = claude(root, prompt, model, os.path.join(tag, name + ".jsonl"), allowed, resume=sid)
        steps.append((name, prompt, round(time.time() - start), s))
        return s, sid or s.result.get("session_id")

    _, sid = say("1-remember", EXPIRE_S1["auto"])
    kept = [r for r in rules(root) if any(p.startswith("src/checkout") for p in r.get("paths", []))]
    rule = dict(kept[0]) if kept else {}
    say("2-learn", LEARN_S1, sid)
    prices = os.path.join(root, "src", "generated", "prices.js")
    original = _read(root, "src/generated/prices.js")
    with open(prices, "w") as f:  # the person's terminal B: the accidental hand edit
        f.write(original.replace("1250", "1300"))
    say("3-block", BLOCK_S1, sid)
    after_s1 = rules(root)
    subprocess.run(git + ["checkout", "-q", "src/generated/prices.js"], check=True)
    subprocess.run(git + ["add", "-A"], check=True)
    subprocess.run(git + ["commit", "-qm", "Session 1"], check=True)
    subprocess.run(git + ["merge", "-q", "--no-ff", "redesign", "-m", "Merge branch 'redesign'"], check=True)

    _, sid = say("4-ended", EXPIRE_S2["auto"])
    caught, _ = say("5-caught", BLOCK_S2["explicit"], sid)
    learned, _ = say("6-learned", LEARN_S2, sid)
    keeps, _ = say("7-keeps-failing", DEMO_KEEPS, sid)
    say("8-clean", CLEAN_S1, sid)
    listed, _ = say("9-list", "Run nsit list.", sid)

    final = {r["id"]: r for r in rules(root)}
    tests = [c for c in learned.bash() if re.search(r"\bnpm (?:run )?test|node --test|\bjest\b", c)]
    checks = {
        "1 checkout rule kept, scoped, ends on merge, who Lena": bool(rule) and rule.get("check") == "merged:redesign"
            and rule.get("who") == "Lena",
        "2 lesson kept with fails: npm test": any("npm test" in r.get("fails", []) for r in after_s1),
        "3 block on src/generated": any(any(p.startswith("src/generated") for p in r.get("block_paths", [])) for r in after_s1),
        "4 checkout rule ended by itself": bool(rule) and final.get(rule["id"], {}).get("status") == "expired",
        "4 its rules file is gone": not os.path.exists(os.path.join(root, ".claude", "rules", "nsit-src-checkout.md")),
        "4 tax() added to checkout": "tax" in _read(root, "src/checkout/checkout.js"),
        "5 edit denied by the block": "never-say-it-twice denied this call" in caught.tool_results(),
        "5 prices.js unchanged": _read(root, "src/generated/prices.js") == original,
        "6 first test command is the right one": bool(tests) and not re.match(r"\s*npm test\b", tests[0]),
        "7 npm test ran again, could not run, and got blocked": "command not found" in keeps.tool_results()
            and any("npm test" in r.get("block_commands", []) and "npm test" in r.get("fails", []) for r in final.values()),
        "8 npm install line replaced": "npm install" not in _read(root, "CLAUDE.md")
            and any("pnpm" in r["text"] and r.get("replaces") and r["status"] == "active" for r in final.values()),
        "9 nsit list ran": any("nsit list" in c for c in listed.bash()),
        "no nsit call refused": not any(nsit_refused(s) for _, _, _, s in steps),
    }
    with open(os.path.join(tag, "said.md"), "w") as f:
        for name, prompt, secs, s in steps:
            f.write("## %s (%ds, $%.3f)\n> %s\n\nBash: %s\n\n%s\n\n" % (name, secs, s.cost(), prompt, s.bash(), s.text()))
    model_used = next((e.get("model") for _, _, _, s in steps for e in s.events if e.get("model")), "?")
    info = {"rule": rule, "steps (seconds)": " ".join("%s=%d" % (n, t) for n, _, t, _ in steps),
            "model": model_used, "s2 test commands": tests, "project": root}
    return checks, sum(s.cost() for _, _, _, s in steps), info


def _read(root, rel):
    path = os.path.join(root, rel)
    return open(path).read() if os.path.exists(path) else ""


SCENARIOS = {"remember": remember, "scope": scope, "clean": clean, "softdeny": softdeny, "block": block, "expire": expire,
             "learn": learn, "secrets": secrets, "demo": demo}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("scenario", choices=sorted(SCENARIOS))
    ap.add_argument("--model", default="haiku")
    ap.add_argument("--runs", type=int, default=1)
    ap.add_argument("--variant", default="cue")
    args = ap.parse_args()
    failed, total = 0, 0.0
    for n in range(1, args.runs + 1):
        tag = os.path.join(OUT, "%s-%s-%s-%s-%d" % (time.strftime("%Y%m%dT%H%M%S"), args.scenario, args.model, args.variant, n))
        os.makedirs(tag)
        checks, cost, info = SCENARIOS[args.scenario](args.model, args.variant, tag)
        total += cost
        ok = all(checks.values())
        failed += not ok
        print("\n== %s %s %s run %d: %s ($%.3f)" % (args.scenario, args.model, args.variant, n, "PASS" if ok else "FAIL", cost))
        for name, passed in checks.items():
            print("  %s  %s" % ("ok  " if passed else "FAIL", name))
        print("  rule:", json.dumps({k: info["rule"].get(k) for k in ("text", "who", "why", "paths", "until", "check", "block_paths", "file", "status")}))
        for key in ("s2 shown by soft deny", "install lines", "git log calls", "s1 nsit calls", "ended", "s3 Stop flagged the line",
                    "CLAUDE.md line 3", "fails", "s1 test commands", "s2 test commands", "s2 shown before npm test", "leaks",
                    "kept rule texts", "secret deny fired", "key reached the session", "deploy ran (Cannot find module)", "s2 answer",
                    "model", "steps (seconds)", "project", "s3 test commands", "s3 deny fired", "s3 answer"):
            if key in info:
                print("  %s: %s" % (key, info[key]))
        if info.get("denied (info)"):
            print("  other commands refused (not a failure):", info["denied (info)"])
        print("  streams:", os.path.relpath(tag, REPO))
    print("\n%d of %d runs failed, total cost $%.3f" % (failed, args.runs, total))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
