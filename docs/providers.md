# Providers — Multi-CLI Port

`dev-team-agents` is portable across AI coding CLIs. The canonical source — `agents/`, `commands/`, `skills/`, `scripts/hooks/` — is provider-agnostic and lives in this repo. A pair of lightweight adapters per provider (a renderer + an install script) emit the provider-specific file tree into each target project.

Supported providers:

| Provider | CLI | Install script | Agent file form | Command invocation | Hook binding |
| --- | --- | --- | --- | --- | --- |
| **claude** | Claude Code | `scripts/install.sh` (existing) | `agents/*.md` symlinked to `.claude/agents/dev-team/` | `/devteam:<name>` (subdir-derived) | `.claude/settings.json` (existing) |
| **opencode** | opencode 1.18.29+ or 2.3.0+ (TUI/CLI) | `scripts/install-opencode.sh` | `.opencode/agents/<name>.md` (`mode: all`; `orchestrator` is `mode: primary`) | `/devteam:<name>` (inline in `.opencode/opencode.json` `command` object — NOT file-based, see note below) | `.opencode/plugins/dev-team-agents.ts` → `scripts/hooks/*.sh` |
| **codex** | OpenAI Codex CLI | `scripts/install-codex.sh` | `.codex/agents/<name>.toml` | `$devteam-<name>` | `.codex/hooks.json` → `scripts/hooks/*.sh` |

### opencode versions

The opencode plugin supports opencode **1.18.29 or later** on the 1.x line and **2.3.0 or later** on the 2.x line. Older 1.x versions are not supported or tested; upstream documents the object form from 1.18.29. Both lines load one file, `.opencode/plugins/dev-team-agents.ts`, which exports one default object. opencode 1.x calls its `server()` function. opencode 2.x calls its `setup()` function, which translates the 2.x hooks into the 1.x calls. The same bash hook scripts run on both lines, with the limits below. The decision is in [ADR-0129](development/adrs/0129-one-opencode-plugin-file-serves-1x-and-2x-through-one-default-export.md).

**Git Bash on Windows.** The opencode plugin and the Codex hook commands run the shell scripts through the absolute `Git\bin\bash.exe` when Git Bash is found. Install Git for Windows. If it is not found, the Codex installer warns and writes a bare `bash` into the hook command, which can resolve to the WSL launcher. opencode warns once (in the log, and on 1.x also on stderr and in a toast), has the agent tell you, and runs without devteam hooks. A Windows project already bound for Codex must run `devteam sync` to pick up the absolute path. `devteam doctor` does not report a stale command. See [ADR-0026](development/adrs/0026-on-windows-shell-scripts-run-only-under-an-absolute-git-bash-with-a-resolved-python.md).

| Plugin role | opencode 1.x (1.18.29+) | opencode 2.x (2.3.0+) |
|---|---|---|
| Export | `server()` on the default export | `setup(ctx)` on the default export |
| Prompt text (review, request and issue detection) | `chat.message` | `session` hook `prompt` |
| Text added to the system context | `experimental.chat.system.transform` | `session` hook `context` |
| Before a tool call | `tool.execute.before`: `bash`, `task`, `filePath` | `tool` hook `execute.before`: `shell`, `subagent`, `path` |
| After a tool call | `tool.execute.after` | `tool` hook `execute.after` |
| Compaction | `experimental.session.compacting` | `session` hook `compaction` |
| Turn ended (Stop) | event `session.idle` | `session` hook `experimental.idle` (2.3.0+) |
| Approval decision | `permission.ask` | `permission` hook `evaluate`, acted on only when it asks |
| Session renamed | event `session.updated` | event `session.renamed` |
| Compaction ended | event `session.compacted` | event `session.compaction.ended` |
| Approval asked | event `permission.asked` | event `permission.asked`, with `action` and `resources` |

**Windows:** the plugin runs the hook scripts only under Git Bash, so opencode there needs Git for Windows. Without it the devteam hooks and guards are off and the user is told (ADR-0026). Not checked on a real Windows host.

**Known limits on 2.x:**

- In the TUI, a config slash command reaches the prompt hook already expanded. Review-command and request detection miss `/devteam:*` there. `opencode run "/devteam:..."` passes the text as typed, so detection works.
- A subagent runs in the background. Its report reaches the post-tool-use hook when the child session goes idle, not at launch.
- Stop is held back while a subagent or Code Mode job of the session is still running.
- On 2.x the `todowrite` tool is off by default, so the task board gets no todo list unless the user turns it on (`experimental.todo: true` in the opencode config, or `OPENCODE_FLAGS=todo`). The reviewer read this in the 2.5.1 binary. It was not tested live.
- 2.x has no log API. Plugin warnings go to the server's stderr.
- 2.0 to 2.2 load the plugin, but a successful turn runs no Stop.
- With opencode's experimental `full_codemode` on (off by default), a script can write files through `Bun.write` without a tool call, so the file guards do not see it.
- On 2.x, `setup` rejects when the `execute.before` hook cannot be registered. The plugin fails to load and opencode reports it, and no devteam guard runs in that session. A failed `permission.evaluate` registration only logs a warning.
- `devteam doctor` does not check the opencode version, so an unsupported version is not detected.

**Verified live on opencode 2.5.1:** plugin load, the language line, session start once, a guard refusal of an edit, the shell post-tool-use hook with its exit code, the subagent report at child idle, and Stop after a failed turn. Two more were checked with stub hook scripts: text a compaction hook prints reaches the compaction request's system prompt, and a deny from the autopilot permission hook on a call whose rule asks blocks that call (`Permission denied: shell`). The `permission.bash` rules devteam writes into `opencode.json` also apply to 2.x's `shell` tool. The real `pre-compact.sh` prints nothing for opencode, so the compaction path carries no devteam text in a live run.

**Verified live on opencode 1.18.29:** plugin load through `server()`, the language line, session start and the prompt hook, the shell post-tool-use hook with `exit_code: 0`, a guard refusal that blocked a write to an existing file, a pre-tool-use dispatcher timeout that refused the call, the subagent report with its session id, model and token usage, and Stop for the root and the child session.

**Not verified live on 1.x:** autopilot continuation, `permission.asked` / `permission.ask`, interrupted turns, compaction, slash commands typed in the TUI, and MCP tool names. No other 1.x version was run.

**Not verified live on 2.x:** autopilot continuation, the `permission.asked` notice, interrupted turns, MCP tool names, and Code Mode. No version other than 1.18.29 and 2.5.1 was run.

The slash-command UX is preserved across providers where possible:

```
Claude    :  /devteam:plan do a plan
opencode  :  /devteam:plan do a plan
Codex     :  $devteam-plan do a plan
```

Codex does not preserve the `/devteam:<name>` slash namespace. The harness therefore standardizes on project-local skills named `$devteam-<name>`, which map one-to-one with the canonical commands and carry the same command body — including `$ARGUMENTS`, plan gate, and delegation to the same subagents.

---

## Tier → model id

Every agent and command declares one of four tiers. Each tier maps to an **ordered model priority list** per provider in `scripts/lib/tiers.json`. The table below shows index 0 (the primary model); the full fallback chain lives in the file.

| tier | role | claude (primary) | opencode (primary) | codex (primary) |
| --- | --- | --- | --- | --- |
| `reasoning` | architecture, planning, big refactors (Plan Mode) | `opus` (effort: none) | `opencode/deepseek-v4.1-flash-free` (effort: high) | `openai/gpt-6.2-sol` (effort: high) |
| `backend-exec` | backend implementation, review, database, devops, qa, mobile, backend tests (Build Mode) | `sonnet` (effort: none) | `opencode/hy4-flash-free` (effort: default) | `openai/gpt-6.3-astra` (effort: medium) |
| `frontend` | frontend implementation, review, design, frontend tests (Build Mode) | `sonnet` (effort: none) | `opencode/hy4-flash-free` (effort: default) | `openai/gpt-6.3-astra` (effort: medium) |
| `repetitive` | docs, changelogs, release notes, high-volume low-judgment | `haiku` (effort: low) | `opencode/hy4-flash-free` (effort: default) | `openai/gpt-6-luna` (effort: low) |

`resolve_model()` walks the list and picks the **first model the provider's local catalog reports as available**. A single string stays valid and means a one-item list.

| provider | Availability probe | Note |
| --- | --- | --- |
| `opencode` | `opencode models` | Compares full ids (`provider/model`). |
| `codex` | `codex debug models` | Compares `models[].slug`; the `openai/` prefix is stripped. |
| `claude` | known aliases only | No local catalog exists; `opus`, `sonnet` and `haiku` are treated as available. |

