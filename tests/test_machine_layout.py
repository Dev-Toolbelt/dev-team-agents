"""M2.1: the portable / machine-local split of the data store (ADR-0013).

The split exists so that a store can be moved, restored or — later — synchronised.
These tests hold the line on the two properties that make that possible: a record
that names an absolute path never sits in the portable subtree, and a portable
subtree opened as a different machine still reads as the user's own work.
"""

from __future__ import annotations

import json
import os
import subprocess
import unittest
from pathlib import Path
from unittest import mock

from devteam_support import REPO_ROOT, StoreTestCase

from devteam import bind, doctor, headless, jsonio, machine, paths, project, providers, registry, store
from devteam.errors import EnvError

OTHER_MACHINE = "11111111-2222-3333-4444-555555555555"


class MachineIdentityTest(StoreTestCase):
    def test_the_id_is_created_once_and_reused(self):
        first = paths.machine_id()
        self.assertTrue(paths.machine_id_file().is_file())
        self.assertEqual(first, paths.machine_id())
        # The record is `{"id", "created_on"}`, not a bare UUID: the host that
        # created the id has to be on disk for a travelled store to be detected.
        record = json.loads(paths.machine_id_file().read_text(encoding="utf-8"))
        self.assertEqual(record["id"], first)
        self.assertEqual(record["created_on"], paths.machine_host())

    def test_an_existing_id_is_adopted_rather_than_replaced(self):
        jsonio.ensure_dir(paths.data_dir())
        paths.machine_id_file().write_text(OTHER_MACHINE + "\n", encoding="utf-8")
        paths._MACHINE_ID_CACHE.clear()
        with mock.patch.dict(os.environ, {"DEVTEAM_HOSTNAME": "this-host"}):
            result = paths.machine_id()
        # A bare-UUID record predates host tracking, so a `None` recorded host must
        # be read as "cannot be judged to have travelled" and adopted — a fixed
        # regression had it read as "host does not match" instead, which re-issued a
        # new id and orphaned every record the old one already named. Both halves
        # matter: the id survives unchanged, AND the record is rewritten to include
        # the current host so the *next* open has something to judge against.
        self.assertEqual(result, OTHER_MACHINE)
        record = json.loads(paths.machine_id_file().read_text(encoding="utf-8"))
        self.assertEqual(record["id"], OTHER_MACHINE)
        self.assertEqual(record["created_on"], "this-host")

    def test_a_recorded_id_from_a_different_host_is_reissued(self):
        with mock.patch.dict(os.environ, {"DEVTEAM_HOSTNAME": "laptop-a"}):
            first = paths.machine_id()
        paths.reset_machine_id_cache()
        with mock.patch.dict(os.environ, {"DEVTEAM_HOSTNAME": "laptop-b"}):
            second = paths.machine_id()
        # Unlike the bare-UUID case, a record naming a *different* host is exactly
        # the travelled-store signal the host check exists to catch.
        self.assertNotEqual(first, second)
        record = json.loads(paths.machine_id_file().read_text(encoding="utf-8"))
        self.assertEqual(record["id"], second)
        self.assertEqual(record["created_on"], "laptop-b")

    def test_an_uppercase_override_is_rejected(self):
        # The regex is anchored to lowercase; an uppercase UUID must not slip
        # through as "close enough" and silently pick a different machine subtree.
        # `OTHER_MACHINE` has no hex letters in it, so it round-trips through
        # `.upper()` unchanged — this needs a UUID that actually has a-f digits.
        lettered = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"
        with mock.patch.dict(os.environ, {paths.MACHINE_ID_ENV: lettered.upper()}):
            with self.assertRaises(EnvError):
                paths.machine_id()

    def test_a_file_that_is_not_a_uuid_is_reported_not_replaced(self):
        jsonio.ensure_dir(paths.data_dir())
        paths.machine_id_file().write_text("not-an-id\n", encoding="utf-8")
        paths._MACHINE_ID_CACHE.clear()
        with self.assertRaises(EnvError):
            paths.machine_id()
        self.assertEqual(
            paths.machine_id_file().read_text(encoding="utf-8"), "not-an-id\n"
        )

    def test_the_override_wins_and_must_be_a_uuid(self):
        with mock.patch.dict(os.environ, {paths.MACHINE_ID_ENV: OTHER_MACHINE}):
            self.assertEqual(paths.machine_id(), OTHER_MACHINE)
            self.assertIn(OTHER_MACHINE, str(paths.registry_file()))
        with mock.patch.dict(os.environ, {paths.MACHINE_ID_ENV: "laptop"}):
            with self.assertRaises(EnvError):
                paths.machine_id()

    def test_every_machine_local_resolver_agrees_on_the_subtree(self):
        machine = paths.machine_dir()
        for resolved in (
            paths.registry_file(),
            paths.machine_project_dir("pid"),
            paths.locks_dir(),
        ):
            self.assertEqual(Path(resolved).parts[: len(machine.parts)], machine.parts)


