---
status: approved
touches: [backend, frontend]
depends_on: []
ai: false
---

## Spec — GitHub project synchronization

### User Story
As a desktop app user, I want selecting an existing GitHub repository for a project to prepare its local Git state, so that I can start working without running setup commands manually.

### Context
The integration stores `owner/repository` but leaves initialization, remote configuration, authenticated fetch, checkout, tracking, and safe updates to the user. The approved scope automates safe states and leaves data-choice conflicts untouched.

### Links
- **PRD rules**: none — no PRD in the development layout
- **Contract**: `docs/specs/github-project-sync-contract.md`
- **Flow**: none — the existing dialog keeps its layout

### Acceptance Criteria

**Scenario S1: Initialize for an empty remote**
- Given a bound project has no repository of its own and the selected existing GitHub repository has no commits
- When the user saves the repository integration
- Then Git is initialized, bind exclusions are installed, `origin` names the selection, and no user file is committed or pushed

**Scenario S2: Bootstrap from remote history beside managed files**
- Given a bound project has no repository of its own, contains managed files, and the remote has commits
- When the integration is saved
- Then every remote branch is fetched, the remote default branch is checked out with upstream tracking, and managed-only files do not block bootstrap

**Scenario S3: Preserve non-overlapping local files**
- Given local user files do not overlap remote paths and `.gitignore` contains the managed block
- When the default branch is checked out
- Then remote files become tracked, local files remain unchanged and untracked, and the managed block remains present

**Scenario S4: Refuse path collisions**
- Given a local user file and remote tracked file have the same path and different content
- When checkout is prepared
- Then no path is overwritten, bounded collision details are returned, and the binding is not persisted

**Scenario S5: Connect compatible local history**
- Given the project owns its repository, has no `origin`, and local and remote histories are compatible
- When the integration is saved
- Then `origin` is added, every remote branch is fetched, upstream tracking is set when unambiguous, and a clean active branch fast-forwards when safe

**Scenario S6: Fast-forward tracked file changes**
- Given `origin` matches, the clean active branch tracks a remote branch, and the remote has a later tracked-file change
- When the same repository is saved again
- Then the branch advances by fast-forward and the tracked file matches the remote without a merge commit

**Scenario S7: Retry partial preparation**
- Given an earlier attempt completed one or more phases
- When the same repository is saved again
- Then completed phases are skipped, remaining safe phases finish, and configuration is not duplicated

**Scenario S8: Refuse another origin**
- Given `origin` names another repository
- When the integration is saved
- Then `origin` and the binding remain unchanged and the mismatch is reported

**Scenario S9: Refuse divergent or dirty updates**
- Given histories diverge or a required checkout or fast-forward would touch a dirty worktree
- When preparation runs
- Then remote refs may be fetched, no merge or rebase runs, and local work remains unchanged

**Scenario S10: Read a private repository without leaking credentials**
- Given the token can read a private repository and has no push permission
- When preparation fetches it
- Then fetch succeeds and the token is absent from URLs, configuration, argv, output, errors, and logs

**Scenario S11: Isolate Git transport**
- Given Git configuration contains a URL rewrite, credential helper, hook, filter, or external program
- When preparation runs
- Then authentication reaches only the selected GitHub origin and those configured programs do not execute

**Scenario S12: Keep an enclosing repository untouched**
- Given the bound folder has no `.git` of its own but is inside another repository
- When preparation runs
- Then it refuses to initialize or mutate the enclosing repository

**Scenario S13: Reject unsafe remote-managed artifacts**
- Given the remote tracks a machine-local bind artifact that would collide with the current projection
- When the remote tree is inspected
- Then checkout is refused and no projection is overwritten or silently untracked

**Scenario S14: Show preparation state in the app**
- Given the bound CLI declares preparation capability
- When the user saves a preparable field
- Then duplicate submission is blocked, progress or an actionable conflict is shown, and the persisted integration view appears only after success

**Scenario S15: Withhold unsupported preparation**
- Given an older bound CLI does not declare the operation
- When the dialog opens
- Then the app withholds the preparing save action with its capability explanation

### Out of Scope
- Creating a GitHub repository
- Committing, pushing, merging, rebasing, force-updating, replacing remotes, pruning, deleting, or resolving conflicts
- Cloning an unbound project into another folder

### Dependencies
- **Depends on**: none
- **Blocks**: none

### Amendment Log