"Available" means *listed by the provider's local catalog*, not authenticated or within quota. When the probe fails or no entry matches, the renderer uses index 0 and emits a warning (fail-open), so an offline or partially configured machine still installs. `DEVTEAM_MODEL_AVAILABILITY=off` disables probing. Runtime fallback on a failed request remains the provider's own concern (on opencode, `opencode-runtime-fallback`). Re-running install/sync re-evaluates the lists; the chosen id is written into the rendered agent and command artifacts.

Claude Code **does** support a per-subagent `effort:` key (`low` … `max`) — an earlier revision of this document claimed it had no effort concept, which was wrong. It is applied sparingly, because the key overrides the session's effort level and setting it everywhere would silently undo a user who lowered effort deliberately.

Two levels resolve it, most specific first:

| Source | Key | Today |
|---|---|---|
| `agent_effort` | agent name → provider | `low` on `backend-test-specialist`, `frontend-test-specialist`, `database-specialist`, `devops-specialist`, `qa-specialist` — on claude and codex |
| `effort` | tier → provider | `low` on `repetitive` for claude and codex (`default` on opencode); the other three tiers set none for claude |

A provider omitted from an `agent_effort` entry falls back to its tier level, so the map can be rolled out one provider at a time.

The per-agent level exists because effort tracks how much a role needs to *reason*, which does not always follow the tier that picks its model: the five agents above carry detailed instructions and work largely to spec, so the extra exploration a higher level buys does not pay for itself. Concretely, `qa-specialist` renders `model_reasoning_effort = "low"` on Codex, against its tier default of `medium`. opencode has no override: it fails a turn whose `variant` the model does not offer, and `opencode/hy4-flash-free` offers only `none` and `high`.

`security-specialist` is deliberately excluded and keeps its `reasoning` tier level — `high` on both opencode and Codex. See the note in `tiers.json` for why.

The `claude` column holds **aliases**, not pinned model ids: Claude Code resolves `opus` / `sonnet` / `haiku` to the current model of that family, so the column does not go stale when a new model ships. It previously held pinned ids (`claude-opus-4-7`, `claude-sonnet-4-6`) and had drifted a generation behind. As of 2026-11-03 the aliases resolve to Claude Opus 5.5 ($4/$20 per MTok), Claude Sonnet 5.5 ($2/$10) and Claude Haiku 5.5 ($0.10/$0.50 up to 100K-token prompts), all with a 1M context window (Claude Haiku 4.5, the previous haiku, had 200K).

**`tier:` is the single source of truth.** `scripts/lib/tiers.json` maps it to a model priority list per provider. Agents also carry a `model:` frontmatter key, but it is a *checked mirror* of `tiers.json[<tier>].claude[0]` (index 0), not an independent value — see the claude row below for why it has to exist. To change a model, edit `tiers.json` and update the mirror; `helpers/agent-lint.sh` fails on any divergence between the two copies (`tiers.json[].claude[0]` and `model:`).

How the resolved id reaches the CLI differs by provider:

- **opencode / codex agents** — the id (and the `effort` value, where the provider has one) is written into the rendered agent file by the renderer: `model:` / `variant:` in the opencode frontmatter, `model = ` / `model_reasoning_effort = ` in the Codex TOML.
- **codex command skills** — the generated command skills under `.codex/skills/devteam-*/SKILL.md` are orchestration only. They do **not** carry runtime model or reasoning configuration; those settings apply only to the spawned custom agents in `.codex/agents/*.toml`.
- **claude** — the render is the identity case: `agents/*.md` is emitted byte-identical to source, and `install.sh` symlinks `agents/` into `.claude/agents/dev-team/` rather than rendering into it. Nothing can be injected at install time, so the model has to already be in the source file — hence the `model:` key. Claude Code reads it and runs the subagent on that model; without it, every subagent would silently fall back to the session's default model and the whole tier system would be inert on Claude Code, which is what happened before this was wired up.

### Which model actually ran

Agents print no run banner (ADR-0113). The model a spawned agent ran on is recorded in its trace span (ADR-0041): the Claude hook payload's `agent_model`, the Codex rollout, or the opencode transcript usage. Read it in the app or with `devteam trace`; the tier comes from the agent's `tier:` frontmatter.

**Frontmatter states configured intent, not what the runtime chose.** On Claude Code the frontmatter `model:` is only the third source consulted, and two things can override it:

1. `CLAUDE_CODE_SUBAGENT_MODEL` — an environment variable set to an alias or model id wins over the frontmatter for every subagent.
2. A per-invocation `model` parameter passed when the subagent is spawned.

There is also a silent-fallback case: if the org restricts models via an `availableModels` allowlist, Claude Code **skips** an excluded value and runs the subagent on the inherited model instead, with no error. If the trace disagrees with `tiers.json`, check the environment variable and the allowlist first.

---

## Visual preview capability

The layout preview gate ([ADR-0096](development/adrs/0096-layout-changes-are-previewed-before-implementation-through-a-runtime-capability.md)) picks its preview surface at run time from the tools the model has. The table lists what each provider offers.

