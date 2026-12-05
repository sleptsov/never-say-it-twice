# Step 4: rules that end, and lines gone stale (job 2)

**Their words:**
Can we proced with next step?

(Answers to my two questions: "Start + each prompt (Recommended)" and "Haiku + one Opus (Recommended)".)

**What I did:**
- I read the plan and the code, wrote down a design, and asked the advisor. It made five changes:
  - never refuse an `until`;
  - infer the merge check from the person's words;
  - compare merges with main or master, not HEAD;
  - drop the reflog;
  - check conditions only at session start and when the person writes.
  The last one changes the plan, so I asked: they chose that option, and approved haiku runs plus one Opus 5.5 run for scenario E.
- I checked a saved transcript: the SessionStart hook runs before CLAUDE.md and the rules files load.
- I built:
  - `until` checks: merged, date, tag, path-exists and path-missing, kept in the person's words, with the check inferred or written out;
  - a rule ends by itself when its check is met, and Claude is told only that a squash merge or a deleted branch may have ended it;
  - `nsit expire`, behind the turn guard: on a CLAUDE.md line's copy it ends only the block;
  - a nudge when a prompt says a rule's condition is met;
  - stale lines: backticked paths gone from the code but known to git, missing scripts and make targets, and rule scopes. Session start lists them, and Stop lists the ones that went stale during the session.
- I added unit tests, including `merged:` on temporary git repos for plain, fast-forward, pull-request and squash merges, with the branch kept and deleted. 257 pass. I broke the code on purpose twice, and the tests caught both breaks.
- I added scenario E to the harness and dry-ran its mechanics without a model.
- Live runs, scenario E:
  - `auto` (the branch is merged between sessions, and session 3 renames a folder): 2 of 2 haiku runs pass.
  - `said` (the person says the condition is met): 1 of 1 haiku run and 1 of 1 Opus 5.5 run pass.
  - About $0.25 in all, $0.21 of it the Opus run.
- Found live and fixed: Claude told the person it hadn't changed the ledger; the note now says the plugin did. I verified this in a rerun.
- On the advisor's review I fixed three more things:
  - `nsit expire` now cleans a blank `who` the way the other commands do;
  - the format's `who:` line now says "Anna's call" means Anna, because haiku kept the git user in 2 of 3 runs;
  - scenario E now checks `who`. Not verified live yet.
- I updated the plan's decisions and draft-v2's job 2 section.

**Files changed:**
- solution/nsit/checks.py, cli.py, hook.py, ledger.py
- tests/unit/test_checks.py, test_cli.py, test_hook.py; tests/e2e/run.py
- docs/planning/plan.md, docs/planning/draft-v2.md

**Where it stands:** Step 4 is done: scenario E and the `merged:` tests pass. Waiting for them on three things:
- approval for a small haiku regression batch (remember, block, and an expire rerun), because step 4 changed text every session sees;
- the two manual exit items from step 3.
Next is step 5 (learn from failure, and secrets), not started.
