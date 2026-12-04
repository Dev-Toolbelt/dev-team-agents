# Sprint 1 — Foundation: language setting, completeness check, regional formats

**Goal**: The catalog, the language state and setting, the completeness check and regional formats are in place, with Portuguese still locked and no visible change other than regional formats.
**Started**: 2026-12-03 20:04
**Finished**: 2026-12-03 21:27
**Time spent**: 0d 1h 23m
**Runs with**: none
**Agents**: `frontend-developer`, `backend-developer`

## Parallel Execution Plan

| Wave | Tasks (parallel) | Blocks (why the next wave waits) |
|------|------------------|----------------------------------|
| A | TASK-001 | Every later task builds on the catalog types and area modules |
| B | TASK-002, TASK-004 | TASK-003 needs the main-process state and IPC |
| C | TASK-003 | TASK-005 reads the regional locale through the renderer provider |
| D | TASK-005 | — |

**Isolation model:**
- **Worktree per sprint** — always. The whole sprint runs in its own
  integration worktree on `sprint/app-i18n-1`, so sprints running at the
  same time never touch the same working tree.
- **Isolated infra per worktree** — not applicable: the project has no
  Docker Compose file at its root, so isolation is achieved by worktree alone.

## Tasks

### TASK-001 — Translation catalog core and launch lock
**Epic**: Epic 1
**Type**: Feature
**Agent**: `frontend-developer`
**Wave**: A
**Worktree branch**: `feat/i18n-catalog-core`
**Spec**: `docs/specs/app-language-setting.md` + `docs/specs/app-language-setting-contract.md`
**Covers**: S9, S12
**Refs**: `docs/development/adrs/0090-the-desktop-app-translates-its-interface-through-a-typed-in-repo-catalog-and-an.md` · contract § Dependency Order step 1
**Depends on**: none
**Status**: [x] Done
**Started**: 2026-12-03 20:04
**Finished**: 2026-12-03 20:11
**Time spent**: 0d 0h 7m

**Description**:
Create the shared catalog per ADR-0090 and contract step 1: language types, Auto resolution, the translator with per-text English fallback, and the launch lock `APP_LANGUAGE_ENABLED = false`. Move the Account area's existing English/Portuguese table into the catalog as its `account` module. Create one module per area of `app-interface-translation` (S1–S8) and per native area (menu, tray, dialog, notification, about), with `en` holding today's literals and `ptBR` empty, so later area tasks each edit only their own module and never a shared file. No visible change (S12).

---

### TASK-002 — App language state in the main process
**Epic**: Epic 1
**Type**: Feature
**Agent**: `backend-developer`
**Wave**: B
**Worktree branch**: `feat/i18n-language-state`
**Spec**: `docs/specs/app-language-setting.md` + `docs/specs/app-language-setting-contract.md`
**Covers**: S2, S7, S8
**Refs**: `docs/development/adrs/0090-the-desktop-app-translates-its-interface-through-a-typed-in-repo-catalog-and-an.md` · contract § Interfaces, § Schema, step 2
**Depends on**: TASK-001
**Status**: [x] Done
**Started**: 2026-12-03 20:11
**Finished**: 2026-12-03 20:18
**Time spent**: 0d 0h 7m

**Description**:
Add the `appLanguage` field to the app's own settings file (read rule: missing, malformed or unknown means Auto; write keeps every other key), make the main process the owner of the language state, and add the get/set IPC channels and the change event from the contract. Expose the computer's regional locale in the same state for `app-regional-formats`.

---

### TASK-004 — Translation completeness check and glossary
**Epic**: Epic 5
**Type**: Chore
**Agent**: `frontend-developer`
**Wave**: B
**Worktree branch**: `chore/i18n-completeness-check`
**Spec**: `docs/specs/app-translation-completeness.md`
**Covers**: S1, S2, S3, S4
**Refs**: `docs/development/adrs/0090-the-desktop-app-translates-its-interface-through-a-typed-in-repo-catalog-and-an.md` § Consequences (text outside the catalog needs its own lint rule)
**Depends on**: TASK-001
**Status**: [x] Done
**Started**: 2026-12-03 20:18
**Finished**: 2026-12-03 20:32
**Time spent**: 0d 0h 14m

**Description**:
Missing Portuguese keys are caught by the type system (S1); add the lint rule for visible text written outside the catalog: JSX text and strings passed to menus, tray, dialogs and notifications (S2), skipping the content `app-interface-translation` S9 leaves untranslated. The rule runs in the app's existing automated checks, locally and in CI. Areas not migrated yet are listed in a baseline kept as one entry per area, so each area task removes only its own entry and parallel tasks never edit the same lines; `app-language-setting` S13 requires that baseline to be empty. Write the glossary next to the catalog (S4): "você", the terms kept in English and product names.

---

### TASK-003 — Renderer language provider and the App language setting
**Epic**: Epic 1
**Type**: Feature
**Agent**: `frontend-developer`
**Wave**: C
**Worktree branch**: `feat/i18n-renderer-setting`
**Spec**: `docs/specs/app-language-setting.md` + `docs/specs/app-language-setting-contract.md`
**Covers**: S1, S3, S4, S5, S6, S10, S11, S12
**Refs**: `docs/development/adrs/0090-the-desktop-app-translates-its-interface-through-a-typed-in-repo-catalog-and-an.md` · contract step 3
**Depends on**: TASK-002
**Status**: [x] Done
**Started**: 2026-12-03 20:32
**Finished**: 2026-12-03 21:00
**Time spent**: 0d 0h 28m

**Description**:
Preload surface and renderer provider so every view reads the current language and re-renders on the change event without losing unsaved input. Add the "App" group with "App language" to the Preferences screen, labeled apart from Conversation language, and hidden while the launch lock is off. Switch the Account area and the agent catalog to the contract's legacy-area rule, so they keep following the computer's language until S13 (S12) and follow the setting after it (S10).

---

### TASK-005 — Regional formats for dates, numbers and money
**Epic**: Epic 4
**Type**: Feature
**Agent**: `frontend-developer`
**Wave**: D
**Worktree branch**: `feat/regional-formats`
**Spec**: `docs/specs/app-regional-formats.md`
**Covers**: S1, S2, S3, S4, S5
**Refs**: contract `app-language-setting-contract.md` (`regionalLocale`)
**Depends on**: TASK-003
**Status**: [x] Done
**Started**: 2026-12-03 21:00
**Finished**: 2026-12-03 21:27
**Time spent**: 0d 0h 27m

**Description**:
Format every date, number and money amount in the app with the computer's regional locale exposed by TASK-002/003, including the places fixed to the English format today. Money stays in US dollars and keeps its current precision. Not behind the launch lock: users see it as soon as the sprint ships. Done here, before the area sprints, because it touches the same formatting helpers the area tasks translate around.

---

## Sprint Summary
| Tasks | Count |
|-------|-------|
| Total | 5 |
| Feature | 4 |
| Fix | 0 |
| Chore | 1 |
| Waves | 4 |
| Max parallelism | 2 tasks (largest wave) |
