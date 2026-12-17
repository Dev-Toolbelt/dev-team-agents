# A waiting reason lives only on the history entry

**Origin:** The waiting alert of a tool run said "Resume it" for a run the app cannot resume | 2026-12-17
**Tags:** RunScreen, waiting_on, needs-input, past entry, live record, waitingTool, waitingResume, RunsHistory, runsModel, approval, decision, alert wording

> `waiting_on` ("approval" or "decision") is stored on the history entry only. A run that is still in memory, or has ended in this session, has the `needs-input` state but no `waiting_on`, so any wording read from it falls back to the approval text.

---

## What it is

`app/src/renderer/newProject/RunScreen.tsx` shows one detail screen for a run. A run can reach the **waiting** state (`needs-input`) through two sources:

- **Past entry:** the run is in the Histórico. `past.entry` carries `waiting_on`, written by `app/src/cli/workflowOperations.ts` from the CLI history.
- **Live record:** the run just ended or is still open in memory. `record` carries the snapshot, and `past` may be `null` or have no entry yet. Nothing on this path sets `waiting_on`.

The type is on `app/src/shared/api.ts` (`waiting_on: 'approval' | 'decision' | null`), and the renderer derives it for a live run in `app/src/renderer/runs/runsModel.ts`, but that derived value does not reach `past.entry`.

## How it works

The alert reads the reason from the entry only:

```tsx
past?.entry?.waiting_on === 'decision' ? …decision text… : …approval text…
```

For a live record `past?.entry` is `undefined`, so the comparison is false and the alert shows the approval text, even when the step asked for a decision. The same is true for `RunsHistory.tsx`, which reads `entry.waiting_on` directly.

Check the source of the reason before you choose wording. Read `record` for the state and `past?.entry?.waiting_on` for the reason. Do not assume a waiting run always has an entry.

## Gotchas

- A tool run with no project is never resumable, so its waiting alert offers **Run again**, not **Resume** (ADR-0092). The "resumable" check uses `record?.resumable ?? past?.entry?.resumable`, which has the same two-source shape.
- A test that builds only a `record` will pass for the approval wording and hide a decision wording bug. Give the fixture a `past.entry` with `waiting_on` set when the test is about the reason.

## Refs

- `app/src/renderer/newProject/RunScreen.tsx` (`waitingTool`, the waiting alert)
- `app/src/cli/workflowOperations.ts` (writes `waiting_on` into the history entry)
- `app/src/renderer/runs/runsModel.ts` (derives `waiting_on` for a live run)
- `docs/development/adrs/0092-standalone-tools-are-workflow-definitions-of-kind-tool-run-on-a-bound-project.md`
