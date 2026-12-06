# Commit and push the demo recording work

**Their words:**
commit and push

**What I did:**
- Before committing, I read every change waiting in the folder. All of it was theirs, not mine:
  - the commit rules in CLAUDE.md;
  - the video link in the README;
  - the VHS tape and the tmux scripts in `tests/demo/`;
  - the recording plan, `docs/planning/demo.md`.
- I checked that none of it holds a private path or email. `./check` said "All good", and all 339 unit tests passed.
- I added `tests/demo/out/` to `.gitignore`, so the rendered `demo.mp4` (6 MB) and the test renders stay out of git, as their plan says ("not the mp4").
- I committed in four small Conventional Commits, as CLAUDE.md now asks, then wrote this entry and pushed it all to main.

**Files changed:**
- .gitignore
- CLAUDE.md, README.md, docs/planning/demo.md (their edits, committed as they were)
- tests/demo/claude-state.sh, demo.tape, record-prep.sh, tmux-start.sh, tmux.conf (theirs, committed as they were)

**Where it stands:** Done and pushed. The README still says "338 unit tests"; the real count is 339. Still theirs: submit before Wed 9 Dec 09:00 CET.
