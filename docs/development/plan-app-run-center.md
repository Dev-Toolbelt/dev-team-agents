**Status:** Approved — 2026-12-05, by the user, run under autopilot (local commits only) on branch
`feat/app-run-center`. Decisions: D2 project tab **Biblioteca** (en **Library**); D3 option A
(status-bar **Execuções** segment + bottom-right panel); D4 persistent history in the CLI (ADR-0094);
D5 automatic queue for a busy project (ADR-0094 § 8–13). Visual reference: the approved mockups (see
Visual reference).

## Plan — Runs in the background, run history, run queue and project outputs (desktop app)

### Context
User request (2026-12-05): improve the design, UX and UI of the Tools surface (Design System, Logo Kit,
SEO Guide) and of **New project → Static site**. A run must be minimizable so the user keeps working
elsewhere in the app; several runs may run at once, including two of the same tool. The app needs a
place to list what ran and what it produced. When a run is linked to a project, the project's detail
screen gains a tab, **Biblioteca** (en **Library**), listing what tools and the site workflow produced for it, hidden
when there is nothing.

### What exists today (verified in code)

| Area | Today | Gap against the request |
|---|---|---|
| Run supervision | `app/src/main/workflowSupervisor.ts` runs one CLI child per folder in the main process; a run survives leaving its screen | None in main. Quitting the app stops every run (`index.ts` `before-quit` → `stopAll`) |
| Run state in the renderer | `useWorkflowRuns` lives inside `screens/Projects.tsx`, keyed by folder path; `RunBanner` shows live runs only above the Projects list | Invisible from Board, Integrations, Catalog, Skills, Settings. No "minimize" affordance: leaving the run is the **Back** link |
| Run screen host | `NewProjectFlow` replaces the whole Projects tab content (`FlowView` `run`) | The Projects list is unusable while a run is on screen; a past run has no host outside **Resume** |
| Concurrency, no project | Each standalone tool run gets its own run folder (ADR-0092 § 2, § 4) | Already parallel, two Design Systems included. Runs are told apart only by folder path |
| Concurrency, in a project | One run lock per folder; preflight `idle` refuses a second run (ADR-0073 § 3, ADR-0092 § 4) | The user wants the second run queued and started automatically (D5) |
| History | `workflow-run.json` (the project's last site run) and `tool-runs/<tool>.json` (each tool's last run); the record keeps step events. Standalone runs have **no list after an app restart** (ADR-0092, Negative) | A new run overwrites the previous record of the same workflow; nothing lists runs across projects and run folders |
| Project detail | `ProjectSettings.tsx` tabs: metrics, preferences, plugins, integrations, credentials, docker, git | No view of generated files |

**Data-model findings, both recorded in
[ADR-0094 (Proposed)](adrs/0094-the-cli-keeps-a-machine-local-run-history-and-the-app-queues-tool-runs-for-a-busy-project.md):**
- History cannot be built on the current records (last run per workflow per folder; standalone runs
  unlisted after a restart). The CLI keeps a copy of each finished record and a machine-wide index
  (§ 1–7, additive `--json`).
- The queue lives in the **main process**, not the CLI (§ 8–13). It changes no CLI output.

### Scope
**In scope:**
- A **minimized-run surface** in the app shell, visible on every top-level tab, showing live, waiting
  (approval), queued and finished-unseen runs: option A, a status-bar **Execuções** segment plus a
  bottom-right panel (D3)
- **Minimize** on the run screen and on the intake (the intake keeps its draft for the session)
- A top-level **Runs** screen (pt-BR **Execuções**): *Em andamento* (live, waiting, queued) and
  *Histórico* lists, filters, and the run detail for a live or a past run, read-only for a past one
- A per-run **label** so two runs of the same tool are told apart, in every run surface, the history
  and the native notification
- An automatic **queue** for a tool started "In a project" whose project is busy
- The **Biblioteca** tab in the project detail screen, hidden when the project has no outputs
- Design, UX and UI polish of the Tools menu, the tool intake, the run screen and the static-site
  intake and run screens, from a `ui-ux-designer` audit (baseline list below)
