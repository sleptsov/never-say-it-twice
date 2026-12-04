# Draft v2: design aligned with the starter kit (2026-12-04)

Revised 2026-12-04 after the plan review (`plan-review.md`, edits D1 to D13). Platform facts behind it: `spike-findings.md`.

## One-liner
Claude decides what's worth keeping; plain code decides where it goes, keeps it clean, expires it and enforces it.
("hookify blocks forever; we know who asked, why, where it applies, and when to stop.")

## Architecture
Python 3.9+, stdlib only at runtime. Full layout and steps: `docs/planning/plan.md`.
```
solution/
  .claude-plugin/plugin.json
  hooks/hooks.json        SessionStart, UserPromptSubmit, PreToolUse (Bash, Edit, Write), PostToolUseFailure (Bash), Stop
  bin/nsit                CLI on Claude's PATH: add | enforce | expire | list | check | help
  nsit/                   redact, ledger (with render), checks (conditions, anchors, matching), hook, cli
```
- **Ledger (source of truth):** `.claude/nsit/ledger.json` in the project, meant to be committed. Per rule: id, text, who, when, why, paths[], commands[], words[], until (a check and its text), enforce (off | remind | block), status (active | expired | replaced), replaces. A rule whose line already exists in the project's `CLAUDE.md` also names that file, and is not rendered a second time.
- **State (local):** `.claude/nsit/state.json`, git-ignored. Which rules have used their one reminder, and per-session flags (rules already injected, a cue with no record, a command that could not run, a rule that blocked in this turn). Old sessions are pruned at SessionStart. The committed ledger never changes because a rule fired.
- **Rendered files (what Claude reads):** global rules in `.claude/rules/nsit.md` (no frontmatter, loads at session start). Scoped rules in `.claude/rules/nsit-<slug>.md` with `paths:` frontmatter, one file per set of globs. Both are owned whole and regenerated from the ledger on every change. `CLAUDE.md` is changed only to replace or remove an outdated line.
- **Write path:** Claude runs the CLI with a quoted heredoc of `key: value` lines, so free text needs no shell quoting. The PreToolUse hook approves a command made only of plain `nsit` calls (joined by newlines, `&&` or `;`; the last call on a line may read a quoted heredoc, which ends at the first line equal to its delimiter). Any other program, expansion or redirection in the same call sends the whole command to the normal permission prompt. Every call prints what it changed and where.
  ```
  nsit add <<'EOF'
  text: Leave src/checkout alone until the redesign is merged
  who: Anna
  why: it conflicts with the redesign
  paths: src/checkout/**
  until: merged:redesign
  EOF
  ```
- **LLM decides, code writes:** judgment happens in the live Claude session (no extra API calls); `nsit` enforces format, dedupe, replace-not-append, redaction and size limits.
- **Hooks write on their own only three times:** at session start they create `.claude/nsit/` with a `.gitignore` for the state file (in every project, so the CLI can find the project root); they expire a rule whose condition is met (and say what ended and why); and they update the local state file.
- **Injected text names its source:** the plugin, and the person behind the rule. In the spike Claude doubted hook text of unknown origin.
- Hooks fail open, write files atomically (they can run in parallel), and fail soft with no git, no `CLAUDE.md` and non-JavaScript projects.

## Six jobs → mechanism
1. **Remember what was agreed, and why.**
   - SessionStart adds a short text: what the plugin is, when to record, and the command format. Record a lasting decision, rule, preference or correction. Give it `until` if it has an end. Don't record an instruction that is only for the current task.
   - UserPromptSubmit: a narrow cue regex (from now on, we agreed, decided, always, never, until, again, I told you) adds a nudge. The session-start text is the main path; the regex is a booster.
   - Stop: if a strong cue fired (from now on, going forward, we agreed, I told you, did it again, remember that, no longer, switched to…) and no `nsit add` ran, block once per session and ask. Weak cues (decided, always, never, until) only get the nudge: a question like "who decided that?" must not cost a turn.
   - `who` is the person named, else git `user.name`. `when` is today's date. Both are printed in the rule line with the reason: `- Use date-fns, not moment (Anna, 2026-12-04: bundle size).`
   - No digest: global rules load natively. A prompt that names the folder of a scoped rule brings that rule in, so "what did we agree about checkout?" works without touching a file.
2. **Know when a rule stops applying.**
   - `until` checks: `date:`, `tag:`, `merged:<branch>`, `path-exists:`, `path-missing:`, or free text only ("the redesign is merged").
   - Checked at SessionStart and before any deny. Met: status expired, the line leaves the rule files, the ledger keeps it. When `merged:` can't tell (squash merge, deleted branch), Claude is told the condition may be met.
   - When a prompt mentions a rule's condition, Claude is told how to end it: `nsit expire <id>` with `because:`.
   - **Code moved:** anchors are backticked paths, `npm run x` against `package.json` scripts, make targets, and scope globs that match no file. They are read from every instruction file (`CLAUDE.md`, `.claude/rules/*`, ours included), at SessionStart and at Stop. Stop reports only what broke since session start. Each is reported as `file:line`, and Claude proposes the fix.
