# A `${var%/*}` walk never ends on a `C:` PWD in Git Bash

**Origin:** credential guard hook hitting its timeout on Windows (`fix(hooks)`, b0109d81) | 2026-12-27
**Tags:** git bash, msys, PWD, C:/, C:\, parameter expansion, ${var%/*}, infinite loop, hook timeout, credential guard

> A loop that strips one path component per pass must stop when a pass changes nothing. Git Bash can hand a hook a `PWD` such as `C:/Users/admin`, and `${var%/*}` never shrinks it below `C:`.

---

## What it is

Git Bash keeps an inherited `PWD` in the Windows form (`C:/...` or `C:\...`) instead of the POSIX form (`/c/...`). A shell that starts with that `PWD` keeps it verbatim.

## How it works

| Input | `${v%/*}` pass | Result |
|-------|----------------|--------|
| `C:/Users/admin` | `C:/Users` | shrinks, then `C:` |
| `C:` | `C:` | no change, the loop spins |
| `/c/Users/admin` | `/c/Users`, `/c`, empty | reaches the empty string and stops |

- A walk that stops only on `/` or an empty string never ends on a `C:` path.
- The fix is a second stop condition: break when the new value equals the old one.
- Observed on this PC: with `PWD=C:/Users/admin` the walk was still running when a 15 s test limit killed it. With `PWD=/c/Users/admin` it exited at once.

## Not verified

- Behaviour on a Git Bash build other than the one on this PC (Windows 10).
- Whether a `C:\` backslash `PWD` behaves the same way in every launcher. The entry only covers what was run.
- Linux and macOS CI were not run.
