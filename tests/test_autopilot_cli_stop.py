"""Autopilot CLI (ADR-0089): the Stop gate, the end of a run and parallel runs."""

from __future__ import annotations

import json
import os
import time
import unittest
import unittest.mock
from pathlib import Path

import devteam_support  # noqa: F401 - puts `devteam` on sys.path
from autopilot_cli_support import PROMPT_PAYLOADS, SESSION, AutopilotCase, git

from devteam import autopilot, jsonio, notifications, project, providers


class FromHookTest(AutopilotCase):
    def question(self, **extra):
        payload = {"hook_event_name": "PreToolUse", "session_id": SESSION, "tool_name": "AskUserQuestion",
                   "tool_input": {"questions": [{"question": "Which db?", "options": [{"label": "pg"}, {"label": "mysql"}]},
                                                {"question": "And cache?"}]}}
        payload.update(extra)
        return payload

    def test_a_question_payload_is_logged_without_a_class(self):
        self.started()
        self.assertEqual(autopilot.defer_from_hook(self.root, self.question(), now=self.t0 + 1), {"id": "D-001"})
        entry = autopilot.read_entries(self.run_dir(autopilot.status(self.root)["run"]))[0]
        self.assertEqual((entry["kind"], entry["class"], entry["source"], entry["status"]), ("question", None, "hook", "open"))
        self.assertEqual((entry["question"], entry["options"]), ("Which db?", ["pg", "mysql"]))
        self.assertIn("And cache?", entry["context"])

    def test_the_question_of_every_provider_shape_is_read(self):
        self.started()
        shapes = (
            self.question(),
            {"session_id": SESSION, "tool": "question", "tool_name": "AskUserQuestion", "args": {"questions": [{"question": "opencode?"}]}},
            {"hook_event_name": "PreToolUse", "session_id": SESSION, "turn_id": "t", "tool_name": "request_user_input",
             "tool_input": {"questions": [{"id": "a", "question": "codex?", "options": [{"label": "x"}]}]}},
        )
        for index, shape in enumerate(shapes):
            with self.subTest(shape=index):
                self.assertTrue(autopilot.defer_from_hook(self.root, shape, now=self.t0 + 100 * (index + 1))["id"])
        self.assertEqual([e["question"] for e in autopilot.read_entries(self.run_dir(autopilot.status(self.root)["run"]))],
                         ["Which db?", "opencode?", "codex?"])

    def test_permission_prompts_are_logged_and_a_secret_in_a_question_is_redacted(self):
        self.started()
        token = "ghp_" + "Zz9Yy8Xx" * 5
        autopilot.defer_from_hook(self.root, {"hook_event_name": "PermissionRequest", "session_id": SESSION, "tool_name": "Bash",
                                              "tool_input": {"command": "curl -H 'Authorization: Bearer {}' https://x".format(token)}}, now=self.t0)
        autopilot.defer_from_hook(self.root, {"hook_event_name": "permission.asked", "session_id": SESSION, "permission": "edit",
                                              "patterns": ["src/*"]}, now=self.t0 + 50)
        autopilot.defer_from_hook(self.root, self.question(tool_input={"questions": [{"question": "Use token {}?".format(token)}]}),
                                  now=self.t0 + 100)
        raw = (self.run_dir(autopilot.status(self.root)["run"]) / "decisions.jsonl").read_text()
        self.assertNotIn(token, raw)
        kinds = [e["kind"] for e in autopilot.read_entries(self.run_dir(autopilot.status(self.root)["run"]))]
        self.assertEqual(kinds, ["permission", "permission", "question"])

    def test_a_repeat_within_seconds_is_one_entry_and_other_sessions_are_ignored(self):
        self.started()
        first = autopilot.defer_from_hook(self.root, self.question(), now=self.t0)
        again = autopilot.defer_from_hook(self.root, self.question(), now=self.t0 + 2)
        self.assertEqual(first, again)
        self.assertEqual(autopilot.defer_from_hook(self.root, self.question(session_id="stranger"))["id"], None)
        child = self.question(session_id="child", parent_id=SESSION)
        self.assertTrue(autopilot.defer_from_hook(self.root, child, now=self.t0 + 60)["id"])

    def test_no_run_no_entry_and_never_a_failure(self):
        self.assertEqual(autopilot.defer_from_hook(self.root, self.question()), {"id": None})
        for junk in (None, [], "x", {}):
            self.assertEqual(autopilot.defer_from_hook(self.root, junk), {"id": None})
        code, out, _err = self.run_cli("autopilot", "defer", "--from-hook", "--project-root", str(self.root), "--json",
                                       input_text="}{")
        self.assertEqual((code, json.loads(out)["id"]), (0, None))

    def test_the_cli_answers_with_the_id_in_json_and_a_line_for_a_person(self):
        self.started()
        code, out, _err = self.run_cli("autopilot", "defer", "--from-hook", "--project-root", str(self.root), "--json",
                                       input_text=json.dumps(self.question()))
        self.assertEqual((code, json.loads(out)["id"], json.loads(out)["ok"]), (0, "D-001", True))
        code, out, _err = self.run_cli("autopilot", "defer", "--from-hook", "--project-root", str(self.root),
                                       input_text=json.dumps(self.question(), sort_keys=True))
        self.assertEqual((code, out.strip()), (0, "logged as D-001"))


