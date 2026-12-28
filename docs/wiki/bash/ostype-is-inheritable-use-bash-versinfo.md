# `OSTYPE` is an inheritable variable: gate Windows behaviour on `BASH_VERSINFO`

**Origin:** credential guard Windows fix (`fix(hooks)`, b0109d81) | 2026-12-27
**Tags:** bash, OSTYPE, BASH_VERSINFO, environment, export, cygwin, msys, Windows, hooks

> Do not decide "this is Windows" from `OSTYPE`. A parent environment can export `OSTYPE=linux-gnu`, and that value wins. Read `BASH_VERSINFO[5]`, which bash sets itself and a parent cannot override.

---

## What it is

`OSTYPE` is an ordinary shell variable. A process that starts bash with `OSTYPE` in its environment gets that value, so the shell reports the parent's guess, not the real host.

## How it works

| Source | Value on Git Bash for Windows |
|--------|-------------------------------|
| `OSTYPE` (inherited) | can be `linux-gnu` from any exporting parent |
| `BASH_VERSINFO[5]` | `x86_64-pc-cygwin` or `x86_64-pc-msys` |

- Match the Windows builds with `*-msys*|*-cygwin*` on `BASH_VERSINFO[5]`.
- Use `${BASH_VERSINFO[5]:-}` so a bash without the array does not fail under `set -u`.

## Not verified

- `BASH_VERSINFO[5]` values on MinGW or WSL builds were not checked.
- The bash 3.2 that ships with macOS was not run, so its array behaviour there is not confirmed.
- shellcheck was not run on the hook.
- Linux and macOS CI were not run.
