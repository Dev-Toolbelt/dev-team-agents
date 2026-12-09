# Plan — Linux desktop app (Debian/Ubuntu `.deb`, x64 and arm64)

**Status:** Proposed — saved for future implementation; decisions recorded 2026-12-06

### Context

The user asked what it takes to ship the desktop app (`app/`, Electron) on Linux, starting with
Debian-based distributions such as Ubuntu. ADR-0011 lists Linux as "not a release target yet; the
path resolver already handles XDG". This document holds the full gap analysis, the decisions the
user made on 2026-12-06, and the step plan, so a future session can execute it without redoing the
analysis. Nothing here has been implemented, and no ADR has been written yet.

At implementation time, resolve the worktree/branch through the Execution Strategy Gate
(`skills/architecture/orchestration/SKILL.md`), re-read the files named below (line numbers were
taken on 2026-12-06 at commit `1a9b227` and will drift), and re-run the checks in
§ Implementation-time Verifications before trusting any of them.

### Decisions Recorded

| # | Question | Decision (2026-12-06) | Consequence for this plan |
|---|---|---|---|
| 1 | Execute now? | No. Save the plan, as detailed as possible, for later | Status stays `Proposed`; approval is asked again when execution starts |
| 2 | Architectures in the MVP | x64 **and** arm64 | Packaging, release and smoke-test steps cover both |
| 3 | Formats in the MVP | `.deb` only | No AppImage, no tarball, no RPM in the MVP |
| 4 | Linux credentials in the MVP | Add the Secret Service backend (`secret-tool`) to the CLI now | New CLI backend, its own ADR, backend-developer and backend-test-specialist steps |
| 5 | Update and signing path | Our own static APT repository signed with our own GPG subkey (Phase 2); no in-app updater on Linux | The app never installs updates on Linux; About points at the release page (MVP) and at apt (Phase 2) |
| 6 | Window close on Linux | Closing quits by default; hide-to-tray is opt-in | `shouldHideOnClose` and `startHidden` gain a preference input on Linux |
| 7 | Manual QA environment | The user provides an Ubuntu 24.04 GNOME (Wayland) VM, 22.04 X11 if possible | The VM is assumed **arm64** (Apple Silicon host); x64 is proven by CI only |

### Scope

**In scope (MVP):**
- An unsigned `.deb` for x64 (`amd64`) and arm64, published in the `app-v<version>` GitHub Release
  with its digests in `SHA256SUMS.txt`, under ADR-0027's beta conditions as amended for Linux
- Linux branches in `app/src` for every darwin/win32-only path listed in § Gap Analysis
- A `secret-service` backend in `scripts/lib/devteam/secrets.py`, reached only through
  `creds.get_value` (reuse rule `devteam_credential_read`)
- A Linux build job in `.github/workflows/release.yml` and a `.deb` smoke-test job in
  `.github/workflows/ci.yml`, both architectures
- ADRs listed in § ADRs to Write, plus the amendments to ADR-0010, ADR-0011, ADR-0027 and ADR-0053
- Docs: `app/README.md`, `packaging/README.md`, `README.md` + `README.pt-BR.md`, `CHANGELOG.md`,
  `docs/credentials.local.md`

**Out of scope (MVP):**
- The APT repository (Phase 2), AppImage and in-app auto-update (Phase 3), RPM/Fedora, Snap, Flatpak
- Migrating existing Linux users' values out of the `insecure` backend automatically (see § Credentials)
- Any change to provider wiring: the Provider Parity Rule concerns AI providers (`claude`, `opencode`,
  `codex`), not operating systems. The app is a provider-agnostic CLI client, and the Secret Service
  backend lives in the CLI, which every provider uses the same way. No per-provider file changes

### Approach

Package with electron-builder's `deb` target, unsigned, under ADR-0027 extended to Linux. Every
darwin/win32-only code path gets a Linux branch parameterized by platform, the pattern
`app/src/cli/resolve.ts` already uses, so the tests run on any CI host. The CLI gets a Secret Service
backend that shells out to `secret-tool` the way the macOS backend shells out to `security`, with
`insecure` kept as the loud last resort. Updates on Linux are left to the package manager: the MVP
links to the release page, Phase 2 adds a GPG-signed APT repository.

Rejected:
- **AppImage first.** An AppImage is mounted by the user, so `chrome-sandbox` cannot be SUID root,
  and Ubuntu 24.04 restricts unprivileged user namespaces through AppArmor. It either fails to start
  or needs `--no-sandbox`, which is never acceptable
- **electron-updater's deb path in the app.** The app installs an update only when an OS signature
  check passed (`canInstall()` requires `codeSigned`; Windows checks the signer subject, macOS the
  Apple signature). Linux has no OS signature; the only check left would be the SHA-512 in
  `latest-linux.yml`, served by the same release as the file, plus a `pkexec` prompt
- **The CLI as a `.deb` dependency.** ADR-0011 makes the app a client of a separately installed CLI,
  and `install-cli.sh` installs per user under `~/.local`, which a dpkg dependency cannot express

---

## Gap Analysis

### What already works on Linux

