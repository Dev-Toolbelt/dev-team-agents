"""Coverage for `.github/scripts/ci/python_shards.py`, the runner that shards the unittest suite."""

from __future__ import annotations

import importlib.util
import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from devteam_support import REPO_ROOT

SCRIPT = REPO_ROOT / ".github" / "scripts" / "ci" / "python_shards.py"
WORKFLOW = REPO_ROOT / ".github" / "workflows" / "ci.yml"
TIMINGS = REPO_ROOT / ".github" / "scripts" / "ci" / "python-timings.json"

_spec = importlib.util.spec_from_file_location("python_shards", SCRIPT)
shards = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(shards)


def _write_modules(tests_dir, body_by_name):
    for name, body in body_by_name.items():
        (Path(tests_dir) / f"{name}.py").write_text(body, encoding="utf-8")


class PartitionTest(unittest.TestCase):
    def test_every_module_lands_in_exactly_one_shard(self):
        modules = [f"test_m{i}" for i in range(23)]
        timings = {name: float(i) for i, name in enumerate(modules[:15])}
        for total in (1, 2, 4, 7, 30):
            result = shards.partition(modules, timings, total)
            flat = [name for shard in result for name in shard]
            self.assertEqual(len(result), total)
            self.assertEqual(sorted(flat), sorted(modules))
            shards.check_partition(modules, result)

    def test_plan_is_deterministic(self):
        modules = [f"test_m{i}" for i in range(12)]
        timings = {"test_m3": 9.0, "test_m5": 9.0}
        self.assertEqual(shards.partition(modules, timings, 4), shards.partition(list(reversed(modules)), timings, 4))

    def test_without_timings_modules_are_spread_evenly(self):
        modules = [f"test_m{i}" for i in range(8)]
        result = shards.partition(modules, {}, 4)
        self.assertEqual([len(shard) for shard in result], [2, 2, 2, 2])

    def test_a_module_without_a_time_takes_the_median(self):
        weights = shards.weights_for(["test_a", "test_b", "test_c"], {"test_a": 2.0, "test_b": 10.0})
        self.assertEqual(weights["test_c"], 6.0)

    def test_heavy_modules_are_balanced(self):
        modules = ["test_a", "test_b", "test_c", "test_d"]
        timings = {"test_a": 10.0, "test_b": 10.0, "test_c": 1.0, "test_d": 1.0}
        result = shards.partition(modules, timings, 2)
        self.assertEqual(sorted(len(shard) for shard in result), [2, 2])
        self.assertNotEqual(set(result[0]) & {"test_a", "test_b"}, {"test_a", "test_b"})

    def test_a_missing_or_duplicated_module_is_refused(self):
        with self.assertRaises(SystemExit):
            shards.check_partition(["test_a", "test_b"], [["test_a"], []])
        with self.assertRaises(SystemExit):
            shards.check_partition(["test_a"], [["test_a"], ["test_a"]])
        with self.assertRaises(SystemExit):
            shards.check_partition(["test_a"], [["test_a", "test_x"]])

    def test_total_below_one_is_refused(self):
        with self.assertRaises(ValueError):
            shards.partition(["test_a"], {}, 0)


