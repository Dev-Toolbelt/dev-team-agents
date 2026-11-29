# Re-pointing a project's bind during a workflow run fails its step

**Origin:** Desktop app "New project > Static site" workflow run, where a core upgrade synced the project while its logo-kit step was running | 2026-11-29
**Tags:** devteam sync, sync --all, workflow run, running workflow, workflow_running, PROTECTED_PATHS, changed_protected, bind link, must not change

> A link-mode re-point under a workflow run makes every protected bind path read as changed, and the running step fails with "must not change". The CLI now refuses to sync, bind or unbind a project while another process holds its run lock; a step that fails this way on an older CLI is recovered by putting the links back.

---

## What it is

An unattended workflow run guards the bind artifacts under `.claude/`. Before a run it hashes a fixed set of protected paths. After each step it compares them with the stored baseline. A change to any of them fails the step, because an unattended run must not rewrite the framework it runs on.

In `link` mode each protected path is a link into `core/versions/<version>/`. The engine does not hash the target file. It hashes the link itself.

## How it works

1. `scripts/lib/devteam/workflow.py` defines `PROTECTED_PATHS`. `snapshot_protected` hashes each one.
2. `_hash_file` returns `link:<target>` for a link and a sha256 digest for a regular file.
3. After each step the engine compares the current snapshot with the baseline through `changed_protected`.
4. A changed path stops the step with the message "Files an unattended run must not change …".

When a sync re-points the bind from one core version to another, every link target changes. The engine then reports the whole set as changed, even though no file was edited.

```text
devteam store install --from . --version <next> --activate   # makes <next> current
devteam sync <project>                                       # re-points links to <next>
```

## How to recognise it

- The step ends with "Files an unattended run must not change … were changed by the step", and the list is the bind's `.claude/` paths.
- The count matches the bind, not the work: 184 paths in the measured case.
- `devteam workflow status --path <project>` shows the run as `running`, and the sync happened during it.

## How it was undone

1. Activate the earlier version again: `devteam store use <previous-version>`.
2. Sync the project: `devteam sync <project>`. Every link returns to its old target.
3. Compare again. `changed_protected` against the run's stored baseline returned an empty list.

Restoring the links before the step ended was enough: the step went on and finished, and nothing else in the run had changed.

## How to avoid it

- Since the same day this happened, the CLI refuses it: `sync`, `bind`, `unbind`, `migrate --apply` and `upgrade --apply` exit 4 with `details.reason: "workflow_running"` while another process holds the project's run lock (`workflow.live_run`), and `sync --all` skips that project and reports it under `problems`. A project skipped that way stays on its core version until it is synced again after the run.
- The record is not the signal. `devteam workflow status` goes on saying `running` after a run is killed, so the guard reads the lock's live holder instead. When a refusal names a process that is not a workflow, a killed run left its lock behind: the hint gives the lock file to remove.
- The provider installers run by hand (`install-provider.sh`, `install-codex.sh`, `install-opencode.sh`) refuse the same way, with exit 4 and nothing written, `--dry-run` included. An installer from a release older than this guard does not ask, and ADR-0073 § 3 lists the cases in which a current one cannot.
- To test a new core without touching a running project, install it without `--activate`. Then bind a separate test project with `--pin <version>`.

## Gotchas

- A sync that looks harmless (no file edits, same content) still re-points links. The engine sees the target, not the content.
- Activating a new version changes what `sync --all` targets. Installing with `--activate` is itself the first step of the problem.
- This is a guard against a real change. Do not clear the baseline to get past it.

## References

- `scripts/lib/devteam/workflow.py` (`PROTECTED_PATHS`, `_hash_file`, `snapshot_protected`, `changed_protected`, the "must not change" message)
- `scripts/lib/devteam/cli.py` (`store use`, `sync --all`, `workflow status`, `bind --pin`)
- `docs/wiki/cli/a-workflow-session-loads-commands-from-the-bound-core.md` (a different failure: the run uses a stale core)
