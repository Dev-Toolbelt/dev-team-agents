"""The local credentials file (ADR-0024): relocation, show, init and patch.

Planted secret values are scanned for in every payload: the promise under test is that
`show`, `init` and `patch` never return one.
"""

from __future__ import annotations

import errno
import hashlib
import json
import os
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from devteam_support import POSIX_MODES, REPO_ROOT, StoreTestCase, requires_bash, requires_posix_modes
from test_provider_ownership import _missing_tools

from devteam import credentials_local as cl
from devteam import bind, doctor, paths, project, providers, upgrade, versions
from devteam.errors import ConflictError, EnvError, UsageError

PLANTED = "pl4nted-S3CR3T-9d2e"
CONTENT = '{"custom": {"password": "%s"}, "app": {"staging": {"appUrl": "u"}}}\n' % PLANTED


#: The shape the template had before ADR-0024 made the file free-form; patch tests run on it
#: because it exercises nested objects, lists and secret-named keys in one document.
SAMPLE = json.loads(cl.LEGACY_BLANKS_FILE.read_text(encoding="utf-8"))["templates"][0]
HIDDEN = {"secret": True, "set": True, "marked": False, "stored": None}
MARKED = {"secret": True, "set": True, "marked": True, "stored": None}


def _mode(path):
    return stat.S_IMODE(os.stat(str(path)).st_mode)


class LocalCredsCase(StoreTestCase):
    def assertMode(self, path, mode):
        # Windows has no permission bits to assert (every file reads 0666).
        if POSIX_MODES:
            self.assertEqual(_mode(path), mode)

    def setUp(self):
        super().setUp()
        self.install_version("3.0.0", activate=True)
        self.root = self.new_project()
        code, out, err = self.run_cli("bind", str(self.root), "--json")
        self.assertEqual(code, 0, err)
        self.pid = json.loads(out)["project_id"]
        self.target = cl.file_path(self.root)
        # bind writes the starter (ADR-0077); these tests start from an absent file.
        self.target.unlink(missing_ok=True)

    def set_layout(self, value):
        project.set_layout(self.root, value)

    def put(self, path, text, mode=0o600):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes((text).encode("utf-8"))
        os.chmod(str(path), mode)
        return path

    @property
    def user_data(self):
        return self.root / ".dev-team-agents" / "user-data" / cl.FILE_NAME

    @property
    def store_copy(self):
        return paths.machine_project_dir(self.pid) / cl.FILE_NAME

    def blank_text(self):
        return json.dumps(cl.load_template(), indent=4)

    def quarantined(self):
        base = paths.data_dir() / "quarantine"
        return sorted(p for p in base.rglob(cl.FILE_NAME + "*")) if base.exists() else []


class TemplateTest(LocalCredsCase):
    def test_template_is_the_starter_shape(self):
        template = cl.load_template()
        self.assertEqual(set(template), {"app", "devops", "integrations"})
        self.assertEqual(template["integrations"], {})
        self.assertEqual(template["app"], {"production": {"appUrl": "", cl.PRODUCTION_KEY: True}})
        vps = template["devops"]["vps"]["production"]
        self.assertEqual(
            set(vps), {"host", "sshPrivateKeyPath", "sshUser", "sshPort", "projectDir", cl.PRODUCTION_KEY}
        )
        self.assertIs(vps[cl.PRODUCTION_KEY], True)
        self.assertTrue(cl.TEMPLATE_FILE.read_text().endswith("}\n"))

    def test_empty_strings_under_production_are_not_plaintext_secrets(self):
        self.assertEqual(cl.plaintext_secrets(cl.load_template()), [])

    def test_the_previous_template_still_counts_as_blank(self):
        old = {
            "example": {
                "staging": {"url": "", "username": "", "password": "", "$secrets": ["password"]},
                "production": {"$production": True, "url": "", "username": "", "password": "", "$secrets": ["password"]},
            }
        }
        self.assertTrue(cl.is_blank_template(json.dumps(old).encode()))

    def test_blank_copies_an_earlier_release_wrote_still_count_as_blank(self):
        for blank in json.loads(cl.LEGACY_BLANKS_FILE.read_text())["templates"]:
            with self.subTest(keys=sorted(blank)):
                self.assertTrue(cl.is_blank_template(json.dumps(blank, indent=4).encode()))
        self.assertFalse(cl.is_blank_template(json.dumps(SAMPLE | {"x": 1}).encode()))

    def test_the_template_with_work_feedback_settings_still_counts_as_blank(self):
        earlier = {"work_feedback_active": True, "work_feedback_interval_minutes": 5} | json.loads(
            cl.LEGACY_BLANKS_FILE.read_text())["templates"][-1]
        self.assertTrue(cl.is_blank_template(json.dumps(earlier).encode()))

    def test_blank_template_detection_ignores_formatting(self):
        self.assertTrue(cl.is_blank_template(self.blank_text().encode()))
        self.assertFalse(cl.is_blank_template(b"not json"))
        self.assertFalse(cl.is_blank_template(CONTENT.encode()))


class RelocateTest(LocalCredsCase):
    def test_nothing_to_do(self):
        report = cl.relocate(self.root)
        self.assertFalse(report["changed"])
        self.assertFalse(self.target.exists())

    def test_row1_moves_layout1_copy_byte_for_byte(self):
        self.put(self.user_data, CONTENT)
        report = cl.relocate(self.root)
        self.assertTrue(report["changed"])
        self.assertEqual(len(report["moved"]), 1)
        self.assertEqual(self.target.read_bytes(), CONTENT.encode())
        self.assertFalse(self.user_data.exists())
        self.assertMode(self.target, 0o600)

    def test_row1_moves_layout2_store_copy(self):
        self.set_layout(2)
        self.put(self.store_copy, CONTENT)
        cl.relocate(self.root)
        self.assertEqual(self.target.read_bytes(), CONTENT.encode())
        self.assertFalse(self.store_copy.exists())
        self.assertMode(self.target, 0o600)

    def test_move_preserves_non_canonical_bytes(self):
        raw = b'{ "a":   1 ,\r\n "b": "\xc3\xa9"}'
        self.user_data.parent.mkdir(parents=True, exist_ok=True)
        self.user_data.write_bytes(raw)
        cl.relocate(self.root)
        self.assertEqual(self.target.read_bytes(), raw)

    def test_cross_filesystem_fallback_is_verified_and_removes_source(self):
        self.put(self.user_data, CONTENT)
        with mock.patch("os.link", side_effect=OSError(errno.EXDEV, "cross-device")):
            cl.relocate(self.root)
        self.assertEqual(self.target.read_bytes(), CONTENT.encode())
        self.assertFalse(self.user_data.exists())
        self.assertMode(self.target, 0o600)

    def test_row2_identical_legacy_is_quarantined(self):
        self.put(self.target, CONTENT)
        self.put(self.user_data, CONTENT)
        report = cl.relocate(self.root)
        self.assertEqual(report["quarantined"][0]["reason"], "duplicate")
        self.assertFalse(self.user_data.exists())
        self.assertEqual(self.target.read_text(), CONTENT)
        self.assertEqual(len(self.quarantined()), 1)

    def test_row3_blank_legacy_is_quarantined(self):
        self.put(self.target, CONTENT)
        self.put(self.user_data, self.blank_text())
        report = cl.relocate(self.root)
        self.assertEqual(report["quarantined"][0]["reason"], "blank-legacy")
        self.assertEqual(self.target.read_text(), CONTENT)

    def test_row4_blank_root_is_replaced_by_legacy_content(self):
        self.put(self.target, self.blank_text())
        self.put(self.user_data, CONTENT)
        report = cl.relocate(self.root)
        self.assertEqual(report["quarantined"][0]["reason"], "blank-root")
        self.assertEqual(self.target.read_bytes(), CONTENT.encode())
        self.assertFalse(self.user_data.exists())
        quarantined = self.quarantined()
        self.assertEqual(len(quarantined), 1)
        self.assertEqual(json.loads(quarantined[0].read_text()), cl.load_template())

    def test_row5_conflict_touches_nothing(self):
        root_text = '{"app": {"staging": {"appUrl": "root"}}}\n'
        self.put(self.target, root_text)
        self.put(self.user_data, CONTENT)
        report = cl.relocate(self.root)
        self.assertFalse(report["changed"])
        self.assertEqual(len(report["conflicts"]), 1)
        self.assertEqual(self.target.read_text(), root_text)
        self.assertEqual(self.user_data.read_text(), CONTENT)
        self.assertEqual(self.quarantined(), [])

    def test_idempotent(self):
        self.put(self.user_data, CONTENT)
        cl.relocate(self.root)
        again = cl.relocate(self.root)
        self.assertFalse(again["changed"])
        self.assertEqual(self.target.read_bytes(), CONTENT.encode())

    def test_both_layout_copies_move_one_and_resolve_the_other(self):
        self.set_layout(2)
        self.put(self.store_copy, CONTENT)
        self.put(self.user_data, CONTENT)
        cl.relocate(self.root)
        self.assertEqual(self.target.read_bytes(), CONTENT.encode())
        self.assertFalse(self.store_copy.exists())
        self.assertFalse(self.user_data.exists())
        self.assertEqual(len(self.quarantined()), 1)

    def test_legacy_paths_follow_the_recorded_layout(self):
        self.set_layout(1)
        self.assertEqual(cl.legacy_paths(self.root)[0], self.user_data)
        self.set_layout(2)
        self.assertEqual(cl.legacy_paths(self.root)[0], self.store_copy)


