# Runbook: Publishing devteam to Homebrew and winget

**Last updated:** 2026-10-02
**Owner:** dev-team-agents maintainers
**Estimated time:** 30–90 minutes per channel, first time; ~10 minutes per channel on a routine release once the manual accounts below are set up

## Integrated updater release channel

The desktop updater coordinates the App, CLI, and shared core. It does not make the legacy
`devteam update` command replace the CLI executable. The automatic sequence is CLI installation,
core update/sync, then the prepared App restart. The App requires explicit machine-local opt-in;
the project's `auto_update` preference is unrelated.

The signed CLI channel publishes an Ed25519 signature over the exact manifest bytes. The App embeds
the public trust key at signed-build time. The initial managed targets are Homebrew, standard macOS
`~/.local`, and Windows x64; custom CLI paths remain untouched. Publish macOS App assets only after
Developer ID signing and notarization; CLI source payloads are authenticated by the signed manifest.
Publish a Windows executable only after Authenticode verification
matches the configured `WIN_SIGNER_PUBLISHER`. Development, unsigned, or missing-key builds must
fail closed and must not publish automatic-update metadata. A real production signed-release run is
still a release prerequisite, not a result of local tests.

Configure `CLI_UPDATE_SIGNING_PRIVATE_KEY` as an Ed25519 PEM secret in the protected
`esigner-production` environment and the matching `CLI_UPDATE_PUBLIC_KEY` PEM for release builds. Key-pair verification runs before signing.
The manifest signer has a read-only repository token and receives the private key only in its
signing step. A separate publisher receives the completed assets and write permission, with no
signing credentials. Windows helper paths are resolved through the native
`\\?\GLOBALROOT\SystemRoot` namespace, never inherited `SystemRoot` or `PATH`. The Windows
App build runs the native helper-isolation fixture before packaging.

For the first production rollout, publish and verify the signed `app-v0.11.0` containing
the public trust key before publishing a `v*` CLI manifest with `min_app_version: 0.11.0`.
Verify the App update feed on each supported platform first. Older installations must install this
first trusted App through their existing signed App channel or verified manual installer; subsequent
updates can use the integrated flow. If the required App is unavailable, the coordinator blocks
CLI/core replacement instead of installing a CLI the current App cannot operate.

## Overview

This is the operator's guide to the packaging in this directory, produced against
[ADR-0011](../docs/development/adrs/0011-two-distribution-channels-and-the-desktop-app-as-a-cli-client.md).
It covers what is now checked automatically, what `.github/workflows/release.yml`
automates, what still needs a human, and exactly which accounts and secrets each
channel requires.

**What is proven, and what is not, in one paragraph.**
`packaging/homebrew/devteam.rb` has been installed for real: `packaging/verify-formula-locally.sh`
builds a tarball with `git archive … HEAD` — committed sources only, not the
working tree — creates a throwaway local Homebrew tap, and runs `brew style`,
`brew audit --formula`, `brew audit --strict --online`,
`brew install --build-from-source`, `brew test` and a smoke test of the installed
binary. **One** such run is recorded — on one maintainer's macOS machine against
Homebrew 7.0.6 — and every stage reported `PASS`. That is a recorded run, not a
channel: nothing re-runs it. `.github/scripts/ci/04-packaging.sh` gates both formulas and
all three winget manifests on **every pull request and on pushes to `main` and to
tags** — not on every push; see the trigger note below — and
`tests/test_packaging.py` runs the formula's own declared payload on Linux in CI.
**The published path has run since then**: `release.yml` has published CLI and app releases, and it
publishes the formula to the `homebrew-devteam` tap. **The cask is not published there.** The two
tables at the end give the split, item by item; some older rows still describe the state before the
first release.

**The app exists. Its Windows build is unsigned. Its macOS build is signed and notarised on the
maintainer's Mac, by a release path first used for app-v0.15.1.** `app/` holds the Electron client
([ADR-0015](../docs/development/adrs/0015-the-desktop-app-s-stack-and-its-operating-rules-as-a-cli-client.md)).
`npm run dist:mac` builds a universal `Dev Team Agents.app` inside a `.dmg` on a Mac. That local build is not a
release. Nothing in the tree is the artifact (`app/.gitignore` excludes `dist/` and `release/`), and no CI job runs
`dist:mac`: `.github/scripts/ci/05-app.sh` runs `typecheck`, `lint` and `test` only. Since
[ADR-0136](../docs/development/adrs/0136-the-macos-app-is-built-on-the-maintainers-mac-and-ci-only-collects-it.md),
a release's macOS files come from `helpers/mac-release.sh` (§ The macOS app, built on the maintainer's Mac). The
published app-v0.14.0 zip was signed and notarised by the former CI job, with the `APPLE_API_*` secrets. Do not read
that as the current build path: the current path is the Mac script, and the workflow no longer has a macOS job.

The Windows build is unsigned by configuration. `app/electron-builder.yml` signs it only when the eSigner secrets
exist. `app/build/after-build.cjs` prints `UNSIGNED, UNNOTARISED BUILD — DIRECT-DOWNLOAD BETA ONLY` for an unsigned
artifact ([ADR-0027](../docs/development/adrs/0027-the-desktop-app-ships-an-unsigned-direct-download-beta-until-it-is-signed.md)).
While Windows is unsigned, `app-publish` publishes the release as a prerelease. The unsigned beta never goes through
this directory's cask or manifests; `app/README.md` § Direct-download beta describes that path. The Windows
installer is unsigned until the eSigner secrets exist.

**The Windows packaging gap is closed at the scaffold level (M4.3 closeout), not at
the published-artifact level.** `app/electron-builder.yml` now has a `win` block
(NSIS, per-user, unsigned by configuration — see
[§ The Windows app installer shape — decided](#the-windows-app-installer-shape--decided)),
and `packaging/winget/manifests/d/DevToolbelt/DevteamApp/0.0.0/` now exists with the
same three-file layout as the CLI's manifest. What has not changed: no Windows build
of the app has ever been produced, there is no Authenticode certificate, and nothing
here has been through `winget validate`. The gap this closes is a **decision** gap —
ADR-0011's channel table promised a shape and none existed; one now does, on paper,
in the same unpublished state as every other row in this document.

**The CI trigger, stated once.** `ci.yml`'s `push` trigger is `branches: [main]`;
every other branch is covered by `pull_request` only, and a tag runs no CI. So a
branch with no open PR gets no CI at all, and the accurate coverage for every
gate in this document is **every pull request, plus pushes to `main`**. A tag
points at a commit of `main` that already ran it: `release.yml`'s `ci-passed`
job requires the `macos-gate` commit status and then waits for that run to end green
before anything is built, and `release.yml`'s `tag-name` job checks the tag's name (only
names its trigger matches).
`ci.yml`'s own header states that trade-off and how to opt in (open a draft PR). An
earlier version of this file said "on every push" in four places; it was simply false.

## What is left for the maintainer (by hand, and by exact name)

`release.yml` is written so that once the items below exist, a tag push publishes what it
can with no further code change: `vX.Y.Z` for the framework and the CLI channels, and
`app-vX.Y.Z` for the desktop app. For an app tag, the Mac files must already be in the
draft release (§ The macOS app). The app jobs ran for app-v0.15.1 without production
Windows signing — read
§ What is unverified before relying on any line of it.

### One-time: repository settings (Settings of `Dev-Toolbelt/dev-team-agents`)

- [ ] **Immutable releases on**, before the first publish (ADR-0027 § 4). The workflow
      creates each release as a draft, uploads, then publishes, so it is compatible
- [ ] **Make `Dev-Toolbelt/homebrew-devteam` public.** It was created private; `brew tap`
      fails for every user until it is public

### One-time: repository secrets (Settings → Secrets and variables → Actions)

| Secret | Needed for | Without it |
|--------|-----------|------------|
| `HOMEBREW_TAP_TOKEN` | `publish-homebrew-tap`: a fine-grained token, Contents read/write on `Dev-Toolbelt/homebrew-devteam` only | the job **fails** with a message naming the secret; the formula is then copied by hand |
| `WIN_ESIGNER_USERNAME`, `WIN_ESIGNER_PASSWORD`, `WIN_ESIGNER_CREDENTIAL_ID`, `WIN_ESIGNER_TOTP_SECRET` | Windows signing through SSL.com eSigner (ADR-0055), for the app's installers and the CLI's: the SSL.com account, the certificate's credential id and the eSigner TOTP secret (the base32 text behind the enrollment QR code). Put them in the **`esigner-production` environment**, not the repository secrets (below) | the installers are built **unsigned**; a partial set **fails** the release |
| `WIN_SIGNER_PUBLISHER` | Non-secret `esigner-production` environment variable containing the exact `SignerCertificate.Subject` of the production Authenticode certificate, including its `CN=` form. Read by `app-build-win` and `windows-cli.yml`, not by the Mac script | a build with all signing secrets fails closed and publishes no Windows updater metadata |
| `CLI_UPDATE_PUBLIC_KEY` | Repository secret: the Ed25519 public key PEM that matches `packaging/cli-update-public-key.pem` (§ The CLI update key) | `app-build-win` **fails** on every release, signed or not, because its key check always runs |

Only the `WIN_ESIGNER_*` and `WIN_SIGNER_PUBLISHER` items are optional: without them the
Windows installers are unsigned, and the release is a prerelease (ADR-0027). The public key is
not optional.

**The `MAC_CSC_*` and `APPLE_*` secrets are no longer read.** No job and no script reads them
since ADR-0136. The macOS app is signed and notarised on the maintainer's Mac (§ The macOS app).
Whether to delete these secrets from GitHub is the maintainer's decision, taken after a local
release has worked. Windows signing has no `.pfx` path: since the 2023 CA/B Forum rule a
new certificate cannot be exported to one, so the key stays in SSL.com's cloud HSM and
`app/build/sign-windows.cjs` signs through eSigner (ADR-0055).

**Where the production eSigner secrets live.** Create a GitHub environment named
`esigner-production` (Settings → Environments), add a deployment rule allowing only the tags
`v*.*.*` and `app-v*.*.*`, and store the four `WIN_ESIGNER_*` secrets plus the non-secret
`WIN_SIGNER_PUBLISHER` variable there. Copy that value exactly from the production certificate's
`SignerCertificate.Subject`; do not substitute a company display name. Add a tag ruleset
(Settings → Rules → Rulesets) limiting who may create those tags. `app-build-win` and the CLI
build that attaches installers run in that environment; with the secrets there and not in the
repository, no branch, pull request or dispatch from another ref can reach them. Together the
four values sign anything in the company's name, so rotate the password and re-enroll the TOTP
on any suspicion.

**Before buying, prove the chain against the sandbox.** Create a GitHub environment named
`esigner-sandbox` (Settings → Environments) holding `WIN_ESIGNER_SANDBOX_USERNAME`,
`WIN_ESIGNER_SANDBOX_PASSWORD`, `WIN_ESIGNER_SANDBOX_CREDENTIAL_ID` and
`WIN_ESIGNER_SANDBOX_TOTP_SECRET` with SSL.com's published demo account (their guide *eSigner
Demo Credentials and Certificates*), then run **Windows signing (eSigner sandbox)** from the
Actions tab. It signs the app's and the CLI's installers with a test certificate and publishes
nothing. The workflow file has to be on the default branch before it can be dispatched. Never
put the demo account in the repository-level secrets, which the release jobs read.

### One-time: accounts

- [ ] **Apple Developer Program** membership; a **Developer ID Application** certificate in the
      login keychain of the maintainer's Mac; an App Store Connect API key for `notarytool`
      (§ The macOS app, one-time setup)
- [ ] **An SSL.com OV code signing certificate with eSigner**, in the company's name
      (ADR-0055). Bought when the Windows app is released for real: it is valid for at most
      458 days. After issuance, enroll it in eSigner and keep the TOTP secret's text, not
      only the QR code
- [ ] **A GitHub personal access token with `public_repo`** for `wingetcreate`, kept on
      the machine that submits (`wingetcreate token --store`), never in this repository

### Every release

| Release | You push | The workflow produces | You do by hand |
|---------|----------|-----------------------|----------------|
| Framework + CLI | `vX.Y.Z` | the formula check (on Linux), the tap publish, the Windows CLI installers on the release, and the CLI's **winget manifests** (validated) as the artifact `winget-manifests-Devteam-X.Y.Z` | submit the winget manifests (below) |
| Desktop app | `app-vX.Y.Z`, only after `helpers/mac-release.sh` has uploaded the Mac files for that commit (§ The macOS app). The version must equal `app/package.json`'s `version`; `release-guard.mjs` enforces it | the dmg and NSIS installers, `SHA256SUMS.txt`, a GitHub release (prerelease unless **both** platforms are verified signed). Only if the dmg passed `stapler` + `spctl`: the cask as `homebrew-cask-devteam-app`. Only if every installer verified Authenticode `Valid`: `winget-manifests-DevteamApp-X.Y.Z` | copy the cask to `Casks/devteam-app.rb` in the tap; submit the app's winget manifests **after** the CLI's (its manifest depends on `DevToolbelt.Devteam`) |

### Submitting to winget (manual, the exact command)

The manifests are in the run's artifact `winget-manifests-<Package>-<version>` (Actions
UI, or `gh run download <run-id> -n winget-manifests-Devteam-X.Y.Z -D wm`). Then:

