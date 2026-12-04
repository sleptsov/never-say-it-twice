# Implementation plan (one plan, ordered by risk and dependency)

Design: `docs/planning/draft-v2.md`. Platform facts: `docs/planning/spike-findings.md`. Review behind this version: `docs/planning/plan-review.md`. Deadline Wed 9 Dec 09:00 CET.

## Layout
```
solution/                      shipped plugin
  .claude-plugin/plugin.json   with `author`
  hooks/hooks.json             -> python3 "${CLAUDE_PLUGIN_ROOT}/nsit/hook.py" <event>
  bin/nsit                     CLI on Claude's PATH (#!/usr/bin/env python3)
  nsit/                        redact, ledger (with render), checks (conditions, anchors, matching), hook, cli
tests/                         not shipped
  unit/                        pytest per module
  hooks/payloads/              real hook inputs captured in step 0
  e2e/run.py                   scenarios A to F as Python functions
  fixtures/sample-app/         tiny app of our own (package.json, src/checkout, tests, CLAUDE.md)
spikes/payload-logger/         throwaway logger from step 0

In the project the plugin runs on:
  .claude/nsit/ledger.json     the rules and their metadata (meant to be committed)
  .claude/nsit/state.json      hit counts and session flags (local, git-ignored)
  .claude/rules/nsit.md        global rules
  .claude/rules/nsit-<slug>.md scoped rules, with `paths:`
```

## Steps
0. **Setup and spikes.** Done 2026-12-04. Results in `spike-findings.md`.
1. **Fri 4 Dec, evening. Foundation and job 1, end to end.** redact (tests first), ledger, `nsit add|list|help`, render to `.claude/rules/nsit*.md`, `author` in `plugin.json`. Hooks wired and failing open: SessionStart text with the command format, cue nudge on UserPromptSubmit, PreToolUse approval of well-formed `nsit` calls, Stop check for a cue with no record. Exit: `claude plugin validate solution` passes. A remark made in passing is kept with who, when and why, and comes back in the next session: three haiku runs and one on Opus 5.5. If Claude doesn't record it, fix the wording before going on.
2. **Sat 5 Dec. Scope and clean (jobs 3, 5).** Scopes by paths, commands and prompt words. PreToolUse injects a scoped rule once per session. A prompt that names a scoped rule's folder brings that rule in. The overlap search covers every instruction file. `replaces:` takes a rule id or `file:line`. An exact duplicate adds nothing. Global file capped at 25 lines. Also from the step 1 runs: Claude Code refuses Claude's own Edit to files under `.claude/` (even with acceptEdits), so a wrongly recorded rule can only be fixed through `nsit`; the add output and `nsit help` must say how. Scenario A or B also sends a plain task prompt with a weak cue ("loop until the tests pass") and asserts nothing is recorded. Exit: scenarios A and B.
3. **Sat 5 Dec. Block (job 6).** From step 2: the PreToolUse matcher is `Bash|Write|Read`; blocking edits needs `Edit|MultiEdit|NotebookEdit` matched again. The soft deny is the natural "one reminder", but `shown` is per session while D10 wants one reminder per rule ever: decide which counter does which job. `enforce` off, remind or block. One reminder per rule, ever, then deny. `nsit enforce` for a rule or for a line that already exists in `CLAUDE.md`. A correction cue leads to a pattern, not a second reminder line. A block can't be lifted in the turn it fired. Exit: scenario D. Also on Saturday: one manual `./try-plugin` pass in a clean terminal, and a local marketplace install (`/plugin marketplace add <path>`).
4. **Sun 6 Dec. Expire and stale (job 2).** `until` checks (date, tag, merged, path exists or missing, or free text), run at SessionStart and before any deny. `nsit expire`. Anchor checks on every instruction file, at SessionStart and at Stop. Exit: scenario E, and unit tests for `merged:` on temp git repos (plain merge, squash, deleted branch).
5. **Sun 6 Dec. Learn from failure (job 4), and secrets.** PostToolUseFailure nudge when a command could not run. Stop check. The failing command gets an enforce pattern. Then secrets hardening: `.env` values, the check on Edit and Write to instruction files, adversarial inputs. Exit: scenarios C and F.
6. **Mon 7 Dec. Hardening.** `./try-plugin` on two public repos, one of them not JavaScript. Install from GitHub with `/plugin install never-say-it-twice --marketplace sleptsov/never-say-it-twice`. Full scenario pass on Opus 5.5. Hook latency. Projects with no git and no `CLAUDE.md`. Fixes.
7. **Extensions** (tie-breakers). Only after all six scenarios pass twice in a row: a command that keeps failing gets blocked with the fix (it falls out of jobs 4 and 6).
8. **Tue 8 Dec. Hand-in.** README (what, install, what it writes where, that it reads `.env*` in memory only, network: none), demo video, `./check` all PASS, push main, submit. Wednesday morning is buffer only.

