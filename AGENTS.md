# AGENTS.md — dev-team-agents

## Contributor Rules

The contributor rules for this repository live in `CLAUDE.md`, the single source. It is not copied here: a second copy would drift.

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
When this session is compacted, include one concise checkpoint in the native compact summary, in English, with exactly these markers and headings:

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

Use only facts from this conversation and write `Not recorded` for unavailable ones; never infer a failure cause. Decisions that affect later work go under `What changed`. No full transcripts or command output, no credentials, tokens or secret-looking values. This is not a request to write project files during compaction.

<!-- devteam:plugin context-mode -->
# Context Mode

This project has the Context Mode MCP server and its local index. Use its tools when they improve retrieval or save re-reading sources. It does not intercept tools or provide cross-session continuity.
<!-- /devteam:plugin context-mode -->

<!-- devteam:plugin rtk -->
# RTK

This project's RTK hook may shorten Bash output before you see it; it runs no global setup, proxy, pipelines or Pro features. Plugin status shows availability, and disabling the plugin stops rewriting immediately.
<!-- /devteam:plugin rtk -->
