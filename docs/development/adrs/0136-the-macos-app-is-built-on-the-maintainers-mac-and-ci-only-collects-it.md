# ADR-0136: The macOS app is built, signed and notarised on the maintainer's Mac, and CI only collects it

**Date:** 2026-12-28
**Status:** Accepted; amends ADR-0027 (the 2026-10-02 note and the build provenance alternative), ADR-0079 (section 2), ADR-0087 (decision 5) and ADR-0134 (decision 1)
**Deciders:** dev-team-agents maintainers; `software-architect`; `devops-specialist`
**Applies to:** `helpers/mac-release.sh`, `.github/scripts/release/mac_release.py`, `.github/scripts/release/ed25519-public-key.cjs`, `.github/scripts/release/check-cli-update-key.cjs`, `.github/scripts/release/stamp-cli-update-key.cjs`, `.github/workflows/release.yml`, `app/build/after-build.cjs`, `app/electron-builder.yml`, `packaging/cli-update-public-key.pem`, `tests/test_mac_release.py`

## Context

[ADR-0134](0134-the-macos-checks-leave-ci-for-a-local-gate-on-the-maintainers-mac.md) took the macOS checks out of CI, because GitHub
often never assigned a macOS runner. It left one macOS job, `app-build-mac` in `release.yml`, which built, signed, notarised and
verified the desktop app on `macos-latest`. An app release could still wait for a runner that never came.

The app is signed with an Apple Developer ID and needs macOS to be signed and checked with Apple's tools. The maintainer's Mac can
do that work. The updater adds a constraint: it picks the newest app release first and only then looks for `latest-mac.yml`
(`app/src/main/appUpdater.ts`). A release published without its Mac files would leave Mac users with no update.

## Decision

1. **The Mac builds first, the tag comes second, and CI publishes last.**
   1. `helpers/mac-release.sh <version>` checks that the commit is on `origin/main`, its CI run is green, it has a macOS gate pass,
      and no tag or published release conflicts with it. It refuses while a Release workflow run for the tag is queued or running,
      both before the build and before the upload.
   2. It builds in a clean clone of that commit, signs, notarises and verifies the result. It then uploads the dmg, the zip and
      `latest-mac.yml` to a draft release, and `mac-build.json` last. The presence of that file says the other three are complete.
   3. The maintainer creates and pushes `app-v<version>`. The script never creates the tag.
   4. `app-collect-mac`, on Ubuntu, replaces `app-build-mac`. It downloads the four files from the draft and checks them.
   5. `app-publish` adds the Windows files and `SHA256SUMS.txt`, sets the notes, deletes `mac-build.json`, checks that the draft holds
      the expected files and nothing else, and publishes.
2. **CI checks the identity of the files, not their signature.** `mac_release.py verify` requires the commit and the version of the
   release, a `notarised: true` statement, the SHA-256 of each file, and a `latest-mac.yml` whose names, sizes and SHA-512 values match
   the files. Any mismatch stops the release.
3. **The Mac verifies the signature and the notarisation.** `verify-mac-notarised.sh` runs `codesign`, `stapler` and `spctl` on the app
   inside the dmg and on the app inside the zip, which is what the updater installs. It also checks the team, bundle id and version of both.
   Nothing is uploaded unless all of them pass.
4. **Credentials stay in the login keychain.** `CSC_NAME` selects the signing identity and `APPLE_KEYCHAIN_PROFILE` names a `notarytool`
   profile. The script writes no credential to a file or an argument. No job reads an Apple secret. The script accepts only the
   project's Developer ID team (`3YUPW966XU`), and it checks team, bundle id and version on both the dmg and the zip app.
   The dependencies install with `--ignore-scripts`, and the Electron and electron-builder caches are new for each run, so a
   file left in the shared caches of the account cannot end up in the signed app.
5. **The CLI update trust key is committed**, as `packaging/cli-update-public-key.pem`. The Mac build stamps this file and the Windows
   build stamps the `CLI_UPDATE_PUBLIC_KEY` secret. `app-build-win` compares the two before it builds and fails when they differ.

## Rationale

**The order.** With the Mac files already in the draft, one workflow run can check both platforms and publish them together. The updater
ignores drafts, so no user sees a release with one platform missing. The opposite order, where CI prepares the Windows files and the Mac
publishes, would need a second trigger: the cask and winget jobs run after publication, and the run of the tag would have ended by then.