| Area | Evidence |
|---|---|
| CLI store paths | `scripts/lib/devteam/paths.py` resolves `core`/`data` under `XDG_DATA_HOME` (default `~/.local/share`) and the cache under `XDG_CACHE_HOME` (default `~/.cache`); the `DEVTEAM_PLATFORM` override (`paths.PLATFORM_ENV`) already exercises `linux` in tests |
| CLI install | `scripts/install-cli.sh` (ADR-0028) supports macOS and Linux without Homebrew: `~/.local/share/devteam/scripts/...` plus a launcher in `~/.local/bin`; needs `python3` 3.9+ |
| Python floor | Ubuntu 22.04 ships 3.10, Ubuntu 24.04 ships 3.12, Debian 12 ships 3.11 |
| App unit tests on Linux | `ci.yml` job `app` runs `05-app.sh` on `ubuntu-latest`, `windows-latest`, `macos-latest`: `npm ci` and tests on all three, typecheck, lint, builder schema and build on Linux only (`APP_CHECKS`) |
| App user data | `userData` is pinned to `dev-team-agents-app` in `app/src/main/index.ts`, so Linux uses `~/.config/dev-team-agents-app` |
| Native modules | `app/package.json` `dependencies` holds only `electron-updater` (pure JS); nothing is compiled per architecture, so one Linux host can build both `amd64` and `arm64` |
| Single instance | `app.requestSingleInstanceLock()` (`index.ts:494`) works the same on Linux |
| Skill picker dialog | `ipc.ts:197` already uses `['openFile']` off macOS; GTK cannot combine file and directory selection, so this is correct |
| URL scheme | The app registers none (`setAsDefaultProtocolClient` absent), so the `.desktop` entry needs no `MimeType=x-scheme-handler/...` |

### Packaging (`app/electron-builder.yml` and release scripts)

| Item | Today | Change |
|---|---|---|
| `linux:` block | Absent | Add `linux.target: [{ target: deb, arch: [x64, arm64] }]`, `category: Development`, `executableName: dev-team-agents`, `icon: build/icon.png` (inherited), `synopsis`/`description`, and the desktop entry's `StartupWMClass` (schema key to confirm: `linux.desktop.entry` in 26.x) so GNOME groups the window under its launcher |
| `deb:` block | Absent | `artifactName` with the fixed slug (target `dev-team-agents_${version}_${arch}.deb`; confirm the macro yields Debian arch names `amd64`/`arm64`), `depends` (see below), `recommends: [python3, libsecret-tools]`, `priority: optional`, maintainer from `author`/`homepage` |
| Debian package name | Would come from `package.json` `name` = `dev-team-agents-app` | Freeze it. apt upgrades by package name exactly as NSIS finds an install by `appId`; the header comment's NAMES section gets a Linux paragraph saying so |
| Dependencies | electron-builder default (to confirm in 26.17.0): `libgtk-3-0, libnotify4, libnss3, libxss1, libxtst6, xdg-utils, libatspi2.0-0, libuuid1, libsecret-1-0`, recommends `libappindicator3-1` | Keep the defaults unless the smoke test fails. Ubuntu 24.04's 64-bit `time_t` transition renamed libraries (`libgtk-3-0t64`, `libasound2t64`); the new packages `Provides:` the old names, so the old names should resolve, and the smoke test proves it. `libappindicator3-1` does not exist on 24.04 (`libayatana-appindicator3-1` replaced it); as a Recommends it does not block install, but drop it if Electron 44's tray speaks StatusNotifierItem over D-Bus without it (verify) |
| Install directory | `/opt/${productFilename}` = `/opt/Dev Team Agents` (spaces) | Verify that the post-install script, the `.desktop` `Exec=` line and the `/usr/bin` symlink handle spaces. If any does not, override the directory (without changing `productName`, which the cask and NSIS depend on) |
| glibc floor | Not recorded | Measure, do not guess (see § Minimum Versions). Record it in a comment next to the `linux:` block, mirroring the `mac.minimumSystemVersion` comment |
| `app/scripts/release-artifacts.mjs` | Lists the dmg and the three exe names | Add both `.deb` names. That list is the single source for `zip-release.mjs` and `checksums.mjs` |
| `app/build/after-build.cjs` | Inspects macOS/Windows signatures and prints the UNSIGNED banner | Add a Linux branch: on a Linux host run `dpkg-deb --info` and `dpkg-deb --contents` on each `.deb`, check the package name, architecture and that `chrome-sandbox` is present, print UNSIGNED. On a non-Linux host (no `dpkg-deb`), skip the inspection and say so |
| `app/scripts/validate-builder-config.mjs` | Validates the mac/win config | Add assertions: `linux` targets are exactly `deb` x64+arm64; no `--no-sandbox` anywhere in `executableArgs` or desktop entry; artifact name uses the fixed slug |
| `app/package.json` scripts | `dist:mac`, `dist:win`, `dist:all` (mac+win), `dist:beta` | Add `dist:linux` (`npm run build && electron-builder --linux --publish never`). Keep `dist:all` mac+win: building `.deb` on macOS needs extra tooling and is not how the release builds it. Linux artifacts come from the Linux release job |
| `.deb` maintainer scripts | electron-builder's templates | Use them as shipped unless § Sandbox requires a change; any custom `afterInstall`/`afterRemove` goes through security review because it runs as root |

### Chrome sandbox on Ubuntu 24.04+ (AppArmor and user namespaces)

- Ubuntu 23.10 and 24.04 set `kernel.apparmor_restrict_unprivileged_userns=1`. Chromium's namespace
  sandbox then fails unless the binary is covered by an AppArmor profile granting `userns`, or the
  setuid helper `chrome-sandbox` is owned by root with mode `4755`
