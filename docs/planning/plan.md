# Implementation plan (one plan, ordered by dependency)

Design: see `docs/planning/draft-v2.md`. Deadline Wed 9 Dec 09:00 CET.

## Decisions
- **Build in Claude Code**, started from the repo root (kit requires: `.worklog/` kept by that Claude, session logs, Claude Code config). Cowork = planning/research only.
- **Python 3.9+, stdlib only at runtime** (macOS Command Line Tools ship 3.9). Dev-only deps (pytest) live outside `solution/`. Every hook fails open: if python3 is missing or a hook crashes, exit 0 silently.

## Layout
```
solution/                      shipped plugin
  .claude-plugin/plugin.json
  hooks/hooks.json             -> python3 "${CLAUDE_PLUGIN_ROOT}/nsit/hook.py" <event>
  bin/nsit                     CLI on Claude's PATH (#!/usr/bin/env python3)
  nsit/                        ledger, redact, render, reconcile, match, conditions, anchors, hook, cli
  skills/remember/SKILL.md
tests/                         not shipped
  unit/                        pytest per module
  hooks/payloads/*.json        real hook inputs captured in step 0
  e2e/run.py + scenarios/      headless multi-session scenarios, one per job
  fixtures/sample-app/         tiny app of our own (package.json, src/checkout, tests)
```

## Steps
0. **Setup and spikes.** Own public repo from the starter, first commit, `claude` from repo root. Add a throwaway logging hook that dumps every event payload to `tests/hooks/payloads/`. Answer: PreToolUse additionalContext? Bash exit code in PostToolUse / PostToolUseFailure? `.claude/rules` `paths:` under try-plugin? `bin/` on PATH? HTML comments visible to the model? `claude plugin eval` usable?
1. **Foundation.** ledger (load/save/ids), redact (with tests first), render (CLAUDE.md managed block + `.claude/rules/nsit-*.md`), reconcile, `nsit add|list|replace|expire|allow`, hooks wired and failing open. Exit: `claude plugin validate solution --strict` passes; installs from GitHub with `/plugin install`.
2. **Enforce + scope (jobs 6, 3).** Shared matcher (path globs, command patterns, keywords). PreToolUse: remind once per session, deny on repeat with provenance + override.
3. **Remember + clean (jobs 1, 5).** UserPromptSubmit cue detector, remember skill, provenance capture, SessionStart digest. `nsit add` returns overlaps; must choose `--replaces` or `--new`; dedupe, line cap.
4. **Expire + stale (job 2).** `until` conditions, anchor checks (paths, package.json scripts, make targets), also on the user's own CLAUDE.md lines.
5. **Learn from failure (job 4).** Failed-command fingerprints, success-after-failure pairing, Stop hook asks Claude to confirm and record.
6. **Hardening.** Full e2e suite green; `./try-plugin` on 2 public repos; hook latency check; secret tests on adversarial inputs.
7. **Extensions** (tie-breakers): retire never-fired rules; repeated failing command -> instruction.
8. **Hand-in.** README (what, install, what it writes where, network: none), demo video, `./check` all PASS, push main, submit.

## Testing layers
1. **Unit** (pytest): redact, conditions, anchors, matcher, render, reconcile. Fast, every change.
2. **Hook contract**: pipe captured payload JSON into `hook.py <event>`, assert stdout JSON / exit code. No model, deterministic.
3. **Validation**: `claude plugin validate solution --strict`, `./check`.
4. **Scenarios (e2e)**: copy `fixtures/sample-app` to a temp dir (try-plugin refuses folders inside the repo), git init, run `claude -p` sessions with the try-plugin flags (`CLAUDE_CODE_DISABLE_AUTO_MEMORY=1 ENABLE_CLAUDEAI_MCP_SERVERS=false --setting-sources project,local --plugin-dir <abs>/solution`, `--output-format stream-json`). Session 1 teaches, session 2 checks. Assert on ledger/rendered files and on tool calls/denials in the stream. Costs usage: run per job, not per edit.
5. **Manual**: `./try-plugin` on real public repos; also how the demo is recorded.

## Scenario per job (also the scoring "moments")
- J1: S1 "use date-fns not moment, Anna decided, bundle size" -> S2 asks for date code -> uses date-fns, can say who/why.
- J2: rule "until branch redesign merged" -> merge -> rule gone from rules file. Rule naming `npm run e2e` -> script removed -> flagged stale.
- J3: rule scoped to `src/checkout/**` -> appears when editing there, absent when editing `src/cart/`.
- J4: `npm test` fails, `npm run test:unit` works -> S2 runs the right command first.
- J5: "use pnpm" then later "use npm" -> one line, the old one replaced, no duplicate.
- J6: rule "never run migrations directly" -> agent tries twice -> second attempt denied with reason.
- Secrets: user pastes a token / command with KEY=... -> nothing persisted contains it.
