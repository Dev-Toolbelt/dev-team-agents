---
status: Implemented
adr: ADR-0082
mockup: git-tab-mockup.html (layout review artifact, not shipped)
---

## Architecture plan — the per-project "Git" tab

**Status:** Implemented — evidence: commits 6144db3..9dad47e merged into main from app/git-tab, ADR-0082, scoped CLI and app tests passing; visual check (step 8) run on 2026-12-01 in dark mode at the default window size, which found one bug fixed in b113e1f (a merged PR still flagged as draft showed the Draft badge)

A read-only view of a bound project's git state in the desktop app: its worktrees (with quick switching of which one the tab
views), branches (local and remote, current one marked), pull requests, the staged and unstaged areas, and the commit log with
per-commit files and per-file diffs. It follows the per-project "Environment" tab (`docker-integration-app-tab.md`, ADR-0081)
in placement, wiring and states, and adds no design language.

### 1. Hard constraint — read-only

Nothing on this tab changes the repository, its refs, its index, its worktrees, its config or any remote. "Switching
worktree" changes only which checkout the tab **views**; it never runs `checkout`, `switch`, or `worktree add/remove/prune/lock`.

> **Amended by [ADR-0084](adrs/0084-devteam-git-cleanup-removes-stale-branches-and-worktrees-after-a-preview-and-an-explicit-confirmation.md):** the tab is no longer read-only as a whole. Branch and worktree cleanup (§ 7) is the one write, behind a preview and an explicit confirmation. The rules above still hold for every read path and for the rest of the tab.

| Rule | How it is enforced |
|---|---|
| No mutating control in the UI | No checkout, switch, stage, unstage, discard, commit, push, pull, fetch, merge, delete, create-branch, create-PR, add/remove/prune/lock-worktree control. A render test fails on any button whose accessible name carries one of those verbs |
| Only read subcommands reach git | One runner in the CLI (`git_read.py`) with an allowlist: `status`, `for-each-ref`, `log`, `diff-tree`, `diff`, `rev-parse`, `symbolic-ref`; `worktree` only as `worktree list`; `config` only as `config --get` or `config --show-scope --name-only --get-regexp ^filter\.`. A unit test records every argv the module produces and fails on anything else |
| No index or lock writes | `git status` can rewrite `.git/index` under `index.lock`. Every call runs with `--no-optional-locks` and `GIT_OPTIONAL_LOCKS=0`. A test asserts the index mtime of every worktree is unchanged after a full tab load |
| No network from git | `fetch`, `ls-remote` and `remote update` are not on the allowlist; every call passes `-c protocol.allow=never` and sets `GIT_NO_LAZY_FETCH=1`; worktree reads add `--ignore-submodules=all`. Remote branches are shown "as of the last fetch", with the `FETCH_HEAD` time when it exists |
| No code execution from repo config | A repository's config can name programs git runs on a read (`core.fsmonitor`, external diff, textconv, pager, filter drivers, signature verifiers). Every call passes `--no-pager -c core.fsmonitor=false -c log.showSignature=false`; `log` adds `--no-show-signature`; diff-producing calls add `--no-ext-diff --no-textconv --no-color`; worktree reads blank the `clean`/`smudge`/`process` of every filter driver with an entry in `local` or `worktree` config scope, with `required=false` (the user's global and system drivers, such as Git LFS, stay active), failing closed (`git_failed`) on a driver name containing `=`. `gh` runs in an empty temporary directory. A test plants such scripts in a fixture repo and asserts they never ran |
| No redirection through the environment or the path | `GIT_*` variables are dropped except `GIT_CONFIG_GLOBAL`, `GIT_CONFIG_SYSTEM`, `GIT_CONFIG_NOSYSTEM`, `GIT_EXEC_PATH`; `--literal-pathspecs` and `GIT_LITERAL_PATHSPECS=1` on every call; on Windows `git` and `gh` are never taken from the current directory |
| Argument arrays, never shell strings | `subprocess.run([...], shell=False)` in the CLI; `execFile` with an argv array in the app (`cli/invoke.ts`); the app passes `--query=` and `--file=` inline so a value is never read as a flag |
| Repository path is never taken from the renderer | The renderer sends a registered project id; `main/gitIpc.ts` resolves the root from the registry (`resolveProject`, as `dockerIpc.ts` does). A worktree is selected only by a path the CLI itself listed (§ 5.3) |
| Refs, shas, paths, worktrees and search text are validated | § 5.3 |
| A slow repository cannot hang the tab | Per-command wall-clock budgets in the CLI (`worktrees` and `prs` 100 s, `log` 40 s, others 16 s; per-worktree status probe 90 s) answer `available: false, reason: timeout` before the app's process timeouts (120 s, 45 s, default 20 s) |

### 2. Data source decision (ADR required)

