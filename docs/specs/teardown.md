---
status: approved
touches: [backend, frontend]
depends_on: [git-cleanup.md, docker-integration.md]
---

## Spec: teardown of finished work

Decision record: [ADR-0125](../development/adrs/0125-devteam-teardown-reuses-git-cleanup-and-docker-and-adds-a-narrow-local-process.md).
Rules already in ADR-0081, ADR-0084 and ADR-0085 still apply and are not repeated here.

### User Story

As a developer who has finished some work, I want one command that removes what it left behind (branches,
worktrees, stacks, processes, the temporary files of sessions) without touching anything still in use.

### Work split

| Piece | Owns |
|---|---|
| A. Git | `git_cleanup.py`, new `worktree_use.py`, `integrations/github.py`, their tests |
| B. Docker | `docker.py`, its tests |
| C. Processes and wiring | new `local_process.py`, all edits to `cli.py`, `permissions.py` and `compat.py` (B's flags included), their tests |
| D. Command and docs, after A to C | `commands/teardown.md` and its registries, `merge.md`, `sprint.md`, `CLAUDE-md/cli.md`, `docs/specs/docker-integration-contract.md`, both READMEs, CHANGELOG |

A and C meet at two functions. Each side mocks the other's until both land; import inside the function to
avoid a cycle.

```python
# worktree_use.py (A): the reason each path is in use; a path that is free is absent
def evidence(root, paths, deadline=None) -> dict   # {realpath: (reason, detail)}

# local_process.py (C): agents and editors whose working directory is in a path
def hosts_in(paths, deadline=None) -> dict | None  # {realpath: ["agent"|"editor", ...]}; None = not checked
```

The parsed arguments C hands to B are `args.volumes` (bool, on `status` and `down`) and `args.expect` (string
or `None`, on `down`). C's entry points are `local_process.cmd_list` and `local_process.cmd_stop`.

All JSON is additive (ADR-0014). `cli.py` parsers keep `allow_abbrev=False`.

### Unsafe names

The agent writes branch names and paths into shell lines, so the CLI never offers an item whose branch name has
a character outside `[A-Za-z0-9._/+@-]`, or whose path holds a quote, backtick, `$` or control character
(`docker.safe_branch`, `docker.safe_path`). The reason is `unsafe_name` and the item is listed as kept:
`git cleanup` in `skipped` (branches, remote branches, worktrees), `docker status --volumes` in
`stacks[].skip_reason`, `docker clean` in `skipped`, `process list` in `skipped[]` and `worktrees[].reason`.

---

## A. `devteam git cleanup`

Flags do not change. A preview is still required, and apply still refuses with exit 2 and `preview_stale`
when the digest differs.

### Branches

| Evidence | Idle wait | `reason` / `pr` |
|---|---|---|
| Merged pull request into the default branch, head SHA equals the tip | none | `pr_merged` / number |
| The same, and also merged by ancestry | none | `merged` / number |
| Ancestry only | 7 days | `merged` / `null` |

- Delete with `-D` only when `pr` is not `null`, otherwise `-d`. The tip check before the delete stays.
- **Protected branches** are skipped as `protected`, local and remote. A branch is protected when one of these
  holds:
  - GitHub lists it as protected;
  - it equals the `worktree_base_branch` preference;
  - its name is `main`, `master`, `trunk`, `develop`, `development`, `dev`, `staging`, `stage`, `homolog`,
    `production`, `prod`, `release` or `beta`, or starts with `release/`.
- The GitHub list is one read, `GET /repos/{owner}/{repo}/branches?protected=true&per_page=100`, through the
  source that supplied the pull requests (`integration` or `gh`). If it fails or returns 100 entries, no branch
  is offered: skip with `protection_unknown`. With no source, only the last two rules apply.
- Apply reads the list again before the first branch delete. The remote delete keeps its own check.

### Worktrees

- No idle wait when the worktree's HEAD equals the SHA of a pull request merged into the default branch **and**
  `hosts_in` returned a result. Otherwise 7 days, as today. `worktrees[].pr` carries the number.
- An idle worktree with unmerged work is still offered with `keeps_branch: true` (ADR-0084, second round).
- A worktree whose checked-out branch is protected (rule above), or is the default branch, is not offered:
  `protected`. When the protected list cannot be read, every other worktree is skipped as `protection_unknown`.
  Both are checked before the `dirty` rule, and apply reads the list again before the first worktree removal.
  A `prunable` entry is not judged: its folder is already gone and pruning deletes no branch.

New skip reasons, checked after `dirty` and before the idle rule, and again right before each removal:

| `reason` | When | `detail` |
|---|---|---|
| `autopilot_run_active` | An active or paused autopilot run works there | run id |
| `sprint_run_active` | A sprint orchestration without `finished_at` has a non-terminal sprint there | run id |
| `session_active` | A session record that has not ended has its `cwd` there, or an `in_progress` task there; or `hosts_in` found an agent or editor | provider or kind |
| `use_unknown` | A run or session record that could still be live cannot be read | `null` |

- "Not ended" is `tasks._session_status`: no `ended_at`, and seen in the last 6 hours. The task board's shorter
  limit for idle sessions does not apply here.
- An unreadable record blocks every worktree while its file changed within that type's live window: 6 hours for
  a session, 48 hours for a run. Older ones are ignored, so a corrupt file does not block forever.
- `hosts_in` returning `None` does not skip a worktree. It only keeps the 7-day wait, so Windows behaves as it
  does today.
- An agent or editor whose working directory cannot be read could be anywhere: the process check counts as not
  run (`processes_checked: false`), and paths where one was found still read `session_active`.

Git cleanup on Windows also reports these reasons for a worktree folder, from the rename probe (ADR-0125 Amendment):

| `reason` | When |
|---|---|
| `in_use` | The probe's rename is refused because a process holds the folder; nothing is removed |
| `restore_failed` | The folder was renamed away and the rename back still fails after about 4 s of retries; reported at once |
| `partially_removed` | `git worktree remove` failed after some files were deleted, the folder remains and its `.git` link is gone. Not Windows-only; not from the probe |
| `use_unknown` | Another rename error from the probe |

### New fields

```json
{
  "use": {"processes_checked": true},
  "after_stack": [{"path": "…", "stacks": ["app-wt-auth-login"], "…": "the other worktrees[] fields"}]
}
```

Each `worktrees[]` and `after_stack[]` entry carries `head`, the commit checked out there.

`after_stack` lists worktrees whose only blocker is `docker_stack_running`, with the same fields as
`worktrees[]`, so the user sees the ignored files before confirming. They stay in `skipped`, are not in the
digest and cannot be applied: take the stack down and preview again.

---

## B. `devteam docker`

### `docker status --volumes`

Read-only. With the flag, each entry of `stacks[]` gains:

```json
"volumes": {"names": ["app-wt-auth-login_db"], "digest": "<64 hex>"}
```

- `null` when the stack does not qualify for volume removal (below) or its volumes could not be read.
- `names` is what `clean` would remove: project label, `<project>_` prefix, not used by any other container.
- `digest` is the SHA-256 of the canonical JSON of project, normalized `working_dir` and sorted names.

### `docker down --path P --project N --volumes --expect DIGEST [--stream]`

Without `--volumes` nothing changes. The canonical form and ask rule stay `devteam docker down`.

A stack qualifies only when its root is a linked worktree or a path in the worktree location, its name equals
the isolated name derived from that root, and no other live worktree derives the same name.

| Refusal | Exit | `details.reason` |
|---|---|---|
| `--volumes` without a valid `--expect`, or `--expect` alone | 2 | `expect_required` |
| The stack does not qualify | 3 | `not_isolated` |
| Another live worktree derives the name, or that cannot be read | 4 | `shared_project_name` |
| The digest differs, or the volumes cannot be read | 4 | `volumes_changed` |

Every refusal comes before anything stops. Then:

1. Run `compose down` without `-v`.
2. If it succeeds, check again that each confirmed volume is unused, and remove it with `docker volume rm`. A
   failed `down` removes no volume.

The body gains `volumes_removed: []`. `volumes_kept` is `false` only when at least one was removed. A volume that
could not be removed goes to `failed[]` with `kind: "volume"` (exit 1). Anonymous volumes and volumes with a
fixed name are kept.

### `docker down --path P --project N --if-idle`

Refuses a stack that is in use: when any container of the Compose project is in a state other than `exited`,
`created` or `dead`, exit 4, `details.reason: "stack_not_idle"`, `details.services`, and nothing is stopped. The
containers are read in the same call, right before `compose down`; a container started between that read and
Compose acting is still stopped. Without the flag nothing changes, and the ask rule of `devteam docker down`
covers both forms. It can be combined with `--volumes`.

Orphans keep using `docker clean --orphans`, unchanged.

---

## C. `devteam process`

### `process list --path P [--worktree W]… [--current] [--all]`

Read-only (`READ_ONLY` in `compat.py`). Each flag adds to what is listed:

| Flag | `scope` | Lists processes whose working directory is |
|---|---|---|
| none | `orphan` | in this project's worktree location, in a folder that no longer exists |
| `--all` | `orphan` | the same, for every bound project |
| `--worktree W` | `worktree` | in linked worktree `W` of this project |
| `--current` | `checkout` | in the checkout at `--path`, excluding worktrees below it |

```json
{
  "available": true, "reason": null, "platform": "darwin", "source": "lsof",
  "processes": [{
    "pid": 4242, "ppid": 4240, "id": "<64 hex>", "scope": "worktree", "project_id": "…",
    "root": "/abs/worktree", "cwd": "/abs/worktree/web", "name": "node",
    "command": "node vite --token [redacted]", "started_at": "2026-12-25T10:00:00Z", "ports": [5173]
  }],
  "worktrees": [{"path": "/abs/worktree", "reason": null, "detail": null}],
  "skipped": [{"pid": 4300, "root": "/abs/od'd", "reason": "unsafe_name"}],
  "unchecked": {"unreadable": 0, "uncertain": 0},
  "truncated": false
}
```

- `worktrees[]` has one entry per `--worktree`. `reason` is `null`, a reason from `worktree_use.evidence`, or
  `not_a_worktree`. When it is not `null`, none of that worktree's processes are listed.
- `ports` is informative, `null` when not read, and never used for attribution.
- `id` is the SHA-256 of PID, start time, working directory, executable and the redacted command.
- `command` goes through `docker.mask_log_lines` and is cut to 300 characters. Environments are never read.
  The value of a secret flag (password, `--requirepass`, token, secret, API, access or private key, credential,
  `--auth`) is redacted: one argument on Linux, up to the next flag on macOS. A password may start with `-`.
- A full-table `ps` read that fails is `proc_unavailable`; a row without an executable is left out.
- At most 200 processes; `truncated` says there were more.
- When unavailable: exit 0, `available: false`, and `reason` is `unsupported_platform`, `lsof_missing`,
  `proc_unavailable`, `running_as_root` or `timeout`.

### Attribution

Use `docker.norm`, `docker.within` and `Checkout.locate`; the deepest root wins. An orphan needs all of these:

- the working directory is inside a bound project's worktree location, and `lstat` says it does not exist (any
  other error is a doubt);
