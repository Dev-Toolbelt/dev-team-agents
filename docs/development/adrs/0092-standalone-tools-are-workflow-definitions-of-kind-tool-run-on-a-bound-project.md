# ADR-0092: Standalone tools are workflow definitions of kind tool, run in a bound project or in a registry-free run folder, with their own run record

**Date:** 2026-12-04 (amended and accepted 2026-12-05)  
**Status:** Accepted  
**Amended by:** [ADR-0094](0094-the-cli-keeps-a-machine-local-run-history-and-the-app-queues-tool-runs-for-a-busy-project.md) — the run history lists run folders again after a restart; in the app, a busy project queues a tool run instead of refusing it; [ADR-0120](0120-tools-ask-their-questions-before-the-run-a-read-only-pre-run-check.md) — `clarify` and `clarify_args` on a tool step and a pre-run check before the run (the resume rule of § 4 is unchanged); [ADR-0122](0122-static-site-projects-use-a-site-docs-layout-and-the-workflow-commits-every.md) — the kit's folder in decision 7 follows the project's docs layout  
**Deciders:** project maintainer, software-architect  
**Applies to:** `scripts/lib/devteam/workflow.py`, `scripts/lib/devteam/workflows/*.json`, `scripts/lib/devteam/bind.py`, `scripts/lib/devteam/inputs.py`, `app/src/renderer/tools/**`, `app/src/renderer/newProject/tool*.ts`, `app/src/main/workflowIpc.ts`, `app/src/main/workflowSupervisor.ts`

## Context

The static-site workflow (ADR-0073, ADR-0086) runs three steps that are useful on their own: the
logo kit (`/devteam:logo-kit`), the SEO guide (`/devteam:seo-guide`) and the design system
(`/devteam:design-system`). The desktop app offers them only as part of a new project: a new folder,
a new GitHub repository, a bind, and nine more steps. A client that needs only a logo kit, or an
existing site that needs an SEO guide, has no way to get one from the app.

The request is a **Tools** button beside **New project**, one entry per tool, each reusing the
workflow screens. After reviewing a prototype the user made the project optional: the default is
**No project — generate and download**, where the files are made somewhere on this machine and the
user downloads or saves them; **In a project** writes them into a project already bound here. The
constraints:

- The CLI owns workflows and the app only draws them (ADR-0073 § 1); the CLI `--json` output is the
  app's public API and changes only additively (ADR-0011, ADR-0014).
- The engine keeps **one** record per project, `workflow-run.json`, the project's last run
  (ADR-0073 § 3). A tool run written there would replace the record of the project's site run, which
  the app reads to resume it and to show its artifacts.
- The engine's folder check accepts only an empty folder or the project of the same workflow; a tool
  runs inside a project that already exists, or in a folder nobody chose.
- `seo-guide` refuses the client's raw files and needs the `client-briefing` doc; `design-system`
  cancels, unattended, when its doc already exists, so a second run would fail the artifact check.
- The commands run headless on every provider in `ALL_PROVIDERS`, and a session finds `/devteam:*`
  only in a folder where that provider is bound. A bind registers the folder, and the registry is
  what `devteam list`, `sync --all`, `status --all`, `doctor`, version GC and the app's Projects list
  read: a folder made only to hold one tool's output must not appear in any of them.
- The record, the run lock and the app's run view are all keyed by a folder path, and the app must
  never be the one to choose where a standalone run writes.

## Decision

1. **A tool is a workflow definition with `"kind": "tool"`**, in the same directory
   (`scripts/lib/devteam/workflows/logo-kit.json`, `seo-guide.json`, `design-system.json`), run by
   the same engine, event stream and headless launch map. A definition without `kind` is a
   `project` workflow. A tool has only `command` steps: no `builtin` step (no folder creation,
   repository or bind) and no `approval` step; validation refuses both. One definition serves both
   destinations.