class ShowTest(LocalCredsCase):
    def test_missing(self):
        state = cl.show(self.root)
        self.assertEqual(
            state,
            {
                "path": str(self.target),
                "exists": False,
                "valid": False,
                "error": None,
                "hash": None,
                "data": None,
            },
        )

    def test_invalid_reports_line_and_column(self):
        self.put(self.target, '{\n  "a": 1,\n  "b": \n}\n')
        state = cl.show(self.root)
        self.assertTrue(state["exists"])
        self.assertFalse(state["valid"])
        self.assertIsNone(state["data"])
        self.assertEqual(state["error"]["line"], 4)
        self.assertGreaterEqual(state["error"]["column"], 1)
        self.assertTrue(state["error"]["message"])
        self.assertIsNotNone(state["hash"])

    def test_non_object_top_level_is_invalid(self):
        self.put(self.target, "[1, 2]")
        self.assertFalse(cl.show(self.root)["valid"])

    def test_hash_is_a_machine_keyed_hmac_of_raw_bytes_not_a_plain_sha256(self):
        import hmac

        self.put(self.target, CONTENT)
        token = cl.show(self.root)["hash"]
        expected = hmac.new(cl._token_key(), CONTENT.encode(), hashlib.sha256).hexdigest()
        self.assertEqual(token, expected)
        self.assertNotEqual(token, hashlib.sha256(CONTENT.encode()).hexdigest())
        key_file = paths.machine_dir() / cl.TOKEN_KEY_FILE
        self.assertMode(key_file, 0o600)
        self.assertTrue(paths.is_machine_local_record(key_file.name))

    def test_secret_looking_keys_are_hidden_case_insensitively_and_nested(self):
        doc = {
            "a": {"Password": PLANTED, "TOKEN": PLANTED, "secret": PLANTED},
            "b": {"apikey": PLANTED, "PrivateKey": PLANTED, "privateKeyPath": "/k/id"},
            "c": {"staging": {"database": [{"password": PLANTED}, {"password": ""}]}},
        }
        self.put(self.target, json.dumps(doc))
        state = cl.show(self.root)
        self.assertNotIn(PLANTED, json.dumps(state))
        self.assertEqual(state["data"]["a"]["Password"], HIDDEN)
        self.assertEqual(state["data"]["a"]["TOKEN"], HIDDEN)
        self.assertEqual(state["data"]["b"]["PrivateKey"], HIDDEN)
        self.assertEqual(state["data"]["b"]["privateKeyPath"], "/k/id")
        db = state["data"]["c"]["staging"]["database"]
        self.assertEqual(db[0]["password"], HIDDEN)
        self.assertEqual(db[1]["password"], {"secret": True, "set": False, "marked": False, "stored": None})

    def test_unmarked_plain_values_are_shown_whatever_their_names(self):
        doc = {"jira": {"site": "acme.atlassian.net", "port": 443, "on": True, "none": None}, "list": ["a", 1]}
        self.put(self.target, json.dumps(doc))
        self.assertEqual(cl.show(self.root)["data"], doc)

    def test_a_key_with_slash_and_tilde_is_data_like_any_other(self):
        self.put(self.target, json.dumps({"a/b~c": 1}))
        self.assertEqual(cl.show(self.root)["data"], {"a/b~c": 1})


class InitTest(LocalCredsCase):
    def test_creates_the_template_owner_only(self):
        self.target.unlink(missing_ok=True)
        state = cl.init(self.root)
        self.assertTrue(state["valid"])
        self.assertMode(self.target, 0o600)
        self.assertEqual(json.loads(self.target.read_text()), cl.load_template())
        self.assertEqual(self.target.read_bytes(), cl.TEMPLATE_FILE.read_bytes())
        self.assertEqual(state["data"]["app"]["production"]["appUrl"], "")

    def test_refuses_when_the_file_exists_and_leaves_it_alone(self):
        self.put(self.target, CONTENT)
        with self.assertRaises(ConflictError):
            cl.init(self.root)
        self.assertEqual(self.target.read_text(), CONTENT)

    def test_show_alone_never_creates_the_file(self):
        self.target.unlink(missing_ok=True)
        cl.show(self.root)
        cl.relocate(self.root)
        self.assertFalse(self.target.exists())