- the checkout and the worktree location are readable;
- `git worktree list` works, and no live worktree contains the path.

In doubt, leave the process out and count it in `unchecked.uncertain`.

### Never offered

- PID 1 or lower, and any process whose real or effective user is not the caller's.
- The caller, its ancestors, and every descendant of its nearest agent ancestor. The command stops what this
  session started by the handle it holds.
- Agents (`claude`, `codex`, `opencode`), editors and IDEs, terminals, multiplexers, `ssh`, shells, `git`, `gh`,
  `docker` and `devteam`. Match the executable's name and, for an interpreter, the script it runs.
- Any descendant of an agent or editor with no shell in between, such as an MCP or language server.
- Executables in `/System`, `/usr/libexec`, `/usr/sbin`, `/sbin` or a macOS `.app`; on Linux, processes in a
  `system.slice` service or in another mount namespace (containers).
- One exception to the `.app` rule: a macOS framework Python (Homebrew, python.org, the command line tools),
  whose executable is `…/Python[3].framework/Versions/<v>/Resources/Python.app/Contents/MacOS/Python`. A Python
  bundled inside another `.app` stays excluded, and `/System` still applies.

### Reading each platform

| | Linux | macOS | Windows |
|---|---|---|---|
| Working directory | `/proc/<pid>/cwd` | `lsof -w -a -u <uid> -d cwd -FpnDi` | not read |
| Start time | `/proc/<pid>/stat` with the boot time | `ps -o lstart=` with `LC_ALL=C`, to the second | not read |
| Deleted folder | the link ends in ` (deleted)` | `lsof` still prints the old path, with exit 0 and no mark | not read |
| Folder recreated at the same path | the ` (deleted)` mark while the path exists | device and inode differ from `stat` | not read |
| Recheck and signal | same pidfd when available | recheck, then `kill`; a short gap remains | none |

