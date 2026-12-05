# ADR-0094: The CLI keeps a machine-local run history, and the app queues tool runs for a busy project

**Date:** 2026-12-05  
**Status:** Proposed  
**Deciders:** project maintainer, software-architect  
**Applies to:** `scripts/lib/devteam/workflow.py`, `scripts/lib/devteam/paths.py`, `app/src/main/workflowIpc.ts`, `app/src/main/workflowSupervisor.ts`, `app/src/main/workflowQueue.ts`, `app/src/renderer/runs/**`

## Context

The desktop app is getting a Runs screen, a minimized-run surface and a project tab for generated
outputs, **Biblioteca** (en **Library**) (`docs/development/plan-app-run-center.md`). They raise two questions the current design does
not answer.

**Which runs happened, and what each produced.** The records cannot answer that today:

- A project keeps **one** record per workflow: `workflow-run.json` for its site run (ADR-0073 § 3) and
  `tool-runs/<tool>.json` for each tool (ADR-0092 § 4). A new run of the same workflow replaces the
  record, so the previous run's steps, events and `written` list are gone.
- A standalone run lives in its own run folder, which no registry reader lists (ADR-0092 § 3). The app
  learns a run folder only from a `run` line it read in the same session, so after a restart the run
  is invisible (ADR-0092, Negative).
- The record already holds what a history needs: steps with their events, `written`, provider,
  options. Nothing has to be captured anew; it only has to stop being lost.

**What happens when a tool is started on a project that already has a live run.** The folder's run
lock and the preflight `idle` check refuse a second run there (ADR-0073 § 3, ADR-0092 § 4), and that
rule stays: two runs writing the same project would collide. The user chose that the app waits and
starts the run on its own when the project is free, instead of refusing it.

Constraints: the CLI owns runs and records (ADR-0073 § 1); `--json` changes are additive (ADR-0011,
ADR-0014); every store mutation is locked and atomic; nothing is deleted (No-Destruction Rule); the
app acts only on run-folder paths the CLI vouched for (ADR-0092 § 6); quitting the app stops every run
(`app/src/main/index.ts`, `before-quit`).

## Decision

### Run history (CLI)

1. **A finished run's record is kept.** When a run ends (any end reason), the engine writes a copy of
   its final record to `runs/<run_id>.json` in the same machine-local state directory as the live
   record, same schema. The live record (`workflow-run.json`, `tool-runs/<tool>.json`) and its resume
   semantics are unchanged.
2. **One machine-wide index**, `data/machines/<machine-id>/run-history.jsonl`, append-only, written
   under the store lock: one line when a run starts and one when it ends, each with `run_id`,
   `workflow`, `kind`, `destination`, `path` (real path), `project_id` (or `null` for a run folder),
   `provider`, `label`, `origin` (`app` when the app started the run, else `cli`; set from an app-only
   flag or environment variable, so a missing value reads `cli`), `at`, and on the end line `status`, `failed_step`, `written_count`. No input
   path, option value or file content. A reader folds lines by `run_id`; a start with no end and no
   live run is reported `interrupted`.
3. **`devteam workflow history [--path <dir>] [--workflow <name>] [--limit N] --json`** (new read
   leaf) returns the folded entries, newest first; `--path` limits to one project or run folder.
   `workflow status` gains `--run <run_id>`, reading a kept record (additive selector).
4. **`devteam workflow outputs --path <dir> --json`** (new read leaf), read by the project's
   **Biblioteca** tab, returns the current outputs of the project's live records, grouped by workflow or tool, each with `key`, `title`, relative `path`,
   `exists`, `run_id` and `finished_at`. Paths resolve inside the project as `artifact` does. The leaf
   is named for what it returns, not for the app tab's label.
5. **Trust for run-folder paths widens by one source.** Besides a `run` line of this session, main may
   act (Reveal, export) on a run folder whose path came from `workflow history` and for which
   `workflow.is_workspace` holds; the CLI re-vets it on export as today.
6. **`workflow run` takes `--label <text>`** (at most 80 characters, control characters refused),
   kept in the record, the `run` line and the history. Absent means `null`; the app derives a default.
