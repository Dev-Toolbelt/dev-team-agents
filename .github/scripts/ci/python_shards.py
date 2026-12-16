#!/usr/bin/env python3
"""Split the unittest suite into shards, run one, and record how long each module took.

Standard library only (ADR-0009). Three subcommands:

``plan``   print the module -> shard assignment for ``--total`` shards.
``run``    run the modules of one shard (``--shard`` is 1-based) and, with ``--timings-out``,
           write the seconds each module took as JSON. With ``--jobs N`` (N > 1, or ``auto``)
           each module runs in a subprocess of its own, N at a time, each with its own HOME
           and temp directory; ``--jobs 1`` (the default) keeps the single-process run.
``merge``  fold per-shard timing files into the committed timings file and print a table.

Every module found under ``tests/`` (``test*.py``, the pattern ``unittest discover`` uses) lands
in exactly one shard. A module with no recorded time gets the median of the known ones, so a new
module is always scheduled and never skipped.

Durations are per operating system: Windows and macOS run the suite 1.7 to 2.5 times slower than
Linux and not by the same factor for every module, so one shared file balances none of them. The
balancer reads ``python-timings-<ubuntu|windows|macos>.json`` for the OS it runs on and falls back
to ``python-timings.json`` when that file is absent.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import platform
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
TESTS_DIR = REPO_ROOT / "tests"
TIMINGS_FILE = Path(__file__).resolve().parent / "python-timings.json"
DEFAULT_WEIGHT = 1.0
MAX_AUTO_JOBS = 4
MODULE_TIMEOUT = 20 * 60
OS_NAMES = {"Linux": "ubuntu", "Windows": "windows", "Darwin": "macos"}


def os_key(system=None):
    """``ubuntu``, ``windows`` or ``macos`` for the machine (or the given ``platform.system()``)."""
    return OS_NAMES.get(system or platform.system(), "ubuntu")


def default_timings_path(system=None):
    """The timings file of this OS, or the shared one when the OS has none."""
    own = TIMINGS_FILE.with_name(f"python-timings-{os_key(system)}.json")
    return own if own.is_file() else TIMINGS_FILE


def resolve_jobs(value):
    """``--jobs`` as an int: a number, or ``auto`` for the CPU count capped at ``MAX_AUTO_JOBS``."""
    if str(value).strip().lower() in ("auto", ""):
        return max(1, min(MAX_AUTO_JOBS, os.cpu_count() or 1))
    jobs = int(value)
    if jobs < 1:
        raise SystemExit("--jobs must be at least 1 or 'auto'")
    return jobs


def discover_modules(tests_dir=None):
    """Sorted module names of every ``test*.py`` directly under ``tests_dir``."""
    return sorted(path.stem for path in Path(tests_dir or TESTS_DIR).glob("test*.py") if path.is_file())


def load_timings(path=None):
    """Recorded seconds per module; an absent or unreadable file means no timings."""
    try:
        data = json.loads(Path(path or TIMINGS_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    return {
        str(name): float(value)
        for name, value in data.items()
        if isinstance(value, (int, float)) and not isinstance(value, bool)
        and math.isfinite(value) and value >= 0
    }


def weights_for(modules, timings):
    """A weight for every module; unknown ones take the median of the known ones."""
    known = [timings[name] for name in modules if name in timings]
    fallback = statistics.median(known) if known else DEFAULT_WEIGHT
    return {name: timings.get(name, fallback) for name in modules}


def partition(modules, timings, total):
    """Longest-processing-time-first split of ``modules`` into ``total`` shards.

    Deterministic: ties break on the module name and then on the shard index, so every runner
    computes the same plan. Returns a list of ``total`` sorted module lists.
    """
    if total < 1:
        raise ValueError("total must be at least 1")
    weights = weights_for(modules, timings)
    shards = [[] for _ in range(total)]
    loads = [0.0] * total
    for name in sorted(modules, key=lambda item: (-weights[item], item)):
        index = min(range(total), key=lambda i: (loads[i], i))
        shards[index].append(name)
        loads[index] += weights[name]
    return [sorted(shard) for shard in shards]


def check_partition(modules, shards):
    """Raise when a module is in no shard or in more than one."""
    seen = {}
    for index, shard in enumerate(shards, start=1):
        for name in shard:
            if name in seen:
                raise SystemExit(f"module {name} is in shard {seen[name]} and shard {index}")
            seen[name] = index
    missing = sorted(set(modules) - set(seen))
    if missing:
        raise SystemExit(f"modules in no shard: {', '.join(missing)}")
    extra = sorted(set(seen) - set(modules))
    if extra:
        raise SystemExit(f"shards name unknown modules: {', '.join(extra)}")


def build_plan(total, tests_dir=None, timings_path=None):
    modules = discover_modules(tests_dir)
    timings = load_timings(timings_path or default_timings_path())
    shards = partition(modules, timings, total)
    check_partition(modules, shards)
    return modules, timings, shards


class TimingResult(unittest.TextTestResult):
    """A text result that adds each test's wall time to its module's total."""

    module_seconds = {}

    def startTest(self, test):
        self._started = time.perf_counter()
        super().startTest(test)

    def stopTest(self, test):
        elapsed = time.perf_counter() - self._started
        name = type(test).__module__
        self.module_seconds[name] = self.module_seconds.get(name, 0.0) + elapsed
        super().stopTest(test)


def write_json(path, payload):
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with open(target, "w", encoding="utf-8", newline="\n") as handle:
        json.dump(payload, handle, indent=2, sort_keys=True)
        handle.write("\n")


def cmd_plan(args):
    modules, timings, shards = build_plan(args.total)
    if args.json:
        print(json.dumps({str(i): shard for i, shard in enumerate(shards, start=1)}, indent=2))
        return 0
    weights = weights_for(modules, timings)
    for index, shard in enumerate(shards, start=1):
        load = sum(weights[name] for name in shard)
        print(f"shard {index}/{args.total}: {len(shard)} modules, weight {load:.1f}")
        if args.verbose:
            for name in shard:
                print(f"  {name}")
    print(f"{len(modules)} modules in {args.total} shards")
    return 0


def _prepare_paths(tests_dir=None):
    # `unittest discover -t tests` puts the tests directory first; `python3 -m unittest` also
    # finds the repository root, which the script's own directory does not provide.
    tests_dir = str(tests_dir or TESTS_DIR)
    if tests_dir not in sys.path:
        sys.path.insert(0, tests_dir)
    if str(REPO_ROOT) not in sys.path:
        sys.path.append(str(REPO_ROOT))


def run_in_process(mine, timings_out, tests_dir=None):
    _prepare_paths(tests_dir)
    TimingResult.module_seconds = {}
    suite = unittest.defaultTestLoader.loadTestsFromNames(mine)
    runner = unittest.TextTestRunner(resultclass=TimingResult, verbosity=1)
    result = runner.run(suite)
    if timings_out:
        # A module that attributed no test time (no tests, or only setUpModule time) is left
        # out, so the balancer gives it the median instead of a weight of zero.
        write_json(timings_out, {name: round(TimingResult.module_seconds[name], 3)
                                 for name in mine if name in TimingResult.module_seconds})
    return 0 if result.wasSuccessful() else 1


def _isolated_env(base_dir, pycache_dir=None):
    """The environment of one module: its own home, config and temp directories.

    Paths stay short on purpose: macOS limits an AF_UNIX socket path to 104 bytes and Windows
    to MAX_PATH, and a test adds its own directories below these. An isolated HOME also hides
    the runner's global git config and `gh` login: a test that needs a git identity sets it
    itself, as `make_git_project` does, and none may rely on the runner's.
    """
    base = Path(base_dir)
    home, tmp = base / "h", base / "t"
    home.mkdir(parents=True)
    tmp.mkdir()
    # Git's background maintenance creates and removes lock files under `.git` after the command
    # that started it returned, which breaks a test that snapshots its project. A config file and
    # not `GIT_CONFIG_COUNT`: tests set that variable themselves, and the CLI drops it for its git.
    (home / ".gitconfig").write_text(
        "[maintenance]\n\tauto = false\n[gc]\n\tauto = 0\n\tautoDetach = false\n", encoding="utf-8")
    env = dict(os.environ)
    for key in ("HOME", "USERPROFILE"):
        env[key] = str(home)
    for key in ("TMPDIR", "TEMP", "TMP"):
        env[key] = str(tmp)
    if os.name == "nt":
        env["HOMEDRIVE"], env["HOMEPATH"] = os.path.splitdrive(str(home))
        env["APPDATA"] = str(home / "a")
        env["LOCALAPPDATA"] = str(home / "l")
    for key, name in (("XDG_CONFIG_HOME", "c"), ("XDG_DATA_HOME", "d"),
                      ("XDG_CACHE_HOME", "k"), ("XDG_STATE_HOME", "s")):
        env[key] = str(home / name)
    # Bytecode goes outside the checkout: an interpreter writes a `.pyc` as a temporary file and
    # renames it, and a sibling module copying `scripts/` would list that file and then miss it.
    # One prefix per run, shared by its modules, so the CLI subprocesses still hit a warm cache.
    env["PYTHONPYCACHEPREFIX"] = str(pycache_dir or base / "c")
    return env


def _run_module(name, scratch, index, timeout):
    """Run one module in a child interpreter; return ``(name, code, seconds, output, timings)``.

    A module that outlives ``timeout`` seconds is killed and counts as failed.
    """
    base = Path(scratch) / str(index)
    out = base / "timings.json"
    started = time.perf_counter()
    try:
        proc = subprocess.run(
            [sys.executable, str(Path(__file__).resolve()), "run", "--modules", name,
             "--tests-dir", str(TESTS_DIR), "--timings-out", str(out)],
            cwd=str(REPO_ROOT), env=_isolated_env(base / "e", Path(scratch) / "c"), stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace",
            check=False, timeout=timeout)
        code, output = proc.returncode, proc.stdout
    except subprocess.TimeoutExpired as exc:
        partial = exc.stdout.decode("utf-8", "replace") if isinstance(exc.stdout, bytes) else (exc.stdout or "")
        code, output = 124, f"{partial}\nmodule {name} timed out after {timeout:.0f}s and was killed\n"
    return name, code, time.perf_counter() - started, output, load_timings(out)


def warm_bytecode(tree):
    """Compile ``tree`` in place, before any module runs.

    ``PYTHONPYCACHEPREFIX`` does not reach an interpreter a test starts with an environment of
    its own. With valid bytecode already there, that interpreter writes nothing either.
    """
    env = {key: value for key, value in os.environ.items()
           if key not in ("PYTHONPYCACHEPREFIX", "PYTHONDONTWRITEBYTECODE")}
    subprocess.run([sys.executable, "-m", "compileall", "-q", str(tree)], env=env,
                   stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, check=False)


def run_parallel(mine, weights, jobs, timings_out, module_timeout=MODULE_TIMEOUT):
    """Run each module in its own subprocess, ``jobs`` at a time, heaviest first.

    Output is printed per module as it finishes (the full log of a failed one, a summary line
    for a passing one) so interleaved logs never hide a traceback.
    """
    order = sorted(mine, key=lambda name: (-weights.get(name, DEFAULT_WEIGHT), name))
    recorded = {}
    failed = []
    scratch = tempfile.mkdtemp(prefix="p-")
    try:
        warm_bytecode(REPO_ROOT / "scripts")
        work = [(name, scratch, index, module_timeout) for index, name in enumerate(order)]
        with ThreadPoolExecutor(max_workers=jobs) as pool:
            for name, code, seconds, output, timings in pool.map(lambda item: _run_module(*item), work):
                recorded.update(timings)
                if code == 0:
                    print(f"ok     {name}  {seconds:.1f}s")
                else:
                    failed.append(name)
                    print(f"::group::FAILED {name} (exit {code}, {seconds:.1f}s)")
                    print(output.rstrip())
                    print("::endgroup::")
                sys.stdout.flush()
    finally:
        shutil.rmtree(scratch, ignore_errors=True)
    if timings_out:
        write_json(timings_out, {name: recorded[name] for name in mine if name in recorded})
    if failed:
        print(f"{len(failed)} module(s) failed: {', '.join(sorted(failed))}")
        return 1
    return 0


def cmd_run(args):
    jobs = resolve_jobs(args.jobs)
    if args.modules:
        # An explicit module list is what a parallel child receives; it never re-plans.
        return run_in_process(args.modules, args.timings_out, args.tests_dir or None)
    if not 1 <= args.shard <= args.total:
        raise SystemExit(f"--shard must be between 1 and {args.total}")
    modules, timings, shards = build_plan(args.total)
    mine = shards[args.shard - 1]
    unknown = [name for name in modules if name not in timings]
    if unknown and args.shard == 1:
        print(f"warning: {len(unknown)} modules have no recorded time; "
              f"update {default_timings_path().name} from the timings artifact")
    print(f"shard {args.shard}/{args.total}: {len(mine)} of {len(modules)} modules, "
          f"{jobs} job(s), timings {default_timings_path().name}")
    sys.stdout.flush()
    if jobs > 1 and len(mine) > 1:
        return run_parallel(mine, weights_for(mine, timings), jobs, args.timings_out, args.module_timeout)
    return run_in_process(mine, args.timings_out)


def cmd_merge(args):
    merged = {}
    for source in args.inputs:
        for name, value in load_timings(source).items():
            merged.setdefault(name, []).append(value)
    if not merged:
        raise SystemExit("no timings found in the given files")
    averaged = {name: round(sum(values) / len(values), 3) for name, values in merged.items()}
    for name, seconds in sorted(averaged.items(), key=lambda item: (-item[1], item[0])):
        print(f"{seconds:9.1f}s  {name}")
    print(f"{sum(averaged.values()):9.1f}s  total over {len(averaged)} modules")
    if args.out:
        write_json(args.out, averaged)
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)

    plan = sub.add_parser("plan", help="print the shard assignment")
    plan.add_argument("--total", type=int, required=True)
    plan.add_argument("--json", action="store_true")
    plan.add_argument("--verbose", action="store_true")
    plan.set_defaults(func=cmd_plan)

    run = sub.add_parser("run", help="run one shard")
    run.add_argument("--shard", type=int, default=1)
    run.add_argument("--total", type=int, default=1)
    run.add_argument("--jobs", default="1", help="modules to run at once, each in a subprocess; N or auto")
    run.add_argument("--modules", nargs="+", default=[], help="run exactly these modules in this process")
    run.add_argument("--module-timeout", type=float, default=MODULE_TIMEOUT,
                     help="seconds before a parallel module is killed and counted as failed")
    run.add_argument("--tests-dir", default="", help="where the modules of --modules live (default: tests/)")
    run.add_argument("--timings-out", default="")
    run.set_defaults(func=cmd_run)

    merge = sub.add_parser("merge", help="average per-shard timing files")
    merge.add_argument("inputs", nargs="+")
    merge.add_argument("--out", default="")
    merge.set_defaults(func=cmd_merge)

    args = parser.parse_args(argv)
    if getattr(args, "total", 1) < 1:
        parser.error("--total must be at least 1")
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
