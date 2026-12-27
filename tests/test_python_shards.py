"""Coverage for `.github/scripts/ci/python_shards.py`, the runner that shards the unittest suite."""

from __future__ import annotations

import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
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


class ParallelRunTest(RunTest):
    """``--jobs`` runs each module in a subprocess of its own (ADR-0108)."""

    PRINT_HOME = (
        "import os, unittest\n"
        "class T(unittest.TestCase):\n"
        "    def test_home(self):\n"
        "        print('HOME=' + os.environ['HOME'] + ' TMP=' + os.environ.get('TMPDIR', ''))\n"
        "        self.assertTrue(os.path.isdir(os.environ['HOME']))\n")

    def test_every_module_runs_and_is_timed(self):
        modules = {f"test_m{i}": self.PASSING for i in range(5)}
        proc, data = self._run(modules, "--shard", "1", "--total", "1", "--jobs", "3")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(sorted(data), sorted(modules))
        self.assertEqual(proc.stdout.count("ok     test_m"), 5)

    def test_a_failing_module_fails_the_shard_and_prints_its_log(self):
        modules = {"test_a": self.PASSING, "test_b": self.FAILING, "test_c": self.PASSING}
        proc, data = self._run(modules, "--shard", "1", "--total", "1", "--jobs", "2")
        self.assertEqual(proc.returncode, 1)
        self.assertIn("FAILED test_b", proc.stdout)
        self.assertIn("boom", proc.stdout)
        self.assertIn("1 module(s) failed: test_b", proc.stdout)
        self.assertEqual(sorted(data), ["test_a", "test_b", "test_c"])

    def test_an_unimportable_module_fails_the_shard(self):
        proc, _ = self._run({"test_a": "raise ImportError('nope')\n", "test_b": self.PASSING},
                            "--shard", "1", "--total", "1", "--jobs", "2")
        self.assertEqual(proc.returncode, 1)

    def test_each_module_gets_a_home_and_temp_directory_of_its_own(self):
        proc, _ = self._run({"test_a": self.PRINT_HOME, "test_b": self.PRINT_HOME},
                            "--shard", "1", "--total", "1", "--jobs", "2")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        # A passing module's output is not printed, so read the homes from a failing run instead.
        failing = self.PRINT_HOME + "        self.fail('show')\n"
        proc, _ = self._run({"test_a": failing, "test_b": failing}, "--shard", "1", "--total", "1", "--jobs", "2")
        homes = re.findall(r"HOME=(\S+)", proc.stdout)
        self.assertEqual(len(homes), 2)
        self.assertEqual(len(set(homes)), 2)

    def test_a_module_over_its_timeout_is_killed_and_fails_the_shard(self):
        hang = "import time, unittest\nclass T(unittest.TestCase):\n    def test_hang(self):\n        time.sleep(60)\n"
        proc, _ = self._run({"test_a": hang, "test_b": self.PASSING}, "--shard", "1", "--total", "1",
                            "--jobs", "2", "--module-timeout", "3")
        self.assertEqual(proc.returncode, 1)
        self.assertIn("timed out after 3s", proc.stdout)
        self.assertIn("ok     test_b", proc.stdout)

    def test_the_isolated_environment_redirects_every_home_and_stays_short(self):
        with tempfile.TemporaryDirectory() as tmp:
            env = shards._isolated_env(Path(tmp) / "e")
        for key in ("HOME", "USERPROFILE", "TMPDIR", "TEMP", "TMP", "XDG_CONFIG_HOME", "XDG_DATA_HOME",
                    "XDG_CACHE_HOME", "XDG_STATE_HOME"):
            self.assertTrue(env[key].startswith(tmp), key)
        self.assertLessEqual(max(len(env[key]) - len(tmp) for key in ("HOME", "TMPDIR", "XDG_STATE_HOME")), 16)

    def test_git_background_maintenance_is_off_for_a_module(self):
        with tempfile.TemporaryDirectory() as tmp:
            env = shards._isolated_env(Path(tmp) / "e")
            for key in [k for k in env if k.startswith("GIT_")]:
                del env[key]
            env["GIT_CONFIG_NOSYSTEM"] = "1"
            for name, expected in (("maintenance.auto", "false"), ("gc.auto", "0"), ("gc.autoDetach", "false")):
                value = subprocess.check_output(["git", "config", "--get", name], cwd=tmp, env=env, text=True)
                self.assertEqual(value.strip(), expected, name)

    def test_no_bytecode_is_written_next_to_the_sources(self):
        # A sibling module may be copying the tree; a `.pyc` renamed under it breaks the copy.
        body = (
            "import os, subprocess, sys, unittest\n"
            "here = os.path.dirname(os.path.abspath(__file__))\n"
            "class T(unittest.TestCase):\n"
            "    def test_imports(self):\n"
            "        sys.dont_write_bytecode = False\n"
            "        import helper_in_process\n"
            "        env = dict(os.environ)\n"
            "        env.pop('PYTHONDONTWRITEBYTECODE', None)\n"
            "        subprocess.check_call([sys.executable, '-c', 'import helper_child'], cwd=here, env=env)\n"
            "        self.assertFalse(os.path.exists(os.path.join(here, '__pycache__')))\n"
        )
        modules = {"test_a": body, "test_b": self.PASSING, "helper_in_process": "X = 1\n", "helper_child": "X = 1\n"}
        proc, _ = self._run(modules, "--shard", "1", "--total", "1", "--jobs", "2")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)

    def test_warm_bytecode_compiles_in_place_so_an_interpreter_without_the_prefix_writes_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            _write_modules(tmp, {"helper": "X = 1\n"})
            env = {key: value for key, value in os.environ.items()
                   if key not in ("PYTHONPYCACHEPREFIX", "PYTHONDONTWRITEBYTECODE", "PYTHONPATH")}
            # Asked of a child without the prefix: in place on most builds, elsewhere on Apple's.
            where = "import importlib.util, sys; print(importlib.util.cache_from_source(sys.argv[1]))"
            cached = Path(subprocess.check_output(
                [sys.executable, "-c", where, str(Path(tmp).resolve() / "helper.py")],
                env=env, text=True).strip())
            shards.warm_bytecode(Path(tmp).resolve())
            before = cached.stat().st_mtime_ns
            subprocess.run([sys.executable, "-c", "import helper"], cwd=str(Path(tmp).resolve()),
                           env=env, check=True)
            self.assertEqual(cached.stat().st_mtime_ns, before)

    def test_jobs_one_keeps_the_single_process_run(self):
        proc, data = self._run({"test_a": self.PASSING}, "--shard", "1", "--total", "1", "--jobs", "1")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertNotIn("ok     test_a", proc.stdout)
        self.assertEqual(list(data), ["test_a"])

    def test_jobs_must_be_positive_or_auto(self):
        proc, _ = self._run({"test_a": self.PASSING}, "--shard", "1", "--total", "1", "--jobs", "0")
        self.assertNotEqual(proc.returncode, 0)
        self.assertGreaterEqual(shards.resolve_jobs("auto"), 1)
        self.assertLessEqual(shards.resolve_jobs("auto"), shards.MAX_AUTO_JOBS)
        self.assertEqual(shards.resolve_jobs("3"), 3)


