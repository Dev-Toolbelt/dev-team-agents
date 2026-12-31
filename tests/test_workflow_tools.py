"""Standalone tools: workflow definitions of ``kind: tool`` run in a bound project (ADR-0092).

Specs S1 (list), S3-S5 (preflight), S6 (run), S7 (artifacts through the tool record), S8 (the project's
own record is never touched) and S9 (one lock per project) of ``docs/specs/app-tools.md``. The definitions
are fixtures: the real ones are a later step, and ``WORKFLOWS_DIR`` is pointed at them.
"""

from __future__ import annotations

import copy
import json
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

from devteam_support import StoreTestCase  # noqa: E402
from test_workflow import FakeSeams as _FakeSeams, INPUTS  # noqa: E402

from devteam import bind, cli, jsonio, lock, paths, project, providers, workflow  # noqa: E402
from devteam.errors import ConflictError, UsageError  # noqa: E402

STATIC_SITE = Path(workflow.WORKFLOWS_DIR) / "static-site.json"


class FakeSeams(_FakeSeams):
    """The shared fake, with the input check ids the real intake module emits (``input:<key>``)."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        base = self.namespace.inputs

        class Inputs(base):
            @staticmethod
            def check(definition, inputs):
                return [{"id": "input:" + i["key"], "ok": len(inputs.get(i["key"], [])) >= i.get("min", 0),
                         "message": i["key"], "fix": None} for i in definition["inputs"]]

        self.namespace.inputs = Inputs


def _static():
    return json.loads(STATIC_SITE.read_text(encoding="utf-8"))


def _step(step_id):
    return copy.deepcopy(next(s for s in _static()["steps"] if s["id"] == step_id))


def _logo_tool():
    step = _step("logo-kit")
    del step["commit"]
    return {"name": "logo-tool", "kind": "tool", "title": "Logo tool",
            "inputs": [i for i in _static()["inputs"] if i["key"] == "logo-reference"], "steps": [step]}


def _pair_tool():
    steps = [_step("briefing"), _step("seo-guide")]
    for step in steps:
        del step["commit"]
    return {
        "name": "pair-tool", "kind": "tool", "title": "Pair tool",
        "inputs": [i for i in _static()["inputs"] if i["key"] == "briefing"],
        "options": [{"key": "depth", "label": "Depth", "default": "short",
                     "choices": [{"value": "short", "label": "Short"}, {"value": "long", "label": "Long"}]}],
        "steps": steps,
    }


#: Per provider, the command that binds it: one case for each of `providers.ALL_PROVIDERS`.
BIND_COMMAND = {provider: "--provider {}".format(provider) for provider in providers.ALL_PROVIDERS}
TOOL_PREFLIGHT_ORDER = ["folder", "idle", "input:logo-reference", "provider", "provider-auth", "provider-bound",
                        "core", "git"]


class ToolFixture(StoreTestCase):
    def setUp(self):
        super().setUp()
        self.install_version("3.0.0", activate=True)
        self.defs = self.tmp / "workflows"
        self.defs.mkdir()
        (self.defs / "static-site.json").write_text(STATIC_SITE.read_text(encoding="utf-8"), encoding="utf-8")
        self.write_definition(_logo_tool())
        self.write_definition(_pair_tool())
        patcher = mock.patch.object(workflow, "WORKFLOWS_DIR", self.defs)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.root = self.new_project("tool-project")
        self.bound = bind.bind(self.root, provider_names=["claude"], mode="link")
        self.events = []

    def write_definition(self, definition):
        (self.defs / "{}.json".format(definition["name"])).write_text(json.dumps(definition), encoding="utf-8")

    def set_bound_providers(self, names):
        manifest = bind.read_manifest(self.bound["project_id"])
        manifest["providers"] = list(names)
        jsonio.write_json_atomic(bind.manifest_file(self.bound["project_id"]), manifest)

    def run_tool(self, name="logo-tool", seams=None, inputs=None, **kwargs):
        seams = seams or FakeSeams(self.root)
        stop = workflow.StopFlag()
        seams.stop = stop
        defaults = dict(provider="claude", repository=None, inputs=inputs or INPUTS, emit=self.events.append,
                        should_stop=stop, seams=seams.namespace)
        defaults.update(kwargs)
        result = workflow.run(self.root, name, **defaults)
        return seams, result

    def make_project_record(self):
        """A finished site run, as a project that was set up as a site would hold."""
        definition = workflow.load_definition("static-site")
        data = workflow._new_record(definition, "claude", "acme/site", "private", "auto", {})
        data["status"] = "completed"
        for entry in data["steps"]:
            entry["status"] = "done"
        workflow.RunRecord(self.root, data).save()
        return data

    def tool_record_path(self, name="logo-tool"):
        return Path(project.state_dir(self.root)) / "tool-runs" / "{}.json".format(name)

    def project_record_path(self):
        return Path(project.state_dir(self.root)) / "workflow-run.json"

    def check_ids(self, report):
        return [c["id"] for c in report["checks"]]

    def preflight(self, name="logo-tool", seams=None, **kwargs):
        seams = seams or FakeSeams(self.root)
        defaults = dict(provider="claude", inputs=INPUTS, seams=seams.namespace)
        defaults.update(kwargs)
        return workflow.preflight(self.root, name, **defaults)


class ToolDefinitionTest(ToolFixture):
    def test_kind_defaults_to_project_and_a_tool_loads(self):
        self.assertEqual(workflow.load_definition("static-site").get("kind", "project"), "project")
        self.assertTrue(workflow.is_tool(workflow.load_definition("logo-tool")))

    def test_a_kind_other_than_project_or_tool_is_refused(self):
        bad = _logo_tool()
        bad["kind"] = "plugin"
        self.write_definition(bad)
        with self.assertRaises(UsageError):
            workflow.load_definition("logo-tool")

    def test_a_tool_refuses_builtin_and_approval_steps_and_a_commit_block(self):
        with_builtin = _logo_tool()
        with_builtin["steps"].insert(0, {"id": "project", "title": "Project", "kind": "builtin"})
        with_approval = _logo_tool()
        with_approval["steps"] = [s for s in _static()["steps"] if s["id"] in ("layouts", "approval")]
        with_commit = _logo_tool()
        with_commit["steps"][0]["commit"] = _step("logo-kit")["commit"]
        for case, definition in (("builtin", with_builtin), ("approval", with_approval), ("commit", with_commit)):
            with self.subTest(case=case):
                self.write_definition(definition)
                with self.assertRaises(UsageError):
                    workflow.load_definition("logo-tool")

    def test_a_tool_may_declare_options(self):
        self.assertEqual([o["key"] for o in workflow.load_definition("pair-tool")["options"]], ["depth"])

    def test_the_same_blocks_stay_valid_in_a_project_workflow_with_a_commit(self):
        self.assertIn("commit", _step("logo-kit"))
        self.assertEqual(workflow.load_definition("static-site")["name"], "static-site")


class ListKindTest(ToolFixture):
    def test_with_no_kind_only_project_workflows_are_listed_as_before(self):
        names = [w["name"] for w in workflow.list_workflows()]
        self.assertEqual(names, ["static-site"])
        self.assertEqual([w["name"] for w in workflow.list_workflows("project")], names)

    def test_kind_tool_lists_the_tools_with_the_same_entry_shape(self):
        tools = workflow.list_workflows("tool")
        self.assertEqual([w["name"] for w in tools], ["logo-tool", "pair-tool"])
        project_entry = workflow.list_workflows()[0]
        self.assertEqual(set(tools[0]), set(project_entry))

    def test_every_entry_carries_its_kind(self):
        self.assertEqual({w["kind"] for w in workflow.list_workflows()}, {"project"})
        self.assertEqual({w["kind"] for w in workflow.list_workflows("tool")}, {"tool"})

    def test_an_unknown_kind_is_a_usage_error(self):
        with self.assertRaises(UsageError):
            workflow.list_workflows("plugin")

    def test_the_cli_list_takes_kind(self):
        parser = cli.build_parser()
        self.assertEqual(parser.parse_args(["workflow", "list", "--kind", "tool"]).kind, "tool")
        self.assertIsNone(parser.parse_args(["workflow", "list"]).kind)
        with self.assertRaises(UsageError):
            parser.parse_args(["workflow", "list", "--kind", "plugin"])
        args = parser.parse_args(["workflow", "list", "--kind", "tool"])
        result, _ = cli.cmd_workflow_list(args, None)
        self.assertEqual([w["name"] for w in result["workflows"]], ["logo-tool", "pair-tool"])


class ToolPreflightTest(ToolFixture):
    def test_the_checks_come_in_the_contract_order(self):
        report = self.preflight()
        self.assertEqual(self.check_ids(report), TOOL_PREFLIGHT_ORDER)
        self.assertTrue(report["ready"], report["checks"])

    def test_options_sit_after_the_inputs_when_declared(self):
        report = self.preflight("pair-tool", inputs={"briefing": ["client-inputs/briefing/a.pdf"]})
        self.assertEqual(self.check_ids(report), ["folder", "idle", "input:briefing", "options", "provider",
                                                  "provider-auth", "provider-bound", "core", "git"])

    def test_no_repository_visibility_or_project_step_check_is_asked(self):
        ids = self.check_ids(self.preflight())
        for gone in ("repository", "visibility", "github", "git-identity"):
            self.assertNotIn(gone, ids)

    def test_an_unbound_folder_fails_the_folder_check_with_the_bind_command(self):
        loose = self.tmp / "loose"
        loose.mkdir()
        report = workflow.preflight(loose, "logo-tool", provider="claude", inputs=INPUTS,
                                    seams=FakeSeams(loose).namespace)
        folder = report["checks"][0]
        self.assertEqual((folder["id"], folder["ok"]), ("folder", False))
        self.assertIn("devteam bind", folder["fix"])
        self.assertFalse(report["ready"])

    def test_a_folder_bound_elsewhere_in_the_machine_but_without_a_manifest_fails(self):
        jsonio.write_json_atomic(bind.manifest_file(self.bound["project_id"]), {})
        self.assertFalse(self.preflight()["checks"][0]["ok"])

    def test_a_live_run_fails_the_idle_check(self):
        with mock.patch.object(workflow, "live_run", return_value={"pid": 4242, "host": "h", "path": "p"}):
            report = self.preflight()
        idle = next(c for c in report["checks"] if c["id"] == "idle")
        self.assertFalse(idle["ok"])
        self.assertFalse(report["ready"])

    def test_a_folder_that_is_not_a_git_work_tree_fails_the_git_check(self):
        with mock.patch.object(subprocess, "run", return_value=subprocess.CompletedProcess([], 128, "", "no")):
            report = self.preflight()
        self.assertFalse(next(c for c in report["checks"] if c["id"] == "git")["ok"])

    def test_a_failed_check_names_its_reason_and_a_passed_one_has_none(self):
        """The app maps a check by id and reason: the codes are part of the ``--json`` contract."""
        def reasons(report):
            return {c["id"]: c["reason"] for c in report["checks"] if "reason" in c}

        self.set_bound_providers(providers.ALL_PROVIDERS)
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                self.assertEqual(reasons(self.preflight(provider=provider)), {})
                self.set_bound_providers([p for p in providers.ALL_PROVIDERS if p != provider])
                with mock.patch.object(subprocess, "run",
                                       return_value=subprocess.CompletedProcess([], 128, "", "no")):
                    found = reasons(self.preflight(provider=provider))
                self.assertEqual(found, {"provider-bound": "provider-unbound", "git": "no-git"})
                self.set_bound_providers(providers.ALL_PROVIDERS)
        jsonio.write_json_atomic(bind.manifest_file(self.bound["project_id"]), {})
        self.assertEqual(self.preflight()["checks"][0]["reason"], "unbound")

    def test_every_provider_has_a_case(self):
        self.assertEqual(set(BIND_COMMAND), set(providers.ALL_PROVIDERS))

    def test_provider_bound_is_asked_for_every_provider(self):
        """[spec:app-tools#S12]"""
        for provider in providers.ALL_PROVIDERS:
            others = [p for p in providers.ALL_PROVIDERS if p != provider]
            with self.subTest(provider=provider, bound=True):
                self.set_bound_providers([provider])
                report = self.preflight(provider=provider)
                bound = next(c for c in report["checks"] if c["id"] == "provider-bound")
                self.assertTrue(bound["ok"])
                self.assertEqual(self.check_ids(report), TOOL_PREFLIGHT_ORDER)
            with self.subTest(provider=provider, bound=False):
                self.set_bound_providers(others)
                report = self.preflight(provider=provider)
                bound = next(c for c in report["checks"] if c["id"] == "provider-bound")
                self.assertFalse(bound["ok"])
                self.assertEqual(bound["command"], "devteam bind {} {}".format(self.root, BIND_COMMAND[provider]))
                self.assertFalse(report["ready"])

    def test_the_provider_checks_run_for_every_provider(self):
        """[spec:app-tools#S12]"""
        self.set_bound_providers(providers.ALL_PROVIDERS)
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                seams = FakeSeams(self.root)
                seams.signin = {"ok": False, "message": "sign in", "fix": "log in", "command": "x login"}
                report = self.preflight(provider=provider, seams=seams)
                auth = next(c for c in report["checks"] if c["id"] == "provider-auth")
                self.assertFalse(auth["ok"])
                self.assertEqual(seams.asked_commands, ["logo-kit"])

    def test_no_provider_means_no_provider_bound_check(self):
        ids = self.check_ids(self.preflight(provider=None))
        self.assertIn("provider", ids)
        self.assertNotIn("provider-bound", ids)

    def test_a_project_workflow_still_gets_its_own_checks(self):
        ids = self.check_ids(workflow.preflight(self.root, "static-site", provider="claude", repository="a/b",
                                                inputs=INPUTS, seams=FakeSeams(self.root).namespace))
        self.assertNotIn("idle", ids)
        self.assertNotIn("provider-bound", ids)
        self.assertNotIn("git", ids)


class ToolRepositoryFlagsTest(ToolFixture):
    FLAGS = ({"repository": "acme/site"}, {"visibility": "public"}, {"visibility": "private"}, {"mode": "link"})

    def test_preflight_refuses_each_flag(self):
        for flags in self.FLAGS:
            with self.subTest(flags=flags), self.assertRaises(UsageError):
                self.preflight(**flags)

    def test_run_refuses_each_flag_before_anything_starts(self):
        for flags in self.FLAGS:
            with self.subTest(flags=flags):
                seams = FakeSeams(self.root)
                with self.assertRaises(UsageError):
                    self.run_tool(seams=seams, **flags)
                self.assertEqual(seams.calls, [])
                self.assertEqual(self.events, [])
                self.assertFalse(self.tool_record_path().exists())

    def test_the_cli_commands_raise_the_usage_error_that_exits_2(self):
        parser = cli.build_parser()
        base = ["workflow", "preflight", "logo-tool", "--path", str(self.root), "--provider", "claude"]
        for extra in (["--repo", "a/b"], ["--visibility", "public"], ["--mode", "link"]):
            with self.subTest(extra=extra), self.assertRaises(UsageError):
                cli.cmd_workflow_preflight(parser.parse_args(base + extra), None)

    def test_a_project_workflow_still_defaults_to_private(self):
        parser = cli.build_parser()
        args = parser.parse_args(["workflow", "preflight", "static-site", "--path", str(self.root)])
        self.assertIsNone(args.visibility)


class ToolRunTest(ToolFixture):
    def test_a_tool_run_streams_kind_steps_and_end_and_never_runs_a_project_step(self):
        seams, result = self.run_tool()
        self.assertEqual((result["reason"], result["failed_step"]), ("completed", None))
        self.assertEqual(self.events[0]["event"], "run")
        self.assertEqual(self.events[0]["kind"], "tool")
        self.assertEqual([s["id"] for s in self.events[0]["steps"]], ["logo-kit"])
        self.assertNotIn("project", seams.calls)
        self.assertEqual(seams.commits, [], "the engine never commits for a tool")
        self.assertEqual(self.events[-1]["event"], "end")

    def test_a_project_run_stays_exactly_as_before(self):
        self.assertNotIn("written", self.make_project_record())
        # A project run starts in an empty folder, which this bound project is not: the stream it would
        # emit is the engine's own, so this checks the fields a tool run adds are absent from it.
        folder = self.tmp / "fresh-site"
        folder.mkdir()
        seams = FakeSeams(folder)
        stop = workflow.StopFlag()
        seams.stop = stop
        with mock.patch.object(workflow, "_is_bound", return_value=True):
            workflow.run(folder, "static-site", provider="claude", repository="acme/site", inputs=INPUTS,
                         emit=self.events.append, should_stop=stop, seams=seams.namespace)
        self.assertNotIn("kind", self.events[0])
        self.assertEqual(set(self.events[-1]), {"event", "reason", "failed_step", "stop_cause"})

    def test_end_and_the_record_list_what_was_written(self):
        """[spec:app-tools#S11] the briefing, then the guide: both listed as results."""
        _, _ = self.run_tool("pair-tool", inputs={"briefing": ["client-inputs/briefing/a.pdf"]})
        expected = [workflow._artifact_path(self.root, a)
                    for step in workflow.load_definition("pair-tool")["steps"] for a in step["artifacts"]]
        end = self.events[-1]
        self.assertEqual(end["event"], "end")
        self.assertEqual(end["written"], expected)
        record = json.loads(self.tool_record_path("pair-tool").read_text(encoding="utf-8"))
        self.assertEqual(record["written"], expected)
        before_end = self.events[-2]
        self.assertEqual((before_end["event"], before_end["level"]), ("activity", "info"))
        for path in expected:
            self.assertIn(path, before_end["message"])

    def test_hidden_artifacts_are_listed_too(self):
        self.run_tool()
        written = self.events[-1]["written"]
        hidden = [a for a in workflow.load_definition("logo-tool")["steps"][0]["artifacts"] if a.get("show") is False]
        self.assertTrue(hidden)
        for item in hidden:
            self.assertIn(workflow._artifact_path(self.root, item), written)

    def test_only_steps_that_ended_done_are_listed(self):
        seams = FakeSeams(self.root, results={"seo-guide": {"status": "failed", "message": "nope"}})
        _, result = self.run_tool("pair-tool", seams=seams, inputs={"briefing": ["client-inputs/briefing/a.pdf"]})
        self.assertEqual((result["reason"], result["failed_step"]), ("failed", "seo-guide"))
        briefing = workflow._artifact_path(self.root, workflow.load_definition("pair-tool")["steps"][0]["artifacts"][0])
        self.assertEqual(self.events[-1]["written"], [briefing])

    def test_a_run_that_wrote_nothing_has_an_empty_list_and_no_activity_line(self):
        seams = FakeSeams(self.root, results={"logo-kit": {"status": "failed", "message": "nope"}})
        self.run_tool(seams=seams)
        self.assertEqual(self.events[-1]["written"], [])
        self.assertNotEqual(self.events[-2].get("message", "")[:7], "Written")

    def test_the_tool_record_has_no_repository_visibility_or_mode(self):
        self.run_tool()
        record = json.loads(self.tool_record_path().read_text(encoding="utf-8"))
        self.assertEqual((record["workflow"], record["status"], record["schema"]), ("logo-tool", "completed", 1))
        self.assertEqual((record["repository"], record["visibility"], record["mode"]), (None, None, None))

    def test_resume_continues_the_tools_own_record(self):
        first = FakeSeams(self.root, results={"seo-guide": {"status": "failed", "message": "nope"}})
        self.run_tool("pair-tool", seams=first, inputs={"briefing": ["client-inputs/briefing/a.pdf"]})
        self.events.clear()
        second, result = self.run_tool("pair-tool", resume=True, inputs=None)
        self.assertEqual(result["reason"], "completed")
        ran = [c[0] for c in second.calls if isinstance(c, tuple)]
        self.assertEqual(ran, ["seo-guide"], "the step that was done stays done")
        record = json.loads(self.tool_record_path("pair-tool").read_text(encoding="utf-8"))
        self.assertEqual(len(record["written"]), 2)

    def test_a_resume_of_a_tool_ignores_the_projects_own_record(self):
        self.make_project_record()
        _, result = self.run_tool(resume=True)
        self.assertEqual(result["reason"], "completed")
        self.assertEqual(self.events[0]["kind"], "tool")

    def test_a_tool_cannot_start_in_a_folder_that_is_not_bound(self):
        loose = self.tmp / "loose"
        loose.mkdir()
        with self.assertRaises(UsageError):
            workflow.run(loose, "logo-tool", provider="claude", repository=None, inputs=INPUTS,
                         seams=FakeSeams(loose).namespace)


class ToolRecordIsolationTest(ToolFixture):
    """S8: a tool run leaves the project's own workflow-run.json byte for byte as it was."""

    def test_workflow_run_json_is_byte_identical_after_a_tool_run(self):
        """[spec:app-tools#S8]"""
        self.make_project_record()
        before = self.project_record_path().read_bytes()
        self.run_tool()
        self.run_tool("pair-tool", inputs={"briefing": ["client-inputs/briefing/a.pdf"]})
        self.assertEqual(self.project_record_path().read_bytes(), before)
        self.assertTrue(self.tool_record_path().is_file())
        self.assertTrue(self.tool_record_path("pair-tool").is_file())

    def test_a_tool_run_creates_no_project_record(self):
        self.run_tool()
        self.assertFalse(self.project_record_path().exists())

    def test_the_record_directory_is_machine_local(self):
        self.assertTrue(paths.is_machine_local_record("tool-runs"))
        self.assertTrue(paths.path_is_machine_local("tool-runs/logo-tool.json"))
        self.assertIn("tool-runs", paths.MACHINE_LOCAL_RECORDS)


class ToolLockTest(ToolFixture):
    """S9: one run lock per project, shared by projects' runs and tools'."""

    def hold_run_lock(self):
        code = (
            "import sys; sys.path.insert(0, %r); from devteam import lock, workflow; "
            "held = lock.store_lock(workflow.run_lock_name(sys.argv[1]), timeout=0); held.acquire(); "
            "print('held', flush=True); sys.stdin.read(); held.release()" % str(Path(workflow.__file__).resolve().parent.parent)
        )
        proc = subprocess.Popen([sys.executable, "-c", code, str(self.root)], stdin=subprocess.PIPE,
                                stdout=subprocess.PIPE, text=True)
        self.assertEqual(proc.stdout.readline().strip(), "held")

        def release():
            proc.stdin.close()
            proc.wait(timeout=20)
            proc.stdout.close()

        self.addCleanup(lambda: proc.poll() is None and release())
        return release

    def test_a_tool_run_holds_the_projects_run_lock(self):
        seen = []

        def mutate(cwd):
            seen.append(lock.store_lock(workflow.run_lock_name(self.root), timeout=0).holder())

        self.run_tool(seams=FakeSeams(self.root, mutate={"logo-kit": mutate}))
        self.assertIsNotNone(seen[0])
        self.assertIsNone(workflow.live_run(self.root))

    def test_another_run_in_the_project_blocks_a_tool_and_its_idle_check(self):
        release = self.hold_run_lock()
        self.assertIsNotNone(workflow.live_run(self.root))
        idle = next(c for c in self.preflight()["checks"] if c["id"] == "idle")
        self.assertFalse(idle["ok"])
        with self.assertRaises(ConflictError):
            self.run_tool()
        with self.assertRaises(ConflictError) as caught:
            workflow.refuse_while_running(self.root, "synced")
        self.assertEqual(caught.exception.details["reason"], workflow.WORKFLOW_RUNNING_REASON)
        release()
        self.assertTrue(next(c for c in self.preflight()["checks"] if c["id"] == "idle")["ok"])

    def test_bind_sync_are_refused_while_a_tool_holds_the_lock(self):
        release = self.hold_run_lock()
        with self.assertRaises(ConflictError):
            bind.sync_project(self.bound["project_id"])
        release()


class WorkflowSelectorTest(ToolFixture):
    BRIEF = {"briefing": ["client-inputs/briefing/a.pdf"]}

    def test_status_reads_the_tools_record_when_named(self):
        self.run_tool("pair-tool", inputs=self.BRIEF)
        self.assertEqual(workflow.status(self.root, "pair-tool")["run"]["workflow"], "pair-tool")
        self.assertEqual(workflow.status(self.root, "pair-tool")["run"]["written"][0].split("/")[-1][-3:], ".md")
        self.assertEqual(workflow.status(self.root), {"run": None}, "without the flag the project record is read")
        self.assertEqual(workflow.status(self.root, "logo-tool"), {"run": None})

    def test_a_project_workflow_name_reads_workflow_run_json_only_when_it_matches(self):
        self.make_project_record()
        self.assertEqual(workflow.status(self.root, "static-site")["run"]["workflow"], "static-site")
        self.assertEqual(workflow.status(self.root)["run"]["workflow"], "static-site")
        record = json.loads(self.project_record_path().read_text(encoding="utf-8"))
        record["workflow"] = "other"
        self.project_record_path().write_text(json.dumps(record), encoding="utf-8")
        self.assertEqual(workflow.status(self.root, "static-site"), {"run": None})

    def test_an_unknown_workflow_name_is_a_usage_error(self):
        with self.assertRaises(UsageError):
            workflow.status(self.root, "no-such-tool")

    def test_artifact_reads_through_the_tools_record(self):
        self.run_tool("pair-tool", inputs=self.BRIEF)
        found = workflow.artifact(self.root, "briefing", "pair-tool")
        self.assertEqual(found["status"], "done")
        self.assertEqual([a["key"] for a in found["artifacts"]], ["client-briefing"])
        with self.assertRaises(UsageError):
            workflow.artifact(self.root, "briefing")

    def test_export_selects_the_tools_record_too(self):
        self.run_tool("pair-tool", inputs=self.BRIEF)
        target = str(self.tmp / "out.zip")
        with self.assertRaises(UsageError) as chosen:
            workflow.export(self.root, "briefing", target, workflow_name="pair-tool")
        self.assertIn("no directory artifact", chosen.exception.message)
        with self.assertRaises(UsageError) as unselected:
            workflow.export(self.root, "briefing", target)
        self.assertIn("no workflow run is recorded", unselected.exception.message)

    def test_the_cli_commands_take_workflow_and_status_all_refuses_it(self):
        parser = cli.build_parser()
        for command, extra in (("status", []), ("artifact", ["briefing"]), ("export", ["briefing", "--to", "/x"])):
            with self.subTest(command=command):
                args = parser.parse_args(["workflow", command, *extra, "--workflow", "pair-tool"])
                self.assertEqual(args.workflow, "pair-tool")
                self.assertIsNone(parser.parse_args(["workflow", command, *extra]).workflow)
        with self.assertRaises(UsageError):
            cli.cmd_workflow_status(parser.parse_args(["workflow", "status", "--all", "--workflow", "pair-tool"]), None)

    def test_status_all_still_reads_project_workflows_only(self):
        self.run_tool()
        from devteam import registry

        self.assertEqual(workflow.status_all(registry.entries()), {"runs": []})


if __name__ == "__main__":
    unittest.main()
