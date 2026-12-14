# ADR-0106: Missing plugin requirements install through pinned tool actions

**Date:** 2026-12-12

**Status:** Accepted

**Deciders:** dev-team-agents maintainers

**Applies to:** `scripts/lib/devteam/plugins.py`, `scripts/lib/devteam/cli.py`, `app/src/cli/operations.ts`, `app/src/main/ipc.ts`, `app/src/preload/index.ts`, `app/src/shared/api.ts`, `app/src/renderer/plugins/**`, `plugins/codegraph/scripts/index.sh`

**Amended by:** [ADR-0107](0107-plugin-install-reconciles-provider-files-of-an-already-enabled-plugin-whatever.md) - `plugin install` of an already-enabled plugin also reconciles its provider MCP and instruction files, whatever the tool result

## Context

Plugin manifests can declare required binaries and, under ADR-0100, may declare a pinned managed
installer. That installer is intentionally receipt-only. Adding it to CodeGraph would therefore
make an existing working `codegraph` on `PATH` insufficient, contradicting ADR-0100 section 6 and
changing the MCP launch contract accepted by ADR-0075.

The desktop already knows when a requirement is missing, but it presents the manifest's terminal
hint. A person must leave the app even when the same binary is available from the trusted pinned
tool registry. The tools installer also reports per-tool `failed`, `skipped`, and `missing` states
inside a successful JSON command envelope, so transport success alone cannot mean installation
success. On Windows, CodeGraph's managed launcher is `codegraph.cmd`, which a bare lookup inside
Git Bash does not find as `codegraph`.

The related decision for plugins installed at machine scope is
[ADR-0103](0103-global-plugins-use-machine-local-activation-and-reconcile-bound-projects.md).
This ADR covers project-scope repair only.

## Decision

1. The CLI will add an optional managed-tool identity to a plugin requirement when its binary maps
   to the pinned tool registry. This is additive JSON data. The install hint remains presentation
   data and is never parsed or executed.
2. The desktop app may request one declared requirement through the existing typed plugin-install
   bridge. `devteam plugin install <plugin> --requirement <binary>` resolves that binary from the
   plugin's manifest to the pinned registry before installation. No renderer or manifest value
   becomes a command, URL, package name, or shell fragment. Per-requirement repair is project scope
   only: the app enables the button only when `scope === 'project'`. Global plugins (ADR-0103)
   install through `devteam plugin global install` and their own declared tool, because that
   command has no `--requirement` option. The `managed_tool` key is reported in both scopes, since
   the global view reuses `plugins.requirements()`.
3. Installing a requirement changes machine-level tool state only. It never enables or configures
   the plugin. The app reports the selected requirement as installed only when its tool result is
   `present` or `installed`. It then refreshes the plugin view without claiming the plugin is ready,
   because other requirements may remain missing. `failed`, `skipped`, and `missing` remain visible,
   actionable failures with retry available even when the command envelope is OK.
4. Install-backed plugins keep ADR-0100's receipt-only readiness and existing plugin-install
   operation. CodeGraph remains requirement-backed without an `install` declaration, so a working
   external copy on `PATH` stays valid and an absent copy can still be repaired from the app.
5. CodeGraph's Bash action resolves both the extensionless launcher and `codegraph.cmd`, then runs
   the resolved path as one quoted argument. This preserves POSIX behavior and supports Windows
   paths containing spaces without a PowerShell workaround.

## Consequences

### Positive
- Missing trusted dependencies can be repaired where the problem is shown.
- The renderer stays generic and cannot execute installation text.
- Existing CodeGraph installations remain compatible across a core upgrade.

### Negative
- The plugin requirement and desktop bridge contracts gain one more optional field and operation.
- Installation completion requires inspecting both the tool report and refreshed readiness.

### Neutral
- Requirements outside the pinned registry keep their textual guidance because the app has no
  trusted installer for them.

## Alternatives Considered

| Alternative | Why rejected |
|-------------|-------------|
| Add CodeGraph's pinned tool as its plugin `install` declaration | It would require a managed receipt and invalidate working PATH installations, reversing ADR-0100 section 6. |
| Parse `install_hint` or action logs in the app | Human-readable text is not a safe or stable execution contract. |
| Run `codegraph index` directly from PowerShell | It delegates a platform workaround to the user and leaves the app action broken. |
