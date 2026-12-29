<!-- last-updated: 2026-12-27 -->
# Integrated updater contract

**Status:** Approved — 2026-12-12. ADR-0101 records the decision behind this contract.

## Identities

| Component | Release identity | Installed identity | Update mechanism |
|---|---|---|---|
| App | `app-v<semver>` | `app.getVersion()` | signed platform metadata through `electron-updater` |
| CLI | `v<semver>` | additive `cli_version` in `devteam version --json` | verified channel installer/payload |
| Core | `v<semver>` | existing `current` and `installed` fields | `devteam update`, then sync of unpinned projects |

`cli_version` is a string when installed from a release and `null` for a development or legacy CLI
with no release stamp. It never falls back to the current core version.

## State contract

The main process publishes one immutable `IntegratedUpdateSnapshot`:

| Phase | Meaning |
|---|---|
| `idle` | no check is active |
| `checking` | App, CLI, and core discovery is read-only and in flight |
| `consent-required` | updates exist but automatic mutation is not enabled |
| `available` | a read-only check found updates and this machine has already enabled automatic updates |
| `preparing-app` | a required newer App is downloading and being verified before mutations |
| `downloading-cli` | a CLI payload or installer is downloading |
| `waiting-for-idle` | payloads may be ready; mutation waits for App-owned work barriers |
| `installing-cli` | the verified channel is replacing the managed CLI |
| `updating-core` | the newly resolved CLI runs the existing core update and sync path |
| `ready-to-restart` | CLI/core succeeded and a verified App handoff is ready |
| `restarting` | protected work is settling before the platform updater handoff |
| `current` | every discovered component is current |
| `blocked` | policy or trust prevents automatic work; no mutation is implied |
| `partial` | at least one mutation completed and a later stage failed |
| `error` | the attempt failed before any mutation completed |

The snapshot carries `automaticUpdates`, installed and target versions, completed components, the
current stage, a stable error code, retry availability, and progress. Optional `blockedComponents`
records the reason each withheld component cannot update; an eligible signed App update remains
available even when CLI discovery, trust, architecture, or installation policy blocks CLI/core.
A CLI failure never suppresses independent App discovery. Progress is either
`{kind: "indeterminate"}` or `{kind: "determinate", transferred, total, bytesPerSecond,
etaSeconds, percent}`. Determinate progress is valid only when `total > 0` and the active transport
reported the measurements. A stage change resets progress.

`partial` is terminal for that attempt and lists the versions that actually changed. A core
activation followed by project-sync problems records the activated core version before reporting
partial completion. When a failed installer leaves its resulting identity unknown, the snapshot
reports uncertainty instead of asserting rollback. If process cleanup cannot be confirmed, retry
is disabled and the exclusive reservation remains held for this App session. Retry starts
with a fresh check and skips a component only after re-reading its installed identity.

## IPC boundary

The sandboxed main App renderer exposes these update operations through its existing preload:

| Channel | Direction | Contract |
|---|---|---|
| `devteam:update-snapshot` | renderer to main | current snapshot |
| `devteam:update-check` | renderer to main | read-only fresh check |
| `devteam:update-start` | renderer to main | starts or joins one main-owned manual attempt |
| `devteam:update-retry` | renderer to main | fresh attempt after `blocked`, `partial`, or `error` |
| `devteam:update-set-automatic` | renderer to main | persists one App-local boolean |
| `devteam:update-changed` | main to renderer | complete snapshots, never patches |

No renderer argument may contain a URL, release, tag, version, digest, path, command, or installer
option. Duplicate start/retry calls join the coordinator's single in-flight promise. Existing About
and in-app modal actions call the same coordinator rather than retaining a second decision path.

`devteam:update-check` always stops after discovery. It returns `consent-required` when the
machine-local opt-in is false and `available` when it is true; only the separate startup automatic
attempt or an explicit start/retry may download or mutate.

## User-facing status

