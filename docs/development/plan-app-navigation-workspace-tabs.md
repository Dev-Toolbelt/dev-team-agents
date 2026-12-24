# Plan: app navigation with project workspace tabs

**Status:** approved (2026-12-24)
**Date:** 2026-12-24
**Decision record:** [ADR-0124](adrs/0124-the-desktop-app-navigates-by-project-workspace-tabs-with-a-persistent-sidebar.md) (Accepted)
**Layout reference:** the approved Model B prototype, <https://claude.ai/artifact/2GELPqhfMM4ZV7yBMPgtAb>. It fixes layout and behavior. Its data and secondary screens are placeholders, and its code is not reused.

## Plan — App navigation with project workspace tabs

### Context

The app mixes a hamburger menu, a top tab bar, a tab bar inside the project and a tab strip that exists only on the Board. The user approved a prototype that replaces them with a persistent sidebar and one strip of project tabs.

### Scope

**In scope:**

- Sidebar with project switcher, collapsible to icons, for the All projects and project scopes
- Top strip: fixed All projects tab, project tabs, "+", bell
- Project icon: color, initials, uploaded image
- One page header on every screen, one style per navigation level, footer on every screen
- Persistence, keyboard, accessibility, English and Brazilian Portuguese text
- The specs, docs and reuse rules that describe the old navigation

**Out of scope:**

- Content of existing screens, beyond the header each one gets
- A cross-project Board. Its overview is removed, as the user accepted
- CLI, store, `--json` output, installers, hooks, agents, commands and skills
- Version bump and release

**Providers:** nothing provider-facing changes for `claude`, `opencode` or `codex`. The PR parity checkbox is marked "not provider-facing".

### Approach

Build the parts beside the current shell, then swap the shell in one step, so the app works after every slice. The project screen becomes a set of sections hosted by a tab, and the Board becomes one of them. Swapping screen by screen was rejected because two navigation systems would have to share focus, drafts and run links for the duration.

### Settled behavior

These points were not in the prototype and follow from existing decisions or code, so they are not questions. Approving the plan accepts them.

| Point | Behavior | Source |
|---|---|---|
| Icon storage | App-local: color in `settings.json`, image in the app's data folder. Not shared with teammates. Kept after an unbind, so binding again restores it | ADR-0016, ADR-0021 |
| Image upload | PNG or JPEG, up to 1 MB. Click opens the native picker in the main process; a dropped file is sent as bytes. Cropped to a square of 128 px | `accountAvatar.ts` limits and checks |
| Initials | First letters of the first two words (`my-app` is MA), otherwise the first two letters (`nuvicms` is NU) | Prototype |
| Unsaved edits | Changing tab or section keeps them. Closing the tab or changing its project asks first. A dot marks a tab with unsaved edits | Current leave dialog |
| Unbound project | Its tabs close with a message; if one was on show, All projects opens. A failed project list closes nothing. A bound project with a missing folder keeps its tab | Board tab rule today |
| Closing the tab on show | Opens the right neighbor, else the left, else All projects | `boardTabs.ts` |
| Keys inside the strip | Arrows, Home and End move focus; Enter or Space opens; Delete and middle click close; Ctrl/Cmd+Shift+arrows reorder | `BoardTabs.tsx`, with manual activation |
| Switcher | In a project tab it changes that tab's project and keeps the section. In All projects it focuses the project's tab or opens one. "All projects" focuses the first tab | Prototype |
| New tab | Opens on Board, as in the prototype | Prototype |
| Notification click | Focuses the project's tab in its current section, or opens one. A health-check click opens the project's tab with the project menu open on Health check | ADR-0078 |
| Runs in a project tab | The project filter starts on that project and can be cleared. A run detail belongs to the tab that opened it | Prototype |
| Library | Always in the menu; an empty project shows an empty state instead of hiding the item | Approved menu |
| Footer on Board | Shown, so the floating runs pill is removed. Costs about 30 px of Board height | **Assumption** from the prototype's default |
| First run, loading, no CLI, sign-in | No sidebar and no strip, as today | Current shell |

### Steps

Paths are relative to `app/`, except in steps 15 and 17. `R` is `src/renderer`, `N` is `src/renderer/navigation`. Each step carries its own tests and ends with `npm run typecheck`, `npm run lint` and the named test files passing. Agent: `frontend-developer` for all steps, except step 2 (`backend-developer`, Electron main process) and step 15 (`technical-writer`).

