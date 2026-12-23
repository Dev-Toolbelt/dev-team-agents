# ADR-0093: A workflow's project step writes the framework instruction blocks from shipped templates before any client file is read

**Date:** 2026-12-05
**Status:** Accepted
**Deciders:** dev-team-agents maintainers
**Relates to:** [ADR-0065](0065-routing-block-marker-bumps-upgrade-unedited-installed-sections-through-the-health-check.md), [ADR-0073](0073-the-cli-owns-project-workflows-and-runs-provider-commands-unattended-for-the-app.md), [ADR-0078](0078-notification-titles-and-click-actions-are-chosen-by-the-desktop-app-from-the-notification-code.md), [ADR-0086](0086-workflows-pause-for-an-approval-step-and-take-intake-options-static-site-layouts-are-high-fidelity-portable-prototypes.md)
**Amends:** [ADR-0073](0073-the-cli-owns-project-workflows-and-runs-provider-commands-unattended-for-the-app.md) § 4
**Applies to:** `scripts/lib/devteam/project_step.py`, `scripts/lib/devteam/instruction_setup.py`, `scripts/lib/devteam/workflow.py`, `scripts/lib/devteam/workflows/*.json`, `templates/instruction-blocks/**`, `skills/shared/auto-routing/SKILL.md`, `skills/shared/setup-health-check/references/fix-patterns.md`, `skills/shared/setup-health-check/references/checks-list.md`, `agents/setup-assistant.md`

## Context

A static-site workflow ends its project step bound and `doctor`-checked, but the project has no
`CLAUDE.md` and no `AGENTS.md`. When the user later runs `/devteam:health-check`, it asks to create
`CLAUDE.md` with the pre-compact and commit-rule blocks. The `## dev-team-agents` routing
section is owned by `/devteam:setup` (setup-assistant Step 5, `skills/shared/auto-routing/SKILL.md`),
which an unattended run never reaches.

The workflow engine guards those files on purpose. `scripts/lib/devteam/workflow.py` lists `CLAUDE.md`,
`AGENTS.md` and the other instruction files in `PROTECTED_PATHS`. The first command step snapshots them
(`protected_baseline`), and every later command step fails on any drift. This is the ADR-0073 barrier
against prompt injection: no command a workflow runs writes any of them. A health-check run that writes
`CLAUDE.md` would trip that barrier, and its questions cannot be answered in an unattended run (interaction-patterns § Unattended Run stops the run with Open Decisions).

## Decision

1. **The builtin `project` step gains a sub-step `configure`** ("Configure dev-team-agents"). Its order is
   folder, git, bind, configure, health-check, repository, commit, push. `configure` runs in
   `scripts/lib/devteam/project_step.py` and delegates the writes to `scripts/lib/devteam/instruction_setup.py`.
2. **`configure` writes create-if-absent only.**
   - It writes the `## dev-team-agents` routing section into each bound provider's instruction file:
     `CLAUDE.md` for Claude, `AGENTS.md` for Codex and opencode. When `CLAUDE.md` links to `AGENTS.md`
     inside the project, the section is written once.
   - It writes the `<!-- dev-team-agents: pre-compact-auto-summary -->` block into every bound
     provider's loaded instruction file. It writes the `<!-- dev-team-agents: commit-rule -->` block
     only when Claude is bound, into `CLAUDE.md`.
   - It never rewrites an existing section or block. After creation the routing section stays owned by
     `/devteam:setup`, and marker upgrades stay with the health check (ADR-0065).
3. **Trust boundary.** Every written byte is rendered by the CLI from the core version it runs.
   - The routing section is extracted from the fenced template in `skills/shared/auto-routing/SKILL.md`, its
     single home. Its `KEY: [a|b]` form is a contract that the extractor relies on.
   - The two rule blocks come from new shipped templates, `templates/instruction-blocks/pre-compact-auto-summary.md`
     and `templates/instruction-blocks/commit-rule.md`. The health-check fix patterns read the same templates.
   - Values come from a new `setup.routing` object in the workflow definition. Its keys are the template keys,
     its values must be among the template's options, and `INACTIVE_AGENTS` takes roster names. Values never
     come from client files or model output.
   - The static-site definition declares `PROJECT_TYPE: new`, `TESTS_REQUIRED: no`, `CICD_PLATFORM: github-actions`,
     `BACKLOG_LOCATION: local`, `CLOUD_PROVIDER: none`, `ISSUE_TRACKER: none` and `INACTIVE_AGENTS: mobile-developer`.
