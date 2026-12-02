# Worktree Remove Deletes Ignored Files and Runs Repository Filters

**Origin:** devteam git cleanup review (ADR-0084) | 2026-12-01
**Tags:** git worktree remove, git-ignored files, ignored symlink, nested git repository, collapsed ignored directory, clean filter, worktree cleanup, cleanup digest

> `git worktree remove` without `--force` refuses only tracked and untracked changes. Git-ignored files such as `.env` and local database data are deleted with the directory, and a repository-defined clean filter can run code.

---

## What it is
`devteam git cleanup` removes linked worktrees. Git's own safety check does not cover everything a worktree can hold. Deleting ignored files is deliberate since ADR-0084 (third round): the cleanup lists them, includes them in the confirmed digest, and neutralizes filters itself before it removes anything.

## How it works
1. `git worktree remove <dir>` runs `git status` inside the worktree. A clean status lets the removal proceed.
2. Ignored files are not part of that status, so they are deleted with the directory. Reproduced: a `.env` with a secret and a local data file vanish.
   - An ignored symlink pointing outside the worktree is removed as a link. Its target is untouched.
   - A nested git clone with unpushed commits inside an ignored directory is deleted. Git reports the directory collapsed, so the cleanup lists it only as `cache/`. The cleanup reports it in `ignored_nested_repos`.
3. The child `git status` re-hashes files that the index marks as touched. If a clean filter is set (`filter.<name>.clean` in local or worktree config, bound by `.gitattributes`), git runs it. Reproduced: code execution from repository content.

Rule for `git_cleanup.py`:

| Step | Action |
|------|--------|
| Ignored content | Listed, not blocking. `ignored_files` (secret-looking names first), `ignored_count` and `ignored_nested_repos`, all part of the digest. Plain `git worktree remove` without `--force` |
| Filters | Run every status-like read with the same filter-neutralizing `-c` flags as the read path (`git_read._filter_flags`) |
| Unreadable state | Fail closed: refuse the item and report the reason |
| Filter present | Refuse with `filters_present` when a clean filter is configured and cannot be neutralized |

## Gotchas
- A clean `git status` does not mean nothing is lost. Ignored files are invisible to it, and the cleanup deletes them by design.
- Git reports an ignored directory as one collapsed entry, so `ignored_count` counts it once. A file added inside it after the preview does not change the digest, and the preview does not see it.
- Nested clones in ignored directories are the ignored content that can hold unpushed commits. Check `ignored_nested_repos` before confirming.
- Passing `--force` to `worktree remove` skips even the tracked-change check. Do not use it in cleanup.
- Running a bare `git status` in a worktree can execute a repository filter. Use the guarded runner for every read.

## References
- ADR-0084 `docs/development/adrs/0084-devteam-git-cleanup-removes-stale-branches-and-worktrees-after-a-preview-and-an-explicit-confirmation.md` (third-round amendment: ignored files no longer block)
- `scripts/lib/devteam/git_cleanup.py`
- `scripts/lib/devteam/git_read.py` (`_filter_flags`)
