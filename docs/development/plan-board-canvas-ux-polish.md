**Status:** Approved (2026-12-05) — evidence: user approved the plan, the four decisions below and the mockup in the `/devteam:architect` session; implementation runs on autopilot in an isolated worktree.

## Approved Decisions (pre-flight sweep)

These override any conflicting detail further down.

| # | Decision | Choice |
|---|---|---|
| D1 | Source of tokens/cost on board cards | Option A: lift `useTaskGraph` to `ProjectPanel` and share it between Board and Canvas; no board JSON contract change; cards without a matching graph node show no tokens/cost |
| D2 | Canvas models table grouping | Option A: the CLI groups `model_costs` per `(provider, model)` with `combine()` and adds an optional `calls`; table columns Model · Calls · Tokens · List-rate; no total row |
| D3 | Session chip toggle | Clicking the selected chip returns to *All sessions*; chips and the Session select share one state |
| D4 | Task details dialog content | Full version: title, kind, agent, status badges with explanation text, session, branch, worktree, PR/MR and issue links, review state and findings count, usage (model, tokens, cost estimate, models table) when a graph node matches, *Time per step* as a table, created/finished at, all prompts of a direct task; read-only |
| D5 | Card usage placement (mockup feedback) | Tokens and cost chips sit **above the title**, side by side, with tooltips; cards without usage render nothing there (no empty gap). The badge row under the title keeps agent, status pills, findings and the abandoned icon |
| D6 | Dialog header (mockup feedback) | The dialog header (title, pills, close button) stays fixed; only the dialog body scrolls |
| D7 | Empty values in the dialog (mockup feedback) | Every empty value (none, not finished, no findings, no usage, no steps, no special status) renders as a muted `-` with an accessible "none" label; section headings stay |

**Visual reference:** the approved mockup (sample data) at
`/private/tmp/claude-501/-Users-dersonsena-Code-dev-team-agents/f077db9f-5f2e-44c2-9c01-915f65cf871b/scratchpad/board-canvas-mockup.html`
(published as a private claude.ai artifact). Follow its layout and interactions; take styles from the
app's own components and tokens, not from the mockup's inline CSS.

## Plan — Task board and Canvas UX polish

### Context
User request for the desktop app (`app/`): session chips on the board become a filter, task cards
get a badge row under the title (findings and abandoned as icons, plus tokens and list-rate cost as
on Canvas nodes), a click opens a task details dialog that takes over *Time per step*, the Canvas is
locked (no drag, no *Reset layout*), the Canvas outline gains *expand all* / *collapse all* and
starts collapsed, and the per-model cost list in the Canvas detail panel becomes a table.

### Scope
**In scope:**
- Board session chips: hover + pointer, click filters the kanban to that session (same state as the
  Session `<select>`), selected state shown on the chip, click on the selected chip returns to *All
  sessions*. PR/MR badges inside a chip keep opening their link and never toggle the filter.
- Task card layout: title, then one wrapping row of badges (agent, direct, failed, interrupted,
  review, stale, abandoned, tokens, cost), then the metadata row (provider + branch, time in column,
  created at, worktree, PR/MR, issue refs). Findings badge becomes `<icon> N` with a tooltip;
  Abandoned becomes a distinct icon only, with a tooltip. Tokens (`Coins`, as `CanvasNode`) and cost
  (`CircleDollarSign` + `costLabel`) reuse the Canvas formatters. Slightly larger card padding and
  row gaps.
- Card hover + pointer; the whole card opens a **Task details dialog**; *Time per step* leaves the
  card and lives in the dialog.
- Canvas: nodes and session frames not draggable; *Reset layout* removed from the toolbar; stored
  positions no longer read or written.
- Canvas outline: icon-only *Expand all* / *Collapse all* buttons with tooltips; collapsed by default.
- Canvas detail panel: the *Models* list becomes a table (Model · Calls · Tokens · List-rate).
- CLI: a node's `model_costs` is grouped per `(provider, model)` (see Approach, decision 3).
- Docs: ADR-0063 amendment, `docs/specs/canvas-view.md` and `docs/specs/task-board.md` amendments.
- i18n strings in `en` and `pt-BR` (`app/src/shared/i18n/board.ts`); tests for every behavior above.

**Out of scope:**
- The board overview's project cards (their `N abandoned` / `N with findings` badges stay as they are).
- Canvas node footers (`CanvasNode.tsx`) — already the reference style.
- Any new board JSON field, any write action from the dialog, any change to retention or periods.
- Clearing users' existing `devteam.canvas.positions.v1:*` `localStorage` keys (left inert).
- Pre-existing working-tree modifications under `.dev-team-agents/` and `.claude/settings.json`.

