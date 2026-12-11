# ADR-0098: Machine identity matches this host by alias, case-insensitively

**Date:** 2026-12-11
**Status:** Accepted
**Deciders:** Repository owner, software-architect
**Amends:** [ADR-0013](0013-portable-and-machine-local-split-of-the-data-store.md) — the host check behind `machine-id` and its "One store, two machines, one identity" risk row
**Applies to:** `scripts/lib/devteam/paths.py`, `scripts/lib/devteam/machine.py`, `scripts/lib/devteam/doctor.py`, `app/src/cli/invoke.ts`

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
   it points at `adopt`. Both `--json` additions are additive (ADR-0014).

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
  never deletes anything, so a wrong choice can be undone by adopting again.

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
| Merge the orphaned subtrees into the current one | Out of scope and destructive in effect. Two registries holding the same project would need conflict rules, and the No-Destruction Rule forbids moving records the user did not ask to move |
