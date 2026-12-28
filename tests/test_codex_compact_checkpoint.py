"""Codex remote compact helper is public-only, bounded and fail-open."""
from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import tempfile
import unittest
from unittest import mock
from io import StringIO
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HELPER = ROOT / "scripts/hooks/lib/codex-compact-checkpoint.py"
spec = importlib.util.spec_from_file_location("codex_compact_checkpoint", HELPER)
module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)


class CodexCompactCheckpointTest(unittest.TestCase):
    def setUp(self): self.tmp = Path(tempfile.mkdtemp(prefix="dta-codex-aux-"))
    def tearDown(self):
        for path in sorted(self.tmp.rglob("*"), reverse=True):
            if path.is_file(): path.unlink()
            elif path.is_dir(): path.rmdir()
        self.tmp.rmdir()

    def transcript(self, rows):
        path = self.tmp / "rollout.jsonl"
        path.write_text("\n".join(json.dumps(row) for row in rows), encoding="utf-8")
        return path

    def boundary(self, path):
        stat = path.stat()
        return {"path": str(path.resolve()), "offset": stat.st_size, "device": stat.st_dev, "inode": stat.st_ino}

    def test_whitelist_excludes_reasoning_tool_system_and_generic_messages(self):
        path = self.transcript([
            {"type": "event_msg", "payload": {"type": "user_message", "message": "token=hidden"}},
            {"type": "event_msg", "payload": {"type": "agent_message", "message": "visible"}},
            {"type": "response_item", "payload": {"type": "message", "role": "assistant", "phase": "commentary", "content": [{"type": "output_text", "text": "also visible"}]}},
            {"type": "response_item", "payload": {"type": "message", "role": "assistant", "phase": "analysis", "content": [{"type": "output_text", "text": "private"}]}},
        ])
        self.assertEqual(module.public_messages(self.boundary(path)), [
            {"role": "user", "content": "token=[redacted]"},
            {"role": "assistant", "content": "visible"}, {"role": "assistant", "content": "also visible"},
        ])

    def test_schema_requires_exact_bounded_six_fields_and_redacts(self):
        valid = {field: "value" for field in module.FIELDS}; valid["Objective"] = "token=hide"
        result = module.checkpoint(json.dumps(valid))
        self.assertIn("Objective: token=[redacted]", result)
        self.assertIsNone(module.checkpoint(json.dumps({"Objective": "x"})))
        valid["Next step"] = "x" * (module.MAX_FIELD + 1)
        self.assertIsNone(module.checkpoint(json.dumps(valid)))

    def test_checkpoint_rejects_all_missing_fields_but_accepts_one_missing_fact(self):
        all_missing = {field: "Not recorded" for field in module.FIELDS}
        self.assertIsNone(module.checkpoint(json.dumps(all_missing)))
        all_missing["Objective"] = "Preserve the current hand-off"
        self.assertIn("Objective: Preserve the current hand-off", module.checkpoint(json.dumps(all_missing)))

    def test_checkpoint_rejects_normalized_all_missing_variants(self):
        for missing in ("not recorded", "Not recorded.", " NOT RECORDED "):
            with self.subTest(missing=missing):
                self.assertIsNone(module.checkpoint(json.dumps({field: missing for field in module.FIELDS})))

    def test_canonical_redaction_runs_before_public_text_is_bounded(self):
        private_key = "-----BEGIN PRIVATE KEY-----\nprivate-content\n-----END PRIVATE KEY-----"
        rows = [
            {"type": "event_msg", "payload": {"type": "user_message", "message": "Bearer abcdefghijklmnopqrstuvwxyz0123456789"}},
            {"type": "event_msg", "payload": {"type": "agent_message", "message": private_key}},
            {"type": "response_item", "payload": {"type": "message", "role": "assistant", "phase": "final_answer", "content": [{"type": "output_text", "text": "sk-proj-abcdefghijk0123456789 and ghp_abcdefghijk0123456789"}]}},
            {"type": "event_msg", "payload": {"type": "user_message", "message": "to\u200bken=split-secret"}},
        ]
        values = module.public_messages(self.boundary(self.transcript(rows)))
        rendered = "\n".join(item["content"] for item in values)
        for secret in ("private-content", "abcdefghijklmnopqrstuvwxyz0123456789", "abcdefghijk0123456789", "split-secret"):
            self.assertNotIn(secret, rendered)
        self.assertIn("[redacted]", rendered)

    def test_whitelist_rejects_internal_channels_and_non_message_payloads(self):
        path = self.transcript([
            {"type": "event_msg", "payload": {"type": "user_message", "message": "analysis", "channel": "analysis"}},
            {"type": "event_msg", "payload": {"type": "agent_message", "message": "internal", "phase": "internal"}},
            {"type": "event_msg", "payload": {"type": "tool_call", "message": "tool"}},
            {"type": "response_item", "payload": {"type": "message", "role": "assistant", "phase": "reasoning", "content": [{"type": "output_text", "text": "thought"}]}},
            {"type": "response_item", "payload": {"type": "message", "role": "developer", "phase": "commentary", "content": [{"type": "output_text", "text": "directive"}]}},
            {"type": "event_msg", "message": "generic top-level must not pass", "payload": {}},
        ])
        self.assertEqual(module.public_messages(self.boundary(path)), [])

    def test_whitelist_enforces_role_specific_parts_and_rejects_sensitive_event_keys(self):
        path = self.transcript([
            {"type": "response_item", "payload": {"type": "message", "role": "user", "phase": "commentary", "content": [{"type": "output_text", "text": "wrong-user-part"}]}},
            {"type": "response_item", "payload": {"type": "message", "role": "assistant", "phase": "final_answer", "content": [{"type": "input_text", "text": "wrong-assistant-part"}]}},
            {"type": "event_msg", "payload": {"type": "user_message", "message": "encrypted", "encrypted_content": "opaque"}},
            {"type": "event_msg", "payload": {"type": "agent_message", "message": "reasoning", "reasoning": "private"}},
            {"type": "event_msg", "payload": {"type": "agent_message", "message": "tool", "tool_calls": [{}]}},
            {"type": "event_msg", "payload": {"type": "agent_message", "message": "function", "function_call": {}}},
            {"type": "event_msg", "payload": {"type": "agent_message", "message": "recipient", "recipient": "tool"}},
        ])
        self.assertEqual(module.public_messages(self.boundary(path)), [])

    def test_public_snapshot_keeps_only_eight_latest_messages_with_byte_cap(self):
        rows = [
            {"type": "event_msg", "payload": {"type": "user_message", "message": "message-{}".format(index)}}
            for index in range(12)
        ]
        values = module.public_messages(self.boundary(self.transcript(rows)))
        self.assertEqual([item["content"] for item in values], ["message-{}".format(index) for index in range(4, 12)])
        oversized = self.transcript([
            {"type": "event_msg", "payload": {"type": "user_message", "message": "x" * (module.MAX_INPUT * 2)}}
        ])
        values = module.public_messages(self.boundary(oversized))
        self.assertLessEqual(sum(len(item["content"].encode("utf-8")) for item in values), module.MAX_INPUT)

    def test_boundary_excludes_later_and_large_rollout_bytes(self):
        path = self.tmp / "large.jsonl"
        before = json.dumps({"type": "event_msg", "payload": {"type": "user_message", "message": "before"}}) + "\n"
        path.write_bytes((b"x" * (2_100_000)) + b"\n" + before.encode())
        boundary = self.boundary(path)
        with path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps({"type": "event_msg", "payload": {"type": "user_message", "message": "after"}}) + "\n")
        self.assertEqual(module.public_messages(boundary), [{"role": "user", "content": "before"}])

    def test_command_has_one_shot_isolation_flags(self):
        cmd = module.command("codex", "model", Path("schema"), Path("answer"), [])
        self.assertIn("--ephemeral", cmd); self.assertIn("--ignore-user-config", cmd)
        self.assertIn("--ignore-rules", cmd); self.assertIn("--sandbox", cmd)
        self.assertIn("read-only", cmd); self.assertIn("mcp_servers={}", cmd)
        self.assertIn("tools.experimental_request_user_input.enabled=false", cmd)
        for feature in ("hooks", "shell_tool", "unified_exec", "plugins", "multi_agent"):
            self.assertIn("features.{}=false".format(feature), cmd)
        self.assertEqual(cmd[-1], "-")

    def test_mcp_registry_accepts_punctuation_name_without_reinserting_it(self):
        result = mock.Mock(returncode=0, stdout=json.dumps([{"name": "provider-with.punctuation"}]))
        with mock.patch.object(module.subprocess, "run", return_value=result) as run:
            self.assertEqual(module.mcp_flags("codex", 1), [])
        self.assertEqual(run.call_args.args[0], ("codex", "mcp", "list", "--json"))

    def test_mcp_registry_failure_fails_closed_for_auxiliary_only(self):
        result = mock.Mock(returncode=1, stdout="")
        with mock.patch.object(module.subprocess, "run", return_value=result):
            self.assertIsNone(module.mcp_flags("codex", 1))

    def test_windows_takes_the_resolved_codex_never_a_which_hit_in_the_project(self):
        node = ["C:\\Program Files\\nodejs\\node.exe", "C:\\npm\\codex.js"]
        with mock.patch.dict(os.environ), mock.patch.object(module.provider_binary, "is_windows", return_value=True), \
                mock.patch.object(module.shutil, "which", return_value=".\\codex.EXE"), \
                mock.patch.object(module.provider_binary, "resolve", return_value=(node, None)) as resolve:
            os.environ.pop("DEVTEAM_CODEX_BIN", None)
            self.assertEqual(module.codex_prefix("C:\\project"), node)
            resolve.assert_called_once_with("codex", avoid=("C:\\project",))
            resolve.return_value = (None, "not-found")
            self.assertIsNone(module.codex_prefix("C:\\project"))
        self.assertEqual(module.command(node, "model", Path("s"), Path("a"), [])[:3], node + ["exec"])

    def test_windows_override_must_be_an_absolute_program(self):
        real = "C:\\Program Files\\codex\\codex.exe"
        cases = {real: [real], "codex.exe": None, ".\\codex.exe": None, "\\codex.exe": None, "C:\\x\\codex.cmd": None}
        with mock.patch.object(module.provider_binary, "is_windows", return_value=True):
            for override, expected in cases.items():
                with self.subTest(override), mock.patch.dict(os.environ, {"DEVTEAM_CODEX_BIN": override}):
                    self.assertEqual(module.codex_prefix("C:\\project"), expected)

    def test_posix_takes_the_which_hit_and_refuses_an_unsafe_name(self):
        with mock.patch.dict(os.environ), mock.patch.object(module.provider_binary, "is_windows", return_value=False), \
                mock.patch.object(module.shutil, "which", return_value="/usr/local/bin/codex") as which:
            os.environ.pop("DEVTEAM_CODEX_BIN", None)
            self.assertEqual(module.codex_prefix("/project"), ["/usr/local/bin/codex"])
            which.assert_called_once_with("codex")
            which.return_value = "/tmp/codex;rm -rf x"
            self.assertIsNone(module.codex_prefix("/project"))

    def test_remaining_never_extends_an_expired_deadline(self):
        with mock.patch.object(module.time, "monotonic", return_value=101.0):
            self.assertLessEqual(module.remaining(100.0), 0)

    def _run_data(self, path):
        return {"hook_event_name": "PreCompact", "turn_id": "turn", "session_id": "session", "model": "gpt-test", "transcript_path": str(path)}

    def _cycle(self, path):
        return {"checkpoint_id": "codex:session:7", "transcript": self.boundary(path)}

    def test_generator_invokes_one_isolated_exec_and_settles_matching_cycle(self):
        path = self.transcript([{"type": "event_msg", "payload": {"type": "user_message", "message": "summarize public work"}}])
        valid = json.dumps({field: "value" for field in module.FIELDS})
        def fake_exec(argv, **kwargs):
            Path(argv[argv.index("--output-last-message") + 1]).write_text(valid, encoding="utf-8")
            return mock.Mock(returncode=0)
        with mock.patch.object(module, "payload", return_value=self._run_data(path)), mock.patch.object(module, "pending", return_value=self._cycle(path)), mock.patch.object(module, "mcp_flags", return_value=[]), mock.patch.object(module, "codex_prefix", return_value=["fake-codex"]), mock.patch.object(module.subprocess, "run", side_effect=fake_exec) as run, mock.patch.object(module, "settle", return_value=True) as settle:
            module.run()
        self.assertEqual(run.call_count, 1)
        argv = run.call_args.args[0]
        self.assertEqual(argv[:2], ["fake-codex", "exec"])
        self.assertEqual(argv[-1], "-")
        self.assertIn("mcp_servers={}", argv)
        for feature in module.FEATURES: self.assertIn("features.{}=false".format(feature), argv)
        self.assertEqual(settle.call_args.args[2], "codex:session:7")

    def test_invalid_schema_does_not_settle_and_warns(self):
        path = self.transcript([{"type": "event_msg", "payload": {"type": "user_message", "message": "public"}}])
        def fake_exec(argv, **kwargs):
            Path(argv[argv.index("--output-last-message") + 1]).write_text('{"Objective":"only"}', encoding="utf-8")
            return mock.Mock(returncode=0)
        output = StringIO()
        with mock.patch.object(module, "payload", return_value=self._run_data(path)), mock.patch.object(module, "pending", return_value=self._cycle(path)), mock.patch.object(module, "mcp_flags", return_value=[]), mock.patch.object(module, "codex_prefix", return_value=["fake-codex"]), mock.patch.object(module.subprocess, "run", side_effect=fake_exec), mock.patch.object(module, "settle", return_value=True) as settle, mock.patch.object(module.sys, "stdout", output): module.run()
        settle.assert_not_called(); self.assertIn("invalid-output", json.loads(output.getvalue())["systemMessage"])

    def test_expired_budget_does_not_invoke_exec_or_settle(self):
        path = self.transcript([{"type": "event_msg", "payload": {"type": "user_message", "message": "public"}}])
        output = StringIO()
        with mock.patch.object(module, "payload", return_value=self._run_data(path)), mock.patch.object(module, "pending", return_value=self._cycle(path)), mock.patch.object(module.time, "monotonic", side_effect=[0.0, 50.0]), mock.patch.object(module.subprocess, "run") as run, mock.patch.object(module, "settle") as settle, mock.patch.object(module.sys, "stdout", output): module.run()
        run.assert_not_called(); settle.assert_not_called(); self.assertIn("timeout", json.loads(output.getvalue())["systemMessage"])

    def test_settlement_failure_is_visible_and_fail_open(self):
        path = self.transcript([{"type": "event_msg", "payload": {"type": "user_message", "message": "public"}}])
        valid = json.dumps({field: "value" for field in module.FIELDS})
        def fake_exec(argv, **kwargs):
            Path(argv[argv.index("--output-last-message") + 1]).write_text(valid, encoding="utf-8")
            return mock.Mock(returncode=0)
        output = StringIO()
        with mock.patch.object(module, "payload", return_value=self._run_data(path)), mock.patch.object(module, "pending", return_value=self._cycle(path)), mock.patch.object(module, "mcp_flags", return_value=[]), mock.patch.object(module, "codex_prefix", return_value=["fake-codex"]), mock.patch.object(module.subprocess, "run", side_effect=fake_exec), mock.patch.object(module, "settle", return_value=False) as settle, mock.patch.object(module.sys, "stdout", output): module.run()
        settle.assert_called_once(); self.assertIn("settle", json.loads(output.getvalue())["systemMessage"])

    def test_oversized_output_is_rejected_without_reading_whole_file(self):
        path = self.transcript([{"type": "event_msg", "payload": {"type": "user_message", "message": "public"}}])
        def fake_exec(argv, **kwargs):
            Path(argv[argv.index("--output-last-message") + 1]).write_bytes(b"x" * (module.MAX_OUTPUT + 1))
            return mock.Mock(returncode=0)
        output = StringIO()
        with mock.patch.object(module, "payload", return_value=self._run_data(path)), mock.patch.object(module, "pending", return_value=self._cycle(path)), mock.patch.object(module, "mcp_flags", return_value=[]), mock.patch.object(module, "codex_prefix", return_value=["fake-codex"]), mock.patch.object(module.subprocess, "run", side_effect=fake_exec), mock.patch.object(module, "settle") as settle, mock.patch.object(module.Path, "read_text", side_effect=AssertionError("must not read output unbounded")), mock.patch.object(module.sys, "stdout", output):
            module.run()
        settle.assert_not_called()
        self.assertIn("invalid-output", json.loads(output.getvalue())["systemMessage"])

    def test_recursion_guard_does_not_invoke_binary(self):
        path = self.transcript([{"type": "event_msg", "payload": {"type": "user_message", "message": "hello"}}])
        env = dict(os.environ, DEVTEAM_COMPACT_CHECKPOINT_AUX="1", DEVTEAM_CODEX_BIN="/does/not/exist")
        result = subprocess.run(["python3", str(HELPER)], input=json.dumps({"turn_id": "t", "model": "m", "hook_event_name": "PreCompact", "transcript_path": str(path)}), text=True, env=env, capture_output=True)
        self.assertEqual(result.returncode, 0); self.assertEqual(result.stderr, "")

    def test_missing_model_fails_open_with_redacted_diagnostic(self):
        path = self.transcript([{"type": "event_msg", "payload": {"type": "user_message", "message": "hello"}}])
        result = subprocess.run(["python3", str(HELPER)], input=json.dumps({"turn_id": "t", "hook_event_name": "PreCompact", "transcript_path": str(path)}), text=True, capture_output=True)
        self.assertEqual(result.returncode, 0)
        message = json.loads(result.stdout)
        self.assertEqual(set(message), {"systemMessage"})
        self.assertIn("missing-model", message["systemMessage"])
        self.assertIn("continuing native compaction", message["systemMessage"])
        self.assertNotIn("hello", result.stderr)
        self.assertNotIn("hello", result.stdout)

    def test_successful_auxiliary_path_keeps_hook_stdout_empty(self):
        path = self.transcript([{"type": "event_msg", "payload": {"type": "user_message", "message": "public"}}])
        valid = json.dumps({field: "value" for field in module.FIELDS})
        def fake_exec(argv, **kwargs):
            Path(argv[argv.index("--output-last-message") + 1]).write_text(valid, encoding="utf-8")
            return mock.Mock(returncode=0)
        stdout = StringIO()
        with mock.patch.object(module, "payload", return_value=self._run_data(path)), mock.patch.object(module, "pending", return_value=self._cycle(path)), mock.patch.object(module, "mcp_flags", return_value=[]), mock.patch.object(module, "codex_prefix", return_value=["fake-codex"]), mock.patch.object(module.subprocess, "run", side_effect=fake_exec), mock.patch.object(module, "settle", return_value=True), mock.patch.object(module.sys, "stdout", stdout):
            module.run()
        self.assertEqual(stdout.getvalue(), "")

    def test_non_codex_provider_and_claude_shape_do_not_emit_warning(self):
        path = self.transcript([{"type": "user_message", "message": {"role": "user", "content": "hello"}}])
        for data in ({"provider": "opencode", "turn_id": "t", "model": "m", "transcript_path": str(path)}, {"provider": "claude", "session_id": "s", "transcript_path": str(path)}):
            result = subprocess.run(["python3", str(HELPER)], input=json.dumps(data), text=True, capture_output=True)
            self.assertEqual(result.returncode, 0); self.assertEqual(result.stderr, "")


if __name__ == "__main__": unittest.main()
