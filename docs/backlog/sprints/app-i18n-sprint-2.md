# Sprint 2 — Interface areas

**Goal**: Every screen area of the main window has Portuguese text and is enforced by the completeness check, still behind the launch lock.
**Started**: —
**Finished**: —
**Time spent**: —
**Runs with**: `app-i18n-sprint-3`
**Agents**: `frontend-developer`

## Parallel Execution Plan

| Wave | Tasks (parallel) | Blocks (why the next wave waits) |
|------|------------------|----------------------------------|
| A | TASK-006, TASK-007, TASK-008, TASK-009, TASK-010, TASK-011, TASK-012, TASK-013 | — |

**Isolation model:**
- **Worktree per sprint** — always. The whole sprint runs in its own
  integration worktree on `sprint/app-i18n-2`, so sprints running at the
  same time never touch the same working tree.
- **Isolated infra per worktree** — not applicable: the project has no
  Docker Compose file at its root, so isolation is achieved by worktree alone.

## Tasks

### TASK-006 — Translate area: Onboarding and new project
**Epic**: Epic 2
**Type**: Feature
**Agent**: `frontend-developer`
**Wave**: A
**Worktree branch**: `feat/i18n-onboarding`
**Spec**: `docs/specs/app-interface-translation.md`
**Covers**: S1, S9, S10, S11
**Refs**: `docs/development/adrs/0090-the-desktop-app-translates-its-interface-through-a-typed-in-repo-catalog-and-an.md` · glossary from TASK-004
**Depends on**: TASK-003, TASK-004, TASK-005
**Status**: [ ] Pending
**Started**: —
**Finished**: —
**Time spent**: —

**Description**:
Move every interface text of this area (`onboarding/`, `newProject/`, mode choice) into the area's catalog module and write its Portuguese, following the glossary; content listed in S9 stays as received. Remove the area's entry from the completeness baseline so the check now enforces it. English stays identical (S11). The maintainer reviews the Portuguese wording before the task is Done.

---

### TASK-007 — Translate area: Project list and project pages
**Epic**: Epic 2
**Type**: Feature
**Agent**: `frontend-developer`
**Wave**: A
**Worktree branch**: `feat/i18n-project-pages`
**Spec**: `docs/specs/app-interface-translation.md`
**Covers**: S2, S9, S10, S11
**Refs**: `docs/development/adrs/0090-the-desktop-app-translates-its-interface-through-a-typed-in-repo-catalog-and-an.md` · glossary from TASK-004
**Depends on**: TASK-003, TASK-004, TASK-005
**Status**: [ ] Pending
**Started**: —
**Finished**: —
**Time spent**: —

**Description**:
Move every interface text of this area (project list, row, dialogs, title, path, folders, settings, health check, metrics, `files/`) into the area's catalog module and write its Portuguese, following the glossary; content listed in S9 stays as received. Remove the area's entry from the completeness baseline so the check now enforces it. English stays identical (S11). The maintainer reviews the Portuguese wording before the task is Done.

---

### TASK-008 — Translate area: Task board and canvas
**Epic**: Epic 2
**Type**: Feature
**Agent**: `frontend-developer`
**Wave**: A
**Worktree branch**: `feat/i18n-board-canvas`
**Spec**: `docs/specs/app-interface-translation.md`
**Covers**: S3, S9, S10, S11
**Refs**: `docs/development/adrs/0090-the-desktop-app-translates-its-interface-through-a-typed-in-repo-catalog-and-an.md` · glossary from TASK-004
**Depends on**: TASK-003, TASK-004, TASK-005
**Status**: [ ] Pending
**Started**: —
**Finished**: —
**Time spent**: —

**Description**:
Move every interface text of this area (board and tabs, canvas with toolbar, outline, group and node, `cards/`) into the area's catalog module and write its Portuguese, following the glossary; content listed in S9 stays as received. Remove the area's entry from the completeness baseline so the check now enforces it. English stays identical (S11). The maintainer reviews the Portuguese wording before the task is Done.

---

### TASK-009 — Translate area: Git and Docker
**Epic**: Epic 2
**Type**: Feature
**Agent**: `frontend-developer`
**Wave**: A
**Worktree branch**: `feat/i18n-git-docker`
**Spec**: `docs/specs/app-interface-translation.md`
**Covers**: S4, S9, S10, S11
**Refs**: `docs/development/adrs/0090-the-desktop-app-translates-its-interface-through-a-typed-in-repo-catalog-and-an.md` · glossary from TASK-004
**Depends on**: TASK-003, TASK-004, TASK-005
**Status**: [ ] Pending
**Started**: —
**Finished**: —
**Time spent**: —

