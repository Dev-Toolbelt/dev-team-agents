# ADR-0108: CI runs the Python suite in parallel two-shard legs with per-OS timings, behind a Linux-only app gate

**Date:** 2026-12-15
**Status:** Accepted; amends ADR-0079 sections 5 and 7 and ADR-0097; sections 1, 4, 5 and 6 amended 2026-12-17 by [ADR-0119](0119-ci-runs-the-python-legs-on-the-platforms-it-ships-to-test-and-stops-exercising.md); sections 1, 3, 4, 5 and 7 amended 2026-12-27 by [ADR-0133](0133-ci-runs-the-python-floor-on-linux-in-three-shards-and-the-python-legs-wait-only.md); sections 4 to 8 amended 2026-12-28 by [ADR-0134](0134-the-macos-checks-leave-ci-for-a-local-gate-on-the-maintainers-mac.md)
**Deciders:** dev-team-agents maintainers; `devops-specialist`
**Applies to:** `.github/workflows/ci.yml`, `.github/scripts/ci/03-python.sh`, `.github/scripts/ci/05-app.sh`, `.github/scripts/ci/python_shards.py`, `.github/scripts/ci/python-timings.json`, `.github/scripts/ci/python-timings-ubuntu.json`, `.github/scripts/ci/python-timings-windows.json`, `.github/scripts/ci/python-timings-macos.json`, `.github/scripts/ci/provider/run-contracts.sh`, `tests/test_ci_runs.py`, `tests/test_python_shards.py`, `tests/test_app_checks_mode.py`, `tests/json_contract_support.py`, `tests/test_json_contract_sweep_*.py`

## Context

Run 49627858155 took 75 minutes over three attempts. Two macOS jobs (Python shard 2/4 and the
provider contract) waited about 15 minutes for a runner and were cancelled, twice. `ci-retry.yml` acts
only when the whole run has ended, so it waited about 9 minutes for the Windows shards first. With no
loss the critical path was about 38 minutes: the slowest Windows shard (about 24 minutes), after an
`app` stage whose macOS leg queued 5 minutes and then ran 7. ADR-0079 aimed at three macOS runner
requests per run; the run made six.

Measured per operating system, the suite runs 1.7 to 2.5 times slower on Windows and macOS than on
Linux, and not by the same factor for every module, so the single `python-timings.json` (one OS)
balanced the Linux shards and no others. Three modules dominate: `test_json_contract` (796 s on
Windows, almost all of it three command sweeps), the autopilot CLI tests (542 s on Windows) and the
autopilot hook tests (689 s on macOS). ADR-0009 keeps CI on python3 and bash, so pytest-xdist is
not an option.

## Decision

1. **Timings per operating system.** `python_shards.py` reads `python-timings-<ubuntu|windows|macos>.json`
   for the OS it runs on (from `platform.system()`, so the workflow passes nothing) and falls back to
   `python-timings.json`. The three files start from the timings artifacts of the run above. The
   Linux 3.9 leg uses the Ubuntu file.

   > **Amended 2026-12-17 by [ADR-0119](0119-ci-runs-the-python-legs-on-the-platforms-it-ships-to-test-and-stops-exercising.md).** CI no longer runs
   > the Python suite on Linux. The Python 3.9 floor leg is `macos-latest`, so it reads
   > `python-timings-macos.json`, measured at 3.x. The Ubuntu file is no longer refreshed by CI; it
   > remains the fallback for an unknown OS and for a developer's Linux machine.

   > **Amended 2026-12-27 by [ADR-0133](0133-ci-runs-the-python-floor-on-linux-in-three-shards-and-the-python-legs-wait-only.md).** The Python 3.9 floor runs on
   > `ubuntu-24.04`, so it reads `python-timings-ubuntu.json` again, and its artifacts can refresh that file.
2. **Modules of a shard run in parallel, in the standard library.** `--jobs N` (or `auto`, the CPU
   count capped at four; `PY_JOBS` in `03-python.sh`) runs each module in a child interpreter of the
   same runner, heaviest first, each with its own `HOME`, `USERPROFILE` and temp directory. The output
   of a passing module is one line; the whole log of a failed one is printed under a group. `--jobs 1`,
   the default, is the single-process run of ADR-0097 and stays the local default. The tests already
   point `$DEVTEAM_HOME` at a throwaway directory, which is what makes this safe; the per-module `HOME`
   covers what that does not redirect. A fixed port or a shared path in the repository tree would
   break it: none was found in a scan, and a new one must use a free port or a temp directory.
3. **The floor module is split.** `test_json_contract` becomes the discovery and surface checks plus
   one module per sweep state (`test_json_contract_sweep_empty|unbound|bound`), sharing
   `tests/json_contract_support.py`. The assertions are unchanged.

   > **Amended 2026-12-27 by [ADR-0133](0133-ci-runs-the-python-floor-on-linux-in-three-shards-and-the-python-legs-wait-only.md).** The bound state is three modules, `test_json_contract_sweep_bound_1` to `_3`, so the sweep runs as five modules: empty, unbound and the three bound parts. The assertions are unchanged.
