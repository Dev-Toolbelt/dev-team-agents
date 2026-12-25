# A renderer's pagehide save can be lost on quit, so the main process must await the write

**Origin:** Workspace tabs and sidebar state not restored after quit in the desktop app | 2026-12-24
**Tags:** pagehide, beforeunload, before-quit, settle, settleInFlight, WRITE_SETTLE_MS, navigation state, settings write, quit race

> A save that runs only in the renderer's `pagehide` handler is not guaranteed to reach disk when the app quits. The main process must hold quit and await pending settings writes before it lets quit through.

---

## What it is

The desktop app saves workspace navigation state (open tabs, sidebar) from the renderer. `app/src/renderer/navigation/navigationStorage.ts` debounces the save with `SAVE_DELAY_MS` and also flushes on `pagehide` and on unmount. Quitting the app tears the renderer down while those writes may still be in flight.

## How it works

Quit path in the main process (`app/src/main/index.ts`):

1. `before-quit` fires. The handler checks `hasPendingSettingsWrites()`.
2. If writes are pending, it calls `event.preventDefault()` and awaits `settleSettingsWrites(WRITE_SETTLE_MS)`, with `WRITE_SETTLE_MS = 5_000`.
3. It sets `writesSettled = true` and calls `app.quit()` again. The second pass lets quit through.

## Gotchas

- A `pagehide` flush is a best effort. Treat it as a hint, not as the save. The main process owns the guarantee.
- The wait is capped at 5 s. A write still pending at the cap is abandoned, so a very slow disk can still lose the last change.
- Test the quit path, not only the restore path. A renderer test that fires `pagehide` passes even when the real quit drops the write.

## References

- `app/src/renderer/navigation/navigationStorage.ts` (`flush`, `pagehide` listener)
- `app/src/main/index.ts` (`before-quit` handler, `WRITE_SETTLE_MS`, `writesSettled`)
- `docs/wiki/electron/clipboard-is-async-in-electron-44.md` (the same before-quit hold, for the clipboard)
