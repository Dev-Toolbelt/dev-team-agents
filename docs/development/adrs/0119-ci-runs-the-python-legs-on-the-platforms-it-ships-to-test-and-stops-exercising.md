# ADR-0119: CI runs the Python legs on the platforms it ships to test, and stops exercising Linux

**Date:** 2026-12-17
**Status:** Accepted; amends ADR-0108 (sections 1, 4, 5 and 6) and ADR-0079 (section 5 and section 7); amends the matrix counts of ADR-0097; partly reversed 2026-12-27 by [ADR-0133](0133-ci-runs-the-python-floor-on-linux-in-three-shards-and-the-python-legs-wait-only.md) (sections 1, 2, 4, 5 and 6: the 3.9 floor runs on Linux); sections 1, 3, 4, 5 and 6 amended 2026-12-28 by [ADR-0134](0134-the-macos-checks-leave-ci-for-a-local-gate-on-the-maintainers-mac.md)
**Deciders:** dev-team-agents maintainers; `software-architect`; `devops-specialist`
**Applies to:** `.github/workflows/ci.yml`, `tests/test_ci_runs.py`, `tests/test_python_shards.py`

## Context

ADR-0108 cut the Python suite into two shards per leg and ran it on Linux, Windows and macOS. Its runs
still took too long, and the macOS runner queue cost whole attempts (run 49627858155 was cancelled
twice). A release waits for the green CI run of `main` (ADR-0079), so the CI critical path sets the
release time.

Two facts from the measurements shape the cut:

- The suite runs 1.7 to 2.5 times slower on Windows and macOS than on Linux. Every Python leg that
  runs on Windows or macOS is a long leg, and each one asks for a scarce hosted runner.
- The Python 3.9 floor exists for the defect that motivated the explicit floor: the `tarfile` defect
  is a symlink and exec-bit defect. The floor also catches syntax and stdlib newer than 3.9. Windows
  skips the symlink and exec-bit tests, so a floor leg there cannot see that defect.

Linux is still a supported install. The README documents a macOS and Linux CLI install through
`install-cli.sh`. Only the desktop app has no Linux release. The maintainers accept that CI stops
exercising Linux for the Python suite and for the provider contracts. This is a conscious cost
decision, not a statement that Linux is out of scope. Linux keeps the gates, `slim-bootstrap`,
`packaging` and `app-linux`.

## Decision

1. **The Python matrix runs on the platforms the suite is tested on.** Six Python jobs: `windows-latest`
   and `macos-latest` at Python `3.x`, each with `shard: [1, 2]`, plus the Python 3.9 floor with
   `shard: [1, 2]` on `macos-latest`. There is no Linux Python leg.
   > **Amended 2026-12-27 by [ADR-0133](0133-ci-runs-the-python-floor-on-linux-in-three-shards-and-the-python-legs-wait-only.md).** Nine Python jobs with `shard: [1, 2, 3]`: `windows-latest` and `macos-latest` at Python `3.x`, plus the 3.9 floor on `ubuntu-24.04`, the only Linux Python leg.
   > **Amended 2026-12-28 by [ADR-0134](0134-the-macos-checks-leave-ci-for-a-local-gate-on-the-maintainers-mac.md).** The macOS leg is removed. Windows at 3.x and the Linux 3.9 floor remain.
2. **The 3.9 floor runs on macOS, not Windows.** Windows skips the symlink and exec-bit tests, which are
   the cases the floor exists for. The floor reads `python-timings-macos.json`, which was measured at
   Python `3.x`; the floor does not have its own timings file.
   > **Amended 2026-12-27 by [ADR-0133](0133-ci-runs-the-python-floor-on-linux-in-three-shards-and-the-python-legs-wait-only.md).** The floor runs on `ubuntu-24.04`, where the symlink and exec-bit tests also run, and reads `python-timings-ubuntu.json`. It still does not run on Windows, for the reason above.
3. **The macOS provider contract is the last step of macOS Python shard 1 at `3.x`.** It runs
   `provider/run-contracts.sh` over every provider in `ALL_PROVIDERS`, through the step's `PROVIDERS`
   list. No other leg runs provider contracts.
   > **Amended 2026-12-28 by [ADR-0134](0134-the-macos-checks-leave-ci-for-a-local-gate-on-the-maintainers-mac.md).** The macOS step is removed; the local gate runs the contracts on macOS.
