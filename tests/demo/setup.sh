#!/usr/bin/env bash
# Builds the demo project for docs/demo.md from the fixture app (our own invention):
#   - a git repo with one commit, by your own git identity;
#   - a branch `redesign` with a checkout change, to merge between the two sessions;
#   - node_modules without jest, so `npm test` can't run and `npm run test:unit` can.
# Usage: tests/demo/setup.sh [folder]   (default: a new temp folder; it must not exist yet)
set -euo pipefail
repo="$(cd "$(dirname "$0")/../.." && pwd)"
dir="${1:-$(mktemp -d)/sample-app}"
if [ -e "$dir" ]; then echo "$dir already exists: give a new folder" >&2; exit 2; fi

mkdir -p "$dir"
cp -R "$repo/tests/fixtures/sample-app/." "$dir"
cd "$dir"
printf 'node_modules/\n' > .gitignore
mkdir node_modules
printf '{"name": "sample-app", "lockfileVersion": 3, "packages": {}}\n' > node_modules/.package-lock.json

git=(git -c commit.gpgsign=false)
"${git[@]}" init -q
"${git[@]}" add -A
"${git[@]}" commit -qm "Start"
main="$(git symbolic-ref --short HEAD)"
"${git[@]}" checkout -qb redesign
printf '// redesign: totals move to a pricing service\n' >> src/checkout/checkout.js
"${git[@]}" commit -qam "Redesign checkout"
"${git[@]}" checkout -q "$main"

echo "Demo project ready: $dir"
echo "Next: ./try-plugin \"$dir\"   (then follow docs/demo.md)"
