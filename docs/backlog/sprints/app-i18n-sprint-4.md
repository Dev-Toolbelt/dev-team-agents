# Sprint 4 — Portuguese release

**Goal**: Portuguese is enabled for every user in a single release, documented in both READMEs.
**Started**: 2026-12-04 18:00
**Finished**: 2026-12-04 19:12
**Time spent**: 0d 1h 12m
**Runs with**: none
**Agents**: `frontend-developer`, `technical-writer`

## Parallel Execution Plan

| Wave | Tasks (parallel) | Blocks (why the next wave waits) |
|------|------------------|----------------------------------|
| A | TASK-022, TASK-019, TASK-023 | TASK-018 flips the lock only after the setting has its app-level home and the shared validators are translated and checked |
| B | TASK-018 | — |

**Isolation model:**
- **Worktree per sprint** — always. The whole sprint runs in its own
  integration worktree on `sprint/app-i18n-4`, so sprints running at the
  same time never touch the same working tree.
- **Isolated infra per worktree** — not applicable: the project has no
  Docker Compose file at its root, so isolation is achieved by worktree alone.

## Tasks

### TASK-018 — Enable Portuguese
**Epic**: Epic 1
**Type**: Feature
**Agent**: `frontend-developer`
**Wave**: B
**Worktree branch**: `feat/i18n-enable-portuguese`
**Spec**: `docs/specs/app-language-setting.md` + `docs/specs/app-language-setting-contract.md`
**Covers**: S13
**Refs**: `docs/development/adrs/0090-the-desktop-app-translates-its-interface-through-a-typed-in-repo-catalog-and-an.md` · contract step 5
**Depends on**: TASK-006, TASK-007, TASK-008, TASK-009, TASK-010, TASK-011, TASK-012, TASK-013, TASK-016, TASK-017, TASK-020, TASK-021, TASK-022, TASK-023
**Status**: [x] Done
**Started**: 2026-12-04 18:50
**Finished**: 2026-12-04 19:12
**Time spent**: 0d 0h 22m

**Description**:
Confirm the completeness baseline is empty and the check passes, then set `APP_LANGUAGE_ENABLED` to true. From this release the App language setting is shown and Auto, English and Português (Brasil) apply to every user, the Account area and agent catalog included.

---

### TASK-019 — Document App language in both READMEs
**Epic**: Epic 1
**Type**: Chore
**Agent**: `technical-writer`
**Wave**: A
**Worktree branch**: `docs/app-language-readme`
**Spec**: none — documentation only, required by the Auto-Docs and README sync rules
**Depends on**: TASK-003, TASK-005
**Status**: [x] Done
**Started**: 2026-12-04 18:15
**Finished**: 2026-12-04 18:20
**Time spent**: 0d 0h 5m

**Description**:
Describe the App language setting (the Settings screen in the navigation menu, the three choices, Auto behavior, independence from Conversation language, regional formats and USD) in `README.md` and the matching section of `README.pt-BR.md`, in the same change.

**Acceptance Criteria**:
- [ ] `README.md` describes the App language setting and its three choices
- [ ] `README.pt-BR.md` carries the same content in Portuguese, in the same change
- [ ] Both say the setting is separate from the agents' Conversation language

---

### TASK-022 — App-level Settings screen for App language
**Epic**: Epic 1
**Type**: Feature
**Agent**: `frontend-developer`
**Wave**: A
**Worktree branch**: `feat/app-settings-screen`
**Spec**: `docs/specs/app-language-setting.md` + `docs/specs/app-language-setting-contract.md`
**Covers**: S1, S11, S12
**Refs**: `docs/development/adrs/0090-the-desktop-app-translates-its-interface-through-a-typed-in-repo-catalog-and-an.md` § Implementation Notes · contract § Settings screen (app-level) (amended for D-020)
**Depends on**: TASK-007, TASK-011, TASK-013
**Status**: [x] Done
**Started**: 2026-12-04 18:00
**Finished**: 2026-12-04 18:15
**Time spent**: 0d 0h 15m

**Description**:
Add a "Settings" item to the navigation menu next to Catalog and Global Skills, opening an app-level screen reachable with no project, whose "App" group holds the App language control, saved as soon as it is chosen. Remove the control from the project Preferences tab. While the launch lock is off, neither the menu item nor the control is shown (S12). Its help text names the agents' Conversation language, and that field's help text names App language (S11). Runs in this sprint because it edits files that sprint 2's TASK-007, TASK-011 and TASK-013 change.

