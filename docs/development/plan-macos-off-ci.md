# Plan — macOS off CI, a local Mac gate and a locally built dmg

**Status:** Approved on 2026-12-27, both phases. Finished on 2026-12-29 with app-v0.15.1, the first app release made this way.
What to do with the Apple secrets in GitHub is still the user's decision (ADR-0136, open question 1).

**Approval covers** local work, commits on `ci/macos-off-ci` and in-scope review fixes. Every push, merge,
tag, release and hook installation is asked separately.

## Context

In the last 25 CI runs, 78 of 164 macOS job requests never got a runner. Linux and Windows lost none. The
user decided to run on the maintainer's Mac, before a push to `main`, what the macOS jobs run today, and to
remove macOS from the PR CI and from the release. Linux and Windows jobs stay.

Facts that shape the plan, read on 2026-12-27:

- macOS runs in four jobs: `python` (three shards, with the provider contracts in shard 1) and `app-cross` in
  `ci.yml`; `verify-formula-against-the-real-tarball` and `app-build-mac` in `release.yml`.
  `macos-cli-payloads` in `windows-cli.yml` runs on Ubuntu.
- `origin/main` (`a3123a7`) is red on shellcheck. A release waits for a green `main` (ADR-0079), so none can
  pass until that is fixed.
- `origin` is an SSH remote.
- The app updater picks the newest release first and then looks for `latest-mac.yml`
  (`app/src/main/appUpdater.ts`). A release without its Mac files would leave Mac users with no update.

## Scope

**In scope**

- Phase 1: the local gate and its hook, `ci.yml`, the release status check, the formula check on Linux, the
  shape tests, ADR-0134 and the docs.
- Phase 2: the local dmg build, the job that collects it, ADR-0136 and the release docs.

**Out of scope**

- Windows signing, the Windows and Linux Python legs, product code, branch protection, a sandbox for the
  gate, and lint or any other Linux job inside the gate.
- Deleting the Apple secrets from GitHub. They stay until a local release has worked; the user decides then.

**Provider parity:** no provider-facing behavior changes. The contracts keep covering every provider in
`ALL_PROVIDERS` (`claude`, `opencode`, `codex`), on Linux in CI and on macOS in the gate.

## Approach

The work is on `ci/macos-off-ci`, cut from `e261f20`, the tip of `ci/shorten-critical-path` (PR 14). Another
session owns that branch and lands the merge of `origin/main` there; this branch then takes its final commit.
Building on PR 14 keeps its Linux 3.9 floor and three shards, which are what remains once macOS goes.

There are two phases because the dmg needs manual Apple setup, which must not hold up the CI fix. Until phase
2 merges, `app-build-mac` stays on `macos-latest`, the only macOS job left.

## Decisions

### 1. The gate runs what the macOS jobs run, on a clean copy

`helpers/mac-gate.sh` runs the full Python suite, the app tests (`APP_CHECKS=tests-only`) and the provider
contracts for the three providers. Nothing else.

- **Clean copy:** a temporary local `git clone` checked out at the pushed commit, never the dirty checkout. A
  worktree would share `.git/config` and the hooks, and appear in other sessions' worktree lists.
- **Clean environment:** built from an allowlist, so `GIT_*`, tokens and `DEVTEAM_*` are dropped, with a HOME
  and an npm cache of its own.
- **Concurrency:** a lock allows one gate at a time. `run-contracts.sh` uses `mktemp -d` instead of the fixed
  `/tmp/staging-*` and `/tmp/fixture-*` paths.
- **Node:** the version in `app/.nvmrc`, from PATH or nvm. When it is missing, the gate stops and prints the
  install command.

### 2. A pass is recorded by tree

- The record lives under the shared `.git` directory, keyed by tree SHA, so a merge commit with identical
  content needs no second run.
- A different tree, Python version or macOS version invalidates it. A failed run records nothing.
- With no record, the hook runs the gate inline. git opens the SSH connection before `pre-push`, so GitHub may
  drop it during a long run; the pass is already recorded and pushing again is instant.
