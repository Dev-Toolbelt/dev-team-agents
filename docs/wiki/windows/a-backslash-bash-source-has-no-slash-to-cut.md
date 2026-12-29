# `${BASH_SOURCE[0]%/*}` strips nothing from a backslash path

**Origin:** autopilot fence hook failing on windows-latest (CI run 52434914164) | 2026-12-28
**Tags:** git bash, msys, BASH_SOURCE, backslash, parameter expansion, ${var%/*}, source, No such file or directory, hooks, windows-latest

> A hook started with a backslash path has no `/` to cut, so `"${BASH_SOURCE[0]%/*}/../lib/x.sh"` names a file that does not exist. Cut at either separator: `%[/\\]*`, then fall back to `.` when nothing was cut.

---

## What it is

Git Bash runs `D:\...\hooks\pre-tool-use\05b.sh` and keeps that spelling in `BASH_SOURCE[0]`. The `%/*` expansion returns the whole string, and the `source` fails with `No such file or directory`. Under `set -u` without `-e` the script carries on, so whatever the library guarded is silently absent.

## How to do it

```bash
_HERE="${BASH_SOURCE[0]%[/\\]*}"
[ "$_HERE" != "${BASH_SOURCE[0]}" ] || _HERE=.
```

- It starts no process, unlike `$(cd "$(dirname ...)" && pwd)`.
- It decides by the path's own separators, never by `OSTYPE` (see `bash/ostype-is-inheritable-use-bash-versinfo.md`).
- Check the result of a `source` that a safety rule depends on.
- On macOS or Linux, reproduce it with a copy of the script whose file name holds a literal backslash, run by that relative name.

The same shape matters for `PWD`, `CLAUDE_PROJECT_DIR` and a payload `cwd` (JSON-escaped): rewrite a drive or UNC path to `/` before walking up it.
