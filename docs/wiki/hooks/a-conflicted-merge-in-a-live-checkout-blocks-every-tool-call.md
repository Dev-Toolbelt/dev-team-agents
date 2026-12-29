# A Conflicted Merge in a Live Checkout Blocks Every Tool Call

**Origin:** merging main into feat/sprint-forks-autopilot with six text conflicts while the session's hooks were live | 2026-12-28
**Tags:** git merge, conflict markers, merge --abort, syntax error, pre-tool-use, 05b-autopilot-guard.sh, merge-tree, detached worktree, ff-only, hook script

> Read this first: a `git merge` run in the checkout whose hooks are live writes conflict markers into the hook scripts. The next tool call of the session fails, including the `git merge --abort` that would undo it. Probe the merge with `git merge-tree` first, and resolve conflicts outside the checkout.

---

## What it is
Hook scripts run from the checkout that the session works in. A text conflict leaves `<<<<<<<`, `=======` and `>>>>>>>` lines in the working file, and bash reads them as code. Here `scripts/hooks/pre-tool-use/05b-autopilot-guard.sh` failed with `syntax error near unexpected token`.

## How it works
1. `PreToolUse` runs `05b-autopilot-guard.sh` before every tool call, Bash included.
2. The conflicted file fails to parse, so the hook exits non-zero and every call is refused.
3. `git merge --abort` is a Bash call, so it is refused too. Only a terminal outside the session can abort the merge.

## Gotchas
- Probe first, without touching the working tree: `git merge-tree --write-tree --name-only <target> HEAD`. It exits non-zero and lists the conflicted paths when the merge would conflict.
- When the probe reports conflicts, resolve in a detached worktree outside the project: `git worktree add --detach <dir> HEAD`. Merge there, resolve, test there, commit there.
- Then bring the commit into the real worktree with `git merge --ff-only <sha>`. A fast-forward writes no conflict markers.
- Do not run a merge that may conflict in a checkout whose hooks are live, even when a later abort looks easy. The abort is the call that gets blocked.
- A clean probe is not a full test. The probe checks text only; run the affected tests in the detached worktree as well.

## References
- `scripts/hooks/pre-tool-use/05b-autopilot-guard.sh`
- `docs/wiki/git/merge-into-main-when-main-is-not-checked-out.md` (merging without touching the checkout)
- `docs/wiki/git/a-clean-merge-tree-does-not-prove-a-moved-range-is-independent.md` (what a clean merge-tree does not prove)
