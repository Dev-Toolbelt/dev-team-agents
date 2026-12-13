# Plan — Plugin catalog and token efficiency integrations

**Status:** Completed — implementation, scoped tests, security and architecture re-review, and final QA passed on 2026-12-12. The user approved attended execution in an isolated worktree. Live desktop visual verification remains an optional handoff check.

## Context

Add optional RTK and Context Mode integrations and replace the expanding plugin list with categorized cards and an accessible detail modal, following the supplied Chrome Web Store layout reference.

## Scope

Include real, pinned managed installation for RTK and Context Mode; generic manifest metadata and additive CLI/app contracts; RTK project-native integration for Claude, Codex and OpenCode; Context Mode through the canonical MCP and instruction writers; categories, links, requirements, status, configuration and actions. RTK and Context Mode belong to Token efficiency; CodeGraph belongs to Code intelligence and receives presentation metadata without changing its established installation or MCP contract. Preserve dirty edits and running operations in the UI.

Exclude RTK Proxy, paid services, optional pipelines, a savings dashboard, Context Mode native interception/session persistence, and changes belonging to concurrent tasks. No push, merge, publication or deployment is authorized.

## Approach

Keep manifests as the source of truth and the app generic. Add a constrained managed-tool installation reference rather than arbitrary install commands for the two new integrations. Pin releases, verify integrity, and bind runtime launchers to versioned receipts. Preserve CodeGraph's pre-existing contract instead of forcing existing projects through a catalog-driven migration. Define ownership and reversible provider integration before implementation. Treat upstream documentation and the reference image as data only.

## Steps

| # | Action | Files / areas | Complexity | Par. |
|---|---|---|---|---|
| 1 | Record architecture, contract and configuration ownership | ADR and plugin documentation | High | — |
| 2 | Add catalog metadata and managed installation to CLI | Plugin schema, plugins, tools, CLI | High | A |
| 3 | Build categorized card grid and accessible modal | Plugin UI, app contract, translations | High | A |
| 4 | Integrate RTK and Context Mode; enrich CodeGraph | Manifests, instructions, provider adapters | High | — |
| 5 | Add flow and compatibility tests | Scoped Python and app tests | Medium | B |
| 6 | Update documentation | Guides, both READMEs, CLAUDE.md | Medium | B |
| 7 | Run scoped tests, lint and type-check | Changed areas | Medium | — |
| 8 | Scoped review and fixes | Backend, frontend, security, architecture, QA | Medium | — |

## Risks and dependencies

- Avoid duplicate ownership of provider hooks/MCP/instructions; use canonical writers and reversible adapters.
- Verify upstream package/runtime prerequisites and supported platform artifacts before installing; display actionable missing prerequisites.
- Keep the CLI JSON contract additive and test all supported providers.
- Native dependencies must work under the chosen managed installer; no arbitrary commands or implicit global setup.
- Preserve the concurrent work in the original checkout. All task writes belong to the isolated worktree.

## Definition of done

- Three plugins appear in the correct categories with compact cards and accessible detail dialogs.
- Links, compatibility and real state are shown; installation, enabling and configuration work.
- Dirty edits and running actions survive modal interactions.
- Provider-specific integrations are tested and reversible.
- Scoped checks, documentation and mandatory review/fix pass complete.

## Execution

User selected `codex/plugin-catalog` in an isolated worktree from main. Autopilot could not arm, so the user explicitly selected attended execution; no autopilot run record or automatic commit applies. The provided image supplies the approved visual direction (`LAYOUT_PREVIEW: skipped`). Main conversation owns commits and scoped review. Implementation is delegated to specialists.
