"""The notification queue: hooks append, the CLI reads and acknowledges, the app streams.

The framework's notifications used to be boxed stdout that no provider shows the user
(SessionStart stdout is model context; Stop stdout is not displayed). These tests pin
the replacement end to end: the bash writer (`scripts/hooks/lib/notify.sh`), the
record contract it shares with `notifications.RECORD_KEYS`, and the three commands a
client uses — including `watch`, the one command whose `--json` stdout is JSON Lines.
"""

import json
import os
import shlex
import shutil
import subprocess
import sys
import threading
import time
import unittest
from pathlib import Path

from devteam_support import CLI, REPO_ROOT, StoreTestCase, requires_bash

from devteam import bind, notifications, project

NOTIFY_LIB = REPO_ROOT / "scripts" / "hooks" / "lib" / "notify.sh"
STATE_LIB = REPO_ROOT / "scripts" / "lib" / "state.sh"
NOTIFIER = REPO_ROOT / "scripts" / "hooks" / "stop" / "04-notifier.sh"
SESSION_START = REPO_ROOT / "scripts" / "hooks" / "session-start.sh"
UPDATE_CHECK_LIB = REPO_ROOT / "scripts" / "hooks" / "lib" / "update-check.sh"


def record(id_, level="warning", code="test.code", message="m", expires_at=0, ts=None, project_id="p"):
    return {
        "id": id_,
        "ts": int(time.time()) if ts is None else ts,
        "project_id": project_id,
        "session_id": "s1",
        "level": level,
        "code": code,
        "message": message,
        "dedupe_key": "",
        "expires_at": expires_at,
    }


class QueueCase(StoreTestCase):
    def setUp(self):
        super().setUp()
        self.install_version("3.0.0", activate=True)
        self.root = self.new_project("notified")
        self.project_id = bind.bind(self.root, provider_names=["claude"], mode="link")["project_id"]
        self.queue = notifications.queue_path(self.root, self.project_id)
        self.queue.parent.mkdir(parents=True, exist_ok=True)

    def append(self, *records, raw=None):
        with open(str(self.queue), "a", encoding="utf-8") as handle:
            for item in records:
                handle.write(json.dumps(item) + "\n")
            if raw is not None:
                handle.write(raw + "\n")


class CollectAndAckTest(QueueCase):
    def test_a_malformed_line_is_skipped_not_fatal(self):
        self.append(record("a"), raw='{"id": "broken"')
        self.append(record("b"))
        self.assertEqual([r["id"] for r in notifications.collect()], ["a", "b"])

    def test_a_record_with_a_mistyped_field_is_skipped_not_fatal(self):
        # `"ts": null` used to reach the sort in `collect` and raise, taking `list`,
        # `ack` and `watch` down until 200 newer lines trimmed it away.
        bad = [
            dict(record("null-ts"), ts=None),
            dict(record("str-ts"), ts="yesterday"),
            dict(record("bool-ts"), ts=True),
            dict(record("str-expiry"), expires_at="soon"),
            dict(record("int-message"), message=7),
        ]
        self.append(record("a"), *bad)
        self.append(record("b"))
        self.assertEqual([r["id"] for r in notifications.collect()], ["a", "b"])
        self.assertEqual(notifications.ack(all_=True), ["a", "b"])

    def test_an_expired_notification_is_not_reported(self):
        now = time.time()
        self.append(record("old", expires_at=int(now) - 1), record("live", expires_at=int(now) + 60))
        self.assertEqual([r["id"] for r in notifications.collect(now=now)], ["live"])

    def test_ack_marks_seen_and_unseen_hides_it(self):
        self.append(record("a"), record("b"))
        self.assertEqual(notifications.ack(["a"]), ["a"])
        self.assertEqual([r["id"] for r in notifications.collect(unseen_only=True)], ["b"])
        seen = {r["id"]: r["seen"] for r in notifications.collect()}
        self.assertEqual(seen, {"a": True, "b": False})

    def test_ack_is_idempotent_and_all_takes_the_rest(self):
        self.append(record("a"), record("b"))
        notifications.ack(["a"])
        self.assertEqual(notifications.ack(["a"]), [])
        self.assertEqual(notifications.ack(all_=True), ["b"])

    def test_ack_never_rewrites_the_queue(self):
        # A rewrite racing a hook's append would drop the line being written.
        self.append(record("a"))
        before = self.queue.read_bytes()
        notifications.ack(all_=True)
        self.assertEqual(self.queue.read_bytes(), before)

    def test_ack_drops_old_marks_for_records_already_trimmed(self):
        self.append(record("live"))
        seen_file = notifications.seen_path(self.root, self.project_id)
        old = time.time() - notifications.SEEN_RETENTION_SECONDS - 10
        seen_file.write_text(json.dumps({"schema": 1, "seen": {"gone": old}}), encoding="utf-8")
        notifications.ack(["live"])
        seen = json.loads(seen_file.read_text(encoding="utf-8"))["seen"]
        self.assertEqual(sorted(seen), ["live"])

    def test_ack_with_nothing_named_is_a_usage_error(self):
        code, out, _ = self.run_cli("--json", "notifications", "ack")
        self.assertEqual(code, 2)
        self.assertIn("--all", json.loads(out)["hint"])

    def test_list_and_ack_json_shapes_are_exact(self):
        self.append(record("a"))
        code, out, err = self.run_cli("--json", "notifications", "list")
        self.assertEqual(code, 0, err)
        payload = json.loads(out)
        self.assertEqual(set(payload), {"notifications", "count", "ok"})
        self.assertEqual(
            set(payload["notifications"][0]), set(notifications.RECORD_KEYS) | {"seen"}
        )
        code, out, err = self.run_cli("--json", "notifications", "ack", "a")
        self.assertEqual(code, 0, err)
        self.assertEqual(set(json.loads(out)), {"acknowledged", "count", "ok"})


