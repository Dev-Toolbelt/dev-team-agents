**Status:** Approved — by the user on 2026-12-04, run on autopilot (local commits only) in `.worktrees/feat/app-tools`; amended 2026-12-05 after the prototype review (project optional, steps 5–6 added). Steps 1–7 done: `726dd01` (engine and CLI), `74045fe` (unattended defaults), `e6df305` (main and preload), `4b4d113` (tool definitions), `af897cb` (optional-project amendment of the spec, contract and ADR), `ae1bcb1` (CLI standalone), `30d3026` (main and preload standalone), `4591a4d` (renderer). Step 11 done in the working tree: ADR-0092 Accepted, spec `approved`, contract reconciled with the implementation.

**User decisions on `docs/specs/app-tools-contract.md` § Open Points:**
- SEO guide on its own takes the client's raw briefing files, runs Client briefing then SEO guide, and offers both outputs to the user: the optimized briefing and the SEO guide.
- Re-running a tool whose output exists in a project keeps the old output as `-v<N>` and writes the new one (`commands/brief.md`, `commands/design-system.md` unattended defaults change accordingly).
- Tool outputs are left uncommitted; the run lists the written files when it ends.
- Design system always reads a brand image the user adds.
- 2026-12-05, prototype review: the project is optional. The intake's Project block offers **No project — generate and download** (default: a run folder devteam creates on this machine, results offered as **Download .zip**, **Save to folder…** and **Reveal**, no git, nothing committed, kept until the user deletes it) and **In a project** (unchanged).

## Plan — App Tools menu (logo kit, SEO guide, design system on their own)

### Context
The user asked for a **Tools** button left of **New project** with **Logo Kit**, **SEO guide** and **Design system**, each running the same activity as the Static site workflow, alone, reusing its UI, either into a bound project or with no project, downloading the results. Spec: `docs/specs/app-tools.md`; contract: `docs/specs/app-tools-contract.md`; decision: ADR-0092.

### Scope
**In scope:**
- Workflow engine, project destination: definitions of `kind: "tool"`, a per-tool run record `tool-runs/<name>.json`, tool preflight (`folder` = bound project, `idle`, `provider-bound`, `git`), `workflow list --kind`, `--workflow` on `status` / `artifact` / `export`
- Workflow engine, standalone destination: `paths.tool_outputs_dir()` run folders, `workflow.is_workspace`, `bind.prepare_workspace` (registry-free bind), `--standalone` on `preflight` and `run`, the `workspace` check, `destination` and `path` on the `run` line, `--path <run folder> --resume`, `GIT_CEILING_DIRECTORIES` for a run folder, `export --written` (`--to` zip, `--to-dir` folder)
- Three tool definitions: `logo-kit.json`, `seo-guide.json`, `design-system.json`
- Unattended defaults of `commands/brief.md` and `commands/design-system.md` (versioning on re-run)
- App: preload API, main IPC, `ToolsMenu`, `ToolIntakeScreen` with the destination choice, icons, `FlowView`, artifact calls carrying the workflow name, the standalone start (answered on the `run` line), `saveToolResults`, `revealToolFolder`, the end-of-run actions, catalog strings in `en` and `ptBR`
- Provider parity: `claude`, `opencode` and `codex` are all in scope in both destinations. No provider-specific code is added: the run folder is prepared by the bind code every provider already goes through; tests iterate `ALL_PROVIDERS` for preflight (`provider`, `provider-auth`, `provider-bound`, `core`), workspace preparation and run

**Out of scope:**
- Other site steps as tools; resuming a tool run from a list after restart; listing earlier run folders; deleting a run folder from the app or the CLI; committing or pushing tool output; the unrelated changes stashed from `seo/verified-2026-facts`

### Approach
Reuse the workflow engine rather than add a second runner: a tool is a workflow definition with `kind: "tool"`, only command steps, with its own machine-local record so a project's site run is never overwritten. It runs in a bound project, or in a run folder the CLI creates under `data/machines/<id>/tool-outputs/` and prepares with the ordinary bind code minus the registry write, so the folder never appears where projects are listed and every provider is set up by code that already has parity. Record, lock and artifact calls are keyed by folder exactly as for a project; the app learns a run folder's path only from the CLI's `run` line. Results leave through `export --written`, which reads only the record's list and vets each file as a kit export does. The CLI grows only additively (`--kind`, `--workflow`, `--standalone`, `--written`, new check ids, new fields), so older apps are unaffected. A separate `devteam tool` runner, a shared `workflow-run.json`, a registered-and-filtered scratch bind and an app-chosen folder were rejected (ADR-0092 § Alternatives).