**The public key.** It only verifies signatures on the CLI update manifest, and every signed app already contains it, so it is not a
secret. The first value was taken from the published app 0.14.0. The check and the stamp accept only one Ed25519 `PUBLIC KEY` block.
Node's `createPublicKey()` also accepts a private key and derives the public half from it, so the text is matched before it is parsed. A
private key is refused, and the error does not print the value.

## The change of trust

CI used to build the app on a disposable machine and verify the signature and the notarisation itself. It now takes both on the word of
the maintainer's Mac.

`mac-build.json` is not signed. It protects against an incomplete upload, a build of another commit and a damaged file. It does not
protect against a person or a token with write access to the releases, who can replace the files, `latest-mac.yml` and the manifest
together. `app-collect-mac` would accept them. Once it has, `app-publish` uploads its own copy again and compares the draft with it.
After publication the same access is enough to replace an asset: ADR-0027 (decision 4) requires GitHub's immutable releases setting, and
it was off for this repository on 2026-12-28.

What still protects a user:

- **An update of an installed app.** `electron-updater` hands the zip to Squirrel.Mac, which checks the new app against the designated
  requirement of the running one. A replacement signed by another developer is refused. The hashes in `latest-mac.yml` add nothing here,
  because they come from the same release.
  - **Open question (not fixed):** a genuinely signed OLD build, with a feed that claims a higher version, also passes this check.
    Electron has `ElectronSquirrelPreventDowngrades` (an `Info.plist` key). It is not set in this app today. Setting it is not decided here.
- **The Apple secrets are repository-level.** Any account or token that can push a workflow file can read them from any branch, and sign
  as the project. This is the reason the secrets should be deleted after the first successful local release and one tested restore of
  the certificate backup. The maintainer decides.
- **A first download.** Gatekeeper checks the signature and the notarisation of a quarantined app. It does not check that the developer is
  this project: an app notarised by another developer passes. `SHA256SUMS.txt` does not help either, because CI computes it from the same files.

## The build is not a sandbox

`npm ci` and the JS build run with an allowlisted environment and an empty `HOME`, with no credential or token in either. That is the
only separation. The code still runs under the maintainer's account and can read any file the account can, by its full path.

Packaging runs with the real `HOME`, because the login keychain is found through it. `electron-builder` and its dependencies therefore
run beside the signing identity and the other files of the account. The npm cache is kept between runs.

## Failure and repetition

| Case | What happens |
|------|--------------|
| Build, signing, notarisation or verification fails | Nothing is uploaded. Run the script again |
| The upload stops half way | `mac-build.json` is missing, so `app-collect-mac` refuses the draft. Run the script again; it replaces the files in the draft |
| The tag is pushed with no complete Mac build | `app-collect-mac` fails and nothing is published. Run the script, then "Re-run failed jobs" |
| The draft holds a build of another commit, or a wrong digest | The release stops. Run the script for the tagged commit, then "Re-run failed jobs" |
| The draft holds an unexpected asset | The script stops before it builds. Remove the asset from the draft, then run the script again |
| GitHub reports no digest for a draft file | `app-publish` retries, then stops before publishing. "Re-run failed jobs" uploads the files again |
| "Publish" pressed on the draft by hand | The Mac files alone are released, without the Windows files, and the version is used up. Bump the version |
| The tag already points at another commit | The script refuses. Bump the version |
| `app-publish` fails after it deleted `mac-build.json` | "Re-run failed jobs" works, because the job takes the Mac files from the workflow artifact |
| "Re-run all jobs" after that deletion | `app-collect-mac` runs again and fails. Run the script again first, or use "Re-run failed jobs" |
| The release is already published | The script and the workflow refuse to change it |

`--dry-run` builds, signs, notarises and verifies, and uploads nothing. The release conditions (`main`, CI, gate, tag) only warn, and the
signing identity and the `notarytool` profile are still required. The files stay in the `mac-release/out/` folder of the shared git directory.

## Alternatives Considered