class StopCheckTest(AutopilotCase):
    def stop(self, offset=10, **payload):
        payload.setdefault("session_id", SESSION)
        return autopilot.stop_check(self.root, payload, now=self.t0 + offset)

    def edit_run(self, run, **caps):
        stored = self.stored(run)
        stored["caps"].update(caps)
        jsonio.write_json_atomic(self.run_dir(run) / "run.json", stored)

    def test_no_run_or_other_session_never_blocks(self):
        self.assertEqual(self.stop(), {"block": False, "reason": ""})
        self.started()
        self.assertFalse(self.stop(session_id="stranger")["block"])

    def test_an_active_run_blocks_with_a_short_reason(self):
        run = self.started()
        result = self.stop()
        self.assertTrue(result["block"])
        self.assertTrue(result["reason"].startswith("[DEVTEAM:AUTOPILOT]"))
        self.assertIn("skills/shared/autopilot/SKILL.md", result["reason"])
        self.assertIn(run["run_id"], result["reason"])
        self.assertIn("one", result["reason"])
        self.assertLess(len(result["reason"]), 400)
        self.assertEqual(self.stored(run)["counters"]["continuations"], 1)

    def test_when_every_step_is_settled_the_reason_asks_for_the_report_and_end(self):
        run = self.started(steps=("only",))
        autopilot.set_step(self.root, "only" and "1", "done", now=self.t0 + 1)
        self.assertIn("devteam autopilot end", self.stop()["reason"])

    def assertClosing(self, result, run, end_reason):
        """The one closing turn: a single marked line that names the run and no command."""
        reason = result["reason"]
        self.assertTrue(result["block"])
        self.assertTrue(reason.startswith("[DEVTEAM:AUTOPILOT]"), reason)
        self.assertEqual(reason.splitlines(), [reason])
        for needle in (run["run_id"], "ended ({})".format(end_reason), "start no new work before they answer", "push",
                       "§ Next-step Questions"):
            self.assertIn(needle, reason)
        for command in ("/devteam:", "$devteam-"):
            self.assertNotIn(command, reason)

    def finished(self):
        queue = notifications.read_queue(Path(project.state_dir(self.root)) / "notifications.jsonl")
        return [r for r in queue if r["code"] == autopilot.NOTIFY_CODE]

    def test_the_budget_ends_the_run_and_blocks_once_to_close(self):
        run = self.started(hours=1)
        self.assertClosing(self.stop(offset=3601), run, "budget-exhausted")
        self.assertEqual((self.stored(run)["status"], self.stored(run)["end_reason"]), ("ended", "budget-exhausted"))
        self.assertEqual(self.stop(offset=3601), {"block": False, "reason": ""})
        self.assertEqual(self.stop(offset=3602), {"block": False, "reason": ""})
        self.assertEqual(len(self.finished()), 1)

    def test_a_run_of_an_orchestration_ends_without_a_closing_block(self):
        run = self.started(hours=1)
        stored = self.stored(run)
        stored["orchestration_id"] = "orch-1"
        jsonio.write_json_atomic(self.run_dir(run) / "run.json", stored)
        self.assertEqual(self.stop(offset=3601), {"block": False, "reason": ""})
        self.assertEqual(self.stored(run)["end_reason"], "budget-exhausted")
        self.assertEqual(len(self.finished()), 1)

    def test_another_session_or_no_session_id_gets_no_closing_block(self):
        run = self.started(hours=1)
        for session, status in (("stranger", "active"), (None, "ended")):
            with self.subTest(session=session):
                self.assertEqual(self.stop(offset=3601, session_id=session), {"block": False, "reason": ""})
                self.assertEqual(self.stored(run)["status"], status)

    def test_the_hard_maximum_ends_the_run_expired(self):
        run = self.started(hours=1)
        self.edit_run(run, hard_max_hours=0.5)
        self.assertClosing(self.stop(offset=1801), run, "expired")
        self.assertFalse(self.stop(offset=1802)["block"])
        self.assertEqual(self.stored(run)["end_reason"], "expired")

    def test_the_continuation_cap_ends_the_run(self):
        run = self.started()
        self.edit_run(run, max_continuations=2, no_progress_stops=99)
        self.assertTrue(self.stop(1)["block"])
        self.assertTrue(self.stop(2)["block"])
        self.assertClosing(self.stop(3), run, "stalled")
        self.assertFalse(self.stop(4)["block"])
        self.assertEqual(self.stored(run)["end_reason"], "stalled")

    def test_three_stops_without_progress_end_stalled(self):
        run = self.started()
        self.assertTrue(self.stop(1)["block"])
        self.assertTrue(self.stop(2)["block"])
        self.assertClosing(self.stop(3), run, "stalled")
        self.assertEqual(self.stop(4), {"block": False, "reason": ""})
        self.assertEqual((self.stored(run)["status"], self.stored(run)["end_reason"]), ("ended", "stalled"))

    def test_a_new_commit_a_decision_or_a_settled_step_is_progress(self):
        run = self.started()
        self.assertTrue(self.stop(1)["block"])
        self.assertTrue(self.stop(2)["block"])
        self.commit("a.txt")
        self.assertTrue(self.stop(3)["block"])
        self.assertEqual(self.stored(run)["counters"]["no_progress_stops"], 0)
        self.assertTrue(self.stop(4)["block"])
        autopilot.defer(self.root, "question", {"question": "q"})
        self.assertTrue(self.stop(5)["block"])
        self.assertTrue(self.stop(6)["block"])
        autopilot.set_step(self.root, "1", "done", now=self.t0 + 7)
        self.assertTrue(self.stop(8)["block"])
        self.assertTrue(self.stop(9)["block"])
        self.assertEqual(self.stored(run)["status"], "active")

    def test_the_waiting_marker_lets_the_stop_through_and_changes_no_counter(self):
        run = self.started()
        before = self.stored(run)["counters"]
        messages = ("Waiting.\n<!-- autopilot: waiting -->", "<!--autopilot:waiting-->", "Waiting.\n\n[//]: # (autopilot: waiting)",
                    "[//]: #(AUTOPILOT:waiting)", "   [//]:  #  ( autopilot: waiting )  ", "Waiting.\r\n\r\n[//]: # (autopilot: waiting)\r\n",
                    "Waiting.\n\n<!-- autopilot: waiting -->\n\n\n")
        for message in messages:
            with self.subTest(message=message):
                self.assertEqual(self.stop(last_assistant_message=message), {"block": False, "reason": ""})
        after = self.stored(run)["counters"]
        self.assertEqual({k: v for k, v in after.items() if k not in ("waiting_stops", "last_waiting_at", "last_stop", "last_waiting_fp")},
                         {k: v for k, v in before.items() if k not in ("waiting_stops", "last_waiting_at", "last_stop", "last_waiting_fp")})
        self.assertEqual((after["waiting_stops"], after["last_stop"]), (len(messages), "waiting"))
        self.assertEqual(after["last_waiting_at"], autopilot._iso(self.t0 + 10))
        self.assertTrue(self.stop(last_assistant_message="no marker here")["block"])
        self.assertEqual(self.stored(run)["counters"]["last_stop"], "continued")
        self.assertEqual(self.stored(run)["counters"]["waiting_stops"], len(messages))

    def wait(self, offset=5, **kwargs):
        return autopilot.request_wait(self.root, now=self.t0 + offset, **kwargs)

    def test_wait_records_a_one_shot_signal_that_lets_one_stop_through_and_is_consumed(self):
        run = self.started()
        body = self.wait()
        self.assertEqual(body["wait_requested_at"], self.t0 + 5)
        self.assertEqual(self.stored(run)["counters"]["wait_requested_at"], self.t0 + 5)
        self.assertEqual(self.stop(offset=10), {"block": False, "reason": ""})
        counters = self.stored(run)["counters"]
        self.assertNotIn("wait_requested_at", counters)
        self.assertEqual((counters["waiting_stops"], counters["last_stop"], counters["continuations"]), (1, "waiting", 0))
        self.assertEqual(counters["last_waiting_at"], autopilot._iso(self.t0 + 10))
        self.assertTrue(self.stop(offset=11)["block"])
        self.assertEqual(self.stored(run)["counters"]["continuations"], 1)

    #: How each provider hands the final assistant text to a Stop: one entry per provider in `providers.ALL_PROVIDERS`.
    STOP_SHAPES = {"claude": "transcript", "opencode": "message", "codex": "message"}

    def event(self, provider, text):
        shape = self.STOP_SHAPES[provider]
        if shape == "message":
            return {"session_id": SESSION, "last_assistant_message": text}
        path = Path(self.root) / "transcript-{}.jsonl".format(abs(hash(text)))
        path.write_text(json.dumps({"type": "assistant", "message": {"role": "assistant", "content": text}}) + "\n")
        return {"session_id": SESSION, "transcript_path": str(path)}

    def deliver(self, payload, offset, times=2):
        return [autopilot.stop_check(self.root, dict(payload), now=self.t0 + offset) for _ in range(times)]

    def test_every_provider_has_a_stop_shape(self):
        self.assertEqual(set(self.STOP_SHAPES), set(providers.ALL_PROVIDERS))

    def test_a_wait_signal_survives_a_stop_delivered_twice_on_every_provider(self):
        run = self.started()
        allowed = {"block": False, "reason": ""}
        for number, provider in enumerate(providers.ALL_PROVIDERS, start=1):
            with self.subTest(provider=provider):
                self.wait(offset=number * 10)
                text = "agent running, back soon {}".format(provider)
                self.assertEqual(self.deliver(self.event(provider, text), number * 10 + 3), [allowed, allowed])
                counters = self.stored(run)["counters"]
                self.assertEqual((counters["waiting_stops"], counters["no_progress_stops"], counters["continuations"]),
                                 (number, 0, 0))
                self.assertNotIn("agent running", json.dumps(counters))

    def test_three_waiting_turns_delivered_twice_do_not_end_the_run(self):
        run = self.started()
        for turn in range(3):
            self.wait(offset=5 + turn * 10)
            results = self.deliver({"session_id": SESSION, "last_assistant_message": "waiting turn {}".format(turn)}, 8 + turn * 10)
            self.assertEqual([r["block"] for r in results], [False, False])
        stored = self.stored(run)
        self.assertEqual(stored["status"], "active")
        self.assertEqual((stored["counters"]["waiting_stops"], stored["counters"]["no_progress_stops"]), (3, 0))

    def test_a_new_waiting_turn_with_the_same_text_is_counted_and_consumes_its_signal(self):
        run = self.started()
        payload = {"session_id": SESSION, "last_assistant_message": "Waiting for the review agent."}
        for turn in (1, 2):
            self.wait(offset=turn * 10)
            self.assertFalse(autopilot.stop_check(self.root, dict(payload), now=self.t0 + turn * 10 + 3)["block"])
            counters = self.stored(run)["counters"]
            self.assertEqual(counters["waiting_stops"], turn)
            self.assertNotIn("wait_requested_at", counters)
        self.assertTrue(self.stop(offset=30, last_assistant_message="something else")["block"])

    def test_a_repeat_is_single_use_and_the_third_delivery_is_judged_normally(self):
        run = self.started()
        payload = {"session_id": SESSION, "last_assistant_message": "same words"}
        self.wait()
        results = [autopilot.stop_check(self.root, dict(payload), now=self.t0 + 10 + n)["block"] for n in range(3)]
        self.assertEqual(results, [False, False, True])
        counters = self.stored(run)["counters"]
        self.assertEqual((counters["waiting_stops"], counters["no_progress_stops"], counters["continuations"]), (1, 1, 1))

    def test_a_repeat_after_the_window_is_not_a_repeat(self):
        run = self.started()
        payload = {"session_id": SESSION, "last_assistant_message": "same words"}
        self.wait()
        self.assertFalse(autopilot.stop_check(self.root, dict(payload), now=self.t0 + 10)["block"])
        late = 10 + int(autopilot.STOP_REPEAT_WINDOW) + 1
        self.assertTrue(autopilot.stop_check(self.root, dict(payload), now=self.t0 + late)["block"])
        self.assertEqual(self.stored(run)["counters"]["waiting_stops"], 1)

    def test_a_repeat_outside_the_ttl_or_without_text_is_not_a_repeat(self):
        run = self.started()
        self.edit_run(run, no_progress_stops=1000, max_continuations=1000)
        self.wait()
        payload = {"session_id": SESSION, "last_assistant_message": "same words"}
        self.assertFalse(autopilot.stop_check(self.root, dict(payload), now=self.t0 + 10)["block"])
        late = 10 + int(autopilot.WAIT_SIGNAL_TTL) + 1
        self.assertTrue(autopilot.stop_check(self.root, dict(payload), now=self.t0 + late)["block"])
        self.wait(offset=late + 1)
        self.assertFalse(self.stop(offset=late + 2)["block"])
        self.assertTrue(self.stop(offset=late + 3)["block"])

    def test_a_genuine_no_progress_stop_still_counts_and_stalls_at_the_cap(self):
        run = self.started()
        self.wait()
        self.assertFalse(self.stop(last_assistant_message="waiting")["block"])
        self.assertTrue(self.stop(offset=11, last_assistant_message="a different turn")["block"])
        self.assertTrue(self.stop(offset=12, last_assistant_message="another turn")["block"])
        self.stop(offset=13, last_assistant_message="one more turn")
        stored = self.stored(run)
        self.assertEqual((stored["end_reason"], stored["counters"]["no_progress_stops"]), ("stalled", 3))

    def test_the_read_only_fallback_does_not_block_a_repeat_of_a_waiting_stop(self):
        run = self.started()
        self.wait()
        payload = {"session_id": SESSION, "last_assistant_message": "agent running"}
        self.assertFalse(autopilot.stop_check(self.root, dict(payload), now=self.t0 + 10)["block"])
        self.assertEqual(autopilot._stop_gate(self.stored(run), payload, self.t0 + 11), "repeat")
        self.assertEqual(autopilot._stop_gate(self.stored(run), {"session_id": SESSION}, self.t0 + 11), "go")

    def test_a_stale_or_malformed_wait_signal_is_ignored(self):
        run = self.started()
        self.edit_run(run, no_progress_stops=1000, max_continuations=1000)
        stale = autopilot.WAIT_SIGNAL_TTL
        for value in (self.t0 + 10 - stale - 1, self.t0 + 10 + autopilot.WAIT_SIGNAL_SKEW + 1, 10 ** 400, -(10 ** 400),
                      True, False, -5, float("nan"), float("inf"),
                      "soon", None, [1]):
            with self.subTest(value=value):
                stored = self.stored(run)
                stored["counters"]["wait_requested_at"] = value
                jsonio.write_json_atomic(self.run_dir(run) / "run.json", stored)
                self.assertTrue(self.stop(offset=10)["block"])
        self.assertEqual(self.stored(run)["counters"].get("waiting_stops", 0), 0)
        stored = self.stored(run)
        stored["counters"]["wait_requested_at"] = self.t0 + 10 - autopilot.WAIT_SIGNAL_TTL
        jsonio.write_json_atomic(self.run_dir(run) / "run.json", stored)
        self.assertFalse(self.stop(offset=10)["block"])

    def test_wait_refuses_another_session_no_run_and_a_paused_run(self):
        self.assertEqual(self.reason(self.wait)[0], "no_active_run")
        run = self.started()
        self.assertEqual(self.reason(self.wait, session="stranger")[0], "session_mismatch")
        self.assertNotIn("wait_requested_at", self.stored(run)["counters"])
        self.wait(session=SESSION)
        self.assertIn("wait_requested_at", self.stored(run)["counters"])
        self.pause_run()
        self.assertEqual(self.reason(self.wait)[0], "no_active_run")

    def pause_run(self):
        self.assertTrue(autopilot.pause(self.root, PROMPT_PAYLOADS["claude"]("hello"), now=self.t0 + 6)["paused"])

    def test_wait_through_the_cli_is_additive_json_and_refuses_without_a_run(self):
        code, _out, _err = self.run_cli("autopilot", "wait", "--path", str(self.root), "--json")
        self.assertNotEqual(code, 0)
        run = self.started()
        code, out, err = self.run_cli("autopilot", "wait", "--path", str(self.root), "--session", SESSION, "--json")
        self.assertEqual(code, 0, err)
        body = json.loads(out)
        self.assertEqual(body["run"]["run_id"], run["run_id"])
        self.assertIsInstance(body["wait_requested_at"], (int, float))
        code, _out, _err = self.run_cli("autopilot", "wait", "--path", str(self.root), "--session", "stranger", "--json")
        self.assertNotEqual(code, 0)

    def test_a_busy_lock_honors_a_fresh_wait_signal_without_consuming_it(self):
        run = self.started()
        self.wait()
        result, untouched = self.busy_stop(run)
        self.assertEqual(result, {"block": False, "reason": ""})
        self.assertTrue(untouched)
        self.assertEqual(self.stored(run)["counters"]["wait_requested_at"], self.t0 + 5)
        result, untouched = self.busy_stop(run, offset=5 + int(autopilot.WAIT_SIGNAL_TTL) + 1)
        self.assertTrue(result["block"])
        self.assertTrue(untouched)
        self.assertEqual(self.stored(run)["counters"]["wait_requested_at"], self.t0 + 5)

    def test_a_signal_a_few_seconds_ahead_of_the_clock_still_counts_and_a_second_busy_stop_also_ends(self):
        run = self.started()
        self.wait(offset=12)
        for _ in range(2):
            result, untouched = self.busy_stop(run, offset=10)
            self.assertEqual(result, {"block": False, "reason": ""})
            self.assertTrue(untouched)
        self.assertFalse(self.stop(offset=10)["block"])
        self.assertNotIn("wait_requested_at", self.stored(run)["counters"])

    def test_progress_clears_a_wait_signal(self):
        run = self.started()
        self.wait(offset=1)
        autopilot.set_step(self.root, "1", "running", now=self.t0 + 2)
        self.assertIn("wait_requested_at", self.stored(run)["counters"])
        autopilot.set_step(self.root, "1", "done", now=self.t0 + 3)
        self.assertNotIn("wait_requested_at", self.stored(run)["counters"])
        self.assertTrue(self.stop(offset=4)["block"])

    def test_a_waiting_marker_counts_only_as_the_last_non_blank_line(self):
        self.started()
        messages = ("I am [//]: # (autopilot: waiting) right now", "[//]: # (autopilot: waiting) and then more",
                    "[//]: # (autopilot: waiting)\nand more text after it", "<!-- autopilot: waiting -->\nand more text after it",
                    "<!-- autopilot: waiting --> then more", "Write `<!-- autopilot: waiting -->` when idle, as the skill says",
                    "```\n[//]: # (autopilot: waiting)\n```", "```\n<!-- autopilot: waiting -->\n```\n\nDone.",
                    "    [//]: # (autopilot: waiting)", "    <!-- autopilot: waiting -->", "\t<!-- autopilot: waiting -->",
                    "\t[//]: # (autopilot: waiting)", "> [//]: # (autopilot: waiting)", "[//]: # (autopilot: waiting",
                    "[//]: # autopilot: waiting")
        for message in messages:
            with self.subTest(message=message):
                self.assertFalse(autopilot.is_waiting(message))
        for message in ("[//]: # (autopilot: waiting)", "Waiting.\n\n<!-- autopilot: waiting -->\n", "\n\n  <!--autopilot:waiting-->  "):
            with self.subTest(message=message):
                self.assertTrue(autopilot.is_waiting(message))
        self.assertFalse(autopilot.is_waiting(""))
        self.assertFalse(autopilot.is_waiting(None))
        # Three blocks in a row with no progress end a run (`stalled`), so the stop itself is checked once.
        self.assertTrue(self.stop(last_assistant_message=messages[0])["block"])
        self.assertTrue(self.stop(last_assistant_message=messages[5])["block"])
        self.assertNotIn("waiting_stops", self.stored(autopilot.status(self.root)["run"]).get("counters", {}))

    def test_the_marker_is_read_from_a_claude_transcript(self):
        self.started()
        transcript = self.tmp / "t.jsonl"
        for text in ("<!-- autopilot: waiting -->", "Waiting.\n\n[//]: # (autopilot: waiting)"):
            with self.subTest(text=text):
                lines = [{"type": "user", "message": {"role": "user", "content": "go"}},
                         {"type": "assistant", "message": {"role": "assistant", "content": [{"type": "text", "text": text}]}}]
                transcript.write_text("\n".join(json.dumps(l) for l in lines) + "\n")
                self.assertFalse(self.stop(transcript_path=str(transcript))["block"])
        lines[1]["message"]["content"][0]["text"] = "Waiting. [//]: # (autopilot: waiting) maybe"
        transcript.write_text("\n".join(json.dumps(l) for l in lines) + "\n")
        self.assertTrue(self.stop(transcript_path=str(transcript))["block"])

    def test_an_ended_or_malformed_state_never_blocks_and_never_raises(self):
        run = self.started()
        autopilot.end(self.root, now=self.t0 + 1)
        self.assertFalse(self.stop()["block"])
        for junk in (None, [], "x"):
            self.assertEqual(autopilot.stop_check(self.root, junk), {"block": False, "reason": ""})
        (self.run_dir(run) / "run.json").write_text("{not json")
        self.assertEqual(autopilot.stop_check(self.root, {"session_id": SESSION}), {"block": False, "reason": ""})

    def busy_stop(self, run, offset=10, **payload):
        """A Stop while another process holds the run lock; returns the result and whether anything was written."""
        from devteam import lock
        path = self.run_dir(run)
        before = {p.name: p.read_bytes() for p in path.iterdir() if p.is_file()}
        with unittest.mock.patch.object(autopilot, "HOOK_LOCK_TIMEOUT", 0.1):
            with lock.Lock(str(autopilot._state_dir(self.root) / autopilot.LOCK_NAME), timeout=1.0):
                result = self.stop(offset=offset, **payload)
        after = {p.name: p.read_bytes() for p in path.iterdir() if p.is_file()}
        return result, before == after

    def test_a_busy_lock_still_continues_the_sessions_own_active_run_without_writing(self):
        run = self.started()
        result, untouched = self.busy_stop(run)
        self.assertTrue(result["block"])
        self.assertIn("lock was busy", result["reason"])
        self.assertIn(run["run_id"], result["reason"])
        self.assertTrue(untouched)
        self.assertEqual(self.stored(run)["counters"]["continuations"], 0)

    def test_a_busy_lock_does_not_continue_another_session_or_an_expired_or_waiting_run(self):
        run = self.started(hours=1)
        for offset, payload in ((10, {"session_id": "stranger"}), (3601, {}),
                                (10, {"last_assistant_message": "Idle.\n\n[//]: # (autopilot: waiting)"})):
            result, untouched = self.busy_stop(run, offset=offset, **payload)
            self.assertEqual(result, {"block": False, "reason": ""}, payload)
            self.assertTrue(untouched)

    def planted_stop(self, owner):
        """A Stop while the lock directory holds a hand-written owner record; the planter never runs."""
        import shutil
        lock_dir = autopilot._state_dir(self.root) / autopilot.LOCK_NAME
        lock_dir.mkdir(parents=True)
        (lock_dir / "owner.json").write_text(json.dumps(owner))
        try:
            with unittest.mock.patch.object(autopilot, "HOOK_LOCK_TIMEOUT", 0.1):
                return self.stop()
        finally:
            shutil.rmtree(str(lock_dir), ignore_errors=True)

    def test_a_planted_or_stuck_lock_never_gives_a_lock_free_continuation(self):
        import socket
        import time
        self.started()
        base = {"host": socket.gethostname(), "token": "x"}
        for label, owner in (
                ("pid 1", dict(base, pid=1, acquired_at=time.time())),
                ("future acquired_at", dict(base, pid=os.getpid(), acquired_at=time.time() + 3600)),
                ("older than the bound", dict(base, pid=os.getpid(), acquired_at=time.time() - 120)),
                ("NaN acquired_at", dict(base, pid=os.getpid(), acquired_at=float("nan"))),
                ("Infinity acquired_at", dict(base, pid=os.getpid(), acquired_at=float("inf"))),
                ("-Infinity acquired_at", dict(base, pid=os.getpid(), acquired_at=float("-inf"))),
                ("no pid", dict(base, acquired_at=time.time())),
                ("other host", dict(base, host="elsewhere", pid=os.getpid(), acquired_at=time.time()))):
            with self.subTest(label):
                self.assertEqual(self.planted_stop(owner), {"block": False, "reason": ""})

    def test_a_fresh_live_holder_does_continue_lock_free(self):
        import socket
        import time
        self.started()
        owner = {"host": socket.gethostname(), "pid": os.getpid(), "acquired_at": time.time() - 5, "token": "x"}
        self.assertTrue(self.planted_stop(owner)["block"])

    def test_a_busy_lock_allows_no_more_than_the_locked_path_at_the_no_progress_cap(self):
        run = self.started()
        self.edit_run(run, no_progress_stops=2)
        self.assertTrue(self.busy_stop(run)[0]["block"])
        self.edit_run(run, no_progress_stops=1)
        self.assertFalse(self.busy_stop(run)[0]["block"])

    def test_a_busy_lock_does_not_continue_a_run_at_a_cap(self):
        run = self.started()
        for caps in ({"max_continuations": 0}, {"no_progress_stops": 0}):
            self.edit_run(run, **caps)
            result, untouched = self.busy_stop(run)
            self.assertEqual(result, {"block": False, "reason": ""}, caps)
            self.assertTrue(untouched)

    def test_a_busy_lock_without_a_session_id_does_not_continue(self):
        run = self.started()
        with unittest.mock.patch.object(autopilot, "HOOK_LOCK_TIMEOUT", 0.1):
            from devteam import lock
            with lock.Lock(str(autopilot._state_dir(self.root) / autopilot.LOCK_NAME), timeout=1.0):
                result = autopilot.stop_check(self.root, {}, now=self.t0 + 10)
        self.assertEqual(result, {"block": False, "reason": ""})

    def test_the_cli_answers_in_json_and_never_writes_json_for_a_person(self):
        self.started()
        payload = json.dumps({"session_id": SESSION})
        code, out, _err = self.run_cli("autopilot", "stop-check", "--project-root", str(self.root), "--json", input_text=payload)
        self.assertEqual(code, 0)
        body = json.loads(out)
        self.assertEqual(set(body), {"block", "reason", "ok"})
        self.assertTrue(body["block"])
        code, out, _err = self.run_cli("autopilot", "stop-check", "--project-root", str(self.root), input_text=payload)
        self.assertTrue(out.startswith("[DEVTEAM:AUTOPILOT]"), out)