### Steps
| # | Action | Files / Areas Affected | Complexity | Par. |
|---|---|---|---|---|
| 1 | Done (`726dd01`). Engine and CLI: `kind` validation, tool record path, tool preflight, `--repo/--visibility/--mode` refused for tools, `list --kind`, `--workflow` selector, `tool-runs/` in `MACHINE_LOCAL_RECORDS` (backend-developer) | `scripts/lib/devteam/workflow.py`, `cli.py` (workflow parser), `paths.py`, `bind.py` (read-only use of manifest) | High | A |
| 2 | Done (`74045fe`). Unattended defaults: an existing `client-briefing` / `design-system-full` is archived as `-v<N>` before writing, as `seo-guide` does (technical-writer) | `commands/brief.md`, `commands/design-system.md` | Low | A |
| 3 | Done (`e6df305`). Preload API and main IPC: `workflowList(kind)`, `toolPreflight`, `toolStart` (main checks the name is a listed tool), optional `workflow` on status and artifact calls (frontend-developer) | `app/src/shared/api.ts`, `app/src/main/workflowIpc.ts`, preload | Medium | A |
| 4 | Done (`4b4d113`). Tool definitions, with a test asserting the copied step blocks equal `static-site.json` (backend-developer) | `scripts/lib/devteam/workflows/{logo-kit,seo-guide,design-system}.json` | Low | B |
| 5 | Done (`ae1bcb1`). Standalone destination in the engine and CLI: `paths.tool_outputs_dir()`, `workflow.is_workspace`, `bind.prepare_workspace` (bind without `registry` writes, `.gitignore`/exclude block, credentials starter or tools), `--standalone` on `preflight` and `run` (exclusive with `--path`), `workspace` check with the Windows length margin, folder created after the checks with an exclusive `mkdir`, `run` line `kind`/`destination`/`path`, `--path <run folder>` only with `--resume`, `folder` check refusing a run folder, intake skipping `.gitignore` and `GIT_CEILING_DIRECTORIES` for a run folder, `export --written` with `--to` / `--to-dir`, `written` relative to the run's folder (backend-developer) | `scripts/lib/devteam/workflow.py`, `bind.py`, `paths.py`, `inputs.py`, `headless.py` (child env for a run folder), `cli.py` (workflow parser) | High | B |
| 6 | Done (`30d3026`). App main and preload for the standalone destination: `ToolRequest.destination` (path read only for `project`), standalone `toolStart` answered on the `run` line with the run held under its `path`, recorded run folders, `saveToolResults` (Downloads-default zip dialog, folder dialog, `export --written`), `revealToolFolder`, `WorkflowSnapshot.destination`, resume of a run folder, fake CLI fixture for `--standalone` (frontend-developer) | `app/src/shared/api.ts`, `app/src/main/workflowIpc.ts`, `app/src/main/workflowSupervisor.ts`, `app/src/preload/index.ts`, `app/test/fixtures/fake-devteam-workflow.mjs` | Medium | B |
| 7 | Done (`4591a4d`). Renderer: `ToolsMenu` left of `NewProjectMenu`, `toolIcons`, `ToolIntakeScreen` (destination choice **No project** by default / **In a project** with the project picker, `ProviderChoice`, `InputPicker`, `SectionProblems`), `FlowView` `tool-intake`, workflow name passed through `RunScreen` / `useStepArtifacts` / `ArtifactPanel` / `ArtifactGallery`, standalone end with the written list, **Download .zip**, **Save to folder…** and **Reveal**, catalog keys `onboarding.tools.*` (frontend-developer) | `app/src/renderer/tools/*`, `app/src/renderer/newProject/{flowView,NewProjectFlow,RunScreen,useStepArtifacts,ArtifactPanel,ArtifactGallery,toolIntakeModel,toolWorkflow}.ts(x)`, `app/src/renderer/screens/Projects.tsx`, `app/src/shared/i18n/onboarding.ts` | Medium | C |
| 8 | Backend tests: definitions, preflight per provider over `ALL_PROVIDERS` in both destinations, record isolation (S8), shared lock (S9), versioned re-run (S10), standalone run per provider with `registry.json` byte-identical and `devteam list` unchanged (S14, S18), parallel run folders (S19), resume (S20), no portable `data/projects/` entry, enclosing repository ignored, `export --written` zip and folder including refusals and skipped files (S16, S17), `--json` contract sweep for the new flags (backend-test-specialist) | `tests/test_workflow*.py`, `tests/test_json_contract.py` | Medium | D |
| 9 | Frontend tests: menu states (S1, S2), intake destination and checks (S3–S5), run and artifacts through the tool record (S6, S7), standalone start, end actions and refusals for a path main did not record (S14–S17), pt-BR strings (S13) (frontend-test-specialist) | `app/test/renderer/tools*.test.tsx`, `app/test/workflowIpc.test.ts` | Medium | D |
| 10 | Docs: `CLAUDE-md/cli.md` workflow rows and machine subtree (`tool-runs/`, `tool-outputs/`), `CLAUDE-md/user-data.md`, `CLAUDE.md` Machine-Local Records, `README.md` + `README.pt-BR.md`, `CHANGELOG` (technical-writer) | listed files | Low | D |
| 11 | Done (uncommitted). Accept ADR-0092 and set the spec to `approved` with the user's decisions; amend the contract if a decision differs from the recommendation (software-architect) | `docs/development/adrs/0092-*.md`, `docs/specs/app-tools*.md`, ADR index row | Low | D |
| 12 | Scoped review: `backend-reviewer` + `frontend-reviewer` (diff is BOTH), `security-specialist` (CLI, IPC, a bind without the registry, export destinations), `software-architect` (provider-facing, ADR), `qa-specialist` (spec exists); apply in-scope findings; re-verify with `helpers/agent-lint.sh`, `helpers/size-limits.sh`, `helpers/orphan-skill-scan.sh`, `helpers/canonical-facts.py` and scoped tests | whole diff minus baseline | Medium | E |

