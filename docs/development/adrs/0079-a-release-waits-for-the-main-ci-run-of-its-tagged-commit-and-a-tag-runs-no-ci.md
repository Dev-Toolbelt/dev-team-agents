# ADR-0079: A release waits for the main CI run of its tagged commit, and a tag runs no CI

**Date:** 2026-11-30
**Status:** Accepted; amended by ADR-0108, ADR-0119, ADR-0133, ADR-0134 and ADR-0135
**Amended by:** [ADR-0108](0108-ci-runs-the-python-suite-in-parallel-two-shard-legs-with-per-os-timings-and-a-linux-only-app-gate.md) (section 5: the macOS provider contract is a step of Python shard 1; section 7: `python` and `provider-contracts` wait for `app-linux` only; Consequences: macOS runner requests per run), [ADR-0119](0119-ci-runs-the-python-legs-on-the-platforms-it-ships-to-test-and-stops-exercising.md) (section 5: no Linux provider-contract job; section 7: `provider-contracts` removed), [ADR-0133](0133-ci-runs-the-python-floor-on-linux-in-three-shards-and-the-python-legs-wait-only.md) (section 7: `python` waits only for the gates; Consequences: macOS runner requests per run), [ADR-0134](0134-the-macos-checks-leave-ci-for-a-local-gate-on-the-maintainers-mac.md) (section 2: a release also needs the `macos-gate` status; sections 5 and 7: one Linux `provider-contracts` job; Consequences: no macOS runner in `ci.yml`), and [ADR-0135](0135-the-macos-app-is-built-on-the-maintainers-mac-and-ci-only-collects-it.md) (section 2: the macOS app is built before the tag)
**Deciders:** dev-team-agents maintainers; `software-architect`
**Applies to:** `.github/workflows/ci.yml`, `.github/workflows/release.yml`, `.github/workflows/ci-retry.yml`, `.github/scripts/ci/ci_runs.py`, `tests/test_ci_runs.py`

## Context

Releasing `v2.51.0` and `app-v0.2.0` took most of a day. Little of it was testing:

- Pushing a tag ran the whole `ci.yml` again on a commit `main` had just tested. On `v2.51.0` that
  second run took 5 h 20 min, almost all of it one macOS job waiting for a runner.
- macOS jobs ended again and again with "The job was not acquired by Runner of type hosted even after
  multiple attempts". Each loss needed a manual re-run before the release could go on.
- Each CI run asked for five macOS runners, three of them for provider-contract jobs that finish in
  under a minute.
- `release.yml` did not wait for CI at all. It ran beside the tag's CI and could publish while that CI
  was red or cancelled.

## Decision

1. **A tag runs no CI.** `ci.yml` triggers on pull requests and pushes to `main` only.
   `release.yml`'s first job, `tag-name`, checks the pushed tag's name, and `ci-passed` needs it
   (section 8).
2. **A release builds nothing until the CI run of `main` for the tagged commit ended green.**
   `release.yml`'s `ci-passed` job, which needs only `tag-name`, runs `ci_runs.py wait-green`, and every
   root job of the release `needs` it. It waits up to 90 minutes. A commit `main` never ran CI for is refused after five
   minutes, so **a release is always a commit of `main`**; a hotfix tag on another branch is not
   possible without changing this decision.
   > **Amended 2026-12-28 by [ADR-0134](0134-the-macos-checks-leave-ci-for-a-local-gate-on-the-maintainers-mac.md).** `ci-passed` first runs `ci_runs.py require-status`: the tagged commit also needs a `macos-gate` commit status with state `success`.
   > **Amended 2026-12-28 by [ADR-0135](0135-the-macos-app-is-built-on-the-maintainers-mac-and-ci-only-collects-it.md).** The macOS app is the exception to "builds nothing": `helpers/mac-release.sh` builds it before the tag exists and uploads it to a draft release. The script requires the same green CI run of `main`, and the workflow still publishes nothing before `ci-passed`.