class PatchTest(LocalCredsCase):
    def setUp(self):
        super().setUp()
        self.put(self.target, json.dumps(SAMPLE, indent=2) + "\n")
        self.hash = cl.show(self.root)["hash"]

    def patch(self, ops, expect=None):
        return cl.apply_patch(self.root, ops, expect or self.hash)

    def on_disk(self):
        return json.loads(self.target.read_text())

    def test_set_creates_intermediate_objects_and_keeps_format(self):
        state = self.patch([{"op": "set", "pointer": "/app/qa/appUrl", "value": "https://q"}])
        self.assertEqual(self.on_disk()["app"]["qa"], {"appUrl": "https://q"})
        raw = self.target.read_text()
        self.assertTrue(raw.endswith("}\n"))
        self.assertIn('\n  "app": {', raw)
        self.assertMode(self.target, 0o600)
        self.assertNotEqual(state["hash"], self.hash)
        self.assertEqual(state["hash"], cl._hash(raw.encode()))

    def test_set_replaces_and_unset_removes(self):
        self.patch(
            [
                {"op": "set", "pointer": "/work_feedback_interval_minutes", "value": 9},
                {"op": "unset", "pointer": "/app/staging/appUrl"},
            ]
        )
        data = self.on_disk()
        self.assertEqual(data["work_feedback_interval_minutes"], 9)
        self.assertNotIn("appUrl", data["app"]["staging"])

    def test_unset_of_a_missing_path_is_a_no_op(self):
        self.patch([{"op": "unset", "pointer": "/nope/deeper"}])
        self.assertEqual(self.on_disk(), SAMPLE)

    def test_array_append_index_set_and_unset(self):
        self.patch([{"op": "set", "pointer": "/devops/agents/-", "value": "qa-specialist"}])
        self.assertEqual(self.on_disk()["devops"]["agents"][-1], "qa-specialist")
        self.patch(
            [{"op": "set", "pointer": "/devops/agents/0", "value": "x"}],
            expect=cl.show(self.root)["hash"],
        )
        self.assertEqual(self.on_disk()["devops"]["agents"][0], "x")
        self.patch(
            [{"op": "unset", "pointer": "/devops/agents/0"}], expect=cl.show(self.root)["hash"]
        )
        self.assertEqual(self.on_disk()["devops"]["agents"][0], "devops-specialist")

    def test_set_into_database_array_item(self):
        self.patch([{"op": "set", "pointer": "/devops/staging/database/0/host", "value": "db"}])
        self.assertEqual(self.on_disk()["devops"]["staging"]["database"][0]["host"], "db")

    def test_secret_pointer_stores_the_value_and_never_returns_it(self):
        state = self.patch(
            [{"op": "set", "pointer": "/app/staging/password", "value": PLANTED}]
        )
        self.assertEqual(self.on_disk()["app"]["staging"]["password"], PLANTED)
        self.assertNotIn(PLANTED, json.dumps(state))
        self.assertEqual(state["data"]["app"]["staging"]["password"], HIDDEN)

    def test_unknown_keys_are_preserved(self):
        doc = self.on_disk()
        doc["monitoring"] = {"url": "m", "token": PLANTED}
        doc["app"]["qa"] = {"appUrl": "q"}
        self.target.write_bytes((json.dumps(doc, indent=2) + "\n").encode("utf-8"))
        fresh = cl.show(self.root)["hash"]
        state = self.patch([{"op": "set", "pointer": "/app/staging/appUrl", "value": "s"}], fresh)
        data = self.on_disk()
        self.assertEqual(data["monitoring"], {"url": "m", "token": PLANTED})
        self.assertEqual(data["app"]["qa"], {"appUrl": "q"})
        self.assertEqual(state["data"]["monitoring"]["token"], HIDDEN)

    def test_key_order_is_preserved(self):
        before = list(self.on_disk())
        self.patch([{"op": "set", "pointer": "/app/staging/appUrl", "value": "s"}])
        self.assertEqual(list(self.on_disk()), before)

    def test_hash_mismatch_is_refused_and_file_untouched(self):
        before = self.target.read_bytes()
        with self.assertRaises(ConflictError) as ctx:
            self.patch([{"op": "set", "pointer": "/app/staging/appUrl", "value": "s"}], "0" * 64)
        self.assertEqual(ctx.exception.exit_code, 4)
        self.assertEqual(ctx.exception.details["actual_hash"], self.hash)
        self.assertEqual(self.target.read_bytes(), before)

    def test_a_hand_edit_between_read_and_write_is_refused(self):
        self.target.write_bytes((self.target.read_text() + "\n").encode("utf-8"))
        with self.assertRaises(ConflictError):
            self.patch([{"op": "set", "pointer": "/app/staging/appUrl", "value": "s"}])

    def test_invalid_json_on_disk_is_refused(self):
        self.target.write_bytes(("{ broken").encode("utf-8"))
        bad = cl.show(self.root)["hash"]
        with self.assertRaises(EnvError) as ctx:
            self.patch([{"op": "set", "pointer": "/a", "value": 1}], bad)
        self.assertEqual(ctx.exception.details["error"]["line"], 1)
        self.assertEqual(self.target.read_text(), "{ broken")

    def test_missing_file_is_refused(self):
        self.target.unlink(missing_ok=True)
        with self.assertRaises(EnvError):
            self.patch([{"op": "set", "pointer": "/a", "value": 1}])
        self.assertFalse(self.target.exists())

    def test_placeholder_values_are_refused(self):
        before = self.target.read_bytes()
        for value in ({"secret": True, "set": True}, MARKED, {"nested": {"secret": True, "set": False}}):
            with self.assertRaises(UsageError):
                self.patch([{"op": "set", "pointer": "/app/staging/password", "value": value}])
        self.assertEqual(self.target.read_bytes(), before)

    def test_ops_are_all_or_nothing(self):
        before = self.target.read_bytes()
        with self.assertRaises(UsageError):
            self.patch(
                [
                    {"op": "set", "pointer": "/app/staging/appUrl", "value": "s"},
                    {"op": "set", "pointer": "/work_feedback_active/x", "value": 1},
                ]
            )
        self.assertEqual(self.target.read_bytes(), before)

    def test_malformed_ops_are_usage_errors(self):
        for ops in (
            {"op": "set"},
            [{"op": "nuke", "pointer": "/a"}],
            [{"op": "set", "pointer": "a", "value": 1}],
            [{"op": "set", "pointer": "/a"}],
            [{"op": "set", "pointer": "/devops/agents/01", "value": 1}],
            [{"op": "set", "pointer": "/devops/agents/9", "value": 1}],
        ):
            with self.subTest(ops=ops), self.assertRaises(UsageError):
                self.patch(ops)

    def test_move_renames_a_key_keeping_its_value_and_its_place_in_the_tree(self):
        state = self.patch([{"op": "move", "from": "/app/staging/password", "pointer": "/app/staging/pass"}])
        staging = self.on_disk()["app"]["staging"]
        self.assertNotIn("password", staging)
        self.assertEqual(staging["pass"], "")
        self.assertEqual(state["data"]["app"]["staging"]["pass"], {"secret": True, "set": False, "marked": False, "stored": None})

    def test_move_nests_a_value_under_a_new_group(self):
        self.put(self.target, json.dumps({"token": PLANTED, "$secrets": ["token"]}))
        fresh = cl.show(self.root)["hash"]
        state = cl.apply_patch(
            self.root,
            [
                {"op": "move", "from": "/token", "pointer": "/jira/token"},
                {"op": "unset", "pointer": "/$secrets"},
                {"op": "set", "pointer": "/jira/$secrets", "value": ["token"]},
            ],
            fresh,
        )
        self.assertEqual(self.on_disk(), {"jira": {"token": PLANTED, "$secrets": ["token"]}})
        self.assertEqual(state["data"]["jira"]["token"], MARKED)
        self.assertNotIn(PLANTED, json.dumps(state))

    def test_move_keeps_a_hidden_value_hidden_under_a_plain_name(self):
        self.put(self.target, json.dumps({"app": {"password": PLANTED, "token": PLANTED, "$secrets": ["token"]}}))
        state = cl.apply_patch(
            self.root,
            [
                {"op": "move", "from": "/app/password", "pointer": "/app/note"},
                {"op": "move", "from": "/app/token", "pointer": "/other"},
            ],
            cl.show(self.root)["hash"],
        )
        self.assertNotIn(PLANTED, json.dumps(state))
        self.assertEqual(self.on_disk()["app"]["$secrets"], ["note", "token"])
        self.assertEqual(self.on_disk()["$secrets"], ["other"])

    def test_move_keeps_hidden_what_a_mark_higher_up_hides(self):
        self.put(
            self.target,
            json.dumps({"app": {"creds": {"user": PLANTED}}, "codes": [PLANTED], "$secrets": ["app", "codes"]}),
        )
        state = cl.apply_patch(
            self.root,
            [
                {"op": "move", "from": "/app/creds/user", "pointer": "/plain"},
                {"op": "move", "from": "/codes/0", "pointer": "/first"},
            ],
            cl.show(self.root)["hash"],
        )
        self.assertNotIn(PLANTED, json.dumps(state))
        self.assertEqual(self.on_disk()["$secrets"], ["app", "codes", "first", "plain"])

    def test_move_of_a_plain_value_marks_nothing(self):
        self.put(self.target, json.dumps({"app": {"url": "u"}}))
        cl.apply_patch(self.root, [{"op": "move", "from": "/app/url", "pointer": "/app/home"}], cl.show(self.root)["hash"])
        self.assertEqual(self.on_disk(), {"app": {"home": "u"}})

    def test_move_refuses_to_expose_a_hidden_value(self):
        self.put(
            self.target,
            json.dumps({"app": {"password": PLANTED}, "list": [], "bad": {"$secrets": "x"}}),
        )
        before = self.target.read_bytes()
        fresh = cl.show(self.root)["hash"]
        for pointer in ("/list/-", "/bad/note", "/app/" + "n" * 300, "/app/$secrets", "/app/$production"):
            with self.subTest(pointer=pointer[:20]), self.assertRaises(UsageError):
                cl.apply_patch(self.root, [{"op": "move", "from": "/app/password", "pointer": pointer}], fresh)
        self.assertEqual(self.target.read_bytes(), before)

    def test_move_refuses_a_missing_source_an_existing_target_and_its_own_subtree(self):
        before = self.target.read_bytes()
        for op in (
            {"op": "move", "from": "/nope", "pointer": "/x"},
            {"op": "move", "from": "/app/staging/password", "pointer": "/app/staging/username"},
            {"op": "move", "from": "/app", "pointer": "/app/inner"},
            {"op": "move", "pointer": "/x"},
        ):
            with self.subTest(op=op), self.assertRaises(UsageError):
                self.patch([op])
        self.assertEqual(self.target.read_bytes(), before)

    def test_tmp_files_do_not_linger(self):
        self.patch([{"op": "set", "pointer": "/app/staging/appUrl", "value": "s"}])
        leftovers = [p.name for p in self.target.parent.iterdir() if p.name.endswith(".tmp")]
        self.assertEqual(leftovers, [])


