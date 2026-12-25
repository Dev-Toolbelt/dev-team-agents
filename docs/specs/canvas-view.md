---
status: approved
touches: [backend, frontend]
depends_on: [task-board.md, execution-trace.md]
ai: false
---

## Spec — Canvas view

### User Story
As a developer running agent sessions on a project, I want a canvas next to the task board that shows who spawned what — session, turn, main session, agents and their sub-agents — with status, cost and what each one produced, so that I can understand a run at a glance instead of reading a flat list.

### Context
The task board (`task-board.md`, ADR-0018) lists a session's tasks flat; the execution trace (`execution-trace.md`, ADR-0041) already records the spawn tree. The canvas draws that tree for one project, read-only, in the desktop app. Decision record: [ADR-0063](../development/adrs/0063-the-canvas-view-reads-a-cli-derived-task-graph-rendered-with-react-flow-and-a-deterministic-own-layout.md).

### Links
- **PRD rules**: none — no PRD (development layout)
- **Contract**: none — the graph JSON contract is recorded in ADR-0063 and the shared task contract; no separate contract doc
- **Flow**: none — single screen beside the board, no multi-step flow

### Acceptance Criteria

**Scenario S1: Open the canvas from a project**
- Given a project with at least one recorded session is selected in the app
- When the user opens the Canvas view from that project
- Then the canvas shows one frame per session, each holding one frame per turn, and the view fits all content on screen

**Scenario S2: Nesting of main session, agents and sub-agents**
- Given a session whose trace has a top-level agent that spawned two sub-agents
- When the canvas renders that session
- Then the main session node (labelled "Orchestrator" when the session ran the orchestrate command, otherwise "Main session") links to the top-level agent, and the top-level agent links to both sub-agents

**Scenario S3: Session without a trace falls back to the board**
- Given a session that has board agent tasks but no execution trace
- When the canvas renders that session
- Then its agent tasks appear as flat nodes under the main session, their usage shows "n/a", and the session shows a notice that the tree is unavailable for it

**Scenario S4: Status and role styling**
- Given nodes that are running, completed, failed and interrupted, and nodes of kind agent, review and built-in
- When the canvas renders them
- Then each status has a distinct, labelled visual state that does not rely on color alone, and each kind is visually distinguishable

**Scenario S5: Unknown usage shows n/a, never zero**
- Given an agent node whose provider reported no token usage
- When the node and its frames show token figures
- Then the node shows "n/a" instead of 0, and any frame total that includes it is marked as incomplete

**Scenario S6: PR chip opens only an allow-listed link**
- Given an agent node that produced a pull request
- When the user activates its PR chip
- Then the PR opens in the system browser through the app's allow-listed link path, and a URL that fails the allow-list is not opened

**Scenario S7: Collapse levels**
- Given a project with several sessions and nested agents
- When the user picks a collapse level (sessions only, turns, top-level agents, everything) from the toolbar's level menu
- Then nodes below that level are hidden, the hidden count is shown on the parent, and changing the level back restores them

**Scenario S8: Focus mode**
- Given a canvas with many nodes
- When the user selects one agent node and turns on the toolbar's Focus button
- Then that node, its ancestors and its descendants stay prominent, everything else is dimmed, and leaving focus restores the full view

**Scenario S9: Token heatmap toggle**
- Given agent nodes with different token totals
- When the user turns the toolbar's Token heatmap button on
- Then node emphasis scales with each node's subtree tokens, nodes with unknown usage are shown as unknown rather than lowest, and turning it off restores the status styling

**Scenario S10: Locked layout**
- Given the canvas in its automatic layout
- When the user tries to drag a node or a session frame
- Then nothing moves, there is no "Reset layout" control, and reopening the canvas shows the same automatic layout

**Scenario S11: Same input, same picture**
- Given the same project data
- When the canvas is opened twice with the same data
- Then every node is laid out in the same position both times

