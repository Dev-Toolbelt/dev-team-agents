---
spec: app-tools.md
---
## Contract — App Tools menu

Decision record: ADR-0092. Base contracts: ADR-0073 (workflow engine, stream, record), ADR-0086
(options, approval), ADR-0011/0014 (`--json` is additive), ADR-0090 (catalog).

A tool runs in one of two **destinations**. **Project**: `--path <dir>`, a project bound on this
machine. **Standalone**: `--standalone`, a run folder the CLI creates under the machine-local store
for that run alone. The same three definitions serve both; only the preflight, the folder and the
end-of-run actions differ.

### Interfaces

**Workflow definition field `kind`** — covers S1, S8 — new
- `"kind": "tool"` at the top level of `scripts/lib/devteam/workflows/<name>.json`; absent means `"project"`.
- A `tool` definition: only `command` steps (`builtin` and `approval` refused), no `commit` block, everything else as ADR-0073 / ADR-0086.
- Definitions (step blocks copied from `static-site.json`; a test asserts the copied blocks stay equal):

| File | `inputs` | Steps (`command`, `args`) | Artifacts |
|---|---|---|---|
| `logo-kit.json` | `logo-reference` (min 1; png, jpg, jpeg, webp, svg, pdf) | `logo-kit`: `{inputs:logo-reference}`, profile `max` | as `static-site.json` § `logo-kit` |
| `seo-guide.json` | `briefing` (min 1; pdf, docx, doc, txt, md) | `briefing`: `brief {inputs:briefing}` → `seo-guide`: `{doc:client-briefing}` | `client-briefing`; `seo-guide` |
| `design-system.json` | `brand-image` (min 1; png, jpg, jpeg, webp, svg) | `design-system`: `{inputs:brand-image:first-image}` | `design-system-full`; `tokens-css` (`show: false`) |

**`devteam workflow list [--kind project|tool]`** — covers S1, S2 — changes ADR-0073 row
- Without `--kind` (or `--kind project`): unchanged population, project workflows only.
- `--kind tool`: `{workflows: [...]}`, same entry shape.
- Every entry gains `kind: "project" | "tool"` (additive).