- `helpers/mac-gate.sh run [commit]` runs the gate ahead of the push. Agents run it in the background, because
  their foreground commands stop at 10 minutes.

### 3. What the hook enforces, and what it does not

| Case | Result |
|---|---|
| Push of `refs/heads/main` through the hook | Needs a pass, recorded or run now |
| Push of any other branch | Not gated |
| Merge in the GitHub UI, another machine, `--no-verify` | The commit reaches `main` untested on macOS. Nothing stops it |
| Release tag through the hook | The commit must be on `origin/main` and have a pass. The hook then posts the status |
| Release tag around the hook | `ci-passed` finds no status and stops the release before any build |

**Release status contract:** a commit status with context `macos-gate` and state `success` on the tagged
commit, read by `ci_runs.py require-status` in the `ci-passed` job, which needs `statuses: read`.

The status is the maintainer's statement, not proof: anyone with write access can post one. It prevents
accidents, not a malicious maintainer.

### 4. The hook is versioned and contributor-only

The source is `helpers/git-hooks/pre-push`, installed by `helpers/mac-gate.sh install`. The package already
strips `helpers/`. An existing hook is never overwritten; `--chain` keeps it and runs it first with the same
input. On Linux and Windows, `install` says it is not needed and the hook exits 0.

### 5. Measured duration

21 to 26 minutes: the gate passed in 1,572 s on commit `81a1ce7` and in 1,256 s on `8e2f845`, on this Mac (10 cores, macOS 26.5.1, node
24.21.0, Python 3.15.0) with other sessions active. The Python suite used six parallel jobs; a higher `PY_JOBS`
is unmeasured.

An earlier run failed after 1,908 s for two reasons in the gate itself: a temp folder named `python` tripped the
hook guards under test, and six renderer tests missed their timeouts beside the Python suite. The parts now run
one at a time, in folders with neutral names.

### 6. The provider contracts also run on Linux

One `ubuntu-latest` job runs the three providers after the gates. ADR-0119 removed the Linux contracts for
cost, but the whole step took 97 s on macOS. Without this job, pull requests would have no provider coverage.

### 7. The formula check runs on `ubuntu-latest`

The Ubuntu 24.04 image ships Homebrew 7.0.17 outside PATH, all nine dependencies have Linux bottles, and
`verify-formula-locally.sh` shows no macOS-only command. It passed there on 2026-12-28 against v2.60.1 (step 9). The
automatic install test on macOS is lost and becomes an optional check before a release.

### 8. The dmg is built first and CI collects it

1. `helpers/mac-release.sh <version>` checks that the commit is on `origin/main`, that its CI is green and
   that it has a gate pass.
2. In a clean clone it stamps `CODE_SIGNED` and the update trust key. `npm ci` and the JS build run without
   credentials; then it packages, signs and notarises.
3. It runs `verify-mac-notarised.sh`, then uploads the dmg, the zip and `latest-mac.yml` to a draft release.
4. It uploads `mac-build.json` last, with the commit, the digests and the notarised result.
5. The user pushes the tag. `app-collect-mac`, on Ubuntu, replaces `app-build-mac`: it checks the commit, the
   digests and the hashes inside `latest-mac.yml`, then provides the same `app-mac` artifact and `notarised`
   output.
6. `app-publish` writes `SHA256SUMS.txt`, sets the notes and the prerelease flag, removes `mac-build.json` and
   publishes. The cask job does not change.

| Topic | Design |
|---|---|
| Signing | `CSC_NAME` selects the keychain identity. `after-build.cjs` learns it; today it knows only `CSC_LINK` |
| Notarisation | A `notarytool` keychain profile, through `APPLE_KEYCHAIN_PROFILE`. No credential goes into a file or an argument |
| Trust key | A public key, committed as `packaging/cli-update-public-key.pem`. CI fails if it differs from the secret. The first value comes from the published app |
| Auto-update | Mac and Windows files go public together or not at all. The updater ignores drafts |
| Failure half way | Nothing is published. Re-run the script or the failed jobs. A missing `mac-build.json` or another commit stops the release |

Rejected: CI drafts the Windows files and the Mac publishes. The cask and winget jobs would need a second
trigger after publication.

