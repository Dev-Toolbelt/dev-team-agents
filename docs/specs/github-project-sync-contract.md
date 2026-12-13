---
spec: github-project-sync.md
---

## Contract — GitHub project synchronization

### Interfaces

**CLI `devteam integration prepare <name> <key> <value> --path <project> [--json]`** — covers S1–S13 — new
- **Request**: integration name, project field key, normalized value, and bound project path. GitHub accepts `repository` and `owner/repository`.
- **Response**: standard success envelope with `integration: IntegrationView` and `preparation: {repository, default_branch, active_branch, phases[]}`; each phase has bounded `id`, `status` (`done|skipped`), and `message`.
- **Errors**: standard error envelope with stable `details.reason` in `repository_not_found|repository_unreadable|enclosing_repository|origin_mismatch|dirty_worktree|diverged|path_collision|tracked_managed_artifact|default_branch_missing|git_unavailable|git_failed`; path details are bounded, relative, and sanitized.

**Integration field descriptor** — covers S14–S15 — additive
- **Request**: a project field may declare `prepare: true` only when its adapter supports preparation.
- **Response**: `IntegrationField.prepare: boolean`, defaulting to `false`; GitHub `repository` declares `true`.
- **Errors**: preparation for an undeclared field is refused before Git or integration writes.

**Desktop bridge `integrationPrepare(name, key, value, projectId)`** — covers S14–S15 — new
- **Request**: bounded integration name, field key, value, and project id resolved to a path by the main process.
- **Response**: `OperationResult<IntegrationPrepareReport>` from the CLI payload.
- **Errors**: malformed input is refused before launch; capability absence withholds the renderer action; CLI safety conflicts preserve safe reason details.

### Schema
No stored schema changes. Success writes the normalized field through the existing project integration settings record. Preparation is response-only.

### Error Format
The existing CLI JSON envelope applies with bounded `details` for expected safety conflicts.

### Dependency Order
1. ADR-0102 and this contract define the safety boundary.
2. CLI command, descriptor, secure runner, bind hygiene, and provider ask rules land together.
3. App bridge and renderer consume the declared capability and additive report.
4. CLI and app tests verify the scenario IDs before documentation closes.

### Open Points
- none

### Amendment Log
