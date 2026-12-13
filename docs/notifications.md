# Notifications

Catalog of every notification Dev Team Agents raises: its code, level, message, the event that triggers it, and how often it can repeat.

---

## Index

- [How a Notification Reaches the User](#how-a-notification-reaches-the-user)
- [Title and Message](#title-and-message)
- [Click Actions](#click-actions)
- [Session Start](#session-start)
- [End of Turn](#end-of-turn)
- [Waiting for You](#waiting-for-you)
- [Task Board](#task-board)
- [Autopilot](#autopilot)
- [Backlog Summary Banner](#backlog-summary-banner)
- [Thresholds](#thresholds)
- [Suppression](#suppression)
- [Related Documents](#related-documents)

---

## How a Notification Reaches the User

```text
hook ──devteam_notify──▶ <state-dir>/notifications.jsonl ──devteam notifications watch──▶ desktop app ──▶ native notification + bell
```

Hooks raise notifications; agents never do. `scripts/hooks/lib/notify.sh` is the only writer of the queue. The desktop app streams the queue, shows each record as a native OS notification, and keeps it in the bell. The same hooks and queue serve Claude Code, Codex and opencode (ADR-0017).

Windows uses the system `Notification.IM` sound and macOS uses `Ping`; Linux keeps its desktop
default. System volume and focus settings remain authoritative. Pause suppresses the banner and
sound, a backlog summary sounds once, and critical Windows notices remain dismissible reminders.

---

## Title and Message

The record carries no title: the app picks it from the `code` (ADR-0078, `app/src/shared/notificationActions.ts`).

| Notice | Banner title |
|---|---|
| About a project (every code except `update.*`) | `<Project name> \| Dev Team Agents` |
| About the install: `update.available`, `update.applied` | `Dev Team Agents` |
| Backlog summary | `Dev Team Agents` |

What tells notifications apart is:

| Field | Meaning |
|---|---|
| `code` | Stable identifier a client switches on. The message may change; the code does not |
| `level` | `info`, `warning` or `critical`. A `critical` banner stays on screen until dismissed where the OS allows it |
| `message` | Rendered by the hook in the user's `language` (`en`, `pt-BR`, `es`; others fall back to English) |

The messages below are the English versions. `<…>` marks a value filled in at runtime.

---

## Click Actions

Decided by the app from the `code`, the same way for the native banner and for the bell.

| Code | A click… |
|---|---|
| `update.available` | Opens the app with the update banner: "Version `<new>` available" and an **Update now** button that runs `devteam update`, with a loading state. Nothing installs until the button is pressed |
| `health_check.never` | Opens the project's page and starts the health check (`devteam doctor <path>`) with a loading state. The page also has a **Health check** button to run it again |
| `update.applied` | Opens the app |
| Any other code | Opens the notice's project |

`devteam doctor <path>` stamps `last_health_check` in the project's `state.json`, so `health_check.never` stops after a check run from the app.

The app asks GitHub for the newest release (`devteam update --check`) once when its main screen opens and again after a click on `update.available`, so the banner is there while an update is pending. Without the app, `devteam notifications list` shows the same messages; "Click here" then has no target, and `devteam update` or `/devteam:health-check` does the same work.

---

## Session Start

Raised by `scripts/hooks/session-start.sh` when a session opens.

| Code | Level | Message | Trigger | Repeats |
|---|---|---|---|---|
| `update.available` | info | "Version `<new>` available! Click here to update." | The update-check interval (`update_check_interval_hours`) has passed and GitHub has a newer release. In a bound project it is always raised: auto-update never runs there (ADR-0071). In a v2 install, only when `auto_update` is off or the automatic update failed | Once per new version |
| `update.applied` | info | "App updated to `<new>`!" | The automatic update succeeded. That happens only in a v2 install, whose queue the app does not read, so the app never shows it today | Once per new version |
| `docs.session_summary_stale` | warning | "It has been `<N>` days since the last Session Summary entry, update it when you can." | The newest entry in `session-summary.md` is older than `docs_stale_after_days` | Once per day |
| `health_check.never` | warning | "The health check has never been run on this project! Click here to run it." | No health check was ever recorded (neither `/devteam:health-check` nor `devteam doctor <path>`), and the project is in use (`docs/project.md` or a session summary exists) | Once per day |
| `layout.upgrade_available` | info | "This project still keeps its memory in .dev-team-agents/user-data — run `devteam upgrade` to move it into the store. Nothing moves until you do." | A bound project whose memory still lives inside the project | Once per day |

Links materialized as plain files raise no notification: the agent gets the `[DEVTEAM:SYMLINK_BROKEN]` marker at session start and tells the user in the session.

---

## End of Turn

Raised by `scripts/hooks/stop/04-notifier.sh` after each turn.

| Code | Level | Message | Trigger | Repeats |
|---|---|---|---|---|
| `context.warning` | warning | "`<session>` is approaching its context window limit (≈`<N>`%). Consider /compact or a new session." | Context usage, measured from the transcript, reaches `context_window_percent_warning` | Once per session, expires after 2 h |
| `context.critical` | critical | "`<session>` is at ≈`<N>`% of its context window. Run /compact now or start a new session to keep answers reliable." | Context usage reaches `context_window_percent_limit` | Once per session, expires after 2 h |
| `session.uncommitted` | info | "You ran `<N>` actions and have not committed them yet, consider making a commit." | All three at once: turns ≥ `session_no_commit_turns`, `HEAD` unchanged since the session started, and a dirty working tree | Once per session |
| `tip.daily` | info | "Tip: `<tip of the day>`" | First Stop of the day. Tips rotate by day of month from `scripts/hooks/stop/tips/tips.<lang>.txt` (15 per language) | Once per day |

Context usage is measured against the running model's window: `model_max_tokens` when positive, else what the provider reports, else `scripts/lib/model-context.json` (ADR-0074). When the transcript cannot be read, a turn-count heuristic (100% ≈ 45 turns) is used instead. `<session>` names the session as in [Waiting for You](#waiting-for-you); without a session id the message starts at "Context window".

---

## Waiting for You

Raised by `scripts/hooks/session-waiting.sh` when a session stops for its user (ADR-0080). `<session>` is the session's title cut to 15 characters and quoted, else the first 8 characters of its id, as in the task-board notices.

| Code | Level | Message | Trigger | Repeats |
|---|---|---|---|---|
| `session.waiting` | info | Question: "`<session>`: `<question>`", with "(+`<N>`)" when more questions follow. Approval: "`<session>` is waiting for your approval to run `<tool>`: `<command>`" (Claude Code names no command) | A question tool runs (Claude Code `AskUserQuestion`, Codex `request_user_input`, opencode `question`), or an approval prompt opens (Claude Code `permission_prompt` after ~6 s, Codex `PermissionRequest`, opencode `permission.asked`). Never in an unattended workflow run | Once per prompt, expires after 1 h |

The question and the command are cut to 100 characters. Claude Code also shows its own notice for the same prompt; turn it off in Claude's settings to get one banner.

---

## Task Board

Raised through `scripts/hooks/lib/task-board.sh`. These messages name the session by its provider title, quoted and cut to 15 characters, or by the first 8 characters of its id when it has no title.

| Code | Level | Message | Trigger | Raised by | Repeats |
|---|---|---|---|---|---|
| `tasks.session_done` | info | "Session "`<title>`": every task is done." | The session's last open task was completed, or a review pass released the last task in review | `post-tool-use/01-task-board.sh`, `pre-tool-use/04-task-board.sh`, `stop/00b-task-board.sh` | Once per session |
| `tasks.review_findings` | warning | "Session "`<title>`": the review found `<N>` issue(s); the tasks stay in review." | A review window ended with `findings > 0` in its `review-result` marker | `post-tool-use/01-task-board.sh` (agent result), `stop/00b-task-board.sh` (command or prompt review) | Once per review window |
| `tasks.pr_created` | info | "Session "`<title>`": PR #`<number>` created." (GitLab: "MR !`<number>`") | A PR or MR was created successfully | `stop/00b-task-board.sh` | Once per PR/MR |
| `tasks.session_abandoned` | warning | "Session "`<title>`" ended with `<N>` task(s) still open." | The session ended with open tasks. Claude Code and Codex only: opencode has no session-end event | `session-end.sh` | Once per session |

---

## Autopilot

Raised when an autopilot run ends (ADR-0089). A click opens the project.

| Code | Level | Message | Trigger | Raised by | Repeats |
|---|---|---|---|---|---|
| `autopilot.finished` | info when the run ended `done`, otherwise warning | "Autopilot run finished (`<reason>`): `<done>`/`<total>` steps done, `<decisions>` decision(s) to review." | An autopilot run ends | `devteam autopilot end`, or the Stop hook's `stop-check` | Once per run (dedupe key `autopilot.finished:<run_id>`), expires after 72 h. `suppress_notifications` applies |

---

## Backlog Summary Banner

When the app finds **more than three** queued notifications (what piled up while it was closed), it shows one summary banner instead of one per record. Every record still lands in the bell.

| Part | Content |
|---|---|
| Title | "Dev Team Agents" |
| Body | "`<N>` notifications from `<projects>`. They are all in the bell." When a `critical` record is among them, its message leads the body and the banner stays on screen |

This text is produced by the app itself, in English.

---

## Thresholds

Defaults come from `scripts/lib/preferences-defaults.json`.

| Preference | Default | Used by |
|---|---|---|
| `context_window_percent_warning` | `55` | `context.warning` |
| `context_window_percent_limit` | `65` | `context.critical` |
| `model_max_tokens` | `0` (auto) | `context.*` — a positive number pins the window size |
| `session_no_commit_turns` | `8` | `session.uncommitted` |
| `docs_stale_after_days` | `30` | `docs.session_summary_stale` |
| `update_check_interval_hours` | `24` | `update.*` |

---

## Suppression

`suppress_notifications` is applied by `notify.sh` before anything is queued:

| Value | Behavior |
|---|---|
| `false` (default) | Queue all |
| `true` | Queue none |
| `["info"]` | Skip only the listed levels |

`update.available` ignores the level list and is skipped only by `true`: with `auto_update` off it is the one way a user learns a fix shipped.

The app's **Pause** silences banners for that app session only; paused notifications still land in the bell.

---

## Related Documents

- [`CLAUDE-md/notifications.md`](../CLAUDE-md/notifications.md) — record format, queue, channels and context estimation (contributor reference)
- [`skills/shared/notifier/SKILL.md`](../skills/shared/notifier/SKILL.md) — canonical code table and how a hook raises a new notification
- [User Preferences](user-preferences.md) — every preference key, including the thresholds above
- [ADR-0017](development/adrs/0017-notifications-are-delivered-by-the-desktop-app-through-a-machine-local-queue.md) — why notifications go through the desktop app
- [ADR-0078](development/adrs/0078-notification-titles-and-click-actions-are-chosen-by-the-desktop-app-from-the-notification-code.md) — banner titles and click actions
- [ADR-0074](development/adrs/0074-the-context-window-notifier-measures-against-the-running-model-s-window.md) — how the context window is measured
