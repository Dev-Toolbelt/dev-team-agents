# The public privacy policy is built in the site repository, not in this one

**Origin:** Publishing the privacy policy at devteamagents.com/privacy | 2026-11-30
**Tags:** privacy policy, PRIVACY.md, sync-privacy.mjs, devteamagents.com, Cloudflare Worker, GitHub Actions, site repository, data controller, drift

> A change to `PRIVACY.md` in this repository does not reach devteamagents.com until the site repository syncs it. Push this repository's `main` first, then run the sync there.

---

## What it is

The public privacy policy at `https://devteamagents.com/privacy` is built from `content/privacy.md` in the private repository `astrotechsh/dev-team-agents-site`. That file is a copy of this repository's `PRIVACY.md`, with relative `docs/...` links rewritten to absolute GitHub URLs.

The site is a static site (home and `/privacy`), served by an assets-only Cloudflare Worker on `devteamagents.com` and `www`. GitHub Actions deploys it on push to `main`.

## How it works

| Step | Where | Command or effect |
|---|---|---|
| Check drift | Site repository | `scripts/sync-privacy.mjs --check` reports differences without writing. |
| Sync | Site repository | `scripts/sync-privacy.mjs` fetches `PRIVACY.md` from this repository's `main` on GitHub. |
| Publish | Site repository | Push to `main`. GitHub Actions deploys to Cloudflare. |

## Current declared values (2026-11-30)

| Field | Value |
|---|---|
| Data controller | Astrotech Software House LTDA |
| Data protection officer | Kilderson Sena |
| Contact | contato@astrotech.solutions |
| SMTP processor | FABWEB SERVICOS DE INTERNET LTDA |
| Effective date | 2026-11-30 |

## Gotchas

- **Push this repository's `main` before syncing.** The sync reads from GitHub, so an unpushed `PRIVACY.md` change is not picked up.
- **The terms page is not published.** `TERMS.md` still has a liability placeholder that awaits legal review.
- **Open item, pending the user's decision:** the policy should name Cloudflare (site delivery) and PostHog (telemetry) as processors. It should also describe the email HMAC as pseudonymised data. Neither change is made yet.

## References

- `PRIVACY.md`
- `TERMS.md`
- `docs/wiki/supabase/google-oauth-publishing.md` (the Google OAuth consent screen links to this policy)