A recreated folder is a doubt, not a match. The macOS deletion and recreation behavior was confirmed on
Darwin 25.5.

Not checked on any platform: a process started elsewhere that serves the checkout through an argument
(`php -S -t <path>`), and one that changed its working directory. These are absent, not counted.

### `process stop --path P [--worktree W]… [--current] [--all] --process PID:ID…`

Write. `--process` is repeatable. The command line must start with `process stop` (otherwise exit 2,
`non_canonical`). Unavailable is exit 3 with the reason above. No `--process` is exit 2, `nothing_selected`; a
malformed one is exit 2, `invalid_process`.

There is no digest over the whole list: processes start and end all the time, so it would nearly always be
stale. The `id` pins each item instead.

1. List again with the same flags. An item that is not there is `skipped` as `not_in_preview`; one with a
   different `id` is `skipped` as `identity_changed`; one in a worktree now in use is `skipped` as `in_use`.
2. Signal parents before children. Right before each signal, read user, start time, working directory, executable
   and full command again, and compare them with step 1.
3. Send SIGTERM to that PID only. No process group, no SIGKILL, no `sudo`.
4. Wait up to 5 seconds in all. A failed read during the wait is not `done`: the PID must be gone.

```json
{"results": [{"pid": 4242, "status": "done", "reason": null}], "counts": {"done": 1, "skipped": 0, "failed": 0}}
```

