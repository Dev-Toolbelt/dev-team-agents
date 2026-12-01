# ADR-0082: devteam git is a read-only CLI surface for the desktop app's Git tab

**Date:** 2026-12-01  
**Status:** Accepted  
**Deciders:** dev-team-agents maintainers  
**Applies to:** `scripts/lib/devteam/git_read.py`, `app/src/main/gitIpc.ts`, `app/src/cli/gitOperations.ts`, `app/src/cli/gitCommands.ts`, `app/src/renderer/screens/ProjectGit.tsx`, `app/src/renderer/git/**`

## Context

The desktop app gains a per-project Git tab (`docs/development/git-integration-app-tab.md`). It shows
the project's worktrees, branches, pull requests, the staged and unstaged areas and the commit log,
with per-commit files and diffs. The user asked for a view only: nothing on the tab may change the
repository.

ADR-0011 makes the app a pure client of `devteam <command> --json`, and ADR-0081 already applied that
to Docker. Git raises problems that Docker did not:

- **A read can write.** `git status` refreshes the index stat cache and takes `index.lock`.
- **A read can run code.** A repository's own config, which is not trusted input, can name programs
  that git runs during a read: `core.fsmonitor`, an external diff, textconv, a pager, clean/smudge
  filter drivers, signature verification.
- **A read can reach the network.** Lazy fetch in a partial clone and submodule handling can contact a
  remote.
- **Worktrees.** Agent sessions create and remove linked worktrees under `worktree_path`
  (`.worktrees` by default). The user wants to switch which one the tab shows, and a path the tab acts
  on must not come from the renderer.

## Decision

1. **One CLI surface.** `scripts/lib/devteam/git_read.py` is the only code that reads git or GitHub
   for the app. It is exposed as `devteam git worktrees|status|branches|log|commit|diff|prs`, each with
   `--json`, and every leaf is listed in `compat.py` `READ_ONLY`. The Electron main process never spawns
   `git` or `gh`. Git 2.30 or newer is required, because `rev-parse --end-of-options` needs it; older
   git answers `available: false, reason: git_too_old`.
2. **One runner, an allowlist and fixed guards.** Every git call goes through `run_git()`:
   - **Subcommand allowlist (`ALLOWED_SUBCOMMANDS`):** `status`, `for-each-ref`, `log`, `diff-tree`,
     `diff`, `rev-parse`, `symbolic-ref`. `worktree` only as `worktree list`. `config` only as
     `config --get` or as the exact filter-driver listing
     `config --show-scope --name-only --get-regexp ^filter\.`. `check_argv()` refuses anything else.
   - **Fixed argv on every call:** `--no-pager --no-optional-locks --literal-pathspecs
     -c core.fsmonitor=false -c log.showSignature=false -c protocol.allow=never`.
   - **Per-subcommand flags:** `log` adds `--no-show-signature`. Diff-producing calls add
     `--no-ext-diff --no-textconv --no-color`. Worktree reads (`status` and the unstaged `diff`) add
     `--ignore-submodules=all`, so submodule changes are not shown.
   - **Filter drivers on worktree reads:** before `status` or an unstaged `diff`, the runner lists the
     repository's filter drivers with their config scope and passes `-c filter.<name>.clean=`,
     `.smudge=`, `.process=` and `.required=false` for each driver that has an entry in `local` or
     `worktree` scope. A driver only the user's global or system config defines (Git LFS) stays
     active; one the repository redefines in any key is blanked whole. A driver name containing `=` or a control character cannot be
     neutralised safely, so the read fails closed with `git_failed`.
   - **Environment is an allowlist:** every `GIT_*` variable is dropped except `GIT_CONFIG_GLOBAL`,
     `GIT_CONFIG_SYSTEM`, `GIT_CONFIG_NOSYSTEM` and `GIT_EXEC_PATH`. The runner then sets
     `GIT_TERMINAL_PROMPT=0`, `LC_ALL=C`, `GIT_OPTIONAL_LOCKS=0`, `GIT_NO_LAZY_FETCH=1`,
     `GIT_LITERAL_PATHSPECS=1` and an empty `GIT_ALLOW_PROTOCOL`, which git ranks above repository
     config, so a repository's `protocol.<name>.allow=always` cannot re-enable a transport on git
     2.30 to 2.43, where `GIT_NO_LAZY_FETCH` is ignored.
   - **Process:** argument lists only, never a shell. On Windows, `git` and `gh` are never resolved
     from the current directory. No `fetch`: remote branches are shown "as of the last fetch".
   - **Budgets:** each command has a wall-clock budget (`worktrees` and `prs` 100 s, `log` 40 s, the
     others 16 s; the per-worktree status probe 90 s). When it runs out, the command answers
     `available: false, reason: timeout`. The app's process timeouts (120 s, 45 s and the default
     20 s) sit above these budgets, so the app always gets that answer before it would have to kill
     the process.
