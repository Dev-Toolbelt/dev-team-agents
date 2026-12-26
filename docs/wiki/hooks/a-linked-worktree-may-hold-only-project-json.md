# A Linked Worktree May Hold Only project.json

**Origin:** the closing-format hook printed nothing in a linked worktree of a bound project, fixed in commit 478d3ca | 2026-12-25
**Tags:** linked worktree, project.json, .dev-team-agents, git-common-dir, UserPromptSubmit, 07-closing-format.sh, 04-language.sh, hook fallback

> Read this first: a hook that tests for the `.dev-team-agents/` directory stays silent in a linked worktree of a bound project, because that directory holds only `project.json` there. Test for the file the hook needs, then fall back to the main checkout through `git rev-parse --git-common-dir`.

---

## What it is
A linked worktree (`git worktree add`) of a bound project gets a `.dev-team-agents/` directory that contains `project.json` and nothing else. The core (skills, scripts, resolved preferences) lives only in the main checkout. A directory test therefore says "installed" when the core is absent.

## How it works
1. The hook builds the path it needs, for example `.dev-team-agents/skills/shared/output-format/references/closing-message.md`.
2. If that file is not under `$PWD`, it runs `git rev-parse --git-common-dir`. The parent of that path is the main checkout.
3. It reads the file, and the preferences next to it, from the main checkout. It says `(in the main checkout)` in its output.

`07-closing-format.sh` used to test `[ -d "${PWD}/.dev-team-agents" ]`. In a linked worktree that test passed, the file check failed, and the hook exited before the fallback ran. Commit 478d3ca decides by the file instead.

## Gotchas
- A directory test cannot tell a full core from a partial one. Test the file the hook reads.
- `04-language.sh` still used the directory test at the time of writing (line 13). It then reads preferences from the worktree only, finds none, and exits silently. A fix is on branch `claude/vigilant-bassi-25219a`. Check that hook before you copy its pattern.

## References
- `scripts/hooks/user-prompt-submit/07-closing-format.sh` (the pattern)
- `scripts/hooks/user-prompt-submit/04-language.sh` (line 13 at the time of writing)
- `docs/wiki/git/worktree-session-lives-in-the-main-checkout.md`