One `AppDialog` modal inside the main App uses the existing logo assets, semantic theme colors,
App appearance, and shared dialog controls. `app/src/components/AppDialog.tsx` owns the reusable
chrome and accessibility; update state and IPC remain in the feature. No standalone updater BrowserWindow is created.
Background checks with only trust restrictions and no eligible update show neither a warning
banner nor a modal. Background checks that hit the GitHub rate limit (`update_app_rate_limited`)
also show neither; the next automatic check retries. This is the documented exception in ADR-0101.
Explicit checks may open the modal to explain the current state, including a rate limit. Real failures,
partial completion, and independently eligible updates remain visible and actionable. Dismissing
the modal does not cancel the main-owned attempt or reopen it on each snapshot event. Opening
the modal consumes the current snapshot without starting a second discovery attempt.
Titles describe the current phase rather than claiming preparation
while blocked or already current. Build trust restrictions (`update_trust_unavailable` and
`update_cli_trust_unavailable`) explain that the installed App cannot authorize or verify automatic
updates and requires an official signed build with the required trust configuration. A retry is not
offered for those persistent restrictions; an independently eligible App update remains actionable.
Technical codes are available in collapsed diagnostics, not as the primary explanation. These UI
rules do not change signature checks or the coordinator's mutation boundary.

GitHub answers 403 or 429 with `x-ratelimit-remaining: 0` when the anonymous quota is spent. That
case is the `rate-limit` error code and the `update_app_rate_limited` restriction, checked before the
trust restrictions. Every `error` snapshot carries `releaseUrl`. An unsigned build follows the
pre-release track, so it sees pre-releases; a release without signed metadata reports reason
`unsigned`.

A stable signed build considers only `app-v*` tags without a SemVer suffix, and of those the ones
whose GitHub pre-release flag is false or that carry this platform's updater metadata
(`latest-mac.yml` or `latest.yml`). The flag alone does not exclude a release, because `release.yml`
sets it until both platforms are signed, so that `releases/latest` stays the CLI (ADR-0028,
ADR-0087 § 3).

To withdraw a release, return it to draft or delete it. Flagging it as a pre-release again does not
hide it from signed builds, and removing only the metadata works only while the release is flagged.
Do not re-run the `app-publish` job of a withdrawn release: it publishes a draft again, and recreates a
deleted release while the tag exists. When you delete the release, delete the tag with it. An app
already in the `ready` state can still install the withdrawn version. Machines that already updated
need a higher fixed version, because the updater never downgrades.

## Consent and scheduling

`settings.json → automaticUpdates` is machine-local App state. Missing, malformed, and legacy values
read as false. A first opt-in is explicit. False permits checks and manual start, but no automatic
download, mutation, or restart. It is never copied from or to the harness `auto_update` preference.

Automatic checks start after Electron is ready. Downloads may proceed while the App is busy, but no
CLI/core mutation or restart begins while an existing App-owned workflow, queue, gated write,
installer, secret clipboard operation, or quit barrier says work is live. Automatic mode waits and
does not stop that work. Previously queued runs drain before exclusive reservation; a synchronous
idle recheck and guarded queue admission close the gap between waiting and acquiring the gate.
Once idle, the main process holds one update-mutation lease through the CLI,
core, and restart boundaries; new workflows and gated writes are deferred until the lease is
released, closing the race between the idle check and replacement. Normal operations reserve
shared access at execution time and release it when they finish; a previously resolved CLI context
cannot bypass the reservation. Final App handoff retains
`installAfterSafeShutdown`.

Changing `automaticUpdates` immediately updates the published snapshot. Opting out while an
automatic attempt is waiting or preparing prevents each later mutation or restart boundary and
releases its lease; an explicitly started manual attempt may continue.

Before CLI/core mutation, either the current App satisfies the signed CLI manifest's
`min_app_version`, or a signed App whose own version satisfies that minimum has reached
electron-updater's verified downloaded state. Merely having any newer App downloaded is not enough.
Otherwise the attempt is `blocked` and changes nothing.

