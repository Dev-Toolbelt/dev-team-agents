# ADR-0084: devteam git cleanup removes stale branches and worktrees after a preview and an explicit confirmation

**Date:** 2026-12-01  
**Status:** Accepted  
**Deciders:** dev-team-agents maintainers  
**Applies to:** `scripts/lib/devteam/git_cleanup.py`, `scripts/lib/devteam/integrations/github.py`, `scripts/lib/devteam/permissions.py`, `app/src/main/gitIpc.ts`, `app/src/cli/gitOperations.ts`, `app/src/cli/gitCommands.ts`, `app/src/renderer/git/**`

Amends [ADR-0082](0082-devteam-git-is-a-read-only-cli-surface-for-the-desktop-app-s-git-tab.md) and [ADR-0032](0032-bind-writes-provider-native-ask-rules-for-integration-writes.md).

## Context

Agent sessions leave merged branches and linked worktrees behind under `worktree_path`, and the Git tab
(ADR-0082) shows them but cannot remove them. The user asked for a batch cleanup on the Branches and
Worktrees sub-tabs, local and remote, and set three limits: the user sees exactly what will be deleted,
confirms it explicitly, and a branch with unmerged work or a dirty worktree is never deleted.

ADR-0082 keeps every `devteam git` read leaf read-only, and its threats still apply to a write: a
repository's own config and hooks can run code, and a git network call can reach a remote.

## Decision

1. **One write leaf.** `devteam git cleanup --path P [--json]` only previews. The apply form is
   `devteam git cleanup --apply --path P --digest D [--branch B]… [--worktree W]… [--remote B]…`, and
   the CLI refuses an apply whose literal command line does not start with `git cleanup --apply`. The
   parser uses `allow_abbrev=False`. In `compat.py` the leaf is a write; the other `git` leaves stay in
   `READ_ONLY`.
2. **Preview and digest.** A preview returns the candidates, the skipped items with a reason, the
   default branch and a `digest` over the candidate set. Apply recomputes the preview, refuses with
   exit 2 and `details.reason: preview_stale` when the digest differs, and acts only on listed items
   that are still in the recomputed set. Each item is reported as `done`, `skipped` or `failed` with a
   reason.
3. **Default branch.** `symbolic-ref refs/remotes/origin/HEAD`, else a local `main`, else `master`.
   When none exists the body says `available: false, reason: no_default_branch`.
4. **Stale local branch.** All of these hold: it is not the default branch; it is not checked out in
   any worktree; and either it is an ancestor of the default branch tip (`for-each-ref --merged`) or
   its pull request is `merged` and the PR head sha equals the branch tip (squash merge). Apply checks
   the PR condition again. A branch with unmerged work is never a candidate, whatever its age. Branches
   whose last commit is older than 90 days and are not merged are counted as information only.
   Amended 2026-12-01 (third round): a branch checked out in an offered stale worktree is a candidate
   and leaves with it (see Amendments).
5. **Stale worktree.** Never the main worktree. A `prunable` entry (directory gone) is removed with
   `git worktree prune`. Any other linked worktree is a candidate only when all of these hold: no
   staged, unstaged or untracked changes; not locked; its branch is stale under rule 4; its last
   activity (newest mtime of `index`, `HEAD` and `logs/HEAD` in its admin directory) is at least 7 days
   old; and no isolated Docker stack of it is running. A worktree that fails only the last check is
   listed as skipped, so the user can stop the stack from the Docker tab. The 7-day guard protects a
   fresh agent worktree, whose tip equals its base and so looks merged.
   Amended 2026-12-01 (second round): activity is read from the last reflog entry, and the branch no
   longer has to be stale; an unmerged branch is kept while its folder is removed (see Amendments).
6. **Remote branches go through the GitHub integration, never git.** A remote branch is a candidate
   only when the GitHub integration is connected, its pull request is `merged`, and the PR head sha
   equals the branch tip. The default branch and protected branches are never candidates. Deletion
   uses the adapter's `delete_branch` (`DELETE /repos/{owner}/{repo}/git/refs/heads/{branch}`) with the
   token from ADR-0053's integration path. After a success, the local remote-tracking ref is removed
   with `git branch -d -r`. Without the integration, remote branches are listed read-only with a reason.
   No `git push` and no git network call.
7. **A separate write runner.** `git_cleanup.py` calls git through its own runner with its own
   allowlist: `branch -d`, `branch -D` (only for the PR-evidence case, re-verified at apply),
   `branch -d -r`, `worktree remove` (never `--force`) and `worktree prune`. The runner keeps ADR-0082's
   environment allowlist, its fixed `-c` guards and `protocol.allow=never`, and adds
   `-c core.hooksPath=<empty temporary directory>`, so `reference-transaction` and every other
   repository hook cannot run.
