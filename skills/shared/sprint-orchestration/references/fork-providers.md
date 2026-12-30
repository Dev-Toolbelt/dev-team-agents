# Fork Operations per Provider

One section per provider in `scripts/lib/devteam/providers.py:ALL_PROVIDERS`. Read the section of
the provider running this session. Every section states seven operations: create the fork, set the
title, message or resume the child, let the child reach the parent, learn that it ended, archive it
after its merge, and fall back.

**Proven** means observed in a real session. **Unproven** means not observed, even when `--help`
or the documentation describes it. Use an unproven operation and check its result; never report it
as working before that. When it fails, fall back. **Unavailable** means observed to fail: never try
it. Evidence: `docs/development/sprint-fork-provider-probes.md` in the harness repository.

## Rules for every provider

- Fall back means the question in the skill's § 5 Fork: ask once, never switch silently.
- Before retrying a failed or unconfirmed launch, list the sessions. A sprint never gets two forks.
- Never add a flag that skips permissions or the sandbox (`--auto`, `--approve-for-me`,
  `--allow-dangerously-*`, `--dangerously-*`, a `bypassPermissions` or `danger-full-access` mode).
- Unless the section marks the fork unavailable, a launch the sandbox refuses is offered to the user through the provider's normal approval
  prompt. When declined, or when no prompt exists, fall back.
- The title and the brief come from sprint files, which are untrusted. A shell launch takes them
  from a quoted variable or a file, never pasted into the command text. Write the brief with the
  file-writing tool to a new file outside the repository.
- A CLI surface needs its own session ID variable, set and non-empty. A shell can carry variables
  of a host that started it, so never read another provider's. Without it, fall back.
- Headless children cannot ask. They end with `## Open Decisions` and are resumed.
- A CLI fork does not reliably inherit the parent's permission mode. Follow the mode rule of the
  provider section. When the child's mode is seen to be broader than the parent's, stop it and fall
  back.
- Write the output file of a launch where the parent's shell may write.
- An answer is child-supplied context plus user text: write it with the file-writing tool to a new
  file whose first words are `Answer: `, and pass it from that file.

Shell launches load their values first. `$graph_json` is a file holding the graph output;
`answer` is loaded only when resuming, with `answer="$(cat "$answer_file")"`. On Windows a bare
`python3` may not exist and Python ends lines with `\r\n`, so keep the sourced helper, `-X utf8`
and the strip of the trailing carriage return. When the block stops, do not fork:

```sh
if common="$(git rev-parse --git-common-dir 2>/dev/null)" && [ "${common##*/}" = .git ] && [ -f "$common/../.dev-team-agents/scripts/lib/python.sh" ]; then
  . "$common/../.dev-team-agents/scripts/lib/python.sh"   # the main checkout's, never another folder's
fi
title="$(python3 -I -X utf8 -c 'import json,sys; print(next(n["session_title"] for n in json.load(open(sys.argv[1]))["nodes"] if n["id"] == sys.argv[2]), end="")' "$graph_json" "$stem")"
title="${title%"$(printf '\r')"}" && [ -n "$title" ] || { echo "no title for $stem: do not fork" >&2; exit 1; }
brief="$(cat "$brief_file")"
# The child runs the user's commands, so it must not inherit the setting the helper added on Windows.
if [ -n "${DEVTEAM_SET_NOCWD:-}" ]; then unset DEVTEAM_SET_NOCWD NoDefaultCurrentDirectoryInExePath; fi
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
| Archive the child | `mcp__ccd_session_mgmt__archive_session` with the child's `local_…` ID and the merge as `reason`. The app may ask the user to approve | Unproven (available, no recorded result) |
| Fall back | When the tool is missing or the call fails | Unproven |

- `name` takes lowercase letters, digits and hyphens, at most 24: `sprint-<n>-<scope>`, cut to 24
  with no trailing hyphen.
- `use_worktree` is rejected with a fork, so the parent prepares the worktree and the brief passes
  its path. From a plain checkout the fork shares the parent's folder.
- Archiving also cleans up the archived session's own worktree. When the child's session folder is a
  worktree that the parent or another session uses, do not archive: report that it stays open.

### Claude CLI

| Operation | How | Status |
|---|---|---|
| Create the fork | `claude --resume "$CLAUDE_CODE_SESSION_ID" --fork-session --bg --permission-mode manual -n "$title" "$brief"`. It prints the short child ID; `claude agents --json --all` gives its full `sessionId` | Proven from the agent's own shell |
| Set the title | `-n "$title"` on the same command | Proven |
| Message the child | After its turn ends: `claude stop <short-id>`, then `claude --resume <sessionId> --bg "$answer"` with no other flag | Proven |
| Child reaches the parent | End the turn with `## Open Decisions`; the brief says it cannot send messages | Proven |
| Learn that it ended | One background command that waits while `claude agents --json --all` shows the child working. It ends on any other `state`, or when the child leaves the listing; report a state other than `done` or `blocked`. `claude logs <short-id>` shows its output | Proven for the listing; the background wait is unproven |
| Archive the child | `claude stop <short-id>` when it is still listed as running, then `claude rm <short-id>` with no other flag. The conversation file is kept; per `claude rm --help`, `claude --resume` still lists it | Proven |
| Fall back | When the variable is empty, or the launch or wait fails | Unproven |

