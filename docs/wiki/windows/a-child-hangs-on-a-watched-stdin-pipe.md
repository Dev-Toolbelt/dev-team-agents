# A child process can hang on a stdin pipe the parent is reading

**Origin:** `devteam workflow run static-site` reported stuck at "Project setup" on Windows 11 | 2026-12-23
**Tags:** windows, stdin, pipe, subprocess, handle inheritance, watcher thread, git rev-parse, hang, tasks watch, notifications watch

> A child started without `stdin=` inherits the parent's standard input. On Windows, if the parent has a synchronous read pending on that pipe, the child can block at startup and never run.

---

## What was seen

`git rev-parse --show-toplevel` sat with no CPU while the run stayed at "Project setup". The hang was **reported, not reproduced locally**.

## Likely cause

**Not confirmed on an affected machine.** Read from the code: a thread was blocked reading the stdin pipe (the stop-line watcher, ADR-0094), and children spawned without `stdin=` received the same pipe. A synchronous pipe handle serializes I/O on its file object, so a child that queries the inherited handle while it starts up (the C runtime asks for the file type) would wait for the pending `ReadFile`. The app holds the pipe open for the whole run, so that read does not finish.

## What the code does

`console.detach_stdin` moves the pipe before a watcher reads it:

- `os.dup` gives the watcher a private, non-inheritable descriptor.
- `os.dup2` puts `os.devnull` on fd 0.
- On Windows, `SetStdHandle` points `STD_INPUT_HANDLE` at it, because `subprocess` uses that handle when `stdin` is `None` and the C runtime's `dup2` updates it for console programs only.

`workflow run`, `workflow clarify`, `tasks watch` and `notifications watch` use it.

## Gotchas

- A new stdin watcher that runs beside subprocesses reads the stream `console.detach_stdin()` returns (runs and checks go through `workflow.start_stdin_watch`). A thread that reads `sys.stdin` directly may bring the hang back.
- While a watcher runs, `sys.stdin` is the null device. Nothing in that process can prompt on it. On Windows `isatty()` is still `True` there, so use `console.stdin_is_console()` (`nul-is-a-tty.md`).
- A second `start_stdin_watch` in the same process does nothing, because fd 0 is no longer watchable.
- A subprocess call that must not depend on this passes `stdin=subprocess.DEVNULL`.
- A time limit on a piped `git` does not hold by itself: the kill can leave the real `git.exe` holding the pipe. `project.resolve_root` captures into a temporary file for that reason.

## References

- `scripts/lib/devteam/console.py`: `detach_stdin`
- `scripts/lib/devteam/project.py`: `resolve_root`
- `tests/test_workflow_stdin.py`
- `docs/wiki/windows/nul-is-a-tty.md`
