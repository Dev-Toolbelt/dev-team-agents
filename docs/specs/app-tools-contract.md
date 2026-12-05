---
spec: app-tools.md
---
## Contract — App Tools menu

Decision record: ADR-0092. Base contracts: ADR-0073 (workflow engine, stream, record), ADR-0086
(options, approval), ADR-0011/0014 (`--json` is additive), ADR-0090 (catalog).

### Interfaces

**Workflow definition field `kind`** — covers S1, S8 — new
- `"kind": "tool"` at the top level of `scripts/lib/devteam/workflows/<name>.json`; absent means `"project"`.
- A `tool` definition: only `command` steps (`builtin` and `approval` refused), no `commit` block while the commit rule below stands, everything else as ADR-0073 / ADR-0086.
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

**`devteam workflow preflight <tool> --path <dir> --provider p [--input key=path …] [--option …]`** — covers S3, S4, S5, S9, S12
- `--repo`, `--visibility`, `--mode` given with a tool → exit 2 (usage).
- Checks, in order: `folder`, `idle`, `input:<key>`, `options` (when declared), `provider`, `provider-auth`, `provider-bound`, `core`, `git`.
- `folder` for a tool: ok when `<dir>` holds `project.json` and this machine has a bind manifest for it; otherwise `fix` = "Bind it first: `devteam bind <dir>`".
- `idle` (new id): ok when `workflow.live_run(root)` finds no live run.
- `provider-bound` (new id): ok when the provider is in the bind manifest's `providers`; `command` = `devteam bind <dir> --provider <p>`.
- `git`: `<dir>` is a git work tree (intake checks `.gitignore` coverage through git).
- Result shape unchanged: `{workflow, ready, checks: [{id, ok, message, fix, command?}]}`.

**`devteam workflow run <tool> --path <dir> --provider p [--input …] [--option …] [--resume]`** — covers S6, S8, S10, S11
- Same event stream as ADR-0073 § 2. The `run` line gains `kind` (additive).
- The `end` line of a tool run gains `written`: the project-relative paths of the artifacts (shown and `show: false`) of every step that ended `done`, which a tool leaves uncommitted; before it, one info `activity` line names them. The record keeps the same list as `written`. A project run carries neither.
- A tool definition never has a `commit` block; the engine never commits for a tool.
- Record: `tool-runs/<tool>.json` in the project's machine-local state directory, schema identical to `workflow-run.json`; `repository`, `visibility` and `mode` are `null`.
- Lock: the project's existing run lock, so `refuse_while_running` (bind, sync, unbind, migrate, upgrade) covers tool runs unchanged.
- `--resume` continues the tool's own record only.

**`devteam workflow status|artifact|export … [--workflow <name>]`** — covers S7, S8
- With a tool name: read `tool-runs/<name>.json`; without: unchanged (`workflow-run.json`).
- `--workflow` naming a project workflow reads `workflow-run.json` only when its `workflow` field matches, else `{run: null}` / usage error as today for a missing record.
- `status --all` unchanged: project workflows only.

**Preload API (`app/src/shared/api.ts`)** — covers S1–S9
- `workflowList(kind?: 'project' | 'tool')`.
- `toolStart(request: ToolRequest): Promise<WorkflowStartAnswer>` and `toolPreflight(request: ToolPreflightRequest): Promise<OperationResult<WorkflowPreflight>>`, where `ToolRequest = { workflow; path; provider; inputs; options }` (no repository, visibility, mode). Main validates that `workflow` is a `kind: tool` name from its last `--kind tool` list before spawning.
- `WorkflowSnapshot.end` gains optional `written?: readonly string[]`; `WorkflowDefinition` gains optional `kind?: 'project' | 'tool'` (absent from an older CLI).
- Optional trailing `workflow?: string` on `workflowStatus`, `workflowArtifact`, `revealWorkflowArtifact`, `openWorkflowArtifact`, `copyWorkflowArtifact`, `workflowArtifactPreview`, `saveWorkflowArtifactFile`, forwarded as `--workflow`.
- `workflowStop`, `workflowSnapshot`, `onWorkflowEvent` unchanged: keyed by project path, which the shared lock keeps unique; `WorkflowSnapshot.workflow` says which definition ran.

**Renderer** — covers S1, S2, S13
- `app/src/renderer/tools/ToolsMenu.tsx` (left of `NewProjectMenu` in `Projects.tsx`), `ToolIntakeScreen.tsx`, `toolIcons.ts` (`logo-kit` → `Shapes`, `seo-guide` → `SearchCheck`, `design-system` → `Palette`, else and button → `Wrench`).
- `FlowView` gains `{kind: 'tool-intake', workflow}`; a tool run opens the existing `{kind: 'run', path}` view, which passes `snapshot.workflow` down to artifact calls.
- Strings: catalog keys `onboarding.tools.*` in `app/src/shared/i18n/onboarding.ts`, `en` and `ptBR`.

### Schema
- New machine-local record directory `tool-runs/` (one JSON file per tool, schema 1 = `workflow-run.json`). Added to `paths.MACHINE_LOCAL_RECORDS` and mirrored in `CLAUDE-md/cli.md`, `CLAUDE-md/user-data.md`, the `paths.py` docstring and the `CLAUDE.md` Machine-Local Records list.
- No change to `project.json`, `preferences.json` or any committed file.

### Error Format
CLI errors follow the existing `--json` error envelope and exit codes (`CLAUDE-md/cli.md` § exit codes). Preflight failures are checks, never errors.

### Dependency Order
1. Engine and CLI (`kind`, record path, preflight, `--kind`, `--workflow`) with tests.
2. Tool definitions and the command changes they need (existing-output defaults).
3. App main/preload, then renderer.
The app can be built against a stubbed list in parallel with 2.

### Open Points
- none

### Amendment Log
- 2026-12-04 | software-architect | created | ADR-0092
- 2026-12-04 | software-architect | open points resolved by the user (see the plan's Status); added `written` on the tool run's `end` line and record, `kind` on definitions in the preload types | the user chose uncommitted output listed at the end of the run