- CLI: kept records, run index, `workflow history`, `workflow outputs`, `--label` on `workflow run`,
  `status --run`, all additive (ADR-0094 § 1–7)
- Spec, contract, ADR, tests, docs, app version `0.9.0` → `0.10.0` (minor: new features, still works
  against an older CLI)

**Out of scope:**
- Two runs in the **same** project folder at the same time (the run lock stays; the queue sits in
  front of it)
- Reordering a project's queue (ADR-0094 § 11); persisting the queue across a quit (§ 12)
- Runs that outlive the app: quitting still stops every run (the quit dialog lists live and queued)
- Deleting run folders or history entries (No-Destruction Rule; **Reveal** only, as ADR-0092 § 8)
- Earlier `-v<N>` versions of an output in the **Biblioteca** tab (current outputs only)
- New tools or new static-site steps; any change to what a tool writes
- Provider-facing behavior: no change to bind, sync, unbind, doctor, migrate, installers, render
  engine, hooks, agents, commands or skills. The **Provider Parity Rule does not apply**; the CLI
  history entry records the provider name, and its tests iterate `ALL_PROVIDERS` anyway

### Visual reference (approved 2026-12-05)

The user approved three boards on the canvas https://claude.ai/artifact/Pe36EWPwFWS6B8CDTxxys4. They
are the visual reference for steps 2 and 6–8:

| Board | What it fixes |
|---|---|
| **A — Barra de status + painel** | The status-bar **Execuções** segment and the bottom-right panel with its cards |
| **Execuções — histórico** | The top-level **Execuções** tab between **Quadro** and **Integrações**; **Em andamento** cards with waiting runs first; **Histórico** with search, project and period selects, tool and status chips, rows grouped by day showing status · início · duração · arquivos · **Abrir**, a **via CLI** badge, **Carregar mais** |
| **Detalhe de uma execução** | Header with status, via app/CLI, project link, start/end/duration and the actions **Executar de novo com os mesmos arquivos** and **Ver na Biblioteca do projeto**; **O que foi feito**; produced-files gallery with **Abrir** and **Mostrar na pasta**; **Atividade** log folded behind **Ver detalhes**; **Etapas** timeline; **Entradas usadas**; a failed-run variant |

**Where the mockup is simpler than this plan, the plan wins:** the history row also carries
**Executar novamente** and, for a standalone run, **Baixar .zip** and **Mostrar na pasta**; the history
shows the AI-tool column; two runs with the same label get the ` (2)`, ` (3)` suffix. Everything else
(layout, grouping, copy, order) follows the boards. File-location actions use the boards' wording,
**Mostrar na pasta**, on every platform.

### Design decisions

**1. Minimized-run surface: option A (D3, board "A — Barra de status + painel").**
The container is isolated in step 6 and reads `RunsProvider` and `RunCard` from step 7. Options B
(side drawer) and C (floating mini-windows) were compared in the mockups and not chosen.
- **Status-bar segment + Run dock.** The status bar (`App.tsx` `StatusBar`) gains an **Execuções**
  segment on the right: spinner and "2 em execução", an amber dot and "1 aguardando
  você" for an approval, a clock and "1 na fila", a check for a finished run not yet opened. Hidden
  when there is nothing. Clicking it (or `Cmd/Ctrl+J`) opens the **Run dock**, a panel anchored
  bottom-right above the status bar, about 360 px wide, one card per run. It auto-opens once when a
  run is minimized; `Esc`, outside click or the chevron close it. It replaces `RunBanner`.
- **Card content:** tool icon, label, destination (project name or **Sem projeto**),
  state line, elapsed time, a thin progress bar, actions. Sort: waiting on approval, running, queued,
  finished unseen. State changes are announced through one polite live region (ends, approvals,
  failures and a queued run starting; not every step). Motion respects `prefers-reduced-motion`.

**2. Telling concurrent runs of the same tool apart.**
- Every run carries a **label**, defaulting to `<Tool> · <first input file name>`
  ("Design System · acme-logo.png"), editable in an optional **Nome desta execução** field under the
  files in the intake. Two runs with the same label in the run surfaces get ` (2)`, ` (3)`.
