# ADR-0086: Workflows pause for an approval step and take intake options; static-site layouts are high-fidelity portable prototypes

**Date:** 2026-12-01  
**Status:** Accepted  
**Amended by:** [ADR-0122](0122-static-site-projects-use-a-site-docs-layout-and-the-workflow-commits-every.md) (where the site's files live, what the engine commits)  
**Deciders:** dev-team-agents maintainers  
**Amends:** [ADR-0073](0073-the-cli-owns-project-workflows-and-runs-provider-commands-unattended-for-the-app.md)  
**Relates to:** [ADR-0032](0032-bind-writes-provider-native-ask-rules-for-integration-writes.md) (the `workflow answer` ask rule), [ADR-0045](0045-a-gated-pre-implementation-documentation-flow-is-the-default-docs-layout-for-new-projects.md) (the `content-map` and `site-prototype` doc keys, one owner each), [ADR-0067](0067-client-briefing-and-brand-guide-are-client-level-docs-with-private-inputs-kept-out-of-git.md) (client photos stay out of git), [ADR-0061](0061-the-sprint-is-the-isolation-unit-and-independent-sprints-run-in-parallel.md) (the plan's page sprints run in parallel)  
**Applies to:** `scripts/lib/devteam/workflow.py`, `scripts/lib/devteam/cli.py`, `scripts/lib/devteam/project_step.py`, `scripts/lib/devteam/workflows/static-site.json`, `scripts/lib/devteam/permissions.py`, `skills/design/site-prototype/**`, `skills/design/layout-flow-proposals/**`, `skills/shared/content-map/**`, `skills/design/brand-design-system/**`, `skills/design/logo-kit/**`, `commands/layout.md`, `commands/prototype.md`, `commands/content-map.md`, `commands/site-plan.md`, `app/src/renderer/newProject/*`, `app/src/renderer/screens/Projects.tsx`, `app/src/main/workflow*.ts`, `app/src/cli/workflow*.ts`

## Context

The static-site workflow (ADR-0073) ended at three layout proposals drawn as low-fidelity wireframes, in one
HTML file with the client's images embedded as data URIs. Three client sites built afterwards on the same Astro
boilerplate show what that cost: the reference each one was built from (a design-tool export with a framework
runtime, hundreds of inline styles, CDN fonts and hardcoded copy) was rewritten by hand, through a fidelity map
and a step-by-step execution plan per site. One site recorded the rejected parts in its own ADR: inline styles,
CDN fonts, hardcoded copy and `background-image`, the last being exactly what the layout skill prescribed.

Three things were missing from the workflow:

1. The client could not see anything close to the finished site before approving a direction.
2. Nothing tied a page's copy to where it will live (the CMS or the project's config), so every port rediscovered it.
3. A run could not stop for a decision. ADR-0073 rejected a live question channel because the three providers
   share no protocol for one, and an unattended session cannot ask.

Some projects use NuviCMS and others do not, and the workflow had no way to know which.

## Decision

### 1. An `approval` step kind: the run stops, the user answers, the run resumes

A step may be `"kind": "approval"`. It runs no provider command. It names two files beside documents of the
docs map: `choices`, the file an earlier step wrote with the options, and `record`, where the answer goes.

- **Reached with no answer**, the step reads the choices file, validates it (schema 1, two to four entries,
  ids matching `[a-z0-9][a-z0-9-]{0,31}` in full, unique, plain-text `label` up to 60 characters and `thesis` up
  to 240, with no `<`, `>` or control, format, private-use or surrogate character, so neither a terminal escape
  nor a bidi override reaches the user) and ends the run with `needs-input`. The step entry in the record carries
  the validated `choices` (and the optional `preview`, the earlier artifact the user opens to choose), and the
  stream gets an additive `approval` event with them. A missing or invalid file fails the step: it is
  model output written from the client's briefing, so the CLI never passes it on unchecked.
- **`devteam workflow answer <step> --choice <id> [--notes <text>]`** records the answer in the run record, under
  the record's lock and atomically. It is refused while a run is live in the project (ADR-0073 run lock), when the
  step is not an approval step waiting for an answer, when the choice is not one of the recorded choices, or when
  the notes exceed 2000 characters or hold a control or format character other than a newline or tab. It must be
  written in that form (`devteam workflow answer`, like `workflow run`), and every provider gets an ask rule for
  that prefix (ADR-0032): an agent never approves on the user's behalf. A session started by a workflow
  (`DEVTEAM_UNATTENDED_RUN=1`) is refused outright, so one project's unattended session cannot answer another's
  approval. The ask rules keep ADR-0032's limit: an interactive agent that spells the command another way
  (`bash -c`, the script by path) is not prompted.
- **Resumed** (`workflow run --resume`), the step re-reads the choices file. The answer carries the digest of the
  choices it was given; when the file changed since (the step that writes it ran again), the answer no longer
  refers to what the user saw, so it is dropped and the step asks again. Otherwise the step writes the `record`
  file (schema 1: step, choice, label, thesis, notes, answered_at) and is done. There is no "reject all" answer:
  to ask for new directions the user re-runs the step that writes them (`/devteam:layout`) and resumes, and the
  changed file is offered again. A later step reads the choice through the placeholder
  `{answer:<step>}`, and the notes through the record file. Notes are the user's text and stay data for every
  agent that reads them.

A run that started before this change has different steps; `--resume` already refuses it (ADR-0073 § 3), and a
new run is the way forward.

### 2. Intake options

A definition may declare `options`: `{key, label, choices: [{value, label}], default}`. The intake screen shows
them, `workflow run` and `preflight` take `--option KEY=VALUE`, an unknown key or value fails the preflight, and
the run record stores the resolved values. A resumed run keeps the stored values; a different one given on
resume is ignored with a warning, like the bind mode. A step argument `{option:KEY}` expands to the value.
`static-site` declares `cms` with `none` (default) and `nuvicms`.

### 3. The static-site workflow has eleven steps and stops at an approved prototype and a plan

Project setup, client briefing, SEO guide, **content map**, logo kit (now with the favicon set), design system
(now also a semantic `tokens.css`), social share image, **layout proposals**, **approval**, **prototype**,
**implementation plan**. No step writes site code: the Astro foundation is the first sprint of the plan.

- The content map names every page, section and field, with a stable field id (`<section_id>.<field>`) and where
  the field's value will live (NuviCMS, config or a content collection).
- Layout proposals become **high fidelity**: three directions of the home page in real HTML, CSS and JS on the
  design system's tokens, responsive, shown in desktop and mobile frames. The approved direction is copied, not
  redrawn, into the prototype, which adds every page of the content map.
- Layouts and prototype follow one **portable contract**, owned by `skills/design/site-prototype/`: one
  `<section data-section>` per content-map section, copy tagged with `data-field`, one CSS file per section using
  only `var(--…)`, plain JS per behavior, `<img>` with dimensions (no `background-image`, no data URI), and one
  file, `shared/fonts.css`, allowed to load web fonts, as the single swap point for self-hosted fonts at port time.
  `references/astro-target.md` maps each part of the contract to the Astro boilerplate, so porting is a copy.
- **Git**: the HTML, CSS, JS, SVG and the directions and approval files are committed by the engine (extension
  allow-list, size caps). The client's photos are copied into `assets/client/`, which is git-ignored, and raster
  formats are not on the commit allow-list, so they never reach the repository; raster brand files are linked
  from the committed logo kit instead of copied. The engine's rule that a copy of a client input is never
  committed still holds. The approval notes are committed with the record file and the proposals document, by
  the user's choice: they are the client's requested changes, and they reach the repository, which may be public.
- **Model-written code is checked before it is committed.** The layouts and prototype commits use the
  `prototype` check (`project_step.file_problem`). Every page carries, first in its head, exactly one
  Content-Security-Policy meta (`project_step.PROTOTYPE_CSP`: `default-src 'none'`, the page's own files through
  `'self'` and `file:`, the font stylesheet and its fonts, no `connect-src`, no form action, no plugin, no base),
  so the browser refuses whatever the check misses; opened from disk in Chromium, local scripts, styles, images
  and frames load and remote ones are blocked. The check reads the page with the standard HTML parser, as a
  browser tokenizes it (entities decoded, every attribute seen, duplicates included), and refuses any HTML, JS or
  CSS that loads or sends anything outside the project: remote, `data:` or `javascript:` URLs (a visitor's
  `https`, `mailto` or `tel` link excepted), `srcdoc`, form actions, meta refresh, `<object>`/`<embed>`/`<base>`,
  SVG animations that change a link, network APIs, code built from strings, dynamic import, and remote CSS after
  its escapes are resolved. The one font `@import` in `shared/fonts.css` is the exception. A file that fails is
  left out of the commit and the step says so; the same check runs on an export.
- The plan's first sprint is the foundation and carries the gaps the three sites shared: lint in CI, one pinned
  Node version, one Lighthouse budget, an accessibility check, per-page visual regression against the approved
  prototype, and a post-deploy check of the live site. With `cms=nuvicms` it adds the task that installs the
  NuviCMS SDK at an exact version resolved from the registry at that time, the newest one published at least
  7 days earlier, with `npm audit signatures` and the lockfile committed, and wires it.

**Amended 2026-12-04.** The logo kit step now produces the full icon kit (`icones/`: vectors, PNGs, favicons and `web/` with the manifest and the head tags), not only the favicon set named above. The prototype links the favicons from `icones/`. A kit made before that change falls back to `favicon/`, which the prototype links as `favicon.svg`, `favicon.ico`, `favicon-48.png` and `apple-touch-icon.png`. The prototype does not link the manifest, because its fixed content security policy would block it. The port to Astro wires the manifest in: it copies `icones/favicon` and `icones/web` to `public/icones/` and pastes `trecho-head.html` into `BaseLayout.astro`.

**Amended 2026-12-23 (ADR-0122).** A new project uses the `site` docs layout: the layout proposals, `layouts/` and the directions and approval files live in `design/proposals/`, and the kit in `brand/logo-kit/`. The prototype stays in `design/`. The engine also commits the output of the briefing, SEO guide, content map, design system and plan steps. An existing project keeps its paths.

### 4. Amendment: a run outlives a change to its workflow, and keeps what each step reported

- **A run recorded by an earlier definition resumes.** When a stored run's step ids are the current
  definition's in the same order with steps missing, `run --resume` rewrites the record to the current list:
  the steps before the first added one keep their state, and **every step from the first added one on runs
  again**, done or not. A later step may read what an added one writes (the approval reads
  `layout-directions.json`, which the older layouts never wrote), so keeping it done would resume into a
  failure. The first step that runs again says so in a warn `activity` line. A run whose steps cannot be
  matched (one removed, renamed or moved) is still refused: an unfinished one with "steps changed", a
  completed one starts a new run. `workflow.resumable()` is the one rule for "this run can continue";
  `workflow status` returns it as `run.resumable`.
- **`devteam workflow status --all`** lists every registered project that holds a run record, one row each
  (`project_id`, `path`, `workflow`, `run_id`, `status`, `resumable`, `steps_done`, `steps_total`,
  `started_at`, `finished_at`). It is read-only and skips a folder that is gone or whose `project.json` id is
  no longer the registered one. The app's **Resume a workflow…** lists the `resumable` rows instead of opening
  a folder dialog. The main process accepts a listed, resumable folder only for the calls on an existing run
  (status, snapshot, resume, answer, stop and the artifact actions); starting a new run still needs a folder
  the folder dialog returned, the one choice a renderer cannot make on its own. The renderer still never names
  a path.
- **The record keeps each step's `activity`, `substep` and `finding` events** (`steps[].events`, the
  stream's shapes without `step`, only the keys the app reads), at most 300 per step. The record outlives the
  stream, so every string is redacted again on the way in (`tasks.clean_line` / `clean_block`, the trace's
  excerpt rule) and cut: 2000 characters for an activity's `message` and `detail`, 500 for any other string.
  The record is saved at most every two seconds while a step runs (a failed save there is skipped, never the
  step's failure) and at every step change. A step that runs again starts with an empty list. The app replays
  them through the shared reducer when it opens a stored run, so a run reopened in a later session shows what
  each step did. An event with no step is not kept.
  **Amended 2026-12-27.** The app shows an `activity` line with no step as a message about the whole run
  while it is live (ADR-0073 § 2). The record still does not keep it, so a run reopened after an app restart
  does not show it.
- **An upgraded run keeps its protected-files baseline and `inputs_ignored`.** Taking them again would accept
  whatever a failed step left on disk (a `.git/config` remote, a provider hook). So a protected file that
  changed since the run stopped (an update's `sync` rewriting the hook wiring included) still fails the first
  command step, and the way on is restoring it or a new run.
  **Amended 2026-12-28.** A bind or `sync` that moves the project with an unfinished run moves that run's
  baseline with it when the conditions of ADR-0073 § 3 (amendment 2026-12-28) hold, so the update's rewriting of
  the hook wiring no longer fails the first step. The bullet above still applies to a protected file that
  changed some other way, or that already differed from the baseline before the bind.
- **A definition artifact can set `inline: false`**: it is listed with its actions, and `workflow artifact`
  returns its `content` as `null`. The layouts' Markdown summary uses it; the page beside it is the preview.
  The static-site social share image is now shown as its folder (`og-image`), a gallery like the logo kit's;
  the PNG stays a required, hidden artifact (`og-image-png`).

**Amended 2026-12-30.** A kept event also carries `at`, and a failed shell command's `activity` carries `exit_code` (ADR-0073 § 2).

## Consequences

### Positive
- The client approves something that looks like the site, and the port is mechanical: tokens, sections, copy and
  behaviors map one-to-one to the boilerplate.
- The field ids join the content map, the prototype's `data-field` attributes and the CMS or config fields.
- The workflow can stop for a human decision without a live channel, on every provider.
- The NuviCMS choice is made once, at intake, and every later step reads it.

### Negative
- The layout step costs more: three full home pages instead of wireframes.
- `shared/fonts.css` loads web fonts when the page is opened in a browser, which sends the viewer's IP address to
  the font host, a published Artifact included; it is the one exception, the record documents say so, the app's
  preview blocks it (system fonts there), and the port replaces it with self-hosted fonts.
- An approval adds a stop: the run is completed only after the user answers in the app (or with `workflow answer`).
- Resuming a run recorded by an earlier definition repeats every step from the first added one, which for an
  eight-step static-site run is most of its time.
- The run record grows with the events it keeps (bounded per step), and is written more often while a step runs.

### Neutral
- The `--json` additions (`approval` event, `choices`, `preview` and `answers` in the record, `options` in the
  summary and the record) are additive (ADR-0011, ADR-0014). The layouts step's artifact `layout-proposals.html`
  is replaced by `layouts-page` and `layouts`; the app changed with it.
- Projects bound before this release get the new ask rule on their next `devteam sync`.

## Alternatives Considered

| Alternative | Why rejected |
|-------------|-------------|
| Keep low-fidelity wireframes and build fidelity only in the prototype | The client chooses a direction without seeing it; the user asked for proposals close to the real site |
| One self-contained HTML file with embedded assets | The embedding (`background-image` data URIs) is what the real sites had to rewrite; the page grows with the assets and cannot be committed |
| A live question channel to pause the run | Rejected in ADR-0073: the providers share no protocol, and an unattended session cannot ask |
| Let the layout command record the approval itself | An unattended command never records an approval (interaction-patterns § Unattended Run); the engine step is the user's own answer |
| Generate the Astro project inside the workflow | It moves site code into an unattended run and couples the workflow to one stack version; the plan's foundation sprint owns it |
| Install the NuviCMS SDK during the workflow | No `package.json` exists before the foundation sprint; the version is resolved when the sprint runs |
