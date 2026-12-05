# ADR-0077: The local credentials file is created from the template when absent, on bind, sync and doctor

**Date:** 2026-11-29
**Status:** Accepted
**Deciders:** dev-team-agents maintainers
**Supersedes:** [ADR-0024](0024-the-local-credentials-file-lives-at-the-dev-team-agents-root-and-the-app-edits-it-through-the-cli.md) § 3 ("Nothing creates the file implicitly")
**Applies to:** `scripts/lib/devteam/credentials_local.py`, `scripts/lib/devteam/bind.py`, `scripts/lib/devteam/doctor.py`, `scripts/lib/credentials-local-template.json`

## Context

ADR-0024 § 3 kept `.dev-team-agents/credentials.local.json` out of every implicit path. The file
was created only by `devteam cred local init` or the app's *Create file* button. Projects bound
through the CLI therefore started with no file, and the Credentials tab showed an empty state that
most users never acted on.

The template changed in the same release. It is now a blank scaffold, not an example: an app
entry for the production URL, a VPS entry for the production host, and an empty integrations map.
Every value is an empty string, and `sshPrivateKeyPath` is a path, not a secret. None of the
fields holds plaintext secret material, so writing the scaffold does not weaken ADR-0053.

## Decision

1. **Creation is a side effect of `devteam bind`, `devteam sync`, `devteam update` and `devteam doctor`.**
   Each one ensures `.dev-team-agents/credentials.local.json` exists. The content comes from
   `scripts/lib/credentials-local-template.json`, the only copy of the template.
2. **Ordering.** The step runs after legacy relocation (the v2 `user-data` copy moves first, byte
   for byte, ADR-0024 § 2) and after the managed `.gitignore` block is written. A relocated file
   counts as present, so nothing is overwritten by the template. A never-filled legacy copy (a known
   blank template) is quarantined instead of moved, so the project gets the current starter. While a
   legacy copy is still in place (`bind` does not relocate; a relocation conflict in `sync` or
   `doctor`), no starter is written beside it.
3. **Gitignore gate.** The file is created only when git ignores it. If git does not ignore the
   path, the step skips creation and reports why. A credentials file that could be committed is not
   created. `ensure_ignored` writes the managed `.git/info/exclude` entry first, so in a git
   repository the gate normally passes; outside a git repository the file is created anyway, which
   commits nothing.
4. **Never overwrite.** An existing file, of any content, is left alone. A file that cannot be
   parsed is reported by `doctor`, not replaced.
5. **Never fail the command.** Any error in this step is logged as a warning. `bind`, `sync`,
   `update` and `doctor` keep their exit status.
6. **Callers do not duplicate the rule.** The routine lives in `scripts/lib/devteam/credentials_local.py`.
   The four commands call it and nothing else writes the file on their behalf.
7. **Provider parity.** The file sits under `.dev-team-agents/`, which every provider reads the same
   way. One creation path serves claude, opencode and codex. Tests iterate `ALL_PROVIDERS`.
8. **Out of scope.** The v2 standalone installers `install.sh` and `update.sh` do not create the file.
   They do not run in a bound project (ADR-0071). The app's *Create file* button and
   `devteam cred local init` keep working unchanged. A standalone tool's run folder is bound
   without a starter (ADR-0092 § 3).

## Consequences

### Positive

- A newly bound project has an empty, gitignored credentials file on the first `bind`, `sync` or `doctor`.
- The template is the single source of content. Documentation names the file and `devteam cred local init`;
  it does not reproduce the JSON.

### Negative

- A project whose git ignore rules do not cover the path gets no file. The health check reports that as INFO.
- ADR-0024 § 3 is superseded. Its other sections (location, relocation, gitignore, CLI-only edits, free-form
  content with reserved keys) still hold.

## Alternatives Considered

| Option | Why not |
|---|---|
| Keep ADR-0024 § 3 (create only on `cred local init` or the app button) | Most bound projects never got a file, so agents had nowhere to look for the app URL or the VPS target |
| Create it from the v2 installers too | They do not run in a bound project (ADR-0071); the v3 commands cover every bound project |
| Overwrite a file whose content matches an old template | An unchanged-looking file may still be the user's; replacing content breaks the never-overwrite rule |