class OptionalKeysTest(QueueCase):
    """``run_id`` and ``branch`` are additive (ADR-0014): read when strings, absent from a record without them."""

    def test_the_optional_keys_are_kept_when_strings_and_absent_otherwise(self):
        self.append(record("plain"), dict(record("run"), run_id="ap-1", branch="par/a"),
                    dict(record("odd"), run_id=7, branch=None))
        by_id = {r["id"]: r for r in notifications.collect()}
        self.assertEqual(set(by_id["plain"]), set(notifications.RECORD_KEYS) | {"seen"})
        self.assertEqual((by_id["run"]["run_id"], by_id["run"]["branch"]), ("ap-1", "par/a"))
        self.assertEqual(set(by_id["odd"]), set(notifications.RECORD_KEYS) | {"seen"})

    def test_list_json_carries_them_next_to_the_contract_keys(self):
        self.append(dict(record("run"), run_id="ap-1", branch="par/a"))
        code, out, err = self.run_cli("--json", "notifications", "list")
        self.assertEqual(code, 0, err)
        item = json.loads(out)["notifications"][0]
        self.assertTrue(set(notifications.RECORD_KEYS) <= set(item))
        self.assertEqual((item["run_id"], item["branch"]), ("ap-1", "par/a"))


class WatchTest(QueueCase):
    def test_backlog_then_ready_then_each_new_record_then_end(self):
        self.append(record("backlog"))
        events = []
        stop = notifications._Stop()

        def run():
            notifications.watch(events.append, interval=0.05, stop=stop, watch_stdin=False)

        thread = threading.Thread(target=run)
        thread.start()
        deadline = time.time() + 5
        while not any(e["event"] == "ready" for e in events) and time.time() < deadline:
            time.sleep(0.02)
        time.sleep(0.05)  # a distinct mtime for the append below
        self.append(record("fresh"))
        while not any(e.get("notification", {}).get("id") == "fresh" for e in events) and time.time() < deadline:
            time.sleep(0.02)
        stop.set("test")
        thread.join(5)

        kinds = [e["event"] if e["event"] != "notification" else e["notification"]["id"] for e in events]
        self.assertEqual(kinds, ["backlog", "ready", "fresh", "end"])
        self.assertEqual(events[-1]["reason"], "test")

    def test_an_already_seen_record_is_not_streamed(self):
        self.append(record("seen"), record("unseen"))
        notifications.ack(["seen"])
        events = []
        stop = notifications._Stop()
        stop.set("once")  # one pass, then end
        notifications.watch(events.append, interval=0.01, stop=stop, watch_stdin=False)
        # `stop` is already set, so the loop body never runs: nothing but `end`.
        self.assertEqual([e["event"] for e in events], ["end"])
        events.clear()
        stop = notifications._Stop()
        thread = threading.Thread(
            target=notifications.watch, args=(events.append,),
            kwargs={"interval": 0.02, "stop": stop, "watch_stdin": False},
        )
        thread.start()
        deadline = time.time() + 5
        while not any(e["event"] == "ready" for e in events) and time.time() < deadline:
            time.sleep(0.02)
        stop.set("done")
        thread.join(5)
        streamed = [e["notification"]["id"] for e in events if e["event"] == "notification"]
        self.assertEqual(streamed, ["unseen"])

    def test_the_cli_streams_json_lines_and_exits_when_stdin_closes(self):
        self.append(record("x"))
        proc = subprocess.Popen(
            [sys.executable, str(CLI), "--json", "notifications", "watch", "--interval", "0.05"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=dict(os.environ),
        )
        lines = []
        for _ in range(2):
            lines.append(json.loads(proc.stdout.readline()))
        proc.stdin.close()
        rest = proc.stdout.read().decode().splitlines()
        code = proc.wait(timeout=10)
        stderr = proc.stderr.read()
        proc.stdout.close()
        proc.stderr.close()
        lines.extend(json.loads(line) for line in rest if line.strip())
        self.assertEqual(code, 0, stderr)
        self.assertEqual(lines[0]["event"], "notification")
        self.assertEqual(lines[0]["notification"]["id"], "x")
        self.assertEqual(lines[1]["event"], "ready")
        self.assertEqual(lines[-1], {"event": "end", "reason": "stdin-closed", "ok": True})
        self.assertTrue(all(l["ok"] is True for l in lines))

    def run_watch_failure(self, *argv):
        proc = subprocess.run(
            [sys.executable, str(CLI), *argv],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=dict(os.environ),
            timeout=30,
        )
        return proc.returncode, proc.stdout.decode().splitlines()

    def test_a_failure_is_one_compact_json_line_before_and_after_parsing(self):
        # An indented error document made the app read `{` as a protocol error, so
        # the exit code that explains the failure (e.g. 3, a layout it may not
        # migrate) was never looked at and the stream retried forever.
        corrupt = self.tmp / "declaration.json"
        corrupt.write_text("{not json", encoding="utf-8")
        cases = {
            "parse": ("--json", "notifications", "watch", "--interval", "0"),
            "gate": ("--json", "--client-schemas", str(corrupt), "notifications", "watch"),
        }
        for name, argv in cases.items():
            with self.subTest(name):
                code, lines = self.run_watch_failure(*argv)
                self.assertEqual(code, 2)
                self.assertEqual(len(lines), 1, lines)
                body = json.loads(lines[0])
                self.assertEqual(body["event"], "error")
                self.assertIs(body["ok"], False)
                self.assertEqual(body["exit_code"], 2)

    def test_another_commands_failure_keeps_its_indented_document(self):
        code, lines = self.run_watch_failure("--json", "notifications", "ack")
        self.assertEqual(code, 2)
        self.assertGreater(len(lines), 1)
        self.assertNotIn("event", json.loads("\n".join(lines)))

    def test_forgetting_acknowledged_ids_neither_replays_nor_drops(self):
        # `emitted` forgets ids a queue no longer reports as unseen, so it is bounded
        # by the queues rather than by how long `watch` has run. Forgetting must not
        # turn into a replay of the acknowledged record, nor hide the next one.
        self.append(record("one"), record("two"))
        events = []
        stop = notifications._Stop()

        def emit(event):
            events.append(event)
            if event["event"] == "ready":
                notifications.ack(["one"])
                time.sleep(0.05)
                self.append(record("three"))

        thread = threading.Thread(
            target=notifications.watch, args=(emit,),
            kwargs={"interval": 0.02, "stop": stop, "watch_stdin": False},
        )
        thread.start()
        deadline = time.time() + 5
        while not any(e.get("notification", {}).get("id") == "three" for e in events) and time.time() < deadline:
            time.sleep(0.02)
        stop.set("done")
        thread.join(5)
        streamed = [e["notification"]["id"] for e in events if e["event"] == "notification"]
        self.assertEqual(streamed, ["one", "two", "three"])

    @unittest.skipIf(os.name != "posix", "SIGTERM is TerminateProcess on Windows")
    def test_the_cli_ends_cleanly_on_sigterm(self):
        proc = subprocess.Popen(
            [sys.executable, str(CLI), "--json", "notifications", "watch", "--interval", "0.05"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            env=dict(os.environ),
        )
        self.assertEqual(json.loads(proc.stdout.readline())["event"], "ready")
        proc.terminate()
        last = [json.loads(l) for l in proc.stdout.read().decode().splitlines() if l.strip()][-1]
        self.assertEqual(proc.wait(timeout=10), 0)
        self.assertEqual(last["reason"], "sigterm")
        proc.stdin.close()
        proc.stdout.close()


@requires_bash()
class NotifyShTest(StoreTestCase):
    """The writer half of the record contract."""

    def notify(self, state_dir, *calls, suppress="false", max_lines=None):
        script = ['source "$1"', 'source "$2"', 'devteam_notify_init "$3" "$4" "$5" "sess"']
        for level, code, message, ttl, dedupe in calls:
            script.append(
                "devteam_notify {} {} {} {} {}".format(
                    *(shlex.quote(v) for v in (level, code, message, str(ttl), dedupe))
                )
            )
        env = dict(os.environ)
        if max_lines is not None:
            env["DEVTEAM_NOTIFY_MAX_LINES"] = str(max_lines)
        root = self.tmp / "proj"
        (root / ".dev-team-agents").mkdir(parents=True, exist_ok=True)
        (root / ".dev-team-agents" / "project.json").write_text(
            json.dumps({"schema": 1, "project_id": "pid-1"}), encoding="utf-8"
        )
        subprocess.run(
            ["bash", "-c", "\n".join(script), "_", str(STATE_LIB), str(NOTIFY_LIB),
             str(root), str(state_dir), suppress],
            check=True, env=env,
        )
        path = Path(state_dir) / notifications.QUEUE_FILE
        if not path.is_file():
            return []
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]

    def test_the_record_has_exactly_the_contract_keys_and_survives_hostile_text(self):
        state = self.tmp / "state"
        message = 'a "quoted" \\ back\nslash\tand tab'
        rows = self.notify(state, ("critical", "context.critical", message, 60, "k1"))
        self.assertEqual(len(rows), 1)
        self.assertEqual(set(rows[0]), set(notifications.RECORD_KEYS))
        self.assertEqual(rows[0]["message"], 'a "quoted" \\ back\nslash and tab')
        self.assertEqual(rows[0]["project_id"], "pid-1")
        self.assertEqual(rows[0]["session_id"], "sess")
        self.assertGreater(rows[0]["expires_at"], rows[0]["ts"])
        self.assertTrue(notifications._valid(rows[0]))

    def uc_notify(self, state_dir, kind, suppress):
        script = 'source "$1"; source "$2"; source "$3"; devteam_notify_init "$4" "$5" "$6" "sess"; ' \
                 'UC_SUPPRESS="$6" uc_notify "$7" "msg-$7"'
        root = self.tmp / "proj"
        (root / ".dev-team-agents").mkdir(parents=True, exist_ok=True)
        (root / ".dev-team-agents" / "project.json").write_text(json.dumps({"project_id": "p"}), encoding="utf-8")
        subprocess.run(
            ["bash", "-c", script, "_", str(STATE_LIB), str(NOTIFY_LIB), str(UPDATE_CHECK_LIB),
             str(root), str(state_dir), suppress, kind],
            check=True, env=dict(os.environ),
        )
        path = Path(state_dir) / notifications.QUEUE_FILE
        return [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines()] if path.is_file() else []

    def test_updates_are_info_and_an_available_one_survives_muting_info(self):
        self.uc_notify(self.tmp / "s1", "available", "false")
        rows = self.uc_notify(self.tmp / "s1", "updated", "false")  # the whole queue
        self.assertEqual([(r["code"], r["level"]) for r in rows],
                         [("update.available", "info"), ("update.applied", "info")])
        # Muting info quiets the tip and the applied notice, never the only channel for a fix.
        muted = "['info']"
        self.assertEqual([r["code"] for r in self.uc_notify(self.tmp / "s2", "available", muted)],
                         ["update.available"])
        self.assertEqual(self.uc_notify(self.tmp / "s3", "updated", muted), [])
        self.assertEqual(self.uc_notify(self.tmp / "s4", "available", "true"), [])

    def test_the_same_release_is_announced_once(self):
        # The message carries the new version and is its own dedupe key (ADR-0078).
        self.uc_notify(self.tmp / "s5", "available", "false")
        rows = self.uc_notify(self.tmp / "s5", "available", "false")
        self.assertEqual([r["code"] for r in rows], ["update.available"])

    def test_a_dedupe_key_already_queued_is_not_written_again(self):
        state = self.tmp / "state"
        rows = self.notify(state, ("warning", "c", "one", 0, "same"), ("warning", "c", "two", 0, "same"))
        self.assertEqual([r["message"] for r in rows], ["one"])

    def test_suppression_all_and_by_level(self):
        state = self.tmp / "all"
        self.assertEqual(self.notify(state, ("critical", "c", "m", 0, ""), suppress="true"), [])
        state = self.tmp / "info"
        rows = self.notify(
            state, ("info", "tip", "t", 0, ""), ("warning", "w", "w", 0, ""), suppress="['info']"
        )
        self.assertEqual([r["level"] for r in rows], ["warning"])

    def test_control_characters_never_make_an_invalid_line(self):
        # An ANSI escape or a \b made the line invalid JSON; the reader skips those,
        # so the notification vanished without a trace.
        state = self.tmp / "ctrl"
        rows = self.notify(state, ("warning", "update.available", "a\x1b[31mb\x08c\x7fd", 0, ""))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["message"], "a[31mbcd")
        self.assertTrue(notifications._valid(rows[0]))

    def test_concurrent_writers_trimming_leave_whole_lines_and_no_lock(self):
        state = self.tmp / "race"
        state.mkdir()
        root = self.tmp / "proj"
        (root / ".dev-team-agents").mkdir(parents=True, exist_ok=True)
        script = (
            'source "$1"; source "$2"; devteam_notify_init "$3" "$4" false s; '
            'for i in $(seq 1 25); do devteam_notify info c "w$5-$i" 0 ""; done'
        )
        env = dict(os.environ, DEVTEAM_NOTIFY_MAX_LINES="30")
        procs = [
            subprocess.Popen(
                ["bash", "-c", script, "_", str(STATE_LIB), str(NOTIFY_LIB), str(root), str(state), str(n)],
                env=env,
            )
            for n in range(3)
        ]
        for proc in procs:
            self.assertEqual(proc.wait(timeout=60), 0)
        lines = (state / notifications.QUEUE_FILE).read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(lines), 30)
        self.assertTrue(all(notifications._valid(json.loads(line)) for line in lines))
        self.assertEqual(sorted(p.name for p in state.iterdir()), [notifications.QUEUE_FILE])

    def test_the_writer_keeps_only_the_newest_lines(self):
        state = self.tmp / "trim"
        calls = [("info", "c", "n{}".format(i), 0, "") for i in range(7)]
        rows = self.notify(state, *calls, max_lines=5)
        self.assertEqual([r["message"] for r in rows], ["n2", "n3", "n4", "n5", "n6"])