class RecordPlacementTest(StoreTestCase):
    def setUp(self):
        super().setUp()
        self.install_version("3.0.0", activate=True)
        self.root = self.new_project()
        self.pid = bind.bind(self.root, provider_names=["claude"])["project_id"]

    def test_the_absolute_path_records_live_in_the_machine_subtree(self):
        machine = paths.machine_dir()
        self.assertEqual(paths.registry_file().parent, machine)
        self.assertTrue(paths.registry_file().is_file())

        manifest = bind.manifest_file(self.pid)
        self.assertTrue(manifest.is_file())
        self.assertEqual(manifest.parent, paths.machine_project_dir(self.pid))

        # The two records the inventory found to carry absolute paths, and the only
        # two: whatever else a bind writes must be readable on another machine.
        #
        # Searched as the JSON-*encoded* form, not the raw path: a Windows path
        # contains backslashes, and `json.dump` escapes every one of them
        # (`C:\Users\...` becomes `C:\\Users\\...` in the file's actual bytes).
        # The raw, unescaped path is never a literal substring of valid JSON text
        # once it contains a backslash — true of any JSON file on any platform,
        # just invisible on POSIX, where a path has nothing to escape.
        needle = json.dumps(str(self.root.resolve()))[1:-1]
        self.assertIn(needle, paths.registry_file().read_text(encoding="utf-8"))
        self.assertIn(needle, manifest.read_text(encoding="utf-8"))

    def test_no_portable_record_names_an_absolute_path(self):
        portable = paths.projects_dir()
        offenders = []
        for path in list(portable.rglob("*")) + [paths.global_preferences_file()]:
            if not path.is_file():
                continue
            if str(self.root.resolve()) in path.read_text(encoding="utf-8", errors="replace"):
                offenders.append(str(path.relative_to(paths.data_dir())))
        self.assertEqual(offenders, [])

    def test_state_json_is_machine_local_and_the_pointer_names_it(self):
        state_dir = project.state_dir(self.root, self.pid)
        self.assertEqual(state_dir, paths.machine_project_dir(self.pid))
        self.assertTrue((state_dir / "state.json").is_file())
        self.assertFalse((paths.project_data_dir(self.pid) / "state.json").exists())

        pointer = (self.root / project.PROJECT_DIR / project.STATE_DIR_POINTER).read_text(
            encoding="utf-8"
        ).strip()
        self.assertEqual(pointer, str(state_dir))

    def test_a_second_machine_reads_the_same_store_without_its_records(self):
        with mock.patch.dict(os.environ, {paths.MACHINE_ID_ENV: OTHER_MACHINE}):
            self.assertEqual(registry.entries(), {})
            self.assertFalse(bind.manifest_file(self.pid).exists())
            self.assertFalse((project.state_dir(self.root, self.pid) / "state.json").exists())
            # ...while everything the user authored is exactly where it was.
            self.assertEqual(paths.project_data_dir(self.pid), paths.projects_dir() / self.pid)


class FreshMachineRestoreTest(StoreTestCase):
    """The documented restore flow: install the core, then import a portable archive."""

    def test_installing_the_core_does_not_make_the_store_look_populated(self):
        self.install_version("3.0.0", activate=True)
        # `store install` writes machine-id and the machine subtree. Counting those as
        # user records made `devteam import` refuse on exactly the fresh machine the
        # restore flow targets.
        self.assertTrue(paths.machine_id_file().is_file())
        self.assertEqual(store.portable_entries(), [])

    def test_a_portable_archive_restores_onto_a_freshly_installed_machine(self):
        self.install_version("3.0.0", activate=True)
        root = self.new_project()
        pid = bind.bind(root, provider_names=["claude"])["project_id"]
        summary = paths.project_data_dir(pid) / "session-summary.md"
        summary.parent.mkdir(parents=True, exist_ok=True)
        summary.write_text("## authored\n", encoding="utf-8")
        archive = self.tmp / "portable.tar.gz"
        store.export(archive)

        # A second machine that has only installed the core: no --force needed.
        for path in (paths.projects_dir(), paths.global_preferences_file()):
            if path.is_dir():
                __import__("shutil").rmtree(str(path))
            elif path.exists():
                path.unlink()
        self.assertEqual(store.portable_entries(), [])
        store.import_archive(archive)
        self.assertEqual(summary.read_text(encoding="utf-8"), "## authored\n")


