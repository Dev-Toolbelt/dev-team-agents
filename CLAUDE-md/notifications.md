## Notification System

Hooks raise notifications into a per-project queue; the desktop app shows them as native OS
notifications and in a bell (ADR-0017). Same hooks, same queue, under Claude Code, Codex and opencode.

```
hook ──devteam_notify──▶ <state-dir>/notifications.jsonl ──devteam notifications watch──▶ app
```

### Why not stdout

Every notice used to be a boxed `━━ DEV TEAM AGENTS ━━` banner on stdout. **No provider shows a
hook's stdout to the user**: `SessionStart` stdout is model context, `Stop` stdout is not
displayed. The banner reached the agent at best — which is why `stop/04-notifier.sh` was disabled on
2026-08-06 for "no observed user-visible benefit". It is re-enabled on the new channel. **A hook
never prints a notice to stdout.** The `[DEVTEAM:*]` markers are not notices: they are instructions
to the agent and stay.

### The record

One JSON line, written by `scripts/hooks/lib/notify.sh` — the only emitter:

| Key | Meaning |
|-----|---------|
| `id` | `<epoch>-<pid>-<random>`; the app validates this shape before it reaches argv |
| `ts` | Epoch seconds |
| `project_id` | From `.dev-team-agents/project.json` |
| `session_id` | From `state.json` |
| `level` | `info`, `warning`, `critical` |
| `code` | Stable identifier a client switches on (see the table in `skills/shared/notifier/SKILL.md`) |
| `message` | Rendered by the hook in the user's `language` |
| `dedupe_key` | A record whose key is already queued is not written again |
| `expires_at` | Epoch seconds; `0` = never. Expired records are not reported |

`notifications.jsonl` lives in the project's machine-local state directory (`state-dir`), is
appended to by hooks only, and is capped at 200 lines **by that writer** — append and trim run under a
short `mkdir` lock (`notifications.jsonl.lock`), so two hooks trimming at once cannot lose a line. A
record with a key of the wrong type (`"ts": null`) is skipped like a malformed line, and `notify.sh`
strips control characters that would make a line invalid JSON. Which records the app has
shown is `notifications-seen.json`, written only by `devteam notifications ack` under a lock — the
CLI never rewrites the queue a hook may be appending to. Both are machine-local records.

### Reading it

| Command | What |
|---------|------|
| `devteam notifications list [--project <id>] [--unseen]` | Live records across bound projects, each with `seen` |
| `devteam notifications ack <id>… \| --all` | Mark seen |
| `devteam notifications watch` | Backlog, then each new record, until stdin closes or SIGTERM. `--json` is JSON Lines |

The app runs one `watch` in its **main process** — so it keeps working with the window closed —
restarts it with a doubling backoff (1 s → 60 s, reset only after a child has stayed up 30 s) and a
90 s heartbeat watchdog, shows each record, and acknowledges it on display, one `ack` at a time. A
backlog of more than three records — what piled up while the app was closed — gets one summary banner
titled `Dev Team Agents` instead of one each; every record still lands in the bell.

Native notices use the Dev Team sound on supported targets: Windows uses the system
`Notification.IM` toast sound and macOS uses `Ping`. Linux keeps its desktop default. System
volume and focus settings remain authoritative. Pause suppresses both banner and sound; a backlog
summary produces one sound. Critical Windows notices retain reminder-style persistence and dismissal.

**Title and click action come from the `code`** (ADR-0078, `app/src/shared/notificationActions.ts`):
`<project> | Dev Team Agents` for a project's notice, `Dev Team Agents` for `update.available` and
`update.applied`. A click on `update.available` opens the app's update banner (its button runs
`devteam update`); a click on `health_check.never` opens the project and runs `devteam doctor <path>`;
any other click opens the notice's project. The record carries no title or action field. Every code,
message, trigger and click is cataloged for users in `docs/notifications.md` (+ `.pt-BR.md`). A `watch`
that exits 3 (a store this app may not migrate) is reported as unavailable with the CLI's own words,
not retried.

### Channels