**What is lost:** the dmg no longer comes from a disposable machine. Every app release depends on this Mac, its
keychain and its integrity. The code the gate and the build run, npm install scripts included, runs under the
user's account near the signing identity. The clean environment lowers that risk and is not a sandbox.

### 9. `ci-retry.yml` and the shards stay

`ci-retry.yml` covers a rare loss on other systems; only its comments change. The three shards stay, because
Windows now sets the length of a run: in run 52193260730 the non-macOS jobs ended in about 13 minutes. The
macOS timings file stays for the gate.

### 10. ADRs

- **ADR-0134:** no macOS runner in CI, and the local gate. **ADR-0136:** the locally built dmg.
- PR 14's CI ADR is 0132 on this branch and becomes 0133 with the merge of step 1. Step 6 checks the numbers
  again on every branch before writing.
- Dated notes go on ADR-0027, 0079, 0097, 0108, 0119 and PR 14's CI ADR, and on 0101 if its text places Mac
  signing in CI.

## Steps

### Phase 1 — CI, gate and formula

| # | Action | Agent | Files / Areas Affected | Complexity | Par. |
|---|---|---|---|---|---|
| 1 | Save the review baseline. When the session that owns `ci/shorten-critical-path` lands the merge of `origin/main`, bring its final commit into this branch and confirm the shellcheck failure is gone. Steps 2 to 4 may start before; step 5 may not | Main session | `ci/macos-off-ci` | Medium | --- |
| 2 | Write the gate, the hook, the installer and the status command. Isolate the contract paths | `devops-specialist` | `helpers/mac-gate.sh`, `helpers/git-hooks/pre-push`, `.github/scripts/ci/provider/run-contracts.sh` | High | A |
| 3 | Remove macOS from CI, add the Linux contracts job, add `require-status` to `ci-passed`, move the formula check. Leave `app-build-mac` as it is | `devops-specialist` | `.github/workflows/ci.yml`, `release.yml`, `ci-retry.yml`, `.github/scripts/ci/ci_runs.py` | High | A |
| 4 | Test the gate: ref filter, tree key, invalidation, lock, chained hook, non-Mac. Update the shape tests. Assert that no workflow uses a macOS runner, with `app-build-mac` as the one named exception | `backend-test-specialist` | `tests/test_mac_gate.py`, `tests/test_ci_runs.py`, `tests/test_app_checks_mode.py`, `tests/test_python_shards.py` | Medium | --- |
| 5 | Run the real gate on this Mac. Fix machine-specific failures without weakening a test. Record the duration and refresh the timings | Main session | `.github/scripts/ci/python-timings-macos.json` | Medium | --- |
| 6 | Re-check the ADR numbers. Write ADR-0134, the dated notes and the index | `software-architect` | `docs/development/adrs/` | Medium | B |
| 7 | Update the docs | `technical-writer` | `CLAUDE.md`, `CLAUDE-md/push-and-ci.md`, `CLAUDE-md/file-structure.md`, `CONTRIBUTING.md`, `packaging/README.md`, `.claude/skills/repo-release-prep/SKILL.md`, `docs/wiki/`, `CHANGELOG.md` | Low | B |
| 8 | **Scoped review** of phase 1. Apply in-scope findings and re-verify | `code-reviewer`, `security-specialist`, a fresh `software-architect` | Touched files only | Medium | --- |
| 9 | **Asks the user:** push the branch and open its PR. A temporary commit runs the formula check on Ubuntu and is removed before the merge | Main session | Pull request | Medium | --- |
| 10 | **Asks the user:** install the hook, merge, and push `main` through the gate | User, main session | `.git/hooks/pre-push`, `main` | Low | --- |

### Phase 2 — the local dmg

