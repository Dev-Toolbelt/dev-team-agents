"""End-to-end scheduler scenarios with real graphs, grants, and Git history."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import unittest
import unittest.mock
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from devteam_support import StoreTestCase  # noqa: E402
from devteam import backlog, sprint_consent, sprint_orchestration  # noqa: E402
from devteam.errors import ConflictError  # noqa: E402


ENV = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@e", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@e")
PARENT = "parent-session"


def git(root, *args):
    return subprocess.run(["git", *args], cwd=str(root), env=ENV, check=True, text=True,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE).stdout.strip()


def sprint(dependencies="none", conflicts="none", task_id="TASK-001", description="work"):
    return "\n".join((
        "# Sprint", "", "**Runs with**: none",
        "**Depends on sprints**: {}".format(dependencies),
        "**Conflicts with**: {}".format(conflicts), "", "## Tasks", "",
        "### {} — {}".format(task_id, description), "**Depends on**: none", "**Status**: [ ] Pending", "",
    ))


class SprintOrchestrationScenarioTest(StoreTestCase):
    def setUp(self):
        super().setUp()
        self.install_version("3.0.0", activate=True)
        self.root = self.new_project()
        self.run_cli("bind", str(self.root))
        if git(self.root, "status", "--porcelain"):
            git(self.root, "add", "-A")
            git(self.root, "commit", "-m", "bound project")
        self.sprints = self.root / "docs" / "backlog" / "sprints"
        self.sprints.mkdir(parents=True)

    def write_sprint(self, name, body):
        (self.sprints / "{}.md".format(name)).write_text(body, encoding="utf-8")

    def create_granted_run(self, scope="flow", max_parallel=3):
        if git(self.root, "status", "--porcelain"):
            git(self.root, "add", "-A")
            git(self.root, "commit", "-m", "approved sprint graph")
        graph = backlog.sprint_graph(self.root, scope)
        self.assertEqual(graph["errors"], [])
        base_head = git(self.root, "rev-parse", "main")
        manifest = sprint_consent.prepare_parent_manifest(
            self.root, scope=scope, graph_revision=graph["approval_revision"], base_branch="main",
            base_head=base_head, max_parallel=max_parallel, budget_hours=8,
        )
        payload = {
            "hook_event_name": "PostToolUse", "session_id": PARENT, "turn_id": "grant-turn",
            "tool_name": "request_user_input", "tool_input": {"questions": [{
                "id": "mode", "question": "Run mode?", "options": [{
                    "label": sprint_consent.LOCAL_MERGE_LABEL, "description": manifest["chooser_text"]
                }]
            }]}, "tool_response": {"answers": {"mode": {"answers": [sprint_consent.LOCAL_MERGE_LABEL]}}},
        }
        self.assertTrue(sprint_consent.capture_parent_consent(self.root, payload)["captured"])
        fingerprint = sprint_orchestration.parent_fingerprint(
            "prepare", self.root, scope, "main", max_parallel, "merge-locally-after-quality-gate",
        )
        self.assertTrue(sprint_consent.claim_parent_action(
            self.root, {"hook_event_name": "PreToolUse", "session_id": PARENT}, "prepare", fingerprint,
        )["claimed"])
        grant = sprint_consent.consume_parent_claim(self.root, "prepare", fingerprint)
        self.assertIsNotNone(grant)
        record = sprint_orchestration.create(
            self.root, parent_session=PARENT, base_branch="main", graph=graph, grant_id=grant["grant_id"],
            integration_mode="merge-locally-after-quality-gate", max_parallel=max_parallel,
        )
        self.assertTrue(sprint_consent.bind_orchestration(self.root, grant["grant_id"], record["id"]))
        return record

    def child_worktree(self, name, content):
        path = self.tmp / name
        git(self.root, "worktree", "add", "-b", "sprint/{}".format(name), str(path), "main")
        (path / "change.txt").write_text(content, encoding="utf-8")
        git(path, "add", "change.txt")
        git(path, "commit", "-m", "sprint change")
        return path

    def review_and_integrate(self, run, sprint_id, worktree, key):
        self.admit_native_child(run, sprint_id, worktree, key)
        head = git(worktree, "rev-parse", "HEAD")
        sprint_orchestration.quality(self.root, run, sprint_id, head, True, evidence=["scoped-test"])
        return sprint_orchestration.integrate(self.root, run, sprint_id, "merge-{}".format(key))

    def admit_native_child(self, run, sprint_id, worktree, key):
        record = sprint_orchestration.get(self.root, run)
        child = "native-{}".format(key)
        operation = sprint_orchestration.intent(self.root, run, sprint_id, "fork", "fork-{}".format(key))["operation"]
        self.assertTrue(operation.get("native_intent"))
        fork = {
            "hook_event_name": "PostToolUse", "session_id": PARENT,
            "tool_name": "mcp__codex_app__fork_thread", "tool_input": {"environment": {"type": "worktree"}},
            "tool_response": json.dumps({"clientThreadId": "client-{}".format(key), "sourceThreadId": PARENT}),
        }
        self.assertTrue(sprint_consent.capture_native_event(self.root, fork)["captured"])
        rollout = self.tmp / "{}.jsonl".format(child)
        rollout.write_text(json.dumps({"type": "session_meta", "payload": {
            "id": child, "forked_from_id": PARENT, "cwd": str(worktree),
        }}) + "\n", encoding="utf-8")
        lineage = {"hook_event_name": "SessionStart", "session_id": child, "transcript_path": str(rollout), "cwd": str(worktree)}
        self.assertTrue(sprint_consent.capture_native_event(self.root, lineage)["captured"])
        read = {
            "hook_event_name": "PostToolUse", "session_id": PARENT, "tool_name": "codex_app/read_thread",
            "tool_input": {"threadId": child}, "tool_response": json.dumps({"thread": {"id": child, "cwd": str(worktree)}}),
        }
        self.assertEqual(sprint_consent.capture_native_event(self.root, read)["child_session_id"], child)
        sprint_orchestration.attach_captured_fork(self.root, run, sprint_id, "fork-{}".format(key))
        sprint_orchestration.authorize_captured_child(self.root, run, sprint_id)

    def test_markdown_graph_grant_claim_and_known_run_cli_mutation_need_fresh_claim(self):
        # Arrange
        self.write_sprint("flow-sprint-1", sprint(task_id="TASK-001"))

        # Act
        record = self.create_granted_run(max_parallel=1)
        code, _stdout, stderr = self.run_cli(
            "sprint-run", "intent", record["id"], "flow-sprint-1", "--kind", "fork", "--key", "forged",
            "--path", str(self.root),
        )

        # Assert
        self.assertNotEqual(code, 0)
        self.assertIn("no fresh trusted parent claim", stderr)
        self.assertEqual(sprint_orchestration.get(self.root, record["id"])["operations"], {})

    def test_semantic_graph_revision_ignores_runtime_fields_but_rejects_task_and_dependency_changes(self):
        # Arrange
        original = sprint(task_id="TASK-001", description="original work")
        self.write_sprint("flow-sprint-1", original)
        approved = backlog.sprint_graph(self.root, "flow")["approval_revision"]

        # Act / Assert
        self.write_sprint("flow-sprint-1", original.replace("**Status**: [ ] Pending", "**Status**: [x] Done\n**Started**: now\n**Time spent**: 1h"))
        self.assertEqual(approved, backlog.sprint_graph(self.root, "flow")["approval_revision"])
        self.write_sprint("flow-sprint-1", original.replace("original work", "changed work"))
        self.assertNotEqual(approved, backlog.sprint_graph(self.root, "flow")["approval_revision"])
        self.write_sprint("flow-sprint-1", original.replace("**Depends on sprints**: none", "**Depends on sprints**: other-sprint-1"))
        self.write_sprint("other-sprint-1", sprint(task_id="TASK-002"))
        self.assertNotEqual(approved, backlog.sprint_graph(self.root, "flow")["approval_revision"])

    def test_real_fast_forward_integration_unlocks_diamond_while_unrelated_sprint_is_active(self):
        # Arrange
        self.write_sprint("flow-sprint-1", sprint(task_id="TASK-001"))
        self.write_sprint("flow-sprint-2", sprint("flow-sprint-1", task_id="TASK-002"))
        self.write_sprint("flow-sprint-3", sprint("flow-sprint-1", task_id="TASK-003"))
        self.write_sprint("flow-sprint-4", sprint("flow-sprint-2, flow-sprint-3", task_id="TASK-004"))
        self.write_sprint("flow-sprint-5", sprint(task_id="TASK-005"))
        record = self.create_granted_run(max_parallel=3)
        run = record["id"]
        unrelated = self.child_worktree("unrelated", "unrelated")
        self.admit_native_child(run, "flow-sprint-5", unrelated, "unrelated")
        predecessor = self.child_worktree("predecessor", "predecessor")

        # Act
        result = self.review_and_integrate(run, "flow-sprint-1", predecessor, "predecessor")

        # Assert
        self.assertEqual(result["record"]["sprints"]["flow-sprint-1"]["integrated_commit"], git(self.root, "rev-parse", "main"))
        self.assertEqual(result["ready"], ["flow-sprint-2", "flow-sprint-3"])
        self.assertEqual(result["record"]["sprints"]["flow-sprint-5"]["state"], "running")

    def test_frontier_never_overbooks_capacity_or_returns_conflicting_forks_together(self):
        # Arrange
        self.write_sprint("flow-sprint-1", sprint(conflicts="flow-sprint-2", task_id="TASK-001"))
        self.write_sprint("flow-sprint-2", sprint(conflicts="flow-sprint-1", task_id="TASK-002"))
        self.write_sprint("flow-sprint-3", sprint(task_id="TASK-003"))
        conflicting_run = self.create_granted_run(max_parallel=3)["id"]
        self.assertFalse({"flow-sprint-1", "flow-sprint-2"}.issubset(
            set(sprint_orchestration.ready(self.root, conflicting_run)["ready"])
        ))
        run = self.create_granted_run(max_parallel=1)["id"]

        # Act
        first = sprint_orchestration.ready(self.root, run)
        active = self.child_worktree("capacity", "capacity")
        sprint_orchestration.intent(self.root, run, first["ready"][0], "fork", "fork-capacity")
        sprint_orchestration.attach_fork(
            self.root, run, first["ready"][0], "fork-capacity", thread_id="thread-capacity",
            worktree=str(active), branch="sprint/capacity",
        )
        blocked = sprint_orchestration.ready(self.root, run)

        # Assert
        self.assertEqual(len(first["ready"]), 1)
        self.assertEqual(blocked["capacity"], 0)
        self.assertEqual(blocked["ready"], [])

    def test_completed_integration_replay_is_idempotent_for_the_same_operation_key(self):
        # Arrange
        self.write_sprint("flow-sprint-1", sprint(task_id="TASK-001"))
        run = self.create_granted_run()["id"]
        worktree = self.child_worktree("replay", "replay")

        # Act
        first = self.review_and_integrate(run, "flow-sprint-1", worktree, "replay")
        replay = sprint_orchestration.integrate(self.root, run, "flow-sprint-1", "merge-replay")

        # Assert
        self.assertEqual(first["record"]["sprints"]["flow-sprint-1"]["integrated_commit"],
                         replay["record"]["sprints"]["flow-sprint-1"]["integrated_commit"])

    def test_expired_real_grant_stops_new_scheduler_actions_without_discarding_work(self):
        # Arrange
        self.write_sprint("flow-sprint-1", sprint(task_id="TASK-001"))
        record = self.create_granted_run()
        grant = sprint_consent.grant_for_orchestration(self.root, record["grant_id"])
        self.assertIsNotNone(grant)

        # Act
        with (unittest.mock.patch("devteam.sprint_consent._now", return_value=grant["deadline_at"] + 1),
              unittest.mock.patch("devteam.sprint_orchestration._now", return_value=grant["deadline_at"] + 1)):
            frontier = sprint_orchestration.ready(self.root, record["id"])
            with self.assertRaises(ConflictError):
                sprint_orchestration.intent(self.root, record["id"], "flow-sprint-1", "fork", "expired")

        # Assert
        self.assertEqual(frontier["ready"], [])
        self.assertEqual(sprint_orchestration.get(self.root, record["id"])["sprints"]["flow-sprint-1"]["state"], "planned")

    def test_cancelling_one_admitted_sprint_revokes_it_and_its_descendant_only(self):
        # Arrange
        self.write_sprint("flow-sprint-1", sprint(task_id="TASK-001"))
        self.write_sprint("flow-sprint-2", sprint("flow-sprint-1", task_id="TASK-002"))
        self.write_sprint("flow-sprint-3", sprint(task_id="TASK-003"))
        run = self.create_granted_run()["id"]
        worktree = self.child_worktree("cancelled", "cancelled")
        self.admit_native_child(run, "flow-sprint-1", worktree, "cancelled")

        # Act
        cancelled = sprint_orchestration.cancel(self.root, run, "flow-sprint-1")

        # Assert
        self.assertFalse(cancelled["cancelled"])
        self.assertEqual(cancelled["sprints"]["flow-sprint-1"]["state"], "cancelled")
        self.assertEqual(cancelled["sprints"]["flow-sprint-2"]["state"], "cancelled")
        self.assertEqual(cancelled["sprints"]["flow-sprint-3"]["state"], "planned")
        with self.assertRaises(ConflictError):
            sprint_orchestration.quality(self.root, run, "flow-sprint-1", git(worktree, "rev-parse", "HEAD"), True, evidence=["scoped-test"])

    def test_invalid_integration_receipt_cannot_unlock_a_dependent_sprint(self):
        # Arrange
        self.write_sprint("flow-sprint-1", sprint(task_id="TASK-001"))
        self.write_sprint("flow-sprint-2", sprint("flow-sprint-1", task_id="TASK-002"))
        record = self.create_granted_run()
        state = sprint_orchestration.get(self.root, record["id"])
        state["sprints"]["flow-sprint-1"].update(state="integrated", integrated_commit=git(self.root, "rev-parse", "HEAD"))
        from devteam import jsonio
        jsonio.write_json_atomic(sprint_orchestration._path(self.root, record["id"]), state)

        # Act / Assert
        with self.assertRaisesRegex(ConflictError, "receipt"):
            sprint_orchestration.ready(self.root, record["id"])

    def test_child_run_id_cannot_bypass_the_admission_token(self):
        # Arrange
        self.write_sprint("flow-sprint-1", sprint(task_id="TASK-001"))
        run = self.create_granted_run()["id"]
        worktree = self.child_worktree("record-run", "record-run")
        self.admit_native_child(run, "flow-sprint-1", worktree, "record-run")

        # Act / Assert
        with self.assertRaisesRegex(ConflictError, "admission"):
            sprint_orchestration.record_run(self.root, run, "flow-sprint-1", "wrong-admission", "child-run")

    def test_changed_head_after_passing_review_cannot_merge(self):
        # Arrange
        self.write_sprint("flow-sprint-1", sprint(task_id="TASK-001"))
        run = self.create_granted_run()["id"]
        worktree = self.child_worktree("reviewed", "reviewed")
        self.admit_native_child(run, "flow-sprint-1", worktree, "reviewed")
        reviewed = git(worktree, "rev-parse", "HEAD")
        sprint_orchestration.quality(self.root, run, "flow-sprint-1", reviewed, True, evidence=["scoped-test"])
        (worktree / "change.txt").write_text("moved after review", encoding="utf-8")
        git(worktree, "add", "change.txt"); git(worktree, "commit", "-m", "post-review change")

        # Act / Assert
        with self.assertRaisesRegex(ConflictError, "reviewed"):
            sprint_orchestration.integrate(self.root, run, "flow-sprint-1", "merge-reviewed")

    def test_interrupted_receipt_recovers_from_actual_fast_forward_without_duplicate_merge(self):
        # Arrange
        self.write_sprint("flow-sprint-1", sprint(task_id="TASK-001"))
        run = self.create_granted_run()["id"]
        worktree = self.child_worktree("receipt", "receipt")
        self.admit_native_child(run, "flow-sprint-1", worktree, "receipt")
        head = git(worktree, "rev-parse", "HEAD")
        sprint_orchestration.quality(self.root, run, "flow-sprint-1", head, True, evidence=["scoped-test"])
        real_write = sprint_orchestration._write

        # Act
        with unittest.mock.patch("devteam.sprint_orchestration._write", side_effect=OSError("interrupted receipt")):
            with self.assertRaises(OSError):
                sprint_orchestration.integrate(self.root, run, "flow-sprint-1", "merge-receipt")
        recovered = sprint_orchestration.integrate(self.root, run, "flow-sprint-1", "merge-receipt")

        # Assert
        self.assertEqual(git(self.root, "rev-parse", "main"), head)
        self.assertEqual(recovered["record"]["sprints"]["flow-sprint-1"]["state"], "integrated")
        self.assertEqual(sprint_orchestration.get(self.root, run)["sprints"]["flow-sprint-1"]["integrated_commit"], head)


if __name__ == "__main__":
    unittest.main()
