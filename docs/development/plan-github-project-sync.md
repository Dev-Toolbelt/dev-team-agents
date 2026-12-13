**Status:** Complete — implementation, scoped review, final Git safety verification, and the independently reproduced ignored-ancestor data-loss regression are fixed on branch `codex/github-project-sync`. The user approved local commits only on 2026-12-12, and the plan commit landed on `main` before the isolated worktree was created.

## Plan — Prepare a project's local Git state when connecting GitHub

### Context
The desktop app currently stores a project's GitHub `owner/repository` binding without preparing the local folder. The user then has to decide whether to initialize Git, add or validate `origin`, fetch private history, set upstream tracking, or update the active branch. The integration should complete every safe operation and stop with an actionable conflict when automation could overwrite work or change repository identity.

### Scope
**In scope:**
- A CLI-owned, additive JSON operation that inspects and safely prepares a bound project's Git state before persisting its GitHub repository binding
- Idempotent `git init`, bind-exclusion restoration, authenticated fetch of all remote branches, upstream configuration, and fast-forward of the active branch when safe
- Guarded bootstrap for folders containing only dev-team-agents-managed files, including a remote repository with existing history
- Private repositories through the existing GitHub integration token without persisting authentication in Git configuration, remotes, arguments, output, or logs
- Explicit conflict results for a different `origin`, dirty or divergent history, unsafe tracked managed artifacts, and local files that would be overwritten
- Desktop app wiring, scoped tests, user documentation, provider parity when provider ask rules are affected, and the mandatory scoped review

**Out of scope:**
- Automatic commit or push of user files
- Automatic merge, rebase, force update, remote replacement, or conflict resolution
- Deleting, overwriting, or silently untracking user-owned files
- Cloning an unbound project into a separate folder

### Approach
Keep repository preparation in the CLI so the app remains a client of the public JSON contract. Step 1 records the exact state matrix and command contract in a new ADR and specification. For an already-bound folder, the CLI performs the safe equivalent of a clone through initialization, authenticated fetch, guarded checkout or fast-forward, and upstream setup. It reuses one Git hygiene helper with `bind` so a repository initialized after bind receives the managed `.gitignore` and local exclude blocks while preserving content outside those blocks. The project binding is persisted only after preparation succeeds. Retrying the same repository re-inspects the current state and resumes or returns an idempotent success.

### Steps
| # | Status | Action | Files / Areas Affected | Complexity | Par. |
|---|---|---|---|---|---|
| 1 | Complete | Record the approved plan, behavioral specification, and ADR covering the state matrix, authentication boundary, idempotency, conflicts, and additive contract | `docs/development/`, `docs/specs/`, ADR index | High | --- |
| 2 | Complete | Implement the CLI preparation operation and the shared post-init bind hygiene helper | `scripts/lib/devteam/`, CLI parser and JSON contract | High | A |
| 3 | Complete | Invoke preparation when the project GitHub repository is saved and present progress, success, and actionable conflicts in the app | `app/src/cli/`, `app/src/main/`, preload, shared API, renderer, translations | Medium | A |
| 4 | Complete | Add CLI tests for the Git state matrix, private authentication, retries, upstreams, all-branch fetch, conflicts, and managed files | `tests/` | High | B |
| 5 | Complete | Add app tests for the operation, IPC boundary, save flow, capability gate, progress, and error presentation | `app/test/` | Medium | B |
| 6 | Complete | Update observable CLI and app documentation in English and Portuguese | `README.md`, `README.pt-BR.md`, `CLAUDE.md`, `CLAUDE-md/cli.md` | Low | --- |
| 7 | Complete | Run the repository's scoped review, apply in-scope findings, and re-run required lints and scoped tests | Approved diff only | Medium | --- |

Complexity scale: Low = routine change | Medium = multiple touch points | High = architectural impact
Par. column: steps sharing the same letter can run simultaneously after their dependencies are complete. `---` means the step waits for the preceding work.

