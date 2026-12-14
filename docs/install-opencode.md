# Installing dev-team-agents for opencode

The same agent team, skills, and slash commands run in opencode with the same model-tier rigour. The Claude slim installer intentionally **does not** bundle the opencode plumbing — you bootstrap it on demand.

## Install

From your **project root**, run:

```bash
bash <(curl -sSL https://raw.githubusercontent.com/Dev-Toolbelt/dev-team-agents/main/scripts/install-provider.sh) opencode
```

This downloads the latest source, renders the 18 agents into `.opencode/agents/`, symlinks skills into `.opencode/skills/dev-team-agents/`, copies the hook adapter plugin to `.opencode/plugins/dev-team-agents.ts`, materialises the hook dispatchers at `.dev-team-agents/scripts/hooks/`, and deep-merges 22 `/devteam:<name>` command keys into `.opencode/opencode.json`.

## After install

Restart opencode. Type:

```
/devteam:plan do a plan
```

The UX is identical to Claude Code — same slash commands, same delegation flow.

## Agent rendering and permissions

opencode agents render with `mode: all`, which means they run in your primary session rather than as isolated subtasks. This allows agents to ask questions using `AskUserQuestion` and to be visible in the agent switcher. Permissions are automatically wired with a canonical set: `task: allow` (for spawning commands), `question: allow` (for interactive prompts), and `bash: ask` (for shell commands). These permissions are not derived from agent frontmatter — the installer writes them globally once (see ADR-0033).

## Working from a local clone

Skip the curl-pipe and point directly at the repo:

```bash
bash <path-to-dev-team-agents>/scripts/install-opencode.sh --source <path-to-dev-team-agents>
```

## Update

```bash
bash <(curl -sSL https://raw.githubusercontent.com/Dev-Toolbelt/dev-team-agents/main/scripts/install-provider.sh) opencode
```

## Troubleshooting

- **`install-opencode.sh: ERROR: source missing cross-CLI plumbing`** — you tried to run `install-opencode.sh` from a slim Claude install that doesn't bundle it. Use the curl-pipe above instead.
- **`command not found: jq`** — install jq (`brew install jq`, `apt install jq`, or `choco install jq`). The installer needs it to merge `opencode.json`.
- **Commands aren't appearing in the TUI** — quit and restart opencode. Config is loaded at startup; the running session keeps the old config.
- **`install-opencode: ERROR: a workflow is running in <project>`** (exit 4) — a workflow run (`devteam workflow run`, or the desktop app's *New project*) is going in this project, and an install under it would fail the step in progress. Nothing was changed. Wait for the run to finish, or stop it, and run the installer again; `--dry-run` is refused the same way.
- **`install-opencode: ERROR: these paths already exist and were not created by dev-team-agents`** (exit 4) — the project has its own file at a path the installer writes (for example `.opencode/agents/code-reviewer.md`). Nothing was written. Rename or move it and re-run, or re-run with `--adopt` to move it into `.dev-team-agents/quarantine/` and install over it. Files the project owns under any other name are never touched.
- **Hooks aren't firing** — verify `.dev-team-agents/scripts/hooks/` contains `stop.sh`, `pre-tool-use.sh`, `session-start.sh`, `pre-compact.sh`. Missing files mean the opencode plugin can't invoke the dispatchers. Re-run the install curl-pipe to restore them.

## Model tier → id map

Each tier has an ordered priority list in `scripts/lib/tiers.json`; the renderer writes the first model the local `opencode models` catalog reports as available. The table shows index 0 (the primary).

| tier | opencode model id (primary) | effort |
|------|------------------------------|--------|
| reasoning | `opencode/deepseek-v4.1-flash-free` | `high` |
| backend-exec | `opencode/hy4-flash-free` | `default` |
| frontend | `opencode/hy4-flash-free` | `default` |
| repetitive | `opencode/hy4-flash-free` | `low` |

> If the catalog cannot be read or no listed model is available, the primary is used with a warning. Set `DEVTEAM_MODEL_AVAILABILITY=off` to skip probing. Re-run the install to re-evaluate the list.
> Full reference: [docs/providers.md](../docs/providers.md)
