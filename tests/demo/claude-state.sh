#!/usr/bin/env bash
# Shown in the tmux status bar for pane A:
#   "claude: busy"     while Claude works,
#   "claude: approval" while a permission question waits (the tape must not type into it),
#   "claude: ready"    otherwise. The tape waits for "claude: ready".
screen="$(tmux -L nsit capture-pane -p -t nsit-demo:0.0 2>/dev/null)"
if printf '%s' "$screen" | grep -q 'Do you want to proceed'; then
  echo 'claude: approval'
elif printf '%s' "$screen" | grep -q 'esc to interrupt'; then
  echo 'claude: busy'
else
  echo 'claude: ready'
fi
