# ADR-0118: A CLI version ships only after the published desktop app declares every store shape it writes

**Date:** 2026-12-16  
**Status:** Accepted  
**Deciders:** dev-team-agents maintainers  
**Applies to:** `helpers/store-shape-gate.py`, `.github/workflows/release.yml`, `.github/workflows/windows-cli.yml`, `.claude/skills/repo-release-prep/SKILL.md`, `scripts/lib/devteam/compat.py`

## Context

ADR-0014 makes `compat.store_schemas()` the normative write gate: an app that does not declare a store shape the CLI reports goes read-only and its writes are refused. ADR-0011 makes the desktop app a client of the CLI, shipped on its own `app-v*` line.

Commit `540d007` added the `global_plugin_settings` shape. CLI 2.57.0 shipped with it while the newest published app (0.10.0) did not declare it. On Windows every installed app went read-only and `bind` exited 4. Nothing compared a CLI release with the last published app: `app/test/real-cli.test.ts` compares the CLI on `main` with the app on `main`, and both always agree.

The two lines are released separately, so the order in which they reach users is a release-process decision, not a code one.

## Decision

A `v*` CLI release ships only when the last published `app-v*` release already declares, in `APP_STORE_SCHEMAS`, every key that `compat.store_schemas()` reports, each at a version number equal to or higher than the CLI's.

- **Published** means a non-draft GitHub release, pre-releases included, because unsigned app builds ship as pre-releases (ADR-0027). The highest `app-vX.Y.Z` among them is the reference, and its declaration is read from that tag's source.
- **Enforcement** has three points, all running `helpers/store-shape-gate.py`:
  1. a pre-tag check in `repo-release-prep`;
  2. a `store-shape` job in `release.yml` that runs after CI and before the Homebrew tap and the Windows CLI installer jobs;
  3. a `store-shape` job in `windows-cli.yml` for every run that attaches. A manual `workflow_dispatch` with `attach: true` rebuilds the installers for an existing tag outside `release.yml`, so it runs the same gate itself, against the commit the installers were built from. Manifest signing and publishing wait for it; Authenticode signing of the installers happens before it.
- **Failure modes:** exit 1 when the CLI is ahead, listing each missing key or lower number; exit 2 when no published app release exists or its declaration cannot be read. The gate fails closed in both cases.
- **Order of work:** a change that adds or bumps a store shape lands on `main` with the app's declaration, an app release carrying it is published, and only then is the CLI tagged.

ADR-0014 is unchanged: an undeclared shape stays unsupported, and the app still goes read-only against it. This ADR only keeps that state from reaching users through the release order.

## Consequences

### Positive
- The P1 failure (every published app read-only after a CLI upgrade) cannot recur through a normal release.
- The rule is checked by a script with offline fixture tests, not by memory.

### Negative
- A CLI release that adds a store shape waits for an app release, which couples the two release cadences for those changes.
- The workflow gate runs after the tag exists. A red gate holds the GitHub release itself, because the release is created and published only by the `publish` job of `windows-cli.yml`, which waits for the gate; it also stops the Homebrew tap and the installers. It cannot withdraw the tag, and GitHub serves the tag's source archive at once, so the pre-tag skill check is still the real guard.

### Neutral
- An app that declares more than the CLI passes; the gate is one-directional.
- `main` stays green between adding a shape and publishing the app; the gate runs only for `v*` tags.

## Alternatives Considered

| Alternative | Why rejected |
|-------------|-------------|
| Make the ADR-0014 write gate depend on whether data of the new shape exists on disk | Weakens the normative gate and spreads the decision across every client; out of scope of the fix plan |
| Run the gate on every `main` build in `ci.yml` | Turns `main` red during the normal window between adding a shape and publishing the app |
| Compare the CLI with the app on `main` only (current `real-cli.test.ts`) | Both sides always agree on `main`; it is what let 2.57.0 ship |
| Ship the CLI and app as one release | Contradicts the two-channel distribution of ADR-0011 |