**Scenario S12: Outline keyboard navigation**
- Given the canvas is open
- When the user uses the outline, open by default in a panel to the right of the canvas, with the keyboard (arrow keys to move, expand and collapse, Enter to select)
- Then the same hierarchy is reachable as an accessible tree, selecting an item selects the matching node on the canvas, and the button in the panel's title row collapses the panel to a 40 px rail that keeps the same button, which opens it again
- And collapsing keeps the focus on that button, and reopening shows the same search and open rows
- And dragging the panel's left edge resizes it, from 288 px up to the widest open row plus 16 px and never below 288 px; the edge also takes the keyboard (Left widens, Right narrows, Home goes to the minimum, End to the maximum), and a double click fits the text, or returns to the minimum when already at the maximum
- And a wide panel leaves the canvas at least 256 px unless the panel is already at its 288 px minimum, without changing the saved width
- And a panel left wider than its open rows, by rows folded since, keeps its width when resized, while End and a double click fit the open rows
- And the collapsed state and the width are one setting for the whole app and survive a restart
- And a row shows a 1 px focus cue only while the user navigates with the keyboard, never after a click

**Scenario S13: Last output excerpt is redacted and capped**
- Given an agent whose final message contains a secret-shaped value and runs over several lines and more than 140 characters
- When the user views that agent's node details, on any supported provider
- Then the last-output excerpt shows the secret as redacted, on one line, at most 140 characters, rendered as plain text

**Scenario S14: Older CLI without the graph command**
- Given the app is paired with a CLI version that has no task graph command
- When the user opens the Canvas view
- Then the canvas shows a message that the installed CLI does not support the canvas and how to update, and the task board keeps working

**Scenario S15: Live updates while open**
- Given the canvas is open and an agent in that project starts or finishes
- When the board record changes
- Then the canvas reflects the change within a few seconds without the user reloading, and the user's current view (zoom, pan, selection, outline state) is kept

**Scenario S16: Full screen**
- Given the canvas is open
- When the user presses the toolbar's Full screen button
- Then the canvas with its outline and details panels covers the whole app window, the button reads "Exit full screen", and pressing it or Esc returns to the normal view; while it is on, what it covers cannot take focus, and it closes by itself when nothing is left to show; it does not use the system Fullscreen API, whose permission the app's session refuses
- And every entry into full screen shows the outline collapsed to its rail; it can be reopened and resized there, the collapsed state lasting only for that visit, and leaving (button, Esc or nothing left to show) brings back the saved one; a width changed in full screen is saved as usual
- And full screen also ends when the canvas stops being shown (Show on board, another view, section or tab), leaving nothing blocked

**Scenario S17: Ended and idle sessions stand out**
- Given a session that has ended and a session, with its main node, that is idle
- When the canvas renders them
- Then the ended session's frame has a green border and the word "Ended" with an icon, and the idle session's frame and its main node have an amber border and the words "Idle · waiting" with an icon, explaining that the session may need the user's answer to continue

**Scenario S18: Controls inside the canvas**
- Given the canvas is open
- When the user looks for the canvas controls
- Then they are a vertical toolbar of icon buttons in the canvas's top-left corner, each named for assistive technology and explained by a tooltip, and the collapse level is chosen from a menu
- And the toolbar has no Outline button, because the outline panel holds its own (S12)
- And a pressed button keeps the orange border and icon, and a button shows a 1 px focus cue only while the user navigates with the keyboard, never after a click

**Scenario S19: The work reads once, and the details lead with what matters**
- Given an agent whose task text starts with its own name, as in "software-architect: Architect plan for VHI-712"
- When the canvas shows its node and the user opens its details
- Then the node's header names the agent and its text reads only "Architect plan for VHI-712"; the details panel shows that text as its title, then Model and Tokens as badges, then Took, Started and Finished, before the remaining facts