- A `.deb` can do either from its post-install script. Recent electron-builder deb templates set the
  SUID bit when user namespaces are unavailable and, in newer versions, install an AppArmor profile.
  **Confirm what the pinned 26.17.0 template does** before relying on it
- If the template does not cover 24.04: ship our own `afterInstall` that installs
  `/etc/apparmor.d/dev-team-agents` (`abi <abi/4.0>`, `include <tunables/global>`,
  `profile dev-team-agents /opt/<dir>/dev-team-agents flags=(unconfined) { userns, }`) and reloads it
  with `apparmor_parser -r`, guarded by `[ -d /etc/apparmor.d ]`, with the matching removal in
  `afterRemove`. Security-specialist review is mandatory
- **Never `--no-sandbox`**, in any build, desktop entry or documentation workaround. Enforced by
  `validate-builder-config.mjs` and checked in the scoped review
- The Electron Fuses in `electron-builder.yml` (`runAsNode: false`, asar integrity, etc.) apply on
  Linux unchanged

### Platform-specific code in `app/src` (every hit, with its fix)

Found with `grep -rnE "process\.platform|darwin|win32|linux" app/src` (tests excluded), 2026-12-06.

| File:line | Linux behavior today | Fix |
|---|---|---|
| `shared/directoryPaths.ts:13-23` (`HostPlatform = 'darwin' \| 'win32' \| 'other'`) | Linux maps to `'other'` from `navigator.platform` (`Linux x86_64`, `Linux aarch64`) | Add `'linux'` (`/^linux/i`) so the renderer can tell Linux from unknown hosts. Check every consumer of `hostPlatform()`/`HOST_PLATFORM` for an exhaustive switch |
| `renderer/App.tsx:765` | Install CLI button shown only for `win32`/`darwin` | Show it on `linux` too; the click returns the `manual` outcome below |
| `renderer/App.tsx:851` | A `win32`-only block | Read it at implementation time and confirm it has no Linux counterpart |
| `renderer/screens/ProjectPath.tsx:12` | Uses the generic `projects.path.openFolder` text | No change |
| `renderer/onboarding/ProjectSteps.tsx:269` | Treats non-win32 as `posix` | No change |
| `main/cliInstaller.ts:239-243` (`installCli`) | Returns `unsupported` off darwin/win32 | Linux returns `{ outcome: 'manual', message: t('dialog.cli.linuxManual'), command: INSTALL_SCRIPT_COMMAND }`, the same shape macOS returns when Homebrew is missing. `INSTALL_SCRIPT_COMMAND` (`cliInstaller.ts:162`) is the `install-cli.sh` one-liner from `main`; keep it shared, do not fork a Linux copy |
| `main/cliInstaller.ts:303` | A win32-only post-step | No change |
| `cli/resolve.ts:137-142` (`executableNames`, `knownLocationSource`) | Non-win32 reports source `homebrew` | Add a Linux source (for example `install-script`) to the `CliSource` union so the remedy text is right; check the union's other consumers |
| `cli/resolve.ts:164-185` (`knownBinDirs`) | posix: `/opt/homebrew/bin`, `/usr/local/bin` | Linux adds `/home/linuxbrew/.linuxbrew/bin` and `$HOME/.linuxbrew/bin`, built with `posixPath` as the comment there requires |
| `cli/resolve.ts:199-226` (`userBinDirs`, world-writable check) | posix: `~/.local/bin`; world-writable check applies | No change; this is where `install-cli.sh` puts the launcher |
| `cli/resolve.ts` no-CLI remedy text | macOS gives the from-a-clone or `brew` text | Linux gives the `install-cli.sh` command and the `python3` requirement, within the two-line `app_support_copy` rule |
| `cli/launch.ts`, `cli/invoke.ts`, `cli/replaceFile.ts`, `cli/declaration.ts:77` | posix branches already apply | No change; covered by the parameterized tests |
| `main/machineFix.ts:36` | posix path rewrites `env` | Confirm the PATH it builds includes the Linuxbrew directories added to `knownBinDirs` |
| `main/firstTaskLauncher.ts:81-92` (`terminalCommands`) | Returns `[]`, so `launchInTerminal` answers `dialog.terminal.unsupported` (`:108`) | Return, in order: `x-terminal-emulator -e <script>` (Debian alternatives), `gnome-terminal -- <script>`, `ptyxis -- <script>` (newer Ubuntu default; confirm its argument form), `konsole -e <script>`, `xfce4-terminal -x <script>`, `xterm -e <script>`. `start` returning `false` already falls through to the next. Remove the darwin/win32 guard at `:108` |
| `main/firstTaskLauncher.ts:50-65` (`posixScript`) | Ends after the command; PATH adds `/opt/homebrew/bin:/usr/local/bin:$HOME/.local/bin` | On Linux the terminal window closes when the script exits (macOS Terminal keeps it open). Add a Linux-only tail, `exec "${SHELL:-/bin/sh}" -i`, so the user sees the output; add the Linuxbrew paths to the PATH line. Keep the script mode `0700` and the `rm -f -- "$0"` first line |
| `main/background.ts:111-113` (`loginItemOptions`) | Linux gets `{}`; Electron's login-item API is a no-op on Linux | Implement XDG autostart: write `~/.config/autostart/dev-team-agents.desktop` (`Type=Application`, `Exec=<process.execPath> --hidden`, `X-GNOME-Autostart-enabled=true`, `NoDisplay=true`), respect `XDG_CONFIG_HOME`, write atomically. Remove the file to disable. Read the state back from the file (exists and `Exec` matches), so `loginItemState` reports what the system will actually do |
| `main/index.ts:380-388` (`getLoginItemSettings`/`setLoginItemSettings`) | Would report "the system did not record it" right after enabling | Route Linux through the XDG autostart module above |
| `main/index.ts:393-399` (`launchedAtLogin`) | `--hidden` argument detection works | No change |
| `main/background.ts:122-126` (`shouldHideOnClose`) | `hasTray \|\| darwin`: on Linux a tray icon that GNOME never shows still counts as a tray, so closing leaves an invisible process | Decision 6: on Linux return `hasTray && hideToTrayOptIn`. The opt-in lives in the same app settings store as the login-item choice (locate it at implementation time) and is surfaced in the app's preferences with a two-line hint that GNOME needs the AppIndicator extension to show the icon |
| `main/index.ts:895-897` (`startHidden`) | `launchedAtLogin() && (tray !== null \|\| darwin)` | On Linux start hidden only when the hide-to-tray opt-in is on; otherwise show the window (a login launch with no visible tray must not be invisible) |
| `main/index.ts:909` | Quits when no tray off darwin | No change; consistent with Decision 6 |
| `main/index.ts:333` (`tray.setTitle`) | macOS only | No change; the tooltip carries the unread count as on Windows |
| `main/index.ts:407-412` (`titleBarStyle`, window `icon`) | Non-darwin branch passes the icon | No change; verify the icon on Wayland |
| `main/index.ts:484` (`setAppUserModelId`) | Windows only | Linux equivalent is the `.desktop` file name and `StartupWMClass`; set `desktopName` in `package.json` if Electron needs it for the Wayland `app_id` and the notification desktop-entry hint (verify) |
| `main/appUpdater.ts:187, 201` (`canCheck`, `hasMetadata`) | Linux is `unsupported` with reason `unsigned` (`CODE_SIGNED` is `false`) | MVP: keep, the About screen links to the release page. Phase 2: add a Linux reason (for example `package-manager`) whose text says updates come from apt. `AboutUpdateState` is app-internal, not the CLI `--json` contract |
| `main/workflowThumbnail.ts:140` | `hasOsThumbnailer` false | Existing fallback; verify it renders |
| `main/projectFolderIpc.ts:51` | macOS package check only | No change |
| `main/menuTemplates.ts:27` | Non-darwin menu | No change; verify Alt reveals the menu bar on GNOME |
| `main/notifications.ts` | Electron `Notification` over libnotify/D-Bus | Needs `libnotify4` (default dependency). Verify click-to-open on GNOME, and that the notification shows the app icon (depends on the desktop-entry hint) |
| `src/shared/i18n/*.ts` | — | New keys (`dialog.cli.linuxManual`, hide-to-tray preference label and hint, Linux remedy text) in every locale; update `app/i18n-baseline.json` as the lint requires |