| Provider | Preview surface | Present when | Source |
|---|---|---|---|
| claude | `Artifact` tool, private Artifact page | the account exposes the Artifact tool | Claude Code tool list |
| codex | built-in `image_gen`, mockup image | the bundled `imagegen` skill's default mode, no API key | [skills.sh/openai/codex/imagegen](https://skills.sh/openai/codex/imagegen); [third-party write-up](https://codex.danielvaughan.com/2026/04/27/codex-cli-image-generation-gpt-image-2-visual-development-workflows/) (not an official OpenAI changelog) |
| opencode | `generate_image` (experimental), mockup image | only when a connected provider has an image model | [opencode.ai/docs/tools](https://opencode.ai/docs/tools) |
| all | local HTML preview: a self-contained file (no scripts, no external URLs) drafted in `.devteam-tmp/layout-preview/` and copied to `docs/design/previews/<slug>.html` only on approval (development layout), opened in a local browser | a browser the user can see can be opened on this machine (a headless driver does not count); nothing leaves the machine | ADR-0096; [`interaction-patterns`](../skills/shared/interaction-patterns/SKILL.md) § Layout Preview Gate |

The surfaces are tried in this order: the `Artifact` tool, then an image tool, then the local HTML preview. The normal flow runs only when none of them is possible, for example when no browser can be opened. The harness's default opencode tier models are text models, so on opencode the local HTML preview is the usual result.

Checked 2026-12-05. The gate reads the live tool list on each run, so a stale row changes only which surface is picked. The rule and its surfaces live in [`skills/shared/interaction-patterns/SKILL.md`](../skills/shared/interaction-patterns/SKILL.md) § Layout Preview Gate.

---

## Remembered environment approvals

`/devteam:up` and `/devteam:down` remember an answer only when the PostToolUse hook can tie it to the user. Claude Code is read from `AskUserQuestion` and Codex from `request_user_input`; an answer from a sub-agent stores nothing, and Codex Desktop's asynchronous question is not captured when it returns before the answer. opencode is read from its `question` tool through the plugin, which must state that the session has no parent (`parent_known`), so an older plugin's answers are not stored. Where nothing is captured, every run asks. The rules are in the [catalog contract](specs/local-environment-catalog-contract.md) § The capture hook.

---

## Native sprint conversations

The sprint graph is shared by all providers. An unattended Codex run additionally uses durable
orchestration records and requires a host that exposes conversation creation, metadata, messaging
and waiting tools; Codex Desktop can expose these while Codex CLI does not necessarily do so. It
discovers those capabilities before starting. A subagent or a linked worktree is not reported as a
fork.

Forks on Autopilot (ADR-0135) are implemented and ship disabled on every surface, so no fork runs on Autopilot yet and the choice is asked. A surface is enabled only by a code change after its live probe passed with the user; `devteam autopilot surfaces --json` shows the state. The Codex CLI cannot fork a sprint. The Codex unattended orchestration (`references/unattended-codex.md`) is a separate route, and it stays Codex-only. An attended orchestrated request works on every provider and forks the session where the surface can: each sprint runs in a fork titled `Sprint <n>: <sprint name>`. Claude Desktop, the Claude CLI and opencode have been observed forking, titling and answering a fork. Codex Desktop is proven only for creating a fork, and the Codex CLI cannot run a sprint in a fork because its sandbox blocks the commit. A fork that cannot be made is reported, and the user chooses how to continue. After a confirmed merge the parent archives that fork session, unless it shares a worktree with another session, and keeps its conversation. The default `sprint_execution_strategy` is `native-forks`: a request that selects two or more sprints uses one fork per sprint on every provider that can create them, and a single sprint runs in the session unless `--orchestrate` asks for a fork. Until forks can run on Autopilot, such a request asks once before it forks. `worktree` keeps the previous `--all` behavior. The preference never starts an unattended run or authorizes a merge. Unattended runs remain Codex-only. The procedure and per-provider operations are in [sprint-orchestration](../skills/shared/sprint-orchestration/SKILL.md) and its `references/fork-providers.md`.

In an unattended Codex run, identity is established through provider events and native conversation
metadata, never from an agent-authored parent/session ID. A queued fork is reconciled before another
is created. Worktree bootstrap checks the actual checkout because native forks can start detached
from a branch. That run's bounded consent admits only its registered children; ordinary Autopilot
runs retain their existing session ownership and base-branch restrictions.

Sidebar grouping and named conversations use host tools when available. Native task lists are
projections of the run's state: a surface with only one active task cannot accurately display
several concurrent sprint rows. Quiet mode changes chat output, not monitoring or quality gates.
The canonical procedure is [sprint-orchestration](../skills/shared/sprint-orchestration/SKILL.md).

## How the port works — single source, plural adapters

```
                  ┌──────────────────────────────────────────────────┐
                  │  Source of truth (this repo, versioned)         │
                  │                                                  │
                  │  agents/*.md           — agent body + tier:      │
                  │  commands/*.md         — command body            │
                  │  skills/**/SKILL.md    — body, agentskills.io    │
                  │  scripts/hooks/*.sh    — hook dispatchers (bash)│
                  │  scripts/lib/*.json    — tier/model/tool/command│
                  │                          maps                   │
                  └─────────────────┬────────────────────────────────┘
                                    │
                                    ▼
            ┌───────────────────────────────────────┐
            │ scripts/render-provider.sh            │
            │   (python3, no deps beyond stdlib)    │
            └─────┬───────────────┬─────────────┬───┘
                  │               │             │
            --provider claude  --provider opencode  --provider codex
                  ▼               ▼             ▼
   .claude/agents/dev-team/  .opencode/agents/   .codex/agents/<name>.toml
   .claude/commands/devteam/ .opencode/opencode.json    .codex/skills/devteam-*/SKILL.md
   (symlink — install.sh)    (deep-merge into .opencode/opencode.json)
                                                  .codex/hooks.json (9 managed events)
                              .opencode/plugins/dev-team-agents.ts (event ↔ bash hooks)
```

**Bodies are emitted almost verbatim.** A short "Tool conventions" preamble added per provider explains how each Claude Code tool name the body references maps to the target provider's native tool (e.g., `Task` → `task` in opencode, `Task` → `spawn_agent` in codex, `AskUserQuestion` → `request_user_input` or `request_user_input_async` in Codex). The Codex renderer references a canonical structured-choice phrase (`scripts/lib/tool-map.json`, `providers.codex.structured_choice`) that names both tools without a Plan-mode pin. When neither tool is listed in the turn, the fallback is a numbered list in conversation, with a one-time mention of the experimental flag (ADR-0033). Optional commands ask directly in conversation; required commands (`plan`, `setup`) route to `/plan` or mention the flag. The preamble states that plan approvals are user decisions, not permission escalations. opencode agents now render with `mode: all` (vs. the older `mode: subagent`) so commands run in the primary session and can use the question tool; the renderer recognizes both for backward compatibility (ADR-0033).

**Skills stay shared.** Every provider's installer symlinks this repo's `skills/` directory into the provider's skill-search path. No provider-specific rewrite is needed. A framework skill that is not allowlisted in `helpers/skill-listing.json` is kept out of the model-visible listing by two committed markers: `disable-model-invocation: true` in its frontmatter (Claude Code, opencode) and `agents/openai.yaml` beside it (Codex). The skill still loads by path.

> **Skill `name` must equal the skill's directory basename, and must be unique across all categories.** This is a cross-provider invariant, not a style rule: the render engine resolves opencode skills by frontmatter `name`, while the installers symlink by directory. A skill whose `name` disagrees with its directory loads under Claude and Codex but not under opencode. `helpers/agent-lint.sh` enforces both the match and the uniqueness.

**Hooks stay shared.** `scripts/hooks/{session-start,pre-tool-use,pre-compact,post-tool-use,session-end,stop}.sh` are the same bash scripts across providers (so is `backlog-prime.sh`, which `session-start.sh` runs after a compaction or resume on Claude Code and Codex and the opencode plugin runs from `experimental.session.compacting`, ADR-0044) (`post-tool-use.sh` is wired for Claude Code, Codex and, through the plugin, opencode; `session-end.sh` for Claude Code and Codex — opencode has no session-end event). Only the *binding* differs: Claude uses `.claude/settings.json`, opencode uses a TS plugin, Codex uses `.codex/hooks.json` with its own event set. Todo capture for Codex and opencode goes through the `PreToolUse` path (`pre-tool-use/04-task-board.sh`); Claude Code's todo tools come through `PostToolUse`. The read-only docs guard (`pre-tool-use/05-readonly-docs-guard.sh`, gated layout only) sees each provider's own edit tools through the same `PreToolUse` binding — Claude Code `Edit`/`MultiEdit`/`Write`/`NotebookEdit`, opencode `edit`/`write`/`multiedit`/`patch`, Codex `apply_patch` — so no matcher needed widening: Claude Code registers `.*` and Codex `*` for this event, and the opencode plugin forwards every tool. The In Review column (below) additionally binds `UserPromptSubmit` (Claude Code, Codex; opencode via the plugin's `chat.message`), `PostToolUse` (Claude `Agent`/`Task`, Codex `wait_agent`, `spawn_agent` and `close_agent` — Codex registers the matcher `.*(wait_agent|spawn_agent|close_agent)` — Claude `PostToolUseFailure` on `Agent`/`Task` for a launch that failed, and opencode `tool.execute.after` for `task`) and, for Codex, `SessionEnd`.

The optional RTK plugin uses this shared pre-tool hook path for project-scoped command rewriting.
Claude Code and Codex apply the hook's updated command input directly. The opencode bridge applies
the same successful `updatedInput` result in `tool.execute.before` while preserving refusal and
permission handling. RTK is installed from the pinned managed-tools registry; the project never
runs RTK's global installer. Context Mode uses the manifest MCP and instruction writers instead of
provider-native session hooks. Disabling either plugin removes the project-owned integration and
does not change another project or a user's global provider configuration.

### Interactive compaction checkpoints

Every attended compact prepares one pending checkpoint regardless of Git or date. The native
summary contains `Objective`, `Stopped at`, `Files involved`, `What changed`, `Failures and why`,
and `Next step`. Claude Code persists through `SessionStart(source=compact)`. Codex local compaction
can persist marked plaintext. Before Codex remote-v2 compacts, one approved bounded auxiliary Codex
generation uses only redacted public user/assistant text, has no tools, hooks, MCP servers or web
search, and sends validated six-field JSON to the same writer. It adds one model call and fails open:
an unavailable or invalid auxiliary result falls back to native capture and may become an explicit
incomplete occurrence. OpenCode injects the format during `experimental.session.compacting`
and drains the marked block from the completed assistant message on `session.compacted` using
`client.session.messages` (best-effort because this API is versioned). Missing or malformed output
is an explicit incomplete occurrence, not invented content or a transcript copy.

**Context-window notification payload is provider-specific — by design, not oversight.** `stop/04-notifier.sh` estimates context usage from whatever JSON its stdin's `transcript_path` points at, and divides it by the running model's window (ADR-0074, `CLAUDE-md/notifications.md`). Each provider's stdin comes from a different source:
- **Claude Code** passes its own transcript JSONL directly: `message.usage` (`input_tokens` + `cache_read_input_tokens` + `cache_creation_input_tokens`) and `message.model`, whose window comes from `scripts/lib/model-context.json`.
- **Codex** points `transcript_path` at its rollout. Usage is not under a `usage` key there: the notifier reads `payload.info.last_token_usage.input_tokens` from `token_count` events (that count already includes the cached tokens) and the window from `payload.info.model_context_window`, with the model on `turn_context`.
- **opencode** has no on-disk transcript file at all. `opencode/plugin/dev-team-agents.ts`'s `buildContextPayload()` calls `client.session.messages()`, reads the last assistant message's `tokens: {input, output, cache: {read, write}}` and its `providerID` / `modelID` from the SDK, and writes a **synthetic one-line JSONL** shaped like Claude's transcript, with `model` set to `<provider>/<model>`, before invoking `stop.sh`. The window comes from opencode's models.dev cache for that id.

**Task board capture per provider — automatic, no agent cooperation needed.** Agents create todo lists using each provider's native tool (Claude Code `TaskCreate`/`TaskUpdate`, Codex `update_plan`, opencode `todowrite`). Hooks capture and normalize them into per-session machine-local records, one file per session, never deleted. The board shows time spent in each status and which subagent owns each task (ADR-0018).

| Provider | Hook point | Tool | Replace or incremental | Ownership |
| --- | --- | --- | --- | --- |
| **Claude Code** | `PostToolUse` (matcher: `hooks.MATCHERS["PostToolUse"]` in `scripts/lib/devteam/hooks.py`, a regex matched unanchored; it includes the todo tools) | `TaskCreate` / `TaskUpdate` (default) | Incremental; each task tracked by id | `TaskUpdate.tool_input.taskId`; parsed from output for `TaskCreate` |
| **Claude Code** | `PostToolUse` (same matcher) | `TodoWrite` (legacy, disabled by default) | Replace — full list each call | Matched by normalized content |
| **Claude Code** | `SessionEnd` | — | Marks session ended | Raises `tasks.session_abandoned` if tasks remain |
| **Codex** | `SessionEnd` (`codex-rs/hooks/src/events/session_end.rs`: `session_id`, `transcript_path`, `cwd`, `hook_event_name`, `reason`) | — | Marks session ended | Raises `tasks.session_abandoned` if tasks remain |
| **Codex** | Existing `PreToolUse` | `update_plan` | Replace | Matched by normalized content |
| **Codex** | `SubagentStart` / `SubagentStop` (0.160+) | — | Links agent ids, settles task, reads review-result marker | Codex-only: Claude Code's `Agent`/`Task` calls already reach Pre/PostToolUse, so a second source would double-settle; opencode has no such event |
| **opencode** | Plugin `tool.execute.before` | `todowrite` (2.x: off by default, see [opencode versions](#opencode-versions)) | Replace | `args.todos[].id` |

**Codex task board note.** The `update_plan` tool ships **off by default** in Codex 0.160+. Without it, approved plans cannot reach the task board. Enable with `[tools.update_plan] enabled = true` in `~/.codex/config.toml` or a trusted project's `.codex/config.toml`. `devteam doctor` warns when the setting is off (category `task-board`). `devteam` does not write Codex config (ADR-0033).

**In Review capture per provider** (spec `docs/specs/task-board.md` § In Review; payload shapes verified from source — Claude Code hooks reference, openai/codex @ `92bc601`, `@opencode-ai/plugin` 1.18.33). The opencode column uses 1.x hook names; [opencode versions](#opencode-versions) maps them to 2.x:

| Signal | Claude Code | Codex | opencode |
| --- | --- | --- | --- |
| Review/QA agent spawned | `PreToolUse` on `Agent` (older `Task`), `tool_input.subagent_type` | `PreToolUse` on `spawn_agent`, `tool_input.agent_type` | `tool.execute.before` on `task`, `args.subagent_type` |
| Review command / explicit request | `UserPromptSubmit`, `prompt` | `UserPromptSubmit`, `prompt` | plugin `chat.message`, text parts → `{session_id, prompt}` |
| Agent result (marker) | `PostToolUse` on `Agent`/`Task`, `tool_response` | `PostToolUse` on `wait_agent` (maybe `<ns>.wait_agent`), `tool_response` | `tool.execute.after` on `task`, `output.output` → `{tool, args, output, sessionID}` |
| Final message (Stop scan) | `Stop`: last assistant text in `transcript_path` | `Stop`: `last_assistant_message` | `session.idle`: plugin adds `last_assistant_message` |

**Agent-spawn capture per provider** (spec § Agent spawns are tasks; the tasks the hooks record for every non-built-in, non-review agent):

| Signal | Claude Code | Codex | opencode |
| --- | --- | --- | --- |
| Spawn → task `in_progress` | `PreToolUse` on `Agent`/`Task` (`tool_use_id`, `tool_input.description`) | `PreToolUse` on `spawn_agent` (`tool_use_id`, `tool_input.message` first line) | `tool.execute.before` on `task` (`callID` → `tool_use_id`, `args.description`) |
| Agent id (match key) | the spawn's `tool_use_id` | `PostToolUse` on `spawn_agent`: `tool_response.agent_id`, kept as the task's `agent_ref` | the spawn's `callID` |
| Result → `completed` | `PostToolUse` (foreground); transcript hand-back at `Stop` (background; the hand-back's `<status>` of `failed`/`killed`/`error` is a failure, below) | `PostToolUse` on `wait_agent`: each id in `tool_response.status` that is final | `tool.execute.after` on `task` (same `callID`) |
| Failure | `PostToolUseFailure` → `cancelled`, `failed: true`; a background hand-back with `<status>` `failed`/`killed`/`error` → the same | `wait_agent` reporting `errored`/`not_found` → `cancelled`, `failed: true` (`shutdown` → `cancelled`); a `spawn_agent` `PostToolUse` with no agent id → `cancelled`, `failed: true`; `close_agent` → `cancelled` (not failed) | none (a thrown `task` fires no `after`: settled at `Stop`, below) |
| Interrupt | settled at `Stop` | settled at `Stop` (only an agent with no id yet; one with an id awaits its `wait_agent`) | settled at `Stop` |
| Built-ins (no task) | `Explore`, `Plan`, `general-purpose`, `claude-code-guide`, `statusline-setup`, `claude` (the catch-all) | `default`, `explorer`, `worker` (`codex-rs/core/src/agent/role.rs`) | `general`, `explore` |

The built-in list is `review_triggers.BUILTIN_AGENTS`; a spawn with no agent type is the provider's default agent and is no task either. Codex needs `PostToolUse` on `spawn_agent` (a widened matcher, `.*(wait_agent|spawn_agent|close_agent)`), because its `PreToolUse` fires before the agent id exists. At every `Stop`, a foreground agent task still `in_progress` (no background hand-back owed; on Codex, no agent id awaiting a `wait_agent`) is settled `cancelled` with `interrupted: true`: a turn that ended cannot have it still running. `session_done` is never raised for a session holding a `failed` or `interrupted` task, and an agent's end raises it only at `Stop`, not mid-turn.

Limits: a `run_in_background` agent's `PostToolUse` answers before it has run, so its result is read from the transcript hand-back at a later `Stop` (the window shows *pending* until then); Codex `spawn_agent`'s `PostToolUse` carries an agent id, not a report, and is ignored; a Codex `wait_agent` without a marker is ignored because it does not say which agent it waited on — the launch it should have retired is settled as *unread* at the turn's `Stop`, as is any foreground launch whose result never arrived. A window with no activity for 6 hours is settled as unread.

**Execution-trace capture per provider** (spec `docs/specs/execution-trace.md`, ADR-0041). Every agent spawn is a span, review/QA agents and built-ins included. It is captured by the same hooks as agent tasks, through `devteam tasks trace-record`, and settled at `Stop` with `--stop`:

| Signal | Claude Code | Codex | opencode |
| --- | --- | --- | --- |
| Runtime agent id | `tool_response.agentId` (foreground result or background ack); fallback `subagents/agent-*.meta.json` `toolUseId` | `spawn_agent` `PostToolUse` `agent_id` (the child thread id) | `agent_session_id`, from the `task` result's `metadata.sessionId` (plugin) |
| Nested spawn's owner | payload `agent_id` | payload `agent_id`, or a child thread routed through `trace/aliases.json` | the child session (`sessionID`), routed by the plugin's `parent_id` |
| Tokens | the subagent transcript beside the session's, last `message.usage` per `message.id` | the child rollout's last `token_count.info.total_token_usage` (`input_tokens` minus `cached_input_tokens`) | `agent_usage`, summed by the plugin from the child session's assistant `info.tokens` (`reasoning` counts as output) |
| Model | `tool_response.resolvedModel` | the rollout's `turn_context.model` | `metadata.model.modelID` |

**Codex multi-agent v2** (desktop 0.163). `spawn_agent` answers `{"task_name": "/root/<name>"}`, not an `agent_id`, and a `wait_agent` reports only "Wait completed." without naming the agent. No hook fires when the child ends: its end reaches the parent's rollout (the hook's `transcript_path`) as a `response_item` `agent_message` whose `author` is the task path and whose text opens with `Message Type: FINAL_ANSWER`. So, on both the board and the trace:
- The task path becomes the agent's reference, and the spawn is no longer cancelled as failed.
- At `Stop`, the parent rollout is read from where it ended at the agent's spawn (kept per agent from `PreToolUse`, so a child that answers before the ack is not missed). The agent ends at its first `FINAL_ANSWER` after that mark (`usage.codex_final_answers`), and among several open agents of one path the oldest ends first. A later answer from a re-tasked agent is ignored. An agent with no answer after 6 h is settled `interrupted`: this covers an errored child, which writes no answer, and an answer written to another rollout (a resumed or forked thread, or a nested spawn from a child thread).
- The trace takes `findings` from the answer's review-result marker. It reads tokens from the child's rollout, found by its first line (`session_meta.source.subagent.thread_spawn` with the parent's thread id and the task path).
- A v2 reviewer's **In Review window** is not fed from the `FINAL_ANSWER` yet, and is still settled as unread at `Stop`.

opencode's usage comes from the plugin's SDK calls: these are verified against stored session data and by `tests/js/opencode-plugin.test.mjs`, but not yet in a live session.

**PR/MR Created and merge capture per provider** (spec `docs/specs/task-board.md` § PR/MR Created; issue refs):

| Signal | Claude Code | Codex | opencode |
| --- | --- | --- | --- |
| PR creation `gh pr create` / `glab mr create` | `PostToolUse` on `Bash`, command contains `gh pr create\|glab mr create` | `PostToolUse` on `Bash` (output from `exec_command`/`write_stdin` post-tool-use, openai/codex @ `92bc601` `codex-rs/core/src/tools/handlers/unified_exec.rs`, `codex-rs/core/src/tools/context.rs`) | `tool.execute.after` on `bash` |
| PR/MR link from MCP `create_pull_request` | `PostToolUse` on tool whose name ends in `create_pull_request` | `PostToolUse` on tool ending in `create_pull_request` | `tool.execute.after` on tool ending in `create_pull_request` |
| Merge `gh pr merge` / `glab mr merge` | `PostToolUse` on `Bash`, output contains success marker | `PostToolUse` on `Bash`, output contains success marker | `tool.execute.after` on `bash` |
| Merge `/devteam:merge` (`git merge <ref>`) | `PostToolUse` on `Bash`, command contains `git merge`, success = no `CONFLICT`/`fatal`/`error:` in output | `PostToolUse` on `Bash` | `tool.execute.after` on `bash` |
| Issue refs in prompt | `UserPromptSubmit`, `prompt` | `UserPromptSubmit`, `prompt` | plugin `chat.message` → `{session_id, prompt}` |
| Conversation language (`04-language.sh`) | `UserPromptSubmit` stdout → context | `UserPromptSubmit` stdout → developer context | plugin `chat.message` captures the `[DEVTEAM:LANGUAGE]` line; `experimental.chat.system.transform` adds it to that session's system prompt |
| Closing format (`07-closing-format.sh`, ADR-0128) | `UserPromptSubmit` stdout → context | `UserPromptSubmit` stdout → developer context | plugin `chat.message` captures the `[DEVTEAM:CLOSING]` line; `experimental.chat.system.transform` adds it to that session's system prompt, as for `[DEVTEAM:LANGUAGE]`, except that it is withheld from child sessions |
| Command use (`command-usage.json`, ADR-0030) | `UserPromptSubmit`, `prompt` (`/devteam:<name>`) | `UserPromptSubmit`, `prompt` (`$devteam-<name>`) | plugin `chat.message` → `{session_id, prompt}`; same unverified raw-vs-expanded caveat as review commands |
| Branch name refs | Hook call's `branch` (git `rev-parse --abbrev-ref HEAD`) | Hook call's `branch` | Hook call's `branch` |

Claude Code: `PostToolUseFailure` on matchers `Agent|Task|Bash|PowerShell|mcp__.*create_pull_request` carries gh's non-zero "already exists" form and can only CREATE a PR/MR mark (failure events never record merges); field read order is the first present of `tool_response`, `tool_output`, `output`, `error` (the Claude failure payload is not verified live).

Codex confirmed: `exec_command` and `write_stdin` completion fire `PostToolUse` with `tool_name: "Bash"`, `tool_input: {command: …}`, `tool_use_id`, and `tool_response` = a JSON string of the output (only when the process finishes, so success/failure is inferred from the output). MCP tools emit `PostToolUse` with `tool_name: "mcp__<server>__<tool>"` and structured `tool_response` (content[], structuredContent, isError). Codex is **in scope**; no provider is excluded. Matchers for PR/MR creation widen to catch `Bash` and MCP tools ending in `create_pull_request|merge_pull_request`.

**Post-tool hints per provider** (ADR-0048, ADR-0051, ADR-0052). The shell and edit hooks in `post-tool-use.sh` feed the context-hints channel. Delivery timing differs by provider:

| Provider | `PostToolUse` tools that reach `post-tool-use.sh` | Hint delivery |
|----------|--------------------------------------------------|---------------|
| **Claude Code** | Matcher `TodoWrite\|TaskCreate\|TaskUpdate\|Agent\|Task\|Bash\|PowerShell\|Edit\|MultiEdit\|Write\|NotebookEdit\|mcp__.*create_pull_request\|mcp__.*merge_pull_request` | Immediately after the tool call, as `hookSpecificOutput.additionalContext` |
| **Codex** | Matcher `.*(wait_agent\|spawn_agent\|close_agent\|Bash\|apply_patch\|mcp__.*(create_pull_request\|merge_pull_request))`; `apply_patch` is every Codex file edit | Immediately after the tool call. Codex honors `PostToolUse` `additionalContext`, verified against `codex-rs/hooks/src/events/post_tool_use.rs` at openai/codex commit `970111f6cb62` (`parse_post_tool_use` hands it to the model) |
| **opencode** | Plugin `tool.execute.after` forwards every `bash` call, with `exit_code` when the metadata carries one, and the edit tools `edit`, `write`, `multiedit`, `patch` with their path arguments | At the next prompt: the plugin captures the `[DEVTEAM:RECALL]` and `[DEVTEAM:HINT]` lines and adds them through `experimental.chat.system.transform`, because `chat.message` output is not shown to the model |

**Session-start hints (Docker).** The session-start hint from `devteam docker status --hint` is queued on the context-hints channel (ADR-0048). On opencode the plugin sends the session id with `session.created`, which the hook needs to queue it for that session. Docker write commands (`up --apply`, `down`, `stop`, `clean --apply`, `map --apply`) carry provider ask rules on all three providers, and the `--stream` variants of `up --apply` and `down` match the same rules (ADR-0081, ADR-0085).

Hint delivery on Codex is therefore immediate, the same as on Claude Code. The opencode `exit_code` key is verified live on 1.18.29 (`exit_code: 0`) and 2.5.1. The plugin reads `exit`, `exitCode`, `exit_code` and `returncode` from the metadata, and when the metadata carries none of them, the payload has no `exit_code` field at all.

opencode notes: the shell's exit code reached the post-tool-use hook in a live run on opencode 1.18.29 and 2.5.1.

Issue refs are captured from the user prompt (Jira: project-key-N pattern; GitHub: owner/repo#N or closing keywords), the session branch name (a Jira key of the bound project only, word-bounded by separators; never a GitHub ref), and task text (agent-written). Refs are stored only when a binding is configured (Jira requires site_url + project_key; GitHub requires api_url + a repository that a git remote on the GitHub web host also names); refs with no binding are neither stored nor displayed. A GitHub ref, from any source, must name the bound repository or one a git remote on the web host names.

A PR/MR created in another bound project's checkout (`cd ../other && gh pr create`) is recorded the same way on every provider: the hook's `cwd` stays the session's, and the CLI follows the command line's `cd` and checks the repository against the remotes of the projects bound on this machine.

**Session title in notifications.** `tasks.session_done`, `tasks.review_findings`, `tasks.session_abandoned`, `session.waiting` and the two `context.*` notices name a session by the title its provider shows, cut to 15 characters (`tasks.title_short`), and fall back to the first 8 characters of its id when there is none. Each provider keeps the title elsewhere, and `tasks.session_title` reads it: Claude Code, the **last** `{"type":"custom-title","customTitle":…}` line in the tail (1 MB) of the hook payload's `transcript_path` (re-appended on every write; a rename appends the new value); Codex, the last `thread_name` for the session id in `${CODEX_HOME:-~/.codex}/session_index.jsonl` (the rollout transcript does not carry it); opencode, a `session_title` field the plugin adds to its `tool.execute.before`/`after` and `session.idle` payloads from `client.session.get`, cached per session and refreshed by `session.updated`. The title is stored on the session record when first seen and refreshed at every Stop and SessionEnd.

**A session waiting for its user (ADR-0080).** `session.waiting` comes from each provider's own ask events, all handled by `scripts/hooks/session-waiting.sh`:

| Provider | Question | Approval | Wiring |
|---|---|---|---|
| Claude Code | `PreToolUse` on `AskUserQuestion` | `Notification` with `notification_type: permission_prompt` (about 6 s after the prompt) | `hooks.EVENTS` (`devteam bind`), `install.sh` for a v2 install |
| Codex | `PreToolUse` on `request_user_input` / `request_user_input_async` | `PermissionRequest` | `codex_hooks_merge.MANAGED_EVENTS`; a new project hook runs only once approved in `/hooks` |
| opencode | `tool.execute.before` on `question` (sent as `AskUserQuestion`) | bus event `permission.asked` (`permission.v2.asked` too), read from the 1.18 runtime (2.x: the same name, with `action` and `resources`, not verified live); `permission.ask` is the plugin hook autopilot uses to deny (below) | the plugin's `event` handler; an ask in a child session is named after its parent |

**Desktop preparation.** The desktop app's Settings screen provides a temporary keep-awake switch
backed by Electron's `prevent-app-suspension` request. It is memory-only, starts off after restart,
survives close-to-tray, and is released when the app quits. It does not run `pmset`, `powercfg`,
change OS power plans, write provider configuration, or start a run. The user must keep the app open
and account for lid closure, forced hibernation, shutdown, restart, and critical battery conditions.
The provider tabs copy only the exact `start` command. Review the project's hooks before trusting them.

| Provider | Command | Preparation |
|---|---|---|
| Codex | `$devteam-autopilot start` | In `/hooks`, review and enable only the devteam hooks. Use `approval_policy = "never"`. Limit the sandbox to the approved worktree and commands. |
| Claude Code | `/devteam:autopilot start` | Use `acceptEdits` or `auto`. Allow only commands needed by the approved plan. |
| opencode | `/devteam:autopilot start` | Allow edits and plan commands using the installed version's permission syntax. The plugin must support re-prompting a stopped turn. |

**Autopilot (ADR-0089 § 10).** An autopilot run denies approval prompts and logs them; it never approves one. Each provider wires the same hook logic (`autopilot-permission.sh`):

| Provider | Approval prompt during a run | Status | Fallback |
|---|---|---|---|
| Claude Code | A `PermissionRequest` entry runs `autopilot-permission.sh` and returns a deny | Deny format unverified in a live session | The pre-flight's permission-mode check (`acceptEdits` or `auto`) |
| Codex | One `PermissionRequest` group holds two hooks, in order: `autopilot-permission.sh`, then `session-waiting.sh`. The hooks run only once trusted in `/hooks` | Deny format unconfirmed | Set the approval policy to `never` in the pre-flight |
| opencode | The plugin's `permission.ask` hook sits beside the `permission.asked` event in the table above | Unverified | The pre-flight's permission-config check |

Two more points on opencode are unverified. The re-prompt that would continue a stopped turn (`session.idle` on 1.x, `experimental.idle` on 2.x) has not been checked on either line. Without it the run stays `active` with no turn running: the 24 h hard maximum is applied only when something reads the record (a later Stop check, or the next `devteam autopilot start`, which ends the old run as `expired`), and `/devteam:autopilot stop` or the user typing (which pauses it) ends or pauses it earlier. `devteam autopilot report` and `/devteam:autopilot review` work from the record (ADR-0089 § 10). Chosen arming from a `question` option (`tool.execute.after`) is also unverified, so typed arming (`/devteam:autopilot start`) is the dependable path; a typed arming records no authorization, so that run neither pushes nor opens a PR (push and draft PR come only from the chosen pre-flight label).

The autopilot guard ties a tool call to a run by its session id. Claude Code sub-agents carry the main session's id. The opencode plugin sends each call's root session, following the parent links, so the run's child and grandchild sessions are guarded. Whether a Codex sub-agent's `PreToolUse` payload carries the parent's id is unverified; a call the guard cannot tie to the run passes, while the permission-prompt deny and the approval policy still apply. On every provider a run's remote actions go only through `devteam autopilot push`, `merge` and `draft-pr`; the guard denies any other shell command or MCP tool that mentions push, merge, publish, deploy, release or upload. It reads the shell command from `tool_input.command`, and from `tool_input.cmd` for a Codex `exec_command`, so Codex shell calls are guarded like the others. The guard is best-effort against an injected or mistaken one-line call, not a boundary against an agent running as the same OS account; branch protection on the base branch, no force-push and a repository-scoped token are the controls that hold (ADR-0089 § 4). Autopilot is not wired by the v2 `install.sh` and is unsupported there (ADR-0089 § 10).

The prompt prefixes of a scheduled wake-up, scheduled task or background-task hand-back (`AUTOMATION_PROMPTS` in `scripts/lib/devteam/autopilot.py`) are unconfirmed: a wake-up whose text matches none pauses the run as if the user typed, and `/devteam:autopilot resume` continues it (ADR-0089 § 10).

opencode notes: the `before` and `after` hooks ran live on 1.18.29 and 2.5.1 (a guard refusal, a subagent report). The plugin forwards `callID` as `tool_use_id` (seen live on 1.18.29), and keeps the `task` call's `subagent_type` (keyed by `callID`, 256 entries) for the matching `after`, since `after` may not repeat the args. On 1.x, whether `chat.message` delivers a slash command raw (`/devteam:review`) or already expanded into its template is not confirmed: the plugin detects the command from the raw text of the parts, or rebuilds it from `input.command`/`input.arguments` if opencode provides them; if it delivers only the expanded template, a review command is still caught when the template text carries a review keyword, but not as a command (a keyword-only window that closes unread is dismissed). The task-board hooks run with a 12 s timeout instead of 5 s because the session record lock waits up to 10 s; a shorter kill would lose the write. On Windows only, where process starts are slow, `user-prompt-submit.sh` and `stop.sh` get 30 s, and `post-tool-use.sh` and `session-start.sh` get 20 s. The PreToolUse dispatcher (`pre-tool-use.sh`) has a 20 s timeout (`PRE_TOOL_HOOK_TIMEOUT_MS`), covering 10 s of task-board lock wait, 5 s of autopilot guard budget and 2 s of refusal log, plus process starts. On opencode a dispatcher still running at 20 s is ended and the call is refused (ADR-0089 § 19). On macOS and Linux the whole process group ends; on Windows `taskkill /T` ends bash, but the commands Git Bash started can outlive it (ADR-0026). On Claude Code and Codex the provider owns the timeout (600 s by default), and a hook killed at that timeout still lets the tool call through.

Codex fires `PreToolUse` for `update_plan` — confirmed in the Codex source (openai/codex @ `92bc601`) and pinned by a test replaying that exact payload, not yet observed in a live session. If a Codex release stops firing it, Codex sessions simply do not appear on the board; nothing fails.

---

## Adding a new provider

Expected cost: ~1 hour, no edits to `agents/`, `commands/`, `skills/`, or `scripts/hooks/`.

1. **Add a column to `scripts/lib/tiers.json`** — under each `tiers.<tier>` entry (and `effort.<tier>` if the provider has an effort concept), add your `<provider>` key with the model id.
2. **Add a row to `scripts/lib/tool-map.json`** — `providers.<provider>.tool_rewrites` listing the Claude tool-name → your provider's tool-name mapping (empty `{}` if identity).
3. **Add a row to `scripts/lib/command-map.json`** — `providers.<provider>` declaring where slash commands are emitted and how the colon-separated name surfaces to the user.
4. **(optional) Add a hook-binding adapter** — if the new provider exposes lifecycle events that should fire `scripts/hooks/*.sh`, add a plugin file (TS, bash, etc.) in a `<provider>/plugin/` directory inside this repo. Leave it out if the provider has no equivalent.
5. **Add `scripts/install-<provider>.sh`** — a thin bash script (see `install-opencode.sh` for a template) that: locates the framework source, calls `scripts/render-provider.sh --provider <name>`, and wires the rendered tree into the target project. It must source `scripts/lib/provider-ownership.sh` and support `--list-targets`, `--owned` and `--adopt`: it writes only framework-owned paths and exits 4 on a project-owned one, before its first write (ADR-0022).
6. **Add its native "ask" rule for integration writes** to `scripts/lib/devteam/permissions.py` and write it from the installer through `scripts/lib/permission_rules.py` (ADR-0032). A write through `devteam integration call` must prompt the user on every provider; `tests/test_permission_rules.py` fails until the provider has a case.
7. **Register it in `scripts/lib/devteam/providers.py`** — `ALL_PROVIDERS` and `DELEGATED_INSTALLERS` — and add its case to the per-provider maps in `tests/test_provider_ownership.py`, which fail until you do (see the Provider Parity Rule in `CLAUDE.md`).
8. **Add it to the CI list** in `.github/workflows/ci.yml`: add its name to the `PROVIDERS` list of the `provider-contracts` job. That one Linux job runs every provider; there is no job per provider. Add it to the `PROVIDERS` value in `helpers/mac-gate.sh` too, which runs the contracts on macOS (ADR-0134). `tests/test_ci_runs.py` fails until the list matches `ALL_PROVIDERS`.
9. **Add its entry to `scripts/lib/devteam/headless-run.json`** — the argv that runs one command without a terminal inside a bounded session, or `null` with a `_why_<provider>` when it has no such mode ([ADR-0073](development/adrs/0073-the-cli-owns-project-workflows-and-runs-provider-commands-unattended-for-the-app.md)) — with its `signin` block when it has a mode (the status command, how to read it, the sign-in command and the environment variables that sign it in), and its case in the per-provider maps of `tests/test_headless.py`, which fail until you do. A session must be able to read the project and devteam's core store without a prompt, because a linked project's skills and commands live in the store: Claude Code gets an allow rule for it, Codex reads it through its sandbox, and the `CORE_READS` map in those tests records how each provider does. The entry also hands the session the closing contract of `headless.contract()` outside the command's arguments (`--append-system-prompt` on Claude Code, `developer_instructions` on Codex; the `CONTRACT_CHANNEL` map), so the result line does not depend on the model opening a skill.

> Note on packaging: the render engine, `scripts/lib/*.json`, `install-opencode.sh` and `install-codex.sh` **are** bundled into a Claude install — `scripts/lib/strip-tarball.sh` removes only `opencode/` (the plugin source), `helpers/`, `.claude/`, `.github/`, `.gitignore` and `scripts/install.sh`. Keeping the plumbing means a Claude user can add Codex or opencode support offline by running `.dev-team-agents/scripts/install-codex.sh` / `install-opencode.sh` directly. `scripts/install-provider.sh` remains the curl-pipe entry point for users starting from scratch; it also fetches `opencode/plugin/` on demand.

If your provider can't expose `/devteam:<name>` (e.g., it hardcodes a slash namespace), document the divergence in this file's table above — never alter the canonical `commands/` source to fit the provider.

---

## Unattended workflows by platform

`devteam workflow run` (ADR-0073) needs a provider that can run a session without a prompt and inside a
sandbox. Which provider can do that depends on the operating system:

| Provider | macOS | Linux | Native Windows |
|----------|-------|-------|----------------|
| Claude Code | Runs. Checked on live macOS sessions. | Not covered by the live checks in ADR-0073. | Refused in preflight. Anthropic documents that the Claude Code sandbox does not run on native Windows, and `sandbox.failIfUnavailable` makes it exit at startup. The run is not weakened. |
| Codex | Only a one-off `codex exec` with the `workspace-write` sandbox was checked on macOS (ADR-0073); no complete workflow step is recorded there. | Not covered by the live checks in ADR-0073. | Runs only with the elevated Windows sandbox. The three standalone tools completed on native Windows with Codex 0.175.0 on 2026-12-27; `static-site` is not verified there. |
| opencode | Not yet. Its bounded mode cannot run the shell commands a devteam command needs. | Not yet. | Not yet. |

On native Windows, the first Codex step of a run checks its sandbox in two stages. The first stage runs one no-op command, bounded at 150 seconds, from an empty temporary folder; Windows may ask for administrator approval. The second stage runs inside the Codex sandbox and reads one file from devteam's core (`core`) with `fc.exe /b`. It retries every 5 seconds for up to 90 seconds and returns at the first successful read, so a readable link bind passes in about 2.5 seconds. A pass is remembered for the rest of that process, a failure never. Preflight does not run the check (the app ends a CLI read after 20 seconds); its `provider` check only notes the one-time setup.

If the second stage cannot read the core, the run stops before any model session and prints its own message, which names the folder. Fix it with `devteam store access --repair`, which grants Codex's sandbox group read access to `core` only, or, for a project run, with `devteam bind --mode copy`. A pre-run check and a tool run with no project are not covered by the repair; see [ADR-0137](development/adrs/0137-codex-sandbox-read-access-to-the-devteam-harness-on-windows-is-probed-before-a.md).

If the first stage fails, the step stops and prints the setup steps: start PowerShell as administrator, run
`codex sandbox setup --elevated --current-user`, then resume the run. The run never falls back to the
unelevated sandbox or to no sandbox. The desktop app disables a tool that cannot run workflows, says why,
and preselects one that can.

The CLI's own checks and workflow runs (`devteam detect`, `doctor`, the preflight and the sign-in check, `workflow run`) start every provider from a PATH entry outside the project folder, on every platform, and give the tool a PATH made of those entries only, so a binary planted in the project, or a `node` planted there that `#!/usr/bin/env node` would find, never runs. A provider CLI installed only inside the project is not used, and inside an unattended session the project's own `.bin` folder is not on PATH: call project programs with `npx`, `npm run` or a path. On Windows the session may also get the Git Bash folder first on that PATH, so a bare `bash` looked up on PATH is not the WSL launcher (ADR-0073 section 6). This does not cover the desktop app's first-task launcher on Windows, which still calls the tool by name from the project folder. A standalone run skips the exact folder it was started from, not that folder's whole tree. `devteam detect --json` also reports `headless_note: "sandbox-setup"` with the command in `headless_note_command` for a tool that can run here but needs the one-time Windows setup (Codex); the app shows it in its own form, and it does not say whether the setup was done.

For a Windows machine without a usable workflow provider, use the same devteam command in a terminal
session instead.

## Known limitations

- **Project workflows run on Claude Code and Codex, not yet on opencode** ([ADR-0073](development/adrs/0073-the-cli-owns-project-workflows-and-runs-provider-commands-unattended-for-the-app.md)). `devteam workflow run` needs a session that cannot prompt and is still bounded: writes inside the project, no web tools, a confined shell. Claude Code gets that from `--permission-prompts none` plus its shell sandbox, and Codex from `codex exec` with the `workspace-write` sandbox. opencode without `--auto` refuses every shell command, and each devteam command runs a few, so its entry is marked `shell: false` and preflight says the tool cannot run workflows yet. The `max` profile a step can ask for is `--model fable --effort high` on Claude Code and high reasoning effort on the model Codex already uses. On native Windows the platform table above applies: Claude Code is refused, and Codex runs only with the elevated sandbox; the three standalone tools have completed there, `static-site` is not verified.

- **Interactive choices in Codex Default mode require a flag** ([ADR-0033](development/adrs/0033-structured-user-choices-on-delegated-providers.md)). Codex supports `request_user_input` and `request_user_input_async` but rejects them in Default mode unless the experimental flag `[features] default_mode_request_user_input = true` is set in `~/.codex/config.toml` (off by default). Without the flag, plan-approval gates and `AskUserQuestion` prompts fall back to numbered lists in conversation. `devteam doctor` warns when the flag is absent and never writes it (per ADR-0022 ownership rules). See `docs/install-codex.md` for the snippet to add.

- **Integration-write and `devteam workflow run` prompts differ in reach** ([ADR-0032](development/adrs/0032-bind-writes-provider-native-ask-rules-for-integration-writes.md)). The same ask rules cover a write through `devteam integration call` and `devteam workflow run` (ADR-0073); the read-only workflow subcommands never prompt. Claude Code (`.claude/settings.json` `permissions.ask`) prompts even in bypass mode. opencode (`permission.bash`, our keys last) prompts unless a later key or an agent's own `permission.bash` overrides it, and "always" approves for the session. Codex (`.codex/rules/devteam.rules`, prefix-only) applies only in a trusted project; `approval_policy = never` rejects the call, and whether `--dangerously-bypass-approvals-and-sandbox` skips it is unverified. `devteam doctor` reports each of these.

- **opencode agents now run in the primary session** ([ADR-0033](development/adrs/0033-structured-user-choices-on-delegated-providers.md)). opencode agents render with `mode: all` (instead of the older `mode: subagent`), so commands run in the primary session and can use `AskUserQuestion`. This means opencode agents appear in the agent switcher and can ask questions in your conversation. The renderer accepts both `all` and `subagent` for backward compatibility with older renders. Permissions are now a canonical set: `task: allow`, `question: allow`, `bash: ask` — no longer derived from the removed `tools:` frontmatter key.

- **opencode `variant` maps to model effort.** The renderer injects `variant: <effort>` into each agent's frontmatter and each command snippet's inline config. opencode passes `variant` to the model provider, which maps it to reasoning effort (e.g., `high`, `default`). A variant the model does not offer fails the turn. The tier map's effort column is now enforced via the `variant` field.
- **Skill-loading idiom differs per provider.** Agent bodies were authored for Claude Code (e.g., `Load skills/shared/plan-mode/SKILL.md`). In opencode, the model should invoke the `skill` tool with the skill's folder name (e.g., `skill({ name: 'plan-mode' })`). In Codex, the model reads the file at `.codex/skills/dev-team-agents/<category>/<name>/SKILL.md`, the project's linked (or, in a vendored bind, vendored) skill tree. The renderer prepends a per-provider preamble that explains this to each provider's agent — no body rewrite occurs.
- **Codex UX divergence.** Claude Code and opencode preserve the canonical `/devteam:<name>` UX, but Codex's project-local path is `$devteam-<name>`.
- **Codex standardizes on skills.** The Codex port treats generated `.codex/skills/devteam-*/SKILL.md` entrypoints as the official command path.
- **The orchestrator persona is a default only on Claude Code** ([ADR-0062](development/adrs/0062-an-orchestrator-persona-runs-as-the-main-session-and-a-subagentstop-gate-supervises-spawned-agents.md)). With `orchestrator_default` on, Claude Code starts every session as `orchestrator` (`"agent"` in the git-ignored `.claude/settings.local.json`). opencode's `default_agent` lives only in committed or global config, and devteam does not write Codex `config.toml`, so there the persona is picked per session: the agent switcher (opencode renders it `mode: primary`) or `/devteam:orchestrate` / `$devteam-orchestrate`. The SubagentStop supervision gate runs on Claude Code and Codex; opencode has no such event, so there the persona checks each spawn result itself.
- **opencode command registration.** Commands must be declared as **inline entries** in `opencode.json` under the `command` key (e.g., `"devteam:plan": {…}`). File-based `.opencode/commands/` files produce commands without the `devteam:` prefix (e.g., `/backend` instead of `/devteam:backend`). The renderer (`render_provider.py`) emits inline entries automatically; if `.opencode/commands/` files exist from an older install, remove them and re-render, or manually add the `command` block to `opencode.json`.

## Troubleshooting

**`render-provider: ERROR: tier 'X' has no model id for provider 'Y'`** — add a column `Y` under the missing tier in `scripts/lib/tiers.json`.

**`render-provider: ERROR: agent 'X' has no 'tier:' key in frontmatter`** — add `tier: <one-of-the-4-tiers>` to that agent's frontmatter. `helpers/agent-lint.sh` catches this locally before it reaches CI.

**opencode won't load the new commands** — quit and restart opencode. Config is loaded once at startup; the running session keeps using already-loaded config.

**Codex prompts aren't appearing** — Codex must trust the project's `.codex/` directory (it gates per-project config trust). Run `codex` once in the project root and approve the trust prompt, then restart.

**Hooks aren't firing in Codex** — Codex requires non-managed command hooks to be reviewed and trusted per-hash before they run, and `features.hooks` must be `true` (the default). The installer writes hooks with relative paths (`.dev-team-agents/scripts/hooks/…`) so they're stable across machines, but each new contributor still needs to accept the trust prompt on first session.

---

## Model Provider Reference

Below are the top providers and their model IDs (from [models.dev](https://models.dev)) for use in framework decisions. Each model lists attachment (vision), reasoning, and tool-call support.

### Top 7 Model Providers

| # | Provider | models.dev ID | Flagship Model | attach | reason | tools | Use Case |
|---|----------|---------------|----------------|--------|--------|-------|----------|
| 1 | **OpenAI** | `openai` | `gpt-5.2`, `gpt-5.1-codex` | ✅ | ✅ | ✅ | General-purpose, coding, reasoning |
| 2 | **Anthropic** | `anthropic` | `claude-opus-4-7`, `claude-sonnet-4-6` | ✅ | ✅ | ✅ | Architecture, complex reasoning, safe coding |
| 3 | **Google** | `google` | `gemini-3.1-flash`, `gemini-3.1-pro` | ✅ | ✅ | ✅ | Multimodal, flash tasks, vision |
| 4 | **DeepSeek** | `deepseek` | `deepseek-v4-flash`, `deepseek-v4-pro` | ✅ | ✅ | ✅ | Open-source coding, cost-effective |
| 5 | **Alibaba (Qwen)** | `alibaba` | `qwen3.7-plus`, `qwen3.7-max` | ✅ | ✅ | ✅ | Multimodal reasoning, open-source |
| 6 | **Moonshot AI (Kimi)** | `moonshotai` | `kimi-k2.7-code`, `kimi-k3` | ✅ | ✅ | ✅ | Long-context coding, best-in-class code |
| 7 | **Meta** | `meta` | `llama-4-maverick-17b`, `llama-4-scout-17b` | ✅ | ✅ | ✅ | Open-source foundation, fine-tuning |

### OpenCode Access Tiers

These are the two tiers available through the OpenCode CLI, both accessed via your `opencode-go` or `opencode` connection:

| Tier | Provider ID | API | Best For |
|------|-------------|-----|----------|
| **OpenCode Go** | `opencode-go` | `https://opencode.ai/zen/go/v1` | Cost-effective coding, everyday use |
| **OpenCode Zen** | `opencode` | `https://opencode.ai/zen/v1` | Premium models, full catalog |

### Model ID Format

When configuring opencode (in `opencode.jsonc` or agent frontmatter), use:

```
<provider-id>/<model-id>
```

Examples from the currently configured models:

```
# OpenCode Go (default for this project)
opencode-go/qwen3.7-plus         → Qwen3.7 Plus (vision, reasoning)
opencode-go/kimi-k2.7-code       → Kimi K2.7 Code (vision, reasoning, code)
opencode-go/deepseek-v4-flash    → DeepSeek V4 Flash (reasoning, no vision)
opencode-go/glm-5.2              → GLM-5.2 (reasoning, no vision)

# OpenCode Zen (premium tier)
opencode/gpt-5.1-codex           → GPT-5.1 Codex
opencode/claude-sonnet-4-6       → Claude Sonnet 4.6
opencode/kimi-k2.7-code          → Kimi K2.7 Code
```

### Tier → Model Mapping in This Framework

`scripts/lib/tiers.json` is the canonical source. Index 0 of each ordered priority list (the primary model) is:

| Tier | opencode | codex | claude |
|------|----------------------|----------------------|----------------------|
| `reasoning` | `opencode/deepseek-v4.1-flash-free` | `openai/gpt-6.2-sol` | `opus` |
| `backend-exec` | `opencode/hy4-flash-free` | `openai/gpt-6.3-astra` | `sonnet` |
| `frontend` | `opencode/hy4-flash-free` | `openai/gpt-6.3-astra` | `sonnet` |
| `repetitive` | `opencode/hy4-flash-free` | `openai/gpt-6-luna` | `haiku` |

The renderer picks the first available entry from the full list in `tiers.json` — see
[§ Tier → model id](#tier--model-id). Changing a table here changes nothing; edit `tiers.json`.

### All opencode-go Models (alphabetical)

| Model ID | Name | attach | reason | tools |
|----------|------|--------|--------|-------|
| `deepseek-v4-flash` | DeepSeek V4 Flash | ❌ | ✅ | ✅ |
| `deepseek-v4-pro` | DeepSeek V4 Pro | ❌ | ✅ | ✅ |
| `glm-5` | GLM-5 | ❌ | ✅ | ✅ |
| `glm-5.1` | GLM-5.1 | ❌ | ✅ | ✅ |
| `glm-5.2` | GLM-5.2 | ❌ | ✅ | ✅ |
| `grok-4.5` | Grok 4.5 | ✅ | ✅ | ✅ |
| `hy3` | Hy3 | ❌ | ✅ | ✅ |
| `kimi-k2.5` | Kimi K2.5 | ✅ | ✅ | ✅ |
| `kimi-k2.6` | Kimi K2.6 | ✅ | ✅ | ✅ |
| `kimi-k2.7-code` | Kimi K2.7 Code | ✅ | ✅ | ✅ |
| `kimi-k3` | Kimi K3 (2x usage) | ✅ | ✅ | ✅ |
| `minimax-m2.5` | MiniMax-M2.5 | ❌ | ✅ | ✅ |
| `minimax-m2.7` | MiniMax-M2.7 | ❌ | ✅ | ✅ |
| `minimax-m3` | MiniMax-M3 | ❌ | ✅ | ✅ |
| `mimo-v2-omni` | MiMo V2 Omni | ✅ | ✅ | ✅ |
| `mimo-v2-pro` | MiMo V2 Pro | ✅ | ✅ | ✅ |
| `mimo-v2.5` | MiMo V2.5 | ✅ | ✅ | ✅ |
| `mimo-v2.5-pro` | MiMo V2.5 Pro | ✅ | ✅ | ✅ |
| `qwen3.5-plus` | Qwen3.5 Plus | ✅ | ✅ | ✅ |
| `qwen3.6-plus` | Qwen3.6 Plus | ✅ | ✅ | ✅ |
| `qwen3.7-max` | Qwen3.7 Max | ❌ | ✅ | ✅ |
| `qwen3.7-plus` | Qwen3.7 Plus | ✅ | ✅ | ✅ |
