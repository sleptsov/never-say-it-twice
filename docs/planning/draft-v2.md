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
  hooks/hooks.json        SessionStart, UserPromptSubmit, PreToolUse (Bash, Read, Write, Edit, MultiEdit, NotebookEdit), PostToolUse and PostToolUseFailure (Bash), Stop
  bin/nsit                CLI on Claude's PATH: add | enforce | expire | list | help
  nsit/                   redact, ledger (with render), checks (conditions, anchors, matching), hook, cli
```
- **Ledger (source of truth):** `.claude/nsit/ledger.json` in the project, meant to be committed. Per rule: id, text, who, when, why, paths[], commands[], words[], until (the person's words), check (the same as something the plugin can test, or empty), fails[] (commands that could not run: the rule is shown before them), block_commands[] and block_paths[] (what breaks it: denied), status (active | expired | replaced), replaces, ended (when, who and why it ended). A rule whose line already exists in the project's `CLAUDE.md` also names that file, and is not rendered a second time.
- **State (local):** `.claude/nsit/state.json`, git-ignored. Per-session flags (rules already shown, a cue with no record, a command that could not run), when the person last wrote, when each rule last denied a call, and hashes of the stale lines seen at session start. Old sessions are pruned at SessionStart. The committed ledger never changes because a rule fired.
- **Rendered files (what Claude reads):** global rules in `.claude/rules/nsit.md` (no frontmatter, loads at session start). Scoped rules in `.claude/rules/nsit-<slug>.md` with `paths:` frontmatter, one file per set of globs. Both are owned whole and regenerated from the ledger on every change. `CLAUDE.md` is changed only to replace or remove an outdated line.
- **Write path:** Claude runs the CLI with a quoted heredoc of `key: value` lines, so free text needs no shell quoting. The PreToolUse hook approves a command made only of plain `nsit` calls (joined by newlines, `&&` or `;`; the last call on a line may read a quoted heredoc, which ends at the first line equal to its delimiter). Any other program, expansion or redirection in the same call sends the whole command to the normal permission prompt. Every call prints what it changed and where.
  ```
  nsit add <<'EOF'
  text: Leave src/checkout alone until the redesign is merged
  who: Anna
  why: it conflicts with the redesign
  paths: src/checkout/**
  until: the redesign branch is merged
  EOF
  ```
- **LLM decides, code writes:** judgment happens in the live Claude session (no extra API calls); `nsit` enforces format, dedupe, replace-not-append, redaction and size limits.
- **Hooks write on their own only four times:** at session start they create `.claude/nsit/` with a `.gitignore` for the state file (in every project, so the CLI can find the project root); they expire a rule whose condition is met (and say what ended and why); they block a lesson's command that still can't start (step 7); and they update the local state file.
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
   - `until` is kept in the person's words. The check is inferred when the words name a merge of a branch that exists or a `YYYY-MM-DD` date, or it is written out: `merged:`, `date:`, `tag:`, `path-exists:`, `path-missing:`. A check that can't run here, or is already true, is dropped with a note; the rule is never refused for it (a refused call was not retried in step 1, and the rule was lost).
   - Checked at SessionStart and when the person writes (UserPromptSubmit), never in the middle of a turn, so a block can't lift because Claude itself met the condition (owner's decision, step 4). Met: status expired, `ended` says when and why, the line leaves the rule files, the ledger keeps it, and Claude is told what ended and that the plugin made those file changes.
   - `merged:<branch>` compares with main or master (local or on origin), never HEAD. A squash merge, or a deleted branch with no merge commit naming it, is only "may have ended": Claude is told, and the rule stays.
   - When a prompt says something ended (merged, done, shipped…) and shares words with a rule's `until`, or with an instruction line's "until …", Claude gets the `nsit expire` format and the rule.
   - `nsit expire` (`rule:` an id or a ref, `because:`) ends a rule, behind the same turn guard as a replace. On the copy of a `CLAUDE.md` line it ends only the block and the line stays; a line's ref removes the line, and the ledger keeps a record.
   - **Code moved:** anchors are backticked paths (missing now, and known to git history, so never-built folders and package subpaths don't count), `npm run x` or `pnpm x` against `package.json` scripts, make targets, and kept rules' scopes. Read from every instruction file and the ledger. At SessionStart all of them are listed with refs, and Claude tells the person and proposes the fix. At Stop, only lines that went stale during the session are listed, and Claude updates them; this shares the one Stop block per session with the cue check.
3. **Apply only where it belongs.**
   - Scoped rules never appear in always-loaded text. The session-start text lists which scopes have rules, not the rules.
   - Context added by a PreToolUse hook reaches Claude only after the tool has run (checked in a transcript). So a rule that must be seen *before* a call arrives as a **soft deny**: a deny whose reason is the rule and says "this is not a block; if the call still fits, make the same call again". Verified live: Claude retries, or changes the call to fit the rule.
   - Folder: the rules file with `paths:` loads natively after a Read there; a Read marks its rules as shown. Edit needs a prior Read, so it needs nothing more. Creating a new file in a scoped folder with no rule shown yet gets the soft deny, once per session.
   - Task: file globs (tests are `**/*.spec.js`), handled the same way.
   - Moment: `commands:` patterns. A command rule is kept in the ledger only, never in an always-loaded file, and arrives as a soft deny before the first matching command in a session.
   - A prompt that names a scoped folder ("checkout") brings that folder's rules in with the prompt. Prompt words beyond folder names: not done.
4. **Learn from what went wrong.**
   - PostToolUseFailure on Bash, and PostToolUse on Bash too: `npm test 2>&1 | tail` exits 0 with tail's code, so a piped failure never reaches PostToolUseFailure (seen live; owner's decision, step 5). A command that could not run at all (exit 126 or 127; "command not found", "Missing script", "Cannot find module", "No module named" in the output) gets a nudge with the `nsit add` format and arms the Stop check. "No such file or directory" gets only the nudge, and exploring commands (`cat`, `ls`, `grep`, `echo`, `git`…) and `nsit` itself never count. A failing test is not a lesson.
   - Claude pairs the failure with the fix. No matching in code. The nudge says to record nothing for a typo, an install or setup step, or something fixed in the task.
   - Stop: if such a failure happened and nothing was recorded, ask once (the one Stop block per session).
   - The lesson is a global rule ("Run tests with `npm run test:unit`; `npm test` fails: jest is not installed") with `fails: npm test`. It loads in every session, and before a command matching `fails` runs, it is shown once per session as a soft deny. No hard block (owner's decision, step 5): on a fresh clone the likeliest failure is a missing `npm install`, and a hard block would deny the right command in every later session. Extension (step 7, owner's decision): if a lesson's command still can't start after that reminder (exit 126 or 127, "command not found", "Missing script"; never "Cannot find module", which a broken require in the code under test prints too), the hook adds it to the rule's `block_commands` and says so. The deny then says the command could not run twice and gives the rule's way. A command that matches a kept lesson never asks for the lesson again.
   - `state.json` keeps only the time of the failure, never the command or its output.
5. **Keep the instructions clean.**
   - `nsit add` searches every instruction file for overlapping lines (same scope and shared words), not only the ledger, and prints them.
   - It refuses until Claude chooses `replaces:` (a rule id, or `file:line` of an instruction line) or `new: yes` (offered only in the refusal text). The CLI removes the replaced line, also from the project's `CLAUDE.md`, and changes nothing else in that file.
   - A rule that replaces something loaded in every session stays loaded in every session: a `commands:` scope is dropped, with a note. (Live run: the pnpm rule came with `commands: npm install` and would only have shown before that command.)
   - A line already in an instruction file is not added again.
   - An exact duplicate adds nothing. The global file is capped at 25 lines.
6. **Stop a rule being broken again.**
   - A rule gets block patterns only through `nsit enforce`, which Claude runs when the person objects that a rule was broken again: commands for Bash, paths for Write, Edit, MultiEdit and NotebookEdit. Reading is never blocked. A pattern that would match `ls`, `git status` or `cat`, or a glob that matches about every file, is refused.
   - The person's objection is the rule's one reminder. From then on every matching call is denied, in every session, with the rule, who and why. (Owner's decision, step 3: a first hit "allowed with a reminder" can't work, because PreToolUse context arrives after the tool ran, so the reminder would come after a second break.)
   - `nsit enforce` takes the rule's id, the hashed ref of a line already in an instruction file, or the rule's text: an exact match is used, loose matches are listed with their refs, and no match records a new rule. A line in `CLAUDE.md` stays there; the ledger keeps a copy only to know what it blocks, and never renders it. Patterns are only ever added.
   - A correction cue ("I told you", "you edited X again", "how many times") gets its own nudge: the `nsit enforce` format and up to three written lines it may be about, with their refs. It also arms the Stop check. `nsit add` points to `nsit enforce` when the rule already exists.
   - The deny text tells Claude to do it the rule's way, not to try the same thing another way, and not to offer to lift the block. A rule that denied a call since the person last wrote can't be replaced (`nsit add replaces:`) or ended (`nsit expire`). The person lifts a block by asking to change or end the rule: `nsit expire` and `nsit add replaces:` refuse a blocked rule unless the person's latest message says that rule ended or changed, and an exception ("this once") never counts. Neither does the person repeating the rule ("I told you", "never again") or objecting that it was broken: only a change ("from now on", "we moved to"), an end or "it works now" lifts. Replacing a rule, or its `CLAUDE.md` line, ends its block, and the output says so.
   - The session-start text lists what is denied (patterns only, not the rules), so Claude can avoid it.

## Secrets (any = score 0)
- **One write function.** Every file the plugin writes goes through it, and it redacts the final text. A unit test fails if any other code opens a file for writing. One exception lives next to it: removing a replaced line from the person's own instruction file writes the old text minus that line, unredacted, because the result can't gain a secret and rewriting their other lines would be a change nobody proposed.
- **Detectors:** the kit's own `check` patterns as the floor, `NAME=value` where the name looks secret, phrases like "password is …", long random strings, and the exact values found in `.env*`.
- **`.env*` is read in memory only**, to refuse to write any value from it. Nothing from it is stored or shown to Claude. One exception: a value that only names a file or folder of the project (`DB_NAME=checkout` next to `src/checkout/`) is not treated as a secret, unless its key names one (TOKEN, PASSWORD, API_KEY…). The project shows that name already, and redacting it would break a rule's scope.
- **Never stored:** command output, the person's raw words (`quote` is gone), anything from a payload path (the username hides in `transcript_path`). Paths are kept relative to the project.
- **Not used:** `CLAUDE_PLUGIN_DATA`, logs, network.
- **Claude writing a secret itself:** PreToolUse denies a Write, Edit or MultiEdit to an instruction file (`CLAUDE.md`, `CLAUDE.local.md`, nested `CLAUDE.md`, `.claude/rules/*.md`) when the file would hold more secrets after the call than before, so a UUID already there is not new. The reason never repeats the value.
- **What the plugin prints is redacted too:** every `nsit` output and every hook answer, since both land in the session transcript. (Found by the adversarial tests: `nsit add` echoed `paths:` and `commands:` unredacted.)
- Over-redacting costs a word in a rule. A leak costs the try.

| Where the plugin writes | What it holds |
|---|---|
| `.claude/nsit/ledger.json` | rules and metadata |
| `.claude/nsit/.gitignore` | `state.json`, written at session start |
| `.claude/nsit/state.json` | when the person last wrote, when each rule last denied a call, session flags keyed by a hash of the session id, the time a command could not run (never the command) |
| `.claude/rules/nsit.md`, `.claude/rules/nsit-<slug>.md` | rendered rules |
| a line in `CLAUDE.md` or another instruction file | only removed, when a rule replaces it |

## If time
- Patterns on the content of an edit ("no `moment` imports").
- Deny Bash commands that write into a blocked path (`sed -i`, `>`): once `nsit expire` is gated, the remaining way around a block.

## Demo storyline (≤3 min, own project)
S1: "Leave checkout alone until the redesign branch merges, Anna's call, it conflicts" → kept with who/why/until. `npm test` fails, `pnpm test:unit` works → learned.
Claude edits checkout anyway, the person objects ("I told you…") → `nsit enforce`. S2 (fresh): edit checkout → denied with who and why. Runs tests → right command first time. Merge branch → rule expires and vanishes from rules file. Show ledger + rendered files.
