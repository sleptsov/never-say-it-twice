#!/usr/bin/env bash
# Fresh demo project for recording, always at the same path, so the folder trust you gave once still applies.
# Pre-approves the commands the demo runs, so no permission prompt stalls a recording.
# One-time, before the first recording:
#   tests/demo/record-prep.sh && ./try-plugin /tmp/nsit-demo/sample-app   (accept the trust question, then /exit)
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
D=/tmp/nsit-demo/sample-app
rm -rf /tmp/nsit-demo
"$here/setup.sh" "$D" >/dev/null
mkdir -p "$D/.claude"
cat > "$D/.claude/settings.local.json" <<'JSON'
{
  "permissions": {
    "defaultMode": "acceptEdits",
    "allow": [
      "Bash(nsit:*)",
      "Bash(npm:*)",
      "Bash(node:*)",
      "Bash(echo:*)",
      "Bash(git diff:*)",
      "Bash(git status:*)",
      "Bash(git log:*)",
      "Bash(git show:*)",
      "Bash(ls:*)",
      "Bash(cat:*)",
      "Bash(head:*)",
      "Bash(tail:*)",
      "Bash(grep:*)",
      "Bash(find:*)",
      "Bash(pwd)",
      "Bash(wc:*)"
    ]
  }
}
JSON
echo ".claude/settings.local.json" >> "$D/.git/info/exclude"
echo "Ready for recording: $D"
