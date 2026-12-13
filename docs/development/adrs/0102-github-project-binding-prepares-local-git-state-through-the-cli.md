# ADR-0102: GitHub project binding prepares local Git state through the CLI

**Date:** 2026-12-12
**Status:** Accepted
**Deciders:** User and dev-team-agents maintainers
**Applies to:** `scripts/lib/devteam/integrations/*.py`, `scripts/lib/devteam/git_prepare.py`, `scripts/lib/devteam/bind.py`, `scripts/lib/devteam/permissions.py`, `app/src/cli/*`, `app/src/main/ipc.ts`, `app/src/preload/index.ts`, `app/src/renderer/integrations/*`

## Context

ADR-0023 made a project's GitHub repository a committed integration setting and kept every network call in the CLI. Saving that setting does not prepare the local folder. A user may still need to initialize Git, restore exclusions that bind could not install before `.git` existed, add or validate `origin`, authenticate a private fetch, fetch remote refs, choose the remote default branch, set upstream tracking, and fast-forward local history.

The desktop app cannot own that logic under ADR-0011 and ADR-0015. The workflow project step cannot be reused unchanged because it creates or reuses an empty remote and deliberately refuses a remote with commits. Project integration must connect an existing repository using read access only.

Git preparation can overwrite local files, mutate an enclosing repository, execute local Git configuration, or expose the integration token. The safe automation boundary belongs in the CLI contract.

## Decision

The CLI adds `devteam integration prepare <name> <key> <value> --path <project> [--json]`. The adapter declares which project field supports preparation. GitHub's `repository` field is the first. The app remains descriptor-driven and calls this operation for a field that declares preparation support.

Preparation persists the project integration setting only after every required Git phase succeeds. The result carries the updated integration view and ordered preparation phases. Expected conflicts use the standard error envelope with a stable reason and bounded path details. The command joins provider-native ask rules for every provider in `ALL_PROVIDERS`.

The target repository must already exist and require only read access. The command never creates a repository, commits, pushes, prunes, deletes, merges, rebases, or replaces a remote.

Each invocation derives progress from Git state. It may initialize Git, restore bind exclusions, add `origin`, fetch every remote branch plus tags, check out the remote default branch when no local commit exists, set an unambiguous upstream, and fast-forward a clean active branch when its tip is an ancestor of the upstream. A retry resumes safely. A different `origin`, divergent history, a required dirty update, or a path collision is a conflict.

A folder without its own repository is initialized only when it is not inside an enclosing repository. One shared bind hygiene function writes the managed `.gitignore` and checkout-local exclude blocks while preserving content outside their markers. Non-overlapping user files remain untracked. Machine-local artifacts do not block checkout unless the remote tracks the same unsafe paths. A `.gitignore` containing only the managed block may be replaced by the remote version and have that block reapplied.

The integration token reaches Git only through process-scoped HTTP authorization. It never enters the remote URL, configuration, argv, JSON, logs, or audit details. Git uses filtered environment and isolated system/global configuration, disables credential helpers and prompts, and prevents local URL rewrites from redirecting authentication.

## Consequences

### Positive
- One project-integration action completes every safe local Git setup step.
- Existing private repositories work with read permission only.
- Retrying recovers partial preparation, and late `git init` restores bind exclusions.

### Negative
- The integration surface gains a mutating command and provider ask rules.
- Conflicting files, histories, remotes, and unsafe tracked artifacts still require a user decision.
- Secure fetch needs a dedicated Git runner.

### Neutral
- ADR-0082's Git tab remains read-only because this write belongs to integration setup.
- Non-overlapping local files may remain untracked; preparation does not decide whether to commit them.

## Alternatives Considered

| Alternative | Why rejected |
|-------------|-------------|
| Extend `integration config set` to mutate Git | Existing callers could not distinguish mapping from repository preparation. |
| Implement preparation in Electron | It would duplicate CLI policy and violate the app's CLI-client boundary. |
| Run `git clone` into the bound folder | The folder already contains bind artifacts and may contain user files. |
| Automatically merge, rebase, replace `origin`, commit, or push | Each action chooses between competing data or publishes work beyond repository selection. |
| Reuse the workflow project step | It rejects the existing-history case this feature must support. |
