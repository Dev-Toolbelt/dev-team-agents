"""Project-wide sprint dependency and conflict graph."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))

from devteam_support import make_git_project, rmtree  # noqa: E402
from devteam import backlog  # noqa: E402
from devteam.errors import UsageError  # noqa: E402


def sprint_text(depends="none", conflicts="none", runs="none", tasks="", include_graph_fields=True):
    metadata = "**Runs with**: {}\n".format(runs)
    if include_graph_fields:
        metadata += "**Depends on sprints**: {}\n**Conflicts with**: {}\n".format(depends, conflicts)
    return "# Sprint\n\n{}\n## Tasks\n\n{}".format(metadata, tasks)


def task(ident, status="[ ] Pending", depends="none"):
    return "### {} — task\n**Depends on**: {}\n**Status**: {}\n\n".format(ident, depends, status)


class SprintGraphTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="devteam-sprint-graph-"))
        self.addCleanup(rmtree, str(self.tmp), True)
        self.root = make_git_project(self.tmp / "app")
        self.directory = self.root / "docs" / "backlog" / "sprints"
        self.directory.mkdir(parents=True)

    def write(self, stem, text):
        (self.directory / "{}.md".format(stem)).write_text(text, encoding="utf-8")

    def graph(self, scope=None):
        return backlog.sprint_graph(self.root, scope)

    def by_id(self, result):
        return {node["id"]: node for node in result["nodes"]}

    def codes(self, result, key="errors"):
        return [item["code"] for item in result[key]]

    def test_a_diamond_exposes_the_structural_frontier_and_direct_predecessors(self):
        self.write("flow-sprint-1", sprint_text(tasks=task("TASK-001", "[x] Done")))
        self.write("flow-sprint-2", sprint_text("flow-sprint-1", runs="flow-sprint-3", tasks=task("TASK-002")))
        self.write("flow-sprint-3", sprint_text("flow-sprint-1", runs="flow-sprint-2", tasks=task("TASK-003")))
        self.write("flow-sprint-4", sprint_text("flow-sprint-2, flow-sprint-3", tasks=task("TASK-004")))

        result = self.graph()
        nodes = self.by_id(result)
        self.assertEqual(result["schema_version"], 1)
        self.assertEqual(result["readiness_basis"], "structural_only")
        self.assertEqual(nodes["flow-sprint-4"]["prerequisites"], ["flow-sprint-2", "flow-sprint-3"])
        self.assertTrue(nodes["flow-sprint-2"]["structurally_ready"])
        self.assertTrue(nodes["flow-sprint-3"]["structurally_ready"])
        self.assertTrue(nodes["flow-sprint-2"]["selected"])
        self.assertTrue(nodes["flow-sprint-3"]["selected"])
        self.assertEqual(nodes["flow-sprint-4"]["blocked_by"], ["flow-sprint-2", "flow-sprint-3"])
        self.assertEqual(result["errors"], [])

    def test_revision_is_stable_and_changes_with_a_selected_input(self):
        self.write("flow-sprint-1", sprint_text(tasks=task("TASK-001")))
        first = self.graph()["revision"]
        self.assertEqual(first, self.graph()["revision"])
        self.write("flow-sprint-1", sprint_text(tasks=task("TASK-001", "[x] Done")))
        self.assertNotEqual(first, self.graph()["revision"])

    def test_approval_revision_ignores_runtime_fields_but_tracks_task_scope(self):
        original = sprint_text(tasks=task("TASK-001"))
        self.write("flow-sprint-1", original)
        before = self.graph()

        runtime_only = original.replace(
            "**Status**: [ ] Pending",
            "**Status**: [x] Done\n**Started**: 2026-12-12 09:00\n"
            "**Finished**: 2026-12-12 10:00\n**Time spent**: 1h",
        )
        self.write("flow-sprint-1", runtime_only)
        after_runtime = self.graph()
        self.assertNotEqual(before["revision"], after_runtime["revision"])
        self.assertEqual(before["approval_revision"], after_runtime["approval_revision"])

        self.write("flow-sprint-1", runtime_only.replace("TASK-001", "TASK-001 changed", 1))
        self.assertNotEqual(after_runtime["approval_revision"], self.graph()["approval_revision"])

    def test_cross_file_task_dependency_is_an_edge_and_must_be_declared_reachable(self):
        self.write("flow-sprint-1", sprint_text(tasks=task("TASK-001", "[x] Done")))
        self.write("flow-sprint-2", sprint_text("flow-sprint-1", tasks=task("TASK-002", depends="TASK-001")))
        result = self.graph()
        self.assertEqual(
            result["edges"],
            [{"from": "flow-sprint-1", "to": "flow-sprint-2", "sources": ["declared", "task:TASK-002"]}],
        )
        self.assertEqual(result["errors"], [])

        self.write("flow-sprint-2", sprint_text(tasks=task("TASK-002", depends="TASK-001")))
        self.assertIn("task_dependency_not_declared", self.codes(self.graph()))

    def test_cross_file_task_dependencies_participate_in_global_cycles(self):
        self.write("flow-sprint-1", sprint_text(tasks=task("TASK-001", depends="TASK-002")))
        self.write("flow-sprint-2", sprint_text(tasks=task("TASK-002", depends="TASK-001")))
        self.assertIn("dependency_cycle", self.codes(self.graph()))

    def test_missing_self_and_redundant_dependencies_are_reported(self):
        self.write("flow-sprint-1", sprint_text(tasks=task("TASK-001")))
        self.write("flow-sprint-2", sprint_text("flow-sprint-1", tasks=task("TASK-002")))
        self.write("flow-sprint-3", sprint_text("flow-sprint-1, flow-sprint-2", tasks=task("TASK-003")))
        self.write("flow-sprint-4", sprint_text("flow-sprint-4, flow-sprint-99", tasks=task("TASK-004")))
        result = self.graph()
        self.assertIn("self_dependency", self.codes(result))
        self.assertIn("missing_sprint", self.codes(result))
        self.assertIn("redundant_dependency", self.codes(result, "warnings"))

    def test_declared_conflicts_are_symmetric_and_never_selected_together(self):
        self.write("flow-sprint-1", sprint_text(conflicts="flow-sprint-2", tasks=task("TASK-001")))
        self.write("flow-sprint-2", sprint_text(conflicts="flow-sprint-1", tasks=task("TASK-002")))
        result = self.graph()
        selected = [node["id"] for node in result["nodes"] if node["selected"]]
        self.assertEqual(selected, ["flow-sprint-1"])
        self.assertEqual(
            result["conflicts"],
            [{"left": "flow-sprint-1", "right": "flow-sprint-2", "sources": ["declared"]}],
        )

        self.write("flow-sprint-2", sprint_text(tasks=task("TASK-002")))
        self.assertIn("asymmetric_conflict", self.codes(self.graph()))

    def test_legacy_runs_with_remains_a_safe_compatibility_restriction(self):
        self.write(
            "flow-sprint-1",
            sprint_text(runs="flow-sprint-2", tasks=task("TASK-001"), include_graph_fields=False),
        )
        self.write(
            "flow-sprint-2",
            sprint_text(runs="flow-sprint-1", tasks=task("TASK-002"), include_graph_fields=False),
        )
        self.write("flow-sprint-3", sprint_text(runs="none", tasks=task("TASK-003"), include_graph_fields=False))
        result = self.graph()
        pairs = {(item["left"], item["right"]): item["sources"] for item in result["conflicts"]}
        self.assertNotIn(("flow-sprint-1", "flow-sprint-2"), pairs)
        self.assertEqual(pairs[("flow-sprint-1", "flow-sprint-3")], ["legacy-runs-with"])
        self.assertEqual(pairs[("flow-sprint-2", "flow-sprint-3")], ["legacy-runs-with"])
        self.assertEqual({node["metadata_state"] for node in result["nodes"]}, {"legacy"})
        self.assertIn("legacy_metadata", self.codes(result, "warnings"))

    def test_legacy_sequential_sprints_do_not_turn_a_dependency_into_a_conflict(self):
        self.write(
            "flow-sprint-1",
            sprint_text(runs="none", tasks=task("TASK-001", "[x] Done"), include_graph_fields=False),
        )
        self.write(
            "flow-sprint-2",
            sprint_text(runs="none", tasks=task("TASK-002", depends="TASK-001"), include_graph_fields=False),
        )
        result = self.graph()
        self.assertEqual(result["conflicts"], [])
        self.assertNotIn("dependency_conflict", self.codes(result))

    def test_omitted_metadata_is_unknown_but_explicit_none_is_declared_empty(self):
        self.write("flow-sprint-1", sprint_text(tasks=task("TASK-001")))
        self.write("flow-sprint-2", "# Sprint\n\n## Tasks\n\n{}".format(task("TASK-002")))
        nodes = self.by_id(self.graph())
        self.assertEqual(nodes["flow-sprint-1"]["metadata"]["depends_on_sprints"], {"state": "declared", "refs": []})
        self.assertEqual(nodes["flow-sprint-2"]["metadata"]["depends_on_sprints"], {"state": "unknown", "refs": []})

    def test_errors_prevent_the_proposed_frontier_from_being_selected(self):
        self.write("flow-sprint-1", sprint_text("missing-sprint-9", tasks=task("TASK-001")))
        result = self.graph()
        self.assertTrue(self.by_id(result)["flow-sprint-1"]["structurally_ready"])
        self.assertFalse(self.by_id(result)["flow-sprint-1"]["selected"])

    def test_scope_filter_and_validation_are_deterministic(self):
        self.write("flow-sprint-1", sprint_text(tasks=task("TASK-001")))
        self.write("other-sprint-1", sprint_text(tasks=task("TASK-010")))
        self.assertEqual([node["id"] for node in self.graph("flow")["nodes"]], ["flow-sprint-1"])
        with self.assertRaises(UsageError):
            self.graph("../flow")

    def test_a_cross_scope_predecessor_is_visible_but_never_selected_outside_the_approved_scope(self):
        self.write("core-sprint-1", sprint_text(tasks=task("TASK-001")))
        self.write(
            "flow-sprint-1",
            sprint_text("core-sprint-1", tasks=task("TASK-010", depends="TASK-001")),
        )
        result = self.graph("flow")
        nodes = self.by_id(result)
        self.assertEqual(set(nodes), {"core-sprint-1", "flow-sprint-1"})
        self.assertFalse(nodes["core-sprint-1"]["in_scope"])
        self.assertFalse(nodes["core-sprint-1"]["selected"])
        self.assertEqual(nodes["flow-sprint-1"]["blocked_by"], ["core-sprint-1"])
        self.assertFalse(nodes["flow-sprint-1"]["structurally_ready"])

        self.write("core-sprint-1", sprint_text(tasks=task("TASK-001", "[x] Done")))
        nodes = self.by_id(self.graph("flow"))
        self.assertTrue(nodes["flow-sprint-1"]["structurally_ready"])
        self.assertTrue(nodes["flow-sprint-1"]["selected"])


if __name__ == "__main__":
    unittest.main()