3. **Worktree selection is validated, never trusted.** `--worktree <path>` is accepted only when all
   of these hold:
   - after realpath it equals an entry of `git worktree list` computed in the same call;
   - it exists;
   - it is not prunable;
   - it is not bare;
   - its `--git-common-dir` equals the project root's.

   Each failure is a refusal with exit 2 and a `details.reason`: `worktree_not_listed`,
   `worktree_missing`, `worktree_prunable`, `worktree_bare` or `worktree_foreign`. The `worktrees`
   listing does not probe the status of an entry whose common dir differs from the project's; that
   entry reports `dirty_count: null`. `gitIpc.ts` additionally accepts only a path present in the last
   `worktrees` body it received for that project id. Switching changes only what the tab views. The
   selection is held in memory for the app session and never written to disk. `.worktree-session` is
   not read, because it records an agent session's worktree choice, not which worktree is in use.
   `worktree_root` comes from `docker.worktree_path_for_root()`, the one resolver docker and git share.
4. **Every argument is checked against data the CLI produced.**
   - A ref must exactly match the repository's own `for-each-ref` output.
   - A sha must be a full 40- or 64-character hex sha that resolves to a commit.
   - A file path must be in the file list computed for that commit or working-tree state.
   - Values are passed after `--end-of-options` or `--`. The app passes `--query=` and `--file=` in
     the inline form, so a value can never be read as a flag.
5. **Search text never reaches git.** The commit filter is a literal, case-insensitive match done in
   Python over `git log` output, anchored to a tip sha. It scans at most 5,000 commits per call and
   returns `next_skip`. There is no `--grep`/`--author` regex and no argv injection surface.
6. **Pull requests: the GitHub integration first, then `gh`, else a reason.**
   - `remote.origin.url` is read through the runner with `config --get`. It is parsed with
     `pr_refs.parse_remote_url`, and the repository is confirmed against the integration's host with
     the GitHub adapter's `parse_remote`.
   - With a connected integration, the token comes only through the integrations package (ADR-0053's
     "a connected integration" path), and the request uses the adapter's public `pull_requests`
     method.
   - Otherwise, `gh pr list --json` runs only when `gh` is already on `PATH` (it is not a pinned helper
     tool), with `GH_PROMPT_DISABLED=1`, inside an empty temporary directory so no repository-local
     configuration is in play.
   - Every PR URL is rebuilt with `pr_refs.build_link("github_pr", host, repository, number)`. A URL
     from a response is never echoed.
   - The app opens a PR only through `git:openPr`, under ADR-0025's link rules. The handler checks the
     following, and logs every refusal:
     - an app window has focus;
     - the number is in the last `prs` body for that project;
     - `validateTrackerLink` accepts the URL as a `github_pr` on that host;
     - the path is exactly `/<repository>/pull/<number>`;
     - `createLinkRateLimiter` allows the open.
   - GitLab merge requests are out of scope.
7. **Unavailable is not an error.** Missing git, git older than 2.30, a folder that is not a
   repository, a filter driver that cannot be neutralised, or a spent budget: exit 0 with
   `available: false` and a `reason`. Every body, including `log`, `commit`, `diff` and `branches`,
   carries `available` and `reason`. A repository with no commits gives `tip: null`. A refused argument
   is exit 2 with `details.reason`.
8. **Outputs are sanitised.** C0 controls other than tab and newline, C1 controls, and the bidi
   embedding, override and isolate characters (U+202A–U+202E, U+2066–U+2069) are stripped from every
   string field. Invalid UTF-8 is replaced. The renderer still treats every string as plain text.

### Threat model

