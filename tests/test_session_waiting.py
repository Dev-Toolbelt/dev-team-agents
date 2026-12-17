"""`session.waiting`: a session that stopped for its user raises one notice (ADR-0080).

Every provider has fixtures below, keyed by `providers.ALL_PROVIDERS`, so a provider added
without them fails here instead of shipping without the notice.
"""

import json
import os
import subprocess
import sys
import unittest

from devteam_support import REPO_ROOT, StoreTestCase, requires_bash

from devteam import bind, hooks, notifications, project, providers, tasks

sys.path.insert(0, str(REPO_ROOT / "scripts" / "lib"))
import codex_hooks_merge  # noqa: E402

HOOKS = REPO_ROOT / "scripts" / "hooks"
SESSION_WAITING = HOOKS / "session-waiting.sh"
PRE_TOOL_USE = HOOKS / "pre-tool-use.sh"
QUESTION = "Esta sessão não rodou o learn desde o último commit. Rodar agora?"

#: One question payload and one approval payload per provider, in the shape its hook sends.
FIXTURES = {
    "claude": {
        "question": {
            "session_id": "claude-s1", "hook_event_name": "PreToolUse", "tool_name": "AskUserQuestion",
            "tool_use_id": "toolu_1", "tool_input": {"questions": [{"question": QUESTION, "header": "Learn"}]},
        },
        "permission": {
            "session_id": "claude-s1", "hook_event_name": "Notification", "notification_type": "permission_prompt",
            "message": "Claude needs your permission to use Bash",
        },
        # The tool is taken out of Claude's sentence, so the message is in the user's language.
        "permission_text": "",
        "permission_tool": "Bash",
    },
    "codex": {
        "question": {
            "session_id": "codex-s1", "turn_id": "t1", "hook_event_name": "PreToolUse",
            "tool_name": "request_user_input",
            "tool_input": {"questions": [{"id": "q1", "header": "Learn", "question": QUESTION}, {"question": "second"}]},
        },
        "permission": {
            "session_id": "codex-s1", "turn_id": "t2", "hook_event_name": "PermissionRequest",
            "tool_name": "Bash", "tool_input": {"command": "git push origin main", "description": None},
        },
        "permission_text": "git push origin main",
        "permission_tool": "Bash",
    },
    "opencode": {
        # The plugin's tool.execute.before payload: no hook_event_name, the question tool named
        # `AskUserQuestion` beside opencode's own `tool` / `args`.
        "question": {
            "sessionID": "ses_oc1", "tool": "question", "tool_name": "AskUserQuestion", "tool_use_id": "call_1",
            "tool_input": {"questions": [{"question": QUESTION, "header": "Learn", "options": []}]},
            "session_title": "[QA] 3 - Plano de desenvolvimento App",
        },
        # The plugin's synthetic payload for a `permission.asked` bus event.
        "permission": {
            "sessionID": "ses_oc1", "session_id": "ses_oc1", "hook_event_name": "permission.asked",
            "session_title": "[QA] 3 - Plano de desenvolvimento App", "request_id": "per_1",
            "permission": "bash", "patterns": ["git push origin main"],
        },
        "permission_text": "git push origin main",
        "permission_tool": "bash",
    },
}


