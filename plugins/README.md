# Plugin Authoring Guide

A plugin is an optional global or project-scoped integration declared by a manifest. This guide explains how to create one.

## Directory Layout

```
plugins/<name>/
├── plugin.json               ← manifest (required)
├── scripts/
│   ├── <action-id>.py       ← action implementations (python3 or bash)
│   └── <action-id>.sh
├── lib/
│   └── <name>.sh            ← optional shared library
├── hooks/
│   ├── pre-tool-use.sh      ← optional: runs on every tool call
│   └── stop.sh              ← optional: runs at session end
└── README.md                ← optional: authoring notes
```

## The Manifest (`plugin.json`)

The manifest declares what your plugin does and what it needs. See `plugins/_schema/plugin.schema.json` for the authoritative schema.

Key fields:

| Field | Type | Purpose |
|-------|------|---------|
| `schema` | number | Always `1` |
| `name` | string | Lowercase identifier, 2–32 chars, matches directory name. Pattern: `^[a-z][a-z0-9-]{1,31}$` |
| `title` | string | Display name, max 40 chars |
| `description` | string | One-line summary, max 200 chars |
| `category` | object | Catalog grouping with an `id` and display `label` |
| `tags` | array | Short catalog filters and capability labels |
| `links` | array | Typed HTTPS links (`repository`, `documentation`, or `reference`) shown in the app |
| `compatibility` | array | Provider integration modes such as `native`, `mcp`, or `instructions` |
| `install` | object | Optional reference to a pinned managed tool; it contains no shell command or download URL |
| `requires` | array | Binaries needed (e.g., `codegraph`, `jq`). Each has a `binary` and an `install_hint` for unmanaged prerequisites. The CLI may add `managed_tool` when that binary maps uniquely to its pinned registry; authors do not put this field in the manifest |
| `config` | array | Configurable fields users can set via `devteam plugin config set` |
| `actions` | array | Named operations (e.g., `detect`, `index`) that users can trigger |
| `status` | object | Optional script that prints `{ "summary": str, "facts": [{ "label": str, "value": str, "tone"?: "positive"\|"warning"\|"neutral" }] }`. `tone` is optional; the app renders it as a badge, and any other value is dropped |
| `hooks` | object | Optional `pre_tool_use` and `stop` hook scripts |
| `instructions` | string | Optional Markdown file (relative path, at most 2048 bytes) written into the agents' instruction files while the plugin is enabled. See [Instructions](#instructions) |
| `mcp` | object | Optional MCP server the plugin provides: `server`, `command`, `args`, `env`. See [MCP Server](#mcp-server) |

Catalog plugins can expose an installation action through `install`. Run `devteam plugin install
<name>` to install the referenced, integrity-checked managed tool. A missing requirement that maps
to the pinned tool registry can also be repaired with `devteam plugin install <name> --requirement
<binary>`. The desktop app uses this typed operation and never executes an `install_hint`. A tool
report with `failed`, `skipped`, or `missing` remains a failure and can be retried. Installing one
requirement does not imply that every requirement is ready. Installation is separate from enabling
and configuring a plugin: it writes no plugin settings, but for a plugin already enabled it
reconciles the provider MCP and instruction files. A plugin must not put an installer command,
package-manager expression, or arbitrary URL in its manifest.

The current catalog groups RTK and Context Mode under **Token efficiency** and CodeGraph under
**Code intelligence**. RTK and Context Mode are global plugins with machine-local activation:
the first explicit global enable applies them to current and future bound projects, and CodeGraph
stays project-scoped (ADR-0103). Context Mode uses the canonical MCP and instruction writers and
does not claim native session hooks or session continuity. A fresh install activates nothing until
the user enables it; an existing per-project RTK or Context Mode setting keeps working until a
global choice is written (ADR-0103).

CodeGraph remains requirement-backed rather than install-backed, so an existing working
`codegraph` found on `PATH` stays valid. Its index action resolves the Windows `codegraph.cmd`
launcher from the managed tools directory inside the app and CLI flow. Users do not need to switch
to PowerShell to rebuild an index.

## Config Field Types

| Type | Example | Notes |
|------|---------|-------|
| `boolean` | `{ type: "boolean", default: false }` | Rendered as a toggle |
| `string` | `{ type: "string", default: "" }` | Text input |
| `integer` | `{ type: "integer", min: 1, max: 100, default: 10 }` | Number input |
| `string_list` | `{ type: "string_list", default: [] }` | JSON array: `'["src","lib"]'` from CLI |
| `enum` | `{ type: "enum", options: [{value:"a",label:"A"}], default: "a" }` | Dropdown |

Optional `picker` (`"directory"` or `"file"`, only on `string` / `string_list`) asks the app to offer a native
chooser; the renderer never sees absolute paths, main stores project-relative paths and refuses anything
outside the project. The CLI ignores it.

Every field also needs `key`, `label` and `help`; `required: true` makes an empty value mark the plugin
as not configured. The default must match the type — `helpers/plugin-lint.sh` checks it.

## Action Outputs

| Output | Behavior | Use when |
|--------|----------|----------|
| `config` | Stdout is one JSON object of proposed config changes. Never written automatically. | Proposing smart defaults (e.g., auto-detection) |
| `json` | Stdout is one JSON object, returned verbatim. | Returning structured data |
| `log` | Stdout + stderr captured, tail returned. Exit code stored. | Running a build or refresh |

## Script Environment

Every action, hook, and status script receives:

```bash
DEVTEAM_PROJECT_ROOT       # Project root (cwd of the script)
DEVTEAM_PLUGIN_DIR         # Absolute path to the plugin directory
DEVTEAM_PLUGIN_SETTINGS    # Path to plugin-settings/<name>.json (may not exist)
DEVTEAM_PLUGIN_CONFIG      # Effective config as JSON (Stop hooks, actions, status only; not PreToolUse)
DEVTEAM_STATE_DIR          # Machine-local state directory
```

The script runs with cwd = project root.

## Hooks

Declare hooks in the manifest (`"hooks": {"pre_tool_use": "hooks/pre-tool-use.sh", "stop": "hooks/stop.sh"}`).
They run only while the plugin is enabled, dispatched by `scripts/hooks/pre-tool-use/02d-plugins.sh` and
`scripts/hooks/stop/99a-plugins.sh` — never add a per-plugin file to `scripts/hooks/`. Follow the
sub-script conventions in `CLAUDE-md/hooks.md`:

- **PreToolUse** runs on every tool call and receives the tool call JSON on stdin. Keep it cheap, never
  block: always exit 0. `DEVTEAM_PLUGIN_CONFIG` is not set on this path — read `DEVTEAM_PLUGIN_SETTINGS`
  yourself if you need config.
- **Stop** runs at session end and receives `--quiet`. Honour `DEVTEAM_NO_CHANGES=1` (set by the Stop
  dispatcher when the session changed nothing) by exiting early. A non-zero exit is reported; it never
  fails the Stop.
- Machine-local markers go through `scripts/lib/state.sh` (`state_get` / `state_set`) against
  `$DEVTEAM_STATE_DIR/state.json` — for what this machine observed. A marker describing a build output
  belongs next to that output instead (CodeGraph's index lives in `.codegraph/`, per checkout).
- Paths read from config are **untrusted**: the settings file is committed, so a cloned repository
  chooses them. Refuse absolute paths, `..` components, a leading `-` and anything resolving outside
  the project root before using one.

## MCP Server

A manifest may declare one MCP server in `mcp` (`server`, `command`, `args`, optional `env`). While the plugin is enabled, `devteam` writes the entry into the MCP config of every bound provider (`.mcp.json`, `.opencode/opencode.json`, `.codex/config.toml`) and removes it on `disable` / `unbind`; an entry the user wrote under the same name is left alone. Ownership rules and the reasoning are in ADR-0075.

## Instructions

A manifest may name one Markdown file in `instructions`. While the plugin is enabled, `devteam` writes its text into the instruction file of every bound provider (`CLAUDE.md` for Claude, `AGENTS.md` for opencode and Codex) between `<!-- devteam:plugin <name> -->` and `<!-- /devteam:plugin <name> -->`, and removes it on `disable` / `unbind`. Only the text between those markers is rewritten; the rest of the file is the project's. Agents load it on every turn, so keep it to what they must know to use the plugin. When a plugin replaces a retired one, enabling it also drops the retired plugin's key from the `## dev-team-agents` section and moves its settings file to quarantine. See ADR-0083.

## Settings File

The optional manifest `scope` is `project` (default) or `global`. RTK and Context Mode use
`global`; CodeGraph uses `project`. Global plugins appear in the desktop app's top-level Plugins
tab beside Integrations, with installation progress and persistent results.

Use `devteam plugin global list`, `show`, `install`, `enable`, `disable` and `config` to manage
global plugins without choosing a project. Their settings are locked, atomically written and
machine-local. Explicit global enablement/configuration applies to current and future bound
projects through the canonical hook, MCP and instruction writers. Global changes report projects
that could not be reconciled, including unsupported pinned runtimes. Installation remains separate
from enablement and uses the same pinned managed-tool installer.

Existing project settings are preserved; a catalog read never enables a plugin globally. An
explicit global setting takes precedence over an older project's setting. Context Mode's data
and runtime working directory remain specific to each project.

A bound project stores project-scoped plugin configuration in `.dev-team-agents/plugin-settings/<name>.json`:

```json
{ "schema": 1, "enabled": true, "config": { "key": "value" } }
```

This file is committed and shared. The CLI writes it locked and atomically. Machine-local data (binary paths, last-run markers) go in `DEVTEAM_STATE_DIR`, not here.

## Testing

Lint every manifest (the optional argument is a plugins directory, default `plugins/`):

```bash
bash helpers/plugin-lint.sh --verbose
```

Test an action:

```bash
devteam plugin run <name> <action> --json
```

Test config:

```bash
devteam plugin config get <name>
devteam plugin config set <name> <key> <value>
```

## Example: Detection Action

A `detect` action with output `config` proposes paths without saving:

```python
#!/usr/bin/env python3
import json
import os

config = {
    "targetPaths": ["src", "lib"],
    "manifestPaths": ["package.json"],
}
print(json.dumps(config))
```

Enable the plugin and seed its config from detection:

```bash
devteam plugin enable <name>        # with no settings yet, runs the `config` action and saves its answer
devteam plugin config get <name>    # see the saved values
```

## Adding a Plugin

1. Create `plugins/<name>/plugin.json` with your manifest.
2. Write action scripts in `plugins/<name>/scripts/`.
3. (Optional) Add hooks in `plugins/<name>/hooks/`.
4. Lint: `bash helpers/plugin-lint.sh`.
5. No app or CLI changes needed — the system picks it up from the manifest.

CodeGraph (`plugins/codegraph/`) is the reference implementation.
