# On Windows, Python 3.12.15 and 3.14.8 turn mkdir mode 0700 into a folder that shuts out the user

**Origin:** Windows tool run with no project under Codex ending "finished without writing" | 2026-12-30
**Tags:** Windows, os.mkdir, mode 0o700, mkdtemp, DACL, protected, OWNER RIGHTS, Python 3.14, Codex sandbox, access denied, tool-outputs, finished without writing, Path.exists

> `os.mkdir(path, 0o700)` sets an access list on Python 3.12.15 and 3.14.8. It names no user account, so files another account creates inside are closed to the user. Make run folders with `jsonio.mkdir_run_folder`.

---

## What it is

On Python 3.14.8, which the Windows installer ships, and on 3.12.15, `os.mkdir(path, 0o700)` creates a folder with a protected,
inheritable access list of three entries: OWNER RIGHTS, SYSTEM and Administrators
(`D:P(A;OICI;FA;;;SY)(A;OICI;FA;;;BA)(A;OICI;FA;;;OW)`). Python 3.11.9 ignores the mode and the folder inherits.
`tempfile.mkdtemp` uses mode 0700 and gets the same list.

The user can use the folder as long as the user owns what is in it. Codex's sandbox writes as another Windows
account, which then owns what it creates. The user's unelevated process is denied.

## How it works

`jsonio.mkdir_run_folder` passes 0700 on POSIX and no mode on Windows, where the folder inherits from its parent.
It keeps the exclusive `mkdir`: an existing folder raises `FileExistsError`. Run folders, pre-run check folders
and the folder probe of `store access` use it.

A denial also hides itself. On Python 3.14 `Path.exists()` answers `False` for a path it may not read, and
`os.stat` can succeed through the parent's listing on a file that cannot be opened. To tell "denied" from
"absent", open the file or list the folder and catch `PermissionError`.
A file another program holds raises the same error, so try again briefly before reporting it
(`jsonio.SharingRetry`).

## Gotchas

- A test that runs only on an older system Python passes with the broken code. The call-site tests in
  `tests/test_run_folder_access.py` check the arguments, so they fail on any version.
- A test's own scratch folder must not come from `mkdtemp` when it checks inheritance.
- On Windows a folder under `DEVTEAM_HOME` is only as private as its parent. Outside the user's profile, the
  parent may let other accounts in.
- Folders made with the broken mode keep their access list. devteam does not repair them.
- `mkdtemp` is still used where no other account writes anything the user must read.

## References

- `scripts/lib/devteam/jsonio.py`: `mkdir_run_folder`
- `scripts/lib/devteam/workflow.py`: `create_run_folder`, `_artifact_problems`
- `tests/test_run_folder_access.py`
- ADR-0092, amendment of 2026-12-30
- `docs/wiki/windows/codex-sandbox-read-grants.md`
