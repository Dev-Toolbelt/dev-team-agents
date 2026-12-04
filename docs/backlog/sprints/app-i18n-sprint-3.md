# Sprint 3 — Native surfaces and notifications

**Goal**: Menus, tray, dialogs, About window, system notifications, the notification bell and the messages written by the app's own process follow the app language, still behind the launch lock.
**Started**: 2026-12-04 12:32
**Finished**: 2026-12-04 14:31
**Time spent**: 0d 1h 59m
**Runs with**: `app-i18n-sprint-2`
**Portuguese review**: approved by the maintainer on 2026-12-04 in one batch (387 strings, no changes requested; overview A2)
**Agents**: `backend-developer`, `frontend-developer`

## Parallel Execution Plan

| Wave | Tasks (parallel) | Blocks (why the next wave waits) |
|------|------------------|----------------------------------|
| A | TASK-014, TASK-021 | Wave B wires the texts TASK-014 writes |
| B | TASK-015, TASK-016 | TASK-017 shares the tray-building code with TASK-015 |
| C | TASK-017 | TASK-020 edits the same notification bell component |
| D | TASK-020 | — |

**Isolation model:**
- **Worktree per sprint** — always. The whole sprint runs in its own
  integration worktree on `sprint/app-i18n-3`, so sprints running at the
  same time never touch the same working tree.
- **Isolated infra per worktree** — not applicable: the project has no
  Docker Compose file at its root, so isolation is achieved by worktree alone.

## Tasks

### TASK-014 — Portuguese for the native catalog areas
**Epic**: Epic 3
**Type**: Feature
**Agent**: `backend-developer`
**Wave**: A
**Worktree branch**: `feat/i18n-native-catalog`
**Spec**: `docs/specs/app-native-surfaces-translation.md` + `docs/specs/app-native-surfaces-translation-contract.md`
**Covers**: S1, S2, S3, S5
**Refs**: `docs/development/adrs/0090-the-desktop-app-translates-its-interface-through-a-typed-in-repo-catalog-and-an.md` · contract § Dependency Order step 2
**Depends on**: TASK-003, TASK-004
**Status**: [x] Done
**Started**: 2026-12-04 12:32
**Finished**: 2026-12-04 12:44
**Time spent**: 0d 0h 12m

**Description**:
Fill the Portuguese of the menu, tray, notification and About modules created in TASK-001 (the `dialog` and `account` modules belong to TASK-021), including the notification-code texts that are built entirely from structured fields. Follow the glossary.

---

### TASK-015 — Menus, tray and dialogs follow the app language
**Epic**: Epic 3
**Type**: Feature
**Agent**: `backend-developer`
**Wave**: B
**Worktree branch**: `feat/i18n-native-menus`
**Spec**: `docs/specs/app-native-surfaces-translation.md` + `docs/specs/app-native-surfaces-translation-contract.md`
**Covers**: S1, S2, S7
**Refs**: `docs/development/adrs/0090-the-desktop-app-translates-its-interface-through-a-typed-in-repo-catalog-and-an.md` · contract step 3
**Depends on**: TASK-014
**Status**: [x] Done
**Started**: 2026-12-04 13:19
**Finished**: 2026-12-04 13:27
**Time spent**: 0d 0h 8m

**Description**:
Build the application menu and tray menu from the translator, and rebuild both on the language change event. Items the operating system supplies are left alone. Remove the `menu` and `tray` entries from `app/i18n-baseline.json`.

---

### TASK-016 — About window follows the app language
**Epic**: Epic 3
**Type**: Feature
**Agent**: `frontend-developer`
**Wave**: B
**Worktree branch**: `feat/i18n-about-window`
**Spec**: `docs/specs/app-native-surfaces-translation.md` + `docs/specs/app-native-surfaces-translation-contract.md`
**Covers**: S3, S7
**Refs**: `docs/development/adrs/0090-the-desktop-app-translates-its-interface-through-a-typed-in-repo-catalog-and-an.md`
**Depends on**: TASK-014
**Status**: [x] Done
**Started**: 2026-12-04 13:47
**Finished**: 2026-12-04 13:56
**Time spent**: 0d 0h 9m