- Each card also shows destination and start time ("Sem projeto · 14:32"). The run folder's path moves
  to the run detail and a tooltip.
- The label goes to the CLI as `--label` and is kept in the record and the history (ADR-0094 § 6).

**3. Run queue for a busy project (D5, ADR-0094 § 8–13).**
- **Where:** main process, `app/src/main/workflowQueue.ts`, one FIFO per project real path, beside the
  supervisor. The CLI gets no queue and no flag.
- **When a run is queued:** a tool started "In a project" whose preflight fails **only** on `idle`.
  Any other failure refuses the start as today. Standalone and static-site runs never queue.
- **Intake:** when the chosen project is busy, the destination summary says so before Start ("Projeto
  ocupado por 'Design System · acme-logo.png' — esta execução entra na fila"), and the button reads
  **Colocar na fila** instead of **Iniciar**.
- **Start:** at the end of the run holding the project, main runs the full preflight for the head and
  starts it. A blocker main does not supervise is re-checked every 15 s. A head that now fails another
  check becomes **Não iniciou** with the reason, **Tentar de novo** and **Remover**; the next entry is
  tried. A blocker waiting on an approval keeps the project busy.
- **Queued card** (run surface and Runs screen *Em andamento*): clock icon, label, project, the line
  **"Na fila: aguardando '<label>' liberar o projeto <name>"** where `<label>` is the blocker's label
  (or "uma execução iniciada fora do app" for an unsupervised one) and `<name>` the project's display
  name; position when more than one ("2º na fila"); actions **Ver o que está rodando** (opens the
  blocker) and **Remover da fila** (confirm dialog). No progress bar, no elapsed time; "na fila há
  3 min" instead.
- **Cancel yes, reorder no** (FIFO). **Quit:** the queue is dropped; the quit confirmation lists live
  and queued runs separately.
- **Renderer keying:** `useWorkflowRuns` keys snapshots by folder, so a queued run starting in the same
  project replaces the finished blocker's snapshot. Queued entries are keyed by queue id, and
  finished-unseen cards by `run_id`, so neither disappears when the project's next run starts.

**4. Where runs live: a top-level Runs screen (Execuções; boards "Execuções — histórico" and
"Detalhe de uma execução").**
- New `NavMenu` tab between **Quadro** (Board) and **Integrações** (Integrations). **Em andamento**
  (waiting first, then live and queued cards, larger than in the run surface) and **Histórico**: search
  on label, project and period selects, tool and status chips; rows grouped by day, each with tool or
  workflow, label, project or Sem projeto, AI tool, status, início, duração, number of files, a
  **via CLI** badge when the run was not started by the app, and actions **Abrir**, **Executar
  novamente**, and for a standalone run **Baixar .zip** / **Mostrar na pasta**; **Carregar mais**
  pages through `workflow history --limit`. Source: `workflow history` (ADR-0094 § 3).
- The **run detail** moves here, laid out as the detail board: header (status, via app/CLI, project
  link, início/fim/duração, **Executar de novo com os mesmos arquivos**, **Ver na Biblioteca do
  projeto** when the run has a project), **O que foi feito**, the produced-files gallery (**Abrir**,
  **Mostrar na pasta**), **Atividade** folded behind **Ver detalhes**, **Etapas** timeline, **Entradas
  usadas**, and the failed-run variant. It reuses `RunScreen`'s parts (`StepCard`, `ArtifactPanel`,
  `ArtifactGallery`, `ActivityLog`) for a live run and, read-only, for a past run read with
  `status --run` and replayed with `snapshotFromRecord`. **Minimizar** returns to the screen the user
  came from.
- **via CLI** needs the history entry to say who started the run. The contract (step 3) adds an
  optional `origin` (`app` | `cli`) to the start line, set from an app-only flag or environment
  variable the app passes; absent reads as `cli`. Additive.
- **Entradas usadas** shows input file names only, from the record's step arguments as the app already
  reads them; the history index holds no input path (ADR-0094 § 2).
- Starting from the Tools menu or New project still begins in Projects (the intake stays there);
  **Iniciar** opens the run detail in Runs; **Colocar na fila** returns to where the user was and opens
  the run surface on the queued card. **Resume a workflow…** keeps its menu item and lands in the same
  detail.
