# Sprint 4 — Portuguese release

**Goal**: Portuguese is enabled for every user in a single release, documented in both READMEs.
**Started**: —
**Finished**: —
**Time spent**: —
**Runs with**: none
**Agents**: `frontend-developer`, `technical-writer`

## Parallel Execution Plan

| Wave | Tasks (parallel) | Blocks (why the next wave waits) |
|------|------------------|----------------------------------|
| A | TASK-018, TASK-019 | — |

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
**Wave**: A
**Worktree branch**: `feat/i18n-enable-portuguese`
**Spec**: `docs/specs/app-language-setting.md` + `docs/specs/app-language-setting-contract.md`
**Covers**: S13
**Refs**: `docs/development/adrs/0090-the-desktop-app-translates-its-interface-through-a-typed-in-repo-catalog-and-an.md` · contract step 5
**Depends on**: TASK-006, TASK-007, TASK-008, TASK-009, TASK-010, TASK-011, TASK-012, TASK-013, TASK-016, TASK-017, TASK-020
**Status**: [ ] Pending
**Started**: —
**Finished**: —
**Time spent**: —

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
**Status**: [ ] Pending
**Started**: —
**Finished**: —
**Time spent**: —

**Description**:
Describe the App language setting (where it is, the three choices, Auto behavior, independence from Conversation language, regional formats and USD) in `README.md` and the matching section of `README.pt-BR.md`, in the same change.

**Acceptance Criteria**:
- [ ] `README.md` describes the App language setting and its three choices
- [ ] `README.pt-BR.md` carries the same content in Portuguese, in the same change
- [ ] Both say the setting is separate from the agents' Conversation language

---

## Sprint Summary
| Tasks | Count |
|-------|-------|
| Total | 2 |
| Feature | 1 |
| Fix | 0 |
| Chore | 1 |
| Waves | 1 |
| Max parallelism | 2 tasks (largest wave) |
