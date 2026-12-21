# Many empty machine record sets are leftovers from 2.55.x, not a live problem

**Origin:** Windows user report: `devteam doctor` listed a dozen machine record sets, most empty | 2026-12-21
**Tags:** Windows, machine record, machine-id, previous, doctor, recoverable, empty record set, COMPUTERNAME, gethostname, 2.55.x

> An empty `data/machines/<id>/` set is usually an old identity, not a second machine. Count what it can give back before treating it as a warning.

---

## What it is

Before 2.56.0 the CLI recorded the host name differently in the desktop app (`gethostname()`) and in a terminal or hook (`%COMPUTERNAME%`). Each switch re-issued the machine id, so each switch created a new `data/machines/<id>/` subtree (ADR-0098). Most of those subtrees hold nothing: no project, no session, or only a session the machine has since replaced.

The fix in 2.56.0 stopped the re-issue. It did not remove the sets already created, and it did not record a `previous` history for the older ones, so `doctor` can label only the sets listed in `machine-id`'s `previous` list.

## How it works now

- `doctor` reads each other set and classifies it: `projects` (has a project, or its registry cannot be read), `session-only`, or `empty`.
- It warns only when a set can give something back: a registry entry that `devteam machine merge` would copy, or a session while this machine has none. An unreadable registry only means no project can be proved recoverable; the session rule still applies to that set.
- Every other set is counted on the OK line. Nothing in the store is deleted, moved or archived by any of this.

## Gotchas

- Do not infer that a set predates 2.56 from its name or its age alone. Compare the creation times of the sets with the first CLI version on that machine before saying so to a user.
- An unreadable registry is not an empty one. The set is reported as `projects` with `recoverable_projects: null`, and a session in it still warns when this machine has none.
- A large number of OK-line sets is expected after a 2.55.x period. Only a WARN means something on this machine can be recovered.
- Leave the sets in place. `adopt` and `merge` are explicit user choices (ADR-0098); removing a set destroys the only record that the old identity existed.

## References

- `docs/development/adrs/0098-machine-identity-matches-this-host-by-alias-case-insensitively.md`, including the 2026-12-21 amendment
- `scripts/lib/devteam/doctor.py` (`check_machine`), `scripts/lib/devteam/machine.py` (`describe_subtree`)
