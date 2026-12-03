# Python tarfile fails on any extracted path past MAX_PATH, and the release tree had one

**Origin:** `devteam update` to 2.54.0 failed on Windows (MSYS2 UCRT64 shell, native Windows Python) | 2026-12-03
**Tags:** windows, MAX_PATH, tarfile, extract, long path, TEMP, TMPDIR, devteam update, path budget, LongPathsEnabled

> A path over 260 characters makes Python's tarfile raise FileNotFoundError on Windows, even though the file exists. The shipped tree must stay short enough that its longest path fits under MAX_PATH once the temp or store prefix is added.

---

## What it is

`devteam update` downloads a release tarball and extracts it under `%TEMP%` with Python's `tarfile`.
On Windows, the Win32 file APIs refuse a path longer than 260 characters unless long-path support is on
for both the OS and the calling process. `tarfile` then fails with a `FileNotFoundError` for a file that
was written correctly.

The release tree carried `docs/development/adrs/0066-...md`. With the temp prefix, that path reached
266 characters. Every release since 2.50.0 contains that ADR, so pinning an older version does not avoid it.

## How it works

- `_download_tree()` in `scripts/lib/devteam/update.py` extracts only `versions.INSTALLED_ENTRIES`
  (the core trees, the optional trees, `CHANGELOG.md` and `CLAUDE.md`), after the `safe_members` filter.
  The docs tree is never extracted, so the longest extracted path drops to about 104 characters.
- `install_from_tree` reads the same list, so the installed set and the extracted set cannot drift.
- `tests/test_shipped_path_budget.py` fails when a repo-relative path under `INSTALLED_ENTRIES` is longer
  than 120 characters. The Windows store prefix is about 95 characters at worst
  (`C:\Users\<user>\AppData\Local\dev-team-agents\core\versions\X.Y.Z.incoming\`), which leaves room under 260.
- The new-ADR script caps the file-name slug at 80 characters, cutting at a word boundary. The title inside
  the ADR is unchanged.
- On Windows, a path error of 260 characters or more gets a specific hint from the CLI's OSError handler.

## Gotchas

- Shell installers (`install.sh`, `install-provider.sh`) extract with MSYS or Git Bash `tar`. Its runtime
  handles long paths, so they are not affected. Do not treat the shell path as proof that the Python path works.
- A `\\?\` prefix was rejected. `tarfile` joins names with `/`, which the prefix does not normalize, and
  downstream tools still hit MAX_PATH.
- Workaround before the fix ships: point the temp variables at a short directory. `tempfile` checks `TMPDIR`,
  then `TEMP`, then `TMP`, and MSYS2 often sets `TMPDIR` to a POSIX path. From MSYS2:
  `mkdir -p /c/t && TMPDIR='C:\t' TEMP='C:\t' TMP='C:\t' devteam update`.
- `LongPathsEnabled=1` (under `HKLM\SYSTEM\CurrentControlSet\Control\FileSystem`, admin, new shell) helps
  only when the Python build declares `longPathAware` in its manifest. python.org builds 3.6 and later do.
  The MSYS2 UCRT64 Python was not confirmed, so do not rely on the registry key there.
- Adding a file with a long repo-relative path under the shipped trees breaks the budget test. Shorten the
  name or move the file out of `INSTALLED_ENTRIES`; do not raise the 120-character limit.

## References

- `scripts/lib/devteam/update.py` (`_download_tree`), `scripts/lib/devteam/versions.py` (`INSTALLED_ENTRIES`)
- `tests/test_shipped_path_budget.py`
- CLAUDE.md, Authoring Standards, Skills (path budget bullet)
