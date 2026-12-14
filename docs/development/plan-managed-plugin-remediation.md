# Install missing plugin requirements in the desktop app

**Status:** Implemented; rebased onto `main` with global plugins (ADR-0103), being integrated.

## Local verification

- `4e6f547` covers the Windows launcher for the first index and later rebuilds.
  Both paths passed with a simulated launcher on macOS. The native Windows test awaits Windows CI.
- `c8bd7bb` adds the pinned requirement installer. Before the rebase, the scoped Python suite had
  176 passes and one Windows-only skip. A local archive test exercised a failed
  checksum, a successful retry and a repeat install without changing plugin settings.
- `dc915ec` adds the in-app action and retry. Before the rebase, all 352 scoped app tests, type
  checks and lint passed. A local browser fixture confirmed the Portuguese prompt and retry state.
  The broader translation suite still has five updater failures reproduced on the base commit.
- The counts above are pre-rebase. After the rebase onto global plugins, the focused plugin suites
  were re-run: app `projectPlugins`, `integrationsArea`, `operations`, `ipc`, `plugins` and
  `globalPlugins`; Python `test_plugins`, `test_plugin_hooks` and `test_global_plugins`.
  Typecheck, lint and build were re-run alongside them on tip `059b834`.

See [ADR-0106](adrs/0106-missing-plugin-requirements-install-through-pinned-tool-actions.md)
for the trust and compatibility decisions.

## Context and scope

The CodeGraph action looks up a bare command in Bash even when the CLI has found
the Windows launcher. A genuinely missing executable leaves a command to copy in
the Plugins dialog. Keep the existing dialog and allow installation from there
when the CLI knows the pinned tool. Leave external prerequisites without a
registered installer outside this change.

## Approach

The CLI identifies installable requirements and validates the selected tool.
The app never runs a command from a hint, a manifest string or a log. Keep the
existing receipt checks for managed plugins and accept working CodeGraph
installations without requiring a new receipt (ADR-0100). Preserve the project's
enabled state, configuration and MCP wiring for Claude Code, Codex and OpenCode.

## Steps

| # | Action | Areas | Complexity | Par. |
|---|---|---|---|---|
| 1 | Record the contract and compatibility decision | Architecture decision and index | Medium | — |
| 2 | Identify installable requirements and validate installation requests | CLI and desktop bridge | High | A |
| 3 | Resolve the Windows CodeGraph launcher for index builds | CodeGraph action and tests | Medium | A |
| 4 | Offer installation, verify the outcome and support retry | Plugins UI and translations | Medium | — |
| 5 | Test installation, failure, compatibility and indexing | Scoped Python and TypeScript tests | Medium | B |
| 6 | Document the behavior | README translations, CLAUDE.md, CLI and plugin guides | Low | B |
| 7 | Scoped review, fixes and verification | Change set, security and QA | Medium | — |

## Risks and acceptance criteria

- Keep the JSON changes additive. An older response must still render.
- Offer installation for a missing managed requirement without directing the
  user to a terminal. Refresh readiness and allow a retry after failure.
- Treat failed, skipped and missing tool outcomes inside a successful CLI
  envelope as unsuccessful. Never enable or configure a plugin as a side effect.
- Preserve working installations. Cover the initial build and reindex with a
  Windows .cmd launcher, including paths with spaces, and preserve POSIX execution.
- Run scoped tests, type checks, lints and review. Include a Windows-native
  regression for CI alongside local simulation on macOS.
