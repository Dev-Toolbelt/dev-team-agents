# Plan — readable `/devteam:sprint status`

**2026-12-25, later change asked by the user:** the ready icon is 🚀 instead of 🟢, the text follows the project's `language` preference, the suggested command sits in its own code fence, and the bold labels became headings.

**Status:** Implemented — 2026-12-25 on branch `feat/readable-sprint-status` (75e1a07 to 545e4fc); two decisions the user took later on 2026-12-25 changed the output: the text names the main checkout's branch when it is not the base branch, and a done but unmerged sprint holds one that declares a conflict with it; since the scoped review, ⏳ also covers a sprint with no task left

### Context
The status output is heavy to read every day. The user wants `Sprint N` names in sequence, status icons, one period column, the sprint dependencies, and a parallel recommendation right below them. It replaces the output shape of `docs/development/plan-sprint-status.md`.

### Approved decisions
| # | Decision | Choice |
|---|---|---|
| 1 | Details block of a running sprint (in progress, blocked, ready next) | Kept at the end, for running sprints only |
| 2 | "After Sprint X is merged" lookahead line | Included |
| 3 | Strategy | Isolated worktree, autopilot, local commits only |

### Scope
**In scope:**
- The text output of `devteam backlog status`, which `/devteam:sprint status` prints verbatim
- A dependency section and a parallel recommendation, both built on `sprint_graph`
- Tests and docs

**Out of scope:**
- The `--json` shape and order, the index and sprint-file formats, how sprints run or are scheduled
- `sprint_graph` results and revisions, which `sprint-run` consent uses
- The desktop app, which does not use `backlog status`

### Approach
Only the text changes. `--json` keeps its fields and its open-first order (ADR-0011, ADR-0014), so no new ADR is needed. `backlog graph --json` already exposes the raw graph.

**Table**

| Topic | Rule |
|---|---|
| What N is | The number in the sprint's file name, never a display position: `Sprint 5` is always `/devteam:sprint <scope> 5`. A deleted file leaves a visible gap. A file name with no number shows as is |
| Several scopes | One heading and one table per scope, scopes with open work first |
| Row order | Ascending N inside each scope |
| Done limit | Still the 10 most recent done sprints; older ones become one line at the top of their scope |
| Period | Done: `start - end`. Running: `start - …`. Not started: `—`. End without start: `? - end` |
| Tasks | Not started: `0/6`. Running: `1/6 done · 1 blocked`. Done: `4/4` |

**Icons.** The heading line doubles as legend and totals, and lists only the icons in use.

| Icon | Meaning |
|---|---|
| ✅ | Done |
| 🔄 | In progress |
| 🟢 | Ready to start |
| 🔒 | Waiting for another sprint |
| ⏳ | Pending, dependencies unknown or invalid |
| ❔ + original text | Free text in the index, such as `On hold`; never recommended. `Planned` and `Pending` are not free text |
| ⚠️ | Sprint file missing |

**Dependencies.** One line per open sprint, listing its direct predecessors with their icons.

**Parallel recommendation**
- **States:** `sprint_graph` reads only the checkout it is given, so a sprint running in a worktree can look pending there. Take edges and conflicts from the graph, and states from `status()`, which reads the freshest copy.
- **Done but not merged:** when the done copy exists only in a worktree, its dependents stay locked with "done, not merged yet".
- **Safe together:** no dependency path in either direction, no conflict, and mutual `Runs with` — the check of `/devteam:sprint` Step 1, so a suggested command never triggers its warning question.
- **Running sprints:** a ready sprint must also be compatible with every running one, otherwise it is listed with the reason.
- **Lookahead:** when something is running, one line says what opens once it is merged.
- **Between scopes:** sets are computed per scope; the output never claims that sprints of different scopes are safe together.

| Situation | Output |
|---|---|
| One sprint ready | Its command, with "no parallel option now" |
| Nothing ready | "Now: nothing", plus the lookahead when there is one |
| Legacy file without headers | Task-level dependencies are used and marked "inferred from tasks"; with none, "not declared". Pairs need mutual `Runs with` |
| Graph error (cycle, missing sprint) | The error, no recommendation for that scope, and a pointer to `devteam backlog graph <scope> --json` |
| All done | Both sections omitted |

**Providers.** Codex users type `$devteam-sprint`. The CLI gets `--provider` (default `claude`) and reuses the existing `TYPED_PREFIX` map; the command passes it only on Codex, so an older CLI keeps working elsewhere.

### Example output
Table data comes from the user's screen; **the dependency edges and the task names in the last block are illustrative**.

