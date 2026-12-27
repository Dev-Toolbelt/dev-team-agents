# CreateProcess runs a planted `git.exe` or `bash.exe` from the current folder

**Origin:** a review of the Windows planted-executable risk for a cloned project | 2026-12-27
**Tags:** windows, CreateProcess, current folder, NoDefaultCurrentDirectoryInExePath, git.exe, bash.exe, planted executable, cloned project, nocwd, shutil.which, PATH

> A name without a folder, such as `git` or `bash`, is searched by CreateProcess in the current folder before PATH. A cloned project can ship its own `git.exe` or `bash.exe` there.

---

## Why it matters

A process started from the project folder (a hook, a plugin, the CLI, a provider installer) can run code the project shipped, instead of the Git for Windows that the user installed. Python's `shutil.which` on Windows also looked there first before Python 3.12, so a `which` check can return the planted file.

## The rule

Set `NoDefaultCurrentDirectoryInExePath` in the environment of dev-team-agents' own processes: `devteam.nocwd.protect()` at each standalone Python entry, and `scripts/lib/python.sh` for shell scripts. Take it out again for commands that belong to the user, with `nocwd.user_env()`, because a `.bat` may rely on the lookup. Walk PATH in code, with the project folder and every ancestor that holds a `.git` entry filtered out, when an absolute path is needed. See ADR-0026 (amendment 2026-12-27).

## Gotchas

- The variable is documented for `CreateProcess` (through `NeedCurrentDirectoryForExePathW`), but the effect was not observed on a Windows host when the rule was written. The control test in `tests/test_windows_planted_executables.py`, run by the `windows-latest` legs of `ci.yml`, is the check.
- A bare `git` typed by the user in `devteam cred local exec` is no longer found when it exists only in the current folder. That is intended.
- A `git.exe` inside a project folder already on PATH is still found by bare calls such as `["git", ...]`. Use `provider_binary.exe_search` with the project in `avoid`.

## References

- `scripts/lib/devteam/nocwd.py`
- `scripts/lib/python.sh`
- `docs/development/adrs/0026-on-windows-shell-scripts-run-only-under-an-absolute-git-bash-with-a-resolved-python.md`
