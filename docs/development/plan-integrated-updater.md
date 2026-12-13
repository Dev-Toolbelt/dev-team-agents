**Status:** Approved — 2026-12-12, by the user. Run attended in the isolated worktree
`codex/integrated-updater`; no commit, push, release, or credential change is authorised.

## Plan — Integrated App, CLI, and core updater

### Context

The desktop app currently has three separate update paths. `electron-updater` replaces only the
signed App from the About window, `cliInstaller.ts` installs a missing CLI without knowing its
installed release, and `devteam update` advances only the versioned core store. The user approved a
single startup experience based on the supplied dark navy updater reference.

### Scope

**In scope:**

- A main-process coordinator that checks App, CLI, and core updates at startup and serves the manual
  About/banner retry entry points.
- Explicit machine-local consent in the App: `automaticUpdates` is absent/false until the user opts
  in and is never derived from the harness `auto_update` preference.
- A signed CLI release manifest and release identity exposed additively as `cli_version`.
- Verified Windows NSIS, Homebrew-owned macOS updates, and a signed-manifest payload for the standard
  macOS `~/.local` installation. Custom CLI paths remain untouched.
- A signed newer App fully downloaded and verified, or a compatibility proof for the current App,
  before CLI/core mutations begin.
- Busy deferral, no downgrade, truthful partial completion, retry, real byte/rate/ETA reporting and
  indeterminate progress when a channel cannot measure work.
- A dedicated sandboxed update window matching the approved reference and reopening the App after
  the verified handoff.
- App version bump, focused tests, release checks, and observable-behaviour documentation.

**Out of scope:**

- Linux desktop distribution, changing project pins, bundling a fixed CLI inside the App, creating
  signing keys, configuring secrets, publishing a release, or claiming a real signed release was
  exercised locally.
- Automatic changes to a configured/custom CLI path or installation of unsigned code.

### Approach

The main process owns one state machine and exposes only serializable snapshots through a minimal
preload. It verifies the detached Ed25519 signature over the exact CLI manifest bytes before parsing
or trusting its version, minimum App version, asset URL, size, or digest. Downloads may be prepared
while work is active; CLI replacement, core activation/sync, and App restart wait for every existing
App-owned write/workflow barrier. The mutation order is CLI, core, then the already prepared App.

### Steps

| # | Action | Owner | Files / Areas | Complexity | Par. |
|---|---|---|---|---|---|
| 1 | Record the architecture decision and shared state/IPC/release contract | software-architect | this plan, new ADR, integrated updater contract | High | — |
| 2 | Add CLI identity, signed release manifest/payload, verified channel upgrades, coordinator, consent setting, busy barriers, and App handoff | backend-developer | `scripts/`, `packaging/`, `.github/workflows/`, `app/src/main/`, CLI/shared API boundaries | High | A |
| 3 | Build the dedicated updater renderer and minimal bridge from the approved reference, with honest progress and opt-in/retry states | frontend-developer | `app/src/renderer/update/`, preload, renderer build inputs, i18n, focused UI tests | High | A |
| 4 | Integrate both sides, bump the App version and lockfile, and update README/CLI/versioning documentation | implementation owners | App entry points, docs, package metadata | Medium | — |
| 5 | Run focused Python/App tests, typecheck, lint, build validation, and manual local UI inspection | implementation owners / main | touched areas only | Medium | — |
| 6 | Run the repository-mandated scoped review and apply in-scope findings | main conversation | diff from saved baseline | Medium | — |

### Risks & Dependencies

- **Signing:** production automatic updates fail closed without the App signing boundary, injected
  CLI update public key, verified manifest, and platform verification. No test key is presented as a
  production key.
- **Partial application:** CLI/core replacement cannot be rolled back as one transaction with the
  App installer. A later App failure reports `partial`, preserves exact completed versions and offers
  retry; it never reports success.
- **Busy work:** an automatic update never stops workflows or discards a queue. It waits. The final
  App handoff retains the existing write and clipboard settlement barriers.
- **Release validation:** local tests use deterministic fixtures. A real signed/notarised release is
  a separate production prerequisite.
- **Current APIs:** implementation agents must consult Context7 for version-pinned Electron,
  electron-updater, Node crypto/stream, React, and Vite APIs before coding.

### Definition of Done

- [x] App, CLI, and core are checked through one coordinator without conflating their versions.
- [x] Automatic work runs only after explicit App-local opt-in and respects opt-out.
- [x] Signed manifest fields are untrusted until signature verification passes; platform and archive checks fail closed.
- [x] A compatible or prepared signed App exists before CLI/core mutation.
- [x] Active work is deferred, pins are preserved across every provider, and duplicate runs collapse into one operation.
- [x] Progress is measurable or explicitly indeterminate, and partial failures remain truthful.
- [x] The approved updater surface is accessible in English and pt-BR and reopens the App on success.
- [x] App version and lockfile, READMEs, CLI/versioning docs, ADR index, and focused tests are current.
- [x] Mandatory scoped review has no open blocking findings.