class HookOutputShapeTest(AutopilotCase):
    """What the hook scripts read: the `--json` contract document. Without it a person gets text, never JSON."""

    def hook(self, name, payload, *flags):
        code, out, _err = self.run_cli("autopilot", name, "--project-root", str(self.root), *flags, input_text=json.dumps(payload))
        self.assertEqual(code, 0)
        return out

    def test_pause_prime_and_stop_check_print_their_documented_keys(self):
        self.started()
        self.assertEqual(json.loads(self.hook("prime", {"session_id": SESSION}, "--json"))["active"], True)
        self.assertEqual(set(json.loads(self.hook("prime", {"session_id": SESSION}, "--json"))), {"active", "lines", "run_id", "ok"})
        self.assertTrue(self.hook("prime", {"session_id": SESSION}).startswith("[DEVTEAM:AUTOPILOT] Run "))
        self.assertIs(json.loads(self.hook("pause", PROMPT_PAYLOADS["claude"]("hello"), "--json"))["paused"], True)
        for name in ("pause", "prime", "stop-check"):
            body = json.loads(self.hook(name, {"session_id": SESSION}, "--json"))
            self.assertIs(body["ok"], True)
            with self.assertRaises(ValueError):
                json.loads(self.hook(name, {"session_id": SESSION}))
        self.assertEqual(self.hook("arm", {}, "--json").count("{"), 1)
        for name in ("arm", "pause", "stop-check", "prime", "defer"):
            extra = ("--from-hook",) if name == "defer" else ()
            code, _out, err = self.run_cli("autopilot", name, *extra, "--project-root", str(self.tmp), input_text="\x00[")
            self.assertEqual((code, err), (0, ""), name)