| Threat | Guard |
|---|---|
| Viewing a repository runs a program its config names | `-c core.fsmonitor=false`; `--no-ext-diff --no-textconv`; `--no-pager`; filter drivers blanked with `required=false` on worktree reads, failing closed on unsafe names; `-c log.showSignature=false` and `--no-show-signature` (no gpg or ssh verifier); `gh` run in an empty temporary directory |
| Viewing a repository writes to it | `--no-optional-locks` and `GIT_OPTIONAL_LOCKS=0`; subcommand allowlist with `worktree list` and two `config` read forms only |
| Viewing a repository reaches the network | `-c protocol.allow=never`; `GIT_ALLOW_PROTOCOL=` (empty, overrides repository `protocol.<name>.allow`); `GIT_NO_LAZY_FETCH=1`; `--ignore-submodules=all`; no `fetch` on the allowlist |
| The inherited environment redirects git (`GIT_DIR`, `GIT_WORK_TREE`, `GIT_CONFIG_PARAMETERS`, …) | `GIT_*` environment allowlist |
| A user value is read as a flag, pathspec or regex | `--end-of-options` and `--`; `--literal-pathspecs` and `GIT_LITERAL_PATHSPECS=1`; inline `--query=` and `--file=`; search done in Python, never in argv; refs, shas and paths checked against CLI output |
| The renderer steers a read to another directory or repository | Project id resolved from the registry; worktree path checked against the last listing in main and again in the CLI (listed, exists, not prunable, not bare, same common dir) |
| A planted executable is picked up from the current directory (Windows) | `_which()` never resolves `git` or `gh` from the current directory |
| Hostile text in commit messages, paths, names or diffs (terminal escapes, bidi spoofing, HTML) | C0, C1 and bidi controls stripped; plain-text rendering; no `dangerouslySetInnerHTML` |
| A hostile PR URL, or a link opened without a user gesture | URL rebuilt by `pr_refs.build_link`; `git:openPr` under ADR-0025 with the focus check, `validateTrackerLink`, an exact path match, the rate limiter and refusal logging |
| A slow repository or network hangs the tab | Per-command budgets answering `reason: timeout` before the app's own timeouts |

**Provider parity:** out of scope. These are read-only CLI subcommands consumed by the desktop app. No
bind, sync, installer, render engine, hook, agent, command or skill uses them, and nothing writes, so
no `permissions.py` ask rule exists. If an agent-facing use is added, parity comes back into scope.

## Consequences

### Positive
- One tested owner for git reads, inside the `--json` contract that `tests/test_json_contract.py`
  sweeps.
- A cloned repository cannot make the app run its programs, write its index or reach the network by
  being viewed.
- Worktrees that agent sessions create and tear down are visible, without giving the renderer a path
  argument.

### Negative
- Every view is a CLI process start plus one or more git calls. The 10-second auto-refresh is
  therefore limited to the viewed worktree's `status`. The per-worktree statuses in the Worktrees list
  are capped at 30, bounded by a 90-second budget, and refreshed only on demand.
- Submodule changes do not appear in Changes (`--ignore-submodules=all`), and a repository whose
  filter driver name cannot be neutralised shows its working tree as unavailable.
- Git older than 2.30 is not supported.

### Neutral
- `--json` bodies are additive-only after release (ADR-0014).

## Alternatives Considered

| Alternative | Why rejected |
|-------------|-------------|
| Spawn `git`/`gh` from the Electron main process | A second git runner and GitHub client outside the `--json` contract; the app would own rules, which ADR-0011 forbids |
| A git library (isomorphic-git, nodegit, libgit2) | A new native dependency in a signed app, and behaviour that drifts from the user's real `git` (config, worktrees, sparse checkouts) |
| Filter commits client-side over loaded pages | With 50-commit pages it silently misses commits not yet loaded |
| `git log --grep/--author` for the filter | User text becomes git regex arguments, and the semantics of combining `--grep` and `--author` differ from "matches any field" |
| Persist the viewed worktree per project | Agent sessions remove worktrees on merge, so a saved path would routinely point at nothing |

## Amendments

### 2026-12-01 — one write leaf for cleanup

[ADR-0084](0084-devteam-git-cleanup-removes-stale-branches-and-worktrees-after-a-preview-and-an-explicit-confirmation.md) adds `devteam git cleanup`, a write leaf with a preview, a digest-checked apply and explicit confirmation in the app. Every leaf this ADR lists stays read-only and in `READ_ONLY`, and the cleanup runner keeps this ADR's environment and `-c` guards.