**Scenario S20: Finished work leaves the canvas after the retention**
- Given the board's done retention (default 24 hours) and the toolbar's "Hide finished" toggle on, which it is by default (the same toggle hides the cleared sessions of S27)
- When a session ended longer ago than the retention and holds no open PR/MR, or a turn of a still-open session is not its latest, holds no open PR/MR, has no running or idle agent, and its last agent ended longer ago than the retention
- Then that session or turn is not drawn, the toggle's tooltip says how many are hidden, turning the toggle off draws them again, and when every session in the period is hidden the canvas says so and offers "Show finished sessions"; nothing is deleted

**Scenario S21: The outline carries the graph's visual identity and can be searched**
- Given sessions, turns and nodes with provider, status and role metadata
- When the outline is open
- Then its rows reuse the Canvas provider, status and role icons and tones, always pair color with an icon or word, and place a search field before the first session
- And a case-insensitive search matches the visible session, provider, command, prompt, agent, status and description text, preserves every matching row's ancestors and keyboard tree metadata, and reports an empty result without changing the saved collapsed state
- And hovering a session status, agent status, prompt origin, agent role or provider icon shows a tooltip that names what it means, in the app's language
- And the status icon of a running row spins, as on the canvas cards and in the details panel

**Scenario S22: Card timing stays on one line**
- Given a node whose model, mode, tokens, duration and findings compete for the fixed card width
- When the node renders a duration such as `6m 4s`
- Then tokens, duration and finding count neither wrap nor split, while the model and secondary mode text truncate first and remain available in the details or a tooltip

**Scenario S23: Findings are summarized without inventing their outcome**
- Given a review span whose report carries structured finding details
- When its details open
- Then findings are listed by canonical severity (`BLOCKING`, `SUGGESTION`, `NITPICK`, `QUESTION`) and explicit disposition (`open`, `resolved`, `deferred`, `not_done`), with blocking items first and concise title/location text
- And `resolved` requires an explicit re-review confirmation, `deferred` an explicit decision to do the work later, and `not_done` an explicit decision not to implement it
- And a count-only or malformed legacy result shows the count with `details unavailable`, never an inferred disposition

**Scenario S24: A turn identifies its prompt and origin**
- Given a turn whose provider capture exposes a user or model prompt
- When its frame and outline row render
- Then the command (when present), a bounded redacted prompt excerpt and a user/model origin icon identify it
- And an old trace or a source with no evidence uses origin `unknown` and retains a safe `Prompt` fallback

**Scenario S25: Outline starts collapsed, with expand all and collapse all**
- Given the canvas outline with sessions, turns and agents
- When the canvas opens
- Then every outline item with children starts collapsed
- And two icon-only buttons with tooltips ("Expand all", "Collapse all") open or close every item
- And a single item still opens and closes on its own
- And items arriving in a live update follow the last expand-all or collapse-all choice
- And selecting a node on the canvas shows its outline row with its ancestors open, while search still reveals matches

**Scenario S26: Models as a table**
- Given an agent whose usage spans one or more models
- When the user opens its details panel
- Then the models show as a table with one row per provider and model, and the columns Model, Calls, Tokens and List-rate
- And the rows are sorted by list-rate, with unknown prices last and no total row
- And unknown or partial prices read as such, never as $0
- And a CLI that predates grouping shows one row per usage segment

**Scenario S27: Clear idle and ended sessions**
- Given the canvas outline, with a "Clear idle and ended sessions" button after "Collapse all"
- When the user presses it
- Then every drawn session that is idle or ended, has no agent running and is not reported as active by the board leaves the outline and the graph, open PR/MR or not; sessions with something running stay
- And the button is disabled, and says why, when every drawn session is running
- And a session that becomes idle or ends later stays until the next press
- And a cleared session shows again by itself once it has newer activity (it runs again, an agent starts or ends, or a prompt is answered), and then stays until the next press; being closed or aging into ended is not activity, except the known limits in ADR-0063 (amendment 2026-12-25)
- And the press never hides activity that was not on screen
- And the toolbar's "Hide finished" toggle, turned off, shows cleared sessions again; a press turns the toggle on
- And when nothing is left the canvas says so, offers "Show hidden sessions" with the focus on it, and leaves full screen
- And the cleared sessions are kept per project across restarts; nothing is deleted and the board does not change

