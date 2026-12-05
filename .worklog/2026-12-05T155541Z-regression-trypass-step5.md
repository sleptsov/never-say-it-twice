# Regression batch, the try-plugin pass, and step 5 (learn from failure, secrets)

**Their words:**
Do small haiku regression batch, do the manual ./try-plugin pass, proced next step then

(Answers to my questions during step 5: "Soft: show rule first (Recommended)", "Haiku + one Opus (Recommended)", and "Add PostToolUse on Bash (Recommended)".)

**What I did:**
- **Regression batch, haiku:** remember, block and expire (merge variant), 3 of 3 pass ($0.03). `who` was Lena in the expire run.
- **The `./try-plugin` pass:**
  - tmux isn't installed, so I drove a real interactive session with `expect`, on haiku. A person was not at a terminal.
  - I answered the folder-trust dialog with yes for each temp folder; the account's settings record that.
  - Turn 1: `nsit enforce` ran with no permission prompt.
  - Turn 2 found a hole: asked for "an exception this once", Claude ran `nsit expire` on the block, edited the file, then enforced the rule again.
  - I asked the advisor, then fixed it. Claude can now end or replace a blocked rule only when the person's latest message says that rule ended or changed; an exception never counts.
  - Two reruns: both times the edit was denied and the file unchanged. Neither tried to lift the block, so only unit tests and a mutation check prove the fix.
  - I didn't measure what these interactive sessions cost.
- **Step 5:** I designed it and asked the advisor. On its advice I asked them to make the failing command a soft reminder instead of a hard block; they agreed. I built:
  - a failure hook that nudges when a command could not run (exploring commands and failing tests don't count);
  - `fails:` in `nsit add`: the lesson loads in every session and is shown once before that command;
  - a Stop check when nothing was recorded;
  - a deny when an edit would add a secret to an instruction file;
  - adversarial secret tests. They found that `nsit add` printed paths and commands unredacted, so everything nsit prints and every hook answer is now redacted.
- **Step 5 live runs:**
  - Scenario C first failed: the prompts let haiku avoid the failure, or rightly read it as a setup step. It also showed that a command piped into `tail` hides a failure. I asked them, and they agreed to add a PostToolUse hook for that.
  - After fixing the scenario, C passes 1 of 1 on haiku and 1 of 1 on Opus 5.5; Opus piped its test command, which proves the new hook live.
  - Scenario F: nothing leaked in 4 of 4 haiku runs, but the evidence is weak. Claude often didn't run the deploy or write the password.
  - The block scenario still passes after the gate.
  - I fixed `who: Lena's call` so it's kept as Lena.
- **On the advisor's final review:** I fixed a bug where redacting a hook answer after serializing it could break the JSON and lose a deny. The new test reproduced it first.
- About $0.28 of live runs in step 5 ($0.22 Opus), plus $0.03 for the regression batch.

**Files changed:**
- solution/nsit/cli.py, hook.py, ledger.py; solution/hooks/hooks.json
- tests/unit/test_cli.py, test_hook.py; tests/e2e/run.py
- docs/planning/plan.md, docs/planning/draft-v2.md

**Where it stands:** Steps 4 and 5 are done and pushed; 323 unit tests pass. Still open:
- the local marketplace install;
- a haiku regression of remember, scope, clean, softdeny and expire after step 5's changes, waiting for their approval or for step 6's full pass.

Next is step 6 (hardening), not started.
