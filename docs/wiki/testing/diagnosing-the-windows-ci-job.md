# Diagnosing the Windows CI job: one module at a time, stacks dumped before the timeout

**Origin:** driving the `Python 3.x (windows-latest)` job back to green | 2026-10-02
**Tags:** windows, CI, windows-latest, hang, timeout, faulthandler, dump_traceback_later, temporary branch, gh api, job logs, subtests, unittest, set +e

> A hanging Windows job shows only dots and then "The operation was canceled": no test name, no stack. A temporary branch that runs each module under its own deadline, with `faulthandler` set to dump every thread before that deadline, names the hang in one round.

---

## Why the normal job tells you nothing

- `.github/scripts/ci/03-python.sh` runs `python3 .github/scripts/ci/python_shards.py run --shard N --total 2 --jobs auto` (the same unittest discovery, one shard of the modules, each module in a child interpreter, three or four at a time) without `-v` on purpose. A passing module prints one `ok` line and a failing one its whole log under a group, so a hang shows as the module that never printed. A hang in `Python 3.x (windows-latest, shard 2/2)` involves only that shard's modules, and `python_shards.py plan --total 2 --verbose` lists which modules it holds (ADR-0108).
- Mapping the dot position back to a test id (by listing the suite in loader order locally) is only approximate: a failing subtest prints its own `F`, so every later position shifts.
- With `--jobs` a passing module prints only an `ok` line, so dots appear in the log of a failed module alone and a dot position says nothing about a hang; read the module name of the last `ok` line and the `FAILED` group instead (a module over 20 minutes is killed and named).
- The macOS provider contracts run as the last step of `Python 3.x (macos-latest, shard 1/2)`, not as a job of their own: a provider failure there is a red macOS shard 1 (ADR-0108).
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

## References

- `.github/workflows/ci.yml` (`python` job matrix, two shards per leg, named `Python 3.x (windows-latest, shard N/2)`) and `.github/scripts/ci/03-python.sh`, which runs `.github/scripts/ci/python_shards.py` (ADR-0097); `python_shards.py run --shard N --total 2` reproduces one shard (add `--jobs 4` for the CI's parallel run, the default `--jobs 1` is sequential), `--total 1` the whole suite
- `tests/devteam_support.py`: `requires_bash()`, `requires_posix_modes`, the policy for what is skipped on Windows
- `docs/wiki/windows/`: what these runs found
