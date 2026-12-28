# Sprint fork probes per provider

**Status:** Partial. Parent sessions, three Claude Desktop forks and forks on the three CLIs were observed on 2026-12-26. The Codex Desktop flow and a sprint merged by its parent are unobserved. Current procedure: [sprint-orchestration](../../skills/shared/sprint-orchestration/SKILL.md). The Codex Desktop record is [sprint-fork-native-smoke](sprint-fork-native-smoke.md).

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

This first run read only variable names. The CLI fork run below confirmed the values.

The Codex shell also carried `CODEX_SANDBOX` and `CODEX_SANDBOX_NETWORK_DISABLED` under `-s workspace-write`. A fork launched from that shell needs the network, so it was expected to fail there. It did fail in the CLI fork run below, with `Operation not permitted`; whether the network was the cause was not shown.

`codex exec` also warned that it rejects approval requests at once, because it runs non-interactively.

## Observed outside this probe

On Claude Desktop, a user session forked itself three times with `start_session` and `context: "fork"`. The call returned each child id and applied each title, the children appeared nested under the parent, and a child's question reached the parent as a message. The parent had created one worktree per child beforehand. No child had finished or been merged when it was first read.

A later reading of the same parent transcript on 2026-12-26 showed:

- A child's question arrived in the parent as a cross-session message.
- The parent's `SendMessage` answer to the child's `local_…` id was accepted as queued, to be read at the child's next step. Whether the child acted on it was not checked.
- The app woke the parent with a note each time a child finished a turn, repeatedly, for all three.

A finished sprint that the parent then merged is still unobserved. On Claude Desktop on 2026-12-26, `mcp__ccd_session_mgmt__get_session` with `session_id: "self"` returned the calling session's own `local_…` id as `sessionId`, which is how the parent learns its address.

## CLI fork run

Each parent held a codeword in its conversation. It was asked to run the launch from its own shell, with the host's Claude variables removed. The child had to recall the codeword, commit in a linked worktree, and end with a question. No flag that skips permissions or the sandbox was used.

| Check | Claude CLI | opencode | Codex CLI |
|---|---|---|---|
| Session id variable holds the parent's own id | Yes | Yes | Yes, `CODEX_THREAD_ID` |
| Launch from inside the agent's shell | Yes, in a trusted folder | Yes | No |
| Fork remembers the parent's conversation | Yes | Yes | Yes, launched from outside the sandbox |
| Title from the documented command | Yes, `-n` | No, `--title` is ignored with `--fork` | No flag exists |
| Title set afterwards | Not needed | Yes | Yes |
| Child commits in a linked worktree | Yes | Yes | No |
| Child ends with `## Open Decisions` | Yes | Yes | Yes |
| Answer continues the same child | Only after `claude stop` | Yes | Yes |

### Claude CLI

- `--bg` refused with `Workspace not trusted` until the user accepted the trust prompt for the folder. It worked after that.
- **The child's mode was broader than the parent's.** The parent ran in `default`; the child, launched as documented, recorded `auto` and committed without a prompt. A second fork with `--permission-mode manual` recorded only `default` and stopped at a permission prompt.
- **The documented answer command makes a copy.** `claude --resume <child-id> --bg "$answer"` on an idle child started a second session, which committed the answer in the same worktree. Two forks then existed for one sprint.
- After `claude stop <id>`, the same command with no other flag woke the same child with its saved mode and title. Any extra flag starts a copy again. The output says so both times: `so this started a copy as <id>` and `the flags you passed started a copy as <id>`.
- `claude agents --json --all` reports `state`: `blocked` for a child that ended with a question or waits at a permission prompt (then `waitingFor` is set), `done` for one that ended without a question.
- No commit by a child in the prompting mode was observed. The launch output names `claude attach <id>` as the way to open a child; it was not run.
- `claude rm <id>` removed four stopped children from the listing. The conversation file that was checked and the linked worktree stayed.
- `--fork-session` works while the parent's own turn is running.

### opencode

- The fork was listed as `Probe parent (fork #1)`. `opencode api session.update --param sessionID=<child-id> --data '{"title":"..."}'` then set the sprint title, confirmed by `opencode session list`.
- The `run` process exits when the child's turn ends, both for the fork and for the resumed turn.
- `session.update` with `{"archived":true}` set `time.archived`. `opencode session list` still showed the session.
- Whether the child's permissions equal the parent's was not compared.

### Codex CLI

- Under `workspace-write`, `codex exec fork` failed from the agent's shell: `failed to initialize in-process app-server client: Operation not permitted`. Under `read-only`, the output file could not be created either.
- The mode is not inherited. The parent's last turn ran in `workspace-write`; the child forked without `-s` was read-only and could not write a file.
- `codex exec -s workspace-write fork` let the child write its file, but `git add` failed on `.git/worktrees/<name>/index.lock` with `Operation not permitted`. **A headless Codex child cannot commit** without wider access, which the procedure forbids.
- `codex exec resume <child-id>` continued the same thread with its context.
- `codex archive <child-id>`, run outside the sandbox, moved the child's record to `archived_sessions`.
- The app-server method `thread/name/set` set the title, and `thread/read` returned it with `forkedFromId` equal to the parent.

## Not run

| Check | Surfaces |
|---|---|
| Launch from an interactive session, with the provider's approval prompt | All three CLIs, Codex above all |
| `SendMessage` and `notify_when_idle` between parent and child | Claude CLI |
| The child's permissions compared with the parent's | opencode |
| `codex queue` to a running child | Codex CLI |
| `claude attach` to answer a prompt, and a commit by a child in the prompting mode | Claude CLI |
| Running the fork in the background of the agent's shell | opencode |
| Archiving a child from the parent | Claude Desktop, Codex Desktop |
| A whole sprint merged by the parent | All surfaces |
| The whole attended flow | Codex Desktop, run by the user |

## Stage 5: forks on Autopilot (not run)

Stage 5 of `docs/development/plan-sprint-forks-on-autopilot.md` probes the grant mechanism of ADR-0133,
one surface per change, with the user present. Nothing here has been run. A surface is enabled only
after its probe passed, and the first failed probe leaves that surface disabled. Codex CLI cannot fork.

| # | Probe | Surfaces |
|---|---|---|
| 1 | The marker is the first line of the brief, and the fork's UserPromptSubmit hook fires with its own session ID and reads the brief unchanged. A relayed message may carry the prefix `Another Claude session sent a message:`; check it both as the creation prompt and as a message | Claude Desktop, Claude CLI, opencode, Codex Desktop (Codex: the `turn_id` at prompt time) |
| 2 | The fork is not reported as a sub-agent (no `agent_id`, `agentId` or `parent_id`; opencode has no `parentID`) | All four |
| 3 | A grant redeems once; a second use of the same brief fails | All four |
| 4 | The child's `start` is claimed by its own guard hook and binds to its branch and worktree; the guard, a permission denial and the Stop continuation work in the child | All four |
| 5 | The parent wakes from `children --wait` without its run being paused | All four |
| 6 | Two dependent sprints finish, with one merge conflict and one parent stopped midway | All four, one surface at a time |
| 7 | The fence: an ended child session can only read and report, and takes no write until the user types in it or its deadline passes. Check with a write attempt after `end`, before and after a user message, and after a finished background task or other host notice, which must not lift it | All four |
| 8 | `devteam autopilot delegate --revoke` ends a running child (`stopped`, its commits kept) and revokes an unused grant (`revoked`); the child's turn stops at its next Stop | All four |

Probes 7 and 8 replace the earlier open point about a child stopped mid-turn. Enable no surface until
they pass as well as probes 1 to 6.