class WaitingPayloadTest(StoreTestCase):
    """`tasks.waiting` reads every provider's payload the same way."""

    def test_every_provider_has_fixtures(self):
        self.assertEqual(set(FIXTURES), set(providers.ALL_PROVIDERS))

    def test_a_question_is_read_from_every_provider(self):
        root = self.new_project("q")
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                result = tasks.waiting(root, FIXTURES[provider]["question"])
                self.assertEqual(result["kind"], "question")
                self.assertEqual(result["text"], QUESTION)
                self.assertTrue(result["key"])
                self.assertTrue(result["label"])
        self.assertEqual(tasks.waiting(root, FIXTURES["codex"]["question"])["more"], 1)

    def test_an_approval_is_read_from_every_provider(self):
        root = self.new_project("p")
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                fixture = FIXTURES[provider]
                result = tasks.waiting(root, fixture["permission"])
                self.assertEqual(result["kind"], "permission")
                self.assertEqual(result["text"], fixture["permission_text"])
                self.assertEqual(result["tool"], fixture["permission_tool"])

    def test_anything_else_is_not_a_wait(self):
        root = self.new_project("n")
        for payload in (
            {"session_id": "s", "hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": "ls"}},
            {"session_id": "s", "hook_event_name": "Notification", "notification_type": "idle_prompt", "message": "x"},
            {"session_id": "s", "hook_event_name": "PreToolUse", "tool_name": "AskUserQuestion", "tool_input": {}},
            {"hook_event_name": "PermissionRequest", "tool_name": "Bash"},
            "not a dict",
        ):
            with self.subTest(payload=payload):
                self.assertIsNone(tasks.waiting(root, payload)["kind"])

    def test_a_secret_in_a_command_never_reaches_the_notice(self):
        # The text goes to the queue, the OS banner and its history (agent_text_excerpt rule).
        root = self.new_project("secret")
        token = "ghp_" + "a1B2c3D4e5F6g7H8i9J0k1L2m3N4o5P6q7R8"
        payload = json.loads(json.dumps(FIXTURES["codex"]["permission"]))
        payload["tool_input"]["command"] = 'curl -H "Authorization: Bearer {}" https://x\u202egnp.exe'.format(token)
        result = tasks.waiting(root, payload)
        self.assertNotIn(token, result["text"])
        self.assertNotIn(token, result["key"])
        self.assertNotIn("\u202e", result["text"])
        self.assertNotIn("\x1f", "".join(str(v) for v in result.values()))

    def test_a_later_approval_with_the_same_text_is_a_new_prompt(self):
        # Claude Code's Notification carries no prompt id: two Bash approvals ten minutes apart
        # must both be announced, the same one delivered twice within the minute only once.
        root = self.new_project("again")
        payload = FIXTURES["claude"]["permission"]
        first = tasks.waiting(root, payload, now=1_000_000)["key"]
        self.assertEqual(first, tasks.waiting(root, payload, now=1_000_010)["key"])
        self.assertNotEqual(first, tasks.waiting(root, payload, now=1_000_600)["key"])

    def test_with_a_transcript_the_prompt_is_told_apart_by_its_size_not_the_clock(self):
        # Two Bash approvals in the same minute are two prompts when the session moved on between
        # them; one prompt delivered across a minute boundary stays one.
        root = self.new_project("sized")
        transcript = root / "transcript.jsonl"
        transcript.write_text('{"a": 1}\n', encoding="utf-8")
        payload = dict(FIXTURES["claude"]["permission"], transcript_path=str(transcript))
        first = tasks.waiting(root, payload, now=1_000_059)["key"]
        self.assertEqual(first, tasks.waiting(root, payload, now=1_000_061)["key"])
        with transcript.open("a", encoding="utf-8") as stream:
            stream.write('{"b": 2}\n')
        self.assertNotEqual(first, tasks.waiting(root, payload, now=1_000_061)["key"])

    def test_the_dialog_of_a_question_raises_no_second_notice(self):
        root = self.new_project("dialog")
        payload = dict(FIXTURES["claude"]["permission"], message="Claude needs your permission to use AskUserQuestion")
        self.assertIsNone(tasks.waiting(root, payload)["kind"])

    def test_a_question_in_a_child_session_is_named_after_its_parent(self):
        root = self.new_project("child")
        payload = dict(FIXTURES["opencode"]["question"], parent_id="ses_parent99", session_title="the subagent")
        self.assertEqual(tasks.waiting(root, payload)["label"], "ses_pare")

    def test_a_long_question_is_cut_and_the_same_prompt_keeps_its_key(self):
        root = self.new_project("long")
        payload = json.loads(json.dumps(FIXTURES["claude"]["question"]))
        payload["tool_input"]["questions"][0]["question"] = "word " * 60
        first = tasks.waiting(root, payload)
        self.assertLessEqual(len(first["text"]), tasks.WAITING_TEXT_CHARS + 1)
        self.assertTrue(first["text"].endswith("…"))
        self.assertEqual(first["key"], tasks.waiting(root, payload)["key"])


