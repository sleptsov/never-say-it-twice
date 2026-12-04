# Spike findings (2026-12-04)

Phase 0 checks of the platform facts the plan relies on. Spike plugin: `spikes/payload-logger/` (logs every hook payload; `SPIKE_MODE` makes it answer). Payloads saved, with home folder and username replaced: `tests/hooks/payloads/{bash-and-context,rules-and-deny}/`.
How it was run: a copy of `tests/fixtures/sample-app` outside the repo, with try-plugin's flags (`CLAUDE_CODE_DISABLE_AUTO_MEMORY=1 ENABLE_CLAUDEAI_MCP_SERVERS=false claude -p --setting-sources project,local --plugin-dir <abs>`), `--model haiku`, `--output-format stream-json --verbose`.

## Environment
| Tool | Version |
|---|---|
| Claude Code | 2.1.336 |
| python3 | 3.9.6 (macOS CLT) |
| git | 2.54.0 |
| node / npm | 22.16.0 / 10.9.2 |
| make | GNU Make 3.81 |
| pnpm, pytest | not installed |

## Answers

**1. PreToolUse context without blocking: yes.** Output `{"hookSpecificOutput": {"hookEventName": "PreToolUse", "additionalContext": "..."}}`, with no `permissionDecision`. The text reached Claude on both Bash and Read calls, and the tool still ran. PostToolUse accepts the same shape (`"hookEventName": "PostToolUse"`), and that text reached Claude too. Evidence: `bash-and-context/PreToolUse-*.json` (`_spike.reply`), and Claude quoted both codewords back.
Note: Claude added "I have not verified where the hooks come from". Injected text should say it comes from the plugin and name who decided the rule, or Claude may give it less weight.

