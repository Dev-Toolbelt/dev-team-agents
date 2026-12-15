# ADR-0108: CI runs the Python suite in parallel two-shard legs with per-OS timings, behind a Linux-only app gate

**Date:** 2026-12-15
**Status:** Accepted; amends ADR-0079 sections 5 and 7 and ADR-0097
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
4. **Two shards per leg, not four.** With modules running in parallel a leg needs half the shards, and
   every shard repeats about 30 seconds of set-up. All legs, including the Linux 3.9 floor, use
   `shard: [1, 2]`. macOS asks for two runners instead of four.
5. **The app job is split.** `app-linux` runs every phase on `ubuntu-latest` and is the only app job
   that `python` and `provider-contracts` wait for (about 7 minutes, no macOS queue). `app-cross` runs
   the install and unit tests on Windows and macOS (`APP_CHECKS=tests-only`) and needs only the gates;
   nothing waits for it. This amends ADR-0079 section 7, which made `python` and `provider-contracts`
   wait for the whole `app` matrix. A failing Windows or macOS app leg still turns the run red and
   still cancels its sibling, but it no longer holds the Python legs back; it can finish after them.
6. **The macOS provider contract is a step of macOS Python shard 1.** `provider-contracts` is
   Linux-only, one job per provider, and the macOS run of all three providers is the last step of the
   Python leg that already holds a macOS runner, through the same script
   (`provider/run-contracts.sh`, which keeps ADR-0079 section 5: every provider, a `HOME` each, the
   failed ones named). `tests/test_ci_runs.py` checks both lists against `ALL_PROVIDERS`. This amends
   ADR-0079 section 5, which kept a macOS job of its own.
7. **Experiment: macOS Python shard 2 asks the `macos-14` pool**, shard 1 and the app leg
   `macos-latest`, so the requests do not queue for the same pool. It is a `runner` key in one
   `include` entry of the matrix (three lines: `os`, `shard`, `runner`), and it ends by deleting
   those three lines; no test pins it, so ending it is an edit of `ci.yml` alone. `matrix.os` stays
   the artifact and timings key. **Exit criterion:** reassess after 10 runs on `main` or 30 days,
   whichever comes first. Keep it only if the queue wait of shard 2 fell; drop it if `macos-14` is
   not faster to start, and drop it when GitHub retires the image.
8. **Unchanged:** ADR-0079's invariants (a tag runs no CI; a release waits for the main CI run of the
   tagged commit; no run of `main` is cancelled; a retry needs a confirmed runner loss), the gates,
   fail-fast matrices, `python-gate` as a label, and the three providers in every matrix.

## Consequences

### Positive
- The critical path is the gates (about 1 min), `app-linux` (about 7), then the slowest Python shard
  (expected 10 to 14 minutes on Windows and macOS instead of 20 to 24): roughly 20 to 25 minutes
  instead of 38 without any loss.
- Fewer macOS runner requests (three: two Python shards and one app leg), so less exposure to the
  queue that cost run 49627858155 two cancelled attempts.

### Negative
- A module that depended on running before or after another in the same process surfaces as a
  failure in the parallel run; CI sets `PY_JOBS: auto`, and a local run reproduces it with `--jobs 4`.
- Parallel modules share the runner's CPU: a timing-sensitive test can flake on a three-core macOS
  runner. A flaky module is a test defect to fix; the escape hatch is `PY_JOBS: "1"` for one leg.
- `app-cross` can finish after the Python legs, so the last job of a run is sometimes an app leg.
  A red `app-linux` does not cancel `app-cross`, which has already started; it only keeps the
  Python and provider-contract legs from starting.
- The macOS provider contracts run only if the unit tests of macOS shard 1 passed, and a provider
  failure there fails shard 1, which cancels the rest of the Python matrix through `fail-fast`.
- While the experiment runs, each macOS module runs on one macOS version only (`macos-14` or
  `macos-latest`, by how the balancer placed it), so a version-specific failure can hide until
  the module moves shard.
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
| Linux Python legs with no `needs` | No wall-clock gain (Windows and macOS are the critical path), and a matrix job with no `needs` would count as a gate, which the contract test forbids; not done |
| Fold `app-cross` into the Python legs | Mixes two verdicts in one job name and delays the app tests behind the Python set-up |
| A bigger or paid macOS runner | Out of scope: a runner provider change |
