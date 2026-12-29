# Fork Surfaces on Autopilot

What differs from `references/fork-providers.md` on the autopilot route. Every operation not listed
here (the title, the session listing, archiving, fallback) is the attended section's. Read it too.

**Enablement is not in this file.** Ask the CLI: `devteam autopilot surfaces --json` gives each
surface's `supported` and `enabled` and the reason. Every surface is disabled until its live probe
passed with the user (`docs/development/sprint-fork-provider-probes.md`, stage 5). Nothing below
says a surface works.

## Surface names

`delegate --surface` takes the name, one per row below. A surface that the CLI does not list is not
used.

| Surface | Provider | Delegate name | Fork creation on this route |
|---|---|---|---|
| Claude Desktop | `claude` | `claude-desktop` | `mcp__ccd_session__start_session`, the brief as its creation `prompt` |
| Claude CLI | `claude` | `claude-cli` | `claude --resume … --fork-session --bg --permission-mode manual`, the brief as its prompt argument |
| opencode CLI | `opencode` | `opencode` | `opencode run --session … --fork --format json`, the brief as its message |
| Codex Desktop | `codex` | `codex-desktop` | `fork_thread`, then the brief by `send_message_to_thread` |
| Codex CLI | `codex` | `codex-cli` | Not supported. The CLI refuses the grant (`surface_unsupported`) |

## Rules that differ

- **The marker is the first line of the prompt that the hook reads.** On Claude Desktop, send the
  brief as the creation `prompt`, not in a later `SendMessage`: a relayed message may carry a prefix
  such as `Another Claude session sent a message:`. Whether the prefix breaks the redemption is a
  probe (stage 5, probe 1). Until it passes, the surface stays disabled.
- **Codex Desktop:** the attended route sends the brief after `fork_thread`. On this route the brief
  is the prompt the hook reads, so the same first-line rule applies. The probe decides whether
  `send_message_to_thread` counts as that prompt.
- **Claude CLI:** the brief is a prompt argument, so the marker is the first character of its first
  line. Keep the `--permission-mode manual` rule of the attended section. A child's prompt that
  needs a permission is denied and parked, not answered.
- **opencode:** a fork must carry no `parentID`. A fork with one is refused as a sub-agent. Check
  this in the probe before enabling.
- **Every surface:** create the fork within the grant's 10 minutes. Launch it after
  `delegate`, never before. A launch that a sandbox refuses goes to the user through the provider's
  normal approval prompt, as the attended section says; declined means the sprint is parked.
- The brief never goes into a command line that a log keeps. Write it with the file-writing tool to
  a new file in the scratchpad, pass the file, and remove the file after the launch. The token
  appears only in that file and in the prompt.

## Read the child's report

The parent needs the child's final message (its review and test results). An ended child is fenced but
still readable; the parent never writes to it. Each surface reads it
differently. Every entry is unproven: read the result and check it against the child's head before
using it. When the message cannot be read, the parent runs the checks itself (`forks-on-autopilot.md` § 5).

| Surface | How the parent reads the final message | Status |
|---|---|---|
| Claude Desktop | The session's last assistant message through `mcp__ccd_session_mgmt__get_session` or `list_events` for the child's `local_…` ID | Unproven |
| Claude CLI | `claude logs <short-id>` for the child's output | Unproven |
| opencode | The `message` events of the child's output file | Unproven |
| Codex Desktop | `read_thread` for the child's ID, the last assistant turn | Unproven |

## Status of each surface on this route

| Surface | Status here |
|---|---|
| `claude-desktop`, `claude-cli`, `opencode`, `codex-desktop` | Disabled in `SURFACES` until probed. Every operation of this route is unproven |
| `codex-cli` | Unsupported (ADR-0130). Never fork a sprint from a Codex CLI session |