### Updates

- electron-updater 6.x has a `DebUpdater` that downloads the `.deb` and installs it with
  `pkexec`/`sudo dpkg -i` (confirm in the pinned 6.8.11). It is **not** used (Decision 5): the app's
  rule is to install only after an OS signature check, and Linux has none
- MVP: no update installs on Linux; About shows `unsupported` with the release page, exactly like the
  unsigned macOS/Windows beta today
- Phase 2: the APT repository becomes the update channel; `apt upgrade` installs new versions; About
  says so

### Signing and trust

- MVP: unsigned `.deb` from the immutable `app-v<version>` GitHub Release with `SHA256SUMS.txt`, which
  meets ADR-0027's conditions (immutable release, digests, download-page text in `app/README.md`)
- ADR-0027's end condition assumes each platform gets an OS signature. Linux never does, so the Linux
  ADR defines its end as "packages served from the GPG-signed APT repository", and `CODE_SIGNED` stays
  `false` in Linux builds
- Optional, any phase: a detached GPG signature `SHA256SUMS.txt.asc` with the same key family as the
  APT repository, which benefits all three platforms' beta downloads

### CLI, store and credentials

**CLI install.** The `.deb` does not depend on the CLI (ADR-0011). It declares
`Recommends: python3, libsecret-tools`. The app's Install CLI button gives the `install-cli.sh`
command (manual outcome). A GUI launch from GNOME gets `~/.local/bin` on PATH only when `~/.profile`
added it at login; the resolver's known-directory step covers it either way.

**Credentials (Decision 4).** `scripts/lib/devteam/secrets.py` declares
`BACKENDS = ("keychain", "dpapi", "insecure")`. On Linux only `insecure` (mode-0600 JSON, every write
marked `"insecure": True`) probes available. Add a `secret-service` backend:

| Point | Design |
|---|---|
| Name | `secret-service` (inserted before `insecure` in `BACKENDS`, so `default_backend()` picks it when it probes available) |
| Mechanism | Subprocess `secret-tool`, the same shape as `_run_security` for macOS; no new Python dependency (no `secretstorage`/`dbus` import, which `install-cli.sh` would have to install) |
| Write | `secret-tool store --label="devteam <ref>" service devteam ref <ref>` with the value on **stdin**, never in argv. Read the value back after writing and fail when it differs, as `_keychain_put` does (ADR-0010 notes the exit code lies on macOS; do not assume Linux is better) |
| Read | `secret-tool lookup service devteam ref <ref>`; exit 1 with empty output is "not found" |
| Delete | `secret-tool clear service devteam ref <ref>` |
| Probe | `platform_key() == "linux"`, `secret-tool` on PATH, `DBUS_SESSION_BUS_ADDRESS` set, and a lookup of a sentinel attribute that completes within a timeout. Every call has a timeout: a locked keyring can raise a GUI unlock prompt that never answers over SSH or in a headless session |
| Fallback | When the probe fails, `insecure` stays the last resort and stays loud. `describe()` names why `secret-service` was unavailable (no `secret-tool`, no session bus, timeout) so `devteam doctor` and `devteam cred` can tell the user to install `libsecret-tools` |
| stderr | Pass it through `_safe_stderr` so a value never reaches an error message |
| Read path | Callers never call the backend directly: every value read goes through `creds.get_value`, which resolves the layer, checks scope and audits (reuse rule `devteam_credential_read`). `credentials_local` keeps its ADR-0024 exception and resolves `{"$ref", "$backend": "secret-service"}` leaves the same way it resolves `keychain` ones (ADR-0053) |
| Existing values | A value already written to `insecure` stays readable there, because the reference names its backend and a reader never guesses it (ADR-0053). Nothing is moved automatically (No-Destruction Rule). Re-running `devteam cred set`/`set-secret` writes the new value to `secret-service`; an explicit move command is a later, separate decision |
| Contract | A new backend name in `describe()`/`available_backends()` output is an additive change to the CLI `--json` contract (ADR-0014); `tests/test_json_contract.py` must stay green |
| Size cap | Apply the same 3072-byte cap ADR-0010/0053 state for keychain values, so a value that works on one OS works on all |

### Minimum versions, glibc and architectures

- Supported: Ubuntu 22.04 LTS and 24.04 LTS. Best effort: Debian 12. Not supported: Ubuntu 20.04,
  Debian 11 (decide from the glibc measurement)
- Measure the floor per architecture on the packaged binary:
  `objdump -T release/linux-unpacked/dev-team-agents | grep -oE 'GLIBC_[0-9.]+' | sort -Vu | tail -1`
  (and the `linux-arm64-unpacked` equivalent). Reference points: Ubuntu 22.04 has glibc 2.35, Debian 12
  2.36, Ubuntu 24.04 2.39. Record the value in `electron-builder.yml` and re-measure on every Electron
  major, as the macOS comment already requires
- arm64 (Decision 2): built by the same Linux job (no native modules). Smoke-tested on a GitHub arm64
  runner; manually tested on the user's arm64 VM

### CI, release and smoke test

**`.github/workflows/release.yml`** (ADR-0079 publication order is unchanged):
- New job `app-build-linux`, `runs-on: ubuntu-22.04` (oldest supported userland), steps mirroring
  `app-build-mac`: checkout, node from `app/.nvmrc`, `npm ci`, `npm run build`,
  `npm exec --no -- electron-builder --linux --x64 --arm64 --publish never`, `after-build.cjs`
  inspection, upload `app/release/*.deb`
- The publishing job (`Write SHA256SUMS.txt and publish the app release`, today
  `needs: [app-prepare, app-build-mac, app-build-win]`) adds `app-build-linux` to `needs`, downloads the
  `.deb` artifacts and includes them in `sha256sum $FILES`
- No `latest-linux.yml` is published (no updater on Linux)

**`.github/workflows/ci.yml`** — new job `app-linux-package`, pull requests and pushes to `main`:

| Leg | Runner | Proves |
|---|---|---|
| Build | `ubuntu-22.04` | `npm run dist:linux` produces both `.deb`s; `validate-builder-config.mjs` passes |
| Launch x64 on 24.04 host | `ubuntu-24.04` | `sudo apt-get install -y ./dev-team-agents_*_amd64.deb xvfb`; `xvfb-run -a dev-team-agents &`; process alive after 15 s with the sandbox on; `chrome-sandbox` is `root:root 4755` or the AppArmor profile is loaded. The host runner carries the real `apparmor_restrict_unprivileged_userns` setting, which a container does not |
| Launch arm64 on 24.04 host | `ubuntu-24.04-arm` | Same as above for `arm64` (confirm the arm64 hosted runner is available to this repository) |
| Install x64 in containers | `ubuntu:22.04`, `debian:12` (container jobs on `ubuntu-latest`) | `apt-get install -y ./*.deb` resolves every dependency. Launch inside the container too if its seccomp profile allows the sandbox; otherwise assert install only and let the host legs carry the launch proof |
| Never `--no-sandbox` | Build leg | `grep -r -- --no-sandbox` over the unpacked tree and desktop entry finds nothing |

Supply chain: electron-builder downloads `fpm` (and its Ruby runtime) at build time. Confirm that the
download is verified against a checksum pinned in electron-builder; if not, pre-fetch and verify it in
the workflow. Any new action is pinned by commit SHA like the existing ones.

### Manual QA checklist (user's arm64 VM, Decision 7)

Ubuntu 24.04 GNOME on Wayland (required) and 22.04 on X11 (if available), arm64 `.deb`:

