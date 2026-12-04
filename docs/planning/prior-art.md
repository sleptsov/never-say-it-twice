# Prior art (researched 2026-11-30)

## Brief's three examples → closest existing work
| Brief example | Closest prior art | Gap |
|---|---|---|
| Block the command the agent keeps running | **hookify** (Anthropic official, anthropics/claude-code). Markdown rules `.claude/hookify.<name>.local.md` with event/pattern/action warn/block; `/hookify` with no args analyzes the conversation for corrections | No provenance, no expiry, no escalation, no staleness check |
| Memory of who agreed what, when, why | claude-project-memory (decisions.md), contextstream, claude-mem (auto-capture, SQLite + vectors), mem0/supermemory (cloud) | Store "what", rarely "who/why"; nothing ties a decision to enforcement |
| Rule that ends by itself once release ships | Nothing found. Closest: stalebrain (audit with "half-life" decay dates), drift / ctxharness (detect stale paths/scripts after the fact) | Condition-bound expiry (tag exists, file gone, dep removed) is open |

## Other relevant players
- **claude-reflect** (several forks): UserPromptSubmit hook queues corrections, `/reflect` writes them to CLAUDE.md / .claude/rules with human review.
- **claude-smart** (reflexio): corrections → rules; publishes benchmark vs claude-mem. Needs a local backend.
- **claude-code-auto-memory**: keeps CLAUDE.md in sync with edits via an isolated agent.
- **Built-in Claude Code**: CLAUDE.md, `.claude/rules/*.md` with `paths:` frontmatter (path-scoped, loads only on matching files), auto memory. Path-scoped rules = brief's "rules in the wrong folder".

## Positioning
Every rule gets a full lifecycle: capture (from a correction or a failure) → provenance (who/when/why/quote) → scope (path/command/task) → enforce (remind → block on repeat) → expire (machine-checked condition) → clean (replace, never append a contradiction). Plain local files, no network.
Must answer "why not hookify + CLAUDE.md?" in one sentence.
