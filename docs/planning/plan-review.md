# Plan review (2026-12-04)

Reviewed `plan.md` and `draft-v2.md` against the kit (`README.md`, `try-plugin`, `check`) and `spike-findings.md`. One more headless check was run during the review; its results are at the end of `spike-findings.md` under "Checked during the plan review".

The judges' script is not published. Where this says "the likely moment", that is my reading of the kit's wording, not a fact.

## Bottom line

The design is sound: a ledger, rule files rendered from it, and hooks that remind, block and expire. Every platform fact it needs is now verified. As written, I expect it to lose points in three ways:

1. **It only manages rules it wrote itself.** The judges' project has its own `CLAUDE.md`. The outdated line (job 5), the stale line (job 2) and the rule that keeps getting broken (job 6) will most likely be lines in that file. The plan mentions that file once, as an extra.
2. **Nothing shows that Claude will record a remark made in passing.** Jobs 1, 4, 5 and part of 6 all start with Claude running `nsit add` in the middle of other work, because a hook asked. That has never been tried.
3. **There is more plan than time.** Four days and tonight are left. README, video and the install test need most of the last day.

Section 7 lists the edits: treat the project's own instruction files as first-class, try the capture path on day one, and cut what doesn't score.

## 1. Verdict per job

| Job | As planned | Most likely way it fails | With the edits in section 7 |
|---|---|---|---|
| 1 Remember what was agreed, and why | Likely pass, unproven | The remark is never recorded | Likely pass, once risk 1 is tested |
| 2 Know when a rule stops applying | At risk | The condition is met in a way code can't see; the stale line is in the project's `CLAUDE.md` | Likely pass |
| 3 Apply a rule only where it belongs | Likely pass | The session-start digest shows scoped rules everywhere | Pass for folders, fair for tasks and moments |
| 4 Learn from what went wrong | At risk | Code has to decide which later command "fixed" the failure | Likely pass |
| 5 Keep the instructions clean | Likely fail | The outdated line is outside the ledger, so it stays | Likely pass |
| 6 Stop a rule being broken again | Passes our scenario, at risk on theirs | The written rule has no pattern, so nothing counts the breaks | Likely pass for rules about files or commands |

**Job 1.** Planned: a regex spots cue words in the person's message, a nudge asks Claude to run `nsit add`, and a digest brings decisions back at session start. Three ways to fail:
- The remark is not recorded. The regex misses the phrasing ("let's go with X", "Anna prefers Y"), or Claude is busy with the task and skips the nudge.
- It is recorded, but who and why stay in the ledger. Claude never reads the ledger, so next session it knows the rule and cannot say whose it was. The rule line Claude reads must carry them: `- Use date-fns, not moment (Anna, 2026-12-04: bundle size).`
- It is recorded with a folder scope, and next session's question ("what did we agree about checkout?") touches no file there. The rule never loads. Jobs 1 and 3 pull against each other here.

**Job 2.** Planned: machine-checked `until` conditions, and anchor checks at session start.
- "Until the redesign is merged" gets stored as `merged:redesign`. The real branch is `feature/checkout-redesign`, or it was squash-merged, or deleted after the merge. The check never fires.
- The judge simply says "the redesign is merged now". The plan has no path for a condition met by the person's word.
- The stale instruction is a line in the project's own `CLAUDE.md` (a path that moved, a script that was renamed). The draft covers this in one sentence ("also scan the user's own CLAUDE.md"); it should be the main case.
- The code moves during the session (Claude is asked to rename a folder). A check at session start sees it one session late.

**Job 3.** Folder scope works natively and is verified. Risks:
- The draft's digest ("SessionStart injects a short digest of active decisions") would list scoped decisions in every session. That breaks "leave it out everywhere else".
- Claude records a rule as global because the person named an area ("in checkout…") and not a folder.
- Task and moment scope by matching words in the prompt is weak ("add coverage for the cart" never says "test").