---

### TASK-023 — Translate the shared validators and close the returned-text lint gap
**Epic**: Epic 1
**Type**: Fix
**Agent**: `frontend-developer`
**Wave**: A
**Worktree branch**: `fix/i18n-shared-validators`
**Spec**: `docs/specs/app-translation-completeness.md` + `docs/specs/app-interface-translation.md` + `docs/specs/app-native-surfaces-translation.md`
**Covers**: S2, S3, S5 (completeness) · S1, S2, S11 (interface translation) · S8 (native surfaces)
**Refs**: `docs/development/adrs/0090-the-desktop-app-translates-its-interface-through-a-typed-in-repo-catalog-and-an.md` · native-surfaces contract § Messages written by the app's own process · precedent: `app/src/shared/pluginRules.ts`, `app/src/shared/preferenceRules.ts`
**Depends on**: TASK-004, TASK-006, TASK-007, TASK-021
**Status**: [x] Done
**Started**: 2026-12-04 18:20
**Finished**: 2026-12-04 18:50
**Time spent**: 0d 0h 30m

**Description**:
`projectNameProblem` (`app/src/shared/api.ts`) and `folderNameProblem` (`app/src/shared/projectFolders.ts`) return English sentences that users see in the new-project form, the project title editor, the folder dialogs of the project list and the project-rename answer of `app/src/main/ipc.ts`. The completeness lint misses them because it does not check text a function returns. This task closes both gaps (user decisions D-019 and D-027):
- **Validators (D-019).** Each shared validator whose text reaches a user (these two and any the sweep finds) takes an optional `t: Translate = createTranslator('en')`, as `pluginRules.ts` and `preferenceRules.ts` do. Keys go in the `projects` catalog area, with their Portuguese; names and other request values are `{name}` variables. Renderer callers pass `t`; `ipc.ts` passes `tx` (`currentMainTranslator()`). Shape guards for malformed IPC data (the object and array checks of `projectFoldersProblem`, the `parsePreferenceChanges` batch guards) stay English: they are not user input.
- **Sweep (D-027).** One pass over `app/src/main` and `app/src/shared` for English sentences outside the catalog that reach a user. Every one found is fixed here and listed in the task report.
- **Lint (D-027).** `no-untranslated-text` also reports a string literal or template literal returned from a function whose name ends in `Problem`, `Message` or `Error` (a function declaration, or a function or arrow expression assigned to such a name).
- **Exemption mechanism (D-027).** Programmer-error guards are exempt through a function-name allowlist: a committed `app/i18n-programmer-errors.json`, read by `app/eslint.config.mjs` and passed as a rule option beside `baseline`. Each entry names the file, the function and why its messages are programmer errors. The rule reports an entry whose function no longer exists in that file. A function that mixes user-facing text and programmer-error guards is split so each half is one kind. Chosen over an inline marker because it is one reviewable list, adds no comments to code, and has the same shape as the existing `baseline` option.
- **Wave A beside TASK-022.** This task does not edit `app/src/renderer/App.tsx`, `app/src/renderer/screens/ProjectSettings.tsx`, `app/src/renderer/preferences/`, the new Settings screen, or the `shell` and `preferences` catalog modules, which are TASK-022's files. If the sweep finds a message that can only be fixed in one of them, that one fix is made after TASK-022 is merged into `sprint/app-i18n-4`.
- **Task-specific checks** (the behavior itself is the `Covers` scenarios):
  - `projectNameProblem` and `folderNameProblem` take an optional translator that defaults to English; with no translator their text is unchanged.
  - `IntakeScreen.tsx`, `EditableProjectTitle.tsx` and `ProjectList.tsx` pass `t`; `ipc.ts` passes `tx`.
  - The task report lists each sweep finding with its file and fix, and none is left unfixed.
  - The rule's test cases are written first and seen failing: a returned string literal and a returned template literal in a `…Problem`, `…Message` and `…Error` function are reported; a catalog call, a returned variable, an allowlisted function and a function with another name are not; a stale allowlist entry is reported.
  - The lint passes on `app/` with `app/i18n-baseline.json` still empty.

---

## Sprint Summary
| Tasks | Count |
|-------|-------|
| Total | 4 |
| Feature | 2 |
| Fix | 1 |
| Chore | 1 |
| Waves | 2 |
| Max parallelism | 3 tasks (largest wave) |
