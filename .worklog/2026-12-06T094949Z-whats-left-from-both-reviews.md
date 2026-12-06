# What's left worth fixing from both reviews

**Their words:**
Did anything left worth fixing from this core-review sesion or 1fef9dde-2680-45cc-afbf-0ecf02b5616d session?

we were interapted, can you procced

**What I did:**
- I read the other session's last two work-log entries, its decision entry and its diff since my last push. By its account it fixed:
  - the session text now says to block a rule broken again with `nsit enforce`;
  - the README has the one-command install, a link to the decision log, and the branch-merge limit;
  - "after 17:00" is no longer read as a line ref;
  - removing a line keeps Windows line endings;
  - the unused `words` field is gone.

  It chose to leave plain `.env` words redacted.
- I checked that its edits to `hook.py` and `redact.py` left my four fixes in place. All 359 tests pass, and `./check` says "All good".
- I went through every finding from both reviews and sorted out what is still open. I changed nothing.

**Files changed:**
- none (only this entry)

**Where it stands:** Answered; I'm waiting for them. Nothing left is a clear bug. I recommended two checks, each needing their OK: a haiku regression pass of all scenarios (about $0.10), and a real install from GitHub in a throwaway config folder. This entry is not committed.
