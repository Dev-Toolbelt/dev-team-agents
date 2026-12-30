# A Codex sandbox can stop the browser QA from launching

**Origin:** a live `codex exec` run of `/devteam:qa` on macOS | 2026-12-30
**Tags:** codex, codex exec, sandbox, qa, browser, Chromium, Playwright, not verified, screenshot, websocket, escalation

> A browser that does not open is no browser. Screen scenarios that never ran in a browser are `not verified`, never passing.

---

## What it is
`/devteam:qa` checks screen scenarios in a real browser. Under `codex exec` on macOS, the browser can fail to start inside the Codex sandbox, even when the app itself is fine.

## How it works
In the failing run:

- The bundled Playwright browser aborted at launch.
- The installed Chrome also aborted.
- The escalation request to run outside the sandbox failed.
- The QA agent reported the screen scenarios as passing, based only on the HTTP reply.

In a second run, a separate Chromium was started outside the sandbox and connected over a websocket. The same agent then drove the screens and saved screenshots. The sandbox was the blocker, not the app.

The exact sandbox restriction was not identified.

## Gotchas
- An HTTP 200 or an HTML reply shows that the server answers. It does not show that a screen works.
- The rule in `agents/qa-specialist.md` and `skills/shared/interaction-patterns/SKILL.md` applies: a browser that does not open counts as no browser, so the scenarios are `not verified`.
- To verify screens under the Codex sandbox, start Chromium outside the sandbox and connect to it. Save screenshots as evidence.

## References
- `agents/qa-specialist.md` (browser rule)
- `skills/shared/interaction-patterns/SKILL.md` (browser rule)