class EndAndReportTest(AutopilotCase):
    def queue(self):
        return notifications.read_queue(Path(project.state_dir(self.root)) / "notifications.jsonl")

    def test_end_queues_one_notice_per_run_with_the_level_of_its_reason(self):
        run = self.started()
        autopilot.end(self.root, "done", now=self.t0 + 10)
        record = self.queue()[0]
        self.assertEqual((record["code"], record["level"], record["dedupe_key"], record["session_id"]),
                         ("autopilot.finished", "info", "autopilot.finished:" + run["run_id"], SESSION))
        self.assertGreater(record["expires_at"], record["ts"])
        self.arm()
        second = self.start(now=self.t0 + 100)
        autopilot.end(self.root, "stalled", now=self.t0 + 200)
        records = self.queue()
        self.assertEqual([r["level"] for r in records], ["info", "warning"])
        self.assertTrue(autopilot._queue_finished(self.root, self.stored(second), self.t0 + 300) is False)
        self.assertEqual(len(self.queue()), 2)

    def test_notifications_can_be_suppressed(self):
        prefs = self.root / ".dev-team-agents" / "resolved" / "preferences.json"
        prefs.parent.mkdir(parents=True, exist_ok=True)
        prefs.write_text(json.dumps({"suppress_notifications": ["info"]}))
        self.started()
        self.assertFalse(autopilot.end(self.root, "done")["notified"])
        self.assertEqual(self.queue(), [])

    def test_report_json_shape_and_markdown(self):
        run = self.started(steps=("alpha", "beta", "gamma"))
        autopilot.defer(self.root, "question", {"question": "Which?", "klass": "C", "commits": ["abc1234"]})
        autopilot.defer(self.root, "question", {"question": "How?", "klass": "B", "taken": "this way", "confidence": "high",
                                                "revert": "git revert abc1234"})
        autopilot.set_step(self.root, "1", "done", commits=["deadbeef"])
        autopilot.park(self.root, "2", "D-001", blocks=["3"])
        autopilot.end(self.root, "blocked")
        body = autopilot.report(self.root)
        self.assertEqual(body["summary"]["steps"], {"done": 1, "parked": 2})
        self.assertEqual(body["summary"]["decisions"], {"class": {"B": 1, "C": 1}, "status": {"open": 2}})
        self.assertEqual([p["id"] for p in body["summary"]["parked"]], ["2", "3"])
        self.assertEqual(body["summary"]["commits"], ["deadbeef", "abc1234"])
        text = autopilot.render_report(body)
        self.assertIn("# Autopilot report — " + run["run_id"], text)
        self.assertIn("| 1 | alpha | done |", text)
        self.assertIn("class C", text)
        for command in ("devteam autopilot resolve", "/devteam:", "$devteam-", "## Review"):
            self.assertNotIn(command, text)
        self.assertLess(text.index("D-001"), text.index("D-002"))

    def test_the_cli_report_list_show_and_resolve(self):
        run = self.started()
        autopilot.defer(self.root, "question", {"question": "q"})
        autopilot.end(self.root)
        base = ("--path", str(self.root))
        code, out, _err = self.run_cli("autopilot", "report", *base)
        self.assertEqual(code, 0)
        self.assertTrue(out.startswith("# Autopilot report"))
        code, out, _err = self.run_cli("autopilot", "report", run["run_id"], "--json", *base)
        body = json.loads(out)
        self.assertEqual(set(body), {"ok", "run", "summary"})
        code, out, _err = self.run_cli("autopilot", "list", "--json", *base)
        self.assertEqual(json.loads(out)["runs"][0]["decisions"], 1)
        self.assertEqual(set(json.loads(out)["runs"][0]),
                         {"run_id", "command", "status", "end_reason", "started_at", "ended_at", "decisions"})
        code, out, _err = self.run_cli("autopilot", "show", run["run_id"], "--json", *base)
        self.assertEqual(len(json.loads(out)["decisions"]), 1)
        code, out, _err = self.run_cli("autopilot", "resolve", run["run_id"], "D-001", "--status", "later", "--json", *base)
        self.assertEqual(json.loads(out)["entry"]["status"], "later")
        code, out, _err = self.run_cli("autopilot", "show", "ap-20000101-000000-0000", "--json", *base)
        self.assertEqual((code, json.loads(out)["details"]["reason"]), (3, "no_such_run"))

    def test_the_cli_refusal_carries_the_reason(self):
        code, out, _err = self.run_cli("autopilot", "start", "--plan", "docs/plan.md", "--command", "sprint", "--step", "a",
                                       "--path", str(self.root), "--json")
        self.assertEqual(code, 3)
        self.assertEqual(json.loads(out)["details"]["reason"], "not_armed")