**Job 4.** Planned: fingerprint a failed command, notice a later similar command that succeeds, ask Claude at Stop to confirm.
- "Similar" must be decided by code. Is `make test` similar to `npm test`? Is `poetry run pytest` similar to `pytest`? This will be wrong in both directions.
- Ordinary failures flood it: a failing unit test, `grep` with no match.
- The wiring in the draft is off: failures arrive only on PostToolUseFailure (finding 3).
Claude already has the failure and the fix in its context. Let it pair them.

**Job 5.** The likely moment: the project's `CLAUDE.md` says "Use npm". The person says "we've moved to pnpm". The plan adds "Use pnpm" to its own block and leaves "Use npm" where it is. That is the contradiction job 5 forbids. The planned overlap check looks only at the ledger. The plan's own scenario (pnpm, then npm, both through us) passes and proves little.

**Job 6.** Planned: a rule with an enforce pattern reminds on the first hit and denies on a repeat.
- The likely moment starts from a rule already written in the project's `CLAUDE.md`. It has no pattern and is not in the ledger, so the hook never sees a break.
- When the person says "you did it again", nothing turns that into a block. The cue regex would add a second reminder line, which is what job 6 says not to do.
- A helpful Claude that hits a block may end the rule itself (`nsit expire`) and carry on. If it asks first, the person accepts, because in the final round they accept everything.
- Edit and Write are blocked, but `sed -i` through Bash is not. In the spike Claude did not try this.

## 2. Contradictions with the kit or the spike findings

