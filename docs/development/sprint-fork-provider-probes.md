# Sprint fork probes per provider

**Status:** Partial. Parent sessions and three Claude Desktop forks were observed on 2026-12-26; no CLI fork has been run. Current procedure: [sprint-orchestration](../../skills/shared/sprint-orchestration/SKILL.md). The Codex Desktop record is [sprint-fork-native-smoke](sprint-fork-native-smoke.md).

## Setup

One macOS machine, a throwaway Git repository outside this project, and one short session per CLI. The sessions were started from a shell inside Claude Desktop, so Claude variables of that host leaked into all three environments.

| CLI | Version |
|---|---|
| Claude Code | 2.1.351 |
| opencode | 2.5.1 |
| Codex CLI | 0.177.4 |

## Observed

| Check | Claude CLI | opencode | Codex CLI |
|---|---|---|---|
| Headless parent session runs and returns its own id | Yes, `session_id` in the JSON result | Yes, `sessionID` on each JSONL event | Yes, `thread_id` in `thread.started` |
| Session id variable name present in the shell the agent uses | `CLAUDE_CODE_SESSION_ID` | `OPENCODE_SESSION_ID` | `CODEX_THREAD_ID` and `CODEX_SESSION_ID` |

Only variable names were read. That each value equals the id of its own session was not checked.

The Codex shell also carried `CODEX_SANDBOX` and `CODEX_SANDBOX_NETWORK_DISABLED` under `-s workspace-write`. A fork launched from that shell needs the network, so it may fail unless the user approves running it outside the sandbox. This is an inference; it was not tested.

`codex exec` also warned that it rejects approval requests at once, because it runs non-interactively.

## Observed outside this probe

On Claude Desktop, a user session forked itself three times with `start_session` and `context: "fork"`. The call returned each child id and applied each title, the children appeared nested under the parent, and a child's question reached the parent as a message. The parent had created one worktree per child beforehand. No child had finished or been merged when it was first read.

A later reading of the same parent transcript on 2026-12-26 showed:

- A child's question arrived in the parent as a cross-session message.
- The parent's `SendMessage` answer to the child's `local_…` id was accepted as queued, to be read at the child's next step. Whether the child acted on it was not checked.
- The app woke the parent with a note each time a child finished a turn, repeatedly, for all three.

A finished sprint that the parent then merged is still unobserved. On Claude Desktop on 2026-12-26, `mcp__ccd_session_mgmt__get_session` with `session_id: "self"` returned the calling session's own `local_…` id as `sessionId`, which is how the parent learns its address.

## Not run

These checks were prepared but not executed. Until they are, no CLI fork is reported as working.

| Check | Surfaces |
|---|---|
| The fork remembers the parent's conversation | All three CLIs |
| The fork inherits the parent's permission mode and nothing broader | All three CLIs |
| The fork takes the title `Sprint <n>: <name>` | Claude CLI, opencode |
| The fork commits in a linked worktree that is not its own directory | All three CLIs |
| The parent can message or resume a fork, and learns when it ends | All three CLIs |
| A name can be set on a forked thread | Codex CLI |
| A fork can be launched from inside the agent's own shell | All three CLIs, Codex sandbox above all |
| The whole attended flow | Codex Desktop, run by the user |
