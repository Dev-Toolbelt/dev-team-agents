# ADR-0094: The CLI keeps a machine-local run history, and the app queues tool runs for a busy project

**Date:** 2026-12-05 (accepted 2026-12-05)  
**Status:** Accepted  
**Amended by:** [ADR-0120](0120-tools-ask-their-questions-before-the-run-a-read-only-pre-run-check.md) — the `clarify` feature (§ 9), the `clarification` record field and the `clarified_questions` index count  
**Deciders:** project maintainer, software-architect  
**Amends:** [ADR-0073](0073-the-cli-owns-project-workflows-and-runs-provider-commands-unattended-for-the-app.md) (kept run records and a run history beside the live record; `--run` on `status` and `artifact`), [ADR-0092](0092-standalone-tools-are-workflow-definitions-of-kind-tool-run-on-a-bound-project.md) (run folders are listed again after a restart; in the app, a busy project queues a tool run instead of refusing it)  
**Applies to:** `scripts/lib/devteam/workflow.py`, `scripts/lib/devteam/paths.py`, `app/src/main/workflowIpc.ts`, `app/src/main/workflowSupervisor.ts`, `app/src/main/workflowQueue.ts`, `app/src/renderer/runs/**`

## Context

The desktop app is getting an **Execuções** screen, a minimized-run surface and a project tab for
generated outputs, **Biblioteca** (en **Library**) (`docs/development/plan-app-run-center.md`, spec
`docs/specs/app-run-center.md`). They raise two questions the current design does not answer.

**Which runs happened, and what each produced.** The records cannot answer that today:

- A project keeps **one** record per workflow: `workflow-run.json` for its site run (ADR-0073 § 3) and
  `tool-runs/<tool>.json` for each tool (ADR-0092 § 4). A new run of the same workflow replaces the
  record, so the previous run's steps, events, inputs and `written` list are gone.
- A standalone run lives in its own run folder, which no registry reader lists (ADR-0092 § 3). The app
  learns a run folder only from a `run` line it read in the same session, so after a restart the run
  is invisible (ADR-0092, Negative).
- The record already holds what a history needs: steps with their events, `inputs` (the copies intake
  made, relative to the folder), `written`, provider, options. Nothing has to be captured anew; it only
  has to stop being lost.
- A stop from the app and a quit of the app both close the CLI's stdin, so the record cannot tell
  **Cancelada** (the user stopped it) from **Interrompida** (the app quit).

**What happens when a tool is started on a project that already has a run.** The folder's run lock
and the preflight `idle` check refuse a second run there (ADR-0073 § 3, ADR-0092 § 4), and that rule
stays: two runs writing the same project would collide. A run that reaches an approval step ends with
`needs-input` and releases the lock (ADR-0086), yet the project is not free: its next step writes it.
The user chose that the app waits and starts the run on its own when the project is free.

Constraints: the CLI owns runs and records (ADR-0073 § 1); `--json` changes are additive (ADR-0011,
ADR-0014); every store mutation is locked and atomic; nothing is deleted (No-Destruction Rule); the
app acts only on run-folder paths the CLI vouched for (ADR-0092 § 6); quitting the app stops every run
(`app/src/main/index.ts`, `before-quit`). The interface details live in
`docs/specs/app-run-center-contract.md`.

## Decision

### Run history (CLI)

1. **A run's record is kept per run.** Whenever a run ends (any end reason, including `needs-input`),
   the engine writes a copy of its record to `workflow-runs/<run_id>.json` in the same machine-local state
   directory as the live record, same schema. A resume of that run overwrites the same copy. The live
   record (`workflow-run.json`, `tool-runs/<tool>.json`) and its resume semantics are unchanged.
2. **One machine-wide index**, `data/machines/<machine-id>/run-history.jsonl`, append-only, written
   under the store lock: a `start` line when a run starts or resumes and an `end` line when it ends.
   Lines carry identity, destination, provider, label, origin, times, status, the failed step, what the
   run waits on, the stop cause and the number of files written. No input path, option value or file
   content; the label may hold a client file's name (it is shown to the user anyway). A reader folds
   lines by `run_id` and skips a line it cannot parse.
3. **`devteam workflow history --json`** (new read leaf) returns the folded entries newest first, with
   server-side filters (workflow, kind, project or no project, status, period, a label query, a path)
   and cursor paging, plus the total match count and the projects that appear in the whole history.
   Filters apply before paging, so a match is never hidden behind an unloaded page. The folded
   `status` is one of `running`, `completed`, `failed`, `cancelled`, `interrupted`, `needs-input`; a
   `needs-input` entry carries `waiting_on` (`approval` or `decision`) and `resumable`. The app shows a
   `needs-input` run it no longer holds live in this session as **Aguardando você** (amber) in the
   Histórico, offering **Retomar** when it is resumable (user decision, 2026-12-05); a live one stays a
   waiting card under **Em andamento**. The CLI's values do not change for this.
