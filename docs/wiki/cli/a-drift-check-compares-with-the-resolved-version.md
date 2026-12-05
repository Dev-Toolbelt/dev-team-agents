# A Drift Check Compares With the Resolved Version

**Origin:** doctor hook-drift checks for every provider (commits f4fe088..2d8f6e2) | 2026-12-05
**Tags:** doctor, hook drift, devteam sync, resolved version, version_dir, ast.literal_eval, matcher drift, codex_hooks_merge.py

> Read this first: a doctor check that tells the user to run `devteam sync` must compare the project with what sync writes for the version the project resolves to, never with the running CLI's constants. A pinned project's sync never writes the running CLI's files, so a comparison against them can never clear.

---

## What it is
`devteam doctor` reports hook-wiring drift on each provider: the Claude matcher, the Codex managed matcher, and the opencode plugin bytes. The expected value is read from the project's resolved version directory, `paths.version_dir(expected_version)`, the same tree `devteam sync` copies from.

## How it works
1. `doctor.py` calls the check with the resolved version directory, not the module loaded by the running CLI.
2. Claude matchers: `hooks.stale_matchers(root)` (`scripts/lib/devteam/hooks.py:349`) compares the wired matcher with `hooks.MATCHERS`. `hooks.matcher_kind(event, has, wanted)` (`hooks.py:176`) labels a previous or custom matcher so a user-owned matcher is reported, not overwritten.
3. Codex matchers: `providers.codex_stale_matchers(root, version_dir)` (`scripts/lib/devteam/providers.py:658`) reads `codex_hooks_merge.MATCHERS` from `<version_dir>/scripts/lib/codex_hooks_merge.py` through `_codex_matchers_of` (`providers.py:638`). It uses `ast` and `ast.literal_eval` (`providers.py:651`). The file is never imported or executed.
4. opencode: `providers.opencode_plugin_drift(root, version_dir)` (`providers.py:684`) compares the project's plugin bytes with `<version_dir>/opencode/plugin/dev-team-agents.ts`.
5. The Claude hook and ask-rule checks run only under the predicate bind wires with: `"claude" in bound or mode == "vendored"`. Bind uses the same test at `scripts/lib/devteam/bind.py:1161`, `:1211`, and `:667` (`"claude" in selected or mode == "vendored"`), so the check gates exactly when the wiring exists.

## Gotchas
- Comparing with the running CLI's constants passes on a fresh CLI and fails on every pinned project: the WARN can never clear after `devteam sync`, because sync writes the resolved version.
- A malformed settings file is a WARN, not a crash, and its message is capped in length before it is printed.
- Custom matchers that route every tool are not reported as drift, because the user wrote them on purpose.
- Keep the Codex matcher string unchanged. Changing it makes every installed `hooks.json` drift at once.
- A new provider check needs the same three steps: resolved version path, `ast` read for constants, and the bind predicate for its gate.

## References
- `scripts/lib/devteam/doctor.py` (drift checks, around lines 706–765)
- `scripts/lib/devteam/providers.py` (`_codex_matchers_of`, `codex_stale_matchers`, `opencode_plugin_drift`)
- `scripts/lib/devteam/hooks.py` (`matcher_kind`, `stale_matchers`)
- `scripts/lib/devteam/bind.py` (the `"claude" in selected or resolved_mode == "vendored"` wiring)
- `tests/test_doctor_hook_drift.py`