3. **No run of `main` is ever cancelled or superseded.** A push to `main` gets a concurrency group of
   its own commit, so a newer merge cannot take away the verdict a tag depends on. Pull-request runs
   still cancel the run they supersede.
4. **A retry needs a confirmed runner loss, and a Release retry is strict.** `ci-retry.yml`, at the end
   of a failed CI or Release run of this repository, re-runs the failed jobs only when at least one red
   job is a confirmed runner loss (no runner, no step, the "not acquired by Runner" annotation), up to
   attempt 4. For a CI run, the other red jobs may be `cancelled` with no timeout annotation, which is
   fail-fast collateral (section 7). A Release run stays strict: every red job must be a confirmed loss,
   so a retry never re-runs publish jobs a maintainer cancelled. `wait-green` counts such a run as still
   running, and reports it red if no retry starts within 10 minutes.
5. **One macOS job runs the provider contracts.** Linux keeps one job per provider (each on a clean
   machine); macOS runs every provider in turn, each with a `HOME` of its own, and fails at the end
   naming the failed ones. `tests/test_ci_runs.py` checks both lists against `ALL_PROVIDERS`.
   > **Amended 2026-12-15 by [ADR-0108](0108-ci-runs-the-python-suite-in-parallel-two-shard-legs-with-per-os-timings-and-a-linux-only-app-gate.md).** The macOS run is now the last step of Python shard 1, through `provider/run-contracts.sh`; there is no macOS job of its own.
   > **Amended 2026-12-17 by [ADR-0119](0119-ci-runs-the-python-legs-on-the-platforms-it-ships-to-test-and-stops-exercising.md).** There is no Linux provider-contract job at all. The macOS step runs every provider in `ALL_PROVIDERS` at Python 3.x, and no other leg runs provider contracts. CI stops exercising Linux provider contracts, a cost decision that leaves Linux installs documented but not tested here.
   > **Amended 2026-12-28 by [ADR-0134](0134-the-macos-checks-leave-ci-for-a-local-gate-on-the-maintainers-mac.md).** No CI job runs the contracts on macOS. One Linux job runs every provider, and the local Mac gate runs them on macOS.
6. **The decisions live in a tested script, not in YAML.** `ci_runs.py` holds them as pure functions
   over the GitHub API's JSON; the workflows only call it.

### 7. CI fails first (2026-12-09)

On green run 47920229984 the Python legs took 36 min on Linux, 68 min on Windows and 60 min on macOS,
the last after a 74-minute queue. A lint failure still started all of them.

- **Cheap jobs gate the matrices.** In `ci.yml` the six ubuntu jobs with no `needs:` (`lint`,
  `security-scan`, `slim-bootstrap`, `packaging`, `edge-functions`, `supabase-db`; each about 1 min 15 s
  or less) are the gates. `python`, `app` and `provider-contracts` each `need` all six, so a cheap
  failure never starts a Windows or macOS leg. A green run pays about one minute for it.
  > **Amended 2026-12-15 by [ADR-0108](0108-ci-runs-the-python-suite-in-parallel-two-shard-legs-with-per-os-timings-and-a-linux-only-app-gate.md).** The gates are unchanged; `python` and `provider-contracts` now `need` `app-linux` and the six gates.
- **The app matrix is a second stage.** `python` and
  `provider-contracts` also `need` `app`, which keeps needing only the six gates. A failing desktop-app
  leg now keeps the Python and provider-contract legs from starting. Trade-off: on a green run they
  start only after every app leg ends, the macOS one included, so a macOS queue delays them. On run 47920229984 this would have delayed them about 18 min, more
  than half of it the macOS queue, against about 36 min for the rejected chain after the Linux Python
  leg. A retry still works after an app runner loss: the skipped dependents are not red for
  `only_runner_loss`, and re-running failed jobs also re-runs the jobs that need them (GitHub docs,
  re-run workflows and jobs).
  > **Amended 2026-12-17 by [ADR-0119](0119-ci-runs-the-python-legs-on-the-platforms-it-ships-to-test-and-stops-exercising.md).** The `provider-contracts` job is removed, so only `python` needs `app-linux`; the two-stage order and the gates are otherwise unchanged.
  > **Amended 2026-12-27 by [ADR-0133](0133-ci-runs-the-python-floor-on-linux-in-three-shards-and-the-python-legs-wait-only.md).** The second stage is removed: `python` needs only the six gates. A failing `app-linux` still ends the run red, but it no longer stops the Python legs from starting.
