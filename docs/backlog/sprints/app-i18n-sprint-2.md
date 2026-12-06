# Sprint 2 — Interface areas

**Goal**: Every screen area of the main window has Portuguese text and is enforced by the completeness check, still behind the launch lock.
**Started**: 2026-12-04 12:32
**Finished**: 2026-12-04 15:19
**Time spent**: 0d 2h 47m
**Runs with**: `app-i18n-sprint-3`
**Portuguese review**: approved by the maintainer on 2026-12-04 in one batch (2062 strings, no changes requested; overview A2)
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
**Status**: [x] Done
**Started**: 2026-12-04 12:32
**Finished**: 2026-12-04 12:52
**Time spent**: 0d 0h 20m

**Description**:
Move every interface text of this area into its catalog module. The task's scope is exactly the paths listed under the `onboarding` entry of `app/i18n-baseline.json`, including text held in data objects that the completeness lint reports, and write its Portuguese, following the glossary; content listed in S9 stays as received. Remove the `onboarding` entry from the baseline so the check now enforces it. English stays identical (S11). The maintainer reviews the Portuguese wording in one batch per sprint, before the sprint branch is merged.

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
**Status**: [x] Done
**Started**: 2026-12-04 12:52
**Finished**: 2026-12-04 13:19
**Time spent**: 0d 0h 27m

**Description**:
Move every interface text of this area into its catalog module. The task's scope is exactly the paths listed under the `projects` entry of `app/i18n-baseline.json`, including text held in data objects that the completeness lint reports, and write its Portuguese, following the glossary; content listed in S9 stays as received. Remove the `projects` entry from the baseline so the check now enforces it. English stays identical (S11). Leave the App language control in the project settings alone: sprint 4's TASK-022 moves it out. The maintainer reviews the Portuguese wording in one batch per sprint, before the sprint branch is merged.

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
**Status**: [x] Done
**Started**: 2026-12-04 13:19
**Finished**: 2026-12-04 13:47
**Time spent**: 0d 0h 28m

**Description**:
Move every interface text of this area into its catalog module. The task's scope is exactly the paths listed under the `board` entry of `app/i18n-baseline.json`, including text held in data objects that the completeness lint reports, and write its Portuguese, following the glossary; content listed in S9 stays as received. Remove the `board` entry from the baseline so the check now enforces it. English stays identical (S11). The maintainer reviews the Portuguese wording in one batch per sprint, before the sprint branch is merged.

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
**Status**: [x] Done
**Started**: 2026-12-04 13:47
**Finished**: 2026-12-04 14:07
**Time spent**: 0d 0h 20m

**Description**:
Move every interface text of this area into its catalog module. The task's scope is exactly the paths listed under the `git` entry of `app/i18n-baseline.json`, including text held in data objects that the completeness lint reports, and write its Portuguese, following the glossary; content listed in S9 stays as received. Remove the `git` entry from the baseline so the check now enforces it. English stays identical (S11). The maintainer reviews the Portuguese wording in one batch per sprint, before the sprint branch is merged.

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
**Status**: [x] Done
**Started**: 2026-12-04 14:07
**Finished**: 2026-12-04 14:24
**Time spent**: 0d 0h 17m

**Description**:
Move every interface text of this area into its catalog module. The task's scope is exactly the paths listed under the `integrations` entry of `app/i18n-baseline.json`, including text held in data objects that the completeness lint reports, and write its Portuguese, following the glossary; content listed in S9 stays as received. Remove the `integrations` entry from the baseline so the check now enforces it. English stays identical (S11). The maintainer reviews the Portuguese wording in one batch per sprint, before the sprint branch is merged.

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
**Status**: [x] Done
**Started**: 2026-12-04 14:24
**Finished**: 2026-12-04 14:38
**Time spent**: 0d 0h 14m

**Description**:
Move every interface text of this area into its catalog module. The task's scope is exactly the paths listed under the `preferences` entry of `app/i18n-baseline.json`, including text held in data objects that the completeness lint reports, and write its Portuguese, following the glossary; content listed in S9 stays as received. Remove the `preferences` entry from the baseline so the check now enforces it. English stays identical (S11). The maintainer reviews the Portuguese wording in one batch per sprint, before the sprint branch is merged.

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
**Status**: [x] Done
**Started**: 2026-12-04 14:38
**Finished**: 2026-12-04 14:52
**Time spent**: 0d 0h 14m

**Description**:
Move every interface text of this area into its catalog module. The task's scope is exactly the paths listed under the `catalog` entry of `app/i18n-baseline.json`, including text held in data objects that the completeness lint reports, and write its Portuguese, following the glossary; content listed in S9 stays as received. Remove the `catalog` entry from the baseline so the check now enforces it. English stays identical (S11). Names and descriptions of agents, skills and commands come from the command-line tool and stay as received (S7, amended for D-021); do not wire `agents.json`. The maintainer reviews the Portuguese wording in one batch per sprint, before the sprint branch is merged.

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
**Status**: [x] Done
**Started**: 2026-12-04 14:52
**Finished**: 2026-12-04 15:19
**Time spent**: 0d 0h 27m

**Description**:
Move every interface text of this area into its catalog module. The task's scope is exactly the paths listed under the `shell` entry of `app/i18n-baseline.json`, including text held in data objects that the completeness lint reports, and write its Portuguese, following the glossary; content listed in S9 stays as received. Remove every path of the `shell` entry from the baseline except `src/renderer/NotificationBell.tsx`, which stays listed until sprint 3's TASK-020 migrates it; do not edit that file here. English stays identical (S11). The maintainer reviews the Portuguese wording in one batch per sprint, before the sprint branch is merged.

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