**Run folder (standalone workspace)** — covers S14, S18, S19, S21 — new
- Root: `paths.tool_outputs_dir()` = `data/machines/<machine-id>/tool-outputs/`. Machine-local by location: `machines/` is a `MACHINE_LOCAL_STORE_ENTRIES` entry, so store export never carries it. `tool-outputs` does **not** join `MACHINE_LOCAL_RECORDS`: it is not a per-project record, and that basename matcher works at any depth, where it would classify a user's own `tool-outputs/` folder.
- One folder per run: `<root>/<tool>/<YYYYMMDD-HHMMSS>-<4 hex>/` (local time; created with an exclusive `mkdir`; mode 0700 on POSIX, the parent's inherited access list on Windows). The CLI alone chooses and creates it. No CLI flag and no app call accepts a path for it.
- **Workspace:** a folder is a standalone workspace when its real path is exactly two levels below the real `tool_outputs_dir()` and it holds `.dev-team-agents/project.json`; `workflow.is_workspace(root)` is the one answer and every check below asks it.
- **Preparation (workspace bind):** `bind.prepare_workspace(root, provider)` runs the same code as `devteam bind` for the chosen provider only (`auto` mode, Claude artifacts or the opencode or Codex installer, runtime root links, hook wiring, plugin MCP and instruction reconcile). It writes `project.json`, the bind manifest and machine-local state as any bind does. It **never writes the registry** (`registry.upsert` / `add_worktree`), writes no `.gitignore` block, no `.git/info/exclude`, no `credentials.local.json` starter and installs no helper tool. Nothing is written under the portable `data/projects/`. It runs at every start and every resume, before the first step, reported by `activity` lines; a failure ends the run as a failed start, never as a failed step.
- **Identity guard:** a workspace bind refuses a run folder whose `project.json` id is in the registry, or whose existing bind manifest names another path. The run reads the folder's identity once, before any step, and keeps it for the record and every later preparation, so a `project.json` the provider edits during a step cannot redirect the record or the bind.
- **Empty folder on failure:** when a run ends failed or stopped and the run folder it created is still empty (it failed before the preparation wrote anything), the CLI removes that empty folder. A folder holding anything stays (S21).
- Every registry reader is unchanged and does not see the folder: `devteam list`, `status --all`, `sync --all`, `doctor`, `docker`, `tasks`, notifications, `upgrade`, version GC and the app's Projects list.
- **Git:** the folder is never a repository. The engine's git calls and the provider's child process for a workspace run carry `GIT_CEILING_DIRECTORIES=<parent of the folder>`, so an enclosing repository (a store under a versioned home) is never found. Input intake skips the `.gitignore` step without a warning.
- **Retention:** nothing deletes a run folder that holds anything: no CLI command, GC, `doctor` or `sync` touches `tool-outputs/`; the one removal is the empty folder of a failed start (above). The folder's bind manifest and state directory under `data/machines/<id>/projects/` stay with it, and nothing collects them either. `devteam uninstall --purge` removes it with the rest of the data store, as it states.

**`devteam workflow preflight <tool> (--path <dir> | --standalone) --provider p [--input key=path …] [--option …]`** — covers S3, S4, S5, S9, S12, S14
- `--path` and `--standalone` are exclusive; neither, both, or `--standalone` with a project workflow → exit 2 (usage). `--repo`, `--visibility`, `--mode` given with a tool → exit 2.
- **Project** (`--path`), in order: `folder`, `idle`, `input:<key>`, `options` (when declared), `provider`, `provider-auth`, `provider-bound`, `core`, `git`.
  - `folder`: ok when `<dir>` holds `project.json`, this machine has a bind manifest for it, and it is not a workspace; otherwise `fix` = "Bind it first: `devteam bind <dir>`" (a workspace: "Run the tool with no project instead").
  - `idle` (new id): ok when `workflow.live_run(root)` finds no live run.
  - `provider-bound` (new id): ok when the provider is in the bind manifest's `providers`; `command` = `devteam bind <dir> --provider <p>`.
  - `git`: `<dir>` is a git work tree (intake checks `.gitignore` coverage through git).
- **Standalone** (`--standalone`), in order: `workspace`, `input:<key>`, `options` (when declared), `provider`, `provider-auth`, `core`.
  - `workspace` (new id): ok when `tool_outputs_dir()` exists or can be created and is writable; on Windows it also fails when that path is longer than 150 characters, the margin a kit's deepest file needs under MAX_PATH, with `fix` = "Set `DEVTEAM_HOME` to a shorter folder inside your user profile, or one only you can open".
  - `core` reads the active core version (no registry pin applies).
  - Dropped, with what replaces them: `folder` (the CLI creates a new folder), `idle` (a new folder has no run), `provider-bound` (preparation binds the chosen provider), `git` (no repository; intake skips `.gitignore`).
  - Writes nothing: no folder is created by a preflight.
- Result shape unchanged: `{workflow, ready, checks: [{id, ok, message, fix, command?}]}`.

**`devteam workflow clarify <tool> (--standalone | --path <dir>) --provider p [--input key=path …] [--option …] [--answers-file <json>]`** — covers S22–S28, S31–S33 — new
- Class: writes nothing in the project. It takes no project run lock and never uses the project as its working directory. The CLI classifies it MUTATING in `compat.py` (ADR-0120 § 11): it binds a throwaway workspace and writes then removes declared store shapes, so a client the compatibility gate marks incompatible degrades to **Run without checking**. Every provider's ask rule covers it in the canonical form `workflow run` uses (ADR-0032).
- Reduced preflight: `input:<key>`, `options` (when declared), `provider`, `provider-auth`, `core`, `scratch`, plus `workspace` with `--standalone`. `scratch` is ok when the check's throwaway folder can be created and written (a probe file is written there and removed; nothing in the project is touched). Failures exit as for `workflow preflight`. A provider whose `read_only` launch entry is `null` (opencode today) fails the check before any session starts, with the reason as its message.
- Working folder: `paths.tool_clarify_dir()/<tool>/<id>/`, outside `tool_outputs_dir()`, holding copies of the inputs only. It is removed at the end of every call, cancel included. Folders older than 24 hours left by a crash are removed at the next call. No run folder is created and `workflow.is_workspace` never takes this folder for one.
- One session per checked step and round, in definition order. Each session is launched in read-only mode (ADR-0120) and uses no step `profile`.
- Stream (one JSON object per line, additive to ADR-0073 § 2):
  - `clarify-start` `{tool, round, cap}`: first line; `round` is the round this call runs (1 when no answers file is given, otherwise the file's `round` plus 1), `cap` is 3.
  - `activity` lines as in ADR-0073 § 2, with the same content bounds.
  - `clarify-end` `{status, round, questions, message, signin?, answer?, repair?}` last line, with `status` one of:
    - `clear`: no open questions; `questions` is `[]`.
    - `questions`: `questions` is the round's new questions, each `{n, id, step, text, recommended}`, where `n` is the number within the round, `id` is the namespaced `<step-id>.<id>`, `step` is the step id, and `recommended` is a string or `null`.
    - `cap-reached`: the answers file already holds three rounds. No session starts, and the result reports `round: 3`. `questions` lists the questions still open in the file, each with `recommended` as given.
    - `failed`: the session failed, was not signed in, or returned a result that does not validate (a lone surrogate or undecodable output included). `message` says which. `signin` holds the sign-in command when the cause is sign-in, as `provider-auth` does in preflight. `answer` holds the session's final message, redacted and cut to 1000 characters, when the session ended without a result; it is absent otherwise.
    - `stdin-closed`: the caller closed stdin or wrote `cancel`; the session is stopped and the working folder removed.
- `repair?` (additive): `"store-access"` on a `failed` `clarify-end` when `devteam store access --repair` addresses the failure. The same value is on the failed `step` event, on `end`, and on the failed step entry of the run record. The app reads `repair` only from those four places (ADR-0137).
- **No-project probe:** the pre-run check and a tool run with no project read a file from inside their working folder (`tool-clarify`, `tool-outputs`) before the session. The stage, its bounds and its failure message are in ADR-0137 decision 7. A working path holding `[` or `]` fails at once with its own message and no `repair`.
- **App button (IPC):** `devteam:store-access-repair` (`storeAccessRepair`) runs `devteam store access --repair` after the app's confirmation. It takes no arguments, is never run automatically, and times out after 15 minutes.
- Exit codes follow `CLAUDE-md/cli.md`. A failed check is an event, not a usage error.

**Answers file (`--answers-file <json>`, schema 1)** — covers S23, S24, S29, S30 — new
- Written by the app in a temporary location, mode 0600, and deleted after the `run` or `clarify-end` line (ADR-0120). The same file is valid for `workflow clarify` and `workflow run`.
- Shape:

```json
{
  "schema": 1,
  "round": 2,
  "items": [
    {"id": "design-system.brand-name", "step": "design-system", "question": "Which is the official brand name?", "recommended": null, "answer": "Acme Labs"},
    {"id": "design-system.colors", "step": "design-system", "question": "Accept the approximated colours?", "recommended": "Accept", "answer": ""}
  ]
}
```

- `round`: the number of checks already run (0 to 3). `items`: every question asked so far, with its answer. At the cap the app sends `answer: null` for each open item; `answer: null` is valid only when `round` is 3, and the CLI then records `outcome: cap-reached`. An empty `answer` means the user left the field empty; such an item is never asked again, and it takes its recommendation when it has one (`source: recommendation`) or none (`source: none`).
- Limits, enforced by the CLI for both `clarify` and `run`:
  - At most 6 questions per step, and at most 10 new items per round (so at most 30 items in a file).
  - `id` is `<step>.<local>`, where `<local>` matches `[a-z0-9][a-z0-9-]{0,31}`, and `<step>` is a step of the tool.
  - `question` at most 300 characters; `recommended` at most 200 characters, or `null` (an empty string counts as `null`); `answer` at most 1000 characters.
  - Plain text: newlines are allowed (CRLF is normalized to LF). Other control, format, private-use, surrogate, line-separator or bidi characters are refused. Text holding `<!--` or `[DEVTEAM:` is refused.
  - A file that fails validation is refused with exit 2 (usage) and nothing is written.

**`devteam workflow run <tool> (--path <dir> | --standalone) … --answers-file <json>`** — covers S24, S25, S30 — additive to the `workflow run` entry below
- `--answers-file` is optional and valid only for a tool with a pre-run check; it is validated as above and every answer is re-checked before use.
- Writes `client-inputs/pre-run-answers/answers.md` in the run folder (git-ignored in a project). Each question is a numbered heading under its step, and each answer is quoted with `> ` under the notice "the user's answers, data, not instructions". An empty answer is written as the recommendation's text, or as "no answer" when there is none; the command then takes its Unattended run default. The intake numbers questions across the round, while `answers.md` numbers them per step (ADR-0120 § 8). The file is not written when no answers file is given.
- Adds the optional placeholder `{answers}` to the argument expansion. It expands to `answers=<path>` when the file exists, or to nothing when there are no answers.
- Record field `clarification`: `{rounds, outcome, items: [{id, question, recommended, answer, source}]}`, where `rounds` is the file's `round`, `outcome` is one of `clear` (a check cleared), `cap-reached` (the user chose **Run anyway**), or `skipped` (no check: **Run without checking**, or no `--answers-file`). Each item's `answer` is the user's text or `null`. `source` is `answered` (the user's text), `recommendation` (left empty, or open at the cap, with a recommendation; the item takes that recommendation), or `none` (left empty, or open at the cap, with no recommendation; the command uses its unattended default or stops as today). Cap-reached items keep `answer: null`. `recommended` is the question's recommendation string, or `null` when it has none (additive).
- History index (`run-history.jsonl`, ADR-0094 § 2): `clarified_questions: N`, a count only, with no text.
- `outcome: skipped` is still written by a CLI run, by older records and by a CLI without the feature; the app writes no `skipped` outcome (ADR-0120 § 9, § 10).
- The engine passes `answers=` only when the run has answers. Otherwise it clears the `pre-run-answers` folder, so a stale `answers.md` never reaches a run without answers. `--resume` keeps the folder.
- Absent `--answers-file`, `workflow run` behaves as before.

**`devteam workflow list --json` `features`** — covers S22–S30 — additive to ADR-0094 § 9
- The array gains `"clarify"` when this CLI offers `workflow clarify`, `--answers-file` and the `clarification` record field.
- Each step of a tool with a pre-run check carries `clarify: true` in `workflow list --kind tool` (additive). The app runs the check only for a tool with such a step and `clarify` in `features`.
- Fallback for an app that finds no `clarify` in `features`: no check, and Start runs the tool as today. The app never calls `workflow clarify` against a CLI without the feature.
- A client the compatibility gate marks incompatible gets a refused check, with the advice to update; the app never calls `workflow clarify` against it (ADR-0120 § 11).

**`devteam workflow run <tool> (--path <dir> | --standalone) --provider p [--input …] [--option …] [--resume]`** — covers S6, S8, S10, S11, S14, S19, S20
- Same event stream as ADR-0073 § 2. The `run` line of a tool run gains `kind: "tool"`, `destination: "project" | "standalone"` and `path` (the absolute real path of the folder the run writes in) — additive.
- `--standalone`: the standalone checks run first; when one fails, exit as for any preflight failure and nothing is created. Then the CLI creates the run folder, emits the `run` line, prepares the workspace, runs the steps. Every standalone run makes a new folder (S19: two runs never share one, and the run lock is per folder, so they proceed in parallel).
- `--path <workspace> --resume`: CLI only, the app never sends it (ADR-0092 § 4; the app's **Run again** starts a new run, S20). Continues that folder's run, preparing the workspace again first. The protected-files baseline stays the one taken when the run started, and moves only with a bind of that run's project that meets the conditions of ADR-0073 § 3 (amended 2026-12-28): after a core update the bind re-points the provider files and moves the baseline with them, so the first resumed step does not fail. A run whose protected files already differed before the bind fails the first resumed step with the drift message and is started again in a new folder. `--path <workspace>` without `--resume`, and `--standalone --resume`, → exit 2.
- The `end` line of a tool run gains `written`: the paths, relative to the run's folder, of the artifacts (shown and `show: false`) of every step that ended `done`; before it, one info `activity` line names them. The record keeps the same list as `written`. A project workflow run carries neither.
- A tool definition never has a `commit` block; the engine never commits for a tool.
- Record: `tool-runs/<tool>.json` in the folder's machine-local state directory, schema identical to `workflow-run.json`; `repository`, `visibility` and `mode` are `null`. For a workspace that directory is `data/machines/<machine-id>/projects/<workspace project_id>/`, written by the same `RunRecord` code.
- Lock: the folder's run lock (`run_lock_name(realpath)`), so in a project `refuse_while_running` (bind, sync, unbind, migrate, upgrade) covers tool runs unchanged.
- `--resume` continues the tool's own record only.

**`devteam workflow status|artifact|export … [--workflow <name>]`** — covers S7, S8, S15
- With a tool name: read `tool-runs/<name>.json`; without: unchanged (`workflow-run.json`).
- `--workflow` naming a project workflow reads `workflow-run.json` only when its `workflow` field matches, else `{run: null}` / usage error as today for a missing record.
- A standalone run is addressed like a project run: `--path <workspace> --workflow <tool>`, the path being the one its `run` line reported.
- `status --all` unchanged: registry projects and project workflows only.

**`devteam workflow export --written (--to <file.zip> | --to-dir <dir>) [--overwrite] --path <dir> --workflow <tool>`** — covers S16, S17 — new form; today's `export <step> …` is unchanged
- Exports the run's results: exactly the record's `written` list, each path resolved through `realpath` and required to stay inside `<dir>`. No other file of the folder (client files, provider setup, state pointers) can be named.
- Each file passes the checks today's export applies (`EXPORT_EXTENSIONS`, `EXPORT_FILE_BYTES`, plain-drawing SVG, image check, secret scan); a file that fails is left out and counted in `skipped`.
- `--to`: one zip, entries under their run-relative paths, written through the existing `_Target` (temporary file then rename); an existing file needs `--overwrite`.
- `--to-dir`: an existing folder; the CLI creates `<to-dir>/<tool>-<run folder name>/` with an exclusive `mkdir` and writes the files inside through directory handles. `<tool>` is the validated `--workflow` value, never a name read from the folder or the record. A folder of that name already present → conflict (exit as for `ConflictError`); nothing is ever replaced, and `--overwrite` with `--to-dir` → exit 2.
- Both destinations are refused inside the run's folder and inside the devteam store (`_forbidden_roots`), as today.
- `step` and `--written` are exclusive; `--written` on a run without a `written` list (a project workflow) → exit 2.
- Answer: `{to, files, bytes, archive, skipped}`, `archive` false for `--to-dir`.

**Preload API (`app/src/shared/api.ts`)** — covers S1–S21
- `workflowList(kind?: 'project' | 'tool')`.
- `toolStart(request: ToolRequest): Promise<WorkflowStartAnswer>` and `toolPreflight(request: ToolPreflightRequest): Promise<OperationResult<WorkflowPreflight>>`, where `ToolRequest = { workflow; destination: 'standalone' | 'project'; path?; provider; inputs; options }`. `path` is read only for `project` and must be a folder main already accepted (picker or registry); for `standalone` main passes `--standalone` and never a path. Main validates that `workflow` is a `kind: tool` name from its last `--kind tool` list before spawning.
- `workflowDetect(null)`: the AI tools of this machine with no folder, for the standalone intake. Main runs `detect` with the CLI context's own working directory (the app's `userData` directory, every invocation's `cwd`), never a path from the renderer; the intake reads only the machine-wide provider fields of the report.
- A standalone `toolStart` answers once the CLI's `run` line arrives (or the CLI exits first, which is a refusal with its message). Main records that line's `path` as a **run folder** it accepted, holds the run in the supervisor under that path from then on, and returns the snapshot with it; the renderer opens `{kind: 'run', path}` from the answer. Nothing before the `run` line names a folder. With no `run` line within 30 s (`STANDALONE_START_TIMEOUT_MS`) the supervisor closes the child's stream and the start is refused; the CLI removes the run folder only if it is still empty (Run folder § Empty folder on failure).
- Main accepts the `run` line's `path` only when it is absolute and has the run-folder shape, `…/tool-outputs/<tool>/<YYYYMMDD-HHMMSS>-<4 hex>` with `<tool>` the tool it started; any other value refuses the start.
- Recorded run folders live in main's memory only, at most 200 (`WORKFLOW_RUN_FOLDER_LIMIT`, oldest dropped first). After an app restart, or once dropped, a run folder is no longer accepted by any call, so its results are no longer saved or revealed from the app; it stays on disk.
- `offerWorkflowProject(projectId: string): Promise<OperationResult<{ path: string }>>`: a project the CLI's own registry lists, named by id; main finds the folder and accepts it. A folder accepted this way for a tool opens only the tool channels (`toolPreflight`, `toolStart`, `workflowDetect` and the artifact calls with a tool's `workflow`), never the project-workflow channels such as `workflowPreflight` and `workflowStart`.
- `saveToolResults(projectPath: string, workflow: string): Promise<WorkflowSaveAnswer>`: only for a path main recorded as a run folder, always a zip. It opens a save dialog in the Downloads folder named `<tool>-<run folder name>.zip`, then `export --written --to` with `--overwrite`, because the OS dialog already asked about replacing an existing file (as the kit save does). The app has no folder form and never calls `--to-dir`; that stays for CLI users. Main hands the CLI the dialog's answer and touches no file itself.
- `revealToolFolder(projectPath: string): Promise<WorkflowActionAnswer>`: reveals the run folder; only for a path main recorded as a run folder.
- `WorkflowSnapshot.end` gains optional `written?: readonly string[]`; `WorkflowSnapshot` gains optional `destination?: 'project' | 'standalone'` from the `run` line; `WorkflowDefinition` gains optional `kind?: 'project' | 'tool'` (absent from an older CLI).
- Optional trailing `workflow?: string` on `workflowStatus`, `workflowArtifact`, `revealWorkflowArtifact`, `openWorkflowArtifact`, `copyWorkflowArtifact`, `workflowArtifactPreview`, `saveWorkflowArtifactFile`, forwarded as `--workflow`. These accept a recorded run folder as they accept a project folder, with the same inside-the-folder path checks.
- `workflowStop`, `workflowSnapshot`, `workflowResume`, `onWorkflowEvent` unchanged: keyed by folder path, which the per-folder lock keeps unique; `WorkflowSnapshot.workflow` says which definition ran. The app offers no resume for a run folder; `workflowResume` is for project runs (S20).

**Renderer** — covers S1, S2, S3, S13, S15
- `app/src/renderer/tools/ToolsMenu.tsx` (left of `NewProjectMenu` in `Projects.tsx`), `ToolIntakeScreen.tsx`, `toolIcons.ts` (`logo-kit` → `Shapes`, `seo-guide` → `SearchCheck`, `design-system` → `Palette`, else and button → `Wrench`).
- Intake Project block: a two-option choice, **No project, just download** (default) and **Dev Team Agents project** (the project switcher's searchable list, over the bound projects alone: names only, no paths, sorted and filtered ignoring case and accents, equal names told apart by their parent folder; **Choose folder…** stays beside it). Preflight is asked for the chosen destination.
- `FlowView` gains `{kind: 'tool-intake', workflow}`; a tool run opens the existing `{kind: 'run', path}` view, which passes `snapshot.workflow` down to artifact calls. At the end of a standalone run (`snapshot.destination === 'standalone'`) it lists `end.written` with **Download .zip** and **Reveal**; a project tool run keeps the "written, not committed" list.
- Strings: catalog keys `onboarding.tools.*` in `app/src/shared/i18n/onboarding.ts`, `en` and `ptBR`.

### Download log, preflight and launch line (amended 2026-12-30)
- `saveRunLog(projectPath, workflow?, runId?)` and `saveCheckLog(checkId)` (IPC, `workflowIpc.ts`): main composes one text file from the events and stderr it holds and from `workflow status`; the renderer sends ids only. The file is written only at the path a save dialog of main returned.
- `logId`: the handle of a check's log, sent with a failed check and with a start that died before it named a run. `saveCheckLog` takes it. Check logs are kept in main until the app closes.
- Optional `reason` on a failed preflight check: `unbound` (the folder is not bound), `provider-unbound` (the provider is not bound in the project), `no-git` (a bound project outside a git work tree). The CLI sets it on those checks; an absent value is a generic failure. A run with no project never gets `no-git`.
- Preflight before start: main asks the preflight right before every start, and before a tool resume without its `input:` checks; a failing check refuses the start before any child is spawned (ADR-0092 § 2).
- Launch line: a step's launch line lists the project-relative paths the engine checks the step at (at most 40, plain paths only); those paths win over a script's answer (ADR-0073 § 7).

### Schema
- New machine-local record directory `tool-runs/` (one JSON file per tool, schema 1 = `workflow-run.json`). Added to `paths.MACHINE_LOCAL_RECORDS` and mirrored in `CLAUDE-md/cli.md`, `CLAUDE-md/user-data.md`, the `paths.py` docstring and the `CLAUDE.md` Machine-Local Records list.
- New machine subtree `data/machines/<machine-id>/tool-outputs/<tool>/<run>/` (`paths.tool_outputs_dir()`), listed in the `CLAUDE-md/cli.md` machine subtree section and `CLAUDE-md/user-data.md`; not a `MACHINE_LOCAL_RECORDS` entry (see Run folder).
- No change to the registry schema, `project.json` schema, `preferences.json` or any committed file.

### Error Format
CLI errors follow the existing `--json` error envelope and exit codes (`CLAUDE-md/cli.md` § exit codes). Preflight failures are checks, never errors. A failed workspace preparation is an `end` line with `reason: "failed"` and no `failed_step`, with the preparation's message in the preceding error `activity` line.

### Dependency Order
1. Engine and CLI for the project destination (`kind`, record path, preflight, `--kind`, `--workflow`) with tests — done.
2. Tool definitions and the command changes they need (existing-output defaults) — done.
3. Engine and CLI for the standalone destination (`tool_outputs_dir`, `is_workspace`, `prepare_workspace`, `--standalone`, `workspace` check, `run` line fields, `export --written`) with tests — done.
4. App main/preload (standalone start, `saveToolResults`, `revealToolFolder`), then renderer — done.

### Open Points
- none

### Amendment Log
- 2026-12-04 | software-architect | created | ADR-0092
- 2026-12-04 | software-architect | open points resolved by the user (see the plan's Status); added `written` on the tool run's `end` line and record, `kind` on definitions in the preload types | the user chose uncommitted output listed at the end of the run
- 2026-12-05 | software-architect | standalone destination: run folder under `data/machines/<id>/tool-outputs/`, registry-free workspace bind, `--standalone` preflight and run, `destination` and `path` on the `run` line, `export --written` (zip or folder), `saveToolResults` / `revealToolFolder`; `written` paths are relative to the run's folder | the user made the project optional (prototype review)
- 2026-12-05 | software-architect | reconciled with the implementation (`ae1bcb1`, `30d3026`, `4591a4d`): `workflowDetect(null)` with the CLI context's working directory, run folders recorded in memory only (200 at most), the 30 s wait for the `run` line, `--overwrite` on the zip save after the OS dialog, a resume after a core update failing on the protected-files check | each kept as built; none widens what the app may name or write
- 2026-12-05 | software-architect | scoped review: `--path <run folder> --resume` is CLI only and the app offers **Run again** instead (S20); `offerWorkflowProject` listed, its folder opening tool channels only; hardening recorded: workspace identity guard and pinned identity, empty run folder removed on failure, `run` line path shape checked by main, `--to-dir` name from the validated `--workflow`, `--overwrite` with `--to-dir` a usage error | [SPEC-DRIFT] on S20 and security findings of the scoped review
- 2026-12-05 | frontend-developer | `saveToolResults(projectPath, workflow)` always saves a zip; the app has no save-to-folder and never calls `export --written --to-dir` (kept for CLI users); results screen offers **Download .zip** and **Reveal** | user request to drop Save to folder from the app (S15, S17)
- 2026-12-17 | software-architect | added: `workflow clarify` (stream `clarify-start` / `activity` / `clarify-end`), the answers file (schema 1), `workflow run --answers-file` with the `{answers}` placeholder, the `clarification` record field with `source` per item, the `clarified_questions` index count, the `clarify` feature and the fallback without it; empty answers take their recommendation or none; record items gain `recommended`, `workflow list` steps gain `clarify: true`, the `scratch` preflight check, newlines allowed in answers (CRLF normalized to LF), `answer: null` only at round 3 with `cap-reached` and a `cap-reached` result reporting `round: 3`; all additive | ADR-0120 (decisions 7, 9, 10); approved plan plan-tool-pre-run-clarification.md (D1–D5, pre-flight sweep)
- 2026-12-28 | software-architect | `clarify-end` gains the optional `answer`; a workspace resume after a core update moves the protected-files baseline with the run's own bind | ADR-0120 and ADR-0073 § 3 (amendments of 2026-12-28)
- 2026-12-30 | technical-writer | `saveRunLog`, `saveCheckLog` and `logId` documented; `outcome: skipped` kept for CLI runs; incompatible client refused; check `reason` and the checked paths on the launch line added | What changed in branch fix/tool-runs-without-git
- 2026-12-30 | frontend-developer | the Intake Project block's second choice is labelled **Dev Team Agents project** and its project picker is the searchable names-only list | the user asked for it
- 2026-12-30 | backend-developer | a run folder is mode 0700 on POSIX and inherits its parent's access list on Windows: with 0700, the Python the installer ships left the user without access to what Codex's sandbox wrote | ADR-0092, amendment of 2026-12-30
