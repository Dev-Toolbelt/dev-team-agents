# Plan — Canvas outline and app shell polish

**Status:** Approved (2026-12-25). Layout preview: `docs/design/previews/canvas-outline-and-shell.html`. Pressed toolbar buttons keep the orange border and icon; only the ring goes.

## Plan — Canvas outline and app shell polish

### Context
The user asked for a round of adjustments to the Canvas, the Board header, the notification bell and the sidebar header of the desktop app, with six annotated screenshots. All of it is renderer work under `app/`, plus one optional field in the app-local navigation state.

### Scope
**In scope:**
- Canvas: the focus ring, the outline toggle, a resizable outline, tooltips on the outline icons, the running spinner.
- Board and Canvas page heading without the project name.
- Breathing room for the notification bell.
- Sidebar header: toggle on the top row, larger logo, space below it.
- Strings in `en` and `pt-BR`, tests, `docs/specs/canvas-view.md`, an ADR-0124 amendment, `app/README.md`.

**Out of scope:**
- The shared `Button` focus style and focus rings outside the canvas toolbar and outline.
- Canvas node cards, the details panel, the board's session chips.
- The project name in the tab, the sidebar switcher, the project menu and the Preferences name field.
- The CLI, the store, and the modified files under `.dev-team-agents/`.

**Provider parity:** not applicable. No install, bind/sync, hook, render engine, agent, command or skill changes for `claude`, `opencode` or `codex`. The navigation state lives in the app's `settings.json` (ADR-0124 § 6).

### Findings

| Item | Evidence | Conclusion |
|---|---|---|
| Ring (images 1, 2) | `focus-visible:ring-[3px]` on the rows in `CanvasOutline.tsx` and in `components/ui/button.tsx`. Probe in the repo's Electron 44.5.1: after a click `:focus-visible` is false; pressing Shift, Escape or a letter turns it true on the clicked element; Meta alone does not | The thick ring is `:focus-visible`, lit by any later key press (the Shift of a macOS screenshot shortcut is enough). In image 2 the orange border and icon are also the pressed style (`PRESSED_CLASS`). Row 1 in image 1 has focus only: a session row is never "selected" |
| Outline toggle | `outlineOn` is `useState(true)` in `Canvas.tsx`. `useTabShortcuts.ts` holds only new, close and step tab | No shortcut and no saved state exist. Removing the toolbar button would leave no way back unless the panel keeps a visible strip |
| Spinner (image 3) | `OutlineIdentity` draws `Loader2` without an animation class. `CanvasNode.tsx` and `NodeDetail` add `animate-spin` for the `running` tone. The reduced-motion rules in `index.css` cover only the account screens | Missing class. Not a CSS scope or reduced-motion problem |
| Tooltips | Outline icons have `aria-label` only. The labels already exist in both languages | Wrap them in the existing `Hint` |
| Project name (image 4) | Of the nine project sections, only Board uses the name as its heading (`ProjectBoard.tsx`, `trail`); its Canvas view shows `name > Canvas`. Metrics, Library, Git, Docker, Plugins, Integrations, Credentials and Preferences already head with the section name | Two views change. `EditableProjectTitle` is not on the Board: renaming stays in the project menu beside the switcher and in Preferences. Nothing is lost |
| Headings | The one `h1` is the app name in `Sidebar.tsx`. Every screen heads with an `h2` from `PageLayout` | The Board keeps an `h2`: "Board" |
| Bell (image 5) | Strip padding is `px-2`; the badge sits at `-top-0.5 -right-0.5`, outside the button | The badge ends 6 px from the window edge |
| Sidebar header (image 6) | A 24 px spacer row for the macOS lights, then a row with the logo and the toggle | The toggle fits in the spacer row; the logo gains the toggle's column (168 to 204 px wide, about 21% larger) |

### Approach

1. **Ring.** A small hook, `usePointerFocus`, marks a container as pointer-driven on pointer down, and clears the mark on Tab, arrow keys, Home or End, or when focus leaves. While marked, rows and buttons of the outline and toolbar draw no ring. With keyboard navigation they draw a 1 px inset ring, the style `TabStrip` already uses. CSS alone cannot do this, because Shift after a click matches `:focus-visible`. Changing the shared `Button` was rejected: it would alter every screen.
2. **Outline toggle.** A new `CanvasOutlinePanel` owns the panel: a title row with "Outline" and the toggle at its right, then the search row, then the scrolling tree. The title and search rows do not scroll. Collapsed, the panel is a 40 px rail in the same place holding the same button, so focus stays on it and the outline can always be reopened, in full screen too. The tree stays mounted but `hidden`, so the search and the open rows survive.
3. **Resize.** The panel's left edge holds a focusable `role="separator"` with an 8 px hit area and `cursor-col-resize`. The outline is on the right, so dragging left widens it and dragging right narrows it.
   - Minimum: 288 px, today's width.
   - Maximum: the widest rendered row's natural width (text start + `scrollWidth` + row padding), plus the panel's borders and scrollbar, plus 16 px. Reading the row's natural width, not its current box, keeps the maximum from growing on each drag. It is measured when a drag or key resize starts, over the rows open at that moment, collapsed children excluded. Folding rows later does not shrink the panel.
   - Cap: a CSS `max-width` leaves the canvas at least 256 px beside the outline, the details panel and the gaps, and never goes below the minimum. A saved wide panel therefore fits a smaller window without being overwritten.
   - Pointer capture on the separator, so a drag survives leaving it. Release, `pointercancel` and `lostpointercapture` end the drag. The width is written once, at the end.
   - Keyboard: Left widens and Right narrows by 16 px, Home goes to the minimum, End to the maximum, with `aria-valuemin`, `aria-valuemax`, `aria-valuenow` and `aria-controls`. Double click fits the text; at the maximum it returns to the minimum.
