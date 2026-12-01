# A Stop Hook's Touched Set Is the Whole Checkout

**Origin:** Session-scoped ADR scope warning, fix/session-scoped-adr-warning | 2026-12-01
**Tags:** touched paths, session-touched, git status, shared checkout, parallel sessions, ADR scope check, 03h-adr-scope-check, warn-once signature, blamed files

> `git status` and today's commits describe the whole checkout. A Stop sub-script that derives "what this session touched" from them blames a session for another session's files, and its warning changes whenever the other session edits. Record each session's own edits and subtract the others' before warning.

---

## What it is

`scripts/hooks/stop/03h-adr-scope-check.sh` warns when a session touched a path an Accepted ADR governs (ADR-0039). Its input, `devteam_compute_touched_paths`, reads the checkout's git state. In a checkout shared by two sessions, each session sees the other's dirty files and is told to re-read ADRs it never affected.

## How it works

1. `scripts/hooks/post-tool-use/05-session-touched.sh` appends each edit's target to a per-session record in `.session-touched/` under the machine-local state dir. A linked worktree's record is named `<session>@<tree>`.
2. The Stop sub-script reads this session's record with `devteam_session_touched_read`.
3. It reads the union of every other session's record with `devteam_session_touched_others`.
4. It removes from the checkout-wide set only the paths that appear in the others' records and not in its own.
5. A path nobody recorded (a shell edit, a capped record) stays in the set, so the warning still fires for it.

## Gotchas

- **Dirty files are not authorship.** `git status` cannot say which session wrote a file. Do not treat the checkout-wide set as this session's work.
- **The warning signature moves with the other session.** The warn-once signature is built from the touched set. When the other session edits, the signature changes and the warning repeats. Subtracting the other sessions' paths keeps the signature stable. See `hooks/a-warn-once-marker-is-shared-by-every-linked-worktree.md` for the marker side.
- **Subtraction only removes recorded paths.** A file the other session edited through a shell command is never recorded, so it stays in the set and can still be blamed. This is deliberate: an unknown path is kept, not dropped.
- **Records are per tree.** A path edited in one linked worktree means nothing in another. Do not share one record across trees.
- **Commits do not separate sessions.** The `git log` of today is also checkout-wide, so commits by another session look like this session's work.

## References

- `scripts/hooks/lib/session-touched.sh` (record, read, others, prune)
- `scripts/hooks/post-tool-use/05-session-touched.sh`, `scripts/hooks/stop/03h-adr-scope-check.sh`
- `tests/test_session_touched.py`
- `docs/development/adrs/0039-adrs-declare-the-paths-they-govern-and-a-stop-hook-names-them-when-those-paths-change.md`
- `docs/wiki/git/dirty-tree-preflight-sweeps-other-sessions.md` (the commit-side version of the same sharing problem)