8. **Ask rules on every provider (amends ADR-0032).** `devteam git cleanup --apply` joins the ask rules:
   Claude `permissions.ask` and opencode `permission.bash` with the `X` / `X *` pair, and a Codex
   `prefix_rule(decision = "prompt")` on `["devteam", "git", "cleanup", "--apply"]`. A single rule covers
   the remote deletion, which only runs inside that apply form. The preview matches no rule.
9. **App guards.** `gitIpc.ts` accepts `git:cleanupApply` only with an app window focused, and only for
   names and paths present in the last preview body it received for that project id. It logs every
   refusal. The dialog lists exactly what will be deleted and keeps the delete button disabled until the
   user ticks a confirmation.
   Amended 2026-12-01: after those checks the main process also shows its own native dialog listing the
   selected items, and only a confirm there runs the apply (see Amendments).

## Consequences

### Positive
- Merged leftovers can be removed in one step, and every deletion is shown before it happens.
- Squash-merged branches, the common GitHub case, can be cleaned without weakening the unmerged-work
  rule, because the evidence is the merged PR at the same commit.

### Negative
- The Git surface is no longer read-only as a whole. ADR-0082's threat model now has a write path to
  keep guarded.
- Remote cleanup needs the GitHub integration and a token allowed to delete refs. A 403 is reported
  per item.

### Neutral
- The 7-day and 90-day thresholds are constants. They become settings only if someone asks.

## Alternatives Considered

| Alternative | Why rejected |
|-------------|-------------|
| `git push origin --delete` for remote branches | Needs git network access and credentials helpers from repository config; ADR-0082 forbids both |
| Age alone ("no commits for N days") as the stale rule | Would delete unmerged work, which the user ruled out |
| `git remote prune origin` | A network call, and it only removes local tracking refs, not the branch on the server |
| Ancestry-only merge check | Never offers squash-merged branches, which is most of them on GitHub |

## Amendments

### 2026-12-01 — review fixes: native confirmation and narrower candidates

**Native confirmation (amends rule 9, user decision).** The renderer's preview, its confirmation
checkbox and the focus check stay. In addition, `gitIpc.ts` shows a native dialog owned by the main
process, built from the selection it has just checked against the last preview body, listing every
branch, worktree and remote branch to delete. Only a confirm there runs
`devteam git cleanup --apply`; dismissing it changes nothing and is logged as a refusal. Page content
can be forged by a compromised renderer; a main-process dialog cannot.

**New skip rules (amend rules 4–6).** Each is reported as a skipped item with its reason, in the
preview and again at apply:

- A pull request counts as merge evidence only when its base is the default branch. A branch merged
  into another feature branch is not stale.
- A branch that is the base of an open pull request is kept (`open_pr_base`), local or remote. When
  the open pull requests cannot be listed completely, no pull request counts as evidence (fail closed),
  and apply re-reads them before deleting.
- A worktree holding git-ignored files is kept (`has_ignored_files`): build output, `.env` files and
  local databases are not tracked, so "no changes" did not mean "nothing to lose". A listing that
  cannot be read or was cut counts as having them.
  Amended 2026-12-01 (third round): ignored files no longer block; they are listed and deleted with the
  worktree, and the reason `has_ignored_files` is removed (see Amendments).
- A branch whose tip equals the default branch tip is kept when its ref changed in the last 7 days
  (`recent_activity`), or when its activity cannot be read (`activity_unknown`): a branch just created
  for new work looks merged.

**Idle window and open pull requests (user decision, amends the skip rules above).**

- The 7-day idle window applies to every local branch offered because it is merged by ancestry, not
  only to a branch whose tip equals the default tip. It is skipped with `recent_activity`, or
  `activity_unknown` when its activity cannot be read.
- When a GitHub integration or source is available, the open pull requests are always read, even if
  every branch is merged by ancestry and no other evidence is needed, and a local branch that is the
  base of an open pull request is skipped (`open_pr_base`). When that read fails or is truncated,
  local branches merged by ancestry are skipped with `open_prs_unavailable` (fail closed), at preview
  and at apply; an unreadable list never counts as "no bases". With no integration or source at all
  the behavior is unchanged: ancestry-merged local branches are offered and the remote section reports
  `no_integration`.

**Apply-time reasons.** Besides the ones above, apply reports `open_prs_unavailable` (the open pull
requests could not be re-read), `not_absolute` (a worktree value that is not an absolute path),
`unsafe_name` (a name with control characters or a leading dash, reported as failed), and, for the
ignored-files re-check, the real reason the listing was unavailable (`git_failed`, `filters_present`,
`timeout`) instead of always `timeout`.

