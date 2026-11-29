# Plugin MCP servers: who may write each provider's config

**Origin:** plugin MCP servers, codegraph plugin (ADR-0075) | 2026-11-29
**Tags:** plugin mcp, .mcp.json, mcp.servers, mcp_servers, DEVTEAM_PLUGIN, environment marker, devteam plugin mcp block, plugin_mcp.py, opencode.json, config.toml

> A same-named MCP entry without the `DEVTEAM_PLUGIN` marker belongs to the user: leave it alone. Only an entry the plugin marked, or the text inside the fenced Codex block, is ours to rewrite.

---

## What it is

A plugin declares one MCP server through the `mcp` field of its manifest. `scripts/lib/devteam/plugin_mcp.py` is the single writer that turns that declaration into the entry each provider reads: `.mcp.json` for Claude, `.opencode/opencode.json` under `mcp.servers` for opencode, and a fenced block in `.codex/config.toml` for Codex.

## How it works

| Provider | File | Ownership unit | Ours when |
|----------|------|----------------|-----------|
| Claude | `.mcp.json` | the `mcpServers.<name>` entry | its `env` carries `DEVTEAM_PLUGIN=<server>` |
| opencode | `.opencode/opencode.json` | the `mcp.servers.<name>` entry | its `environment` map carries `DEVTEAM_PLUGIN=<server>` |
| Codex | `.codex/config.toml` | the fenced block `# >>> devteam plugin mcp` … end fence | the definition sits inside the fence |

The writer reconciles only what it owns: it adds or replaces its own entries and removes entries it previously wrote that the plugin no longer declares.

## Gotchas

- **opencode rejects unknown keys in an MCP entry.** An ownership marker cannot be a new key such as `devteam: true`; opencode refuses the whole config. The marker lives in the entry's `environment` map instead.
- **The flat `mcp.<name>` form is deprecated.** Write `mcp.servers.<name>`. A reader that expects the flat form will not see entries the writer added.
- **A user's same-named entry is not a conflict to overwrite.** No marker means the user wrote it. The writer leaves it in place and reports the clash.
- **Codex: the fence is the only safe unit.** A `mcp_servers.<name>` definition written outside the fence in any TOML form (inline table, dotted key, quoted name) makes the write produce a duplicate table. That breaks Codex config loading. The writer must detect every form before it writes.
- **An unterminated start marker is a hand edit.** If `# >>> devteam plugin mcp` has no end fence, someone edited the file by hand. Do not rewrite it; stop and report.

## References

- `docs/development/adrs/0075-plugins-declare-mcp-servers-and-codegraph-replaces-graphify.md`
- `scripts/lib/devteam/plugin_mcp.py` — `MARKER_ENV`, `BLOCK_START`, `OPENCODE_FILE`
- `docs/wiki/store/plugin-settings-location.md` — where plugin settings live
