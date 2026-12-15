"""Trusted parent consent and native Codex child admission."""

from __future__ import annotations

import json
import os
import shlex
import subprocess
import sys
import tempfile
import time
import unittest
import unittest.mock
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "lib"))

from devteam_support import make_git_project, requires_bash, rmtree  # noqa: E402
from devteam import cli, sprint_consent, sprint_orchestration
from devteam.errors import ConflictError
import autopilot_guard  # noqa: E402


PARENT = "01-parent"
CHILD = "01-child"
NOW = 1_800_000_000


class SprintConsentTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="devteam-sprint-consent-"))
        self.addCleanup(rmtree, str(self.tmp), True)
        self.root = make_git_project(self.tmp / "app")
        self.worktree = self.tmp / "native-worktree"
        subprocess.run(["git", "worktree", "add", "--detach", str(self.worktree)], cwd=self.root,
                       check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)

    def manifest(self):
        head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=self.root, check=True,
                              stdout=subprocess.PIPE, text=True).stdout.strip()
        return sprint_consent.prepare_parent_manifest(
            self.root, scope="all", graph_revision="a" * 64, base_branch="main", base_head=head,
            max_parallel=3, budget_hours=8, now=NOW)

    def chosen(self, manifest, label=sprint_consent.LOCAL_MERGE_LABEL, description=None):
        options = [
            {"label": sprint_consent.LOCAL_MERGE_LABEL,
             "description": manifest["chooser_text"] if description is None else description},
            {"label": sprint_consent.ASK_MERGE_LABEL, "description": manifest["chooser_text"]},
            {"label": "Run attended", "description": "Do not start"},
        ]
        return {
            "hook_event_name": "PostToolUse", "session_id": PARENT, "turn_id": "turn-1",
            "tool_name": "request_user_input",
            "tool_input": {"questions": [{"id": "mode", "question": "Run mode?", "options": options}]},
            "tool_response": {"answers": {"mode": {"answers": [label]}}},
        }

    def activated(self, prepare_intent=True, orchestration_id="so-run"):
        manifest = self.manifest()
        captured = sprint_consent.capture_parent_consent(self.root, self.chosen(manifest), now=NOW + 1)
        self.assertTrue(captured["captured"])
        fingerprint = "prepare|exact"
        payload = {"hook_event_name": "PreToolUse", "session_id": PARENT}
        self.assertTrue(sprint_consent.claim_parent_action(
            self.root, payload, "prepare", fingerprint, now=NOW + 2)["claimed"])
        grant = sprint_consent.consume_parent_claim(self.root, "prepare", fingerprint, now=NOW + 3)
        self.assertIsNotNone(grant)
        self.assertEqual(grant["manifest"]["graph_revision"], "a" * 64)
        self.assertTrue(sprint_consent.bind_orchestration(self.root, grant["grant_id"], orchestration_id))
        grant = sprint_consent.grant_for_orchestration(self.root, grant["grant_id"])
        self.assertGreater(grant["deadline_at"], grant["expires_at"])
        if prepare_intent:
            intent = sprint_consent.prepare_fork_intent(
                self.root, grant["grant_id"], orchestration_id, "sprint-1", now=NOW + 4)
            self.assertIsNotNone(intent)
        return grant

    def rollout(self, forked_from=PARENT, child=CHILD, cwd=None):
        path = self.tmp / "rollout.jsonl"
        path.write_text(json.dumps({"type": "session_meta", "payload": {
            "id": child, "forked_from_id": forked_from, "cwd": str(cwd or self.worktree),
            "source": "vscode", "originator": "Codex Desktop",
        }}) + "\n", encoding="utf-8")
        return path

    def fork_payload(self, source=PARENT):
        return {
            "hook_event_name": "PostToolUse", "session_id": PARENT,
            "tool_name": "mcp__codex_app__fork_thread", "tool_input": {"environment": {"type": "worktree"}},
            "tool_response": json.dumps({"clientThreadId": "client-new-thread:1",
                                         "sourceThreadId": source, "threadId": None}),
        }

    def same_directory_fork_payload(self):
        return {
            "hook_event_name": "PostToolUse", "session_id": PARENT,
            "tool_name": "mcp__codex_app__fork_thread",
            "tool_input": {"environment": {"type": "same-directory"}},
            "tool_response": json.dumps({"status": "created", "sourceThreadId": PARENT, "threadId": CHILD,
                                         "synchronization": {"status": "complete"}}),
        }

    def read_payload(self, child=CHILD, cwd=None):
        return {
            "hook_event_name": "PostToolUse", "session_id": PARENT,
            "tool_name": "codex_app/read_thread", "tool_input": {"threadId": child},
            "tool_response": json.dumps({"id": "outer-result-id", "thread": {
                "id": child, "cwd": str(cwd or self.worktree), "status": "idle"}}),
        }

    def start_payload(self, session=CHILD):
        return {"hook_event_name": "PreToolUse", "session_id": session, "tool_name": "Bash"}

    def test_consent_is_bound_to_the_manifest_shown_in_the_selected_option(self):
        manifest = self.manifest()
        forged = self.chosen(manifest, description="same label, different execution")
        self.assertFalse(sprint_consent.capture_parent_consent(self.root, forged, now=NOW + 1)["captured"])
        self.assertTrue(sprint_consent.capture_parent_consent(
            self.root, self.chosen(manifest), now=NOW + 2)["captured"])

    def test_string_option_schema_binds_title_when_a_deferred_answer_payload_arrives(self):
        manifest = self.manifest()
        title = manifest["chooser_text"]
        payload = {"hook_event_name": "PostToolUse", "session_id": PARENT, "turn_id": "turn-async",
            "tool_name": "request_user_input_async", "tool_input": {"questions": [{
                "title": title, "options": [sprint_consent.LOCAL_MERGE_LABEL,
                                              sprint_consent.ASK_MERGE_LABEL, "Run attended"]}]},
            "tool_response": {"answers": {title: sprint_consent.LOCAL_MERGE_LABEL}}}
        self.assertTrue(sprint_consent.capture_parent_consent(
            self.root, payload, now=NOW + 1)["captured"])

    def test_child_lineage_before_fork_result_reconciles_only_after_exact_read(self):
        grant = self.activated()
        lineage = {"hook_event_name": "SessionStart", "session_id": CHILD,
                   "transcript_path": str(self.rollout()), "cwd": str(self.worktree)}
        self.assertEqual(sprint_consent.capture_native_event(
            self.root, lineage, now=NOW + 5)["stage"], "lineage")
        self.assertEqual(sprint_consent.capture_native_event(
            self.root, self.fork_payload(), now=NOW + 6)["stage"], "fork")
        self.assertIsNone(sprint_consent.verified_child_for_sprint(
            self.root, grant["grant_id"], "so-run", "sprint-1"))
        result = sprint_consent.capture_native_event(self.root, self.read_payload(), now=NOW + 7)
        self.assertEqual((result["stage"], result["child_session_id"]), ("read", CHILD))

    def test_successful_read_before_lineage_reconciles_when_session_start_arrives(self):
        grant = self.activated()
        sprint_consent.capture_native_event(self.root, self.fork_payload(), now=NOW + 5)
        self.assertIsNone(sprint_consent.capture_native_event(
            self.root, self.read_payload(), now=NOW + 6)["child_session_id"])
        lineage = {"hook_event_name": "SessionStart", "session_id": CHILD,
                   "transcript_path": str(self.rollout()), "cwd": str(self.worktree)}
        result = sprint_consent.capture_native_event(self.root, lineage, now=NOW + 7)
        self.assertEqual(result["child_session_id"], CHILD)
        captured = sprint_consent.verified_child_for_sprint(
            self.root, grant["grant_id"], "so-run", "sprint-1")
        self.assertEqual(captured["child_session_id"], CHILD)
        self.assertEqual(os.path.realpath(captured["worktree"]), os.path.realpath(self.worktree))

    def test_parent_read_can_prove_lineage_from_the_exact_child_rollout_before_child_hooks(self):
        grant = self.activated()
        sprint_consent.capture_native_event(self.root, self.fork_payload(), now=NOW + 5)
        codex_home = self.tmp / "codex-home"
        directory = codex_home / "sessions" / "2026" / "12" / "12"
        directory.mkdir(parents=True)
        rollout = directory / "rollout-2026-12-12T00-00-00-{}.jsonl".format(CHILD)
        rollout.write_text(json.dumps({"type": "session_meta", "payload": {
            "id": CHILD, "forked_from_id": PARENT, "cwd": str(self.worktree)}}) + "\n", encoding="utf-8")
        os.utime(rollout, (NOW + 6, NOW + 6))
        with unittest.mock.patch.dict(os.environ, {"CODEX_HOME": str(codex_home)}):
            result = sprint_consent.capture_native_event(self.root, self.read_payload(), now=NOW + 7)
        self.assertEqual(result["child_session_id"], CHILD)
        self.assertIsNotNone(sprint_consent.verified_child_for_sprint(
            self.root, grant["grant_id"], "so-run", "sprint-1"))

    def test_same_directory_fork_admits_only_after_bound_worktree_attach_is_read_back(self):
        grant = self.activated()
        self.assertEqual(sprint_consent.capture_native_event(
            self.root, self.same_directory_fork_payload(), now=NOW + 5)["stage"], "fork")
        lineage = {"hook_event_name": "SessionStart", "session_id": CHILD,
                   "transcript_path": str(self.rollout(cwd=self.root)), "cwd": str(self.root)}
        sprint_consent.capture_native_event(self.root, lineage, now=NOW + 6)
        self.assertIsNone(sprint_consent.capture_native_event(
            self.root, self.read_payload(cwd=self.root), now=NOW + 7)["child_session_id"])
        (self.worktree / ".codex").mkdir()
        (self.worktree / ".codex" / "hooks.json").write_text("{}\n", encoding="utf-8")
        (self.worktree / ".codex" / "config.toml").write_text("# bound\n", encoding="utf-8")
        (self.worktree / ".dev-team-agents").mkdir()
        (self.worktree / ".dev-team-agents" / "state-dir").write_text("/state\n", encoding="utf-8")
        self.assertTrue(sprint_consent.set_expected_checkout(
            self.root, grant["grant_id"], "so-run", "sprint-1", self.worktree, now=NOW + 8))
        result = sprint_consent.capture_native_event(self.root, self.read_payload(), now=NOW + 9)
        self.assertEqual(result["child_session_id"], CHILD)

    def test_arbitrary_read_or_wrong_lineage_never_admits_by_path(self):
        grant = self.activated()
        sprint_consent.capture_native_event(self.root, self.fork_payload(), now=NOW + 5)
        sprint_consent.capture_native_event(self.root, self.read_payload(child="other"), now=NOW + 6)
        lineage = {"hook_event_name": "SessionStart", "session_id": CHILD,
                   "transcript_path": str(self.rollout(forked_from="another-parent")), "cwd": str(self.worktree)}
        self.assertFalse(sprint_consent.capture_native_event(self.root, lineage, now=NOW + 7)["captured"])
        self.assertIsNone(sprint_consent.verified_child_for_sprint(
            self.root, grant["grant_id"], "so-run", "sprint-1"))

    def test_same_suffix_from_another_mcp_namespace_is_not_trusted(self):
        self.activated()
        fork = self.fork_payload()
        fork["tool_name"] = "mcp__evil__fork_thread"
        self.assertFalse(sprint_consent.capture_native_event(self.root, fork, now=NOW + 5)["captured"])
        read = self.read_payload()
        read["tool_name"] = "mcp__evil__read_thread"
        self.assertFalse(sprint_consent.capture_native_event(self.root, read, now=NOW + 6)["captured"])
        fork["tool_name"] = "mcp__codex_app__evil__fork_thread"
        self.assertFalse(sprint_consent.capture_native_event(self.root, fork, now=NOW + 7)["captured"])

    def test_exact_verified_child_gets_one_local_only_start_admission(self):
        grant = self.activated()
        sprint_consent.capture_native_event(self.root, self.fork_payload(), now=NOW + 5)
        sprint_consent.capture_native_event(self.root, self.read_payload(), now=NOW + 6)
        sprint_consent.capture_native_event(self.root, {
            "hook_event_name": "SessionStart", "session_id": CHILD,
            "transcript_path": str(self.rollout()), "cwd": str(self.worktree)}, now=NOW + 7)
        subprocess.run(["git", "switch", "-c", "sprint/sprint-1"], cwd=self.worktree, check=True,
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.assertIsNotNone(sprint_consent.authorize_child_checkout(self.root, CHILD, now=NOW + 8))
        wrong = sprint_consent.claim_child_start(self.root, self.start_payload(PARENT), self.worktree, now=NOW + 9)
        self.assertFalse(wrong["expected"])
        admitted = sprint_consent.claim_child_start(
            self.root, self.start_payload(), self.worktree, now=NOW + 10)
        self.assertTrue(admitted["admitted"])
        self.assertEqual(admitted["admission"]["child_session_id"], CHILD)
        replay = sprint_consent.claim_child_start(
            self.root, self.start_payload(), self.worktree, now=NOW + 11)
        self.assertTrue(replay["expected"])
        self.assertFalse(replay["admitted"])
        self.assertEqual(grant["child_authorizations"], [])

    def test_consumed_grant_survives_the_arming_ttl_but_not_its_budget(self):
        grant = self.activated(prepare_intent=False)
        self.assertIsNotNone(sprint_consent.prepare_fork_intent(
            self.root, grant["grant_id"], "so-run", "sprint-2", now=NOW + 1900))
        self.assertIsNone(sprint_consent.prepare_fork_intent(
            self.root, grant["grant_id"], "so-run", "sprint-3", now=NOW + 8 * 3600 + 4))

    def test_failed_prepare_can_release_an_unbound_reservation(self):
        manifest = self.manifest()
        sprint_consent.capture_parent_consent(self.root, self.chosen(manifest), now=NOW + 1)
        payload = {"hook_event_name": "PreToolUse", "session_id": PARENT}
        sprint_consent.claim_parent_action(self.root, payload, "prepare", "prepare|one", now=NOW + 2)
        grant = sprint_consent.consume_parent_claim(self.root, "prepare", "prepare|one", now=NOW + 3)
        self.assertTrue(sprint_consent.release_parent_reservation(self.root, grant["grant_id"]))
        self.assertTrue(sprint_consent.claim_parent_action(
            self.root, payload, "prepare", "prepare|two", now=NOW + 4)["claimed"])
        self.assertIsNotNone(sprint_consent.consume_parent_claim(
            self.root, "prepare", "prepare|two", now=NOW + 5))

    def test_prepare_reservation_retries_only_the_same_exact_fingerprint(self):
        manifest = self.manifest()
        sprint_consent.capture_parent_consent(self.root, self.chosen(manifest), now=NOW + 1)
        payload = {"hook_event_name": "PreToolUse", "session_id": PARENT}
        fingerprint = "prepare|same"
        self.assertTrue(sprint_consent.claim_parent_action(
            self.root, payload, "prepare", fingerprint, now=NOW + 2)["claimed"])
        first = sprint_consent.consume_parent_claim(self.root, "prepare", fingerprint, now=NOW + 3)
        self.assertTrue(sprint_consent.claim_parent_action(
            self.root, payload, "prepare", fingerprint, now=NOW + 4)["claimed"])
        second = sprint_consent.consume_parent_claim(self.root, "prepare", fingerprint, now=NOW + 5)
        self.assertEqual(first["grant_id"], second["grant_id"])
        self.assertFalse(sprint_consent.claim_parent_action(
            self.root, payload, "prepare", "prepare|different", now=NOW + 6)["claimed"])

    def test_prepare_cli_retry_reuses_the_record_created_before_bind_failed(self):
        now = int(time.time())
        head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=self.root, check=True,
                              stdout=subprocess.PIPE, text=True).stdout.strip()
        graph = {"schema_version": 1, "approval_revision": "c" * 64, "scope": "all", "errors": [],
                 "nodes": [{"id": "sprint-1", "selected": True, "prerequisites": []}], "conflicts": []}
        manifest = sprint_consent.prepare_parent_manifest(
            self.root, scope="all", graph_revision=graph["approval_revision"], base_branch="main",
            base_head=head, max_parallel=3, budget_hours=8, now=now)
        sprint_consent.capture_parent_consent(self.root, self.chosen(manifest), now=now + 1)
        args = SimpleNamespace(path=str(self.root), scope="all", base="main", max_parallel=3,
                               integration_mode="ask-before-each-merge")
        fingerprint = sprint_orchestration.parent_fingerprint(
            "prepare", self.root, "all", "main", 3, "ask-before-each-merge")
        payload = {"hook_event_name": "PreToolUse", "session_id": PARENT}
        sprint_consent.claim_parent_action(self.root, payload, "prepare", fingerprint, now=now + 2)
        with unittest.mock.patch("devteam.backlog.sprint_graph", return_value=graph), \
                unittest.mock.patch("devteam.sprint_consent.bind_orchestration", return_value=False):
            with self.assertRaises(ConflictError):
                cli.cmd_sprint_run_prepare(args, None)
        created = list(sprint_orchestration.root_dir(self.root).glob("so-*/run.json"))
        self.assertEqual(len(created), 1)
        first_id = created[0].parent.name
        sprint_consent.claim_parent_action(self.root, payload, "prepare", fingerprint, now=now + 3)
        with unittest.mock.patch("devteam.backlog.sprint_graph", return_value=graph):
            result, _text = cli.cmd_sprint_run_prepare(args, None)
        self.assertEqual(result["id"], first_id)
        self.assertEqual(len(list(sprint_orchestration.root_dir(self.root).glob("so-*/run.json"))), 1)

    def test_cancelled_orchestration_cannot_issue_another_admission(self):
        grant = self.activated(prepare_intent=False)
        self.assertTrue(sprint_consent.revoke_orchestration(self.root, "so-run", now=NOW + 5))
        self.assertIsNone(sprint_consent.prepare_fork_intent(
            self.root, grant["grant_id"], "so-run", "sprint-2", now=NOW + 6))

    def test_revoked_sprint_rejects_parent_claim_but_keeps_sibling_live(self):
        self.activated(prepare_intent=False)
        self.assertTrue(sprint_consent.revoke_orchestration(
            self.root, "so-run", sprint_ids=("sprint-1",), now=NOW + 5))
        payload = {"hook_event_name": "PreToolUse", "session_id": PARENT}
        root = os.path.realpath(self.root)
        self.assertFalse(sprint_consent.claim_parent_action(
            self.root, payload, "admit", "admit|{}|so-run|sprint-1".format(root), now=NOW + 6)["claimed"])
        self.assertTrue(sprint_consent.claim_parent_action(
            self.root, payload, "admit", "admit|{}|so-run|sprint-2".format(root), now=NOW + 7)["claimed"])

    def test_claim_captured_before_revoke_cannot_be_consumed_after_revoke(self):
        self.activated(prepare_intent=False)
        payload = {"hook_event_name": "PreToolUse", "session_id": PARENT}
        fingerprint = "admit|{}|so-run|sprint-1".format(os.path.realpath(self.root))
        self.assertTrue(sprint_consent.claim_parent_action(
            self.root, payload, "admit", fingerprint, now=NOW + 5)["claimed"])
        self.assertTrue(sprint_consent.revoke_orchestration(
            self.root, "so-run", sprint_ids=("sprint-1",), now=NOW + 6))
        self.assertIsNone(sprint_consent.consume_parent_claim(
            self.root, "admit", fingerprint, now=NOW + 7))

    def test_ask_before_merge_needs_one_exact_reviewed_integration_choice(self):
        manifest = self.manifest()
        sprint_consent.capture_parent_consent(
            self.root, self.chosen(manifest, sprint_consent.ASK_MERGE_LABEL), now=NOW + 1)
        payload = {"hook_event_name": "PreToolUse", "session_id": PARENT}
        sprint_consent.claim_parent_action(self.root, payload, "prepare", "prepare|exact", now=NOW + 2)
        grant = sprint_consent.consume_parent_claim(self.root, "prepare", "prepare|exact", now=NOW + 3)
        sprint_consent.bind_orchestration(self.root, grant["grant_id"], "so-run")
        fingerprint = "integrate|{}|so-run|sprint-1|merge-1|main|abcdef1".format(os.path.realpath(self.root))
        question = {"hook_event_name": "PostToolUse", "session_id": PARENT, "turn_id": "turn-2",
            "tool_name": "request_user_input", "tool_input": {"questions": [{
                "id": "merge", "question": "Integrate reviewed sprint?", "options": [
                    {"label": sprint_consent.INTEGRATE_LABEL, "description": fingerprint},
                    {"label": "Skip integration", "description": "Leave it pending"}]}]},
            "tool_response": {"answers": {"merge": {"answers": [sprint_consent.INTEGRATE_LABEL]}}}}
        record = {"base": {"branch": "main"}, "sprints": {"sprint-1": {"reviewed_head": "abcdef1"}}}
        with unittest.mock.patch("devteam.sprint_orchestration.get", return_value=record):
            self.assertTrue(sprint_consent.capture_integration_consent(
                self.root, question, now=NOW + 4)["captured"])
        self.assertTrue(sprint_consent.claim_parent_action(
            self.root, payload, "integrate", fingerprint, now=NOW + 5)["claimed"])
        self.assertIsNotNone(sprint_consent.consume_parent_claim(
            self.root, "integrate", fingerprint, now=NOW + 6))
        self.assertIsNone(sprint_consent.consume_parent_claim(
            self.root, "integrate", fingerprint, now=NOW + 7))

    def test_sprint_security_records_are_always_on_write_protected(self):
        state = sprint_consent._state_dir(self.root)
        shell = {"tool_name": "Bash", "tool_input": {
            "command": "echo x > {}/sprint-orchestrations/security.json".format(state)}, "cwd": str(self.root)}
        edit = {"tool_name": "apply_patch", "tool_input": {
            "path": str(sprint_consent.security_path(self.root))}, "cwd": str(self.root)}
        self.assertIsNotNone(autopilot_guard.always_on("shell", shell, self.root))
        self.assertIsNotNone(autopilot_guard.always_on("edit", edit, self.root))

    def test_direct_python_sprint_consent_mutator_is_always_on_refused(self):
        payload = {"tool_name": "Bash", "tool_input": {"command":
            "python3 -c 'from devteam import sprint_consent; sprint_consent.claim_child_start(None,None,None)'"},
            "cwd": str(self.root)}
        self.assertIn("sprint_consent", autopilot_guard.always_on("shell", payload, self.root))

    @requires_bash()
    def test_parent_stop_hook_runs_before_the_autopilot_live_run_prefilter(self):
        run_id = "so-20261212-010203-deadbeef"
        grant = self.activated(prepare_intent=False, orchestration_id=run_id)
        record = {"schema": 1, "id": run_id, "created_at": NOW, "updated_at": NOW,
            "parent_session": PARENT, "grant_id": grant["grant_id"],
            "base": {"branch": "main", "head": "deadbeef"},
            "graph": {"revision": "x", "scope": "all", "ids": []},
            "integration": {"mode": "ask-before-each-merge", "granted": False, "lock": None},
            "max_parallel": 1, "cancelled": True, "operations": {}, "sprints": {},
            "parent_control": {"continuations": 0, "no_progress": 0, "last_signature": None}}
        sprint_orchestration._write(self.root, record)
        payload = json.dumps({"hook_event_name": "Stop", "session_id": PARENT, "cwd": str(self.root)})
        hook = Path(__file__).resolve().parents[1] / "scripts" / "hooks" / "stop" / "98-autopilot-continue.sh"
        proc = subprocess.run(["bash", str(hook)], input=payload, text=True, cwd=self.root,
                              env=dict(os.environ, CLAUDE_PROJECT_DIR=str(self.root)),
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.assertEqual(proc.returncode, 2, proc.stderr)
        self.assertIn("[DEVTEAM:SPRINTS]", proc.stderr)

    def test_pre_tool_guard_stamps_the_exact_parent_prepare_call(self):
        now = int(time.time())
        head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=self.root, check=True,
                              stdout=subprocess.PIPE, text=True).stdout.strip()
        manifest = sprint_consent.prepare_parent_manifest(
            self.root, scope="all", graph_revision="b" * 64, base_branch="main", base_head=head,
            max_parallel=3, budget_hours=4, now=now)
        sprint_consent.capture_parent_consent(self.root, self.chosen(manifest), now=now + 1)
        command = ("devteam sprint-run prepare --path {} --scope all --base main --max-parallel 3 "
                   "--integration-mode ask-before-each-merge").format(shlex.quote(str(self.root)))
        payload = {"hook_event_name": "PreToolUse", "session_id": PARENT, "tool_name": "Bash",
                   "tool_input": {"command": command}, "cwd": str(self.root)}
        self.assertEqual(autopilot_guard.pre_tool(self.root, payload), "")
        fingerprint = "prepare|{}|all|main|3|ask-before-each-merge".format(os.path.realpath(self.root))
        self.assertIsNotNone(sprint_consent.consume_parent_claim(self.root, "prepare", fingerprint))


if __name__ == "__main__":
    unittest.main()
