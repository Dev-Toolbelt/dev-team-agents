# ADR-0124: The desktop app navigates by project workspace tabs with a persistent sidebar

**Date:** 2026-12-24
**Status:** Accepted
**Deciders:** dev-team-agents maintainers
**Relates to:** [ADR-0015](0015-the-desktop-app-s-stack-and-its-operating-rules-as-a-cli-client.md) (the app is a CLI client), [ADR-0016](0016-the-project-display-name-is-app-local-and-never-reaches-the-cli.md) and [ADR-0021](0021-project-folders-are-an-app-local-tree-capped-by-a-depth-limit.md) (app-local project records), [ADR-0014](0014-store-schemas-as-the-normative-write-gate-and-the-json-contract-deprecation-policy.md) (JSON contract), [ADR-0063](0063-the-canvas-view-reads-a-cli-derived-task-graph-rendered-with-react-flow-and-a-deterministic-own-layout.md) (Board and Canvas), [ADR-0078](0078-notification-titles-and-click-actions-are-chosen-by-the-desktop-app-from-the-notification-code.md) (notification clicks), [ADR-0090](0090-the-desktop-app-translates-its-interface-through-a-typed-in-repo-catalog-and-an.md) (interface text)
**Applies to:** `app/src/renderer/App.tsx`, `app/src/renderer/navigation/*`, `app/src/renderer/runs/**`, `app/src/renderer/screens/ProjectDockerEnvironment.tsx`, `app/src/renderer/PageLayout.tsx`, `app/src/renderer/screens/Canvas.tsx`, `app/src/renderer/screens/CanvasOutlinePanel.tsx`, `app/src/shared/navigationState.ts`, `app/src/shared/projectIcons.ts`, `app/src/main/projectIcon*.ts`, `app/src/main/navigationIpc.ts`

Plan: [`plan-app-navigation-workspace-tabs.md`](../plan-app-navigation-workspace-tabs.md).

## Context

The app has four navigation mechanisms today: a hamburger menu, a top segmented bar, a second
segmented bar inside a project, and a browser-like strip that exists only on the Board. The Board
hides the top bar and the footer, so it needs its own way back and a floating copy of the runs
indicator. A person working on one project crosses all four, and can keep only one project open
outside the Board.

The maintainer chose the "project workspace" model and approved a clickable prototype of it. The
prototype settles layout and behavior. This ADR records the structural choices behind it.

Forces:

- Screens hold drafts and live feeds, so today's shell hides them instead of unmounting them.
- Several tabs may show the same project. Many screens use fixed DOM ids (`pref-<key>`,
  `trend-from`, `board-period`). With two of them mounted, a label in one tab would act on the
  hidden control of the other.
- Each project screen spawns CLI processes when it first loads.
- The app may not write to the store except through CLI commands, and the CLI's `--json` output is
  a public API.

## Decision

1. **A tab is a workspace, not a project.** Each tab has its own id and holds `projectId`, `section`
   and `boardView`. The same project may be open in several tabs. The first tab is fixed and holds
   the All projects scope. The model is a pure module that replaces `boardTabs.ts`, and there is one
   strip in the app.
2. **The sidebar shows the sections of the tab on show.** One typed table defines every section:
   scope, icon, text key and order. The sidebar, the tab label and the persisted state all read it.
   Runs, Settings and Account belong to both scopes. No screen hides the sidebar, the strip or the
   footer. First run, loading and "no CLI" show none of the navigation, as today.
   Amended 2026-12-24: showing the Board collapses the sidebar for that visit, and leaving restores
   the previous state. Neither that collapse nor a toggle made on the Board is saved.
3. **Visited sections stay mounted, and nothing else is.** A section mounts on its first visit and
   lives until its tab closes or changes project. A hidden section does no work, through the `active`
   flag screens already take. Settings, Account, Catalog and Global Skills mount only while shown,
   as today. Ids in a kept-mounted screen are scoped to its tab.
4. **Leaving is safe, closing asks.** Changing tab or section loses nothing. Closing a tab, or
   changing its project, asks first when it holds unsaved edits or a running action, with the dialog
   the project screen already has.
5. **A tab outlives everything except its project.** When a successful project list no longer has the
   project, its tabs close and a message says so. A failed list closes nothing. A bound project whose
   folder is missing keeps its tab.
6. **Icon and navigation state are app-local.** `settings.json` gains `projectIcons` (a palette key
   per project, drawn at random once by the main process) and `navigation` (tabs, tab on show,
   sidebar state). An uploaded image is re-encoded by the main process to a 128 px PNG in
   `<userData>/project-icons/<project_id>.png` and reaches the renderer as a `data:` URL, so the
   content security policy stays as it is. This applies ADR-0016 and ADR-0021: no CLI flag, no
   `project.json` key, no `--json` field.
7. **One page header and one style per navigation level.** Every screen body uses `PageLayout`.
   Workspaces use the strip, sections inside a page use line tabs, and two views of the same data
   use a segmented switch. A back arrow appears only on a detail screen.
8. **The strip follows the ARIA tabs pattern with manual activation.** Arrow keys move focus, Enter
   or Space opens the tab. Automatic activation would start CLI processes for every tab passed over.
   The sidebar is a `nav` of buttons with `aria-current`, not a tab list.

## Amendments

**Amended 2026-12-24 (section tabs and the tab menu).** This amendment replaces parts of decisions 1
to 4:

- Every newly opened project tab, and a tab that changes project, lands on Metrics. Showing an open
  tab and restoring keep the section.
- Integrations, Plugins, Catalog, Global Skills, Runs, Settings and Account are no longer sections of
  the All projects tab or of a project tab. Each opens in its own tab, at most one per section, with
  a fixed id (`section-<id>`). All projects shows only Projects, and the saved state drops
  `allProjectsSection`. Reading an older state turns the section on show into its tab and moves a
  project tab saved on Runs, Settings or Account to Metrics. One Runs tab holds the run detail; a
  visit from a project tab filters the history by that project.
