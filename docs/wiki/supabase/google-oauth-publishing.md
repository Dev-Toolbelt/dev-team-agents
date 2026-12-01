# Google OAuth app stays in Testing until its policy URLs and domains verify

**Origin:** Publishing the Google sign-in OAuth app for the hosted Supabase project | 2026-11-30
**Tags:** supabase, Google OAuth, Google Auth Platform, In production, Testing, brand verification, privacy policy, authorized domains, Search Console

> While the Google OAuth app is in Testing, only listed test users can sign in with Google. Moving it to In production needs a real home page and privacy policy URL, and a logo adds brand verification that the Supabase redirect domain cannot pass.

---

## What it is

Google sign-in for the hosted Supabase project uses a Google OAuth app in the Google Auth Platform. The app starts in **Testing**. Google moves it to **In production** only after the app passes its publishing checks.

## How it works

| Requirement | Effect |
|---|---|
| Home page URL and privacy policy URL | Required before publishing. The Publish button stays disabled and shows a message saying so. A parked domain page is not a real policy. |
| Testing status | Only listed test users can sign in with Google. |
| App logo | Makes brand verification mandatory before publishing. |
| Brand verification | Requires proof of ownership (Google Search Console) for each authorized domain. |
| Redirect domain `<project-ref>.supabase.co` | Belongs to Supabase. We cannot verify it, so a logo blocks publishing. |

## Decision (2026-11-30)

Published **without a logo**. Settings:

| Field | Value |
|---|---|
| Home page | `https://devteamagents.com` |
| Privacy policy | `https://devteamagents.com/privacy` |
| Authorized domains | `<project-ref>.supabase.co`, `devteamagents.com` |
| Scopes | `openid`, `userinfo.email`, `userinfo.profile` |
| Terms of Service link | Empty until a lawyer reviews the terms |

The scopes are non-sensitive, so Google requires no app verification.

## Gotchas

- **Adding a logo reopens brand verification.** Plan the Search Console ownership proof before uploading one.
- **The Terms of Service link stays empty** until the terms are reviewed. Do not link the draft.
- **Use `<project-ref>` in docs.** Never write the real project ref.
- **The privacy policy is served from the site repository.** See `docs/wiki/security/privacy-policy-is-published-from-the-site-repo.md`.

## References

- `docs/wiki/supabase/hosted-config-push.md`
- `docs/wiki/security/privacy-policy-is-published-from-the-site-repo.md`