2. **A tool runs in one of two destinations, chosen per run.**
   - **Project** (`--path <dir>`): a project this machine has bound. Its preflight replaces the
     empty-folder rule with "a bound project that is not a run folder", drops the repository,
     visibility, GitHub and bind-mode checks, and adds `provider-bound` (the fix is
     `devteam bind --provider <p>`) and `idle` (no workflow or tool is running there).

     > **Amended by [ADR-0094](0094-the-cli-keeps-a-machine-local-run-history-and-the-app-queues-tool-runs-for-a-busy-project.md) § 11–14.** The CLI's `idle` check is unchanged. In the app, a tool start
     > "In a project" that fails only on `idle` (or whose project holds a supervised run waiting on an
     > approval) is queued in the main process and started when the project is free, instead of being
     > refused.
   - **Standalone** (`--standalone`, the app's default): the CLI creates a new run folder for that
     run alone, `data/machines/<machine-id>/tool-outputs/<tool>/<YYYYMMDD-HHMMSS>-<4 hex>/`
     (`paths.tool_outputs_dir()`), after the checks pass and before the `run` line, which reports its
     path. No flag or app call accepts a path for it. Its preflight is `workspace` (the root can be
     created and written; a Windows path-length margin), the inputs, `options`, `provider`,
     `provider-auth` and `core`; `folder`, `idle`, `provider-bound` and `git` do not apply.
   - `--repo`, `--visibility` and `--mode` are refused for a tool in both.
**Amended 2026-12-30.** Main asks the tool's preflight right before every start, and before a tool resume without its `input:` checks; a failing check refuses the start before any child is spawned. A busy project still queues when the request asks for it (ADR-0094).

**Amended 2026-12-30 (run folder permissions).** The run folder is made with mode 0700 on POSIX. On Windows it is made with no mode and inherits its parent's access list, the user's profile by default, so it is as private as that parent, and Codex's sandbox group can read there where Codex or `store access --repair` granted it. Python 3.12.15 and 3.14.8 turn mode 0700 into a protected list that names no user account, and the files a provider's sandbox account wrote there were then closed to the user. `jsonio.mkdir_run_folder` makes every run and check folder. Folders already made that way are not repaired. See `docs/wiki/windows/python-mkdir-0700-locks-out-the-user.md`.

3. **A run folder is prepared by a registry-free bind.** `bind.prepare_workspace(root, provider)` runs
   the bind code for the chosen provider (Claude artifacts, the opencode or Codex installer, runtime
   links, hooks, plugin MCP and instructions), so provider parity comes from the code that already
   has it. It writes `project.json`, the bind manifest and machine-local state, and never the
   registry, a `.gitignore` or exclude block, a credentials starter or helper tools. It runs again at
   every start and resume, so the provider's files are in place whenever a step runs; a resume after
   a core update fails its first step on the protected-files check (see Consequences). Because no
   registry reader is changed, none of them can list the folder; no filter has to be kept in step
   across them. A folder is a run folder when its real path is two levels below
   `tool_outputs_dir()` and holds `project.json`; `workflow.is_workspace` is that one answer. A run
   folder is never a git repository: its git calls and the provider's child process carry
   `GIT_CEILING_DIRECTORIES` set to its parent, and intake skips `.gitignore`. A workspace bind
   refuses a run folder whose `project.json` id is in the registry or whose bind manifest names
   another path, and the run reads the folder's identity once, before any step, and keeps it: a
   `project.json` the provider edits during a step cannot redirect the record or the next bind.

   **Amended 2026-12-28 (resume after a core update).** A bind that runs for a resume moves the run's
   protected-files baseline with it when the conditions of ADR-0073 § 3 (amendment 2026-12-28) hold, so the
   first resumed step no longer fails on the provider files the update re-pointed. This lifts the refusal
   described above for that case only. A run whose protected files already differed from its baseline before
   the bind stays refused, including a run that failed before this amendment on a project already synced. The
   way on for such a run is a new run.

4. **Each tool keeps its own record**, `tool-runs/<name>.json` in the folder's machine-local state
   directory, with the same schema as `workflow-run.json`. `tool-runs/` joins
   `paths.MACHINE_LOCAL_RECORDS` and its mirrors. The run lock is the folder's: in a project, a tool
   and a site run never overlap and `bind`/`sync` refuse while a tool runs exactly as for a workflow
   (ADR-0073 § 3); two standalone runs always have two folders and run in parallel. A run folder
   holds one run: `--path <run folder>` is accepted only with `--resume`, a CLI-only form; the app
   never resumes a run folder and offers **Run again**, a new run in a new folder, instead.
5. **The CLI surface grows additively.** `workflow list` keeps returning project workflows only, so an
   older app never shows a tool as a project type; `workflow list --kind tool` returns the tools.
   Every listed definition gains a `kind` field. `workflow status`, `artifact` and `export` take an
   optional `--workflow <name>`; with a tool's name they read that tool's record. The `run` line of a
   tool run gains `kind`, `destination` and `path`; its `end` line and record gain `written`, the
   results relative to the run's folder. `workflow status --all` stays registry projects only.
6. **Results are downloaded through the CLI, from the record's list only.**
   `workflow export --written` writes the `written` paths, each resolved inside the folder and vetted
   as today's export vets a kit (extensions, size, SVG, image, secret scan), either as one zip
   (`--to`) or into a new `<tool>-<run>` folder the CLI creates inside a folder the user picked
   (`--to-dir`, exclusive, never replacing anything; its name built from the validated `--workflow`,
   and `--overwrite` refused with it). Destinations inside the run's folder or the devteam store are
   refused. Main passes only a save or folder dialog's answer, and acts only on a run folder whose
   path came from the CLI's own `run` line in this session and has the run-folder shape; the
   renderer never names one.
7. **Outputs land where the site workflow puts them**, resolved through `doc-layouts.json`
   (`kit-logomarca/` beside `brand-guide`, the `seo-guide` doc, `design-system-full` and
   `tokens.css`), in the project or in the run folder, so a later site workflow or command finds them
   in a project. Client files enter through the same intake (`client-inputs/`, git-ignored in a
   project). **Amended 2026-12-23 (ADR-0122):** the kit's folder is the `logo-kit` map key, so it is
   `brand/logo-kit/` in a `site` project and `design/kit-logomarca/` elsewhere, a run folder included.
8. **Run folders are kept until the user deletes them.** No command, GC, `doctor` or `sync` removes
   one (No-Destruction Rule, `skills/shared/setup-health-check/SKILL.md`). The one exception is the
   CLI's own just-created folder when a run fails while it is still empty. The app offers **Reveal**
   and no delete action.
9. **The app reuses the flow's parts, not its screens wholesale.** A `Tools` menu sits left of
   `New project`, one item per `workflow list --kind tool` entry with an icon the app maps by tool
   name (`Shapes` logo kit, `SearchCheck` SEO guide, `Palette` design system, `Wrench` for an
   unknown tool and the button). A tool intake composes `SectionTitle`, a destination choice
   (**No project** by default, **Dev Team Agents project** with the project picker; the second choice was labelled **In a project** until 2026-12-30, and the rest of this record keeps that name), `ProviderChoice`,
   `InputPicker` and `SectionProblems`; the run screen is `RunScreen` with `StepCard`,
   `ArtifactPanel` and `ArtifactGallery`, reading through `--workflow`, and ends a standalone run
   with **Download .zip**, **Save to folder…** and **Reveal**. A standalone start answers once the
   `run` line names the folder, and the run is held under that path from then on. New strings go
   through the catalog (ADR-0090).

User decisions (2026-12-04, 2026-12-05):

- **SEO guide input**: the tool asks for the client's briefing files and runs `briefing` then
  `seo-guide`; both outputs are results.
- **Existing outputs in a project**: a re-run versions what it replaces (`-v<N>`), as `seo-guide` and
  `logo-kit` already do; `brief` and `design-system` changed their unattended default to match.
- **Commits**: a tool commits nothing in either destination; the run's end lists the written files.
- **Design system input**: always a brand image the user adds.
- **Project optional**: **No project — generate and download** is the default destination.

## Consequences

### Positive
- One engine, one stream, one launch map, one bind: tools inherit unattended safety (protected files,
  history check, scratch clearing, secret-free records) and provider parity without new code paths.
- The site run record and its resume are untouched by any tool run.
- A run folder is invisible to every registry reader by construction, not by a filter each of them
  has to remember.
- A download carries only the record's results, vetted like a kit export; the client's files and the
  provider setup in the folder cannot leave through it.
- An older app on a newer CLI sees no change; a newer app on an older CLI gets an empty tool list.

### Negative
- `status`, `artifact` and `export` gain a selector, `export` a second form, and the app's IPC calls
  for them an optional argument.
- Run folders accumulate in the data store until the user deletes them; there is no list of them
  after the app restarts, and `devteam uninstall --purge` removes them with the store.
  > **Amended by [ADR-0094](0094-the-cli-keeps-a-machine-local-run-history-and-the-app-queues-tool-runs-for-a-busy-project.md) § 2–3, § 6.** `devteam workflow history` lists every run, run folders
  > included, after a restart; the folders still accumulate until the user deletes them.
- A run folder holds the provider's setup files (`.claude/`, `AGENTS.md`, …) and the client's files
  beside the results, so **Reveal** shows more than the download does.
- Each run folder leaves a `bind-manifest.json` and a machine-local state directory under
  `data/machines/<id>/projects/<workspace id>/` with no registry entry. They are kept with the folder
  and never garbage-collected, even after the user deletes the folder; a future reader that walks
  that directory instead of the registry must know about workspaces.
- Version GC (`versions.gc`, ADR-0076) keeps the current and rollback versions plus registry pins and
  synced versions, and a run folder is in none of those lists. A standalone run that is still running
  survives one core update, because its version becomes the rollback, but after two its provider
  links point at a removed version.
- A failed tool run is not listed by `status --all`; after an app restart it is run again, not
  resumed from a list. A failed standalone run is never resumed by the app: **Run again** starts a
  new run in a new folder, and the app recognises a run folder only from a `run` line it read in the
  same session.
  > **Amended by [ADR-0094](0094-the-cli-keeps-a-machine-local-run-history-and-the-app-queues-tool-runs-for-a-busy-project.md) § 6.** The app also recognises a run folder that a `workflow history` entry
  > it read reports as one (`workspace: true`), so **Run again**, **Reveal** and the download work
  > after a restart. Run again still starts a new run in a new folder.
- Resuming a run folder from the CLI after a devteam core update re-points its provider files, which
  the run's protected-files baseline reads as changed: the first resumed step fails and the tool is
  started again in a new folder. Re-taking the baseline after a workspace preparation (those files are the
  CLI's own) would lift this; it is left for a later change.
  **Amended 2026-12-28.** The change the bullet above left for later is made for a bind of the run's own
  project: `run_baseline.around_own_bind` moves the baseline when the conditions of ADR-0073 § 3 hold. A
  run that was already refused before the bind, or whose protected files differed from the baseline before
  it, is still refused and needs a new run.
- In a project, the tool's input intake adds `client-inputs/` to `.gitignore`, a visible change in an
  existing project.

### Neutral
- The tool definitions repeat the step blocks of `static-site.json`. A shared fragment would couple
  the two files for three short blocks; the duplication is accepted and a test asserts the step
  blocks stay equal where they must.

## Alternatives Considered

| Alternative | Why rejected |
|-------------|-------------|
| Share `workflow-run.json` and refuse a tool while a project run is resumable | A completed site run would still be overwritten, and the app would lose its artifacts view |
| A new `devteam tool` noun with its own runner | Duplicates the engine, the stream and the safety checks; two places to keep in parity |
| Run the command directly from the app through a provider session | Breaks ADR-0073 § 1 (the CLI owns runs) and skips the unattended safety checks |
| Tools listed in the plain `workflow list` with a `kind` field | An older app would offer them as project types and try to create a repository |
| One record per project for all tools (`tool-run.json`) | The last tool would hide the others' artifacts; per-tool records cost nothing more |
| Standalone: a full bind that registers the folder with a `scratch` flag, filtered out by readers | Ten registry readers (CLI and app) would each need the filter; one missed and the folder shows up as a project, is synced, or pins a version |
| Standalone: install the commands at user level instead of in the folder | Codex reads `$devteam-*` skills only project-locally; user-level installs would change every session on the machine |
| Standalone: the app picks or names the folder (a temp dir, `~/Downloads/...`) | The app would pass a path the CLI then writes into; the CLI choosing under its own store keeps that surface closed |
| Standalone: a separate `workflow workspace create` call before `run` | Leaves an empty folder for every start that fails, and a second call that can race; one `run` that creates the folder after its checks pass does neither |
| Standalone: `git init` the run folder so the project checks apply unchanged | The user asked for no git; a repository with no remote adds nothing the protected-files and artifact checks do not already give |
| Download: main zips or copies the folder itself | Main would read the client's files and the provider setup; the CLI's export already scans and vets what leaves |
