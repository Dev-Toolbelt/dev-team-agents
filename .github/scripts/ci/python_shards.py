#!/usr/bin/env python3
"""Split the unittest suite into shards, run one, and record how long each module took.

Standard library only (ADR-0009). Three subcommands:

``plan``   print the module -> shard assignment for ``--total`` shards.
``run``    run the modules of one shard (``--shard`` is 1-based) and, with ``--timings-out``,
           write the seconds each module took as JSON.
``merge``  fold per-shard timing files into the committed timings file and print a table.

Every module found under ``tests/`` (``test*.py``, the pattern ``unittest discover`` uses) lands
in exactly one shard. A module with no recorded time gets the median of the known ones, so a new
module is always scheduled and never skipped.
"""
from __future__ import annotations

import argparse
import json
import math
import statistics
import sys
import time
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
TESTS_DIR = REPO_ROOT / "tests"
TIMINGS_FILE = Path(__file__).resolve().parent / "python-timings.json"
DEFAULT_WEIGHT = 1.0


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
    timings = load_timings(timings_path)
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


def cmd_run(args):
    if not 1 <= args.shard <= args.total:
        raise SystemExit(f"--shard must be between 1 and {args.total}")
    modules, timings, shards = build_plan(args.total)
    mine = shards[args.shard - 1]
    unknown = [name for name in modules if name not in timings]
    if unknown and args.shard == 1:
        print(f"warning: {len(unknown)} modules have no recorded time; "
              "update python-timings.json from the timings artifact")
    print(f"shard {args.shard}/{args.total}: {len(mine)} of {len(modules)} modules")
    sys.stdout.flush()
    # `unittest discover -t tests` puts the tests directory first; `python3 -m unittest` also
    # finds the repository root, which the script's own directory does not provide.
    if str(TESTS_DIR) not in sys.path:
        sys.path.insert(0, str(TESTS_DIR))
    if str(REPO_ROOT) not in sys.path:
        sys.path.append(str(REPO_ROOT))
    TimingResult.module_seconds = {}
    suite = unittest.defaultTestLoader.loadTestsFromNames(mine)
    runner = unittest.TextTestRunner(resultclass=TimingResult, verbosity=1)
    result = runner.run(suite)
    if args.timings_out:
        # A module that attributed no test time (no tests, or only setUpModule time) is left
        # out, so the balancer gives it the median instead of a weight of zero.
        write_json(args.timings_out, {name: round(TimingResult.module_seconds[name], 3)
                                      for name in mine if name in TimingResult.module_seconds})
    return 0 if result.wasSuccessful() else 1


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
    run.add_argument("--shard", type=int, required=True)
    run.add_argument("--total", type=int, required=True)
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
