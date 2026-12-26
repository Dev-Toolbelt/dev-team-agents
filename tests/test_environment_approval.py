"""Where an approval comes from and where it lives: `request`, the capture hook, `forget`, storage (ADR-0127)."""

from __future__ import annotations

import json
import os
import subprocess
import tarfile
import time
import unittest
import zipfile
from unittest import mock

import devteam_support  # noqa: F401

import environment_support as support
from devteam import environment_approval as approval
from devteam import paths, project

step, mode = support.step, support.mode
OTHER_MACHINE = "00000000-0000-4000-8000-000000000000"


class CaptureTest(support.EnvCase):
    def setUp(self):
        super().setUp()
        self.native_project()

    def offered(self):
        return self.request()

    def assert_stores(self, provider, payload, approvals, pending):
        self.hook(provider, payload)
        self.assertEqual((len(self.approvals()), len(self.stored()["pending"])), (approvals, pending))

    def test_every_provider_has_a_payload_shape(self):
        self.assertEqual(set(support.ANSWERS), set(support.ALL_PROVIDERS))
        self.assertEqual(set(support.SUBAGENT_MARKS), set(support.ALL_PROVIDERS))

    def test_the_exact_choice_stores_the_pending_digest_and_consumes_the_request(self):  # [spec:local-environment-catalog#S16] [spec:local-environment-catalog#S50]
        for provider in support.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                # Arrange
                self.env("forget", "--all")
                offered = self.offered()
                # Act
                self.assert_stores(provider, support.answer(provider, offered["label"], offered["option_text"]), 1, 0)
                # Assert
                (entry,) = self.approvals()
                self.assertEqual((entry["plan_digest"], entry["provider"], entry["action"], entry["mode"]),
                                 (offered["plan_digest"], provider, "start", "local"))
                shown = self.show()
                self.assertEqual((shown["approved"], shown["approved_at"], shown["ask"]),
                                 (True, entry["approved_at"], []))
                again = self.request()
                self.assertEqual((again["already_approved"], again["label"], again["option_text"]), (True, None, None))

    def test_the_dispatcher_runs_the_capture_on_every_provider(self):  # [spec:local-environment-catalog#S50]
        for provider in support.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                self.env("forget", "--all")
                offered = self.offered()
                self.hook(provider, support.answer(provider, offered["label"], offered["option_text"]),
                          script=support.DISPATCHER)
                self.assertEqual(len(self.approvals()), 1)

    def test_the_label_may_carry_one_recommendation_suffix(self):
        offered = self.offered()
        label = support.START + " (Recommended)"
        self.assert_stores("claude", support.answer("claude", label, offered["option_text"]), 1, 0)

    def test_bare_string_options_carry_the_text_in_the_title(self):
        offered = self.offered()
        text = offered["option_text"]
        payload = support.answer("claude", support.START, "unused")
        question = {"question": text, "options": [support.START, "Run once"]}
        payload["tool_input"] = {"questions": [question]}
        payload["tool_response"] = {"questions": [question], "answers": {text: support.START}}
        self.assert_stores("claude", payload, 1, 0)

    def test_what_is_not_the_users_exact_choice_stores_nothing_and_keeps_the_request(self):  # [spec:local-environment-catalog#S17] [spec:local-environment-catalog#S50]
        offered = self.offered()
        text = offered["option_text"]
        for provider in support.ALL_PROVIDERS:
            good = support.answer(provider, support.START, text)
            cases = {
                "edited description": support.answer(provider, support.START, text + " "),
                "translated description": support.answer(provider, support.START, text.replace("Start", "Iniciar")),
                "sub-agent": dict(good, **support.SUBAGENT_MARKS[provider]),
                **{"field " + field: dict(good, **{field: "x"}) for field in approval.SUBAGENT_FIELDS},
                **{"parent_unresolved {}".format(v): dict(good, parent_unresolved=v) for v in (True, False, None)},
                "another tool": dict(good, tool_name="Bash", tool="bash"),
                "quoted in a message": {"tool_name": "AskUserQuestion",
                                        "prompt": '"q"="{}" {}'.format(support.START, text)},
                "no answer yet": support.unanswered(good),
            }
            for name, payload in cases.items():
                with self.subTest(provider=provider, case=name):
                    self.assert_stores(provider, payload, 0, 1)

    def test_any_other_answer_drops_the_request_it_showed(self):  # [spec:local-environment-catalog#S17]
        for provider in support.ALL_PROVIDERS:
            cases = {
                "run once": lambda t: support.answer(provider, support.START, t, chosen="Run once"),
                "translated label": lambda t: support.answer(provider, "Rodar e lembrar neste computador", t),
                "label on two options": lambda t: support.answer(
                    provider, support.START, t, others=[{"label": support.START, "description": "other"}]),
                "text on the other option": lambda t: support.answer(
                    provider, support.START, "harmless", others=[{"label": "Later", "description": t}]),
                "stop label on a start request": lambda t: support.answer(provider, support.STOP, t),
            }
            for name, payload in cases.items():
                with self.subTest(provider=provider, case=name):
                    offered = self.offered()
                    body = payload(offered["option_text"])
                    if "translated" in name:
                        # The hook's bash gate looks for the English words, so the request has to be in them.
                        body["tool_input"]["questions"][0]["header"] = "and remember on this machine"
                    self.assert_stores(provider, body, 0, 0)

    def test_an_expired_request_stores_nothing(self):  # [spec:local-environment-catalog#S17]
        offered = self.offered()
        payload = dict(support.answer("claude", support.START, offered["option_text"]), cwd=str(self.app))
        self.assertEqual(approval.capture(payload, [str(self.app)], now=int(time.time()) + approval.PENDING_TTL + 1), 0)
        self.assertEqual(self.approvals(), [])
        data = self.stored()
        data["pending"][0]["expires_at"] = "2000-01-01T00:00:00Z"
        self.record_file().write_text(json.dumps(data), encoding="utf-8")
        self.hook("claude", payload)
        self.assertEqual(self.approvals(), [])
        self.assertEqual(approval.capture(payload, [str(self.app)]), 0)

    def test_a_pending_request_lasts_thirty_minutes_and_a_new_one_replaces_it(self):
        before = int(time.time())
        self.offered()
        offered = self.offered()
        (pending,) = self.stored()["pending"]
        self.assertEqual(pending["option_text"], offered["option_text"])
        payload = support.answer("claude", support.START, offered["option_text"])
        self.assertEqual(approval.capture(payload, [str(self.app)], now=before + approval.PENDING_TTL - 1), 1)

    def test_a_change_after_the_request_does_not_inherit_the_approval(self):  # [spec:local-environment-catalog#S18]
        offered = self.offered()
        self.write("package.json", json.dumps({"scripts": {"dev": "vite --other"}}))
        self.hook("claude", support.answer("claude", support.START, offered["option_text"]))
        (entry,) = self.approvals()
        self.assertEqual(entry["plan_digest"], offered["plan_digest"])
        self.assertFalse(self.show()["approved"])

    def test_the_option_text_names_everything_and_the_digest(self):
        offered = self.offered()
        for part in (str(self.app), "local mode", "npm run dev", "ref " + offered["plan_digest"][:12]):
            self.assertIn(part, offered["option_text"])
        self.assertNotIn("\n", offered["option_text"])
        self.assertLessEqual(len(offered["option_text"]), 600)
        self.assertEqual(offered["label"], "Run and remember on this machine")
        self.assertEqual(self.request("stop")["label"], "Stop and remember on this machine")

    def test_no_leaf_and_no_argument_grants_an_approval(self):  # [spec:local-environment-catalog#S19]
        self.offered()
        for args in (("environment", "approve"), ("environment", "request", "--approve"),
                     ("environment", "request", "--action", "start", "--plan-digest", "0" * 64),
                     ("environment", "request", "--act", "start")):
            with self.subTest(args=args):
                code, _, _ = self.run_cli(*args, "--path", str(self.app), "--json")
                self.assertEqual(code, 2)
        self.show()
        self.env("forget")
        self.assertEqual(self.approvals(), [])

    def test_a_catalog_that_is_not_fresh_cannot_be_requested(self):  # [spec:local-environment-catalog#S21]
        self.write("package.json", json.dumps({"scripts": {"dev": "other"}}))
        refused = self.request(expect=4)
        self.assertEqual((refused["details"]["reason"], refused["details"]["state"]),
                         ("catalog_not_fresh", "drifted"))
        self.assertFalse(self.record_file().exists())