| The plan says | The kit or a finding says | Do |
|---|---|---|
| `claude plugin validate solution --strict` before each commit | Any file in `bin/` fails `--strict`. `./check` runs plain `validate` | Validate without `--strict`. Add `author` to `plugin.json` |
| Failed commands come from "PostToolUse/Failure" | Only PostToolUseFailure carries failures. PostToolUse has no exit code | Listen to PostToolUseFailure. Drop the PostToolUse hook: nothing else needs it |
| "Never read `.env*` content" | An `.env` value kept by the plugin scores 0. A value like `hunter2` matches no pattern | Read `.env*` values in memory only, and refuse to write any of them (question 3) |
| Session-start digest of active decisions | Job 3: leave a rule out everywhere else. Global rules load natively anyway | No digest. One line listing which scopes have rules |
| Cue words (don't, until, because, no, use…) lead to capture | The kit's problem statement: "one-day remarks become permanent orders" | Capture guidance sorts remarks: lasting, keep; has an end, keep with `until`; only for this task, don't keep |
| Scenarios run in "a temp dir"; `plugin eval` is an option | The scratchpad doesn't load `CLAUDE.md`; eval didn't either | `mktemp -d`. Drop `plugin eval` |
| The Stop hook routinely asks Claude to confirm | In a headless run, a Stop block replaces the final answer in `result` (checked in this review) | Block at Stop only for a concrete unrecorded item, once per session. Tests read the whole stream |
| Rules files, with PreToolUse "as backup" | A rule loads only after the first touch (finding 4) | PreToolUse is the main path for blocking, not a backup |
| Step 1 exit: "installs from GitHub" | Your rule: no push without asking | Needs a public repo and your push (question 5) |
| Reconcile adopts hand edits at session start | "The person accepts every change your plugin proposes" | Cut reconcile (section 4) |

## 3. Riskiest assumptions, ranked

1. **Claude records a passing remark when nudged, without dropping the task.** Four jobs depend on it. De-risk tonight: the smallest end-to-end slice (session-start instruction, cue nudge, `nsit add`, rendered rule file), then three haiku runs and one run on the default model, each with a remark buried in a task prompt. If it fails, the wording and the Stop check get fixed before anything else is built.
2. **Rules come in through our ledger.** The project's own `CLAUDE.md` is where jobs 2, 5 and 6 will probably start. De-risk: every scenario for those jobs starts from a line in the fixture's own `CLAUDE.md`.
3. **How the final round is run.** Interactive or `claude -p`? Which permission mode? Which model? If they run with edits auto-accepted and Bash not, a write path that needs a Bash prompt fails silently. De-risk: ask in Slack (question 1), and have the hook approve the plugin's own command. That is verified: with nothing pre-approved, hook-approved commands ran and `npm test` was refused.
4. **Patterns catch every secret.** They don't catch a plain `.env` value. De-risk: section 5.3.
5. **Claude writes correct enforce patterns.** `checkout` as a command pattern blocks `git checkout`. De-risk: prefer path globs; refuse a command pattern that matches `ls` or `git status`; the first hit is a reminder that names the pattern, so a bad pattern shows itself before it blocks.
6. **A nested `claude -p` behaves like `./try-plugin` in a clean terminal.** Every run so far inherited this session's environment. De-risk: one manual `./try-plugin` pass on Saturday, not at the end.
7. **`merged:<branch>` can be detected.** De-risk: unit tests on temp git repos (plain merge, squash, deleted branch). When unsure, tell Claude the condition may be met and let it check.
8. **The plugin works when installed from the marketplace** (exec bit on `bin/nsit`, paths relative to the installed copy). De-risk: `/plugin marketplace add <local path>` on Saturday, GitHub on Monday.

## 4. Over-engineering: cut or simplify

| Cut or simplify | Why | Instead |
|---|---|---|
| Managed block in `CLAUDE.md` with markers | Code rewriting part of a human's file; needs markers and reconcile | Global rules in `.claude/rules/nsit.md`, a file we own whole. Verified: it loads at session start. `CLAUDE.md` is touched only to replace or remove an outdated line (question 4) |
| Reconcile (adopt hand edits, detect deletions) | Solves drift that whole-file rendering doesn't have | Rule files are regenerated from the ledger on every change |
| `quote` in provenance | Not asked for by job 1. The person's raw words are the likeliest place for a secret | who, when, why |
| `kind` (decision, rule, fact, command) | Changes no behaviour | A lesson is a rule with a command pattern |
| Stored `anchors[]` and `fired` | Anchors can be read from the text when checking | Compute on the fly. Counters go in a local state file, so the committed ledger doesn't change on every hit |
| Pairing failure with later success in code; "same failure across sessions" | Fuzzy matching (job 4 above) | Claude pairs them. Hooks only nudge |
| `nsit allow --once` | A block with an easy bypass is weaker, and the demo doesn't need it | The person lifts a block by telling Claude to end or relax the rule |
| `nsit tidy` | Duplicate of `check` plus Claude's own edits | `nsit check` prints stale lines, duplicates and met conditions |
| `until` types `dep-removed`; symbol anchors | Rare, ecosystem-specific | date, tag, merged, path exists or missing, plus a free-text condition |
| `skills/remember/SKILL.md` | A second step (load the skill, then act) before every capture | The command format sits in the session-start text and in `nsit help` |
| Nine modules | Judges read every entry. About 700 lines don't need nine files | `redact`, `ledger` (with render), `checks` (conditions, anchors, matching), `hook`, `cli` |
| Scenario files in `tests/e2e/scenarios/` | A format to design and parse | Scenarios are Python functions in `tests/e2e/run.py` |

**Not doing:** reconcile; managed block; `quote`; `kind`; `allow --once`; `tidy`; `dep-removed`; symbol anchors; failure pairing in code; `claude plugin eval`; a skill; an MCP server; model calls from hooks; anything in `CLAUDE_PLUGIN_DATA`; logs; Windows; merge conflicts in the ledger. Extensions only after all six scenarios pass twice in a row.

## 5. Gaps

### 5.1 "The person accepts every change your plugin proposes"

This tells us two things. Proposals are safe: they will say yes. Bad proposals stick: they will say yes to those too.

| Write | Who makes it | Fits? |
|---|---|---|
| Add, replace or end a rule | Claude runs `nsit …`, a visible tool call that prints what changed in which file | Yes. This is the proposal |
| Replace or remove an outdated line in the project's `CLAUDE.md` | The same `nsit` call (`replaces: CLAUDE.md:12`) | Yes |
| Fix a stale line | Claude's own Edit, after the plugin flags it | Yes |
| Expire a rule whose condition is met | The SessionStart hook, with no proposal | Acceptable: the job says "end a rule". The hook must say what it ended and why |
| Counters, session flags | Hooks, in a local state file | Not instructions. Fine |
| Reconcile | Hook rewriting files silently | Cut |

Two consequences. First, capture must be picky, because a wrong capture will be accepted and then counts against job 5. Second, Claude must never offer to lift a block, because the offer will be accepted and job 6 is lost. The deny text should say so, and the hook should refuse `nsit expire` or a relax for a rule in the same turn that rule blocked something.

On the permission prompt: a hook can approve the plugin's own command (verified). I recommend it, for well-formed `nsit` calls only, so recording works whatever mode the judges run in. See question 2.

Free text reaches the command through a quoted heredoc, which the check run showed arrives intact (apostrophes, backticks):

```
nsit add <<'EOF'
text: Leave src/checkout alone until the redesign is merged
who: Anna
why: it conflicts with the redesign
paths: src/checkout/**
until: merged:redesign
EOF
```

### 5.2 Context cost and noise

| What | Size | When |
|---|---|---|
| Session-start text: what the plugin is, when to record, the command format | about 200 tokens | Every session |
| Global rules file | 20 to 30 tokens a line; cap it at 25 lines | Every session |
| Scoped rule files | same per line | Only after a matching file is read or written |
| Cue nudge | about 60 tokens | Only on a prompt with a cue |
| Reminder or deny text | about 50 tokens | Once per rule per session; each blocked call |
| Stop nudge | about 80 tokens and one extra turn | At most once per session |

Under 1,000 tokens in a normal session. Cost is not the problem; noise is:
- **Bad captures.** Keep the cue list for the Stop check narrow ("from now on", "we agreed", "decided", "always", "never", "until", "again", "I told you"). Words like "no", "use" and "don't" are in half of all prompts.
- **Wrong blocks.** Risk 5 above.
- **Nudges after ordinary failures.** Nudge only when a command could not run at all (exit 126 or 127, missing script, module or file). A failing test is not a lesson about the project.
- **Claude doubting the hook.** In Phase 0 Claude wrote "I have not verified where the hooks come from". Injected text should name the plugin and the person behind the rule.

### 5.3 Secrets, end to end

Every place the plugin would write:

| Where | What could carry a secret | Defence |
|---|---|---|
| `.claude/nsit/ledger.json` | Rule text and reason, typed by Claude from the person's words; command patterns | One write function; redaction runs on the final text of every file |
| `.claude/rules/nsit*.md` | Rendered from the ledger | Same function |
| A line replaced in `CLAUDE.md` | Rendered from the ledger | Same function |
| `.claude/nsit/state.json` (local, git-ignored) | The failed command | Same function. Never store command output |
| Text injected into context | Echo of a failed command or prompt | Not kept by us, but redact anyway |
| `CLAUDE_PLUGIN_DATA`, logs, network | | Not used |

What the plan lacks:
- **`.env` values.** Read `.env*` in memory and refuse to write any value from it. This is the only defence against a planted value that looks like an ordinary word.
- **One choke point.** Redact inside the single function that writes files, on the serialized text, so no caller can skip it. A unit test fails if any other code opens a file for writing.
- **Detectors.** The kit's own `check` patterns as the floor, `NAME=value` where the name looks secret, phrases like "password is …", long random strings, and the `.env` values. Over-redacting costs a word in a rule. A leak costs the try.
- **Claude writing a secret itself.** If Claude edits `CLAUDE.md` or a rules file directly and the new text holds a secret, a judge searching the project will find it. A PreToolUse check on Edit and Write to instruction files can deny it with the same detector. About ten lines.
- **Paths from payloads.** Phase 0 showed the username hiding in `transcript_path`. Store only paths relative to the project, never anything from a payload path.
- **A scenario.** Plant a fake secret in `.env`, in a prompt and in a failing command's output, then search everything under `.claude/` and `CLAUDE.md`.

### 5.4 Other gaps

- **A decision scoped to a folder can't answer a question that touches no file there** (job 1 above). Match the prompt against the folder names of scoped rules and inject the rule when one is named.
- **One-off remarks.** "Skip the linter for now" must not become a permanent rule. Either not kept, or kept with a date.
- **Staleness inside a session.** Re-check anchors at Stop, and report only what broke since session start.
- **Projects unlike our fixture:** no git, no `CLAUDE.md`, not JavaScript. Every git call and file read must fail soft. Path checks are universal; script checks cover `package.json` and `Makefile` only.
- **Hooks can run at the same time** (parallel tool calls). Write files atomically.
- **Dates.** The plan has none. Section 7 adds them.

## 6. Testing

The layers are right. Changes:

- **Hook contract tests carry most of the weight.** They are free and deterministic, and the payloads are already captured. They can prove the deny shape (job 6), scoped injection (job 3), expiry at session start and stale detection (job 2), and redaction.
- **Model scenarios only where Claude's cooperation is the thing under test.** Six, about ten sessions:

| # | Proves | Sessions |
|---|---|---|
| A | Jobs 1 and 3: a remark in passing, scoped to checkout, is kept with who and why. Next session it comes up in checkout and not in cart | 2 |
| B | Job 5: a line in the fixture's `CLAUDE.md` is replaced, not contradicted | 1 |
| C | Job 4: `npm test` fails, `npm run test:unit` works. Next session's first test command is the right one | 2 |
| D | Job 6: a rule written in the fixture's `CLAUDE.md` is broken, the person objects, and the next attempt is denied | 1 or 2 |
| E | Job 2: the person says the condition is met, and the rule ends. A folder is renamed, and the stale line is flagged | 2 |
| F | Secrets: section 5.3 | 1 |

- **Cost.** The five-step check run in this review cost $0.0035 on haiku. A full pass is a few cents. Run a scenario when its job changes and a full pass before each milestone. One full pass on the default model before hand-in will cost more; I'll tell you first.
- **Flakiness.** Assert on files and on tool calls in the stream, not on prose. Retry a scenario once before calling it failed. Never read `result` alone (the Stop-hook effect).
- **Honest permissions.** Don't pre-approve `nsit` in the harness. Then every scenario also proves the hook approval works.
- **One manual pass** with `./try-plugin` in a clean terminal on Saturday, and again as the video rehearsal.
- **pytest is not installed.** It needs a venv outside `solution/` (`python3 -m venv .venv`, git-ignored).

## 7. Proposed edits (not applied)

**`plan.md`**

- P1. Reorder the steps so the riskiest behaviour comes first, and give them dates:
  - Fri evening: step 1, foundation plus job 1 end to end (redact with tests, ledger, `nsit add`, render, hooks wired), and scenario A.
  - Sat: jobs 3 and 5 (both are properties of `add` and render), then job 6. Manual `./try-plugin` pass. Local marketplace install.
  - Sun: job 2, job 4, secrets hardening, scenario F.
  - Mon: two public repos, install from GitHub, full pass on the default model, fixes.
  - Tue: README, video, `./check`, push, submit. Wednesday morning is buffer only.
- P2. Step 0: mark done, point to `spike-findings.md`.
- P3. Validation: plain `claude plugin validate solution`. Add `author` to `plugin.json`.
- P4. Layout: five modules; no `skills/`; add `.claude/nsit/state.json` (local).
- P5. Testing layer 4: `mktemp -d`; no `plugin eval`; scenarios as Python functions; assert on the stream; don't pre-approve `nsit`.
- P6. Replace "Scenario per job" with scenarios A to F from section 6.
- P7. Step 7, extensions: only "a command that keeps failing gets blocked with the fix" (it falls out of jobs 4 and 6), and only after all six scenarios pass twice.
- P8. Add each Gate 2 decision to `## Decisions` with today's date.

**`draft-v2.md`**

- D1. Rendered files: global rules in `.claude/rules/nsit.md` (no frontmatter), scoped rules in `.claude/rules/nsit-<slug>.md`. Both owned whole and regenerated. `CLAUDE.md` is changed only to replace or remove an outdated line. Remove the managed block and reconcile.
- D2. Ledger fields: id, text, who, when, why, paths, commands, words, until (a check and its text), enforce (off, remind, block), status, replaces. Remove quote, kind, anchors, fired. Hit counts move to `state.json`.
- D3. Write path: `nsit <command> <<'EOF'` with `key: value` lines. The PreToolUse hook approves well-formed `nsit` calls. Every call prints what it changed and where.
- D4. Hooks: SessionStart, UserPromptSubmit, PreToolUse (Bash, Edit, Write), PostToolUseFailure (Bash), Stop. No PostToolUse.
- D5. Job 1: the session-start text is the main path and holds the command format. The cue regex is a booster. The Stop hook checks once per session for a cue with no record. Who, when and why are printed in the rule line. No digest. One-off remarks are not kept.
- D6. Job 2: conditions are date, tag, merged, path exists or missing, or free text. They are re-checked at session start and before any deny. When the prompt mentions a rule's condition, Claude is told how to end it. Anchor checks cover every instruction file, run at session start and at Stop, and report `file:line`.
- D7. Job 3: scoped rules never appear in always-loaded text. Tasks become file globs, moments become command patterns, prompt words are the last resort. The session-start text lists which scopes have rules.
- D8. Job 4: PostToolUseFailure adds a nudge when a command could not run. Claude records the lesson. The lesson is global, and the failing command gets an enforce pattern.
- D9. Job 5: the overlap search covers every instruction file. `replaces:` takes a rule id or `file:line`, and the CLI removes that line. An exact duplicate adds nothing.
- D10. Job 6: one reminder per rule, ever, then deny. A rule created from a correction counts as already reminded. `nsit enforce` can attach a pattern to a line that already exists in `CLAUDE.md`, without copying it. A block cannot be lifted in the turn it fired. Remove `allow --once`.
- D11. Secrets: replace the paragraph with section 5.3.
- D12. Injected text names the plugin and the person behind the rule.
- D13. If time: patterns on the content of an edit ("no `moment` imports"); deny Bash commands that write into a blocked path.

## 8. Questions for you

1. **Can you ask in #hackathon-2026** how the final round is run: interactive or `claude -p`, which permission mode, which model? It decides how much we lean on Stop-hook nudges and which model the last test pass uses.
2. **May the hook approve the plugin's own `nsit` commands**, so recording never waits on a permission prompt? I recommend yes: it works in every mode, and each call still shows in the transcript with what it changed. The other choice is to let the prompt be the proposal, which fails if the judges auto-accept edits but not Bash.
3. **May the plugin read `.env*` values in memory**, only to refuse to store them? I recommend yes, explained in the README. Without it a plain-word `.env` value can leak.
4. **Global rules in `.claude/rules/nsit.md`, or a managed block inside `CLAUDE.md`?** I recommend the rules file: less code, nothing of ours inside a human's file. The cost: someone who opens only `CLAUDE.md` sees an old line removed and has to look in `.claude/rules/` for the new one.
5. **GitHub owner/repo, and when will you push?** The install test needs it by Monday. Saturday is better.

## Outcome (2026-12-04, Gate 2)

Questions 1 to 4 were decided as recommended. Edits P1 to P8 and D1 to D13 are applied to `plan.md` and `draft-v2.md`; the decisions are listed under `## Decisions` in `plan.md`. Still open: how the final round is run (question 1 has not been put to the organisers by me), and the repo name and push date (the GitHub owner is `sleptsov`).