| `status` | `reason` |
|---|---|
| `done` | `null`, or `already_exited` |
| `skipped` | `not_in_preview`, `identity_changed`, `in_use` |
| `failed` | `still_running`, `permission_denied` |

Exit 0 with failed items, like `git cleanup`; callers read `counts`.

### Ask rules

Add `devteam process stop` to `LOCAL_WRITE_PREFIXES` and to the Codex rules, with `process list` as the example
that does not match. The Codex reason for `docker down` also mentions volumes. No existing rule is removed or
narrowed. `process stop` is a write in `compat.py`; both leaves need the registry.

---

## D. `/devteam:teardown`

| Mode | When | Difference |
|---|---|---|
| Manual | The user typed it | Everything below |
| Internal | Another command runs it with `internal` | Project scope, no scope question, no processes of the current checkout, no folder of the current session |
| Unattended | Any autopilot run is live on this checkout, or nobody can answer | Inventory only: previews and a table, no write, branches included |

Every name and path argument is written in single quotes.

1. **Scope** (manual): "Only this project" (recommended) or "All Docker: idle and orphan stacks of all bound
   projects". The second adds the idle stacks, orphan stacks and orphan processes of every bound project, this
   one included. Git stays on the current project. Other projects' running stacks, and their processes whose
   folder still exists, are left alone.
