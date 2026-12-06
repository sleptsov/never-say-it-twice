# Fix the rest of the review, then commit and push

**Their words:**
Do other fixes worth fixing, then commit and push

**What I did:**
- First I checked for changes from the other session. The tree was clean and origin had nothing new.
- I fixed what was left of my review that was worth fixing, writing a failing test first for each bug:
  - **Finding 5:** `nsit enforce` took a rule text ending in a time ("Never deploy after 17:00") for a `file:line` ref and refused it. The ref pattern no longer allows spaces.
  - **Finding 6:** removing a line from a `CLAUDE.md` with Windows line endings rewrote every line ending. `remove_lines` now keeps them (`newline=""`).
  - **Finding 10:** I deleted the unused `words` rule field and the unused `data` argument of `blocked_this_turn`. I skipped the double `not_lifted` call: changing it would not make the code shorter or faster in any way that matters.
- I left plain `.env` words like "development" redacted, as I recommended last time. The decision log says why.
- Docs: README test count is now 359, plus one dated entry in the decisions of `plan.md` (the section is 70 lines).
- I made four commits: one per fix, one cleanup, one for the docs. I staged the hunks of each fix on their own, then ran the CLI and redact tests on each fix commit in a temporary worktree (163 and 164 passed). The full suite passes at the end (359).
- `claude plugin validate solution` passes and `./check` says "All good". No live `claude -p` scenarios were run.
- I commit this entry and push main to origin.

**Files changed:**
- solution/nsit/cli.py, solution/nsit/redact.py, solution/nsit/ledger.py
- tests/unit/test_cli.py
- README.md, docs/planning/plan.md

**Where it stands:** Done, once the push below succeeds. The open review findings are all fixed or decided. Still theirs: submit before Wed 9 Dec 09:00 CET.
