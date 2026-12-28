"""Tools with no project: the run folder, its registry-free bind, ``--standalone`` and ``export --written``.

Specs S14, S16-S21 of ``docs/specs/app-tools.md``; the contract is ``docs/specs/app-tools-contract.md``
(ADR-0092). Step blocks come from the same fixture definitions as ``test_workflow_tools``.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import unittest
import zipfile
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

from devteam_support import REPO_ROOT  # noqa: E402
from test_workflow import INPUTS  # noqa: E402
from test_workflow_tools import FakeSeams, ToolFixture  # noqa: E402

from devteam import bind, cli, jsonio, lock, paths, project, providers, registry, workflow  # noqa: E402
from devteam.errors import ConflictError, UsageError  # noqa: E402

#: Per provider, a file its bind writes into the run folder: one case for each of `providers.ALL_PROVIDERS`.
PROVIDER_MARKER = {
    "claude": ".claude/settings.json",
    "opencode": ".opencode",
    "codex": ".codex",
}
#: The tools each provider's installer needs; a provider added without a case fails the parity test.
PROVIDER_TOOLS = {"claude": (), "opencode": ("bash", "python3", "jq"), "codex": ("bash", "python3")}
#: Per provider, where a standalone Logo Kit lands: a run folder records no layout, so `development` (ADR-0122).
STANDALONE_KIT = {provider: "docs/design/kit-logomarca" for provider in ("claude", "opencode", "codex")}
STANDALONE_ORDER = ["workspace", "input:logo-reference", "provider", "provider-auth", "core"]


class Standalone(ToolFixture):
    def real_core(self, provider):
        """The repository itself as the active core, so the delegated installers exist."""
        from devteam import versions

        missing = [t for t in PROVIDER_TOOLS[provider] if shutil.which(t) is None]
        if missing:
            self.skipTest("{} needs {}".format(provider, ", ".join(missing)))
        versions.install_from_tree(REPO_ROOT, version="9.9.9", force=True, make_current=True)

    def prepare_fake(self, seams):
        """A seam that makes the folder a workspace (``project.json``) and points the fake at it."""
        calls = []

        def prepare(root, provider, emitter=None):
            calls.append((Path(root), provider))
            data, _ = project.ensure(Path(root))
            jsonio.write_json_atomic(bind.manifest_file(data["project_id"]),
                                     {"project_id": data["project_id"], "path": str(Path(root).resolve())})
            seams.root = Path(root)

        seams.namespace.prepare_workspace = prepare
        return calls

    def run_standalone(self, name="logo-tool", seams=None, **kwargs):
        seams = seams or FakeSeams(self.tmp / "unused")
        self.prepared = self.prepare_fake(seams)
        stop = workflow.StopFlag()
        seams.stop = stop
        defaults = dict(provider="claude", repository=None, inputs=INPUTS, emit=self.events.append,
                        should_stop=stop, seams=seams.namespace, standalone=True)
        defaults.update(kwargs)
        result = workflow.run(None, name, **defaults)
        return seams, result

    def folders(self, tool="logo-tool"):
        base = paths.tool_outputs_dir() / tool
        return sorted(base.iterdir()) if base.is_dir() else []

    def standalone_preflight(self, name="logo-tool", seams=None, **kwargs):
        seams = seams or FakeSeams(self.tmp / "unused")
        defaults = dict(provider="claude", inputs=INPUTS, seams=seams.namespace, standalone=True)
        defaults.update(kwargs)
        return workflow.preflight(None, name, **defaults)


class RunFolderTest(Standalone):
    def test_the_root_is_under_the_machine_subtree_and_is_not_a_machine_local_record(self):
        self.assertEqual(paths.tool_outputs_dir(), paths.machine_dir() / "tool-outputs")
        self.assertFalse(paths.is_machine_local_record("tool-outputs"))
        self.assertIn("machines", paths.MACHINE_LOCAL_STORE_ENTRIES)

    def test_a_folder_is_tool_then_stamp_then_four_hex_and_owner_only(self):
        folder = workflow.create_run_folder("logo-tool")
        self.assertEqual(folder.parent, Path(os.path.realpath(str(paths.tool_outputs_dir() / "logo-tool"))))
        self.assertRegex(folder.name, r"^\d{8}-\d{6}-[0-9a-f]{4}$")
        if os.name == "posix":
            self.assertEqual(folder.stat().st_mode & 0o777, 0o700)

    def test_two_folders_are_never_the_same(self):
        names = {workflow.create_run_folder("logo-tool").name for _ in range(5)}
        self.assertEqual(len(names), 5)

    def test_a_colliding_name_is_retried_not_reused(self):
        first = workflow.create_run_folder("logo-tool")
        with mock.patch.object(workflow.secrets, "token_hex", side_effect=[first.name[-4:], "abcd"]), \
                mock.patch.object(workflow.time, "strftime", return_value=first.name[:15]):
            second = workflow.create_run_folder("logo-tool")
        self.assertNotEqual(first, second)

    def test_is_workspace_needs_the_depth_and_the_project_file(self):
        folder = workflow.create_run_folder("logo-tool")
        self.assertFalse(workflow.is_workspace(folder), "no project.json yet")
        project.ensure(folder)
        self.assertTrue(workflow.is_workspace(folder))
        self.assertFalse(workflow.is_workspace(folder.parent))
        self.assertFalse(workflow.is_workspace(folder / "docs"))
        self.assertFalse(workflow.is_workspace(self.root))

    def test_a_folder_of_the_same_shape_elsewhere_is_not_one(self):
        elsewhere = self.tmp / "tool-outputs" / "logo-tool" / "20260101-000000-aaaa"
        elsewhere.mkdir(parents=True)
        project.ensure(elsewhere)
        self.assertFalse(workflow.is_workspace(elsewhere))


class PrepareWorkspaceTest(Standalone):
    def test_every_provider_has_a_case(self):
        self.assertEqual(set(PROVIDER_MARKER), set(providers.ALL_PROVIDERS))
        self.assertEqual(set(PROVIDER_TOOLS), set(providers.ALL_PROVIDERS))

    def test_each_provider_is_bound_without_registry_ignore_blocks_or_credentials(self):
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                self.real_core(provider)
                folder = workflow.create_run_folder("logo-tool")
                before = dict(registry.entries())
                result = bind.prepare_workspace(folder, provider)
                self.assertEqual(result["providers"], [provider])
                self.assertTrue((folder / PROVIDER_MARKER[provider]).exists())
                self.assertTrue(workflow.is_workspace(folder))
                self.assertEqual(dict(registry.entries()), before, "the registry is never written")
                self.assertFalse((folder / ".gitignore").exists())
                self.assertFalse((folder / ".git").exists())
                self.assertFalse((folder / ".dev-team-agents" / "credentials.local.json").exists())
                self.assertIsNone(result["credentials_local"]["path"])
                self.assertEqual((result["gitignore"], result["git_exclude"]), ("unchanged", "skipped"))
                self.assertTrue(bind.manifest_file(result["project_id"]).is_file())

    def test_only_the_chosen_provider_is_bound(self):
        folder = workflow.create_run_folder("logo-tool")
        bind.prepare_workspace(folder, "claude")
        for other in providers.ALL_PROVIDERS:
            if other != "claude":
                self.assertFalse((folder / PROVIDER_MARKER[other]).exists(), other)

    def test_nothing_is_written_under_the_portable_projects_dir(self):
        folder = workflow.create_run_folder("logo-tool")
        existing = set(paths.projects_dir().glob("*")) if paths.projects_dir().is_dir() else set()
        result = bind.prepare_workspace(folder, "claude")
        now = set(paths.projects_dir().glob("*")) if paths.projects_dir().is_dir() else set()
        self.assertEqual(now - existing, set(), result["project_id"])

    def test_it_is_idempotent_for_a_resume(self):
        folder = workflow.create_run_folder("logo-tool")
        first = bind.prepare_workspace(folder, "claude")
        second = bind.prepare_workspace(folder, "claude")
        self.assertEqual(first["project_id"], second["project_id"])
        self.assertFalse(second["identity_created"])

    def test_an_unknown_provider_is_a_usage_error(self):
        with self.assertRaises(UsageError):
            bind.prepare_workspace(workflow.create_run_folder("logo-tool"), "nope")

    def test_a_normal_bind_still_writes_the_registry_and_the_ignore_block(self):
        self.assertIn(self.bound["project_id"], registry.entries())
        self.assertTrue((self.root / ".gitignore").exists())


class StandalonePreflightTest(Standalone):
    def test_the_checks_come_in_the_contract_order_and_nothing_is_created(self):
        report = self.standalone_preflight()
        self.assertEqual(self.check_ids(report), STANDALONE_ORDER)
        self.assertTrue(report["ready"], report)
        self.assertEqual(self.folders(), [])

    def test_dropped_checks_are_not_asked_for_any_provider(self):
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                ids = self.check_ids(self.standalone_preflight(provider=provider))
                for dropped in ("folder", "idle", "provider-bound", "git"):
                    self.assertNotIn(dropped, ids)

    def test_the_provider_checks_run_for_every_provider(self):
        """[spec:app-tools#S12]"""
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                seams = FakeSeams(self.tmp / "unused")
                seams.signin = {"ok": False, "message": "not signed in", "fix": "sign in", "command": "x login"}
                report = self.standalone_preflight(provider=provider, seams=seams)
                auth = next(c for c in report["checks"] if c["id"] == "provider-auth")
                self.assertFalse(auth["ok"])
                self.assertFalse(report["ready"])

    def test_core_reads_the_active_version_without_a_root(self):
        seams = FakeSeams(self.tmp / "unused")
        self.standalone_preflight(seams=seams)
        self.assertIsNone(seams.asked_root)

    def test_options_sit_after_the_inputs(self):
        report = self.standalone_preflight("pair-tool", inputs={"briefing": ["a.pdf"]})
        self.assertEqual(self.check_ids(report),
                         ["workspace", "input:briefing", "options", "provider", "provider-auth", "core"])

    def test_a_project_workflow_cannot_run_standalone(self):
        with self.assertRaises(UsageError):
            self.standalone_preflight("static-site")

    def test_repository_flags_are_refused(self):
        with self.assertRaises(UsageError):
            self.standalone_preflight(repository="a/b")

    def test_an_unwritable_root_fails_the_workspace_check(self):
        with mock.patch.object(workflow.os, "access", return_value=False):
            report = self.standalone_preflight()
        check = report["checks"][0]
        self.assertEqual((check["id"], check["ok"]), ("workspace", False))
        self.assertFalse(report["ready"])

    def test_windows_fails_past_the_length_margin_with_the_home_fix(self):
        with mock.patch.object(workflow, "_is_windows", return_value=True), \
                mock.patch.object(workflow, "WINDOWS_ROOT_MARGIN", 5):
            check = self.standalone_preflight()["checks"][0]
        self.assertFalse(check["ok"])
        self.assertIn("DEVTEAM_HOME", check["fix"])
        with mock.patch.object(workflow, "_is_windows", return_value=False), \
                mock.patch.object(workflow, "WINDOWS_ROOT_MARGIN", 5):
            self.assertTrue(self.standalone_preflight()["checks"][0]["ok"])

    def test_the_project_folder_check_refuses_a_run_folder(self):
        folder = workflow.create_run_folder("logo-tool")
        project.ensure(folder)
        report = workflow.preflight(folder, "logo-tool", provider="claude", inputs=INPUTS,
                                    seams=FakeSeams(folder).namespace)
        folder_check = report["checks"][0]
        self.assertEqual((folder_check["id"], folder_check["ok"]), ("folder", False))
        self.assertIn("no project", folder_check["fix"])


class StandaloneRunTest(Standalone):
    def test_a_run_makes_a_folder_prepares_it_and_streams_destination_and_path(self):
        seams, result = self.run_standalone()
        self.assertEqual((result["reason"], result["failed_step"]), ("completed", None))
        (folder,) = self.folders()
        first = self.events[0]
        self.assertEqual((first["event"], first["kind"], first["destination"]), ("run", "tool", "standalone"))
        self.assertEqual(first["path"], os.path.realpath(str(folder)))
        self.assertEqual(self.prepared, [(Path(os.path.realpath(str(folder))), "claude")])
        activity = [e["message"] for e in self.events if e["event"] == "activity"]
        self.assertTrue(any("Preparing" in m for m in activity))
        self.assertNotIn("project", seams.calls)
        self.assertEqual(seams.commits, [])

    def test_the_logo_kit_outside_a_project_lands_in_the_development_folder(self):  # ADR-0122
        self.assertEqual(set(STANDALONE_KIT), set(providers.ALL_PROVIDERS))
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                before = set(self.folders())
                self.events.clear()
                _, result = self.run_standalone(provider=provider)
                self.assertEqual(result["reason"], "completed")
                (folder,) = set(self.folders()) - before
                self.assertNotIn("docs_layout", project.load(folder))
                self.assertTrue((folder / STANDALONE_KIT[provider] / "logo-principal.svg").is_file())
                self.assertEqual(self.events[-1]["written"][0], STANDALONE_KIT[provider])

    def test_end_lists_written_relative_to_the_folder_and_the_record_keeps_it(self):
        self.run_standalone()
        (folder,) = self.folders()
        end = self.events[-1]
        self.assertTrue(end["written"])
        for rel in end["written"]:
            self.assertFalse(os.path.isabs(rel))
            self.assertTrue((folder / rel).exists(), rel)
        record = workflow.RunRecord.load(folder, tool="logo-tool")
        self.assertEqual(record.data["written"], end["written"])
        self.assertEqual((record.data["repository"], record.data["visibility"], record.data["mode"]),
                         (None, None, None))
        self.assertIn("/projects/", str(record.path()).replace(os.sep, "/"))
        self.assertTrue(str(record.path()).startswith(str(paths.machine_dir())))

    def test_a_failing_check_creates_nothing(self):
        seams = FakeSeams(self.tmp / "unused")
        seams.signin = {"ok": False, "message": "not signed in", "fix": None, "command": None}
        with self.assertRaises(UsageError):
            self.run_standalone(seams=seams)
        self.assertEqual(self.folders(), [])
        self.assertEqual(self.events, [])

    def test_each_run_has_its_own_folder_and_lock_so_two_run_in_parallel(self):
        """[spec:app-tools#S19]"""
        self.run_standalone()
        first_events = list(self.events)
        self.events.clear()
        self.run_standalone()
        self.assertEqual(len(self.folders()), 2)
        self.assertNotEqual(first_events[0]["path"], self.events[0]["path"])
        self.assertNotEqual(workflow.run_lock_name(first_events[0]["path"]),
                            workflow.run_lock_name(self.events[0]["path"]))

    def test_the_run_lock_is_the_folders_own(self):
        refused = []

        def mutate(cwd):
            try:
                workflow.run(cwd, "logo-tool", "claude", None, resume=True, seams=FakeSeams(cwd).namespace)
            except ConflictError as exc:
                refused.append(exc)

        seams = FakeSeams(self.tmp / "unused", mutate={"logo-kit": mutate})
        self.run_standalone(seams=seams)
        self.assertEqual(len(refused), 1, "a second run in the same folder is refused while it runs")

    def test_standalone_refuses_a_path_and_resume(self):
        with self.assertRaises(UsageError):
            workflow.run(self.root, "logo-tool", "claude", None, inputs=INPUTS, standalone=True,
                         seams=FakeSeams(self.root).namespace)
        with self.assertRaises(UsageError):
            workflow.run(None, "logo-tool", "claude", None, inputs=INPUTS, standalone=True, resume=True,
                         seams=FakeSeams(self.root).namespace)

    def test_a_project_workflow_cannot_run_standalone(self):
        with self.assertRaises(UsageError):
            workflow.run(None, "static-site", "claude", "a/b", standalone=True, seams=FakeSeams(self.root).namespace)

    def test_a_failure_before_the_first_event_takes_back_the_empty_folder(self):
        with mock.patch.object(workflow, "_run_locked", side_effect=ConflictError("boom")):
            with self.assertRaises(ConflictError):
                workflow.run(None, "logo-tool", "claude", None, inputs=INPUTS, standalone=True,
                             seams=FakeSeams(self.tmp / "unused").namespace)
        self.assertEqual(self.folders(), [])

    def test_a_failed_preparation_is_a_failed_start_not_a_failed_step(self):
        seams = FakeSeams(self.tmp / "unused")

        def broken(root, provider, emitter=None):
            raise ConflictError("the core is gone")

        seams.namespace.prepare_workspace = broken
        stop = workflow.StopFlag()
        result = workflow.run(None, "logo-tool", "claude", None, inputs=INPUTS, emit=self.events.append,
                              should_stop=stop, seams=seams.namespace, standalone=True)
        self.assertEqual((result["reason"], result["failed_step"]), ("failed", None))
        self.assertEqual(self.events[-1]["event"], "end")
        self.assertIsNone(self.events[-1]["failed_step"])
        error = self.events[-2]
        self.assertEqual((error["event"], error["level"]), ("activity", "error"))
        self.assertIn("the core is gone", error["message"])
        self.assertNotIn("logo-kit", [e.get("step") for e in self.events if e["event"] == "step"])

    def test_a_project_tool_run_reports_destination_project_and_the_real_path(self):
        self.run_tool()
        first = self.events[0]
        self.assertEqual((first["kind"], first["destination"]), ("tool", "project"))
        self.assertEqual(first["path"], os.path.realpath(str(self.root)))

    def test_the_git_ceiling_is_set_for_the_run_and_restored_after(self):
        seen = []
        seams = FakeSeams(self.tmp / "unused",
                          mutate={"logo-kit": lambda cwd: seen.append(os.environ.get("GIT_CEILING_DIRECTORIES"))})
        self.run_standalone(seams=seams)
        (folder,) = self.folders()
        self.assertEqual(seen, [os.path.dirname(os.path.realpath(str(folder)))])
        self.assertNotIn("GIT_CEILING_DIRECTORIES", os.environ)

    def test_the_provider_child_gets_the_ceiling_only_in_a_run_folder(self):
        folder = workflow.create_run_folder("logo-tool")
        project.ensure(folder)
        self.assertEqual(workflow.git_ceiling(folder), os.path.dirname(os.path.realpath(str(folder))))
        self.assertIsNone(workflow.git_ceiling(self.root))

    def test_an_enclosing_repository_is_never_found(self):
        folder = workflow.create_run_folder("logo-tool")
        project.ensure(folder)
        enclosing = Path(os.path.realpath(str(paths.tool_outputs_dir())))
        subprocess.run(["git", "init", "-q", str(enclosing)], check=True)
        probe = ["git", "-C", str(folder), "rev-parse", "--is-inside-work-tree"]
        self.assertEqual(subprocess.run(probe, capture_output=True, text=True).stdout.strip(), "true")
        with workflow._ceiling(folder, True):
            self.assertNotEqual(subprocess.run(probe, capture_output=True, text=True).returncode, 0)

    def test_intake_leaves_no_gitignore_in_a_run_folder(self):
        from devteam import inputs as inputs_module

        folder = workflow.create_run_folder("logo-tool")
        project.ensure(folder)
        source = self.tmp / "logo.png"
        source.write_bytes(b"\x89PNG\r\n\x1a\n")
        definition = workflow.load_definition("logo-tool")
        inputs_module.intake(folder, definition, {"logo-reference": [str(source)]}, lambda event: None)
        self.assertFalse((folder / ".gitignore").exists())

    def test_an_end_to_end_run_with_the_real_bind_for_each_provider(self):
        """[spec:app-tools#S12]"""
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                self.real_core(provider)
                self.events.clear()
                seams = FakeSeams(self.tmp / "unused")
                stop = workflow.StopFlag()
                seams.stop = stop
                # The real preparation; the fake only swaps where it writes the step's documents.
                real = bind.prepare_workspace

                def prepare(root, name, emitter=None, real=real, seams=seams):
                    seams.root = Path(root)
                    return real(root, name)

                seams.namespace.prepare_workspace = prepare
                result = workflow.run(None, "logo-tool", provider, None, inputs=INPUTS, emit=self.events.append,
                                      should_stop=stop, seams=seams.namespace, standalone=True)
                self.assertEqual(result["reason"], "completed", self.events[-3:])
                folder = Path(self.events[0]["path"])
                self.assertTrue((folder / PROVIDER_MARKER[provider]).exists())
                self.assertTrue(workflow.is_workspace(folder))
                self.assertFalse(any(e["event"] == "activity" and e.get("level") == "error" for e in self.events))


class ResumeTest(Standalone):
    def failing_then_ok(self):
        seams = FakeSeams(self.tmp / "unused", results={"logo-kit": {"status": "failed", "message": "boom"}})
        _, result = self.run_standalone(seams=seams)
        self.assertEqual(result["reason"], "failed")
        return Path(self.events[0]["path"])

    def test_resume_continues_the_same_folder_and_prepares_it_again(self):
        folder = self.failing_then_ok()
        self.events.clear()
        seams = FakeSeams(folder)
        self.prepared = self.prepare_fake(seams)
        result = workflow.run(folder, "logo-tool", "claude", None, resume=True, inputs=None, emit=self.events.append,
                              should_stop=workflow.StopFlag(), seams=seams.namespace)
        self.assertEqual(result["reason"], "completed")
        self.assertEqual(self.events[0]["path"], str(folder))
        self.assertEqual(self.events[0]["destination"], "standalone")
        self.assertEqual(self.prepared, [(folder, "claude")])
        self.assertEqual(len(self.folders()), 1)

    def test_a_run_folder_is_reopened_only_with_resume(self):
        folder = self.failing_then_ok()
        with self.assertRaises(UsageError):
            workflow.run(folder, "logo-tool", "claude", None, inputs=INPUTS, seams=FakeSeams(folder).namespace)

    def test_status_reads_the_folders_record_through_workflow(self):
        folder = self.failing_then_ok()
        run = workflow.status(folder, "logo-tool")["run"]
        self.assertEqual((run["workflow"], run["status"]), ("logo-tool", "failed"))

    def test_the_run_folder_is_never_listed_or_registered(self):
        folder = self.failing_then_ok()
        self.assertNotIn(str(folder), [e.get("path") for e in registry.entries().values()])
        self.assertEqual(workflow.status_all(registry.entries())["runs"], [])

    def test_nothing_deletes_a_run_folder(self):
        folder = self.failing_then_ok()
        self.run_standalone()
        self.assertTrue(folder.is_dir())


class ExportWrittenTest(Standalone):
    def setUp(self):
        super().setUp()
        from devteam import project_step

        #: The real scanner is exercised in test_project_step; CI does not install it.
        seams = mock.patch.multiple(project_step.SEAMS, gitleaks=lambda: "/bin/gitleaks",
                                    scan=lambda binary, copies, workdir: set())
        seams.start()
        self.addCleanup(seams.stop)
        self.run_standalone()
        self.folder = Path(self.events[0]["path"])
        self.out = self.tmp / "out"
        self.out.mkdir()

    def zip_names(self, path):
        with zipfile.ZipFile(str(path)) as zf:
            return sorted(zf.namelist())

    def test_zip_holds_exactly_the_written_files_under_their_run_relative_paths(self):
        # An unlisted neighbour must stay out: the client's files and the provider setup.
        (self.folder / "client-inputs").mkdir(exist_ok=True)
        (self.folder / "client-inputs" / "secret.txt").write_text("client file")
        target = self.out / "kit.zip"
        result = workflow.export_written(self.folder, to=str(target), workflow_name="logo-tool")
        names = self.zip_names(target)
        self.assertTrue(names)
        self.assertEqual((result["archive"], os.path.realpath(result["to"]), result["files"]),
                         (True, os.path.realpath(str(target)), len(names)))
        for name in names:
            self.assertTrue(any(name == w or name.startswith(w + "/") for w in self.events[-1]["written"]), name)
        self.assertFalse(any(n.startswith(("client-inputs", ".claude", ".dev-team-agents")) for n in names))

    def test_an_existing_zip_needs_overwrite(self):
        target = self.out / "kit.zip"
        workflow.export_written(self.folder, to=str(target), workflow_name="logo-tool")
        with self.assertRaises(ConflictError):
            workflow.export_written(self.folder, to=str(target), workflow_name="logo-tool")
        workflow.export_written(self.folder, to=str(target), overwrite=True, workflow_name="logo-tool")

    def test_to_dir_makes_a_new_tool_run_folder_and_never_replaces(self):
        """[spec:app-tools#S17]"""
        result = workflow.export_written(self.folder, to_dir=str(self.out), workflow_name="logo-tool")
        made = self.out / "logo-tool-{}".format(self.folder.name)
        self.assertEqual((os.path.realpath(result["to"]), result["archive"]), (os.path.realpath(str(made)), False))
        files = sorted(str(p.relative_to(made)).replace(os.sep, "/") for p in made.rglob("*") if p.is_file())
        self.assertEqual(len(files), result["files"])
        self.assertTrue(files)
        (made / "marker").write_text("kept")
        with self.assertRaises(ConflictError):
            workflow.export_written(self.folder, to_dir=str(self.out), overwrite=True, workflow_name="logo-tool")
        self.assertEqual((made / "marker").read_text(), "kept")

    def test_a_destination_inside_the_run_folder_or_the_store_is_refused(self):
        """[spec:app-tools#S17]"""
        with self.assertRaises(UsageError):
            workflow.export_written(self.folder, to=str(self.folder / "kit.zip"), workflow_name="logo-tool")
        with self.assertRaises(UsageError):
            workflow.export_written(self.folder, to_dir=str(self.folder), workflow_name="logo-tool")
        with self.assertRaises(UsageError):
            workflow.export_written(self.folder, to_dir=str(paths.tool_outputs_dir()), workflow_name="logo-tool")

    def test_a_file_that_fails_the_checks_is_skipped_and_counted(self):
        target = self.out / "kit.zip"
        with mock.patch.object(workflow, "_export_vet",
                               return_value=(mock.Mock(close=lambda: None), lambda name, data: "bad")):
            with self.assertRaises(UsageError):
                workflow.export_written(self.folder, to=str(target), workflow_name="logo-tool")
        self.assertFalse(target.exists())

    def test_only_the_recorded_list_can_be_named_and_traversal_is_dropped(self):
        record = workflow.RunRecord.load(self.folder, tool="logo-tool")
        record.data["written"] = ["../outside.txt", "/etc/passwd", ".claude/settings.json",
                                  self.events[-1]["written"][0]]
        record.save()
        entries = workflow._written_entries(self.folder, record.data)
        self.assertEqual(entries, [self.events[-1]["written"][0]])

    def test_a_link_leading_out_of_the_folder_is_not_followed(self):
        outside = self.tmp / "outside"
        outside.mkdir()
        (outside / "a.md").write_text("outside")
        link = self.folder / "docs-link"
        os.symlink(str(outside), str(link))
        record = workflow.RunRecord.load(self.folder, tool="logo-tool")
        record.data["written"] = ["docs-link"]
        record.save()
        with self.assertRaises(UsageError):
            workflow.export_written(self.folder, to=str(self.out / "x.zip"), workflow_name="logo-tool")

    def test_a_run_without_a_written_list_is_a_usage_error(self):
        record = workflow.RunRecord.load(self.folder, tool="logo-tool")
        del record.data["written"]
        record.save()
        with self.assertRaises(UsageError):
            workflow.export_written(self.folder, to=str(self.out / "x.zip"), workflow_name="logo-tool")

    def test_a_record_naming_another_workflow_cannot_name_the_folder(self):
        record = workflow.RunRecord.load(self.folder, tool="logo-tool")
        record.data["workflow"] = "../x"
        record.save()
        with self.assertRaises(UsageError):
            workflow.export_written(self.folder, to_dir=str(self.out), workflow_name="logo-tool")
        self.assertEqual(list(self.out.iterdir()), [])

    def test_exactly_one_destination(self):
        with self.assertRaises(UsageError):
            workflow.export_written(self.folder, workflow_name="logo-tool")
        with self.assertRaises(UsageError):
            workflow.export_written(self.folder, to=str(self.out / "x.zip"), to_dir=str(self.out),
                                    workflow_name="logo-tool")


class IdentityPinTest(Standalone):
    """The provider can rewrite the run folder's project.json; the run never follows the edit."""

    def tamper(self, folder, **changes):
        path = project.project_file(folder)
        data = json.loads(path.read_text(encoding="utf-8"))
        data.update(changes)
        path.write_text(json.dumps(data), encoding="utf-8")

    def test_a_tampered_project_id_or_layout_is_refused_for_every_provider(self):
        for provider in providers.ALL_PROVIDERS:
            self.real_core(provider)
            other = self.bound["project_id"]
            manifest_before = bind.manifest_file(other).read_bytes()
            for changes in ({"project_id": other}, {"layout": 1}):
                with self.subTest(provider=provider, changes=changes):
                    folder = workflow.create_run_folder("logo-tool")
                    bind.prepare_workspace(folder, provider)
                    self.tamper(folder, **changes)
                    with self.assertRaises(ConflictError):
                        bind.prepare_workspace(folder, provider)
                    self.assertEqual(bind.manifest_file(other).read_bytes(), manifest_before)

    def test_a_random_or_copied_identity_is_refused_on_resume_for_every_provider(self):
        for provider in providers.ALL_PROVIDERS:
            self.real_core(provider)
            sibling = workflow.create_run_folder("logo-tool")
            bind.prepare_workspace(sibling, provider)
            sibling_id = project.load(sibling)["project_id"]
            for label, value in (("random", "00000000-0000-4000-8000-000000000000"), ("copied", sibling_id)):
                with self.subTest(provider=provider, identity=label):
                    folder = workflow.create_run_folder("logo-tool")
                    bind.prepare_workspace(folder, provider)
                    self.tamper(folder, project_id=value)
                    with self.assertRaises(ConflictError):
                        bind.prepare_workspace(folder, provider)
                    with self.assertRaises(ConflictError):
                        bind.workspace_identity(folder)

    def test_a_folder_with_an_identity_file_but_no_manifest_is_refused(self):
        folder = workflow.create_run_folder("logo-tool")
        project.ensure(folder)
        with self.assertRaises(ConflictError):
            bind.workspace_identity(folder)

    def test_the_read_paths_check_the_identity_for_every_provider(self):
        other = self.bound["project_id"]
        stray = paths.machine_project_dir(other) / "tool-runs" / "logo-tool.json"
        stray.parent.mkdir(parents=True, exist_ok=True)
        stray.write_text(json.dumps({"schema": 1, "workflow": "logo-tool", "status": "completed", "steps": [],
                                     "written": ["docs/x.md"]}), encoding="utf-8")
        for provider in providers.ALL_PROVIDERS:
            self.real_core(provider)
            with self.subTest(provider=provider):
                folder = workflow.create_run_folder("logo-tool")
                bind.prepare_workspace(folder, provider)
                self.assertIsNone(workflow.status(folder, "logo-tool")["run"], "its own record, none yet")
                self.tamper(folder, project_id=other)
                with self.assertRaises(ConflictError):
                    workflow.status(folder, "logo-tool")
                with self.assertRaises(ConflictError):
                    workflow.export_written(folder, to=str(self.tmp / "x.zip"), workflow_name="logo-tool")

    def test_a_failed_preparation_on_resume_saves_to_the_pinned_path(self):
        seams, _ = self.run_standalone(seams=FakeSeams(
            self.tmp / "unused", results={"logo-kit": {"status": "failed", "message": "boom"}}))
        folder = Path(self.events[0]["path"])
        other = self.bound["project_id"]
        own = workflow.RunRecord.load(folder, tool="logo-tool").path()
        self.events.clear()
        resume_seams = FakeSeams(folder)

        def hijack_then_fail(root, provider, emitter=None):
            self.tamper(root, project_id=other)
            raise ConflictError("no")

        resume_seams.namespace.prepare_workspace = hijack_then_fail
        result = workflow.run(folder, "logo-tool", "claude", None, resume=True, emit=self.events.append,
                              should_stop=workflow.StopFlag(), seams=resume_seams.namespace)
        self.assertEqual(result["reason"], "failed")
        self.assertTrue(own.is_file())
        self.assertEqual(json.loads(own.read_text(encoding="utf-8"))["status"], "failed")
        self.assertFalse((paths.machine_project_dir(other) / "tool-runs" / "logo-tool.json").exists())

    def test_a_tampered_identity_blocks_a_resume_before_anything_is_read(self):
        folder = workflow.create_run_folder("logo-tool")
        project.ensure(folder)
        self.tamper(folder, project_id=self.bound["project_id"])
        with self.assertRaises(ConflictError):
            workflow.run(folder, "logo-tool", "claude", None, resume=True, seams=FakeSeams(folder).namespace)

    def test_a_record_stays_where_it_was_when_a_step_rewrites_the_identity(self):
        other = self.bound["project_id"]
        other_records = paths.machine_project_dir(other) / "tool-runs"

        def hijack(cwd):
            self.tamper(cwd, project_id=other)

        seams = FakeSeams(self.tmp / "unused", mutate={"logo-kit": hijack})
        seams, result = self.run_standalone(seams=seams)
        self.assertEqual(result["reason"], "failed", "project.json is a protected file")
        self.assertFalse(other_records.exists() and list(other_records.iterdir()))
        (folder,) = self.folders()
        data = json.loads(project.project_file(folder).read_text(encoding="utf-8"))
        own = paths.machine_project_dir(data["project_id"]) if data["project_id"] != other else None
        self.assertIsNone(own, "the file was rewritten; the record went to the pinned directory instead")
        pinned = [p for p in paths.machine_projects_dir().glob("*/tool-runs/logo-tool.json")
                  if p.parent.parent.name != other]
        self.assertEqual(len(pinned), 1)


class CliTest(Standalone):
    def args(self, **kwargs):
        defaults = dict(name="logo-tool", path=None, standalone=False, provider="claude", repo=None, visibility=None,
                        mode=None, input=None, option=None, resume=False)
        defaults.update(kwargs)
        return type("Args", (), defaults)

    def test_preflight_and_run_need_exactly_one_destination(self):
        for both in (dict(), dict(path=str(self.root), standalone=True)):
            with self.assertRaises(UsageError):
                cli._workflow_destination(self.args(**both))
        self.assertEqual(cli._workflow_destination(self.args(standalone=True)), (None, True))
        root, standalone = cli._workflow_destination(self.args(path=str(self.root)))
        self.assertEqual((root, standalone), (Path(self.root).resolve(), False))

    def test_the_parser_accepts_the_new_flags(self):
        parser = cli.build_parser() if hasattr(cli, "build_parser") else None
        if parser is None:
            self.skipTest("no parser factory")
        ns = parser.parse_args(["workflow", "preflight", "logo-tool", "--standalone", "--provider", "claude"])
        self.assertTrue(ns.standalone)
        ns = parser.parse_args(["workflow", "export", "--written", "--to-dir", "/x", "--path", "/p",
                                "--workflow", "logo-tool"])
        self.assertEqual((ns.written, ns.to_dir, ns.step), (True, "/x", None))

    def test_overwrite_does_not_apply_to_a_folder_export(self):
        bad = dict(step=None, to=None, to_dir="/x", written=True, key=None, file=None, overwrite=True,
                   path=str(self.root), workflow="logo-tool")
        with self.assertRaises(UsageError):
            cli.cmd_workflow_export(type("Args", (), bad), None)

    def test_export_forms_are_exclusive(self):
        base = dict(step=None, to=None, to_dir=None, written=False, key=None, file=None, overwrite=False,
                    path=str(self.root), workflow=None)
        for bad in (dict(base, written=True, step="logo-kit", to="/x"), dict(base, to_dir="/x"), dict(base)):
            with self.assertRaises(UsageError):
                cli.cmd_workflow_export(type("Args", (), bad), None)


if __name__ == "__main__":
    unittest.main()


class StandaloneGapTest(Standalone):
    """Gap-filling: the registry and the project list stay put (S14, S18); a partial export counts skips (S16)."""

    def test_the_registry_bytes_and_the_project_list_are_unchanged_by_a_run_for_each_provider(self):
        """[spec:app-tools#S18] [spec:app-tools#S14]"""
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                self.real_core(provider)
                registry_path = paths.registry_file()
                before_bytes = registry_path.read_bytes() if registry_path.exists() else None
                code, before_list, _ = self.run_cli("list", "--json")
                self.assertEqual(code, 0)
                seams = FakeSeams(self.tmp / "unused")
                stop = workflow.StopFlag()
                seams.stop = stop
                real = bind.prepare_workspace

                def prepare(root, name, emitter=None, real=real, seams=seams):
                    seams.root = Path(root)
                    return real(root, name)

                seams.namespace.prepare_workspace = prepare
                result = workflow.run(None, "logo-tool", provider, None, inputs=INPUTS, emit=self.events.append,
                                      should_stop=stop, seams=seams.namespace, standalone=True)
                self.assertEqual(result["reason"], "completed")
                after_bytes = registry_path.read_bytes() if registry_path.exists() else None
                self.assertEqual(after_bytes, before_bytes)
                self.assertEqual(self.run_cli("list", "--json")[1], before_list)

    def test_a_partly_vetted_export_ships_the_rest_and_counts_the_skipped(self):
        """[spec:app-tools#S16]"""
        self.run_standalone()
        folder = Path(self.events[0]["path"])
        written = workflow._written_entries(folder, workflow.RunRecord.load(folder, tool="logo-tool").data)
        if len(written) < 2:
            self.skipTest("the fixture run wrote a single file")
        seen = []

        def vet(name, data):
            seen.append(name)
            return "bad" if len(seen) == 1 else None

        out = self.tmp / "out"
        out.mkdir()
        with mock.patch.object(workflow, "_export_vet", return_value=(mock.Mock(close=lambda: None, flagged=lambda items: set()), vet)):
            result = workflow.export_written(folder, to=str(out / "kit.zip"), workflow_name="logo-tool")
        self.assertEqual((result["skipped"], result["files"]), (1, len(seen) - 1))
        with zipfile.ZipFile(str(out / "kit.zip")) as zf:
            self.assertEqual(len(zf.namelist()), result["files"])


class StandaloneJsonTest(Standalone):
    """[spec:app-tools#S14] [spec:app-tools#S16] the new flags answer ``--json`` with one parseable document."""

    def test_preflight_standalone_json_is_one_document_naming_its_checks(self):
        import json

        code, out, err = self.run_cli("workflow", "preflight", "logo-kit", "--standalone", "--provider", "claude",
                                      "--json")
        self.assertIn(code, (0, 1), err)
        self.assertIn("checks", json.loads(out))

    def test_export_written_json_without_a_record_is_a_json_usage_error(self):
        import json

        empty = self.tmp / "not-a-run"
        empty.mkdir()
        code, out, _ = self.run_cli("workflow", "export", "--written", "--path", str(empty),
                                    "--to", str(self.tmp / "x.zip"), "--workflow", "logo-kit", "--json")
        self.assertEqual(code, 2)
        self.assertIsInstance(json.loads(out), dict)
