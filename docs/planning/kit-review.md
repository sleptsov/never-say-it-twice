# Starter kit review vs draft (2026-12-04)

Deadline: Wed 9 Dec 09:00 CET. Scored on an unseen project, our account, via `try-plugin`-like setup (`--setting-sources project,local`, auto memory OFF, only our plugin). Any persisted secret => that try scores 0.

## Six jobs vs draft
| Job | Draft coverage | Change needed |
|---|---|---|
| Remember what was agreed + why | Provenance fields (who/when/why/quote) | Covered. Must resurface in a later session at the right moment |
| Know when a rule stops applying | Validity conditions (tag exists, file gone…) | Add "code moved" staleness: referenced paths/commands/symbols no longer exist |
| Apply only where it belongs | Path/command scoped injection | Lean on native `.claude/rules/*.md` with `paths:` for file scope; hooks for command/task scope |
| Learn from what went wrong | Only user corrections | NEW intake: failed tool calls (Bash exit≠0, retry that worked) => "how the project really works" |
| Keep the instructions clean | Not in draft | NEW: replace contradicting lines, dedupe, keep files short. Curator step on every write |
| Stop a rule being broken again | Escalate inject → warn → block on repeat violations | Covered; core of the draft |

## Key implications
- Native-first: write human-readable rules into CLAUDE.md / `.claude/rules/` (in the final round the person accepts every change the plugin proposes), keep metadata (provenance, conditions, violation counts) in a small sidecar ledger.
- Secret redaction on everything we persist (failed commands, quotes, env values) from day 1.
- Model calls allowed (explain in README). Deterministic code for matching/blocking/expiry.
- Must be generic: no practice app shipped; scored on an unseen project; demo on our own project.
- Extensions = tie-breaker only (e.g. retire never-firing rules, back a rule with a lint/test, turn repeated failing command into instruction).
- Hand-in: `solution/`, README (what/install/where it writes), `.worklog/` kept by Claude (start `claude` from repo root), no squash/force-push, `./check` all PASS.