| Alternative | Why rejected |
|-------------|-------------|
| Keep `app-build-mac` on `macos-latest` | It keeps the wait for a runner that ADR-0134 ended everywhere else |
| CI drafts the Windows files and the Mac publishes | The cask and winget jobs would need a second trigger after publication |
| The Mac as a self-hosted runner | On a public repository, pull requests from forks could run code on it (ADR-0079) |
| Paid larger macOS runners | A recurring cost, for work the maintainer's Mac can do (ADR-0134) |
| Verify the signature on Linux in CI | Not evaluated. No tool was tried, so this ADR does not say whether it would work. It could be added later without changing the order |

## Consequences

### Positive
- No workflow asks for a macOS runner, and a test enforces it with no exception.
- No Apple credential is needed in GitHub to make a release.
- A signing or notarisation failure shows before the tag exists.

### Negative
- **CI no longer proves that the Mac app is signed.** It repeats what the Mac reported.
- **An app release depends on one Mac**, its keychain and its integrity. The certificate and its private key need an encrypted backup. No backup is known to exist yet. The runbook (`packaging/README.md` § When this Mac is unavailable) names the replacement-Mac steps and the emergency revert.
- **There is no unsigned Mac path in the release any more.** A tag with no notarised Mac build stops, and the Windows files wait with it.
- **The Windows job needs the `CLI_UPDATE_PUBLIC_KEY` secret on every release**, even for an unsigned build, because the comparison always runs.
- **A key rotation has two places to change**, the secret and the committed file.
- **`app-collect-mac` holds `contents: write`**, because GitHub shows a draft only to a token with push access. `actions/checkout`
  receives that token by default too. `persist-credentials: false` only stops the token being saved in the git configuration; it does
  not keep the token from the checkout step. The download step writes nothing.

### Neutral
- The Windows build and its signing do not change, and the cask job only takes its input from the new job.
- An unsigned Windows build still makes the release a pre-release (ADR-0027).

## Test evidence

The tests run the manifest checks on real files, and `mac-release.sh` with fake Apple tools and a fake `gh`.

Rehearsal evidence: two `--dry-run`s of version 0.14.0 passed on 2026-12-28. The first, at commit `28df9e8`, took 511 seconds and ran
`spctl` on the dmg app only. The second, with the fixes of the scoped review, took 432 seconds. It installed with `--ignore-scripts` and
new caches, and the signature, notarisation, ticket, Gatekeeper, team, bundle id and version checks passed for the dmg app and the zip
app. Nothing was uploaded. These are steps 16 and 17 of `docs/development/plan-macos-off-ci.md`.

**First real release: app-v0.15.1, published on 2026-12-29 from commit `eb8a20d`.** The script built, signed, notarised and verified the dmg
and zip apps in about 11 minutes and uploaded them to the draft. After the tag push, [run 52525242140](https://github.com/Dev-Toolbelt/dev-team-agents/actions/runs/52525242140)
collected the Mac files, built the Windows installers and published the release. The published Mac files have the SHA-256 values of the
local build, `mac-build.json` is gone, and "Latest" stayed v2.61.0. It is a pre-release, because Windows is unsigned.

The first attempt stopped before the build: `notarytool` did not find its profile while the Mac's screen was locked. The same profile
worked after the unlock.

Still not tested:

- an installed 0.15.0 updating itself to 0.15.1;
- the recovery paths on GitHub, such as "Re-run failed jobs" after a failed `app-publish`;
- a release with production Windows signing.

## Open questions for the maintainer

1. **The Apple secrets in GitHub.** No job reads `MAC_CSC_*` or `APPLE_*` any more. While they exist, reverting this decision restores the CI
   build, and they stay a copy of the signing credentials outside the Mac. Whether to delete them is decided after a local release has worked and one restore of the certificate backup has been tested. The maintainer decides.
2. **The repository's "Latest" release. Solved.** App releases are published with `--latest=false`, so GitHub does not mark an `app-v*`
   release as "Latest". `install.sh`, `devteam update` and the update check keep reading a `v*` release (ADR-0028, decision 7).
   The risk is older than this ADR. app-v0.15.1 confirmed the fix: "Latest" stayed v2.61.0 after publication.

## Revisit when

- GitHub assigns macOS runners reliably, or the project gets a dedicated one.
- A second person needs to release the app.
- One of the open questions is decided, or a check of the signature on Linux is evaluated.
