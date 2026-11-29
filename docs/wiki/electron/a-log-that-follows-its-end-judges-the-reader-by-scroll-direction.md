# A log that follows its end judges the reader by scroll direction

**Origin:** Workflow run screen activity log lost following in the desktop app | 2026-11-29
**Tags:** activity log, auto-scroll, follow tail, scrollTop, overflow-anchor, useLayoutEffect, onScroll, scroll anchoring, BOTTOM_SLACK, jsdom scrollHeight

> A box that follows new lines stops following only when the reader scrolls up (`scrollTop` decreases), never because the distance to the end grew: new lines make that distance grow by themselves.

---

## What it is

`app/src/renderer/newProject/ActivityLog.tsx` is a scrollable box of workflow lines. It stays pinned to the newest line while the reader is at the end. Reading an older line stops the pinning until the reader returns to the end.

## How it works

1. `onScroll` compares `scrollTop` with the value it last saw. A decrease means the reader moved up, so following stops.
2. Following resumes whenever the box is within `BOTTOM_SLACK` (24 px) of its end.
3. The jump to the end runs in a `useLayoutEffect`, not in an effect that runs after paint.
4. Before that jump, the same effect checks for an upward move whose `scroll` event has not arrived yet, so a fast scroll-up is not lost.
5. The box sets `[overflow-anchor:none]`. Once the kept lines hit their cap, each new line drops the oldest one.

```text
line added -> layout effect: scrollTop decreased since last seen? -> no: jump to end
the jump's scroll event arrives on a later frame -> still within slack? -> keep following
```

## Gotchas

- Do not judge the reader by distance to the end in `onScroll`. The jump's own `scroll` event arrives after a line was added. A line taller than the slack then makes the distance exceed 24 px, and following turns off for good.
- Without `overflow-anchor: none`, the browser's scroll anchoring lowers `scrollTop` when the oldest line is dropped. The handler reads that as the reader scrolling up.
- Opening a line to read it stops following until the box is back at its end.
- jsdom does not lay out. The tests in `app/test/renderer/newProjectRun.test.tsx` (`describe("the activity log")`) give the box a clamped `scrollTop` and a computed `scrollHeight`. The dropped-lines case was confirmed in an offscreen Chromium, not in a unit test, so re-check it in a real browser after changing this code.

## References

- `app/src/renderer/newProject/ActivityLog.tsx` (`BOTTOM_SLACK`, `useLayoutEffect`, `onScroll`)
- `app/test/renderer/newProjectRun.test.tsx` (`describe("the activity log")`)
