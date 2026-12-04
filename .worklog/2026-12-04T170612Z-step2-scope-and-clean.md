# Step 2: scope and clean (jobs 3 and 5)

**Their words:**
go, step 2, run what you need

**What I did:**
- Before building, I asked the advisor about my design. It suspected that PreToolUse context reaches Claude only after the tool runs; I checked a spike transcript and confirmed it. So I dropped the planned Edit injection and show a rule that must come first as a "soft deny" (a deny that says it is not a block). It also suggested comparing the Stop cue with the last successful add, removing a CLAUDE.md line without rewriting the rest, and judging scenarios from the session transcript. I did all four.
- I wrote `solution/nsit/checks.py` (globs, command patterns, folder words, overlap between lines, the project's instruction files) and extended the CLI (`commands:`, `replaces:`, `new: yes`, overlap refusal, the 25-rule cap, duplicates of CLAUDE.md lines) and the hook (Read marks a rule shown, soft deny on a new file in a scoped folder or a matching command, rules for a folder the prompt names).
- I added scenarios `scope`, `clean` and `softdeny` to `tests/e2e/run.py` and ran them on haiku and Opus 5.5. Live runs found that a replacement rule scoped to `commands:` vanished from session start; I fixed it. Two harness checks were too strict; I fixed those. A symlink path mismatch on macOS was fixed too, but the run I blamed on it actually had another cause (the prompt had already shown the rule), which I noted honestly in the plan.
- At my second review the advisor found that two chained `replaces: CLAUDE.md:N` could delete the wrong line once the first removal shifted the numbers. I confirmed it with a test and fixed it: refs carry a hash of the line text. On its suggestion I also tested overlap against an invented 40-line CLAUDE.md and tuned the stopword list, and corrected the plan's record of which runs used which code.
- Final code: scope and clean pass on haiku; Claude used the hashed ref from the refusal list. 168 unit tests pass, validate exits 0. Live runs this step cost about $0.69.

**Files changed:**
- solution/nsit/checks.py (new), cli.py, hook.py, ledger.py, redact.py
- solution/hooks/hooks.json
- tests/unit/test_checks.py (new), test_cli.py, test_hook.py
- tests/e2e/run.py
- tests/fixtures/sample-app/CLAUDE.md
- docs/planning/plan.md, docs/planning/draft-v2.md

**Where it stands:** Step 2 is done. Next is step 3 (block, job 6), not started; its live runs need their approval.
