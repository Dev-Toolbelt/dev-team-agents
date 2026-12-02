**Status:** Implemented — merged into main in 5fcca5d (branch `app/project-settings-improvements`, plan commit a9ad8c5; contract and spec amended for ADR-0085 — `docs/specs/docker-integration-contract.md` and `docs/specs/docker-integration.md` S85–S90; ADR-0084 amended with the native confirmation dialog and the new skip rules; ADR-0085 rules 5–6 corrected)

> The resolution order below (root compose file first, then `docker.compose_files`) was reversed by the [ADR-0085](adrs/0085-compose-files-outside-the-project-root-are-mapped-in-project-json-and-stacks-are-attributed-to-the-deepest-containing-checkout.md) amendment of 2026-12-01: a valid mapping now wins over the root file.

## Plan — Project settings screen improvements (Integrations, Credentials, Docker, Git)

### Context
User feedback on the desktop app's per-project settings screen after the Git tab (ADR-0082) and the Docker tab (ADR-0081) shipped: 16 requirements covering layout, copy, navigation, and two capabilities the CLI does not have yet. The two capabilities are compose files outside the project root (`nuvicms` keeps them in `infra/`) and batch cleanup of stale branches and worktrees. The user has already approved cleanup as a write action under a new ADR that amends ADR-0082.

### Scope
**In scope:**
- App (`app/`, 0.4.0 → **0.5.0**, a minor because these are new features and the app still works against an older CLI): requirements 1–16 below
- CLI: `devteam git cleanup` (new write leaf), a `body` field on `devteam git prs`, compose-file mapping (`devteam docker map`), subfolder candidates on `devteam docker project`, and subfolder attribution in ADR-0081
- Two ADRs: **ADR-0084** (git cleanup, amends ADR-0082) and **ADR-0085** (compose-file mapping and subfolder attribution, amends ADR-0081), and an ADR-0032 amendment for the new ask rules
- Ask rules for `devteam git cleanup --apply` and `devteam docker map --apply` in `scripts/lib/devteam/permissions.py`, on every provider in `ALL_PROVIDERS`
- Docs: `docs/development/git-integration-app-tab.md`, `docs/development/docker-integration-app-tab.md`, `CLAUDE-md/cli.md` command table, `skills/devops/local-environment/SKILL.md` § Discovery Order row 4, `README.md` + `README.pt-BR.md` (Desktop app paragraphs), `CHANGELOG.md` `[Unreleased]`

**Out of scope:**
- Any other git write (commit, checkout, fetch, push, rebase). ADR-0082's read surface stays as it is
- GitLab merge requests; server-side PR search (the search filters the PRs already loaded)
- Several named compose "environments" per project (dev/stg/prod switching). The mapping is the one file set used locally
- Mockups (user decision: none)

### Requirements → change

