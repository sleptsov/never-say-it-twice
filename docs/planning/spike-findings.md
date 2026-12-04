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

**7. `claude plugin eval`: available** (`claude plugin eval --help`). Cases live under `evals/` (`case.yaml`, or `prompt.md` + `graders/*.md`). Graders: `regex`, `llm`, `file_exists`, `tool_used`, `tool_order`. A `scaffold_script` can set up state. One case is one `claude -p` run (3 repetitions by default), so it can't run two sessions in one case. A "session 2" can be faked by having the scaffold write a ledger first. **Not run yet.** Risk: if it runs cases in a temp folder like the scratchpad (see "Surprise" below), CLAUDE.md and rules may not load there.

**8. Hook overhead: about 19 ms per python3 hook call** (a no-op that parses JSON, averaged over 20 runs on this Mac). The logger itself costs the same, 19.6 ms. A tool call with both Pre and Post hooks pays about 40 ms. That's fine.

## Surprise: CLAUDE.md does not load from the session scratchpad
Run from a copy in `/private/tmp/claude-501/.../scratchpad/`, Claude saw **no** CLAUDE.md and no rules, with or without `--setting-sources` (it answered "NONE"). The same copy under `~/` loaded fine. Plain `/tmp` and `mktemp -d` were not tested. **Scenario runs must use a temp folder under `$HOME`** (e.g. `~/.cache/nsit-e2e/<run>`), or our e2e suite will report false failures.

## Also learned
- Redacting the home folder is not enough: `transcript_path` holds a project slug that spells the username with dashes (`-Users-<user>-…`). Anything we persist that is built from payload paths needs the same treatment. Better: never persist `transcript_path`.
- Common payload fields seen: `session_id`, `transcript_path`, `cwd`, `prompt_id`, `permission_mode`, `effort.level`, `hook_event_name`, plus `tool_name`/`tool_input`/`tool_use_id` on tool events, and `duration_ms` on post events.
- Fixture fix: `node --test tests/` fails on Node 22 (it treats the folder as a module), so `test:unit` is now `node --test`. `npm test` (`jest`, not installed) fails on purpose, for job 4.

## Contradicts the plan
1. **`--strict` vs `bin/nsit`:** plan.md says each commit must pass `claude plugin validate solution --strict`, but any file in `bin/` fails `--strict`. Options: keep `bin/` and check with plain `validate` (that's what `./check` and Claude Code accept), or drop `bin/` and run the CLI by path.
2. **Scenario temp folder:** the plan says "copy to a temp dir". It must be under `$HOME`, not the scratchpad (see "Surprise" above). The same may apply to `plugin eval`'s sandbox.
3. **Rules files act only after the first touch.** They fit "bring the rule up there" (job 3), but they can't warn before the first Write into a scoped folder. The PreToolUse backup in the draft is needed, not optional.
4. **Learning from failures:** the draft says "PostToolUse/Failure on Bash: non-zero exit". In practice, failures arrive *only* as PostToolUseFailure, with the exit code inside the `error` string, and PostToolUse carries no exit code. The mechanism holds, but the event wiring has to follow this.
