# ADR-0078: Notification titles and click actions are chosen by the desktop app from the notification code

**Date:** 2026-11-30
**Status:** Accepted
**Deciders:** dev-team-agents maintainers
**Amended by:** [ADR-0095](0095-autopilot-runs-are-isolated-per-worktree-and-branch-and-bound-to-the-caller-s.md) (decision 2: the record may carry the optional `run_id` and `branch` keys)
**Amends:** [ADR-0017](0017-notifications-are-delivered-by-the-desktop-app-through-a-machine-local-queue.md) (the banner title and what a click does), [ADR-0071](0071-the-v2-installer-never-runs-in-a-bound-project-and-hook-auto-update-is-notify-only-there.md) decision 3 (the update notice no longer names `devteam update`)
**Applies to:** `app/src/shared/notificationActions.ts`, `app/src/main/notifications.ts`, `app/src/renderer/UpdateBanner.tsx`, `app/src/cli/operations.ts`, `scripts/lib/devteam/doctor.py`, `scripts/hooks/lib/update-check.sh`, `scripts/hooks/session-start.sh`

## Context

ADR-0017 had the app title every banner with the project's name and open that project on a click.
Two notices asked the user to do something the app could not do for them: `update.available` named
a terminal command, and `health_check.never` named a slash command that only an agent session runs.
Update notices also carried a project's name although the install they talk about belongs to the
machine. Three notices were dropped from the catalog at the same time: `symlinks.broken` (the agent
already gets the `[DEVTEAM:SYMLINK_BROKEN]` marker), `docs.project_stale` and `health_check.stale`.

## Decision

1. **Title.** `<project name> | Dev Team Agents` for a project's notice, `Dev Team Agents` for a notice
   about the install (`update.available`, `update.applied`) and for the backlog summary banner.
2. **The app decides by `code`.** The queue record gains no field: hooks raise the same record under
   every provider, and the code is already the stable key clients switch on (ADR-0017). The mapping
   lives once, in `app/src/shared/notificationActions.ts`, and the banner and the bell both use it.

   **Amended 2026-12-06 by ADR-0095.** The record may now carry the optional `run_id` and `branch`
   keys, listed in `notifications.OPTIONAL_KEYS`. They are additive: they say which autopilot run
   raised an `autopilot.finished` notice. The title and the click action are still chosen from `code`
   alone.
3. **Click actions.**
   - `update.available` opens the app with an update banner whose button runs `devteam update`.
     Nothing installs from the click itself.
   - `health_check.never` opens the project and starts `devteam doctor <path>` there, with a loading
     state. The project screen also gets a Health check button. Unlike an update, the click is the
     consent: the notice text asks for exactly this run, it touches one project, and `doctor` only
     makes additive repairs (No-Destruction Rule). An update moves every unpinned project, so it
     waits for the banner's button.
   - Any other project notice opens its project; `update.applied` opens the app.
4. **`devteam doctor <path>` stamps `last_health_check`** in the project's `state.json`, the key
   `/devteam:health-check` already writes, so the notice stops after a check from the app. A
   malformed `state.json` is left untouched and never fails the diagnosis.
5. **`update` joins the app's gated commands**, with `--check` as its only flag. `update` itself
   runs only from the banner's button. The read-only `update --check` runs once when the app's main
   screen opens, so the banner is there while an update is pending, and again after a click on
   `update.available`. It is one GitHub request per app start; the hooks' own check keeps
   `update_check_interval_hours`.

## Consequences

### Positive
- The two actionable notices can be acted on from the click, without a terminal or an agent session.
- The record format, the `--json` contract and the hooks' provider parity are unchanged.

### Negative
- `doctor` checks the store, the bind and the links, not everything `/devteam:health-check` covers.
  A doctor run still counts as a health check for the notice.
- A user with links materialized as plain files no longer gets a system notification; only the agent
  is told, at session start. The check covers the `.claude/` links only, the ones Claude Code loads.
- The notices say "Click here", which means nothing to a reader of `devteam notifications list`
  without the app.
- `update.applied` is raised only where the hook auto-update runs, which is never in a bound project
  (ADR-0071), and the app reads bound projects only. Its title and click are defined for completeness.

### Neutral
- The app's own UI text (banner, button, summary body) is English; notice messages stay in the
  user's `language`, rendered by the hooks.

## Alternatives Considered

| Alternative | Why rejected |
|-------------|-------------|
| An `action` field in the queue record | Every hook would write it, under every provider, for a decision only the app acts on; the code already identifies the notice |
| Run `/devteam:health-check` headless from the click | Minutes and tokens for a notice; `doctor` answers in seconds and the user can still run the full check in a session |
| Install the update straight from the click | A click on a banner is not consent to change every unpinned project; the button is |