```bash
winget install Microsoft.WingetCreate           # once
wingetcreate submit --token <PAT with public_repo> \
  wm/d/DevToolbelt/Devteam/X.Y.Z                # the directory holding the three .yaml files
```

`wingetcreate submit` forks `microsoft/winget-pkgs`, pushes the manifests and opens the
PR; Microsoft's validation pipeline and a human review follow. The CLI's first submission
creates the package; the app's follows once `DevToolbelt.Devteam` is accepted.

## What's in this directory

| Path | What it is | Status |
|------|-----------|--------|
| `homebrew/devteam.rb` | Formula for the CLI (`scripts/cli/devteam` + `scripts/lib/devteam/`, plus the few core files the workflow definitions read, under `scripts/core`) | Installs and passes its own `test do` block through a real Homebrew, via `verify-formula-locally.sh`'s throwaway tap. Never installed from a **published** tap, and its `url`/`sha256` are still placeholders. |
| `homebrew/devteam-app.rb` | Cask for the desktop app's signed, notarised `.dmg` | Not published to the tap. `app-cask` renders it as the workflow artifact `homebrew-cask-devteam-app` only after a notarised macOS build, and nothing copies it to `Casks/` yet. No real version exists in this file. Its macOS floor and bundle id are no longer guesses — both are now read from `app/electron-builder.yml` (see the row below). `ruby -c` is the only **CI** check that touches it, and it passes. `brew style` has been run on it by hand and reports four unfixed cask-cop findings — see § Verification. |
| `winget/manifests/d/DevToolbelt/DevteamApp/0.0.0/` | winget multi-file manifest (version, installer, locale) for the **desktop app** | **M4.3 closeout.** Scaffold at a placeholder version, same discipline as the CLI's manifest. `InstallerType: nullsoft` is a **decided** shape (NSIS, per-user, unsigned-by-configuration — see [the Windows-app section](#the-windows-app-installer-shape--decided) below and `app/electron-builder.yml`'s `win`/`nsis` blocks), not a placeholder like the CLI's still-undecided `exe`. Still no Authenticode certificate to sign it with, and no Windows build has ever been produced. Contract-checked in CI; never through `winget validate`. |
| `winget/manifests/d/DevToolbelt/Devteam/0.0.0/` | winget multi-file manifest (version, installer, locale) for the CLI | Scaffold at a placeholder version — no Windows installer exists to point at. Contract-checked in CI; never through `winget validate`. |
| `verify-formula-locally.sh` | Exercises `devteam.rb` end to end through a real Homebrew (see Verification below) | Run and passing on macOS with Homebrew 7.0.6. Needs `brew` on PATH and Homebrew ≥ 7. The `packaging` job does not run it, to keep the PR gate short; `release.yml` runs it on `ubuntu-latest`, where the image ships Homebrew outside `PATH`. It passed there on 2026-12-28 against v2.60.1. |
| `../.github/scripts/ci/04-packaging.sh` | The CI gate for this directory: `ruby -c` on both formulas, plus the winget manifest contract | Runs on every pull request and on pushes to `main`/tags (the `packaging` job in `ci.yml`). Two advisories fire today, deliberately — see below. |
| `../.github/scripts/release/bump-homebrew-formula.sh` | Rewrites the formula's `url`/`sha256` to a released tag and digest | Covered by `tests/test_release_bump.py` (23 tests, green). The **workflow** that calls it has still never run. |
| `../.github/workflows/release.yml` | On a `vX.Y.Z` tag push, downloads that tag's release tarball, hashes it, rewrites a copy of the formula (the repo's stays a template), uploads the rewritten formula as an artifact, then on `ubuntu-latest` asserts that artifact's `url`/`sha256` against the computed digest and that nothing else in the file changed, and brew-installs it against the real tarball | Automated; first ran on v2.51.0, when the install ran on macOS. The install on Linux (ADR-0134) passed on 2026-12-28 in a temporary workflow, not yet in this one. **That job gates the tap**: `publish-homebrew-tap` needs it. No PR is opened. |
| `../.github/workflows/winget-manifests.yml` | Reusable workflow: renders a winget scaffold at the real version with the digests from the release's `SHA256SUMS.txt`, runs the `04-packaging.sh` winget gate over it, uploads it, and runs `winget validate` on `windows-latest` | Written, never run. The renderer is tested (`tests/test_release_render.py`); the Windows job is not |
| `../.github/scripts/release/render-winget-manifests.py`, `render-app-cask.py` | The renderers behind that workflow and the app's cask job | `tests/test_release_render.py` drives both, and runs the real gate over the rendered winget tree |
| `../.github/scripts/release/verify-mac-notarised.sh`, `stamp-code-signed.cjs` | Mounts the dmg and runs `codesign`, `stapler validate`, `spctl`; `stamp-code-signed.cjs` flips `CODE_SIGNED` in the checked-out copy of `app/src/main/build-info.ts` only, never in the committed file | The negative path was run locally (an ad-hoc-signed dmg fails all but the first check, exit 1). On 2026-12-28 every check passed for the dmg app and the zip app in a `mac-release.sh --dry-run` of 0.14.0. |

## Version source of truth

**Checked before writing this workflow, per the task that produced it:**
[`CLAUDE-md/versioning.md`](../CLAUDE-md/versioning.md) defines the policy (what bump
for what kind of change) but **not a file that stores the current version** — there is
no `VERSION` file and no version string embedded in `scripts/lib/devteam/*.py`. The
version of record is **the most recent `vX.Y.Z` git tag** (`v2.48.0` as of this
writing), read by:
- `devteam version` / `devteam bind` — resolves what's in the core store, which is
  populated from a tag via `devteam store install`
- `scripts/install.sh` and `scripts/lib/installer-fetch.sh` — resolve `latest` via
  the GitHub Releases/tags API, or take an explicit `vX.Y.Z`
- `.github/workflows/release.yml` (`tag-name` job) — validates the pushed tag's shape

**`release.yml` reads the same source of truth and introduces no second one.** It
never hand-picks or increments a version; it only reacts to whatever tag was just
pushed (`github.ref_name`), and writes that same tag string into the formula. If a
future change needs a version *inside* a file (for example, for the desktop app's
own `package.json`), that value must derive from the git tag at build time, not be
maintained by hand alongside it.

## Design decision: one artifact shape, not two

The task that produced this packaging asked for a workflow that "builds the package
tarball." It does not build a bespoke one. `scripts/install.sh` already installs
projects from GitHub's own auto-generated source archive for a tag —
`https://github.com/Dev-Toolbelt/dev-team-agents/archive/refs/tags/<tag>.tar.gz` —
which GitHub materialises automatically the moment the tag exists, no upload step
needed. `packaging/homebrew/devteam.rb` points at that exact same URL. `release.yml`'s
only job is to download that URL after the tag lands and hash the bytes it actually
receives — not to invent a second, differently-built artifact that only Homebrew
users would get, and that could drift from what `install.sh` users get.

One consequence worth stating plainly: `strip-tarball.sh`'s strip rules (which
`install.sh` applies **after** download, client-side) are irrelevant to the formula.
The formula's `install` block picks out only `scripts/cli/devteam` and
`scripts/lib/devteam/*.py` from the full, unstripped source archive itself — it
does not rely on `strip-tarball.sh` at all.

## Design decision: two layers of payload verification, not one duplicated check

`tests/test_packaging.py` and `verify-formula-locally.sh` overlap on purpose, and
neither replaces the other:

