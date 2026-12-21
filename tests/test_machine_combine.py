"""Copying the projects of another machine record set into this one."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import unittest
from unittest import mock

from devteam_support import StoreTestCase

from devteam import compat, doctor, jsonio, lock, machine, paths, project, registry
from devteam.errors import ConflictError, EnvError, UsageError

SOURCE = "11111111-2222-3333-4444-555555555555"
ONLY_THERE = "aaaaaaaa-0000-4000-8000-000000000001"
ON_BOTH = "aaaaaaaa-0000-4000-8000-000000000002"
THIRD = "aaaaaaaa-0000-4000-8000-000000000003"


class CombineTestCase(StoreTestCase):
    def setUp(self):
        super().setUp()
        self.current = paths.machine_id()
        jsonio.ensure_dir(paths.machine_dir())
        self.source = paths.machines_dir() / SOURCE
        jsonio.ensure_dir(self.source)

    def entry(self, name, project_id=ONLY_THERE):
        root = (self.tmp / name).resolve()
        root.mkdir(exist_ok=True)
        if project_id is not None and not project.project_file(root).exists():
            project.ensure(root, project_id=project_id)
        return {"path": str(root), "providers": ["claude"], "mode": "link", "pin": None}

    def add(self, machine_id, project_id, entry=None, files=None):
        subtree = paths.machines_dir() / machine_id
        if entry is not None:
            data = jsonio.read_json(subtree / "registry.json", default=None) or {"schema": 1, "projects": {}}
            data["projects"][project_id] = entry
            jsonio.write_json_atomic(subtree / "registry.json", data)
        for relative, text in (files or {}).items():
            target = subtree / "projects" / project_id / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text, encoding="utf-8")

    def snapshot(self, root):
        seen = {}
        for base, dirs, files in os.walk(str(root)):
            for name in dirs:
                seen[os.path.relpath(os.path.join(base, name), str(root))] = "dir"
            for name in files:
                path = os.path.join(base, name)
                with open(path, "rb") as handle:
                    seen[os.path.relpath(path, str(root))] = hashlib.sha256(handle.read()).hexdigest()
        return seen


class CopyTest(CombineTestCase):
    def test_apply_copies_the_entry_and_the_folder(self):
        entry = self.entry("alpha")
        self.add(SOURCE, ONLY_THERE, entry, {"state.json": "{}", "task-board/one.json": "[]"})
        before = self.snapshot(self.source)

        result = machine.merge(SOURCE, apply=True)

        self.assertTrue(result["applied"])
        self.assertTrue(result["changed"])
        self.assertEqual(result["entries"], [{"project_id": ONLY_THERE, "path": entry["path"]}])
        self.assertEqual(result["folders"], [ONLY_THERE])
        self.assertEqual(result["conflicts"], [])
        self.assertEqual(registry.get(ONLY_THERE), entry)
        copied = paths.machine_project_dir(ONLY_THERE)
        self.assertEqual((copied / "task-board" / "one.json").read_text(encoding="utf-8"), "[]")
        self.assertEqual(self.snapshot(self.source), before)
        self.assertEqual(sorted(os.listdir(str(paths.machine_projects_dir()))), [ONLY_THERE])

    def test_entries_already_here_are_kept_beside_the_copied_ones(self):
        mine = self.entry("mine", ON_BOTH)
        self.add(self.current, ON_BOTH, mine)
        self.add(SOURCE, ONLY_THERE, self.entry("alpha"))

        machine.merge(SOURCE, apply=True)

        self.assertEqual(sorted(registry.entries()), sorted([ON_BOTH, ONLY_THERE]))
        self.assertEqual(registry.get(ON_BOTH), mine)

    def test_a_folder_with_no_registry_entry_is_copied(self):
        self.add(SOURCE, ONLY_THERE, files={"state.json": "{}"})

        result = machine.merge(SOURCE, apply=True)

        self.assertEqual(result["entries"], [])
        self.assertEqual(result["folders"], [ONLY_THERE])
        self.assertFalse(paths.registry_file().exists())

    def test_credentials_qa_sessions_and_the_audit_log_are_not_copied(self):
        self.add(SOURCE, ONLY_THERE, self.entry("alpha"), {
            "state.json": "{}",
            "audit.log": "line\n",
            "credentials.local.json": "{}",
            "credentials.local.json.bak": "{}",
            "qa-sessions/admin.json": "{}",
            "nested/Audit.log": "line\n",
            "nested/Credentials.local.json": "{}",
            "nested/qa-sessions/user.json": "{}",
            "nested/kept.json": "{}",
        })
        before = self.snapshot(self.source)

        result = machine.merge(SOURCE, apply=True)

        self.assertEqual(result["folders"], [ONLY_THERE])
        self.assertEqual(
            sorted(self.snapshot(paths.machine_project_dir(ONLY_THERE))),
            sorted(["state.json", "nested", os.path.join("nested", "kept.json")]),
        )
        self.assertEqual(self.snapshot(self.source), before)

    def test_lock_files_are_not_copied(self):
        self.add(SOURCE, ONLY_THERE, self.entry("alpha"), {"state.json": "{}", "held.lock": "1"})

        machine.merge(SOURCE, apply=True)

        self.assertEqual(os.listdir(str(paths.machine_project_dir(ONLY_THERE))), ["state.json"])

    @unittest.skipUnless(os.name == "posix", "needs an unprivileged symlink")
    def test_links_in_the_source_are_not_followed(self):
        outside = self.tmp / "outside.txt"
        outside.write_text("private", encoding="utf-8")
        self.add(SOURCE, ONLY_THERE, self.entry("alpha"), {"state.json": "{}"})
        os.symlink(str(outside), str(self.source / "projects" / ONLY_THERE / "link.txt"))
        os.symlink(str(self.tmp), str(self.source / "projects" / ON_BOTH))

        result = machine.merge(SOURCE, apply=True)

        self.assertEqual(result["folders"], [ONLY_THERE])
        self.assertEqual(os.listdir(str(paths.machine_project_dir(ONLY_THERE))), ["state.json"])

    def test_a_failed_copy_leaves_no_partial_folder_and_no_entry(self):
        self.add(SOURCE, ONLY_THERE, self.entry("alpha"), {"state.json": "{}"})

        with mock.patch("shutil.copytree", side_effect=OSError("disk full")):
            result = machine.merge(SOURCE, apply=True)

        self.assertFalse(result["changed"])
        self.assertEqual(result["entries"], [])
        self.assertEqual(result["folders"], [])
        self.assertEqual([c["kind"] for c in result["conflicts"]], ["folder", "registry"])
        self.assertIn("disk full", result["conflicts"][0]["reason"])
        self.assertIsNone(registry.get(ONLY_THERE))
        self.assertEqual(os.listdir(str(paths.machine_projects_dir())), [])

    def test_a_failed_copy_does_not_stop_the_other_projects(self):
        self.add(SOURCE, ONLY_THERE, self.entry("alpha"), {"state.json": "{}"})
        self.add(SOURCE, ON_BOTH, self.entry("beta", ON_BOTH), {"state.json": "{}"})
        self.add(SOURCE, THIRD, self.entry("gamma", THIRD))
        real = shutil.copytree

        def failing(source, target, **kwargs):
            if os.path.basename(source) == ONLY_THERE:
                raise OSError("disk full")
            return real(source, target, **kwargs)

        with mock.patch("shutil.copytree", failing):
            result = machine.merge(SOURCE, apply=True)

        self.assertTrue(result["changed"])
        self.assertEqual(result["folders"], [ON_BOTH])
        self.assertEqual([e["project_id"] for e in result["entries"]], [ON_BOTH, THIRD])
        self.assertEqual(sorted(registry.entries()), [ON_BOTH, THIRD])
        self.assertEqual(
            [(c["project_id"], c["kind"]) for c in result["conflicts"]],
            [(ONLY_THERE, "folder"), (ONLY_THERE, "registry")],
        )


class ConflictTest(CombineTestCase):
    def test_a_project_on_both_sides_is_reported_and_nothing_is_overwritten(self):
        self.add(self.current, ON_BOTH, self.entry("mine"), {"state.json": "mine"})
        self.add(SOURCE, ON_BOTH, self.entry("theirs"), {"state.json": "theirs", "extra.json": "{}"})
        before = self.snapshot(paths.machine_dir())

        result = machine.merge(SOURCE, apply=True)

        self.assertFalse(result["changed"])
        self.assertEqual(
            [(c["project_id"], c["kind"]) for c in result["conflicts"]],
            [(ON_BOTH, "registry"), (ON_BOTH, "folder")],
        )
        after = self.snapshot(paths.machine_dir())
        after = {k: v for k, v in after.items() if not k.startswith("locks")}
        self.assertEqual(after, before)

    def test_a_folder_already_here_is_skipped_while_its_entry_is_copied(self):
        entry = self.entry("alpha")
        self.add(self.current, ONLY_THERE, files={"state.json": "mine"})
        self.add(SOURCE, ONLY_THERE, entry, {"state.json": "theirs"})

        result = machine.merge(SOURCE, apply=True)

        self.assertEqual(registry.get(ONLY_THERE), entry)
        self.assertEqual(result["folders"], [])
        self.assertEqual([c["kind"] for c in result["conflicts"]], ["folder"])
        kept = paths.machine_project_dir(ONLY_THERE) / "state.json"
        self.assertEqual(kept.read_text(encoding="utf-8"), "mine")

    def test_a_path_registered_here_under_another_id_is_not_registered_twice(self):
        self.add(self.current, ON_BOTH, self.entry("same", ON_BOTH))
        self.add(SOURCE, ONLY_THERE, self.entry("same", ON_BOTH), {"state.json": "{}"})

        result = machine.merge(SOURCE, apply=True)

        self.assertIsNone(registry.get(ONLY_THERE))
        self.assertFalse(paths.machine_project_dir(ONLY_THERE).exists())
        self.assertEqual([c["kind"] for c in result["conflicts"]], ["registry", "folder"])
        self.assertIn(ON_BOTH, result["conflicts"][0]["reason"])

    def test_the_folder_of_an_entry_registered_here_at_the_same_path_is_copied(self):
        self.add(self.current, ON_BOTH, self.entry("same", ON_BOTH))
        self.add(SOURCE, ON_BOTH, self.entry("same", ON_BOTH), {"state.json": "{}"})

        result = machine.merge(SOURCE, apply=True)

        self.assertEqual(result["folders"], [ON_BOTH])
        self.assertEqual([c["kind"] for c in result["conflicts"]], ["registry"])

    def test_an_entry_without_a_path_is_reported(self):
        self.add(SOURCE, ONLY_THERE, {"mode": "link"})

        result = machine.merge(SOURCE, apply=True)

        self.assertEqual(result["entries"], [])
        self.assertEqual([c["kind"] for c in result["conflicts"]], ["registry"])


class UntrustedRecordTest(CombineTestCase):
    def assert_refused(self, entry, reason):
        self.add(SOURCE, ONLY_THERE, entry, {"state.json": "{}"})
        for apply in (False, True):
            with self.subTest(apply=apply):
                result = machine.merge(SOURCE, apply=apply)
                self.assertFalse(result["changed"])
                self.assertEqual(result["entries"], [])
                self.assertEqual(result["folders"], [])
                self.assertEqual([c["kind"] for c in result["conflicts"]], ["registry", "folder"])
                self.assertIn(reason, result["conflicts"][0]["reason"])
                self.assertIsNone(registry.get(ONLY_THERE))
                self.assertFalse(paths.machine_project_dir(ONLY_THERE).exists())

    def test_an_unrelated_folder_with_no_project_json(self):
        self.assert_refused(self.entry("unrelated", None), "has no .dev-team-agents/project.json")

    def test_a_folder_whose_project_json_holds_another_id(self):
        self.assert_refused(self.entry("other", THIRD), "belongs to project " + THIRD)

    def test_a_folder_whose_project_json_cannot_be_read(self):
        entry = self.entry("broken", None)
        target = project.project_file(entry["path"])
        target.parent.mkdir()
        target.write_text("{not json", encoding="utf-8")
        self.assert_refused(entry, "cannot be read")

    def test_a_missing_path(self):
        entry = dict(self.entry("alpha"), path=str(self.tmp / "gone"))
        self.assert_refused(entry, "does not exist on this machine")

    def test_a_relative_path(self):
        self.assert_refused(dict(self.entry("alpha"), path="."), "does not exist on this machine")

    def test_an_unknown_mode(self):
        for mode in ("auto", "", None, ["link"]):
            with self.subTest(mode=mode):
                self.assert_refused(dict(self.entry("alpha"), mode=mode), "unknown bind mode")

    def test_a_key_that_is_not_a_project_id(self):
        for key in ("../../escape", "laptop", ONLY_THERE.upper(), ONLY_THERE + "\n"):
            with self.subTest(key=key):
                jsonio.write_json_atomic(
                    self.source / "registry.json", {"schema": 1, "projects": {key: self.entry("alpha")}}
                )
                result = machine.merge(SOURCE, apply=True)
                self.assertFalse(result["changed"])
                self.assertEqual(
                    result["conflicts"],
                    [{"project_id": key, "kind": "registry", "reason": "the key is not a project id"}],
                )
                self.assertNotIn(key, registry.entries())

    def test_a_folder_name_that_is_not_a_project_id(self):
        for name in ("notes", ".incoming-abc123"):
            self.add(SOURCE, name, files={"state.json": "{}"})

        result = machine.merge(SOURCE, apply=True)

        self.assertFalse(result["changed"])
        self.assertEqual(result["folders"], [])
        self.assertEqual(
            sorted((c["project_id"], c["kind"]) for c in result["conflicts"]),
            [(".incoming-abc123", "folder"), ("notes", "folder")],
        )


@unittest.skipIf(shutil.which("git") is None, "needs git")
class WorktreeTest(CombineTestCase):
    def git(self, root, *args):
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        env.update({"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull})
        subprocess.run(
            ["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@example.invalid"] + list(args),
            env=env, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        )

    def repository(self, root):
        self.git(root, "init", "-q")
        self.git(root, "commit", "-q", "--allow-empty", "-m", "first")

    def test_only_the_worktrees_of_the_entry_are_copied(self):
        entry = self.entry("alpha")
        self.repository(entry["path"])
        base = self.tmp.resolve()
        own = str(base / "alpha-wt")
        self.git(entry["path"], "worktree", "add", "-q", "--detach", own)
        other = base / "other-repo"
        other.mkdir()
        self.repository(other)
        foreign = str(base / "other-wt")
        self.git(other, "worktree", "add", "-q", "--detach", foreign)
        gone = str(base / "gone-wt")
        self.add(SOURCE, ONLY_THERE, dict(
            entry,
            worktrees=[own, foreign, gone],
            worktree_versions={own: "3.0.0", foreign: "3.0.0", gone: "3.0.0"},
        ))

        result = machine.merge(SOURCE, apply=True)

        copied = registry.get(ONLY_THERE)
        self.assertEqual(copied["worktrees"], [own])
        self.assertEqual(copied["worktree_versions"], {own: "3.0.0"})
        self.assertEqual(
            result["conflicts"],
            [
                {"project_id": ONLY_THERE, "kind": "worktree",
                 "reason": "{} is not a worktree of {}".format(path, entry["path"])}
                for path in (foreign, gone)
            ],
        )


class EarlierIdentityTest(CombineTestCase):
    def test_a_recorded_earlier_identity_is_reported(self):
        jsonio.write_json_atomic(paths.machine_id_file(), {
            "id": self.current,
            "created_on": paths.machine_host(),
            "previous": [paths.replaced_entry(SOURCE, "old-host")],
        })
        for apply in (False, True):
            with self.subTest(apply=apply):
                result = machine.merge(SOURCE, apply=apply)
                self.assertIs(result["source_is_earlier_identity"], True)
                self.assertIn("is an earlier identity of this machine", machine.merge_human(result))

    def test_any_other_record_set_is_reported_as_not_one(self):
        result = machine.merge(SOURCE)

        self.assertIs(result["source_is_earlier_identity"], False)
        self.assertIn("is not a recorded earlier identity of this machine", machine.merge_human(result))


class DryRunTest(CombineTestCase):
    def test_the_default_writes_nothing(self):
        self.add(SOURCE, ONLY_THERE, self.entry("alpha"), {"state.json": "{}"})
        before = self.snapshot(self.home)

        result = machine.merge(SOURCE)

        self.assertFalse(result["applied"])
        self.assertFalse(result["changed"])
        self.assertEqual(result["folders"], [ONLY_THERE])
        self.assertEqual([e["project_id"] for e in result["entries"]], [ONLY_THERE])
        self.assertEqual(self.snapshot(self.home), before)
        self.assertIn("--apply", machine.merge_human(result))

    def test_a_dry_run_mints_no_machine_id(self):
        paths.machine_id_file().unlink()
        paths.reset_machine_id_cache()

        result = machine.merge(SOURCE)

        self.assertIsNone(result["machine_id"])
        self.assertFalse(paths.machine_id_file().exists())

    def test_a_dry_run_takes_no_lock(self):
        with mock.patch.object(lock, "store_lock", side_effect=AssertionError("locked")):
            machine.merge(SOURCE)


class LockTest(CombineTestCase):
    def assert_waits_then_refuses(self, name):
        self.add(SOURCE, ONLY_THERE, self.entry("alpha"), {"state.json": "{}"})
        real = lock.store_lock

        def short(lock_name, timeout=lock.DEFAULT_TIMEOUT):
            return real(lock_name, timeout=0.2)

        with real(name):
            with mock.patch.object(lock, "store_lock", short):
                with self.assertRaises(ConflictError):
                    machine.merge(SOURCE, apply=True)
        self.assertIsNone(registry.get(ONLY_THERE))
        self.assertFalse(paths.machine_project_dir(ONLY_THERE).exists())

    def test_it_waits_for_the_lock_adopt_takes(self):
        self.assert_waits_then_refuses("machine-adopt")

    def test_it_waits_for_the_registry_lock(self):
        self.assert_waits_then_refuses("registry")

    def test_both_locks_are_held_during_the_registry_write(self):
        self.add(SOURCE, ONLY_THERE, self.entry("alpha"))
        held = []
        real_save = registry.save

        def observing(data):
            held.append(sorted(os.listdir(str(paths.locks_dir()))))
            return real_save(data)

        with mock.patch.object(registry, "save", observing):
            machine.merge(SOURCE, apply=True)

        self.assertEqual(held, [["machine-adopt.lock", "registry.lock"]])


class RefusalTest(CombineTestCase):
    def test_an_unknown_id_is_an_environment_error(self):
        with self.assertRaises(EnvError):
            machine.merge("99999999-9999-4999-8999-999999999999", apply=True)

    def test_a_value_that_is_not_an_id_is_a_usage_error(self):
        for value in ("../somewhere", "laptop", ""):
            with self.subTest(value=value), self.assertRaises(UsageError):
                machine.merge(value)

    def test_this_machines_own_id_is_refused(self):
        for apply in (False, True):
            with self.subTest(apply=apply), self.assertRaises(UsageError):
                machine.merge(self.current, apply=apply)

    def test_an_invalid_source_registry_copies_nothing(self):
        self.add(SOURCE, ONLY_THERE, files={"state.json": "{}"})
        (self.source / "registry.json").write_text("{not json", encoding="utf-8")

        with self.assertRaises(EnvError):
            machine.merge(SOURCE, apply=True)

        self.assertFalse(paths.machine_project_dir(ONLY_THERE).exists())

    def test_a_newer_source_registry_schema_is_refused(self):
        jsonio.write_json_atomic(self.source / "registry.json", {"schema": registry.SCHEMA + 1, "projects": {}})

        with self.assertRaises(EnvError):
            machine.merge(SOURCE, apply=True)


class CommandLineTest(CombineTestCase):
    def test_json_dry_run_then_apply(self):
        self.add(SOURCE, ONLY_THERE, self.entry("alpha"), {"state.json": "{}"})
        keys = {
            "ok", "machine_id", "source_machine_id", "source_is_earlier_identity", "machine_dir", "source_dir",
            "applied", "changed", "entries", "folders", "conflicts", "problems",
        }

        code, out, err = self.run_cli("machine", "merge", SOURCE, "--json")
        self.assertEqual(code, 0, err)
        preview = json.loads(out)
        self.assertEqual(set(preview), keys)
        self.assertFalse(preview["applied"])
        self.assertIsNone(registry.get(ONLY_THERE))

        code, out, err = self.run_cli("machine", "merge", SOURCE, "--apply", "--json")
        self.assertEqual(code, 0, err)
        applied = json.loads(out)
        self.assertEqual(set(applied), keys)
        self.assertTrue(applied["changed"])
        self.assertIsNotNone(registry.get(ONLY_THERE))

    def test_a_copy_that_fails_exits_1(self):
        self.add(SOURCE, ONLY_THERE, self.entry("alpha"), {"state.json": "{}"})
        paths.machine_projects_dir().write_text("not a directory", encoding="utf-8")

        code, out, err = self.run_cli("machine", "merge", SOURCE, "--apply", "--json")
        self.assertEqual(code, 1, err)
        payload = json.loads(out)
        self.assertFalse(payload["ok"])
        self.assertFalse(payload["changed"])
        self.assertEqual([p["project_id"] for p in payload["problems"]], [ONLY_THERE])
        self.assertIsNone(registry.get(ONLY_THERE))

        code, out, err = self.run_cli("machine", "merge", SOURCE, "--apply")
        self.assertEqual(code, 1, err)
        self.assertIn("1 folder(s) could not be copied", out)
        self.assertIn("conflict, skipped: folder " + ONLY_THERE, out)
        self.assertNotIn("nothing to copy", out)

    def test_the_verb_is_classified_as_mutating(self):
        self.assertEqual(compat.classify(("machine", "merge")), "mutating")


class DoctorHintTest(CombineTestCase):
    def hint(self):
        found = [f for f in doctor.check_machine() if "subtrees" in f]
        self.assertEqual(len(found), 1)
        return json.dumps(found[0])

    def test_a_subtree_holding_projects_suggests_both_verbs(self):
        self.add(SOURCE, ONLY_THERE, self.entry("alpha"))

        hint = self.hint()

        self.assertIn("devteam machine adopt <id>", hint)
        self.assertIn("devteam machine merge <id>", hint)

    def test_a_subtree_without_projects_does_not_suggest_copying(self):
        # A session and none here, so there is a hint at all: an empty set gets none.
        (self.source / machine.SESSION_FILE).write_text("{}", encoding="utf-8")

        hint = self.hint()

        self.assertIn("devteam machine adopt <id>", hint)
        self.assertNotIn("devteam machine merge", hint)


if __name__ == "__main__":
    unittest.main()
