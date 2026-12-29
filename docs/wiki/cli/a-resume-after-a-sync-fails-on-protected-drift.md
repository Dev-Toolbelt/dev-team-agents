# A resumed run keeps its protected baseline, so a sync in between fails the step

**Origin:** Workflow resume across an older workflow definition, after a `devteam sync` and a plugin MCP reconcile during the paused run | 2026-12-02
**Tags:** devteam workflow run --resume, protected_baseline, inputs_ignored, changed_protected, must not change, .mcp.json, PROTECTED_PATHS, workflow resume

> A resumed run keeps the protected baseline it was recorded with, so a protected file that a sync, an update or a plugin MCP reconcile changed in between makes the first command step fail at once with "must not change". Restore the file or start a new run.

---

## What it is

`devteam workflow run --resume` continues a stored run, including one recorded by an older workflow definition. The run record keeps two internal keys from its first start: `protected_baseline` (hashes of the protected paths) and `inputs_ignored`.

## How it works

1. `snapshot_protected` in `scripts/lib/devteam/workflow.py` records the baseline when the run starts. A resume that finds no baseline takes one; a resume that finds one keeps it.
2. Upgrading a run to a newer definition, or resuming it plainly, leaves both keys unchanged.
3. After each command step, `changed_protected` compares the disk with the kept baseline.
4. A protected path that differs stops the step with "must not change".

Re-taking the baseline on resume was tried and reverted after a security review. It would accept tampering that a failed step left on disk, such as a `.git/config` remote or `insteadOf` rule, or a provider hook.

## How to recognise it

- The first command step after resuming fails immediately.
- The failure lists a protected path, for example `.mcp.json`.
- The file changed between the two runs, through `devteam sync`, an update, or a plugin MCP reconcile (ADR-0075 writes `.mcp.json`).

## How to recover

| Situation | Action |
|-----------|--------|
| The change was unintended | Restore the file to its earlier content, then resume |
| The change is the new intended state | Start a new run; the new run takes a fresh baseline |
| A `devteam bind` or `sync` moved the project during the paused run | Resume. Since 2026-12-28 the baseline moves with that bind when its conditions hold (ADR-0073 § 3). If the resume is still refused, start a new run |

**Amended 2026-12-28.** A bind or `sync` that runs on the run's own project moves its baseline only when the
run's protected files matched it before the bind, and the bind changes only files it accounts for. A run whose
files already differed before the bind, including one that failed before this fix on a project already synced,
stays refused. Its way on is a new run.

Do not clear `protected_baseline` by hand to get past the failure. That removes the check for every path.

## References

- `docs/wiki/cli/syncing-a-project-during-a-workflow-run-fails-its-step.md` (related, different cause: a sync during a run)
- ADR-0086 § 4 and `CLAUDE-md/cli.md` for the resume contract
- `scripts/lib/devteam/workflow.py` (`snapshot_protected`, `changed_protected`, `_run_locked` resume branch)
