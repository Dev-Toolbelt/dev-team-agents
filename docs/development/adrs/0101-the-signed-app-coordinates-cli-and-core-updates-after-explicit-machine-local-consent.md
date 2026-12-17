# ADR-0101: The signed App coordinates CLI and core updates after explicit machine-local consent

**Date:** 2026-12-12
**Status:** Accepted
**Deciders:** dev-team-agents maintainers
**Applies to:** `app/src/main/*update*`, `app/src/main/*install*`, `app/src/main/settings.ts`, `app/src/preload/*update*`, `app/src/renderer/*update*`, `app/src/shared/*update*`, `scripts/lib/devteam/cli.py`, `scripts/install-cli.sh`, `packaging/*`, `.github/workflows/*release*`

## Context

The App can update itself through signed platform metadata, can install a missing CLI, and can ask
the CLI to update the core. Those paths are independent and manual. The CLI exposes only the active
core version, so the App cannot tell which CLI release it is executing. Treating the core as the CLI
version would repeat the identity error ADR-0087 prohibited for the App.

Automatic replacement raises a stronger trust and lifecycle problem than discovery. App, CLI, and
core are executable code with independent versions. An active App may supervise workflows and
writes, project pins must survive a global core update, and an App restart must retain its existing
write and clipboard barriers. A multi-stage update can also succeed partly, so one success or failure
boolean would be false.

## Decision

1. The Electron main process owns one integrated update coordinator. Startup, About, and the main
   in-app update modal use it; renderers never choose a version, URL, digest, command, or path.
   The main App hosts the only update modal; no standalone update window is created. Background
   trust-only restrictions stay silent, while explicit checks explain them and real failures remain
   actionable. Closing the modal does not cancel an active attempt.
2. Automatic mutation requires explicit machine-local `settings.json → automaticUpdates` consent.
   Absence means false. The harness `auto_update` preference remains separate and unchanged.
3. The CLI release stamps its own identity. `devteam version --json` adds nullable `cli_version`; it
   is never inferred from the core.
4. CLI release assets are described by a detached Ed25519-signed manifest. Signature verification
   over the exact bytes precedes parsing and every use of version, minimum App version, URL, size, or
   digest. The public key is injected into the signed production App; missing trust configuration
   fails closed. No private key belongs in the repository.
5. Windows keeps NSIS and additionally requires the accepted Authenticode signer. Homebrew-owned
   macOS installations upgrade through Homebrew. The standard user-owned `~/.local` installation
   uses a verified release payload and the existing atomic installer without elevation. Configured
   custom paths are not replaced.
6. A required newer signed App is downloaded, verified, and itself satisfies the signed manifest's
   minimum App version before CLI/core mutation. Otherwise the current App must satisfy that minimum.
   Mutation then waits for all
   App-owned workflows and writes to become idle and proceeds CLI → core/sync → prepared App.
7. Progress reports bytes, rate, ETA and percentage only when the transport knows them. Other stages
   are indeterminate. A later failure after mutation is `partial`, with completed versions recorded;
   it is never collapsed into success or a pre-mutation error.
8. `docs/development/integrated-updater-contract.md` is normative for exact states, IPC, manifest
   validation, scheduling and recovery.

### Exception: rate limit on background checks

A background check that GitHub rejects with a rate limit (`update_app_rate_limited`) shows no banner.
The anonymous GitHub quota is per IP and shared, so the user cannot resolve it, and a banner on every
app launch would be noise without an action. The next automatic check retries. A manual check
("check for updates") shows the rate-limit explanation. This exception does not change decision 1 for
any other failure.

## Consequences

### Positive
- One startup journey updates all three components without confusing their identities.
- Explicit consent, signed metadata and busy deferral preserve existing trust and work barriers.
- Partial outcomes and unmeasurable stages are presented honestly.

### Negative
- Release engineering gains a signing key and manifest/payload production path for the CLI.
- Existing users opt in once; custom CLI locations stay manual.
- A real signed release remains necessary for end-to-end production validation.

### Neutral
- Project pins still decide which core a project resolves after the global current version moves.
- App and CLI release trains remain independent.

## Alternatives Considered

| Alternative | Why rejected |
|-------------|-------------|
| Reuse harness `auto_update` | It is project-layer state for a different updater and is deliberately inert in bound projects. |
| Infer CLI version from core | CLI and core move independently; the result would be wrong after either channel updates alone. |
| Use a signed macOS `.pkg` for `~/.local` | Installer authorization may require elevation although the current target is user-owned; the signed manifest and atomic user-owned swap keep the no-admin channel. |
| Publish checksum-only automatic assets | A checksum from the same compromised release is integrity, not publisher identity. |
