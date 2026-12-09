# A runner loss has an API signature, and a retry needs both halves of it

**Origin:** CI release gate work on `ci/faster-release`, retry of jobs that never got a hosted runner | 2026-11-30
**Tags:** runner_id, hosted runner, not acquired by Runner, never_started, only_runner_loss, ci-retry, annotations, GitHub Actions, fail-fast

> A job that never got a hosted runner has no runner id and no steps, and carries the "not acquired by Runner" annotation. Retry only when both are true: a step can print the annotation text itself, so the annotation alone proves nothing.

---

## What it is

GitHub sometimes fails a job before any runner picks it up. The run then shows the job as `cancelled`, not `failure`. The cause is recorded only in the job's API fields and its annotations.

## How it works

A job that never started returns:

| Field | Value |
|-------|-------|
| `runner_id` | `0` |
| `runner_name` | `""` |
| `steps` | `[]` |
| `conclusion` | `cancelled` |
| annotation | "The job was not acquired by Runner of type hosted even after multiple attempts" |

A job that ran has a runner id and steps.

`.github/scripts/ci/ci_runs.py` applies the test in two parts:

- `never_started(job)` is true when the job has no runner id and no steps.
- `only_runner_loss(jobs, annotations_by_job, tolerate_collateral=False)` is true when at least one red job of an attempt is a confirmed loss. With `tolerate_collateral`, set only for CI runs, the other red jobs may be collateral (see Gotchas); on a Release run, every red job must be a confirmed loss.

`retry_decision` in the same file uses `only_runner_loss` to decide whether `.github/workflows/ci-retry.yml` re-runs the failed jobs. A failing test is never retried.

## Gotchas

- The annotation alone is not enough. A step can echo that text, and a real test failure would then be retried. The `never_started` half rules that out.
- The `cancelled` conclusion looks like a deliberate cancel. Read the annotations before treating it as one.
- A run that fails for any other reason in the same attempt is not retried, even if its other jobs lost their runner.
- With `fail-fast: true`, a loss may cancel the legs still running. On a CI run those cancelled legs are tolerated as collateral: the attempt needs at least one confirmed loss, and every other red job must be `cancelled` with no "exceeded the maximum execution time" annotation. On a Release run no collateral is tolerated, so every red job must be a confirmed loss and a publish job a maintainer cancelled is never re-run. `failure`, `timed_out` and `startup_failure` refuse the retry on either run, and cancelled jobs with no confirmed loss are not retried.

## References

- `.github/scripts/ci/ci_runs.py` — `never_started`, `only_runner_loss`, `retry_decision`
- `.github/workflows/ci-retry.yml` — the workflow that re-runs the jobs
- `docs/development/adrs/0079-a-release-waits-for-the-main-ci-run-of-its-tagged-commit-and-a-tag-runs-no-ci.md` — section 4 (the retry rule, strict for Release) and section 7 (the CI-only fail-fast collateral)
