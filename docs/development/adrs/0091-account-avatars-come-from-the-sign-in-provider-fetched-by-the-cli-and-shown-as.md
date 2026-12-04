# ADR-0091: Account avatars come from the sign-in provider, fetched by the CLI and shown as data URLs

**Date:** 2026-12-03  
**Status:** Accepted  
**Deciders:** dev-team-agents maintainers  
**Amends:** [ADR-0029](0029-mandatory-accounts-owned-by-the-cli-licensed-through-a-signed-offline-entitlement.md) § 2 — the avatar is no longer initials only  
**Applies to:** `scripts/lib/devteam/auth_avatar*.py`, `app/src/main/accountAvatar*.ts`, `app/src/renderer/account/AccountMenu.tsx`, `app/src/renderer/account/IdentityHeader.tsx`  

## Context

ADR-0029 § 2 renders the account avatar from the user's initials, "because a remote image would need
`img-src` to widen". Users who sign in with Google or GitHub already have a picture there and expect to
see it in the desktop app.

The constraints that decision protected still hold:

- The app talks only to the CLI (ADR-0011, ADR-0015). The renderer's CSP is `img-src 'self' data:` and
  `connect-src 'none'`, and the app makes no network request of its own.
- The account backend is GoTrue (ADR-0029 § 1). Its `user_metadata` is user-writable, so nothing in it
  is trusted. The provider identity data (`identities[].identity_data`) is written from the provider's
  answer at sign-in or link time.
- `auth check` and `auth status` run on hot paths and inside hooks. They must stay offline-cheap.
- `MACHINE_LOCAL_RECORDS` (ADR-0013) decides where a record lives; a dot-prefixed name is already
  machine-local.
- The precedent for images in the renderer is `app/src/main/workflowThumbnail.ts` (ADR-0073): main
  decodes and re-encodes the image and hands back a `data:` URL. Electron's `nativeImage` decodes only
  PNG and JPEG.

## Decision

The avatar shown in the app is the image of a linked Google or GitHub identity, fetched and cached by
the CLI and handed to the renderer as a `data:` PNG by the main process. Initials remain the fallback.

### 1. Source

- The URL comes from a linked `google` or `github` identity only: `identities[].identity_data.avatar_url`,
  then `identity_data.picture`.
- `user_metadata` is never read for the avatar: it is user-writable.
- **Which identity:** the account's sign-up method, read from `profiles.signup_method`, else from
  `app_metadata.provider` as kept in the session record. Never the provider used for the current
  sign-in. If the sign-up method has no image (an `email` sign-up, say), the first linked Google or
  GitHub identity that has one. Otherwise, initials. Unlinking the identity in use falls back along the
  same order.

### 2. Fetch: by the CLI only

- Exact host allow-list: `lh3.googleusercontent.com`, `lh4.googleusercontent.com`,
  `lh5.googleusercontent.com`, `lh6.googleusercontent.com` and `avatars.githubusercontent.com`. No
  wildcard, suffix or subdomain match; a new host is added by name in a release.
- `https` on port 443 only, no userinfo in the URL, redirects followed only to the same origin.
- Body cap of 1 MB. PNG or JPEG only, checked by magic bytes **and** content type, and only those two
  are offered in `Accept`. WebP, GIF, SVG and every other type are refused, because the app cannot
  decode them (`nativeImage`).
- The URL is never emitted in `--json`, in a human message, in an error or in a log. Errors are built
  from fixed text.
- The fetch goes through the shared HTTP module (`integrations/http.py`) under its rules: deadlines,
  no credential sent.

### 3. When it is fetched

- At sign-in, after the entitlement step and with a short deadline, so a slow image host never delays
  sign-in.
- At identity link and unlink.
- From `auth profile show` and `auth profile avatar show` when the cache is older than 7 days, or when
  the chosen source or its URL has changed.
- After a failed fetch, not again for 10 minutes.
- Never from `auth check` or `auth status`.
- A failed fetch keeps the cached image, or falls back to initials; it never fails the command.
- Offline, `auth profile avatar show` answers from the cache.