class AdoptLayoutTest(StoreTestCase):
    """The one-time relocation for a store written before the split."""

    def _pre_split_store(self, project_id="aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"):
        data = paths.data_dir()
        jsonio.ensure_dir(data)
        jsonio.write_json_atomic(
            data / "registry.json",
            {"schema": 1, "projects": {project_id: {"path": "/somewhere/app", "mode": "link"}}},
        )
        legacy_project = paths.projects_dir() / project_id
        jsonio.ensure_dir(legacy_project)
        jsonio.write_json_atomic(legacy_project / "state.json", {"session_id": 9})
        jsonio.write_json_atomic(legacy_project / "bind-manifest.json", {"schema": 1})
        jsonio.write_json_atomic(legacy_project / "preferences.json", {"language": "es"})
        (legacy_project / "session-summary.md").write_text("## old\n", encoding="utf-8")
        (legacy_project / ".notifier-state").write_text("turns=1\n", encoding="utf-8")
        return project_id

    def test_it_relocates_only_the_machine_local_records(self):
        pid = self._pre_split_store()
        self.assertTrue(store.machine_layout_pending())

        result = store.adopt_machine_layout()
        self.assertEqual(
            result["moved"],
            [
                "registry.json",
                "projects/{}/.notifier-state".format(pid),
                "projects/{}/bind-manifest.json".format(pid),
                "projects/{}/state.json".format(pid),
            ],
        )
        self.assertFalse((paths.data_dir() / "registry.json").exists())
        self.assertIn(pid, registry.entries())
        machine_project = paths.machine_project_dir(pid)
        self.assertEqual(jsonio.read_json(machine_project / "state.json")["session_id"], 9)
        self.assertTrue((machine_project / ".notifier-state").is_file())

        portable = paths.project_data_dir(pid)
        self.assertEqual(jsonio.read_json(portable / "preferences.json")["language"], "es")
        self.assertTrue((portable / "session-summary.md").is_file())
        self.assertFalse((portable / "state.json").exists())

    def test_it_is_idempotent(self):
        self._pre_split_store()
        store.adopt_machine_layout()
        self.assertFalse(store.machine_layout_pending())
        again = store.adopt_machine_layout()
        self.assertEqual(again["moved"], [])

    def test_an_occupied_destination_is_never_overwritten(self):
        pid = self._pre_split_store()
        jsonio.write_json_atomic(
            paths.registry_file(), {"schema": 1, "projects": {"already": {"path": "/kept"}}}
        )
        result = store.adopt_machine_layout()
        self.assertEqual(
            [item["path"] for item in result["quarantined"]][0], "registry.json"
        )
        # The record that was already current stays current; the legacy one is kept
        # aside rather than deleted, because only the user can say which is right.
        self.assertIn("already", registry.entries())
        self.assertNotIn(pid, registry.entries())
        quarantined = Path(result["quarantined"][0]["to"])
        self.assertTrue(quarantined.is_file())

    def test_the_cli_relocates_before_a_command_reads_the_registry(self):
        pid = self._pre_split_store()
        code, out, err = self.run_cli("doctor", "--json")
        self.assertIn(code, (0, 1), err)
        payload = json.loads(out)
        self.assertTrue(payload["findings"])
        self.assertTrue(paths.registry_file().is_file())
        self.assertIn(pid, registry.entries())
        self.assertIn("machine-local record", err)

    def test_the_cli_reports_the_relocation_in_the_json_payload(self):
        self._pre_split_store()
        code, out, err = self.run_cli("doctor", "--json")
        self.assertIn(code, (0, 1), err)
        payload = json.loads(out)
        # ADR-0011 makes the desktop app a client of this CLI: a store mutation it
        # cannot see in the JSON document is a contract gap, so the relocation must
        # ride in the payload and not only on stderr.
        self.assertIn("store_relocation", payload)
        self.assertTrue(payload["store_relocation"]["moved"])
        # `_pre_split_store`'s registry entry names a path that was never a real
        # directory, so `_repoint_bound_projects` correctly skips it — `repointed`
        # is a real key in the payload either way, just empty for this fixture.
        self.assertIn("repointed", payload["store_relocation"])

    def test_it_repoints_a_real_bound_projects_pointers(self):
        """`_repoint_bound_projects` against a real, live project directory.

        The existing relocation tests use a fake `path` in the registry entry
        (`/somewhere/app`), which is never a real directory, so
        `_repoint_bound_projects` always skips it and the repair itself has no
        coverage. This builds a project that really was bound, then rolls its
        records back to the pre-split shape by hand.
        """
        self.install_version("3.0.0", activate=True)
        root = self.new_project()
        pid = bind.bind(root, provider_names=["claude"])["project_id"]

        # Move this project's machine-local state.json back to the flat, pre-split
        # location, and the registry back to the flat top-level path.
        state_payload = jsonio.read_json(paths.machine_project_dir(pid) / "state.json")
        legacy_project_dir = paths.projects_dir() / pid
        jsonio.write_json_atomic(legacy_project_dir / "state.json", state_payload)
        (paths.machine_project_dir(pid) / "state.json").unlink()

        registry_payload = jsonio.read_json(paths.registry_file())
        jsonio.write_json_atomic(paths.data_dir() / "registry.json", registry_payload)
        paths.registry_file().unlink()

        # And the state-dir pointer named the single directory a pre-split bind had.
        (root / project.PROJECT_DIR / project.STATE_DIR_POINTER).write_text(
            str(legacy_project_dir) + "\n", encoding="utf-8"
        )

        self.assertTrue(store.machine_layout_pending())
        result = store.adopt_machine_layout()

        entry = registry.get(pid)
        self.assertEqual(result["repointed"], [entry["path"]])
        state_pointer = (
            (root / project.PROJECT_DIR / project.STATE_DIR_POINTER)
            .read_text(encoding="utf-8")
            .strip()
        )
        memory_pointer = (
            (root / project.PROJECT_DIR / project.MEMORY_DIR_POINTER)
            .read_text(encoding="utf-8")
            .strip()
        )
        self.assertEqual(state_pointer, str(project.state_dir(root, pid)))
        self.assertEqual(memory_pointer, str(project.memory_dir(root, pid)))
        self.assertNotEqual(state_pointer, memory_pointer)
        # The machine-local state.json itself resolves correctly through the
        # repointed directory, not just the pointer file's text.
        self.assertEqual(
            jsonio.read_json(Path(state_pointer) / "state.json")["installed_version"],
            state_payload["installed_version"],
        )

    def test_a_stray_file_under_projects_is_skipped_not_raised_on(self):
        """A plain file at `data/projects/<something>` must not crash the scan.

        The relocation loop assumes every entry under `projects/` is a directory
        named after a project id; a stray file there (e.g. an editor swap file, a
        `.DS_Store`) must be skipped, not treated as a project to promote records
        out of.
        """
        pid = self._pre_split_store()
        stray = paths.projects_dir() / "not-a-project-id"
        stray.write_text("noise\n", encoding="utf-8")

        result = store.adopt_machine_layout()

        self.assertIn(pid, registry.entries())
        self.assertTrue(stray.is_file())
        self.assertEqual(stray.read_text(encoding="utf-8"), "noise\n")

    def test_a_per_project_destination_collision_is_quarantined_not_overwritten(self):
        """Mirrors `test_an_occupied_destination_is_never_overwritten`, one level
        deeper: a per-project record (not just the registry) can already exist at
        its machine-subtree destination, and must be quarantined rather than
        clobbered — only the user can say which of the two is current.
        """
        pid = self._pre_split_store()
        jsonio.write_json_atomic(
            paths.machine_project_dir(pid) / "bind-manifest.json",
            {"schema": 1, "already": "current"},
        )

        result = store.adopt_machine_layout()

        quarantined_paths = [item["path"] for item in result["quarantined"]]
        self.assertIn("projects/{}/bind-manifest.json".format(pid), quarantined_paths)
        self.assertEqual(
            jsonio.read_json(paths.machine_project_dir(pid) / "bind-manifest.json")["already"],
            "current",
        )
        # A collision on one record must not stop the others from promoting.
        self.assertEqual(
            jsonio.read_json(paths.machine_project_dir(pid) / "state.json")["session_id"], 9
        )
        self.assertIn(pid, registry.entries())