class _NotifierHookBase(StoreTestCase):
    """A bound project with a session state and a one-line Claude transcript; no tests of its own."""

    def setUp(self):
        super().setUp()
        self.root = self.new_project("hooked")
        self.state = self.root / ".dev-team-agents" / "user-data"
        self.state.mkdir(parents=True)
        head = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=str(self.root), stdout=subprocess.PIPE, check=True
        ).stdout.decode().strip()
        (self.state / "state.json").write_text(
            json.dumps({"session_id": "s1", "session_head": head}), encoding="utf-8"
        )
        transcript = self.root / "transcript.jsonl"
        transcript.write_text(
            json.dumps({"message": {"usage": {"input_tokens": 10, "cache_read_input_tokens": 150000}}})
            + "\n",
            encoding="utf-8",
        )
        self.payload = self.root / "payload.json"
        self.payload.write_text(json.dumps({"transcript_path": str(transcript)}), encoding="utf-8")

    def run_hook(self, extra_env=None):
        env = dict(os.environ, DEVTEAM_HOOK_PAYLOAD=str(self.payload))
        env.update(extra_env or {})
        return subprocess.run(
            ["bash", str(NOTIFIER)], cwd=str(self.root), env=env,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True,
        )

    def queued(self):
        path = self.state / notifications.QUEUE_FILE
        return [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines()] if path.is_file() else []


