# ADR-0085: compose files outside the project root are mapped in project.json and stacks are attributed to the deepest containing checkout

**Date:** 2026-12-01  
**Status:** Accepted  
**Deciders:** dev-team-agents maintainers  
**Applies to:** `scripts/lib/devteam/docker.py`, `scripts/lib/devteam/project.py`, `scripts/lib/devteam/permissions.py`, `skills/devops/local-environment/SKILL.md`, `app/src/main/dockerIpc.ts`, `app/src/cli/dockerOperations.ts`, `app/src/cli/dockerCommands.ts`, `app/src/renderer/screens/ProjectDockerEnvironment.tsx`, `app/src/renderer/docker/**`

Amends [ADR-0081](0081-devteam-docker-attributes-compose-stacks-to-bound-checkouts-by-label-and-never-acts-on-what-it-cannot-attribute.md) and [ADR-0032](0032-bind-writes-provider-native-ask-rules-for-integration-writes.md).

## Context

`devteam docker` finds a project's compose file only at the checkout root (`compose.yaml`,
`compose.yml`, `docker-compose.yml`, `docker-compose.yaml`). Some projects keep their files elsewhere:
one has `infra/compose.dev.yml`, `infra/compose.stg.yml`, `infra/compose.prod.yml` and
`infra/compose.wordpress.yml`, and its Docker tab says it has no compose file. Compose also sets a
stack's `working_dir` label to the directory of the first `-f` file, so a stack started from
`infra/` carries `<root>/infra`. ADR-0081 attributes only an exact match, so that stack is not shown.

## Decision

1. **The mapping is committed topology.** `project.json` gains an optional key `docker.compose_files`:
   a non-empty list of paths relative to the checkout root. Every teammate and every worktree needs the
   same answer, the same reasoning that classifies `context_paths` as committed topology. The key is
   additive; `project.py` keeps ignoring unknown keys and `ensure()` keeps preserving them, so the
   schema number does not change.
2. **Validation.** Each entry is a relative path, not absolute on any platform
   (`paths.is_absolute_on_any_platform`), without `..`. After realpath it lies inside the checkout, is a
   regular file and ends in `.yml` or `.yaml`. An invalid mapping is reported, never skipped silently.
3. **Resolution order.** `discovery_files()` uses the root compose file when there is one, then
   `docker.compose_files`, then nothing. The root override file and `docker-compose.worktree.yml`
   behave as before: with a mapping they are appended after the mapped files when present at the root.
4. **Candidates are suggestions.** With neither a root file nor a mapping, `devteam docker project`
   looks one level into `infra/`, `docker/`, `.docker/`, `deploy/` and `ops/`, without following
   symlinks, for `compose*.yml`, `compose*.yaml`, `docker-compose*.yml` and `docker-compose*.yaml`, and
   returns them as `candidates`. They are never used until the user maps them: choosing between a dev
   and a prod file is the user's decision.
5. **New body fields.** `devteam docker project` adds `files_source` (`root`, `mapped`, `invalid` or
   `none`), `mapped_files`, `mapping_error` (the sanitized reason when `invalid`, else `null`) and
   `candidates`. These are additive under ADR-0014.
6. **One write leaf.** `devteam docker map --apply --path P --file F [--file F]…` sets the mapping and
   `devteam docker map --apply --path P --clear` removes it. The write is atomic and serialised against
   other `docker map` writes by a per-project lock; that lock does not cover `project.py`'s `ensure`,
   `set_layout` or `reassign_identity`, so those keep their own guarantees. It leaves every other key in
   `project.json` untouched. The CLI never commits the file. The leaf is classified `MUTATING` in
   `compat.py`, since it writes the committed `project.json`; the CLI refuses it when the literal command
   line does not start with `docker map --apply`, and the parser uses `allow_abbrev=False`.
7. **Ask rules on every provider (amends ADR-0032).** `devteam docker map --apply` joins the ask rules:
   Claude `permissions.ask` and opencode `permission.bash` with the `X` / `X *` pair, and a Codex
   `prefix_rule(decision = "prompt")` on `["devteam", "docker", "map", "--apply"]`. It writes a
   committed file, so the user sees it before an agent runs it.
8. **Deepest containing root (amends ADR-0081).** A stack whose normalized `working_dir` lies inside a
   bound checkout or one of its worktrees is attributed to the deepest root that contains it. An exact
   match is the deepest case, so existing stacks attribute as before. A worktree under
   `<main>/.worktrees/<x>` wins over the main checkout for anything inside it.
   A contained stack is acted on only when its first discovery file's directory equals its
   `working_dir`, the way Compose derives that label. Otherwise `stop` and `down` report it under
   `skipped` with `reason: no_compose_files`, which is not a failure and does not change the exit code.

## Consequences

### Positive
- Projects with compose files in a subfolder get a working Docker tab and `/devteam:up` on every
  provider, with no per-provider code.
- Stacks started by hand from a subfolder are shown under their checkout instead of being invisible.

### Negative
- The app can now write a committed file. The user still has to commit it.

### Neutral
- Several named file sets per project (dev, staging, prod) are not supported. The mapping is the one
  set used locally.

## Alternatives Considered

| Alternative | Why rejected |
|-------------|-------------|
| Personal preference layer | A teammate's `/devteam:up` and every other machine would not find the files |
| Plugin settings | Docker is not a plugin |
| Auto-use the first file found in a subfolder | Would pick a prod file as easily as a dev one |
| `--project-directory <root>` so `working_dir` equals the root | Changes how `build: .` and `env_file` resolve in files written for their own folder |