class NoMutationOnReadTest(StoreTestCase):
    """`devteam path` and `devteam doctor` are questions; they must create nothing."""

    def test_describe_creates_no_machine_identity_or_data_dir(self):
        self.assertFalse(paths.data_dir().exists())
        result = paths.describe()
        self.assertEqual(result["machine_id"], "<unassigned>")
        self.assertFalse(paths.machine_id_file().exists())
        self.assertFalse(paths.data_dir().exists())

    def test_doctor_on_an_uninstalled_store_creates_no_machine_identity(self):
        # REGRESSION: `doctor` used to mint the identity it was asked about, so a
        # second run diagnosed a store the first one had created. `check_machine()`
        # resolved read-only, but `check_registry()` reached `registry.entries()` ->
        # `registry_file()` -> `machine_dir()` -> `machine_id(create=True)`. Reads now
        # thread an explicitly read-only id, and no identity means no bound projects.
        from devteam import doctor as doctor_module

        doctor_module.run(project_root=None)
        self.assertFalse(paths.machine_id_file().exists(), "doctor minted a machine id")
        self.assertFalse(paths.data_dir().exists(), "doctor created the data store")


class DoctorMachineReportTest(StoreTestCase):
    OTHER = "99999999-8888-7777-6666-555555555555"
    PROJECT = "aaaaaaaa-0000-4000-8000-000000000001"

    def setUp(self):
        super().setUp()
        self.current = paths.machine_id()
        jsonio.ensure_dir(paths.machine_dir())

    def subtree(self, machine_id=OTHER, session=False):
        directory = paths.machines_dir() / machine_id
        jsonio.ensure_dir(directory)
        if session:
            (directory / machine.SESSION_FILE).write_text("{}", encoding="utf-8")
        return directory

    def register(self, machine_id, path):
        jsonio.write_json_atomic(
            self.subtree(machine_id) / "registry.json",
            {"schema": 1, "projects": {self.PROJECT: {
                "path": str(path), "providers": ["claude"], "mode": "link", "pin": None}}},
        )

    def checkout(self):
        root = (self.tmp / "checkout").resolve()
        root.mkdir()
        project.ensure(root, project_id=self.PROJECT)
        return root

    def findings(self):
        return [f for f in doctor.check_machine() if "subtrees" in f]

    def only_finding(self):
        found = self.findings()
        self.assertEqual(len(found), 1, found)
        return found[0]

    def test_another_machines_empty_record_set_is_reported_ok_and_apart_from_this_one(self):
        self.subtree()

        report = doctor.run(project_root=None)

        machine_findings = [f for f in report["findings"] if f["category"] == "machine"]
        self.assertFalse([f for f in machine_findings if f["level"] != "ok"], machine_findings)
        other = [f for f in machine_findings if "subtrees" in f]
        self.assertEqual([info["id"] for info in other[0]["subtrees"]], [self.OTHER])
        self.assertIn("1 empty", other[0]["message"])
        # This machine's own record set stays a finding of its own.
        self.assertTrue(
            any("subtrees" not in f and self.current in f["message"] for f in machine_findings),
            machine_findings,
        )

    def test_many_sets_with_nothing_to_recover_are_one_ok_line(self):
        for index in range(12):
            self.subtree("99999999-8888-7777-6666-{:012d}".format(index))
        # A session elsewhere is nothing to recover once this machine has its own,
        # and neither is a project whose folder is not on this machine.
        self.subtree(self.current, session=True)
        self.subtree("88888888-0000-4000-8000-000000000001", session=True)
        self.register("88888888-0000-4000-8000-000000000002", self.tmp / "gone")

        finding = self.only_finding()

        self.assertEqual(finding["level"], "ok", finding)
        self.assertEqual(len(finding["subtrees"]), 14)
        for count in ("14 other machine record set(s)", "12 empty", "1 session only", "1 with projects"):
            self.assertIn(count, finding["message"])

    def test_a_local_project_missing_from_this_set_is_a_warning(self):
        self.register(self.OTHER, self.checkout())
        self.subtree("88888888-0000-4000-8000-000000000001")

        warned, inert = self.findings()

        self.assertEqual((warned["level"], inert["level"]), ("warn", "ok"))
        self.assertIn(self.OTHER, warned["message"])
        self.assertIn("1 recoverable", warned["message"])
        self.assertEqual([info["id"] for info in warned["subtrees"]], [self.OTHER])

    def test_a_session_elsewhere_with_none_here_is_a_warning(self):
        self.subtree(session=True)

        finding = self.only_finding()

        self.assertEqual(finding["level"], "warn", finding)
        self.assertIn(self.OTHER, finding["message"])

    def test_the_json_subtrees_carry_kind_and_recoverable_projects(self):
        ids = ["88888888-0000-4000-8000-00000000000{}".format(n) for n in range(4)]
        self.subtree(ids[0])
        self.subtree(ids[1], session=True)
        self.register(ids[2], self.checkout())
        (self.subtree(ids[3]) / "registry.json").write_text("{broken", encoding="utf-8")

        report = json.loads(json.dumps(doctor.run(project_root=None)))

        seen = {
            info["id"]: (info["kind"], info["recoverable_projects"])
            for finding in report["findings"]
            for info in finding.get("subtrees", [])
        }
        self.assertEqual(seen, {
            ids[0]: ("empty", 0),
            ids[1]: ("session-only", 0),
            ids[2]: ("projects", 1),
            ids[3]: ("projects", None),
        })

    def test_an_unreadable_set_is_counted_on_the_ok_line(self):
        (self.subtree() / "registry.json").write_text("{broken", encoding="utf-8")

        finding = self.only_finding()

        self.assertEqual(finding["level"], "ok", finding)
        self.assertIn("1 with a registry that cannot be read", finding["message"])

    def test_an_unreadable_registry_here_makes_recoverable_unknown(self):
        self.register(self.OTHER, self.checkout())
        paths.registry_file().write_text("{broken", encoding="utf-8")

        finding = self.only_finding()

        self.assertIsNone(finding["subtrees"][0]["recoverable_projects"])
        self.assertIn("because this machine's registry cannot be read", finding["message"])
        self.assertNotIn("with a registry that cannot be read", finding["message"])

    def test_an_unreadable_registry_here_leaves_an_empty_set_at_zero(self):
        self.subtree()
        paths.registry_file().write_text("{broken", encoding="utf-8")

        finding = self.only_finding()

        self.assertEqual(finding["subtrees"][0]["recoverable_projects"], 0)
        self.assertIn("1 empty", finding["message"])

    def test_a_network_path_in_another_set_is_not_touched_or_counted(self):
        for path in (
            r"\\server\share\app",
            "//server/share/app",
            r"\/server/share/app",
            r"/\server\share\app",
            r"\\\server\share\app",
            "///server/share/app",
            r"\\?\UNC\server\share\app",
            r"\\.\UNC\server\share\app",
        ):
            with self.subTest(path=path):
                self.register(self.OTHER, path)
                with mock.patch.object(machine.os.path, "isabs", return_value=True), \
                        mock.patch.object(machine.os.path, "isdir", return_value=True) as isdir, \
                        mock.patch.object(machine.project, "load") as load:
                    info = machine.describe_subtree(self.OTHER)
                self.assertEqual((info["projects"], info["recoverable_projects"]), (1, 0))
                self.assertNotIn(mock.call(path), isdir.call_args_list)
                load.assert_not_called()

    def test_merge_still_checks_a_network_path(self):
        path = "//server/share/app"
        self.register(self.OTHER, path)
        real = os.path.isdir
        with mock.patch.object(machine.os.path, "isdir", side_effect=lambda p: p != path and real(p)) as isdir:
            machine.merge(self.OTHER)
        self.assertIn(mock.call(path), isdir.call_args_list)

    def test_a_signed_in_set_on_the_ok_line_says_how_to_sign_it_out(self):
        self.subtree(self.current, session=True)
        self.subtree(session=True)

        finding = self.only_finding()

        self.assertEqual(finding["level"], "ok", finding)
        for text in (self.OTHER, "devteam auth logout", "devteam machine adopt " + self.current, "this store"):
            self.assertIn(text, finding["hint"])
        self.assertTrue((paths.machines_dir() / self.OTHER / machine.SESSION_FILE).is_file())

    def test_sets_without_a_session_get_no_hint(self):
        self.subtree()

        self.assertFalse(self.only_finding().get("hint"))

    def test_reporting_other_sets_does_not_mint_a_machine_id(self):
        self.subtree()
        paths.machine_id_file().unlink()
        paths.reset_machine_id_cache()

        doctor.check_machine()

        self.assertFalse(paths.machine_id_file().exists(), "doctor minted a machine id")