**Decision: a new read-only `devteam git` CLI subcommand group, called by the app with `--json`.** The main process never
runs `git` or `gh` itself.

| Option | Verdict | Why |
|---|---|---|
| **A. `devteam git …` subcommands (`--json`)** | **Chosen** | ADR-0011 makes the app a pure client of the CLI. ADR-0081 already applied that to Docker. The CLI has tested git runners (`branch_overlap._git`, `check._git`), the GitHub integration and the ADR-0053 token path, so the PR fetch reuses them. `tests/test_json_contract.py` sweeps the new commands automatically |
| B. `git`/`gh` spawned from the Electron main process | Rejected | A second git runner and GitHub client in another language, outside the `--json` contract; the app would own rules, which ADR-0011 forbids |
| C. A library (isomorphic-git, nodegit, libgit2) | Rejected | New native dependency in a signed app, behaviour that drifts from the user's real `git` (config, worktrees, sparse checkouts) |

**ADR Trigger Rule:** yes. It affects the CLI, the app and the security model, and the read-only and worktree-selection
guarantees are non-obvious. Plan step 1 writes it with `new-adr.sh` (next number after 0081), with an `**Applies to:**` line for
`scripts/lib/devteam/git_read.py`, `app/src/main/gitIpc.ts` and `app/src/cli/gitOperations.ts`.

**Provider Parity Rule: out of scope, by decision.** This adds read-only CLI subcommands consumed by the desktop app. It touches
no `bind`/`sync`/`unbind`/`doctor`/`migrate`, installer, render engine, hook, agent, command or skill, and needs no
`permissions.py` ask rule because nothing writes. The PR parity checkbox records the exclusion with this reason. Parity comes
back into scope if an agent-facing use is added later.

**Compatibility:** the `--json` bodies below are additive-only after release (ADR-0014).

### 3. Placement and naming

- **Where.** A sixth trigger in `ProjectSettings.tsx`'s `TabsList`, after Environment:
  Preferences · Plugins · Integrations · Credentials · Environment · **Git**. The `tab` union gains `'git'`.
- **Mount rule.** As Environment: `gitVisited` flag, mounted on first visit, then `forceMount` + `data-[state=inactive]:hidden`,
  which keeps the viewed worktree, the sub-tab, loaded pages and the expanded commit.
- **No dirty count, no running guard.** Nothing is a draft or an action; it never reports `onRunningChange`.
- **Active prop.** `active={active && tab === 'git'}` drives loading and auto-refresh (§ 8).
- **Sub-tabs.** A second `Tabs` with `variant="line"`: **Commits · Pull requests · Changes · Branches · Worktrees**. Opens on
  **Commits**. The active tab shows an orange indicator and icon (Octicons, bundled in `octicons.tsx`).
- **Code identifiers.** `ProjectGit` in `app/src/renderer/screens/ProjectGit.tsx`; pieces under `app/src/renderer/git/`:
  `RepoBar.tsx` (with `WorktreePicker`), `BranchesPanel.tsx`, `PullRequestsPanel.tsx`, `ChangesPanel.tsx`, `CommitsPanel.tsx`,
  `CommitFiles.tsx`, `WorktreesPanel.tsx`, `DiffView.tsx`, `format.ts`.

### 4. Layout

```
[Repo bar   ]  Worktree [.worktrees/feat/invoice-export ▾] · branch feat/invoice-export · ↑2 ↓0 · 5 changed   [Refresh] Updated 14:32:05
[Notice     ]  (Alert: detached HEAD, operation in progress, viewed worktree gone, not a repo, git missing)
[Sub-tabs   ]  Commits · Pull requests · Changes (5) · Branches · Worktrees (4)
[Panel      ]  one of the five panels below
```