| Hook | Notifications |
|------|--------------|
| `session-start.sh` | Update available/applied, stale session summary, never-run health check, `devteam upgrade` pending. Broken links go to the agent only (`[DEVTEAM:SYMLINK_BROKEN]`) |
| `stop/04-notifier.sh` | Context window warning/critical, uncommitted progress, tip of the day |
| `post-tool-use/01-task-board.sh`, `pre-tool-use/04-task-board.sh` | `tasks.session_done` (info) — a session's last open task was completed; once per session; a pass that releases the last task in review raises it too |
| `post-tool-use/01-task-board.sh`, `stop/00b-task-board.sh` | `tasks.review_findings` (warning) — a review window recorded `findings > 0`; once per window (dedupe key `tasks.review_findings:<session>:<window>`) |
| `stop/00b-task-board.sh` | `tasks.pr_created` (info) — a PR/MR was successfully created; once per PR/MR (dedupe key `tasks.pr_created:<session>:<kind><number>`, lowercase, e.g. `tasks.pr_created:…:pr12` or `tasks.pr_created:…:mr4`) |
| `session-end.sh` | `tasks.session_abandoned` (warning) — the session ended with open tasks; Claude Code and Codex; opencode has no end event |
| `session-waiting.sh` | `session.waiting` (info) — a session stopped for its user: a question tool (`AskUserQuestion`, Codex `request_user_input`, through `pre-tool-use/06-session-waiting.sh`) or an approval prompt (Claude Code `Notification` `permission_prompt`, Codex `PermissionRequest`, opencode `permission.asked`). `devteam tasks waiting` reads the payload; once per prompt (dedupe key `session.waiting:<session>:<key>`), expires after 1 h, never in an unattended run (ADR-0080) |
| `devteam autopilot end`, `stop/` `stop-check` | `autopilot.finished` (`info` when the run ended `done`, otherwise `warning`) — an autopilot run ended, localised en/pt/es with reason, steps done and decisions to review; written by `scripts/lib/devteam/autopilot.py` in the `notify.sh` record format, honours `suppress_notifications`; dedupe key `autopilot.finished:<run_id>`, the record also carries the optional `run_id` and `branch` (kept by the queue reader, additive) and the same two in the message suffix `[run, branch]`, expires after 72 h, `session_id` is the run's session; a click opens the project (ADR-0078, ADR-0089) |

### Suppression

`suppress_notifications`: `false` (all), `true` (none), or a list of levels (`["info"]`), applied by
`notify.sh` before anything is queued. `update.available` is the exception: it ignores the level list
and only `true` silences it, since with `auto_update` off it is the one way a user learns a fix shipped.
The app's **Pause** silences banners for its session only;
paused notices still land in the bell.

### Context Window Estimation

`stop/04-notifier.sh` estimates context usage in one python fork per Stop (the transcript grows every
turn, so reading it is inherent — everything else in the script is bash):

1. **Transcript-based** (primary): reads `transcript_path` from the Stop payload and takes the **last**
   assistant usage entry's `cache_read_input_tokens + cache_creation_input_tokens + input_tokens` —
   with prompt caching that sum is the exact size of the context sent on the most recent call
   (a Codex rollout: `last_token_usage.input_tokens`). Scanned incrementally from a cached byte offset.
2. **Turn-count heuristic** (fallback): `100% ≈ 45 turns`, scaled linearly.

The percentage is taken against the running model's window: `model_max_tokens` when it is a
positive number, else what the provider reports, else the catalog `scripts/lib/model-context.json`.
The order and its sources live in `scripts/lib/devteam/model_context.py` (ADR-0074). A model
whose window is larger than its id says (a 1M beta run without the `[1m]` suffix) needs
`model_max_tokens` pinned.

The message opens with the session's label (`tasks.label`: its title cut to 15 characters and quoted,
else the id's first 8 characters), looked up in the same python fork and only once the context is past
the warning level (ADR-0080). Each level fires **once per session** and expires after 2 hours. The retired
`transcript_multiplier` key is no longer in the schema (see `RETIRED_KEYS` in
`scripts/lib/devteam/prefs.py`).

### Health Check Never Run

`session-start.sh` reads `last_health_check` from `state.json` — written by `/devteam:health-check`
and by `devteam doctor <path>` (the app's Health check button). `health_check.never` when absent but
the project is in motion (`docs/project.md` or a session summary exists), once per day. An old date
raises nothing.

### Uncommitted-Progress Warning

`stop/04-notifier.sh` raises `session.uncommitted` once per session when the turn count reaches
`session_no_commit_turns` (default `8`), `HEAD` still equals the `session_head` that
`session-start.sh` recorded, and `git status --porcelain` is non-empty. The git calls run only once
the turn threshold is reached.

### Tip of the Day

One `info` per day, index `(day_of_month - 1) % 15`, from `scripts/hooks/stop/tips/tips.<lang>.txt`
(one tip per line, 15 lines; `en`, `pt-BR`, `es`; others fall back to English), prefixed with the
localized label `Tip: ` / `Dica: ` / `Consejo: `. After the first Stop
of the day this is a single `grep` for the day's dedupe key — the tip file is not opened.

### Stop Sub-script Convention

Canonical table: `CLAUDE-md/hooks.md`. The notification tier is `04-`: `04-notifier.sh`.