class UnknownHostTest(StoreTestCase):
    PREVIOUS = [{"id": "22222222-3333-4444-5555-666666666666", "host": "old-host",
                 "replaced_at": "2026-01-01T00:00:00Z"}]

    def record(self, host):
        jsonio.ensure_dir(paths.data_dir())
        jsonio.write_json_atomic(
            paths.machine_id_file(), {"id": OTHER_MACHINE, "created_on": host, "previous": self.PREVIOUS}
        )
        paths.reset_machine_id_cache()

    def test_a_record_with_an_unknown_host_keeps_the_id_and_learns_the_host(self):
        self.record("unknown")
        with mock.patch.dict(os.environ, {"DEVTEAM_HOSTNAME": "this-host"}):
            self.assertEqual(paths.machine_id(), OTHER_MACHINE)
        record = json.loads(paths.machine_id_file().read_text(encoding="utf-8"))
        self.assertEqual((record["id"], record["created_on"]), (OTHER_MACHINE, "this-host"))
        self.assertEqual(record["previous"], self.PREVIOUS)

    def test_a_host_really_named_unknown_is_not_a_failed_lookup(self):
        for override in (True, False):
            with self.subTest(override=override):
                self.record("laptop-a")
                env = {"DEVTEAM_HOSTNAME": "unknown" if override else "", "COMPUTERNAME": "", "HOSTNAME": ""}
                with mock.patch.dict(os.environ, env), \
                        mock.patch.object(paths.socket, "gethostname", return_value="unknown"):
                    self.assertNotEqual(paths.machine_id(), OTHER_MACHINE)

    def test_a_failed_host_lookup_keeps_the_id_and_the_record(self):
        self.record("laptop-a")
        before = paths.machine_id_file().read_bytes()
        with mock.patch.object(paths.socket, "gethostname", side_effect=OSError):
            self.assertEqual(paths.machine_id(), OTHER_MACHINE)
        self.assertEqual(paths.machine_id_file().read_bytes(), before)
        # Not cached: once the host can be named again, the record is judged.
        with mock.patch.dict(os.environ, {"DEVTEAM_HOSTNAME": "laptop-b"}):
            self.assertNotEqual(paths.machine_id(), OTHER_MACHINE)


