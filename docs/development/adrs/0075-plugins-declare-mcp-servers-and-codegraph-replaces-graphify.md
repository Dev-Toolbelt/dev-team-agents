# ADR-0075: Plugins declare MCP servers and CodeGraph replaces Graphify

**Date:** 2026-11-29
**Status:** Accepted
**Deciders:** dev-team-agents maintainers
**Applies to:** `scripts/lib/devteam/plugin_mcp.py`, `plugins/_schema/plugin.schema.json`, `plugins/codegraph/**`
**Amended by:** [ADR-0103](0103-global-plugins-use-machine-local-activation-and-reconcile-bound-projects.md) - MCP reconciliation includes globally enabled plugins for each bound project
**Amended by:** [ADR-0107](0107-plugin-install-reconciles-provider-files-of-an-already-enabled-plugin-whatever.md) - `plugin install` of an already-enabled plugin is a reconcile point

## Context

Graphify was the harness's code-structure layer (the **Mechanical** memory layer in
`skills/shared/project-context/SKILL.md` § Memory Layers). It builds a static `graphify-out/graph.json`
plus a `GRAPH_REPORT.md`, rebuilt by hand or by an opt-in Stop hook, and agents reach it through one
PreToolUse hint per session that says "read those two files first". Three problems followed from that
shape:

- The graph goes stale between rebuilds, and the agent cannot tell.
- Reading it means loading a large file into context, the cost the layer exists to avoid.
- The hint is a Claude hook; opencode and Codex sessions get nothing.

[CodeGraph](https://github.com/colbymchenry/codegraph) (MIT) covers the same layer differently: a
tree-sitter index in a local SQLite file (`.codegraph/codegraph.db`), kept current by a file watcher
while its MCP server runs, and queried through MCP tools (`codegraph_explore` by default) or the
`codegraph explore` CLI. It needs no LLM key, ships self-contained bundles with sha256 sums for six
platforms, and supports roughly fifty languages against Graphify's three that our setup skill
accepted.

Keeping both would put two concurrent indexes in one memory layer, which § Memory Layers forbids
("one finding lands in one layer").

ADR-0019 made plugins manifest-declared, but a manifest could only declare actions, a status script
and hooks. An MCP server had no place in it, and CodeGraph's own `codegraph install` is not an
option: it writes a section into `CLAUDE.md` / `AGENTS.md`, adds permissions, and turns telemetry on
unless asked otherwise. Those files are bind's to manage.

## Decision

### 1. A manifest may declare one MCP server

`plugin.json` gains an optional `mcp` object:

```json
"mcp": {
  "server": "codegraph",
  "command": "codegraph",
  "args": ["serve", "--mcp", "--no-telemetry"],
  "env": { "CODEGRAPH_TELEMETRY": "0" }
}
```

The CLI and the app still name no plugin. The `PluginView` gains an additive `mcp_server` field
(ADR-0014: additive is free).

### 2. `plugin_mcp` reconciles the entries on every provider

`scripts/lib/devteam/plugin_mcp.py` is the one writer. For each provider in `ALL_PROVIDERS` that the
project is bound to, it makes the provider's MCP config hold exactly the servers of the **enabled**
plugins:

| Provider | File | Entry |
|---|---|---|
| `claude` | `.mcp.json` | `mcpServers.<server>` = `{type: "stdio", command, args, env}` |
| `opencode` | `.opencode/opencode.json` | `mcp.servers.<server>` = `{type: "local", command: [command, ...args], environment, codemode: false}` |
| `codex` | `.codex/config.toml` | `[mcp_servers.<server>]` inside a `# >>> devteam plugin mcp` … `# <<< devteam plugin mcp` block |

It runs after the delegated installers in `bind` and `sync`, on `devteam plugin enable` / `disable`,
and in reverse on `unbind`. `doctor` reports a missing entry.

Ownership follows the No-Destruction Rule:

- In JSON, an entry is ours when its environment carries `DEVTEAM_PLUGIN=<server>`. opencode's schema
  rejects unknown keys, so the marker lives in the environment map, the one free-form object both
  schemas allow. A same-named entry without it is the user's, whatever its command (CodeGraph's own
  installer writes one): it is reported, never rewritten or removed, and `doctor` says it blocks ours.