4. **Saved state.** `NavigationState` gains an optional `outline?: { collapsed?: true; width?: number }`, one value for the whole app, absent at the defaults. ADR-0124 § 6 makes this the home of app-local view state; ADR-0063 dropped the canvas's `localStorage`. `normalizeNavigationState` drops a non-finite width, clamps it to 288–2000 and rounds it. The canvas reads it through `useWorkspaceOptional`, with local state when there is no workspace.
5. **Tooltips.** `Hint` on every icon that states something: session status, agent status, prompt origin, agent role and provider. An idle session shows the existing longer explanation (`board.group.idleHint`). Triggers are `span role="img"` with the current label, and are not tab stops.
6. **Spinner.** `animate-spin` when the tone is `running`, the same rule as the canvas cards and the details panel.
7. **Heading.** Board heads with `nav.section.board`; Canvas shows `Board > Canvas`, whose first crumb still returns to the Board. `app_page_header` asks for a page heading, and this is what the other eight sections do. The `name` prop of `ProjectBoard` goes away.
8. **Bell.** The badge moves inside the button's box and the bell gets a 12 px right margin, for about 20 px to the window edge.
9. **Sidebar header.** Expanded: a top row with the toggle at the right, vertically centered on the macOS lights, then the logo at full width with 12 px below it. The same row is drawn on Windows and Linux, without lights, so the layout is one. Collapsed: unchanged, since the lights are wider than the 64 px sidebar; the symbol button below them expands it. The toggle stays one DOM element in both states, inside `no-drag`.

### Steps
Paths are under `app/` unless they start with `docs/`.

| # | Action | Files / Areas Affected | Complexity | Par. |
|---|---|---|---|---|
| 1 | Amend S12, S16, S18 and S21 (toggle in the panel, rail, resize, tooltips, spinner) with an Amendment Log row; amend ADR-0124 (saved outline state, sidebar header row) | `docs/specs/canvas-view.md`, `docs/development/adrs/0124-*.md` | Low | --- |
| 2 | Add `outline` to the navigation state, its normalization, the model function and the workspace setter, with tests | `src/shared/navigationState.ts`, `src/renderer/navigation/workspaceTabs.ts`, `src/renderer/navigation/WorkspaceProvider.tsx`, `test/navigationState.test.ts`, `test/navigationIpc.test.ts`, `test/workspaceTabs.test.ts` | Low | A |
| 3 | Sidebar header and bell spacing, with tests | `src/renderer/navigation/Sidebar.tsx`, `src/renderer/navigation/TabStrip.tsx`, `src/renderer/NotificationBell.tsx`, `test/renderer/sidebar.test.tsx`, `test/renderer/tabStrip.test.tsx` | Low | A |
| 4 | Board and Canvas heading; drop the `name` prop and update the tests that wait for the `storefront` heading | `src/renderer/screens/ProjectBoard.tsx`, `src/renderer/navigation/WorkspaceTab.tsx`, `test/renderer/boardHost.tsx`, `test/renderer/{board,boardNavigation,boardRound2,boardLinks,boardCards,projectBoard}.test.tsx`, `test/i18n/boardArea.test.tsx` (line 111) | Low | A |
| 5 | Canvas: `usePointerFocus`, `CanvasOutlinePanel`, resize, tooltips, spinner; remove the toolbar's Outline button; strings (`board.outline.*` added, `board.toolbar.outline`, `board.toolbar.outlineHint` and `board.heading` removed) | `src/renderer/usePointerFocus.ts` (new), `src/renderer/screens/CanvasOutlinePanel.tsx` (new), `src/renderer/screens/{Canvas,CanvasOutline,CanvasToolbar}.tsx`, `src/shared/i18n/board.ts` | Medium | --- |
| 6 | Canvas tests (list below), the canvas section of the app README, which also still describes dragged positions and Reset layout, and a changelog entry under Unreleased | `test/renderer/canvas.test.tsx`, `test/renderer/canvasOutlinePanel.test.tsx` (new), `test/renderer/workspacePersistence.test.tsx`, `test/i18n/boardArea.test.tsx`, `README.md`, `CHANGELOG.md` (repository root) | Medium | --- |
| 7 | Run the checks below, then check the running app by eye: light and dark, macOS lights, collapsed sidebar, 1024 px window with outline and details open, full screen | `app/` | Low | --- |
| 8 | **Scoped review:** `frontend-reviewer` through `code-reviewer`, `software-architect` (ADR-0124 amendment) and `qa-specialist` (canvas-view spec), in parallel, on this change's hunks only; apply in-scope BLOCKING and SUGGESTION findings; at most one re-review of the fixed hunks | the diff since the approval baseline | Medium | --- |