### Approach
Renderer-first, with one small CLI fix. Decisions (recommended options; see Open Decisions in the
architect's report):

1. **Tokens/cost on the card come from the task graph, not a new board field.** The board task has
   no usage data; Canvas graph nodes do (`tokens`, `usage_complete`, `cost`). The graph subscription
   (`useTaskGraph`) moves from `Canvas` up to `ProjectPanel` in `Board.tsx`, subscribed while the
   project panel is active in either mode, and its result is passed to both `Canvas` and the kanban.
   The kanban builds a lookup keyed by `(node.record_id ?? frame session, node.task_key)` — the same
   key *Show on board* already uses — and a card shows tokens/cost only when a node matches. This is
   a lookup of CLI-derived figures, not the renderer-side join of board and trace ADR-0063 rejected.
   Alternative: additive `tokens` / `usage_complete` / `cost` on each board task (CLI + parser +
   contract), which avoids running the graph command while the board is shown but changes the board
   JSON contract the user asked to keep.
2. **Session chip is a toggle.** Click sets the filter; click on the selected chip clears it to *All*;
   `aria-pressed` carries the state; the `<select>` and the chips share the one `sessionId` state.
3. **Per-model grouping is done by the CLI.** `model_costs` today carries one entry per usage segment
   (the same model repeated), which is why the panel lists the same model many times — and the
   renderer already keys rows by `provider:model`, so the per-model reading was the intent. ADR-0063
   (2026-12-02 cost amendment) and ADR-0088 forbid the renderer from summing priced totals, so
   `graph.py` groups the node's parts per `(provider, model)` with `model_pricing.combine()` and adds
   an additive `calls` count per entry. Same item shape, fewer entries; an older CLI still renders
   (one row per segment, keyed by index, no renderer summing).
4. **Canvas is locked and positions are ignored.** `nodesDraggable={false}`, session frames
   `draggable: false`, position-change handling and `canvasPositions.ts` removed, *Reset layout* and
   its strings removed. With no reset control, honouring stored overrides would freeze a stale
   layout forever, so they are no longer read; the keys are left in place (no destruction).
5. **Outline expand/collapse state** is a `defaultOpen` flag plus a per-item exception set: *Expand
   all* / *Collapse all* set the flag and clear the exceptions, a row toggle adds an exception, so
   rows arriving in a live update follow the current default. Default is collapsed. The ancestors of
   the selected node are shown open (derived, not stored) so selecting on the canvas still reveals
   the row; search keeps revealing matches as today.
6. **Card click** uses the stretched-button pattern: the title is a `<button>` whose `::after`
   covers the card; nested PR/issue/worktree controls sit above it (`relative z-10`), so there is no
   interactive element nested in another and keyboard users open the dialog with Enter/Space.
7. **Task details dialog** (`@/components/ui/dialog`) looks the task up by `(session_id, key)` in
   the live kanban view on every render and closes if the task leaves the view. Content: full title
   and kind/agent; status badges with their explanation text; session (provider, title, branch),
   worktree, PR/MR and issue links; review state and findings count; usage (model, tokens, list-rate
   estimate and the shared per-model table) when a graph node matches; *Time per step* as a table
   plus *Created at* / *Finished at*; a direct task's prompts (all `turns`, up to 20).
8. **Shared `ModelCostTable`** component (new, `app/src/renderer/screens/ModelCostTable.tsx`, on
   `@/components/ui/table`) used by the Canvas panel and the task dialog; shown whenever there is at
   least one entry, sorted by list-rate descending (unknown last); no total row (the node total
   already sits above it, and the renderer does not sum).

Provider Parity does not apply: nothing here is observed by a provider install (no bind/sync,
installer, hook, render engine, agent, command or skill). The CLI change is provider-agnostic and
its test mixes segments from several providers.

### Steps
| # | Action | Files / Areas Affected | Complexity | Par. |
|---|---|---|---|---|
| 1 | Write the ADR-0063 amendment (locked canvas, § 6 superseded; graph subscription lifted to the project panel and read by the board; per-model grouping owned by the CLI) and amend the specs: replace the drag/Reset scenario, add outline expand/collapse and the models table (canvas-view), add chip filter, card layout and details dialog (task-board), with Amendment Log rows | `docs/development/adrs/0063-*.md`, `docs/specs/canvas-view.md`, `docs/specs/task-board.md`, `docs/specs/project-cost-metrics-contract.md` (one line on grouped `model_costs` + `calls`) | Low | --- |
| 2 | CLI (`backend-developer`): group node `model_costs` per `(provider, model)` via `combine()`, add `calls`; app parser accepts optional `calls`; tests for grouping, mixed providers, unknown/partial states and the JSON contract | `scripts/lib/devteam/graph.py` (and `model_pricing.py` only if a helper is needed), `app/src/cli/operations.ts`, `app/src/shared/api.ts` (`ModelCost.calls?`), `tests/test_tasks_graph.py`, `tests/test_model_pricing.py`, `app/test/graphContract.test.ts` | Low | A |
| 3 | Canvas (`frontend-developer`): extract `useTaskGraph` to `app/src/renderer/useTaskGraph.ts`; `Canvas` takes the graph result as a prop; lock drag, remove overrides plumbing, `canvasPositions.ts` and *Reset layout*; outline expand/collapse-all with `Hint` tooltips and default collapsed; new `ModelCostTable` in the detail panel; i18n `en`/`pt-BR` | `screens/Canvas.tsx`, `screens/CanvasToolbar.tsx`, `screens/CanvasOutline.tsx`, `canvasModel.ts`, `canvasPositions.ts` (delete), `useTaskGraph.ts` (new), `screens/ModelCostTable.tsx` (new), `shared/i18n/board.ts`, `app/i18n-baseline.json` if the check requires it | Medium | A |
| 4 | Board (`frontend-developer`, after 3): `ProjectPanel` owns `useTaskGraph` and passes it to `Canvas` and the kanban; session chips as toggle buttons with hover/selected states; card badge row + metadata row, findings and abandoned icon badges with tooltips, tokens/cost from the graph lookup, spacing; stretched-button card click; new `TaskDetailDialog` with *Time per step* moved in; i18n `en`/`pt-BR` | `screens/Board.tsx`, `boardModel.ts` (graph lookup helper), `screens/TaskDetailDialog.tsx` (new), `shared/i18n/board.ts` | High | --- |
| 5 | Tests (`frontend-test-specialist`): chip filter toggle and PR-badge isolation; card badge order, icon badges' accessible names/tooltips, tokens/cost present only with a matching node; card click and keyboard open the dialog, dialog closes when the task leaves the view; canvas not draggable and no Reset; outline default collapsed, expand/collapse all, selection reveal; models table rows; i18n completeness | `app/test/renderer/board.test.tsx`, `app/test/renderer/canvas.test.tsx`, `app/test/canvasModel.test.ts`, `app/test/boardModel.test.ts`, `app/test/i18n/boardArea.test.tsx` | Medium | --- |
| 6 | Run checks: `npm run typecheck`, `npm run lint`, scoped vitest files, `pytest tests/test_tasks_graph.py tests/test_model_pricing.py tests/test_json_contract.py`; visual check of Board and Canvas in the running app | `app/`, `tests/` | Low | --- |
| 7 | Scoped review: `backend-reviewer` + `frontend-reviewer` (diff is BOTH), `security-specialist` (`scripts/` touched), `software-architect` (ADR amendment), `qa-specialist` (specs) — in parallel; apply in-scope BLOCKING/SUGGESTION fixes, one re-review of fixed hunks | the diff since the approval baseline | Medium | --- |

Complexity scale: Low = routine change | Medium = multiple touch points | High = architectural impact
Par. column: steps sharing the same letter (A, B, C) can be sent as simultaneous agent prompts in a single message after approval. Use "---" for steps that must wait for the previous one to complete.

### Risks & Dependencies
- **Risk:** the graph command now runs (500 ms debounce + 10 s poll) whenever a project tab shows the
  board, not only the canvas. — **Mitigation:** one subscription per active project panel, shared by
  both views; the main process generation guard and debounce are unchanged. If this is unwanted,
  choose the board-field alternative in decision 1.
- **Risk:** grouping changes the number of `model_costs` entries a `tasks graph --json` consumer sees.
  — **Mitigation:** same keys and item shape, `calls` is additive; the only consumer is the app, whose
  row key already assumed one entry per model; documented in the contract spec and ADR amendment.
- **Risk:** the stretched-button card hides nested controls from the pointer. — **Mitigation:** PR,
  issue and worktree controls get `relative z-10`; tests click them and assert the dialog stays closed.
- **Risk:** removing `board.toolbar.reset*` strings trips the i18n baseline. — **Mitigation:** run the
  i18n checks in step 6 and update `app/i18n-baseline.json` only if the check demands it.
- **Depends on:** step 1 before 2–4 (specs are the acceptance source); step 3 before 4 (`Canvas`
  prop and `ModelCostTable` interfaces; both edit `board.ts` i18n).
- **Assumption:** agent tasks map to graph nodes through `(record_id ?? frame session, task_key)`;
  todo tasks have no node and show no tokens/cost; a direct task shows them only if its node carries
  its `task_key`.

### Definition of Done
- [ ] Clicking a session chip filters the kanban and marks the chip selected; clicking it again shows all sessions; the select stays in sync
- [ ] Card: badges in one row under the title, metadata below; findings `<icon> N` and abandoned icon-only, both with tooltips and accessible names; tokens and cost shown as on Canvas nodes when known
- [ ] Card hover + pointer; click or Enter opens the Task details dialog; *Time per step* only in the dialog
- [ ] Canvas nodes cannot be dragged; *Reset layout* is gone; stored positions are ignored
- [ ] Canvas outline starts collapsed and has icon-only expand all / collapse all with tooltips
- [ ] Canvas detail panel shows models as a table, one row per model
- [ ] `en` and `pt-BR` strings for every new label; ADR-0063 and both specs amended
- [ ] Linter / type-checker passes
- [ ] Tests pass (scoped)
- [ ] Scoped review returned and its fixes landed

---
Awaiting your approval before proceeding.
Reply "approved" to execute or provide feedback to adjust.

After approving: steps that share the same Par. group letter can be sent as simultaneous agent prompts in a single message to run them in parallel and reduce total execution time.