@requires_bash()
class NotifierHookTest(_NotifierHookBase):
    """`stop/04-notifier.sh`: once per session, silent on stdout, one python fork."""

    def test_nothing_reaches_stdout(self):
        # Stop stdout is not shown to the user; anything printed there is noise.
        self.assertEqual(self.run_hook().stdout, b"")

    def test_context_critical_and_the_tip_fire_once_across_stops(self):
        for _ in range(3):
            self.run_hook()
        codes = [r["code"] for r in self.queued()]
        self.assertEqual(codes.count("context.critical"), 1)
        self.assertEqual(codes.count("tip.daily"), 1)

    def test_uncommitted_progress_is_raised_as_info(self):
        (self.root / ".dev-team-agents" / "user-data" / "preferences.json").write_text(
            json.dumps({"session_no_commit_turns": 1}), encoding="utf-8"
        )
        (self.root / "dirty.txt").write_text("x", encoding="utf-8")
        self.run_hook()
        rows = [r for r in self.queued() if r["code"] == "session.uncommitted"]
        self.assertEqual([r["level"] for r in rows], ["info"])
        self.assertRegex(rows[0]["message"], r"^You ran \d+ actions and have not committed them yet, consider making a commit\.$")

    def test_a_context_notice_names_its_session(self):
        # ADR-0080: the session's title cut to 15 characters, quoted, opens the message.
        transcript = json.loads(self.payload.read_text(encoding="utf-8"))["transcript_path"]
        self.payload.write_text(json.dumps({
            "transcript_path": transcript, "session_id": "s1abcdef99",
            "session_title": "[QA] 3 - Plano de desenvolvimento",
        }), encoding="utf-8")
        prefs = self.root / ".dev-team-agents" / "user-data" / "preferences.json"
        for lang, text in (("en", " is at \u2248"), ("pt-BR", " está com a janela de contexto em \u2248")):
            with self.subTest(lang=lang):
                (self.state / notifications.QUEUE_FILE).unlink(missing_ok=True)
                prefs.write_text(json.dumps({"language": lang}), encoding="utf-8")
                self.run_hook()
                (row,) = [r for r in self.queued() if r["code"] == "context.critical"]
                self.assertTrue(row["message"].startswith('"[QA] 3 - Plano\u2026"' + text), row["message"])

    def test_a_context_notice_without_a_session_id_keeps_the_bare_wording(self):
        self.run_hook()
        (row,) = [r for r in self.queued() if r["code"] == "context.critical"]
        self.assertTrue(row["message"].startswith("Context window at \u2248"), row["message"])

    def test_the_tip_carries_a_localized_label(self):
        prefs = self.root / ".dev-team-agents" / "user-data" / "preferences.json"
        for lang, label in (("en", "Tip: "), ("pt-BR", "Dica: "), ("es", "Consejo: ")):
            (self.state / notifications.QUEUE_FILE).unlink(missing_ok=True)
            prefs.write_text(json.dumps({"language": lang}), encoding="utf-8")
            self.run_hook()
            tip = [r for r in self.queued() if r["code"] == "tip.daily"][0]
            self.assertTrue(tip["message"].startswith(label), (lang, tip["message"]))
            self.assertEqual(tip["level"], "info")

    def test_without_a_session_id_once_per_session_becomes_once_per_day(self):
        # A fixed `0` fallback made the notice fire once and then never again.
        (self.state / "state.json").write_text(json.dumps({}), encoding="utf-8")
        for _ in range(2):
            self.run_hook()
        keys = [r["dedupe_key"] for r in self.queued() if r["code"] == "context.critical"]
        self.assertEqual(keys, ["context.critical:day-{}".format(time.strftime("%Y-%m-%d"))])

    def test_at_most_one_python_fork_per_stop(self):
        # Wall-clock budgets are noise on a shared CI runner; the fork count is the cost.
        shim = self.tmp / "shim"
        shim.mkdir()
        log = self.tmp / "python-calls"
        real = shutil.which("python3")
        (shim / "python3").write_text(
            '#!/bin/sh\necho x >> "{}"\nexec "{}" "$@"\n'.format(log, real), encoding="utf-8"
        )
        (shim / "python3").chmod(0o755)
        self.run_hook({"PATH": "{}{}{}".format(shim, os.pathsep, os.environ["PATH"])})
        self.assertEqual(len(log.read_text().splitlines()), 1)