class CliTest(LocalCredsCase):
    def run_json(self, *args, input_text=None):
        code, out, err = self.run_cli(*args, "--path", str(self.root), "--json", input_text=input_text)
        return code, (json.loads(out) if out.strip() else None), err

    def test_show_init_patch_round_trip(self):
        code, body, _ = self.run_json("cred", "local", "show")
        self.assertEqual((code, body["exists"]), (0, False))
        code, body, _ = self.run_json("cred", "local", "init")
        self.assertEqual(code, 0)
        code, body2, _ = self.run_json("cred", "local", "init")
        self.assertEqual((code, body2["exit_code"]), (4, 4))
        ops = json.dumps([{"op": "set", "pointer": "/app/staging/password", "value": PLANTED}])
        code, patched, err = self.run_json(
            "cred", "local", "patch", "--expect-hash", body["hash"], input_text=ops
        )
        self.assertEqual(code, 0, err)
        self.assertNotIn(PLANTED, json.dumps(patched))
        self.assertEqual(
            set(patched),
            {"ok", "path", "exists", "valid", "error", "hash", "data"},
        )
        code, conflict, _ = self.run_json(
            "cred", "local", "patch", "--expect-hash", body["hash"], input_text=ops
        )
        self.assertEqual((code, conflict["ok"], conflict["exit_code"]), (4, False, 4))

    def test_invalid_file_exits_0_on_show_and_3_on_patch(self):
        self.put(self.target, "{ nope")
        code, body, _ = self.run_json("cred", "local", "show")
        self.assertEqual(code, 0)
        self.assertFalse(body["valid"])
        self.assertEqual(set(body["error"]), {"message", "line", "column"})
        code, err_body, _ = self.run_json(
            "cred", "local", "patch", "--expect-hash", body["hash"], input_text="[]"
        )
        self.assertEqual((code, err_body["exit_code"]), (3, 3))

    def test_patch_without_valid_stdin_or_hash_is_a_usage_error(self):
        cl.init(self.root)
        code, body, _ = self.run_json("cred", "local", "patch", "--expect-hash", "x", input_text="nope")
        self.assertEqual((code, body["exit_code"]), (2, 2))
        code, body, _ = self.run_json("cred", "local", "patch", input_text="[]")
        self.assertEqual((code, body["exit_code"]), (2, 2))

    def test_copy_value_returns_only_a_hidden_set_value(self):
        self.put(self.target, CONTENT)
        shown = cl.show(self.root)
        code, body, err = self.run_json(
            "cred", "local", "copy-value", "--pointer", "/custom/password", "--expect-hash", shown["hash"]
        )
        self.assertEqual(code, 0, err)
        self.assertEqual((body["pointer"], body["value"]), ("/custom/password", PLANTED))
        # Human mode prints the value and nothing else, like `cred get`.
        code, out, _ = self.run_cli(
            "cred", "local", "copy-value", "--pointer", "/custom/password",
            "--expect-hash", shown["hash"], "--path", str(self.root),
        )
        self.assertEqual((code, out), (0, PLANTED + "\n"))

    def test_copy_value_refuses_anything_show_does_not_hide(self):
        self.put(self.target, CONTENT)
        digest = cl.show(self.root)["hash"]
        for pointer in ("/app/staging/appUrl", "/app", "/custom/password/secret", "/missing", ""):
            with self.subTest(pointer=pointer):
                code, body, _ = self.run_json(
                    "cred", "local", "copy-value", "--pointer", pointer, "--expect-hash", digest
                )
                self.assertEqual((code, body["exit_code"]), (2, 2))
                self.assertNotIn(PLANTED, json.dumps(body))

    def test_copy_value_covers_marked_groups_net_hidden_values_and_escaped_pointers(self):
        doc = {
            "db": {"$secrets": ["conn"], "conn": {"user": "u", "pw": PLANTED}},
            "links": {"mirror": "https://u:%s@host/x" % PLANTED},
            "a/b": {"$secrets": ["k~"], "k~": PLANTED},
        }
        self.put(self.target, json.dumps(doc) + "\n")
        digest = cl.show(self.root)["hash"]
        copy = lambda pointer: self.run_json(  # noqa: E731
            "cred", "local", "copy-value", "--pointer", pointer, "--expect-hash", digest
        )
        code, body, err = copy("/db/conn")
        self.assertEqual(code, 0, err)
        self.assertEqual(json.loads(body["value"]), {"user": "u", "pw": PLANTED})
        code, body, err = copy("/links/mirror")
        self.assertEqual((code, body["value"]), (0, "https://u:%s@host/x" % PLANTED), err)
        code, body, err = copy("/a~1b/k~0")
        self.assertEqual((code, body["value"]), (0, PLANTED), err)
        # Inside a hidden group, a pointer goes no further than `show` lets it.
        code, body, _ = copy("/db/conn/pw")
        self.assertEqual((code, body["exit_code"]), (2, 2))

    def test_copy_value_refuses_a_stale_hash_and_an_empty_secret(self):
        self.put(self.target, '{"a": {"$secrets": ["k"], "k": ""}, "token": "%s"}\n' % PLANTED)
        digest = cl.show(self.root)["hash"]
        code, body, _ = self.run_json("cred", "local", "copy-value", "--pointer", "/a/k", "--expect-hash", digest)
        self.assertEqual((code, body["exit_code"]), (2, 2))
        code, body, _ = self.run_json("cred", "local", "copy-value", "--pointer", "/token", "--expect-hash", "0" * 64)
        self.assertEqual((code, body["exit_code"]), (4, 4))
        self.assertNotIn(PLANTED, json.dumps(body))

    def test_copy_value_is_audited_without_the_value(self):
        self.put(self.target, CONTENT)
        digest = cl.show(self.root)["hash"]
        self.run_json("cred", "local", "copy-value", "--pointer", "/custom/password", "--expect-hash", digest)
        self.run_json("cred", "local", "copy-value", "--pointer", "/app", "--expect-hash", digest)
        logs = list(self.home.rglob("audit.log"))
        self.assertTrue(logs)
        text = "".join(log.read_text(encoding="utf-8") for log in logs)
        records = [json.loads(line) for line in text.splitlines() if '"local-copy"' in line]
        self.assertEqual([(r["key"], r["outcome"]) for r in records], [("/custom/password", "ok"), ("/app", "refused")])
        self.assertNotIn(PLANTED, text)

    def test_human_output_never_carries_a_secret(self):
        self.put(self.target, CONTENT)
        code, out, _ = self.run_cli("cred", "local", "show", "--path", str(self.root))
        self.assertEqual(code, 0)
        self.assertNotIn(PLANTED, out)


def _sha(path):
    import hashlib

    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