## Signed CLI manifest

Each `vX.Y.Z` release may publish `devteam-cli-update-v1.json` and
`devteam-cli-update-v1.json.sig`. The detached Ed25519 signature covers the exact manifest bytes.
The main process verifies the signature before parsing JSON or trusting any field.

```json
{
  "schema": 1,
  "tag": "v3.4.0",
  "version": "3.4.0",
  "min_app_version": "0.11.0",
  "assets": {
    "darwin-arm64": {"name": "devteam-cli-3.4.0-darwin-arm64.tar.gz", "url": "https://github.com/...", "size": 1, "sha256": "..."},
    "darwin-x64": {"name": "devteam-cli-3.4.0-darwin-x64.tar.gz", "url": "https://github.com/...", "size": 1, "sha256": "..."},
    "win32-x64": {"name": "devteam-setup-3.4.0-x64.exe", "url": "https://github.com/...", "size": 1, "sha256": "..."}
  }
}
```

The release serializes the canonical file once and signs those bytes. It includes a platform key only
after that exact artifact was produced and passed its platform verification; an absent artifact is
absent from the manifest, never advertised optimistically. Runtime accepts only schema 1,
exact supported platform/architecture keys, `v<version>` equality, valid non-downgrade SemVer, a
positive bounded size, a 64-hex digest, and HTTPS GitHub release origins. Redirects must end on the
existing exact GitHub asset host allow-list. Downloads are streamed with declared and actual size
caps, then checked against signed size and SHA-256.

The initial Windows automatic channel supports `win32-x64` only. Windows ARM64 remains absent from
the manifest and runtime allow-list until the release pipeline produces and verifies that installer.

The public trust key is injected through production build configuration and anchored by the signed
App. No private key is generated or committed. A packaged build without a configured public key
fails closed as `blocked`; tests inject fixture keys and never label them production.

Windows additionally requires the accepted Authenticode signer before silent NSIS execution. The App
runs the Windows installer with `/S /CLIONLY`, which installs the CLI alone and leaves the framework,
sync and tools to the update coordinator. A
Homebrew-owned CLI runs `brew upgrade` with indeterminate progress. The standard macOS `~/.local`
channel extracts only regular files from the verified payload into staging, rejecting absolute paths,
traversal, symlinks, hard links, devices, and FIFOs, then invokes the verified installer with
`--from`. A configured/custom CLI path is `blocked` and never replaced.

## Mutation and recovery

The sequence is fixed: re-resolve the target CLI, install it, re-resolve without trusting a cached
`cliPath`, run the core update/sync with the new CLI, then hand off the prepared App. The updater never
downgrades. Provider sync remains delegated to the CLI and covers `ALL_PROVIDERS`; pinned projects
retain their existing resolution.

If the CLI is locked, signature verification fails, core sync reports problems, or App handoff fails,
the snapshot records the exact completed boundary. No rollback is fabricated. Temporary files stay
in a private bounded temp directory and are removed after success or failure.

## Required acceptance coverage

- Verify signature before JSON parse/field use; missing key, changed byte, wrong key, untrusted URL or
  redirect, size overflow, checksum mismatch, and unsafe archives fail closed.
- No downgrade, one in-flight run, stale CLI paths re-resolved, custom paths untouched.
- Missing `automaticUpdates` is false and harness `auto_update` never changes it.
- A required signed App that meets `min_app_version` is ready before mutation; active work defers
  without cancellation. A prepared version below the minimum is a regression case and must block.
- Pins and every provider retain existing CLI sync behavior.
- Determinate metrics are genuine; Homebrew, install, and sync are indeterminate.
- Pre-mutation failures are `error`; post-swap failures are truthful `partial` states.
- Development/unsigned builds and absent signing configuration never report production success.
