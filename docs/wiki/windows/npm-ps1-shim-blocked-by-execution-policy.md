# An npm-installed CLI on Windows fails in PowerShell with "running scripts is disabled"

**Origin:** the Codex CLI sandbox setup on a Windows PowerShell, where the npm global install exposed `codex.ps1` and the default execution policy blocked it | 2026-12-21
**Tags:** Windows, PowerShell, execution policy, npm, codex.ps1, codex.cmd, shim, Set-ExecutionPolicy, running scripts is disabled, PSSecurityException, sandbox setup

> In PowerShell, `codex` fails with "running scripts is disabled" after an npm install. Run `codex.cmd` instead; it does not need a policy change. Never recommend a permanent execution policy change.

---

## Symptom

- `codex` in PowerShell fails with `... cannot be loaded because running scripts is disabled on this system`.
- The same command works in `cmd.exe`, and `codex.cmd` works in PowerShell.

## Cause

An npm global install on Windows writes three shims into the npm folder: `codex`, `codex.cmd` and `codex.ps1`. PowerShell resolves a bare name to the `.ps1` first. The default execution policy on Windows blocks unsigned `.ps1` scripts, so the shim never runs. `cmd.exe` resolves the `.cmd` and does not read the policy.

## Fix

| Option | Effect | Use |
|--------|--------|-----|
| `codex.cmd <args>` | Runs the npm shim through `cmd.exe`. No policy change. | Default workaround |
| `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass` | Lifts the policy for the current PowerShell window only. Ends when the window closes. | One-off session, when `codex.cmd` is not an option |
| Permanent policy change (`CurrentUser` or `LocalMachine` scope) | Changes the policy for every script on the machine. | Not recommended. Do not document it as a fix |

The Process scope applies to one PowerShell window. Opening a new window needs the command again.

## Gotchas

- **Do not describe the workaround as a fix for the sandbox.** Running `codex.cmd` only lets the CLI start. The sandbox setup can still fail for another reason. Check the reported error separately.
- **Pick the `.cmd` name explicitly.** Tools that launch the CLI from PowerShell must call `codex.cmd`, not `codex`, on a machine with the default policy.

## References

- [An npm-installed CLI on Windows has no `.exe`](npm-shims-are-not-executables.md), the Python `CreateProcess` case for the same npm shims
