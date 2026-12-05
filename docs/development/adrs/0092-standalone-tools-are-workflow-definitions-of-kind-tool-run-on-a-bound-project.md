# ADR-0092: Standalone tools are workflow definitions of kind tool run on a bound project with their own run record

**Date:** 2026-12-04  
**Status:** Proposed  
**Deciders:** project maintainer, software-architect  
**Applies to:** `scripts/lib/devteam/workflow.py`, `scripts/lib/devteam/workflows/*.json`, `app/src/renderer/tools/**`, `app/src/main/workflowIpc.ts`

## Context

The static-site workflow (ADR-0073, ADR-0086) runs three steps that are useful on their own: the
logo kit (`/devteam:logo-kit`), the SEO guide (`/devteam:seo-guide`) and the design system
(`/devteam:design-system`). The desktop app offers them only as part of a new project: a new folder,
a new GitHub repository, a bind, and nine more steps. A client that needs only a logo kit, or an
existing site that needs an SEO guide, has no way to get one from the app.

The request is a **Tools** button beside **New project**, one entry per tool, each reusing the
workflow screens. Five constraints shape the design:

- The CLI owns workflows and the app only draws them (ADR-0073 § 1); the CLI `--json` output is the
  app's public API and changes only additively (ADR-0011, ADR-0014).
- The engine keeps **one** record per project, `workflow-run.json`, the project's last run
  (ADR-0073 § 3). A tool run written there would replace the record of the project's site run, which
  the app reads to resume it and to show its artifacts.
- The engine's folder check accepts only an empty folder or the project of the same workflow; a tool
  runs inside a project that already exists.
- `seo-guide` refuses the client's raw files and needs the `client-briefing` doc; `design-system`
  cancels, unattended, when its doc already exists, so a second run would fail the artifact check.
- The commands run headless on every provider in `ALL_PROVIDERS`; a tool picks a provider that may
  not be bound in the target project, where its session would not find the command.

## Decision

1. **A tool is a workflow definition with `"kind": "tool"`**, in the same directory
   (`scripts/lib/devteam/workflows/logo-kit.json`, `seo-guide.json`, `design-system.json`), run by
   the same engine, event stream and headless launch map. A definition without `kind` is a
   `project` workflow. A tool has only `command` steps: no `builtin` step (no folder creation,
   repository or bind) and no `approval` step; validation refuses both.
2. **Tools run on a bound project.** Their preflight replaces the empty-folder rule with "a project
   this machine has bound", drops the repository, visibility, GitHub and bind-mode checks, and adds
   `provider-bound` (the chosen provider is in the project's bind manifest; the fix is
   `devteam bind --provider <p>`) and `idle` (no workflow or tool is running in the project).
   `--repo`, `--visibility` and `--mode` are refused for a tool.
3. **Each tool keeps its own record**, `tool-runs/<name>.json` in the project's machine-local state
   directory, with the same schema as `workflow-run.json`. `tool-runs/` joins
   `paths.MACHINE_LOCAL_RECORDS` and its mirrors. The per-project run lock is shared, so a tool and a
   site run never overlap, and `bind`/`sync` refuse while a tool runs exactly as they do for a
   workflow (ADR-0073 § 3).
4. **The CLI surface grows additively.** `workflow list` keeps returning project workflows only, so an
   older app never shows a tool as a project type; `workflow list --kind tool` returns the tools.
   Every listed definition gains a `kind` field. `workflow status`, `artifact` and `export` take an
   optional `--workflow <name>`; with a tool's name they read that tool's record, without it they
   behave as today. `workflow status --all` stays project workflows only.
5. **Outputs land where the site workflow puts them**, resolved through `doc-layouts.json`
   (`kit-logomarca/` beside `brand-guide`, the `seo-guide` doc, `design-system-full` and
   `tokens.css`), so a later site workflow or command finds them. Client files enter through the
   same intake (`client-inputs/`, git-ignored).
6. **The app reuses the flow's parts, not its screens wholesale.** A `Tools` menu sits left of
   `New project`, one item per `workflow list --kind tool` entry with an icon the app maps by tool
   name (`Shapes` logo kit, `SearchCheck` SEO guide, `Palette` design system, `Wrench` for an
   unknown tool and the button). A tool intake composes `SectionTitle`, `ProviderChoice`,
   `InputPicker`, `SectionProblems` and a project picker; the run screen is `RunScreen` with
   `StepCard`, `ArtifactPanel` and `ArtifactGallery`, reading through `--workflow`. New strings go
   through the catalog (ADR-0090).

Recorded as recommendations and open until the user decides (they set the final text of 1, 5 and
the commit rule):

- **SEO guide input**: the tool asks for the client's briefing files and runs `briefing` then
  `seo-guide`.
- **Existing outputs**: a re-run versions what it replaces (`-v<N>`), as `seo-guide` and
  `logo-kit` already do; `brief` and `design-system` change their unattended default to match.
- **Commits**: a tool leaves its files uncommitted; the run's end lists them.

## Consequences

### Positive
- One engine, one stream, one launch map: tools inherit unattended safety (protected files, history
  check, scratch clearing, secret-free records) and provider parity without new code paths.
- The site run record and its resume are untouched by any tool run.
- An older app on a newer CLI sees no change; a newer app on an older CLI gets an empty tool list.

### Negative
- `status`, `artifact` and `export` gain a selector, and the app's IPC calls for them gain an
  optional argument.
- A failed tool run is not listed by `status --all`; after an app restart it is run again, not
  resumed from a list.
- A tool's input intake adds `client-inputs/` to the target project's `.gitignore`, a visible change
  in an existing project.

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
