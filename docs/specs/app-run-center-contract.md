---
spec: app-run-center.md
---

## Contract — Run center: background runs, run history, run queue, project Biblioteca

Decision record: ADR-0094 (amends ADR-0092). Base contracts: ADR-0073 (workflow engine, stream,
record), ADR-0086 (approval steps), ADR-0092 and `docs/specs/app-tools-contract.md` (tools, run
folders, `--workflow`, `export --written`), ADR-0011/0014 (`--json` is additive), ADR-0090 (catalog).
Every `--json` change below adds a key, a leaf or an optional selector; no existing key changes type,
meaning or presence.

### Interfaces

#### CLI (`scripts/lib/devteam/workflow.py`, `cli.py`)

**Capability list on `devteam workflow list [--kind …] --json`** — covers S59 — changes ADR-0073 row
- Response gains a top-level `features: string[]`, the same for every `--kind`. Values this contract
  defines: `history` (the `history` leaf), `outputs` (the `outputs` leaf), `run-ref` (`--run` on
  `status` and `artifact`), `label` (`--label`, `DEVTEAM_RUN_LABEL`, `label` on the record and the run
  line), `origin` (`DEVTEAM_RUN_ORIGIN`, `origin` on the record and the run line), `stop-cause` (the
  stdin stop line). An unknown value is ignored by readers; a missing key reads as `[]`.

**`devteam workflow run … [--label TEXT]`** and its environment — covers S12, S13, S14, S56 — changes
`app-tools-contract` row
- `--label TEXT`: trimmed; 1–80 characters after trimming; no character of Unicode category `Cc`
  (controls), `Cf` (format and bidi controls, such as U+202E), `Co` (private use) or `Cs` (a lone
  surrogate). Otherwise exit 2 (usage) with `details.reason: "invalid_label"`, before any check runs
  and before a run folder is created.
- `DEVTEAM_RUN_LABEL`: same validation, used when `--label` is absent; an invalid value is ignored (the
  default applies) with an `activity` warning, because the app cannot see a usage error before the
  stream starts.
- Default when neither is given: `<definition title> · <basename of the first --input value>`, or
  `<definition title> · <basename of the run's folder>` when the run has no input. On `--resume` the
  stored label is kept and any new label is ignored with an `activity` warning.
- `DEVTEAM_RUN_ORIGIN`: `app` marks a run the app started; any other value or absent means `cli`. On
  `--resume` the stored origin is kept: the run keeps saying who started it, whoever resumes it.
- The CLI removes `DEVTEAM_RUN_LABEL` and `DEVTEAM_RUN_ORIGIN` from the environment of the provider's
  child process.
- The `run` line gains `label: string` and `origin: "app" | "cli"` for every workflow kind (additive).

**Stop line on stdin** — covers S26, S30, S32 — new
- While a run streams, a line on its stdin equal to `cancel` or `app-quit` (trimmed, ASCII, at most 16
  bytes) sets the run's stop cause; any other line is ignored; the last valid line wins. Closing stdin
  stops the run as today (`reason: "stdin-closed"`).
- The `end` line gains `stop_cause: "cancel" | "app-quit" | null` (additive; `null` when stdin closed
  with no stop line, or the run ended for another reason).
- A run waiting on an approval when the app quits stays `needs-input`: it already ended (ADR-0086), no
  CLI process is left to read a stop line, and nothing is written. It shows as **Aguardando você** in
  the Histórico after a restart and can be resumed.

**Run record fields** (`workflow-run.json`, `tool-runs/<tool>.json`, kept copies) — covers S15, S30,
S39 — changes the ADR-0073 record
- New keys: `label: string`, `origin: "app" | "cli"`, `stop_cause: "cancel" | "app-quit" | null`.
  A record written before this change has none of them; readers treat a missing `label` as `null`,
  `origin` as `"cli"`, `stop_cause` as `null`.
- `workflow status` returns them in `run` with the other non-internal keys.

**Kept record `workflow-runs/<run_id>.json`** — covers S31, S42, S43 — new
- Location: the same machine-local state directory as the run's live record
  (`paths.machine_project_dir(project_id)/workflow-runs/<run_id>.json`; for a run folder, the directory its
  validated identity gives, as `_workspace_record_path`). `run_id` matches `^[0-9a-f]{16}$`.