#: How each provider's hook payload names the session (and its working directory), as a Stop/prime payload.
HOOK_SESSION_PAYLOADS = {
    "claude": lambda sid, cwd=None: dict({"hook_event_name": "Stop", "session_id": sid, "transcript_path": "/t.jsonl"},
                                         **({"cwd": str(cwd)} if cwd else {})),
    "codex": lambda sid, cwd=None: dict({"hook_event_name": "Stop", "session_id": sid, "turn_id": "t1",
                                         "last_assistant_message": "step done"}, **({"cwd": str(cwd)} if cwd else {})),
    "opencode": lambda sid, cwd=None: dict({"sessionID": sid, "last_assistant_message": "step done"},
                                           **({"cwd": str(cwd)} if cwd else {})),
}
#: What a sub-agent's payload adds on each provider (Codex keeps the parent's session id).
SUBAGENT_EXTRA = {"claude": {"agent_id": "a-1"}, "codex": {"agent_id": "a-1"}, "opencode": {"parent_id": "sess-a"}}


class ParallelParityTest(unittest.TestCase):
    def test_every_provider_has_a_case_in_each_parallel_fixture_map(self):
        for name, table in (("HOOK_SESSION_PAYLOADS", HOOK_SESSION_PAYLOADS), ("SUBAGENT_EXTRA", SUBAGENT_EXTRA)):
            self.assertEqual(set(table), set(providers.ALL_PROVIDERS), name)