| | `tests/test_packaging.py` | `verify-formula-locally.sh` |
|---|---|---|
| What it is | The CI-portable **proxy**: it parses the formula's `install` block, stages exactly the paths that block names, applies the same `inreplace` shebang rewrite by hand, and runs the staged CLI | The **real thing**: a real `brew install` of the real formula through a real Homebrew |
| Where it runs | Every pull request and every push to `main`/tags, on Linux, no Homebrew needed | Anywhere `brew` is on PATH at Homebrew ≥ 7 — a maintainer's macOS machine, and `release.yml`'s `ubuntu-latest` runner on a tag |
| What it cannot see | Anything Homebrew itself does — dependency resolution, digest verification, `brew audit`'s rules, `bin.install_symlink` | Nothing on the system it runs on; but the PR gate does not run it, and no CI job runs it on macOS |

The proxy exists because a real `brew install` on every PR would lengthen the PR
gate — a cost choice, not an impossibility. The real thing exists because the proxy
assumes Homebrew behaves as the formula expects. Delete either and a whole class
of formula breakage stops being caught before a user hits it.

**What each one actually derives from the formula**, because they are not
symmetrical and an earlier version of this table claimed they were:

- `tests/test_packaging.py` parses the `install` block and derives **the payload**
  — every path the block's `.install` lines stage — so an edit to that block
  cannot leave the test checking the old file set. It also parses `depends_on` and
  the interpreter derivation and pins them against each other.
- `verify-formula-locally.sh` derives **the python dependency** from the
  `depends_on "python@X.Y"` line (it needs it to resolve the expected shebang and
  to know what the install may have pulled in). The payload paths it asserts are
  **written into the script**, not read out of the formula: the artifact stage
  greps the tarball listing for the literals `scripts/cli/devteam` and
  `scripts/lib/devteam/*.py`, and the install stage checks `lib/devteam` relative
  to the libexec directory it resolved. Moving the payload in the `install` block
  would be caught by the test, and by `brew install` failing outright, but not by
  a path this script derived.

## Prerequisites (per channel, before any of this can go live)

None of the items below has been done. They are account-level and third-party-review
prerequisites the repository owner holds; nothing in this session advanced any of them.

### Homebrew — CLI formula (`devteam.rb`)