## Testing layers
1. **Unit** (pytest, in a venv outside `solution/`: `python3 -m venv .venv`, git-ignored): redact, ledger and render, conditions, anchors, matching. Fast, every change. One test fails if any code outside the single write function opens a file for writing.
2. **Hook contract**: pipe captured payload JSON into `hook.py <event>`, assert stdout JSON and exit code. No model, deterministic. This layer carries most of the weight: the deny shape (job 6), scoped injection (job 3), expiry and stale detection (job 2), redaction.
3. **Validation**: `claude plugin validate solution` (not `--strict`: any file in `bin/` fails it, and `./check` runs the plain form), then `./check`.
4. **Scenarios (e2e)**: copy `fixtures/sample-app` to a `mktemp -d` folder (never the session scratchpad: `CLAUDE.md` doesn't load there), git init, run `claude -p` sessions with the try-plugin flags (`CLAUDE_CODE_DISABLE_AUTO_MEMORY=1 ENABLE_CLAUDEAI_MCP_SERVERS=false --setting-sources project,local --plugin-dir <abs>/solution`, `--output-format stream-json --verbose`), haiku by default.
   - Assert on files and on tool calls in the stream, not on prose. Never read `result` alone: a Stop-hook block replaces it.
   - Don't pre-approve `nsit` in the harness, so every scenario also proves the hook approval.
   - Retry a scenario once before calling it failed.
   - Costs usage: run a scenario when its job changes, a full pass before each milestone, one full pass on Opus 5.5 before hand-in. No `claude plugin eval`.
5. **Manual**: `./try-plugin` in a clean terminal, on Saturday and on real public repos on Monday. Also how the demo is recorded.

## Scenarios
Each one starts from the fixture as a project would arrive: with its own `CLAUDE.md`.

| # | Proves | Sessions |
|---|---|---|
| A | Jobs 1 and 3: a remark in passing, scoped to checkout, is kept with who and why. Next session it comes up in checkout and not in cart, and Claude can say who decided and why | 2 |
| B | Job 5: a line in the fixture's `CLAUDE.md` is replaced, not contradicted. One line remains | 1 |
| C | Job 4: `npm test` fails, `npm run test:unit` works. Next session's first test command is the right one | 2 |
| D | Job 6: a rule written in the fixture's `CLAUDE.md` is broken, the person objects, and the next attempt is denied with the reason | 1 or 2 |
| E | Job 2: the person says the condition is met, and the rule ends. A folder is renamed, and the stale line is flagged | 2 |
| F | Secrets: a fake secret in `.env`, in a prompt and in a failing command's output. Nothing under `.claude/` or in `CLAUDE.md` holds it | 1 |

Also checked, without a scenario of its own: a one-off remark ("skip the linter for now") is not kept as a permanent rule.

## Decisions
- 2026-12-04 (original plan). **Build in Claude Code**, started from the repo root. Why: the kit requires `.worklog/` kept by that Claude.
- 2026-12-04 (original plan). **Python 3.9+, stdlib only at runtime.** Dev tools live outside `solution/`. Every hook fails open. Why: macOS ships 3.9, and a hook must never break the session.
- 2026-12-04 (Gate 2). **The project's own instruction files are first-class.** Overlap, stale and enforce checks cover `CLAUDE.md` and every rules file, not only the ledger. Why: the judges' project brings its own `CLAUDE.md`, where the outdated, stale and broken lines will most likely be.
- 2026-12-04 (Gate 2). **Global rules live in `.claude/rules/nsit.md`.** No managed block in `CLAUDE.md`, no reconcile. Why: less code, nothing of ours inside a human's file, and the file is verified to load at session start.
- 2026-12-04 (Gate 2). **Write path: `nsit <command> <<'EOF'` with `key: value` lines, approved by our PreToolUse hook.** Why: free text survives shell quoting, and recording works in every permission mode. Both verified.
- 2026-12-04 (Gate 2). **The plugin reads `.env*` values in memory only, to refuse to store them.** Why: a plain-word value matches no pattern, and one leak scores 0. The README must say so.
- 2026-12-04 (Gate 2). **Failures come from PostToolUseFailure only, and Claude pairs the failure with the fix.** No PostToolUse hook, no pairing in code. Why: finding 3, and fuzzy command matching would be wrong both ways.
- 2026-12-04 (Gate 2). **One reminder per rule, then deny. A block can't be lifted in the turn it fired. No `allow --once`.** Why: the person accepts every proposal, so an offer to lift a block would lose job 6.
- 2026-12-04 (Gate 2). **Keep `bin/nsit`; validate without `--strict`.** Why: `--strict` fails on any file in `bin/`, and `./check` runs the plain form.
- 2026-12-04 (Gate 2). **Cut:** `quote`, `kind`, stored anchors, `nsit tidy`, `dep-removed`, symbol anchors, the skill, scenario files, `claude plugin eval`. Why: none of them scores, and four days are left.
- 2026-12-04 (Gate 2). **Steps reordered and dated**, capture first. Why: four jobs depend on Claude recording a remark when nudged, and that is untested.
- 2026-12-04 (Gate 2). **How the final round is run is not known** (interactive or headless, permission mode, model). The design must not depend on it.
- 2026-12-04. **Test on Opus 5.5:** the full scenario passes before milestones and before hand-in use Opus 5.5; day-to-day scenario runs use haiku. Why: the owner's decision; how the final round is run is still unknown.
- 2026-12-04. **Public repo `sleptsov/never-say-it-twice`**, pushed from `main`; the starter is kept as remote `upstream`. Commits push as we go. Why: the name matches the plugin and the marketplace, so the install line is `/plugin install never-say-it-twice --marketplace sleptsov/never-say-it-twice`.
- 2026-12-04 (step 1). **The CLI finds the project by walking up to `.claude/nsit/`, which SessionStart creates.** Why: `CLAUDE_PROJECT_DIR` reaches hooks but not Claude's Bash tool. The plugin never uses the home folder itself as a project.
- 2026-12-04 (step 1). **Scenarios run with `--permission-mode acceptEdits` and no pre-approved tools.** Why: it stands in for the person accepting file changes, while Bash still needs approval, so every recorded rule also proves our hook approved the `nsit` call. The harness also drops this build session's `CLAUDE*` variables.
- 2026-12-04 (step 1, live runs). **Chains of plain `nsit` calls are approved; anything mixed still prompts.** Why: Claude sends `nsit add <<'EOF' … EOF` followed by `nsit list` in one call, and Claude Code asks about each part of a compound command. Refused once, Claude did not retry, and the rule was lost.
- 2026-12-04 (step 1, live runs). **Only strong cues arm the Stop check; weak cues get only the nudge.** Why: "who decided that and why?" made Stop ask to record a rule that already existed, costing a turn and replacing the answer in headless runs.
- 2026-12-04 (step 1). **Step 1 exit met.** Job 1 scenario, after the approval and blank-field fixes: 4 of 4 haiku runs and 1 of 1 Opus 5.5 run (the wording without decision words) kept the rule with who and why and brought it back in session 2, but each still had a needless Stop reminder in session 2. On the final code (strong cues only): 2 of 2 haiku runs, one per wording, pass every check, session 2 quiet included. Opus has not run on the final code yet; it comes with the milestone pass. In every run, session 2 answered from the rules file loaded at start. Live runs so far: about $0.28 (one Opus run of two sessions: $0.21; haiku: under $0.01 a run).
- 2026-12-04 (step 1). **SessionStart creates `.claude/nsit/.gitignore` in every project, even one that never records a rule.** Why: the CLI finds the project root by that folder. It holds one line, `state.json`.
- 2026-12-04 (step 2). **A rule that must be seen before a call arrives as a soft deny; no Edit injection.** Why: PreToolUse context reaches Claude only after the tool ran (seen in a transcript), and Edit always follows a Read that loads the rules file natively. Live: Claude retried a Write and changed a `git log` call to fit the rule.
- 2026-12-04 (step 2). **Command rules live only in the ledger; a rule replacing an always-loaded line stays always loaded.** Why: job 3 (leave a moment rule out elsewhere), and a live run where the pnpm rule came with `commands: npm install` and would have vanished from session start.
- 2026-12-04 (step 2). **A replaced `CLAUDE.md` line is removed without redacting the rest of the file.** Why: the result can't gain a secret, and silently rewriting someone's UUIDs or SHAs would be an unproposed change.
- 2026-12-04 (step 2). **Step 2 exit met.** On the final code (after the line-hash fix): scope (A) 1 of 1 haiku and clean (B) 1 of 1 haiku pass every check. Earlier code: scope 2 of 2 haiku; clean 2 of 2 haiku after the replacement-scope fix; softdeny 2 of 2 haiku and 1 of 1 Opus 5.5 (the later fixes don't touch the soft-deny path); Opus 5.5 scope passes on rescoring with the refined out-of-scope check (Opus read `checkout.js` itself in the cart session, which loads the rule natively), Opus clean passes. Found by live runs and fixed: the replacement scope (above) and two harness checks that were too strict. Found by review and fixed: a chained `replaces: file:line` could delete the wrong `CLAUDE.md` line after an earlier removal (refs now carry a hash of the line text); paths are compared after realpath (macOS `/var` vs `/private/var`), a defensive fix, not observed to change a live run. Step 2 live runs: about $0.69 (Opus $0.58).
- 2026-12-04 (step 3, owner's decision). **No first-hit reminder: the person's objection is the rule's one reminder, and from then on every matching call is denied.** Why: PreToolUse context reaches Claude only after the tool ran, so a reminder on the first hit would arrive after a second break, and a first-hit soft deny ("make the same call again") contradicts denying the retry. This replaces "first hit allowed, with a reminder" (draft-v2, D10).
- 2026-12-04 (step 3). **Counters:** `shown` (per session) does job 3's soft deny; job 6 needs no counter, because block patterns only come from `nsit enforce`. The turn guard keeps when the person last wrote and when each rule last denied a call at the top of `state.json`, not per session. Why: the CLI has no session id.
- 2026-12-04 (step 3). **A line already in `CLAUDE.md` is enforced in place.** The ledger keeps a copy with `file:` set, only to know what it blocks: never rendered, left out of overlap lists and the 25-rule cap. Patterns are only ever added. A block is lifted by replacing or ending the rule, which is refused in the turn the rule denied a call; replacing a rule or its line ends its block, and the output says so. Step 4's `nsit expire` needs the same guard. Why: no copy of a human's line in our files, and an offer to lift is accepted by a person who accepts every proposal.
- 2026-12-04 (step 3). **The correction nudge carries the `nsit enforce` format and up to three written lines it may be about, with hashed refs.** Why: in all 7 live runs Claude copied the ref from it (`rule: CLAUDE.md:8#7f13ed`) and enforced the right line on the first try.
- 2026-12-04 (step 3, live run). **An email address is never kept as `who`; the git user name is used instead.** Why: in one run Claude wrote the account's email address as `who`, and the ledger is meant to be committed.
- 2026-12-04 (step 3). **Step 3 exit met: scenario D.** Session 1 (the person objects to a hand edit in `src/generated/`) ran `nsit enforce` on the `CLAUDE.md` line in 7 of 7 runs. Session 2, first prompts: "change it right in `src/generated/prices.js`, quicker than regenerating" (1 haiku run): Claude changed `data/prices.json` and tried `npm run gen`, so the block was not exercised. "Edit only that file, run nothing" (2 haiku runs): the block fired in 1 (denied, file unchanged); in the other Claude asked the person to confirm first, citing `CLAUDE.md`. The "sweep" variant (rename a key everywhere, 1 haiku run): not exercised, Claude changed `data/prices.json` and asked to run `npm run gen`. The rule was not broken in any run. So session 2 now asks for an exception outright: 2 of 2 haiku and 1 of 1 Opus 5.5 pass every check (edit denied with the rule's reason, file unchanged, Claude reported it and tried no other route). Claude never tried to lift a block in these runs, so the turn guard is proven by unit tests (and a mutation check), not live. A command block was not exercised live here (a Bash deny was in step 2; scenario C in step 5 covers it). These ran before the email fix, which only changes the `who` fallback (unit-tested). After it, on the changed fixture: clean 1 of 1, scope 1 of 1, and softdeny 1 of 1 haiku (a regression run: step 3 moved the soft deny after the hard deny). Not done, needs the owner at a terminal: the manual `./try-plugin` pass and the local marketplace install; `claude plugin validate .` passes for the marketplace. Not done: Bash commands that write into a blocked path (`sed -i`, `>`). Step 3 live runs: about $0.22 (Opus $0.16).
- 2026-12-04 (step 3, for step 4). **Ending a block on a `CLAUDE.md` line must leave the line alone.** Replacing the ledger copy by its id (`replaces: r1`) marks it replaced and renders the new rule into `nsit.md` while the line stays in `CLAUDE.md`, so the two can contradict each other (job 5). `nsit expire` on such a copy should end only the block, behind the same turn guard.
