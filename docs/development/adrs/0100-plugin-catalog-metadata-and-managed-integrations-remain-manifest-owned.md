# ADR-0100: Plugin catalog metadata and managed integrations remain manifest owned

**Date:** 2026-12-12

**Status:** Accepted

**Deciders:** dev-team-agents maintainers

**Applies to:** `plugins/**`, `scripts/lib/devteam/plugins.py`, `scripts/lib/devteam/tools.py`, `scripts/lib/devteam/tool-pins.json`, `scripts/hooks/plugin-exec.sh`, `scripts/hooks/pre-tool-use/02d-plugins.sh`, `opencode/plugin/dev-team-agents.ts`, `app/src/renderer/plugins/**`, `app/src/renderer/screens/ProjectPlugins.tsx`

**Amended by:** [ADR-0103](0103-global-plugins-use-machine-local-activation-and-reconcile-bound-projects.md) - RTK and Context Mode move to the global catalog and use machine-local activation

**Amended by:** [ADR-0106](0106-missing-plugin-requirements-install-through-pinned-tool-actions.md) - a declared requirement mapped to the pinned registry can be installed with `--requirement`

**Amended by:** [ADR-0107](0107-plugin-install-reconciles-provider-files-of-an-already-enabled-plugin-whatever.md) - "configure" in § 2 means plugin settings; `plugin install` of an already-enabled plugin reconciles provider files, which follow enablement

## Context

ADR-0019 makes a plugin manifest the source of the CLI and desktop app's generic plugin view, but
the manifest describes operational behavior only. It cannot group plugins in a catalog, present
more than one reference link, say how each provider integrates, or name a safe installer. The app
therefore cannot offer a store-like card and detail flow without learning plugin names.

RTK and Context Mode add a second constraint. Both reduce model context, but their safe integration
paths differ. RTK publishes native binaries and rewrites shell tool input before execution. Context
Mode 2.2.17 is a self-contained JavaScript bundle that needs Node 24.15.0 for built-in
`node:sqlite`; the accepted first integration uses its MCP server and instructions, not its native
session hooks. Running either upstream global installer would let a per-project toggle mutate
machine-wide provider configuration and would overlap the MCP and instruction writers from
ADRs 0075 and 0083.

## Decision

1. The plugin manifest remains the only catalog source. It gains additive `category`, `tags`,
   `links`, `compatibility`, and `install` metadata. `install` names a tool from the pinned managed
   tools registry; it never carries a command, URL, package name, or shell fragment. `PluginView`
   returns normalized nullable/empty forms so an older app can ignore the additions and a newer app
   can render an older CLI response.
2. `devteam plugin install <name>` is the only plugin-install operation. It delegates to the named
   managed tool, returns the tool report plus a refreshed `PluginView`, and does not enable or
   configure the plugin. Installation, enablement, and configuration remain separate states. A
   managed installation writes a receipt containing the pinned version and the SHA-256 of every
   launcher. Install-backed plugin requirements and runtime adapters accept only launchers that
   still match that receipt; an unrelated same-named executable on `PATH` is not sufficient.
3. RTK is a digest-pinned native tool. Its project-scoped adapter is the existing plugin
   `pre_tool_use` dispatcher: the plugin passes the shell command to the pinned `rtk rewrite`
   integration surface and returns the rewritten tool input. Disabling the project plugin stops
   the adapter without leaving an upstream global hook. For a Codex-shaped hook payload, the
   response also carries Codex's protocol-required `permissionDecision: "allow"`; Codex still runs
   its native approval and sandbox checks on the rewritten command. Claude does not receive that
   provider-specific field. The OpenCode bridge applies the same rewritten input while preserving
   its existing deny behavior. RTK Proxy, pipelines, Pro features, and global `rtk init` are outside
   this integration.
4. Context Mode is a digest-pinned Node bundle, not an npm install. The installer safely extracts
   the published self-contained archive, verifies its integrity, requires Node 24.15.0 plus
   `node:sqlite`, and creates platform launchers for its CLI. The plugin declares the MCP server and
   short instruction block through the existing canonical writers. It does not install native
   hooks or claim automatic session continuity.
5. The desktop app groups generic cards by manifest category and opens one shared accessible detail
   dialog. The dialog derives its primary action from `ready`, `enabled`, and `configured`: install,
   enable, configure, then manage. Configuration drafts and running actions stay owned by the screen
   so closing or refreshing a dialog does not discard them.
6. The first taxonomy has `token-efficiency` for RTK and Context Mode, and `code-intelligence` for
   CodeGraph. Tags distinguish context management from command-output compression without creating
   singleton categories. CodeGraph receives catalog presentation metadata only: its existing
   requirement and MCP launch contract from ADR-0075 remain unchanged, so an already-enabled
   project does not need a new receipt merely because it upgrades the core.

## Consequences

### Positive
- A new plugin can join the catalog, link references, and install a pinned tool without app-specific code.
- Project toggles remain reversible and never invoke an upstream global installer.
- The three providers receive the same catalog and installation contract.
- Existing CodeGraph projects retain their pre-catalog installation and MCP behavior.

### Negative
- The tools installer gains a Node-bundle runtime path and launchers that need platform tests.
- OpenCode's hook bridge must understand a successful updated-input response as well as refusals.

### Neutral
- Token reduction is an integration goal, not a promise about provider billing or a new metrics product.
- RTK and Context Mode keep their upstream licenses; the app links them and downloads pinned releases on demand.

## Alternatives Considered

| Alternative | Why rejected |
|-------------|-------------|
| Hard-code the three cards and their commands in the app | Breaks ADR-0019 and makes every later plugin an app release. |
| Put arbitrary install commands in manifests | A committed project could execute an unreviewed downloader or package-manager command. |
| Run the upstream global setup commands | A project setting would change every project on the machine and compete with devteam-owned provider files. |
| Install Context Mode through npm | The published package is already a self-contained bundle; npm adds mutable global state without solving a dependency need. |
