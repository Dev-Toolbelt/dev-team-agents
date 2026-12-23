# A workflow run loses desktop inputs when step 1 stops

**Origin:** Workflow run from the desktop app, found during the 2026-12-23 Windows stdin session | 2026-12-23
**Tags:** workflow run, inputs, step 1, desktop app, input paths, workflow-run.json, lost inputs, open defect

> ⚠️ Open defect, not a fixed gotcha: inputs chosen in the desktop app are lost when a workflow run stops in step 1. The cause is not known.

---

## What is known
- A workflow run started from the desktop app stops in step 1.
- The inputs the user chose in the desktop app are missing after the stop.
- The last run record keeps the input paths as copied into the project, per `docs/development/adrs/0073-the-cli-owns-project-workflows-and-runs-provider-commands-unattended-for-the-app.md`.

## Not known
- The root cause. It has not been identified.
- The mechanism that drops the inputs. No file has been confirmed as the cause.
- Whether the defect reproduces outside the desktop app. It has not been reproduced in this session.
- A fix. None exists yet.

Start looking in `scripts/lib/devteam/workflow.py`. This is a place to start, not a diagnosis.

## References
- `docs/development/adrs/0073-the-cli-owns-project-workflows-and-runs-provider-commands-unattended-for-the-app.md`
- `scripts/lib/devteam/workflow.py`
