# ADR-0125: devteam teardown reuses git cleanup and docker and adds a narrow local process stop

**Date:** 2026-12-25  
**Status:** Accepted  
**Deciders:** dev-team-agents maintainers  
**Applies to:** `commands/teardown.md`, `scripts/lib/devteam/git_cleanup.py`, `scripts/lib/devteam/worktree_use.py`, `scripts/lib/devteam/docker.py`, `scripts/lib/devteam/local_process.py`, `scripts/lib/devteam/temp_files.py`, `scripts/lib/devteam/permissions.py`

Amends [ADR-0084](0084-devteam-git-cleanup-removes-stale-branches-and-worktrees-after-a-preview-and-an-explicit-confirmation.md), [ADR-0081](0081-devteam-docker-attributes-compose-stacks-to-bound-checkouts-by-label-and-never-acts-on-what-it-cannot-attribute.md) and [ADR-0032](0032-bind-writes-provider-native-ask-rules-for-integration-writes.md).

## Context

Finished work leaves four kinds of leftovers: merged branches, linked worktrees, Docker stacks and local
processes such as dev servers. `devteam git cleanup` and `devteam docker` already remove the first three,
each on its own and with no fixed order between them. Nothing handles a process whose folder is about to
disappear or is already gone.

The user asked for one command, `/devteam:teardown`, that removes merged branches without a question, and
everything else after one. Removing the question raises the cost of a wrong candidate, so the evidence
rules have to be stricter than when a user reviewed every line.

The contract is [`docs/specs/teardown.md`](../../specs/teardown.md).

## Decision

1. **A command over existing leaves.** `/devteam:teardown` runs `devteam git cleanup`, `devteam docker` and
   the new `devteam process`. There is no `devteam teardown` leaf and no second implementation of any rule.
2. **Fixed order:** processes, stacks, worktrees, branches, orphans. A process or stack needs its folder to
   be identified and taken down, and a checked-out branch can only leave after its worktree.
3. **Merged branches go without a question from the command, with stricter proof.** A pull request merged
   into the default branch at the same SHA needs no idle wait, including when the branch is also merged by
   ancestry. Ancestry alone still waits 7 days. Protected and conventional long-lived branches are never
   candidates, local or remote: a `develop` merged into `main` satisfies every merge test.
4. **Worktrees and stacks need one confirmation.** The 7-day wait is dropped only when the pull request
   merged at the worktree's SHA. A worktree in use by a live autopilot run, sprint run, agent session or
   editor is skipped, and a recent record that cannot be read counts as in use.
   The "All Docker" scope adds the idle and orphan stacks of every bound project to that confirmation. Idle
   means attributed and with every container `exited`, `created` or `dead`. The command picks them from
   `docker status --all` and takes each down with `docker down --if-idle`, which reads the containers again and
   refuses a stack in use, always keeping volumes. A running stack is touched only when it belongs to a worktree
   being removed.
5. **Volumes are their own question, default keep.** `docker down --volumes` works only for a worktree's
   isolated stack. It removes the volumes that `docker clean` would (label, `<project>_` prefix, no other
   user) and does not call `compose down -v`, which also removes volumes with a fixed `name:` that another
   stack may own.
6. **`devteam process list` and `devteam process stop`.** Processes are attributed by working directory only,
   never by port or name. SIGTERM goes to single PIDs, never a process group, and is never followed by
   SIGKILL. Each item carries an identity checked again right before the signal. Agents, editors, terminals,
   shells, machine services, other users' processes and the caller's own process tree are never offered.
7. **Fail closed, by platform.** Linux reads `/proc`; macOS reads `lsof` and `ps`. Windows reports processes
   as not checked, because reading another process's working directory there means reading its memory. When
   processes cannot be checked, `git cleanup` keeps the 7-day wait even with a merged pull request.
8. **Ask rules stay.** `devteam process stop` joins them on every provider, and `git cleanup --apply` and
   `docker down` keep theirs. "Without a question" describes the command: the provider still shows its own
   prompt.
9. **Unattended runs only take inventory.** `/devteam:merge` and `/devteam:sprint` get one closing line that
   names the command. No hook or other command calls it.
10. **Names that are unsafe in a shell line are never offered.** The agent writes the command lines, so a branch
    outside `[A-Za-z0-9._/+@-]`, or a path with a quote, backtick, `$` or control character, is skipped as
    `unsafe_name` by the CLI, and the command single-quotes every argument.
11. **Session temporary folders, `devteam temp`.** A folder is known only from the structured
    `scratchpadDirectory` field of a Claude Code transcript, never from a path in text. An ended session's folder
    is removed when every session recording it belongs to a bound project in scope, has no running process and
    has been idle for over 24 hours, and nothing inside changed in that time. The current session's folder is
    emptied, and only when the session id is proved by its registered process being the caller's nearest agent.
    Folders holding a worktree or a process's working directory, outside `<temp>/claude-<uid>`, not named
    `scratchpad` or not owned by the user are never deleted, and links are never followed. Codex and opencode
    keep no such record (their local data was inspected, keys only), so they are reported as not checked.
    `temp clean --apply` joins the ask rules on every provider.

## Consequences

### Positive
- One pass removes what a finished task left behind, in an order that works.
- The desktop app's cleanup gains the protected-branch and in-use guards, because it uses the same leaf.

### Negative
- Some real leftovers are not listed: a process started from another folder with a path argument, or
  anything on Windows.
- A branch named like a long-lived one (`staging`, `beta`) is never offered, even when it is finished.
- The preview makes one more GitHub read, for protected branches.

### Neutral
- A container started between the `--if-idle` read and Compose acting is still stopped, with volumes kept.
- A branch with another character (a non-ASCII letter, for example) has to be deleted by hand.
- On macOS there is a short gap between the identity check and the signal. On Linux a pidfd closes it.
- Without GitHub access, protection is judged by name only.
- The temporary-folder source is an undocumented Claude Code record. If it changes, nothing is listed.
- Temporary files of Codex and opencode, and those no transcript attributes, stay.

## Alternatives Considered

| Alternative | Why rejected |
|-------------|-------------|
| A `devteam teardown` leaf | Repeats three sets of rules, and one ask rule would hide what is being removed |
| Shell steps with `lsof` and `kill` in the command | No identity recheck, no ask rule, and different behavior per provider |
| Matching processes by port | A port says nothing about which checkout started the process |
| `compose down -v` | Removes volumes with a fixed name that another stack may own |
| SIGKILL after a grace period | Can corrupt a local database; the process is reported instead |
| Dropping the ask rule for merged branches | Weakens a guard that does not depend on the agent (ADR-0032) |

## Amendment (2026-12-27)

On Windows, git cleanup probes a worktree folder by renaming it away and back before it removes it. The reasons are:

- `in_use`: the probe's rename is refused because a process holds the folder. Nothing is removed.
- `restore_failed`: the folder was renamed away and the rename back still fails after about 4 s of retries. It is reported at once, and the user must restore the folder by hand.
- `partially_removed`: `git worktree remove` failed after some files were deleted. It is not Windows-only and does not come from the probe. It is reported only when the folder remains and its `.git` link is gone.
- Any other rename error gives `use_unknown`.

`git worktree remove` can half-delete a folder that a process holds open, so cleanup never relies on it alone for a held folder.
