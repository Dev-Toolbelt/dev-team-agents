# ADR-0072: `upgrade` merges a project's memory into a store that already holds some

**Date:** 2026-11-27  
**Status:** Accepted  
**Deciders:** dev-team-agents maintainers  
**Related:** [ADR-0012](0012-project-layout-version-and-a-consented-structure-upgrade.md) (this narrows its "a populated destination aborts"), [ADR-0013](0013-portable-and-machine-local-split-of-the-data-store.md) (which side of the store a record lands on), [ADR-0071](0071-the-v2-installer-never-runs-in-a-bound-project-and-hook-auto-update-is-notify-only-there.md) (the incident whose recovery needed this)  
**Applies to:** `scripts/lib/devteam/upgrade.py`, `scripts/lib/devteam/project.py`, `scripts/lib/devteam/migrate.py`

## Context

ADR-0012 made `devteam upgrade` refuse whenever the destination already held a file of the same name.
That was right for the case it had in mind: a project going from layout 1 to layout 2 for the first
time, where a populated destination means something is wrong.

ADR-0071 produced a second case. A project bound on layout 2 had its `project.json` deleted by the v2
installer and a v2 `user-data/` created beside the wreck. Its sessions kept working and wrote their
memory there. The documented recovery, `devteam migrate --apply`, did two things badly:

- It rebuilt `project.json` from the registered id alone. The registry records nothing else about that
  file, so `docs_layout` and every `context_paths` entry past the default were dropped. A `gated`
  project came back resolving its documents through the `development` layout.
- It left the project on layout 1, correctly, since the memory was in the project. `upgrade` then found
  the store still holding everything written before the incident and refused, with a hint to move or
  remove the files by hand.

Both sides held real work. The store had the session summary of the setup; the project had the entries
written since. Every project the installer had replaced was in this state or one command away from it.

## Decision

1. **A restored `project.json` starts from the committed copy.** When the file is absent and the
   registry knows the path, `project.ensure` reads `HEAD:.dev-team-agents/project.json`. It is used only
   when it validates and its `project_id` equals the registered one; a fork or a copied tree carries
   someone else's identity. `bind` and `migrate` share this path. Without a usable copy the file is
   rebuilt from the id as before, and both commands say that `docs_layout` and extra `context_paths`
   were not recovered.
2. **The layout is never taken from the commit.** It follows where the memory is now: layout 1 when
   `.dev-team-agents/user-data/` exists, the current layout otherwise. `migrate` still moves no memory.