4. **Why this moment.** The instruction files exist before the protected baseline is taken and before any
   provider session reads a client file. The invariant "no command a workflow runs writes these files" therefore
   stays literally true, and no re-baseline is needed. The files ride in the existing bootstrap commit and push.
   Every unattended step runs in the configured environment an attended user would have.
5. **`_step_health` also stamps `last_health_check`** through `doctor.record_health_check` (ADR-0078).
6. **Health check Category 6** gates its two CLAUDE.md-block checks on Claude Code being installed in the
   project. Codex-only and opencode-only projects therefore finish the health check clean.
7. **App.** The run gains one more `substep` event. StepCard renders sub-steps generically. No new event type
   and no new artifact are added.

## Consequences

### Positive
- The health check ends clean after the run, and the routing section is active from the first command.
- The CLI and the health-check fix patterns append the same template files, so the block text has one home.

### Negative
- The routing section now loads in every unattended command session. Before this change it loaded only after
  an attended `/devteam:setup`.
- Projects whose project step already finished are not backfilled. One `/devteam:setup` or
  `/devteam:health-check` configures them.

### Neutral
- The `configure` sub-step is the only writer of these files outside `/devteam:setup` and the health check.
  Both of those keep their own rules.

## Amendment 2026-12-07: packaged CLIs

The CLI reads these templates and the agent roster from `instruction_setup.CORE_ROOT`. A packaged CLI (Windows
installer, Homebrew formula, `install-cli.sh`) has no framework tree around it, so each carries the files listed by
`instruction_setup.packaged_files` under `scripts/core`, and `CORE_ROOT` prefers that directory when it exists. A
source checkout, a core-store tree and a vendored project have none and keep resolving the tree three levels up.
`scripts/` is the one directory every installer owns outright.

## Amendment 2026-12-12: compact checkpoint instructions

ADR-0099 changes the pre-compact template from a Claude-only follow-up instruction into the native
summary format every provider needs before context is discarded. The project step therefore appends
that template to each bound provider's loaded instruction file, including `AGENTS.md` for Codex and
opencode. The commit rule remains Claude-only. The same-file/symlink case still writes each marker
once.

## Amendment 2026-12-16: an edited compact block is kept, not rewritten

Bind (`ensure_compact_rules`) and the three installers upgrade an existing compact block only when it
digest-matches a text a release shipped (`LEGACY_COMPACT_BLOCKS` for the legacy rule, `SUPERSEDED_BLOCKS` for the
earlier checkpoint rule and the commit rule). Any other block is kept as it is. When it is an edited copy of the
legacy rule, `sync_compact_rule` returns `kept-legacy`, bind lists the file under `skipped` with that reason and
each installer says so; the project stays on the old rule until its owner merges the current template by hand.
`preserved` keeps meaning a current or overridden block with nothing to do. Strict digest matching was chosen over
structural matching (heading and end line) because the structural rule overwrote user edits, which is the
unedited-only rule of ADR-0065 applied to rule blocks.

## Alternatives Considered

| Alternative | Why rejected |
|-------------|-------------|
| A builtin step right after `approval` | Needs a builtin-step registry. Also needs a deliberate protected-path re-baseline after seven LLM sessions have read untrusted files, and an engine-owned commit of the instruction files. The project already exists from step 1, and approval decides nothing here. |
| A builtin step at the end of the workflow | Same costs as the step after approval. |
| A command step that runs `/devteam:setup` or `/devteam:health-check` | Breaks the `PROTECTED_PATHS` barrier: the command writes files the protected baseline guards. Neither command has an `## Unattended run` section, so preflight's `core` check refuses it, and a question with no declared default would stop the run with Open Decisions (`interaction-patterns` § Unattended Run). |

## Amendment (ADR-0122)

**`docs_layout` from the `configure` sub-step.** The sub-step also records `docs_layout` from the workflow's `setup` block (`_record_docs_layout` in `project_step.py`) when the project has none recorded. The static-site workflow records `site` this way.