class WiredRelocationTest(LocalCredsCase):
    """ADR-0024 relocation is reached from sync, doctor and upgrade, never only by hand."""

    def _sync(self):
        code, out, err = self.run_cli("sync", str(self.root), "--json")
        self.assertEqual(code, 0, err)
        return json.loads(out)

    def test_sync_relocates_from_user_data_and_reports_it(self):
        self.set_layout(1)
        self.put(self.user_data, CONTENT)
        result = self._sync()
        self.assertEqual(self.target.read_bytes(), CONTENT.encode())
        self.assertFalse(self.user_data.exists())
        report = result["credentials_local"]
        self.assertTrue(report["changed"])
        self.assertEqual(len(report["moved"]), 1)

    def test_sync_relocates_regardless_of_the_bound_provider(self):
        # Real installers: the delegated providers' bind runs bash scripts that a stub
        # version does not carry.
        versions.install_from_tree(REPO_ROOT, version="9.9.9", force=True, make_current=True)
        for provider in providers.ALL_PROVIDERS:
            if _missing_tools(provider):
                continue
            with self.subTest(provider=provider):
                root = self.new_project("p-{}".format(provider))
                result = bind.bind(root, provider_names=[provider])
                pid = result["project_id"]
                project.set_layout(root, 1)
                legacy = root / ".dev-team-agents" / "user-data" / cl.FILE_NAME
                self.put(legacy, CONTENT)
                synced = bind.sync_project(pid)
                self.assertEqual(cl.file_path(root).read_bytes(), CONTENT.encode())
                self.assertFalse(legacy.exists())
                self.assertEqual(len(synced["credentials_local"]["moved"]), 1)

    def test_sync_all_reports_per_project_and_survives_a_conflict(self):
        self.put(self.target, '{"app": {"staging": {"appUrl": "root"}}}\n')
        self.put(self.user_data, CONTENT)
        code, out, err = self.run_cli("sync", "--all", "--json")
        self.assertEqual(code, 0, err)
        entry = [r for r in json.loads(out)["synced"] if r["project_id"] == self.pid][0]
        self.assertEqual(len(entry["credentials_local"]["conflicts"]), 1)
        self.assertEqual(self.user_data.read_text(), CONTENT)

    def test_reported_bug_store_has_real_file_and_user_data_has_blank_template(self):
        self.set_layout(2)
        self.put(self.store_copy, CONTENT)
        self.put(self.user_data, self.blank_text())
        result = self._sync()
        self.assertEqual(self.target.read_bytes(), CONTENT.encode())
        self.assertFalse(self.store_copy.exists())
        self.assertFalse(self.user_data.exists())
        reasons = [q["reason"] for q in result["credentials_local"]["quarantined"]]
        self.assertEqual(reasons, ["blank-legacy"])
        self.assertEqual(len(self.quarantined()), 1)

    def test_doctor_reports_a_conflict_without_touching_files(self):
        root_text = '{"app": {"staging": {"appUrl": "root"}}}\n'
        self.put(self.target, root_text)
        self.put(self.user_data, CONTENT)
        report = doctor.run(project_root=self.root)
        findings = [f for f in report["findings"] if f["category"] == "credentials"]
        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0]["level"], doctor.WARN)
        self.assertIn("by hand", findings[0]["hint"])
        self.assertEqual(len(report["credentials_local"]["conflicts"]), 1)
        self.assertEqual(self.target.read_text(), root_text)
        self.assertEqual(self.user_data.read_text(), CONTENT)
        self.assertEqual(self.quarantined(), [])

    def test_doctor_relocates_and_reports_the_move(self):
        self.put(self.user_data, CONTENT)
        report = doctor.run(project_root=self.root)
        self.assertEqual(self.target.read_bytes(), CONTENT.encode())
        self.assertEqual([a["action"] for a in report["actions"] if "credentials" in a["action"]],
                         ["credentials_relocated"])

    def test_upgrade_keeps_the_file_at_the_root_byte_for_byte_and_never_quarantines_it(self):
        root = self.new_project("upg")
        memory = project.legacy_memory_dir(root)
        memory.mkdir(parents=True)
        (memory / "session-summary.md").write_bytes(("## memory\n").encode("utf-8"))
        raw = b'{ "custom":   {"password": "%s"} }\r\n' % PLANTED.encode()
        (memory / cl.FILE_NAME).write_bytes(raw)
        digest = _sha(memory / cl.FILE_NAME)
        pid = bind.bind(root, provider_names=["claude"])["project_id"]
        project.set_layout(root, 1)

        result = upgrade.apply(root)

        target = cl.file_path(root)
        self.assertEqual(_sha(target), digest)
        self.assertEqual(Path(result["credentials_local"]["moved"][0]["to"]).resolve(), target.resolve())
        self.assertEqual(
            [p for p in Path(result["quarantined"]).rglob("*") if p.name == cl.FILE_NAME], []
        )
        self.assertFalse((paths.machine_project_dir(pid) / cl.FILE_NAME).exists())
        self.assertFalse((paths.projects_dir() / pid / cl.FILE_NAME).exists())

    def test_upgrade_picks_up_a_store_copy(self):
        root = self.new_project("upg-store")
        memory = project.legacy_memory_dir(root)
        memory.mkdir(parents=True)
        (memory / "session-summary.md").write_bytes(("## memory\n").encode("utf-8"))
        pid = bind.bind(root, provider_names=["claude"])["project_id"]
        project.set_layout(root, 1)
        stored = paths.machine_project_dir(pid) / cl.FILE_NAME
        self.put(stored, CONTENT)
        upgrade.apply(root)
        self.assertEqual(cl.file_path(root).read_bytes(), CONTENT.encode())
        self.assertFalse(stored.exists())


def _git(cwd, *args):
    subprocess.run(
        ["git", "-c", "user.email=a@b.c", "-c", "user.name=t"] + list(args),
        cwd=str(cwd), check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )


class MarkedSecretsRedactionTest(LocalCredsCase):
    """What ``$secrets`` marks is hidden; what looks secret is hidden too; the rest is shown."""

    def shown(self, doc):
        self.put(self.target, json.dumps(doc))
        state = cl.show(self.root)
        self.assertNotIn(PLANTED, json.dumps(state))
        return state["data"]

    def test_a_marked_key_hides_its_value_under_any_name(self):
        data = self.shown({"svc": {"conn": PLANTED, "host": "h", "$secrets": ["conn"]}})
        self.assertEqual(data["svc"], {"conn": MARKED, "host": "h", "$secrets": ["conn"]})

    def test_a_marked_container_is_hidden_whole(self):
        data = self.shown({"svc": {"env": {"A": PLANTED, "B": [PLANTED]}, "$secrets": ["env"]}})
        self.assertEqual(data["svc"]["env"], MARKED)

    def test_marks_apply_to_their_own_object_only(self):
        data = self.shown({"a": {"conn": "visible", "inner": {"conn": PLANTED, "$secrets": ["conn"]}}})
        self.assertEqual(data["a"]["conn"], "visible")
        self.assertEqual(data["a"]["inner"]["conn"], MARKED)

    def test_secret_looking_values_are_hidden_even_unmarked(self):
        data = self.shown({
            "db": {"url": "postgres://u:%s@h/db" % PLANTED, "cb": "https://h/cb?token=%s" % PLANTED},
            "ssh": {"key": "-----BEGIN OPENSSH PRIVATE KEY-----\n%s" % PLANTED},
            "list": ["ok", "u:%s@h" % PLANTED],
        })
        self.assertEqual(data["db"], {"url": HIDDEN, "cb": HIDDEN})
        self.assertEqual(data["ssh"]["key"], HIDDEN)
        self.assertEqual(data["list"], ["ok", HIDDEN])

    def test_a_secret_looking_key_stays_hidden_after_unmarking(self):
        data = self.shown({"svc": {"password": PLANTED, "$secrets": []}})
        self.assertEqual(data["svc"]["password"], HIDDEN)

    def test_production_flag_is_returned_only_as_a_boolean(self):
        data = self.shown({"p": {"$production": True}, "q": {"$production": "yes"}})
        self.assertIs(data["p"]["$production"], True)
        self.assertEqual(data["q"]["$production"], "yes")

    def test_a_malformed_secrets_list_marks_nothing_and_is_itself_hidden(self):
        data = self.shown({"svc": {"conn": "c", "$secrets": "conn"}, "t": {"$secrets": ["u:%s@h" % PLANTED]}})
        self.assertEqual(data["svc"], {"conn": "c", "$secrets": HIDDEN})
        self.assertEqual(data["t"]["$secrets"], [HIDDEN])


class UpgradeConflictTest(LocalCredsCase):
    def test_conflict_refuses_before_anything_moves(self):
        root = self.new_project("upg-conflict")
        memory = project.legacy_memory_dir(root)
        memory.mkdir(parents=True)
        (memory / "session-summary.md").write_bytes(("## memory\n").encode("utf-8"))
        legacy = memory / cl.FILE_NAME
        legacy.write_bytes(('{"a": "%s"}' % PLANTED).encode("utf-8"))
        bind.bind(root, provider_names=["claude"])
        project.set_layout(root, 1)
        target = cl.file_path(root)
        self.put(target, '{"b": 1}')
        with self.assertRaises(ConflictError) as ctx:
            upgrade.apply(root)
        self.assertIn("doctor", ctx.exception.hint)
        self.assertEqual(legacy.read_text(encoding="utf-8"), '{"a": "%s"}' % PLANTED)
        self.assertEqual(target.read_text(encoding="utf-8"), '{"b": 1}')
        self.assertTrue((memory / "session-summary.md").exists())
        self.assertEqual(project.layout(root), 1)