- Written atomically at every `end` (any reason, `needs-input` included), after the live record is
  saved; a resume of the same `run_id` overwrites it. Same schema as the live record.
- Never deleted, rotated or garbage-collected.
- The directory is named `workflow-runs`, not `runs`: `paths.is_machine_local_record` matches a
  basename at any depth (`docs/wiki/store/machine-local-basename-matches-any-depth.md`), so a generic
  name would route a user's own `runs/` folder in portable memory to the machine subtree.

**History index `data/machines/<machine-id>/run-history.jsonl`** — covers S31, S57, S58 — new
- Append-only, UTF-8, one JSON object per line, each append under the store lock `run-history` and
  written with one `write` of the whole line. A reader skips a line that is not valid JSON or lacks
  `v`, `e` or `run_id`.
- `start` line, written after the `run` line is emitted (first start and every resume):
  `{"v": 1, "e": "start", "run_id", "workflow", "kind": "project"|"tool", "destination":
  "project"|"standalone"|null, "path" (real path of the folder), "project_id" (string, or null for a run
  folder), "provider", "label", "origin", "at" (epoch seconds, float)}`.
  `destination` is `null` for a project workflow.
- `end` line, written after the kept record: `{"v": 1, "e": "end", "run_id", "at", "status":
  "completed"|"failed"|"needs-input"|"interrupted", "failed_step": string|null, "waiting_on":
  "approval"|"decision"|null, "stop_cause", "written_count": int}`. `waiting_on` is `approval` when the
  run ended `needs-input` on an approval step, `decision` when on a command step, else `null`.
- Holds no input path, option value, answer note or file content.

**`devteam workflow history --json`** — covers S27–S37, S57, S61 — new
- Options (all optional, all combinable):
  - `--path DIR`: only runs whose `path` is the real path of DIR.
  - `--workflow NAME` (repeatable): only those workflow or tool names.
  - `--kind project|tool`.
  - `--project ID` (repeatable) and `--no-project` (runs with `project_id: null`): together, a run
    matching either is kept.
  - `--status S` (repeatable), S in `running`, `completed`, `failed`, `cancelled`, `interrupted`,
    `needs-input` (see the fold below).
  - `--since EPOCH`, `--until EPOCH`: `started_at` in `[since, until)`.
  - `--query TEXT`: 1–80 characters; case-insensitive (Unicode casefold) substring of `label`.
  - `--limit N`: 1–200, default 50.
  - `--cursor TOKEN`: the `next_cursor` of the previous page with the same filters.
- Fold, per `run_id`: identity fields from the first `start` line; `label` from the latest `start`;
  `started_at` = first `start.at`; `finished_at` = the latest `end.at` if it follows the latest
  `start`, else `null`. `status`:
  - `running` when the latest line is a `start` and `workflow.live_run(path)` holds a lock;
  - `interrupted` when the latest line is a `start` and no lock is held;
  - otherwise from the latest `end`: `completed`, `failed`, `needs-input`, or for `interrupted`:
    `cancelled` when `stop_cause` is `cancel`, else `interrupted`.
- Status shown by the app (renderer mapping; the CLI values above do not change):

  | CLI `status` | Condition | Histórico status (tone) | Row and detail action |
  |---|---|---|---|
  | `completed` | — | **Concluída** | per S33 |
  | `failed` | — | **Falhou** | per S33, S44 |
  | `cancelled` | — | **Cancelada** | per S33 |
  | `interrupted` | — | **Interrompida** | per S33 |
  | `needs-input` | the app does not hold a live snapshot of that run (`run_id`) in this session; `waiting_on` is `approval` or `decision` | **Aguardando você** (en **Waiting for you**, amber, the waiting tone) | **Retomar** when `resumable` is true (`workflowResume`), for a run in a project; a standalone run never offers **Retomar**, only **Executar novamente** (app-tools S20) |
  | `needs-input` | the app holds a live snapshot of that run | not listed in Histórico; the run is a waiting card under **Em andamento** | per S6 |
  | `running` | — | not listed in Histórico (S61) | — |

  The **Status** chip **Aguardando você** queries `--status needs-input`.