class ModuleIsolationTest(unittest.TestCase):
    """``--jobs`` gives every module an interpreter of its own, so none may lean on the
    ``sys.path`` another module set up (``devteam`` is importable only via ``devteam_support``)."""

    def test_every_test_module_imports_in_a_fresh_interpreter(self):
        code = (
            "import sys, unittest\n"
            f"sys.path.insert(0, {str(shards.TESTS_DIR)!r}); sys.path.append({str(REPO_ROOT)!r})\n"
            "try:\n    __import__(sys.argv[1])\n"
            "except unittest.SkipTest:\n    pass\n"
        )
        env = {key: value for key, value in os.environ.items() if key != "PYTHONPATH"}

        def check(name):
            proc = subprocess.run([sys.executable, "-c", code, name], cwd=str(REPO_ROOT), env=env,
                                  stdin=subprocess.DEVNULL, capture_output=True, text=True,
                                  errors="replace", timeout=120)
            last = (proc.stderr.strip().splitlines() or ["exit %d" % proc.returncode])[-1]
            return None if proc.returncode == 0 else f"{name}: {last}"

        with ThreadPoolExecutor(max_workers=4) as pool:
            broken = [line for line in pool.map(check, shards.discover_modules()) if line]
        self.assertEqual(broken, [], "\n".join(broken))


