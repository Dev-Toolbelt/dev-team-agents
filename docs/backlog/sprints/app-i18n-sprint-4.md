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
| A | TASK-022, TASK-019 | TASK-018 flips the lock only after the setting has its app-level home |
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
**Depends on**: TASK-006, TASK-007, TASK-008, TASK-009, TASK-010, TASK-011, TASK-012, TASK-013, TASK-016, TASK-017, TASK-020, TASK-021, TASK-022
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
**Status**: [ ] Pending
**Started**: —
**Finished**: —
**Time spent**: —

**Description**:
Add a "Settings" item to the navigation menu next to Catalog and Global Skills, opening an app-level screen reachable with no project, whose "App" group holds the App language control, saved as soon as it is chosen. Remove the control from the project Preferences tab. While the launch lock is off, neither the menu item nor the control is shown (S12). Its help text names the agents' Conversation language, and that field's help text names App language (S11). Runs in this sprint because it edits files that sprint 2's TASK-007, TASK-011 and TASK-013 change.

---

## Sprint Summary
| Tasks | Count |
|-------|-------|
| Total | 3 |
| Feature | 2 |
| Fix | 0 |
| Chore | 1 |
| Waves | 2 |
| Max parallelism | 2 tasks (largest wave) |