- Order: `started_at` descending, then `run_id` descending. Filters apply before paging.
- Response: `{"runs": [Entry], "next_cursor": string|null, "total": int, "facets": {"projects":
  [{"project_id", "path"}], "standalone": bool}}`. `total` counts every entry matching the filters;
  `facets` is computed over the whole history, unfiltered (the **Projeto** select); `next_cursor` is
  `null` on the last page.
- `Entry`: `run_id`, `workflow`, `kind`, `destination`, `path`, `project_id`, `provider`, `label`,
  `origin`, `started_at`, `finished_at`, `status`, `failed_step`, `waiting_on`, `stop_cause`,
  `written_count` (int, 0 while running), `resumable` (bool, from the kept record, false when it
  cannot be read), `folder_exists` (bool), `workspace` (bool, `workflow.is_workspace(path)` at read
  time; false when the folder is gone).
- Cursor: opaque, URL-safe base64 of the last entry's sort key, at most 200 characters; one that does
  not decode exits 2 with `details.reason: "invalid_cursor"`.
- Errors: a bad option value exits 2 (`details.reason`: `invalid_status`, `invalid_limit`,
  `invalid_query`, `invalid_period`); `--path` naming a missing folder exits 2
  (`details.reason: "no_such_path"`); a missing index file is an empty result, not an error.
  `--kind` is restricted by the parser's `choices`, so a bad value is an ordinary usage error and the
  `invalid_kind` reason is never reached.