def _transcript_lines(provider, tokens):
    """A Stop transcript for ``provider`` whose last request was ``tokens`` big."""
    if provider == "claude":
        return [{"message": {"model": "claude-fable-5-2",
                             "usage": {"input_tokens": 10, "cache_read_input_tokens": tokens - 10}}}]
    if provider == "codex":
        return [
            {"type": "turn_context", "payload": {"model": "gpt-6-astra"}},
            {"type": "event_msg", "payload": {"type": "token_count", "info": {
                "last_token_usage": {"input_tokens": tokens, "cached_input_tokens": tokens - 10},
                "model_context_window": 258400,
            }}},
        ]
    if provider == "opencode":
        return [{"model": "opencode-go/kimi-k2.6",
                 "usage": {"input_tokens": 10, "cache_read_input_tokens": tokens - 10}}]
    raise AssertionError(provider)


#: What a 150,000-token request is, per provider, with `model_max_tokens` on auto: the window
#: comes from the catalog (Claude, 1M), the rollout (Codex, 258,400) and opencode's models.dev
#: cache (1M here). One entry per provider in `providers.ALL_PROVIDERS`.
CONTEXT_AUTO = {"claude": None, "codex": "context.warning", "opencode": None}


@requires_bash()
class NotifierContextWindowTest(_NotifierHookBase):
    """The divisor is the running model's window, on every provider, unless a number pins it."""

    def setUp(self):
        super().setUp()
        cache = self.tmp / "xdg-cache" / "opencode"
        cache.mkdir(parents=True)
        (cache / "models.json").write_text(json.dumps(
            {"opencode-go": {"models": {"kimi-k2.6": {"limit": {"context": 1000000, "output": 32768}}}}}
        ), encoding="utf-8")
        self.env = {"XDG_CACHE_HOME": str(self.tmp / "xdg-cache")}

    def stop_with(self, provider, prefs=None):
        (self.state / notifications.QUEUE_FILE).unlink(missing_ok=True)
        for leftover in (".notifier-state", ".notifier-transcript-cache"):
            (self.state / leftover).unlink(missing_ok=True)
        transcript = self.root / "{}.jsonl".format(provider)
        transcript.write_text(
            "".join(json.dumps(line) + "\n" for line in _transcript_lines(provider, 150000)), encoding="utf-8"
        )
        self.payload.write_text(json.dumps({"transcript_path": str(transcript)}), encoding="utf-8")
        (self.state / "preferences.json").write_text(json.dumps(prefs or {}), encoding="utf-8")
        self.run_hook(self.env)
        return [r["code"] for r in self.queued() if r["code"].startswith("context.")]

    def test_every_provider_has_a_case(self):
        from devteam import providers
        self.assertEqual(set(CONTEXT_AUTO), set(providers.ALL_PROVIDERS))

    def test_auto_measures_against_the_models_window(self):
        from devteam import providers
        for provider in providers.ALL_PROVIDERS:
            for auto in ({}, {"model_max_tokens": 0}, {"model_max_tokens": None}):
                expected = [CONTEXT_AUTO[provider]] if CONTEXT_AUTO[provider] else []
                self.assertEqual(self.stop_with(provider, auto), expected, (provider, auto))

    def test_a_second_stop_reuses_the_opencode_window_without_the_cache_file(self):
        self.assertEqual(self.stop_with("opencode"), [])
        (self.tmp / "xdg-cache" / "opencode" / "models.json").unlink()
        transcript = self.root / "opencode.jsonl"
        self.payload.write_text(json.dumps({"transcript_path": str(transcript)}), encoding="utf-8")
        (self.state / notifications.QUEUE_FILE).unlink(missing_ok=True)
        self.run_hook(self.env)
        self.assertEqual([r["code"] for r in self.queued() if r["code"].startswith("context.")], [])

    def test_an_old_three_field_cache_is_still_read(self):
        transcript = self.root / "claude.jsonl"
        transcript.write_text(
            "".join(json.dumps(line) + "\n" for line in _transcript_lines("claude", 150000)), encoding="utf-8"
        )
        (self.state / ".notifier-transcript-cache").write_text(
            "{}\x1f0\x1f0\n".format(transcript), encoding="utf-8"
        )
        self.payload.write_text(json.dumps({"transcript_path": str(transcript)}), encoding="utf-8")
        self.run_hook(self.env)
        self.assertEqual([r["code"] for r in self.queued() if r["code"].startswith("context.")], [])

    def test_a_synthetic_entry_does_not_replace_the_real_model(self):
        transcript = self.root / "claude.jsonl"
        lines = _transcript_lines("claude", 150000) + [
            {"message": {"model": "<synthetic>", "usage": {"input_tokens": 150000}}}
        ]
        transcript.write_text("".join(json.dumps(line) + "\n" for line in lines), encoding="utf-8")
        self.payload.write_text(json.dumps({"transcript_path": str(transcript)}), encoding="utf-8")
        self.run_hook(self.env)
        self.assertEqual([r["code"] for r in self.queued() if r["code"].startswith("context.")], [])

    def test_a_model_id_carrying_a_field_separator_cannot_shift_the_session_id(self):
        transcript = self.root / "evil.jsonl"
        transcript.write_text(json.dumps({"model": "m\x1fX\x1fY", "usage": {"input_tokens": 150000}}) + "\n",
                              encoding="utf-8")
        self.payload.write_text(json.dumps({"transcript_path": str(transcript)}), encoding="utf-8")
        self.run_hook(self.env)
        keys = [r["dedupe_key"] for r in self.queued() if r["code"].startswith("context.")]
        self.assertEqual(keys, ["context.critical:s1"])

    def test_an_explicit_200000_still_pins_the_window(self):
        from devteam import providers
        for provider in providers.ALL_PROVIDERS:
            self.assertEqual(
                self.stop_with(provider, {"model_max_tokens": 200000}), ["context.critical"], provider
            )


