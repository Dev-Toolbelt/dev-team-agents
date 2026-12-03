# Sprint 3 — Native surfaces and notifications

**Goal**: Menus, tray, dialogs, About window, system notifications and the notification bell follow the app language, still behind the launch lock.
**Started**: —
**Finished**: —
**Time spent**: —
**Runs with**: `app-i18n-sprint-2`
**Agents**: `backend-developer`, `frontend-developer`

## Parallel Execution Plan

| Wave | Tasks (parallel) | Blocks (why the next wave waits) |
|------|------------------|----------------------------------|
| A | TASK-014 | Wave B wires the texts written here |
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
**Covers**: S1, S2, S3, S4, S5
**Refs**: `docs/development/adrs/0090-the-desktop-app-translates-its-interface-through-a-typed-in-repo-catalog-and-an.md` · contract § Dependency Order step 2
**Depends on**: TASK-003, TASK-004
**Status**: [ ] Pending
**Started**: —
**Finished**: —
**Time spent**: —

**Description**:
Fill the Portuguese of the menu, tray, dialog, notification and About modules created in TASK-001, including the notification-code texts that are built entirely from structured fields. Follow the glossary.

---

### TASK-015 — Menus, tray and dialogs follow the app language
**Epic**: Epic 3
**Type**: Feature
**Agent**: `backend-developer`
**Wave**: B
**Worktree branch**: `feat/i18n-native-menus`
**Spec**: `docs/specs/app-native-surfaces-translation.md` + `docs/specs/app-native-surfaces-translation-contract.md`
**Covers**: S1, S2, S4, S7
**Refs**: `docs/development/adrs/0090-the-desktop-app-translates-its-interface-through-a-typed-in-repo-catalog-and-an.md` · contract step 3
**Depends on**: TASK-014
**Status**: [ ] Pending
**Started**: —
**Finished**: —
**Time spent**: —

**Description**:
Build the application menu, tray menu and the app's native dialogs from the translator, and rebuild menus and tray on the language change event. Items the operating system supplies are left alone.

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
**Status**: [ ] Pending
**Started**: —
**Finished**: —
**Time spent**: —

**Description**:
Translate the About window and update it on the language change event; version numbers and build identifiers stay as they are.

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
**Status**: [ ] Pending
**Started**: —
**Finished**: —
**Time spent**: —

**Description**:
Show a notification's translated text in the system notice, the tray's recent list and the bell only when its code has a translation and its structured fields build the whole text; otherwise show the message exactly as received (amended S5/S6). Waits for TASK-015 because the tray list is built in the same place as the tray menu.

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
**Status**: [ ] Pending
**Started**: —
**Finished**: —
**Time spent**: —

**Description**:
Translate the bell's own interface text (headings, buttons, empty state, accessibility labels) and remove its entry from the completeness baseline. Kept out of sprint 2 because TASK-017 changes the same component; notification messages stay as TASK-017 decides.

---

## Sprint Summary
| Tasks | Count |
|-------|-------|
| Total | 5 |
| Feature | 5 |
| Fix | 0 |
| Chore | 0 |
| Waves | 4 |
| Max parallelism | 2 tasks (largest wave) |
