# ADR-0133: CI runs the Python floor on Linux in three shards and the Python legs wait only for the gates

**Date:** 2026-12-27
**Status:** Accepted; amends ADR-0079 (section 7), ADR-0097 (matrix counts), ADR-0108 (sections 1, 3, 4, 5 and 7) and ADR-0119 (sections 1, 2, 4, 5 and 6); decisions 3 and 5 amended 2026-12-28 by [ADR-0134](0134-the-macos-checks-leave-ci-for-a-local-gate-on-the-maintainers-mac.md)
**Deciders:** dev-team-agents maintainers; `software-architect`; `devops-specialist`
**Applies to:** `.github/workflows/ci.yml`, `.github/scripts/ci/python-timings-*.json`, `tests/test_ci_runs.py`, `tests/test_python_shards.py`, `tests/test_autopilot_cli*.py`, `tests/autopilot_cli_support.py`, `tests/json_contract_support.py`, `tests/test_json_contract_sweep_bound_*.py`

## Context

A release waits for the green CI run of `main` (ADR-0079), so the length of a CI run sets the release
time. Runs that lost no runner took about 28 to 31 minutes. Runs that lost macOS runners took much
longer. Four sampled runs, from the first attempt to green:

| Run | Minutes to green |
|-----|------------------|
| 50877583191 | about 84 |
| 51729384994 | about 120 |
| 51745131793 | about 93 |
| 51794365651 | about 58 |

In these runs, macOS jobs were cancelled after 15 minutes without a runner. The runs were picked because
they were retried, so they overstate the average.

Three things in the workflow add to the time:

- **macOS requests.** ADR-0119 moved the Python 3.9 floor to macOS, and a run then asked for five macOS
  runners. Runners were also lost when a run asked for fewer, so the number of requests is not the only
  cause.
- **The wait for `app-linux`.** The Python legs started only after `app-linux` ended, a wait of 5 to 8
  minutes.
- **Large modules.** One module is the smallest unit a shard can balance. In run 51794365651 on Windows,
  `test_autopilot_cli` took 991 s and `test_json_contract_sweep_bound` took 948 s. The module limit is
  1,200 s.

## Decision

1. **The Python 3.9 floor runs on `ubuntu-24.04`, not on macOS.** The image is pinned because
   `ubuntu-latest` has no Python 3.9 build in `setup-python`. The floor exists for symlink and exec-bit
   defects (ADR-0119). The symlink, exec-bit and shebang tests are gated on a POSIX system
   (`os.name == "posix"` or an equivalent check), so they still run there. This partly reverses ADR-0119,
   and the user approved it.
2. **`python` waits only for the cheap gates.** It no longer needs `app-linux`. `python`, `app-linux` and
   `app-cross` each need exactly the six gates of ADR-0079 section 7.
3. **Each leg has three shards.** There are nine Python jobs: Windows 3.x, macOS 3.x and the Linux 3.9
   floor, three each. All legs share one `PY_SHARDS` value. A run asks for four macOS runners instead of
   five: three Python shards and one app leg.
   > **Amended 2026-12-28 by [ADR-0134](0134-the-macos-checks-leave-ci-for-a-local-gate-on-the-maintainers-mac.md).** The macOS leg is removed. Six Python jobs remain, Windows 3.x and the Linux 3.9 floor, three each.
4. **The two largest modules are split into three each.** `test_autopilot_cli` becomes the core, stop
   and delivery modules. `test_json_contract_sweep_bound` becomes three modules that each run every third
   command, and a test checks that together they cover every command exactly once.
5. **The macOS provider contracts stay in macOS 3.x shard 1**, for every provider in `ALL_PROVIDERS`.
   No other leg runs them.
   > **Amended 2026-12-28 by [ADR-0134](0134-the-macos-checks-leave-ci-for-a-local-gate-on-the-maintainers-mac.md).** `ci.yml` asks for no macOS runner, so six Python jobs remain. The provider contracts run in one Linux job in CI and on macOS in the local gate.

