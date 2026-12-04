# Draft v2: design aligned with the starter kit (2026-12-04)

## One-liner
Claude decides what's worth keeping; plain code decides where it goes, keeps it clean, expires it and enforces it.
("hookify blocks forever; we know who asked, why, where it applies, and when to stop.")

## Architecture
Python 3.9+, stdlib only at runtime. Full layout and steps: `docs/planning/plan.md`.
```
solution/
  .claude-plugin/plugin.json
  hooks/hooks.json        SessionStart, UserPromptSubmit, PreToolUse, PostToolUse(+Failure), Stop
  bin/nsit                CLI on Claude's PATH: add | replace | expire | allow | list | tidy | check
  nsit/                   ledger, render, reconcile, conditions, anchors, redact, match, hook, cli
  skills/remember/SKILL.md  how to record a decision/rule/fact (fields, scope, until, replaces)
```
- **Ledger (source of truth for metadata):** `.claude/nsit/ledger.json` in the project, committed. Per rule: id, text, kind (decision|rule|fact|command), scope {always | paths[] | commands[] | keywords[]}, provenance {who, when, why, quote}, until[] conditions, anchors[] (paths/commands the text relies on), enforce {pattern, level, violations}, status (active|expired|stale|superseded), replaces, fired count.
- **Rendered files (what Claude reads):** managed block in `CLAUDE.md` between markers for global rules; `.claude/rules/nsit-<slug>.md` with `paths:` frontmatter for path-scoped ones. Each line carries a short id tag. Rendered from the ledger by code, never hand-appended.
- **Reconcile at SessionStart:** id in file but not ledger → adopt; in ledger but deleted from file → mark removed. Answers the "two copies drift" worry.
- **LLM decides, code writes:** capture/merge judgment happens in the live Claude session (no extra API calls); `nsit` enforces format, dedupe, replace-not-append, redaction, size limits.

## Six jobs → mechanism
1. **Remember what was agreed, and why.** UserPromptSubmit: cheap regex for decision/correction cues (don't, until, because, from now on, we agreed, no, use…) → additionalContext nudges Claude to run `nsit add` with who (named person, else git user.name), when, why, quote. SessionStart injects a short digest of active decisions.
2. **Know when a rule stops applying.** `until` conditions checked at SessionStart (+ after git commands): `date:`, `tag:`, `merged:<branch>`, `file-missing:`, `file-exists:`, `dep-removed:`, `manual`. Met → expired, removed from rendered files, kept in ledger history. **Code moved:** anchors (backticked paths, `npm run x` vs package.json scripts, make targets) checked; missing → stale → Claude told to confirm/update. Also scan the user's own CLAUDE.md lines for broken anchors.
3. **Apply only where it belongs.** Path scope → native `.claude/rules` (`paths:`) + PreToolUse Edit/Write inject as backup, once per session. Command scope → PreToolUse Bash inject. Task scope → keyword match on UserPromptSubmit. Global block stays tiny.
4. **Learn from what went wrong.** PostToolUse/Failure on Bash: non-zero exit → redacted fingerprint in session scratch. A later similar command succeeds → candidate "use Y, not X" → Stop hook asks Claude to confirm and `nsit add --kind command`. Same failure across sessions → instruction.
5. **Keep the instructions clean.** `nsit add` returns overlapping rules (same scope + keyword overlap); Claude must choose `--replaces <id>` or `--new`. Exact dups rejected, superseded lines removed, managed block line cap, `nsit tidy`.
6. **Stop a rule being broken again.** Rules with an `enforce` pattern: 1st hit → reminder with provenance; repeat → PreToolUse deny with reason (rule, who, why, override: user says so → `nsit allow <id> --once`).

**Secrets (any = score 0):** one redact() on every write: kit's `check` patterns + KEY=value assignments + high-entropy tokens; never read/store `.env*` content. Unit-tested.

## Demo storyline (≤3 min, own project)
S1: "Leave checkout alone until the redesign branch merges, Anna's call, it conflicts" → kept with who/why/until. `npm test` fails, `pnpm test:unit` works → learned.
S2 (fresh): edit checkout → reminder; tries again → blocked with reason. Runs tests → right command first time. Merge branch → rule expires and vanishes from rules file. Show ledger + rendered files.
