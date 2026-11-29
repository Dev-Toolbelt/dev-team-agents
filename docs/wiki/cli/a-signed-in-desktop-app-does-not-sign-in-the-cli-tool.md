# A signed-in desktop app does not sign in the CLI tool

**Origin:** Workflow run from the desktop app's "New project > Static site" failed at its first agent step | 2026-11-29
**Tags:** claude auth status, loggedIn, provider-auth, workflow preflight, signin, headless-run.json, desktop app sign-in, DEFAULT_TIMEOUT_MS

> A headless workflow session runs the `claude` command, which has its own sign-in; being signed in to the Claude desktop app does not count.

---

## What it is

A workflow run starts the provider's command-line tool without a terminal. That tool keeps its own sign-in. The desktop app's sign-in is separate, so a run can create a GitHub repository and then fail at its first agent step with "the tool is not signed in".

## How it works

1. `devteam workflow preflight` runs a `provider-auth` check.
2. The check asks the tool's own status command, declared per provider in `scripts/lib/devteam/headless-run.json` under `signin`.
3. `signin()` in `scripts/lib/devteam/headless.py` reads the answer. For Claude Code the status command is `claude auth status`, read as the `loggedIn` key of its JSON output.
4. A yes passes. A no fails the check and carries the `login` command (`claude auth login`) with numbered steps to sign in. An answer that cannot be read passes with a note.

```json
"signin": {
  "status": ["claude", "auth", "status"],
  "signed_in": {"json": "loggedIn"},
  "login": "claude auth login",
  "env": ["ANTHROPIC_API_KEY", "..."]
}
```

## Gotchas

- A JSON answer without the expected key is "could not tell", not "not signed in". Only a real boolean counts. An error object or a later output shape must not block a run.
- The status command has a 6 s timeout (`SIGNIN_TIMEOUT_SECONDS`). The app gives a whole preflight read 20 s (`DEFAULT_TIMEOUT_MS` in `app/src/cli/invoke.ts`). A slow tool must not turn "passes with a note" into a failed preflight, so keep the timeout well under that budget.
- The status command runs from the home directory, by absolute path. It must not run from the CLI's working directory: that may be the project folder, with its own tool configuration, or a binary planted on a relative `PATH` entry.

## References

- `scripts/lib/devteam/headless.py` (`signin`, `_ask_status`)
- `scripts/lib/devteam/headless-run.json` (`signin` block per provider)
- `app/src/cli/invoke.ts` (`DEFAULT_TIMEOUT_MS`)