@requires_bash()
class SessionStartTest(StoreTestCase):
    #: Removed from the catalog (ADR-0078): none of these may be queued again.
    REMOVED_CODES = ("symlinks.broken", "docs.project_stale", "health_check.stale")

    def test_no_boxed_banner_is_printed_any_more(self):
        root = self.new_project("started")
        (root / "docs" / "project.md").write_text("# p\n", encoding="utf-8")
        result = subprocess.run(
            ["bash", str(SESSION_START)], cwd=str(root), stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, env=dict(os.environ), check=True,
        )
        self.assertNotIn("DEV TEAM AGENTS", result.stdout.decode())
        queue = root / ".dev-team-agents" / "user-data" / notifications.QUEUE_FILE
        codes = [json.loads(l)["code"] for l in queue.read_text(encoding="utf-8").splitlines()]
        self.assertIn("health_check.never", codes)

    def test_messages_follow_the_language_preference_and_fall_back_to_english(self):
        # Opening words per code and language; `fr` has no translation and falls back.
        expected = {
            "pt-BR": {"health_check.never": "Nunca foi executado o health check no projeto! Clique aqui para executar.",
                      "docs.session_summary_stale": "Faz ",
                      "layout.upgrade_available": "Este projeto ainda guarda"},
            "es": {"health_check.never": "¡Nunca se ejecutó el health check en el proyecto! Haz clic aquí para ejecutarlo.",
                   "docs.session_summary_stale": "Hace ",
                   "layout.upgrade_available": "Este proyecto todavía guarda"},
            "fr": {"health_check.never": "The health check has never been run on this project! Click here to run it.",
                   "docs.session_summary_stale": "It has been ",
                   "layout.upgrade_available": "This project still keeps"},
        }
        endings = {"pt-BR": "atualize-o quando puder.", "es": "actualízalo cuando puedas.", "fr": "update it when you can."}
        for lang, starts in expected.items():
            rows = self.start_session_with_every_localized_trigger("lang-" + lang.lower(), lang)
            for code, start in starts.items():
                row = rows[code]
                self.assertTrue(row["message"].startswith(start), (lang, code, row["message"]))
            self.assertTrue(rows["docs.session_summary_stale"]["message"].endswith(endings[lang]))
            self.assertIn("`devteam upgrade`", rows["layout.upgrade_available"]["message"])

    def test_levels_of_the_session_start_notices(self):
        rows = self.start_session_with_every_localized_trigger("levels", "en")
        self.assertEqual(rows["health_check.never"]["level"], "warning")
        self.assertEqual(rows["docs.session_summary_stale"]["level"], "warning")
        self.assertEqual(rows["layout.upgrade_available"]["level"], "info")

    def test_the_removed_notices_are_never_queued(self):
        # A stale project.md and a materialized link used to raise two of them; the link
        # still reaches the agent through its marker on stdout.
        root, result = self._start_with_every_trigger("removed", "en")
        rows = self._queued(root)
        for code in self.REMOVED_CODES:
            self.assertNotIn(code, rows)
        self.assertIn("[DEVTEAM:SYMLINK_BROKEN]", result.stdout.decode())

    def test_an_old_health_check_raises_nothing(self):
        root = self.new_project("checked-long-ago")
        (root / "docs" / "project.md").write_text("# p\n", encoding="utf-8")
        user_data = root / ".dev-team-agents" / "user-data"
        user_data.mkdir(parents=True, exist_ok=True)
        (user_data / "state.json").write_text(json.dumps({"last_health_check": "2020-01-01"}), encoding="utf-8")
        subprocess.run(
            ["bash", str(SESSION_START)], cwd=str(root), stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, env=dict(os.environ), check=True,
        )
        codes = self._queued(root)
        self.assertNotIn("health_check.never", codes)
        self.assertNotIn("health_check.stale", codes)

    def test_a_doctor_run_on_a_bound_project_silences_health_check_never(self):
        # The stamp `devteam doctor` writes must land in the file this hook reads, or the
        # notice nags forever while every unit test stays green (ADR-0078).
        from devteam import doctor

        self.install_version("3.0.0", activate=True)
        root = self.new_project("bound-hc")
        project_id = bind.bind(root, provider_names=["claude"])["project_id"]
        (root / "docs" / "project.md").write_text("# p\n", encoding="utf-8")
        queue = project.state_dir(root, project_id) / notifications.QUEUE_FILE

        def start():
            subprocess.run(
                ["bash", str(SESSION_START)], cwd=str(root), stdout=subprocess.PIPE,
                stderr=subprocess.PIPE, env=dict(os.environ), check=True,
            )
            lines = queue.read_text(encoding="utf-8").splitlines() if queue.exists() else []
            return [json.loads(l)["code"] for l in lines]

        self.assertIn("health_check.never", start())
        queue.unlink()
        doctor.run(project_root=root)
        self.assertNotIn("health_check.never", start())

    def _queued(self, root):
        queue = root / ".dev-team-agents" / "user-data" / notifications.QUEUE_FILE
        if not queue.exists():
            return {}
        return {r["code"]: r for r in (json.loads(l) for l in queue.read_text(encoding="utf-8").splitlines())}

    def start_session_with_every_localized_trigger(self, name, lang):
        root, _ = self._start_with_every_trigger(name, lang)
        return self._queued(root)

    def _start_with_every_trigger(self, name, lang):
        """A bound project with a stale project.md, a materialized link, in-project memory, a
        stale session summary and no health check on record."""
        root = self.new_project(name)
        (root / "docs" / "project.md").write_text("# p\n", encoding="utf-8")
        old = time.time() - 90 * 86400
        os.utime(str(root / "docs" / "project.md"), (old, old))
        (root / ".claude" / "agents").mkdir(parents=True, exist_ok=True)
        (root / ".claude" / "agents" / "dev-team").write_text("../../x\n", encoding="utf-8")
        user_data = root / ".dev-team-agents" / "user-data"
        user_data.mkdir(parents=True, exist_ok=True)
        (user_data / "session-summary.md").write_text("## 2020-01-01 10:00:00 | old work\n", encoding="utf-8")
        (root / ".dev-team-agents" / "project.json").write_text(
            json.dumps({"schema": 1, "project_id": "pid-" + name}), encoding="utf-8"
        )
        (user_data / "preferences.json").write_text(json.dumps({"language": lang}), encoding="utf-8")
        result = subprocess.run(
            ["bash", str(SESSION_START)], cwd=str(root), stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, env=dict(os.environ), check=True,
        )
        return root, result


