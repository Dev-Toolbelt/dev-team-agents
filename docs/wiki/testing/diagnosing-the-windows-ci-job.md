# Diagnosing the Windows CI job: one module at a time, stacks dumped before the timeout

**Origin:** driving the `Python 3.x (windows-latest)` job back to green | 2026-10-02
**Tags:** windows, CI, windows-latest, hang, timeout, faulthandler, dump_traceback_later, temporary branch, gh api, job logs, subtests, unittest, set +e, CRLF, invalid file name, branch name, worktree path, Defender, shards

> A hanging Windows job shows only dots and then "The operation was canceled": no test name, no stack. A temporary branch that runs each module under its own deadline, with `faulthandler` set to dump every thread before that deadline, names the hang in one round.

---

## Why the normal job tells you nothing

- `.github/scripts/ci/03-python.sh` runs `python3 .github/scripts/ci/python_shards.py run --shard N --total 3 --jobs auto` (the same unittest discovery, one of three shards of the modules, each module in a child interpreter, three or four at a time) without `-v` on purpose. A passing module prints one `ok` line and a failing one its whole log under a group, so a hang shows as the module that never printed. A hang in `Python 3.x (windows-latest, shard 2/3)` involves only that shard's modules, and `python_shards.py plan --total 3 --verbose` lists which modules it holds (ADR-0097, ADR-0133).
- Mapping the dot position back to a test id (by listing the suite in loader order locally) is only approximate: a failing subtest prints its own `F`, so every later position shifts.
- With `--jobs` a passing module prints only an `ok` line, so dots appear in the log of a failed module alone and a dot position says nothing about a hang; read the module name of the last `ok` line and the `FAILED` group instead. A module over 1,200 s (20 minutes) is killed and named. A module that nears that limit is split, not waited on.
- The provider contracts run in one Linux job, `provider-contracts`, for every provider. No CI job runs them on macOS; the local gate does (`helpers/mac-gate.sh`, ADR-0134).
- The 3.9 floor runs on `ubuntu-24.04`, not on `ubuntu-latest` (ADR-0133). A floor failure is a Linux job. CI runs no Python on macOS, so a macOS failure shows only in the local gate's log (ADR-0134).
- The `python` legs start once the gates pass (lint, security scan, slim bootstrap, packaging, edge functions, Supabase). They do not wait for `app-linux`, `app-cross` or `python-gate`. A failing desktop-app job turns the run red while the Python legs still run.
- Job logs are fetchable only after the job ends. To read a hung job, cancel the run (`gh run cancel <id>`), wait a few seconds, then `gh api repos/<owner>/<repo>/actions/jobs/<job-id>/logs` (a 404 or `BlobNotFound` means it is not ready yet). `gh run view --log-failed` returns nothing while the run is still in progress.

## The workflow that worked

A throwaway branch with a throwaway workflow (`on: push: branches: [<that branch>]`, since `ci.yml` only runs on `main`, tags and PRs), deleted afterwards:

```bash
set +e                      # GitHub's bash step runs with -e: one failing module would end the loop
cd tests
for f in test_*.py; do
  m="${f%.py}"
  timeout 300 python3 -X faulthandler -c "import faulthandler, sys, unittest; faulthandler.dump_traceback_later(250, exit=True); unittest.main(module=None, argv=['unittest', sys.argv[1]])" "$m" > "../$m.out" 2>&1
  code=$?                   # capture before any other command: PIPESTATUS/$? are overwritten
  echo "MODULE-EXIT $m $code $(grep -aE '^(Ran|OK|FAILED)' "../$m.out" | tr '\n' ' ')"
  [ "$code" -ne 0 ] && sed -n '/^======/,$p' "../$m.out" | head -n 200
done
```

- `dump_traceback_later(…, exit=True)` fires before `timeout` kills the process, so the log holds every thread's stack: the hung test is the frame under `unittest/case.py` in the main thread.
- A step that also runs the whole suite in one process catches what only shows up when modules share a process (leftover locks, threads).
- A full Windows run takes about 16 minutes. Run only the affected modules for each fix, and the full suite once at the end.

## Reading the log

- Strip the timestamp prefix and the CRLFs first (`cut -c30- | tr -d '\r'`), or `grep`/`awk` miss lines that look fine on screen.
- `CalledProcessError` hides the child's stderr. When a subprocess fails only on Windows, run it directly in a workflow step (`bash -x <script>`) to see why.

## Tests that break only on Windows

Three kinds of test fail on the Windows job and pass on Linux. Each has a pattern in the suite that keeps the assertion and skips only the part Windows cannot do.

- **Names Windows refuses.** NTFS and Git for Windows reject a file or branch name that holds a newline, `|`, `<`, `>` or `"`. A test that creates such a name must check the rule directly on every OS, then create the real file or branch only where it can. Put the file creation inside the `try` that skips on `OSError`. See `tests/test_backlog.py`, `test_a_file_name_ending_in_a_newline_is_listed_but_never_suggested`, and `test_branch_names_are_escaped`, which uses a Windows-safe branch and still asserts the full hostile name through `backlog._code_cell`. In `tests/test_git_cleanup.py`, `test_hostile_branch_names_are_skipped_local_and_remote` asserts `docker.safe_branch` on every OS for each name Windows cannot create, and creates only the names it can. `test_a_worktree_with_a_hostile_path_or_branch_is_not_offered` asserts both `docker.safe_path` and `docker.safe_branch` on every OS before it builds the worktrees.
- **CRLF in CLI text output.** On Windows, text written by the CLI ends lines with CRLF. A test that reads that output normalizes it in the helper, once, and not in each assertion: `out.replace("\r\n", "\n")` in `StatusProviderCliTest.text` in `tests/test_backlog.py`.
- **Worktree paths spelled two ways.** The CLI reports a worktree path as git spells it. On Windows, Python's `realpath` can spell the same folder differently (slashes, case, short 8.3 names), so a test that looks the path up by string misses it. On Windows only, compare both sides with `os.path.normcase(os.path.realpath(...))`; elsewhere compare the reported string exactly, so a change in spelling still fails. `skipped_worktree` in `tests/test_git_cleanup.py` does this and also asserts that exactly one entry matches.

Do not skip a test to get green. Narrow the part that is platform-specific and keep the rest.

## The hosted Windows runner and antivirus

The hosted Windows image turns Defender's real-time scanning off. Antivirus cost seen on a developer's own Windows machine does not carry over to CI, so do not blame the scanner for a slow CI module.

## References

- `.github/workflows/ci.yml` (`python` job matrix: `windows-latest` at `Python 3.x`, plus `ubuntu-24.04` at `Python 3.9`, three shards per leg, named `Python 3.x (windows-latest, shard N/3)`) and `.github/scripts/ci/03-python.sh`, which runs `.github/scripts/ci/python_shards.py` (ADR-0097, ADR-0133, ADR-0134); `python_shards.py run --shard N --total 3` reproduces one shard (add `--jobs 4` for the CI's parallel run, the default `--jobs 1` is sequential), `--total 1` the whole suite
- `tests/devteam_support.py`: `requires_bash()`, `requires_posix_modes`, the policy for what is skipped on Windows
- `docs/wiki/windows/`: what these runs found