### 4. Cache

- `data/machines/<machine-id>/.avatar-cache/<account_id>/provider.img` plus `state.json` (source, fetch
  time, and a SHA-256 of the URL with the account id, to notice a changed URL without storing it; it is
  not a secret). The dot prefix makes it machine-local, so `MACHINE_LOCAL_RECORDS` and its mirrors do
  not change: it is a copy of what this machine fetched.
- `<account_id>` is a canonical UUID; a symlinked cache root or account directory is refused.
- Written atomically under a lock, like every store mutation. The CLI does not write a cache for an
  account that is no longer the signed-in one.
- Sign-out removes every directory under `.avatar-cache/`. Signing in to another account removes the
  previous account's cache. Account deletion removes the account's cache.

### 5. `--json` (additive, ADR-0014)

- `auth profile show` gains `"avatar": {"source": "google"|"github"|"initials", "updated_at": "<iso>"|null}`.
- New `auth profile avatar show --json` returns
  `{"source": "google"|"github"|"initials", "root": "<absolute path of .avatar-cache>", "path": "<absolute path>"|null, "updated_at": "<iso>"|null}`.
- `auth *` stays outside the account gate (ADR-0029 § 3); the new subcommand is classed in `compat` like
  the other account commands.

### 6. Rendering in the app

- Main takes the cache root from the CLI's answer (`root`) and never re-derives where the CLI keeps its
  store.
- The path must be exactly `<root>/<uuid>/provider.img`, once both are real paths. Main opens the file
  once without following symlinks and reads at most the 1 MB cap from that handle.
- It checks the PNG or JPEG header and a pixel cap before decoding with `nativeImage`, crops the
  centered square, re-encodes a 256 px PNG and hands the renderer a `data:` URL. Any failure is `null`.
- The renderer shows the image, or the initials when there is none or it fails to load.
- The CSP does not change.

### 7. Not decided here

Uploading a custom avatar, syncing it across machines, and its purge on account deletion are deferred to
a later task and a later ADR. Input recorded for that work, not a decision: the user prefers syncing the
custom avatar through Supabase, and prefers that a failed photo purge does **not** block account
deletion.

## Consequences

### Positive
- Google and GitHub users see their own picture with no CSP change and no network access from the app.
- The renderer only ever receives a re-encoded PNG, so a hostile or mislabeled file never reaches it raw.
- The hot paths (`auth check`, `auth status`, hooks) are unchanged, and sign-in is not slowed by the
  image host.
- The app holds no copy of the CLI's store layout: the root comes from the CLI.

### Negative
- Fetching the image tells Google or GitHub the user's IP address at fetch time. The user already signs
  in with that provider, so nothing new is disclosed to a new party.
- The image refreshes at most every 7 days; a change at the provider can take that long to show.
- A provider that serves only WebP, or moves its avatars to a host not on the list, shows initials until
  a release changes the list or the formats.

### Neutral
- Each machine fetches and caches its own copy.
- Email-only accounts keep the initials.

## Alternatives Considered

| Alternative | Why rejected |
|-------------|-------------|
| Widen `img-src` to the provider hosts | Lets the renderer make network requests, which ADR-0015 rules out, and turns the avatar into a tracking request on every render |
| Main process fetches the image | Breaks "the app talks only to the CLI" (ADR-0011, ADR-0015) and adds a second HTTP policy beside `integrations/http.py` |
| Base64 image inside `--json` | Bloats every profile call, puts binary data in the public API, and main would still have to decode and resize it |
| Read the URL from `user_metadata` | User-writable, so it could point at any host |
| Wildcard `*.googleusercontent.com` | Covers hosts that serve user-uploaded content, not only profile pictures |
| Accept WebP and convert it in main | `nativeImage` cannot decode it; a second decoder would be new attack surface for one format |
| Main mirrors the CLI's store locations | Duplicates `paths.py` across the CLI/app boundary and drifts; the CLI already knows the root |