| # | Action | Files / Areas Affected | Complexity | Par. |
|---|---|---|---|---|
| 1 | **Shared contract.** Section ids, the `navigation` shape with a forgiving reader and a tab limit, the icon palette, `projectInitials`, and the bridge calls `projectIcons`, `chooseProjectIcon`, `setProjectIcon`, `removeProjectIcon`, `navigationState`, `saveNavigationState`. Reuses the pattern of `src/shared/projectFolders.ts`. Tests: `navigationState.test.ts`, `projectIcons.test.ts` (white text at 4.5:1 on every color), `preloadBridge.test.ts` | `src/shared/navigationState.ts`, `src/shared/projectIcons.ts`, `src/shared/api.ts`, `src/preload/index.ts`, `test/renderer/support.ts` | Medium | --- |
| 2 | **Main process.** New `settings.json` fields through `writeSettings`; colors assigned inside the write chain so two reads cannot draw twice; image picker, checks and re-encoding. Reuses `imageDimensions`, the crop and limits of `accountAvatar.ts`, `replaceFile` (extended to bytes) and `trustedHandler`. Project ids are checked against the registry, as `renameProject` does. Tests: `settings.test.ts`, `projectIconIpc.test.ts`, `navigationIpc.test.ts`, `replaceFile.test.ts` | `src/main/settings.ts`, `src/main/projectIcons.ts`, `src/main/projectIconIpc.ts`, `src/main/navigationIpc.ts`, `src/main/accountAvatar.ts`, `src/main/index.ts`, `src/cli/replaceFile.ts`, `src/shared/i18n/dialog.ts` | Medium | A |
| 3 | **Tab model and text.** Pure `workspaceTabs.ts`: open, open or focus, retarget, set section, close, move, prune. Extends the logic of `boardTabs.ts` to tabs with their own ids. `sections.ts` with scope, `lucide-react` icon and text key. `tabScope.tsx` for scoped ids. All new text in `navigation.ts`, English and Portuguese. Tests: `workspaceTabs.test.ts`, `test/i18n/completeness.test.ts` | `N/workspaceTabs.ts`, `N/sections.ts`, `N/tabScope.tsx`, `src/shared/i18n/navigation.ts`, `src/shared/i18n/index.ts`, `src/shared/i18n/GLOSSARY.md` | Medium | A |
| 4 | **Page header, global and run screens.** `PageLayout` gains a heading ref and an optional title slot; these screens adopt it and drop their own headers. Catalog and Autopilot tabs use the existing `line` variant of `TabsList`. Tests: `pageLayout.test.tsx` (new), `globalPlugins.test.tsx`, `autopilotReadiness.test.tsx`, `test/i18n/catalogArea.test.tsx`, `runsHistory.test.tsx`, `newProjectIntake.test.tsx`, `newProjectRun.test.tsx`, `newProjectResume.test.tsx`, `toolsFlow.test.tsx` | `R/PageLayout.tsx`, `R/screens/{Catalog,Skills,Settings,Integrations,GlobalPlugins}.tsx`, `R/settings/AutopilotReadiness.tsx`, `R/runs/{RunsScreen,RunDetailHost}.tsx`, `R/newProject/{IntakeScreen,ResumePicker,RunScreen}.tsx`, `R/tools/ToolIntakeScreen.tsx` | Medium | A |
| 5 | **Project directory and icon.** One provider owns the project list, names and icons, moved out of `Projects.tsx`; it still feeds `publishDirectory`. `ProjectIcon` appears in the Projects table, which moves to `PageLayout`. `ProjectIconField` (click, drop, remove) is built and tested, not placed yet. Tests: `projectsDirectory.test.tsx`, `projectIcon.test.tsx`, `projects.test.tsx` | `N/{ProjectsDirectory,ProjectIcon,ProjectIconField}.tsx`, `R/screens/{Projects,ProjectRow,ProjectList}.tsx` | High | B |
| 6 | **Split the project screen.** The preferences form moves to `ProjectPreferences`. `ProjectWorkspace` hosts the sections and counts unsaved edits and running actions. `ProjectSettings` stays as a thin wrapper with today's tabs, so behavior does not change. Tests: `projectSettings.test.tsx`, `projectPlugins.test.tsx`, `projectCredentials.test.tsx`, `projectLibrary.test.tsx`, `updateAndHealthCheck.test.tsx`, `projectGitSettings.test.tsx` pass unchanged | `R/screens/{ProjectSettings,ProjectPreferences,ProjectWorkspace}.tsx` | High | B |
| 7 | **Board for one project.** One feed subscription in a provider. `ProjectBoard` takes a project and a view, uses `PageLayout`, puts the Board/Canvas switch in the header and shows an empty state for a project with no tasks. The switch becomes a shared `SegmentedControl`, taken from `ModeToggle`. `Board.tsx` keeps the overview and composes `ProjectBoard`. Tests: `projectBoard.test.tsx` (new), `board.test.tsx`, `boardRound2.test.tsx`, `boardCards.test.tsx`, `boardLinks.test.tsx`, `boardNavigation.test.tsx`, `canvas.test.tsx` | `R/screens/{Board,ProjectBoard}.tsx`, `R/boardFeed.tsx`, `R/SegmentedControl.tsx`, `src/shared/i18n/board.ts` | High | B |
| 8 | **Section headers and scoped ids.** Metrics, Library, Git, Docker, Plugins, Integrations and Credentials get `PageLayout`, and their fixed ids go through `tabScope`. Test: `sectionIds.test.tsx` mounts two instances of each section for one project and finds no repeated id | `R/screens/{ProjectMetrics,ProjectRunOutputs,ProjectGit,ProjectDockerEnvironment,ProjectPlugins,ProjectIntegrations}.tsx`, `R/docker/*`, `R/git/*`, `R/credentials/*`, `R/plugins/{ActionRow,ConfigField}.tsx` | Medium | C |
| 9 | **Shell parts, not mounted yet.** `TabStrip` grows from `BoardTabs` (drag, keys, middle click) and adds overflow scrolling, "+" and the bell outside the scroller. `ProjectPicker` is one searchable list for the switcher and "+". `Sidebar` covers expanded and icon-only, with `Hint` tooltips. `StatusBar` is written from the one in `App.tsx`. Reuses `Popover`, `Hint`, `NotificationBell` and `disambiguatedNames`. Tests: `tabStrip.test.tsx`, `projectPicker.test.tsx`, `sidebar.test.tsx` | `N/{TabStrip,ProjectPicker,ProjectSwitcher,Sidebar,StatusBar}.tsx` | High | C |
| 10 | **Run links by place.** The runs provider replaces its tab string with a place (tab id and section) for "back", Minimize, intake return and Library links. A detail belongs to one tab. The history accepts a starting project. `App.tsx` and `Projects.tsx` get only a small adapter. Tests: `runsSurface.test.tsx`, `runsHistory.test.tsx`, `runsReviewFixes.test.tsx`, `toolsFlow.test.tsx`, `toolsApp.test.tsx` | `R/runs/*`, `R/App.tsx` (provider call only), `R/screens/Projects.tsx` (intake return only) | High | C |
| 11 | **Project menu.** A menu beside the project name in the sidebar switcher, reachable in both sidebar widths, with path, bind mode, harness version, Rename, Health check, Pin and Unbind. Reuses `Popover`, `EditableProjectTitle`, `ProjectPath`, `HealthCheckButton`, `PinDialog` and `UnbindDialog`. The icon field sits at the top of Preferences, and the form's ids go through `tabScope`. Step 9 leaves the menu slot in `ProjectSwitcher`. Tests: `projectMenu.test.tsx` (new), `editableProjectTitle.test.tsx`, `projectSettings.test.tsx` | `N/ProjectMenu.tsx`, `R/screens/{ProjectPreferences,EditableProjectTitle,ProjectSettings}.tsx`, `src/shared/i18n/projects.ts` | Medium | C |
| 12 | **Swap the shell.** `WorkspaceProvider` holds the tabs in memory; `WorkspaceTab` mounts sections on first visit; `App.tsx` renders sidebar, strip, page and footer. macOS window buttons get a clear area in both sidebar widths, and empty strip space drags the window. Close and retarget guards, closing tabs of unbound projects, notification routing, Account as a section, and reload of sibling tabs after a save. Deletes `NavMenu`, `BoardTabs`, `boardTabs`, `Board` (overview), `ProjectSettings`, `ProfilePage`, `AccountMenu`, the floating pill and their text keys. Tests: `workspace.test.tsx` (new), plus every test that imports a deleted module or `App`: `app`, `account`, `accountAvatar`, `accountRedesign`, `appLanguageSetting`, `appLanguageEnabledDefault`, `onboarding`, `projects`, the project-screen and Board files of steps 6 and 7, `test/i18n/{shell,board,projects,preferences,onboarding}Area` | `R/App.tsx`, `N/{WorkspaceProvider,WorkspaceTab}.tsx`, `R/screens/{Projects,ProjectWorkspace}.tsx`, `R/runs/RunSurface.tsx`, `R/account/{Profile,IdentityHeader}.tsx`, `src/shared/i18n/shell.ts`, `R/index.css`, deletions | High | --- |
| 13 | **Restore after a restart.** Save tabs, tab on show and sidebar state, debounced; restore on start with only the tab on show mounted; drop unknown projects once the list answers. Test: `workspacePersistence.test.tsx` | `N/WorkspaceProvider.tsx` | Medium | D |
| 14 | **App shortcuts.** New tab, close tab, next and previous tab. Removes the menu accelerator that closes the window with Ctrl+W on Windows and Linux. Tests: `tabShortcuts.test.tsx`, `test/i18n/nativeMenus.test.ts` | `N/useTabShortcuts.ts`, `R/App.tsx`, `src/main/menuTemplates.ts` | Medium | D |
| 15 | **Docs and specs.** App README; scenario S27 of `app-run-center.md`; tabs and overview in `task-board.md`; section 4.3 of the run center design. In `reuse-guidelines.md`, update `app_drilldown_back` and add rows for the page header, the project icon and the section table | `app/README.md`, `docs/specs/{app-run-center,task-board}.md`, `docs/design/app-run-center.md`, `docs/development/reuse-guidelines.md` | Low | D |
| 16 | **Check in the real app.** `npm run build`, then screenshots at 1024 × 680 and 1440 × 900, light and dark, English and Portuguese, sidebar open and collapsed, 12 tabs. Fix layouts that react to the window width instead of the content width with container queries. macOS and Windows window chrome | Renderer layout classes where a defect is found | Medium | --- |
| 17 | **Scoped review.** `code-reviewer` (as `frontend-reviewer`, plus `backend-reviewer` for `src/main`), `security-specialist` (image upload and new IPC channels), `software-architect` (conformance with ADR-0124) and `qa-specialist` (the Settled behavior table and the Definition of Done), in parallel. Apply in-scope findings, run the affected tests again, at most one re-review | Files touched by this plan | Medium | --- |

