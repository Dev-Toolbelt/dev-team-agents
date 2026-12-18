# ADR-0121: CLI installers activate a newer bundled framework and sync reports every remedy

**Date:** 2026-12-18  
**Status:** Accepted  
**Deciders:** project maintainer, software-architect  
**Amends:** [ADR-0028](0028-the-devteam-cli-installs-with-its-dependencies-on-windows-and-macos.md) (§ 1 `payload\`: the clause "an existing `current` is never moved")  
**Relates to:** [ADR-0014](0014-store-schemas-as-the-normative-write-gate-and-the-json-contract-deprecation-policy.md), [ADR-0076](0076-old-core-versions-are-collected-after-update-and-by-the-desktop-app.md), [ADR-0101](0101-the-signed-app-coordinates-cli-and-core-updates-after-explicit-machine-local-consent.md)  
**Applies to:** `scripts/lib/devteam/versions.py`, `scripts/lib/devteam/cli.py`, `scripts/lib/devteam/bind.py`, `packaging/windows-cli/postinstall.py`, `packaging/windows-cli/devteam-cli.nsi`, `scripts/install-cli.sh`, `app/src/main/cliUpdateInstaller.ts`

## Context

A Windows user installed the 2.58.0 desktop app and the 2.58.0 CLI installer. `devteam version` then
reported `current: 2.56.0`, with 2.57.0 and 2.58.0 installed. Nothing had failed. ADR-0028 § 1 says
the installer puts its bundled framework into the store and never moves an existing `current`; it
only prints the `devteam store use` command that would. On Windows that line goes to the NSIS details
log, which is collapsed on an interactive install and absent on a winget or `/S` install, so the user
never sees it. `scripts/install-cli.sh` follows the same rule on macOS and Linux. Plain-text
`devteam version` does not print the CLI's own version, so a 2.58.0 CLI running a 2.56.0 framework
looks like a failed upgrade.

The rule protected a user who had chosen an older framework on purpose. It did so by surprising
everyone else: `devteam update` and the app's update banner (ADR-0101) both move `current` and sync,
so the installer was the only upgrade channel that did not.

While fixing this, a second gap showed up. `devteam sync --all` caught each project's refusal and kept
only its message and `reason`. The remedy hint was dropped. A real case: a v2 copy of
`.claude/skills/sprint-orchestration` raised `bind._v2_copy_error`, whose hint is "Run
`devteam migrate`...", and the user got the error with no way forward. The installer now runs
`sync --all` itself, so a hint lost there is lost at install time too.

Forces:
- An install must never downgrade the framework a user is running.
- Pinned projects keep their version (ADR-0007, `versions.pinned_versions`).
- The `--json` output is the app's public API and changes additively (ADR-0011, ADR-0014).
- A sync failure in one project must not fail the installer: the files are already in place, and
  `devteam sync --all` or `devteam update` retries.
- Both installers must apply the same rule, which therefore lives in the CLI, not twice in installer
  code.

## Decision

1. **`devteam store install --activate-if-newer`.** With the flag:
   - an already installed version is not a conflict (no `ConflictError`, exit 0) and is not copied
     again unless `--force`;
   - the version becomes `current` when nothing is active or when it sorts above `current` by
     `versions.sort_key`. An equal or newer `current`, a pre-release included, is left alone;
   - the `--json` output gains `installed_now` (boolean) and `activated` (version string or null). Existing fields keep their
     meaning.
   Without the flag, `store install` behaves as before.

2. **Both CLI installers pass the flag** (`packaging/windows-cli/postinstall.py`,
   `scripts/install-cli.sh`), on interactive and silent installs alike. When `activated` is set they
   run `devteam sync --all` and print its output. A non-zero sync exit prints a warning naming
   `devteam sync --all` as the retry and does not change the installer's exit code.

   **CLI-only installs are excluded.** `install-cli.sh --cli-only` and the Windows installer's
   `/CLIONLY` switch install the CLI and leave the framework, sync and helper tools alone, because
   the app's updater owns those (ADR-0101) and passes the switch on every platform it installs this
   way. A silent or winget install without it still activates. App versions released before this
   change do not pass `/CLIONLY`, so their Windows update still activates and syncs.

3. **The `store use` hint stays only for a skipped downgrade.** When the active version is newer than
   the bundled one, the installer prints which version stays active and the command that would switch.
   In every other case it prints nothing about `current`.

4. **Plain-text `devteam version` prints a `cli:` line** with `cli_version` (or `(unknown)` for a
   development install), and a hint line when an installed version sorts above `current`:
   ``hint: X is installed but not active. Run `devteam store use X`, then `devteam sync --all`.``
   The JSON is unchanged.

5. **`sync --all` keeps each refusal's remedy.** Every `problems` entry gains `hint`, the refusal's
   hint or `null`, so the entry's shape never depends on the data (as with `reason`). The emitter
   warning, the plain-text `devteam sync --all` output and the plain-text `devteam update` output list
   each failing project with its error and, when present, its hint. The field is additive under
   ADR-0014.

6. **Not changed:** `devteam doctor`, the desktop app's update banner, `devteam update`, and garbage
   collection of old versions (ADR-0076).

## Consequences

### Positive
- Installing a newer CLI leaves that framework active and the unpinned projects synced, on every
  platform and on winget.
- A user who runs an older framework than the installed CLI sees it in `devteam version`.
- Every `sync --all` failure says what to run next, at install time and in `devteam update`.

### Negative
- An install now writes into bound projects through `sync --all`. A project that fails to sync is
  reported and left as it was, but the installer takes longer with many bound projects.
- A user who chose an older framework with `store use` loses that choice on the next newer install.
  A project that must stay on a version has to be pinned.

### Neutral
- The installers' exit codes do not change.
- Existing app parsers ignore the new `hint`, `installed_now` and `activated` fields until they read
  them.

## Alternatives Considered

| Alternative | Why rejected |
|-------------|-------------|
| Keep never-move and only make the hint visible (message box, `version` hint) | A silent winget install has nowhere to show it, and every other upgrade channel already activates |
| Activate on interactive installs only | `winget upgrade` is where users most expect the new version to be active |
| Put the newer-than check in each installer | Two copies of the rule in Python and shell would drift; the CLI owns `current` |
| Make the installer fail when `sync --all` fails | The files are already installed; a failure there would hide a usable CLI behind a red installer |
| Add a `doctor` check for an inactive newer version | The `version` hint covers it; no second place to maintain |