- An empty Runs screen shows the three tools and **Static site** as start cards.

**5. Project tab Biblioteca (en Library, D2).**
- The label is **Biblioteca** / **Library**; the component stays `ProjectRunOutputs.tsx` and the catalog
  area `projects.runOutputs.*`, so a future rename is a copy change only. The run detail's **Ver na
  Biblioteca do projeto** opens this tab.
- Lists the current outputs the project's records point at (`workflow outputs`, ADR-0094 § 4), grouped
  by source: **Logo kit**, **Guia de SEO**, **Design system**, **Briefing**, and the static-site steps
  (brand guide, content map, layouts, prototype, social share image). Each item: name, type, when
  produced, by which run (link to its detail in Runs), **Abrir**, **Mostrar na pasta**; images and the
  prototype reuse `ArtifactGallery` and `usePreviews` thumbnails. A file the user moved or deleted
  shows **Não encontrado** instead of vanishing.
- Shown only when the read returns at least one item; hidden while it loads, so no tab appears and
  then disappears. Re-read when a run on that project ends.

**6. Baseline polish list for the `ui-ux-designer` audit** (the audit confirms, cuts or extends it):
- Run screen: a step progress header ("Etapa 3 de 5", stepper), sticky **Minimizar** / **Parar**;
  the activity log folded by default behind **Ver detalhes**; on success the results come first
  (logo variants grid, color swatches from `tokens.css`, the SEO guide's headings), activity after.
- Failure: the failed step's reason in plain words at the top, then **Executar novamente** with the
  same inputs; the raw log below.
- Tools menu: each item says what the user gets ("SVG, variações e paleta"), not only the tool name;
  the same copy feeds the Runs empty state.
- Intake: file thumbnails and a drop zone if `InputPicker` lacks them; the **Mais configurações**
  summary stays (app-tools S3); the busy-project notice and **Colocar na fila** (3 above).
- Static site: the approval step (layout choice) is announced in the run surface and by a native
  notification when the window is not focused.
- Completion: one toast with **Ver resultado** when the run ends while its detail is not on screen;
  the native notification carries the label. A queued run starting gets a toast, not a notification.

### Approach
Lift run state out of `Projects.tsx` into an app-level `RunsProvider` (the `useWorkflowRuns`
subscription moves there, plus queued entries and finished-unseen runs keyed as in design decision 3),
so the minimized-run surface, the Runs screen and the Projects screen read one source. The supervisor
already runs runs in the background and keys them by folder, which is what makes two standalone runs
of the same tool independent; it gains the label, an approval-pause notification and a queue beside
it. The queue is main-process state because the CLI has no long-lived process: a CLI-side queue would
mean children racing for the folder lock with no defined order. History needs the CLI: the engine
already keeps step events in each record, so the change is to stop losing records and to index them
machine-wide. The minimized-run container is isolated in its own step so the mockup comparison can
change it without touching the rest. The alternative of an app-side history file in Electron settings
was rejected: runs started from the CLI or another app session would be missing, and the app would own
run records (ADR-0073 § 1).

### Steps
| # | Action | Agent | Files / Areas Affected | Complexity | Par. |
|---|---|---|---|---|---|
| 1 | Spec with `S<n>` criteria for the run surface, minimize, Runs screen, labels, queue (queued card text, cancel, not-started, quit), **Biblioteca** tab (hide rule), history filters and day grouping, run detail sections, polish items kept by the audit; amend `app-tools.md` (Back becomes Minimize; busy project queues instead of refusing) in its Amendment Log | `product-analyst` | `docs/specs/app-run-center.md`, `docs/specs/app-tools.md` | Medium | A |
| 2 | UX audit of Tools and static-site screens in the running app; visual spec from the approved boards (Visual reference) for the status-bar segment and panel, cards in all five states including queued, Execuções history and run detail, plus what the boards do not cover: queue notice in intake, **Biblioteca** tab, run screen and intake polish. No new prototype for the approved screens | `ui-ux-designer` | `docs/design/app-run-center.md`, prototype path per the app-tools precedent | High | A |
| 3 | Accept ADR-0094; contract (CLI leaves and record fields, queue IPC and events, fallbacks on an older CLI); `origin` on the start line for the **via CLI** badge; note on ADR-0092 Negative consequences and on ADR-0092 preflight `idle` now meaning "queue" in the app | `software-architect` | `docs/specs/app-run-center-contract.md`, `docs/development/adrs/0094-*.md`, `docs/development/adrs/0092-*.md`, `docs/development/adrs/README.md` | Medium | — |
| 4 | CLI: `--label`, `origin` on the start line, kept record per finished run, `run-history.jsonl` under the store lock, `workflow history`, `workflow outputs`, `status --run`, `MACHINE_LOCAL_RECORDS` and its mirrors, `CLAUDE-md/cli.md` command table, `CLAUDE-md/user-data.md` | `backend-developer` | `scripts/lib/devteam/workflow.py`, `scripts/lib/devteam/cli.py`, `scripts/lib/devteam/paths.py`, `CLAUDE-md/cli.md`, `CLAUDE-md/user-data.md` | High | B |
| 5 | Main process and shared API: `workflowQueue.ts` (FIFO per project, preflight-only-`idle` rule, start on supervisor end, 15 s re-check for unsupervised blockers, not-started state, cancel); IPC for queue, history, outputs, label; label in the notification; notify on approval pause; quit dialog lists live and queued runs; fallback reads on an older CLI | `frontend-developer` | `app/src/main/workflowQueue.ts` (new), `app/src/main/workflowIpc.ts`, `app/src/main/workflowSupervisor.ts`, `app/src/main/index.ts`, `app/src/shared/api.ts`, preload | High | B |
| 6 | **Renderer shell, minimized-run surface (option A, board "A — Barra de status + painel"):** the status-bar **Execuções** segment + bottom-right panel ( `Cmd/Ctrl+J`, auto-open on minimize, live region), consuming `RunsProvider` and `RunCard` from step 7; remove `RunBanner` | `frontend-developer` | `app/src/renderer/App.tsx` (`StatusBar`), new `app/src/renderer/runs/RunSurface*.tsx`, i18n area `runs.surface.*` | Medium | D |
| 7 | Renderer run state and Runs screen: `RunsProvider` (live, waiting, queued, finished-unseen; keying by folder, queue id and `run_id`), `RunCard` with its five states including the queued line, Execuções screen per the history and detail boards (Em andamento, Histórico with search, selects, chips, day groups, via CLI badge, Carregar mais; run detail sections; empty-state start cards), Minimize on run and intake, intake draft kept per tool, label field, busy-project notice and **Colocar na fila** | `frontend-developer` | `NavMenu.tsx`, new `app/src/renderer/runs/**` (except `RunSurface*`), `newProject/RunScreen.tsx`, `newProject/useWorkflowRuns.ts`, `screens/Projects.tsx`, `tools/ToolIntakeScreen.tsx`, i18n area `runs.*` | High | C |
| 8 | Renderer content: **Biblioteca** tab in `ProjectSettings` (hidden when empty and while loading), run screen and intake polish from the design spec, Tools menu copy | `frontend-developer` | `screens/ProjectSettings.tsx`, new `screens/ProjectRunOutputs.tsx`, `newProject/RunScreen.tsx` (results and failure blocks), `newProject/IntakeScreen.tsx`, `tools/**`, i18n areas `projects.runOutputs.*`, `onboarding.tools.*` | High | C |
| 9 | CLI tests: history fold (start/end, a run with no end), kept records, `--label` validation, `outputs` with missing files, `status --run`, `--json` contract sweep, lock under parallel appends, `ALL_PROVIDERS` iteration | `backend-test-specialist` | `tests/test_workflow_history.py`, `tests/test_json_contract.py` | Medium | E |
| 10 | App tests: queue (only-`idle` rule, FIFO start on end, unsupervised re-check, not-started path, cancel, quit drops), card sort and queued text, label collision suffix, minimize returns to origin, **Biblioteca** hidden when empty and while loading, history day grouping and paging, older-CLI fallback, i18n baseline | `frontend-test-specialist` | `app/src/**/*.test.ts(x)`, `app/i18n-baseline.json` | Medium | E |
| 11 | Docs: README and README.pt-BR desktop app paragraphs, `CHANGELOG.md` `[Unreleased]`, app version 0.10.0 | `technical-writer` | `README.md`, `README.pt-BR.md`, `CHANGELOG.md`, `app/package.json` | Low | E |
| 12 | QA against the spec in the running app: two Design Systems in parallel with no project; a Logo Kit queued behind a Design System on the same project, then started on its own; a queued run cancelled; a static-site run waiting on approval while on Board; history after restart, including a run started from the CLI with its **via CLI** badge; **Biblioteca** show/hide and **Ver na Biblioteca do projeto** | `qa-specialist` | app | Medium | — |
| 13 | Scoped review: `code-reviewer` (BOTH → `backend-reviewer` + `frontend-reviewer`), `security-specialist` (CLI and the run-folder path trust in ADR-0094 § 5), `software-architect` (ADR-0094 conformance), `qa-specialist` result from step 12 | reviewers | the diff from the saved baseline | Medium | — |

Group B (CLI and main process) codes against the contract from step 3. Step 6 waits for step 7's
`RunsProvider` and `RunCard`; steps 7 and 8 run in parallel and each owns its
own catalog area so their merges do not conflict.

### Risks & Dependencies
- **Risk:** the Runs tab moves the run detail out of Projects, a change of habit for **Resume**. —
  **Mitigation:** Resume keeps its menu item and lands in the same detail; Minimize returns to Projects.
- **Risk:** a queued run starts minutes later against a project the user changed meanwhile (input
  file deleted, provider unbound). — **Mitigation:** full preflight at start; a failure becomes
  **Não iniciou** with the reason, never a silent drop.
- **Risk:** a project held by a run outside the app (CLI) never reports its end to the supervisor. —
  **Mitigation:** 15 s `idle` re-check only while that project has a queue.
- **Risk:** a newer app on an older CLI (no `history`, `outputs`, `--label`, `status --run`). —
  **Mitigation:** the contract defines the fallback per call (session list, composed reads, label in
  memory); the queue needs only `preflight` and `run` and works unchanged.
- **Risk:** extending which run-folder paths main acts on (ADR-0092 § 6). — **Mitigation:** ADR-0094
  § 5 limits it to paths from the CLI's own history that pass `workflow.is_workspace`; export re-vets
  in the CLI; `security-specialist` reviews.
- **Risk:** the supervisor drops finished snapshots past 16 (`WORKFLOW_SNAPSHOT_LIMIT`). —
  **Mitigation:** the run surface keeps only unseen finished runs, keyed by `run_id`; history reads
  come from the CLI.
- **Risk:** `Board.tsx` (1539 lines) and `ProjectSettings.tsx` (1279) are large. — **Mitigation:** new
  screens go in new files; the tab adds one trigger and one content block.
- **Depends on:** nothing open: plan approved, D2–D5 decided, worktree `feat/app-run-center`.
- **Assumption:** the user means in-app minimize, not OS window minimize; quitting the app still stops
  runs and drops the queue.

### Definition of Done
- [ ] Two Design System runs (no project) run at once, each with its own label, both visible and
      openable from the run surface on any top-level tab
- [ ] A tool started on a busy project is queued, shows "Na fila: aguardando '<label>' liberar o
      projeto <name>", starts on its own when the project is free, and can be removed from the queue
- [ ] A queued run whose preflight fails at start shows **Não iniciou** with the reason
- [ ] A static-site run waiting on the layout approval shows as waiting in the run surface
- [ ] The Execuções screen lists live, queued and past runs as the approved boards show; a past run
      opens read-only with its steps and activity, also after an app restart; a CLI-started run shows
      **via CLI**
- [ ] The project detail screen shows **Biblioteca** only when the project has at least one output
- [ ] Every new string goes through the i18n catalog; `app/i18n-baseline.json` updated
- [ ] `npm run lint`, type-check and the scoped tests pass; CLI tests pass
- [ ] README, README.pt-BR and CHANGELOG updated; ADR-0094 accepted
- [ ] Scoped review done, its fixes applied, results table in the close
