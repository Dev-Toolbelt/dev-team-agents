# ADR-0098: Machine identity matches this host by alias, case-insensitively

**Date:** 2026-12-11
**Status:** Accepted
**Deciders:** Repository owner, software-architect
**Amends:** [ADR-0013](0013-portable-and-machine-local-split-of-the-data-store.md) — the host check behind `machine-id` and its "One store, two machines, one identity" risk row
**Amended:** 2026-12-16 — `devteam machine merge` as a second recovery (see § Amendment); 2026-12-21 — quieter `doctor` finding, `DEVTEAM_HOSTNAME` passed to every child environment, unknown host keeps the id (see § Amendment 2026-12-21)
**Applies to:** `scripts/lib/devteam/paths.py`, `scripts/lib/devteam/machine.py`, `scripts/lib/devteam/doctor.py`, `scripts/lib/devteam/headless.py`, `scripts/lib/devteam/providers.py`, `app/src/cli/invoke.ts`, `app/src/main/trustedUpdateProcess.ts`

## Context

ADR-0013 records the host that created `machine-id` (`created_on`) and re-issues the id when the
current host does not match, so that a roaming profile or a cloned image does not give two machines
one identity. The comparison was an exact string match against `machine_host()`, which read
`DEVTEAM_HOSTNAME`, then `COMPUTERNAME`, then `HOSTNAME`, and only then `socket.gethostname()`.

At 2.55.2 that check broke on single Windows machines. The desktop app runs the CLI with an
environment allowlist (`PASS_THROUGH_ENV` in `app/src/cli/invoke.ts`, ADR-0011) that does not carry
`COMPUTERNAME`. From the app the CLI therefore recorded `socket.gethostname()`: the DNS host name,
original case, not truncated. A terminal, or a hook started by any provider, recorded `%COMPUTERNAME%`:
the NetBIOS name, upper case, cut to 15 characters. On a PC named `Joao-PC` the two sides read
`Joao-PC` and `JOAO-PC`. Every switch between them re-issued the id and moved every machine-local
record out of reach: the project registry, `account-session.json`, `entitlement.json` and the DPAPI
refresh token. Since 2.55.0, `auth status` takes the store lock when a refresh is due, so opening the
app was enough to trigger it. The user saw an empty project list and was signed out. Nothing was
deleted, and no supported way back existed. The test fixture pins `DEVTEAM_HOSTNAME`, so CI never
ran the real path.

## Decision

1. **The recorded host is compared against this machine's alias set, casefolded.** The set is
   `socket.gethostname()`, its short form before the first dot, that short form cut to 15
   characters (the NetBIOS form), `COMPUTERNAME` and `HOSTNAME`, each when present. A match under a
   different spelling keeps the recorded id and does not rewrite the record, so two callers cannot
   flip it back and forth.
2. **`DEVTEAM_HOSTNAME`, when set, is the only alias.** It stays the explicit override, and the app
   now passes it through, so a terminal and the app see the same value.
3. **`created_on` no longer depends on the environment.** New records store `DEVTEAM_HOSTNAME` or
   `socket.gethostname()`, never `COMPUTERNAME` or `HOSTNAME`.
4. **A re-issue keeps a `previous` list** of `{id, host, replaced_at}` in `machine-id`. The field is
   additive. It lets `doctor` say which inert subtree was an earlier identity of this machine.
5. **`devteam machine adopt <id>` is the supported recovery.** It repoints `machine-id` at an
   existing `machines/<id>/` subtree, under the store lock and with an atomic write. It refuses an id
   that is not a lowercase UUID or has no subtree, and it deletes, moves or rewrites nothing under
   `machines/` (No-Destruction Rule). It is exempt from the account gate, because a signed-out user
   whose gate reads the wrong subtree is the case it exists for. `doctor` reports, for each other
   subtree, its project count, whether it holds a session and whether it is an earlier identity, and
   it points at `adopt`. Both `--json` additions are additive (ADR-0014). The amendment of
   2026-12-16 adds `merge` as a second recovery.

## Consequences