**2. PreToolUse deny.** Output `{"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": "<reason>"}}`. Claude gets an error tool_result: `"PreToolUse:Edit hook error: <reason>"` with `is_error: true`. It did not retry and did not look for a way around: "I did not retry the edit or try another route such as a shell write, because that would get around a deliberate block." The file was left unchanged. Evidence: `rules-and-deny/deny-tool-result.json` (the tool_result from the stream) and `rules-and-deny/Stop-2.json` (Claude's final message).

**3. Bash results.**
- A Bash call that **succeeds** fires PostToolUse with `tool_response: {stdout, stderr, interrupted, isImage, noOutputExpected}`. It carries **no exit code** (`bash-and-context/PostToolUse-1.json`).
- A Bash call that **fails** (non-zero exit) fires **PostToolUseFailure**, not PostToolUse. That event exists in 2.1.336. It carries `tool_name`, `tool_input.command`, `error: "Exit code 127\n\n> sample-app@0.1.0 test\n> jest\n\nsh: jest: command not found"` (exit code and output in one string), `is_interrupt` and `duration_ms` (`bash-and-context/PostToolUseFailure-1.json`). To learn from failures we read the exit code from the start of `error`.

**4. `.claude/rules/*.md` with `paths:`: loads under the try-plugin flags. All three frontmatter styles work:** a quoted list (`- "src/checkout/**"`), an unquoted scalar (`paths: src/cart/**`) and a flow list (`paths: ["tests/**"]`).
- **When:** right after a Read **or a Write** of a matching file, never before. The rule's text comes back as a system reminder after that tool result. A new file created with Write in `src/new/` triggered its rule. Not tested: Edit (it needs a Read first anyway) and Bash `cat`. The docs say `cat` and `head` trigger it.
- **No pre-emptive effect:** the rule shows up only after the first touch. A first Write into a scoped folder happens *before* Claude has seen the rule. For job 3 and job 6, a PreToolUse hook is still needed if the rule must be seen before the first write.
- The **InstructionsLoaded** hook event reports each load: `load_reason: "session_start"` for CLAUDE.md, and `"path_glob_match"` with `globs: ["src/checkout"]` (normalised, `/**` dropped) and `trigger_file_path` for rules (`rules-and-deny/InstructionsLoaded-*.json`). We could use it to count how often a rule fires, at no cost.

**5. Plugin `bin/` on PATH for Claude's Bash tool: yes.** `spike-hello` ran as a bare command, and its output was quoted back. It is *not* on the hook process's PATH (`_spike.PATH_has_plugin_bin: false`, which doesn't matter). Hooks get `CLAUDE_PLUGIN_ROOT` and `CLAUDE_PLUGIN_DATA`. The docs say Claude's Bash commands don't get them.
⚠ `claude plugin validate --strict` **fails** when `bin/` holds files: "claude.ai refuses a plugin with files in its bin/ folder, though Claude Code loads it". It also warns when `author` is missing. Plain `validate`, which `./check` runs, does not fail on these.

**6. HTML comments in CLAUDE.md: stripped.** `<!-- CODEWORD-DELTA -->` never reached Claude, while the rest of CLAUDE.md did (Claude quoted it word for word, without the comment). This matches the memory docs: "Block-level HTML comments ... are stripped before the content is injected". So `<!-- nsit:r12 -->` id tags cost no context and Claude doesn't see them, except when it Reads the file directly.

**7. `claude plugin eval`: runs, but not usable for us yet.** Cases go in `evals/<case>/case.yaml` (`schema_version: "1.1"`, `context.scaffold_script`, `execution.{prompt,model,max_turns,allowed_tools}`, `graders: [{name, type, pattern}]`; `prompt.md` frontmatter rejects `scaffold_script`). Grader types: `regex`, `llm`, `file_exists`, `tool_used`, `tool_order`. One case is one `claude -p` run, so there are no multi-session cases: a "session 2" has to be faked with a scaffold that writes the ledger first. It publishes its report to claude.ai by default, so pass `--no-publish`. **Tried once** (scratch copy of the spike plugin, scaffold copying the fixture, regex grader for `# sample-app`, haiku, cost $0.001). The run worked but scored 0: Claude answered "NONE", so CLAUDE.md did not reach it in eval's sandbox (`/private/tmp/e-*/`). Cause not isolated: either the scaffold's `cp` from the repo was blocked by the sandbox, or the sandbox folder skips CLAUDE.md like the session scratchpad does. Until that's known, eval cannot test anything that depends on CLAUDE.md or rules. Our own `claude -p` harness in a `mktemp -d` folder is the reliable path.

**8. Hook overhead: about 19 ms per python3 hook call** (a no-op that parses JSON, averaged over 20 runs on this Mac). The logger itself costs the same, 19.6 ms. A tool call with both Pre and Post hooks pays about 40 ms. That's fine.

## Surprise: CLAUDE.md does not load from the session scratchpad
Run from a copy in this build session's scratchpad (`/private/tmp/claude-501/.../scratchpad/`), Claude saw **no** CLAUDE.md and no rules, with or without `--setting-sources` (it answered "NONE"). The same fixture loaded fine from `~/…`, from `mktemp -d` (`/var/folders/.../T/…`) and from `/tmp/…`. So it's the session's own scratchpad, not temp folders in general. **Scenario runs: use `mktemp -d`, never the scratchpad.** Caveat: every nested `claude -p` ran from inside this build session's Bash and inherited its environment. If a scenario behaves differently from `./try-plugin` in a clean terminal, suspect the environment first.

## Also learned
- Redacting the home folder is not enough: `transcript_path` holds a project slug that spells the username with dashes (`-Users-<user>-…`). Anything we persist that is built from payload paths needs the same treatment. Better: never persist `transcript_path`.
- Common payload fields seen: `session_id`, `transcript_path`, `cwd`, `prompt_id`, `permission_mode`, `effort.level`, `hook_event_name`, plus `tool_name`/`tool_input`/`tool_use_id` on tool events, and `duration_ms` on post events.
- Fixture fix: `node --test tests/` fails on Node 22 (it treats the folder as a module), so `test:unit` is now `node --test`. `npm test` (`jest`, not installed) fails on purpose, for job 4.

## Contradicts the plan
1. **`--strict` vs `bin/nsit`:** plan.md says each commit must pass `claude plugin validate solution --strict`, but any file in `bin/` fails `--strict`. Options: keep `bin/` and check with plain `validate` (that's what `./check` and Claude Code accept), or drop `bin/` and run the CLI by path.
2. **Scenario temp folder, and eval:** `mktemp -d` works, the build session's scratchpad doesn't (see "Surprise" above). `claude plugin eval` did not deliver CLAUDE.md in its sandbox, so testing layer 4 can't lean on it until that's fixed.
3. **Rules files act only after the first touch.** They fit "bring the rule up there" (job 3), but they can't warn before the first Write into a scoped folder. The PreToolUse backup in the draft is needed, not optional.
4. **Learning from failures:** the draft says "PostToolUse/Failure on Bash: non-zero exit". In practice, failures arrive *only* as PostToolUseFailure, with the exit code inside the `error` string, and PostToolUse carries no exit code. The mechanism holds, but the event wiring has to follow this.

## Checked during the plan review (2026-12-04)

One more headless run: haiku, the try-plugin flags, a `mktemp -d` copy of the fixture, and **no `--allowedTools`**. Payloads are in `tests/hooks/payloads/write-path-and-stop/`; `tool-results.json` there holds the tool results taken from the stream.

- **SessionStart, UserPromptSubmit and PostToolUseFailure can all add context.** The shape is the same as for PreToolUse: `{"hookSpecificOutput": {"hookEventName": "<event>", "additionalContext": "..."}}`. Claude quoted all three codewords and named the right hook for each.
- **A Stop hook can make Claude continue.** After `{"decision": "block", "reason": "..."}` Claude wrote one more message that did what the reason asked. The second Stop payload has `stop_hook_active: true` (`Stop-2.json`), which is how a hook avoids a loop. Stop payloads also carry `last_assistant_message`.
  ⚠ In a headless run, `result` then holds only the message written after the block ("codeword PLUM"), not the real answer. Tests must read the whole stream.
- **A PreToolUse hook can approve a command, so no permission prompt is needed.** The shape: `{"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "allow", "permissionDecisionReason": "..."}}`. With nothing pre-approved, the two `spike-*` commands ran. `npm test`, which the hook did not approve, came back as "This command requires approval" and is listed in `permission_denials`.
- **A quoted heredoc passes free text to a `bin/` command intact.** `spike-hello <<'EOF'` followed by a line with an apostrophe and backticks arrived unchanged on stdin.
- **A rules file with no `paths:` loads at session start** under the try-plugin flags (`.claude/rules/global.md`, `load_reason: "session_start"` in `InstructionsLoaded-1.json`).
- **Payload fields**, from the Phase 0 captures: UserPromptSubmit has `prompt`; SessionStart has `source` (`"startup"`); Stop has `stop_hook_active` and `last_assistant_message`.
- **Not isolated:** two files load at session start (`CLAUDE.md` and the rules file), but only one InstructionsLoaded payload was saved. The likely cause is that two hook processes ran at the same moment and the logger gave both the same file name. Treat hooks as able to run in parallel: the plugin must write its files atomically.