Complexity scale: Low = routine change | Medium = multiple touch points | High = architectural impact
Par. column: steps sharing the same letter (A, B, C) can be sent as simultaneous agent prompts in a single message after approval. Use "---" for steps that must wait for the previous one to complete.

### Risks & Dependencies
- **Risk:** a provider selected for a tool is not bound in the target project, so its session cannot load the command — **Mitigation:** `provider-bound` preflight check with the bind command as its fix; in a run folder, preparation binds the chosen provider at every start and resume.
- **Risk:** intake adds `client-inputs/` to an existing project's `.gitignore` — **Mitigation:** named in the run's activity line and in the spec; it is required so client files are never committed. A run folder has no `.gitignore` step.
- **Risk:** the tool definitions drift from `static-site.json` — **Mitigation:** the equality test of step 4.
- **Risk:** IPC widening — **Mitigation:** main accepts only a name from its last `--kind tool` list, a project folder from its picker or the registry, and a run folder only from the CLI's `run` line; security review in step 12.
- **Risk:** a registry-free bind leaves manifests under `data/machines/<id>/projects/` with no registry entry — **Mitigation:** every reader goes through the registry today; `is_workspace` is the one answer for any future reader; ADR-0092 § Consequences records it.
- **Risk:** a data store under a versioned home puts the run folder inside a git repository — **Mitigation:** `GIT_CEILING_DIRECTORIES` for the engine and the provider child; a test with an enclosing repository.
- **Risk:** Windows path length under the store — **Mitigation:** short folder names, the `workspace` check's 150-character margin with `DEVTEAM_HOME` as the fix.
- **Risk:** run folders accumulate in the store — **Mitigation:** accepted (No-Destruction Rule); **Reveal** shows where they are; a cleanup command is a later decision.
- **Risk:** a run folder is resumed after a devteam core update — **Mitigation:** accepted as built: the first resumed step fails on the protected-files check and the tool is started again; re-taking the baseline after a workspace preparation is a later change (ADR-0092 § Consequences).
- **Depends on:** steps 1–7 (done).
- **Assumption:** main at `5745b88` is the base; the New project flow already reads its strings through the catalog (`onboarding.newProject.*`).

### Definition of Done
- [ ] S1–S21 of `docs/specs/app-tools.md` pass
- [ ] A tool run leaves `workflow-run.json` byte-identical
- [ ] `workflow list` without `--kind` returns the same population as before
- [ ] A standalone run leaves `registry.json` byte-identical and adds nothing under `data/projects/`
- [ ] Linter / type-checker passes (`npm run typecheck` and lint in `app/`, Python tests)
- [ ] Tests pass (scoped per `skills/shared/scoped-test-execution/SKILL.md`)
- [ ] Documentation updated (cli.md, user-data.md, CLAUDE.md, both READMEs, CHANGELOG)

---
Awaiting your approval before proceeding.
Reply "approved" to execute or provide feedback to adjust.

After approving: steps that share the same Par. group letter can be sent as simultaneous agent prompts in a single message to run them in parallel and reduce total execution time.
