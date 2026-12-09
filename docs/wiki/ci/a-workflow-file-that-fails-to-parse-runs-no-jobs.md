# A workflow file that fails to parse runs no jobs, and the contract tests do not notice

**Origin:** CI app-check mode work on `ci/app-checks-linux-only`, failed run after the python-gate change (fixed in 7d689ac) | 2026-12-09
**Tags:** ci.yml, workflow file issue, YAML parse, zero jobs, GitHub Actions, contract tests, read_text, actionlint

> A YAML error in a workflow file makes GitHub start a run with zero jobs and the single annotation "workflow file issue". The text-based contract tests still pass, so a green local suite does not prove the workflow runs.

---

## What it is

GitHub parses each workflow file before it schedules any job. A file that is not valid YAML, or that breaks the workflow schema, produces a run with no jobs. The run shows one annotation: "workflow file issue".

## How it works

- The failure is at parse time, before any `needs:` or `if:` is evaluated, so every job is absent rather than failed.
- Tests in this repo read `.github/workflows/ci.yml` as plain text (`WORKFLOW.read_text(...)` in `tests/test_app_checks_mode.py`). They assert on substrings and never load the file with a YAML parser.
- A text assertion therefore passes on a file GitHub cannot parse. The first signal is the remote run itself.

## Gotchas

- A `run:` value that contains a colon followed by a space, unquoted or in a plain scalar, can break the parse. The python-gate fix (7d689ac) wrapped the `echo` in a block scalar (`run: |`) for this reason.
- Check the parse before pushing. Load the file with a YAML parser, or run `actionlint` when it is installed, rather than relying on the test suite.
- The symptom in the run list is a run with no jobs. Read the run's annotation before assuming a runner or a needs problem.

## References

- `.github/workflows/ci.yml` — the `python-gate` job fixed in 7d689ac
- `tests/test_app_checks_mode.py` — text-based reads of the workflow
