# Fix the block-lift and cd findings, then commit and push

**Their words:**
fix the block-lift and cd findings too, then commit and push

**What I did:**
- The other session's entry named both findings in one line each. I reproduced them from the code before changing anything:
  - **Block lift:** any strong cue, including the person repeating the rule ("I told you", "never again", "remember that"), counted as "the rule changed". So Claude could then replace or end a blocked rule, and the block was gone.
  - **cd:** a failed `cd app && npm test` was ignored, because its first word `cd` counts as exploring.
- **Tests first:** 8 new tests. The 6 that show the bugs failed; the 2 that guard against overreach (a real change still lifts a block, a `cd` on its own is still ignored) passed already.
- **Fix 1, `hook.py`:** I split the strong cues into a change ("from now on", "we moved to", "no longer"…) and a repeat ("I told you", "never again", "remember that"…).
  - Only a change, an end or "it works now" lifts a block.
  - It never lifts when the message repeats the rule or objects that it was broken.
  - The Stop reminder still uses all the strong cues, as before.
- **Fix 2, `hook.py`:** the first word is now taken after any leading `cd dir &&` or `cd dir;`.
- **Commits:** one per fix. I staged the first fix's hunks on their own and ran the tests on that staged copy in the scratchpad first: 352 passed. With both fixes, 356 pass.
- **Docs:** README (the lift rule, `cd` in job 4, 356 unit tests), draft-v2, and a dated entry in the plan's decisions.
- **Checks:** `claude plugin validate solution` passes and `./check` says "All good". I did not re-run any live scenario for these two fixes: they didn't mention runs this time, and I'm meant to ask first.

**Files changed:**
- solution/nsit/hook.py, tests/unit/test_hook.py
- README.md, docs/planning/draft-v2.md, docs/planning/plan.md

**Where it stands:** Done and pushed. Not checked live: these two fixes. Still open from the other session's review: the "17:00" line-ref, CRLF, and the not-yet-existing-branch findings. Still theirs: submit before Wed 9 Dec 09:00 CET.