### Required behavior
| Local and remote state | Result |
|---|---|
| No local Git, empty remote | Initialize Git, restore bind exclusions, add `origin`, and leave user files uncommitted |
| No local Git, remote has history, local folder has only managed files | Initialize Git, restore exclusions, fetch every remote branch, safely check out the remote default branch, set upstream, and refresh the bind projections |
| No local Git, remote has history, local user files overlap remote paths | Refuse before overwriting and report the conflicting paths |
| Local Git has no `origin` | Validate the histories, add `origin` only when compatible, fetch every remote branch, set upstream where unambiguous, and fast-forward the active branch when clean and safe |
| `origin` names the selected repository | Fetch every remote branch, repair missing upstream tracking, fast-forward the active branch when clean and safe, and succeed idempotently on retry |
| `origin` names another repository | Refuse without changing the remote or persisting the new binding |
| Local and remote histories diverge, or the worktree is dirty where an update is required | Fetch safely, preserve the current state, and return an actionable conflict without merge or rebase |
| Remote tracks machine-local bind artifacts that would collide | Refuse guarded checkout and report the unsafe tracked paths |

### Authentication and Git safeguards
- The GitHub integration token stays inside the CLI and reaches Git only through a one-process HTTP authorization configuration, following the existing `project_step.py` boundary.
- The token is absent from remote URLs, repository configuration, process arguments, result payloads, audit details, and error text.
- Repository-local hooks, credential helpers, external diff, signature verification, lazy fetch, and untrusted filter execution are disabled or isolated for app-initiated preparation commands where Git permits it.
- Fetch covers all remote branches and tags needed for repository state detection. The command does not prune or delete refs.
- The operation validates read access to the repository through the GitHub adapter before mutation, including private repositories. Push permission is not required.
- A partial run is recoverable. Repeating the same repository after `git init`, `origin` creation, fetch, checkout, or upstream setup completes the remaining safe phases.

### Provider parity
- The shared CLI and app behavior applies equally to `claude`, `opencode`, and `codex`.
- If the new mutating command changes provider-native ask rules, `scripts/lib/devteam/permissions.py`, every installer/rendered provider surface, and tests must cover every value in `ALL_PROVIDERS` with a fixture that fails when a provider is added without a case.
- If the final command is covered by an existing ask-rule prefix without widening permissions, the ADR and review must record that conclusion and its test evidence.

### Risks & Dependencies
- **Risk:** local work could be overwritten by checkout or fast-forward. **Mitigation:** inspect the worktree, histories, tracked remote paths, and local path collisions before the corresponding mutation; use fast-forward-only semantics.
- **Risk:** a bind created outside Git lacks repository-local exclusions. **Mitigation:** extract one bind hygiene helper and call it immediately after `git init`, preserving all content outside managed markers.
- **Risk:** a token could leak through Git transport. **Mitigation:** use process-scoped authentication and scrub all command failures before they enter the JSON contract or logs.
- **Risk:** a failed phase could leave Git partially configured. **Mitigation:** make every phase independently detectable and retryable for the same repository.
- **Dependency:** the connected GitHub account must be able to read the selected repository. Push permission is not required.

### Definition of Done
- [x] A bound folder without `.git` is initialized and receives the complete managed ignore and local exclude blocks
- [x] Managed-only local files do not block bootstrap from a remote repository with history
- [x] All remote branches are fetched without pruning, the safe active branch is fast-forwarded, and unambiguous upstream tracking is configured
- [x] A private repository is prepared without persisting or exposing its token
- [x] Retrying the same repository after success or a partial run is idempotent and completes remaining safe work
- [x] A different `origin`, divergent history, unsafe remote-managed artifacts, dirty required update, or path collision leaves user data unchanged and returns an actionable conflict
- [x] No user file is committed, pushed, overwritten, removed, or silently untracked
- [x] Additive JSON, IPC, capability, translation, CLI, and renderer tests pass in the scoped test run
- [x] The provider ask-rule change is implemented and tested across every provider in `ALL_PROVIDERS`
- [x] README and README.pt-BR remain synchronized, observable behavior is documented, and the scoped review findings have been fixed
- [x] Final verification confirms fresh fetched-ref selection, failure-safe `.gitignore` handling, ignored-file protection, and dirty-worktree behavior only when an incoming fast-forward is required
- [x] Regression verification preserves ignored ancestor files and symlinks byte for byte, permits local-ahead and unmatched local branches, and safely reconciles incoming tracked `.gitignore` changes with the managed block