1. `sudo apt install ./dev-team-agents_<v>_arm64.deb` succeeds; the launcher appears in Activities with the right icon
2. Launch from Activities: window opens, dock icon groups with the launcher (`StartupWMClass`/`app_id`)
3. Sandbox: no `--no-sandbox` in `ps`; the app starts after a reboot on 24.04
4. No CLI installed: the no-CLI screen shows the Linux remedy; Install CLI shows the manual command; running it then Retry finds the CLI in `~/.local/bin`
5. Secrets: with `libsecret-tools` installed, `devteam cred set` stores in GNOME Keyring (visible in Seahorse); a value read back through the app works; without `libsecret-tools`, the insecure fallback is reported loudly with the install hint
6. Notifications: a CLI notification shows a GNOME banner with the app icon; clicking it opens the right screen
7. Tray: on Ubuntu (AppIndicator on) the icon shows with the unread count in its tooltip
8. Close window: quits by default; with hide-to-tray on, closing hides and the tray reopens it
9. Start at login: enabling writes `~/.config/autostart/dev-team-agents.desktop`; after re-login the app starts (hidden only with hide-to-tray on); disabling removes the file and the UI reports it
10. First-task launch: a terminal opens in the project folder, runs the command, and stays open
11. Project folder picker, skill picker, open-folder action
12. Workflow thumbnails render through the fallback
13. `sudo apt remove dev-team-agents-app` removes the app (and the AppArmor profile, if one was installed); user data in `~/.config/dev-team-agents-app` and the CLI store remain
14. Upgrade: install version N, then N+1 over it; settings survive

---

### Steps

| # | Action | Files / Areas Affected | Complexity | Par. |
|---|---|---|---|---|
| 1 | **software-architect** — write the ADRs in § ADRs to Write (Linux distribution; Secret Service backend) through `new-adr.sh`, add their index rows, and amend ADR-0010 (backend list note), ADR-0011 (Linux row), ADR-0027 (Linux scope and end condition), ADR-0053 (backend name) | `docs/development/adrs/`, `docs/development/adrs/README.md` | Medium | A |
| 2 | **frontend-developer** — Linux branches in the app per § Platform-specific code: `HostPlatform` `linux`, Install CLI manual outcome, resolver Linux source/dirs/remedy, terminal launcher list and Linux script tail, XDG autostart module, hide-to-tray opt-in with `shouldHideOnClose`/`startHidden`, desktop name, i18n keys in every locale | `app/src/shared/directoryPaths.ts`, `app/src/renderer/App.tsx`, `app/src/main/{cliInstaller,firstTaskLauncher,background,index,machineFix}.ts`, `app/src/cli/resolve.ts`, `app/src/shared/i18n/*.ts`, `app/i18n-baseline.json`, `app/package.json` (`desktopName` if needed) | Medium | A |
| 3 | **devops-specialist** — packaging for x64 and arm64: `linux`/`deb` blocks, fixed artifact name, frozen package name, dependencies and recommends, `/opt` path check, sandbox handling per § Sandbox, glibc measurement and comment, `after-build.cjs` Linux branch, `release-artifacts.mjs`, `validate-builder-config.mjs`, `dist:linux` | `app/electron-builder.yml`, `app/build/after-build.cjs`, `app/scripts/release-artifacts.mjs`, `app/scripts/validate-builder-config.mjs`, `app/package.json` | Medium | A |
| 4 | **backend-developer** — `secret-service` backend in `secrets.py` per § Credentials (probe with timeouts, stdin write, read-back verification, `_safe_stderr`, size cap, `describe()` reasons); `devteam doctor`/`cred` hint for missing `libsecret-tools`; no caller outside `creds.get_value` reads a value | `scripts/lib/devteam/secrets.py`, the `doctor`/`cred` reporting code that renders `describe()` | Medium | A |
| 5 | **frontend-test-specialist** — tests for step 2, platform passed as a parameter: terminal command order and fall-through, Linux script tail, autostart write/read/remove, `shouldHideOnClose`/`startHidden` matrix, resolver Linux dirs and source, `installCli` manual outcome, `HostPlatform` mapping | `app/test/**` | Medium | B |
| 6 | **backend-test-specialist** — tests for step 4 with a fake `secret-tool` on PATH and `platform_key` overridden: put/get/delete, read-back mismatch, not-found, timeout, no session bus, probe order in `default_backend()`, insecure fallback still loud, stderr never carries the value, `--json` contract unchanged except the additive name | `tests/test_credentials_secrets.py` (or a new `tests/test_secrets_secret_service.py`), `tests/test_json_contract.py` if a fixture lists backends | Medium | B |
| 7 | **devops-specialist** — `app-build-linux` job in `release.yml` (x64 + arm64), add it to the publishing job's `needs` and `SHA256SUMS.txt`; `app-linux-package` job in `ci.yml` per § CI (build, 24.04 host launch x64 and arm64, 22.04/Debian 12 container install, `--no-sandbox` check); verify the `fpm` download | `.github/workflows/release.yml`, `.github/workflows/ci.yml`, `.github/scripts/ci/` (new smoke script) | Medium | B |
| 8 | **technical-writer** — `app/README.md` § Direct-download beta: Linux download, checksum check, `apt install ./file.deb`, CLI install, `libsecret-tools`, no auto-update; `packaging/README.md` Linux section; `README.md` + `README.pt-BR.md` (install flow changed, Auto-Docs and README Sync rules); `docs/credentials.local.md` backend list; `CHANGELOG.md` | listed files | Low | C |
| 9 | **qa-specialist** — run § Manual QA checklist on the user's arm64 Ubuntu 24.04 Wayland VM (and 22.04 X11 if provided); report each item pass/fail | Installed `.deb` | Medium | C |
| 10 | **Scoped review** — `code-reviewer` (classifies `BOTH`, so `backend-reviewer` and `frontend-reviewer`); `security-specialist` (sandbox and maintainer scripts, secret backend, CI and `fpm` download); `software-architect` (ADR conformance); `qa-specialist` already ran in step 9. Then re-verify with `helpers/agent-lint.sh`, `helpers/size-limits.sh`, `helpers/canonical-facts.py`, and the scoped tests | Diff against the baseline | Medium | — |