2. **Inventory:** `git cleanup`, `docker status --volumes`, `docker clean --orphans`, and `process list` with one
   `--worktree` per entry of `worktrees[]` and `after_stack[]` that is not `prunable`, plus `--current` in manual
   mode. Drop a worktree for which `process list` gives a reason. "All Docker" adds `--all` to `docker status`,
   `docker clean` and `process list`, and offers the **idle** entries of `stacks[]`: every service is `exited`,
   `created` or `dead`, `config_files` is not empty and `shared_name` is false. Any other state, `paused` and
   `restarting` included, counts as running and is not offered. `temp list` (§ E) is part of the inventory, with
   `--current` in manual mode and `--all` for "All Docker", which then covers temporary folders too.
3. **Show** one table per kind. Worktrees show their ignored-file count, secret-looking names and nested
   repositories. Do not list branches or processes left out for lack of proof. Say in one line when processes or
   Docker were not checked, and why.
4. **Confirm once** the worktrees, their stacks and processes, the idle stacks (each with its project), the
   orphans and the temporary folders (each with its size): "Remove all listed", "Choose items", "Only the merged branches". Nothing but branches to remove: skip
   this step.
5. **Volumes:** a separate question naming each volume and that its data cannot be recovered. Default: keep. It
   covers stacks of removed worktrees and orphans only. Idle stacks always keep their volumes.
6. **Processes of the current checkout** that this session did not start (manual only): a separate multiple-choice
   question with nothing selected.
7. **Apply in order:**
   1. Processes: what this session started in a removed worktree, by its own handle (`preview_stop`, the background
      task), then `process stop`.
   2. Preview `git cleanup` again and leave the stacks of worktrees now in use or kept. Stacks of the other
      confirmed worktrees, running or not: `docker down`, with `--volumes --expect` only after a yes in step 5.
      Then the confirmed idle stacks: `docker down --path <checkout_root> --project N --if-idle`, never with
      `--volumes`. A `stack_not_idle` refusal means it is skipped and reported.
   3. Worktrees and branches: preview `git cleanup` again, then one `--apply` with the confirmed worktrees and the
      local and `deletable` remote branches shown in step 3 that still have the same SHA. The branch of an
      `after_stack` entry with `keeps_branch: false` counts as shown, at its `head`. The CLI removes worktrees
      first.
   4. Orphans: `docker clean --apply --orphans --project N` (`--volumes` only after a yes), only with at least one
      confirmed `--project`.
   5. Temporary folders, last: `temp clean --apply` with the confirmed `--folder` items.

   `git cleanup --apply`, `process stop` and `temp clean` are not run with nothing selected.
8. **Report** what was removed, by kind, and what failed or stayed and why. Name the volumes that were kept: once
   their stack is gone no `devteam` command lists them. Say when their names could not be listed.

Branches are not numbered under "Choose items", but an explicit request to keep one is honored, and the command
says so.

Rules for step 7:

- An idle stack is always taken down with `--if-idle`, so one started after the inventory is refused by the CLI.
- A worktree whose process or stack could not be stopped is not removed.
- After the second preview, apply only worktrees that were confirmed and whose `path`, `branch` and ignored-file
  count did not change. Anything new waits for the next run.
- On `preview_stale`, preview, compare and apply once more; a second one is reported.
- A provider prompt the user denies is a "no" for that step. Never try another form.

The current checkout's own stack is offered only when it is idle and the scope is "All Docker". Stopping a running
one is `/devteam:down`. `merge.md` and `sprint.md` get one closing line naming the command and do not run it.

---

## E. `devteam temp`

### Source