- **Matrices fail fast.** Each matrix sets `fail-fast: true` (it was `false`): the first failing leg
  cancels its siblings. Only the first failing leg of each matrix is reported (an OS, an
  interpreter or a provider); that loss was accepted.
- **Retry sees through fail-fast, for CI runs only.** A runner-loss leg can trigger fail-fast, and its
  cancelled siblings are not losses. `only_runner_loss` in `ci_runs.py` therefore accepts red jobs that
  ended `cancelled` with no timeout annotation, provided at least one red job is a confirmed loss. This
  tolerance applies to a `ci.yml` run only: the retry of a CI run, and the `wait-green` reading of CI runs
  in `release.yml`. A Release run keeps the strict rule (section 4). A `failure`, `timed_out`,
  `startup_failure` or timed-out cancel still refuses the retry. GitHub's documentation does not say
  whether fail-fast fires on a runner loss; the rule holds either way.
- **A contract test holds the shape.** `tests/test_ci_runs.py` reads `ci.yml` and fails unless the gates
  are the jobs with no `needs:`, each an ubuntu job with no job-level `if:`, no matrix job is a gate,
  every job with `needs:` lists every gate in an inline list, every matrix sets `fail-fast: true`, and
  `python` and `provider-contracts` need `app`, which needs neither.
  > **Amended 2026-12-15 by [ADR-0108](0108-ci-runs-the-python-suite-in-parallel-two-shard-legs-with-per-os-timings-and-a-linux-only-app-gate.md).** `app` is split into `app-linux` and `app-cross`; `python` and `provider-contracts` need `app-linux`, and each of the two needs exactly the gates.
  > **Amended 2026-12-17 by [ADR-0119](0119-ci-runs-the-python-legs-on-the-platforms-it-ships-to-test-and-stops-exercising.md).** `provider-contracts` no longer exists. `python` is the only matrix that needs `app-linux`, and it needs exactly the gates.
  > **Amended 2026-12-27 by [ADR-0133](0133-ci-runs-the-python-floor-on-linux-in-three-shards-and-the-python-legs-wait-only.md).** The test now requires `python`, `app-linux` and `app-cross` to need exactly the gates, and fails if any job waits for an app job.
  > **Amended 2026-12-28 by [ADR-0134](0134-the-macos-checks-leave-ci-for-a-local-gate-on-the-maintainers-mac.md).** `provider-contracts` exists again as one Linux job. It needs exactly the gates, and no job waits for it.

### 8. The tag name is checked inside the release (2026-12-10)

`tag-name.yml`, which ran on every pushed tag (`**`), is deleted. Its check is now `release.yml`'s
first job, `tag-name`: read-only, needed by `ci-passed`, so a malformed name the trigger still matches
(`v.1.4.0`) fails it and nothing builds. `release.yml`'s trigger stays `v*.*.*` / `app-v*.*.*`. A tag
outside that glob (`v1.4`, `1.4.0`) is checked by nothing; it starts no workflow and publishes nothing.
The per-job tag validation inside the release jobs stays as a second check that does not depend on
`tag-name`.

## Consequences

