# never-say-it-twice: a project memory for Claude Code

A Claude Code plugin that remembers what was agreed in a project, with who said it, when and why. It brings each rule back where it applies, ends it when its condition is met, replaces outdated lines instead of adding contradicting ones, learns from commands that could not run, and blocks a rule that keeps getting broken.

Claude decides what is worth keeping, in the session you are already in. Plain code decides where it goes, keeps the files clean, ends rules and enforces them. The plugin makes no model calls and no network calls of its own.

**Demo video:** [youtu.be/ZTCwtzPDNCg](https://youtu.be/ZTCwtzPDNCg)

## Install

You need Claude Code and `python3` (3.9 or newer, standard library only). git is optional: without it, merge checks and the git-history part of stale checks are skipped.

```bash
claude plugin install never-say-it-twice --marketplace sleptsov/never-say-it-twice
```

That one command adds the marketplace and installs the plugin. In two steps:

```bash
claude plugin marketplace add sleptsov/never-say-it-twice
claude plugin install never-say-it-twice@never-say-it-twice
```

Inside Claude Code it's the same as `/plugin marketplace add sleptsov/never-say-it-twice`, then `/plugin install never-say-it-twice@never-say-it-twice`. Restart Claude Code afterwards. There is nothing to configure.

To try it from a clone without installing it, run `./try-plugin ~/some-project`, or `claude --plugin-dir /full/path/to/this-repo/solution` in any project.

## How it works

At session start a hook tells Claude what is worth recording and how. When the person agrees something, gives a reason or corrects Claude, Claude runs `nsit`, a small command the plugin puts on the PATH of Claude's Bash tool:

```bash
nsit add <<'EOF'
text: Leave src/checkout alone until the redesign branch is merged
who: Anna
why: it conflicts with the redesign
paths: src/checkout/**
until: the redesign branch is merged
EOF
```

`nsit` writes the rule to the ledger and regenerates the rule files, which Claude Code loads by itself:

```markdown
- Leave src/checkout alone until the redesign branch is merged (Anna, 2026-12-06, because it conflicts with the redesign; until the redesign branch is merged) [r1]
```

The plugin's PreToolUse hook approves plain `nsit` calls, so they don't ask for permission. Any other program, expansion or redirection in the same command goes to the normal permission prompt. Other hooks: SessionStart, UserPromptSubmit, PostToolUse and PostToolUseFailure (Bash), and Stop.

## The six jobs

| Job | What the plugin does |
|---|---|
| **Remember what was agreed, and why** | Every rule keeps who decided it (the person named, otherwise git `user.name`), the date and the reason. Global rules load in every session. A cue in the prompt ("from now on", "we agreed", "I told you"…) reminds Claude to record. If a strong cue went unrecorded, Stop asks once. Instructions only for the current task are not kept. |
| **Know when a rule stops applying** | `until:` is kept in the person's words. If it names a branch merge or a date, or uses `tag:`, `path-exists:` or `path-missing:`, it is checked by itself at session start and whenever the person writes, never in the middle of a turn. A met rule leaves the rule files, and the ledger keeps when and why it ended. A squash merge or a deleted branch is reported as "may have ended". When the person says a rule is over, Claude runs `nsit expire`. **Stale lines:** backticked paths that are gone but known to git history, `npm run` scripts and make targets that no longer exist, and rule scopes that match nothing. All are listed at session start with a ref to fix them. At Stop, lines that went stale during the session are listed. |
| **Apply a rule only where it belongs** | A rule with `paths:` goes to `.claude/rules/nsit-<slug>.md` with `paths:` frontmatter, which Claude Code loads when Claude reads a matching file. Creating a new file there first shows the rule. A rule with `commands:` is shown just before the first matching command of a session. Naming a scoped folder in a prompt ("what did we agree about checkout?") brings its rules in. Scoped rules never go into always-loaded text. |
| **Learn from what went wrong** | After a Bash command that could not run (exit 126 or 127, "command not found", "Missing script", "Cannot find module", "No module named", also when piped through `tail` or after a leading `cd dir &&`), Claude is asked to record what works instead. If nothing is recorded, Stop asks once. The lesson is a global rule with `fails: <command>`, and it is shown again right before that command runs in a later session. If the command still can't start after that, the hook blocks it (see below). A failing test, a typo or a missing install is not a lesson. |
| **Keep the instructions clean** | `nsit add` searches every instruction file (`CLAUDE.md`, `CLAUDE.local.md`, nested `CLAUDE.md` files, `.claude/rules/*.md`) and the ledger for overlapping lines, and refuses until Claude picks `replaces: <ref>` or `new: yes`. A replaced line is removed, from `CLAUDE.md` too, so one line remains. An exact duplicate adds nothing. The global file holds at most 25 rules. |
| **Stop a rule being broken again** | When the person objects that a rule was broken again ("I told you", "you edited … again", "why did you … again", "stop editing …"), a hook asks Claude to block it, and Claude runs `nsit enforce` with the commands or paths that break it. This also works for a line already in `CLAUDE.md`, which stays where it is. From then on, matching Bash commands and Write, Edit, MultiEdit and NotebookEdit calls are denied in every session, with the rule, who and why. Patterns that would match everyday commands (`ls`, `git status`) or almost every file are refused. Claude can't lift a block itself: a rule that denied a call since the person last wrote can't be ended or replaced, and a blocked rule only when the person's latest message says it ended or changed. "Just this once" never counts, and neither does repeating the rule ("I told you", "never again") or objecting that it was broken. |

## What it writes, and where

All in the project the plugin runs in:

| File | What it holds |
|---|---|
| `.claude/nsit/ledger.json` | Every rule: text, who, when, why, scope (`paths`, `commands`), `until` and its check, `fails`, block patterns, status, what it replaced, and when, by whom and why it ended. The source of truth. Meant to be committed. |
| `.claude/rules/nsit.md` | The active global rules, regenerated from the ledger on every change. Loads in every session. |
| `.claude/rules/nsit-<slug>.md` | The active scoped rules, one file per set of globs, with `paths:` frontmatter. Regenerated the same way. |
| `.claude/nsit/state.json` | Local and git-ignored. Times (when the person last wrote, when Claude last recorded, when each rule last denied a call), the ids of blocked rules the person's latest message lets Claude change, and per-session flags keyed by a hash of the session id: rules already shown, a cue seen, the time a command could not run, hashes of stale lines. It never holds command output or the person's words. |
| `.claude/nsit/.gitignore` | Ignores `state.json`. Written at the first session start. |
| `CLAUDE.md` and other instruction files | Only a line removed, when a rule replaces it or `nsit expire` ends it by its ref. The plugin never adds lines there; everything else in the file stays as it was. |

The hooks write on their own only to create `.claude/nsit/`, to end a rule whose check is met, to block a command that keeps failing (both say so), and to update `state.json`. Everything else is written by `nsit`, which prints what it changed and where. Ask Claude to run `nsit list` to see every rule and what it blocks.

## Beyond the six jobs

**A command that keeps failing is blocked, with the way that works.** A lesson from a failed command first comes back as a reminder, right before that command. If Claude runs it anyway and it still can't start (exit 126 or 127, "command not found", "Missing script"), the hook adds it to the rule's blocked commands. From then on it is denied in every session, and the deny gives the rule's way instead. A failing test or a broken import in the code never counts: the command itself has to fail to start. Only the person can lift it, by saying it changed ("jest is installed now") or asking to end the rule.

## Secrets

- **`.env*` files are read in memory only**, to refuse to write any of their values. Nothing from them is stored or shown to Claude. One exception: a value that only names a file or folder of the project (`DB_NAME=checkout` next to `src/checkout/`) is not treated as a secret, unless its key names one (TOKEN, PASSWORD, API_KEY…). The project shows that name already, and redacting it would break a rule's scope.
- Every file the plugin writes goes through one function, and it redacts the final text. Detectors: the same key and token patterns `./check` uses, `NAME=value` where the name looks secret, phrases like "password is …", long random strings, and the exact values found in `.env*`. A unit test fails if any other code opens a file for writing. The one exception is removing a replaced line from the person's own instruction file: it writes their text minus that line.
- Never stored: command output, the person's raw words, paths outside the project.
- Everything `nsit` prints and every hook answer is redacted too, since both land in the session transcript.
- An Edit, MultiEdit or Write by Claude that would add a secret to an instruction file is denied.

## Network, model calls, failure

- **Network: none.** No model calls either: all judgment happens in your Claude session.
- The only program it runs is local, read-only `git` (5-second timeouts): `config user.name`, merge checks against local `main` or `master` and refs already fetched from `origin` (it never fetches), and whether a missing path existed in history.
- **Hooks fail open.** Each is `python3 … || true` with a 10-second timeout, so a crash or a missing `python3` never breaks a session. The stale check stops after 3 seconds. Measured hook time: 100 to 250 ms.
- It works in a folder with no git and no `CLAUDE.md`.

## Known limits

- A block covers Bash commands that match its pattern and file edits through Claude's edit tools. A Bash command that writes into a blocked path (`sed -i`, `>`) is not denied.
- A rule shown before a call arrives as a deny whose reason says it is not a block. That relies on Claude reading it and retrying, which it did in every live run.
- A prompt brings in a scoped rule only by naming its folder, not by other words.
- A blocked rule, including a lesson the hook blocked, can't be replaced or ended by Claude unless the person's latest message says it changed or ended.
- Two cases block the right command until the person lifts it: a lesson that is really a setup step ("run `npm install` first") when Claude retries the command before doing the setup, and a chained call (`npm test && some-missing-tool`) where something else in the chain can't start.
- Conditions are checked when a session starts and when the person writes. A branch merged in the middle of a turn ends its rule at the next prompt.
- A branch merge in `until:` is checked by itself only if the branch exists in this clone when the rule is recorded. Otherwise the rule keeps it in words, and Claude ends it with `nsit expire` when the person says it merged.

## How it was tested

- **359 unit tests** (pytest): the redaction, ledger and rendering, conditions, stale anchors, matching, and hook contracts fed with real hook payloads. Merge checks run on temporary git repos (plain, fast-forward, pull request and squash merges, with the branch kept or deleted). Adversarial secret inputs go through every field.
- **Scenarios** (`tests/e2e/run.py`): real `claude -p` sessions with only this plugin loaded, as `./try-plugin` runs it, on a small app of our own (`tests/fixtures/sample-app`). They assert on files and tool calls, not prose. A to F cover remember and scope, clean, learn, block, expire and stale, and secrets. Every scenario passed twice in a row: 9 of 9 on Opus 5.5, then 9 of 9 on haiku. A `learn` variant shows the blocked failing command, and `demo` rehearses the demo script end to end (13 of 13 checks on Opus 5.5).
- **Installs and other projects:** the plugin was installed from this repo's marketplace, and tried on two public repos (one Go, one Python) with their own `CLAUDE.md`.

```bash
python3 -m venv .venv && .venv/bin/pip install pytest
.venv/bin/python -m pytest tests/unit -q
claude plugin validate solution
.venv/bin/python tests/e2e/run.py remember --model haiku   # uses your Claude usage
```

## Repository

```
solution/            the plugin
  hooks/hooks.json   the six hooks, each running nsit/hook.py
  bin/nsit           the command Claude runs
  nsit/              redact, ledger (with rendering), checks (conditions, stale anchors, matching), hook, cli
tests/               unit tests, the scenario harness and the fixture app (not shipped)
docs/planning/       design, plan and the decisions behind them
docs/demo.md         the demo script (tests/demo/setup.sh builds its project)
.worklog/            the work log Claude kept while building it
```

**Decision log:** the dated `## Decisions` list at the end of [docs/planning/plan.md](docs/planning/plan.md#decisions): what changed course, why, and when.

MIT licensed.
