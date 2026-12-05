# ADR-0076: Old core versions are collected after update and by the desktop app

**Date:** 2026-11-29  
**Status:** Accepted  
**Deciders:** dev-team-agents maintainers  
**Relates to:** [ADR-0007](0007-global-core-and-data-store-replacing-per-project-vendored-install.md), [ADR-0014](0014-store-schemas-as-the-normative-write-gate-and-the-json-contract-deprecation-policy.md), [ADR-0015](0015-the-desktop-app-s-stack-and-its-operating-rules-as-a-cli-client.md)  
**Applies to:** `scripts/lib/devteam/versions.py`, `scripts/lib/devteam/update.py`, `scripts/lib/devteam/registry.py`, `scripts/lib/devteam/cli.py`, `app/src/main/storeGc.ts`, `app/src/main/index.ts`, `app/src/cli/operations.ts`

## Context

Every `devteam update` writes a new version under `core/versions/` and leaves the old one in
place. `devteam store gc --apply` removes the versions nothing uses, but only when someone runs
it, and almost nobody does. A Windows install measured at about 574 MB carried several old cores
(4 to 20 MB each) beside the Electron runtime and the quarantine.

Two problems stood in the way of running `gc` without asking:

- **Its keep-set was too small to run unattended.** It kept the `current` version and every
  pinned version. A bound project links into `core/versions/<version>/` by absolute path, and
  `sync --all` re-points an unpinned project only when its sync succeeds. A project whose sync
  failed (an unmounted volume, a permission change, a conflict) still links into the old
  version, and a `gc` right after the update deleted it, breaking that project.
- **Nobody runs it at the right time.** A version becomes garbage when `update` or `store use`
  moves `current` past it, or when a pin is released.

## Decision

1. **`gc` keeps every version a checkout still links to, and the versions kept on purpose.**
   The keep-set is:
   - `current`, and every installed version newer than `current` (installed but not
     activated yet: `update --no-activate`, or a staged `store install`);
   - every pin;
   - every checkout's last-synced version: the registry entry's `last_synced_version` for
     the main checkout, and a new per-worktree map, `worktree_versions` (`{path: version}`),
     written by `registry.add_worktree`. A worktree no longer overwrites the main
     checkout's `last_synced_version`. The map is an additive registry key under ADR-0014;
   - the newest installed version older than `current`, so `devteam store use <previous>`
     stays available as a rollback. It is chosen by version number, not by what was active
     before: after rolling back from a bad build, that build is collected once nothing
     links to it.

   Note (2026-12-05, ADR-0092): a standalone tool's run folder is bound without a registry entry,
   so its version is in none of these lists. A run still in progress survives one update (its
   version becomes the rollback) and loses its provider links after two; see ADR-0092 § Consequences.

   The keep-set is still computed inside the registry and core locks. A removed version
   is first renamed out of the listing (`.<version>.removing`) and then deleted, and it
   is reported in `removed` only when the rename succeeded. A tree that cannot be moved,
   such as one with a file held open on Windows, stays installed and listed. A leftover
   `.removing` directory is finished by the next run.
2. **`devteam update` runs `gc --apply` after its sync.** `--no-gc` turns it off. The
   `--json` result gains `gc`: `{"removed": [...], "kept": [...], "error": null}`, or
   `null` with `--no-gc`. This is an additive change under ADR-0014. A `gc` failure fills
   `error`, and the update, which has already installed and synced, still succeeds.
3. **The desktop app runs `store gc --apply` in the background.** It runs once a few minutes
   after the app starts and then at most once every 24 hours while the app stays open in the
   tray. The time of the last attempt that reached the CLI is kept in its own file,
   `store-gc.json`, in the app's user-data directory. The app does not start a run while a
   workflow is running. That check happens before the run starts, and it is enough only
   because a workflow session reads the project's bound core, which the keep-set protects.
   A change to which core a workflow reads must keep that true. The run goes through the
   same schema declaration as every other write, so a store newer than the app refuses it
   with exit 4. A failure is logged and never shown. This widens the app's gated commands
   by one leaf, `store gc`, recorded as an amendment to ADR-0015.

**Core versions are outside the No-Destruction Rule.** That rule protects user state and
project content, which is moved to the quarantine and never deleted. A core version is
framework content that `devteam update` can rebuild (ADR-0007), so `gc` deletes it.

The quarantine is not part of this decision. It holds user content moved aside by `bind`,
`upgrade` and `migrate`, and the No-Destruction Rule governs it. A retention rule for it needs
its own ADR.

## Consequences

### Positive

- Old cores stop piling up for every user, whether they use the CLI, the app, or both.
- A project whose sync failed keeps working after an update, with or without the automatic run.

### Negative

- One previous version stays on disk after every update (4 to 20 MB).
- The app can now delete store content without a click. The keep-set in point 1 is the guard;
  the app decides nothing about which versions go.

### Neutral

- A version that `store install` placed and nothing activated stays as long as it is newer
  than `current`. Once `current` passes it, it is collected like any other.
- A `bind --pin <old>` resolves its version before it takes the registry lock, so a run of
  `gc` in that window can remove the version the pin is about to record. The window is
  short, but when it is hit the project links into a missing version until that version is
  reinstalled. Holding the registry lock across `bind`'s resolve-to-record is left open.

## Alternatives Considered

| Alternative | Why not |
|-------------|---------|
| Only an OS-scheduled task (Task Scheduler, cron) | Every user would have to set it up, and it would run with the same too-small keep-set |
| Only the app | Users of the CLI alone would never be cleaned up |
| Keep every version a registry entry ever synced | Stale entries of deleted projects would hold versions forever; `last_synced_version` holds only the latest one per project |