class DiscoveryTest(unittest.TestCase):
    def test_discovery_matches_unittest_discover(self):
        found = set()

        def walk(suite):
            for item in suite:
                if isinstance(item, unittest.TestSuite):
                    walk(item)
                else:
                    found.add(type(item).__module__)

        tests_dir = str(REPO_ROOT / "tests")
        walk(unittest.defaultTestLoader.discover(tests_dir, top_level_dir=tests_dir))
        planned = [name for shard in shards.build_plan(4)[2] for name in shard]
        self.assertEqual(len(planned), len(set(planned)))
        self.assertEqual(set(planned), found)

    def test_a_new_module_is_planned_without_a_recorded_time(self):
        with tempfile.TemporaryDirectory() as tmp:
            _write_modules(tmp, {"test_one": "", "test_two": "", "helper": ""})
            timings = Path(tmp) / "timings.json"
            timings.write_text(json.dumps({"test_one": 5.0}), encoding="utf-8")
            modules, _, plan = shards.build_plan(2, tests_dir=tmp, timings_path=timings)
        self.assertEqual(modules, ["test_one", "test_two"])
        self.assertEqual(sorted(name for shard in plan for name in shard), modules)

    def test_committed_timings_file_is_a_json_object_of_numbers(self):
        data = json.loads(TIMINGS.read_text(encoding="utf-8"))
        self.assertIsInstance(data, dict)
        self.assertTrue(all(isinstance(value, (int, float)) for value in data.values()))

    def test_bad_timings_are_ignored(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "t.json"
            path.write_text("not json", encoding="utf-8")
            self.assertEqual(shards.load_timings(path), {})
            path.write_text(json.dumps({"a": 1, "b": "x", "c": -1, "d": True}), encoding="utf-8")
            self.assertEqual(shards.load_timings(path), {"a": 1.0})
            self.assertEqual(shards.load_timings(Path(tmp) / "absent.json"), {})

    def test_infinite_and_nan_timings_are_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "t.json"
            path.write_text('{"a": Infinity, "b": NaN, "c": 2}', encoding="utf-8")
            self.assertEqual(shards.load_timings(path), {"c": 2.0})


class MergeTest(unittest.TestCase):
    def test_merge_averages_the_per_shard_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            first, second, out = (Path(tmp) / name for name in ("a.json", "b.json", "out.json"))
            first.write_text(json.dumps({"test_a": 2.0, "test_b": 4.0}), encoding="utf-8")
            second.write_text(json.dumps({"test_a": 4.0}), encoding="utf-8")
            code = shards.main(["merge", str(first), str(second), "--out", str(out)])
            self.assertEqual(code, 0)
            self.assertEqual(json.loads(out.read_text(encoding="utf-8")), {"test_a": 3.0, "test_b": 4.0})

    def test_merge_without_data_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(SystemExit):
                shards.main(["merge", str(Path(tmp) / "absent.json")])


class RunTest(unittest.TestCase):
    """The shard runner in a subprocess against a throwaway tests directory."""

    def _run(self, modules, *extra):
        with tempfile.TemporaryDirectory() as tmp:
            tests_dir = Path(tmp) / "tests"
            tests_dir.mkdir()
            _write_modules(tests_dir, modules)
            timings = Path(tmp) / "timings.json"
            code = (
                "import importlib.util, sys\n"
                f"spec = importlib.util.spec_from_file_location('ps', r'{SCRIPT}')\n"
                "ps = importlib.util.module_from_spec(spec); spec.loader.exec_module(ps)\n"
                f"from pathlib import Path\n"
                f"ps.TESTS_DIR = Path(r'{tests_dir}')\n"
                f"ps.TIMINGS_FILE = Path(r'{timings}')\n"
                "sys.exit(ps.main(sys.argv[1:]))\n"
            )
            out = Path(tmp) / "out.json"
            proc = subprocess.run(
                [sys.executable, "-c", code, "run", "--timings-out", str(out), *extra],
                capture_output=True, text=True, cwd=tmp)
            data = json.loads(out.read_text(encoding="utf-8")) if out.exists() else None
            return proc, data

    PASSING = "import unittest\nclass T(unittest.TestCase):\n    def test_ok(self):\n        pass\n"
    FAILING = "import unittest\nclass T(unittest.TestCase):\n    def test_bad(self):\n        self.fail('boom')\n"
    ERRORING = "import unittest\nclass T(unittest.TestCase):\n    def test_err(self):\n        raise RuntimeError('x')\n"

    def test_a_passing_shard_exits_zero_and_records_every_module(self):
        proc, data = self._run({"test_a": self.PASSING, "test_b": self.PASSING}, "--shard", "1", "--total", "1")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(sorted(data), ["test_a", "test_b"])

    def test_a_failing_test_exits_nonzero(self):
        proc, _ = self._run({"test_a": self.FAILING}, "--shard", "1", "--total", "1")
        self.assertEqual(proc.returncode, 1)

    def test_an_erroring_test_exits_nonzero(self):
        proc, _ = self._run({"test_a": self.ERRORING}, "--shard", "1", "--total", "1")
        self.assertEqual(proc.returncode, 1)

    def test_an_unimportable_module_exits_nonzero(self):
        proc, _ = self._run({"test_a": "raise ImportError('nope')\n"}, "--shard", "1", "--total", "1")
        self.assertEqual(proc.returncode, 1)

    def test_the_shards_together_run_every_module_once(self):
        modules = {f"test_m{i}": self.PASSING for i in range(5)}
        seen = []
        for shard in (1, 2, 3):
            proc, data = self._run(modules, "--shard", str(shard), "--total", "3")
            self.assertEqual(proc.returncode, 0, proc.stderr)
            seen.extend(data)
        self.assertEqual(sorted(seen), sorted(modules))

    def test_a_module_with_no_tests_is_left_out_of_the_timings(self):
        proc, data = self._run({"test_a": self.PASSING, "test_empty": "import unittest\n"},
                               "--shard", "1", "--total", "1")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(list(data), ["test_a"])

    def test_more_shards_than_modules_leaves_empty_shards_that_pass(self):
        modules = {"test_a": self.PASSING, "test_b": self.PASSING}
        seen = []
        for shard in (1, 2, 3, 4, 5):
            proc, data = self._run(modules, "--shard", str(shard), "--total", "5")
            self.assertEqual(proc.returncode, 0, proc.stderr)
            seen.extend(data)
        self.assertEqual(sorted(seen), ["test_a", "test_b"])

    def test_shard_out_of_range_is_refused(self):
        proc, _ = self._run({"test_a": self.PASSING}, "--shard", "3", "--total", "2")
        self.assertNotEqual(proc.returncode, 0)


class WorkflowContractTest(unittest.TestCase):
    """What the workflow and the gate script rely on, read as text."""

    @classmethod
    def setUpClass(cls):
        cls.workflow = WORKFLOW.read_text(encoding="utf-8")
        cls.script = (REPO_ROOT / ".github" / "scripts" / "ci" / "03-python.sh").read_text(encoding="utf-8")

    def test_the_matrix_has_four_shards_and_the_runner_total_matches(self):
        self.assertIn("shard: [1, 2, 3, 4]", self.workflow)
        self.assertRegex(self.workflow, r'PY_SHARDS: "4"')
        self.assertEqual(len(re.findall(r"python: \"3\.9\"\n\s+shard: \d", self.workflow)), 4)

    def test_the_floor_and_all_three_oses_stay_in_the_matrix(self):
        for needle in ("ubuntu-latest", "windows-latest", "macos-latest", "ubuntu-24.04"):
            self.assertIn(needle, self.workflow)

    def test_the_gate_needs_the_python_job_and_has_no_always(self):
        gate = self.workflow[self.workflow.index("  python-gate:"):]
        gate = gate.split("\n  # ", 1)[0]
        self.assertRegex(gate, r"needs: \[[^\]]*\bpython\]")
        self.assertNotIn("always()", gate)

    def test_compile_runs_only_in_the_first_shard(self):
        self.assertRegex(self.script, r'if \[ "\$SHARD" = "1" \]; then\n\s+echo[^\n]*byte-compile')
        self.assertIn("compileall", self.script)

    def test_the_gate_script_fails_the_leg_when_the_runner_fails(self):
        self.assertIn("set -euo pipefail", self.script)
        self.assertIn("python_shards.py run", self.script)


if __name__ == "__main__":
    unittest.main()