The only source of a folder is the structured field `attachment.snapshot.scratchpadDirectory` of a record of
type `attachment` in a Claude Code transcript (`<config>/projects/<slug>/**/*.jsonl`, where `<config>` is
`~/.claude` and `CLAUDE_CONFIG_DIR`). A path mentioned in a message or a tool result, or the same key anywhere
else, is never read. A temporary file no record attributes is not listed.

Codex and opencode are reported as `not_checked`: their local records (Codex rollout files, the opencode
database) hold no per-session temporary folder. Their providers still get the command and the ask rule, and
see the folders Claude Code sessions left.

### `temp list --path P [--current] [--all]`

Read-only. `--all` covers every bound project. `--current` adds this session's own folder.

```json
{
  "available": true, "reason": null,
  "providers": {"claude": "checked", "opencode": "not_checked", "codex": "not_checked"},
  "folders": [{"path": "/private/tmp/claude-501/s/1/scratchpad", "id": "<64 hex>", "kind": "ended",
               "bytes": 2048, "files": 3, "repositories": 0, "sessions": 1,
               "last_activity": "2026-12-23T10:00:00Z", "project_id": "…"}],
  "kept": [{"path": "…", "reason": "session_live"}],
  "current_session": {"offered": false, "reason": "not_requested"},
  "bytes_total": 2048
}
```

- `ended`: every session that records the folder belongs to a bound project in scope (by the `cwd` of its
  transcript), is not live, and its transcripts, sub-agents included, have been idle for more than 24 hours.
  Nothing inside the folder changed in the last 24 hours either. The folder is removed.
- `current`: the last folder recorded by the current session. It is emptied and stays.
- The current session is `CLAUDE_CODE_SESSION_ID`, accepted only when that session's registered process is the
  nearest agent above the caller. Otherwise `current_session.reason` is `session_unknown` or `no_record`.
- Live means a `<config>/sessions/<pid>.json` entry names the session and the PID runs.
- For `current`, any other session recording it must also be idle for 24 hours.
- A recorded folder is judged only when it is named `scratchpad`, lies under `<system temp>/claude-<uid>` and
  no component below that root is a symlink. Anything else is not listed.
- An empty folder is not listed.

`kept[]` reasons:

| `reason` | When |
|---|---|
| `unsafe_name` | The path fails the unsafe-character rule |
| `session_live` | A live session records it (for `current`, another one) |
| `recent_activity` | A recording session (for `current`, another one), or a file inside an `ended` folder, changed in the last 24 hours |
| `process_inside` | A process's working directory is in it |
| `worktree_inside` | It holds a registered worktree, a `.git` file, or a git directory with linked worktrees |
| `not_owned` | The folder or something in it belongs to another user |
| `mount_inside` | Something in it is on another device |
| `too_large` | More than 200 000 entries, 100 levels, or the time budget |
| `unreadable` | It could not be read |

Unavailable is exit 0, `available: false`, with `unsupported_platform` (Windows), `running_as_root`,
`lsof_missing`, `proc_unavailable`, `timeout`,
`process_unreadable` (an agent or editor whose working directory cannot be read), `worktrees_unreadable`
(`git worktree list` failed for a bound checkout inside a repository), `sessions_unreadable` (no session registry, or an entry that
cannot be read) or `transcripts_unreadable`.

### `temp clean --apply --path P [--current] [--all] --folder ID:PATH…`

Write. The command line must start with `temp clean --apply` (otherwise exit 2, `non_canonical`). No
`--folder` is exit 2, `nothing_selected`; a malformed one is exit 2, `invalid_folder`; unavailable is exit 3.

It lists again with the same flags and skips an item that is now kept (with that reason), not there
(`not_in_preview`) or has another `id` (`identity_changed`). The `id` of an `ended` folder covers its path,
device, inode, sessions and newest file; that of the `current` one only path, device and inode, because the
running session keeps writing. Right before each delete, live sessions, transcripts and process directories are
read again and the opened folder's device and inode are compared with the listed ones; a change skips it as
`session_live`, `recent_activity`, `process_inside` or `identity_changed`. Deletion walks directory descriptors opened without following links: a link is
removed, never entered. The current folder is done last.