| # | Requirement | Change | Needs CLI |
|---|---|---|---|
| 1 | Integrations as cards, 4 per row, modal editor | Shared `IntegrationGrid` (4 columns at ≥ 1024 px, 3 then 2 below) and `IntegrationDialog` on `components/ui/dialog.tsx`, used by `ProjectIntegrations` and the app-wide `Integrations` screen. The collapse body moves into the dialog. Closing with unsaved edits asks first (SaveBar rule) | No |
| 2 | Relative credentials path | `ProjectCredentials` shows `.dev-team-agents/credentials.local.json`, computed relative to the project root (falls back to the basename) | No |
| 3 | Friendly "no Docker" state | When `has_compose` is false, there are no stacks and nothing is mapped, show a neutral info card ("This project doesn't use Docker") with a secondary "Map compose files" link. In that state the engine-unavailable alert is suppressed. Exit 3 with `could not list containers` shows "Docker isn't responding yet, it may still be starting", retries every 5 s (up to 6 tries) and has a Retry button | No |
| 4 | Worktree stacks grouped | Stacks with `worktree !== null` are grouped under "Isolated worktree · `<path relative to root>`", with a git-branch icon. The existing `worktree`/`isolated` fields are enough | No |
| 5 | Manual compose mapping | Mapping dialog: candidate files as checkboxes plus a "browse" picker restricted to the project root. Saved through `devteam docker map --apply` (ADR-0085) | Yes |
| 6 | `Worktree to view` → `Worktree` | `RepoBar.tsx` label and aria-label | No |
| 7 | Sub-tab order and rename | Commits, Pull Requests, Files Changed, Branches, Worktrees (`GitWorkspace.tsx`). Default tab becomes Commits | No |
| 8 | Octicons-style icons | Bundle the 5 Octicons SVG paths (`git-commit`, `git-pull-request`, `file-diff`, `git-branch`, `file-directory`; MIT, license header kept) in `app/src/renderer/git/octicons.tsx`. No new dependency, no CDN | No |
| 9 | Active sub-tab in orange | Orange 2 px indicator and icon. Text is `--brand-orange-dark` in the light theme and `--brand-orange` in the dark theme, because base orange is 4.17:1 on white and `index.css` forbids it on small text | No |
| 10 | PR search, modal, branch badges | Always-visible search over title + body (client-side, case-insensitive literal). A row click or Enter opens a `PrDialog` with number, state, author, dates, badges and the body (react-markdown with no raw HTML; links shown as text, images not loaded). "Open on GitHub" uses the existing `git:openPr`. Head badge `--branch-head` (blue) and base badge `--branch-base` (warm grey): two new tokens, AA in both themes | Yes (`body`) |
| 11 | Files Changed row toggles diff | Whole row is the toggle button (`aria-expanded`), `View diff` removed, hover background | No |
| 12 | Commits row toggles | Same pattern as 11 | No |
| 13 | Branch cleanup | Banner "N branches can be cleaned up" plus "Clean up…", which opens a preview dialog. Apply runs only after explicit confirmation (ADR-0084) | Yes |
| 14 | Remove worktree hint text | `WorktreesPanel.tsx` line 49 | No |
| 15 | Worktree cleanup | Same banner/dialog pattern as 13, worktree list (ADR-0084) | Yes |
| 16 | Docker icon on worktrees | Worktrees panel reads `docker status` through the existing IPC and matches `stack.worktree` to the worktree path. The icon is the Docker glyph from Simple Icons (CC0) in `octicons.tsx`'s sibling `brandIcons.tsx`. Clicking it switches to the Docker tab with `focusWorktree`, which scrolls to and highlights that group | No |

### ADR-0084 — `devteam git cleanup` (amends ADR-0082)