7. `run-history.jsonl` and the `runs/` directory join `paths.MACHINE_LOCAL_RECORDS` and its mirrors.
   Neither is rotated or deleted by any command, GC or health check.

### Run queue for a busy project (app main process)

8. **The queue lives in the main process, next to the supervisor**, one FIFO per project real path
   (`workflowQueue.ts`). It holds the full start request the intake built (tool, path, provider,
   inputs, options, label) and nothing else. The CLI gains no queue and no flag for it: a run reaches
   the CLI only when it starts, so the CLI never holds a run that is not running.
9. **Only a tool run "In a project" is queued**, and only when the project's sole failing preflight
   check is `idle`. Any other failing check refuses the start as today, so a queued run does not wait
   minutes to fail on a missing provider or input. A standalone run never queues (its folder is new);
   a static-site run never queues (it creates its folder).
10. **Start.** When the supervisor reports the end of the run that holds the project, main runs the
    full preflight for the queue's head and starts it if every check passes. If the blocker is a run
    main does not supervise (started from the CLI or another app instance), main re-checks `idle`
    every 15 seconds while that queue is non-empty. A head whose preflight now fails for another
    reason leaves the queue as **not started**, with the failing check, and the next entry is tried.
    A blocker paused on an approval step still holds the project; its queue waits.
11. **Cancel yes, reorder no.** The user can remove any queued entry. Order is FIFO per project. A
    second queued run in the same project is rare enough that reordering does not pay for its UI and
    keyboard cost; it can be added later without changing this decision.
12. **Quitting drops the queue.** It is not persisted: quitting already stops every live run, and a
    queued run restored after a restart would start against a project the user may have changed
    since. The quit confirmation lists live and queued runs. A queued run never appears in the CLI
    history, because it never ran.
13. **IPC, not `--json`.** The queue adds app-internal IPC (`workflowStart` may answer `queued` with a
    queue id; `workflowQueueList`, `workflowQueueCancel`; a queue event on the existing workflow event
    channel). No CLI output changes for the queue.

## Consequences

### Positive
- History survives restarts and covers runs started from the CLI, from either destination, and from
  any app session; standalone runs become reachable again after a restart.
- No new capture path: the kept record is the record the engine already writes.
- The project outputs tab costs one CLI call instead of one per record.
- The run lock and the preflight keep their meaning; the queue sits in front of them and never
  bypasses either.
- No CLI process waits on a lock, so there is no lock race and no starvation order to define.

### Negative
- The index grows without bound (about 400 bytes per run); a later change may add a compaction that
  keeps every entry.
- One more state file per run in each state directory, kept with the folder.
- Main trusts a second source of run-folder paths; the `is_workspace` check and the CLI's export
  vetting carry that weight.
- Main holds run requests the CLI has not seen. ADR-0073 § 1 still holds (the CLI owns every run that
  runs), but a queued request is app state that a quit discards.
- The 15-second re-check costs one preflight call per waiting project while an unsupervised run holds
  it.

### Neutral
- An older app ignores the new leaves; a newer app on an older CLI falls back to the session's runs and
  composed `status` / `artifact` reads, and the queue works unchanged (it uses only `preflight` and
  `run`).

## Alternatives Considered

| Alternative | Why rejected |
|-------------|-------------|
| App-side history in Electron settings | Misses CLI runs and other sessions; the app would own run records (ADR-0073 § 1) |
| Walk `tool-outputs/` and every registry project at read time, no index | Finds run folders but not past project runs, which are already overwritten |
| Index only, no kept records | The history could list a past project run but not open it |
| One record file per run instead of the live record | Changes resume and every existing reader of `workflow-run.json` |
| Queue in the CLI: `workflow run --wait` blocks on the folder lock | Several waiting children race for the lock with no defined order; cancel and reorder mean killing processes; a waiting child looks like a live run to `bind`/`sync` |
| Queue in the CLI as a persisted queue file drained by the engine | Needs a long-lived process the CLI does not have, or a drain trigger at every run's end that runs a provider session nobody started |
| Persist the app queue across restarts | Would start runs on a project the user may have changed, with input files that may be gone, without a fresh decision |
| Refuse the start (previous behavior) | The user chose the queue (2026-12-05) |