```json
{"results": [{"path": "…", "status": "done", "reason": null}],
 "counts": {"done": 1, "skipped": 0, "failed": 0}, "bytes_removed": 2048}
```

`failed` has `remove_failed`. Exit 0, like `process stop`.

`devteam temp clean --apply` joins the ask rules on every provider; `temp list` matches no rule.

### Limits

- A live session that records no folder, but uses one another session recorded, is only protected by the
  24-hour file rule and the process rule.
- A session or process that starts between that last read and the delete, or during it, is not seen.
- Registered worktrees and the files of an `ended` folder are not read again at that point; a `.git` file met
  during the delete is left.

---

## Acceptance Criteria

| ID | Given | Then |
|---|---|---|
| T1 | A branch whose pull request merged today at the same SHA, also merged by ancestry | Offered with no wait |
| T2 | A branch merged by ancestry only, 3 days idle | Skipped, `recent_activity` |
| T3 | `develop` merged into `main` through a pull request at the same SHA | Skipped, `protected`, local and remote |
| T4 | The protected list cannot be read | No branch is offered |
| T5 | A clean worktree at the SHA of a pull request merged today | Offered; with processes not checked, `recent_activity` |
| T6 | A worktree with a paused autopilot run, or an agent running in it | Skipped with the matching reason, at preview and at apply |
| T7 | A recent session record that cannot be parsed | Every worktree is skipped, `use_unknown` |
| T8 | A worktree blocked only by its running stack | In `after_stack` with its ignored files; not in `worktrees` |
| T9 | `docker down --volumes` on the main checkout's stack | Exit 3, `not_isolated`, nothing stopped |
| T10 | An isolated stack that declares a volume with a fixed name | That volume is kept |
| T11 | A volume added after `docker status --volumes` | Exit 4, `volumes_changed`, nothing stopped |
| T12 | A dev server whose worktree folder was deleted | Listed as `orphan`; stopped with SIGTERM |
| T13 | The folder was deleted and created again | Not listed; counted as uncertain |
| T14 | A shell and a language server in a named worktree | Neither is listed |
| T15 | The PID now belongs to another process | Skipped, no signal sent |
| T16 | A process that ignores SIGTERM | `failed`, `still_running`; no SIGKILL; its worktree stays |
| T17 | A command line with a password | Redacted in every output |
| T18 | Windows | `process list` exits 0 with `unsupported_platform`; `git cleanup` keeps today's waits |
| T19 | Each provider in `ALL_PROVIDERS` | Has the ask rule for `process stop` and keeps the existing ones |
| T20 | An unattended run | No write command runs |
| T21 | "All Docker" with another project's stack fully stopped | Offered in the confirmation; taken down, volumes kept |
| T22 | "All Docker" with another project's stack that has one running, paused or restarting container | Not offered, not touched |
| T23 | A confirmed idle stack started before its turn | Skipped and reported |
| T24 | "Only this project" | No idle stack is offered beyond those of removed worktrees |
| T25 | A clean, merged linked worktree with a protected branch checked out | Skipped, `protected` |
| T26 | A dev server run by a macOS framework Python, and a GUI app | The server is listed; the app is not |
| T27 | A folder recorded by a session that ended and has been idle over 24 hours | Listed with its size; removed |
| T28 | A folder also recorded by a live session, or by one idle for less than 24 hours | Kept, not removed |
| T29 | A path only mentioned in a message or a tool result | Not listed |
| T30 | The current session, proved | Listed with `--current`; emptied, the folder stays |
| T31 | A session id inherited by another agent, or none | The current folder is not offered |
| T32 | A folder holding a worktree or a process's working directory | Kept |
| T33 | A link inside a folder | Removed; its target is untouched |
| T34 | Each provider in `ALL_PROVIDERS` | Has the ask rule for `temp clean --apply`; codex and opencode records are `not_checked` |
