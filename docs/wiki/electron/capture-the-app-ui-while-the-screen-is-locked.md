# Capture the app UI while the screen is locked

**Origin:** Visual verification of the redesigned desktop app while the macOS screen was locked | 2026-12-03
**Tags:** screen locked, screenshot, remote-debugging-port, webSocketDebuggerUrl, Page.captureScreenshot, CDP, Radix popover, offsetParent, Escape, electron

> When the macOS screen is locked, window-capture tools deliver no image; capture the page over the Chrome DevTools Protocol on a loopback debugging port instead.

---

## What it is

Screen-recording and accessibility capture read the window server. While the screen is locked they return nothing. The renderer itself still runs, so the DevTools Protocol can capture it directly.

## How it works

1. Start the app with a debugging port:

   ```bash
   npx electron . --remote-debugging-port=<port>
   ```

2. Read the page target from the loopback endpoint:

   ```bash
   curl -s http://127.0.0.1:<port>/json/list
   ```

3. Take the `webSocketDebuggerUrl` of the page target.
4. Send `Page.captureScreenshot` over that WebSocket. Node's built-in `WebSocket` is enough; no extra package is needed.

## Gotchas

- Bind the port to loopback only. Do not expose it on other interfaces.
- A JavaScript `.click()` does not fire `pointerdown`. A Radix popover opened earlier does not close on "click outside" that way; send `Escape` through the protocol instead.
- While the profile page is shown, hidden duplicate buttons exist in the DOM. Filter candidates by `offsetParent !== null` before clicking.

## References

- `http://127.0.0.1:<port>/json/list` (DevTools target list)
- Chrome DevTools Protocol `Page.captureScreenshot`
