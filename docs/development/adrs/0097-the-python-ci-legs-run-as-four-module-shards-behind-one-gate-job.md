# ADR-0097: The Python CI legs run as four module shards behind one gate job

**Date:** 2026-12-09
**Status:** Accepted; amended by ADR-0108, ADR-0119, ADR-0133 and ADR-0134 (matrix counts)
**Amended by:** [ADR-0108](0108-ci-runs-the-python-suite-in-parallel-two-shard-legs-with-per-os-timings-and-a-linux-only-app-gate.md) (decision 1: two shards, run in parallel; decision 2: timings per operating system), [ADR-0119](0119-ci-runs-the-python-legs-on-the-platforms-it-ships-to-test-and-stops-exercising.md) (matrix counts: sixteen Python jobs, then eight, then six), [ADR-0133](0133-ci-runs-the-python-floor-on-linux-in-three-shards-and-the-python-legs-wait-only.md) (decision 1: three shards; matrix counts: nine Python jobs), and [ADR-0134](0134-the-macos-checks-leave-ci-for-a-local-gate-on-the-maintainers-mac.md) (matrix counts: six Python jobs)
**Deciders:** dev-team-agents maintainers; `devops-specialist`
**Applies to:** `.github/workflows/ci.yml`, `.github/scripts/ci/03-python.sh`, `.github/scripts/ci/python_shards.py`, `.github/scripts/ci/python-timings.json`, `tests/test_python_shards.py`

## Context

The `python` job runs the whole unittest suite serially on four legs: Linux 3.x, Linux 3.9, Windows
and macOS. In run 48387441889 the unit-test step took 33 to 43 minutes on every leg, and nothing
else in the job took more than ten seconds. ADR-0079's figures are whole-leg times, which include
set-up. Most of the time is subprocess start-up: the tests run the real CLI and the bash hooks.
ADR-0009 keeps the CLI and CI on python3 and bash, so a test runner dependency such as pytest-xdist
is not an option. ADR-0079 fixes which jobs gate a release: `wait-green` reads the conclusion of the
CI run and its jobs, never a job name.

## Decision

1. **Each leg is split into four shards by test module.** `python_shards.py` discovers every
   `tests/test*.py` module, assigns it to exactly one of four shards with a deterministic
   longest-processing-time split, and runs one shard per matrix job. It fails when a module is in no
   shard or in two, and it exits nonzero when any test fails or errors.
   > **Amended 2026-12-15 by [ADR-0108](0108-ci-runs-the-python-suite-in-parallel-two-shard-legs-with-per-os-timings-and-a-linux-only-app-gate.md).** Two shards per leg, modules run in parallel inside a shard.
   > **Amended 2026-12-27 by [ADR-0133](0133-ci-runs-the-python-floor-on-linux-in-three-shards-and-the-python-legs-wait-only.md).** Three shards per leg; modules still run in parallel inside a shard.
2. **Durations come from the suite itself.** Each shard writes per-module seconds to a JSON file
   and uploads it as an artifact. `python-timings.json` is the committed copy the balancer reads and
   starts as `{}`. With no times, modules are split by count in name order (round-robin), so the
   first runs are balanced by module count only. The gain of about 10 minutes per shard comes after
   a maintainer refreshes the file with `python_shards.py merge` from the artifacts; they expire after
   14 days, so refresh from a recent run. A module with no recorded time gets the median of the known
   ones, so a new module is always scheduled, never skipped. A module that attributed no test time is
   omitted from the artifact for the same reason. Time spent in `setUpModule` and `setUpClass` is not
   counted, only test bodies (and per-test set-up).
3. **Byte-compilation runs once per leg**, in shard 1, because its result does not depend on the shard.
4. **`python-gate` is a label, not a required check.** It needs every gate job and every shard, so it
   runs only when they all pass, and it is skipped (not red) when a shard fails. A required check on
   it would therefore pass a failed run; ADR-0079 records the consequence for skipped jobs. It has no
   `if: always()`, so `ci-retry.yml` still sees a lost runner as the only red job and retries it.
5. `needs:`, `fail-fast` and `concurrency` are unchanged, and every leg still runs the whole suite.

## Consequences

### Positive
- After the first timings refresh, the unit-test step of a leg falls from about 40 minutes to about
  10, with the same coverage and every provider still exercised on every OS.
- No new dependency; the runner is stdlib and runs locally with `PY_SHARDS=1`.

### Negative
- Sixteen Python jobs instead of four, and about 30 seconds of set-up repeated in each.
  > **Amended 2026-12-15 by [ADR-0108](0108-ci-runs-the-python-suite-in-parallel-two-shard-legs-with-per-os-timings-and-a-linux-only-app-gate.md).** Eight Python jobs since the ADR-0108 change.
  > **Amended 2026-12-17 by [ADR-0119](0119-ci-runs-the-python-legs-on-the-platforms-it-ships-to-test-and-stops-exercising.md).** Six Python jobs: two operating systems with two shards each at Python 3.x (Windows and macOS), plus two floor shards on macOS at Python 3.9.
  > **Amended 2026-12-27 by [ADR-0133](0133-ci-runs-the-python-floor-on-linux-in-three-shards-and-the-python-legs-wait-only.md).** Nine Python jobs: Windows and macOS at Python 3.x, plus the Python 3.9 floor on `ubuntu-24.04`, with three shards each.
  > **Amended 2026-12-28 by [ADR-0134](0134-the-macos-checks-leave-ci-for-a-local-gate-on-the-maintainers-mac.md).** Six Python jobs: Windows at 3.x and the 3.9 floor on `ubuntu-24.04`, three shards each.
- The job names change (`Python 3.x (windows-latest, shard 1/4)`). No ruleset or required check
  names them, and `wait-green` and `ci-retry` read job conclusions only.
- The shard jobs, not `python-gate`, carry the verdict; no required check may point at the gate.
- The timings file ages and then balances less well, which costs time and never correctness.

### Neutral
- The runner puts `tests/` first on `sys.path`, as `discover -t tests` does, and appends the repository root at the end, as `python3 -m unittest` provides; the script's own directory is also on the path.
- Tests that depend on running in the same process as another module now surface as shard failures.

## Alternatives Considered

| Alternative | Why rejected |
|-------------|-------------|
| pytest with pytest-xdist | Adds a runtime dependency against ADR-0009 and a per-runner install |
| Full suite on one OS, a subset on the others | Cuts the cross-OS coverage ADR-0079 and the CLI's Windows and macOS support rely on |
| No gate job | One name for the Python legs is easier to read than sixteen; only a label, so the cost is small |
| A gate with `always()` that `ci_runs.py` ignores | Changes ADR-0079's code, and what a lost-runner conclusion means for the gate would be undocumented |
| Dropping `needs: app` or cancelling runs on `main` | Reopens ADR-0079's ordering and release `wait-green` decisions |
