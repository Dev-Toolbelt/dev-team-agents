# ADR-0107: Plugin install reconciles the provider files of an already enabled plugin whatever the tool result

**Date:** 2026-12-14
**Status:** Accepted
**Deciders:** dev-team-agents maintainers
**Amends:** [ADR-0106](0106-missing-plugin-requirements-install-through-pinned-tool-actions.md) § 3, [ADR-0100](0100-plugin-catalog-metadata-and-managed-integrations-remain-manifest-owned.md) § 2, [ADR-0075](0075-plugins-declare-mcp-servers-and-codegraph-replaces-graphify.md) § 2, [ADR-0083](0083-plugins-declare-an-instruction-block-written-into-each-provider-s-instruction-file.md) § 2
**Applies to:** `scripts/lib/devteam/cli.py`, `scripts/lib/devteam/doctor.py`, `app/src/renderer/plugins/**`

## Context

A plugin can be enabled in a project before its binary exists on this machine. Two common ways:
a teammate commits `plugin-settings/<name>.json`, or someone runs `devteam plugin enable --force`.
The provider MCP config and instruction blocks follow enablement (ADR-0075, ADR-0083). `bind`,
`sync` and `enable --force` write them with a requirement missing (plain `enable` refuses then).
`devteam plugin install` was the
step a person takes to fix that machine, but it only installed the tool. A project that had pulled
an enabled plugin and never synced still had no MCP server and no instruction block after a
successful install.

ADR-0106 § 3 said installing a requirement "never enables or configures the plugin". ADR-0100 § 2
says the same of `plugin install`, and names installation, enablement and configuration as separate
states. In ADR-0100, "configuration" is the plugin's settings, meaning `configured` in `PluginView`
and the values in `plugin-settings/<name>.json`. It does not mean the provider files, which are
derived from enablement. That distinction was never written down, so the two ADRs read as if
install may not touch provider files at all.

## Decision

1. `devteam plugin install <name>` (with or without `--requirement`) never enables a plugin and
   never writes plugin settings. "Configure" in ADR-0100 § 2 means plugin settings. Provider MCP and
   instruction files follow enablement (ADR-0075, ADR-0083) and are not part of that state.
2. When the plugin is already enabled for the project, whether by project settings or globally
   (ADR-0103), install then reconciles the provider MCP config and instruction blocks of every bound
   provider through `plugin_mcp` and `plugin_instructions`, their only writers. It does this
   **whatever the tool result**: `present`, `installed`, `failed`, `skipped` or `missing`. Like
   `sync`, it reconciles the project's whole enabled set, not only the named plugin. This was a
   user decision.
3. A provider file that cannot be written is reported in the `problems` lists of `mcp` and
   `instructions`. It is also printed as a warning, and the command still succeeds. The tool result
   keeps deciding whether the install itself succeeded (ADR-0106 § 3).
4. `--json` always carries `mcp: {changes, problems}` and
   `instructions: {changes, problems, retired}`. Both are empty when the plugin is not enabled. The
   keys are additive (ADR-0014).
5. The desktop app shows those problems next to the install result. A provider-file problem is
   never presented as a failed install, and a successful envelope never hides it.

## Consequences

### Positive
- Installing a plugin's tool on this machine is enough to finish setting up a plugin the team
  already enabled. No extra `sync` is needed.
- Every writer of provider files follows one rule (enabled, so written). `doctor`'s "run
  `devteam sync`" hint and `sync` itself agree with what install leaves behind.
- Once the binary arrives (retry, `devteam tools install`, or a copy on PATH), the config already
  in place starts working.

### Negative
- After a failed or skipped install, the project has an MCP server whose command is missing. On
  Claude, opencode and Codex the server fails to start in each session, and the instruction block
  tells the agent about tools that are not there. `bind`, `sync` and `enable --force` already
  reach the same state.
- `doctor` does not report an enabled plugin with a missing requirement. It sees the MCP entry as
  present, so the plugin category stays clean. The gap shows in `devteam plugin list` / `show` and
  in the app's requirement view.
  A doctor finding for this is an open follow-up. It is not decided here.
  Update 2026-12-15: `doctor` now reports it, as a `WARN` finding in category `plugins`, with no new
  JSON key. The finding is not auto-fixable.
- `plugin install` is now a mutating command for provider files as well as for the tools directory
  (`compat.py` `MUTATING`).

### Neutral
- A plugin that is not enabled is untouched: install writes no provider file for it.
- Global plugin install (`devteam plugin global install`) is unchanged. Global enablement already
  reconciles every bound project (ADR-0103).

## Alternatives Considered

| Alternative | Why rejected |
|-------------|-------------|
| Write provider files only when the tool result is `present` or `installed` | It would add a second rule for when provider files exist. The next `bind`, `sync` or `enable --force` writes the files anyway. Meanwhile `doctor` reports the missing server and hints `devteam sync`, which writes it with the binary still missing. A failed install would also leave a plugin the team enabled unconfigured on this machine, the drift ADR-0075 exists to remove. |
| Keep install tool-only and tell the person to run `devteam sync` | The app's repair action would not finish the repair, and a second step stays easy to miss. |
| Have install enable the plugin | Enablement is a committed team decision. ADR-0100 § 2 and ADR-0106 § 3 keep install from making it. |
