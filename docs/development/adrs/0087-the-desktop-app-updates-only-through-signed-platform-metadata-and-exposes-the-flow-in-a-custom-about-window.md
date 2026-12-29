# ADR-0087: The desktop app updates only through signed platform metadata and exposes the flow in a custom About window

**Date:** 2026-12-02
**Status:** Accepted; decision 5 amended 2026-12-28 by [ADR-0136](0136-the-macos-app-is-built-on-the-maintainers-mac-and-ci-only-collects-it.md)
**Deciders:** dev-team-agents maintainers
**Applies to:** `app/src/main/*update*`, `app/src/main/*about*`, `app/src/preload/*about*`, `app/src/renderer/about/*`, `app/electron-builder.yml`, `.github/workflows/release.yml`

## Context

The native Electron About panel cannot carry the requested branded layout or an update workflow.
The existing app methods named `checkForUpdate` and `applyUpdate` call `devteam update`; they update
the framework store, whose version is deliberately independent from the desktop app version
(ADR-0011 and `CLAUDE-md/versioning.md`). Reusing them would falsely label a framework update as an
application update.

ADR-0027 allowed unsigned beta installers and explicitly left every beta upgrade manual. The release
pipeline now has platform signing and verification paths, but it still publishes unsigned artifacts
when credentials are absent. An integrated updater must therefore distinguish a build that can prove
the publisher and an update release that carries verified platform metadata from the unsigned beta.

## Decision

1. Replace `app.showAboutPanel()` with one singleton, sandboxed About `BrowserWindow`. It loads a
   dedicated local renderer and a minimal preload that exposes only About facts and app-update
   operations. The main window's broad bridge is not reused.
2. The About window checks for an application update every time it opens. Its state machine is
   `checking`, `current`, `available`, `downloading`, `ready`, `restarting`, `unsupported`, or
   `error`. A failed check is never rendered as "up to date".
3. The app's main-process release selector owns channel filtering and version choice. It considers
   only `app-v*` tags, compares their SemVer locally, excludes GitHub prereleases and prerelease tags
   for a stable running build, and permits the prerelease track only when the running version is
   itself a SemVer prerelease. After that selection, `electron-updater` owns platform metadata,
   download verification, progress, and `quitAndInstall`. It runs with `autoDownload = false`; only
   the explicit **Update now** action downloads, installs, and restarts the app.
   A prerelease build may also promote to a newer stable release, so `app-v0.8.0-beta.1` can update
   to `app-v0.8.0`; stable builds never select either kind of prerelease marker.

   > **Amendment (2026-12-27) — a stable signed build reads the GitHub flag together with the
   > platform metadata.** A tag without a SemVer suffix is eligible when its GitHub pre-release flag
   > is false, or when the release carries this platform's updater metadata (`latest-mac.yml` or
   > `latest.yml`). Suffixed tags stay excluded. Unsigned and pre-release builds are unchanged.
   > [ADR-0028](0028-the-devteam-cli-installs-with-its-dependencies-on-windows-and-macos.md) keeps
   > `releases/latest` for the CLI, so app releases are published as pre-releases and `release.yml`
   > drops the flag only when both platforms are signed. With Windows unsigned, excluding flagged
   > releases meant a signed macOS build was never offered an update. The metadata is attached only
   > after that platform's signature was verified (item 5), and `electron-updater` still verifies
   > the download.
   >
   > A flagged release without this platform's metadata is not eligible, on purpose. A signed build
   > can therefore report `current` while such a newer version exists. When no release is eligible,
   > it reports `unsupported` with reason `release`, as Windows does while every release is flagged
   > and carries only macOS metadata.
   >
   > The flag is therefore no longer a hold. Publishing a flagged release with macOS-signed metadata
   > delivers it to signed Macs, and installs it unattended where `automaticUpdates` is on.
   >
   > To withdraw a release, see the
   > [integrated updater contract](../integrated-updater-contract.md).
4. Every packaged build may perform read-only discovery and report a newer signed application
   release. Download and installation are enabled only when the running artifact was itself verified
   signed (`CODE_SIGNED`). Development builds skip network discovery; unsigned beta builds report the
   available version but replace the install action with the immutable manual release link. This
   mutation guard is not user-overridable.
5. GitHub releases remain tagged `app-v<version>`. The release pipeline publishes updater metadata
   only for the platform whose artifact passed the existing signature verification: notarised macOS
   builds publish the macOS archive and `latest-mac.yml`; Authenticode-valid Windows builds publish
   the NSIS package and `latest.yml`. Missing signing credentials may still produce the ADR-0027
   manual beta artifacts, but never trusted updater metadata.
   > **Amended 2026-12-28 by [ADR-0136](0136-the-macos-app-is-built-on-the-maintainers-mac-and-ci-only-collects-it.md).** For macOS, the pipeline no longer verifies the signature. `helpers/mac-release.sh` verifies it on the maintainer's Mac before it uploads anything, and CI checks the commit, the digests and `latest-mac.yml` before it publishes them. A manual beta without signing credentials is now possible only for Windows, whose rule does not change.
6. Application update state and framework update state remain separate in names, types, IPC
   channels, UI copy, and tests.

## Consequences

### Positive
- About has the requested brand surface and a real application update flow.
- A renderer bug cannot choose an update URL or bypass signature/metadata verification.
- Unsigned releases remain downloadable for beta testing without becoming an automatic trust path.

### Negative
- The packaged app gains a production dependency and a second, tightly scoped preload surface.
- Integrated download and installation remain unavailable until signing credentials produce
  verified artifacts; unsigned builds still discover and report them.
- macOS release builds must carry the updater archive in addition to the user-facing dmg.

### Neutral
- `devteam update` continues updating only the framework store and keeps its existing banner.
- The first working end-to-end updater release still depends on real Apple and Windows signing
  credentials, which cannot be exercised in a local worktree.

## Alternatives Considered

| Alternative | Why rejected |
|-------------|-------------|
| Reuse `devteam update` | It compares and installs the framework store, not `app/package.json`; the UI claim would be false. |
| Open the GitHub release page only | Safe for the unsigned beta, but does not satisfy the approved download, install, and restart behavior. It remains the explicit fallback for unsigned builds. |
| Publish updater metadata for unsigned artifacts | A checksum proves bytes, not publisher identity. It would turn ADR-0027's acknowledged manual beta risk into unattended code replacement. |
| Let the About renderer call GitHub or choose an asset | It duplicates updater protocol and moves a privileged trust decision into the least trusted process. |
