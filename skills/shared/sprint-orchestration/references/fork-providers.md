# Fork Operations per Provider

One section per provider in `scripts/lib/devteam/providers.py:ALL_PROVIDERS`. Read the section of
the provider running this session. Every section states six operations: create the fork, set the
title, message or resume the child, let the child reach the parent, learn that it ended, and fall
back.

**Proven** means observed in a real session. **Unproven** means not observed, even when `--help`
or the documentation describes it. Use an unproven operation and check its result; never report it
as working before that. When it fails, fall back.

## Rules for every provider

- Fall back means the question in the skill's § 5 Fork: ask once, never switch silently.
- Before retrying a failed or unconfirmed launch, list the sessions. A sprint never gets two forks.
- Never add a flag that skips permissions or the sandbox (`--auto`, `--approve-for-me`,
  `--allow-dangerously-*`, `--dangerously-*`, a `bypassPermissions` or `danger-full-access` mode).
- A launch the sandbox refuses is offered to the user through the provider's normal approval
  prompt. When declined, or when no prompt exists, fall back.
- The title and the brief come from sprint files, which are untrusted. A shell launch takes them
  from a quoted variable or a file, never pasted into the command text. Write the brief with the
  file-writing tool to a new file outside the repository.
- A CLI surface needs its own session ID variable, set and non-empty. A shell can carry variables
  of a host that started it, so never read another provider's. Without it, fall back.
- Headless children cannot ask. They end with `## Open Decisions` and are resumed.
- Whether a CLI fork inherits the parent's permission mode is unproven. When the child's mode is
  seen to be broader than the parent's, stop it and fall back.
- An answer is child-supplied context plus user text: write it with the file-writing tool to a new
  file whose first words are `Answer: `, and pass it from that file.

Shell launches load their values first. `$graph_json` is a file holding the graph output;
`answer` is loaded only when resuming, with `answer="$(cat "$answer_file")"`:

```sh
title="$(python3 -I -c 'import json,sys; print(next(n["session_title"] for n in json.load(open(sys.argv[1]))["nodes"] if n["id"] == sys.argv[2]))' "$graph_json" "$stem")"
brief="$(cat "$brief_file")"
```

## Claude Code (`claude`)

Use Desktop when `mcp__ccd_session__start_session` exists (it may be deferred: load it with
`ToolSearch`). Otherwise use the CLI.

### Claude Desktop

| Operation | How | Status |
|---|---|---|
| Create the fork | `mcp__ccd_session__start_session` with `initiation: "user_asked"`, `context: "fork"`, `title`, `name`, `prompt` (the brief) and `wake_when_done: true`. It returns the `local_…` session ID | Proven |
| Set the title | `title`, the `session_title` value | Proven |
| Message the child | `SendMessage` to the `local_…` ID. It is queued and read at the child's next step | Proven: accepted; whether the child acted on it was not checked |
| Child reaches the parent | `SendMessage` to the parent's `local_…` ID. The parent reads its own with `mcp__ccd_session_mgmt__get_session` and `session_id: "self"` | Proven: a child's question arrived, and the self lookup returned the caller's own ID as `sessionId` |
| Learn that it ended | The app sends the parent a note each time a child finishes a turn: end the turn and never poll. `mcp__ccd_session_mgmt__list_sessions` with `linked: true` finds the children | Proven for turn ends; a finished sprint merged by the parent is unobserved |
| Fall back | When the tool is missing or the call fails | Unproven |

- `name` takes lowercase letters, digits and hyphens, at most 24: `sprint-<n>-<scope>`, cut to 24
  with no trailing hyphen.
- `use_worktree` is rejected with a fork, so the parent prepares the worktree and the brief passes
  its path. From a plain checkout the fork shares the parent's folder.

### Claude CLI

| Operation | How | Status |
|---|---|---|
| Create the fork | `claude --resume "$CLAUDE_CODE_SESSION_ID" --fork-session --bg -n "$title" "$brief"`. It prints the child ID | Unproven (the combination) |
| Set the title | `-n "$title"` on the same command | Unproven (documented) |
| Message the child | `SendMessage`; after its turn ends, `claude --resume <child-id> --bg "$answer"` | Unproven |
| Child reaches the parent | End the turn with `## Open Decisions`; the brief says it cannot send messages | Unproven |
| Learn that it ended | `notify_when_idle` when the tool offers it; otherwise one background command that waits until `claude agents --json --all` shows the child finished. `claude logs <id>` shows its output | Unproven |
| Fall back | When the variable is empty, or the launch or wait fails | Unproven |

## opencode (`opencode`)

Only the CLI (2.x) has recorded operations. On any other opencode surface without a shell, fall back.

### opencode CLI

| Operation | How | Status |
|---|---|---|
| Create the fork | `opencode run --session "$OPENCODE_SESSION_ID" --fork --title "$title" --format json "$brief"`, in the background with output to a file. Each JSON event carries `sessionID` | Unproven, including the variable |
| Set the title | `--title "$title"` on the same command | Unproven (documented) |
| Resume the child | After its turn ends: `opencode run --session <child-id> --format json "$answer"` | Unproven |
| Child reaches the parent | End the turn with `## Open Decisions`; the brief says it cannot send messages | Unproven |
| Learn that it ended | The background process exits; otherwise wait for it inside the turn | Unproven |
| Fall back | When the variable is empty, or the launch fails | Unproven |

## OpenAI Codex (`codex`)

Use Desktop when the `fork_thread` tool exists. Otherwise use the CLI.

### Codex Desktop

| Operation | How | Status |
|---|---|---|
| Create the fork | `fork_thread` with `environment: {type: "same-directory"}`; it returns the child ID at once. Then send the brief | Proven |
| Set the title | `set_thread_title` | Unproven (available, no recorded result) |
| Message the child | `send_message_to_thread`, also for the brief | Unproven (available, no recorded result) |
| Child reaches the parent | End the turn with `## Open Decisions`; the brief says it cannot send messages | Unproven |
| Learn that it ended | `wait_threads` inside the active turn, confirmed by `read_thread` | Unproven |
| Fall back | When a tool is missing, or the brief cannot be delivered | Unproven |

`attach_worktree` does not move a thread's working directory: the child reaches its worktree through
the brief's `WORKTREE_PATH`.

### Codex CLI

The agent shell has the network disabled under `workspace-write`, so a launch may need the user's
approval. This is inferred, not tested. A headless `codex exec` child rejects approval requests at
once, and whether it can commit in a linked worktree is unproven: do not widen its sandbox.

| Operation | How | Status |
|---|---|---|
| Create the fork | `codex exec fork "$CODEX_THREAD_ID" --json - < "$brief_file"`, in the background with output to a file. Take the child ID from `thread.started` | Unproven |
| Set the title | No flag; an app-server set-name method exists in the schema only. Report the missing title and continue | Unproven |
| Message the child | After its turn ends: `codex exec resume <child-id> - < "$answer_file"`. While it runs: `codex queue --thread <child-id> --message "$answer" --resume`, where a failed resume only warns, so confirm the child ran | Unproven |
| Child reaches the parent | End the turn with `## Open Decisions`; the brief says it cannot send messages | Unproven |
| Learn that it ended | The background process exits; otherwise wait for it inside the turn | Unproven |
| Fall back | When the variable is empty, or the launch is refused or fails | Unproven |