Complexity scale: Low = routine change | Medium = multiple touch points | High = architectural impact
Par. column: steps sharing the same letter (A, B, C) can be sent as simultaneous agent prompts in a single message after approval. Use "---" for steps that must wait for the previous one to complete.

### Tests

**Will break, and is updated:**
- `canvas.test.tsx`: S18 button list, S18 tooltip list, S12 "opens the outline by default … and toggles it".
- `boardArea.test.tsx`: the wait for the `storefront` heading, and `Outline` in the English toolbar list.
- `board`, `boardRound2`, `boardLinks`, `boardCards`, `boardNavigation`, `projectBoard`: the heading and crumb names.

**To add:**
- Ring: absent after a click followed by Shift; present after an arrow key; present when Tab enters after a click elsewhere.
- Outline: no toolbar button; collapse leaves a rail and keeps focus; reopening keeps the search and the open rows; works in full screen.
- Resize: drag left widens; both limits hold; repeated drags do not raise the maximum; arrows, Home, End and double click; one write per drag; `pointercancel` ends it. jsdom has no layout and no pointer capture, so row sizes and `setPointerCapture` are stubbed.
- Navigation state: old state without `outline`, a bad width, a round trip.
- Tooltips by status, and `animate-spin` only on running rows.
- Sidebar: the toggle precedes the logo and is the same element after collapsing.

**Commands, from `app/`:**

```bash
npm run typecheck
npm run lint
npx vitest run test/navigationState.test.ts test/navigationIpc.test.ts test/workspaceTabs.test.ts test/settings.test.ts test/preloadBridge.test.ts
npx vitest run test/renderer/sidebar.test.tsx test/renderer/sidebarBoard.test.tsx test/renderer/tabStrip.test.tsx test/renderer/notificationBell.test.tsx test/renderer/workspace.test.tsx test/renderer/workspacePersistence.test.tsx
npx vitest run test/renderer/board.test.tsx test/renderer/boardNavigation.test.tsx test/renderer/boardRound2.test.tsx test/renderer/boardLinks.test.tsx test/renderer/boardCards.test.tsx test/renderer/projectBoard.test.tsx
npx vitest run test/renderer/canvas.test.tsx test/renderer/canvasOutlinePanel.test.tsx test/i18n/boardArea.test.tsx test/i18n/completeness.test.ts test/i18n/untranslatedText.test.ts
```

### Risks & Dependencies
- **Risk:** timing failures hide real ones. Before any change, two runs on a machine at load 80–260 gave 3 and then 2 failures; the second pair was `sidebarBoard` ("counts a change of workspace tab") and `workspacePersistence` ("brings back the tabs"). — **Mitigation:** record a baseline on an idle machine before step 2, and rerun a failing file alone before treating it as a regression.
- **Risk:** hundreds of open rows each mount two or three tooltips. — **Mitigation:** content mounts only when open; check *Expand all* on a large project in step 7. If it lags, share one tooltip provider across the tree.
- **Risk:** jsdom cannot prove the measured maximum or the alignment with the macOS lights. — **Mitigation:** the visual check in step 7.
- **Depends on:** step 2 before step 5 (saved width); step 4 before step 5 (`board.heading` is removed once unused).
- **Assumption:** one outline width for the whole app is enough, not one per project or tab.

### Definition of Done
- [ ] **Ring:** clicking a row or a toolbar button, then pressing any non-navigation key, shows no ring; Tab and arrows show a 1 px cue
- [ ] **Toggle:** the left toolbar has no Outline button; the outline collapses to a rail and reopens from it, also in full screen and after a restart
- [ ] **Resize:** the left edge shows the resize cursor; dragging changes the width between 288 px and the width at which every open row is readable with a small margin; keyboard works; the width survives a restart
- [ ] **Tooltips:** each icon of an outline row names what it means on hover, in both languages
- [ ] **Spinner:** running rows spin in the outline as on the cards
- [ ] **Heading:** no page heading inside a project tab shows the project name; Board heads with "Board", Canvas with "Board > Canvas"; renaming still works from the project menu and Preferences
- [ ] **Bell:** the badge and the icon keep clear space from the window's top and right edges
- [ ] **Sidebar:** the toggle is on the top row at the right, level with the macOS lights; the logo fills the width in proportion, with space below; the collapsed state is unchanged
- [ ] Linter and type-checker pass
- [ ] Scoped tests pass
- [ ] Spec, ADR-0124 and `app/README.md` updated
- [ ] Scoped review returned and its fixes landed

---
Awaiting your approval before proceeding.
Reply "approved" to execute or provide feedback to adjust.

After approving: steps that share the same Par. group letter can be sent as simultaneous agent prompts in a single message to run them in parallel and reduce total execution time.