- One full CI run per release less, and three macOS runner requests per CI run instead of five.
  > **Amended 2026-12-15 by [ADR-0108](0108-ci-runs-the-python-suite-in-parallel-two-shard-legs-with-per-os-timings-and-a-linux-only-app-gate.md).** Three macOS runner requests per run now means two Python shards and one app leg.
  > **Amended 2026-12-27 by [ADR-0133](0133-ci-runs-the-python-floor-on-linux-in-three-shards-and-the-python-legs-wait-only.md).** Four macOS runner requests per run: three Python shards and one app leg.
  > **Amended 2026-12-28 by [ADR-0134](0134-the-macos-checks-leave-ci-for-a-local-gate-on-the-maintainers-mac.md).** `ci.yml` asks for no macOS runner.
- Coverage is unchanged: the commit a release publishes is the one CI tested, now required to be green.
  The release is stricter than before, since it can no longer publish beside a red CI.
  > **Amended 2026-12-28 by [ADR-0134](0134-the-macos-checks-leave-ci-for-a-local-gate-on-the-maintainers-mac.md).** CI no longer covers macOS. The `macos-gate` status is the maintainer's statement that the local gate passed.
- A burst of merges runs one full CI per commit, macOS included, because no `main` run is cancelled.
  > **Amended 2026-12-28 by [ADR-0134](0134-the-macos-checks-leave-ci-for-a-local-gate-on-the-maintainers-mac.md).** That CI run no longer includes macOS.
- `ci-retry.yml` acts only once it is on the default branch, since `workflow_run` runs the default
  branch's copy. Whether a re-run requested with `GITHUB_TOKEN` fires `workflow_run` again, so that
  attempts 2 to 4 chain, is not confirmed; if it does not, one automatic retry happens and
  `wait-green`'s 10-minute grace reports the rest.
- When `ci-passed` gives up, the recovery is to re-run the failed `main` jobs and then the release;
  nothing was published, and `ci-passed` checks again.
- The gate protects release quality, not access. `release.yml` runs from the tagged commit, so whoever
  can push a tag can change the gate on that commit. Limiting who may create `v*` and `app-v*` tags (a
  tag ruleset) and putting the signing secrets behind an environment with reviewers is a repository
  setting this decision does not make.
- (2026-12-09) A new expensive job must `need` every gate, or the contract test fails. A new cheap job
  with no `needs:` becomes a gate on its own, and every gated job must then list it.
- (2026-12-09) A red run shows only the first failing leg of each matrix (an OS, an interpreter or a
  provider), and a red app leg leaves every Python and provider-contract leg `skipped`, unseen until a
  re-run. The other legs need a re-run to be seen.
  > **Amended 2026-12-27 by [ADR-0133](0133-ci-runs-the-python-floor-on-linux-in-three-shards-and-the-python-legs-wait-only.md).** A red app leg no longer leaves the Python legs `skipped`; only a red gate does.
- (2026-12-09) If branch protection or a ruleset is added later, a failed gate leaves the matrix jobs
  `skipped`, and GitHub counts `skipped` as passing for a required check. The required checks must then
  include all six gate jobs and the app legs (`security-scan` above all), or one summary job that fails unless every job
  succeeded.
- (2026-12-10) A mistyped tag outside `v*.*.*` / `app-v*.*.*` produces no run and no error: the only sign
  is that no release appears. The maintainer checks the Actions tab after tagging.

## Alternatives Considered

| Alternative | Why rejected |
|-------------|-------------|
| Keep CI on tags and only retry runner losses | Still one duplicate full run per release on the same commit, macOS included |
| A merge queue running CI once per change | Needs branch protection or rulesets on `main`, a repository setting outside this change; it can follow later |
| Paid larger macOS runners or a self-hosted Mac | A cost decision, and a self-hosted runner on a public repository must never run pull-request jobs from forks |
| Retry every failed job a fixed number of times | Would turn a flaky or real test failure green by repetition |
| Chain the Windows and macOS legs after the Linux Python leg (2026-12-09) | Adds about 36 min to every green run |
| Change `release.yml` to fail first (2026-12-09) | It already does, through `ci-passed`. Publishing the Homebrew formula when the Windows installer fails was left as is, out of scope |
