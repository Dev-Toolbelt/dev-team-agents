# Plugins

> Companion to [`CLAUDE.md`](../CLAUDE.md) § Plugins. The text below is moved verbatim from the root file; `CLAUDE.md` keeps the rule summary and the links here.

## Plugins

The global desktop Plugins section (sidebar Extensions group) opens in its own tab and reads global manifests from the store's current core; project
Plugins reads the project's selected core. `DEVTEAM_CLI_PATH` selects only the executable.
RTK and Context Mode use machine-local global settings, applied to current and future bound
projects after explicit enablement; CodeGraph remains project-scoped. Global mutation reports
must expose incomplete reconciliation, and installation UI must retain progress and final feedback.

A plugin is an optional integration whose manifest declares global or project scope in `plugins/<name>/plugin.json`. See `plugins/README.md` for the authoring guide and `docs/development/adrs/0019-plugins-as-manifest-declared-per-project-integrations.md` for the design.

The CLI surface is `devteam plugin {list,show,install,enable,disable,config,run}`, with `--path` and `--json` flags. `plugin install <name> --requirement <binary>` repairs a pinned requirement (ADR-0106; see `CLAUDE-md/cli.md`). Project settings live in `.dev-team-agents/plugin-settings/<name>.json` (committed); `plugin global` manages machine-local global settings. Hooks are dispatched by `scripts/hooks/pre-tool-use/02d-plugins.sh` and `scripts/hooks/stop/99a-plugins.sh`. A manifest's `category`, `tags`, `links`, `compatibility`, and optional managed `install` reference drive the desktop catalog; RTK and Context Mode are optional Token efficiency integrations, while CodeGraph is Code intelligence. Installation is explicit and separate from enablement/configuration. A manifest's `mcp` field declares one MCP server; `scripts/lib/devteam/plugin_mcp.py` is its only writer and reconciles it in every bound provider's config on `bind`, `sync`, `unbind`, `plugin enable`/`disable` and `plugin install` of an already-enabled plugin — never add per-provider MCP wiring to an installer (ADR-0075). A manifest's `instructions` field names a short Markdown file; `scripts/lib/devteam/plugin_instructions.py` is its only writer and keeps it fenced between `<!-- devteam:plugin <name> -->` markers in each bound provider's `CLAUDE.md` / `AGENTS.md` at the same points, and enabling a retired plugin's replacement drops the old routing key and quarantines its settings (ADR-0083).