class WorktreeTest(LocalCredsCase):
    def setUp(self):
        super().setUp()
        _git(self.root, "init", "-q")
        _git(self.root, "add", "-A")
        _git(self.root, "commit", "-q", "--allow-empty", "-m", "i")
        self.wt = Path(tempfile.mkdtemp(prefix="cl-wt-")) / "wt"
        self.addCleanup(__import__("shutil").rmtree, str(self.wt.parent), True)
        _git(self.root, "worktree", "add", "-q", str(self.wt), "-b", "side")

    def test_path_resolves_to_the_main_checkout_from_a_worktree(self):
        self.assertEqual(cl.file_path(self.wt).resolve(), cl.file_path(self.root).resolve())
        self.assertEqual(cl.file_path(self.root).resolve(), self.target.resolve())

    def test_init_show_patch_from_a_worktree_use_the_shared_file(self):
        cl.init(self.wt)
        self.assertTrue(self.target.is_file())
        self.assertFalse((self.wt / ".dev-team-agents" / cl.FILE_NAME).exists())
        state = cl.show(self.wt)
        self.assertEqual(Path(state["path"]).resolve(), self.target.resolve())
        cl.apply_patch(
            self.wt, [{"op": "set", "pointer": "/app/staging/appUrl", "value": "u"}], state["hash"]
        )
        self.assertEqual(json.loads(self.target.read_text())["app"]["staging"]["appUrl"], "u")

    def test_relocate_from_a_worktree_never_moves_a_copy_into_it(self):
        self.put(self.user_data, CONTENT)
        report = cl.relocate(self.wt)
        self.assertEqual(self.target.read_text(), CONTENT)
        self.assertFalse((self.wt / ".dev-team-agents" / cl.FILE_NAME).exists())
        self.assertEqual(Path(report["path"]).resolve(), self.target.resolve())

    def test_falls_back_to_the_given_root_without_git(self):
        plain = Path(tempfile.mkdtemp(prefix="cl-nogit-"))
        self.addCleanup(__import__("shutil").rmtree, str(plain), True)
        with mock.patch("subprocess.run", side_effect=FileNotFoundError("git")):
            self.assertEqual(cl.file_path(self.wt), self.wt / ".dev-team-agents" / cl.FILE_NAME)
        self.assertEqual(cl.file_path(plain), plain / ".dev-team-agents" / cl.FILE_NAME)


class MoveRaceTest(LocalCredsCase):
    def test_existing_root_is_never_clobbered_by_the_move(self):
        self.put(self.user_data, CONTENT)
        self.put(self.target, '{"other": 1}')
        self.assertFalse(cl._move_file(self.user_data, self.target))
        self.assertEqual(self.target.read_text(), '{"other": 1}')
        self.assertTrue(self.user_data.exists())

    def test_root_appearing_mid_relocate_is_treated_as_present(self):
        self.put(self.user_data, CONTENT)
        real = os.link

        def racing(src, dst, **kwargs):
            self.put(dst, CONTENT)  # someone else wins the race with identical content
            return real(src, dst, **kwargs)

        with mock.patch("os.link", side_effect=racing):
            report = cl.relocate(self.root)
        self.assertEqual(report["moved"], [])
        self.assertEqual([q["reason"] for q in report["quarantined"]], ["duplicate"])
        self.assertEqual(self.target.read_text(), CONTENT)

    def test_link_unsupported_falls_back_to_exclusive_copy(self):
        self.put(self.user_data, CONTENT)
        with mock.patch("os.link", side_effect=PermissionError(1, "no links")):
            cl.relocate(self.root)
        self.assertEqual(self.target.read_text(), CONTENT)
        self.assertFalse(self.user_data.exists())
        self.assertMode(self.target, 0o600)

    def test_exclusive_copy_does_not_overwrite(self):
        self.put(self.user_data, CONTENT)
        self.put(self.target, "keep")
        with mock.patch("os.link", side_effect=OSError(errno.EXDEV, "x")):
            self.assertFalse(cl._move_file(self.user_data, self.target))
        self.assertEqual(self.target.read_text(), "keep")

    def test_other_oserrors_propagate_and_keep_the_source(self):
        self.put(self.user_data, CONTENT)
        with mock.patch("os.link", side_effect=OSError(errno.EIO, "io")):
            with self.assertRaises(OSError):
                cl._move_file(self.user_data, self.target)
        self.assertTrue(self.user_data.exists())
        self.assertFalse(self.target.exists())

    def test_a_file_at_the_projects_own_root_is_never_a_candidate(self):
        # v3-credentials spec: nothing scans for it; a project may keep one there on purpose.
        self.assertNotIn(self.root / cl.FILE_NAME, cl.legacy_paths(self.root, self.pid))
        self.put(self.root / cl.FILE_NAME, CONTENT)
        report = cl.relocate(self.root)
        self.assertFalse(report["changed"])
        self.assertFalse(self.target.exists())
        self.assertEqual((self.root / cl.FILE_NAME).read_text(), CONTENT)