if __name__ == "__main__":
    unittest.main()


class CatalogTest(unittest.TestCase):
    """`docs/notifications.md` and its pt-BR mirror list exactly the codes the hooks raise."""

    CODE = r"(?:update|docs|health_check|layout|context|session|tip|tasks|symlinks)\.[a-z_]+"

    def raised_codes(self):
        import re

        codes = set()
        for script in (REPO_ROOT / "scripts" / "hooks").rglob("*.sh"):
            if script.name.startswith("_disabled"):
                continue
            text = script.read_text(encoding="utf-8")
            codes.update(re.findall(r'(?:devteam_notify|_tb_notify)\s+"?\w+"?\s+"(' + self.CODE + ')"', text))
            codes.update(re.findall(r'code="(' + self.CODE + ')"', text))
        return codes

    def test_every_raised_code_is_cataloged_and_nothing_else(self):
        import re

        raised = self.raised_codes()
        self.assertIn("update.available", raised)
        self.assertIn("tasks.pr_created", raised)
        for name in ("notifications.md", "notifications.pt-BR.md"):
            with self.subTest(catalog=name):
                text = (REPO_ROOT / "docs" / name).read_text(encoding="utf-8")
                cataloged = set(re.findall(r"^\| `(" + self.CODE + r")` \|", text, flags=re.M))
                self.assertEqual(cataloged, raised)