4. **`--run <run_id>`** is an additive selector on `workflow status` and `workflow artifact`, reading
   the kept record of that run. `export` needs none: a run folder holds one run, and a project run's
   files are opened in place.
5. **`devteam workflow outputs --path <dir> --json`** (new read leaf), read by the **Biblioteca** tab,
   returns the current outputs of the project's live records, grouped by workflow or tool, with
   whether each file still exists. The leaf is named for what it returns, not for the tab's label.
6. **Trust for run-folder paths widens by one source.** Besides a `run` line of this session, main may
   act (Reveal, export, the inputs of a run-again) on a run folder that a `workflow history` entry it
   read reports as a standalone run folder (`workspace: true`, computed by `workflow.is_workspace`); the
   CLI re-vets every path on export as today.

   > **Amended 2026-12-05 (scoped review, security re-review N1), the real trust scope.** Every
   > folder a `workflow history` entry it read lists, project folders included, joins the set of folders
   > main accepts for calls on an existing run (`folderOf` in `app/src/main/workflowIpc.ts`). Two groups
   > of calls use it, each with its own guard:
   >
   > - **Calls that hand the folder back to the CLI:** resume, answer, stop, `status --run` and
   >   `artifact --run`. The CLI validates every path it receives (project identity, run-folder identity,
   >   the run lock).
   > - **Main-side file actions on a run's artifacts:** reveal an artifact, open it (the HTML preview
   >   included), copy it to the clipboard, save an artifact file or a kit as a zip, and an image
   >   artifact's thumbnail. Each acts only on a path taken from the CLI's current `workflow artifact`
   >   listing for that folder (the renderer names a step and a key, never a path), and each path is
   >   checked by `artifactPathProblem` / `artifactFileProblem`: both sides resolved through `realpath`,
   >   the target inside the folder, of an allowed kind and extension. A symbolic link that leads out is
   >   judged by where it lands.
   > - **Run again** (`workflowRunAgainInputs`) reads `status --run`, accepts the record's `inputs_dir`
   >   only when `lstat` shows it is not a symbolic link and its real path is inside the run folder, and
   >   accepts each input only when its real path stays under that directory, before registering it as a
   >   picked file.
   >
   > Actions on a **whole run folder**, **Reveal** of the folder (`revealToolFolder`) and the download
   > of its results (`saveToolResults`, `export --written`), still accept only a run folder of this
   > session or a history entry with `destination: "standalone"` and `workspace: true` (`runFolderOf`).

**Amended 2026-12-30.** Saving a run's log joins the calls that hand the folder back to the CLI: main reads `status --run` for the folder and writes only its own text.

7. **Label and origin.** `workflow run --label <text>` (at most 80 characters, no control characters)
   or the `DEVTEAM_RUN_LABEL` environment variable set the run's label; the flag wins. Absent, the CLI
   stores the default `<workflow title> · <first input file name>` (or `· <folder name>` without
   inputs). `DEVTEAM_RUN_ORIGIN=app` marks a run the app started; absent means `cli`. The app passes
   both through the environment, which an older CLI ignores, so the app needs no version probe to
   start a run. Neither variable is passed on to the provider's child process.

   > **Amended 2026-12-06 (conformance review N1), run notices.** The native notices the supervisor raises
   > when a run ends sit outside [ADR-0078](0078-notification-titles-and-click-actions-are-chosen-by-the-desktop-app-from-the-notification-code.md)'s
   > code map: they never pass through the notification queue and carry no `code`. Each is titled by the run's
   > label, falling back to the workflow name, and a click shows the app window.

8. **Stop cause.** Before closing the CLI's stdin, the app writes one line: `cancel` for a user stop,
   `app-quit` when the app quits. The CLI keeps the last such line it read and records it as
   `stop_cause` on the `end` line, the record and the history. The end `reason` stays `stdin-closed`;
   an older CLI reads and discards the line.
9. **Capability list.** `workflow list --json` gains a top-level `features` array naming what this CLI
   offers (`history`, `outputs`, `run-ref`, `label`, `origin`, `stop-cause`). The app reads it once and
   falls back where a name is missing (contract § Fallbacks).
10. `run-history.jsonl` and the `workflow-runs/` directory join `paths.MACHINE_LOCAL_RECORDS` and its
    mirrors. Neither is rotated or deleted by any command, GC or health check. The directory is not
    named `runs`: the classifier matches a basename at any depth, and a user's own `runs/` folder in
    portable memory would be moved to the machine subtree on `devteam upgrade`.

### Run queue for a busy project (app main process)