Complexity scale: Low = routine change | Medium = multiple touch points | High = architectural impact
Par. column: steps sharing the same letter (A, B, C) can be sent as simultaneous agent prompts in a single message after approval. Use "---" for steps that must wait for the previous one to complete.

Ordering notes: steps 5 and 6 start after 2 and 4 respectively; step 7 needs step 3; step 9 needs a
`.deb` from step 7's build leg (or a local `dist:linux` on a Linux host). Every implementation spawn
carries `WORKTREE_PATH` and `BRANCH`.

### Implementation-time Verifications

Claims made from memory or documentation on 2026-12-06; confirm each before building on it:

| # | Verify | How | If false |
|---|---|---|---|
| V1 | electron-builder 26.17.0's deb post-install handles `chrome-sandbox` (SUID) and/or installs an AppArmor profile for 24.04 | Read the template in `app/node_modules/app-builder-lib/templates/linux/`; install on a 24.04 host and launch | Ship our own `afterInstall`/`afterRemove` (§ Sandbox), security review |
| V2 | `/opt/Dev Team Agents` (spaces) works in post-install, `.desktop` `Exec=` and the `/usr/bin` link | Build, install, launch from Activities and from a shell | Override the install directory name only |
| V3 | electron-updater 6.8.11 contains `DebUpdater` (context for the ADR's rejected alternative) | Read `node_modules/electron-updater/out/` | Adjust the ADR wording only; the decision does not change |
| V4 | electron-builder verifies the `fpm` download against a pinned checksum | Read app-builder-bin / electron-builder-binaries download code | Pre-fetch and verify `fpm` in the workflow |
| V5 | glibc floor of the Electron 44 binary, both architectures | `objdump -T` as in § Minimum Versions | Raise the stated floor; never claim a version below it |
| V6 | `${arch}` in `deb.artifactName` yields `amd64`/`arm64` | Inspect build output names | Write the names explicitly per arch |
| V7 | Schema key for the desktop entry (`linux.desktop.entry.StartupWMClass` in 26.x) and whether Electron 44 needs `desktopName` for the Wayland `app_id` and notification icon | Builder schema; QA items 2 and 6 | Use the key the schema accepts |
| V8 | Whether Electron 44's tray needs `libappindicator3-1`/`libayatana-appindicator3-1` or speaks StatusNotifierItem directly | QA item 7 with and without the library | Adjust `recommends` |
| V9 | `ptyxis` command-line form for running a script | `ptyxis --help` on the VM | Fix the argument form |
| V10 | `ubuntu-24.04-arm` hosted runner availability for this repository | Workflow dry run | Use QEMU emulation for the arm64 launch leg, or rely on the VM |
| V11 | `secret-tool` behavior: value on stdin, exit codes for not-found, behavior with a locked keyring over SSH | Run on the VM and a headless runner | Adjust probe and timeouts |

### ADRs to Write (at implementation time, not now)

| ADR | Content |
|---|---|
| New — "The desktop app ships on Linux as an unsigned .deb for x64 and arm64; updates and trust come from a GPG-signed APT repository" | `.deb` only; Ubuntu 22.04/24.04 supported, Debian 12 best effort, measured glibc floor; frozen Debian package name; never `--no-sandbox`; no in-app updater on Linux; Phase 2 APT repository as the end of the Linux beta; closing quits by default on Linux. Applies to: `app/electron-builder.yml`, `app/src/main/appUpdater.ts`, `app/src/main/background.ts` |
| New — "Linux credential values go to the Secret Service through secret-tool" | Backend name, subprocess choice over a Python D-Bus dependency, probe and timeouts, read-back verification, `insecure` stays last resort, no automatic migration. Applies to: `scripts/lib/devteam/secrets.py` |
| Amend ADR-0010 | The `BACKENDS` note gains `secret-service` |
| Amend ADR-0011 | The Linux row of the distribution table points at the new ADR |
| Amend ADR-0027 | Linux joins the beta; its end is the signed APT repository, not an OS signature |
| Amend ADR-0053 | `$backend` may be `secret-service` |
| New in Phase 2 — "The APT repository: tool, hosting and key custody" | The decisions in § Phase 2 |

### Risks & Dependencies

- **Risk:** the 26.17.0 template does not cover AppArmor on 24.04 — **Mitigation:** the 24.04 host smoke leg blocks the release; custom maintainer scripts with security review (V1)
- **Risk:** invisible process after close or login launch on GNOME without a tray — **Mitigation:** Decision 6 (quit by default) and `startHidden` gated on the opt-in
- **Risk:** dependency resolution breaks on 24.04 after the `t64` rename — **Mitigation:** install legs on three userlands
- **Risk:** a locked or absent keyring hangs a CLI call — **Mitigation:** timeouts on every `secret-tool` call; probe failure falls to `insecure` loudly
- **Risk:** x64 gets no manual QA (the VM is arm64) — **Mitigation:** host launch smoke on `ubuntu-24.04` x64; optionally a short-lived x64 cloud VM before announcing the beta
- **Risk:** a value written to `insecure` before the upgrade stays there — **Mitigation:** documented; re-set moves it; no silent migration
- **Risk:** the `fpm` download is an unverified build input — **Mitigation:** V4
- **Depends on:** the user's arm64 Ubuntu VM for step 9; `WORKTREE_PATH`/`BRANCH` from the main conversation; plan approval at execution time
- **Assumption:** the app keeps having no native modules (otherwise arm64 needs its own build host)
- **Assumption:** the release continues to be gated by ADR-0079 and immutable releases (ADR-0027)

### Definition of Done

- [ ] `npm run dist:linux` on Linux produces `dev-team-agents_<version>_amd64.deb` and `_arm64.deb`, both listed in `SHA256SUMS.txt` by the release job
- [ ] The `.deb` installs on Ubuntu 22.04, Ubuntu 24.04 and Debian 12, and launches with the sandbox on, on 24.04 x64 and arm64 hosts in CI
- [ ] No `--no-sandbox` anywhere, checked by `validate-builder-config.mjs` and CI
- [ ] Every app path in § Platform-specific code behaves as specified on Linux, covered by parameterized tests
- [ ] `devteam cred` stores and reads through `secret-service` on a Linux desktop session, falls back loudly without it, and every read goes through `creds.get_value`
- [ ] The glibc floor is measured and recorded
- [ ] App typecheck, lint and tests pass on all three CI operating systems; the Python suite passes
- [ ] ADRs written and Accepted; ADR-0010, 0011, 0027 and 0053 amended; index rows added
- [ ] `README.md` and `README.pt-BR.md` in sync; `app/README.md`, `packaging/README.md`, `docs/credentials.local.md`, `CHANGELOG.md` updated
- [ ] Manual QA checklist passed on the arm64 VM
- [ ] Scoped review ran and its fixes landed; this plan's status set to `Implemented` with the PR as evidence

---

## Phase 2 — APT repository, signed with our own GPG subkey (Decision 5)

| Point | Design |
|---|---|
| Tool | **aptly** recommended: it builds a static repository from a local package pool, publishes snapshots, signs `Release`/`InRelease`, and handles multiple architectures without a long-lived server. **reprepro** is the lighter alternative (single binary, config files, well proven in Debian) and fits if the repository stays one suite and one component. Both produce a static tree; pick at implementation time by whether snapshots and rollback are wanted (aptly) or minimal moving parts (reprepro) |
| Layout | One suite `stable`, component `main`, architectures `amd64 arm64`; optionally a `beta` suite later. Old versions kept in the pool (rollback by `apt install dev-team-agents-app=<version>`) |
| Hosting | A static site: GitHub Pages on a dedicated repository or branch (free, simple, size and bandwidth limits apply), or object storage behind a CDN (Cloudflare R2 has no egress fees). Served over HTTPS only. A hosted service (Cloudsmith, packagecloud) was considered and not chosen |
| Key | A dedicated signing **subkey** (Ed25519 or RSA 4096) of an offline primary key. The primary key never enters CI; only the subkey's private part is stored as an encrypted GitHub Actions secret, scoped to a protected `release` environment that only tag-triggered release runs can use. Rotation: issue a new subkey from the offline primary, publish the updated public key, keep the old one valid until its expiry. Set an expiry on the subkey (for example 2 years) |
| Client setup | Users install the public key into `/usr/share/keyrings/dev-team-agents-archive-keyring.gpg` and a source line `deb [arch=amd64,arm64 signed-by=/usr/share/keyrings/dev-team-agents-archive-keyring.gpg] https://<host>/apt stable main` (or the deb822 `.sources` form). Never `apt-key`. Documented as copy-paste commands in `app/README.md`. Whether the `.deb`'s post-install also writes the source and key (as Chrome and VS Code do, behind a debconf question) is a Phase 2 decision; default is documentation only |
| Release job | New `app-publish-apt` job after the publishing job: download both `.deb`s, verify them against `SHA256SUMS.txt`, add to the aptly pool, snapshot, publish signed, upload the static tree. Runs only from the tag, after ADR-0079's CI gate. A failed publish leaves the previous repository state intact (publish to a staging prefix, then switch) |
| App change | `appUpdater` reason for Linux says updates come from the system package manager |
| Tests | A CI leg that serves the built repository locally, adds it with `signed-by`, and runs `apt-get update && apt-get install dev-team-agents-app` in `ubuntu:24.04` |
| Docs and ADR | The Phase 2 ADR in § ADRs to Write; ADR-0027's Linux beta ends when the first version is served from the repository |

## Phase 3 — optional wider reach

| Item | Notes |
|---|---|
| AppImage with electron-updater | For distributions other than Debian/Ubuntu. Blocked on the sandbox problem: needs a documented AppArmor profile the user installs, or it is unusable on Ubuntu 24.04. electron-updater verifies only the SHA-512 in `latest-linux.yml`; a GPG-signed `latest-linux.yml` or an equivalent trust anchor would be needed to meet the app's update rule |
| RPM / Fedora | electron-builder `rpm` target; a signed `dnf` repository mirrors the APT design |
| Flatpak / Snap | Separate sandboxing models; would need the CLI reachable from inside the sandbox, which conflicts with the app-as-CLI-client model (ADR-0011). Not planned |

---
Awaiting your approval before proceeding.
Reply "approved" to execute or provide feedback to adjust.

After approving: steps that share the same Par. group letter can be sent as simultaneous agent prompts in a single message to run them in parallel and reduce total execution time.