**`--run RUN_ID` on `devteam workflow status` and `devteam workflow artifact`** — covers S38–S46 —
changes ADR-0073 / `app-tools-contract` rows
- Reads `workflow-runs/<RUN_ID>.json` of the folder `--path` names, `--workflow` selecting a tool's directory
  as today. The response shape is unchanged (`status` → `{"run": …}`, `artifact` → the artifacts of
  that run's step, resolved against the folder as today, each file with its current existence).
- `run` from `status --run` carries `inputs` (`{key: [path relative to the folder]}`, the copies intake
  made), `options`, `provider`, `label`, `origin`, `stop_cause`, `written` (tools), steps with events,
  and `inputs_dir` (additive): the run's real client-inputs directory, relative to the run's folder.
  The app rejects `inputs_dir` (and every input under it) when it is a symbolic link or its real path
  leaves the run's folder.
- Errors: a `RUN_ID` that does not match `^[0-9a-f]{16}$` → exit 2, `details.reason:
  "invalid_run_id"`; no kept record for it → exit 1, `"no_such_run"`; a kept record that exists but
  cannot be read or parsed → exit 1, `"unreadable_run"`.

**`devteam workflow outputs [--path DIR] --json`** — covers S47, S48, S49 — new
- `--path` defaults to the current directory, as on the other `workflow` leaves. DIR must be a bound
  project (not a run folder): otherwise exit 2 (`details.reason: "not_a_project"`).
- Reads the project's live site record and each tool's live record. For a tool: one item per path in
  `written`. For a project workflow: one item per artifact its definition declares with `show` not
  `false`, for each step whose status is `done`.
- Response: `{"groups": [{"workflow", "kind", "title", "run_id", "finished_at", "items": [{"step",
  "key", "title", "path" (relative to DIR), "type": "file"|"folder", "kind":
  "image"|"html"|"text"|"pdf"|"other", "exists": bool}]}], "count": int}`; `count` is the number of
  items, missing ones included. A project with no record gives `{"groups": [], "count": 0}`.

#### Log fields and the log file (amended 2026-12-30: ADR-0073 § 2, § 3; ADR-0086 § 4; ADR-0094 § 6)
- Kept `activity`, `substep` and `finding` events carry `at` (epoch seconds). The `activity` line of a failed shell command carries `exit_code`: the number only, never the command's output.
- The run record gains `environment`: `{devteam_cli, devteam_core, os, provider_version}`, written at every start and resume. It holds no path or user setting.
- `saveRunLog(projectPath, workflow?, runId?)` and `saveCheckLog(checkId)` (IPC): main reads `workflow status --path <dir>` (with `--run` for a run) and writes only its own text, to the path a save dialog returned. The renderer sends ids only.
- Per run, main keeps up to 5,000 lines and 1,000,000 characters while the app is open; afterwards only what the CLI recorded (300 events per step) is in the file.

#### Main process ↔ renderer (`app/src/shared/api.ts`, preload, `workflowIpc.ts`)

All new calls validate their arguments in main as the existing workflow calls do; the renderer never
names a filesystem path that main has not already vouched for (ADR-0092 § 6, ADR-0094 § 6).

**`workflowList` result** — covers S59
- `WorkflowList` gains `features: readonly string[]` (absent from an older CLI → `[]`).

**Start, with label and queue** — covers S10, S12–S17, S19, S20
- `WorkflowRequest` and the tool start request gain an optional `label?: string` (the app's label, the
  S14 suffix already applied; absent, the CLI's default applies) and the tool start request gains
  `queueIfBusy?: boolean`.
- Main sets `DEVTEAM_RUN_LABEL` and `DEVTEAM_RUN_ORIGIN=app` on the child.
- `WorkflowStartAnswer` gains the variant `{ started: false; queued: true; entry: WorkflowQueueEntry }`
  (existing variants unchanged; the refusal variant keeps `message` and has no `queued`).
- Queueing happens only when all hold: a tool, destination `project`, `queueIfBusy: true`, and the
  project is busy (below) with every other preflight check passing. Busy without `queueIfBusy` is a
  refusal with the existing `idle` message.

**`workflowBusy(projectPath)`** — covers S16, S18, S22 — new
- Answer: `{ busy: false } | { busy: true; label: string | null; external: boolean }`.
- Busy when the supervisor holds a run for that path that is running, or whose last snapshot is
  waiting on an approval (`label` = its label, `external: false`); else when the CLI preflight `idle`
  check fails (`label: null`, `external: true`). `projectPath` must be a listed project.
- A run waiting on an approval stops making its project busy as soon as the user stops it or
  dismisses its card (user decision, 2026-12-05). Both go through `workflowStop(projectPath)`: no CLI
  process is running, so nothing is written to any CLI; main clears the snapshot's approval, marks the
  project freed, and runs the queue's head through the full preflight, as when a run ends. The record
  stays `needs-input`, so the run reappears in the Histórico as **Aguardando você** and can still be
  resumed.

**Queue: `workflowQueueList()`, `workflowQueueRemove(id)`, `workflowQueueRetry(id)`,
`onWorkflowQueue(listener)`** — covers S17, S18, S21–S26, S37 — new
- `WorkflowQueueEntry`: `{ id: string (random, opaque); workflow: string; projectPath: string;
  projectId: string; label: string; provider: Provider; enqueuedAt: number (ms epoch); position:
  number (1-based among the `queued` entries of its project; `0` for a `not-started` entry, which holds
  no place in line); state: 'queued' | 'not-started'; blocker: { label: string |
  null; external: boolean } | null; problem: { check: string; message: string } | null }`.
- `onWorkflowQueue` broadcasts the whole list on its own channel after every change; the channel
  `onWorkflowEvent` is unchanged.
- `workflowQueueRemove(id)` removes a `queued` or `not-started` entry →
  `WorkflowActionAnswer`; an unknown id answers `{ ok: false }`.
- `workflowQueueRetry(id)` (a `not-started` entry only): runs the full preflight; all pass → starts it
  (the entry leaves the queue, the run appears on `onWorkflowEvent`); only busy → the entry becomes
  `queued` at the end of its project's queue; otherwise stays `not-started` with the new `problem`.
- Start order, the 15-second re-check for an external blocker, and the drop on quit follow
  ADR-0094 § 11–16. A queue entry never reaches the CLI before it starts.

**Snapshot and stop** — covers S4, S15, S26, S32
- `WorkflowSnapshot` gains `label?: string`, `origin?: 'app' | 'cli'`, and `end.stop_cause?:
  'cancel' | 'app-quit' | null`, filled from the `run` and `end` lines when present.
- `workflowStop(projectPath)` writes `cancel\n` to the child's stdin, then closes it. `stopAll()` (the
  quit path) writes `app-quit\n`, then closes. A write error is ignored; closing still stops the run.
- The quit confirmation reads the supervisor's live runs and the queue; both lists show labels.

**History and run references** — covers S30–S46, S61 — new
- `workflowHistory(query: WorkflowHistoryQuery) → OperationResult<WorkflowHistory>`.
  `WorkflowHistoryQuery`: `{ workflows?: string[]; kind?: WorkflowKind; projectIds?: string[];
  noProject?: boolean; statuses?: WorkflowHistoryStatus[]; since?: number; until?: number; query?:
  string; limit?: number; cursor?: string }`, each validated against the CLI's limits above.
  `WorkflowHistory` mirrors the CLI response. After a successful read, main remembers each entry's
  `path` as a **history path** and, when `destination` is `standalone` and `workspace` is true, adds it
  to the run folders it accepts for the whole-folder actions `revealToolFolder` and `saveToolResults`.
- A history path, project folders included, is also accepted by every call on an existing run's
  artifacts: `workflowStatus`, `workflowArtifact`, `revealWorkflowArtifact`, `openWorkflowArtifact`
  (HTML preview included), `copyWorkflowArtifact`, `saveWorkflowArtifactFile`,
  `saveWorkflowArtifactZip`, `workflowArtifactPreview`, plus `workflowResume`, `workflowAnswer`,
  `workflowStop` and `workflowRunAgainInputs`. Main acts only on a path from the CLI's current
  `workflow artifact` answer for that folder, checked by `artifactPathProblem` /
  `artifactFileProblem` (real path inside the folder, allowed kind and extension); Run again adds the
  `inputs_dir` check below (ADR-0094 § 6).
- `WorkflowRunRef`: `{ path: string; workflow: string; runId: string }`; `path` must be a listed
  project, a run folder of this session, or a history path.
- `workflowResume(projectPath, workflow?)` gains an optional trailing `workflow`, passed as
  `--workflow`, so a tool run waiting in a project is resumed from its own record rather than the
  project's site record.
- `workflowStatus(projectPath, workflow?, runId?)` and `workflowArtifact`,
  `workflowArtifactPreview`, `openWorkflowArtifact`, `revealWorkflowArtifact` gain an optional
  trailing `runId`, passed as `--run`.
- `workflowRunAgainInputs(ref: WorkflowRunRef) → { ok: true; workflow: string; destination:
  ToolDestination; projectId: string | null; provider: Provider | null; options: Record<string,
  string>; files: WorkflowRunAgainFile[] } | { ok: false; message: string }` (S43). Main reads
  `status --run`, resolves each `inputs` path against the run's folder, accepts it only when its real
  path stays under that folder's `client-inputs/`, checks it as a picked file is checked, and registers
  it under a new file id. `WorkflowRunAgainFile`: `{ key: string; name: string; id: string | null;
  missing: boolean }` (`id` null when missing). Refused for a project workflow (S33: Static site offers
  **Retomar**, the existing `workflowResume`).

**`workflowOutputs(projectPath) → OperationResult<WorkflowOutputs>`** — covers S47–S49 — new
- `projectPath` must be a listed project; `WorkflowOutputs` mirrors the CLI response.
- Four calls act on one item of that answer: `workflowOutputFile(projectPath, path)` registers the
  file under an id and returns it (`WorkflowOutputFileAnswer`); `openWorkflowOutput(id, mode)` opens
  it like any file card (`preview` in the app, `system` for other kinds);
  `workflowOutputPreview(projectPath, path)` returns its thumbnail (`WorkflowInputPreview`);
  `revealWorkflowOutput(projectPath, path)` shows it in its folder (`WorkflowActionAnswer`).
- Trust check, in main, on every one of them: `path` must be the `path` of an item in the last
  `workflowOutputs` answer for that `projectPath`, and its real path must be a regular file (or, for
  reveal, an existing entry) inside the project's real path. Anything else is refused without
  touching the file.

#### Renderer-only (no interface)
- S51's drop zone: no drag-and-drop API is added; files still come through `chooseWorkflowInputs`
  (design decision 2). The spec's "or dragging them" goes to `product-analyst` as an amendment.
- Toasts take `position="top-right"` while the run dock is open, `bottom-right` otherwise.
- New Tools strings extend `onboarding.tools.*`; new run strings go to `runs.*`; the tab's strings to
  `projects.runOutputs.*`.

#### Fallbacks on an older CLI (`features` missing a name) — covers S59
| Missing | App behavior |
|---|---|
| `history` | **Histórico** lists the supervisor's ended snapshots of this session, with the S59 notice; no search beyond those rows; history paths are never added |
| `run-ref` | A past run's detail opens only for runs of this session (from snapshots); **Executar de novo** is offered only for runs of this session whose inputs main still holds |
| `outputs` | The **Biblioteca** tab is hidden |
| `label`, `origin` | Labels and origin live in the snapshots for this session only; the environment variables are still set and ignored |
| `stop-cause` | The app still writes the stop line; a session run it stopped shows **Cancelada** from its own knowledge; history rows read `interrupted` |
| any | Queueing, the run surfaces and minimize work unchanged (they use only `preflight` and `run`) |

### Schema
- New machine-local records: `run-history.jsonl` (store level, under `data/machines/<machine-id>/`)
  and the `workflow-runs/` directory (per state directory). Both join `paths.MACHINE_LOCAL_RECORDS` and its
  mirrors (`CLAUDE-md/cli.md`, `CLAUDE-md/user-data.md`, the docstring).
- Run record (ADR-0073 schema, `SCHEMA` unchanged): adds `label`, `origin`, `stop_cause` (above).
- No change to `project.json`, the registry, bind manifests or preferences.

### Error Format
The CLI's `--json` error envelope and exit codes in `CLAUDE-md/cli.md` § The `--json` contract
(exit 2 usage with `details.reason`, exit 1 not found). IPC answers use the existing
`OperationResult` and `WorkflowActionAnswer` shapes in `app/src/shared/api.ts`.

### Dependency Order
1. ADR-0094 accepted, this contract (done).
2. CLI (plan step 4): fields, stop line, kept record, index, `history`, `--run`, `outputs`,
   `features`. Main (step 5) codes against this contract with fake CLI output in parallel.
3. Main IPC and the queue (step 5) before the renderer state (step 7), which the shell surface (step 6)
   and the Biblioteca tab (step 8) consume.
4. `tests/test_json_contract.py` sweeps the new leaves before any app test relies on them.

### Open Points
- none

### Amendment Log
- 2026-12-05 | software-architect | drafted from the approved spec (S1–S61) and ADR-0094 | plan step 3
- 2026-12-05 | software-architect | kept records live in `workflow-runs/`, not `runs/`; stopping or dismissing a run waiting on an approval frees its project for the queue | basename classifier matches at any depth; user decision
- 2026-12-05 | software-architect | history paths: the full list of calls that accept one and the guard on each; whole-folder actions (`revealToolFolder`, `saveToolResults`) still need `workspace: true` | security re-review N1
- 2026-12-05 | software-architect | scoped-review amendments: `--run` reasons `invalid_run_id` (exit 2) and `unreadable_run` (exit 1); `inputs_dir` on `status --run` and its app-side rejection; label validator covers `Cf`/`Co`/`Cs`; `origin` kept on resume; a run waiting at app quit stays `needs-input`; `outputs --path` defaults to the current directory; `invalid_kind` unreachable; `WorkflowRequest.label` optional; `workflowResume` takes `workflow`; queue `position` counts queued entries only (`0` for not-started); the approval-release path through `workflowStop`; the four Biblioteca file calls and their trust check; standalone runs never offer **Retomar** | scoped review of the implementation
- 2026-12-05 | software-architect | added the Histórico status mapping: a `needs-input` run not live in the app shows as **Aguardando você** (amber) with **Retomar** when resumable | user decision D7
- 2026-12-30 | technical-writer | `environment`, `at`, `exit_code`, `saveRunLog` and `saveCheckLog` documented | What changed in branch fix/tool-runs-without-git
