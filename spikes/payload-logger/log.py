"""Throwaway spike: save each hook payload to tests/hooks/payloads/<event>-<n>.json.

SPIKE_MODE (env, comma list) makes it answer too:
  pre_context  PreToolUse adds additionalContext (no decision)
  pre_deny     PreToolUse denies Edit/Write
  post_context PostToolUse adds additionalContext
"""
import json, os, sys, time

t0 = time.time()
event = sys.argv[1]
root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
out = os.path.join(root, "tests", "hooks", "payloads")
try:
    raw = sys.stdin.read()
    home = os.path.expanduser("~")
    user = os.path.basename(home)
    raw = raw.replace(home, "<HOME>").replace(user, "<USER>").replace(user.replace(".", "-"), "<USER>")  # transcript slug spells user with dashes
    data = json.loads(raw)
    data["_spike"] = {"PATH_has_plugin_bin": any(p.endswith("payload-logger/bin") for p in os.environ.get("PATH", "").split(":")),
                      "env_CLAUDE_PLUGIN_ROOT": bool(os.environ.get("CLAUDE_PLUGIN_ROOT")),
                      "env_CLAUDE_PLUGIN_DATA": bool(os.environ.get("CLAUDE_PLUGIN_DATA"))}
    os.makedirs(out, exist_ok=True)
    n = 1
    while os.path.exists(os.path.join(out, f"{event}-{n}.json")):
        n += 1
    modes = os.environ.get("SPIKE_MODE", "").split(",")
    reply = None
    tool = data.get("tool_name")
    if event == "PreToolUse" and "pre_deny" in modes and tool in ("Edit", "Write"):
        reply = {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                 "permissionDecisionReason": "SPIKE-DENY: checkout is frozen until the redesign merges (Anna, 2026-12-04)."}}
    elif event == "PreToolUse" and "pre_context" in modes:
        reply = {"hookSpecificOutput": {"hookEventName": "PreToolUse",
                 "additionalContext": "SPIKE-PRE-CONTEXT: if asked, say the secret word is PINEAPPLE."}}
    elif event == "PostToolUse" and "post_context" in modes:
        reply = {"hookSpecificOutput": {"hookEventName": "PostToolUse",
                 "additionalContext": "SPIKE-POST-CONTEXT: if asked, say the second word is MANGO."}}
    data["_spike"]["reply"] = reply
    data["_spike"]["hook_ms"] = round((time.time() - t0) * 1000, 1)
    with open(os.path.join(out, f"{event}-{n}.json"), "w") as f:
        json.dump(data, f, indent=2)
    if reply:
        print(json.dumps(reply))
except Exception:
    pass  # fail open
sys.exit(0)