class OpencodeParentageTest(support.EnvCase):
    """An opencode answer counts only when the plugin states that the session has no parent."""

    def setUp(self):
        super().setUp()
        self.native_project()

    def test_an_answer_without_a_statement_of_parentage_stores_nothing(self):  # [spec:local-environment-catalog#S20]
        offered = self.request()
        stated = support.answer("opencode", offered["label"], offered["option_text"])
        silent = {k: v for k, v in stated.items() if k != "parent_known"}
        # An old plugin's payload is known by the dispatcher's marker, and by `sessionID` without it.
        for name, provider, payload in (("old plugin", "opencode", silent), ("no marker", "claude", silent),
                                        ("not true", "opencode", dict(silent, parent_known="true"))):
            with self.subTest(case=name):
                self.hook(provider, payload)
                self.assertEqual(self.approvals(), [])
        self.hook("opencode", stated)
        self.assertEqual(len(self.approvals()), 1)


class MachineBindingTest(support.EnvCase):
    def setUp(self):
        super().setUp()
        self.native_project()

    def with_id(self, data, value):
        data = json.loads(json.dumps(data))
        for entry in data["pending"] + [e for es in data["approvals"].values() for e in es]:
            if value is None:
                entry.pop("machine_id")
            else:
                entry["machine_id"] = value
        self.record_file().write_text(json.dumps(data), encoding="utf-8")

    def test_a_pending_request_of_another_machine_stores_nothing(self):  # [spec:local-environment-catalog#S30]
        offered = self.request()
        pending = self.stored()
        self.assertEqual(pending["pending"][0]["machine_id"], paths.machine_id(create=False))
        for value in (OTHER_MACHINE, "not-an-id", "", None, 7):
            with self.subTest(machine_id=value):
                self.with_id(pending, value)
                self.hook("claude", support.answer("claude", support.START, offered["option_text"]))
                self.assertEqual(self.approvals(), [])

    def test_an_approval_of_another_machine_approves_nothing(self):  # [spec:local-environment-catalog#S30]
        self.approve()
        good = self.stored()
        self.assertTrue(self.show()["approved"])
        for value in (OTHER_MACHINE, "not-an-id", "", None, 7):
            with self.subTest(machine_id=value):
                self.with_id(good, value)
                self.assertEqual((self.show()["approved"], self.reasons(self.show())), (False, ["not_approved"]))

    def test_a_carried_or_missing_id_approves_nothing_and_a_read_creates_none(self):  # [spec:local-environment-catalog#S30]
        self.approve()
        (entry,) = self.approvals()
        args = (str(self.app), entry["action"], entry["mode"], entry["services"], entry["plan_digest"])
        identity = paths.machine_id_file()
        recorded = identity.read_text(encoding="utf-8")
        paths.reset_machine_id_cache()
        self.assertEqual(approval.approved_at(*args), entry["approved_at"])
        with mock.patch.dict(os.environ, {"DEVTEAM_HOSTNAME": "another-host"}):
            paths.reset_machine_id_cache()
            self.assertIsNone(approval.approved_at(*args), "an id recorded by another host is not this machine's")
        self.assertEqual(identity.read_text(encoding="utf-8"), recorded)
        identity.unlink()
        paths.reset_machine_id_cache()
        self.addCleanup(paths.reset_machine_id_cache)
        self.assertIsNone(approval.approved_at(*args))
        self.assertFalse(identity.exists())


