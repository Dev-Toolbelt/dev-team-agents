# A workflow_run workflow runs the copy on the default branch

**Origin:** CI release gate work on `ci/faster-release`, the runner-loss retry workflow | 2026-11-30
**Tags:** workflow_run, ci-retry.yml, default branch, untested workflow, GitHub Actions, workflows, feature branch, branch test

> A `workflow_run` workflow reacts from the file on the default branch, not from its own branch. A new retry workflow therefore cannot be tested on the branch that adds it: it starts reacting only after it is merged to the default branch.

---

## What it is

`.github/workflows/ci-retry.yml` triggers on `workflow_run` for the workflows `CI` and `Release`, when they complete. GitHub reads the trigger and the job definition from the default branch. A branch that edits or adds such a workflow sees no change to its behaviour until the merge.

## How it works

1. A CI or Release run completes.
2. GitHub looks for `workflow_run` workflows in the default branch and starts those that match.
3. The run that starts uses the default-branch copy of the file, with this repository's token.

So a change to `ci-retry.yml` on a feature branch does nothing when that branch runs CI. Only the merged file acts.

## Gotchas

- You cannot prove a `workflow_run` change on its branch. Test the logic separately (the Python in `.github/scripts/ci/ci_runs.py` has unit tests), and expect the first real run after the merge to be the first real check.
- The workflow never checks out or runs code from the run it reacts to. It reads the run through the API and, at most, asks GitHub to re-run it. Keep it that way.
- Runs from forks are skipped by the `head_repository.full_name` condition.

## References

- `.github/workflows/ci-retry.yml` — `workflow_run` trigger and the `if:` guard
- `.github/scripts/ci/ci_runs.py` — the decision the workflow calls