- A project tab has a context menu (new tab beside, reload, duplicate, pin, close others, close).
  Pinned tabs sit first, are saved, and close only from the menu.
- Reload remounts the sections of a tab. Reload and Close others ask under the same conditions as
  close. Section tabs with unsaved edits or running actions ask too.
- A dismissal of the Docker warnings is held in memory while a tab of the project is open. It ends
  when the warning list changes.

**Amended 2026-12-25 (canvas outline state and the sidebar header).** This amendment adds to
decisions 2 and 6. Plan:
[`plan-canvas-outline-and-shell-polish.md`](../plan-canvas-outline-and-shell-polish.md).

- `navigation` gains an optional `outline?: { collapsed?: true; width?: number }`, the state of the
  Canvas outline panel. It is one value for the whole app, not one per project or tab, and it is
  absent at the defaults (open, 288 px). Reading drops a width that is not a finite number, and
  rounds and clamps the rest to 288–2000 px. A saved state without the field stays valid. A window
  too narrow for the saved width shows a narrower panel and does not overwrite it. In the canvas's
  full screen the panel starts collapsed on every entry, and leaving restores the saved state.
  Neither that collapse nor a toggle made there is saved; a width change is.
- The expanded sidebar starts with a header row that holds the collapse button at its right, and the
  logo sits below it at full width. On macOS the row is level with the window buttons. Windows and
  Linux draw the same row without them, so the layout is the same on every platform. The collapsed
  sidebar is unchanged.

**Amended 2026-12-25 (cleared canvas sessions).** `navigation` gains an optional
`clearedSessions?: Record<projectId, Record<sessionId, number>>`: the activity moment (epoch seconds)
on screen when the session was cleared. It is per session because one moment per project would let the
newest cleared session hide another's activity that was not yet drawn. Older state stays valid;
malformed entries are dropped; the last written 100 projects and 500 sessions per project are kept.
The cost is about 60 bytes per session, about 3 MB at the cap, rewritten with each navigation save.

**Amended 2026-12-30 (intake and run tabs).** This amendment replaces the sentence "One Runs tab
holds the run detail" of the first 2026-12-24 amendment.

- A tool's intake, the Static site intake and every run open in a tab of their own: one intake tab
  per tool and one tab per run. Opening one that is already open shows its tab. The Runs tab always
  shows the list.
- Starting turns the intake's tab into the run's tab, in place. A run queued for a busy project
  closes the intake's tab, returns to where it was opened from and shows the queue card.
- These tabs are held in memory only: the saved `navigation` never carries them, and a saved active
  tab that was one of them falls back to All projects. The persisted format is unchanged.
- They count in the tab limit with the project tabs, move and close like section tabs, and have no
  context menu (no pin, duplicate or reload).
- They have no way back of their own: closing the tab is the way out, and it never stops a run.
  **Minimize** closes the run's tab, returns to where the run was opened from and opens the run panel.
- Closing an intake tab that holds files, options or answers, or whose check or start is in flight,
  asks first; closing discards the intake. **Run again** reaching an open intake that holds work asks
  before filling it again.
- A run's tab shows the run's label, the tool's icon and a status icon, with the status also in the
  accessible name.
- Known limits, accepted for now: **Run again** is dropped without a message when another question is
  open, and at the tab limit (50) it is dropped with only the limit message; a run folder from an
  older run is not repaired, so a new run is the way out.

## Alternatives Considered

| Alternative | Why rejected |
|---|---|
| Keep the shell and only restyle the top bar and the menu | Leaves four mechanisms, and still one open project outside the Board |
| One tab per project, as the Board does today | Simpler and with no duplicate-id problem, but the approved behavior includes Board and Git of one project side by side in the strip |
| A native view or window per tab | Full isolation, at the cost of one renderer process per tab, state shared over IPC, and a second security surface |
| A router library | The app has no addressable URLs. The state is a list of tabs with a section each, which a small pure module covers without a dependency |
| Unmount hidden tabs and rebuild them on return | Less memory, but loses drafts and filters and spawns the CLI again on every switch |
| Icon in `project.json` or in a store record written by the CLI | Shared with teammates, but it adds a CLI command, a schema change and a public field for a label no agent reads. Promoting it later is additive (ADR-0014) and needs its own ADR |
| Color derived from the project id | No storage, but the approved behavior is a random color kept. It remains the fallback when `settings.json` cannot be written |

## Consequences

**Positive**

- One navigation mechanism, and any section of any project is one click from its tab.
- The notification rule "wait until the open settings are closed" goes away: the click opens or
  focuses a tab and the drafts stay where they are.
- No CLI, store or provider change.

**Negative**

- The cross-project Board overview disappears. Runs is the remaining cross-project activity view.
- The sidebar takes 224 px, so at the 1024 px minimum width content gets about 800 px. Rules based on
  the window width must become container-based where a layout breaks.
- Memory grows with the number of visited sections.
- Colors and images stay on one machine and in one client, with the limits ADR-0016 records.

**Risks**

| Risk | Mitigation |
|---|---|
| Two tabs of one project edit the same preferences | A save makes the other tabs of that project reload, and their drafts stay |
| Restoring many tabs starts many CLI processes | Only the tab on show mounts at start-up. The others mount on first visit |
| A crafted image reaches the decoder | PNG and JPEG headers only, with byte and pixel limits checked before decoding, in the main process, as the account avatar does |

## Provider parity

No provider-facing behavior changes: bind, sync, installers, render engine, hooks, agents, commands
and skills are untouched, for `claude`, `opencode` and `codex` alike.