| Panel | Content |
|---|---|
| Branches | Local and Remote sections. Row: name (mono), Current badge (HEAD of the **viewed** worktree), Default badge, "In worktree" badge with the path in a tooltip, upstream + ahead/behind, Upstream gone badge, last commit short hash and subject, relative date. Filter input. Selecting a row opens Commits for that ref (no checkout). Remote heading: "origin, as of the last fetch (<time>)" |
| Pull requests | State select (Open · Merged · Closed · All) and an always-visible search over title and body (client-side, case-insensitive literal, over the PRs already loaded). Row: `#number`, title, head → base, author, state/draft badge, updated. A row click or Enter opens `PrDialog` (number, state, author, dates, badges and the body as text, no raw HTML, images not loaded); "Open on GitHub" opens the PR through main. A PR whose head is the viewed worktree's branch is marked. Source line: "via the GitHub integration" or "via the GitHub CLI". The body comes from the `body` field of `devteam git prs` ([CLI reference](../../CLAUDE-md/cli.md)) |
| Changes | Staged, Untracked, Unstaged (Conflicted first when present) of the **viewed** worktree. Row: status marker (icon per status: dashed unfilled for untracked, solid for conflicted, tinted for the rest; the status word is its tooltip), path (`old → new` for renames), `+a −d`. The whole row is the toggle (`aria-expanded`) for the shared `DiffView`, with no separate "View diff" control. Untracked rows show "No earlier version to compare". Empty: "Working tree clean" |
| Commits | Filter input ("Filter by message, hash or author") left of the Branch select (default: the viewed worktree's HEAD; any local or remote branch). Row: 7-char hash + copy button, subject, author name, date and time. The whole row toggles the expansion (same pattern as Changes): full message, parents, file list with per-file diff toggle. "Load 50 more" at the end |
| Worktrees | One row per worktree: path (relative to the project for paths inside it, `~`-abbreviated otherwise), branch (or `detached at <short>`), Main checkout badge, Viewing badge, devteam task badge for paths under the `worktree_path` preference, clean / `n changed`, ahead/behind, Locked (with reason) and Prunable badges. Selecting a row views that worktree and opens Changes. Prunable rows cannot be selected. A Docker icon on a row whose path holds a Docker stack (matched by the stack's `worktree`, read through the existing `docker status` IPC) switches to the Docker tab focused on that group. The repo bar's picker is labelled "Worktree" |

### 5. CLI contract (`devteam git`)

All subcommands take `--path <dir>` (the registered project root, default cwd) and `--json`. All except `worktrees` accept
`--worktree <path>`; absent means `--path` itself. All are reads. Every body carries `available` and `reason`: exit 0
with `available: false` when git is missing or older than 2.30, the folder is not a repository, a filter driver cannot be
neutralised (`git_failed`), or the command's budget ran out (`timeout`) (ADR-0081 § 8 pattern). A repository with no
commits gives `tip: null`. Exit 2 with `details.reason` for a refused argument.

#### 5.1 Commands and git calls

| Command | Body (fields beyond the envelope) | Git call(s) |
|---|---|---|
| `git worktrees` | `available`, `reason`, `common_dir`, `worktree_root` (resolved `worktree_path` preference), `worktrees[] {path, display_path, main, branch\|null, head, detached, locked, locked_reason, prunable, prunable_reason, devteam_task, dirty_count\|null, ahead\|null, behind\|null, upstream\|null}`, `truncated` | `worktree list --porcelain -z`; per listed, existing worktree: `status --porcelain=v2 --branch -z --untracked-files=normal` (cap § 5.2) |
| `git status` | `available`, `reason`, `worktree`, `head {branch\|null, sha, detached}`, `upstream {name, ahead, behind}\|null`, `operation` (`null`/`merge`/`rebase`/`cherry-pick`/`revert`/`bisect`), `staged[]`, `unstaged[]`, `untracked[]`, `conflicted[]`, `truncated` | `status --porcelain=v2 --branch -z --untracked-files=normal`; operation from marker files under `rev-parse --git-dir` |
| `git branches` | `current`, `detached`, `default_remote_head`, `local[] {name, sha, subject, committed_at, upstream, ahead, behind, gone, worktree}`, `remote[] {remote, name, sha, subject, committed_at}`, `fetched_at\|null`, `truncated` | `for-each-ref -z --format=… refs/heads refs/remotes` (`%(upstream:track)`, `%(worktreepath)`); `FETCH_HEAD` mtime. `current` is relative to the selected worktree |
| `git log` | `ref`, `tip`, `query\|null`, `commits[] {sha, short, parents[], author_name, authored_at, committed_at, subject}`, `next_skip\|null`, `scanned`, `has_more` | `log -z --format=%H%x1f%P%x1f%an%x1f%aI%x1f%cI%x1f%s%x1f%b --skip=N -n <n> --end-of-options <tip>` (body only read when `--query` is set) |
| `git commit` | `sha`, `short`, `parents[]`, `author_name`, `authored_at`, `committer_name`, `committed_at`, `message`, `compared_to` (`parent`/`first_parent`/`root`), `files[] {path, orig_path, change, additions, deletions, binary}`, `truncated` | `log -1 --format=…%B`; `diff-tree -r -z -M --numstat --name-status --root <sha>`, or `<sha>^1 <sha>` for merges |
| `git diff` | `path`, `orig_path`, `binary`, `untracked`, `text`, `lines`, `truncated` | Commit: `diff -M --no-ext-diff --no-textconv --no-color <parent\|empty-tree> <sha> -- <path>`; staged: `diff --cached … -- <path>`; unstaged: `diff … -- <path>`; untracked: no git call, `untracked: true` |
| `git prs` | `available`, `source` (`integration`/`gh`/`null`), `reason`, `repository`, `prs[] {number, title, author, state, draft, head, base, created_at, updated_at, url}`, `truncated` | § 6 |

`short` is always `sha[:7]`, not `%h` (which grows when ambiguous). **The copy button copies exactly those 7 characters**, the
text the user sees.

#### 5.2 Limits

| Item | Cap | Over the cap |
|---|---|---|
| Worktrees listed | 100 | `truncated: true` |
| Worktrees with a status check | first 30 (main first, then viewed, then by path) | `dirty_count: null`, shown as "Not checked" |
| Status entries | 2,000 per list | `truncated: true` |
| Branches | 2,000 | `truncated: true` |
| Log page | 50 (decided; CLI max 200) | `has_more` |
| Search scan per call | 5,000 commits | `next_skip` set, "Search further" |
| Files per commit | 1,000 | `truncated: true` |
| Diff body | 512 KB or 5,000 lines | Cut, `truncated: true` |
| Command wall-clock budget | `worktrees` and `prs` 100 s, `log` 40 s, others 16 s; per-worktree status probe 90 s | `available: false`, `reason: timeout`. App process timeouts: 120 s (`worktrees`, `prs`), 45 s (`log`), 20 s default |

#### 5.3 Argument validation (in the CLI, repeated in `gitIpc.ts`)

- **Worktree** (`--worktree`): must equal, after `realpath`, the `path` of an entry in this project's own `worktree list`
  output computed in the same call, must not be prunable or bare, must be an existing directory, and its
  `rev-parse --git-common-dir` must equal the project root's common dir (a forged `gitdir` file cannot redirect the tab to
  another repository). Refusal reasons: `worktree_not_listed`, `worktree_missing`, `worktree_prunable`, `worktree_bare`,
  `worktree_foreign`. The `worktrees` listing skips the status probe for an entry whose common dir differs (`dirty_count: null`). `gitIpc.ts` accepts only a path present in the last `worktrees` body it received for that project id;
  an unknown path triggers one `worktrees` reload, then a refusal. The renderer never supplies a free path.
- **Ref** (`--ref`): exact match against this repo's own `for-each-ref` output, passed after `--end-of-options`. Revision syntax
  (`main~3`, `@{-1}`, `..`) is refused.
- **Sha** (`--sha`, `--tip`): `^[0-9a-f]{40}$` or `^[0-9a-f]{64}$`, verified with `rev-parse --verify --quiet --end-of-options <sha>^{commit}`.
- **Path** (`--file`): must appear in the file list the CLI computes for that same commit or working-tree state at call time,
  passed after `--`.
- **Search text** (`--query`): 1–200 characters after trimming, no control characters (exit 2 otherwise). It is **never passed to
  git**: matching happens in Python (§ 5.5), so there is no regex, pathspec or option injection and no regex-cost attack.
- **Output sanitizing:** C0 control characters other than tab and newline, C1 controls, and bidi embedding/override/isolate
  characters (U+202A–U+202E, U+2066–U+2069) are stripped from every string; invalid UTF-8 becomes U+FFFD. The renderer treats all of it as plain text (no `dangerouslySetInnerHTML`).

#### 5.4 Pagination

Keyset by tip, offset within it. The first `git log` call resolves the ref to `tip` and returns it; "Load 50 more" sends
`--tip <sha> --skip <next_skip>`, so new commits never shift or duplicate a page. When the ref's sha moves away from `tip`,
the panel shows "New commits on <ref> since this list loaded. Reload" instead of mixing histories. `limit + 1` is fetched to
compute `has_more` without a count.

#### 5.5 Commit filter

**Decision: CLI-side search over the tip-anchored history, literal and case-insensitive, matched in Python.**

| Option | Verdict |
|---|---|
| Client-side over loaded pages | Rejected: with 50-commit pages it silently misses everything not yet loaded, which reads as "no such commit" |
| `git log --grep/--author` | Rejected: user text becomes git regex arguments (option/regex injection surface, regex cost), and `--grep`/`--author` combination semantics differ from "matches any field" |
| **Python filter over `git log` output** | **Chosen**: one literal matcher, no user text in argv, same paging model |

- A commit matches when the query is a case-insensitive substring of the subject, body or author name, or, when the query is
  4–40 hex characters, a prefix of the sha.
- `git log --query q --tip T --skip S` reads up to 5,000 commits from offset `S`, returns up to 50 matches, `scanned`, and
  `next_skip` (the offset after the last commit examined). "Load more" continues from `next_skip`; when the scan cap is hit
  before 50 matches the panel says "No more matches in the last <n> commits. Search further".
- The renderer debounces input (300 ms), cancels the stale request, and resets to page 1 on every query or branch change.
  Clearing the filter returns to plain paging. The anchored `tip` is kept, so filtered and unfiltered views agree.

### 6. Pull requests source and degraded states (decided)

1. **GitHub integration first:** `remote.origin.url` is read through the runner (`config --get`) and parsed with
   `pr_refs.parse_remote_url` and the GitHub adapter's `parse_remote`; with a connected integration, the adapter's public
   `pull_requests` method fetches the list, the token coming only through the integrations package (ADR-0053).
2. **Then `gh`** when on `PATH`: `gh pr list -R <owner/name> --state <s> --limit <n> --json number,title,author,state,isDraft,headRefName,baseRefName,createdAt,updatedAt,url`,
   `GH_PROMPT_DISABLED=1`, run inside an empty temporary directory. `gh` is not a pinned helper tool, so it is used only when
   already installed.
3. **Else** `available: false` with a reason; the rest of the tab is unaffected.

| `reason` | Panel shows |
|---|---|
| `no_remote` | "This repository has no `origin` remote." |
| `not_github` | "Pull requests are shown for GitHub remotes. `origin` points at <host>." (GitLab merge requests are out of scope) |
| `no_source` | "Connect the GitHub integration in Integrations, or install and sign in to the GitHub CLI (`gh auth login`), then press Refresh." |
| `gh_unauthenticated` | "The GitHub CLI is not signed in. Run `gh auth login`, then press Refresh." |
| `unreachable` / `rate_limited` / `timeout` | "GitHub did not answer (<reason>). Try again later." with Try again |

PRs are repository-wide, so switching worktree does not refetch them; it only moves the "this worktree's branch" marker. URLs
are rebuilt with `pr_refs.build_link("github_pr", …)`, never echoed. The open button calls `git:openPr`, which follows
ADR-0025: it requires a focused app window, looks the number up in the last `prs` body, runs `validateTrackerLink`, requires
the exact `/<repository>/pull/<number>` path, applies `createLinkRateLimiter`, logs every refusal, then opens the canonical URL.

### 7. Worktrees

- **Source of truth:** `git worktree list --porcelain` from the project root, nothing else. It already contains the main
  checkout, every linked worktree wherever it lives, and the `locked` / `prunable` flags.
- **Default view:** the registered project root (the bound checkout). If the root is itself a linked worktree, it is still the
  default, and the main checkout appears as another row.
- **Selection is per project, in memory, for the app session.** It is not written to disk: worktrees are created and torn down
  by agent sessions (the worktree skill's finalization removes them on merge), so a persisted path would routinely point at
  nothing. Reopening the app shows the project root.
- **The viewed worktree disappears** (removed, or now prunable) on any reload: the tab switches to the project root and shows an
  info Alert "<label> no longer exists" with "Showing <project folder> instead" (§ 13 #12). Its loaded data is dropped.
- **What follows the selection:** Changes, the repo bar, the Current badge in Branches, the default ref in Commits, and the PR
  marker. Commit details and diffs of commits are object-store reads and do not depend on it; staged/unstaged diffs do.
- **dev-team-agents conventions:**
  - `worktree_path` (resolved by `docker.worktree_path_for_root()`, the resolver docker and git share; default `.worktrees`) is read only to label a worktree
    under `<root>/<worktree_path>/` as a devteam task worktree and to show its path relative to the project
    (`.worktrees/<context>/<title>`). It never decides what is listed.
  - `.dev-team-agents/.worktree-session` is **not read**. It records an agent session's worktree yes/no decision and base branch,
    not which worktree is in use or by whom, and it is transient; using it would show a guess as a fact.
  - Docker stacks of worktrees stay in the Environment tab. The Docker icon in the table above is the only link between the two tabs.
- **Cleanup (ADR-0084).** The Branches and Worktrees sub-tabs show a banner with the count of stale branches or worktrees and a
  **Clean up…** button. It opens a preview dialog that lists exactly what will be deleted and what is skipped, with a reason for
  each. Apply stays disabled until the user ticks a confirmation. Remote branches are offered only when the GitHub integration
  is connected. The candidate rules, the write path and the ask rules are in ADR-0084; this tab only shows them.

### 8. Refresh strategy

| Trigger | Reloads |
|---|---|
| Tab activated (first time and every return) | `worktrees`, then `status` and `branches` for the viewed worktree |
| Worktree switched | `status`, `branches`; Commits page 1 for the new HEAD if Commits was opened; caches keyed by worktree for status-dependent data |
| Sub-tab first opened | Commits → page 1; Pull requests → `prs`; Worktrees → uses the activation load |
| Refresh button | `worktrees`, `status`, `branches`, and the visible sub-tab's data |
| Auto-refresh every 10 s | `status` of the viewed worktree only, while `active`, window visible, previous call settled and last call succeeded. A changed `head.sha` triggers one `branches` reload and the "New commits" notice. `worktrees` is not auto-refreshed (one status per worktree is too costly every 10 s) |
| Commit expanded / commit diff opened | Cached per sha and per (sha, path) for the life of the tab |
| Staged/unstaged diff opened | Never cached |
| PRs | Never automatic after the first load |

A reload never blanks the screen (`useOperation`'s `refreshing`, the `lastGood` pattern from `ProjectPlugins`).

### 9. States

| State | Display |
|---|---|
| First load | `Loading what="devteam git status"` |
| CLI failure, no data / with data | `Problem` + Try again / `Problem` above stale data, auto-refresh stops until a manual Refresh |
| `git` missing or older than 2.30 | Alert "Git is not installed" / "Git is too old; 2.30 or newer is needed"; no sub-tabs |
| Not a repository | Empty state "This project folder is not a git repository" |
| No commits | Branches and Commits empty ("No commits yet"); Changes works |
| Detached HEAD | Repo bar `detached at <short>`; Commits defaults to HEAD's sha |
| Operation in progress | Warning Alert "A rebase is in progress in this worktree" (or merge, cherry-pick, revert, bisect) |
| Viewed worktree gone | Info Alert, back to the project root (§ 7) |
| Only one worktree | Worktree picker shows the single entry, disabled; Worktrees panel lists it with a note on how agents create more |
| Locked / prunable worktree | Badges; prunable rows are not selectable and are excluded from the picker |
| Conflicted files | Conflicted section first, destructive `U` badge |
| Binary / truncated / untracked diff | "Binary file, no text diff" / cap line / "No earlier version to compare" |
| Filter with no matches | "No commits match "<q>" in the last <scanned> commits." + Search further when `next_skip` is set |

### 10. App wiring (IPC contract)

| Layer | File | Content |
|---|---|---|
| CLI wrappers | `app/src/cli/gitOperations.ts`, `app/src/cli/gitCommands.ts` | `gitWorktrees`, `gitStatus`, `gitBranches`, `gitLog`, `gitCommit`, `gitDiff`, `gitPrs`; argv built from typed inputs; JSON through `parse.ts` |
| Shared types | `app/src/shared/api.ts` | `GitWorktrees`, `GitStatus`, `GitBranches`, `GitLogPage`, `GitCommitDetail`, `GitDiff`, `GitPrs`, `GitDiffTarget = {kind:'commit', sha} \| {kind:'staged'} \| {kind:'unstaged'}`, `GitLogRequest {ref?, tip?, skip, query?}`; `CHANNELS.git*` |
| Main | `app/src/main/gitIpc.ts` | `createGitHandlers(deps)` with injected side effects + `registerGitIpc`. Resolves project id → root; holds per project the last `worktrees`, `branches`, per-commit file lists and `prs`; re-validates worktree, ref, sha, path and query before calling the CLI |
| Preload | `app/src/preload/index.ts` | `gitWorktrees(projectId)`, `gitStatus(projectId, worktree)`, `gitBranches(projectId, worktree)`, `gitLog(projectId, worktree, request)`, `gitCommit(projectId, sha)`, `gitDiff(projectId, worktree, target, path)`, `gitPrs(projectId, state)`, `gitOpenPr(projectId, number)`; arguments coerced as the Docker ones are |
| Renderer | `ProjectGit.tsx`, `renderer/git/*` | Panels of § 4; copy via `navigator.clipboard.writeText(short)` with the `CommandBox` fallback (selectable text when the clipboard is refused) |

Channels: `git:worktrees`, `git:status`, `git:branches`, `git:log`, `git:commit`, `git:diff`, `git:prs`, `git:openPr`, all
returning `OperationResult<T>`.

### 11. Accessibility and responsive behaviour

As the Environment tab (§ 9–10 there): real tables with `caption.sr-only`, icon plus word on every badge, `aria-label` on
icon-only buttons (`Copy hash 3f9a2c1`), `aria-expanded` on commit rows and diff toggles, diffs in a keyboard-scrollable
`<pre tabIndex={0}>` with `max-h-[min(28rem,55vh)]`, `+`/`−` gutter characters besides colour. The worktree picker is a native
`<select>` (`SELECT_CLASS`) labelled "Worktree"; switching announces "Viewing <display_path>" through one `role="status"`.
Minimum window 1024 × 680; tables scroll inside their Card, never the page.

### 12. Test plan

| Layer | Test | Covers |
|---|---|---|
| CLI | `tests/test_git_cli.py` (fixture repos in `tmp_path`) | Every body shape; detached HEAD; empty repo; merge and root commits; rename; binary; conflicted; untracked; truncation caps; tip-anchored paging |
| CLI worktrees | same file | Main + linked worktrees inside and outside `.worktrees/`; locked with reason; prunable (directory deleted); `--worktree` for each subcommand; refusal of a path not listed, a prunable one, a symlink to another repo, and a forged `gitdir` pointing at a second repository |
| CLI search | same file | Subject/body/author substring, hex prefix, case folding, 5,000 scan cap with `next_skip`, paging across matches, query with control characters or 201 characters exits 2, query never appears in recorded argv |
| CLI security | same file | argv allowlist recorder (`worktree` only with `list`); index mtime unchanged in every worktree; planted `core.fsmonitor` and `diff.external` never run; revision-syntax ref, short sha, unknown path refused; control characters stripped |
| CLI PRs | same file, fake `gh` on `PATH`, stubbed integration | Integration preferred over `gh`; `gh` absent/unauthenticated; `not_github`; `no_remote`; URL rebuilt, not echoed |
| JSON contract | `tests/test_json_contract.py` (automatic) | Envelope and exit codes |
| App main | `app/test/gitIpc.test.ts` | Unknown project refused; worktree not in last body refused after one reload; renderer path not in last file list refused; `openPr` only for a listed number |
| App unit | `app/test/gitFormat.test.ts` | Change-letter map, dates, `+a −d`, diff line classes, `display_path` |
| App render | `app/test/projectGit.test.tsx` + `app/test/fixtures/fake-devteam-git.mjs` | Each § 9 state; opens on Changes; Current follows the viewed worktree; switching worktree reloads Changes; viewed worktree disappearing falls back with the Alert; branch row opens its log; Load more anchors to `tip`; filter debounces and resets paging; copy writes exactly 7 characters; diff text with `<script>` and `\u001b[31m` rendered literally; **no control whose accessible name contains checkout, switch branch, stage, unstage, discard, commit (verb), push, pull, fetch, merge, delete, create, add worktree, remove, prune or lock** |

Tests run scoped to the touched code (`scoped-test-execution`).

### 13. Decisions (answered)

| # | Decision | Answer |
|---|---|---|
| 1 | Layout | Line sub-tabs, opening on Changes; Worktrees added as the fifth |
| 2 | PR source | GitHub integration, then `gh`, else an explanatory message |
| 3 | GitLab MRs | Out of scope |
| 4 | Copy button | Copies the 7 characters shown |
| 5 | Placement | Tab in `ProjectSettings` (Docker precedent) |
| 6 | Commit page size | 50 |
| 7 | Diffs in Changes | Same inline viewer; untracked shows "No earlier version to compare" |
| 8 | Worktrees | Picker in the repo bar + Worktrees sub-tab; switching changes only what the tab views |
| 9 | Commit filter | CLI-side literal search, anchored to `tip` (§ 5.5) |
| 10 | Worktree selection persistence | In memory per project for the app session; reopening the app shows the project root (§ 7). Confirmed by the user on 2026-12-01 |
| 11 | Fake CLI location | `app/test/fixtures/fake-devteam-git.mjs`, next to `fake-devteam-docker.mjs`, where the Docker tests load their fake (execution default) |
| 12 | Viewed-worktree fallback wording | The Alert says "<label> no longer exists" and "Showing <project folder> instead", not "the main checkout", because the registered folder can itself be a linked worktree (execution default) |
| 13 | README | The feature-table row for the CLI reads only; no README sentence for the Git tab (execution default, matching the brief's scope) |
| 14 | Renderer split | `ProjectGit` owns the worktree list and selection; `git/GitWorkspace.tsx` owns status, branches and sub-tabs, because `gitIpc` accepts a worktree path only after a `worktrees` body exists. Shared `FileRow.tsx` and `CopyHash.tsx` were added (execution default) |

### 14. Plan

#### Context
The user asked for a read-only Git tab per project in the desktop app, with worktree switching, laid out before any code is written.

#### Scope
**In scope:** `devteam git` read-only subcommands (`worktrees`, `status`, `branches`, `log` with search, `commit`, `diff`,
`prs`); app IPC, preload and types; the `ProjectGit` screen and its five panels; the ADR; tests; `CLAUDE-md/cli.md` command
table and CHANGELOG.

**Out of scope:** any write (checkout, switch, stage, commit, push, fetch, PR creation or review, worktree
add/remove/prune/lock); GitLab merge requests; syntax highlighting; untracked file content preview; persisting the viewed
worktree; reading `.worktree-session`; agent-facing skills or commands for `devteam git`; provider parity (§ 2); the unrelated
uncommitted changes under `.dev-team-agents/`.

#### Approach
CLI first as the single owner of git and GitHub reads (ADR-0011), mirroring the Docker tab: a Python module with one
allowlisted runner and a worktree resolver every subcommand goes through, thin TypeScript wrappers, an injectable IPC handler
that re-validates against the last bodies it saw, and a renderer that owns presentation only. The JSON shapes in § 5 are fixed
here, so the CLI and the app wrappers are built in parallel.

#### Steps
| # | Action | Files / Areas Affected | Complexity | Par. |
|---|---|---|---|---|
| 1 | Write the ADR (data source, read-only guarantees, worktree selection and validation, literal search, PR source order, parity exclusion) with `new-adr.sh`, plus its index row | `docs/development/adrs/0082-*.md`, `docs/development/adrs/README.md` | Low | A |
| 2 | CLI: `git_read.py` (allowlisted runner, worktree resolver and validation, parsers, search matcher, caps, sanitizer, PR sources) and the `git` parser group | `scripts/lib/devteam/git_read.py`, `scripts/lib/devteam/cli.py` | High | A |
| 3 | App: shared types and channels, CLI wrappers, `gitIpc.ts` handlers with last-body validation, preload bridge, registration in `main/index.ts` | `app/src/shared/api.ts`, `app/src/cli/gitOperations.ts`, `app/src/cli/gitCommands.ts`, `app/src/main/gitIpc.ts`, `app/src/main/index.ts`, `app/src/preload/index.ts` | Medium | A |
| 4 | CLI tests (shapes, worktrees, search, security, PR sources) | `tests/test_git_cli.py` | High | B |
| 5 | Renderer: `ProjectGit`, repo bar with worktree picker, five panels, `DiffView`, `format.ts`, Git trigger in `ProjectSettings` | `app/src/renderer/screens/ProjectGit.tsx`, `app/src/renderer/git/*`, `app/src/renderer/screens/ProjectSettings.tsx` | High | B |
| 6 | App tests (IPC, format, render, no-mutating-control check) and the fake CLI | `app/test/gitIpc.test.ts`, `app/test/gitFormat.test.ts`, `app/test/projectGit.test.tsx`, `app/test/fake-devteam-git.mjs` | Medium | C |
| 7 | Docs: `CLAUDE-md/cli.md` command table, CHANGELOG Unreleased, this doc's status; README/README.pt-BR only if they list CLI commands or app tabs | `CLAUDE-md/cli.md`, `CHANGELOG.md`, `docs/development/git-integration-app-tab.md` | Low | C |
| 8 | Visual check of the Git tab at 1024 × 680, light and dark, against the approved mockup, including a project with linked worktrees | running app | Low | — |
| 9 | Scoped review: `code-reviewer` (diff is BOTH, so `backend-reviewer` + `frontend-reviewer`), `security-specialist` (`scripts/` CLI touched), `software-architect` (new ADR); apply in-scope findings; re-run `helpers/agent-lint.sh`, `helpers/size-limits.sh`, `helpers/canonical-facts.py` if shipped Markdown changed, and scoped tests | diff of steps 1–8 | Medium | — |

Agents: step 1 software-architect; steps 2–3 backend-developer (two prompts); step 4 backend-test-specialist; step 5
frontend-developer (ui-ux-designer consultive against the mockup); step 6 frontend-test-specialist; step 7 technical-writer;
step 8 qa-specialist.

#### Risks & Dependencies
- **Risk:** many worktrees make the Worktrees list slow (one `status` each) — **Mitigation:** 30-worktree status cap, no auto-refresh of the list, 20 s per-status timeout with "Not checked".
- **Risk:** a worktree removed by an agent session while viewed — **Mitigation:** every call re-validates; fallback to the project root with an Alert (§ 7).
- **Risk:** repo config executing programs on read — **Mitigation:** § 1 overrides plus planted-script tests.
- **Risk:** search over very long histories — **Mitigation:** 5,000-commit scan per call with explicit "Search further".
- **Risk:** `gh` output shape varies by version — **Mitigation:** named `--json` fields only, each validated; unknown shape → `unreachable`.
- **Depends on:** `git` ≥ 2.30 (`rev-parse --end-of-options`; reported as `git_too_old` below it).
- **Resolved:** `detect()` spawns git outside the runner, so `prs` reads `origin` through the runner instead, and the GitHub adapter gained a public `pull_requests` method rather than the module reaching into its headers.

#### Definition of Done
- [x] Every § 1 rule and every § 5.3 validation has a passing test
- [x] All five panels and every § 9 state render with fake CLI data
- [x] No mutating control exists (render test)
- [x] `tests/test_json_contract.py`, `tests/test_git_cli.py` and the app tests pass; type-checker and linter pass
- [x] ADR accepted with its index row; `CLAUDE-md/cli.md` and CHANGELOG updated
- [x] Scoped review returned and its in-scope fixes landed
- [x] Visual check (step 8), dark mode, default window size: every sub-tab, a diff, an expanded merge commit, the commit filter with and without matches, the Merged PR filter, and switching the viewed worktree. Not covered: light mode, 1024 × 680, and the edge states (detached view, rebase, conflicts, missing `gh`, non-GitHub remote)

### Screens to check

- `ProjectSettings` → Git tab: each sub-tab with data; switching between the main checkout and two linked worktrees; a locked
  and a prunable worktree; the viewed worktree removed during viewing; clean tree; conflicted files; detached HEAD; rebase in
  progress; not a repository; no commits; commit filter with and without matches; PRs with `gh` missing, unauthenticated and a
  non-GitHub remote; an expanded merge commit; a binary diff; a truncated diff; at 1024 × 680, light and dark.