- [x] **The tap repository exists**: [`Dev-Toolbelt/homebrew-devteam`](https://github.com/Dev-Toolbelt/homebrew-devteam),
      holding a README. It has no `Formula/` yet — the first one is the first release
      that contains the CLI, published by `release.yml`
- [ ] **The tap is public.** It was created private; `brew tap` cannot read a private
      repository without credentials, so every user's install fails until it is public
- [ ] **`HOMEBREW_TAP_TOKEN`** as a repository secret here: a fine-grained token with
      Contents read/write on `Dev-Toolbelt/homebrew-devteam` only. `release.yml`'s
      `publish-homebrew-tap` job pushes the verified formula with it; `GITHUB_TOKEN`
      cannot push to another repository. Without it the job **fails** with a message
      naming the secret
- [ ] **Actions may create pull requests** (repository setting) — see § What is left

### Homebrew — app cask (`devteam-app.rb`)

- [x] The Electron app itself (`app/`, decided by ADR-0015) and a build that
      produces the artifact shape the cask names: `npm run dist:mac` →
      `release/dev-team-agents-<version>.dmg` containing a universal
      `Dev Team Agents.app`. **This box is ticked for existence only** — the
      build is unsigned, no CI job runs it, and no artifact is committed
- [x] The tag is the version authority: `release-guard.mjs` (run by the `app-prepare` job)
      refuses an `app-v*` tag that differs from `app/package.json`'s `version` or a dirty
      tree, and the cask's `version` is then rendered from that same tag
- [ ] An Apple Developer ID (paid Apple Developer Program membership) in the login keychain of
      the maintainer's Mac. `helpers/mac-release.sh` signs with it; no CI secret holds it
- [ ] Notarisation credentials: a `notarytool` keychain profile on that Mac, made from an App
      Store Connect API key (§ The macOS app, one-time setup)
- [ ] A first `app-v*` release built with `helpers/mac-release.sh`, whose Mac files passed
      `verify-mac-notarised.sh` on the Mac. Only then is the rendered cask worth copying to the tap
- [ ] The same tap repository as above (a cask lives in `Casks/`, alongside
      `Formula/`, in one tap)

### winget — CLI manifest

- [x] **A decided Windows packaging shape for the CLI** (ADR-0028): a per-user NSIS
      installer with an embedded CPython — see
      [the next section](#the-windows-installer-shape-for-the-cli--decided-adr-0028)
- [x] **A build that produces it**: `windows-cli/build.py`, run by `release.yml`'s
      `windows-cli-installer` job, which also attaches the installers and their
      `SHA256SUMS.txt` to the tag's release
- [ ] Authenticode signing, through the `WIN_ESIGNER_*` secrets (ADR-0055). winget does
      not require signing, but the unsigned installer triggers SmartScreen for every user,
      as the app does. `windows-cli.yml` signs both installers on a tag build when the four
      secrets exist, verifies them and rewrites `SHA256SUMS.txt`; pull requests never sign
- [ ] A GitHub account able to open a pull request against
      `microsoft/winget-pkgs` (public repo, no special access needed — just review)

### winget — app manifest

- [x] **The manifest scaffold.** `packaging/winget/manifests/d/DevToolbelt/DevteamApp/0.0.0/`
      exists now (M4.3 closeout), at the same placeholder version and hash discipline
      as the CLI's sibling manifest. **This box is ticked for existence only** — see
      the unchecked items below for everything it still needs
- [x] **A decided Windows packaging shape.** NSIS, per-user, unsigned by
      configuration — see [§ The Windows app installer shape — decided](#the-windows-app-installer-shape--decided).
      `app/electron-builder.yml` now has `win` and `nsis` blocks
- [ ] A Windows build of the app. The `app-build-win` job builds it on `app-v*` tags; it
      has never run
- [ ] Windows code-signing (Authenticode) via the `WIN_ESIGNER_*` secrets (ADR-0055).
      Without them the installers are unsigned, SmartScreen warns, and **no app winget
      manifest is rendered**
- [ ] The rendered `winget-manifests-DevteamApp-<version>` artifact (real URLs and
      digests, from a verified-signed release) submitted with `wingetcreate submit`,
      after the CLI's package is accepted

## The Windows installer shape for the CLI — decided (ADR-0028)

This section is about the **CLI** package (`DevToolbelt.Devteam`) only; the app's shape
is [§ The Windows app installer shape — decided](#the-windows-app-installer-shape--decided).

| Piece | What it is | Where |
|-------|-----------|-------|
| Installer | NSIS, per-user (`%LOCALAPPDATA%\Programs\devteam`), no elevation, `devteam-setup-<version>-<arch>.exe` for x64 and arm64 | `windows-cli/devteam-cli.nsi` |
| Python | The official CPython **embeddable** distribution, pinned by URL and SHA-256 (cross-checked against python.org's sigstore bundle) | `windows-cli/pins.json` |
| `devteam.exe` | distlib's script launcher (the stub pip uses for console scripts), written at install time with an absolute shebang to the embedded `python.exe` | `windows-cli/postinstall.py` |
| Framework | The same version's tree, installed into the store with `devteam store install --activate-if-newer`; a newer version becomes `current` and bound projects are synced, a newer `current` is kept. `/CLIONLY` (passed by the desktop app) skips this row | `windows-cli/postinstall.py` |
| PATH | `bin\` appended to the user `PATH` through `winreg`, never NSIS strings (their 1024-character limit would truncate a long PATH); the uninstaller removes it | `windows-cli/postinstall.py` |
| Git for Windows | Offered through `winget install Git.Git --scope user` when no Git Bash is found; a silent install skips the prompt and the manifest declares `Git.Git` instead | `windows-cli/devteam-cli.nsi`, the winget manifest |

The uninstaller removes only its own directory and its PATH entry — never the store.

**Build it locally** (macOS, Linux or Windows; needs `git` and `makensis`, and reuses
the NSIS electron-builder downloads for the app when there is no `makensis` on PATH):

```bash
python3 packaging/windows-cli/build.py --arch all
```

The installers and `SHA256SUMS.txt` land in `packaging/windows-cli/dist/` (gitignored).
The framework comes from `git archive HEAD`, so a build is the committed tree.

**What is proven where.** `tests/test_windows_cli_installer.py` runs anywhere: the PATH
edit, the launcher's payload (Python starts the real CLI through it), the staged layout
the NSIS script copies, and the pins. The release job installs silently on a Windows
runner, runs `devteam.exe`, checks the store and the PATH, and uninstalls. The wizard and
its Git prompt are exercised only by a person.

## The Windows app installer shape — decided

Unlike the CLI section above, this one is a decision, not a set of candidates left
open for a Windows machine to settle. The reason it can be decided here is that the
question is not winget's opinion (undecidable from macOS) — it is which
electron-builder Windows target to point at, which is documented behaviour, not a
runtime unknown.

### The three candidates electron-builder and winget both describe

| | Shape | Signing | Install scope / UAC | Update & uninstall | Toolchain |
|---|---|---|---|---|---|
| **NSIS (`.exe`)** — chosen | Unsigned installs with a SmartScreen warning, as the unsigned Windows build ships today | `perMachine: false` (per-user) needs no admin elevation — an unsigned installer asking for elevation is the more alarming prompt of the two | NSIS's own generated uninstaller registers with Add/Remove Programs; signed artifacts publish updater metadata only after Authenticode verification | None — electron-builder's default, best-documented target, no external toolset |
| **MSI** | Also installs unsigned (a warning, not a refusal) | Same per-user option exists but is less idiomatic for MSI, which enterprises expect per-machine with GPO deployment | MSI's own uninstall path via Windows Installer service | Needs the WiX toolset wired into the build for no benefit this project needs (no enterprise/GPO deployment story is in scope) |
| **AppX / MSIX** | **Requires a trusted signing identity to install outside the Microsoft Store at all** — even a self-signed certificate must be imported into the user's trusted root store by hand before sideloading works; there is no "warned but allowed" path the way NSIS and MSI have | N/A — blocked before scope matters | Cleanest update/uninstall story of the three (App Installer service) | Off the table outright: no Authenticode certificate exists (packaging/README.md § Prerequisites), and MSIX cannot substitute a self-signed cert the way an ad-hoc macOS signature stands in for a while |

**Chosen: NSIS**, `perMachine: false`, `oneClick: false` (shows the install-location
wizard so a user who sees the SmartScreen warning also sees what they are agreeing
to). Wired in `app/electron-builder.yml`'s `win` and `nsis` blocks, with
`forceCodeSigning: false` making a future accidental signing attempt (found
credentials on a build machine) a no-op rather than a build failure — the explicit
counterpart to `mac.identity: null` on the macOS side. No
`certificateFile`/`certificatePassword` keys are set anywhere in the config, because
none exist to set.

**What this decision does not resolve.** `winget validate` and `winget install
--manifest` have never been run against
`packaging/winget/manifests/d/DevToolbelt/DevteamApp/0.0.0/` — see § Verification and
§ What is unverified below. Nothing here proves winget accepts an `InstallerType:
nullsoft` entry with a `Dependencies.PackageDependencies` pointing at
`DevToolbelt.Devteam`; that dependency stanza is this repository's best expression of
"the app needs the CLI" (ADR-0015's resolution order), not a confirmed winget
behaviour. And no Windows build of the app has ever been produced, so `InstallerUrl`
and `InstallerSha256` in that manifest are placeholders in exactly the sense the CLI's
are.

## Placeholders in this directory — what replaces them, and from where

| File | Placeholder | Replaced by | Source of the real value |
|------|------------|-------------|---------------------------|
| `homebrew/devteam.rb` | `url "...tags/vX.Y.Z.tar.gz"` | The real tag | `.github/scripts/release/bump-homebrew-formula.sh`, called by `release.yml`, from `github.ref_name` on tag push |
| `homebrew/devteam.rb` | `sha256 "REPLACE_WITH_SHA256_OF_RELEASE_TARBALL"` | 64-char hex digest | The same script, automatically — `sha256sum` of the downloaded tag tarball, never hand-written. The script refuses anything that is not 64 lowercase hex characters |
| `homebrew/devteam-app.rb` | Entire file marked UNRELEASED | A real cask, once a signed, notarised build has been released | Manual — write it against the actual signed, notarised `.dmg`; do not just fill in these placeholders. The header no longer claims the app is absent: `app/` exists, and its macOS dmg is signed by `helpers/mac-release.sh` |
| `homebrew/devteam-app.rb` | `version "0.0.0-unreleased"` | The app's real release tag (e.g. `app-v1.0.0`) | The `app-v*` tag, which `release-guard.mjs` requires to equal `app/package.json`'s `version`; `render-app-cask.py` writes it into the cask. **Coupled**: `dmg.artifactName: dev-team-agents-${version}.dmg` derives the dmg filename from `app/package.json`'s `version` while the cask's `url` derives it from this line, so the two must be one string at release time. They disagree today on purpose (`0.0.0` vs `0.0.0-unreleased`) and must not be reconciled by hand — see the cask header |
| `homebrew/devteam-app.rb` | `sha256 "NO_RELEASE_SHA256_DOES_NOT_EXIST_YET"` | 64-char hex digest of the real notarised `.dmg` | Manual — hash the actual release artifact once it exists; do not reuse the CLI formula's automation blindly, since a cask's artifact is signed/notarised and that should be verified, not just hashed. **Never the digest of a local unsigned build**, which is a different artifact with the same filename |
| `homebrew/devteam-app.rb` | ~~`depends_on macos: ">= :big_sur"`~~ — **no longer a placeholder** | `">= :ventura"`, measured | `app/node_modules/electron/dist/Electron.app/Contents/Info.plist` → `LSMinimumSystemVersion` **13.0** for Electron 44.5.1, mirrored by `mac.minimumSystemVersion: '13.0'` in `app/electron-builder.yml`. Big Sur was wrong in the dangerous direction: it licensed an install on a system the app cannot launch on. **Re-measure on every Electron major** — the floor moves with it, nothing checks the pair, and this is the one row in this table that comes back |
| `homebrew/devteam-app.rb` | ~~placeholder bundle id in `zap trash:`~~ — **no longer a placeholder** | `com.devtoolbelt.dev-team-agents-app` | `appId` in `app/electron-builder.yml`; `app "Dev Team Agents.app"` likewise matches its `productName`. Both confirmed against the build config, both still unchecked by any gate |
| `winget/manifests/.../DevToolbelt.Devteam.yaml` (version dir + all 3 files) | `0.0.0` (`PackageVersion`, directory name) | The real release version | Manual — rename the `0.0.0/` directory and update `PackageVersion` in all three files together when a Windows installer first ships. `04-packaging.sh` fails the build if those four edits disagree with each other |
| `winget/manifests/.../DevToolbelt.Devteam.installer.yaml` | Both `InstallerUrl` entries (`vX.Y.Z`, filenames) | Real asset URLs | Manual — wherever the installers actually get uploaded (a GitHub Release is the obvious place, not decided). `04-packaging.sh` refuses a half-bump in either direction: the URL's tag and `PackageVersion` must move together |
| `winget/manifests/.../DevToolbelt.Devteam.installer.yaml` | Both `InstallerSha256` (64 zeros — deliberately not a plausible-looking fake hash) | Real digests of the real installers | Manual — hash the actual artifacts; **do this after signing**, if the chosen shape signs, since signing changes the bytes and therefore the hash |
| `winget/manifests/.../DevToolbelt.Devteam.installer.yaml` | ~~`InstallerType: exe`~~ — **decided**: `nullsoft` (ADR-0028) | — | The URLs and digests remain placeholders; the real digests are in the release's `SHA256SUMS.txt` |
| `winget/manifests/.../DevToolbelt.DevteamApp.yaml` (version dir + all 3 files) | `0.0.0` (`PackageVersion`, directory name) | The real release version | Manual — same four-edit discipline as the CLI's row above, once a Windows build of the app first ships |
| `winget/manifests/.../DevToolbelt.DevteamApp.installer.yaml` | Both `InstallerUrl` entries — the tag segment is `vX.Y.Z` **with** the prefix, the filename segment is `X.Y.Z` **without** it, because `nsis.artifactName` interpolates `${version}` and only the tag carries a `v`. Making the two match is a 404 | Real asset URLs | Manual — wherever the app's Windows build actually gets uploaded (a GitHub Release is the obvious place, matching `app/electron-builder.yml`'s `nsis.artifactName`). `04-packaging.sh` refuses a half-bump in either direction |
| `winget/manifests/.../DevToolbelt.DevteamApp.installer.yaml` | Both `InstallerSha256` (64 zeros) | Real digests of the real installer `.exe` per architecture | Manual — hash the actual built artifacts; nothing here signs them, so no post-signing re-hash step is needed unless a certificate is added later |

**`depends_on "python@3.14"` is no longer on this list, and that is a change worth
naming.** It used to be here as a manual pre-publish step: *run `brew info python3`
and confirm the name has not drifted.* It had already drifted when that instruction
was written — the formula said `python@3.12` while homebrew-core's `python3` had
moved to `python@3.14`, which would have made every installer pull a second, older
python (~68 MB) for devteam alone. Two things changed. The declared dependency is
now current, and it is the **only** place the python version appears: `install`
reads the version back off the dependency instead of repeating it in the shebang
path. And the check is no longer something a human has to remember —
`verify-formula-locally.sh` parses the `depends_on` line, resolves
`brew info --json=v2 python3`, prints the two side by side on every run and calls
out a difference. It is still worth a glance at that output before publishing; it is
no longer a step that only happens if someone remembers it.

**Why the sha256 placeholders look the way they do:** `REPLACE_WITH_SHA256_OF_RELEASE_TARBALL`
and `NO_RELEASE_SHA256_DOES_NOT_EXIST_YET` cannot be mistaken for real hashes — they
fail Homebrew's format check immediately, and `bump-homebrew-formula.sh` refuses them
on the way in too. The winget zeros (`00000...0`, 64 characters, matching the required
hex-digest length) are the same idea in a format that must pass the schema's
length/hex-pattern check to be visibly wrong at review time rather than a plausible
fake. A plausible-looking fake digest is worse than either: it can be committed and
shipped without anyone noticing it doesn't match the actual artifact.

## The macOS app, built on the maintainer's Mac

The desktop app's dmg and zip are built, signed and notarised on the maintainer's Mac, by
`helpers/mac-release.sh`. CI does not build them. The decision is
[ADR-0136](../docs/development/adrs/0136-the-macos-app-is-built-on-the-maintainers-mac-and-ci-only-collects-it.md).
`app-collect-mac` (Ubuntu) takes the files from a draft release and checks their identity. It does not
check the signature. See [Limits](#limits).

This is the only procedure for an app release. `app/README.md` § Direct-download beta links here.

**Status.** Two `--dry-run`s of version 0.14.0 passed on 2026-12-28. The second (432 seconds) ran the script
with every check listed below: signature, notarisation, stapled ticket, Gatekeeper, team, bundle id and version
for the dmg app and the zip app, and `mac_release.py verify`. The zip app also started.
The first real release made this way is app-v0.15.1, published on 2026-12-29 from commit `eb8a20d`
([run 52525242140](https://github.com/Dev-Toolbelt/dev-team-agents/actions/runs/52525242140)). Its build and
upload took about 11 minutes, and the published Mac files have the SHA-256 values of the local build.

Run the script from the repository root. It needs `gh` signed in and a Node version that matches
`app/.nvmrc`. It takes a version and an optional commit (default `HEAD`):

```bash
bash helpers/mac-release.sh <version> [commit] [--dry-run]
```

What the script refuses, and when:

- **Before the build and again before the upload:** a published release, a second draft, an unexpected file on
  the draft, or a Release run of the tag that has not ended. That run could publish while files are being replaced.
- **Before the build:** a signing identity that is not of the project's Developer ID team, `3YUPW966XU`.
- **After packaging:** an app, in the dmg or in the zip, with another team, bundle id or version, or one that
  fails the signature, notarisation or Gatekeeper checks.
- **Before each upload:** a release that is no longer a draft.

`app-publish` publishes with `--latest=false`, so an app release never becomes GitHub's "Latest". It also
refuses a draft file whose digest GitHub does not report.

Dependencies install with `--ignore-scripts`. The Electron and electron-builder caches live in the temporary
folder, because a file that another project left in the shared caches could otherwise end up in the signed app.
Each run therefore downloads them again.

### One-time setup (the maintainer, on the Mac)

1. **Signing identity.** Keep a *Developer ID Application* certificate in the login keychain. Check it:

   ```bash
   security find-identity -v -p codesigning | grep "Developer ID Application"
   ```

   If more than one identity matches, set `MAC_RELEASE_IDENTITY` to the SHA-1 of the one to use. The identity
   must belong to team `3YUPW966XU`; the script refuses any other team.

2. **Notarisation profile.** In App Store Connect, create an API key that `notarytool` can use. Keep its
   `.p8` file outside the repository. Then run this in your own terminal:

   ```bash
   xcrun notarytool store-credentials devteam-notary
   ```

   Leave the key path, key ID and issuer ID to the prompts. Do not pass them as options: options end up
   in the shell history. The profile is saved in the login keychain. The name `devteam-notary` is the
   default. `xcrun notarytool store-credentials --help` lists every option.

3. **Allow `codesign`.** The first build asks whether `codesign` may use the signing key. Allow it.

4. **Encrypted backup.** Export the Developer ID certificate with its private key as a `.p12`, with a
   strong password. Store that file encrypted, away from this Mac. Keep the password in a password
   manager. No backup is known to exist yet: make one, and test a restore on a second Mac (§ When this Mac
   is unavailable).

5. **Pre-push hook.** Install the local gate once, from the repository root:

   ```bash
   bash helpers/mac-gate.sh install
   ```

   Without it, a tag can reach GitHub with no `macos-gate` status, and `ci-passed` then stops the release.
   The setup and the push rules are in `CLAUDE-md/push-and-ci.md` § Local macOS Gate.

**Never paste the API key, its key ID, the issuer ID or the `.p8` path into a chat, into a file in the
repository or into a script.** If one of them leaks, revoke the key in App Store Connect, create a new
one and run step 2 again.

The script reads three variables. Set them only to override the defaults:

| Variable | Default | Use |
|----------|---------|-----|
| `APPLE_KEYCHAIN_PROFILE` | `devteam-notary` | the `notarytool` profile to use |
| `APPLE_KEYCHAIN` | the login keychain | a keychain file that holds the profile |
| `MAC_RELEASE_IDENTITY` | the only Developer ID identity | its name or SHA-1, when several match |

### Rehearsal with `--dry-run`

```bash
bash helpers/mac-release.sh <version> <commit> --dry-run
```

The dry run builds, signs, notarises and verifies the app. It uploads nothing. The recorded rehearsal is
the 0.14.0 run of 2026-12-28 described in § The macOS app, built on the maintainer's Mac. The release conditions
(the commit is on `origin/main`, CI is green, the gate has passed, the tag is free) only warn in a dry
run. The signing identity and the notary profile are still required. The files stay in
`mac-release/out/<version>/` under the shared git directory. Print that directory with
`git rev-parse --git-common-dir`.

### Real release, in this order

Each step is its own command. The gate comes first, then `main`, then the tag. Do not combine the pushes.

0. **Raise the version, and commit it.** Set `version` in `app/package.json` and in `app/package-lock.json`
   to the new version, commit, and use that commit for every step below. The version must be new: a
   version that has a tag or a published release cannot be reused. The script refuses a tag that points
   at another commit.

1. **Run the gate on the commit.** Start it in its own terminal. It takes 21 to 32 minutes:

   ```bash
   bash helpers/mac-gate.sh run <commit>
   ```

   The run records a pass for the commit's tree. It pushes nothing.

2. **Push `main`.** The pre-push hook finds the recorded pass and the push returns at once:

   ```bash
   git push origin main
   ```

   If the hook refuses the push, read the log path it prints. Do not use `--no-verify`.

3. **Wait for CI.** CI on `main` must be green for `<commit>`. The next step checks this and stops if it is not.

4. **Build and upload to the draft.**

   ```bash
   bash helpers/mac-release.sh <version> <commit>
   ```

   **Keep the Mac unlocked until the script ends.** On 2026-12-29 `notarytool` did not find its profile while
   the screen was locked, and the script stopped before the build.

   `<version>` must equal `app/package.json`'s `version` at `<commit>`. The script creates the draft
   release `app-v<version>` if it does not exist, uploads the dmg, the zip and `latest-mac.yml`, and
   uploads `mac-build.json` last. It never creates the tag.

   **Never press "Publish release" on the draft by hand.** Publishing the draft at this point releases
   the Mac files alone, without the Windows files and `SHA256SUMS.txt`. Users who update would then get
   a release with one platform missing, and the version is used up. Only the Release workflow publishes.

5. **Create and push the tag, as two commands.** The script prints these lines when it finishes:

   ```bash
   git tag app-v<version> <commit>
   git push origin app-v<version>
   ```

   The tag push goes through the pre-push hook. The hook checks that the commit is on `origin/main` and
   posts the `macos-gate` status that `ci-passed` requires.

6. **The Release workflow runs.** Its jobs are `ci-passed`, `app-prepare`, `app-collect-mac`,
   `app-build-win`, `app-publish`, then `app-cask` and `winget-app-manifests`. `app-publish` publishes
   the release. Check the release page and its asset list.

### When a step fails

| Step | What happened | What to do |
|------|---------------|------------|
| 1, gate | The gate failed. The log path names the check | Fix the cause and run the gate again |
| 2, push refused | The hook has no pass for the tree, or its own files are missing | If it reports missing files, run `bash helpers/mac-gate.sh install`. Otherwise run the gate again |
| 3, CI not green | The script says CI on `main` is not green for the commit | Open the failed job in the CI run. Fix it on `main`, then start again at step 1 |
| 4, precondition | The commit is not on `origin/main`, or there is no gate pass | Go back to the step the message names |
| 4, "the notarytool profile … does not work" | `notarytool` did not find the profile. A locked screen can cause this even when the profile exists | Unlock the Mac and run the script again. Create the profile again only if it still fails |
| 4, tag conflict | `app-v<version>` already points at another commit | Do not move the tag. Bump the version |
| 4, build, signing, notarisation or verification | The script stops. Nothing is uploaded | Fix the cause and run the script again |
| 4, upload stops half way | `mac-build.json` is missing from the draft | Run the script again. It replaces the files in the draft |
| 4, "another run holds the lock" | Another run is still going | Wait for it to finish |
| 4, "already published" | The release is published | Published releases never change. Bump the version |
| 5, `ci-passed` finds no `macos-gate` status | The tag did not go through the hook | Run `bash helpers/mac-gate.sh install`. Then delete the tag on origin with `git push origin :refs/tags/app-v<version>` and push the same tag again, so that the hook posts the status. Do this only while the release is still a draft |
| 6, `app-collect-mac` finds no draft or incomplete Mac files | The upload was not finished, or the tag came first | Run the script for the tagged commit. Then choose "Re-run failed jobs" on the Release run |
| 6, `app-collect-mac` finds another commit or a wrong digest | The draft holds another build | Run the script for the tagged commit. Then choose "Re-run failed jobs" |
| 6, `app-publish` fails after it removed `mac-build.json`, or "Re-run all jobs" was chosen after that | "Re-run failed jobs" works: `app-publish` takes the Mac files from the workflow artifact. "Re-run all jobs" runs `app-collect-mac` again, and it fails because `mac-build.json` is gone | Choose "Re-run failed jobs". For "Re-run all jobs", run the script for the tagged commit first |
| 4, a Release run for the tag is queued or running | The script refuses before the build and again before the upload | Wait for that run to end, then run the script again |
| 4 or 6, unexpected asset in the draft | The script stops before it builds. The draft holds a file it did not make | Delete the extra asset in the draft, then run the script again |
| 6, `app-publish` finds a draft file with no GitHub digest | It retries, then stops before publishing | **Re-run failed jobs**, which uploads the files again |
| Published release has a wrong file | Nothing changes a published release | Bump the version |

**Re-run failed jobs or Re-run all jobs.** These two buttons do different things:

- **Re-run failed jobs** runs only the jobs that failed. A job that already passed keeps its earlier result.
  Use it after `app-publish` failed, because `app-publish` takes the Mac files from the workflow artifact.
- **Re-run all jobs** runs every job again, including `app-collect-mac`. Use it after a new Mac build, when
  `app-collect-mac` had already passed on the old files. Only "all jobs" takes the new build.
  After `app-publish` has deleted `mac-build.json`, "all jobs" fails in `app-collect-mac`. Run the script for
  the tagged commit first.

Choose **Re-run failed jobs** unless every job of the run must run again.

**A leftover draft.** A version that you abandon before its tag is pushed leaves a draft `app-v<version>`
with Mac files in it. Delete that draft on the Releases page and do not push its tag. Use the next version
for the next attempt. If the tag was pushed, treat the version as used: do not move or reuse the tag.

### The CLI update key

- `packaging/cli-update-public-key.pem` is committed. It is a public key. The `CLI_UPDATE_PUBLIC_KEY`
  secret must hold the same key.
- `app-build-win` runs `check-cli-update-key.cjs` before it builds. It fails when the file and the
  secret differ. The CLI installer jobs also read the secret.
- The Mac build stamps the committed file. The Windows build stamps the secret.
- Both steps accept one Ed25519 `PUBLIC KEY` block only. A private key is refused, and the error does not
  print the key.
- Rotation: merge the new committed file, and change the `CLI_UPDATE_PUBLIC_KEY` secret, before the next release. The two must match when that release runs. The private key that signs the CLI manifest must match the new public key. This section does not describe
  how an installed app moves to a new key. Check that before rotating.

### Secrets and variables the release reads

| Name | Kind | Read by |
|------|------|---------|
| `CLI_UPDATE_PUBLIC_KEY` | secret | `app-build-win`, the CLI installer jobs (the Mac build stamps the committed file instead) |
| `CLI_UPDATE_SIGNING_PRIVATE_KEY` | secret | the CLI manifest signing in `release.yml` and `windows-cli.yml` |
| `WIN_ESIGNER_USERNAME`, `WIN_ESIGNER_PASSWORD`, `WIN_ESIGNER_CREDENTIAL_ID`, `WIN_ESIGNER_TOTP_SECRET` | secret | `app-build-win`, `windows-cli.yml`; see the eSigner section above |
| `WIN_SIGNER_PUBLISHER` | variable | `app-build-win`, `windows-cli.yml` (the Mac script no longer reads it) |
| `HOMEBREW_TAP_TOKEN` | secret | `publish-homebrew-tap` |

No job and no script reads `MAC_CSC_*` or `APPLE_*`.

### Limits

- **CI does not verify the Mac signature.** It checks that the files match `mac-build.json`: the commit,
  the version, the SHA-256 of each file, `notarised: true`, and the names, sizes and SHA-512 values in
  `latest-mac.yml`. The signature and the notarisation are checked only on the Mac, by
  `verify-mac-notarised.sh`.
- **`mac-build.json` is not signed.** Anyone who can write to the releases can replace the files and the
  manifests together.
- **The build runs under the maintainer's account.** `npm ci` and the build run with a short list of
  environment variables and an empty `HOME`. That is not a sandbox. The packaging step runs with the real
  `HOME`, because the login keychain is found through it.
- **Every app release depends on this Mac**, its keychain and the certificate backup.
- **Not tested yet:** an installed 0.15.0 updating itself to 0.15.1, and the recovery paths on GitHub, such as
  "Re-run failed jobs" after a failed `app-publish`.

### When this Mac is unavailable

The Mac is the only place an app release can be built and signed, and the CLI release needs its
gate. Until another Mac is ready, these releases stop:

- **Desktop app, macOS and Windows.** The Windows app is released by the same tag, so it stops too.
- **CLI and framework releases.** A `vX.Y.Z` tag needs the `macos-gate` status, and only this Mac's pre-push
  hook posts it.

**Option 1: a replacement Mac.** Prepare it before you need it:

1. Import the `.p12` backup of the Developer ID certificate into the login keychain. The backup is
   not known to exist yet (step 4 of the one-time setup). Without it there is no replacement.
2. Create a notary profile from the same App Store Connect API key, with `xcrun notarytool store-credentials`.
   Use the default name or set `APPLE_KEYCHAIN_PROFILE`.
3. Install the hook: `bash helpers/mac-gate.sh install`.
4. Run the gate once, then `bash helpers/mac-release.sh <version> <commit> --dry-run` on a commit of
   `main` that has `packaging/cli-update-public-key.pem`. Check that it reports the same result as the 0.14.0 rehearsal.
5. Only then run a real release.

Test the restore of the certificate on the replacement Mac before you depend on it.

**Option 2: the emergency route.** Revert the workflow change of ADR-0136, which restores the old
`macos-latest` job. This works only while the `MAC_CSC_*` and `APPLE_*` secrets still exist in GitHub,
and no job reads them now. Deleting those secrets is the step that closes this route. That is why the
maintainer should decide to delete them only after a local release has worked and one restore of the
certificate backup has been tested (ADR-0136, open question 1). The revert is a code change and a PR, not
a single click, and it is a decision for the maintainer.

## Steps — routine release (once every prerequisite above is met)

## Steps — routine release (once every prerequisite above is met)

### 1. Cut the release the same way as always

```bash
git push origin main
git tag vX.Y.Z
git push origin vX.Y.Z
```

Run `bash helpers/mac-gate.sh run <commit>` first (21 to 32 minutes), then push `main` and the tag as two commands, from the Mac where the pre-push hook is installed. The push of `main` returns at once after a recorded pass. The hook refuses a tag whose commit is not on the remote's `main`, and it posts the
`macos-gate` status the release needs. Setup and recovery: `CLAUDE-md/push-and-ci.md` § Local macOS
Gate.

**Expected output:** `release.yml` triggers on the push; its `tag-name` job validates the tag
shape and nothing builds until its `ci-passed` job finds the `macos-gate` status and sees the
CI run of `main` for the tagged commit end green. Tag a commit of `main` that CI
ran on; the tag itself does not run CI. (An app release is tagged `app-vX.Y.Z`
instead; `tag-name` accepts both shapes, and every framework job skips on an
app tag.)

**Do not create the GitHub release by hand.** `release.yml`'s `windows-cli-installer` job
creates it, and the app's "Install the CLI" accepts only a release whose author is
`github-actions[bot]` (ADR-0028): a release made by hand is skipped, and its installers are
never offered. Turn on immutable releases once per repository, so a published asset cannot be
swapped afterwards.

### 2. Watch the formula check

The first job downloads the tag's tarball, hashes it and runs
`bump-homebrew-formula.sh` on a copy of the formula, handed on as an artifact. Nothing is
committed back to this repository: `packaging/homebrew/devteam.rb` stays a template on main
(the placeholders below are permanent there), and the tap is the one published copy. The check job (`ubuntu-latest`, with the Homebrew the image ships) then downloads the formula the bump job uploaded, asserts its
`url` and `sha256` equal the digest that job computed, that the url ends in this
tag, and that **nothing else in the file changed** (both files normalised and
diffed) — then runs `verify-formula-locally.sh` in release mode against that exact
URL and digest: a real `brew install` of the formula the tap will receive.

**Expected output:** a green `Check the rewritten formula's bytes, then brew-install against the real
tarball` job on the release run. Nothing in it installs on macOS. To check that before a release, run
`bash packaging/verify-formula-locally.sh` on a Mac; it is optional.

> **That check gates the tap:** `publish-homebrew-tap` needs it. Both jobs ran on v2.51.0,
> with the install on macOS. The install on Linux passed on 2026-12-28 in a
> temporary workflow; this job first runs there at the next framework tag.

### 3. Publish to the tap (automated, after the formula check passes)

`release.yml`'s `publish-homebrew-tap` job copies the formula the bump job produced —
the bytes the check job verified — to `Formula/devteam.rb` in
`Dev-Toolbelt/homebrew-devteam` and pushes it (to the tap's default branch; an empty tap
gets `main`). Without `HOMEBREW_TAP_TOKEN` it **fails** with a message naming the secret;
then do it by hand:

```bash
# Inside a checkout of the homebrew-devteam tap repo. The formula comes from the
# release run's `bumped-homebrew-formula` artifact — never from this repository,
# whose packaging/homebrew/devteam.rb is a template with placeholders:
gh run download <release-run-id> -R Dev-Toolbelt/dev-team-agents -n bumped-homebrew-formula -D /tmp/bumped
cp /tmp/bumped/devteam.rb Formula/devteam.rb
git commit -am "devteam X.Y.Z"
git push
```

**Expected output:** `brew install dev-toolbelt/devteam/devteam` resolves the new
version. **Unverified** — no release has run this job yet.

### 4. winget (manual, PR-gated)

`release.yml` builds the CLI installers and attaches them to the release, then its
`winget-cli-manifests` job renders the three manifests at this version (directory,
`PackageVersion`, `InstallerUrl`, `InstallerSha256` — the four edits `04-packaging.sh`
enforces — with digests read from the release's `SHA256SUMS.txt`), runs that gate over
them and runs `winget validate` on a Windows runner. Download the artifact and run
`wingetcreate submit` as written in § What is left. This step cannot be automated from
this repository — it is review by Microsoft, against Microsoft's repo.

### 5. The desktop app (`app-vX.Y.Z`)

`app-prepare` checks the tag, runs `release-guard.mjs` and detects whether the Windows signing
secrets exist (booleans only). No job builds the macOS app. `app-collect-mac` (Ubuntu) downloads the
dmg, the zip and `latest-mac.yml` from the draft release that `helpers/mac-release.sh` made, and
checks them with `mac_release.py verify`. `app-build-win` builds the installers; with the eSigner
secrets, it signs them and `Get-AuthenticodeSignature` checks each one.
`app-publish` writes `SHA256SUMS.txt` and publishes the release as a draft-then-publish
(immutable-release safe) — a **prerelease** unless both platforms verified. `app-cask` and
`winget-app-manifests` run only for a platform that verified, and only render artifacts.

## Verification

### Runs anywhere (no macOS, no Homebrew)

```bash
# The packaging gate: ruby -c on both formulas + the winget manifest contract.
# This is what CI's `packaging` job runs. Needs ruby and pyyaml; it installs
# pyyaml once if it is missing and fails rather than skipping if it still cannot.
bash .github/scripts/ci/04-packaging.sh

# Does the formula's declared payload actually run? Parses the install block,
# stages exactly those files, applies the shebang rewrite, runs the CLI.
python3 -m unittest tests.test_packaging

# Does the release bump script rewrite the formula correctly, idempotently, and
# refuse malformed input? Drives the real script against copies of the real formula.
python3 -m unittest tests.test_release_bump
```

**Expected result:** the gate prints
`packaging OK ✓ (with advisory findings: homebrew: release placeholders winget: unreleased scaffold)`
and exits 0; both test modules report `OK` — `Ran 12 tests` and `Ran 23 tests`
respectively. (Every count in this file was re-measured by running the command
printed beside it. Note the trap the third module carries:
`python3 -m unittest tests.test_json_contract` reports `Ran 1 test`, because that
module only yields its cases under discovery. Its real command is
`python3 -m unittest discover -s tests -t tests -p "test_json_contract.py"`, which
reports `Ran 35 tests`. The whole suite — `python3 -m unittest discover -s tests -t tests`,
which is what `.github/scripts/ci/03-python.sh` runs — reports `Ran 396 tests`.)

**The two advisory findings are expected and must stay green.** They report that
the Homebrew formula still carries its `vX.Y.Z`/`REPLACE_WITH_SHA256…` placeholders
and that winget is still at the `0.0.0`/`vX.Y.Z`/64-zeros scaffold — which is the
true state of this directory. They exist for the day someone reads `packaging/` and
concludes the channels are live. `04-packaging.sh`'s header records when each should
be promoted to blocking: once a release has actually gone out through that channel.

### Needs Homebrew ≥ 7 on PATH

Not macOS specifically — Homebrew runs on Linux and installs formulae there.
`release.yml` runs this same script on `ubuntu-latest`, with the Homebrew the image
ships outside `PATH`, so keeping it out of the PR gate is a cost choice, not an
impossibility.

```bash
# Real brew style + audit --formula + audit --strict --online +
# install --build-from-source + test + smoke, via a uniquely-named throwaway tap,
# against a tarball built from HEAD (`git archive … HEAD` — committed sources).
# Requires Homebrew >= 7; the preflight stage fails with that reason if it is older.
bash packaging/verify-formula-locally.sh
```

**Expected result:** a per-stage verdict table over twelve stages —
`preflight`, `artifact`, `tapsetup`, `style`, `audit`, `audit-strict`, `install`,
`brewtest`, `smoke`, `teardown`, `trust`, `immutability`.

`PASS` is what nine of them must report: `preflight`, `artifact`, `tapsetup`,
`install`, `brewtest`, `smoke`, `teardown`, `trust`, `immutability`. The other
three — `style`, `audit` and `audit-strict` — **record a verdict without gating
the run**: each reports `PASS` when clean and `FINDINGS` when not, and neither
value changes the exit code, because homebrew-core's house rules and a private
tap's requirements are not the same set. All three were `PASS` on the recorded
run. With `--keep`, `teardown` reports `SKIPPED` instead.

Read the script's header before the first run — it changes the machine and says
so. Reversible: it creates and removes a throwaway tap, installs and uninstalls
the `devteam` formula, and **will install the formula's declared python dependency
if the machine does not already have it** (announced loudly before the install,
and uninstalled again on exit only if that run is what installed it). Formulae
Homebrew pulled in *transitively* are detected and **reported, not removed** — the
teardown prints them with the `brew uninstall` line to run, because something else
on the machine may now depend on them, so "leaves the machine as it found it" is
not a claim this script makes.

**One change is permanent and deliberately not undone.** `brew style` and
`brew audit` are Homebrew *dev* commands; both bootstrap rubocop and the audit
gems into `$(brew --repository)/Library/Homebrew/vendor/bundle` — about 100 MB on a
prefix that has never run a dev command before (101 MB on the macOS machine these
documents were checked against). The script announces it before the stage that triggers it
and then leaves it alone: deleting that tree would damage Homebrew's own state,
and Homebrew reuses it for every later dev command.

Sandboxing: `DEVTEAM_HOME` points at a temp directory for every `devteam`
invocation, and `XDG_CONFIG_HOME` is set **per `brew` invocation** rather than
exported process-wide — git reads `$XDG_CONFIG_HOME/git/*` too, and the artifact
stage's `git describe`/`git archive` must see the user's real config. At exit the
script asserts the real `trust.json` and the tracked formula are both
byte-identical. Pass `--keep` to skip the **teardown only**: those two
assertions are read-only and still run, so a run that wrote to the tracked
formula cannot exit 0. After `--keep`, clean up by hand — the script prints the
three commands.

### What none of these replace

`winget validate` and `winget install --manifest` have never been run against the
winget manifests — **either set, CLI or app** — and cannot be from macOS or Linux.
`brew audit --cask` has never been run against `devteam-app.rb`. Neither channel has
been published. Adding the app's manifest set did not change this: `04-packaging.sh`
is a schema-and-cross-file-agreement check written against the manifest schema's own
JSON, not a stand-in for `winget validate`'s opinion, and it says nothing about
whether winget actually accepts `InstallerType: nullsoft` with a
`Dependencies.PackageDependencies` entry the way this manifest set writes it. A
Windows operator running `winget validate packaging/winget/manifests/d/DevToolbelt/DevteamApp/0.0.0/`
is the only thing that answers that.

On the cask, be precise about what the missing artifact does and does not block —
and note that "missing" now means *missing a signed, released* `.dmg`, not missing
any `.dmg`: a local `npm run dist:mac` build is not a release, and it is not a
substitute for the audit's subject. What is blocked is the **install**, the
**digest** and the **codesign/notarisation** checks — there is nothing published to
fetch or hash, and nothing signed to verify a signature on. It does not
block static style checking, and that checking is not clean:
`brew style packaging/homebrew/devteam-app.rb` reports seven offenses today, of
which **four are genuine cask cops** and are recorded here as a known, unfixed
state:

| Cop | Where |
|-----|-------|
| `Cask/StanzaOrder` | `depends_on macos:` out of order |
| `Cask/StanzaGrouping` | blank line inside a stanza group |
| `Cask/StanzaOrder` | `depends_on formula: "devteam"` out of order |
| `Cask/ArrayAlphabetization` | the `zap trash:` array is not alphabetical |

The other three (`Sorbet/StrictSigil`, `Sorbet/TrueSigil`,
`Style/FrozenStringLiteralComment`) are artefacts of checking a file *by path*:
Homebrew's rubocop config excludes those cops under `**/{Formula,Casks}/**/*.rb`,
and this file lives in `packaging/homebrew/`. Inside a tap's `Casks/` directory
they would not fire; the four cask cops would. None of the four is fixed.

**The same artefact applies to the formula, so do not read a bare
`brew style packaging/homebrew/devteam.rb` as contradicting the "clean" row
below.** Run directly on the tracked file it reports six offenses: the same three
path artefacts, plus three `FormulaAudit/Checksum` cops that fire on the
`REPLACE_WITH_SHA256_OF_RELEASE_TARBALL` placeholder. `verify-formula-locally.sh`
sees neither set — it styles a temporary copy that lives inside the throwaway
tap's `Formula/` directory and already carries a real url and digest. That is why
its `style` stage is clean while the tracked file is not, and both statements are
true of what they describe.

## What is proven, and by what

Every row names the thing that asserts it. A row with no named test or run does not
belong in this table.

| Claim | What asserts it |
|-------|-----------------|
| `devteam.rb` installs through a real Homebrew with its `install` block unmodified, and the resulting `bin/devteam` is executable and resolves | `verify-formula-locally.sh` stage `install`, run on macOS against Homebrew 7.0.6 |
| The `inreplace` shebang rewrite actually fires — the installed entry point runs the **declared** python, not whatever `python3` is first on `PATH` | Same run; the `install` stage reads the shebang off the fully-resolved binary and fails if it is still `#!/usr/bin/env python3` |
| `cli/` and `lib/devteam` land as siblings under `libexec/scripts`, which is what the entry point's `parent.parent / "lib"` lookup needs | Same run, `install` stage; and `tests/test_packaging.py::FormulaPayloadTest` from the parsed `install` block |
| The installed CLI lists its workflows (the core files under `libexec/scripts/core` are in place) | `tests/test_packaging.py::StagedPayloadRunTest`, the formula's `test do` block and the `smoke` stage |
| The formula's own `test do` block passes | `verify-formula-locally.sh` stage `brewtest` (`brew test --verbose devteam`) |
| The installed binary answers `path --json` and `version --json` with exactly one JSON object carrying `ok: true`, and creates no store | Same run, `smoke` stage, with `DEVTEAM_HOME` pointed at a temp directory |
| `brew style` and `brew audit --formula` are clean on this formula, as is `brew audit --strict --online` | Same run, stages `style`, `audit` and `audit-strict`. `brew audit` reported three real findings on the formula as first written — `Formula[…].opt_bin` where `formula_opt_bin(…)` is wanted, and two `refute_predicate` assertions where `refute_path_exists` is wanted. All three are fixed in the file today, and the re-run was clean. **`brew audit --new` is deliberately not run and its result must not be quoted:** every new-formula check in Homebrew 7's `FormulaAuditor` is gated on the core tap — the four git-forge notability checks via `get_repo_data`'s `return unless @core_tap` (`formula_auditor.rb:858`), the rest directly — so on a private-tap formula `--new` is byte-identical to `--strict --online` and reports nothing about homebrew-core eligibility. And it would not pass if it were reached: `verify-formula-locally.sh`'s own comment records that calling `SharedAudits.github("Dev-Toolbelt", "dev-team-agents")` directly returns `GitHub repository not notable enough (<30 forks, <30 watchers and <75 stars)` — the check is unreachable, not passing. A clean `--new` here would mean "the checks did not run", not "the formula would be accepted" |
| The declared python dependency and the interpreter the shebang points at can never name different versions | The formula derives the interpreter from `deps` instead of repeating the version (`devteam.rb`'s `install`), and `tests/test_packaging.py::test_python_dependency_and_interpreter_path_name_the_same_formula` pins it |
| Drift between the declared python and homebrew-core's current `python3` is reported, not remembered | `verify-formula-locally.sh` preflight parses the `depends_on` line, resolves `brew info --json=v2 python3`, and prints both with a note when they differ |
| The files the `install` block's `.install` lines name are **sufficient** to start the CLI — nothing else in the framework is needed | `tests/test_packaging.py::StagedPayloadRunTest`, on Linux in CI, with the `devteam` package reachable only through `subprocess` so the repository's own `sys.path` cannot satisfy a missing import. **Bound:** only the `.install` lines are read. Any other line in the block — an `rm_f`, a `mv`, a conditional — is skipped, so nothing here proves the block does not *subtract* from the payload afterwards. The module's own docstring states this |
| The formula bump rewrites exactly the `url` and `sha256` lines, is idempotent, re-bumps an already-released formula, refuses malformed tags and digests, and leaves every other line byte-identical | `tests/test_release_bump.py` — 23 tests driving the real `bump-homebrew-formula.sh` against copies of the real formula |
| A wrong `--repo` cannot write this release's digest into a formula whose `url` already carries the requested tag | The url verification is repo-qualified — it matches the whole `url "https://github.com/<repo>/archive/refs/tags/<tag>.tar.gz"` line, not the tag fragment — and `test_a_wrong_repo_is_refused_even_when_the_url_already_carries_the_tag` pins it. Before that, the tag-fragment grep matched a url that was already there while the repo-independent `sha256` anchor matched the digest just written, and the run exited 0 |
| A formula where the rewrite would land in more than one place is refused, not rewritten on a guess | The script counts occurrences of the same two EREs it rewrites with, and dies if either exceeds one; `test_a_second_string_literal_digest_is_refused_and_the_file_is_untouched` and `test_a_second_url_matching_the_anchor_is_refused`. A `bottle do` block is unaffected — its digests are spelled `sha256 <platform>: "…"` and carry no `sha256 "` for the anchor to match — so such a formula still bumps correctly (`test_a_bottle_blocks_keyword_digests_are_not_ambiguous_and_the_bump_lands`) |
| A failed bump leaves the formula byte-identical rather than half-rewritten | The script stages its write to a sibling temp file and `mv`s it into place only after verification passes; asserted by `test_a_wrong_repo_fails_and_leaves_the_formula_byte_identical` and the two temp-file tests |
| Both formulas are valid ruby, and the winget manifests agree with each other and with their version directory | `.github/scripts/ci/04-packaging.sh`, blocking, in the `packaging` job of `ci.yml`, on every pull request and on pushes to `main`/tags. It checks `ruby -c`; and for winget: YAML parse, classification by **declared** `ManifestType` (not by filename — a spec-correct additional `locale` manifest is legal, and there may be N of them beside the one `defaultLocale`), the filename then checked against that type, the required-field set per type, agreement of `PackageIdentifier`/`PackageVersion`/`ManifestVersion` across the files, the version-directory name matching `PackageVersion`, digest format, and `InstallerUrl` ↔ version agreement including a refusal of a half-done bump in either direction |
| An `InstallerUrl` cannot be pointed somewhere other than this project's releases | Same gate. The origin is **derived** from `scripts/install.sh`'s own `GITHUB_OWNER`/`GITHUB_REPO` — a file outside `packaging/`, so the edit that redirects the InstallerUrls cannot move the goalpost with them — and failure to read it is exit 2, not a finding. The URL is parsed rather than substring-matched: the tag is the first path segment after `…/download/` and must equal `v<PackageVersion>` exactly, so `v1.0.0-rc1` no longer satisfies `1.0.0` |
| A 64-zero `InstallerSha256` cannot reach a release | Same gate, blocking, with no manual promotion step: the zeros digest is licensed only while `PackageVersion` **and** the URL tag are both still the scaffold placeholders. Once both are real it fails; a half-bump is itself a blocking finding, so there is no path through the middle |
| The winget renderer produces the four coordinated edits for both packages, refuses a digest missing from `SHA256SUMS.txt` and a tag of the wrong shape, and its output passes the repository's own winget gate (while a directory left at `0.0.0` fails it) | `tests/test_release_render.py::WingetRenderTest`, which runs `04-packaging.sh` over the rendered tree via `WINGET_ROOT` / `PACKAGING_WINGET_ONLY` |
| The app cask renderer changes only `version` and `sha256`, drops the scaffold's comments, and its output parses | `tests/test_release_render.py::CaskRenderTest` |
| An unsigned or ad-hoc-signed dmg cannot pass `verify-mac-notarised.sh` | Run locally against an ad-hoc-signed test dmg: three of four checks fail, exit 1 |
| `after-build.cjs` prints the UNSIGNED banner and records `unsigned` when credentials are absent, and throws when credentials are present but the artifact cannot be verified | Run directly against synthetic build contexts; not under electron-builder |
| Every `run:` block in the three workflows parses as shell, and every `needs:` names a job | A local script (`bash -n` over each block, YAML load); not `actionlint`, which was not installed |
| Every shell script in this directory is shellchecked | `.github/scripts/ci/01-lint.sh` — its target set is `scripts helpers .github/scripts packaging`, 67 `*.sh` files, up from 55. Nothing under `packaging/` or `.github/scripts/` was linted by any gate before that change, so `verify-formula-locally.sh` and the release/CI scripts were unchecked when they were written |
| `manifestVersion 1.10.0`, the required-field sets, and the `InstallerType`/`NestedInstallerType` enums are what the manifests and this runbook say they are | Read from `microsoft/winget-cli`'s schema file for v1.10.0, confirmed 2026-11-25 (URL in the Windows-shape section above). 1.10.0, not the newest 1.12.0: the `windows-latest` image ships winget 1.11, which cannot validate a 1.12.0 manifest and could not be upgraded there. The two schemas require the same fields; 1.12.0 adds only the `font` installer type, which these packages do not use. Move to a newer ManifestVersion only once the image's winget knows it |

## What is unverified, and exactly why

| Item | Why it cannot be verified from this repository |
|------|--------------------------------------------------|
| `brew install` from a **published tap** | There is no `homebrew-devteam` tap repository. `verify-formula-locally.sh` removes the *tap-less* obstacle: Homebrew 7 rejects a formula file that is **not inside a tap** ("Homebrew requires formulae to be in a tap"), and separately disables `brew audit <path>` outright in favour of `brew audit <name>`, and refuses to load a formula from an untrusted tap. So the script creates a throwaway tap, trusts it inside a sandboxed `trust.json`, and installs from a path **inside that tap** — `brew install --build-from-source <tap>/Formula/devteam.rb` is a file-path install and it works, because the path is in a tap. What that cannot reach is the published path: nobody has ever run `brew tap` against a real repository and installed this formula from it |
| `brew install` of a **real release tarball** | The formula's `url` and `sha256` are still placeholders, and no release tarball exists for any digest to describe. The local verification installs from `git archive … HEAD` — committed sources, the same file layout but not the same bytes GitHub's codeload serves. Worth naming precisely, because it is the gap inside the gap: the recorded run packaged **committed** sources while testing a formula copy whose own edits were **uncommitted**, so what was installed and what was audited did not come from the same tree state. `release.yml`'s formula check installs from the real tarball, so it covers the codeload half on every tag |
| `release.yml` itself running end to end | It ran on v2.51.0: the bump, the `macos-latest` verification, the tap publish, the Windows CLI installers and the CLI's winget manifests passed. The rewrite logic lives in `bump-homebrew-formula.sh` with its tests. The install has since moved to `ubuntu-latest` (ADR-0134), where the verify script passed against v2.60.1 in a temporary workflow; the job itself first runs there at the next tag. It gates the tap: `publish-homebrew-tap` needs it, and no PR is opened |
| macOS signing and notarisation through `helpers/mac-release.sh` | Run for app-v0.15.1 on 2026-12-29: build, upload to the draft and publication. Before it, the second `--dry-run` of 0.14.0 on 2026-12-28 passed packaging with electron-builder 26.17.0 (the version in `app/package-lock.json`), Developer ID signature, notarisation, stapling, Gatekeeper for the dmg and the zip, and `mac_release.py verify`. Not tested: an installed 0.15.0 updating itself to 0.15.1. |
| The `app-*` jobs and the `winget-*` jobs | The app jobs passed for app-v0.15.1 ([run 52525242140](https://github.com/Dev-Toolbelt/dev-team-agents/actions/runs/52525242140)): the Mac collection, the check of the update key against its secret, unsigned Windows installers, draft-then-publish and the cask render. The app's winget job was skipped. Still unconfirmed: that `winget` exists on `windows-latest` and validates ManifestVersion 1.10.0; that `winget validate` accepts the `PackageDependencies` shape; that the Homebrew on the `ubuntu-latest` image is >= 7; that `choco install nsis --version 3.13.0` resolves; the draft-then-publish flow with immutable releases turned on (they are off); the `CODE_SIGNED` stamp of the Windows job; the unpinned `actions/setup-node@v4` (the other actions are SHA-pinned) |
| `brew audit --cask` on the rendered cask | Not run anywhere: the render job checks `ruby -c` only. Run it on the tap once a notarised cask exists |
| The app's own signing banner | `app/src/main/build-info.ts` keeps `CODE_SIGNED = false` in the committed file. The Mac path (`helpers/mac-release.sh`) and the Windows job flip it in their own working copy for a credentialed build. |
| `brew audit --cask` / any install of `devteam-app.rb` | The app now exists and builds, so the reason has moved: app-v0.14.0 has a published dmg from a build that was signed and notarised, but the cask has not been rendered into the tap or audited against it. An unsigned local build cannot stand in — `brew audit --cask` verifies a Developer ID signature and a notarisation ticket, which an ad-hoc-signed build does not have, so the audit's correct verdict on it is *reject*. The template cask in this directory still points at a 404 and carries `sha256 "NO_RELEASE_SHA256_DOES_NOT_EXIST_YET"`. **Static checking is not blocked, and is not clean:** `brew style` on the cask reports four genuine cask-cop findings today (`Cask/StanzaOrder` ×2, `Cask/StanzaGrouping`, `Cask/ArrayAlphabetization`), all unfixed — see § Verification. What is no longer unverified: the macOS floor and the bundle id, both now read off `app/electron-builder.yml` and the pinned Electron's `Info.plist` rather than guessed |
| Whether the dmg filename the cask builds is the one the build produces | The two `version` values that decide it are hand-maintained in two files and no step derives either from the `app-v*` tag. Nothing compares them: `04-packaging.sh` runs `ruby -c` on the cask and never reads `app/package.json`, and `05-app.sh` never reads the cask. A release whose stamping step is missing produces a cask whose `url` 404s for a reason that looks like a mirror problem |
| The app on winget, published | The manifest scaffold now exists (M4.3 closeout) — this row is no longer "there is no manifest", it is "the manifest has never been validated or installed". No Windows build of the app has ever been produced, so `InstallerUrl`/`InstallerSha256` are placeholders and there is nothing for `winget validate` to fetch yet |
| Whether winget accepts `InstallerType: nullsoft` with this manifest's `Dependencies.PackageDependencies` shape | The schema permits both fields; nothing here has asked `winget validate` whether it accepts a `PackageDependencies` entry naming a **CLI** package (`DevToolbelt.Devteam`) from an app manifest the way this file writes it. That is a winget-behaviour question, not a schema question, and only a real Windows machine answers it |
| Windows installer signing (CLI or app) | Wired through SSL.com eSigner (ADR-0055). **Proven against the sandbox** on 2026-10-31 ([run 41227949330](https://github.com/Dev-Toolbelt/dev-team-agents/actions/runs/41227949330)): CodeSignTool installs and verifies on `windows-latest`, and every app and CLI installer carries an intact eSigner signature (`UnknownError` under the test root, as expected). One release asks for **12 signatures**: per architecture the app's executable and `elevate.exe`, three NSIS uninstallers, three app installers, two CLI installers. **Never run against production** — no certificate yet — so `Valid` against a public root, the `esigner-production` environment and a release tag's signing are unconfirmed. Also unconfirmed: that `windows-cli.yml`'s `environment:` expression resolving to an empty name on a pull request runs the job with no environment |
| Anything winget accepts or rejects, for either package | `winget` runs on Windows only. `04-packaging.sh` checks the manifests against the schema's rules and against each other; it has never asked `winget validate` for its opinion, and the two are not the same authority. The CLI's installer shape is still undecided; the app's is decided (NSIS) but unbuilt |
| The `InstallerSha256` values in both winget installer manifests | 64 zeros in each — no Windows installer, CLI or app, has ever been built, signed or hashed |
| winget acceptance, for either package | Publication is itself a reviewed pull request to `microsoft/winget-pkgs`, against a real installer URL and hash that do not exist yet — review happens on Microsoft's infrastructure, not here |
| Whether a `portable` nested installer may point at a non-`.exe` launcher | The schema does not constrain it and Microsoft's manifest documentation does not address it. Only `winget validate` and `winget install --manifest` on a real Windows machine answer it — see the open question above. This applies to the CLI's candidates (b)/(c) only; the app's NSIS shape does not use a nested installer |

## Contacts

| Role | Name / Channel |
|------|---------------|
| Primary owner | dev-team-agents maintainers |
| Escalation | repository issues — `Dev-Toolbelt/dev-team-agents` |
| On-call | none — this is not a production service |