`tests/test_ci_runs.py` and `tests/test_python_shards.py` hold the shape of the workflow.

## Expected result

The times are estimates, not measurements.

| Measure | Before | Expected |
|---------|--------|----------|
| Whole run, no runner loss or queue | 28 to 31 min | 16 to 18 min |
| macOS runners requested per run | 5 | 4 |
| Python jobs per run | 6 | 9 |

## Measured result

Run 52193260730 of the draft PR, before `main` was merged in. It ended green on its fourth attempt, about
66 minutes after it started, because macOS jobs waited for runners that GitHub did not assign.

| Jobs | Duration per shard |
|---|---|
| Windows, Python 3.x | 705 s, 619 s, 635 s |
| `ubuntu-24.04`, Python 3.9 | 352 s, 470 s, 512 s |
| macOS, Python 3.x | 1118 s, 792 s, 949 s |
| macOS desktop app | 539 s |

- Everything except macOS had finished about 13 minutes after the start.
- The one macOS shard that got a runner at once finished at 17 minutes.

Run 52214875360, with `main` merged in, lost no runner. It ended green on its first attempt after 22
minutes, against 28 to 31 before this decision and 16 to 18 expected.

- One macOS shard started 5 minutes after the others and finished last. The other two macOS shards had
  finished 20 minutes after the start.
- Everything except macOS had finished about 15 minutes after the start.
- The wait for macOS runners is now the largest delay, and this decision does not remove it.

## Consequences

### Positive
- The Python legs start as soon as the gates pass.
- CI runs the Python suite on Linux again, at 3.9, so it can catch part of the Linux-specific defects
  that ADR-0119 accepted missing.
- The floor reads `python-timings-ubuntu.json`, and its artifacts can refresh that file again.
- Smaller modules balance better and stay further from the module limit.

### Negative
- A failing `app-linux` still ends the run red, but it no longer stops the Python legs from starting. Such
  a run spends Windows and macOS minutes that the old order saved.
- Fewer macOS requests lower the exposure to runner loss and do not remove it. A lost runner still costs
  the 15-minute wait and a retry after the whole run ends.
- No macOS leg runs Python 3.9. A defect that needs both macOS and 3.9 is not caught by CI.
- Linux runs no Python 3.x leg and no provider contracts, so Linux defects specific to either are still
  not caught.
  > **Amended 2026-12-28 by [ADR-0134](0134-the-macos-checks-leave-ci-for-a-local-gate-on-the-maintainers-mac.md).** One Linux job runs the provider contracts again. Linux still has no Python 3.x leg.
- Nine jobs repeat the set-up instead of six, and Windows asks for four runners instead of three.
- The committed timings predate the merge of `main`; modules added there get the median weight until the files are refreshed.
- `python-gate` can be green in a run that is red only because of an app job. It breaks nothing, because it is a label and not a required check.
- The job names change (`shard 1/3`, `ubuntu-24.04`). A maintainer must update any ruleset that names the
  old jobs.

### Neutral
- The gates, `fail-fast`, `python-gate`, the retry rules and the 20-minute module limit are unchanged.

## Alternatives Considered

| Alternative | Why rejected |
|-------------|-------------|
| Keep the floor on macOS | It keeps the extra macOS requests, and Linux runs the same POSIX tests |
| Floor on Windows | Windows skips the symlink and exec-bit tests the floor exists for (ADR-0119) |
| Two macOS shards, three elsewhere | One macOS request less, but macOS 3.x would then set the length of the run, and `PY_SHARDS` would need a value per leg |
| A separate macOS workflow, for faster retries | Deferred. A lost runner could be retried without waiting for the other legs, but a release would have to wait for two workflows |
| Shared prebuilt test fixtures | Deferred. A later option to shorten the tests themselves |
| Disable antivirus on the Windows runner | No gain expected: the hosted Windows image already turns Defender's real-time scanning off |

## Revisit when

- `ubuntu-24.04` loses Python 3.9.
- The project drops the Python 3.9 floor.
