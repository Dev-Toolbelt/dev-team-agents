"""Public parser boundaries for the machine-local sprint scheduler."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import devteam_support  # noqa: E402,F401  (puts scripts/lib on sys.path for `devteam`)

from devteam import cli
from devteam.errors import UsageError


class SprintRunParserTest(unittest.TestCase):
    def parse(self, *argv):
        return cli.build_parser().parse_args(list(argv))

    def test_safe_child_commands_accept_no_identity_authority(self):
        attached = self.parse("sprint-run", "attach", "so-demo", "demo-sprint-1", "--key", "fork-1")
        admitted = self.parse("sprint-run", "admit", "so-demo", "demo-sprint-1")
        self.assertEqual(attached.sprint_run_cmd, "attach")
        self.assertEqual(admitted.sprint_run_cmd, "admit")
        with self.assertRaises(UsageError):
            self.parse("sprint-run", "attach", "so-demo", "demo-sprint-1", "--key", "fork-1", "--thread", "spoofed")

    def test_integrate_has_no_authorization_bypass(self):
        parsed = self.parse("sprint-run", "integrate", "so-demo", "demo-sprint-1", "--key", "merge-1")
        self.assertEqual(parsed.key, "merge-1")
        with self.assertRaises(UsageError):
            self.parse("sprint-run", "integrate", "so-demo", "demo-sprint-1", "--key", "merge-1", "--authorized")

    def test_manifest_and_graph_are_public_read_side_commands(self):
        manifest = self.parse("sprint-run", "manifest", "--base", "main", "--scope", "demo",
                              "--max-parallel", "4", "--budget-hours", "6")
        graph = self.parse("backlog", "graph", "demo")
        self.assertEqual((manifest.sprint_run_cmd, manifest.base, manifest.budget_hours), ("manifest", "main", 6.0))
        self.assertEqual((graph.backlog_cmd, graph.scope), ("graph", "demo"))