3. **Apply only where it belongs.**
   - Scoped rules never appear in always-loaded text. The session-start text lists which scopes have rules, not the rules.
   - Context added by a PreToolUse hook reaches Claude only after the tool has run (checked in a transcript). So a rule that must be seen *before* a call arrives as a **soft deny**: a deny whose reason is the rule and says "this is not a block; if the call still fits, make the same call again". Verified live: Claude retries, or changes the call to fit the rule.
   - Folder: the rules file with `paths:` loads natively after a Read there; a Read marks its rules as shown. Edit needs a prior Read, so it needs nothing more. Creating a new file in a scoped folder with no rule shown yet gets the soft deny, once per session.
   - Task: file globs (tests are `**/*.spec.js`), handled the same way.
   - Moment: `commands:` patterns. A command rule is kept in the ledger only, never in an always-loaded file, and arrives as a soft deny before the first matching command in a session.
   - A prompt that names a scoped folder ("checkout") brings that folder's rules in with the prompt. Prompt words beyond folder names: not done.
4. **Learn from what went wrong.**
   - PostToolUseFailure on Bash. When a command could not run at all (exit 126 or 127, a missing script, module or file), the hook adds a nudge: when you find what works, record it. A failing test is not a lesson.
   - Claude pairs the failure with the fix. No matching in code.
   - Stop: if such a failure happened and nothing was recorded, ask once.
   - The lesson is a global rule ("Run tests with `npm run test:unit`; `npm test` fails: jest is not installed"). The failing command gets an enforce pattern, so the next attempt is reminded, then blocked, with the working command.
5. **Keep the instructions clean.**
   - `nsit add` searches every instruction file for overlapping lines (same scope and shared words), not only the ledger, and prints them.
   - It refuses until Claude chooses `replaces:` (a rule id, or `file:line` of an instruction line) or `new: yes` (offered only in the refusal text). The CLI removes the replaced line, also from the project's `CLAUDE.md`, and changes nothing else in that file.
   - A rule that replaces something loaded in every session stays loaded in every session: a `commands:` scope is dropped, with a note. (Live run: the pnpm rule came with `commands: npm install` and would only have shown before that command.)
   - A line already in an instruction file is not added again.
   - An exact duplicate adds nothing. The global file is capped at 25 lines.
   - `nsit check` prints stale lines, duplicates and met conditions.
6. **Stop a rule being broken again.**
   - A rule with `enforce` is matched on PreToolUse: paths for Edit and Write, command patterns for Bash. A command pattern that matches `ls` or `git status` is refused.
   - First hit: allowed, with a reminder (the rule, who, why). That is the rule's one reminder, in any session. Every later hit is denied with the same text.
   - A rule created from a correction ("I told you…") counts as already reminded.
   - `nsit enforce` attaches a pattern to a rule, or to a line that already exists in `CLAUDE.md`, without copying the line.
   - The deny text tells Claude to report the block and not to offer to lift it. The hook refuses `nsit expire`, or a weaker `enforce`, for a rule in the turn that rule blocked something. The person lifts a block by telling Claude to end or relax the rule.

## Secrets (any = score 0)
- **One write function.** Every file the plugin writes goes through it, and it redacts the final text. A unit test fails if any other code opens a file for writing. One exception lives next to it: removing a replaced line from the person's own instruction file writes the old text minus that line, unredacted, because the result can't gain a secret and rewriting their other lines would be a change nobody proposed.
- **Detectors:** the kit's own `check` patterns as the floor, `NAME=value` where the name looks secret, phrases like "password is …", long random strings, and the exact values found in `.env*`.
- **`.env*` is read in memory only**, to refuse to write any value from it. Nothing from it is stored or shown to Claude.
- **Never stored:** command output, the person's raw words (`quote` is gone), anything from a payload path (the username hides in `transcript_path`). Paths are kept relative to the project.
- **Not used:** `CLAUDE_PLUGIN_DATA`, logs, network.
- **Claude writing a secret itself:** PreToolUse denies an Edit or Write to an instruction file when the new text holds a secret.
- Over-redacting costs a word in a rule. A leak costs the try.

| Where the plugin writes | What it holds |
|---|---|
| `.claude/nsit/ledger.json` | rules and metadata |
| `.claude/nsit/.gitignore` | `state.json`, written at session start |
| `.claude/nsit/state.json` | reminder flags, session flags keyed by a hash of the session id, the redacted command that could not run |
| `.claude/rules/nsit.md`, `.claude/rules/nsit-<slug>.md` | rendered rules |
| a line in `CLAUDE.md` or another instruction file | only removed, when a rule replaces it |

## If time
- Patterns on the content of an edit ("no `moment` imports").
- Deny Bash commands that write into a blocked path (`sed -i`, `>`).

## Demo storyline (≤3 min, own project)
S1: "Leave checkout alone until the redesign branch merges, Anna's call, it conflicts" → kept with who/why/until. `npm test` fails, `pnpm test:unit` works → learned.
S2 (fresh): edit checkout → reminder; tries again → blocked with reason. Runs tests → right command first time. Merge branch → rule expires and vanishes from rules file. Show ledger + rendered files.