class ParallelRunsTest(AutopilotCase):
    """Several live runs in one project, one per branch and worktree (a run is bound to its own session)."""

    def setUp(self):
        super().setUp()
        git(self.root, "checkout", "-q", autopilot.base_branch(self.root))
        self.wt = {}
        for name in ("a", "b", "c"):
            path = self.tmp / "wt-{}".format(name)
            git(self.root, "worktree", "add", "-q", "-b", "par/" + name, str(path))
            self.wt[name] = path

    def begin(self, name, session=None, now=None, **kwargs):
        """Arm ``session``, stamp its claim as the guard would for its own `start`, and start in worktree ``name``."""
        session = session or "sess-" + name
        now = now or self.t0
        self.assertTrue(self.arm(session=session, now=now)["armed"])
        autopilot.claim_start(self.root, {"session_id": session}, self.wt[name], now=now)
        return autopilot.start(self.wt[name], "docs/plan.md", "sprint", steps=("one", "two"), now=now, **kwargs)["run"]

    def test_two_armed_sessions_in_two_worktrees_both_start(self):
        run_a = self.begin("a")
        run_b = self.begin("b")
        self.assertNotEqual(run_a["run_id"], run_b["run_id"])
        self.assertEqual((run_a["session_id"], run_a["branch"]), ("sess-a", "par/a"))
        self.assertEqual((run_b["session_id"], run_b["branch"]), ("sess-b", "par/b"))
        status = autopilot.status(self.root)
        self.assertEqual({r["run_id"] for r in status["runs"]}, {run_a["run_id"], run_b["run_id"]})
        self.assertIn(status["run"]["run_id"], {run_a["run_id"], run_b["run_id"]})
        self.assertEqual(autopilot.status(self.root, where=self.wt["a"])["run"]["run_id"], run_a["run_id"])

    def test_start_returns_the_run_id_and_status_lists_every_live_run(self):
        self.assertTrue(self.arm(session="sess-a")["armed"])
        autopilot.claim_start(self.root, {"session_id": "sess-a"}, self.wt["a"], now=self.t0)
        result = autopilot.start(self.wt["a"], "docs/plan.md", "sprint", steps=("one",), now=self.t0)
        self.assertEqual(result["run_id"], result["run"]["run_id"])
        self.assertEqual([r["run_id"] for r in autopilot.status(self.root)["runs"]], [result["run_id"]])

    def test_the_same_worktree_or_branch_is_refused_run_active(self):
        run_a = self.begin("a")
        self.assertTrue(self.arm(session="sess-x")["armed"])
        autopilot.claim_start(self.root, {"session_id": "sess-x"}, self.wt["a"], now=self.t0)
        reason, error = self.reason(autopilot.start, self.wt["a"], "docs/plan.md", "sprint", steps=("one",), now=self.t0)
        self.assertEqual(reason, "run_active")
        self.assertEqual(error.details["run_id"], run_a["run_id"])
        self.assertEqual([a["session_id"] for _p, a in self.armings()], ["sess-x"])

    def test_an_overlap_on_one_pair_of_a_multi_branch_run_is_refused(self):
        self.begin("b", branches=[("par/b", str(self.wt["b"])), ("par/c", str(self.wt["c"]))])
        self.assertTrue(self.arm(session="sess-a")["armed"])
        autopilot.claim_start(self.root, {"session_id": "sess-a"}, self.wt["a"], now=self.t0)
        pairs = [("par/a", str(self.wt["a"])), ("par/c", str(self.wt["c"]))]
        self.assertEqual(self.reason(autopilot.start, self.wt["a"], "docs/plan.md", "sprint", steps=("one",), now=self.t0,
                                     branches=pairs)[0], "run_active")
        # The disjoint pair starts, on a fresh claim: a claim serves one start attempt.
        autopilot.claim_start(self.root, {"session_id": "sess-a"}, self.wt["a"], now=self.t0)
        autopilot.start(self.wt["a"], "docs/plan.md", "sprint", steps=("one",), now=self.t0,
                        branches=[("par/a", str(self.wt["a"]))])

    def test_the_claimants_arming_is_picked_and_the_others_stay(self):
        self.assertTrue(self.arm(session="sess-a")["armed"])
        self.assertTrue(self.arm(session="sess-b")["armed"])
        autopilot.claim_start(self.root, {"session_id": "sess-b"}, self.wt["b"], now=self.t0)
        run = autopilot.start(self.wt["b"], "docs/plan.md", "sprint", steps=("one",), now=self.t0)["run"]
        self.assertEqual(run["session_id"], "sess-b")
        self.assertEqual([a["session_id"] for _p, a in self.armings()], ["sess-a"])

    def test_a_missing_or_stale_claim_is_not_claimed_even_with_one_arming(self):
        self.assertTrue(self.arm(session="sess-a")["armed"])
        reason, error = self.reason(autopilot.start, self.wt["a"], "docs/plan.md", "sprint", steps=("one",), now=self.t0)
        self.assertEqual(reason, "not_claimed")
        self.assertIn("directly in the same session", error.hint)
        autopilot.claim_start(self.root, {"session_id": "sess-a"}, self.wt["a"], now=self.t0)
        self.assertEqual(self.reason(autopilot.start, self.wt["a"], "docs/plan.md", "sprint", steps=("one",),
                                     now=self.t0 + autopilot.CLAIM_TTL + 5)[0], "not_claimed")
        # A claim for another checkout is no claim for this one.
        self.assertEqual(self.reason(autopilot.start, self.wt["b"], "docs/plan.md", "sprint", steps=("one",),
                                     now=self.t0)[0], "not_claimed")

    def test_a_claim_needs_a_live_arming_of_the_calling_session(self):
        self.assertFalse(autopilot.claim_start(self.root, {"session_id": "nobody"}, self.wt["a"], now=self.t0)["claimed"])
        self.assertFalse(autopilot.claim_start(self.root, {}, self.wt["a"], now=self.t0)["claimed"])
        self.assertTrue(self.arm(session="sess-a")["armed"])
        self.assertFalse(autopilot.claim_start(self.root, {"session_id": "sess-a"}, self.wt["a"],
                                               now=self.t0 + autopilot.ARMING_TTL + 1)["claimed"])

    def test_two_fresh_claims_for_one_checkout_are_ambiguous(self):
        for session in ("sess-a", "sess-x"):
            self.assertTrue(self.arm(session=session)["armed"])
            autopilot.claim_start(self.root, {"session_id": session}, self.wt["a"], now=self.t0)
        self.assertEqual(self.reason(autopilot.start, self.wt["a"], "docs/plan.md", "sprint", steps=("one",),
                                     now=self.t0)[0], "ambiguous_arming")

    def test_a_consumed_claim_cannot_start_a_second_run(self):
        self.begin("a")
        self.assertEqual(self.reason(autopilot.start, self.wt["b"], "docs/plan.md", "sprint", steps=("one",),
                                     now=self.t0)[0], "not_armed")

    def test_agent_verbs_resolve_by_run_then_worktree_then_the_only_live_run(self):
        run_a, run_b = self.begin("a"), self.begin("b")
        reason, error = self.reason(autopilot.set_step, self.root, "1", "running")
        self.assertEqual(reason, "ambiguous_run")
        self.assertEqual({r["run_id"] for r in error.details["runs"]}, {run_a["run_id"], run_b["run_id"]})
        self.assertEqual(autopilot.set_step(self.root, "1", "running", where=self.wt["b"])["run"]["run_id"], run_b["run_id"])
        self.assertEqual(autopilot.set_step(self.root, "1", "running", run_id=run_a["run_id"])["run"]["run_id"], run_a["run_id"])
        self.assertEqual(self.reason(autopilot.end, self.root)[0], "ambiguous_run")
        autopilot.end(self.root, run_id=run_a["run_id"], reason="stopped")
        self.assertEqual(autopilot.set_step(self.root, "1", "done")["run"]["run_id"], run_b["run_id"])

    def reset_stalls(self, *runs):
        for run in runs:
            stored = self.stored(run)
            stored["counters"]["no_progress_stops"] = 0
            autopilot._write_run(self.run_dir(run), stored)

    def test_each_stop_continues_only_its_own_run_on_every_provider(self):
        run_a, run_b = self.begin("a"), self.begin("b")
        for provider in providers.ALL_PROVIDERS:
            for sid, run in (("sess-a", run_a), ("sess-b", run_b)):
                with self.subTest(provider=provider, session=sid):
                    self.reset_stalls(run_a, run_b)
                    before = self.stored(run)["counters"]["continuations"]
                    other = self.stored(run_b if run is run_a else run_a)["counters"]["continuations"]
                    result = autopilot.stop_check(self.root, HOOK_SESSION_PAYLOADS[provider](sid), now=self.t0 + 10)
                    self.assertTrue(result["block"])
                    self.assertIn(run["run_id"], result["reason"])
                    self.assertEqual(self.stored(run)["counters"]["continuations"], before + 1)
                    self.assertEqual(self.stored(run_b if run is run_a else run_a)["counters"]["continuations"], other)

    def test_a_stop_with_no_session_id_and_two_runs_does_nothing_but_the_cwd_picks_one(self):
        run_a, _run_b = self.begin("a"), self.begin("b")
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                self.assertFalse(autopilot.stop_check(self.root, {"hook_event_name": "Stop"}, now=self.t0 + 10)["block"])
                self.assertFalse(autopilot.stop_check(self.root, {"session_id": "stranger"}, now=self.t0 + 10)["block"])
                self.reset_stalls(run_a)
                payload = {"hook_event_name": "Stop", "cwd": str(self.wt["a"])}
                result = autopilot.stop_check(self.root, payload, now=self.t0 + 10)
                self.assertTrue(result["block"])
                self.assertIn(run_a["run_id"], result["reason"])

    def test_prime_is_filtered_to_the_sessions_run_and_names_the_run_to_pass(self):
        run_a, run_b = self.begin("a"), self.begin("b")
        for provider in providers.ALL_PROVIDERS:
            for sid, run in (("sess-a", run_a), ("sess-b", run_b)):
                with self.subTest(provider=provider, session=sid):
                    result = autopilot.prime(self.root, HOOK_SESSION_PAYLOADS[provider](sid), now=self.t0 + 10)
                    self.assertEqual((result["active"], result["run_id"]), (True, run["run_id"]))
                    self.assertLessEqual(len(result["lines"]), 5)
                    self.assertIn("--run {}".format(run["run_id"]), "\n".join(result["lines"]))
            with self.subTest(provider=provider, session="none"):
                self.assertEqual(autopilot.prime(self.root, {}, now=self.t0 + 10)["lines"], [])

    def test_a_typed_prompt_pauses_only_its_own_sessions_run(self):
        run_a, run_b = self.begin("a"), self.begin("b")
        self.assertTrue(autopilot.pause(self.root, PROMPT_PAYLOADS["claude"]("hello", "sess-a"), now=self.t0 + 5)["paused"])
        self.assertEqual((self.stored(run_a)["status"], self.stored(run_b)["status"]), ("paused-by-user", "active"))

    def test_a_denied_question_is_logged_on_its_own_sessions_run(self):
        run_a, run_b = self.begin("a"), self.begin("b")
        payload = {"session_id": "sess-b", "hook_event_name": "PreToolUse", "tool_name": "AskUserQuestion",
                   "tool_input": {"questions": [{"question": "Which one?", "options": [{"label": "x"}]}]}}
        self.assertTrue(autopilot.defer_from_hook(self.root, payload, now=self.t0 + 5)["id"])
        self.assertEqual((len(autopilot.read_entries(self.run_dir(run_a))), len(autopilot.read_entries(self.run_dir(run_b)))), (0, 1))

    def test_expiry_is_per_run(self):
        run_a = self.begin("a")
        stored = self.stored(run_a)
        stored["caps"]["hard_max_hours"] = 2
        autopilot._write_run(self.run_dir(run_a), stored)
        run_b = self.begin("b", now=self.t0 + 3 * 3600)
        self.assertEqual(self.stored(run_a)["status"], "ended")
        self.assertEqual(self.stored(run_a)["end_reason"], "expired")
        self.assertEqual(self.stored(run_b)["status"], "active")
        # The expired run's worktree is free again.
        self.assertTrue(self.arm(session="sess-a2", now=self.t0 + 3 * 3600)["armed"])
        autopilot.claim_start(self.root, {"session_id": "sess-a2"}, self.wt["a"], now=self.t0 + 3 * 3600)
        autopilot.start(self.wt["a"], "docs/plan.md", "sprint", steps=("one",), now=self.t0 + 3 * 3600)

    def test_finished_notification_names_the_run_and_the_branch(self):
        run_a = self.begin("a")
        autopilot.end(self.root, run_id=run_a["run_id"], reason="done", now=self.t0 + 5)
        queue = autopilot._state_dir(self.root) / notifications.QUEUE_FILE
        rows = [json.loads(line) for line in queue.read_text(encoding="utf-8").splitlines() if line.strip()]
        self.assertTrue(any(run_a["run_id"] in r["message"] and "par/a" in r["message"] for r in rows if r["code"] == "autopilot.finished"))
        read = [r for r in notifications.read_queue(queue) if r["code"] == autopilot.NOTIFY_CODE and r["run_id"] == run_a["run_id"]]
        self.assertEqual([r["branch"] for r in read], ["par/a"])


