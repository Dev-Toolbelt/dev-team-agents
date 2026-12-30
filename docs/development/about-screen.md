# About screen and application updater

**Status:** Implemented and reviewed. Focused updater, shutdown, renderer and release checks, scoped ESLint, typecheck, production build, and visual preview passed. A real installation/relaunch requires a published signed release and was not executed on the host.

## Purpose

The About window answers two separate questions: which application build is running, and whether a
new signed application build can replace it. Framework-store updates remain in the main window and
are never described as application updates.

## Window

- Open from **About Dev Team Agents** in the macOS app menu and **Help → About Dev Team Agents** on
  Windows.
- Keep one window instance. Opening an existing instance focuses it and starts a fresh update check,
  unless a download, verified install, or restart is already in progress; those singleton states are
  reflected unchanged and never restarted or overwritten by a check.
- Size for the reference composition: branded hero above a compact two-column facts area, update
  status/action, useful links, and copyright. The window must remain usable at 200% zoom.
- Reuse the derived Dev Team Agents brand assets; do not introduce a new logo treatment.
- Use a dedicated preload and local renderer. No Node globals, generic IPC, arbitrary navigation, or
  remote content reaches the page.

## Facts

The view receives facts from the main process: application version, Electron version, development or
packaged build, verified-signing status, CLI resolution/path/source, framework-store version, JSON
contract, and the write operations this build may run. Unknown facts are stated as unknown rather
than omitted or inferred.

## Update states

| State | Required presentation | Primary action |
|---|---|---|
| Checking | `Checking for updates…` | none |
| Current | `App is up to date` and the current version | `Check again` |
| Available | Current and available versions | `Update now` |
| Downloading | Progress when the provider reports it | disabled progress action |
| Ready | Download verified and ready to apply | automatically continue to restart |
| Restarting | State that the app is closing to finish | none |
| Unsupported | Exact reason: development build, unsigned install action, or unsupported platform; an unsigned packaged build may still name the discovered version | Open the matching immutable release when one is known |
| Error | Short failure and a safe retry | `Try again` |

Opening the window enters Checking whenever no update mutation is active. An old asynchronous answer
must not replace the state of a newer open/check, and a check must not replace Downloading, Ready, or
Restarting. Closing the About window does not cancel an already downloaded verified update; install
starts only from the explicit Update now flow.

## Trust boundary

- `electron-updater` runs in the main process. `autoDownload` is false.
- Check/download/install operations use named About-only channels and return serializable state.
- The renderer cannot provide a feed URL, version, file, command, or installation path.
- Packaged builds may perform read-only release discovery. Only packaged builds stamped
  `CODE_SIGNED = true` may download or install automatically.
- The release workflow uploads update metadata only after the platform's current verification gate
  succeeds. Unsigned beta installers never share a trusted update manifest.
- `quitAndInstall` runs only after the updater emitted `update-downloaded` for the explicit request.

## Release contract

- Application releases use `app-v<app/package.json version>`.
- Which releases a build discovers is defined in
  [ADR-0087 § 3](adrs/0087-the-desktop-app-updates-only-through-signed-platform-metadata-and-exposes-the-flow-in-a-custom-about-window.md)
  and its amendment. A SemVer prerelease build may also discover prerelease releases and a newer
  stable promotion, and a stable build never selects a tag with a SemVer suffix.
- macOS automatic updates require a signed and notarised archive plus `latest-mac.yml`.
- Windows automatic updates require Authenticode-valid NSIS artifacts plus `latest.yml`.
- Missing platform credentials produce the existing manual beta release only. The About window says
  automatic updating is unavailable instead of weakening verification.
- Release metadata and installers are uploaded into the same immutable GitHub release.

## Acceptance checks

1. Every open performs a fresh application update check when no download/install is active; reopening
   during an active update preserves and presents that state.
2. Current, available, offline/error, development, unsigned, download-progress, and restart paths are
   covered by focused tests.
3. Framework versions and calls never determine the application update label.
4. A renderer cannot invoke an arbitrary channel or navigate to arbitrary external content.
5. A release job without signing credentials publishes no updater metadata.
