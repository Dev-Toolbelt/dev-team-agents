# A GitHub 403 is often the anonymous rate limit

**Origin:** Windows app update check failed with a 403 and offered no way out | 2026-12-16
**Tags:** electron, updater, GitHub API, 403, 429, x-ratelimit-remaining, rate limit, anonymous, appUpdater.ts, rate-limit, update_app_rate_limited, releases page, error snapshot, releaseUrl

> A 403 or 429 from the GitHub API is a rate limit when `x-ratelimit-remaining` is `0`. Classify it by that header, not by the status, and give the user the releases page.

---

## What it is

Anonymous calls to the GitHub REST API share a per-IP quota. A machine on a shared network can spend it, and the call then fails with a 403 that looks like a permissions error. Before the fix, the updater reported only the status and offered no action.

## How it works

`app/src/main/appUpdater.ts` checks the status and the header together and throws `GitHubRateLimitError`. The error snapshot then carries `code: 'rate-limit'` and `releaseUrl`. `preflightRestriction` in `integratedUpdateRuntime.ts` returns `update_app_rate_limited` before it runs the trust checks, so the rate limit is never reported as a trust problem.

## Gotchas

- Read the header. A 403 without `x-ratelimit-remaining: 0` is still a real refusal.
- Do not retry in a loop: the quota resets on GitHub's schedule, not the app's.

## Source References

- `app/src/main/appUpdater.ts`, `app/src/main/integratedUpdateRuntime.ts`
- `docs/development/integrated-updater-contract.md` § User-facing status