class WriteCleanupTest(LocalCredsCase):
    def test_temp_file_is_removed_on_base_exception(self):
        self.put(self.target, CONTENT)
        with mock.patch("os.replace", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                cl._write_bytes(self.target, b"{}")
        self.assertEqual(sorted(p.name for p in self.target.parent.glob(cl.FILE_NAME + ".*")), [])
        self.assertEqual(self.target.read_text(), CONTENT)

    def test_temp_names_match_the_gitignore_pattern(self):
        seen = []
        real = os.replace
        with mock.patch("os.replace", side_effect=lambda a, b: (seen.append(a), real(a, b))[1]):
            cl._write_bytes(self.target, b"{}")
        import fnmatch
        self.assertTrue(fnmatch.fnmatch(os.path.basename(seen[0]), cl.FILE_NAME + ".*"))


class HostileInputTest(LocalCredsCase):
    def test_nan_and_infinity_are_invalid_with_a_position(self):
        for token in ("NaN", "Infinity", "-Infinity", "1e999"):
            self.put(self.target, '{\n  "a": "NaN",\n  "b": %s\n}' % token)
            state = cl.show(self.root)
            self.assertFalse(state["valid"], token)
            self.assertEqual((state["error"]["line"], state["error"]["column"]), (3, 8), token)

    def test_deep_nesting_is_invalid_not_a_crash(self):
        self.put(self.target, "[" * 100000)
        self.assertFalse(cl.show(self.root)["valid"])
        self.put(self.target, '{"a":' * 5000 + "1" + "}" * 5000)
        self.assertFalse(cl.show(self.root)["valid"])

    def test_lone_surrogate_is_invalid_and_never_echoed(self):
        self.put(self.target, '{"a": "\\ud800%s"}' % PLANTED)
        state = cl.show(self.root)
        self.assertFalse(state["valid"])
        self.assertNotIn(PLANTED, json.dumps(state))

    def test_patch_turns_encoding_and_range_failures_into_clean_errors(self):
        self.put(self.target, CONTENT)
        digest = cl.show(self.root)["hash"]
        before = self.target.read_bytes()
        for value in ("\ud800", float("nan")):
            with self.assertRaises(UsageError) as ctx:
                cl.apply_patch(
                    self.root, [{"op": "set", "pointer": "/x", "value": value}], digest
                )
            self.assertNotIn(PLANTED, str(ctx.exception))
        nested = []
        for _ in range(5000):
            nested = [nested]
        with self.assertRaises(UsageError):
            cl.apply_patch(self.root, [{"op": "set", "pointer": "/x", "value": nested}], digest)
        self.assertEqual(self.target.read_bytes(), before)

    def test_cli_patch_with_deep_stdin_is_a_usage_error(self):
        self.put(self.target, CONTENT)
        digest = cl.show(self.root)["hash"]
        code, _out, _err = self.run_cli(
            "cred", "local", "patch", str(self.root), "--expect-hash", digest, "--json",
            input_text="[" * 100000,
        )
        self.assertEqual(code, 2)


class DoctorCredentialsTest(LocalCredsCase):
    def test_busy_lock_is_a_warning_not_a_crash(self):
        self.put(self.user_data, CONTENT)
        with mock.patch.object(cl, "relocate", side_effect=ConflictError("busy")):
            findings, actions, report = doctor.check_credentials_local(self.root)
        self.assertIsNone(report)
        self.assertEqual(findings[0]["level"], "warn")

    @requires_posix_modes
    def test_loose_mode_warns_with_a_chmod_hint(self):
        self.put(self.target, CONTENT, mode=0o644)
        findings, _actions, _report = doctor.check_credentials_local(self.root)
        warns = [f for f in findings if f["level"] == "warn" and f["category"] != "plaintext-secret"]
        self.assertEqual(len(warns), 1)
        self.assertIn("chmod 600", warns[0]["hint"])

    def test_owner_only_mode_is_quiet(self):
        self.put(self.target, CONTENT, mode=0o600)
        findings, _a, _r = doctor.check_credentials_local(self.root)
        self.assertEqual(
            [f for f in findings if f["level"] == "warn" and f["category"] != "plaintext-secret"], []
        )




class ReviewHardeningTest(LocalCredsCase):
    """Second review round: ignore-before-move, symlinks, monorepo worktrees, redaction, init."""

    def git_repo(self):
        _git(self.root, "init", "-q")
        _git(self.root, "add", "-A")
        _git(self.root, "commit", "-q", "--allow-empty", "-m", "i")

    def ignored(self, path):
        return subprocess.run(
            ["git", "-C", str(self.root), "check-ignore", "-q", "--no-index", str(path)]
        ).returncode == 0

    def test_relocate_makes_the_target_ignored_before_moving_even_without_the_gitignore_line(self):
        self.git_repo()
        gi = self.root / ".gitignore"
        gi.write_bytes((gi.read_text().replace(".dev-team-agents/credentials.local.json", "#gone")).encode("utf-8"))
        # bind already wrote the machine-local exclude block when it created the starter file.
        exclude = self.root / ".git" / "info" / "exclude"
        if exclude.exists():
            exclude.write_text("")
        self.assertFalse(self.ignored(self.target))
        self.put(self.user_data, CONTENT)
        cl.relocate(self.root)
        self.assertEqual(self.target.read_text(), CONTENT)
        self.assertTrue(self.ignored(self.target))
        self.assertTrue(self.ignored(str(self.target) + ".abc.tmp"))

    def test_relocate_refuses_when_the_target_would_stay_tracked_by_a_negation(self):
        self.git_repo()
        gi = self.root / ".gitignore"
        gi.write_bytes((gi.read_text() + "\n!.dev-team-agents/credentials.local.json\n").encode("utf-8"))
        self.put(self.user_data, CONTENT)
        with self.assertRaises(EnvError):
            cl.relocate(self.root)
        self.assertEqual(self.user_data.read_text(), CONTENT)
        self.assertFalse(self.target.exists())

    def test_a_symlinked_legacy_copy_is_reported_never_followed(self):
        victim = Path(tempfile.mkdtemp(prefix="cl-victim-")) / "config.json"
        self.addCleanup(__import__("shutil").rmtree, str(victim.parent), True)
        victim.write_bytes(("victim").encode("utf-8"))
        os.chmod(str(victim), 0o644)
        self.user_data.parent.mkdir(parents=True, exist_ok=True)
        os.symlink(str(victim), str(self.user_data))
        report = cl.relocate(self.root)
        self.assertEqual([c["reason"] for c in report["conflicts"]], ["symlink"])
        self.assertFalse(self.target.exists())
        self.assertTrue(self.user_data.is_symlink())
        self.assertMode(victim, 0o644)

    def test_a_symlinked_dev_team_agents_dir_is_refused(self):
        outside = Path(tempfile.mkdtemp(prefix="cl-out-"))
        self.addCleanup(__import__("shutil").rmtree, str(outside), True)
        alias = self.root / "alias"
        os.symlink(str(outside), str(alias))
        (alias / ".dev-team-agents").mkdir()
        with mock.patch.object(cl, "main_root", return_value=self.root), mock.patch.object(
            cl, "file_path", return_value=alias / ".dev-team-agents" / cl.FILE_NAME
        ):
            with self.assertRaises(EnvError):
                cl.init(self.root)
        self.assertFalse((outside / ".dev-team-agents" / cl.FILE_NAME).exists())

    def test_init_never_overwrites_a_file_that_appears_meanwhile(self):
        real_link = os.link

        def racing(src, dst, **kwargs):
            if str(dst) == str(self.target):
                self.put(self.target, "hand edit")
            return real_link(src, dst, **kwargs)

        with mock.patch("os.link", side_effect=racing):
            with self.assertRaises(ConflictError) as caught:
                cl.init(self.root)
        self.assertEqual(caught.exception.details["reason"], "exists")
        self.assertEqual(self.target.read_text(), "hand edit")

    def test_conflicts_carry_a_reason_the_app_matches_on(self):
        self.put(self.target, CONTENT)
        with self.assertRaises(ConflictError) as caught:
            cl.init(self.root)
        self.assertEqual(caught.exception.details["reason"], "exists")
        with self.assertRaises(ConflictError) as caught:
            cl.apply_patch(self.root, [{"op": "unset", "pointer": "/x"}], "0" * 64)
        self.assertEqual(caught.exception.details["reason"], "hash-conflict")

    def test_store_copy_is_ignored_unless_the_registry_binds_this_project_here(self):
        self.put(self.store_copy, CONTENT)
        with mock.patch.object(cl.registry, "get", return_value={"path": "/somewhere/else"}):
            self.assertNotIn(self.store_copy, cl.legacy_paths(self.root, self.pid))
        self.assertIn(self.store_copy, cl.legacy_paths(self.root, self.pid))

    def test_the_human_summary_counts_hidden_and_marked_secrets(self):
        self.put(self.target, json.dumps({"a": {"conn": PLANTED, "password": PLANTED, "$secrets": ["conn"]}}))
        code, out, _ = self.run_cli("cred", "local", "show", "--path", str(self.root))
        self.assertEqual(code, 0)
        self.assertIn("2 hidden (1 marked in $secrets)", out)
        self.assertNotIn(PLANTED, out)


class MonorepoWorktreeTest(StoreTestCase):
    def test_a_subproject_opened_from_a_worktree_keeps_its_offset(self):
        self.install_version("3.0.0", activate=True)
        mono = self.new_project()
        sub = mono / "apps" / "x"
        sub.mkdir(parents=True)
        _git(mono, "init", "-q")
        (sub / "keep").write_bytes(("k").encode("utf-8"))
        _git(mono, "add", "-A")
        _git(mono, "commit", "-q", "-m", "i")
        wt = Path(tempfile.mkdtemp(prefix="cl-mono-")) / "wt"
        self.addCleanup(__import__("shutil").rmtree, str(wt.parent), True)
        _git(mono, "worktree", "add", "-q", str(wt), "-b", "side")
        expected = (mono / "apps" / "x" / ".dev-team-agents" / cl.FILE_NAME).resolve()
        self.assertEqual(cl.file_path(wt / "apps" / "x").resolve(), expected)
        self.assertEqual(cl.file_path(sub).resolve(), expected)

    def test_inherited_git_dir_does_not_redirect_the_resolution(self):
        self.install_version("3.0.0", activate=True)
        root = self.new_project()
        other = Path(tempfile.mkdtemp(prefix="cl-other-"))
        self.addCleanup(__import__("shutil").rmtree, str(other), True)
        _git(other, "init", "-q")
        with mock.patch.dict(os.environ, {"GIT_DIR": str(other / ".git")}):
            self.assertEqual(cl.file_path(root), root / ".dev-team-agents" / cl.FILE_NAME)

if __name__ == "__main__":
    unittest.main()


class InstallScriptTest(unittest.TestCase):
    """`install.sh` downloads its payload, so its credentials handling is pinned by structure."""

    def setUp(self):
        self.text = (REPO_ROOT / "scripts" / "install.sh").read_text(encoding="utf-8")

    def test_the_swap_carries_the_root_file_into_the_staged_tree_before_moving_the_old_one(self):
        carry = self.text.index('cp -p "$INSTALL_DIR/credentials.local.json" "$NEW_DIR/credentials.local.json"')
        aside = self.text.index('OLD_DIR="$INSTALL_DIR.old.$$"')
        self.assertLess(carry, aside)

    def test_the_relocation_runs_only_after_the_gitignore_lines_cover_the_target(self):
        ignore = self.text.index('_add_gitignore ".dev-team-agents/credentials.local.json"')
        move = self.text.index('mv "$_CRED_OLD" "$_CRED_NEW"')
        self.assertLess(ignore, move)

    def test_install_never_writes_a_template_and_never_follows_a_symlink(self):
        self.assertNotIn("work_feedback_interval_minutes", self.text)
        self.assertIn('[ ! -L "$_CRED_OLD" ]', self.text)
        self.assertIn('[ ! -L "$_CRED_NEW" ]', self.text)


class EnsureTest(LocalCredsCase):
    """ADR-0077: the starter file is created when absent, after relocation, never over anything."""

    def test_creates_when_absent_owner_only(self):
        self.target.unlink(missing_ok=True)
        report = cl.ensure(self.root)
        self.assertTrue(report["created"])
        self.assertIsNone(report["skipped"])
        self.assertIsNone(report["error"])
        self.assertEqual(self.target.read_bytes(), cl.TEMPLATE_FILE.read_bytes())
        self.assertMode(self.target, 0o600)

    def test_leaves_an_existing_file_byte_identical(self):
        self.put(self.target, CONTENT)
        report = cl.ensure(self.root)
        self.assertFalse(report["created"])
        self.assertEqual(report["skipped"], "exists")
        self.assertEqual(self.target.read_text(), CONTENT)

    def test_leaves_a_symlink_alone(self):
        self.target.unlink(missing_ok=True)
        elsewhere = self.root / "elsewhere.json"
        elsewhere.write_text(CONTENT)
        try:
            os.symlink(str(elsewhere), str(self.target))
        except (OSError, NotImplementedError):
            self.skipTest("symlinks unavailable")
        report = cl.ensure(self.root)
        self.assertFalse(report["created"])
        self.assertTrue(os.path.islink(str(self.target)))
        self.assertEqual(elsewhere.read_text(), CONTENT)

    def test_refuses_when_the_path_cannot_be_ignored(self):
        self.target.unlink(missing_ok=True)
        with mock.patch.object(cl, "ensure_ignored", return_value=False):
            report = cl.ensure(self.root)
        self.assertFalse(report["created"])
        self.assertEqual(report["skipped"], "not-ignored")
        self.assertFalse(self.target.exists())

    def test_never_raises(self):
        self.target.unlink(missing_ok=True)
        with mock.patch.object(cl, "_write_bytes", side_effect=EnvError("disk full")):
            report = cl.ensure(self.root)
        self.assertFalse(report["created"])
        self.assertIn("disk full", report["error"])

    def test_a_legacy_copy_is_relocated_and_no_blank_is_written_over_it(self):
        self.target.unlink(missing_ok=True)
        self.put(self.user_data, CONTENT)
        report = bind._relocate_and_ensure(self.root, self.pid)
        self.assertEqual(self.target.read_text(), CONTENT)
        self.assertFalse(report["created"])
        self.assertEqual(report["skipped"], "exists")

    def test_a_never_filled_old_template_is_quarantined_not_reported_as_a_conflict(self):
        self.assertTrue(cl.ensure(self.root)["created"])
        old = json.loads(cl.LEGACY_BLANKS_FILE.read_text())["templates"][-1]
        self.put(self.user_data, json.dumps(old, indent=2))
        report = bind._relocate_and_ensure(self.root, self.pid)
        self.assertEqual([q["reason"] for q in report["quarantined"]], ["blank-legacy"])
        self.assertEqual(report["conflicts"], [])
        self.assertEqual(self.target.read_bytes(), cl.TEMPLATE_FILE.read_bytes())

    def test_a_never_filled_old_template_with_no_root_file_gets_the_current_starter(self):
        self.target.unlink(missing_ok=True)
        old = json.loads(cl.LEGACY_BLANKS_FILE.read_text())["templates"][-1]
        self.put(self.user_data, json.dumps(old, indent=2))
        report = bind._relocate_and_ensure(self.root, self.pid)
        self.assertEqual([q["reason"] for q in report["quarantined"]], ["blank-legacy"])
        self.assertEqual(report["moved"], [])
        self.assertTrue(report["created"])
        self.assertEqual(self.target.read_bytes(), cl.TEMPLATE_FILE.read_bytes())

    def test_skips_a_path_git_still_tracks(self):
        self.target.unlink(missing_ok=True)
        with mock.patch.object(cl, "tracked_state", return_value="tracked"):
            report = cl.ensure(self.root)
        self.assertEqual(report["skipped"], "tracked")
        self.assertFalse(self.target.exists())

    def test_fails_closed_when_git_cannot_answer(self):
        self.target.unlink(missing_ok=True)
        with mock.patch.object(cl, "tracked_state", return_value="unknown"):
            report = cl.ensure(self.root)
        self.assertEqual(report["skipped"], "ignore-unknown")
        self.assertFalse(self.target.exists())

    def test_fails_closed_when_git_is_missing_inside_a_repository(self):
        self.target.unlink(missing_ok=True)
        (self.root / ".git").mkdir(exist_ok=True)
        with mock.patch.object(cl, "tracked_state", return_value="not-a-repo"), \
                mock.patch.object(cl.shutil, "which", return_value=None):
            report = cl.ensure(self.root)
        self.assertEqual(report["skipped"], "ignore-unknown")
        self.assertFalse(self.target.exists())

    def test_fails_closed_when_git_refuses_the_repository(self):
        self.target.unlink(missing_ok=True)
        (self.root / ".git").mkdir(exist_ok=True)
        with mock.patch.object(cl, "tracked_state", return_value="not-a-repo"), \
                mock.patch.object(cl.shutil, "which", return_value="/usr/bin/git"):
            report = cl.ensure(self.root)
        self.assertEqual(report["skipped"], "ignore-unknown")
        self.assertFalse(self.target.exists())

    def test_sync_writes_no_starter_while_a_failed_relocation_left_a_legacy_copy(self):
        self.target.unlink(missing_ok=True)
        self.put(self.user_data, CONTENT)
        with mock.patch.object(cl, "relocate_safely", return_value={
                "path": str(self.target), "changed": False, "moved": [], "quarantined": [],
                "conflicts": [], "error": "keeps changing"}):
            report = bind._relocate_and_ensure(self.root, self.pid)
        self.assertEqual(report["skipped"], "legacy-present")
        self.assertFalse(self.target.exists())

    def test_sync_writes_no_starter_beside_a_relocation_conflict(self):
        self.target.unlink(missing_ok=True)
        conflict = {"legacy": "x", "root": str(self.target), "reason": "symlink"}
        with mock.patch.object(cl, "relocate_safely", return_value={
                "path": str(self.target), "changed": False, "moved": [], "quarantined": [],
                "conflicts": [conflict]}):
            report = bind._relocate_and_ensure(self.root, self.pid)
        self.assertEqual(report["skipped"], "legacy-present")
        self.assertFalse(self.target.exists())


@requires_bash()
class EnsureWiredEveryProviderTest(StoreTestCase):
    def _each(self):
        for provider in providers.ALL_PROVIDERS:
            missing = _missing_tools(provider)
            if missing:
                self.skipTest("{} needs {}".format(provider, ", ".join(missing)))
            yield provider

    def setUp(self):
        super().setUp()
        versions.install_from_tree(REPO_ROOT, version="9.9.9", force=True, make_current=True)
        self._home = os.environ.get("HOME")
        fake_home = self.tmp / "fake-home"
        fake_home.mkdir()
        os.environ["HOME"] = str(fake_home)
        self.addCleanup(lambda: os.environ.__setitem__("HOME", self._home) if self._home else os.environ.pop("HOME", None))

    def test_bind_sync_and_doctor_create_the_file_for_every_provider(self):
        for provider in self._each():
            with self.subTest(provider=provider):
                root = self.new_project("cred-" + provider)
                target = cl.file_path(root)
                result = bind.bind(root, provider_names=[provider])
                self.assertTrue(result["credentials_local"]["created"])
                self.assertEqual(target.read_bytes(), cl.TEMPLATE_FILE.read_bytes())

                target.unlink()
                synced = bind.sync_project(result["project_id"])
                self.assertTrue(synced["credentials_local"]["created"])

                target.unlink()
                findings, actions, _ = doctor.check_credentials_local(root)
                self.assertTrue(target.is_file())
                self.assertIn({"action": "credentials_created", "path": str(target)}, actions)
                self.assertTrue(any("created from the template" in f["message"] for f in findings))

                target.write_text(CONTENT)
                again = bind.sync_project(result["project_id"])
                self.assertFalse(again["credentials_local"]["created"])
                self.assertEqual(target.read_text(), CONTENT)