**Description**:
Move every interface text of this area (`git/`, `docker/`, project Git and Docker environment pages) into the area's catalog module and write its Portuguese, following the glossary; content listed in S9 stays as received. Remove the area's entry from the completeness baseline so the check now enforces it. English stays identical (S11). The maintainer reviews the Portuguese wording before the task is Done.

---

### TASK-010 — Translate area: Integrations, credentials, plugins and providers
**Epic**: Epic 2
**Type**: Feature
**Agent**: `frontend-developer`
**Wave**: A
**Worktree branch**: `feat/i18n-integrations`
**Spec**: `docs/specs/app-interface-translation.md`
**Covers**: S5, S9, S10, S11
**Refs**: `docs/development/adrs/0090-the-desktop-app-translates-its-interface-through-a-typed-in-repo-catalog-and-an.md` · glossary from TASK-004
**Depends on**: TASK-003, TASK-004, TASK-005
**Status**: [ ] Pending
**Started**: —
**Finished**: —
**Time spent**: —

**Description**:
Move every interface text of this area (`integrations/`, `credentials/`, `plugins/`, `providers/` and their project pages) into the area's catalog module and write its Portuguese, following the glossary; content listed in S9 stays as received. Remove the area's entry from the completeness baseline so the check now enforces it. English stays identical (S11). The maintainer reviews the Portuguese wording before the task is Done.

---

### TASK-011 — Translate area: Preferences
**Epic**: Epic 2
**Type**: Feature
**Agent**: `frontend-developer`
**Wave**: A
**Worktree branch**: `feat/i18n-preferences`
**Spec**: `docs/specs/app-interface-translation.md`
**Covers**: S6, S9, S10, S11
**Refs**: `docs/development/adrs/0090-the-desktop-app-translates-its-interface-through-a-typed-in-repo-catalog-and-an.md` · glossary from TASK-004
**Depends on**: TASK-003, TASK-004, TASK-005
**Status**: [ ] Pending
**Started**: —
**Finished**: —
**Time spent**: —

**Description**:
Move every interface text of this area (`preferences/` labels, groups, help text and choices (values and keys untouched)) into the area's catalog module and write its Portuguese, following the glossary; content listed in S9 stays as received. Remove the area's entry from the completeness baseline so the check now enforces it. English stays identical (S11). The maintainer reviews the Portuguese wording before the task is Done.

---

### TASK-012 — Translate area: Catalog and skills
**Epic**: Epic 2
**Type**: Feature
**Agent**: `frontend-developer`
**Wave**: A
**Worktree branch**: `feat/i18n-catalog-skills`
**Spec**: `docs/specs/app-interface-translation.md`
**Covers**: S7, S9, S10, S11
**Refs**: `docs/development/adrs/0090-the-desktop-app-translates-its-interface-through-a-typed-in-repo-catalog-and-an.md` · glossary from TASK-004
**Depends on**: TASK-003, TASK-004, TASK-005
**Status**: [ ] Pending
**Started**: —
**Finished**: —
**Time spent**: —

**Description**:
Move every interface text of this area (catalog listing and skills pages) into the area's catalog module and write its Portuguese, following the glossary; content listed in S9 stays as received. Remove the area's entry from the completeness baseline so the check now enforces it. English stays identical (S11). The maintainer reviews the Portuguese wording before the task is Done.

---

### TASK-013 — Translate area: App shell and shared elements
**Epic**: Epic 2
**Type**: Feature
**Agent**: `frontend-developer`
**Wave**: A
**Worktree branch**: `feat/i18n-app-shell`
**Spec**: `docs/specs/app-interface-translation.md`
**Covers**: S8, S9, S10, S11
**Refs**: `docs/development/adrs/0090-the-desktop-app-translates-its-interface-through-a-typed-in-repo-catalog-and-an.md` · glossary from TASK-004
**Depends on**: TASK-003, TASK-004, TASK-005
**Status**: [ ] Pending
**Started**: —
**Finished**: —
**Time spent**: —

**Description**:
Move every interface text of this area (navigation menu, back navigation, toasts, update banner, save bar, CLI install button, problem and error screens; the notification bell is done in sprint 3 (TASK-020)) into the area's catalog module and write its Portuguese, following the glossary; content listed in S9 stays as received. Remove the area's entry from the completeness baseline so the check now enforces it. English stays identical (S11). The maintainer reviews the Portuguese wording before the task is Done.

---

## Sprint Summary
| Tasks | Count |
|-------|-------|
| Total | 8 |
| Feature | 8 |
| Fix | 0 |
| Chore | 0 |
| Waves | 1 |
| Max parallelism | 8 tasks (largest wave) |
