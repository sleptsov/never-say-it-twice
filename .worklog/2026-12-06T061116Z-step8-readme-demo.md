# Step 8: the README, the demo script, and ./check

**Their words:**
proceed with step 8

**What I did:**
- I read the plan's step 8, the brief and `./check`, and asked the advisor before writing.
- I replaced the brief with our own README:
  - what each job does;
  - install;
  - what it writes where;
  - secrets (`.env*` read in memory only);
  - network: none (only local, read-only `git`);
  - failing open;
  - known limits;
  - how it was tested.
  I checked the claims against the code, not the design draft: the draft said the state file keeps a failed command, but the code keeps only the time.
- The install section shows the two-step form step 6 ran. I didn't run the brief's `--marketplace` one-liner: its help says it adds the marketplace to user settings.
- I gave `marketplace.json` the plugin's own description.
- I checked that the code parses as Python 3.9.
- I wrote `docs/demo.md` (a script of at most 3 minutes, using only prompts the scenarios passed with) and `tests/demo/setup.sh`, which builds the demo project.
  - I ran the setup without a model: `npm test` can't run there, and `npm run test:unit` can.
  - On the advisor's advice I rehearsed every step's `nsit` calls and hooks without a model. They all work.
  - pnpm isn't installed on this machine, so I moved the pnpm step to the end of the demo.
- The README, the plan's step 8 decisions and the demo files are in three commits. The first commit, "Step 8: README replaces the brief", also holds the demo files, though its message doesn't name them.
- 331 unit tests pass, `claude plugin validate solution` passes, and `./check` says "All good".
- I can't record the video or submit; those are theirs.

**Files changed:**
- README.md, .claude-plugin/marketplace.json
- docs/demo.md, tests/demo/setup.sh
- docs/planning/plan.md

**Where it stands:** Step 8's repo part is done and pushed. Waiting for them on three things:
- record and host the video;
- put its link in the README in place of "(link to come)", and push before Wed 9 Dec 09:00 CET;
- submit in the hackathons app.

The full demo hasn't been run with a model; a dry run costs usage, so it waits for their OK. Step 7 is still optional and not started.