### Positive
- One Windows machine keeps one id whichever process asks, with or without `COMPUTERNAME`.
- A store that was already split by 2.55.x has a supported way back that does not touch any record.
- `doctor` shows which subtree holds the projects and the session, so nobody has to inspect
  `registry.json` by hand.

### Negative
- The match is looser. Two hosts whose names differ only in case, or share a 15-character prefix,
  now share an identity where they did not before. ADR-0013 already accepts the same-name case for
  cloned images. This widens it slightly.
- `adopt` relies on the user choosing the right subtree. `doctor` gives the facts, and the command
  never deletes anything, so a wrong choice can be undone by adopting again. `merge`, added by the
  amendment of 2026-12-16, has its own undo, described there.

### Neutral
- A store already re-issued under 2.55.x stays on its current id after the upgrade. Only `adopt`
  moves it back. Automatic adoption was not chosen; see the alternatives.
- macOS is unaffected in practice, because no shell exports `COMPUTERNAME`. Linux shells that export
  `HOSTNAME` as an FQDN or a short name are covered by the same alias set.

## Alternatives Considered

| Alternative | Why rejected |
|-------------|-------------|
| Add only `COMPUTERNAME` to the app's allowlist | It fixes this caller and no other. Any process that starts the CLI with a reduced environment (an installer env, a provider's hook runner) reintroduces the mismatch, and stores that are already split get no way back |
| Derive the id from an OS machine identifier (`MachineGuid`, `IOPlatformUUID`, `/etc/machine-id`) | Rejected in ADR-0013 on cost and coverage. Nothing here changes that reasoning |
| Adopt an earlier subtree automatically when one exists | On a store shared by a roaming profile, the other subtree may belong to another machine. Choosing which records belong to this machine is the user's decision, so `adopt` is explicit |
| Merge the orphaned subtrees into the current one | Rejected for the first fix: out of scope, and moving records the user did not ask to move breaks the No-Destruction Rule. The amendment of 2026-12-16 adds a copy-only `merge` that the user runs, with conflict rules; moving records stays rejected |

## Amendment (2026-12-16) — `devteam machine merge` as a second recovery

Decision 5 named `adopt` as the only recovery. `adopt` picks one subtree, so when a split store
holds some projects under each id, the user had to give up one set. `devteam machine merge <id>`
(`scripts/lib/devteam/machine.py`) is a second recovery for that case. It brings another subtree's
projects into this machine's subtree under these rules:

- **Copy only.** It copies registry entries and `projects/<id>/` folders that this machine's subtree
  lacks. It never moves, deletes or overwrites anything, in either subtree, and the source subtree
  is left as it was (No-Destruction Rule). A folder is copied into a staging sibling and renamed into
  place, so it appears whole or not at all.
- **Dry run by default, run only by the user.** Without `--apply` it reads, takes no lock and mints
  no machine id, and it prints what it would copy and what it would skip. Like `adopt`, it is never
  run automatically: on a store shared by a roaming profile, which records belong to this machine
  stays the user's decision.
- **An entry is taken only when it proves itself.** A registry entry is copied only when its key is
  a project UUID, its `mode` is a valid bind mode, its project path exists on this machine and that
  checkout carries the same project id. Any other case is a conflict and is skipped: the key is not
  a UUID, the `mode` is unknown, the id or the path is already registered here, the entry has no
  usable path, the path is missing, or the checkout carries another id. A recorded worktree that is
  not a linked worktree of the entry's repository is dropped from the copied entry and listed as a
  conflict.
- **A folder follows its entry.** A folder whose name is not a project UUID, or that already exists
  in this machine's subtree, is a conflict. So is a folder whose entry was not copied, with two
  exceptions that are copied: the id is already registered here at the same path, or neither
  subtree has a registry entry for the id. Every conflict is listed with its reason in the output
  and in `--json` (additive, ADR-0014).
- **A failed copy is a problem.** A folder that cannot be copied takes its own registry entry with
  it and the other projects are still copied. The failure is listed as a conflict and in `problems`
  (additive, ADR-0014), and the command exits 1 with `ok: false`.
