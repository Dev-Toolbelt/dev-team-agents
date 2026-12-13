# ADR-0103: Global plugins use machine-local activation and reconcile bound projects

**Date:** 2026-12-12
**Status:** Accepted
**Deciders:** dev-team-agents maintainers
**Applies to:** `plugins/**`, `scripts/lib/devteam/global_plugins.py`, `scripts/lib/devteam/plugins.py`, `scripts/lib/devteam/plugin_mcp.py`, `scripts/lib/devteam/plugin_instructions.py`, `scripts/hooks/*plugins*`, `app/src/renderer/screens/GlobalPlugins.tsx`, `app/src/renderer/plugins/**`

## Context

ADR-0019 treats every plugin as a committed project integration. That fits CodeGraph, whose index
and actions belong to one repository. RTK and Context Mode are machine tools that should serve every
bound project. Their activation must also reach project hooks, MCP configuration and provider
instructions. Existing project settings must keep working until the user explicitly chooses a
global state, and a project pinned to an older core must not be reported as configured when it lacks
the required runtime.

## Decision

Manifests gain an optional `scope: "project" | "global"`; absence means `project`. CodeGraph remains
project-scoped. RTK and Context Mode become global-scoped and appear only in the app's global Plugins
tab. Existing project commands stay compatible; global operations use the typed
`devteam plugin global` namespace.

Global settings live in the current machine's data subtree at
`global-plugin-settings/<name>.json`, with their own schema, atomic writes, mode `0600` and a store
lock. A read or managed-tool install never promotes project state. The first global enable is the
consent to apply the plugin to current and future bound projects; a global disable is the matching
all-project decision.

Enable, disable, bind and sync reconcile the global state into each project's hook, MCP and
instruction surfaces. The effective set is the union of that project's enabled project plugins and
the enabled global plugins, deduplicated by name. Each project keeps its own root and provider set.
Applied, unsupported and failed projects are separate result groups, and the app shows partial
results. A project's actual bound runtime must match its selected version and the current core;
older pinned or not-yet-synced runtimes are unsupported until updated. Existing older hook scripts
cannot honor global overrides until sync installs the supporting runtime.

Existing per-project RTK and Context Mode files are preserved. Before a global record exists they
retain their behavior. After an explicit global write, that record takes precedence even when it is
disabled, preventing a legacy file from running a duplicate hook or silently re-enabling the plugin.

The plugin dialog keeps install feedback outside the condition that renders missing requirements:
installing, verifying, persistent success and persistent failure each have a visible state.

## Consequences

### Positive

- One explicit choice reaches current projects and future binds.
- CodeGraph keeps committed project settings and project actions.
- Legacy project choices are neither deleted nor widened automatically.

### Negative

- A global toggle is a multi-project operation that can finish partially.
- Older pinned cores may require an update before they can host a global plugin.

### Neutral

- Managed installation remains separate from activation.
- The existing fenced writers still own provider MCP and instruction files.

## Alternatives Considered

| Alternative | Why rejected |
|-------------|-------------|
| Keep project settings behind a global tab | The interface would claim a state the runtime does not have. |
| Copy settings into every repository | A machine choice would dirty project repositories and could be committed. |
| Run upstream global installers | They bypass managed receipts and write provider files outside devteam ownership. |
| Promote existing project state on read | One project's consent cannot authorize all current and future projects. |