11. **The queue lives in the main process, next to the supervisor**, one FIFO per project real path
    (`workflowQueue.ts`). It holds the start request the intake built (tool, path, provider, input file
    ids main already holds, options, label) and nothing else. The CLI gains no queue and no flag for
    it: a run reaches the CLI only when it starts.
12. **A project is busy** when the CLI's preflight `idle` check fails (a live run lock), or when the
    supervisor holds a run for that path whose last state is waiting on an approval (it released the
    lock, but its next step writes the project). A run waiting on an approval that this app session
    does not supervise does not make the project busy, and one the user stops or whose card the user
    dismisses stops making it busy at once (user decision, 2026-12-05): the queue's head is then
    started as in § 14.
13. **Only a tool run "In a project" is queued**, only when the start request asks for it, and only
    when busy is the sole reason it cannot start. Any other failing check refuses the start as today. A
    standalone run never queues (its folder is new); a static-site run never queues (it creates its
    folder).
14. **Start.** When a supervised run on that path ends (or an approval-waiting one is answered and
    then ends), main runs the full preflight for the queue's head and starts it if every check passes.
    If the blocker is a run main does not supervise, main re-checks `idle` every 15 seconds while that
    queue is non-empty. A head whose preflight now fails for another reason becomes **not started**
    with the failing check, stays in the queue's list until the user retries or removes it, and the
    next entry is tried.
15. **Cancel yes, reorder no.** The user can remove any entry. Order is FIFO per project.
16. **Quitting drops the queue.** It is not persisted: quitting already stops every live run, and a
    queued run restored after a restart would start against a project the user may have changed
    since. The quit confirmation lists live and queued runs. A queued run never appears in the CLI
    history, because it never ran.
17. **IPC, not `--json`.** The queue adds app-internal IPC and its own broadcast channel carrying the
    whole queue; the `onWorkflowEvent` channel keeps carrying only the CLI's stream. No CLI output
    changes for the queue.

## Consequences

### Positive
- History survives restarts and covers runs started from the CLI, from either destination, and from
  any app session; standalone runs become reachable again after a restart.
- No new capture path: the kept record is the record the engine already writes.
- The Biblioteca tab costs one CLI call instead of one per record; history search costs one call per
  page whatever the history's size.
- The run lock and the preflight keep their meaning; the queue sits in front of them and never
  bypasses either.
- No CLI process waits on a lock, so there is no lock race and no starvation order to define.
- An older CLI keeps working with a newer app: label and origin travel in the environment, the stop
  line is discarded, and missing reads are known from `features`.

### Negative
- The index grows without bound (about 400 bytes per start/end pair) and every history read parses it;
  a later change may add a compaction that keeps every entry.
- One more state file per run in each state directory, kept with the folder.
- Main trusts a second source of run-folder paths; the `is_workspace` check and the CLI's export
  vetting carry that weight.
- Main holds run requests the CLI has not seen. ADR-0073 § 1 still holds (the CLI owns every run that
  runs), but a queued request is app state that a quit discards.
- The busy rule has an app-side half (a supervised run waiting on an approval) that the CLI's `idle`
  check does not know; a second app window or the CLI can still start a run in that project.
- The 15-second re-check costs one preflight call per waiting project while an unsupervised run holds
  it.
- A run's default label from the CLI uses the folder's name where the app would use the project's
  display name, which lives in the app's settings.

### Neutral
- An older app ignores the new leaves, fields and features.

## Alternatives Considered

| Alternative | Why rejected |
|-------------|-------------|
| App-side history in Electron settings | Misses CLI runs and other sessions; the app would own run records (ADR-0073 § 1) |
| Walk `tool-outputs/` and every registry project at read time, no index | Finds run folders but not past project runs, which are already overwritten |
| Name the kept-record directory `runs/` | The basename classifier matches at any depth; a user's `runs/` folder would turn machine-local |
| Index only, no kept records | The history could list a past project run but not open it or run it again |
| One record file per run instead of the live record | Changes resume and every existing reader of `workflow-run.json` |
| Filter and search the history in the app | Search would only see pages already loaded, or the app would load the whole history |
| `--label` and `--origin` flags only | An older CLI exits with a usage error on an unknown flag; the app would need a version probe before every start |
| A new end `reason` value `cancelled` | An older app treats an unknown reason as unreachable; a separate `stop_cause` field is additive |
| Queue in the CLI: `workflow run --wait` blocks on the folder lock | Several waiting children race for the lock with no defined order; cancel and reorder mean killing processes; a waiting child looks like a live run to `bind`/`sync` |
| Queue in the CLI as a persisted queue file drained by the engine | Needs a long-lived process the CLI does not have, or a drain trigger at every run's end that runs a provider session nobody started |
| Persist the app queue across restarts | Would start runs on a project the user may have changed, with input files that may be gone, without a fresh decision |
| Refuse the start (previous behavior) | The user chose the queue (2026-12-05) |
