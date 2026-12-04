# Preview the sign-in screen without signing out

**Origin:** Visual check of the sign-in and blocked account screens in the desktop app | 2026-12-03
**Tags:** DEVTEAM_CLI_PATH, auth status, auth check, signed_in, entitled, sign-in screen, blocked screen, stub CLI, could not be checked, electron

> To see the sign-in or blocked screens without signing the real account out, point `DEVTEAM_CLI_PATH` at a stub that reports `signed_in: false` for read calls; never use the stub for account writes.

---

## What it is

The desktop app reads the account state from the CLI's `auth status` and `auth check` output. A stub CLI can answer those two reads with a signed-out state while the real account stays signed in.

## How it works

1. The stub answers `auth status` and `auth check` by running the real CLI and rewriting its JSON to `signed_in: false, entitled: false, account: null`.
2. The stub refuses every other `auth …` call with an error JSON, so no sign-in, sign-out or account write reaches the real store.
3. Every other command is forwarded to the real CLI unchanged.
4. Start the app with `DEVTEAM_CLI_PATH` set to the stub.

## Gotchas

- `exec real | python …` inside a bash script does not replace the shell, because a pipeline runs in a subshell. The script keeps going, and the stub prints a second JSON document. Each branch that prints must end with `exit 0`.
- A second JSON document makes the app show "could not be checked", which looks like a real auth failure.
- The stub is for viewing screens only. Do not route account writes through it.

## References

- `DEVTEAM_CLI_PATH` (desktop app CLI location override)
- `CLAUDE-md/cli.md` § Account
