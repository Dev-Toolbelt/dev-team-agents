# An activity line without a step never reaches the screen

**Origin:** Workflow run screen replay after resume, where CLI warnings meant for the user did not appear | 2026-12-02
**Tags:** parseWorkflowEvent, activity event, onInvalid, storedEvents, workflowOperations.ts, workflow stream, steps[].events, resume warning

> The app's stream parser drops an `activity` event that has no `step`, so a CLI line meant for the user must carry the step it belongs to.

---

## What it is

The desktop app reads the CLI's workflow output as a stream of events. Each event is parsed by `parseWorkflowEvent` in `app/src/cli/workflowOperations.ts`. Stored events in the run record are replayed through the same parser.

## How it works

1. `parseWorkflowEvent` returns a string when an event is invalid. The stream reports that string to `onInvalid` and drops the event.
2. An `activity` event without a `step` is invalid.
3. When a stored run is replayed, `storedEvents` tags each event with its step. A step-less line in the record is therefore never tagged and never shown.
4. The run record keeps no run-level events.

## Gotchas

- The resume-upgrade warning is emitted right after the re-run step starts, and it is tagged with that step.
- The older run-level warnings (`mode` kept, options kept) never showed in the app for this reason. They are not a display bug in the screen.
- A new CLI line for the user needs a step. A line without one can still appear in terminal output, but the app will not show it.

## References

- `app/src/cli/workflowOperations.ts` (`parseWorkflowEvent`, `onInvalid`, `storedEvents`)
- ADR-0086 § 4 for the replayed events
