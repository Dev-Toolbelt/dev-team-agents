# A backslash in a `case` pattern is an escape, so match on a `/` copy

**Origin:** credential guard Windows fix (`fix(hooks)`, b0109d81) | 2026-12-27
**Tags:** bash, case, backslash, escape, glob, Windows paths, C:\, msys, credential guard

> `case "$p" in c:\x*)` never matches the text `c:\x`, because the backslash escapes the next character. Fold Windows store paths to `/` on a copy used only for matching, and keep the command text as written.

---

## What it is

Inside a bash pattern, `\` quotes the character after it. It is not a path separator. The pattern `c:\x*` therefore matches a literal `c:x` followed by anything, not `c:\x`.

## How it works

- Make a matching copy: replace `\` with `/` and compare the copy.
- Keep the original text for everything else. In shell a backslash is an escape. On POSIX it is also a legal filename character, so folding the command text would change what the command means.
- Lowercase or case-fold only the copy, if the match needs it.

| Text | Pattern | Matches |
|------|---------|---------|
| `c:\x` (raw) | `c:\x*` | no |
| `c:/x` (folded copy) | `c:/x*` | yes |

## Not verified

- Whether the same escaping applies in zsh or in `[[ ... == ... ]]` on macOS was not checked.
- shellcheck was not run on the hook.
- Linux and macOS CI were not run.
