# Ponytail review of main against the starter kit and the requirements

**Their words:**
/ponytail:ponytail-review do a review againg main brand and requirements.

**What I did:**
- I read "main brand" as the main branch. We are on main, so I compared it with the starter kit as the organisers amended it (`dea90b7`, 74 commits on top).
- For requirements I used the kit's brief README at `dea90b7`, the hackathon page (`../hackathon.md`) and the kickoff prompt's hard constraints.
- I read all of `solution/` (hooks, `nsit` CLI, ledger, checks, redact) and the README. I ran the unit tests (339 passed), `./check` (no FAIL, 1 WARN for uncommitted work-log entries) and `claude plugin validate solution --strict`. The strict run fails on two warnings: files in `bin/`, which claude.ai refuses, and a missing icon.
- I checked each suspected bug with throwaway scripts in the scratchpad, outside the repo. Confirmed:
  - a person repeating a rule ("never again") lets Claude replace a blocked rule and lose its block;
  - `.env` plain values get redacted, which breaks scopes and rule text;
  - a failed `cd dir && npm test` is ignored;
  - common objections miss the correction cue;
  - a rule text ending in a time ("17:00") is read as a line ref;
  - removing a CLAUDE.md line turns CRLF into LF;
  - `until: merged:<branch>` for a branch that doesn't exist yet never ends by itself.
- `claude plugin install --help` shows a `--marketplace` flag, so the kit's one-command install form exists. I did not run an install.
- I asked the advisor once before writing the report. It had me test the block-lift case all the way through (it holds) and re-rank the findings.
- Another session ran the same review in parallel. While I worked, it added three work-log entries and changed `redact.py`, `hook.py` and two test files. Those changes are not committed. I did not touch them. I re-ran my checks on its changes:
  - the correction phrases now match;
  - folder-name scopes survive;
  - "development" and "localhost" in rule text are still redacted;
  - the block-lift and `cd` findings are still open.
- I changed no code.

**Files changed:**
- none (only this entry)

**Where it stands:** Review reported. I'm waiting for them to pick which findings to fix. The uncommitted edits from the other session and five work-log entries, this one included, still need committing before the deadline.
