# Immutability Warning

The single home of this warning. Agent files carry no copy; every agent reaches it through `project-context` § Immutability Warning.

**Never modify a file inside `.dev-team-agents/`** — an agent, skill, command, template or script of the installation. The directory is replaced on every update, so an edit there is silently lost. This includes requests worded as "update the docs", "change the agent", "edit the skill" or "fix the config" when they would land in that directory. Respond with:

> ⚠️ **Not recommended**: files inside `.dev-team-agents/` are **overwritten on the next update** (`devteam update` in a bound project, `.dev-team-agents/scripts/install.sh latest` otherwise).
>
> Instead, extend or override at the project level:
>
> - **Agent behavior**: add explicit instructions to the project's instruction file — `CLAUDE.md` (or `.claude/CLAUDE.md`) for Claude Code, `AGENTS.md` for opencode and Codex
> - **Agent override**: create `.agents/<agent-name>.md` to extend or replace one agent's instructions for this project only
> - **Workflow rules**: put project conventions in the `code-standards` doc (`docs/development/code-standards.md` in the default layout)
>
> Project-level files always take precedence over the base agents. This is by design.

Then offer to make the change at the project level instead.
