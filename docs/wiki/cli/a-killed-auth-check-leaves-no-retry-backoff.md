# A killed auth check leaves no retry backoff, so the app times out on every retry

**Origin:** Desktop app stuck on "Your account could not be checked" while `devteam auth check` passed in a terminal | 2026-12-04
**Tags:** last_online_attempt, claim_refresh_attempt, should_refresh, RETRY_AFTER_FAILURE_SECONDS, auth check, timeout, SIGTERM, desktop app

> The app kills `devteam auth check` after 30 s. If the kill lands before a failed online refresh is recorded, no backoff exists, so every retry goes online and times out again. `claim_refresh_attempt` stamps the attempt before the network call. Do not move that stamp after the network result.

---

## What it is

`devteam auth check` checks the signed-in account. For a usable cached license, it refreshes online about once every 24 hours. The desktop app runs this command from `authCheck` in `app/src/cli/accountOperations.ts` with a 30 s timeout, and retries once on timeout.

## How it works

1. `_resolve` in `scripts/lib/devteam/auth.py` reads the cached entitlement. It calls `session.should_refresh` to decide whether an online check is due.
2. If the cached license is usable, `claim_refresh_attempt` in `scripts/lib/devteam/auth_session.py` runs under the session lock. It re-checks `should_refresh` and writes `last_online_attempt` before the network call. Only one process wins a due refresh.
3. The online call can take up to `TOTAL_DEADLINE` (20 s, `scripts/lib/devteam/integrations/http.py`). The session lock waits up to `LOCK_TIMEOUT` (45 s).
4. On a `DevteamError`, `note_failed_attempt` stamps `last_online_attempt`. `should_refresh` then skips online checks for `RETRY_AFTER_FAILURE_SECONDS` (900 s) while the attempt is newer than `last_online_check`.

## Gotchas

- A process killed by SIGTERM never reaches step 4. Without the step-2 stamp, nothing records the failure, and each retry repeats the same 30 s wait.
- Unusable caches (`needs_online_check`, `invalid`, `trial_expired`, `banned`) skip the claim and go online on every call by design.
- The retry works only because step 2 wrote the stamp first. Moving the stamp after the network result brings back the stuck screen.

## How to diagnose

| Check | Where |
|-------|-------|
| Online attempt and reason | `devteam auth status --json`, fields `online.attempted` and `online.reason` |
| Last check time | `last_online_check` and `last_online_attempt` in the same output or the session meta file |
| App log | `~/Library/Logs/Dev Team Agents/main.log` on macOS |

If `last_online_attempt` is missing or older than `last_online_check`, the stamp never landed, and the backoff is not active.

## References

- `scripts/lib/devteam/auth.py` (`_resolve`), `scripts/lib/devteam/auth_session.py` (`should_refresh`, `claim_refresh_attempt`, `note_failed_attempt`)
- `tests/test_auth_review_fixes.py` (`RoutineRefreshClaimTest`)
- `app/test/accountOperations.test.ts` (`authCheck timeout retry`)
