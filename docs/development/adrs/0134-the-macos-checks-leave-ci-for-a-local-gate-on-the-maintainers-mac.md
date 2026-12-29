# ADR-0134: The macOS checks leave CI for a local gate on the maintainer's Mac

**Date:** 2026-12-28
**Status:** Accepted; amends ADR-0028 (tap publish), ADR-0079 (sections 2, 5 and 7), ADR-0097 (matrix counts), ADR-0108 (sections 4 to 8), ADR-0119 (sections 1, 3, 4, 5 and 6) and ADR-0133 (decisions 3 and 5); decision 1 amended 2026-12-28 by [ADR-0136](0136-the-macos-app-is-built-on-the-maintainers-mac-and-ci-only-collects-it.md)
**Deciders:** dev-team-agents maintainers; `software-architect`; `devops-specialist`
**Applies to:** `helpers/mac-gate.sh`, `helpers/git-hooks/pre-push`, `.github/workflows/ci.yml`, `.github/workflows/release.yml`, `.github/scripts/ci/ci_runs.py`, `.github/scripts/ci/provider/run-contracts.sh`, `tests/test_mac_gate.py`, `tests/test_ci_runs.py`

## Context

A release waits for the green CI run of `main` (ADR-0079), and the macOS jobs often never start. Over the
last 25 runs of `ci.yml` (58 attempts), 78 of 164 macOS job requests (48%) never got a runner. Linux and
Windows lost none. ADR-0108, ADR-0119 and ADR-0133 changed how many macOS runners a run asks for, and the loss
stayed. [ADR-0133](0133-ci-runs-the-python-floor-on-linux-in-three-shards-and-the-python-legs-wait-only.md) measured one run at about 66 minutes and four attempts, where everything except macOS had
finished in about 13.

macOS is still a supported install for the CLI and the desktop app, so its checks cannot simply be dropped.
The maintainer who pushes `main` works on a Mac that can run them.

## Decision

1. **No CI job runs on macOS.** `ci.yml` keeps the Windows and Linux legs. In `release.yml` the formula check
   moves to `ubuntu-latest`. `app-build-mac` is the one exception and stays on `macos-latest` until phase 2 of
   `docs/development/plan-macos-off-ci.md` replaces it, which is a decision of its own. A test names that
   exception and fails for any other macOS runner.
   > **Amended 2026-12-28 by [ADR-0136](0136-the-macos-app-is-built-on-the-maintainers-mac-and-ci-only-collects-it.md).** The exception is gone. `app-collect-mac`, on Ubuntu, replaces `app-build-mac`, and the test allows no macOS runner.
2. **A local gate runs what the CI macOS jobs ran, and nothing more.** `helpers/mac-gate.sh` runs the desktop
   app tests (`APP_CHECKS=tests-only`), the full Python suite and the contracts of every provider, with the
   CI scripts of the commit under test. The CI jobs that never ran on macOS, lint among them, stay in CI only.
3. **The gate tests a commit, not a checkout.** It clones the repository to a temporary folder at that commit.
   The clone copies the objects instead of hard-linking them, so nothing under test can change the repository's own
   objects. The copy takes about 337 MB and is deleted after the run.
   Each part gets an allowlisted environment and its own `HOME` and temp folder. The parts run one at a time,
   and only one gate runs per repository.
4. **A pass is recorded by tree.** The record lives in the shared git directory and is valid only for the tree
   and the Python, macOS and bash versions that produced it. A merge commit with the same content needs no new run. A
   failed run records nothing and removes an older pass of that tree.
5. **A `pre-push` hook requires the pass** for `refs/heads/main` and for release tags (`v*.*.*`, `app-v*.*.*`).
   With no valid pass it runs the gate, then lets the push go on. No other branch is gated. The hook is
   contributor-only, installed by `helpers/mac-gate.sh install`, and does nothing away from macOS. `install`
   accepts `core.hooksPath` only when it is unset or points at the repository's own hooks folder. The hook refuses the
   push when it cannot find its own files.
6. **A release needs a `macos-gate` status.** For a release tag the hook also checks that the commit is on the
   remote's `main`, then posts the commit status `macos-gate` with state `success`. The `ci-passed` job runs
   `ci_runs.py require-status` before `wait-green`, so a tag without the status fails before any build.
7. **The provider contracts run on Linux in CI**, in one job for every provider in `ALL_PROVIDERS`. Without it a
   pull request would have no provider coverage. ADR-0119 had removed the Linux contracts for cost; the whole
   macOS step took 97 s.

## Rationale

The loss is in the supply of hosted runners, which this repository does not control, so asking for fewer runners
lowers the exposure and never ends it. A Mac the maintainer already uses has no queue.