class LabelTest(StoreTestCase):
    def test_the_record_title_wins_then_the_payload_title_then_the_id(self):
        self.install_version("3.0.0", activate=True)
        root = self.new_project("label")
        project_id = bind.bind(root, provider_names=["claude"])["project_id"]
        record = tasks.record_path(root, project_id, "abcdef123456")
        record.parent.mkdir(parents=True, exist_ok=True)
        rec = tasks._new_record({"session_id": "abcdef123456", "provider": "claude", "cwd": ""}, project_id, 0)
        rec["title"] = "Notificações do app desktop"
        record.write_text(json.dumps(rec), encoding="utf-8")
        self.assertEqual(tasks.label(root, {"session_id": "abcdef123456"})["label"], '"Notificações do…"')
        self.assertEqual(
            tasks.label(root, {"session_id": "zzz999888777", "session_title": "short"})["label"], '"short"'
        )
        self.assertEqual(tasks.label(root, {"session_id": "zzz999888777"})["label"], "zzz99988")
        self.assertEqual(tasks.label(root, {})["label"], "")


@requires_bash()
class SessionWaitingHookTest(StoreTestCase):
    """The script end to end, in a bound project."""

    def setUp(self):
        super().setUp()
        self.install_version("3.0.0", activate=True)
        self.root = self.new_project("waiting")
        self.project_id = bind.bind(self.root, provider_names=["claude"])["project_id"]
        self.queue = project.state_dir(self.root, self.project_id) / notifications.QUEUE_FILE

    def run_script(self, script, payload, env=None):
        environ = dict(os.environ)
        environ.pop("DEVTEAM_UNATTENDED_RUN", None)
        environ.update(env or {})
        return subprocess.run(
            ["bash", str(script)], cwd=str(self.root), input=json.dumps(payload).encode("utf-8"),
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=environ, check=True,
        )

    def queued(self):
        if not self.queue.exists():
            return []
        return [json.loads(line) for line in self.queue.read_text(encoding="utf-8").splitlines()]

    def set_language(self, lang):
        prefs = self.root / ".dev-team-agents" / "resolved" / "preferences.json"
        data = json.loads(prefs.read_text(encoding="utf-8")) if prefs.exists() else {}
        data["language"] = lang
        prefs.parent.mkdir(parents=True, exist_ok=True)
        prefs.write_text(json.dumps(data), encoding="utf-8")

    def test_each_provider_raises_one_notice_per_prompt(self):
        # Without a transcript an approval is keyed by the wall-clock minute, so the two
        # deliveries of one prompt would count as two when they straddle a minute boundary.
        transcript = self.tmp / "transcript.jsonl"
        transcript.write_text('{"a": 1}\n', encoding="utf-8")
        for provider in providers.ALL_PROVIDERS:
            for kind in ("question", "permission"):
                with self.subTest(provider=provider, kind=kind):
                    payload = dict(FIXTURES[provider][kind], transcript_path=str(transcript))
                    for _ in range(2):
                        result = self.run_script(SESSION_WAITING, payload)
                        self.assertEqual(result.stdout, b"")
        rows = [r for r in self.queued() if r["code"] == "session.waiting"]
        self.assertEqual(len(rows), 2 * len(providers.ALL_PROVIDERS))
        self.assertTrue(all(r["level"] == "info" for r in rows))

    def test_the_question_names_the_session_and_quotes_the_question(self):
        self.run_script(SESSION_WAITING, FIXTURES["opencode"]["question"])
        (row,) = [r for r in self.queued() if r["code"] == "session.waiting"]
        self.assertEqual(row["message"], '"[QA] 3 - Plano…": ' + QUESTION)
        self.run_script(SESSION_WAITING, FIXTURES["codex"]["question"])
        codex = [r for r in self.queued() if r["code"] == "session.waiting"][-1]
        self.assertTrue(codex["message"].startswith("codex-s1: "), codex["message"])
        self.assertTrue(codex["message"].endswith(" (+1)"), codex["message"])

    def test_the_approval_follows_the_language_preference(self):
        expected = {
            "en": "is waiting for your approval to run Bash: git push origin main",
            "pt-BR": "está esperando sua aprovação para rodar Bash: git push origin main",
            "es": "está esperando tu aprobación para ejecutar Bash: git push origin main",
        }
        for lang, text in expected.items():
            with self.subTest(lang=lang):
                self.queue.unlink(missing_ok=True)
                self.set_language(lang)
                self.run_script(SESSION_WAITING, FIXTURES["codex"]["permission"])
                (row,) = [r for r in self.queued() if r["code"] == "session.waiting"]
                self.assertEqual(row["message"], "codex-s1 " + text)

    def test_a_claude_approval_is_in_the_users_language(self):
        self.set_language("pt-BR")
        self.run_script(SESSION_WAITING, FIXTURES["claude"]["permission"])
        (row,) = [r for r in self.queued() if r["code"] == "session.waiting"]
        self.assertEqual(row["message"], "claude-s está esperando sua aprovação para rodar Bash")

    def test_an_unattended_run_raises_nothing(self):
        self.run_script(SESSION_WAITING, FIXTURES["claude"]["question"], {"DEVTEAM_UNATTENDED_RUN": "1"})
        self.assertEqual([r for r in self.queued() if r["code"] == "session.waiting"], [])

    def test_the_pre_tool_use_dispatcher_raises_it_for_a_question_and_not_for_bash(self):
        self.run_script(PRE_TOOL_USE, FIXTURES["claude"]["question"])
        self.run_script(PRE_TOOL_USE, {
            "session_id": "claude-s1", "hook_event_name": "PreToolUse", "tool_name": "Bash",
            "tool_input": {"command": "echo AskUserQuestion"},
        })
        rows = [r for r in self.queued() if r["code"] == "session.waiting"]
        self.assertEqual(len(rows), 1)
        self.assertTrue(rows[0]["message"].endswith(QUESTION))


