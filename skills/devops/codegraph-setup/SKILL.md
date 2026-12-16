---
name: codegraph-setup
description: CodeGraph plugin — install, enable, wire its MCP server and build the index via devteam.
disable-model-invocation: true
---

## Skip Conditions

Do not run this setup if any of the following are true:

- The project has no source code of its own (docs-only, infrastructure-only, a data repository)
- `devteam plugin show codegraph --json` already reports `enabled: true` and its `status.summary`
  starts with `Index present`
- The user says a code graph is not wanted for this project

---

## Purpose

CodeGraph is a plugin (`plugins/codegraph/`, ADR-0019, ADR-0075). It builds a local index of the
code in `.codegraph/` and serves it to agents through its MCP server, which keeps the index current
while a session runs. Every step below goes through the `devteam` CLI. Never run
`codegraph install`: it edits `CLAUDE.md` / `AGENTS.md` and permissions, which bind owns, and it
turns telemetry on. The desktop app's **Plugins** tab does the same steps with a form.

---

## Step 1 — Install the Binary

```bash
devteam plugin show codegraph --json
```

If `ready` is `false`, run the command in the missing requirement's `install_hint`
(`devteam tools install codegraph`): it installs the pinned, sha256-verified release bundle with no
`sudo`. If that reports `skipped` or `failed`, follow `.dev-team-agents/skills/devops/tool-installers/SKILL.md`, then
check `ready` again. Do not continue until `ready` is `true`.

---

## Step 2 — Enable

```bash
devteam plugin enable codegraph --json
```

Enabling writes the committed `.dev-team-agents/plugin-settings/codegraph.json` and adds the
`codegraph` MCP server to every provider the project is bound to; the `mcp` field of the result lists
each file it changed. An entry under `problems` means a provider config already defines a
`codegraph` server of its own, or is not plain JSON. Show it to the user and leave the file as it is.

The same command writes the CodeGraph block, fenced by `<!-- devteam:plugin codegraph -->` markers,
into `CLAUDE.md` and `AGENTS.md` for the bound providers; the `instructions` field of the result lists
the files. If the project had Graphify, it also removes the `GRAPHIFY:` line from the
`## dev-team-agents` section and moves `plugin-settings/graphify.json` to quarantine (ADR-0083).

---

## Step 3 — Build the Index

```bash
devteam plugin run codegraph index --json
```

`ok: true` means `.codegraph/` holds the index. On `ok: false`, show the user `log_tail`:

| Symptom | Fix |
|---------|-----|
| Exit 3, requirement missing | Complete Step 1 |
| Exit 4, plugin disabled | Complete Step 2 |
| Indexing is slow or the index is huge | A large directory is being indexed: add it to `.gitignore`, or list a committed one under `exclude` in `codegraph.json` |

`.codegraph/` is in the bind-managed `.gitignore` block: each machine builds its own index.

---

## Step 4 — Restart the Agent Session

An MCP server is loaded when a session starts. Tell the user to restart their agent session. In
Claude Code, the first session asks once to approve the project's `codegraph` server from
`.mcp.json`; never approve it on their behalf.

---

## Step 5 — Confirm Setup

Report to the user, filling the values from `devteam plugin show codegraph --json`:

```
✅ CodeGraph is set up for this project.

  Index      : .codegraph/  (machine-local, ignored by git)
  Settings   : .dev-team-agents/plugin-settings/codegraph.json  (committed — applies to the whole team)
  MCP server : codegraph, in <files from the enable result>
  Telemetry  : off
  Status     : <status.summary>
```