- **Not copied: credential values, QA sessions and the audit log.** Credential values never leave
  the machine that set them (ADR-0010), and a copy into another identity's subtree would break that
  on a store shared between machines. QA sessions and the audit log record what happened on the
  source identity, so a copy would attribute that history to this one.
- **Undo.** `merge --apply --json` lists every registry entry and folder it copied. Removing those
  entries from this machine's `registry.json` and those `projects/<id>/` folders from its subtree
  restores the state before the merge. Because the source subtree is untouched, `adopt <id>` back to
  it is also available.

This amends the Consequences: a wrong `adopt` can still be undone by adopting again, and a wrong
`merge` is undone by removing the copies it lists.

## Amendment (2026-12-21) — quieter `doctor`, and the host override reaches every caller

Three changes, found on a Windows machine that had accumulated many empty record sets. Only the
`doctor` rule, the `subtrees[]` shape, the `DEVTEAM_HOSTNAME` pass-through and the handling of an
unknown host are changed by this amendment. Decisions 2 to 5 stand. Decision 1 is narrowed by the
unknown-host rule below: a record written when the host lookup failed is never judged by the alias set.

### `doctor` warns only when another set can give something back

- A record set other than this machine's is reported as a **WARN** only when it holds something
  this machine could recover:
  - **merge's entry proof:** it has at least one registry entry that `merge` would copy (the same
    checks as `merge`, without the git worktree probe), or
  - **a session:** it holds a signed-in session and the current set holds none.
- Every other set is reported on the **OK** line, counted by kind, and does not warn. Those are
  sets with no recoverable project and no session this machine lacks: empty sets, and session-only
  sets when this machine already has a session. A set on the OK line that still holds a session
  gets a hint that names it and points at `adopt`.
- An unreadable registry only means that no project can be proved recoverable. The session rule
  still applies to that set: it warns when it holds a session and the current set has none.
- A network (UNC) path recorded in another set is not probed by `doctor`, and it is not counted as
  recoverable. `merge` still checks it.
- A finding carries only its own sets. The WARN lists the recoverable sets and the OK line lists
  the rest, so no set appears in both.
- The WARN text names `adopt` for a set and `merge` for one that holds recoverable projects.
  Nothing is deleted or moved, as before.

### `subtrees[]` gains two additive fields (ADR-0014)

- `kind`: `projects` when the registry holds at least one project **or cannot be read**, which is
  never reported as empty; `session-only` when it has no project and a session file; `empty`
  otherwise.
- `recoverable_projects`: the number of registry entries `merge` would copy from that set, or
  `null` when that set's registry cannot be read, or when this machine's cannot be read and the
  set has entries. Only this count is computed, with no worktree probe,
  so it is an upper bound on what `merge --apply` copies. Network (UNC) paths in other sets are not
  probed, so they add nothing to the count.

### `DEVTEAM_HOSTNAME` reaches every environment that judges the machine id

- The variable is now passed to the headless workflow child (`scripts/lib/devteam/headless.py`),
  to the installer environment (`scripts/lib/devteam/providers.py`) and to the desktop app's
  updater process (`app/src/main/trustedUpdateProcess.ts`).
- Without it, a child process judged the machine id by a different name than the terminal that set
  the override, and re-issued the id. This is the same failure as the 2.55.x split, reached through
  a different caller.

### An unknown host keeps the id and its history

- When the OS host lookup fails, `machine_host()` answers `unknown`. That value is never evidence
  that a record came from another host.
- This machine's host name is never taken for a failed lookup, even when it is literally `unknown`.
  A recorded `unknown` cannot be told apart from a failed lookup and always keeps its id. A re-issue by a later
  call keeps the `previous` list. The check is not cached, so a later call in the same process
  can still judge a record once the lookup works.

### Consequences

- Stores with many empty sets from 2.55.x no longer produce a WARN on every bind. They stay on
  disk, untouched, and are described in `docs/wiki/windows/many-empty-machine-record-sets-are-leftovers.md`.
- A new `subtrees[]` consumer must treat `recoverable_projects` as nullable.