class OsTimingsTest(unittest.TestCase):
    def test_the_os_key_names_the_three_runner_systems(self):
        self.assertEqual([shards.os_key(name) for name in ("Linux", "Windows", "Darwin")],
                         ["ubuntu", "windows", "macos"])
        self.assertEqual(shards.os_key("Plan9"), "ubuntu")

    def test_the_timings_file_of_the_os_wins_and_the_shared_one_is_the_fallback(self):
        with tempfile.TemporaryDirectory() as tmp:
            shared = Path(tmp) / "python-timings.json"
            shared.write_text("{}", encoding="utf-8")
            (Path(tmp) / "python-timings-windows.json").write_text("{}", encoding="utf-8")
            original = shards.TIMINGS_FILE
            shards.TIMINGS_FILE = shared
            try:
                self.assertEqual(shards.default_timings_path("Windows").name, "python-timings-windows.json")
                self.assertEqual(shards.default_timings_path("Darwin"), shared)
            finally:
                shards.TIMINGS_FILE = original

    def test_each_os_has_committed_timings_for_most_modules(self):
        modules = set(shards.discover_modules())
        for name in ("ubuntu", "windows", "macos"):
            with self.subTest(os=name):
                path = TIMINGS.with_name(f"python-timings-{name}.json")
                data = shards.load_timings(path)
                self.assertTrue(data, f"{path.name} is missing or empty")
                self.assertGreaterEqual(len(modules & set(data)) / len(modules), 0.8,
                                        "refresh the file from a recent run's timings artifacts")

    def test_the_three_shards_of_each_os_are_balanced_by_that_os_timings(self):
        for name in ("ubuntu", "windows", "macos"):
            with self.subTest(os=name):
                path = TIMINGS.with_name(f"python-timings-{name}.json")
                timings = shards.load_timings(path)
                modules = [m for m in shards.discover_modules() if m in timings]
                loads = [sum(timings[m] for m in shard) for shard in shards.partition(modules, timings, 3)]
                self.assertLess(max(loads) / min(loads), 1.15)


class WorkflowContractTest(unittest.TestCase):
    """What the workflow and the gate script rely on, read as text."""

    @classmethod
    def setUpClass(cls):
        cls.workflow = WORKFLOW.read_text(encoding="utf-8")
        cls.script = (REPO_ROOT / ".github" / "scripts" / "ci" / "03-python.sh").read_text(encoding="utf-8")

    def test_the_matrix_has_three_shards_and_the_runner_total_matches(self):
        python = self.workflow[self.workflow.index("\n  python:\n"):].split("\n  python-gate:", 1)[0]
        self.assertEqual(re.findall(r"(?m)^        shard: (.+)$", python), ["[1, 2, 3]"])
        self.assertEqual(re.findall(r"PY_SHARDS: (.+)", self.workflow), ['"3"'])
        self.assertEqual(re.findall(r"shard \$\{\{ matrix\.shard \}\}/(\d+)", python), ["3", "3"])
        self.assertRegex(self.workflow, r"PY_JOBS: auto")
        self.assertRegex(python, r"timeout-minutes: \d+")
        self.assertEqual(sorted(re.findall(r"python: \"3\.9\"\n\s+shard: (\d)", python)), ["1", "2", "3"])
        for name in ("name: python-timings-", "PY_TIMINGS_OUT: "):
            line = re.search(re.escape(name) + r".*", python).group(0)
            for key in ("matrix.os", "matrix.python", "matrix.shard"):
                self.assertIn(key, line)

    def test_the_floor_runs_on_the_pinned_ubuntu_image(self):
        python = self.workflow[self.workflow.index("\n  python:\n"):].split("\n  python-gate:", 1)[0]
        self.assertEqual(re.findall(r"(?m)^        os: (.+)$", python), ["[windows-latest, macos-latest]"])
        self.assertEqual(re.findall(r"- os: ([\w.-]+)\n\s+python: \"3\.9\"", python), ["ubuntu-24.04"] * 3)
        runners = re.findall(r"(?m)^\s*(?:-\s*)?(?:os|runs-on):\s*(.+)$", python)
        self.assertEqual({v for v in runners if "ubuntu" in v}, {"ubuntu-24.04"})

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
