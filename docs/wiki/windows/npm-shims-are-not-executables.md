# An npm-installed CLI on Windows has no `.exe`, so a bare name fails to start

**Origin:** the desktop app showed "does not start" for provider CLIs that worked in the user's terminal, on a Windows machine with CLI 2.55.0 | 2026-12-08
**Tags:** Windows, npm, .cmd, shim, claude.cmd, PATHEXT, CreateProcess, FileNotFoundError, shutil.which, provider_binary

> `subprocess.run(["claude", "--version"])` raises `FileNotFoundError` on Windows after an npm install, even though `claude` runs in the terminal. Launch the program the shim points to, never the bare name and never the `.cmd`.

---

## What it is

An npm global install on Windows does not put an `.exe` on PATH. It writes three files into the npm
folder: an extensionless POSIX shell script, `claude.cmd` and `claude.ps1`. A terminal finds the
`.cmd` because `cmd.exe` and PATHEXT name it. Python does not go through `cmd.exe`.

## How it works

| Lookup | Finds the `.cmd` | Launches it |
|--------|------------------|-------------|
| `shutil.which("claude")` | yes, PATHEXT is honored | no launch |
| `subprocess.run(["claude", ...])` (CreateProcess) | no: a bare name gets only `.exe` appended | `FileNotFoundError` |
| `subprocess.run(["claude.cmd", ...])` | yes | runs through `cmd.exe`, see Gotchas |

## Gotchas

- **Do not run the `.cmd` from Python.** `cmd.exe` reinterprets `%`, `&` and `"` in arguments, and the
  prompts and the JSON settings a workflow passes contain all three. The command line is also limited
  to 8,191 characters, against 32,767 for a direct CreateProcess.
- **The rule in the code.** `scripts/lib/devteam/provider_binary.py` is the one resolver for the probe,
  `doctor`, the sign-in check and the workflow run. On every platform it walks only the absolute PATH
  entries and skips the current folder and any entry inside the run's own folder (the project may be an
  untrusted clone), comparing the literal and the real path, so a junction, symlink, 8.3 name, `\\?\`
  or `\\localhost\c$` form, mapped drive or trailing dot cannot get past it; an outside hit whose real
  path is inside the project is refused too, on Windows for the `.exe`, the shim target and `node.exe`;
  identity (`st_dev`, `st_ino`) catches the aliases only the file system knows. The child gets a PATH of
  the kept entries (`with_filtered_path`), so a planted `node` is not found either. A run folder that
  contains the home folder is not used as a filter, because it would drop the user's own tool folders; a
  project at another drive or share root keeps it. On Windows it
  takes `<name>.exe` when it exists, and otherwise reads npm's `.cmd` (never runs it) to find the
  script (`.js`, `.cjs`, `.mjs` or an extensionless node script, as current opencode releases ship an
  `.exe` and older ones a bare script) and launches node.exe with it. A `.cmd` it does not recognize is
  skipped and reported as `unsupported-launcher`. On POSIX the lookup in each kept entry is
  `shutil.which`.
- **Do not rely on `shutil.which` alone.** On Python 3.12.0 it has returned the extensionless POSIX
  script for an npm install. We did not test this on every Python version; it is a reason to resolve
  the launcher ourselves.
- **A "does it start" check must launch exactly what the run launches.** A check that calls a different
  path, or that uses `which`, can pass while the run fails with the same `FileNotFoundError`.

## References

- `scripts/lib/devteam/provider_binary.py` (`resolve`, `NOT_FOUND`, `UNSUPPORTED`)
- [ADR-0073](../../development/adrs/0073-the-cli-owns-project-workflows-and-runs-provider-commands-unattended-for-the-app.md) section 6, amendment of 2026-12-08
- [A bare `bash` on Windows can be WSL's launcher](a-bare-bash-is-wsl.md), the same CreateProcess search order for `bash`