class WiringTest(unittest.TestCase):
    """Each provider reaches `session-waiting.sh` for an approval prompt."""

    #: Where each provider's approval prompt is wired. A provider added without a row fails.
    APPROVAL_WIRING = {"claude": "Notification", "codex": "PermissionRequest", "opencode": "permission.asked"}

    def test_every_provider_wires_the_approval_prompt(self):
        self.assertEqual(set(self.APPROVAL_WIRING), set(providers.ALL_PROVIDERS))
        self.assertIn(("Notification", "session-waiting.sh"), hooks.EVENTS)
        self.assertEqual(hooks.MATCHERS["Notification"], "permission_prompt")
        self.assertEqual(codex_hooks_merge.SCRIPTS["PermissionRequest"], "session-waiting.sh")
        # ADR-0089: Codex runs the autopilot denial beside it, in the same group.
        self.assertEqual(codex_hooks_merge.ALONGSIDE["PermissionRequest"], ("autopilot-permission.sh",))
        self.assertEqual(codex_hooks_merge.MANAGED_EVENTS, providers.CODEX_MANAGED_EVENTS)
        plugin = (REPO_ROOT / "opencode" / "plugin" / "dev-team-agents.ts").read_text(encoding="utf-8")
        self.assertIn('"permission.asked"', plugin)
        self.assertIn("session-waiting.sh", plugin)
        installer = (REPO_ROOT / "scripts" / "install.sh").read_text(encoding="utf-8")
        self.assertIn('_inject_hook "Notification" "$SESSION_WAITING_HOOK"', installer)

    def test_the_script_raises_nothing_while_an_autopilot_run_is_active(self):
        # ADR-0080 amended by ADR-0089; the behavior is run end to end in test_autopilot_hooks_*.py.
        script = (HOOKS / "session-waiting.sh").read_text(encoding="utf-8")
        self.assertIn("devteam_autopilot_guard active", script)
        self.assertLess(script.index("devteam_autopilot_guard active"), script.index("devteam_task_board_init"))

    def test_the_question_tools_of_every_provider_pass_the_pre_tool_use_gate(self):
        gate = (HOOKS / "pre-tool-use" / "06-session-waiting.sh").read_text(encoding="utf-8")
        for tool in ("AskUserQuestion", "request_user_input"):
            self.assertIn(tool, gate)
        self.assertEqual(
            tasks.WAITING_QUESTION_TOOLS, frozenset({"AskUserQuestion", "request_user_input", "request_user_input_async"})
        )


if __name__ == "__main__":
    unittest.main()
