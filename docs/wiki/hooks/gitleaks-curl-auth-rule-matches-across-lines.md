# A Gitleaks Finding Is Reported at the First Line of a Multi-Line Match

**Origin:** commit hook refusal on the autopilot guard tracker-write branch | 2026-12-16
**Tags:** gitleaks, curl-auth-user, 03b-staged-secret-guard.sh, git commit, multi-line match, gitleaks:allow, gitleaksignore, false positive, pre-commit, whole Bash call, git add

> A `curl-auth-user` finding can point at a line several lines above the value that matched; fix the reported line, not the line you think is wrong, and a blocked commit also drops any `git add` in the same call.

---

## What it is

The secret guard (`scripts/hooks/pre-tool-use/03b-staged-secret-guard.sh`) runs `gitleaks git --pre-commit --staged` on a `git commit` (ADR-0059). The rule `curl-auth-user` matches a `curl` credential argument (`-u user:value`) and can span up to five lines of text. Gitleaks reports the finding at the **first line of the match**, not at the value that triggered it.

## How it works

1. A test fixture contains a `curl` call whose `-u` argument is a placeholder.
2. The match starts on the `curl` line and ends on the line that holds the argument, up to five lines later.
3. The guard reports the first line. Reading only that line shows no credential, which makes the finding look wrong.
4. The commit is refused with exit 2 until the finding is resolved.

## Gotchas

- Look at the next four lines after the reported line to find the value that matched.
- When the value is not a real secret, the sanctioned fixes are:
  - A `# gitleaks:allow` comment on the reported line, or
  - A fingerprint in `.gitleaksignore`.
  Do not weaken the rule, remove the rule, or move the fixture to bypass the scan.
- Describe a placeholder in prose. Never paste the matched string, even a fake one, into a wiki entry or a commit message.
- When the hook blocks a commit, it blocks the whole Bash call. A `git add` in the same call never runs, so the next call must stage the files again before it commits.

## References

- `docs/development/adrs/0059-gitleaks-blocks-a-commit-that-carries-a-secret-and-ci-scans-history-and-code.md`
- `docs/wiki/hooks/the-secret-guard-scans-the-session-checkout-not-the-worktree.md`
