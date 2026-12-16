# ADR-0083: Plugins declare an instruction block written into each provider's instruction file

**Date:** 2026-12-01
**Status:** Accepted
**Deciders:** dev-team-agents maintainers
**Applies to:** `scripts/lib/devteam/plugin_instructions.py`, `plugins/_schema/plugin.schema.json`, `plugins/codegraph/instructions.md`
**Amended by:** [ADR-0103](0103-global-plugins-use-machine-local-activation-and-reconcile-bound-projects.md) - instruction reconciliation includes globally enabled plugins for each bound project
**Amended by:** [ADR-0107](0107-plugin-install-reconciles-provider-files-of-an-already-enabled-plugin-whatever.md) - `plugin install` of an already-enabled plugin is a reconcile point

## Context

Enabling the CodeGraph plugin (ADR-0075) wrote its MCP server into every bound provider, but nothing
told the agents the index exists. The only pointer was the plugin's PreToolUse hook: one hint per
session, on the first code search, and on opencode and Codex only at the next prompt. Projects that
enabled CodeGraph had no line about it in `CLAUDE.md` or `AGENTS.md`, the files each provider loads on
every turn, while the `## dev-team-agents` section of those files still carried `GRAPHIFY: disabled`,
a key nothing has read since Graphify was retired.

ADR-0075 rejected `codegraph install` partly because it writes a section into those files. The
objection was to an upstream tool editing files it does not own, not to the files carrying plugin
guidance.

## Decision

1. **A manifest may name one Markdown file in `instructions`** (relative to the plugin directory, at
   most 2048 bytes, no `devteam:plugin` markers inside). It is loaded on every turn, so it stays short.
2. **`scripts/lib/devteam/plugin_instructions.py` is its only writer.** While the plugin is enabled, the
   text sits between `<!-- devteam:plugin <name> -->` and `<!-- /devteam:plugin <name> -->` in each bound
   provider's instruction file: `CLAUDE.md` for Claude, `AGENTS.md` for opencode and Codex (one block
   when both are bound). It runs at the same points as `plugin_mcp`: `bind`, `sync` and `plugin enable` /
   `disable` write or remove it, `unbind` removes it, and `doctor` reports a block that is missing,
   out of date, duplicated or missing its end marker.
3. **Only the fenced text is ours.** The rest of the file is the project's and is not rewritten. A marker
   counts only as a whole line outside a fenced code block. A start marker without its end marker, or a
   block that appears twice, is reported and the file is left as it is. A link is followed only when it
   stays inside the project (`CLAUDE.md -> AGENTS.md` keeps the link); a link out of it is left alone. A missing file is created
   holding only the block. Line endings are kept, the write is atomic and goes through
   `bind.require_inside`.
   Note (2026-12-15): the rule for every block devteam writes into these files is that existing bytes
   are preserved, a new block uses the file's majority line ending (LF on a tie) and ends with it, a
   created file is LF, and a UTF-8 BOM is kept and ignored when matching markers and headings.
4. **Enabling a retired plugin's replacement finishes the retirement.** For each `plugins.RETIRED` entry
   whose replacement is enabled, the retired plugin's `KEY: enabled|disabled` line is dropped from the
   `## dev-team-agents` section, the section devteam itself writes, and its settings file is moved to
   quarantine. This amends ADR-0075 § 4, which only reported the file: the project chose the
   replacement, so the old record is moved, never deleted. The key line is dropped without a copy:
   devteam wrote it, nothing reads it, and the value it recorded is still in the quarantined settings
   file, so the No-Destruction Rule loses nothing. Unbind does not do this cleanup.

## Consequences

### Positive
- Every provider, subagents included, reads the same guidance on every turn, not once per session.
- The `GRAPHIFY` key leaves the routing section without a hand edit, on the first `sync` after
  CodeGraph is enabled.

### Negative
- devteam now writes to `CLAUDE.md` / `AGENTS.md` from the CLI, files only setup and the health check
  touched before. The fence limits it to text devteam generated.
- A user who edits inside the fence loses the edit on the next `sync`, as with the Codex MCP block.

### Neutral
- The PreToolUse hint stays: it fires at the moment of a search, which the static block cannot do.
- The health check's v3→v4 routing rewrite no longer carries `GRAPHIFY` over.

## Alternatives considered

| Option | Why not |
|---|---|
| Keep the hook as the only pointer | Reaches the agent once per session, and late on opencode and Codex |
| Add a `CODEGRAPH:` key to the routing section | A key states a value; agents also need the instruction, and every plugin would grow the always-loaded routing block |
| Let setup-assistant write the text | Enabling a plugin from the CLI or the desktop app never runs setup |
