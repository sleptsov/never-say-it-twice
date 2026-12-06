#!/usr/bin/env bash
# Starts the two-pane tmux layout for the recording (own tmux server "nsit", so your own tmux is untouched).
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
repo="$(cd "$here/../.." && pwd)"
export D=/tmp/nsit-demo/sample-app PS1='$ ' BASH_SILENCE_DEPRECATION_WARNING=1
T=(tmux -L nsit -f "$here/tmux.conf")
"${T[@]}" kill-server 2>/dev/null || true
"${T[@]}" new-session -d -s nsit-demo -x 190 -y 50 -c "$repo"
"${T[@]}" set -g status-right " #($here/claude-state.sh) "
"${T[@]}" split-window -v -l 35% -t nsit-demo:0 -c "$D"
"${T[@]}" select-pane -t nsit-demo:0.0 -T "A  claude, with only our plugin"
"${T[@]}" select-pane -t nsit-demo:0.1 -T "B  the demo project's files"
"${T[@]}" select-pane -t nsit-demo:0.0
exec "${T[@]}" attach -t nsit-demo