**Write runner (amends rule 7).** `git worktree remove` runs `git status` inside the worktree, so the
runner switches off the repository's clean, smudge and process filter drivers for that call, as the
read path does. When a driver cannot be switched off, the item is refused with `filters_present`.

**Audit (amends rule 6).** Every remote delete attempt writes one line to the global audit log
(ADR-0010, ADR-0031): repository, branch, tip sha, outcome and HTTP status. Never the token.

**Known limit.** Apply re-checks each item right before deleting it, but there is no lock between
that check and the delete: a commit pushed or a ref moved in that window, locally or on the server
before the REST call, can still be deleted with it. The allowlisted `git branch -d` / `-D` and the
REST `DELETE` take no expected sha. The race is accepted: the window is between two calls on an item
the user has just confirmed, and a deleted local branch's commits stay in the repository until git's
garbage collection removes them.

### 2026-12-01 — second round: reflog activity, idle worktrees with unmerged work, ignored files

User decisions, implemented in `git_cleanup.py` (commits `1c6639c`, `8d99441`).

**Activity (amends rule 5 and the idle-window rules).** A branch's or worktree's activity is the
timestamp of the last entry of its reflog (`logs/refs/heads/<branch>`, or the worktree's `logs/HEAD`),
read from the tail of the file. When there is no readable entry, it is the tip commit's committer date.
File mtimes of git bookkeeping files never count, and the worktree `index` is no longer consulted:
git and editors rewrite those files without recording any move.

**Idle worktrees with unmerged work (amends rule 5).** A linked worktree no longer needs a stale
branch. A clean, unlocked worktree idle for 7 days with no running isolated stack is offered even when
its branch has unmerged work. Only the folder is removed and the branch is kept; the preview marks the
item `keeps_branch: true`. The `branch_not_stale` skip reason is removed. Rule 4 is unchanged: a branch
with unmerged work is still never deleted.

**Ignored files (amends the `has_ignored_files` rule).** Ignored content under a regenerable path does
not block: `node_modules`, `vendor`, `.pnpm-store`, `dist`, `build`, `.venv`, `venv`, `__pycache__`,
`.cache`, `.next`, `.nuxt`, `.turbo`, `target`, `.gradle`, `.parcel-cache`,
`bootstrap/cache`, `storage/framework` and `.phpunit.cache`. Any other ignored file is released only
when the main checkout holds a byte-identical copy at the same relative path: both regular files (no
symlinks), same size, at most 1 MiB, same SHA-256. A directory walk stops at 200 files and then blocks.
Otherwise the item is skipped with `has_ignored_files`, and `detail` lists up to 10 blocking paths.
Apply runs the same check again before removing.
Amended 2026-12-01 (third round): superseded. Ignored files no longer block, and the regenerable list, the
byte-identical comparison and the apply-time check are removed (see the third-round amendment).

**Review fixes to the second round.**

- Worktree activity is the latest of the last `logs/HEAD` entry, the tip commit's date and the mtime of
  the admin directory's `HEAD` and `gitdir` files (a proxy for when the worktree was created), so a fresh
  worktree on an old base is never idle. With none of them readable the item is skipped as
  `activity_unknown`. A future-dated reflog entry counts as recent. A malformed timestamp reads as
  unknown, never as an error.
- `keeps_branch` is `branch not in plan.branches`, computed once the branch loop has run: it is true
  whenever the branch survives this run (checked out, base of an open PR, recent, unknown, unmerged).
- `tmp` and `coverage` are not regenerable: they hold hand-made dumps and reports. They block unless main
  holds identical files. A name in the regenerable list matches at any depth of the path (intended
  trade-off: `a/build/x` is treated like `build/x`).
- The ignored-content comparison fails closed: an unreadable directory blocks, directories count against
  the 200-entry cap, and one worktree gets a total budget of 2000 entries and 10 seconds. Files are opened
  with `O_NOFOLLOW`; a main-side path that resolves into the worktree, or is the same file, never counts
  as a copy.

### 2026-12-01 — third round: worktrees leave with their branch, ignored files no longer block

User decisions, implemented in `git_cleanup.py`.

**A merged worktree and its branch go in the same pass (amends rule 4 and the `checked_out` skip).** A
local branch checked out in a linked worktree that is itself offered with reason `stale` is no longer
skipped as `checked_out`. It is offered, and still passes every other branch rule (merged or `pr_merged`
evidence, `open_prs_unavailable`, `open_pr_base`, the 7-day idle window). A branch checked out in the main
checkout, in the current worktree, or in a worktree that is not offered keeps the `checked_out` skip. Each
offered branch carries `worktree`, the path of its worktree, or `null`. `keeps_branch` is now correct: it
is `false` when the worktree's branch is offered, `true` otherwise. Before this, `keeps_branch` was always
`true` for a stale worktree, because the branch had been skipped before the worktree was planned.

**Apply order.** Selected worktrees are removed before selected branches. A selected branch whose
`worktree` is not `null` is deleted only when that worktree was removed in the same apply; otherwise it is
reported `skipped` with `checked_out`. The tip sha is still compared with the previewed one first. The
digest covers the branch-to-worktree link, so a change in it makes an older preview `preview_stale`.

**Ignored files no longer block (supersedes the `has_ignored_files` rule and the second round's
regenerable list and byte-identical comparison).** "Clean everything in the worktree": `.env` files, logs,
keys and uploaded media are removed with it. The skip reason `has_ignored_files`, the regenerable list, the
hashing against the main checkout and the apply-time re-check are removed. What is still skipped is
unchanged: `dirty` (staged, unstaged, untracked or conflicted changes), `locked`, `current`, `foreign`,
`no_branch`, `recent_activity`, `docker_stack_running`, `docker_unchecked`, `activity_unknown`. Plain
`git worktree remove`, never `--force`, removes a worktree whose only extra content is ignored; git itself
refuses when a tracked or untracked change appeared after the preview. The filter-driver neutralisation
stays.

**Why.** The user wants a worktree cleaned completely: one confirmed pass removes the folder and everything
in it. The regenerable list and the identical-copy comparison blocked every real worktree, since each one
holds an `.env`, logs, keys or uploaded media that main does not hold byte for byte, so the cleanup
removed almost nothing.

**What will be lost is reported, not blocking.** Each `worktrees[]` item carries `ignored_files` (up to 10
relative paths, git's collapsed directories count as one entry), `ignored_count` and `ignored_truncated`
(true when the listing hit its 10-second budget, was cut, or could not be read; the count is then what
was found). Names that look like secrets come first, so the 10-item cap never hides them: `.env*`, `*.pem`,
`*.key`, `id_*`, `*.p12`, `*.pfx`, `credentials*`, `*.sqlite` and `*.db`. `ignored_nested_repos` (up to 10
paths) lists ignored directories that contain a `.git`; its walk stops after 2000 directories or the
listing budget and then marks `ignored_truncated`. The text preview prints the count and a few names per
worktree, with tabs and newlines escaped. The digest covers each offered worktree's `ignored_count` and
`ignored_truncated`, so an ignored file added after the preview makes the apply `preview_stale`; a file
added inside an ignored directory that git already collapses does not change the count and is not seen.

**`worktree_status`.** A new top-level list, one entry per linked worktree in `git worktree list` order:
`path`, `display_path`, `branch`, `merged` (`merged` by ancestry into the default branch, `pr_merged` by
GitHub merged-PR evidence, else `null`), `pr`, `eligible` (true iff it is in `worktrees[]`), `reason` and
`detail` (the worktree's skip reason and detail when not eligible). `merged` ignores idleness and dirt, so
an app can tell "merged but busy" from "not merged". The new fields are additive under ADR-0014. The
`has_ignored_files` reason value is removed as a pre-release correction: `git_cleanup.py` is not in tag
v2.52.0, so no released consumer can see it and ADR-0014's deprecation cycle does not apply.

**Consequences and known limit.** Ignored files are destroyed with the worktree and cannot be recovered,
unlike the commits of a deleted branch, which stay in the repository until git's garbage collection. A
repository nested inside an ignored directory goes with it, with any commits or stashes only it held.
The preview shows what is at stake (counts, names, nested repositories) and the confirmation dialog is
the only guard left; dirty tracked or untracked changes still block.

### 2026-12-25 — teardown: no wait after a merged pull request, protected branches, worktrees in use

[ADR-0125](0125-devteam-teardown-reuses-git-cleanup-and-docker-and-adds-a-narrow-local-process.md) makes
`/devteam:teardown` a caller of this leaf and changes its candidates:

- A pull request merged into the default branch at the same SHA removes the 7-day wait for its branch and
  worktree, also when the branch is merged by ancestry. Ancestry alone still waits. The worktree wait is
  dropped only when local processes could be checked.
- Protected and conventional long-lived branches are never candidates (`protected`, `protection_unknown`), and
  neither is a linked worktree that has one, or the default branch, checked out.
- A worktree in use is skipped: `autopilot_run_active`, `sprint_run_active`, `session_active`, `use_unknown`.
- `after_stack` lists worktrees blocked only by a running stack.

The command deletes merged branches without a question of its own. The ask rule, the digest and the app's
dialogs do not change. The contract is `docs/specs/teardown.md` § A.