### Out of Scope
- Node actions (stop, re-run, open terminal, open worktree) — only the empty extension point ships
- Editing the board or trace from the canvas
- Cross-project canvases and sharing or exporting the canvas
- Separate artifact nodes for worktrees and PRs (shown as chips on the agent node)
- Review-to-PR and produced edges: schema 1 emits only `spawn` edges (`produced` and `reviewed` are reserved)

### Dependencies
- **Depends on**: `task-board.md`, `execution-trace.md`
- **Blocks**: none

### Amendment Log
- 2026-11-04 | software-architect | Created from the approved canvas-view plan | Spec for the MVP read-only canvas
- 2026-11-04 | backend-developer (canvas view) | Out of Scope names every non-`spawn` edge kind, not only review edges | Schema 1 emits `spawn` edges only
- 2026-11-04 | main conversation (/devteam:review) | Nodes carry `session_id`, `record_id`, `spawn_id`; a child session's PR chip and "Show on board" resolve against `record_id`; the main node shows the session's token total and an `idle` status; a frame or agent expanded by hand opens even where the collapse level folds it | /devteam:review findings (architect 1–2, code-reviewer 1–3, qa 1)
- 2026-11-05 | frontend-developer (canvas toolbar) | S7–S9 and S12 name the in-canvas toolbar; the outline opens by default on the right; added S16 (full screen), S17 (ended and idle session highlights) and S18 (vertical icon toolbar inside the canvas) | Canvas toolbar plan approved by the user
- 2026-11-05 | main conversation (canvas detail polish) | S16 covers the app window instead of the system full screen, which the session's permission policy refuses; added S19 (agent name not repeated in the node text, details panel order and badges) | User report: full screen did nothing; detail panel order requested by the user
- 2026-11-06 | main conversation (24-hour retention) | Added S20: ended sessions and finished turns older than the board's done retention are hidden, behind a toolbar toggle | User asked for finished tasks and sessions to be hidden after 24 hours on the board and the canvas
- 2026-12-02 | software-architect (Canvas readability) | Added S21-S24: searchable status-aware outline, single-line timing, structured finding dispositions and prompt identity | Approved Canvas readability plan
- 2026-12-02 | software-architect (project cost metrics) | Nodes, turns and sessions may carry additive list-price estimates, coverage and per-model detail; missing or legacy pricing remains distinct from zero | Approved `project-cost-metrics.md` S1-S3, S9-S11 and ADR-0087
- 2026-12-05 | software-architect (board and canvas UX polish) | S10 becomes a locked layout (no drag, no Reset layout, stored positions ignored); S11 and S15 drop dragged positions; added S25 (outline collapsed by default, expand/collapse all) and S26 (per-model table; the CLI groups model_costs and adds calls) | Approved plan-board-canvas-ux-polish.md (D2) and ADR-0063 amendment 2026-12-05
- 2026-12-25 | software-architect (canvas outline polish) | S12: the outline's button moves into the panel, which collapses to a 40 px rail, resizes from its left edge and keeps its state across restarts; S16: the same holds in full screen; S18: no Outline button in the toolbar; S12 and S18: the thick focus ring becomes a 1 px keyboard-only cue; S21: icon tooltips and a spinning running icon | Approved plan-canvas-outline-and-shell-polish.md and ADR-0124 amendment 2026-12-25
- 2026-12-25 | frontend-developer (canvas full screen outline) | S16: full screen always opens with the outline collapsed; toggles there are not saved, width changes are | Plan approved by the user
- 2026-12-25 | frontend-developer (canvas full screen exit) | S16: full screen ends when the canvas stops being shown | "Show on board" left the app inert; fix approved by the user
- 2026-12-25 | frontend-developer (canvas clear sessions) | Added S27: clear idle and ended sessions from the outline; S20: its toggle also hides them | Plan and scope change approved by the user