**Description**:
Translate the About window and update it on the language change event; version numbers and build identifiers stay as they are. Remove the `about` entry from `app/i18n-baseline.json`.

---

### TASK-017 — Notifications by code and the notification bell
**Epic**: Epic 3
**Type**: Feature
**Agent**: `backend-developer` + `frontend-developer`
**Wave**: C
**Worktree branch**: `feat/i18n-notifications`
**Spec**: `docs/specs/app-native-surfaces-translation.md` + `docs/specs/app-native-surfaces-translation-contract.md`
**Covers**: S5, S6, S7
**Refs**: `docs/development/adrs/0090-the-desktop-app-translates-its-interface-through-a-typed-in-repo-catalog-and-an.md` · contract step 4
**Depends on**: TASK-015
**Status**: [x] Done
**Started**: 2026-12-04 14:07
**Finished**: 2026-12-04 14:18
**Time spent**: 0d 0h 11m

**Description**:
Show a notification's translated text in the system notice, the tray's recent list and the bell only when its code has a translation and its structured fields build the whole text; otherwise show the message exactly as received (amended S5/S6). Remove the `notification` entry from `app/i18n-baseline.json`. Waits for TASK-015 because the tray list is built in the same place as the tray menu.

---

### TASK-020 — Translate the notification bell's own labels
**Epic**: Epic 2
**Type**: Feature
**Agent**: `frontend-developer`
**Wave**: D
**Worktree branch**: `feat/i18n-notification-bell`
**Spec**: `docs/specs/app-interface-translation.md`
**Covers**: S8, S9, S10
**Refs**: `docs/development/adrs/0090-the-desktop-app-translates-its-interface-through-a-typed-in-repo-catalog-and-an.md` · glossary from TASK-004
**Depends on**: TASK-017
**Status**: [x] Done
**Started**: 2026-12-04 14:24
**Finished**: 2026-12-04 14:31
**Time spent**: 0d 0h 7m

**Description**:
Translate the bell's own interface text (headings, buttons, empty state, accessibility labels) and remove `src/renderer/NotificationBell.tsx`, the last path of the `shell` entry, from `app/i18n-baseline.json` (sprint 2's TASK-013 leaves it there). Kept out of sprint 2 because TASK-017 changes the same component; notification messages stay as TASK-017 decides.

---

### TASK-021 — Messages written by the app's own process
**Epic**: Epic 3
**Type**: Feature
**Agent**: `backend-developer`
**Wave**: A
**Worktree branch**: `feat/i18n-process-messages`
**Spec**: `docs/specs/app-native-surfaces-translation.md` + `docs/specs/app-native-surfaces-translation-contract.md`
**Covers**: S4, S8
**Refs**: `docs/development/adrs/0090-the-desktop-app-translates-its-interface-through-a-typed-in-repo-catalog-and-an.md` § Implementation Notes · glossary
**Depends on**: none
**Status**: [x] Done
**Started**: 2026-12-04 12:52
**Finished**: 2026-12-04 13:17
**Time spent**: 0d 0h 25m

**Description**:
Move every user-visible message the app's background process writes into the `dialog` and `account` catalog modules and write its Portuguese, following the glossary. Scope is exactly the paths of the `dialog` and `account` entries of `app/i18n-baseline.json` (the IPC handlers, `accountIpc.ts` refusal messages, the updater, the CLI installer, file preview and the other listed files), including the app's native dialogs among them. A message passed through from the command-line tool stays as received (D5). Remove both entries from the baseline. Owns the `dialog` module; TASK-014 does not touch it.

---

## Sprint Summary
| Tasks | Count |
|-------|-------|
| Total | 6 |
| Feature | 6 |
| Fix | 0 |
| Chore | 0 |
| Waves | 4 |
| Max parallelism | 2 tasks (largest wave) |
