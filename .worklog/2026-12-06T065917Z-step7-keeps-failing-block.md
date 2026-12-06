# Step 7: a command that keeps failing gets blocked

**Their words:**
proceed with step 7

(Answers to my three questions: "Haiku pass first (Recommended)", "The hook, by itself (Recommended)" and "Haiku + demo beat (Recommended)".)

**What I did:**
- I read the hook's failure code and asked the advisor. Then I asked them three things, because step 7's precondition wasn't met and the extension reverses their step-5 decision ("soft reminder, no hard block").
- **Haiku pass of every scenario:** 9 of 9, each on the first try ($0.08). With the Opus pass from step 6, every scenario has now passed twice in a row.
- **Tests first:** I wrote 7 hook tests, then the code.
  - **The rule now:** a command that matches a kept lesson's `fails`, and still can't start after the reminder, gets blocked by the hook itself. "Can't start" means exit 126 or 127, "command not found" or "Missing script"; never a failing test or a missing module.
  - **The deny** says the command could not run twice, and gives the rule's way.
  - **Bug fixed along the way:** before, a lesson's command failing again made Stop ask for a lesson that already existed.
  - I broke the code on purpose three times, and the tests caught each break.
  - On the advisor's final review I added a test showing the person can lift such a block ("jest is installed now"), while "an exception this once" can't.
- **Live runs:**
  - **New `learn keeps` variant, three runs on haiku:** the block was set every time. In session 3 Claude never tried `npm test` and used the rule's command instead. My check had wanted a deny there, which was too strict; I changed it, and the third run passed. So the "could not run twice" deny wording has been seen only in unit tests.
  - **Haiku regression:** learn and block pass.
  - **Demo:** I added the extension as step 7 of the demo. The rehearsal on Opus 5.5 passed 13 of 13 ($1.61): Claude showed the failure, said the plugin now blocks `npm test`, and said how to lift it.
  - About $1.75 of live runs in all.
- **Docs:** I updated the README (a "Beyond the six jobs" section, the job 4 row, what the hooks write, and two known cases where the block can be wrong), the `nsit` help text, draft-v2 and the plan's decisions.

**Files changed:**
- solution/nsit/hook.py, cli.py, ledger.py
- tests/unit/test_hook.py; tests/e2e/run.py
- README.md, docs/demo.md, docs/planning/plan.md, docs/planning/draft-v2.md

**Where it stands:** Step 7 is done and pushed; 339 unit tests pass and `./check` is all PASS. After the change only learn, block and the demo were re-run, not the other scenarios. Still theirs:
- record the video (the demo is now 9 prompts);
- put the link in the README;
- submit before Wed 9 Dec 09:00 CET.