```markdown
## Sprints: ✅ 3 done · 🔄 1 in progress · 🔒 4 waiting

### kalu-phase-1-1

| Sprint | Theme | Status | Tasks | Period | Time spent |
|---|---|---|---|---|---|
| Sprint 1 | Foundations | ✅ | 4/4 | 2026-12-25 01:05 - 2026-12-25 01:33 | 0d 0h 28m |
| Sprint 2 | Art and Sound for Approval | 🔄 | 1/6 done · 1 blocked | 2026-12-25 01:05 - … | — |
| Sprint 3 | Playable Route | ✅ | 5/5 | 2026-12-25 02:08 - 2026-12-25 04:33 | 0d 2h 25m |
| Sprint 4 | Match State | ✅ | 3/3 | 2026-12-25 11:08 - 2026-12-25 12:00 | 0d 0h 52m |
| Sprint 5 | Enemies and Lives | 🔒 | 0/6 | — | — |
| Sprint 6 | Coins and Items | 🔒 | 0/5 | — | — |
| Sprint 7 | Screens and Full Cycle | 🔒 | 0/5 | — | — |
| Sprint 8 | Sound, Validation and Catalog | 🔒 | 0/3 | — | — |

**Dependencies**
- Sprint 2 depends on ✅ Sprint 1
- Sprint 5 depends on 🔄 Sprint 2, ✅ Sprint 4
- Sprint 6 depends on 🔄 Sprint 2
- Sprint 7 depends on 🔒 Sprint 5, 🔒 Sprint 6
- Sprint 8 depends on 🔒 Sprint 7

**Can run in parallel**
- Now: nothing, every pending sprint waits for another one
- After Sprint 2 is merged: Sprint 5 + Sprint 6

**Sprint 2 now** (read from worktree `sprint/kalu-phase-1-1-2`)
- In progress: TASK-008 "Title screen art" · frontend-developer · wave A
- Blocked: TASK-010 by TASK-008
- Ready next: TASK-009
```

Once Sprint 2 is merged:

```markdown
**Can run in parallel**
- Now: Sprint 5 + Sprint 6
  `/devteam:sprint kalu-phase-1-1 5 kalu-phase-1-1 6`
```

### Steps
| # | Action | Files / Areas Affected | Complexity | Par. |
|---|---|---|---|---|
| 1 | Per-scope dependency view and new `status_text`; share the entry-building and set-selection code instead of copying it; add `--provider` and update the help text (`backend-developer`) | `scripts/lib/devteam/backlog.py`, `scripts/lib/devteam/cli.py` | Medium | A |
| 2 | Status mode passes `--provider` on Codex; register this output as a fixed status key in the emoji rule (`backend-developer`) | `commands/sprint.md`, `skills/shared/output-format/SKILL.md` | Low | A |
| 3 | Docs, plus a note in the old plan that its output shape was replaced (`technical-writer`) | `README.md`, `README.pt-BR.md`, `CLAUDE-md/cli.md`, `CLAUDE-md/commands.md`, `CHANGELOG.md`, `docs/development/plan-sprint-status.md` | Low | A |
| 4 | Update the text assertions and add the cases below (`backend-test-specialist`) | `tests/test_backlog.py`, `tests/test_static_site_commands_render.py` | Medium | --- |
| 5 | **Scoped review** by the main conversation: `code-reviewer`, `security-specialist`, `software-architect`; apply in-scope findings, re-run the checks, at most one re-review | This diff only | Medium | --- |

Step 4 covers:
- **Table:** order and gaps, several scopes, the done limit, every icon and every period form
- **States:** a sprint running in a worktree, and one done but not merged
- **Compatibility:** a transitive dependency, a conflict between ready sprints, a conflict with a running one
- **Edge cases:** legacy files, a cycle, all done, a predecessor in another scope under a scope filter
- **Contracts:** unchanged JSON, escaping of sprint-file text, the typed command for every provider in `ALL_PROVIDERS`

### Risks & Dependencies
- **Risk:** the shared selection code changes `sprint_graph`. **Mitigation:** its existing graph, consent and orchestration tests pass unmodified.
- **Risk:** "merged" is judged from the main checkout, which may be on another branch. **Mitigation:** `/devteam:sprint` checks the base branch again before starting.
- **Risk:** an older CLI rejects `--provider`. **Mitigation:** the command passes it only on Codex, and the changelog says to update both together.

### Definition of Done
- [ ] The output matches the approved example for the same data
- [ ] Every suggested command names existing sprints and meets `/devteam:sprint`'s own parallel rule
- [ ] `--json` is unchanged and its contract test passes unmodified
- [ ] The typed command is correct on claude, opencode and codex
- [ ] Scoped tests, `agent-lint.sh`, `size-limits.sh`, `orphan-skill-scan.sh` and `canonical-facts.py` pass
- [ ] Both READMEs, the CLI and command docs, and the changelog are updated
- [ ] The scoped review ran and its in-scope findings are applied
