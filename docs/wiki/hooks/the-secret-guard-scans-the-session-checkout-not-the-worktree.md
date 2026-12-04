# The Secret Guard Scans the Session Checkout, Not the Worktree

**Origin:** app-i18n sprint 1, commits made from a linked worktree and in one chained call | 2026-12-04
**Tags:** secret guard, 03b-staged-secret-guard.sh, gitleaks, git commit, chained command, git -C, staged files, pre-commit, cd, ADR-0059

> Read this first: the commit-time secret guard scans the repository of `git -C <dir>` when the command has one, and otherwise the repository of the hook's own working directory. A leading `cd <worktree> &&` is not read, so a commit can be checked against another checkout's staged files.

---

## What it is
`scripts/hooks/pre-tool-use/03b-staged-secret-guard.sh` refuses a `git commit` whose changes carry a secret (ADR-0059). On a shell call that runs `git commit`, it runs `gitleaks git --pre-commit --staged --redact` against the repository the commit targets. It refuses with exit 2, naming the file, line and rule of each finding.

## How it works
1. The hook reads the command text. A `git -C <dir>` or `git -C "<dir>"` argument sets the target directory.
2. With no `-C`, the target is the hook's own working directory, which is the session's directory. A `cd <dir> &&` prefix in the command is not parsed.
3. `git -C <target> rev-parse --show-toplevel` resolves the repository root. The scan then runs against that repository's index.
4. The scan runs when the hook fires, before the command executes. Anything the command stages later in the same call is not yet in the index.

## Gotchas
- A chained `git add <docs> && git commit` is refused. The guard ran before the `git add`, and the report listed files under `.dev-team-agents/skills/skills/…` that were not staged in that call. Stage in one call and commit in a separate call; that passed.
- During a rebase in a linked worktree, `cd <worktree> && git commit` was refused for the main checkout's staged files, because the hook scanned its own directory. `git -C <worktree> commit` passed and scanned the right tree.
- The hook's header calls `cd x && git commit` into another repository a case it walks past. In practice the hook does not walk past it: it scans the wrong repository, which is the failure seen here. Use `git -C <dir>` whenever the commit is not in the session's directory.
- The guard is a check on the ordinary spelling, not a boundary. The CI security job and a project's own pre-commit hook are the backstops.
- A refusal of files you did not stage is a scan of someone else's index, not a leak in your change. Check `git diff --cached --name-only` in the target repository before editing the content.

## References
- `docs/development/adrs/0059-gitleaks-blocks-a-commit-that-carries-a-secret-and-ci-scans-history-and-code.md`
- `scripts/hooks/pre-tool-use/03b-staged-secret-guard.sh` (header and repository resolution)
