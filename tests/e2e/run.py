"""Headless scenarios: real `claude -p` sessions with only our plugin, the way try-plugin runs it.

Each scenario copies tests/fixtures/sample-app into a fresh `mktemp -d` folder (never the session scratchpad:
CLAUDE.md does not load there), runs sessions as separate processes, and checks files and tool calls, not prose.
Costs usage: run a scenario when its job changes.

    .venv/bin/python tests/e2e/run.py remember --model haiku --runs 3
    .venv/bin/python tests/e2e/run.py remember --model claude-opus-5-5 --variant no-cue

Streams are kept in tests/e2e/out/ (git-ignored: they hold session metadata).
"""
import argparse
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


def claude(root, prompt, model, log):
    """One session. acceptEdits stands in for the person accepting file changes; Bash is not pre-approved,
    so a recorded rule also proves our hook approved the nsit call."""
    cmd = ["claude", "-p", prompt, "--setting-sources", "project,local",
           "--plugin-dir", os.path.join(REPO, "solution"), "--model", model,
           "--permission-mode", "acceptEdits", "--output-format", "stream-json", "--verbose"]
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
        "s1 nsit call not refused": not [d for d in s1.denials() if str(d.get("tool_input", {}).get("command", "")).startswith("nsit")],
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


def _read(root, rel):
    path = os.path.join(root, rel)
    return open(path).read() if os.path.exists(path) else ""


SCENARIOS = {"remember": remember}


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
        print("  rule:", json.dumps({k: info["rule"].get(k) for k in ("text", "who", "why", "paths", "until")}))
        if info.get("denied (info)"):
            print("  other commands refused (not a failure):", info["denied (info)"])
        print("  streams:", os.path.relpath(tag, REPO))
    print("\n%d of %d runs failed, total cost $%.3f" % (failed, args.runs, total))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