Complexity scale: Low = routine change | Medium = multiple touch points | High = architectural impact

### Delivery

One PR with all steps, as the user chose. Step 17 runs once on the whole diff. Commit per step or per `Par.` group, so the diff can be reviewed in slices.

### Risks & Dependencies

- **Risk:** step 12 is large and rewrites many tests. **Mitigation:** steps 5 to 11 leave it with composition and deletion; each deleted test is replaced by a named one or listed in the PR as removed behavior.
- **Risk:** content drops to about 800 px at the minimum window width. **Mitigation:** step 16 checks it; the sidebar can collapse, and the window minimum does not change.
- **Risk:** HTML drag and drop fails inside the window's drag area on macOS. **Mitigation:** tabs opt out with `.no-drag`; step 16 checks it by hand, because jsdom cannot.
- **Risk:** a shortcut reaches both the page and the native menu. **Mitigation:** step 14 changes the menu template and is checked on macOS and Windows.
- **Risk:** `settings.json` is damaged and cannot be written. **Mitigation:** tabs work in memory and colors fall back to one derived from the project id.
- **Depends on:** ADR-0124 set to Accepted on approval, and the Node version in `app/.nvmrc`.
- **Assumption:** the footer shows on the Board.

### Definition of Done

- [ ] The menu button and the top tab bar are gone, and every screen is reachable from the sidebar in both scopes
- [ ] Two tabs of one project keep separate sections, filters and drafts, and no DOM id repeats
- [ ] Switching project from the sidebar changes only the tab on show
- [ ] "+" and the bell stay visible with 12 tabs at 1024 px, and the tab on show scrolls into view
- [ ] Closing or retargeting a tab with unsaved edits asks first; unbinding closes the project's tabs with a message
- [ ] An icon color survives a restart; an image can be uploaded, dropped and removed; invalid files are refused with a clear message
- [ ] Every screen has the same header, and the footer shows on all of them, the Board included
- [ ] Strip, sidebar and project picker work with the keyboard alone and have accessible names
- [ ] All new text exists in English and Portuguese
- [ ] No change under `scripts/`, `agents/`, `commands/` or `skills/`
- [ ] Linter / type-checker passes
- [ ] Tests pass
- [ ] Documentation updated
- [ ] Scoped review returned and its in-scope findings applied

### Decisions taken (2026-12-24)

| Question | Answer |
|---|---|
| Where name, path, Health check, Pin and Unbind go | A menu beside the project name in the sidebar |
| Restored after a restart | Tabs and sidebar state |
| Delivery | One PR |
| Browser shortcuts | Yes: Ctrl/Cmd+T, Ctrl/Cmd+W, Ctrl+Tab |

Open: approval of this plan and ADR-0124.

---

Awaiting your approval before proceeding.
Reply "approved" to execute or provide feedback to adjust.

After approving: steps that share the same Par. group letter can be sent as simultaneous agent prompts in a single message to run them in parallel and reduce total execution time.