- In TOML, only the fenced block is ours. A definition of `mcp_servers.<server>` outside it, in any
  TOML form, wins, and the server is skipped with a warning. A start marker without its end marker is
  a hand edit: the file is reported and left as it is.
- A file that is not plain JSON (JSONC), or a `config.toml` that is not valid TOML, is reported and
  never rewritten. A file with no block of ours and nothing to add is not rewritten at all.
- Only the entry changes; every other key in the file is kept, in its order.

This is not a bind guarantee that only Claude gets: the same module writes all three files, so the
delegated providers cannot drift from Claude (the ADR-0022 lesson).

### 3. CodeGraph is a plugin, installed as a pinned bundle

`plugins/codegraph/` declares the server above, an `index` action
(`codegraph init` the first time, `codegraph index` after) and a status script. Telemetry is off in
two independent ways (`--no-telemetry` and `CODEGRAPH_TELEMETRY=0`), so a team member's global
setting cannot turn it on for the project. `.codegraph/` goes in the bind-managed `.gitignore`
block: the index is machine-built and regenerable.

`tool-pins.json` gains a `bundle` kind. CodeGraph's release archives hold a whole runtime
(`bin/codegraph` plus a bundled Node), so the one-executable `binary` kind cannot install it. A
`bundle` is verified against its sha256 before anything is written, extracted under the tools home
(`<tools-home>/<name>/<version>/`) with every member checked to stay inside that directory (no
absolute paths, no `..`, no links that leave it), and its declared executable is linked into the
bin directory the same way a Python tool's is. ADR-0060's other rules (no `sudo`, no system package
manager, `DEVTEAM_SKIP_TOOLS=1`) apply unchanged.

### 4. Graphify is removed now, without the deprecation minor

This is a deliberate exception to the Immutability Contract's "one minor version with a warning"
rule, decided by the maintainer: a deprecation minor would ship two plugins for one memory layer, and
the replacement covers every case the old one did. The exception is bounded:

- **No user file is deleted.** `plugin-settings/graphify.json`, `user-data/graphify.json` and
  `graphify-out/` stay where they are. The gitignore lines and the `PROJECT_OWNED_RECORDS` entry that
  protect them stay too, so nothing becomes committable by accident.
- `bind`, `sync` and `doctor` report a settings file whose plugin no longer exists, naming the
  replacement when the core knows one (`plugins.RETIRED`), and the plugin hook dispatchers skip it.
  Amended by ADR-0083: once the replacement is enabled, the settings file is moved to quarantine
  (still never deleted) and the retired key leaves the `## dev-team-agents` section.
- The CHANGELOG records the removal as a breaking change.
- **The major bump is waived too, by the same decision.** `CLAUDE-md/versioning.md` calls a release
  that removes a skill major; this one ships as a minor. Nothing a project holds is deleted or
  rewritten, no command or `--json` field is removed, and what the project loses (the Graphify hint
  and its rebuild) is reported on the first `bind` or `sync` with the one command that replaces it.
  A major would tell every user to read release notes for a change most of them never enabled.

## Consequences

### Positive
- Agents query the code graph instead of reading it, and the index stays current without a rebuild.
- All three providers get the graph, through one writer.
- Any later plugin with an MCP server needs only a manifest field.

### Negative
- A project that relied on the committed `graphify-out/` (reading the graph in a PR, outside an
  agent) loses that.
- Subagents do not see an MCP server's own instructions, so the routing text has to point them at
  the `codegraph explore` CLI.
- The bundle is ~60 MB per platform, against a few MB for the other pinned tools.

### Neutral
- Claude Code asks the user once to approve a project-scoped server from `.mcp.json`; the harness
  does not pre-approve it (`enableAllProjectMcpServers` would widen what any committed `.mcp.json`
  may start).

## Alternatives Considered

| Alternative | Why rejected |
|-------------|-------------|
| Keep both plugins | Two indexes in one memory layer, two hooks, two refresh paths |
| Deprecate Graphify for one minor first | Maintainer's call: ships the duplicate layer for a release with no case only Graphify covers |
| Run `codegraph install` from the plugin | Writes `CLAUDE.md`/`AGENTS.md` and permissions bind owns, and enables telemetry |
| Install from npm (`@colbymchenry/codegraph`) | Needs Node on the machine; the release bundle is self-contained and digest-pinned |
| Per-provider wiring inside each installer script | Three copies of one rule; the drift ADR-0022 recorded |
