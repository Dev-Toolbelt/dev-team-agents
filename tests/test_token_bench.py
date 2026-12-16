"""Checks for the dev-only benchmark in helpers/token-bench/, on synthetic data only.

No test starts a model session: the end-to-end case puts a fake ``claude`` first on PATH.
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parent.parent
BENCH_DIR = REPO_ROOT / "helpers" / "token-bench"
sys.path.insert(0, str(BENCH_DIR))
sys.path.insert(0, str(REPO_ROOT / "scripts" / "lib"))

import bench  # noqa: E402
from devteam import providers  # noqa: E402
from tokenbench import arms, metrics, runners, stats, tasks  # noqa: E402
from tokenbench.ledger import CapReached, Ledger  # noqa: E402


def assistant(message_id, seconds, write, read, output, content=None, model="claude-sonnet-5-5"):
    return {
        "type": "assistant",
        "timestamp": "2026-01-01T00:{:02d}:{:02d}Z".format(seconds // 60, seconds % 60),
        "message": {
            "id": message_id, "model": model, "content": content or [],
            "usage": {"input_tokens": 0, "cache_creation_input_tokens": write,
                      "cache_read_input_tokens": read, "output_tokens": output},
        },
    }


def tool_round(call_id, name, data, is_error=False):
    return [
        {"type": "assistant", "message": {"content": [{"type": "tool_use", "id": call_id, "name": name, "input": data}]}},
        {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": call_id, "is_error": is_error}]}},
    ]


class TempDirCase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="token-bench-test-")).resolve()
        self.addCleanup(shutil.rmtree, str(self.tmp), True)


class LedgerTests(TempDirCase):
    def test_reservation_counts_as_spent_until_settled(self):
        ledger = Ledger(self.tmp / "ledger.json", cap=20)
        entry, budget = ledger.reserve("a", wanted=12, minimum=4)
        self.assertEqual(budget, 12)
        self.assertEqual(ledger.spent(), 12)
        ledger.settle(entry, 3.5)
        self.assertEqual(ledger.spent(), 3.5)

    def test_unmeasured_run_keeps_its_reservation(self):
        ledger = Ledger(self.tmp / "ledger.json", cap=20)
        entry, _ = ledger.reserve("a", wanted=12, minimum=4)
        ledger.settle(entry, None)
        self.assertEqual(Ledger(self.tmp / "ledger.json", cap=20).spent(), 12)

    def test_budget_shrinks_to_what_remains_then_refuses(self):
        ledger = Ledger(self.tmp / "ledger.json", cap=20)
        ledger.reserve("a", wanted=12, minimum=4)
        _, budget = ledger.reserve("b", wanted=12, minimum=4)
        self.assertEqual(budget, 8)
        with self.assertRaises(CapReached):
            ledger.reserve("c", wanted=12, minimum=4)

    def test_corrupt_ledger_does_not_reopen_the_cap(self):
        path = self.tmp / "ledger.json"
        path.write_text("{", encoding="utf-8")
        with self.assertRaises(ValueError):
            Ledger(path, cap=20).reserve("a", wanted=1, minimum=1)


class MetricsTests(TempDirCase):
    def test_duplicate_blocks_of_one_message_are_one_request(self):
        rows = [assistant("m1", 0, 1000, 0, 5), assistant("m1", 1, 1000, 0, 40)]
        requests = metrics.requests_of(rows)
        self.assertEqual(len(requests), 1)
        self.assertEqual(requests[0]["output"], 40)

    def test_cost_uses_the_plan_rates(self):
        request = metrics.requests_of([assistant("m1", 0, 1000000, 1000000, 1000000)])[0]
        self.assertAlmostEqual(metrics.request_cost(request), 2.5 + 0.2 + 10.0)
        request["model"] = "claude-opus-5-5"
        self.assertAlmostEqual(metrics.request_cost(request), 2 * (2.5 + 0.2 + 10.0))

    def test_unknown_model_is_not_free(self):
        span = metrics.span_metrics("x", [assistant("m1", 0, 1000, 0, 10, model="mystery-1")])
        self.assertGreater(span["cost_usd"], 0)
        self.assertEqual(span["unpriced_models"], ["mystery-1"])

    def test_cold_cost_ignores_a_warm_first_prefix(self):
        warm = metrics.requests_of([assistant("m1", 0, 10000, 40000, 10)])
        cold = metrics.requests_of([assistant("m1", 0, 50000, 0, 10)])
        self.assertAlmostEqual(metrics.cold_first_cost(warm), metrics.cold_first_cost(cold))

    def test_rewrite_needs_both_an_expired_gap_and_a_lost_prefix(self):
        def count(gap, write, read):
            return metrics.count_rewrites(metrics.requests_of(
                [assistant("m1", 0, 100000, 0, 10), assistant("m2", gap, write, read, 10)]))

        self.assertEqual(count(400, 101000, 0), 1)
        self.assertEqual(count(400, 1000, 100000), 0)
        self.assertEqual(count(30, 101000, 0), 0)

    def test_skill_loads_by_every_route_and_failures(self):
        rows = (
            tool_round("1", "Skill", {"skill": "devteam:reviewer-base"})
            + tool_round("2", "Read", {"file_path": "/p/.claude/skills/review-result/SKILL.md"})
            + tool_round("3", "Bash", {"command": "cat /core/skills/shared/spec-gate/SKILL.md"})
            + tool_round("4", "Read", {"file_path": "skills/shared/output-format/SKILL.md"}, is_error=True)
        )
        loaded, failed = metrics.skill_loads(rows)
        self.assertEqual(loaded, {"reviewer-base", "review-result", "spec-gate"})
        self.assertEqual(failed, 1)

    def test_collect_session_reads_main_and_subagents(self):
        project = self.tmp / "-slug"
        subdir = project / "sess" / "subagents"
        subdir.mkdir(parents=True)

        def dump(path, rows):
            path.write_text("\n".join(json.dumps(row) for row in rows), encoding="utf-8")

        dump(project / "sess.jsonl", [assistant("m1", 0, 1000, 0, 10)])
        dump(subdir / "agent-a.jsonl", [assistant("a1", 0, 50000, 0, 10)]
             + tool_round("1", "Skill", {"skill": "reviewer-base"}))
        dump(subdir / "agent-b.jsonl", [assistant("b1", 0, 40000, 0, 10)])
        for name in ("a", "b"):
            (subdir / "agent-{}.meta.json".format(name)).write_text(
                json.dumps({"agentType": "code-reviewer"}), encoding="utf-8")

        spans, _, sent = metrics.collect_session(self.tmp, "sess")
        summary = metrics.summarize(spans, sent, ["reviewer-base", "review-result"])
        self.assertEqual(summary["subagent_spans"], 2)
        self.assertEqual(summary["first_request_tokens"], 45000)
        self.assertEqual(summary["skill_compliance"], 0.5)
        self.assertEqual(summary["rework"], 1)
        self.assertIsNone(metrics.collect_session(self.tmp, "other"))


class StatsTests(unittest.TestCase):
    def test_geomean_ratio_and_interval(self):
        before = {"t{}".format(i): [10.0, 12.0] for i in range(8)}
        after = {"t{}".format(i): [5.0, 6.0] for i in range(8)}
        result = stats.ratio_summary(before, after, samples=500)
        self.assertAlmostEqual(result["geomean_ratio"], 0.5)
        low, high = result["ci95"]
        self.assertLessEqual(low, 0.5)
        self.assertGreaterEqual(high, 0.5)

    def test_bootstrap_is_deterministic(self):
        before, after = {"a": [1.0, 3.0], "b": [2.0, 5.0]}, {"a": [2.0, 2.5], "b": [1.0, 4.0]}
        self.assertEqual(stats.ratio_summary(before, after, samples=300),
                         stats.ratio_summary(before, after, samples=300))

    def test_zero_medians_are_skipped(self):
        result = stats.ratio_summary({"a": [0.0]}, {"a": [1.0]}, samples=10)
        self.assertEqual(result["skipped"], ["a"])

    def test_sign_test_is_exact(self):
        self.assertAlmostEqual(stats.sign_test([(2, 1)] * 8)["p"], 2 / 256)
        self.assertEqual(stats.sign_test([(1, 1)])["p"], 1.0)


class FixtureTests(TempDirCase):
    def setUp(self):
        super().setUp()
        self.tasks = {task["id"]: task for task in tasks.load_tasks()}

    def test_there_are_eight_tasks_with_the_planned_shape(self):
        commands = sorted(task["command"] for task in self.tasks.values())
        self.assertEqual(commands, sorted(
            ["review", "review", "security", "architect", "backend", "frontend", "qa", "tester"]))

    def test_every_defect_names_an_existing_file(self):
        for task in self.tasks.values():
            project = tasks.materialize(task, self.tmp / task["id"])
            names = {path.name for path in project.rglob("*") if ".git" not in path.parts}
            for defect in task.get("defects", []):
                self.assertIn(defect["file"], names, task["id"])

    def test_materialized_history_is_reproducible(self):
        task = self.tasks["01-review-backend"]
        heads = {tasks._git(tasks.materialize(task, self.tmp / name), "rev-parse", "HEAD") for name in ("x", "y")}
        self.assertEqual(len(heads), 1)

    def test_recall_needs_the_file_and_a_pattern(self):
        defects = self.tasks["03-security-review"]["defects"]
        both = ["| BLOCKING | invoices.py:4 | SQL injection via status |\n| BLOCKING | invoices.py:12 | IDOR on get_invoice |"]
        self.assertEqual(tasks.defect_recall(defects, both), {"sql-injection": True, "idor": True})
        self.assertEqual(tasks.defect_recall(defects, ["SQL injection somewhere"])["sql-injection"], False)
        self.assertEqual(tasks.defect_recall(defects, ["invoices.py looks fine"])["idor"], False)

    def test_backend_checks_reject_the_bug_and_accept_the_fix(self):
        task = self.tasks["05-backend-fix"]
        project = tasks.materialize(task, self.tmp / "p")
        self.assertFalse(tasks.run_hidden_checks(task, project)["combined-and-garbage"])
        tasks._copy_tree(task["dir"] / "hidden" / "solution", project)
        self.assertTrue(all(tasks.run_hidden_checks(task, project).values()))

    @unittest.skipUnless(shutil.which("node"), "node is not installed")
    def test_frontend_check_rejects_the_base_and_accepts_the_solution(self):
        task = self.tasks["06-frontend-change"]
        project = tasks.materialize(task, self.tmp / "p")
        self.assertFalse(tasks.run_hidden_checks(task, project)["format-money"])
        tasks._copy_tree(task["dir"] / "hidden" / "solution", project)
        self.assertTrue(tasks.run_hidden_checks(task, project)["format-money"])

    def test_test_writing_checks_score_mutants_only_when_the_gate_passes(self):
        task = self.tasks["08-test-writing"]
        project = tasks.materialize(task, self.tmp / "p")
        self.assertFalse(any(tasks.run_hidden_checks(task, project).values()))
        (project / "tests" / "test_slugify.py").write_text(
            "import unittest\n"
            "from content.slugify import slugify\n\n\n"
            "class T(unittest.TestCase):\n"
            "    def test_all(self):\n"
            "        self.assertEqual(slugify('Caf\\u00e9 Bar'), 'cafe-bar')\n"
            "        self.assertEqual(slugify('abc def', max_length=4), 'abc')\n"
            "        with self.assertRaises(ValueError):\n"
            "            slugify('!!!')\n",
            encoding="utf-8",
        )
        self.assertTrue(all(tasks.run_hidden_checks(task, project).values()))


RESULT_FIXTURES = {
    "claude": (
        [{"type": "result", "result": "done", "total_cost_usd": 1.25,
          "usage": {"input_tokens": 3, "output_tokens": 7, "cache_read_input_tokens": 11, "cache_creation_input_tokens": 13}}],
        {"input": 3, "output": 7, "cache_read": 11, "cache_write": 13}, 1.25,
    ),
    "codex": (
        [{"type": "item.completed", "item": {"type": "agent_message", "text": "done"}},
         {"type": "turn.completed", "usage": {"input_tokens": 14, "cached_input_tokens": 11, "output_tokens": 7}}],
        {"input": 3, "output": 7, "cache_read": 11, "cache_write": 0}, None,
    ),
    "opencode": (
        [{"type": "text", "part": {"text": "done"}},
         {"type": "step_finish", "part": {"cost": 0.5, "tokens": {"input": 3, "output": 7, "cache": {"read": 11, "write": 13}}}}],
        {"input": 3, "output": 7, "cache_read": 11, "cache_write": 13}, 0.5,
    ),
}


class RunnerTests(unittest.TestCase):
    task = {"command": "review", "args": "backend: look"}

    def test_every_provider_has_a_fixture(self):
        self.assertEqual(set(RESULT_FIXTURES), set(providers.ALL_PROVIDERS))

    def test_every_provider_builds_an_unattended_argv(self):
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                argv = runners.argv(provider, self.task, "id", 5.0, "/core", [])
                self.assertEqual(argv[0], provider)
                self.assertTrue(any(runners.UNATTENDED_MARKER in part for part in argv))

    def test_every_provider_stream_is_parsed(self):
        for provider in providers.ALL_PROVIDERS:
            events, usage, cost = RESULT_FIXTURES[provider]
            with self.subTest(provider=provider):
                parsed = runners.parse_events(provider, [json.dumps(e) for e in events] + ["not json"])
                self.assertEqual(parsed, {"usage": usage, "cost_usd": cost, "text": "done", "error": None})

    def test_claude_argv_carries_the_per_run_budget(self):
        argv = runners.argv("claude", self.task, "id", 7.5, "/core", [])
        self.assertEqual(argv[argv.index("--max-budget-usd") + 1], "7.50")

    def test_child_env_points_at_the_throwaway_store(self):
        with mock.patch.dict(os.environ, {"DEVTEAM_HOME": "/live", "CLAUDECODE": "1", "PATH": "/bin"}):
            env = runners.child_env("claude", "/tmp/store", "/tmp/shim")
        self.assertEqual(env["DEVTEAM_HOME"], "/tmp/store")
        self.assertNotIn("CLAUDECODE", env)
        self.assertTrue(env["PATH"].startswith("/tmp/shim"))


class ScheduleTests(unittest.TestCase):
    def test_arms_are_adjacent_and_alternate(self):
        plan = bench.schedule(["a", "b"], ["t1", "t2"], reps=2)
        self.assertEqual(plan, [
            (1, "t1", "a"), (1, "t1", "b"), (1, "t2", "b"), (1, "t2", "a"),
            (2, "t1", "b"), (2, "t1", "a"), (2, "t2", "a"), (2, "t2", "b"),
        ])


class DryRunTests(TempDirCase):
    def test_dry_run_launches_nothing(self):
        out = io.StringIO()
        with mock.patch.object(arms, "resolve", return_value=("base", "a" * 40)), \
                mock.patch.object(bench, "launch", side_effect=AssertionError("launched")), \
                mock.patch.object(arms, "prepare", side_effect=AssertionError("prepared")), \
                contextlib.redirect_stdout(out):
            code = bench.main(["run", "--arm", "base=x", "--dry-run", "--out", str(self.tmp)])
        self.assertEqual(code, 0)
        self.assertIn("runs to launch: 16", out.getvalue())
        self.assertIn("nothing was launched", out.getvalue())
        self.assertEqual(list(self.tmp.iterdir()), [])


FAKE_CLAUDE = '''#!/usr/bin/env python3
import json, os, sys
from pathlib import Path
if "--version" in sys.argv:
    print("0.0.0 (fake)")
    raise SystemExit
assert os.path.realpath(os.environ["DEVTEAM_HOME"]).startswith(os.path.realpath({root!r}))
assert Path(".claude/commands/devteam").exists(), "project is not bound"
session = sys.argv[sys.argv.index("--session-id") + 1]
base = Path(os.environ["CLAUDE_CONFIG_DIR"]) / "projects" / "-fake"
sub = base / session / "subagents"
sub.mkdir(parents=True)
def row(mid, text):
    return json.dumps({{"type": "assistant", "timestamp": "2026-01-01T00:00:00Z", "message": {{
        "id": mid, "model": "claude-sonnet-5-5", "content": [{{"type": "text", "text": text}}],
        "usage": {{"input_tokens": 10, "cache_creation_input_tokens": 100000, "output_tokens": 1000}}}}}})
(base / (session + ".jsonl")).write_text(row("m", "relayed"))
(sub / "agent-1.jsonl").write_text(row("a", "invoices.py has a SQL injection"))
(sub / "agent-1.meta.json").write_text(json.dumps({{"agentType": "security-specialist"}}))
print(json.dumps({{"type": "result", "result": "done", "total_cost_usd": 0.75, "usage": {{}}}}))
'''


@unittest.skipUnless(os.name == "posix" and shutil.which("git"), "needs POSIX and git")
class EndToEndTests(TempDirCase):
    """One run against a real bind of HEAD, with a fake ``claude`` standing in for the model."""

    def setUp(self):
        super().setUp()
        bin_dir = self.tmp / "bin"
        bin_dir.mkdir()
        fake = bin_dir / "claude"
        fake.write_text(FAKE_CLAUDE.format(root=str(self.tmp)), encoding="utf-8")
        fake.chmod(0o755)
        patcher = mock.patch.dict(os.environ, {
            "PATH": str(bin_dir) + os.pathsep + os.environ.get("PATH", ""),
            "CLAUDE_CONFIG_DIR": str(self.tmp / "claude-config"),
            "DEVTEAM_HOME": str(self.tmp / "must-stay-unused"),
        })
        patcher.start()
        self.addCleanup(patcher.stop)
        self.out = self.tmp / "results"

    def run_bench(self, cap):
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            code = bench.main([
                "run", "--arm", "head=HEAD", "--reps", "2", "--tasks", "03-security-review",
                "--cap", str(cap), "--per-run-cap", "6", "--out", str(self.out),
                "--workdir", str(self.tmp / "work"),
            ])
        return code, stdout.getvalue()

    def test_run_record_cap_and_resume(self):
        code, output = self.run_bench(cap=6.5)
        self.assertEqual(code, 3, output)
        self.assertIn("PARKED  head/03-security-review#2", output)
        records = bench.load_records(self.out, "claude")
        self.assertEqual(len(records), 1)
        record = records[0]
        self.assertEqual(record["status"], "ok")
        self.assertEqual(record["summary"]["subagent_spans"], 1)
        self.assertEqual(record["defects"], {"sql-injection": True, "idor": False})
        self.assertEqual(Ledger(self.out / "ledger.json", 6.5).spent(), 0.75)
        self.assertFalse((self.tmp / "must-stay-unused").exists())

        code, output = self.run_bench(cap=20)
        self.assertEqual(code, 0, output)
        self.assertEqual(len(bench.load_records(self.out, "claude")), 2)


class PackagingTests(TempDirCase):
    @unittest.skipUnless(os.name == "posix" and shutil.which("bash"), "needs bash")
    def test_the_harness_is_stripped_from_the_package(self):
        tree = self.tmp / "tree"
        (tree / "helpers" / "token-bench").mkdir(parents=True)
        (tree / "helpers" / "token-bench" / "bench.py").write_text("", encoding="utf-8")
        script = REPO_ROOT / "scripts" / "lib" / "strip-tarball.sh"
        subprocess.run(
            ["bash", "-c", 'source "$1"; apply_strip "$2"', "_", str(script), str(tree)],
            check=True, stdout=subprocess.DEVNULL,
        )
        self.assertFalse((tree / "helpers").exists())


if __name__ == "__main__":
    unittest.main()