4. **Two shards per leg, not four.** With modules running in parallel a leg needs half the shards, and
   every shard repeats about 30 seconds of set-up. All legs, including the Linux 3.9 floor, use
   `shard: [1, 2]`. macOS asks for two runners instead of four.

   > **Amended 2026-12-17 by [ADR-0119](0119-ci-runs-the-python-legs-on-the-platforms-it-ships-to-test-and-stops-exercising.md).** The Python matrix is `windows-latest` and
   > `macos-latest` at Python `3.x`, plus `macos-latest` at Python 3.9 (the floor), each with
   > `shard: [1, 2]`. The Linux legs are removed, so the matrix has six Python jobs instead of eight.

   > **Amended 2026-12-27 by [ADR-0133](0133-ci-runs-the-python-floor-on-linux-in-three-shards-and-the-python-legs-wait-only.md).** Three shards per leg, `shard: [1, 2, 3]`, and
   > nine Python jobs: Windows and macOS at Python `3.x`, plus the 3.9 floor on `ubuntu-24.04`. macOS asks
   > for three Python runners.

   > **Amended 2026-12-28 by [ADR-0134](0134-the-macos-checks-leave-ci-for-a-local-gate-on-the-maintainers-mac.md).** There is no macOS leg. Six Python jobs remain, three shards on Windows and three on `ubuntu-24.04`.
5. **The app job is split.** `app-linux` runs every phase on `ubuntu-latest` and is the only app job
   that `python` and `provider-contracts` wait for (about 7 minutes, no macOS queue). `app-cross` runs
   the install and unit tests on Windows and macOS (`APP_CHECKS=tests-only`) and needs only the gates;
   nothing waits for it.

   This amends ADR-0079 section 7, which made `python` and `provider-contracts` wait for the whole
   `app` matrix. A failing Windows or macOS app leg still turns the run red and still cancels its
   sibling, but it no longer holds the Python legs back; it can finish after them.

   > **Amended 2026-12-17 by [ADR-0119](0119-ci-runs-the-python-legs-on-the-platforms-it-ships-to-test-and-stops-exercising.md).** Only `python` waits for `app-linux`; `provider-contracts` is
   > removed (see section 6). `app-linux` stays on `ubuntu-latest` as a gate.

   > **Amended 2026-12-27 by [ADR-0133](0133-ci-runs-the-python-floor-on-linux-in-three-shards-and-the-python-legs-wait-only.md).** `python` waits only for the six gates.
   > `app-linux` still runs every phase on `ubuntu-latest`, but nothing waits for it.

   > **Amended 2026-12-28 by [ADR-0134](0134-the-macos-checks-leave-ci-for-a-local-gate-on-the-maintainers-mac.md).** `app-cross` runs on Windows only. The macOS app tests run in the local gate.
6. **The macOS provider contract is a step of macOS Python shard 1.** `provider-contracts` is
   Linux-only, one job per provider, and the macOS run of all three providers is the last step of the
   Python leg that already holds a macOS runner, through the same script
   (`provider/run-contracts.sh`, which keeps ADR-0079 section 5: every provider, a `HOME` each, the
   failed ones named). `tests/test_ci_runs.py` checks both lists against `ALL_PROVIDERS`. This amends
   ADR-0079 section 5, which kept a macOS job of its own.

   > **Amended 2026-12-17 by [ADR-0119](0119-ci-runs-the-python-legs-on-the-platforms-it-ships-to-test-and-stops-exercising.md).** The Linux `provider-contracts` job (one job per provider) is
   > removed. The provider contracts run only in this macOS step, over every provider in
   > `ALL_PROVIDERS`, and the `PROVIDERS` list of that step is the list `tests/test_ci_runs.py`
   > checks. CI no longer exercises Linux provider contracts; Linux-specific provider defects are
   > not caught by CI, a partial loss accepted as a cost decision (ADR-0119). If a ruleset names
   > `Provider contract (…)` or `Python 3.x (ubuntu-latest, …)`, a maintainer must update it.

   > **Amended 2026-12-28 by [ADR-0134](0134-the-macos-checks-leave-ci-for-a-local-gate-on-the-maintainers-mac.md).** The macOS step is removed. One Linux job runs every provider, and the local gate runs the same script on macOS.