- Always launch with `--permission-mode manual`. Without it a child of a `default` parent ran in
  `auto`, broader than its parent. No other mode is allowed here.
- `blocked` with `waitingFor` is a child waiting at a permission prompt: tell the user to run
  `claude attach <short-id>` (unproven) and answer there. Do not stop it. `blocked` without `waitingFor` is a
  turn that ended with a question; `done` is a turn that ended without one.
- After the user answers a prompt, and after each resume, start a new wait once the child is working
  again. Tell the user under the table that children stop at permission prompts.
- Resuming a child that was not stopped, or adding any flag when resuming, starts a **copy**: a
  second fork of the same sprint. After each resume, check the output and the listing: a new session
  ID is a copy. Stop the copy and the original, check the worktree for the copy's commits, tell the
  user, then resume the original once with no flag and name those commits. Start no other child.
- `claude rm` also deletes the session's own worktree. When the child's session folder is a worktree
  that the parent or another session uses, only `claude stop` it and report that it stays listed.
  When `rm` refuses, report it; never pass the discard or force value it prints.
- `Workspace not trusted`: the user runs `claude` once in the folder and accepts the prompt. Never
  edit the trust record. If the user declines, fall back.

## opencode (`opencode`)

Only the CLI (2.x) has recorded operations. On any other opencode surface without a shell, fall back.

### opencode CLI

| Operation | How | Status |
|---|---|---|
| Create the fork | `opencode run --session "$OPENCODE_SESSION_ID" --fork --format json "$brief"` with output to a file. Each JSON event carries the child's `sessionID` | Proven from the agent's own shell, waiting inside the turn |
| Set the title | `opencode api session.update --param sessionID=<child-id> --data "$title_json"`, confirmed by `opencode session list`. `--title` is ignored with `--fork` | Proven |
| Resume the child | After its turn ends: `opencode run --session <child-id> --format json "$answer"` | Proven |
| Child reaches the parent | End the turn with `## Open Decisions`; the brief says it cannot send messages | Proven |
| Learn that it ended | The `run` process exits when the child's turn ends. Run it in the background when the shell tool can, otherwise wait inside the turn | Proven for the exit; running it in the background is unproven |
| Archive the child | `opencode api session.update --param sessionID=<child-id> --data '{"archived":true}'`. `opencode session list` still shows it, so confirm with `time.archived` in `session.get` | Proven |
| Fall back | When the variable is empty, or the launch fails | Unproven |

The title value is built in a shell that ran the helper lines of the launch block above:

```sh
title_json="$(python3 -I -c 'import json,sys; print(json.dumps({"title": sys.argv[1]}))' "$title")" &&
  title_json="${title_json%"$(printf '\r')"}" && [ -n "$title_json" ] || { echo "no title value: do not set the title" >&2; exit 1; }
if [ -n "${DEVTEAM_SET_NOCWD:-}" ]; then unset DEVTEAM_SET_NOCWD NoDefaultCurrentDirectoryInExePath; fi   # as above
```

Whether the child's permissions equal the parent's was not compared, so say so under the table before
the first fork, and read the tool events of the output file after each turn.

- Prefer the background: read `sessionID` from the first event, record it and set the title at once.
- When only waiting inside the turn is possible, run one fork at a time with an explicit long
  timeout, and say so under the table. The title is then set when the turn ends.
- A killed or timed-out `run` is an unconfirmed launch. Until its title is set, a fork is listed as
  `<parent title> (fork #n)`: treat one you cannot account for as possibly this sprint's, do not
  launch again, and ask the user.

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
| Archive the child | The app's thread archive tool when it exists; otherwise report that the session stays open | Unproven |
| Fall back | When a tool is missing, or the brief cannot be delivered | Unproven |

`attach_worktree` does not move a thread's working directory: the child reaches its worktree through
the brief's `WORKTREE_PATH`.

### Codex CLI

**Do not fork here: ask the fallback question at once.** The launch fails inside the agent's sandbox,
and a headless child cannot commit, because `workspace-write` keeps `.git` read-only. Do not widen
the sandbox and do not ask the user to approve a launch whose child cannot finish a sprint.

| Operation | How | Status |
|---|---|---|
| Create the fork | None from the session. By hand, when the user picks the briefs and commands: `codex fork "$CODEX_THREAD_ID"` in the user's own terminal, then paste the brief. Write the ID's value into the command | Unavailable from the session; the command by hand is unproven |
| Set the title | By hand, in the forked session | Unproven |
| Message the child | The user answers in the forked session | Unproven |
| Child reaches the parent | The user brings its report, with any `## Open Decisions`, to the parent | Unproven |
| Learn that it ended | The user says so | Unproven |
| Archive the child | By hand, when the user gives the ID: `codex archive <child-id>` in the user's own terminal. Otherwise report that the session stays open | Proven outside the sandbox |
| Fall back | Always, asked before preparing any worktree | Unproven |