3. **`upgrade` merges the records it has a rule for.** A file both sides hold is handled by name:

   | Record | Rule |
   |--------|------|
   | Same bytes on both sides | Nothing is written |
   | `session-summary.md` | Entries of both sides, the project's first, an entry both hold kept once |
   | `*.jsonl` | The store's lines, then the project's lines the store lacks |
   | `state.json`, `notifications-seen.json`, `command-usage.json` | Key union at every depth; the project's value wins a leaf |
   | A dot-prefixed file name, outside any dot directory | The project's copy replaces the store's |
   | `task-board/<session>.json` (directly under the memory root's `task-board/`, matched case-insensitively; both sides JSON objects with a finite numeric `updated_at`; `last_seen_at` optional, read as 0 when missing, and a finite number when present) | The later `updated_at` wins; on equal `updated_at` the later `last_seen_at` wins; when both are equal the project's copy wins. Any side that is not usable (not an object, `updated_at` missing or not finite, `last_seen_at` present but not finite) refuses. See Amendment 2026-12-03 |
   | `telemetry-queue.json` (only at the memory root) | The project's copy replaces the store's, but only when it has the queue's shape: a JSON object whose `events` is a list of at most 100 objects and whose `last_flush`, if present, is a finite number. Otherwise the upgrade refuses. Only unsent anonymous events on the store side can be lost; the anonymous ID lives in `state.json`, which is merged key by key |
   | Anything else | Refused, as under ADR-0012 |

4. **The project's copy is the live one.** A layout-1 project reads and writes its memory only through
   the `state-dir` and `memory-dir` pointers, which name the in-project directory, so whatever the store
   holds for those records was written before the project left layout 2. Every rule above resolves a
   tie in the project's favour for that reason, except the task-board rule, which orders records by their
   own timestamps first (see Amendment 2026-12-03 for task-board records). `audit.log` is the exception that proves the limit: it
   is appended in the store on every layout, with no lock, so it has no rule and refuses. The premise
   fails in two cases. A linked worktree was upgraded first, so the store holds what that worktree
   wrote live. Or the store was imported from a machine where the project stayed on layout 2 and
   kept writing. In both, the merge still resolves ties in the checkout's favour, and the other
   side's values survive in the quarantine copy of decision 5.
5. **Both originals survive.** Before a store file is rewritten, its previous bytes are copied to
   `data/quarantine/<date>/<project_id>/pre-upgrade-store-memory/`. The project's directory goes to
   quarantine whole, as it always did. Every merge is computed before the first write, a store file is
   compared with what the merge read right before it is replaced, and a merged file is verified by
   sha256 against the merge that was computed. The copy phase runs under a per-project store lock, which
   keeps a second upgrade out and nothing else.
6. **The key-union list is closed.** `preferences.json` holds the user's decisions, consent keys
   included, and `entitlement.json` is a signed token. Joining either key by key would produce a
   document neither side wrote, so a JSON file outside the list refuses like any unknown name. So does
   a session summary that is not in the dated-entry format, a key record that is not a JSON object, a
   file under a dot directory, a file over 8 MiB on either side, and a link or a directory where the
   destination file should be.
7. **A checkout with no claim on the id is refused whole.** `upgrade` reads the `project_id` from
   the project, and a fork or a second clone carries the same committed id. `bind` refuses that copy
   while the bound directory exists (its preflight, and `registry.upsert` under the lock). `upgrade`
   never asked: it copied the fork's files into the original's memory whenever no name collided, and
   wrote the fork pointers into that store. Merging would have widened that to the files both sides
   hold. The checkout's role is now decided before the inventory, on the preview as well as on
   `--apply`:

   | Checkout | Outcome |
   |----------|---------|
   | The path the registry binds | Upgraded, with merging |
   | A linked worktree of the bound checkout | Copied as before, never merged |
   | Any other checkout while the bound path exists | `bind`'s own error: exit 4, `details: {project_id, bound_path, new_path}`, hint `--reassign-identity` |
   | No live path holds the id, and the store knows it: a registry entry whose directory is gone, or files under the id | Exit 2, `details.reason: "not-bound"`, hint `devteam bind` |
   | No live path holds the id, and the store has never seen it | Copied as before; there is nothing to merge with |

   The fourth row covers a project that was moved or unbound, a volume that is away, and a store
   imported from another machine. `bind` accepts such a checkout as the project, a fork included,
   but it re-points the registry, and the original checkout meets that record the next time it
   binds or upgrades. A copy made by `upgrade` alone left no record: the original came back, was
   still the bound path, and merged the fork's entries into its own summary without a word.

   For a worktree the plan says `bound_here: false`, and every file both sides hold with
   different content is a collision. A worktree is not merged because decision 4 does not hold for
   it: its files and the main checkout's were both written live.

   Nothing the checkout says about itself decides its row. The bound path comes from the registry,
   which is machine-local, and is compared as a directory, so a path typed in another letter case on
   a case-insensitive volume is still the bound path. A worktree needs both sides to agree: the
   bound checkout's git lists the path, and the checkout resolves to that same git directory. The
   first alone is forgeable from inside the checkout with a `.git` gitfile; the second alone is
   stale, since a listed path outlives its worktree until someone prunes it. The registry's
   `worktrees` list is not consulted, so a worktree `bind` never recorded is still a worktree.
   This test is stricter than `bind`'s, which accepts a worktree on the matching git directory
   alone: a checkout `bind` recorded that way is refused here.
8. **Consent is unchanged.** The preview names every merged file and its rule, and nothing is written
   without `--apply`. There is no separate flag.
9. **`migrate` quarantines what the release archive carried by mistake.** The nested
   `.dev-team-agents/.dev-team-agents/` and the `.gitattributes`, `.gitleaks.toml` and
   `.gitleaksignore` beside it (ADR-0071 decision 5) leave with the v2 tree. Found without a vendored
   tree they stay `unrecognised`: a name alone does not make a project a v2 install.

`--json` gains `merges` and `bound_here` on the plan and `merged`, `merged_backup` on the report.
`collisions` keeps its shape and now lists only what blocks the upgrade. This is not a contract bump
under ADR-0014 § 2: what a client relies on is unchanged, a non-empty `collisions` still means
`--apply` refuses with exit 4 and an empty one still means it proceeds. The files that left the list
are the ones the command no longer refuses on. The changelog records it under `### JSON contract`.

Decision 7 moves two exit codes, on the preview as well as on `--apply`, both for an upgrade that
used to complete at exit 0 when no file collided. From a second checkout of a project whose bound
path exists it now exits 4, the outcome `bind` already refused. From a checkout no live path binds,
for an id the store already holds, it now exits 2. In both the command wrote a checkout's memory
into a store that held a project's, with nothing on the machine saying the checkout was that
project. That is a wrong answer at exit 0, so ADR-0014's carve-out for corrected exit codes is
applied: the changelog names the command and the codes, and the contract version does not move.
The second case is the weaker reading, since for a moved project the old exit 0 did no harm. The
maintainers took it knowingly (2026-11-28): the outcome is rare, and a client already handles
`not-bound` from the same command.

## Consequences

### Positive
- The recovery from ADR-0071 ends on layout 2 with one memory, through the two commands the wiki
  already names.
- A `gated` project keeps its docs layout across a lost `project.json`.
- The refusal that remains is for files nobody can merge mechanically, which is where a person is needed.

### Negative
- `upgrade` now writes into files the store already had. A wrong rule would damage memory that the old
  refusal left alone. The quarantine copy is the recovery, and nothing empties quarantine.
- The rules are a list to maintain. A new store record that can exist on both sides refuses until
  someone decides how it merges.
- A project whose `project.json` was never committed still loses `docs_layout` on a restore.
- `command-usage.json` holds running totals, and the key union keeps the project's count for a command
  both sides counted. The store's earlier count is in the quarantine copy and nowhere else.
- A linked worktree whose memory collides with the main checkout's cannot be upgraded from the
  worktree. The hint names the main checkout, and the worktree's `user-data/` stays where it is until
  someone carries its content over by hand.
- A project the store knows and no live path holds has to be bound before it is upgraded: after a
  move, an unbind, a lost registry or a store import. It used to upgrade without that step when no
  file collided.
- A fork can still take the id through `devteam bind` while the original's directory is away. That
  was true before this decision, and the re-pointed registry entry is what the original then sees.
- `bind` and `upgrade` tell a worktree from a fork with different tests. `bind` keeps the weaker
  one, and aligning it is a provider-facing change this decision does not make.

### Neutral
- `collisions` means "blocks the upgrade" instead of "exists at the destination". The desktop app shows
  it in red only when it is non-empty, and reads the merges from `actions`.
- The session summary's trailing blank lines are normalised when two files are joined.

## Alternatives Considered

| Alternative | Why rejected |
|-------------|-------------|
| Keep the refusal and document a manual merge | Every project the installer replaced needs it, and the files include JSON state a person would edit by hand. |
| `migrate` merges the memory itself | ADR-0012: `migrate` never relocates memory. The move needs its own preview and consent. |
| An `upgrade --merge` flag | The preview already lists each file and rule before `--apply`. A flag adds a second consent for the same information and a change in the desktop app to pass it. |
| Merge any JSON object key by key | Correct for independent facts, wrong for a signed token or a file of decisions, and the difference is not visible in the file. |
| Take the layout from the committed file | A committed layout 2 beside in-project memory makes that memory invisible to every reader, and `upgrade` would report nothing to do. |
| Store `docs_layout` in the registry | A second home for a fact `project.json` owns, to cover a file that is almost always in git. |
| Refuse every checkout the registry does not list, even for an id the store has never seen | Nothing of anyone's is written into in that case, and the first upgrade on a machine would start failing for no gain. |
| Copy without merging whenever no live path holds the id | The fork that upgrades while the original's volume is away leaves no trace, and the original merges the fork's entries when it comes back. `bind` leaves the re-pointed entry. |

## Amendment (2026-12-03) — task-board records and the telemetry queue

Decision 3 gains two rows. Both are named exceptions to decision 6: a JSON file outside the key-union
list still refuses, and these two are merged by their own rule instead. Both rules apply only at the
locations the table names: `task-board/` directly under the memory root (case-insensitive), and
`telemetry-queue.json` at the memory root. The same file name anywhere else refuses.

- **`task-board/<session>.json`: the record written later wins, whichever side holds it.** Each record
  carries its own timestamps, so the order is:
  1. The later `updated_at` wins.
  2. On equal `updated_at`, the later `last_seen_at` wins. A missing `last_seen_at` counts as 0.
  3. When both are equal, the project's copy wins.

  This is a deliberate exception to decision 4 ("the project's copy is the live one"): that premise does
  not hold for these records, because a linked worktree or a store imported from another machine can
  write one after the project's copy. Both sides must be JSON objects with a finite numeric
  `updated_at`. `last_seen_at` is optional, but when present it must be a finite number. Anything else
  refuses, since there is no basis for choosing.
- **`telemetry-queue.json`: the project's copy replaces the store's, after a shape check.** The project's
  copy is accepted only when it is a JSON object whose `events` is a list of at most 100 objects and whose
  `last_flush`, if present, is a finite number. A copy that fails the check refuses the upgrade. The
  queue holds unsent anonymous events. The store's previous copy goes to the quarantine (decision 5), so
  the events it held are recoverable by hand. The anonymous ID is in `state.json`, which the key union
  merges, so a replaced queue does not change the installation's identity.
