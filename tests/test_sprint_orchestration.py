"""Focused scheduler state and integration checks."""

from __future__ import annotations

import os
import subprocess
import sys
import unittest
import unittest.mock
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from devteam_support import StoreTestCase  # noqa: E402
from devteam import sprint_orchestration  # noqa: E402
from devteam.errors import ConflictError  # noqa: E402


ENV = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@e", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@e")


def git(root, *args):
    return subprocess.run(["git", *args], cwd=str(root), env=ENV, text=True, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, check=True).stdout.strip()


class SprintOrchestrationTest(StoreTestCase):
    def setUp(self):
        super().setUp()
        patcher = unittest.mock.patch("devteam.sprint_orchestration._grant_live", return_value=True)
        patcher.start(); self.addCleanup(patcher.stop)
        intent_patcher = unittest.mock.patch("devteam.sprint_consent.prepare_fork_intent", return_value={"intent_id": "native-1", "state": "pending"})
        intent_patcher.start(); self.addCleanup(intent_patcher.stop)
        self.install_version("3.0.0", activate=True)
        self.root = self.new_project()
        self.run_cli("bind", str(self.root))
        git(self.root, "branch", "-M", "main")
        (self.root / "plan.txt").write_text("base", encoding="utf-8")
        git(self.root, "add", "-A"); git(self.root, "commit", "-qm", "base")
        self.graph = {"revision": "g1", "scope": "demo", "errors": [], "nodes": [
            {"id": "demo-sprint-1", "prerequisites": [], "conflicts": []},
            {"id": "demo-sprint-2", "prerequisites": ["demo-sprint-1"], "conflicts": []},
            {"id": "demo-sprint-3", "prerequisites": [], "conflicts": []},
        ], "conflicts": [{"left": "demo-sprint-1", "right": "demo-sprint-3"}]}
        graph_patcher = unittest.mock.patch("devteam.backlog.sprint_graph", return_value=self.graph)
        graph_patcher.start(); self.addCleanup(graph_patcher.stop)
        self.record = sprint_orchestration.create(self.root, parent_session="parent", base_branch="main", graph=self.graph,
                                                   grant_id="sg-test", integration_mode="merge-locally-after-quality-gate", max_parallel=2)

    def test_ready_respects_integrated_prerequisites_and_conflicts(self):
        ready = sprint_orchestration.ready(self.root, self.record["id"])
        self.assertEqual(ready["ready"], ["demo-sprint-1"])
        # Integration, unlike a task Done status, is the only predecessor proof.
        state = sprint_orchestration.get(self.root, self.record["id"])
        head = git(self.root, "rev-parse", "HEAD")
        state["sprints"]["demo-sprint-1"].update(
            state="integrated", integrated_commit=head,
            integration_receipt={"expected_base": head, "target": head, "commit": head},
        )
        from devteam import jsonio
        jsonio.write_json_atomic(sprint_orchestration._path(self.root, self.record["id"]), state)
        self.assertIn("demo-sprint-2", sprint_orchestration.ready(self.root, self.record["id"])["ready"])

    def test_child_admission_requires_exact_native_identity(self):
        run = self.record["id"]
        sprint_orchestration.intent(self.root, run, "demo-sprint-1", "fork", "fork-a")
        sprint_orchestration.attach_fork(self.root, run, "demo-sprint-1", "fork-a", thread_id="child", worktree=str(self.root), branch="main")
        with self.assertRaises(ConflictError):
            sprint_orchestration.admit_child(self.root, run, "demo-sprint-1", session_id="parent", thread_id="child", worktree=str(self.root), branch="main")
        admitted = sprint_orchestration.admit_child(self.root, run, "demo-sprint-1", session_id="child", thread_id="child", worktree=str(self.root), branch="main")
        self.assertEqual(admitted["authorizations"], [])

    def test_cancel_between_capture_and_final_attach_cannot_resurrect_sprint(self):
        run, sprint = self.record["id"], "demo-sprint-1"
        sprint_orchestration.intent(self.root, run, sprint, "fork", "fork-a")
        child = {"state": "verified", "child_session_id": "child", "worktree": str(self.root)}
        def captured_then_cancelled(*_args):
            sprint_orchestration.cancel(self.root, run, sprint=sprint)
            return child
        with unittest.mock.patch("devteam.sprint_consent.verified_child_for_sprint",
                                 side_effect=captured_then_cancelled):
            with self.assertRaises(ConflictError):
                sprint_orchestration.attach_captured_fork(self.root, run, sprint, "fork-a")
        self.assertEqual(sprint_orchestration.get(self.root, run)["sprints"][sprint]["state"], "cancelled")

    def test_cancel_between_capture_and_final_admission_cannot_resurrect_sprint(self):
        run, sprint = self.record["id"], "demo-sprint-1"
        sprint_orchestration.intent(self.root, run, sprint, "fork", "fork-a")
        sprint_orchestration.attach_fork(self.root, run, sprint, "fork-a", thread_id="child",
                                         worktree=str(self.root), branch=None)
        child = {"state": "verified", "child_session_id": "child", "worktree": str(self.root)}
        admitted = {"child_session_id": "child", "worktree": str(self.root), "branch": "main",
                    "starting_commit": git(self.root, "rev-parse", "HEAD"), "intent_id": "native-1"}
        def admitted_then_cancelled(*_args):
            sprint_orchestration.cancel(self.root, run, sprint=sprint)
            return admitted
        with unittest.mock.patch("devteam.sprint_consent.verified_child_for_sprint", return_value=child), \
                unittest.mock.patch("devteam.sprint_consent.authorize_child_checkout",
                                    side_effect=admitted_then_cancelled):
            with self.assertRaises(ConflictError):
                sprint_orchestration.authorize_captured_child(self.root, run, sprint)
        self.assertEqual(sprint_orchestration.get(self.root, run)["sprints"][sprint]["state"], "cancelled")

    def test_integration_requires_reviewed_head_on_clean_base(self):
        run = self.record["id"]
        sprint_orchestration.intent(self.root, run, "demo-sprint-1", "fork", "fork-a")
        sprint_orchestration.attach_fork(self.root, run, "demo-sprint-1", "fork-a", thread_id="child", worktree=str(self.root), branch="main")
        sprint_orchestration.admit_child(self.root, run, "demo-sprint-1", session_id="child", thread_id="child", worktree=str(self.root), branch="main")
        state = sprint_orchestration.get(self.root, run)
        state["sprints"]["demo-sprint-1"]["starting_commit"] = git(self.root, "rev-parse", "HEAD")
        from devteam import jsonio
        jsonio.write_json_atomic(sprint_orchestration._path(self.root, run), state)
        head = git(self.root, "rev-parse", "HEAD")
        sprint_orchestration.quality(self.root, run, "demo-sprint-1", head, True, evidence=["tests/test-one"])
        self.assertEqual(git(self.root, "status", "--porcelain"), "")
        result = sprint_orchestration.integrate(self.root, run, "demo-sprint-1", "merge-a")
        self.assertEqual(result["record"]["sprints"]["demo-sprint-1"]["state"], "integrated")