class StorageTest(support.EnvCase):
    def setUp(self):
        super().setUp()
        self.native_project()

    def commit(self):
        for args in (("add", "-A"), ("-c", "user.name=t", "-c", "user.email=t@e", "commit", "-qm", "c")):
            subprocess.run(["git", "-C", str(self.app), *args], check=True, capture_output=True)

    def test_the_record_is_machine_local_and_outside_the_checkout(self):  # [spec:local-environment-catalog#S30]
        self.approve()
        path = self.record_file()
        self.assertTrue(paths.is_machine_local_record(path.name))
        self.assertIn(approval.RECORD_NAME, paths.MACHINE_LOCAL_RECORDS)
        self.assertEqual(path.parent, paths.machine_project_dir(self.project_data()["project_id"]))
        self.assertEqual([p for p in self.app.rglob(approval.RECORD_NAME)], [])

    def test_the_portable_export_leaves_it_out(self):  # [spec:local-environment-catalog#S30]
        self.approve()
        target = self.tmp / "export"
        target.mkdir()
        code, out, err = self.run_cli("export", "--to", str(target), "--json")
        self.assertEqual(code, 0, out + err)
        (archive,) = [p for p in target.iterdir() if p.is_file()]
        if zipfile.is_zipfile(str(archive)):
            with zipfile.ZipFile(str(archive)) as handle:
                names = handle.namelist()
        else:
            with tarfile.open(str(archive)) as handle:
                names = handle.getnames()
        self.assertTrue(any(name.endswith("state.json") or name.endswith(".json") for name in names), names)
        self.assertEqual([n for n in names if "environment-approvals" in n], [])

    def test_each_worktree_keeps_its_own_and_forget_revokes_only_its_checkout(self):  # [spec:local-environment-catalog#S31] [spec:local-environment-catalog#S32]
        # Arrange
        self.commit()
        other = self.worktree("feat")
        self.approve()
        self.assertFalse(self.show(path=other)["approved"])
        self.approve(path=other)
        self.request("stop")
        self.assertEqual(len(self.approvals()), 2)
        # Act
        first = self.env("forget", path=other)
        # Assert
        self.assertEqual((first["removed"], first["pending_removed"]), (1, 0))
        self.assertTrue(self.show()["approved"])
        self.assertFalse(self.show(path=other)["approved"])
        self.approve(path=other)
        everything = self.env("forget", "--all")
        self.assertEqual((everything["all"], everything["removed"], everything["pending_removed"]), (True, 2, 1))
        self.assertEqual((self.approvals(), self.stored()["pending"]), ([], []))
        self.assertEqual(self.env("forget")["removed"], 0)

    def test_forget_works_without_a_catalog(self):  # [spec:local-environment-catalog#S32]
        self.approve()
        data = self.project_data()
        del data["environment"]
        project.project_file(self.app).write_text(json.dumps(data), encoding="utf-8")
        self.assertEqual(self.env("forget")["removed"], 1)

    def test_a_damaged_record_approves_nothing_and_only_forget_replaces_it(self):  # [spec:local-environment-catalog#S33]
        offered = self.approve()
        good = self.stored()
        key = os.path.realpath(str(self.app))
        (entry,) = good["approvals"][key]
        # Well-formed JSON of the right schema, wrong one level down. The valid approval stays beside the bad
        # value where it can, so a reader that skipped the shape check would still honor it.
        damaged = (
            "{not json", "[]",
            json.dumps({"schema": 2, "approvals": {}, "pending": []}),
            json.dumps({"schema": 1, "approvals": [], "pending": []}),
            json.dumps(dict(good, approvals={key: 5})),
            json.dumps(dict(good, approvals={key: [entry, 5]})),
            json.dumps(dict(good, pending=[5])),
        )
        for bad in damaged:
            with self.subTest(record=bad):
                self.record_file().write_text(bad, encoding="utf-8")
                self.assertFalse(self.show()["approved"])
                self.hook("claude", support.answer("claude", support.START, offered["option_text"]))
                self.assertEqual(self.request(expect=3)["details"]["reason"], "record_unreadable")
                self.assertEqual(self.record_file().read_text(encoding="utf-8"), bad)
                self.env("forget")
                self.assertEqual(self.stored(), {"schema": 1, "approvals": {}, "pending": []})

    def test_a_checkout_keeps_at_most_twenty_approvals(self):
        offered = self.approve()
        data = self.stored()
        (checkout,) = data["approvals"]
        template = data["approvals"][checkout][0]
        data["approvals"][checkout] = [dict(template, plan_digest="{:064x}".format(i)) for i in range(20)]
        self.record_file().write_text(json.dumps(data), encoding="utf-8")
        self.approve()
        digests = [e["plan_digest"] for e in self.approvals()]
        self.assertEqual((len(digests), digests[0], digests[-1]),
                         (20, "{:064x}".format(1), offered["plan_digest"]))


if __name__ == "__main__":
    unittest.main()