The hook makes the check hard to forget, and the status makes it visible to the release, which cannot see a
local file. The record is keyed by tree and not by commit because the checks read the content, and a merge often
creates a new commit with content that was already tested.

## Measured duration

Three complete runs on the maintainer's Mac (10 cores, macOS 26.5.1, node 24.21.0, Python 3.15.0), with other
sessions active:

| Run | Result | Seconds |
|-----|--------|---------|
| First | Failed, for two reasons in the gate itself | 1908 |
| Second, commit `81a1ce7` | Passed | 1572 (about 26 minutes) |
| Third, commit `8e2f845`, after the merge of `main` | Passed | 1256 (about 21 minutes) |

The first run explains two rules of the script. A temp folder named `python` made the hook guards under test
read a path as an interpreter, so the folders have neutral names. Six renderer tests missed their timeouts beside
the Python suite, so the parts run one at a time.

The third run covers the tests that came with the merge of `main`. The time depends on what else the Mac is doing.

The Python suite uses six of the ten cores. A higher `PY_JOBS` has not been measured.

## Alternatives Considered

| Alternative | Why rejected |
|-------------|-------------|
| Keep macOS in CI and retry losses | That is the state this ADR ends: a retry starts only when the whole run ends, and can lose the runner again |
| Paid larger macOS runners | A recurring cost, for checks the maintainer's Mac can run |
| The Mac as a self-hosted runner | On a public repository, pull requests from forks could run code on it (ADR-0079) |
| Drop the macOS checks | macOS is a supported install |
| Run the gate in the working checkout or a linked worktree | A checkout can be dirty; a worktree shares the git configuration and hooks with the other sessions |
| A hook with no release status | A push that skips the hook would reach a release with nothing to notice it |

## Consequences

### Positive
- No run of `ci.yml` waits for a macOS runner.
- A release refuses a commit for which nobody stated a macOS pass.
- The provider contracts run on Linux again, so CI can catch Linux defects in them.

### Negative
- **The status is a statement, not proof.** Anyone with write access can post it. It prevents a mistake, not a
  dishonest maintainer.
- **The hook can be skipped.** `--no-verify`, a merge in the GitHub interface or a push from a machine without the
  hook puts a commit on `main` with no macOS result. Only a release notices.
- **A pull request gets no macOS result before it merges.** A macOS defect shows when the maintainer pushes `main`.
- **One Mac, one macOS version and one Python patch version** stand for macOS. They can differ from the ones CI used
  and from a user's.
- **A push to `main` with no recorded pass takes 21 to 26 minutes.** git connects before it runs the hook, so the
  connection may close meanwhile. The pass is recorded by then, and a second push goes at once.
- **A release depends on that Mac.** Without it, no tag gets the status through the hook.
- **The release job has not run on Linux as a whole.** Its verify script passed there against v2.60.1 on 2026-12-28
  ([run](https://github.com/Dev-Toolbelt/dev-team-agents/actions/runs/52308363101)). The job itself first runs at the next tag. CI no longer
  installs the formula on macOS; that is an optional manual check before a release.

### Neutral
- `ci-retry.yml` stays. A runner can be lost on any system, and `app-build-mac` still asks for macOS.
  > **Amended 2026-12-28 by [ADR-0136](0136-the-macos-app-is-built-on-the-maintainers-mac-and-ci-only-collects-it.md).** No job asks for macOS any more. The first reason still holds.
- The three Python shards stay, on Windows and on the Linux 3.9 floor. The gate does not use shards.
- `python-timings-macos.json` stays, because the gate orders the modules with it. Nothing refreshes it
  now: CI has no macOS shard to measure, and the gate does not write timings.

## Risks

- **The gate runs the code of `main` on the maintainer's own account.** The clean environment is not
  a sandbox. It passes no environment variable outside the allowlist and gives each part an empty `HOME`, and git
  inside the parts cannot use SSH. The code can still read any file the account can: a direct `ssh` call reads the
  real `~/.ssh`, because it does not use `HOME` to find it. Review outside contributions before merging them locally.
- **The installed hook is a copy.** It does not follow later changes to the gate scripts until `install` runs again;
  `mac-gate.sh status` reports the difference.
- **Moving the repository breaks the hook's paths.** An absolute `core.hooksPath` still names the old folder. `status`
  reports it; correct it and run `install` again.

## Revisit when

- GitHub assigns macOS runners reliably, or the project gets a dedicated one.
- A second maintainer starts to push `main` or release tags.
- Phase 2 replaces `app-build-mac`, which removes the exception in decision 1.
  > **Amended 2026-12-28 by [ADR-0136](0136-the-macos-app-is-built-on-the-maintainers-mac-and-ci-only-collects-it.md).** Done.