7. **Both macOS Python shards run on `macos-latest`.** Sending shard 2 to the `macos-14` pool, to
   spread the queue, was tested and discarded: on the first run of this decision (run 49658047913)
   the job never started, with GitHub's annotation `The configuration 'macos-14-arm64-us-default' is
   not supported`.

   > **Amended 2026-12-27 by [ADR-0133](0133-ci-runs-the-python-floor-on-linux-in-three-shards-and-the-python-legs-wait-only.md).** The macOS 3.x leg now has three shards, all on `macos-latest`, and the 3.9 floor moved to `ubuntu-24.04`. The pool constraint above still holds: no shard runs on `macos-14`.

   > **Amended 2026-12-28 by [ADR-0134](0134-the-macos-checks-leave-ci-for-a-local-gate-on-the-maintainers-mac.md).** No Python shard runs on macOS in CI.
8. **Unchanged:** ADR-0079's invariants (a tag runs no CI; a release waits for the main CI run of the
   tagged commit; no run of `main` is cancelled; a retry needs a confirmed runner loss), the gates,
   fail-fast matrices, `python-gate` as a label, and every provider in the `PROVIDERS` list of the macOS
   provider-contract step (section 6).
   > **Updated for ADR-0119, 2026-12-17.** The macOS provider-contract step is the only provider-contract run; the Linux job is removed.
   > **Amended 2026-12-28 by [ADR-0134](0134-the-macos-checks-leave-ci-for-a-local-gate-on-the-maintainers-mac.md).** A release also needs the `macos-gate` status. The `PROVIDERS` list is now the one in the Linux job.

## Consequences

### Positive
- The critical path is the gates (about 1 min), `app-linux` (about 7), then the slowest Python shard
  (expected 10 to 14 minutes on Windows and macOS instead of 20 to 24): roughly 20 to 25 minutes
  instead of 38 without any loss.
  > **Amended 2026-12-27 by [ADR-0133](0133-ci-runs-the-python-floor-on-linux-in-three-shards-and-the-python-legs-wait-only.md).** The Python legs no longer wait for `app-linux`, so the critical path is the gates, then the slowest Python shard. ADR-0133 holds the expected and measured times.
- Fewer macOS runner requests (three: two Python shards and one app leg), so less exposure to the
  queue that cost run 49627858155 two cancelled attempts.
  > **Amended 2026-12-17 by [ADR-0119](0119-ci-runs-the-python-legs-on-the-platforms-it-ships-to-test-and-stops-exercising.md).** macOS now asks for five runners per run (four Python shards, one app leg); Windows asks for three.
  > **Amended 2026-12-27 by [ADR-0133](0133-ci-runs-the-python-floor-on-linux-in-three-shards-and-the-python-legs-wait-only.md).** macOS and Windows each ask for four runners per run (three Python shards, one app leg).
  > **Amended 2026-12-28 by [ADR-0134](0134-the-macos-checks-leave-ci-for-a-local-gate-on-the-maintainers-mac.md).** `ci.yml` asks for no macOS runner.

### Negative
- A module that depended on running before or after another in the same process surfaces as a
  failure in the parallel run; CI sets `PY_JOBS: auto`, and a local run reproduces it with `--jobs 4`.
- Parallel modules share the runner's CPU: a timing-sensitive test can flake on a three-core macOS
  runner. A flaky module is a test defect to fix; the escape hatch is `PY_JOBS: "1"` for one leg.
- `app-cross` can finish after the Python legs, so the last job of a run is sometimes an app leg.
  A red `app-linux` does not cancel `app-cross`, which has already started; it only keeps the
  Python legs from starting.
  > **Amended 2026-12-27 by [ADR-0133](0133-ci-runs-the-python-floor-on-linux-in-three-shards-and-the-python-legs-wait-only.md).** A red `app-linux` no longer keeps the Python legs from starting.
- The macOS provider contracts run only if the unit tests of macOS shard 1 passed, and a provider
  failure there fails shard 1, which cancels the rest of the Python matrix through `fail-fast`.
  > **Updated for ADR-0119, 2026-12-17.** Only macOS shard 1 runs provider contracts; there is no Linux provider-contract job.
  > **Amended 2026-12-28 by [ADR-0134](0134-the-macos-checks-leave-ci-for-a-local-gate-on-the-maintainers-mac.md).** The contracts are a separate job and do not depend on a Python shard.
- A module over 20 minutes is killed and counted as failed (`--module-timeout`), and the `python`
  job has a 60-minute limit; both turn a hang into a red job instead of an hours-long wait.
- The per-OS timings age like the shared one did, and the three sweep modules start with an
  apportioned estimate until a run's artifacts replace it. Refresh with `python_shards.py merge`, per OS.

### Neutral
- `python_shards.py plan` on a developer's machine uses that machine's OS file.

## Alternatives Considered

| Alternative | Why rejected |
|-------------|-------------|
| pytest-xdist | Runtime dependency against ADR-0009 |
| Keep four shards and add parallelism | The extra shards repeat set-up and ask for more macOS runners, the scarcest resource |
| Linux Python legs with no `needs` | Updated for ADR-0119, 2026-12-17: moot, since ADR-0119 removed the Linux Python legs. When it was considered: no wall-clock gain (Windows and macOS are the critical path), and a matrix job with no `needs` would count as a gate, which the contract test forbids; not done |
| Fold `app-cross` into the Python legs | Mixes two verdicts in one job name and delays the app tests behind the Python set-up |
| A bigger or paid macOS runner | Out of scope: a runner provider change |
