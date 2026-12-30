# Harness Architecture

How Dev Team Agents works internally: one canonical source, multiple CLI targets, shared hooks, and provider-specific adapters.

---

## Index

- [Summary](#summary)
- [Canonical Source](#canonical-source)
- [Render and Install Flow](#render-and-install-flow)
- [Provider Outputs](#provider-outputs)
- [Commands, Agents, and Skills](#commands-agents-and-skills)
- [Model Tiers and Resolution](#model-tiers-and-resolution)
- [Hooks and Shared Runtime](#hooks-and-shared-runtime)
- [Autopilot (Overnight Runs)](#autopilot-overnight-runs)
- [Coexistence and Customization](#coexistence-and-customization)
- [Why This Structure Exists](#why-this-structure-exists)
- [Related Documents](#related-documents)

---

## Summary

Dev Team Agents is a multi-provider harness. The repository does not store three independent implementations for Claude Code, opencode, and Codex. Instead, it stores one canonical source and renders provider-specific outputs at install time.

That separation is deliberate:

- Content and behavior live once in `agents/`, `commands/`, `skills/`, `templates/`, and `scripts/hooks/`.
- Provider adapters live in `scripts/lib/*.json`.
- Installers materialize only the file tree each CLI expects.
- Hooks call the same shell dispatchers regardless of provider.

---

## Canonical Source

These directories are the source of truth:

| Path | Responsibility |
|------|----------------|
| `agents/` | Role prompts and behavioral rules for agents |
| `commands/` | Command entrypoints and orchestration prompts |
| `skills/` | Shared reusable instructions |
| `templates/` | Reusable output templates |
| `scripts/hooks/` | Lifecycle hook dispatchers and helpers |
| `scripts/lib/tiers.json` | Tier-to-model mapping per provider |
| `scripts/lib/tool-map.json` | Tool-convention mapping per provider |
| `scripts/lib/command-map.json` | Command/entrypoint mapping per provider |
| `scripts/lib/commands.json` | Command metadata, including tiers |

Nothing in those source directories is meant to be duplicated per provider.

---

## Render and Install Flow

The internal flow has two phases:

1. `scripts/render-provider.sh` reads the canonical source and renders provider-specific artifacts.
2. The installer for each provider places or links those artifacts where the CLI expects them.

High-level flow:

```text
canonical source
  -> render-provider.sh
  -> provider-specific files
  -> provider installer
  -> project-local integration
```

The render step is intentionally lightweight: plain Python with the standard library only.

---

## Provider Outputs

Each provider gets a different shape, but the same intent:

| Provider | Output form |
|----------|-------------|
| Claude Code | `.claude/agents/`, `.claude/commands/devteam/`, `.claude/skills/`, `.claude/settings.json` |
| opencode | `.opencode/agents/`, `.opencode/skills/`, plugin/runtime glue |
| Codex | `.codex/agents/*.toml`, `.codex/skills/devteam-*/SKILL.md`, `.codex/hooks.json` |

Key point: the source is not rewritten manually for each CLI. The render/install layer adapts it.

---

## Commands, Agents, and Skills

The harness is split into three orchestration layers:

| Layer | Purpose |
|------|---------|
| Commands | User-facing entrypoints like `/devteam:plan` or `$devteam-plan` |
| Agents | Specialized executors such as `backend-developer` or `technical-writer` |
| Skills | Shared rules used by commands and agents |

This is why role naming works across supported CLIs: the provider-specific files are rendered from the same canonical source, so the behavior stays aligned even though the file format changes.

For Codex specifically, the project-local entrypoint is the generated skill path `$devteam-<name>` via `.codex/skills/devteam-*/SKILL.md`. That skill is orchestration only; the rendered agents in `.codex/agents/*.toml` are what enforce the provider-side model and effort policy.

---

## Model Tiers and Resolution

Commands and agents do not hardcode provider models directly as the main source of truth. They declare tiers such as `reasoning`, `backend-exec`, `frontend`, and `repetitive`.

The resolution works like this:

| Step | Result |
|------|--------|
| Command or agent declares a tier | Intent is expressed in provider-neutral form |
| `tiers.json` maps tier per provider to an ordered priority list | The renderer picks the first model the local catalog reports as available |
| Render/install applies provider conventions | The final artifact carries the right model information |

When no entry is available (or the catalog cannot be read), index 0 is used with a warning. See [docs/providers.md](providers.md#tier--model-id) for the probes and the current primary models.

This is why one behavior can map to different concrete models on Claude Code, opencode, and Codex without editing every prompt body.

### Command model selection

Every command declares a tier in `scripts/lib/commands.json`.

- On opencode and Codex, that tier resolves to a concrete model at install time.
- On Claude Code, command bodies are symlinked as-is, so tier selection only reaches the command through a `model:` key in frontmatter.
- That `model:` key is intentionally used only on `repetitive` commands such as `docs`, `pr`, `push`, `commit`, `learn`, `update`, `symlinks`, and `health-check`.

The reason is cost control. A `model:` override on a planning command would silently replace the model chosen in the current session. A low-cost override on repetitive commands can only reduce cost, not increase it unexpectedly.

---

## Hooks and Shared Runtime

Provider integration differs, but the runtime behavior converges on the same shell layer:

| Concern | Shared implementation |
|---------|-----------------------|
| Session start | `scripts/hooks/session-start.sh` |
| Pre-tool logic | `scripts/hooks/pre-tool-use/` |
| Stop/session end logic | `scripts/hooks/stop/` |
| Helper utilities | `scripts/helpers/` and `scripts/lib/` |

The important design choice is that providers call the same hook logic instead of maintaining duplicate hook implementations per CLI.

That is also why user state such as preferences, session summaries, and credentials are documented as project-local runtime data rather than provider-specific features.

---

## Autopilot (Overnight Runs)

Autopilot lets an attended session execute an approved plan while the user is away. It does not widen the unattended workflow runs of ADR-0073: it is a separate mode, described in [ADR-0089](development/adrs/0089-an-attended-session-can-run-on-autopilot-questions-are-deferred-to-a-log-and-unsafe-work-is-parked.md). The rules live in `skills/shared/autopilot/SKILL.md`; this section is the user's view.

**How a run starts.** Only the user starts one: by typing `/devteam:autopilot start`, or by typing `/devteam:sprint`, `/devteam:architect` or `/devteam:fullstack`, which continue on autopilot after you approve the plan (`--attended` opts out). `/devteam:backend`, `/devteam:frontend`, `/devteam:mobile` and `/devteam:refactor` offer it as a Run mode choice when the approved plan is large enough; the rule is in the orchestration skill's Execution Strategy Gate. Asking in plain language for autonomous work gets a question: `Prepare it now` opens the pre-flight, `Work with me here` continues attended. Neither starts a run by itself. The always-loaded routing block is versioned; `/devteam:health-check` offers to update it in existing projects.
**Forks on Autopilot: not enabled on any surface yet.** Two or more sprints can run in forks of the session, each on Autopilot, once a surface is enabled (ADR-0135). Until then the choice is asked: forks with you present, or the sprints in this session on Autopilot. `devteam autopilot surfaces --json` shows each surface's state.

**Before you leave.** A short attended pre-flight asks what the plan will predictably ask and how long the run may last, then ends on one choice: `Autopilot — local commits only`, `Autopilot — push the run branch`, `Autopilot — push the run branch and open a draft PR`, or `Run attended`. That choice is the authorization: the run records what you picked, and `start` refuses any authorization you did not choose. Typing `/devteam:autopilot start` arms a run with no authorization. You set these yourself:

| Check | What to set |
|---|---|
| Claude Code permission mode | `acceptEdits` or `auto`. In `default` every prompt is denied and parked |
| Test, lint and build commands | Allowed, so the run can verify its work |
| Codex hooks | Trusted in `/hooks`, and the approval policy set to `never` |
| opencode permission config | Allows the plan's edits and commands. A stopped turn continues only through the plugin's re-prompt; without it the run waits, active, until you are back (degraded mode, see [Providers](providers.md)) |
| Machine | Kept awake for the whole budget (and Docker up when the plan needs containers) |
| Remote, before choosing a push | Branch protection on the base branch, force-pushes refused, and a token scoped to the repository. The pre-flight recommends them and does not check them |

**Questions and approval prompts.** A question the project's documents answer is answered from them and logged. A reversible choice takes the recommended option in a commit of its own, logged with its confidence and how to revert it. Anything risky is parked: that step and the steps that depend on it wait, and independent work continues. Approval prompts are denied and logged, never approved.

**What a run never does.** It never merges into your base branch, deploys, publishes or releases. It pushes its own branch or opens a draft PR only when your choice granted that, and only through `devteam autopilot push` and `devteam autopilot draft-pr`; a sprint merges its task branches into its own integration branch through `devteam autopilot merge`. With several sprints, each sprint's branch is pushed and gets its own draft PR. During a run, any other shell command or MCP tool that mentions push, merge, publish, deploy, release or upload is denied and parked, even a harmless one. That guard is best-effort: it stops an injected or mistaken command, not an agent that gets round it with a script or a file it wrote under your account. The server-side protections in the table above are what keep your base branch safe.

**While it runs.** The session says when the run works until and on which branch. To stop it, review it or change something, write any message in the session. That pauses the run and shows the options as questions you answer by choosing one.

**When it pauses or ends.** A paused run asks once per pause, and again when you mention the run. A run that ended with decisions to review asks what to do next: review the decisions, continue the remaining steps, open a pull request, or do nothing now. A run the `Stop` hook ends (its time is up, it reached its hard maximum, or it stalled) gets one closing turn: the agent writes the report and asks the same question, with the reason in plain words. A run with an `orchestration_id` asks none of these questions: its root session reports. The reports and the questions name no command. The typed commands (`/devteam:autopilot review`, `stop`, `resume`) still work and stay in the reference tables.

**In the morning.** The run ends with a report (`devteam autopilot report`) and a notification (`autopilot.finished`, see [Notifications](notifications.md)). `/devteam:autopilot review` walks the decisions one by one so you can accept, change or revert each.

**Limits.** On Codex without a question tool, the options appear as a numbered list, and resuming needs the typed `$devteam-autopilot resume`. On opencode, the closing turn is not yet confirmed in a live session. With the session closed, only the notification fires, and nothing opens the question by itself. Asking for the run's status later (`/devteam:autopilot`) offers the review.

**Where the log lives.** The run record and decisions log are machine-local (`autopilot-runs/` in the project's machine folder of the store) and are written only through `devteam autopilot`. They are not part of project memory and are not synchronised between machines.

---

## Coexistence and Customization

Dev Team Agents is a base layer. Your project's own conventions always take precedence: `CLAUDE.md` -> `AGENTS.md` -> `.agents/<agent-name>.md`. If your project says use tabs, agents use tabs.

Do not modify files inside `.dev-team-agents/` directly. They are managed install artifacts and can be overwritten on update. Override behavior at the project level instead:

```bash
.agents/backend-developer.md         # per-agent override
CLAUDE.md                            # project-wide rules for all agents
docs/development/code-standards.md   # code standards used by reviewers
```

---

## Why This Structure Exists

This structure solves four problems:

- Consistency: behavior changes once, not three times.
- Portability: a new provider mostly needs adapter metadata and an installer.
- Auditability: model policy, hook policy, and command routing are centralized.
- Maintenance cost: fixes land in the canonical source instead of drifting across multiple copies.

In practice, Dev Team Agents is less a prompt pack and more a translation layer between one authored system and several execution surfaces.

---

## Related Documents

- [README](../README.md)
- [Provider Notes](providers.md)
- [Agent Reference](agents.md)
- [User Preferences](user-preferences.md)
- [Credentials Reference](credentials.local.md)
