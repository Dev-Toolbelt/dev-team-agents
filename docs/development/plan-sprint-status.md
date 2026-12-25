# Plan — `/devteam:sprint status` (sprint progress at a glance)

**Status:** Implemented — 2026-12-11 on `main`, uncommitted; scoped review ran (3 reviewers + 1 re-review), all in-scope findings applied

> The output shape described here was replaced by [plan-readable-sprint-status.md](plan-readable-sprint-status.md). This file is kept as history.

### Context
There is no command that answers "where are the sprints?". `/devteam:status` covers git state only, and `devteam backlog ready` shows only sprints with work left, ignores the index (`sprints.md`: theme, dates, time spent) and prints a raw graph, not a summary. The user wants `/devteam:sprint status` to print a short, well-formatted status of every sprint in the chat.

### Approved decisions
| # | Decision | Choice |
|---|---|---|
| 1 | Where the logic lives | A new CLI subcommand `devteam backlog status`, deterministic and tested, with `--json`; the slash command runs it and passes its output through verbatim |
| 2 | Default listing | Every sprint, open ones first (In progress, then pending, then Done); an optional `<scope-slug>` argument filters |
| 3 | Detail per open sprint | Counts per sprint, plus the tasks in progress and the blocked ones with their blockers; Done sprints get one row each |

### Scope
**In scope:**
- `devteam backlog status [<scope-slug>] [--path <dir>] [--json]` in `scripts/lib/devteam/backlog.py` and `scripts/lib/devteam/cli.py`
- A `status` mode at the top of `commands/sprint.md`: runs the CLI, outputs verbatim, stops — no agent, no plan gate, no worktree, no autopilot
- Tests for the new function, the CLI and the command mode on every provider in `ALL_PROVIDERS`
- Docs: `README.md` + `README.pt-BR.md`, `CLAUDE-md/commands.md`, `CLAUDE-md/cli.md`

**Out of scope:**
- Any change to how sprints run, claim tasks or record status
- Writing to sprint files or the index (the subcommand is read-only)
- Estimates or forecasts of any kind (`backlog-template` § Estimates): an unfinished sprint shows `—` for time spent
- A separate `/devteam:sprint-status` command or a new preference key

### Approach
`backlog.py` already has every piece: `parse`/`analyze` derive each task's state, `_index_in_progress` reads both index flavours (development and gated), and `prime` picks the freshest copy of a sprint file across all checkouts, because a running sprint keeps its status in its integration worktree. The new `status()` reuses those instead of re-parsing: the "freshest copy across checkouts" selection is extracted from `prime` into a shared helper that both call (no second copy of that logic), and a small index-row reader returns each row's cells (scope, sprint, theme, goal, started, finished, time spent, status). The result joins index rows with per-file task counts; a sprint file with no index row still appears (status derived from its tasks), and an index row whose file is missing is shown as `file missing`. `status_text()` renders the Markdown below; task names are sprint-file data, so `|`, backticks and newlines are escaped and lengths capped with the existing `_safe`. Putting the logic in the CLI (rather than having the model read and format files) keeps the output identical across runs and providers, costs no formatting tokens, and gives the desktop app a `--json` view for free. The command keeps the `sprint` command's `reasoning` tier, but the status mode is one shell call with no reasoning, so the cost is small.

**Output shape (text form):**

```
## Sprints — 1 in progress · 1 pending · 4 done

| Sprint | Theme | Status | Tasks | Started | Finished | Time spent |
|---|---|---|---|---|---|---|
| app-i18n-5 | Release notes | In progress | 3/8 done · 2 active · 1 blocked | 2026-12-11 09:10 | — | — |
| app-i18n-6 | Cleanup | Pending | 0/4 | — | — | — |
| app-i18n-1 | Foundation | Done | 5/5 | 2026-12-03 20:04 | 2026-12-03 21:27 | 0d 1h 23m |

### app-i18n-5 — read from worktree `sprint/app-i18n-5`
- In progress: TASK-020 "Translate release notes" · frontend-developer · wave B · claimed (42m left)
- Blocked: TASK-023 by TASK-020
- Ready next: TASK-021, TASK-022
```

`--json`: `{"sprints": [{sprint, scope, number, theme, goal, status, started, finished, time_spent, counts: {total, done, in_progress, ready, blocked, pending}, in_progress: [...], blocked: [{id, blocked_by}], ready: [...], checkout, file_missing}], "totals": {...}}`. With no index and no sprint files: `no sprints yet — plan one with /devteam:plan`.