4. **The Linux `provider-contracts` job is removed.** The Ubuntu gate jobs are unchanged, and
   `app-linux` stays on `ubuntu-latest` as a gate that `python` waits for.
   > **Amended 2026-12-27 by [ADR-0133](0133-ci-runs-the-python-floor-on-linux-in-three-shards-and-the-python-legs-wait-only.md).** `python` no longer waits for `app-linux`. The Linux `provider-contracts` job stays removed.
   > **Amended 2026-12-28 by [ADR-0134](0134-the-macos-checks-leave-ci-for-a-local-gate-on-the-maintainers-mac.md).** One Linux job runs the contracts for every provider again.
5. **Runner requests per run.** macOS asks for five runners (four Python shards and one app leg).
   Windows asks for three (two Python shards and one app leg).
   > **Amended 2026-12-27 by [ADR-0133](0133-ci-runs-the-python-floor-on-linux-in-three-shards-and-the-python-legs-wait-only.md).** macOS and Windows each ask for four runners (three Python shards and one app leg).
   > **Amended 2026-12-28 by [ADR-0134](0134-the-macos-checks-leave-ci-for-a-local-gate-on-the-maintainers-mac.md).** macOS asks for no runner in `ci.yml`. Windows still asks for four.
6. **Partial loss, stated plainly.** CI no longer catches Linux-specific defects in the Python suite or
   in the provider contracts. The Linux install path is still documented and still gated by
   `slim-bootstrap` and `packaging`.
   > **Amended 2026-12-27 by [ADR-0133](0133-ci-runs-the-python-floor-on-linux-in-three-shards-and-the-python-legs-wait-only.md).** The Python suite runs on Linux again, at Python 3.9 only. CI still does not catch Linux defects in the provider contracts, or those that appear only at Python 3.x.
   > **Amended 2026-12-28 by [ADR-0134](0134-the-macos-checks-leave-ci-for-a-local-gate-on-the-maintainers-mac.md).** CI catches Linux defects in the provider contracts again. Linux still has no Python 3.x leg.

`tests/test_ci_runs.py` and `tests/test_python_shards.py` hold the shape: the matrix, the floor
platform, the one macOS provider step, and the list of providers against `ALL_PROVIDERS`.

> **Amended 2026-12-28 by [ADR-0134](0134-the-macos-checks-leave-ci-for-a-local-gate-on-the-maintainers-mac.md).** There is no macOS provider step. The tests check the one Linux job and the list in `helpers/mac-gate.sh`.

## Alternatives Considered

| Alternative | Why rejected |
|-------------|-------------|
| Keep one Linux 3.x leg | It keeps Linux coverage for the Python suite, but it adds a Linux leg and its timings refresh, and the maintainers chose to stop paying for Linux Python tests in CI |
| Floor on Windows | Windows skips the symlink and exec-bit tests, the very cases the 3.9 floor exists for, so a floor leg there cannot catch them |
| Floor on macOS (chosen) | The floor runs the symlink and exec-bit tests, at the cost of macOS runner requests and minutes |

## Consequences

> **Amended 2026-12-27 by [ADR-0133](0133-ci-runs-the-python-floor-on-linux-in-three-shards-and-the-python-legs-wait-only.md).** The lines below about the macOS floor, the runner counts, the Ubuntu timings file and the missing Linux Python leg describe this decision as made. The notes in sections 1, 2, 5 and 6 give the current state.

### Positive
- Fewer total jobs and lower Linux spend: no Linux Python leg and no Linux provider-contract job run.
  The slowest queue, macOS, gets two more legs.
- The 3.9 floor leg runs on macOS, where the symlink and exec-bit tests it exists for run.

### Negative
- macOS runner minutes are billed at a higher rate than Linux, and they rise: macOS gets two more
  legs than under ADR-0108. Windows minutes are unchanged. The total leg count still falls.
- macOS requests rise from three to five runners per run (ADR-0108 counted three); Windows stays at
  three. A macOS queue delay still stretches the run.
- The Ubuntu timings file (`python-timings-ubuntu.json`) is no longer refreshed by CI. It remains the
  fallback for an unknown OS and for a developer's local Linux run.
- The 3.9 floor shards balance with the `3.x` macOS timings. A module whose cost depends on the
  interpreter version may balance less well until a timings refresh.
- Linux-specific defects in the Python suite and in the provider contracts are no longer caught by CI.
  A maintainer who changes Linux-only behaviour must test it locally.
  > **Amended 2026-12-28 by [ADR-0134](0134-the-macos-checks-leave-ci-for-a-local-gate-on-the-maintainers-mac.md).** CI catches Linux defects in the provider contracts again.
- If a ruleset names `Python 3.x (ubuntu-latest, …)` or `Provider contract (…)`, that check never
  reports and the ruleset must be updated by a maintainer.

### Neutral
- ADR-0097 counted sixteen Python jobs, ADR-0108 eight, and this decision six.
- `python-gate` and the gate jobs are unchanged.
