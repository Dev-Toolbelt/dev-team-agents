# ADR-0071: The v2 installer never runs in a bound project and hook auto-update is notify-only there

**Date:** 2026-11-27  
**Status:** Accepted  
**Deciders:** dev-team-agents maintainers  
**Amended by:** [ADR-0078](0078-notification-titles-and-click-actions-are-chosen-by-the-desktop-app-from-the-notification-code.md) (decision 3: the notice names no command; a click opens the app's update banner, which runs `devteam update`)  
**Related:** [ADR-0008](0008-project-identity-via-committed-project-json-and-three-personal-preference-layers.md) (`auto_update` is a consent key carried into v3), [ADR-0015](0015-the-desktop-app-s-stack-and-its-operating-rules-as-a-cli-client.md) (the desktop app asks consent for it)  
**Applies to:** `scripts/install.sh`, `scripts/hooks/lib/update-check.sh`, `scripts/hooks/session-start.sh`, `scripts/lib/bound-project-guard.sh`, `scripts/lib/strip-tarball.sh`, `.gitattributes`, `.github/scripts/ci/slim-bootstrap.sh`

## Context

A v3 project is bound to the global core store ([ADR-0007](0007-global-core-and-data-store-replacing-per-project-vendored-install.md)): its `.dev-team-agents/` holds a
committed `project.json` and pointers into the store, and the framework is updated once per machine with
`devteam update`. A v2 project vendors the whole tree under `.dev-team-agents/` and is updated by
`scripts/install.sh`, which replaces that directory wholesale.

The same `session-start.sh` serves both, on every provider (Claude Code, opencode, Codex). Its update
check called `uc_perform_auto_update` whenever `auto_update` was on and a newer release existed. That
function downloads the release's `install.sh` and runs it. `update.sh`, `rollback.sh` and
`fix-symlinks.sh` refuse a bound project through `scripts/lib/bound-project-guard.sh`; the automatic path
called none of them, and `install.sh` had no check of its own.

The gap stayed hidden while the local core was at least as new as the latest release. With v2.50.0 the
release moved ahead of a core at 2.49.1, and on the first session whose 24-hour check had expired the
hook installed a v2 tree over the bind: `project.json` deleted, the store pointers gone, real copies of
`agents/`, `commands/`, `skills/`, `scripts/` and `templates/` in their place, a v2 `user-data/` created
beside them. Six bound projects on one machine were replaced this way between 2026-11-24 and 2026-11-27,
one of them 23 minutes after its first bind.

The same incident showed a packaging fault. This repository is itself a bound project, so its
`.dev-team-agents/` is tracked. Nothing removed it from the release archive, so every v2 install received
a nested `.dev-team-agents/.dev-team-agents/` holding this repository's `project.json` and a `core-dir`
with an absolute path from the machine that committed it. `.gitattributes`, `.gitleaks.toml` and
`.gitleaksignore` shipped the same way.

## Decision

1. **`install.sh` refuses a bound project.** It prints the reason, names `devteam update`, and exits 2
   before its first download, write or sourced file, and checks once more right before it swaps the
   new tree in. The check is inline, because the installer usually runs from a pipe or a temp file with
   no `lib/` beside it. There is no environment override.
2. **`uc_perform_auto_update` refuses a bound project.** It returns 1 before sourcing the fetch library,
   so nothing is downloaded. Its callers already treat a failed auto-update as "update available".
3. **`auto_update` has no effect in a bound project.** The hook notifies whatever the key says. The
   notice names `devteam update` and leaves out the line that advertises auto-update, and the session
   banner and `/devteam:version` print `No (devteam update)` there.
4. **The bound test is anything at `.dev-team-agents/project.json`**: a file, a link (dangling
   included) or a directory, because a damaged bind is still a bind. `install.sh`, `uc_is_bound` and
   `bound-project-guard.sh` use the same test. `install.sh` applies it to the current directory and to
   the git top-level, the hook to the directory it was given and to the current one. The file is
   committed, so a fresh clone that has not been bound on this machine is protected too.
5. **Nothing dot-prefixed at the archive root ships.** `.dev-team-agents/` is `export-ignore`d. The
   `KEEP_ROOT` allowlist in `install.sh` now covers dot entries, which its `/*` glob used to skip, and
   `apply_strip` still names `.dev-team-agents`, `.gitattributes`, `.gitleaks.toml` and
   `.gitleaksignore` for a caller that strips without the allowlist. The slim-shape CI contract fails on
   any root dot entry left after both.
6. **`install.sh` sources a sibling library only from a directory nobody else can write.** The script's
   directory, its `lib/` and the file must be owned by the current user and not writable by group or
   others. A downloaded copy runs from the system temp directory, where "the `lib/` beside it" is a path
   any local user can create; such a copy now sources nothing and uses its inline fallbacks.

## Rationale

The hook that runs on a user's machine belongs to the core version installed there, and it always fetches
the installer of the latest release. A guard added only to the hook would protect a machine after it
updated, which is the step the bug prevents from happening safely. The check in `install.sh` reaches every
core already in the field as soon as a release carries it. The check in the hook is the second layer: it
avoids the download and covers both callers.

## Alternatives Considered

### Guard only in the hook
- **Pros**: one edit, next to the bug.
- **Cons**: every core released before the fix keeps the unguarded hook and keeps running the installer.
- **Why rejected**: it does not protect the machines that are exposed today.

### Auto-update a bound project by running `devteam update` from the hook
- **Pros**: `auto_update` keeps doing something in v3.
- **Cons**: one project's session start would move the core for every bound project on the machine, with
  nobody watching, and through a hook that must never block a session.
- **Why rejected**: it is a new behavior with its own failure modes, not a fix. It can be proposed later
  in an ADR of its own.

### Stop tracking `.dev-team-agents/` in this repository
- **Pros**: removes the source of the packaging fault.
- **Cons**: changes how this repository dogfoods its own bind; unrelated to the installer fault.
- **Why rejected**: out of scope here. `export-ignore` plus the strip rule keep it out of every archive
  either way.

## Consequences

### Positive
- A bound project can no longer be replaced by the v2 installer, from a hook or by hand.
- Cores already installed stop overwriting bound projects once a release carries the guarded installer.
- The release archive no longer carries this repository's bind or a path from a maintainer's machine.

### Negative
- `auto_update: true` no longer applies an update in a bound project; the user runs `devteam update`.
- The desktop app manages bound projects only, and it presented the key there as "Update
  automatically", behind a consent dialog and in an `Auto-update` column: a switch that does nothing.
  The follow-up removed all three. From app 0.1.7 the app does not show `auto_update` and its main
  process refuses every write to it (`INERT_KEYS` in `app/src/renderer/preferences/schema.ts`,
  `readonly` in `app/src/shared/preferenceRules.ts`); ADR-0015 carries the amendment to its
  consent-key rule. A stored `true` stays inert until `devteam prefs unset auto_update` removes it.
- A checkout made under a group-writable umask no longer sources `lib/state.sh` and `lib/python.sh`
  beside `install.sh`; it takes the inline fallbacks.
- Until a release with the guard is published, a machine with `auto_update` on and a core behind the
  latest release is still exposed.

### Risks
- A project already replaced has no `project.json`, so the guard treats it as v2; the installer cannot
  tell the two cases apart. `devteam migrate --apply` recovers it: the registry still knows the project,
  so the file comes back with its registered id and the v2 tree goes to quarantine.
- The archive's sha256 changes with `export-ignore`. The release workflow computes it from the published
  archive, so no stored digest goes stale.