| # | Action | Agent | Files / Areas Affected | Complexity | Par. |
|---|---|---|---|---|---|
| 11 | Write the release script. Replace `app-build-mac` with `app-collect-mac`. Teach `after-build.cjs` keychain signing. Commit the public key | `devops-specialist` | `helpers/mac-release.sh`, `.github/workflows/release.yml`, `app/build/after-build.cjs`, `app/electron-builder.yml` (comments), `packaging/cli-update-public-key.pem` | High | --- |
| 12 | Test `mac-build.json`, a wrong digest or commit, a missing Mac build and the job order. Remove the `app-build-mac` exception from the no-macOS test | `backend-test-specialist` | `tests/test_mac_release.py`, `tests/test_ci_runs.py`, `tests/test_release_sha_pin.py`, `tests/test_release_cli_update_key.py` | Medium | C |
| 13 | Write ADR-0136, its dated notes and the index | `software-architect` | `docs/development/adrs/` | Medium | C |
| 14 | Update the release docs | `technical-writer` | `packaging/README.md`, `app/README.md`, `CLAUDE-md/versioning.md`, `CLAUDE-md/integrated-updater.md`, `.claude/skills/repo-release-prep/SKILL.md`, `CHANGELOG.md` | Low | C |
| 15 | **By the user:** the one-time Apple setup below | User | Login keychain | Low | --- |
| 16 | Rehearse with `--dry-run`: build, sign, notarise and verify, and upload nothing | Main session | None | Medium | --- |
| 17 | **Scoped review** of phase 2. Apply in-scope findings and re-verify | `code-reviewer`, `security-specialist`, a fresh `software-architect` | Touched files only | Medium | --- |
| 18 | **Asks the user:** push, merge, and make the first app release this way. Then ask what to do with the Apple secrets in GitHub | User, main session | GitHub | High | --- |

Steps with the same Par. letter run at the same time. `---` waits for the steps before it, except as step 1 says.
`README.md` and `README.pt-BR.md` change only if step 7 finds a statement about macOS CI in them.

### One-time setup by hand

1. `helpers/mac-gate.sh install`, in step 10.
2. `xcrun notarytool store-credentials` with the App Store Connect key. If no working key is on this Mac,
   create a new one; the GitHub secret cannot be read back.
3. Allow `codesign` to use the signing identity when macOS asks.
4. Keep an encrypted backup of the Developer ID certificate and its private key.

## Risks & Dependencies

- **Depends on:** the final commit of `ci/shorten-critical-path`, landed by the session that owns it.
- **Risk:** a test passes on a runner and fails on this Mac. **Mitigation:** step 5 finds it before the hook is
  installed.
- **Risk:** a pull request gets no macOS result, so a macOS defect shows only when the maintainer pushes `main`.
  **Mitigation:** none in CI; it is part of the decision.
- **Risk:** the gate runs merged code on the Mac that holds the signing identity. **Mitigation:** review outside
  contributions before merging them locally.
- **Risk:** this Mac is unavailable, and no CLI or app release can go out by the normal path. **Mitigation:** the
  certificate backup, and the Apple secrets kept in GitHub until the user decides.
- **Risk:** Homebrew on Linux rejects the formula check. **Mitigation:** step 9 runs it before the merge.
- **Rollback:** each phase reverts on its own. `helpers/mac-gate.sh uninstall` removes the hook. While the Apple
  secrets stay in GitHub, reverting phase 2 restores the CI build.

## Definition of Done

**Phase 1**

- [ ] No workflow uses a macOS runner except `app-build-mac`, and a test enforces it
- [ ] A push to `main` with no pass runs the gate; a second push of the same tree is instant
- [ ] A dirty checkout does not affect the result, and an existing hook is preserved
- [ ] A release tag without the `macos-gate` status stops before any build
- [ ] The provider contracts pass for the three providers on Linux and on this Mac
- [x] The formula check has passed on `ubuntu-latest`
- [ ] The measured gate duration is in ADR-0134

**Phase 2**

- [ ] No workflow uses a macOS runner, and the test has no exception
- [x] The dry run gives a dmg that `verify-mac-notarised.sh` accepts
- [ ] A missing Mac build, a wrong digest or another commit blocks publication

**Both**

- [ ] Lint, size limits, canonical facts and the scoped tests pass
- [ ] The scoped review returned and its in-scope findings are applied
- [ ] ADRs, docs and the changelog are updated
