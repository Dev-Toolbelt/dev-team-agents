# A pending run is cancelled by a newer run in its concurrency group

**Origin:** CI release gate work on `ci/faster-release` | 2026-11-30
**Tags:** concurrency, cancel-in-progress, pending run, github.sha, GitHub Actions, ci-passed, release.yml, tag, wait-green

> `cancel-in-progress: false` does not protect a queued run. A newer run that joins the same concurrency group cancels a pending run, so only a run that has already started is safe. Group pushes to main by their commit so that nothing queues behind anything.

---

## What it is

A `concurrency` block lets one run per group execute at a time. With `cancel-in-progress: false`, a running run finishes, but a run that is still waiting for its turn is replaced when a newer run joins the group. The waiting run ends as cancelled.

This project's release gate depends on the main CI run of a commit. A tag used to run the whole CI again on a commit main had just tested. Now `release.yml` starts with `ci-passed`, which requires the `macos-gate` status (ADR-0134) and then waits for the main CI run of the tagged commit (`.github/scripts/ci/ci_runs.py wait-green`). If that run is cancelled while queued, the gate fails for no code reason.

## How it works

`.github/workflows/ci.yml` gives each push to main its own group, keyed by the commit:

```yaml
concurrency:
  group: ${{ github.workflow }}-${{ github.event.pull_request.number || github.sha }}
  cancel-in-progress: ${{ github.event_name == 'pull_request' }}
```

- A pull request shares one group per PR, so a new commit cancels the run it supersedes.
- A push to main uses `github.sha`, so every commit has a group of its own and no newer push can replace its run.

## Gotchas

- Setting `cancel-in-progress: false` on a shared group is not enough. Only the running run is kept; the pending one is still cancelled.
- A group keyed by branch name, or by workflow name alone, lets a second push to main cancel the first while it waits. That was the failure on this branch.
- Do not key pushes to main by anything shared. Each commit needs its own group.

## References

- `.github/workflows/ci.yml` — `concurrency` block and the comment above it
- `.github/workflows/release.yml` — `ci-passed` job
- `.github/scripts/ci/ci_runs.py` — `wait-green`