- **Surface.** A new leaf `devteam git cleanup --path P [--json]`, classified as a **write** in `compat.py`, not `READ_ONLY`. All other `git` leaves stay read-only. Without `--apply` it only previews. Apply has one canonical form, `devteam git cleanup --apply --path P --digest D [--branch B]… [--worktree W]… [--remote B]…`. It recomputes the preview, refuses with exit 2 (`preview_stale`) when the digest differs, and acts only on listed items that are still in the recomputed set. Each item is reported as `done` / `skipped` / `failed` with a reason
- **Default branch.** `symbolic-ref refs/remotes/origin/HEAD`, then a local `main`/`master`. When there is none: `available: false, reason: no_default_branch`, and no cleanup is offered
- **Stale local branch** (all must hold): not the default branch; not checked out in any worktree; and either an ancestor of the default branch tip (`for-each-ref --merged`) **or** (user decision 2026-12-01: squash merges count) its PR is `merged` and the PR head sha equals the branch tip. An unmerged branch is never offered, whatever its age. Branches older than 90 days with unmerged work are counted on the banner as information only
- **Stale worktree** (any linked worktree, never the main one): `prunable` (directory gone) → `git worktree prune`. Otherwise all must hold: `dirty_count == 0`, no untracked files, not locked, its branch qualifies as stale above, last activity (newest mtime of its admin dir `index`/`HEAD`/`logs/HEAD`) at least **7 days** old, and **no running isolated Docker stack**. That last exclusion is listed in the preview with a link to the Docker tab. The 7-day guard protects fresh agent worktrees, whose tip equals the base and so looks "merged"
- **Commands.** A separate write runner (`run_git_write`) in a new `scripts/lib/devteam/git_cleanup.py`, with its own allowlist: `branch -d`, `branch -D` (only for the PR-evidence case, re-verified at apply), `branch -d -r origin/<b>`, `worktree remove <path>` (never `--force`), `worktree prune`. It keeps ADR-0082's env allowlist and fixed `-c` guards and adds `-c core.hooksPath=<empty temp dir>`, so `reference-transaction` and other repository hooks cannot run. There is no git network call
- **Remote branches** (user decision 2026-12-01): deletion goes through the connected GitHub integration (`DELETE /repos/{o}/{r}/git/refs/heads/{b}`, a new adapter method `delete_branch`, token through ADR-0053's integration path), only for branches whose PR is merged and whose head sha matches. The default branch and protected branches are never deleted. Afterwards the remote-tracking ref is removed locally. Without the integration the remote section is shown read-only with a reason
- **Ask rules (amends ADR-0032).** `devteam git cleanup --apply` joins the provider-native ask rules on every provider: Claude `permissions.ask` and opencode `permission.bash` (`X` / `X *` pair), Codex `prefix_rule(decision="prompt")` on `["devteam","git","cleanup","--apply"]`. The remote deletion runs only inside that form, so one rule covers it. The CLI refuses an apply whose literal command line does not start with `git cleanup --apply`; parser built with `allow_abbrev=False`
- **App guards.** `git:cleanupPreview` / `git:cleanupApply` in `gitIpc.ts`. Apply accepts only names/paths present in the last preview body for that project id, requires window focus, and logs refusals. The dialog lists exactly what will be deleted and keeps the destructive button disabled until a confirmation checkbox is ticked

### ADR-0085 — compose files outside the root (amends ADR-0081)

- **Storage: committed `project.json`**, key `docker.compose_files` (list of relative paths). This is repository topology, the same for every teammate and every worktree (worktrees check `project.json` out), which is how `context_paths` is classified ("committed topology, not a preference"). A personal preference was rejected because a teammate's `/devteam:up` would not find the files. Plugin settings were rejected because Docker is not a plugin. The key is additive: `project.py` validation ignores unknown keys and `ensure()` preserves them, so no schema bump (the step verifies this)
- **Validation:** non-empty list of relative POSIX paths, no `..`, no absolute paths on any platform (`paths.is_absolute_on_any_platform`). Each path resolves (realpath) inside the checkout, is a regular file, and has a `.yml`/`.yaml` extension. An invalid entry makes `docker project` report `files_source: "invalid"` with a reason. It does not fall back silently
- **Resolution order in `discovery_files()`:** root compose file (unchanged) → `docker.compose_files` → none. The root override and the `docker-compose.worktree.yml` behaviour are unchanged
- **Candidates, never auto-used:** when neither of the above exists, `docker project` scans `infra/`, `docker/`, `.docker/`, `deploy/`, `ops/` (one level, no recursion, symlinks not followed) for `compose*.y{a,}ml` / `docker-compose*.y{a,}ml` and returns `candidates`. Choosing among `compose.dev.yml` / `compose.prod.yml` is the user's call, so discovery suggests and the user confirms
- **Write:** `devteam docker map --apply --path P --file F [--file F]…` and `devteam docker map --apply --path P --clear`, a write leaf in `compat.py` with the canonical-form check `docker.py` already uses. It is a locked, atomic write that preserves every other key in `project.json`. The file is committed by the user, not by the CLI
- **Attribution change:** a stack whose `working_dir` label is **inside** a bound checkout or one of its worktrees is attributed to the **deepest** containing root. Today only exact equality counts. Compose sets `working_dir` to the first file's directory (`<root>/infra`), so without this change a mapped stack would show up as unattributed. `--project-directory <root>` was rejected because it changes how relative paths (`build: .`, `env_file`) resolve in files written for `infra/`
- **Ask rules (amends ADR-0032).** `devteam docker map --apply` joins the ask rules on every provider (same three forms, Codex prefix `["devteam","docker","map","--apply"]`), with the literal-command-line check and `allow_abbrev=False`
- **New additive body fields** on `docker project`: `files_source` (`root` | `mapped` | `invalid` | `none`), `mapped_files`, `candidates`. They are additive under ADR-0014, and `tests/test_json_contract.py` sweeps them

### Approach
Frontend work that needs no CLI change (requirements 1–4, 6–9, 11, 12, 14) starts in parallel with the CLI work, so the longest chain is CLI → IPC/UI → tests. The CLI changes extend existing patterns rather than adding new ones: the docker `--apply` canonical form, the ADR-0082 runner guards, and the integration token path. The app hides the cleanup and mapping controls when the bound CLI does not declare the leaf, which is why the app bump is a minor. **Provider parity:** this change **is provider-facing**. ADR-0032 puts every new CLI write behind the provider-native ask rules on every provider, so `devteam git cleanup --apply` (which includes the GitHub remote-branch deletion) and `devteam docker map --apply` get rules for `claude` (`permissions.ask`), `opencode` (`permission.bash` `X` / `X *` pair) and `codex` (`prefix_rule(decision="prompt")`) in `scripts/lib/devteam/permissions.py`, written on `bind`/`sync` and removed on `unbind`. The CLI enforces the literal command line and `allow_abbrev=False` so Codex's prefix match stays reliable. The tests iterate `ALL_PROVIDERS` with a per-provider fixture map. No provider is excluded. The `local-environment` row 4 edit renders the same for all three, and `/devteam:up` gets the mapping on all three with no per-provider code. The PR template's parity line is ticked as "implemented and tested for every provider in `ALL_PROVIDERS`".

### Steps
| # | Action | Files / Areas Affected | Complexity | Par. |
|---|---|---|---|---|
| 1 | Done: ADR-0084, ADR-0085, ADR-0032 amendment. Write ADR-0084 and ADR-0085 with `bash .dev-team-agents/scripts/new-adr.sh`; add ADR index rows; add "Amended by" lines to ADR-0081/0082; set `**Applies to:**` globs — **software-architect** | `docs/development/adrs/` | Medium | — |
| 2 | `git_cleanup.py` (preview, digest, apply, write runner, hooksPath guard), `cleanup` parser leaf (`allow_abbrev=False`, literal-line check), compat write entry; GitHub adapter `delete_branch`; ask rules for **both** `git cleanup --apply` and `docker map --apply` on every provider in `permissions.py` (this step owns that file); `body` on `prs` (integration + `gh --json body`, sanitized, capped at 20,000 chars) — **backend-developer** | `scripts/lib/devteam/git_cleanup.py` (new), `git_read.py`, `integrations/github.py`, `permissions.py`, `cli.py`, `compat.py` | High | A |
| 3 | `docker.compose_files` validation, `discovery_files()` mapping, candidate scan, `docker map` write leaf (`allow_abbrev=False`, literal-line check), deepest-root attribution, new body fields — **backend-developer** | `scripts/lib/devteam/docker.py`, `project.py`, `cli.py`, `compat.py` | High | A |
| 4 | UI with no CLI dependency: req. 1, 2, 3, 4, 6, 7, 8, 9, 11, 12, 14; tokens `--branch-head`/`--branch-base`; `octicons.tsx`, `brandIcons.tsx` — **frontend-developer** | `app/src/renderer/integrations/**`, `screens/Integrations.tsx`, `screens/ProjectIntegrations.tsx`, `credentials/ProjectCredentials.tsx`, `screens/ProjectDockerEnvironment.tsx`, `docker/**`, `git/**`, `index.css` | Medium | A |
| 5 | UI on the new CLI: req. 5, 10, 13, 15, 16; `gitCommands.ts`/`gitOperations.ts` + `gitIpc.ts` (cleanup preview/apply guards), `dockerCommands.ts`/`dockerOperations.ts` + `dockerIpc.ts` (map), preload bridge, capability gating; app version 0.5.0 + `package-lock.json` — **frontend-developer** | `app/src/cli/**`, `app/src/main/gitIpc.ts`, `dockerIpc.ts`, `app/src/preload/**`, `app/src/renderer/git/**`, `docker/**`, `app/package.json` | High | B |
| 6 | Backend tests (list below) — **backend-test-specialist** | `tests/test_git_cleanup.py` (new), `tests/test_git_cli.py`, `tests/test_docker_cli.py`, `tests/test_permission_rules.py`, project/compat tests | Medium | B |
| 7 | Frontend tests (list below) — **frontend-test-specialist** | `app/test/**` | Medium | C |
| 8 | Docs: the two app-tab docs, `CLAUDE-md/cli.md`, `local-environment` row 4, README + README.pt-BR in the same edit, CHANGELOG `[Unreleased]` (CLI and app entries) — **technical-writer** | listed files | Low | C |
| 9 | Scoped review (CLAUDE.md § Mandatory Scoped Review): code-reviewer → `BOTH` → backend-reviewer + frontend-reviewer; security-specialist (write runner, hooks guard, integration token, IPC allowlists, `project.json` path validation); software-architect (ADR conformance, `local-environment` canonical rule); qa-specialist (requirements table + DoD as acceptance criteria). Re-verify: `helpers/agent-lint.sh`, `helpers/size-limits.sh`, `helpers/orphan-skill-scan.sh`, `helpers/canonical-facts.py`, scoped pytest + `npm run verify` in `app/` | diff vs baseline | Medium | — |

Steps 2 and 3 both edit `cli.py` and `compat.py`, in separate hunks. Each agent re-reads those files right before editing them.

### Tests
**Backend (pytest)**
- Cleanup stale rules, one case each: ancestry-merged offered; PR-merged with matching tip offered; PR-merged with moved tip skipped; unmerged never offered; checked-out and default branch never offered; dirty, untracked, locked or recently-active worktree never offered; prunable worktree offered; worktree with a running isolated stack skipped with reason
- Apply: digest mismatch → exit 2 `preview_stale`; an item not in the recomputed set is skipped; argv never contains `--force`; a repository `reference-transaction` hook writing a marker leaves no marker; non-canonical write form refused; remote delete only through the adapter, 403 reported per item
- `prs`: `body` present, sanitized (controls and bidi stripped), capped, for both the integration and `gh` sources
- Mapping: absolute, `..`, symlink escape, missing file and non-YAML rejected; mapping used by `discovery_files()`; candidates found in `infra/` and not auto-used; `map --apply` preserves other `project.json` keys and `--clear` removes only the key; an older reader ignores the key
- Attribution: `working_dir` in a root subfolder is attributed to the main checkout; one under `.worktrees/<x>/infra` is attributed to that worktree (deepest match)
- Ask rules: for each provider in `ALL_PROVIDERS` (per-provider fixture map that fails on a new provider), `bind`/`sync` write the `git cleanup --apply` and `docker map --apply` rules and `unbind` removes them; the preview forms match no rule; a non-literal or abbreviated `--apply` is refused
- compat classification of `git cleanup` / `docker map` as writes; `test_json_contract.py` passes with the new fields

**Frontend (vitest + Testing Library)**
- Integrations grid renders 4 columns; card click and keyboard open the dialog; unsaved-close guard; same component on both screens
- Credentials path text is relative
- Git: label `Worktree`; tab order and default; active tab class; hint text gone; Files Changed and Commits row toggles (`aria-expanded`) and no `View diff` button
- PR search matches title and body; row click/Enter opens the modal; head/base badges
- Cleanup dialog lists exactly the preview items, the apply button stays disabled until confirmation, and only those items are sent; `gitIpc` refuses items absent from the last preview and requires focus
- Docker: "doesn't use Docker" card with no engine alert; "starting" state with retry; worktree grouping; mapping dialog sends only chosen files; `dockerIpc` map validation; worktree Docker icon navigates and focuses the group
- Controls hidden when the CLI does not declare the leaf

### Risks & Dependencies
- **Risk:** cleanup deletes work in progress. — **Mitigation:** an unmerged branch is never offered, `worktree remove` never runs with `--force`, a 7-day activity guard, a running stack excludes the worktree, apply re-validates against a digest, and the user confirms explicitly
- **Risk:** repository-controlled code runs during a write (hooks, fsmonitor). — **Mitigation:** an empty `core.hooksPath` on top of ADR-0082's guards; covered by a test
- **Risk:** subfolder attribution claims a stack the user started by hand inside the repo. — **Mitigation:** it is the same checkout, so attribution is correct; destructive Docker actions keep ADR-0081's canonical forms and confirmations
- **Risk:** the app writes a committed file (`project.json`). — **Mitigation:** the dialog says the file must be committed; the CLI never commits
- **Depends on:** Open Decisions answered; the main conversation passes `WORKTREE_PATH`/`BRANCH` before step 1
- **Assumption:** `project.py` tolerates unknown keys and `ensure()` preserves them (from reading the validation; step 3 confirms it with a test)

### Definition of Done
- [ ] Requirements 1–16 behave as described in the table
- [ ] ADR-0084 and ADR-0085 Accepted, indexed, and ADR-0032/0081/0082 amended
- [ ] Ask rules present for every provider in `ALL_PROVIDERS`; PR parity line ticked
- [ ] `devteam git cleanup` and `devteam docker map` classified as writes; `--json` contract test green
- [ ] Linter / type-checker passes (`npm run verify`; repo helpers listed in step 9)
- [ ] Scoped backend and frontend tests pass
- [ ] Docs, README + README.pt-BR, CHANGELOG `[Unreleased]` updated; app at 0.5.0 with lockfile in step
- [ ] Scoped review returned and its in-scope fixes applied

---
Awaiting your approval before proceeding.
Reply "approved" to execute or provide feedback to adjust.

After approving: steps that share the same Par. group letter can be sent as simultaneous agent prompts in a single message to run them in parallel and reduce total execution time.
