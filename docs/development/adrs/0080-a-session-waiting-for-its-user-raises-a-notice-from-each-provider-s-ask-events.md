# ADR-0080: A session waiting for its user raises a notice from each provider's ask events

**Date:** 2026-11-30
**Status:** Accepted
**Deciders:** dev-team-agents maintainers
**Related:** [ADR-0017](0017-notifications-are-delivered-by-the-desktop-app-through-a-machine-local-queue.md) (the queue), [ADR-0018](0018-the-task-board-is-captured-by-hooks-into-a-machine-local-per-session-record.md) (the session record whose title names the session), [ADR-0078](0078-notification-titles-and-click-actions-are-chosen-by-the-desktop-app-from-the-notification-code.md) (titles and clicks)
**Applies to:** `scripts/hooks/session-waiting.sh`, `scripts/hooks/pre-tool-use/06-session-waiting.sh`, `scripts/lib/devteam/hooks.py`, `scripts/lib/codex_hooks_merge.py`, `opencode/plugin/dev-team-agents.ts`, `scripts/hooks/stop/04-notifier.sh`

## Context

A session that stops for its user (a question, an approval prompt) was announced only by the
provider's own UI, in the provider's own format. The user wanted the Dev Team Agents banner
instead: `<project> | Dev Team Agents`, with the session's name, cut short, opening the message.
The same name was wanted on the context-window notices, which did not say which session was
filling up.

No provider has one event for "waiting for the user", and each spells the two cases differently.

## Decision

1. **One code, `session.waiting` (`info`), raised by one script**, `scripts/hooks/session-waiting.sh`,
   from these events:

   | Provider | Question | Approval |
   |---|---|---|
   | Claude Code | `PreToolUse` on `AskUserQuestion` | `Notification` with `notification_type: permission_prompt` |
   | Codex | `PreToolUse` on `request_user_input` / `request_user_input_async` | `PermissionRequest` |
   | opencode | `PreToolUse` on `question` (the plugin sends it as `AskUserQuestion`) | plugin event `permission.asked` (and `permission.v2.asked`) |

   Questions arrive through the PreToolUse dispatcher (`pre-tool-use/06-session-waiting.sh`, a bash
   gate on the tool name); approvals through a hook entry of their own on each provider.
2. **The CLI reads the payload; the hook renders.** `devteam tasks waiting` returns the kind, the
   session's label, the tool, the text (cut to 100 characters) and a per-prompt key; the script builds
   the message with `devteam_msg` and queues it, once per prompt, for an hour.
3. **The session's label** is `tasks.label`: the record's title, else the provider's title, cut to 15
   characters and quoted, else the id's first 8 characters, the same rule as the `tasks.*` notices;
   a subagent's child session is named after its parent. The context notices compute it inside the
   notifier's existing python fork, only past the warning level and only while that level's notice
   is not queued yet.
4. **No decision is ever returned.** The script prints nothing and exits 0, so the prompt it announces
   is never blocked or answered by it; it only waits for the CLI to start (about 0.1 s). Nothing is
   raised in an unattended workflow run.

   **Amended 2026-12-01.** Nothing is raised while an autopilot run is active for this session either (ADR-0089). The
   autopilot hooks deny the question or the approval prompt and log it, so the prompt is never shown
   and nobody is waiting for an answer.
5. **One notice per prompt.** Questions are keyed by their call id. An approval with no id of its own
   (Claude Code's `Notification`, a Codex command asked twice in one turn) is keyed by its text and the
   size of the session's transcript, which grows between two prompts and not while one waits; without a
   readable transcript, by the minute it opened in. Claude Code's message names the tool ("…permission to use Bash"), which is
   taken out so the notice is in the user's language.

## Consequences

### Positive
- The user gets one format for every waiting session, on every provider, in the bell too.
- The context notices say which session to compact.

### Negative
- Claude Code's own notice for the same prompt is still shown; the user turns it off in Claude's
  settings to avoid two banners.
- A Codex project hook runs only after the user approves it in `/hooks`.
- Claude Code's `permission_prompt` fires about 6 seconds after the prompt. `PreToolUse` on
  `AskUserQuestion` rests on the hooks reference, which describes a PreToolUse hook answering that
  tool through `updatedInput.answers`; ours returns nothing, so the question is shown as usual.
- opencode's `permission.asked` is read from the 1.18 runtime; its docs do not list it.
- Codex firing `PreToolUse` for `request_user_input` rests on its 0.170 source (the tool takes the
  default function-tool hook payload); its hooks docs do not mention the tool. Re-check it when Codex
  changes which tools reach `PreToolUse`.
- Codex `PreToolUse` on `request_user_input` is read from the 0.170 source (the tool takes the default
  PreToolUse payload); Codex's docs do not mention it.

### Neutral
- A question asked in plain text at the end of a turn raises nothing: only the question tools do.
- The queue has no removal, so an answered prompt's notice stays in the bell until it expires.

## Alternatives Considered

| Alternative | Why rejected |
|-------------|-------------|
| Claude Code `PermissionRequest` | Fires before the prompt is shown, so it announces prompts the user is already looking at |
| Claude Code `idle_prompt` | Fires about 60 seconds after the turn ends, and for any turn, not only one that asked |
| Codex `notify` / TUI notifications | `notify` only reports `agent-turn-complete`; the TUI notifications cannot run a command |
| Resolving the label through a separate `devteam` CLI call from the notifier | A second python fork on a Stop; the notifier's budget is one |
