# ADR-0132: PowerShell is read by the shell guards on every provider as a second reading of each command

**Date:** 2026-12-27  
**Status:** Accepted  
**Deciders:** dev-team-agents maintainers  
**Amends:** [ADR-0032](0032-bind-writes-provider-native-ask-rules-for-integration-writes.md) (ask rules gain `PowerShell(...)`, see its Amendments); [ADR-0089](0089-an-attended-session-can-run-on-autopilot-questions-are-deferred-to-a-log-and-unsafe-work-is-parked.md) and [ADR-0127](0127-remembered-environment-approvals-are-captured-by-a-hook-and-bound-to-what-runs.md) (the autopilot guard also reads PowerShell)  
**Applies to:** `scripts/lib/devteam/pwsh.py`, `scripts/hooks/pre-tool-use/05b-autopilot-guard.sh`, `scripts/hooks/pre-tool-use/02c-full-suite-guard.sh`, `scripts/hooks/pre-tool-use/03-credential-guard.sh`, `scripts/hooks/pre-tool-use/03b-staged-secret-guard.sh`, `scripts/hooks/pre-tool-use/03c-modern-web-guidance-guard.sh`, `scripts/hooks/post-tool-use/01-task-board.sh`, `scripts/lib/autopilot_guard.py`, `scripts/lib/devteam/permissions.py`, `scripts/lib/devteam/hooks.py`, `opencode/plugin/dev-team-agents.ts`

## Context

On Windows, Claude Code has a `PowerShell` tool next to `Bash`. The `bash` tool of opencode and Codex can also run PowerShell commands when the model writes them. The shell guards read commands as POSIX shell. In that reading a PowerShell command such as `Remove-Item -Recurse C:\repo` is one plain word, so a guard written for `rm` or `cat` does not match it.

Three options were open:

- **Parse PowerShell fully.** A real grammar is large and changes with each PowerShell edition. A parser error in one edge case would let a command through silently.
- **Refuse PowerShell outright.** Claude Code on Windows uses the `PowerShell` tool for ordinary work. Refusing it would block valid work.
- **Read the same command a second way.** A coarse PowerShell-style split (`scripts/lib/devteam/pwsh.py`) runs alongside the POSIX reading. A match in either reading refuses the command.

## Decision

1. **The autopilot guard reads every command both ways on every provider.** It applies the POSIX reading, then the PowerShell reading from `pwsh.py`, which also covers the environment-approval check and the arming of another session (ADR-0089 § 27). The PowerShell reading only adds refusals. Backslashes are normalised only for the PowerShell reading, because in PowerShell `\` is a path separator, not an escape.
2. **The other shell guards recognise the `PowerShell` tool by name.** The full-suite guard (02c), the credential guard (03), the staged-secret guard (03b) and the modern-web guard (03c) act on the `PowerShell` tool. The credential guard also matches some PowerShell cmdlets. PostToolUse matchers include `PowerShell`. A project bound before this change migrates its old matchers on `devteam sync`.
3. **Ask rules exist for both tools.** Permission ask rules are written for `Bash(...)` and `PowerShell(...)` (ADR-0032).
4. **New PowerShell constructs are added only for a case seen in practice.** The list does not try to cover the whole language.
5. **The guards are best effort, not a security boundary.** The reading is a coarse split, not a parser, so it can miss a construct it does not model. It guards against accidents. The provider's own permission system stays the boundary.

### Known limits

- `DEVTEAM_CRED_READ_CONFIRMED=1` needs the `Bash` tool. It is not honoured on the `PowerShell` tool.
- `$env:APPDATA` store paths are not expanded, so a credential path written that way is not matched.
- Short PowerShell aliases (`gc`, `type`, `sls`) sent through `Bash`/`bash` pass the credential guard.
- `devteam.cmd` does not match the ask rules.
- The PowerShell ask-rule behaviour is not confirmed live on Claude Code.
- The task board (`tasks.py` `_DIRECT_SHELL_TOOLS`) does not know the `PowerShell` tool yet.

**Note (2026-12-28), arming check.** The reading of a provider CLI launch (ADR-0089 § 27) models forms that were not
seen in practice first, against decision 4: multi-line lists, variables, `Get-Command`, `wt`, `wsl` and encoded
commands. A review of the check found them as bypasses, and a launch that gets through arms an unattended session,
which is worse than a missed accident. Decision 4 still applies to the other guards.

## Consequences

### Positive
- The autopilot guard covers PowerShell on every provider with one reading, and the other guards cover the `PowerShell` tool by name.
- No PowerShell grammar to maintain. Commands that match no PowerShell rule behave as before.

### Negative
- The PowerShell reading can refuse a command that is safe in PowerShell. The fix is a narrower pattern.
- Coverage is partial by design. The limits above must be stated wherever the guards are described.

### Neutral
- The PowerShell reading runs on every platform. On macOS and Linux it only ever adds refusals.

## Alternatives Considered

| Alternative | Why rejected |
|-------------|-------------|
| Parse PowerShell with a full grammar | Large, edition-dependent, and a parser error would let a command through silently |
| Refuse the `PowerShell` tool | Blocks ordinary Windows work on Claude Code |
| Guard only the `PowerShell` tool | Leaves PowerShell sent through `Bash` on opencode and Codex unguarded |
| Let the PowerShell reading also allow commands | A second reading that can allow a command can hide one the first reading caught, so it may only refuse |