### Steps
| # | Action | Files / Areas Affected | Complexity | Par. |
|---|---|---|---|---|
| 1 | Add `status(root, scope=None, now=None)` and `status_text(result)`; extract the freshest-copy selection from `prime` into a helper both use; add the index-row reader next to `_index_in_progress` (shared parsing, both indexes); validate `scope` against the slug pattern; read-only, guarded `_read` for every file (`backend-developer`) | `scripts/lib/devteam/backlog.py` | Medium | A |
| 2 | `status` mode in the command: first token `status` → run `devteam backlog status <rest> --path <repository root>`, output it verbatim, stop before Step 1, the Run mode and the autopilot pre-flight; any other token keeps today's refusal; update `argument-hint` (`backend-developer`) | `commands/sprint.md` | Low | A |
| 3 | Docs: the sprint row in both READMEs (kept in sync), the `/devteam:sprint` row in `CLAUDE-md/commands.md`, a `devteam backlog status` row in the `CLAUDE-md/cli.md` command table (`technical-writer`) | `README.md`, `README.pt-BR.md`, `CLAUDE-md/commands.md`, `CLAUDE-md/cli.md` | Low | A |
| 4 | Wire the `status` leaf under `devteam backlog` (`sprint`-free `scope` positional, `--path`), `cmd_backlog_status` returning `(json, text)` like its siblings (`backend-developer`) | `scripts/lib/devteam/cli.py` | Low | --- |
| 5 | Tests: index + files joined; Done last, open first; scope filter and an invalid scope; file without index row; index row without file; gated-layout index; a running sprint read from its integration worktree copy; `|` and backticks in task names escaped; empty project; `prime` output unchanged after the helper extraction; JSON shape; the `status` mode present in the rendered `sprint` command for every provider in `ALL_PROVIDERS`, with a per-provider fixture map (`backend-test-specialist`) | `tests/test_backlog.py`, a provider render test following `tests/test_provider_ownership.py` | Medium | --- |
| 6 | Scoped review: `code-reviewer`, `security-specialist` (CLI reads files and git worktrees), `software-architect` (provider-facing command and CLI `--json` contract); apply in-scope findings; re-run `agent-lint.sh`, `size-limits.sh`, `canonical-facts.py` and the scoped tests | the diff only | Medium | --- |

Complexity scale: Low = routine change | Medium = multiple touch points | High = architectural impact
Par. column: steps sharing the same letter (A, B, C) can be sent as simultaneous agent prompts in a single message after approval. Use "---" for steps that must wait for the previous one to complete.

### Risks & Dependencies
- **Risk:** extracting the selection from `prime` changes the post-compaction `[DEVTEAM:ACTIVE_WORK]` block — **Mitigation:** existing `prime` tests stay green and step 5 adds a regression case.
- **Risk:** a project whose scope slug is literally `status` — **Mitigation:** none needed; a sprint reference is always `<scope-slug> <n>` or a path, so a lone `status` token is unambiguous; the plan documents it.
- **Risk:** the `--json` shape becomes part of the desktop app's public API (ADR-0011) — **Mitigation:** the shape is reviewed in step 6 before it ships; later changes are additive only (ADR-0014).
- **Risk:** sprint file text reaches the chat — **Mitigation:** escaped and capped through `_safe`, treated as data (project-context § Untrusted Content).
- **Depends on:** the sprint index format in `skills/shared/backlog-template/SKILL.md` (Status as the last column), unchanged here.
- **Assumption:** the account gate applies to `backlog status` as it does to `backlog ready` (only `prime` is exempt, being hook-facing).

### Definition of Done
- [ ] `/devteam:sprint status` prints the table and the open-sprint details on this repository, with the four `app-i18n` sprints listed as Done
- [ ] `/devteam:sprint status app-i18n` filters; an invalid scope is refused with a clear message
- [ ] A running sprint's progress is read from its integration worktree
- [ ] The command mode works on Claude Code, opencode and Codex (render test over `ALL_PROVIDERS`)
- [ ] `agent-lint.sh`, `size-limits.sh` and `canonical-facts.py` pass; scoped tests pass
- [ ] READMEs (EN + pt-BR), `CLAUDE-md/commands.md` and `CLAUDE-md/cli.md` updated
- [ ] Scoped review ran and its in-scope findings are applied