class StaleRunTest(AutopilotCase):
    """A run past its hard maximum is never live, whatever its id says (the scan no longer trusts the id's clock)."""

    def aged(self, run, hours):
        data = self.stored(run)
        data["started_at"] = self.t0 - hours * 3600
        (self.run_dir(run) / "run.json").write_text(json.dumps(data), encoding="utf-8")

    def finished(self):
        queue = notifications.read_queue(autopilot._state_dir(self.root) / notifications.QUEUE_FILE)
        return [r for r in queue if r["code"] == autopilot.NOTIFY_CODE]

    def test_an_active_run_past_the_hard_maximum_is_refused_by_name_and_expired_by_status(self):
        run = self.started()
        self.aged(run, 30)
        self.assertEqual(self.reason(autopilot.push, self.root, run_id=run["run_id"])[0], "no_active_run")
        self.assertEqual(self.reason(autopilot.end, self.root, run_id=run["run_id"])[0], "no_active_run")
        self.assertEqual(self.stored(run)["status"], "active")
        self.assertEqual(autopilot.status(self.root)["runs"], [])
        ended = self.stored(run)
        self.assertEqual((ended["status"], ended["end_reason"]), ("ended", "expired"))
        self.assertEqual(len(self.finished()), 1)

    def test_a_start_sweeps_a_stale_run_whose_id_is_older_than_the_scan(self):
        run = self.started()
        self.aged(run, 24 * 5)
        old = autopilot.runs_dir(self.root) / "ap-20200101-000000-abcd"
        os.rename(str(self.run_dir(run)), str(old))
        data = json.loads((old / "run.json").read_text())
        data["run_id"] = old.name
        (old / "run.json").write_text(json.dumps(data), encoding="utf-8")
        git(self.root, "checkout", "-q", "-b", "feat/second")
        self.assertTrue(self.arm()["armed"])
        self.start()
        self.assertEqual(self.stored({"run_id": old.name})["end_reason"], "expired")
        self.assertEqual(len(self.finished()), 1)

    def test_run_ids_are_utc(self):
        self.assertEqual(autopilot._new_run_id(0)[:12], "ap-19700101-")
        self.assertEqual(autopilot._id_epoch("ap-19700101-000100-abcd"), 60)


if __name__ == "__main__":
    unittest.main()
