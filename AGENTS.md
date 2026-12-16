# AGENTS.md — dev-team-agents

## Contributor Rules

The contributor rules for this repository live in `CLAUDE.md`, the single source. It is not copied here: it is about 41 KB against Codex's 32 KiB project-doc cap, and two copies would drift.

- **Before any task**, read `CLAUDE.md` in full — the always-loaded layer of invariants and triggers — plus the `CLAUDE-md/` companion sections it links when the task touches them; load `CLAUDE-md/authoring-standards.md` in full whenever the task edits `agents/`, `skills/`, `commands/`, `templates/` or `scripts/`. Follow what you load as if it were written in this file.
- Where `CLAUDE.md` names a Claude Code tool (`AskUserQuestion`, `Task`), use your provider's equivalent from `scripts/lib/tool-map.json`.
- Never write a contributor rule in this file: add it to `CLAUDE.md`. The block below is maintained by `scripts/install-codex.sh`; change it there, never here.

<!-- dev-team-agents: codex-session-banner -->
## Codex Session Banner

When the `SessionStart` hook context contains a line exactly equal to `[DEVTEAM:SESSION_BANNER]`, reproduce the lines that follow it, up to the first blank line, **verbatim, unmodified**, as the first thing in your **first reply of the session**.

Rules:
- Do not add any text before the banner.
- Do not translate, summarize, or reformat it.
- Do not fabricate the banner when the marker is absent.
- This rule applies to normal conversation too, not only `$devteam-*` skills.

<!-- dev-team-agents: pre-compact-auto-summary -->
# Pre-compact Session Checkpoint
Whenever this session is compacted, include one concise, marked checkpoint in the native compact
summary before context is discarded. Write it in English using exactly these headings:

```markdown
<!-- devteam-session-checkpoint -->
Objective: ...
Stopped at: ...
Files involved: ...
What changed: ...
Failures and why: ...
Next step: ...
<!-- /devteam-session-checkpoint -->
```

Use only facts from the current conversation. Put decisions that affect later work under `What
changed`. Write `Not recorded` for a fact that is unavailable; never infer a failure cause, copy a
full transcript or command output, or include credentials, tokens or secret-looking values. This
checkpoint is compact context, not a request to write project files during compaction.

<!-- devteam:plugin context-mode -->
# Context Mode

Context Mode runs as this project's managed MCP server and maintains its local index in the project. Use its MCP tools when they improve retrieval or reduce repeated source reading. This plugin does not intercept tools or claim cross-session continuity.
<!-- /devteam:plugin context-mode -->

<!-- devteam:plugin rtk -->
# RTK

RTK runs only through this project's plugin hook. It may shorten Bash command output before the agent sees it. Use the plugin status to confirm availability and disable the plugin to stop rewriting immediately. This integration does not run RTK's global setup, proxy, pipelines, or Pro features.
<!-- /devteam:plugin rtk -->
