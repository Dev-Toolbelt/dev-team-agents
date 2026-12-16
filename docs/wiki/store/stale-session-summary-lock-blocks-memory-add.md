# A Stale Session-Summary Lock Blocks `devteam memory add`

**Origin:** session-summary write during the github-issues-workflow branch work | 2026-12-16
**Tags:** store, session summary, lock, devteam memory add, machine-local, .session-summary.lock

> Read this first: a zero-byte lock file with no live holder can block every `devteam memory add`. Do not delete the lock. Confirm nothing holds it, then let the owner decide.

---

## Symptom

- `devteam memory add` times out while waiting for `.session-summary.lock`.
- The lock sits in the machine-local store:
  `~/Library/Application Support/dev-team-agents/data/machines/<machine>/projects/<project>/.session-summary.lock`
- The lock file is 0 bytes and carries an old timestamp (weeks earlier).
- `lsof` on the lock path shows no process.

## Cause

A previous write process stopped while it held the lock and never removed the file. The lock has no
owner record and no expiry, so the next writer waits on it indefinitely.

## Fix or Workaround

1. Confirm no process holds the lock: `lsof <path-to-lock>` must print nothing.
2. Write the session-summary entry by hand, using the fallback path in
   `skills/shared/project-context/references/session-summary-write-rules.md`.
3. Leave the lock in place. The project owner decides whether to remove it, after checking step 1 again.

Do not delete the lock from an agent session. A live writer may appear between the check and the delete.

## References

- `skills/shared/project-context/references/session-summary-write-rules.md` (fallback write path)
- `CLAUDE-md/agent-memory.md` (Session Summary Rule)