class HostnamePassthroughTest(StoreTestCase):
    #: The standalone installer a bind runs per provider; Claude has none (bind.py writes it).
    INSTALLERS = {"claude": None, "opencode": "install-opencode.sh", "codex": "install-codex.sh"}

    def test_every_provider_has_a_case(self):
        self.assertEqual(set(self.INSTALLERS), set(providers.ALL_PROVIDERS))

    def test_the_override_reaches_the_headless_child(self):
        table = headless._load()["providers"]
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                with mock.patch.dict(os.environ, {"DEVTEAM_HOSTNAME": "this-host"}):
                    env = headless.child_env(table[provider])
                self.assertEqual(env["DEVTEAM_HOSTNAME"], "this-host")

    def test_the_override_reaches_each_installer(self):
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                script = self.INSTALLERS[provider]
                self.assertEqual(providers.DELEGATED_INSTALLERS.get(provider), script)
                if script is None:
                    continue
                done = subprocess.CompletedProcess([], 0, stdout=b"", stderr=b"")
                with mock.patch.dict(os.environ, {"DEVTEAM_HOSTNAME": "this-host"}), \
                        mock.patch.object(providers.shells, "bash_path", return_value="bash"), \
                        mock.patch.object(providers.subprocess, "run", return_value=done) as run:
                    providers.delegated_targets(provider, REPO_ROOT, self.tmp)
                self.assertEqual(run.call_args.kwargs["env"]["DEVTEAM_HOSTNAME"], "this-host")


if __name__ == "__main__":
    unittest.main()
