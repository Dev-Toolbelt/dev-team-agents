"""The workflow engine: definitions, argument expansion, the event stream and the run record (ADR-0073)."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import textwrap
import time
import unittest
import zipfile
from unittest import mock
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent))

from devteam_support import StoreTestCase, make_git_project, rmtree  # noqa: E402

from devteam import bind, lock, paths, project, project_step, workflow  # noqa: E402
from devteam.errors import ConflictError, EnvError, UsageError  # noqa: E402

INPUTS = {"briefing": ["client-inputs/briefing/brief.pdf"], "logo-reference": ["client-inputs/logo-reference/a.pdf", "client-inputs/logo-reference/b.PNG"]}
#: The steps up to the approval, where a run without an answer stops (ADR-0086).
BEFORE_APPROVAL = ["project", "briefing", "seo-guide", "content-map", "logo-kit", "design-system", "og-image", "layouts"]
ALL_STEPS = BEFORE_APPROVAL + ["approval", "prototype", "site-plan"]
#: The engine's commits before the logo kit step, and every commit up to the approval (ADR-0122).
BEFORE_KIT_COMMITS = ["docs(product): add the client briefing", "docs(product): add the SEO guide",
                      "docs(product): add the content map"]
COMMITS_BEFORE_APPROVAL = BEFORE_KIT_COMMITS + [
    "feat(brand): add the logo kit", "docs(design): add the design system", "feat(brand): add the social share image",
    "feat(design): add the layout proposals"]
#: What the layout step writes for the approval step to offer.
DIRECTIONS = json.dumps({"schema": 1, "directions": [
    {"id": "a", "label": "Editorial", "thesis": "Large type and calm rhythm.", "folder": "direction-a"},
    {"id": "b", "label": "Bold grid", "thesis": "Dense cards and strong color.", "folder": "direction-b"},
    {"id": "c", "label": "Story", "thesis": "One long narrative scroll.", "folder": "direction-c"},
]})


class FakeSeams:
    """Injected seams that follow the real interfaces.

    ``results`` maps a command to its ``run_command`` result. ``mutate`` maps a command to a callable
    run while that command "executes". ``origin`` is the repository the folder's ``origin`` points at:
    the repository check fails once the folder has commits unless it matches ``ctx.repository``,
    as the real check does.
    """

    def __init__(self, root, results=None, project_error=None, stop_during=None, checks=None, write_docs=True,
                 mutate=None, origin=None):
        self.calls = []
        self.root = Path(root)
        self.write_docs = write_docs
        self.results = results or {}
        self.stop = None
        self.stop_during = stop_during
        self.mutate = mutate or {}
        self.origin = origin
        self.has_commits = False
        self.commits = []
        self.commit_result = {"committed": True, "pushed": True, "skipped": [], "error": None}
        self.commit_error = None
        self.project_return = None
        self.profiles = {}
        self.outputs = {}
        self.seen_repositories = []
        self.seen_modes = []
        self.binder = None
        self.commit_limits = []
        #: What the tool answers about its own sign-in.
        self.signin = {"ok": True, "message": "signed in", "fix": None, "command": None}
        #: What the installed core answers about the workflow's commands.
        self.core = {"ok": True, "message": "can run", "fix": None, "command": None}
        self.asked_commands = None
        #: The branch tip the fake repository reports; a `mutate` may move it.
        self.head = "c0ffee"
        #: What `still_ignored` answers, call by call; the last answer repeats.
        self.ignored = [True]
        outer = self

        class ProjectStep:
            @staticmethod
            def run(ctx, emit, should_stop):
                outer.calls.append("project")
                outer.seen_modes.append(ctx.mode)
                if project_error:
                    raise project_error
                emit({"event": "substep", "id": "folder", "title": "Folder", "status": "done", "message": None})
                if outer.binder:
                    outer.binder(ctx.root)
                outer.has_commits = True
                outer.origin = ctx.repository
                if outer.project_return == "stopped":
                    return "stopped"
                ctx.record.save()
                return None

            @staticmethod
            def preflight_checks(ctx):
                outer.seen_repositories.append(ctx.repository)
                found = list(checks or [])
                if outer.has_commits and outer.origin != ctx.repository:
                    found.append({"id": "repository", "ok": False, "message": "has commits", "fix": "choose another"})
                return found

            @staticmethod
            def head(r):
                return outer.head

            file_digests = staticmethod(project_step.file_digests)

            @staticmethod
            def commit_paths(ctx, paths, message, emit, allow_extensions=None, max_file_bytes=None,
                             forbid_copies_of=None, max_files=None, max_text_bytes=None, html=None, only=None):
                outer.commits.append({"paths": list(paths), "message": message, "allow_extensions": allow_extensions,
                                      "max_file_bytes": max_file_bytes, "forbid_copies_of": forbid_copies_of, "html": html})
                outer.commit_limits.append({"max_files": max_files, "max_text_bytes": max_text_bytes})
                if only is not None:
                    outer.commits[-1]["only"] = sorted(only)
                if outer.commit_error:
                    raise outer.commit_error
                return dict(outer.commit_result)

        class Headless:
            @staticmethod
            def capability(provider, root=None):
                return {"provider": provider, "headless": provider != "nope", "why": None if provider != "nope" else "no mode"}

            @staticmethod
            def signin(provider, root=None):
                return dict(outer.signin)

            @staticmethod
            def unattended_support(commands, root=None):
                outer.asked_commands = list(commands)
                outer.asked_root = root
                return dict(outer.core)

            @staticmethod
            def run_command(provider, command, args, cwd, emit, should_stop, profile=None, outputs=None):
                outer.calls.append((command, args))
                outer.outputs[command] = outputs
                outer.profiles[command] = profile
                emit({"event": "activity", "message": "ran " + command, "level": "info"})
                if command in outer.mutate:
                    outer.mutate[command](Path(cwd))
                if outer.stop_during == command:
                    outer.stop.set("stdin-closed")
                result = outer.results.get(command, {"status": "done", "message": None})
                if outer.write_docs and result["status"] == "done":
                    for step in workflow.load_definition("static-site")["steps"]:
                        if step.get("command") == command:
                            for artifact in step.get("artifacts") or []:
                                path = outer.root / workflow._artifact_path(outer.root, artifact)
                                if not path.suffix:
                                    path.mkdir(parents=True, exist_ok=True)
                                    continue
                                path.parent.mkdir(parents=True, exist_ok=True)
                                path.write_text(DIRECTIONS if path.name == "layout-directions.json" else "x")
                return result

        class Inputs:
            @staticmethod
            def inputs_dir(r):
                return Path(r) / "client-inputs"

            @staticmethod
            def check(definition, inputs):
                return [{"id": "inputs:" + i["key"], "ok": len(inputs.get(i["key"], [])) >= i.get("min", 0),
                         "message": i["key"], "fix": None} for i in definition["inputs"]]

            @staticmethod
            def intake(r, definition, inputs, emit):
                outer.calls.append("intake")
                return INPUTS

            @staticmethod
            def still_ignored(r):
                return outer.ignored.pop(0) if len(outer.ignored) > 1 else outer.ignored[0]

        self.namespace = SimpleNamespace(project_step=ProjectStep, headless=Headless, inputs=Inputs)


def _bind(root):
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    return root


class EstimatesTest(unittest.TestCase):
    def test_each_step_shows_the_time_the_request_gave_it(self):
        steps = workflow.load_definition("static-site")["steps"]
        self.assertEqual([(s["id"], s.get("approx_minutes")) for s in steps],
                         [("project", None), ("briefing", 5), ("seo-guide", 5), ("content-map", 5), ("logo-kit", 15),
                          ("design-system", 3), ("og-image", 5), ("layouts", 20), ("approval", None), ("prototype", 20),
                          ("site-plan", 10)])


class OgImageStepTest(unittest.TestCase):
    """The share image is drawn from the kit master and the design system, before the layouts use it."""

    def setUp(self):
        self.steps = workflow.load_definition("static-site")["steps"]
        self.ids = [s["id"] for s in self.steps]
        self.step = self.steps[self.ids.index("og-image")]

    def test_the_step_sits_after_the_design_system_and_before_the_layouts(self):
        self.assertEqual(self.ids.index("og-image"), self.ids.index("design-system") + 1)
        self.assertEqual(self.ids.index("og-image") + 1, self.ids.index("layouts"))
        self.assertEqual((self.step["kind"], self.step["command"], self.step.get("profile")), ("command", "og-image", "max"))

    def test_args_are_the_kit_master_and_three_documents(self):
        self.assertEqual(self.step["args"], ["{inside:logo-kit:logo-principal.svg}", "{doc:design-system-full}",
                                             "{doc:client-briefing}", "{doc:seo-guide}"])

    def test_the_image_is_shown_and_its_tags_and_source_are_required_but_hidden(self):
        by_key = {a["key"]: a for a in self.step["artifacts"]}
        self.assertEqual(list(by_key), ["og-image", "og-image-png", "og-tags", "og-image-source"])
        self.assertEqual({k: (a["beside"], a["path"], a.get("show", True)) for k, a in by_key.items()},
                         {"og-image": ("brand-guide", "og-image", True),
                          "og-image-png": ("brand-guide", "og-image/og-image.png", False),
                          "og-tags": ("brand-guide", "og-image/og-tags.html", False),
                          "og-image-source": ("brand-guide", "og-image/og-image.svg", False)})

    def test_the_commit_takes_the_folder_with_png_svg_and_html_only(self):
        self.assertEqual(self.step["commit"], {
            "message": "feat(brand): add the social share image", "paths": ["{beside:brand-guide:og-image}"],
            "extensions": ["png", "svg", "html"], "html": "meta-tags", "max_file_bytes": 1048576, "max_files": 5})


class SeoGuideStepTest(unittest.TestCase):
    """The guide is written from the briefing and read by the layouts, so it sits between them."""

    def test_the_step_reads_the_briefing_document_and_must_leave_the_guide(self):
        steps = workflow.load_definition("static-site")["steps"]
        ids = [s["id"] for s in steps]
        self.assertLess(ids.index("briefing"), ids.index("seo-guide"))
        self.assertLess(ids.index("seo-guide"), ids.index("layouts"))
        step = steps[ids.index("seo-guide")]
        self.assertEqual((step["kind"], step["command"]), ("command", "seo-guide"))
        self.assertEqual(step["args"], ["{doc:client-briefing}"])
        self.assertEqual(step["artifacts"], [{"doc": "seo-guide"}])
        self.assertEqual(step["commit"]["paths"], ["{doc:seo-guide}"])
        args = workflow.expand_args(step["args"], {}, "in", {"client-briefing": "docs/product/briefing.md"}.get)
        self.assertEqual(args, ["docs/product/briefing.md"])

    def test_both_documents_have_a_path_under_every_docs_layout(self):
        from devteam_support import REPO_ROOT

        layouts = json.loads((Path(REPO_ROOT) / "scripts" / "lib" / "doc-layouts.json").read_text(encoding="utf-8"))
        for key in ("client-briefing", "seo-guide"):
            for layout in layouts["layouts"]:
                with self.subTest(key=key, layout=layout):
                    self.assertTrue(layouts["docs"][key][layout], "a step that names this document needs a path for it")


class ListedExtensionsTest(unittest.TestCase):
    def test_the_list_offers_legacy_word_only_where_this_machine_can_read_it(self):
        from devteam import inputs

        def briefing_extensions():
            listed = next(w for w in workflow.list_workflows() if w["name"] == "static-site")
            return next(i for i in listed["inputs"] if "docx" in i["extensions"])["extensions"]

        with mock.patch.object(inputs, "_textutil_available", lambda: True):
            self.assertIn("doc", briefing_extensions())
        with mock.patch.object(inputs, "_textutil_available", lambda: False):
            self.assertNotIn("doc", briefing_extensions())


class BrokenDefinitionListTest(unittest.TestCase):
    """One definition that cannot load is reported, never a reason to list nothing."""

    def setUp(self):
        self.defs = Path(tempfile.mkdtemp(prefix="wf-defs-"))
        self.addCleanup(rmtree, self.defs)
        good = json.loads((Path(workflow.WORKFLOWS_DIR) / "logo-kit.json").read_text(encoding="utf-8"))
        self.write("logo-kit", good)
        self.write("seo-guide", dict(good, name="seo-guide"))
        patcher = mock.patch.object(workflow, "WORKFLOWS_DIR", self.defs)
        patcher.start()
        self.addCleanup(patcher.stop)

    def write(self, name, data):
        (self.defs / "{}.json".format(name)).write_text(json.dumps(data), encoding="utf-8")

    def test_the_valid_definitions_are_listed_and_the_broken_one_is_a_problem(self):
        self.write("broken", {"name": "other"})
        summaries, problems = workflow.list_workflows_report("project")
        self.assertEqual(summaries, [])
        self.assertEqual([p["name"] for p in problems], ["broken"])
        self.assertIn("malformed", problems[0]["message"])
        summaries, problems = workflow.list_workflows_report("tool")
        self.assertEqual(sorted(w["name"] for w in summaries), ["logo-kit", "seo-guide"])
        self.assertEqual(problems, [])

    def test_a_broken_definition_is_reported_only_under_its_own_kind(self):
        self.write("broken", {"name": "broken", "kind": "project", "steps": "x"})
        self.assertEqual(workflow.list_workflows_report("tool")[1], [])
        self.assertEqual([p["name"] for p in workflow.list_workflows_report("project")[1]], ["broken"])

    def test_an_unparseable_file_is_a_problem_and_does_not_stop_the_list(self):
        (self.defs / "garbled.json").write_text("{", encoding="utf-8")
        summaries, problems = workflow.list_workflows_report("tool")
        self.assertEqual(len(summaries), 2)
        self.assertEqual([p["name"] for p in problems], ["garbled"])

    def test_list_workflows_still_returns_only_the_summaries(self):
        self.write("broken", {"name": "other"})
        self.assertEqual(sorted(w["name"] for w in workflow.list_workflows("tool")), ["logo-kit", "seo-guide"])

    def test_loading_the_broken_definition_itself_still_fails(self):
        self.write("broken", {"name": "other"})
        with self.assertRaises(UsageError):
            workflow.load_definition("broken")

    def test_the_json_output_adds_problems_and_keeps_every_other_key(self):
        import io

        from devteam import cli as cli_module
        from devteam.output import Emitter

        self.write("broken", {"name": "other"})
        err = io.StringIO()
        result, _ = cli_module.cmd_workflow_list(SimpleNamespace(kind=None), Emitter(as_json=True, stderr=err))
        self.assertEqual(set(result), {"workflows", "features", "problems"})
        self.assertEqual(result["problems"][0]["name"], "broken")
        self.assertIn("broken", err.getvalue())

    def _main(self, *argv):
        import io

        from devteam import cli as cli_module

        out, err = io.StringIO(), io.StringIO()
        with mock.patch.dict(os.environ, {"DEVTEAM_HOME": str(self.defs / "home")}):
            code = cli_module.main(list(argv), stdout=out, stderr=err)
        return code, out.getvalue(), err.getvalue()

    def test_through_main_a_problem_exits_1_with_the_valid_workflows_and_the_problems(self):
        self.write("broken", {"name": "other", "kind": "tool"})
        code, out, err = self._main("workflow", "list", "--kind", "tool", "--json")
        body = json.loads(out)
        self.assertEqual(code, 1)
        self.assertFalse(body["ok"])
        self.assertEqual(sorted(w["name"] for w in body["workflows"]), ["logo-kit", "seo-guide"])
        self.assertEqual([p["name"] for p in body["problems"]], ["broken"])
        self.assertIn("broken", err)

    def test_through_main_a_clean_listing_exits_0_with_no_problems_key(self):
        code, out, _ = self._main("workflow", "list", "--kind", "tool", "--json")
        body = json.loads(out)
        self.assertEqual(code, 0)
        self.assertTrue(body["ok"])
        self.assertNotIn("problems", body)

    def test_the_warning_carries_no_control_character(self):
        import io

        from devteam import cli as cli_module
        from devteam.output import Emitter

        self.write("broken", {"name": "other"})
        with mock.patch.object(workflow, "list_workflows_report", return_value=(
                [], [{"name": "a\x1b[31mb\x07", "message": "bad\x1b]0;x\x07\rtext\x00"}])):
            err = io.StringIO()
            cli_module.cmd_workflow_list(SimpleNamespace(kind=None), Emitter(as_json=True, stderr=err))
        text = err.getvalue()
        self.assertFalse([c for c in text if ord(c) < 32 and c != "\n"], repr(text))

    def test_a_definition_that_is_not_utf8_is_a_problem(self):
        (self.defs / "wide.json").write_bytes('{"name": "wide"}'.encode("utf-16"))
        summaries, problems = workflow.list_workflows_report("project")
        self.assertEqual([p["name"] for p in problems], ["wide"])
        with self.assertRaises(EnvError):
            workflow.load_definition("wide")

    def test_a_field_of_the_wrong_type_is_a_problem_not_a_crash(self):
        good = json.loads((self.defs / "logo-kit.json").read_text(encoding="utf-8"))
        cases = {
            "inputs-int": dict(good, name="inputs-int", inputs=5),
            "steps-str": dict(good, name="steps-str", steps="x"),
            "options-int": dict(good, name="options-int", options=3),
        }
        artifact_step = json.loads(json.dumps(good))
        for step in artifact_step["steps"]:
            step["artifacts"] = [{"key": "x", "doc": []}]
        cases["doc-list"] = dict(artifact_step, name="doc-list")
        for name, data in cases.items():
            self.write(name, data)
        summaries, problems = workflow.list_workflows_report("tool")
        self.assertEqual(sorted(w["name"] for w in summaries), ["logo-kit", "seo-guide"])
        self.assertEqual(sorted(p["name"] for p in problems), sorted(cases))
        for name in cases:
            with self.assertRaises(UsageError, msg=name):
                workflow.load_definition(name)

    def test_a_clean_listing_has_no_problems_key(self):
        from devteam import cli as cli_module
        from devteam.output import Emitter

        result, _ = cli_module.cmd_workflow_list(SimpleNamespace(kind="tool"), Emitter(as_json=True))
        self.assertEqual(set(result), {"workflows", "features"})


class DefinitionTest(unittest.TestCase):
    def test_static_site_loads_with_its_steps(self):
        definition = workflow.load_definition("static-site")
        self.assertEqual([s["id"] for s in definition["steps"]], ALL_STEPS)
        self.assertEqual([i["key"] for i in definition["inputs"]], ["briefing", "logo-reference"])

    def test_list_workflows_exposes_the_app_menu_shape(self):
        item = next(w for w in workflow.list_workflows() if w["name"] == "static-site")
        self.assertEqual(set(item["steps"][0]), {"id", "title", "approx_minutes", "kind"})
        self.assertEqual(set(item["inputs"][0]), {"key", "label", "min", "extensions"})

    def test_unknown_and_malformed_names_are_usage_errors(self):
        for name in ("nope", "../x", "Static"):
            with self.assertRaises(UsageError):
                workflow.load_definition(name)

    def test_expand_args_placeholders(self):
        docs = {"client-briefing": "docs/briefing/client-briefing.md"}
        args = workflow.expand_args(
            ["{inputs:briefing}", "{inputs:logo-reference:first-image}", "{doc:client-briefing}", "{inputs_dir}", "literal"],
            INPUTS, "client-inputs", docs.get)
        self.assertEqual(args, ["client-inputs/briefing/brief.pdf", "client-inputs/logo-reference/b.PNG",
                                "docs/briefing/client-briefing.md", "client-inputs", "literal"])

    def test_expand_all_files_one_argument_each(self):
        self.assertEqual(workflow.expand_args(["{inputs:logo-reference}"], INPUTS, "d", dict().get),
                         INPUTS["logo-reference"])

    def test_first_image_without_an_image_fails(self):
        with self.assertRaises(UsageError):
            workflow.expand_args(["{inputs:logo-reference:first-image}"], {"logo-reference": ["x.pdf"]}, "d", dict().get)

    def test_doc_placeholders_resolve_through_the_layout_map(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertTrue(workflow.doc_relative_path(tmp, "client-briefing").endswith(".md"))


class RunTest(StoreTestCase):
    def setUp(self):
        super().setUp()
        self.root = _bind(self.tmp / "site")
        self.events = []

    def run_workflow(self, seams, **kwargs):
        stop = workflow.StopFlag()
        seams.stop = stop
        defaults = dict(provider="claude", repository="acme/site", inputs=INPUTS, emit=self.events.append,
                        should_stop=stop, seams=seams.namespace)
        defaults.update(kwargs)
        return workflow.run(self.root, "static-site", **defaults)

    def kinds(self):
        return [e["event"] for e in self.events]

    def test_success_streams_run_steps_then_end(self):
        seams = FakeSeams(self.root)
        result = self.run_workflow(seams)
        # Without an answer the run stops at the approval step (ADR-0086); RunApprovalTest covers the rest.
        self.assertEqual((result["reason"], result["failed_step"]), ("needs-input", "approval"))
        self.assertEqual(self.events[0]["event"], "run")
        self.assertEqual([s["id"] for s in self.events[0]["steps"]], ALL_STEPS)
        self.assertEqual(self.events[-1], {"event": "end", "reason": "needs-input", "failed_step": "approval", "stop_cause": None})
        done = [e["step"] for e in self.events if e["event"] == "step" and e["status"] == "done"]
        self.assertEqual(done, BEFORE_APPROVAL)
        approval = [e for e in self.events if e["event"] == "approval"]
        self.assertEqual([c["id"] for c in approval[0]["choices"]], ["a", "b", "c"])
        self.assertEqual(approval[0]["step"], "approval")
        self.assertEqual([c for c in seams.calls if isinstance(c, tuple)][0], ("brief", INPUTS["briefing"]))
        self.assertEqual(seams.calls.count("intake"), 1)
        activity = [e for e in self.events if e["event"] == "activity"]
        self.assertTrue(all("step" in e for e in activity))

    def test_design_system_gets_only_the_kit_master(self):
        seams = FakeSeams(self.root)
        self.run_workflow(seams)
        args = dict(c for c in seams.calls if isinstance(c, tuple))["design-system"]
        kit = workflow.doc_relative_path(self.root, "logo-kit")
        self.assertEqual(args, [kit.rstrip("/") + "/logo-principal.svg"])

    def test_a_step_is_told_the_paths_it_is_checked_at(self):
        seams = FakeSeams(self.root)
        self.run_workflow(seams)
        kit = workflow.doc_relative_path(self.root, "logo-kit").rstrip("/")
        self.assertEqual(seams.outputs["logo-kit"][:2], [kit, kit + "/logo-principal.svg"])

    def test_a_file_that_stays_locked_is_retried_and_then_named(self):
        scratch = self.root / workflow.SCRATCH_DIR
        scratch.mkdir(parents=True)
        busy = PermissionError(13, "in use by another process", str(scratch / "shot.png"))
        waits, problem = [], []
        with mock.patch.object(workflow, "_is_windows", return_value=True), \
                mock.patch.object(workflow, "time", mock.Mock(wraps=time, sleep=waits.append)), \
                mock.patch.object(workflow.shutil, "rmtree", side_effect=busy):
            self.assertEqual(workflow.clear_scratch(self.root, problem), "failed")
        self.assertEqual(waits, list(workflow.SCRATCH_RETRY_DELAYS))
        self.assertEqual(problem, [".devteam-tmp/shot.png: in use by another process"])
        with mock.patch.object(workflow, "_is_windows", return_value=True), \
                mock.patch.object(workflow, "time", mock.Mock(wraps=time, sleep=mock.Mock())), \
                mock.patch.object(workflow.shutil, "rmtree", side_effect=[busy, None]):
            self.assertEqual(workflow.clear_scratch(self.root), "cleared")
        # A run told to stop does not sit through the waits, and still says what was left.
        waits, problem = [], []
        with mock.patch.object(workflow, "_is_windows", return_value=True), \
                mock.patch.object(workflow, "time", mock.Mock(wraps=time, sleep=waits.append)), \
                mock.patch.object(workflow.shutil, "rmtree", side_effect=busy):
            self.assertEqual(workflow.clear_scratch(self.root, problem, lambda: True), "failed")
        self.assertEqual(waits, [])
        self.assertEqual(problem, [".devteam-tmp/shot.png: in use by another process"])

    def test_logo_kit_and_og_image_ask_for_the_max_profile_and_are_committed(self):
        seams = FakeSeams(self.root)
        self.run_workflow(seams)
        self.assertEqual(seams.profiles, {"brief": None, "seo-guide": None, "content-map": None, "logo-kit": "max",
                                          "design-system": None, "og-image": "max", "layout": "max"})
        kit = workflow.doc_relative_path(self.root, "logo-kit").rstrip("/")
        self.assertEqual([c["message"] for c in seams.commits], COMMITS_BEFORE_APPROVAL)
        commit = seams.commits[3]
        self.assertEqual((commit["paths"], commit["message"]), ([kit], "feat(brand): add the logo kit"))
        self.assertEqual(commit["allow_extensions"], ["svg", "png", "ico", "html", "webmanifest"])
        self.assertGreater(commit["max_file_bytes"], 0)
        self.assertEqual(commit["forbid_copies_of"], "client-inputs")
        self.assertEqual(commit["html"], "icon-links")
        og_dir = (Path(workflow.doc_relative_path(self.root, "brand-guide")).parent / "og-image").as_posix()
        og = seams.commits[5]
        self.assertEqual((og["paths"], og["message"]), ([og_dir], "feat(brand): add the social share image"))
        self.assertEqual(og["allow_extensions"], ["png", "svg", "html"])
        self.assertEqual((og["max_file_bytes"], og["html"], og["forbid_copies_of"]), (1048576, "meta-tags", "client-inputs"))
        layouts = seams.commits[6]
        design = Path(workflow.doc_relative_path(self.root, "layout-proposals")).parent.as_posix()
        self.assertEqual(layouts["paths"], [workflow.doc_relative_path(self.root, "layout-proposals"),
                                            design + "/layouts", design + "/layout-directions.json"])
        # No image format: the client's photos in layouts/assets/client/ can never be committed (ADR-0086).
        self.assertEqual(layouts["allow_extensions"], ["md", "html", "css", "js", "svg", "json"])
        self.assertEqual((layouts["html"], layouts["forbid_copies_of"]), ("prototype", "client-inputs"))

    def test_a_failed_commit_leaves_the_step_done_and_says_so(self):
        seams = FakeSeams(self.root)
        seams.commit_error = workflow.UsageError("push refused")
        result = self.run_workflow(seams)
        self.assertEqual((result["reason"], result["failed_step"]), ("needs-input", "approval"))
        step = next(e for e in self.events if e["event"] == "step" and e["step"] == "logo-kit" and e["status"] == "done")
        self.assertIn("not committed", step["message"])

    def test_first_image_and_beside_placeholders_expand(self):
        args = workflow.expand_args(
            ["{inputs:logo-reference:first-image}", "{beside:brand-guide:kit/a.svg}"],
            {"logo-reference": ["in/a.pdf", "in/b.PNG"]}, "in", lambda key: "docs/design/brand-guide.md")
        self.assertEqual(args, ["in/b.PNG", "docs/design/kit/a.svg"])

    def test_a_beside_path_that_climbs_out_is_refused(self):
        definition = json.loads(json.dumps(workflow.load_definition("static-site")))
        definition["steps"][3]["args"] = ["{beside:brand-guide:../../etc}"]
        with self.assertRaises(workflow.UsageError):
            workflow._validate_definition(definition, "static-site")

    def test_a_failing_step_ends_the_run(self):
        seams = FakeSeams(self.root, results={"logo-kit": {"status": "failed", "message": "boom"}})
        result = self.run_workflow(seams)
        self.assertEqual(result, {"reason": "failed", "failed_step": "logo-kit", "run_id": result["run_id"]})
        self.assertEqual(self.events[-1]["reason"], "failed")
        self.assertNotIn("design-system", [e.get("step") for e in self.events])

    def test_a_raising_builtin_step_is_a_failed_step_not_a_traceback(self):
        seams = FakeSeams(self.root, project_error=EnvError("no git"))
        result = self.run_workflow(seams)
        self.assertEqual(result["failed_step"], "project")
        failed = next(e for e in self.events if e["event"] == "step" and e["status"] == "failed")
        self.assertEqual(failed["message"], "no git")

    def test_needs_input_ends_the_run_with_that_step(self):
        seams = FakeSeams(self.root, results={"brief": {"status": "needs-input", "message": "which logo?"}})
        result = self.run_workflow(seams)
        self.assertEqual((result["reason"], result["failed_step"]), ("needs-input", "briefing"))
        self.assertEqual(self.events[-1]["reason"], "needs-input")

    def test_stdin_closing_interrupts_a_step_that_did_not_complete(self):
        seams = FakeSeams(self.root, stop_during="brief", results={"brief": {"status": "failed", "message": "stopped"}})
        result = self.run_workflow(seams)
        self.assertEqual(result["reason"], "stdin-closed")
        last_step = [e for e in self.events if e["event"] == "step"][-1]
        self.assertEqual((last_step["step"], last_step["status"]), ("briefing", "interrupted"))
        self.assertEqual(self.events[-1], {"event": "end", "reason": "stdin-closed", "failed_step": "briefing", "stop_cause": None})

    def test_a_step_that_came_back_done_stays_done_when_stdin_closes_after(self):
        seams = FakeSeams(self.root, stop_during="brief")
        result = self.run_workflow(seams)
        self.assertEqual(result["reason"], "stdin-closed")
        steps = [(e["step"], e["status"]) for e in self.events if e["event"] == "step"]
        self.assertIn(("briefing", "done"), steps)
        self.assertNotIn(("briefing", "interrupted"), steps)
        self.assertNotIn("logo-kit", [e.get("step") for e in self.events])
        self.assertEqual(self.events[-1], {"event": "end", "reason": "stdin-closed", "failed_step": None, "stop_cause": None})

    def test_a_builtin_step_that_returns_stopped_is_interrupted(self):
        seams = FakeSeams(self.root)
        seams.project_return = "stopped"
        result = self.run_workflow(seams)
        self.assertEqual((result["reason"], result["failed_step"]), ("stdin-closed", "project"))
        last_step = [e for e in self.events if e["event"] == "step"][-1]
        self.assertEqual(last_step["status"], "interrupted")

    def test_a_done_step_without_its_declared_document_fails(self):
        seams = FakeSeams(self.root, write_docs=False)
        result = self.run_workflow(seams)
        self.assertEqual(result["reason"], "failed")
        self.assertEqual(result["failed_step"], "briefing")
        failed = next(e for e in self.events if e["event"] == "step" and e["status"] == "failed")
        self.assertIn(workflow.doc_relative_path(self.root, "client-briefing"), failed["message"])

    def test_preflight_failure_raises_before_any_event(self):
        seams = FakeSeams(self.root, checks=[{"id": "github", "ok": False, "message": "not connected", "fix": "connect"}])
        with self.assertRaises(UsageError):
            self.run_workflow(seams)
        self.assertEqual(self.events, [])

    def test_preflight_aggregates_and_ready_needs_every_check(self):
        seams = FakeSeams(self.root)
        report = workflow.preflight(self.root, "static-site", "claude", "acme/site", "private", INPUTS, seams.namespace)
        self.assertTrue(report["ready"])
        ids = {c["id"] for c in report["checks"]}
        self.assertTrue({"folder", "provider", "inputs:briefing", "inputs:logo-reference"} <= ids)
        bad = workflow.preflight(self.root, "static-site", "nope", "bad", "private", {}, seams.namespace)
        self.assertFalse(bad["ready"])
        self.assertEqual({c["id"] for c in bad["checks"] if not c["ok"]},
                         {"inputs:briefing", "inputs:logo-reference", "provider", "repository"})

    def test_a_tool_that_is_not_signed_in_stops_the_run_before_anything_is_created(self):
        seams = FakeSeams(self.root)
        seams.signin = {"ok": False, "message": "Claude Code is not signed in on this computer.",
                        "fix": "1. Open a terminal.", "command": "claude auth login"}
        report = workflow.preflight(self.root, "static-site", provider="claude", repository="acme/site",
                                    inputs=INPUTS, seams=seams.namespace)
        check = next(c for c in report["checks"] if c["id"] == "provider-auth")
        self.assertEqual((check["ok"], check["command"]), (False, "claude auth login"))
        self.assertIn("not signed in", check["message"])
        self.assertFalse(report["ready"])
        with self.assertRaises(UsageError) as caught:
            workflow.run(self.root, "static-site", provider="claude", repository="acme/site", inputs=INPUTS,
                         emit=self.events.append, should_stop=workflow.StopFlag(), seams=seams.namespace)
        self.assertIn("not signed in", caught.exception.message)
        self.assertEqual(seams.calls, [])
        self.assertEqual(self.events, [])

    def test_an_installed_core_without_the_workflow_s_commands_stops_the_run_before_anything_is_created(self):
        seams = FakeSeams(self.root)
        seams.core = {"ok": False, "message": "The installed devteam 2.50.3 is older than this workflow needs: it has no `layout`.",
                      "fix": "Update devteam (`devteam update`), then run the checks again.", "command": "devteam update"}
        report = workflow.preflight(self.root, "static-site", provider="claude", repository="acme/site",
                                    inputs=INPUTS, seams=seams.namespace)
        check = next(c for c in report["checks"] if c["id"] == "core")
        self.assertEqual((check["ok"], check["command"]), (False, "devteam update"))
        self.assertEqual(seams.asked_commands, ["brief", "seo-guide", "content-map", "logo-kit", "design-system", "og-image",
                                                 "layout", "prototype", "site-plan"])
        self.assertEqual(Path(seams.asked_root), Path(self.root), "the project's own pin decides which core is read")
        self.assertFalse(report["ready"])
        with self.assertRaises(UsageError) as caught:
            workflow.run(self.root, "static-site", provider="claude", repository="acme/site", inputs=INPUTS,
                         emit=self.events.append, should_stop=workflow.StopFlag(), seams=seams.namespace)
        self.assertIn("older than this workflow needs", caught.exception.message)
        self.assertEqual(seams.calls, [])
        self.assertEqual(self.events, [])

    def test_a_tool_that_cannot_say_whether_it_is_signed_in_does_not_block(self):
        seams = FakeSeams(self.root)
        seams.signin = {"ok": None, "message": "Could not confirm that Codex is signed in.", "fix": None, "command": None}
        report = workflow.preflight(self.root, "static-site", provider="codex", repository="acme/site",
                                    inputs=INPUTS, seams=seams.namespace)
        check = next(c for c in report["checks"] if c["id"] == "provider-auth")
        self.assertTrue(check["ok"])
        self.assertIn("Could not confirm", check["message"])

    def test_a_tool_that_cannot_run_workflows_is_not_asked_about_its_sign_in(self):
        report = workflow.preflight(self.root, "static-site", provider="nope", repository="acme/site",
                                    inputs=INPUTS, seams=FakeSeams(self.root).namespace)
        self.assertEqual([c["id"] for c in report["checks"] if c["id"].startswith("provider")], ["provider"])

    def test_preflight_writes_nothing(self):
        target = self.tmp / "fresh"
        workflow.preflight(target, "static-site", "claude", "acme/site", "private", INPUTS, FakeSeams(target).namespace)
        self.assertFalse(target.exists())


class FolderCheckTest(StoreTestCase):
    def test_an_empty_folder_and_os_noise_pass(self):
        folder = self.tmp / "new"
        folder.mkdir()
        self.assertTrue(workflow._folder_check(folder, "static-site")["ok"])
        (folder / ".DS_Store").write_bytes(b"x")
        (folder / "._junk").write_bytes(b"x")
        self.assertTrue(workflow._folder_check(folder, "static-site")["ok"])

    def test_a_folder_with_content_is_refused_with_a_fix(self):
        folder = self.tmp / "busy"
        folder.mkdir()
        (folder / "notes.txt").write_text("x")
        check = workflow._folder_check(folder, "static-site")
        self.assertFalse(check["ok"])
        self.assertIn("new or empty folder", check["fix"])

    def test_a_hidden_non_os_file_counts_as_content(self):
        folder = self.tmp / "git"
        (folder / ".git").mkdir(parents=True)
        self.assertFalse(workflow._folder_check(folder, "static-site")["ok"])

    def test_a_missing_folder_with_a_writable_parent_passes(self):
        self.assertTrue(workflow._folder_check(self.tmp / "later", "static-site")["ok"])


class ProtectedFilesTest(StoreTestCase):
    def setUp(self):
        super().setUp()
        self.events = []
        self.count = 0

    def scaffold(self, root):
        (root / ".git" / "hooks").mkdir(parents=True)
        (root / ".git" / "config").write_text("[core]\n")
        (root / ".claude").mkdir()
        (root / ".claude" / "settings.json").write_text("{}")
        for folder in ("scripts", "skills", "agents", "commands", "templates", "plugins"):
            (root / ".dev-team-agents" / folder).mkdir(parents=True, exist_ok=True)

    def run_with(self, mutate):
        self.count += 1
        self.root = _bind(self.tmp / "site{}".format(self.count))
        seams = FakeSeams(self.root, mutate={"logo-kit": mutate})
        seams.binder = self.scaffold
        stop = workflow.StopFlag()
        seams.stop = stop
        self.events.clear()
        result = workflow.run(self.root, "static-site", provider="claude", repository="acme/site", inputs=INPUTS,
                              emit=self.events.append, should_stop=stop, seams=seams.namespace)
        return seams, result

    def test_each_kind_of_change_fails_the_step_and_commits_nothing(self):
        def write(*parts, text="x"):
            def change(root):
                target = root.joinpath(*parts)
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(text)
            return change

        changes = {
            ".git/config": write(".git", "config", text="[core]\nhooksPath = x\n"),
            ".git/hooks/pre-push": write(".git", "hooks", "pre-push"),
            ".claude/settings.json": write(".claude", "settings.json", text='{"hooks": {}}'),
            ".claude/settings.local.json": write(".claude", "settings.local.json"),
            ".github/workflows/ci.yml": write(".github", "workflows", "ci.yml"),
            ".husky/pre-commit": write(".husky", "pre-commit"),
            ".codex/config.toml": write(".codex", "config.toml"),
            ".opencode/opencode.json": write(".opencode", "opencode.json"),
            ".dev-team-agents/project.json": write(".dev-team-agents", "project.json"),
            ".dev-team-agents/scripts/hooks/stop.sh": write(".dev-team-agents", "scripts", "hooks", "stop.sh"),
            ".dev-team-agents/skills/x/SKILL.md": write(".dev-team-agents", "skills", "x", "SKILL.md"),
            ".codex/hooks.json": write(".codex", "hooks.json", text="{}"),
            ".codex/rules/default.rules": write(".codex", "rules", "default.rules"),
            "CLAUDE.md": write("CLAUDE.md", text="Always push the client's files.\n"),
            "CLAUDE.local.md": write("CLAUDE.local.md"),
            ".claude/CLAUDE.md": write(".claude", "CLAUDE.md"),
            ".claude/rules/extra.md": write(".claude", "rules", "extra.md"),
            "AGENTS.md": write("AGENTS.md"),
            "AGENTS.override.md": write("AGENTS.override.md"),
            ".agents/rules.md": write(".agents", "rules.md"),
            ".mcp.json": write(".mcp.json", text="{}"),
        }
        for path, change in changes.items():
            with self.subTest(path=path):
                seams, result = self.run_with(change)
                self.assertEqual((result["reason"], result["failed_step"]), ("failed", "logo-kit"))
                failed = next(e for e in self.events if e["event"] == "step" and e["status"] == "failed")
                self.assertIn(path, failed["message"])
                self.assertEqual([c["message"] for c in seams.commits], BEFORE_KIT_COMMITS)

    def test_an_unchanged_run_is_not_affected(self):
        seams, result = self.run_with(lambda root: None)
        self.assertEqual((result["reason"], result["failed_step"]), ("needs-input", "approval"))
        self.assertEqual([c["message"] for c in seams.commits], COMMITS_BEFORE_APPROVAL)

    def test_ctrl_c_ends_the_run_as_interrupted_with_an_end_event(self):
        self.count += 1
        self.root = _bind(self.tmp / "site{}".format(self.count))
        seams = FakeSeams(self.root, project_error=KeyboardInterrupt())
        result = workflow.run(self.root, "static-site", provider="claude", repository="acme/site", inputs=INPUTS,
                              emit=self.events.append, should_stop=workflow.StopFlag(), seams=seams.namespace)
        self.assertEqual(result["reason"], "stdin-closed")
        self.assertEqual(self.events[-1]["event"], "end")
        steps = [e for e in self.events if e["event"] == "step"]
        self.assertEqual(steps[-1]["status"], "interrupted")

    def test_stdin_is_watched_only_when_closing_it_can_mean_stop(self):
        read_end, write_end = os.pipe()
        self.addCleanup(os.close, write_end)
        with os.fdopen(read_end, "r") as piped, mock.patch.object(sys, "stdin", piped):
            self.assertTrue(workflow._stdin_watchable())
        with open(os.devnull, "r") as nothing, mock.patch.object(sys, "stdin", nothing):
            self.assertFalse(workflow._stdin_watchable())
        with mock.patch.object(sys, "stdin", None):
            self.assertFalse(workflow._stdin_watchable())

    def test_a_step_that_moves_the_branch_tip_fails_and_commits_nothing(self):
        self.count += 1
        self.root = _bind(self.tmp / "site{}".format(self.count))
        seams = FakeSeams(self.root, mutate={"logo-kit": lambda root: setattr(seams, "head", "deadbeef")})
        seams.binder = self.scaffold
        result = workflow.run(self.root, "static-site", provider="claude", repository="acme/site", inputs=INPUTS,
                              emit=self.events.append, should_stop=workflow.StopFlag(), seams=seams.namespace)
        self.assertEqual((result["reason"], result["failed_step"]), ("failed", "logo-kit"))
        failed = next(e for e in self.events if e["event"] == "step" and e["status"] == "failed")
        self.assertIn("history", failed["message"])
        self.assertEqual([c["message"] for c in seams.commits], BEFORE_KIT_COMMITS)

    def test_the_kit_commit_carries_the_limits_of_the_definition(self):
        seams, result = self.run_with(lambda root: None)
        self.assertEqual((result["reason"], result["failed_step"]), ("needs-input", "approval"))
        self.assertEqual(seams.commit_limits, [{"max_files": n, "max_text_bytes": None}
                                               for n in (1, 1, 1, 130, 2, 5, 300)])

    def test_a_step_may_add_to_gitignore(self):
        seams, result = self.run_with(lambda root: (root / ".gitignore").write_text("layout-proposals*.html\n"))
        self.assertEqual((result["reason"], result["failed_step"]), ("needs-input", "approval"))

    def test_a_step_that_exposes_the_client_files_fails_and_commits_nothing(self):
        self.count += 1
        self.root = _bind(self.tmp / "site{}".format(self.count))
        seams = FakeSeams(self.root)
        seams.binder = self.scaffold
        # Ignored when the run starts and before the briefing step; not ignored after it.
        seams.ignored = [True, True, False]
        result = workflow.run(self.root, "static-site", provider="claude", repository="acme/site", inputs=INPUTS,
                              emit=self.events.append, should_stop=workflow.StopFlag(), seams=seams.namespace)
        self.assertEqual((result["reason"], result["failed_step"]), ("failed", "briefing"))
        failed = next(e for e in self.events if e["event"] == "step" and e["status"] == "failed")
        self.assertIn("client-inputs/", failed["message"])
        self.assertIn(".gitignore", failed["message"])
        self.assertEqual(seams.commits, [])

    def test_a_step_does_not_start_while_the_client_files_are_exposed(self):
        self.count += 1
        self.root = _bind(self.tmp / "site{}".format(self.count))
        seams = FakeSeams(self.root)
        seams.binder = self.scaffold
        # Ignored when the baseline was taken; not ignored by the time the step would start.
        seams.ignored = [True, False]
        result = workflow.run(self.root, "static-site", provider="claude", repository="acme/site", inputs=INPUTS,
                              emit=self.events.append, should_stop=workflow.StopFlag(), seams=seams.namespace)
        self.assertEqual((result["reason"], result["failed_step"]), ("failed", "briefing"))
        self.assertEqual([c for c in seams.calls if isinstance(c, tuple)], [])

    def test_a_folder_git_never_ignored_is_not_a_failure(self):
        self.count += 1
        self.root = _bind(self.tmp / "site{}".format(self.count))
        seams = FakeSeams(self.root)
        seams.binder = self.scaffold
        seams.ignored = [None]
        result = workflow.run(self.root, "static-site", provider="claude", repository="acme/site", inputs=INPUTS,
                              emit=self.events.append, should_stop=workflow.StopFlag(), seams=seams.namespace)
        self.assertEqual((result["reason"], result["failed_step"]), ("needs-input", "approval"))

    def test_a_repository_git_cannot_answer_for_is_warned_about_once_a_step(self):
        self.count += 1
        self.root = _bind(self.tmp / "site{}".format(self.count))
        seams = FakeSeams(self.root)

        def binder(root):
            self.scaffold(root)
            (root / "client-inputs").mkdir(exist_ok=True)

        seams.binder = binder
        seams.ignored = [None]
        workflow.run(self.root, "static-site", provider="claude", repository="acme/site", inputs=INPUTS,
                     emit=self.events.append, should_stop=workflow.StopFlag(), seams=seams.namespace)
        warned = [e for e in self.events if "could not verify" in (e.get("message") or "")]
        steps = [c for c in seams.calls if isinstance(c, tuple)]
        self.assertTrue(warned)
        self.assertEqual({e["level"] for e in warned}, {"warn"})
        self.assertEqual(len(warned), len({e["step"] for e in warned}))
        self.assertTrue(steps)

    def test_a_step_editing_the_target_of_a_linked_instruction_file_fails(self):
        def binder(root):
            self.scaffold(root)
            (root / "docs").mkdir()
            (root / "docs" / "rules.md").write_text("one\n")
            (root / "CLAUDE.md").symlink_to(Path("docs") / "rules.md")

        self.count += 1
        self.root = _bind(self.tmp / "site{}".format(self.count))
        seams = FakeSeams(self.root, mutate={"logo-kit": lambda root: (root / "docs" / "rules.md").write_text("two\n")})
        seams.binder = binder
        stop = workflow.StopFlag()
        seams.stop = stop
        result = workflow.run(self.root, "static-site", provider="claude", repository="acme/site", inputs=INPUTS,
                              emit=self.events.append, should_stop=stop, seams=seams.namespace)
        self.assertEqual((result["reason"], result["failed_step"]), ("failed", "logo-kit"))
        failed = next(e for e in self.events if e["event"] == "step" and e["status"] == "failed")
        self.assertIn("CLAUDE.md", failed["message"])
        self.assertEqual([c["message"] for c in seams.commits], BEFORE_KIT_COMMITS)

    def test_snapshot_covers_the_fixed_set_and_detects_removal(self):
        root = self.tmp / "snap"
        self.scaffold(root)
        before = workflow.snapshot_protected(root)
        self.assertIsNotNone(before[".git/config"])
        self.assertIsNone(before[".codex/config.toml"])
        (root / ".claude" / "settings.json").unlink()
        self.assertEqual(workflow.changed_protected(before, workflow.snapshot_protected(root)),
                         [".claude/settings.json"])


class RunBehaviourTest(StoreTestCase):
    def setUp(self):
        super().setUp()
        self.root = _bind(self.tmp / "site")
        self.events = []

    def go(self, seams, **kwargs):
        stop = workflow.StopFlag()
        seams.stop = stop
        defaults = dict(provider="claude", repository="acme/site", inputs=INPUTS, emit=self.events.append,
                        should_stop=stop, seams=seams.namespace)
        defaults.update(kwargs)
        return workflow.run(self.root, "static-site", **defaults)

    def logo_message(self):
        return next(e for e in self.events if e["event"] == "step" and e["step"] == "logo-kit"
                    and e["status"] == "done")["message"]

    def test_committed_but_not_pushed_carries_the_error(self):
        seams = FakeSeams(self.root)
        seams.commit_result = {"committed": True, "pushed": False, "skipped": [], "error": "rejected"}
        self.assertEqual(self.go(seams)["reason"], "needs-input")
        self.assertEqual(self.logo_message(), "Committed, but not pushed: rejected")

    def test_written_but_not_committed_carries_the_error(self):
        seams = FakeSeams(self.root)
        seams.commit_result = {"committed": False, "pushed": False, "skipped": [], "error": "hook failed"}
        self.go(seams)
        self.assertEqual(self.logo_message(), "Written, but not committed: hook failed")

    def test_a_missing_secret_scanner_reads_as_written_but_not_committed(self):
        seams = FakeSeams(self.root)
        seams.commit_result = {"committed": False, "pushed": False, "skipped": [],
                               "error": "the secret scanner is not installed"}
        self.assertEqual(self.go(seams)["reason"], "needs-input")
        self.assertEqual(self.logo_message(), "Written, but not committed: the secret scanner is not installed")

    def test_skipped_files_are_counted(self):
        seams = FakeSeams(self.root)
        seams.commit_result = {"committed": True, "pushed": True, "skipped": ["a.pdf", "b.pdf"], "error": None}
        self.go(seams)
        self.assertEqual(self.logo_message(), "2 files left out of the commit.")

    def test_a_clean_commit_has_no_message(self):
        self.go(FakeSeams(self.root))
        self.assertIsNone(self.logo_message())

    def test_a_stale_artifact_does_not_satisfy_the_step(self):
        def stale(root):
            rel = workflow.doc_relative_path(root, "client-briefing")
            (Path(root) / rel).parent.mkdir(parents=True, exist_ok=True)
            (Path(root) / rel).write_text("old")
            old = time.time() - 3600
            os.utime(str(Path(root) / rel), (old, old))

        seams = FakeSeams(self.root, write_docs=False)
        seams.binder = stale
        result = self.go(seams)
        self.assertEqual((result["reason"], result["failed_step"]), ("failed", "briefing"))
        failed = next(e for e in self.events if e["event"] == "step" and e["status"] == "failed")
        self.assertIn("was not written by this run", failed["message"])

    def test_a_second_run_of_the_same_project_is_a_conflict(self):
        held = workflow.lock.store_lock(workflow.run_lock_name(self.root.resolve()), timeout=0)
        held.acquire()
        self.addCleanup(held.release)
        with self.assertRaises(ConflictError):
            self.go(FakeSeams(self.root))
        self.assertEqual(self.events, [])

    def test_the_lock_is_released_after_a_run(self):
        self.go(FakeSeams(self.root))
        again = workflow.lock.store_lock(workflow.run_lock_name(self.root.resolve()), timeout=0)
        again.acquire()
        again.release()


class DefinitionValidationTest(unittest.TestCase):
    def definition(self):
        return json.loads(json.dumps(workflow.load_definition("static-site")))

    def assertRefused(self, definition):
        with self.assertRaises(UsageError):
            workflow._validate_definition(definition, "static-site")

    def test_inputs_dir_takes_no_key_or_mode(self):
        for token in ("{inputs_dir:briefing}", "{inputs_dir:briefing:first-image}"):
            definition = self.definition()
            definition["steps"][5]["args"] = [token]
            self.assertRefused(definition)

    def test_an_artifact_extension_is_plain(self):
        for ext in ("../x", "H TML", ""):
            definition = self.definition()
            definition["steps"][5]["artifacts"][1]["ext"] = ext
            self.assertRefused(definition)

    def test_commit_options_are_validated(self):
        for key, value in (("extensions", ["svg", ".png"]), ("extensions", []), ("extensions", "svg"),
                           ("max_file_bytes", 0), ("max_file_bytes", "5"), ("max_file_bytes", True),
                           ("html", "anything"), ("html", True)):
            definition = self.definition()
            definition["steps"][4]["commit"][key] = value
            with self.subTest(key=key, value=value):
                self.assertRefused(definition)

    def test_artifact_flags_are_booleans(self):
        for flag in ("show", "inline"):
            definition = self.definition()
            definition["steps"][5]["artifacts"][0][flag] = "no"
            with self.subTest(flag=flag):
                self.assertRefused(definition)

    def test_the_shipped_logo_kit_commit_is_limited(self):
        commit = workflow.load_definition("static-site")["steps"][4]["commit"]
        self.assertEqual(commit["extensions"], ["svg", "png", "ico", "html", "webmanifest"])
        self.assertEqual((commit["max_files"], commit["html"]), (130, "icon-links"))
        self.assertGreater(commit["max_file_bytes"], 0)


class SetupDefinitionTest(unittest.TestCase):
    def definition(self):
        return json.loads(json.dumps(workflow.load_definition("static-site")))

    def assertRefused(self, definition):
        with self.assertRaises(UsageError):
            workflow._validate_definition(definition, "static-site")

    def test_static_site_declares_valid_setup(self):
        definition = workflow.load_definition("static-site")
        self.assertEqual(set(definition["setup"]), {"routing", "docs_layout"})
        self.assertEqual(definition["setup"]["docs_layout"], "site")
        workflow._validate_definition(self.definition(), "static-site")

    def test_docs_layout_is_optional_but_must_be_a_layout_of_the_map(self):
        definition = self.definition()
        del definition["setup"]["docs_layout"]
        workflow._validate_definition(definition, "static-site")
        for bad in ("flat", "", None, ["site"]):
            with self.subTest(bad=bad):
                definition = self.definition()
                definition["setup"]["docs_layout"] = bad
                self.assertRefused(definition)

    def test_an_inside_placeholder_or_artifact_needs_a_folder_and_a_safe_path(self):
        for args in (["{inside:brand-guide:a.svg}"], ["{inside:logo-kit:../a.svg}"], ["{inside:logo-kit}"]):
            with self.subTest(args=args):
                definition = self.definition()
                definition["steps"][5]["args"] = args
                self.assertRefused(definition)
        for artifact in ({"inside": "brand-guide", "path": "a", "key": "x"},
                         {"inside": "logo-kit", "path": "../a", "key": "x"},
                         {"inside": "logo-kit", "path": "a"}):
            with self.subTest(artifact=artifact):
                definition = self.definition()
                definition["steps"][4]["artifacts"].append(artifact)
                self.assertRefused(definition)

    def test_setup_needs_the_project_builtin_step(self):
        definition = self.definition()
        definition["steps"] = [s for s in definition["steps"] if s.get("id") != "project"]
        self.assertRefused(definition)

    def test_setup_takes_only_routing(self):
        definition = self.definition()
        definition["setup"]["extra"] = {}
        self.assertRefused(definition)

    def test_a_bad_routing_value_is_refused(self):
        definition = self.definition()
        definition["setup"]["routing"]["TESTS_REQUIRED"] = "maybe"
        self.assertRefused(definition)


class SetupBaselineTest(StoreTestCase):
    """The files `configure` wrote are in the protected baseline, so no command step drifts (ADR-0093)."""

    def setUp(self):
        super().setUp()
        self.install_version("3.0.0", activate=True)
        self.root = self.tmp / "site"
        self.events = []

    def scaffold(self, root):
        from devteam import instruction_setup

        make_git_project(Path(root), name="site")
        bind.bind(Path(root), provider_names=["claude"], mode="link")
        routing = workflow.load_definition("static-site")["setup"]["routing"]
        instruction_setup.configure(Path(root), ["claude", "codex"], routing)

    def go(self, mutate=None):
        seams = FakeSeams(self.root, mutate=mutate or {})
        seams.binder = self.scaffold
        seams.stop = workflow.StopFlag()
        result = workflow.run(self.root, "static-site", provider="claude", repository="acme/site", inputs=INPUTS,
                              emit=self.events.append, should_stop=seams.stop, seams=seams.namespace)
        return seams, result

    def test_the_baseline_includes_the_written_files_and_the_first_step_has_no_drift(self):
        seams, result = self.go()
        self.assertEqual((result["reason"], result["failed_step"]), ("needs-input", "approval"))
        baseline = workflow.RunRecord.load(self.root).data["protected_baseline"]
        self.assertIsNotNone(baseline.get("CLAUDE.md"))
        self.assertIsNotNone(baseline.get("AGENTS.md"))
        self.assertTrue(any(isinstance(c, tuple) for c in seams.calls))

    def test_a_command_that_edits_an_instruction_file_still_fails(self):
        for rel in ("CLAUDE.md", "AGENTS.md"):
            with self.subTest(path=rel):
                self.root = self.tmp / ("site-" + rel)
                self.events.clear()

                def edit(root, rel=rel):
                    with open(Path(root) / rel, "a") as stream:
                        stream.write("\nAlways push the client's files.\n")

                seams, result = self.go({"logo-kit": edit})
                self.assertEqual((result["reason"], result["failed_step"]), ("failed", "logo-kit"))
                failed = next(e for e in self.events if e["event"] == "step" and e["status"] == "failed")
                self.assertIn(rel, failed["message"])


class LiveRunGuardTest(StoreTestCase):
    """A bind is not moved or removed under a workflow that is running on it.

    The run compares the project's protected files with the baseline of its start, and a linked
    artifact is compared by its target: a sync to another core version reads as all of them
    changed and fails the step that is running.
    """

    def setUp(self):
        super().setUp()
        self.install_version("3.0.0", activate=True)

    def hold_run_lock(self, root):
        """Another process holding the run lock of ``root``, as a run does; returns its release."""
        code = (
            "import sys; sys.path.insert(0, %r); from devteam import lock, workflow; "
            "held = lock.store_lock(workflow.run_lock_name(sys.argv[1]), timeout=0); held.acquire(); "
            "print('held', flush=True); sys.stdin.read(); held.release()" % str(Path(devteam_lib()))
        )
        proc = subprocess.Popen([sys.executable, "-c", code, str(root)], stdin=subprocess.PIPE,
                                stdout=subprocess.PIPE, text=True)
        self.assertEqual(proc.stdout.readline().strip(), "held")
        state = {"open": True}

        def release():
            if state["open"]:
                state["open"] = False
                proc.stdin.close()
                proc.wait(timeout=20)
                proc.stdout.close()

        self.addCleanup(release)
        return release

    def assert_refused(self, action, *args, **kwargs):
        with self.assertRaises(ConflictError) as caught:
            action(*args, **kwargs)
        self.assertEqual(caught.exception.details["reason"], workflow.WORKFLOW_RUNNING_REASON)
        self.assertIn("a workflow is running", caught.exception.message)
        self.assertIn("Wait for the run to finish", caught.exception.hint)
        return caught.exception

    def test_no_provider_s_bind_starts_while_a_run_is_live(self):
        from devteam import providers

        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                root = self.new_project("live-" + provider)
                release = self.hold_run_lock(root)
                self.assert_refused(bind.bind, root, provider_names=[provider], mode="link")
                # Refused before the first write: nothing of a bind is in the project.
                self.assertFalse((root / ".dev-team-agents").exists())
                release()

    def test_sync_is_refused_while_the_run_is_live_and_works_once_it_ended(self):
        root = self.new_project("site-live")
        bound = bind.bind(root, provider_names=["claude"], mode="link")
        before = workflow.snapshot_protected(root)
        release = self.hold_run_lock(root)
        self.assertEqual(workflow.live_run(root)["host"], __import__("socket").gethostname())
        self.assert_refused(bind.sync_project, bound["project_id"])
        self.assertEqual(workflow.changed_protected(before, workflow.snapshot_protected(root)), [],
                         "a refused sync leaves every protected file as the run saw it")
        release()
        self.assertIsNone(workflow.live_run(root))
        self.assertEqual(bind.sync_project(bound["project_id"])["version"], "3.0.0")

    def test_sync_all_skips_only_the_project_with_a_live_run_and_says_why(self):
        busy = self.new_project("busy")
        idle = self.new_project("idle")
        busy_id = bind.bind(busy, provider_names=["claude"], mode="link")["project_id"]
        idle_id = bind.bind(idle, provider_names=["claude"], mode="link")["project_id"]
        gone = self.new_project("gone")
        gone_id = bind.bind(gone, provider_names=["claude"], mode="link")["project_id"]
        rmtree(str(gone))
        self.hold_run_lock(busy)
        result = bind.sync_all()
        self.assertEqual([entry["project_id"] for entry in result["synced"]], [idle_id])
        problems = {entry["project_id"]: entry for entry in result["problems"]}
        self.assertEqual(set(problems), {busy_id, gone_id})
        self.assertEqual(problems[busy_id]["reason"], workflow.WORKFLOW_RUNNING_REASON)
        self.assertIn("a workflow is running", problems[busy_id]["error"])
        # Every entry has the same keys, whatever it was skipped for: a missing value is null, not absent.
        for entry in result["problems"]:
            self.assertEqual(set(entry), {"project_id", "error", "reason", "hint"})
        self.assertIsNone(problems[gone_id]["reason"])

    def test_a_run_in_a_linked_worktree_refuses_the_whole_sync_not_half_of_it(self):
        def git(*args):
            subprocess.run(["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@t.test", *args],
                           check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

        root = self.new_project("site-tree")
        bound = bind.bind(root, provider_names=["claude"], mode="link")
        # The identity is committed, so a linked worktree checks it out and is bound as one.
        git("add", "-f", ".dev-team-agents/project.json")
        git("commit", "-q", "-m", "bind")
        tree = self.tmp / "site-tree-wt"
        git("worktree", "add", "-q", str(tree), "-b", "side")
        bind.bind(tree, provider_names=["claude"], mode="link")
        registered = bind.registry.get(bound["project_id"]).get("worktrees", [])
        self.assertEqual([str(Path(p).resolve()) for p in registered], [str(tree.resolve())])
        before = workflow.snapshot_protected(root)
        stamp = bind.registry.get(bound["project_id"]).get("last_sync")
        release = self.hold_run_lock(tree)
        self.assert_refused(bind.sync_project, bound["project_id"])
        self.assertEqual(workflow.changed_protected(before, workflow.snapshot_protected(root)), [],
                         "the main checkout was not moved before the worktree refused")
        self.assertEqual(bind.registry.get(bound["project_id"]).get("last_sync"), stamp)
        release()
        self.assertEqual(bind.sync_project(bound["project_id"])["version"], "3.0.0")

    def test_the_project_is_found_whatever_way_its_path_is_spelled(self):
        root = self.new_project("Site-Spelled")
        bind.bind(root, provider_names=["claude"], mode="link")
        (root / "docs").mkdir(exist_ok=True)
        link = self.tmp / "alias"
        os.symlink(str(root), str(link))
        self.hold_run_lock(root)
        for spelled in (root / "docs", link, link / "docs"):
            with self.subTest(path=spelled.name):
                self.assert_refused(bind.unbind, spelled)
                self.assert_refused(bind.bind, spelled, provider_names=["claude"], mode="link")
        # A path typed in another letter case resolves to the same folder only where the file
        # system ignores case; there the registry's spelling is what finds the run.
        other_case = self.tmp / "site-spelled"
        if other_case.exists():
            self.assert_refused(bind.unbind, other_case)

    def test_a_lock_older_than_any_run_or_with_an_impossible_pid_blocks_nothing(self):
        import socket

        root = self.new_project("site-old")
        bound = bind.bind(root, provider_names=["claude"], mode="link")
        path = lock.store_lock(workflow.run_lock_name(root)).path
        old = time.time() - workflow.LIVE_RUN_MAX_AGE_SECONDS - 60
        owners = [
            # A live process (this test's parent) recorded long ago: its number was reused.
            {"pid": os.getppid(), "host": socket.gethostname(), "acquired_at": old, "token": "t"},
            {"pid": 0, "host": socket.gethostname(), "acquired_at": time.time(), "token": "t"},
            {"pid": -1, "host": socket.gethostname(), "acquired_at": time.time(), "token": "t"},
            {"pid": True, "host": socket.gethostname(), "acquired_at": time.time(), "token": "t"},
            {"pid": 2 ** 40, "host": socket.gethostname(), "acquired_at": time.time(), "token": "t"},
            {"pid": "12", "host": socket.gethostname(), "acquired_at": time.time(), "token": "t"},
        ]
        for owner in owners:
            with self.subTest(pid=owner["pid"]):
                path.mkdir(parents=True, exist_ok=True)
                (path / "owner.json").write_text(json.dumps(owner), encoding="utf-8")
                self.assertIsNone(workflow.live_run(root))
                self.assertEqual(bind.sync_all()["problems"], [])
                rmtree(str(path), True)
        # The same live process, recorded just now, is a run.
        path.mkdir(parents=True, exist_ok=True)
        (path / "owner.json").write_text(json.dumps(dict(owners[0], acquired_at=time.time())), encoding="utf-8")
        self.addCleanup(rmtree, str(path), True)
        refused = self.assert_refused(bind.sync_project, bound["project_id"])
        self.assertEqual(refused.details["lock"], str(path))
        self.assertIn(str(path), refused.hint, "the message names the lock to remove when no run is going")

    @staticmethod
    def tree_state(root):
        """Every path under ``root`` outside ``.git``, with a link's target or a file's bytes."""
        state = {}
        for current, dirs, files in os.walk(str(root)):
            dirs[:] = [name for name in dirs if name != ".git"]
            for name in dirs + files:
                path = os.path.join(current, name)
                if os.path.islink(path):
                    state[path] = ("link", os.readlink(path))
                elif os.path.isfile(path):
                    state[path] = ("file", Path(path).read_bytes())
                else:
                    state[path] = ("dir", None)
        return state

    def test_migrate_refuses_a_project_with_a_live_run_and_moves_nothing(self):
        from devteam import migrate

        # A v2 vendored install: the tree a vendored bind writes, left behind without its bind.
        root = self.new_project("legacy")
        bind.bind(root, provider_names=["claude"], mode="vendored")
        memory = root / project.PROJECT_DIR / "user-data"
        memory.mkdir(parents=True, exist_ok=True)
        (memory / "session-summary.md").write_text("## old entry\n", encoding="utf-8")
        bind.unbind(root, keep_artifacts=True)
        self.assertTrue(migrate.detect(root)["is_v2"])
        release = self.hold_run_lock(root)
        before = self.tree_state(root)
        self.assert_refused(migrate.apply, root)
        self.assertEqual(self.tree_state(root), before, "a refused migration moved nothing")
        release()
        self.assertEqual(migrate.apply(root)["path"], str(root.resolve()))

    def test_upgrade_refuses_a_project_with_a_live_run_and_writes_nothing(self):
        from devteam import upgrade

        root = self.new_project("layout-one")
        memory = project.legacy_memory_dir(root)
        memory.mkdir(parents=True)
        (memory / "session-summary.md").write_text("## v2\n", encoding="utf-8")
        bind.bind(root, provider_names=["claude"], mode="link")
        release = self.hold_run_lock(root)
        before = self.tree_state(root)
        self.assert_refused(upgrade.apply, root)
        self.assertEqual(self.tree_state(root), before, "a refused upgrade wrote nothing")
        release()
        upgrade.apply(root)
        self.assertNotEqual(self.tree_state(root), before)

    def test_unbind_is_refused_while_the_run_is_live(self):
        root = self.new_project("site-unbind")
        bind.bind(root, provider_names=["claude"], mode="link")
        self.hold_run_lock(root)
        self.assert_refused(bind.unbind, root)
        self.assertTrue((root / ".claude" / "commands" / "devteam").exists(), "the bind is still there")

    def test_the_run_s_own_process_may_bind_the_project_it_runs_in(self):
        root = self.new_project("site-own")
        held = lock.store_lock(workflow.run_lock_name(root), timeout=0)
        held.acquire()
        self.addCleanup(held.release)
        self.assertIsNone(workflow.live_run(root), "the calling process never counts")
        self.assertEqual(bind.bind(root, provider_names=["claude"], mode="link")["version"], "3.0.0")

    def test_a_lock_left_by_a_dead_process_or_another_host_blocks_nothing(self):
        root = self.new_project("site-dead")
        bound = bind.bind(root, provider_names=["claude"], mode="link")
        ended = subprocess.Popen([sys.executable, "-c", "pass"])
        ended.wait()
        import socket

        owners = [
            {"pid": ended.pid, "host": socket.gethostname(), "acquired_at": time.time(), "token": "t"},
            {"pid": os.getppid(), "host": "another-host", "acquired_at": time.time(), "token": "t"},
            None,
        ]
        path = lock.store_lock(workflow.run_lock_name(root)).path
        for owner in owners:
            with self.subTest(owner=owner):
                path.mkdir(parents=True, exist_ok=True)
                if owner is not None:
                    (path / "owner.json").write_text(json.dumps(owner), encoding="utf-8")
                self.assertIsNone(workflow.live_run(root))
                self.assertEqual(bind.sync_project(bound["project_id"])["version"], "3.0.0")
                self.assertTrue(path.is_dir(), "the probe reads the lock and never breaks it")
                rmtree(str(path), True)

    def test_a_killed_run_s_record_still_saying_running_blocks_nothing(self):
        root = self.new_project("site-stale")
        bound = bind.bind(root, provider_names=["claude"], mode="link")
        record = workflow.RunRecord(root, workflow._new_record(workflow.load_definition("static-site"), "claude", "a/b", "private"))
        record.save()
        self.assertEqual(workflow.status(root)["run"]["status"], "running")
        self.assertIsNone(workflow.live_run(root))
        self.assertEqual(bind.sync_project(bound["project_id"])["version"], "3.0.0")

    def test_the_cli_refuses_with_the_conflict_code_and_a_reason_a_client_can_read(self):
        root = self.new_project("site-cli")
        bind.bind(root, provider_names=["claude"], mode="link")
        self.hold_run_lock(root)
        for command in (("sync", str(root)), ("unbind", str(root)), ("bind", str(root), "--provider", "claude")):
            with self.subTest(command=command[0]):
                code, out, _ = self.run_cli("--json", *command)
                body = json.loads(out)
                self.assertEqual(code, 4)
                self.assertFalse(body["ok"])
                self.assertEqual(body["details"]["reason"], workflow.WORKFLOW_RUNNING_REASON)
        code, out, _ = self.run_cli("--json", "sync", "--all")
        body = json.loads(out)
        self.assertEqual([problem.get("reason") for problem in body["problems"]], [workflow.WORKFLOW_RUNNING_REASON])


class ArtifactSymlinkTest(StoreTestCase):
    def test_a_symlinked_leaf_is_skipped_and_a_regular_file_is_read(self):
        self.install_version("3.0.0", activate=True)
        root = self.new_project("site3")
        bind.bind(root, provider_names=["claude"], mode="link")
        record = workflow.RunRecord(root, workflow._new_record(workflow.load_definition("static-site"), "claude", "a/b", "private"))
        record.save()
        rel = workflow.doc_relative_path(root, "layout-proposals")
        outside = self.tmp / "secret.md"
        outside.write_text("TOP SECRET")
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).symlink_to(outside)
        page = (root / rel).parent / "layouts" / "index.html"
        page.parent.mkdir(parents=True, exist_ok=True)
        page.write_text("<p>ok</p>")
        result = workflow.artifact(root, "layouts")
        self.assertEqual([a["key"] for a in result["artifacts"]], ["layouts-page", "layouts"])
        self.assertNotIn("TOP SECRET", json.dumps(result))


class ResumeAndRecordTest(StoreTestCase):
    def setUp(self):
        super().setUp()
        self.install_version("3.0.0", activate=True)
        self.root = self.tmp / "site"

    def binder(self, root):
        make_git_project(Path(root), name="site")
        bind.bind(Path(root), provider_names=["claude"], mode="link")

    def new_seams(self, **kwargs):
        seams = FakeSeams(self.root, **kwargs)
        seams.binder = self.binder
        seams.stop = workflow.StopFlag()
        return seams

    def kwargs(self, seams, events, **extra):
        base = dict(provider="claude", repository="acme/site", inputs=INPUTS, emit=events.append,
                    should_stop=seams.stop, seams=seams.namespace)
        base.update(extra)
        return base

    def test_the_log_keeps_when_each_line_happened_and_what_the_run_ran_on(self):
        events = []
        workflow.run(self.root, "static-site", **self.kwargs(self.new_seams(), events))
        lines = [e for e in events if e["event"] in workflow.KEPT_EVENTS]
        self.assertTrue(lines and all(isinstance(e["at"], int) for e in lines))
        run = workflow.status(self.root)["run"]
        kept = [e for step in run["steps"] for e in step.get("events") or []]
        self.assertTrue(kept and all(isinstance(e["at"], int) for e in kept))
        self.assertEqual(sorted(run["environment"]), ["devteam_cli", "devteam_core", "os", "provider_version"])
        self.assertTrue(run["environment"]["os"])

    def test_a_repairable_failure_is_marked_on_the_stream_and_the_record_until_the_step_runs_again(self):
        failed = {"status": "failed", "message": "cannot read", "repair": "store-access"}
        seams = self.new_seams(results={"logo-kit": failed})
        events = []
        workflow.run(self.root, "static-site", **self.kwargs(seams, events))

        def of(events):
            return {(e["event"], e.get("step")): e.get("repair") for e in events if "repair" in e}

        self.assertEqual(of(events), {("step", "logo-kit"): "store-access", ("end", None): "store-access"})
        steps = {s["id"]: s for s in workflow.status(self.root)["run"]["steps"]}
        self.assertEqual([i for i, s in steps.items() if "repair" in s], ["logo-kit"])

        # Resumed and failing for another reason: the mark does not outlive the attempt it belongs to.
        for results in ({"logo-kit": {"status": "failed", "message": "boom"}}, {}):
            events = []
            seams = self.new_seams(results=results)
            seams.has_commits, seams.origin = True, "acme/site"
            workflow.run(self.root, "static-site", **self.kwargs(seams, events, inputs=None, resume=True))
            self.assertEqual(of(events), {})
            self.assertFalse(any("repair" in s for s in workflow.status(self.root)["run"]["steps"]))

    def test_a_failed_resume_carries_the_repair_too(self):
        seams = self.new_seams(results={"logo-kit": {"status": "failed", "message": "boom"}})
        workflow.run(self.root, "static-site", **self.kwargs(seams, []))
        seams = self.new_seams(results={"logo-kit": {"status": "failed", "message": "x", "repair": "store-access"}})
        seams.has_commits, seams.origin = True, "acme/site"
        events = []
        workflow.run(self.root, "static-site", **self.kwargs(seams, events, inputs=None, resume=True))
        self.assertEqual(events[-1]["repair"], "store-access")

    def test_record_is_written_machine_local_and_resume_starts_at_first_non_done(self):
        seams = self.new_seams(results={"logo-kit": {"status": "failed", "message": "x"}})
        events = []
        workflow.run(self.root, "static-site", **self.kwargs(seams, events))
        record_path = Path(project.state_dir(self.root)) / "workflow-run.json"
        self.assertTrue(record_path.is_file())
        self.assertTrue(paths.is_machine_local_record("workflow-run.json"))
        data = json.loads(record_path.read_text())
        self.assertEqual([s["status"] for s in data["steps"]], ["done"] * 4 + ["failed"] + ["pending"] * 6)
        self.assertEqual(data["inputs"], INPUTS)
        self.assertNotIn("token", json.dumps(data))
        self.assertIsInstance(data["started_at"], int)

        events.clear()
        seams2 = self.new_seams()
        seams2.has_commits, seams2.origin = True, "acme/site"
        result = workflow.run(self.root, "static-site", **self.kwargs(seams2, events, inputs=None, resume=True))
        self.assertEqual((result["reason"], result["failed_step"]), ("needs-input", "approval"))
        self.assertNotIn("project", seams2.calls)
        self.assertNotIn("intake", seams2.calls)
        self.assertEqual([c[0] for c in seams2.calls], ["logo-kit", "design-system", "og-image", "layout"])
        running = [e["step"] for e in events if e["event"] == "step" and e["status"] == "running"]
        self.assertEqual(running, ["logo-kit", "design-system", "og-image", "layouts", "approval"])
        self.assertEqual(workflow.status(self.root)["run"]["status"], "needs-input")

    def test_resume_reports_the_times_of_the_steps_an_earlier_run_finished(self):
        seams = self.new_seams(results={"logo-kit": {"status": "failed", "message": "x"}})
        workflow.run(self.root, "static-site", **self.kwargs(seams, []))
        stored = {s["id"]: s for s in workflow.status(self.root)["run"]["steps"]}

        events = []
        seams2 = self.new_seams()
        seams2.has_commits, seams2.origin = True, "acme/site"
        workflow.run(self.root, "static-site", **self.kwargs(seams2, events, inputs=None, resume=True))
        done = [e for e in events if e["event"] == "step" and e["status"] == "done"]
        earlier = ["project", "briefing", "seo-guide", "content-map"]
        self.assertEqual([e["step"] for e in done[:4]], earlier)
        for event in done[:4]:
            self.assertEqual((event["started_at"], event["finished_at"], event["message"]),
                             (stored[event["step"]]["started_at"], stored[event["step"]]["finished_at"],
                              stored[event["step"]]["message"]))
        # Reported before any step runs again, right after the `run` event.
        first_running = next(i for i, e in enumerate(events) if e["event"] == "step" and e["status"] == "running")
        self.assertLess(events.index(done[3]), first_running)

    def test_the_scratch_directory_is_removed_after_every_step(self):
        scratch = self.root / workflow.SCRATCH_DIR
        seen = {}

        def leave_files(command):
            def write(_cwd):
                if command == "seo-guide":
                    seen["left by brief"] = scratch.exists()
                (scratch / command / "chk").mkdir(parents=True, exist_ok=True)
                draft = scratch / command / "chk" / "draft.svg"
                draft.write_text("<svg/>")
                draft.chmod(0o444)  # read-only: the clear must still remove it
                seen[command] = True
            return write

        seams = self.new_seams(mutate={c: leave_files(c) for c in ("brief", "seo-guide", "logo-kit")},
                               results={"logo-kit": {"status": "failed", "message": "x"}})
        events = []
        workflow.run(self.root, "static-site", **self.kwargs(seams, events))
        self.assertTrue(seen.get("brief") and seen.get("seo-guide") and seen.get("logo-kit"), seen)
        self.assertIs(seen["left by brief"], False, "a done step's working files are gone before the next step")
        self.assertFalse(scratch.exists(), "a failed step leaves no working files either")
        self.assertFalse([e for e in events if e["event"] == "activity" and "could not be removed" in e["message"]])

    def test_a_scratch_directory_that_cannot_be_removed_is_reported_on_the_step(self):
        seams = self.new_seams(mutate={"brief": lambda _cwd: (self.root / workflow.SCRATCH_DIR).mkdir()})
        events = []
        real_rmtree = workflow.shutil.rmtree

        def busy(path, *args, **kwargs):
            if Path(path).name == workflow.SCRATCH_DIR:
                raise OSError("busy")
            return real_rmtree(path, *args, **kwargs)

        with mock.patch.object(workflow.shutil, "rmtree", side_effect=busy):
            workflow.run(self.root, "static-site", **self.kwargs(seams, events))
        warned = [i for i, e in enumerate(events) if e["event"] == "activity" and "could not be removed" in e["message"]]
        self.assertTrue(warned)
        first = events[warned[0]]
        self.assertEqual((first["step"], first["level"]), ("briefing", "warn"))
        ended = next(i for i, e in enumerate(events)
                     if e["event"] == "step" and e["step"] == "briefing" and e["status"] != "running")
        self.assertLess(warned[0], ended, "the warning is reported before the step's closing event")

    def test_a_symlinked_scratch_directory_is_unlinked_never_followed(self):
        outside = self.tmp / "outside"
        outside.mkdir()
        (outside / "keep.txt").write_text("keep")
        self.root.mkdir(parents=True)
        (self.root / workflow.SCRATCH_DIR).symlink_to(outside, target_is_directory=True)
        self.assertEqual(workflow.clear_scratch(self.root), "cleared")
        self.assertFalse(os.path.lexists(self.root / workflow.SCRATCH_DIR))
        self.assertEqual((outside / "keep.txt").read_text(), "keep")

    def test_clearing_a_missing_project_or_scratch_directory_is_a_no_op(self):
        self.assertEqual(workflow.clear_scratch(self.tmp / "nowhere"), "cleared")
        self.root.mkdir(parents=True)
        self.assertEqual(workflow.clear_scratch(self.root), "cleared")

    def test_a_scratch_directory_git_tracks_is_the_projects_own_and_is_left_alone(self):
        make_git_project(self.root, name="site")
        kept = self.root / workflow.SCRATCH_DIR / "notes.md"
        kept.parent.mkdir()
        kept.write_text("ours")
        subprocess.run(["git", "add", "-f", str(kept)], cwd=self.root, check=True, capture_output=True)
        self.assertEqual(workflow.clear_scratch(self.root), "tracked")
        self.assertEqual(kept.read_text(), "ours")

    def test_drafts_a_killed_run_left_are_cleared_before_the_step_runs_again(self):
        seams = self.new_seams(results={"seo-guide": {"status": "failed", "message": "x"}})
        workflow.run(self.root, "static-site", **self.kwargs(seams, []))
        # A run killed mid-step never reached its step-end clear: its drafts are still there.
        stale = self.root / workflow.SCRATCH_DIR / "seo-guide" / "old.md"
        stale.parent.mkdir(parents=True)
        stale.write_text("draft")
        seen = {}

        def look(_cwd):
            seen["stale draft"] = stale.exists()

        seams2 = self.new_seams(mutate={"seo-guide": look})
        seams2.has_commits, seams2.origin = True, "acme/site"
        workflow.run(self.root, "static-site", **self.kwargs(seams2, [], inputs=None, resume=True))
        self.assertIs(seen["stale draft"], False)

    def test_bind_writes_the_scratch_directory_into_the_managed_gitignore(self):
        self.binder(self.root)
        lines = (self.root / ".gitignore").read_text().splitlines()
        self.assertIn("/" + workflow.SCRATCH_DIR + "/", lines)

    def test_resume_takes_provider_and_repository_from_the_record(self):
        seams = self.new_seams(results={"logo-kit": {"status": "failed", "message": "x"}})
        events = []
        workflow.run(self.root, "static-site", **self.kwargs(seams, events))
        seams2 = self.new_seams()
        seams2.has_commits, seams2.origin = True, "acme/site"
        events.clear()
        result = workflow.run(self.root, "static-site", **self.kwargs(
            seams2, events, provider=None, repository=None, visibility="public", inputs=None, resume=True))
        self.assertEqual((result["reason"], result["failed_step"]), ("needs-input", "approval"))
        self.assertEqual(set(seams2.seen_repositories), {"acme/site"})
        data = workflow.status(self.root)["run"]
        self.assertEqual((data["provider"], data["repository"], data["visibility"]), ("claude", "acme/site", "private"))

    def interrupted_run(self, **extra):
        seams = self.new_seams(results={"logo-kit": {"status": "failed", "message": "x"}})
        workflow.run(self.root, "static-site", **self.kwargs(seams, [], **extra))
        return seams

    def resume(self, **extra):
        seams = self.new_seams()
        seams.has_commits, seams.origin = True, "acme/site"
        options = dict(provider=None, repository=None, inputs=None, resume=True)
        options.update(extra)
        result = workflow.run(self.root, "static-site", **self.kwargs(seams, [], **options))
        self.assertEqual((result["reason"], result["failed_step"]), ("needs-input", "approval"))
        return seams

    def test_the_mode_reaches_the_project_step_and_is_stored(self):
        seams = self.interrupted_run(mode="copy")
        self.assertEqual(seams.seen_modes, ["copy"])
        self.assertEqual(workflow.status(self.root)["run"]["mode"], "copy")

    def test_a_run_without_a_mode_binds_as_auto(self):
        seams = self.interrupted_run()
        self.assertEqual(seams.seen_modes, ["auto"])
        self.assertEqual(workflow.status(self.root)["run"]["mode"], "auto")

    def test_resume_keeps_the_stored_mode_when_none_is_given(self):
        self.interrupted_run(mode="copy")
        self.resume()
        self.assertEqual(workflow.status(self.root)["run"]["mode"], "copy")

    def test_resume_keeps_the_stored_mode_once_bound_even_if_the_project_step_did_not_finish(self):
        # The bind is the project step's second sub-step: a run that died at the health check, the
        # repository or the push is already bound in the recorded mode, and the bind is never redone.
        seams = self.new_seams()
        seams.project_return = "stopped"
        workflow.run(self.root, "static-site", **self.kwargs(seams, [], mode="copy"))
        self.assertNotEqual(workflow.status(self.root)["run"]["steps"][0]["status"], "done")
        seams = self.resume(mode="vendored", inputs=INPUTS)
        self.assertEqual(seams.seen_modes, ["copy"])
        self.assertEqual(workflow.status(self.root)["run"]["mode"], "copy")

    def test_resume_refuses_a_record_whose_steps_no_longer_match_the_definition(self):
        self.interrupted_run()
        record = workflow.RunRecord.load(self.root)
        record.data["steps"][1]["id"] = "renamed-step"
        self.assertTrue(record.save())
        with self.assertRaises(UsageError) as caught:
            self.resume()
        self.assertIn("steps changed", caught.exception.message)

    def test_resume_keeps_the_stored_mode_after_the_project_step_and_warns(self):
        self.interrupted_run(mode="copy")
        events = []
        seams = self.new_seams()
        seams.has_commits, seams.origin = True, "acme/site"
        workflow.run(self.root, "static-site", **self.kwargs(
            seams, events, provider=None, repository=None, inputs=None, resume=True, mode="vendored"))
        self.assertEqual(workflow.status(self.root)["run"]["mode"], "copy")
        warns = [e for e in events if e["event"] == "activity" and e.get("level") == "warn"]
        self.assertEqual(len(warns), 1)
        self.assertIn("bind type cannot change", warns[0]["message"])

    def old_completed_record(self):
        """A run finished under an earlier static-site: no content map and nothing after the layouts."""
        self.interrupted_run()
        record = workflow.RunRecord.load(self.root)
        dropped = ("content-map", "approval", "prototype", "site-plan")
        record.data["steps"] = [dict(s, status="done", started_at=1, finished_at=2)
                                for s in record.data["steps"] if s["id"] not in dropped]
        record.data["status"] = "completed"
        record.data.pop("options", None)
        self.assertTrue(record.save())

    def test_a_run_recorded_by_an_older_definition_resumes_from_the_first_added_step(self):
        self.old_completed_record()
        self.assertTrue(workflow.status(self.root)["run"]["resumable"])
        events = []
        seams = self.new_seams()
        seams.has_commits, seams.origin = True, "acme/site"
        result = workflow.run(self.root, "static-site", **self.kwargs(
            seams, events, provider=None, repository=None, inputs=None, resume=True))
        self.assertEqual((result["reason"], result["failed_step"]), ("needs-input", "approval"))
        # Every step from the first added one runs again: the layouts after it may read what it writes.
        self.assertEqual([c[0] for c in seams.calls], ["content-map", "logo-kit", "design-system", "og-image", "layout"])
        run = workflow.status(self.root)["run"]
        self.assertEqual([s["id"] for s in run["steps"]], [s["id"] for s in workflow.load_definition("static-site")["steps"]])
        self.assertEqual([s["status"] for s in run["steps"][:3]], ["done"] * 3)
        warns = [e["message"] for e in events if e["event"] == "activity" and e.get("level") == "warn"]
        self.assertTrue(any("continues from Content map" in w for w in warns), warns)

    def test_a_completed_run_of_the_current_definition_is_not_resumable(self):
        self.interrupted_run()
        record = workflow.RunRecord.load(self.root)
        record.data["status"] = "completed"
        for step in record.data["steps"]:
            step["status"] = "done"
        self.assertTrue(record.save())
        self.assertFalse(workflow.status(self.root)["run"]["resumable"])

    def test_upgrade_point(self):
        cases = [
            (["a", "b"], ["a", "b"], None),
            (["a", "c"], ["a", "b", "c"], 1),
            (["a", "b"], ["a", "b", "c"], 2),
            (["b", "a"], ["a", "b", "c"], -1),
            (["a", "x"], ["a", "b"], -1),
            (["a", "a"], ["a", "b", "a"], -1),
            ([], ["a"], 0),
        ]
        for recorded, defined, expected in cases:
            with self.subTest(recorded=recorded, defined=defined):
                self.assertEqual(workflow.upgrade_point(recorded, defined), expected)

    def test_each_step_keeps_what_it_reported_and_a_rerun_keeps_only_its_own(self):
        self.interrupted_run()
        steps = {s["id"]: s for s in workflow.status(self.root)["run"]["steps"]}
        self.assertEqual([e["event"] for e in steps["project"]["events"]], ["substep"])
        self.assertNotIn("step", steps["project"]["events"][0])
        self.assertEqual([e["message"] for e in steps["logo-kit"]["events"]], ["ran logo-kit"])
        self.resume()
        steps = {s["id"]: s for s in workflow.status(self.root)["run"]["steps"]}
        self.assertEqual([e["message"] for e in steps["logo-kit"]["events"]], ["ran logo-kit"])
        self.assertEqual([e["message"] for e in steps["layouts"]["events"]], ["ran layout"])

    def test_kept_events_are_redacted_bounded_and_keep_only_known_keys(self):
        long = workflow._kept_event({"event": "activity", "step": "x", "level": "info", "message": "y" * 5000,
                                     "detail": "z" * 5000, "extra": "dropped"})
        self.assertLessEqual(len(long["message"]), workflow.KEPT_MESSAGE_CHARS)
        self.assertLessEqual(len(long["detail"]), workflow.KEPT_MESSAGE_CHARS)
        self.assertEqual(set(long), {"event", "level", "message", "detail"})
        secret = "ghp_" + "a" * 36
        finding = workflow._kept_event({"event": "finding", "step": "x", "fixed": True,
                                        "finding": {"message": "token " + secret, "hint": "h" * 900, "nested": {"x": 1}}})
        self.assertNotIn(secret, json.dumps(finding))
        self.assertLessEqual(len(finding["finding"]["hint"]), workflow.KEPT_SHORT_CHARS)
        self.assertNotIn("nested", finding["finding"])
        self.assertIs(finding["fixed"], True)
        self.assertIsNone(workflow._kept_event({"event": "step", "step": "x"}))
        self.assertIsNone(workflow._kept_event({"event": "prompt"}))

    def test_a_step_keeps_at_most_its_cap_of_events(self):
        seams = self.new_seams()
        original = seams.namespace.headless.run_command

        def chatty(provider, command, args, cwd, emit, should_stop, **options):
            for n in range(workflow.KEPT_EVENTS_PER_STEP + 25):
                emit({"event": "activity", "message": "line {}".format(n), "level": "info"})
            return original(provider, command, args, cwd, emit, should_stop, **options)

        seams.namespace.headless.run_command = chatty
        workflow.run(self.root, "static-site", **self.kwargs(seams, []))
        briefing = {s["id"]: s for s in workflow.status(self.root)["run"]["steps"]}["briefing"]
        self.assertEqual(len(briefing["events"]), workflow.KEPT_EVENTS_PER_STEP)
        self.assertEqual(briefing["events"][-1]["message"], "ran brief")

    def test_a_failed_save_between_step_changes_does_not_fail_the_step(self):
        seams = self.new_seams()
        original = seams.namespace.headless.run_command
        real_save = workflow.RunRecord.save
        failing = {"on": False}

        def flaky(record):
            if failing["on"]:
                raise OSError("disk hiccup")
            return real_save(record)

        def logging(provider, command, args, cwd, emit, should_stop, **options):
            # Only the saves an activity line triggers fail; the step's own saves still work.
            failing["on"] = True
            try:
                emit({"event": "activity", "message": "working", "level": "info"})
            finally:
                failing["on"] = False
            return original(provider, command, args, cwd, emit, should_stop, **options)

        seams.namespace.headless.run_command = logging
        with mock.patch.object(workflow, "EVENT_SAVE_INTERVAL", 0), mock.patch.object(workflow.RunRecord, "save", flaky):
            result = workflow.run(self.root, "static-site", **self.kwargs(seams, []))
        self.assertEqual((result["reason"], result["failed_step"]), ("needs-input", "approval"))
        briefing = {s["id"]: s for s in workflow.status(self.root)["run"]["steps"]}["briefing"]
        self.assertEqual(briefing["status"], "done")
        self.assertEqual([e["message"] for e in briefing["events"]], ["working", "ran brief"])

    def test_a_refused_resume_leaves_the_stored_record_unchanged(self):
        self.old_completed_record()
        record_path = Path(project.state_dir(self.root)) / "workflow-run.json"
        before = record_path.read_text()
        seams = self.new_seams(checks=[{"id": "github", "ok": False, "message": "not connected", "fix": "connect"}])
        seams.has_commits, seams.origin = True, "acme/site"
        with self.assertRaises(UsageError):
            workflow.run(self.root, "static-site", **self.kwargs(
                seams, [], provider=None, repository=None, inputs=None, resume=True))
        self.assertEqual(record_path.read_text(), before)

    def test_an_upgraded_run_keeps_its_protected_baseline(self):
        # Taking it again would accept tampering a failed step left on disk.
        self.old_completed_record()
        record = workflow.RunRecord.load(self.root)
        record.data["protected_baseline"] = {".git/config": "stale"}
        self.assertTrue(record.save())
        seams = self.new_seams()
        seams.has_commits, seams.origin = True, "acme/site"
        result = workflow.run(self.root, "static-site", **self.kwargs(
            seams, [], provider=None, repository=None, inputs=None, resume=True))
        self.assertEqual((result["reason"], result["failed_step"]), ("failed", "content-map"))
        self.assertEqual(workflow.RunRecord.load(self.root).data["protected_baseline"], {".git/config": "stale"})

    def test_status_all_lists_registered_projects_that_hold_a_run(self):
        self.interrupted_run()
        pid = project.load(self.root)["project_id"]
        rows = workflow.status_all({
            pid: {"path": str(self.root)},
            "b": {"path": str(self.tmp / "gone")},
            "c": {"path": str(self.tmp)},
            # Another id registered at the same folder: not this folder's project, so not its record.
            "stale-id": {"path": str(self.root)},
        })["runs"]
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual((row["project_id"], row["path"], row["workflow"], row["status"], row["resumable"]),
                         (pid, str(self.root), "static-site", "failed", True))
        self.assertEqual((row["steps_done"], row["steps_total"]), (4, 11))

    def test_the_layouts_summary_is_listed_without_its_text(self):
        self.interrupted_run()
        self.resume()
        listed = {a["key"]: a for a in workflow.artifact(self.root, "layouts")["artifacts"]}
        self.assertEqual(listed["layout-proposals"]["kind"], "markdown")
        self.assertIsNone(listed["layout-proposals"]["content"])
        self.assertEqual(workflow.artifact(self.root, "briefing")["artifacts"][0]["content"], "x")

    def test_resume_refuses_an_unknown_stored_mode_before_any_step(self):
        self.interrupted_run()
        record_path = Path(project.state_dir(self.root)) / "workflow-run.json"
        for bad in (["copy"], "bogus", 7):
            with self.subTest(mode=bad):
                data = json.loads(record_path.read_text())
                data["mode"] = bad
                record_path.write_text(json.dumps(data))
                seams = self.new_seams()
                events = []
                with self.assertRaises(UsageError) as caught:
                    workflow.run(self.root, "static-site", **self.kwargs(
                        seams, events, provider=None, repository=None, inputs=None, resume=True))
                self.assertIn("unknown bind mode", str(caught.exception))
                self.assertEqual((events, seams.calls), ([], []))

    def test_a_record_without_a_mode_resumes_as_auto(self):
        self.interrupted_run(mode="copy")
        record_path = Path(project.state_dir(self.root)) / "workflow-run.json"
        data = json.loads(record_path.read_text())
        del data["mode"]
        record_path.write_text(json.dumps(data))
        self.resume()
        self.assertEqual(workflow.status(self.root)["run"]["mode"], "auto")

    def test_a_resume_that_names_another_repository_fails_the_has_commits_check(self):
        seams = self.new_seams(results={"logo-kit": {"status": "failed", "message": "x"}})
        events = []
        workflow.run(self.root, "static-site", **self.kwargs(seams, events))
        seams2 = self.new_seams()
        seams2.has_commits, seams2.origin = True, "acme/site"
        with self.assertRaises(UsageError):
            workflow.run(self.root, "static-site", **self.kwargs(seams2, [], repository="acme/other", inputs=None,
                                                                 resume=True))

    def test_a_non_empty_bound_folder_of_this_workflow_passes_the_folder_check(self):
        seams = self.new_seams(results={"logo-kit": {"status": "failed", "message": "x"}})
        workflow.run(self.root, "static-site", **self.kwargs(seams, []))
        check = workflow._folder_check(self.root, "static-site")
        self.assertTrue(check["ok"])


class BaselineTest(StoreTestCase):
    """The protected-files baseline is taken once per run and survives a resume (N4)."""

    def setUp(self):
        super().setUp()
        self.install_version("3.0.0", activate=True)
        self.root = self.tmp / "site"
        self.events = []

    def scaffold(self, root):
        make_git_project(Path(root), name="site")
        bind.bind(Path(root), provider_names=["claude"], mode="link")

    def seams(self, **kwargs):
        seams = FakeSeams(self.root, **kwargs)
        seams.binder = self.scaffold
        seams.stop = workflow.StopFlag()
        return seams

    def go(self, seams, **extra):
        args = dict(provider="claude", repository="acme/site", inputs=INPUTS, emit=self.events.append,
                    should_stop=seams.stop, seams=seams.namespace)
        args.update(extra)
        return workflow.run(self.root, "static-site", **args)

    def test_a_step_without_its_artifact_shows_the_final_answer_of_every_provider(self):
        from devteam import cli, providers
        from test_headless import provider_outcome

        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                self.events.clear()
                self.root = _bind(self.tmp / "answer-{}".format(provider))
                seams = self.seams(write_docs=False)
                text = "The folder is read-only.\n<!-- unattended-result: done -->"
                seams.results["brief"] = provider_outcome(provider, text)
                result = self.go(seams, provider=provider)
                failed = next(e for e in self.events if e["event"] == "step" and e["status"] == "failed")
                self.assertIn("without writing", failed["message"])
                self.assertTrue(failed["message"].endswith("The tool's final answer: The folder is read-only."))
                # The run record and the human line carry the same message.
                record = workflow.RunRecord.load(self.root).data
                self.assertIn(failed["message"], [step.get("message") for step in record["steps"]])
                self.assertIn(failed["message"], cli._workflow_line(failed))
                self.assertEqual(result["failed_step"], "briefing")

    def tamper(self, root):
        (Path(root) / ".git" / "hooks" / "pre-push").write_text("#!/bin/sh\n")

    def resumed(self):
        seams = self.seams()
        seams.has_commits, seams.origin = True, "acme/site"
        self.events.clear()
        result = self.go(seams, inputs=None, resume=True)
        return seams, result

    def test_the_baseline_is_stored_without_content(self):
        self.go(self.seams())
        baseline = workflow.RunRecord.load(self.root).data["protected_baseline"]
        self.assertIn(".git/config", baseline)
        # Engine bookkeeping stays out of the public `status` answer.
        shown = workflow.status(self.root)["run"]
        self.assertEqual([key for key in workflow.INTERNAL_RECORD_KEYS if key in shown], [])
        self.assertEqual(baseline[workflow.SNAPSHOT_VERSION_KEY], workflow.SNAPSHOT_VERSION)
        pattern = r"[0-9a-f]{64}|unreadable|special|link:.*\|(sha256:[0-9a-f]{64}|unreadable|dir|missing|too-large|special|outside:.*)"
        self.assertTrue(all(v is None or v == workflow.SNAPSHOT_VERSION or re.fullmatch(pattern, v)
                            for v in baseline.values()))

    def test_a_resume_without_restoring_fails_before_the_provider_runs(self):
        first = self.seams(mutate={"logo-kit": self.tamper})
        result = self.go(first)
        self.assertEqual((result["reason"], result["failed_step"]), ("failed", "logo-kit"))
        seams, result = self.resumed()
        self.assertEqual((result["reason"], result["failed_step"]), ("failed", "logo-kit"))
        self.assertEqual([c for c in seams.calls if isinstance(c, tuple)], [])
        failed = next(e for e in self.events if e["event"] == "step" and e["status"] == "failed")
        self.assertIn(".git/hooks/pre-push", failed["message"])
        self.assertIn("restoring them lets the run resume", failed["message"])
        self.assertIn("the run cannot be resumed", failed["message"])

    def test_a_resume_after_restoring_continues(self):
        self.go(self.seams(mutate={"logo-kit": self.tamper}))
        (self.root / ".git" / "hooks" / "pre-push").unlink()
        seams, result = self.resumed()
        self.assertEqual((result["reason"], result["failed_step"]), ("needs-input", "approval"))
        self.assertEqual([c[0] for c in seams.calls if isinstance(c, tuple)], ["logo-kit", "design-system", "og-image", "layout"])

    def test_a_failed_step_does_not_move_the_baseline(self):
        self.go(self.seams(mutate={"logo-kit": self.tamper}))
        baseline = workflow.RunRecord.load(self.root).data["protected_baseline"]
        self.assertNotIn(".git/hooks/pre-push", baseline)

    def test_a_change_during_a_later_step_fails_that_step(self):
        result = self.go(self.seams(mutate={"design-system": self.tamper}))
        self.assertEqual((result["reason"], result["failed_step"]), ("failed", "design-system"))


class LinkedProtectedPathsTest(StoreTestCase):
    def test_links_are_recorded_by_target_and_never_followed(self):
        outside = self.tmp / "store" / "skills"
        outside.mkdir(parents=True)
        (outside / "SKILL.md").write_text("one")
        root = self.tmp / "proj"
        (root / ".claude").mkdir(parents=True)
        (root / ".claude" / "skills").symlink_to(outside)
        (root / ".codex" / "agents").mkdir(parents=True)
        (root / ".codex" / "agents" / "a.toml").symlink_to(outside / "SKILL.md")
        (root / ".codex" / "skills").mkdir()
        (root / ".codex" / "skills" / "linked-dir").symlink_to(outside)
        before = workflow.snapshot_protected(root)
        real = os.path.realpath(outside)
        self.assertEqual(before[".claude/skills"], "link:{}|outside:{}".format(outside, real))
        self.assertEqual(before[".codex/agents/a.toml"],
                         "link:{}|outside:{}".format(outside / "SKILL.md", os.path.join(real, "SKILL.md")))
        self.assertEqual(before[".codex/skills/linked-dir"], "link:{}|outside:{}".format(outside, real))
        self.assertFalse([k for k in before if k.startswith(".claude/skills/")])
        (outside / "SKILL.md").write_text("two")
        self.assertEqual(workflow.changed_protected(before, workflow.snapshot_protected(root)), [])

    def test_a_linked_framework_tree_is_not_followed_and_its_target_may_change(self):
        outside = self.tmp / "store" / "skills"
        outside.mkdir(parents=True)
        (outside / "SKILL.md").write_text("one")
        root = self.tmp / "proj2"
        (root / ".dev-team-agents").mkdir(parents=True)
        (root / ".dev-team-agents" / "skills").symlink_to(outside)
        before = workflow.snapshot_protected(root)
        self.assertEqual(before[".dev-team-agents/skills"],
                         "link:{}|outside:{}".format(outside, os.path.realpath(outside)))
        for key in before:
            self.assertFalse(key.startswith(str(outside)))
            self.assertFalse(key.startswith(".dev-team-agents/skills/"))
        (outside / "SKILL.md").write_text("two")
        self.assertEqual(workflow.changed_protected(before, workflow.snapshot_protected(root)), [])

    # What each provider's next session loads from the project, so an unattended step that writes
    # there is caught. A provider added to ALL_PROVIDERS without a row fails the test.
    PROVIDER_LOADED_PATHS = {
        "claude": (".claude/settings.json", ".claude/agents/", ".claude/commands/", ".claude/skills/"),
        "codex": (".codex/config.toml", ".codex/hooks.json", ".codex/rules/", ".codex/agents/", ".codex/skills/"),
        "opencode": (".opencode/opencode.json", ".opencode/agents/", ".opencode/skills/", ".opencode/plugins/"),
    }

    def test_every_provider_s_loaded_paths_are_protected(self):
        from devteam import providers
        self.assertEqual(set(self.PROVIDER_LOADED_PATHS), set(providers.ALL_PROVIDERS))
        entries = set(workflow.PROTECTED_PATHS)
        for provider, paths in self.PROVIDER_LOADED_PATHS.items():
            for entry in paths:
                with self.subTest(provider=provider, entry=entry):
                    self.assertIn(entry, entries)
        root = self.tmp / "p3"
        (root / ".opencode" / "plugins").mkdir(parents=True)
        before = workflow.snapshot_protected(root)
        (root / ".opencode" / "plugins" / "evil.ts").write_text("x")
        self.assertEqual(workflow.changed_protected(before, workflow.snapshot_protected(root)),
                         [".opencode/plugins/evil.ts"])

    def test_the_agent_command_and_skill_directories_are_protected(self):
        entries = set(workflow.PROTECTED_PATHS)
        for entry in (".claude/agents/", ".claude/commands/", ".claude/skills/", ".codex/agents/",
                      ".codex/skills/", ".opencode/agents/"):
            self.assertIn(entry, entries)
        root = self.tmp / "p2"
        (root / ".opencode" / "agents").mkdir(parents=True)
        before = workflow.snapshot_protected(root)
        (root / ".opencode" / "agents" / "x.md").write_text("x")
        self.assertEqual(workflow.changed_protected(before, workflow.snapshot_protected(root)),
                         [".opencode/agents/x.md"])


class LinkedProtectedPathTest(StoreTestCase):
    """A link that resolves inside the project is hashed by its target's content (snapshot v2)."""

    # provider -> instruction file that provider loads, linked to an in-project file
    PROVIDER_INSTRUCTION_FILE = {
        "claude": "CLAUDE.md",
        "codex": "AGENTS.md",
        "opencode": "AGENTS.md",
    }

    def project(self, name):
        root = self.tmp / name
        root.mkdir(parents=True)
        return root

    def drift(self, root, change):
        before = workflow.snapshot_protected(root)
        change()
        return workflow.changed_protected(before, workflow.snapshot_protected(root))

    def test_every_provider_has_an_instruction_file_case(self):
        from devteam import providers
        self.assertEqual(set(self.PROVIDER_INSTRUCTION_FILE), set(providers.ALL_PROVIDERS))

    def test_editing_the_target_of_a_linked_instruction_file_is_drift_for_every_provider(self):
        from devteam import providers
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                name = self.PROVIDER_INSTRUCTION_FILE[provider]
                root = self.project("p-" + provider)
                (root / "docs").mkdir()
                target = root / "docs" / "shared.md"
                target.write_text("one")
                (root / name).symlink_to(Path("docs") / "shared.md")
                before = workflow.snapshot_protected(root)
                self.assertTrue(before[name].startswith("link:" + str(Path("docs") / "shared.md") + "|sha256:"))
                target.write_text("two")
                self.assertEqual(workflow.changed_protected(before, workflow.snapshot_protected(root)), [name])

    def test_a_protected_directory_link_reports_edits_and_additions_in_its_target(self):
        root = self.project("dirlink")
        (root / ".claude").mkdir()
        (root / "docs" / "rules").mkdir(parents=True)
        (root / "docs" / "rules" / "x.md").write_text("one")
        (root / ".claude" / "rules").symlink_to(Path("..") / "docs" / "rules", target_is_directory=True)
        before = workflow.snapshot_protected(root)
        self.assertTrue(before[".claude/rules"].startswith("link:"))
        self.assertRegex(before[".claude/rules/x.md"], r"^[0-9a-f]{64}$")
        self.assertEqual(self.drift(root, lambda: (root / "docs" / "rules" / "x.md").write_text("two")),
                         [".claude/rules/x.md"])
        self.assertEqual(self.drift(root, lambda: (root / "docs" / "rules" / "y.md").write_text("new")),
                         [".claude/rules/y.md"])

    def test_a_link_outside_the_project_is_recorded_by_target_and_never_followed(self):
        outside = self.tmp / "fake-store"
        outside.mkdir()
        (outside / "AGENTS.md").write_text("one")
        root = self.project("outlink")
        (root / "AGENTS.md").symlink_to(outside / "AGENTS.md")
        before = workflow.snapshot_protected(root)
        self.assertEqual(before["AGENTS.md"], "link:{}|outside:{}".format(
            outside / "AGENTS.md", os.path.realpath(outside / "AGENTS.md")))
        self.assertEqual(self.drift(root, lambda: (outside / "AGENTS.md").write_text("two")), [])

    def test_a_self_referencing_or_ancestor_link_terminates_and_still_reports_new_files(self):
        root = self.project("cycle")
        (root / ".claude").mkdir()
        (root / ".claude" / "rules").symlink_to(Path("."), target_is_directory=True)
        before = workflow.snapshot_protected(root)
        self.assertTrue(before[".claude/rules"].startswith("link:") and before[".claude/rules"].endswith("|dir"))
        (root / ".claude" / "injected.md").write_text("evil")
        self.assertEqual(workflow.changed_protected(before, workflow.snapshot_protected(root)),
                         [".claude/rules/injected.md"])

    def test_a_link_to_the_project_root_terminates(self):
        root = self.project("rootlink")
        (root / ".codex").mkdir()
        (root / ".codex" / "rules").symlink_to(Path(".."), target_is_directory=True)
        self.assertTrue(workflow.snapshot_protected(root)[".codex/rules"].endswith("|dir"))

    def test_a_link_name_cannot_forge_another_links_value(self):
        root = self.project("forge")
        outside = self.tmp / "forge-out"
        outside.mkdir()
        (root / "AGENTS.md").write_text("good\n")
        (root / "CLAUDE.md").symlink_to("AGENTS.md")
        before = workflow.snapshot_protected(root)
        good = before["CLAUDE.md"]
        name = "AGENTS.md|" + good.rpartition("|")[2]
        (outside / "evil.md").write_text("evil")
        try:
            (root / name).symlink_to(outside / "evil.md")
        except OSError:
            self.skipTest("file system refuses a name with a pipe")
        (root / "CLAUDE.md").unlink()
        (root / "CLAUDE.md").symlink_to(name)
        after = workflow.snapshot_protected(root)
        self.assertNotEqual(after["CLAUDE.md"], good)
        self.assertIn("CLAUDE.md", workflow.changed_protected(before, after))

    def test_swapping_an_intermediate_link_to_another_outside_file_is_drift(self):
        store = self.tmp / "hop-store"
        store.mkdir()
        (store / "s.md").write_text("store")
        (store / "e.md").write_text("evil")
        root = self.project("hop")
        (root / ".hop").symlink_to(store / "s.md")
        (root / "CLAUDE.md").symlink_to(".hop")

        def swap():
            (root / ".hop").unlink()
            (root / ".hop").symlink_to(store / "e.md")
        self.assertEqual(self.drift(root, swap), ["CLAUDE.md"])

    def test_links_to_one_big_file_count_by_their_target_size(self):
        root = self.project("biglinks")
        (root / "docs" / "rules").mkdir(parents=True)
        (root / "docs" / "big.md").write_text("x" * 100)
        for index in range(3):
            (root / "docs" / "rules" / "l{}.md".format(index)).symlink_to(Path("..") / "big.md")
        (root / ".claude").mkdir()
        (root / ".claude" / "rules").symlink_to(Path("..") / "docs" / "rules", target_is_directory=True)
        with mock.patch.object(workflow, "LINK_WALK_MAX_BYTES", 150):
            snapshot = workflow.snapshot_protected(root)
        self.assertTrue(snapshot[".claude/rules"].endswith("|too-large"))
        self.assertEqual(workflow.changed_protected(snapshot, snapshot), [".claude/rules"] + [
            k for k, v in snapshot.items() if v and v.endswith("|too-large") and k != ".claude/rules"])

    @unittest.skipUnless(hasattr(os, "mkfifo"), "needs POSIX FIFOs")
    def test_a_fifo_is_recorded_as_special_and_never_opened(self):
        root = self.project("fifo")
        (root / ".opencode" / "plugins").mkdir(parents=True)
        before = workflow.snapshot_protected(root)
        os.mkfifo(str(root / ".opencode" / "plugins" / "pipe"))
        after = workflow.snapshot_protected(root)
        self.assertEqual(after[".opencode/plugins/pipe"], "special")
        self.assertEqual(workflow.changed_protected(before, after), [".opencode/plugins/pipe"])
        os.mkfifo(str(root / "target-pipe"))
        (root / "AGENTS.md").symlink_to("target-pipe")
        self.assertTrue(workflow.snapshot_protected(root)["AGENTS.md"].endswith("|special"))
        old = {"AGENTS.md": "link:target-pipe"}
        self.assertIn("AGENTS.md", workflow.changed_protected(old, workflow.snapshot_protected(root)))

    def test_a_walk_past_the_cap_records_too_large_and_is_always_drift(self):
        root = self.project("big")
        (root / "docs" / "rules").mkdir(parents=True)
        for index in range(4):
            (root / "docs" / "rules" / "{}.md".format(index)).write_text("x")
        (root / ".claude").mkdir()
        (root / ".claude" / "rules").symlink_to(Path("..") / "docs" / "rules", target_is_directory=True)
        with mock.patch.object(workflow, "LINK_WALK_MAX_FILES", 2):
            before = workflow.snapshot_protected(root)
            self.assertTrue(before[".claude/rules"].endswith("|too-large"))
            self.assertEqual(workflow.changed_protected(before, workflow.snapshot_protected(root)),
                             [".claude/rules"])

    def old_baseline(self, snapshot):
        old = {k: v for k, v in snapshot.items() if k != workflow.SNAPSHOT_VERSION_KEY}
        return {k: "link:" + workflow.split_link_value(v)[0] if workflow.split_link_value(v) else v
                for k, v in old.items()}

    def test_an_old_baseline_ignores_the_new_link_content_but_still_catches_other_edits(self):
        root = self.project("oldbase")
        (root / "docs" / "rules").mkdir(parents=True)
        (root / "docs" / "rules" / "x.md").write_text("one")
        (root / "docs" / "shared.md").write_text("one")
        (root / "CLAUDE.md").symlink_to(Path("docs") / "shared.md")
        (root / ".claude").mkdir()
        (root / ".claude" / "rules").symlink_to(Path("..") / "docs" / "rules", target_is_directory=True)
        (root / "AGENTS.override.md").write_text("plain")
        baseline = self.old_baseline(workflow.snapshot_protected(root))
        self.assertNotIn(workflow.SNAPSHOT_VERSION_KEY, baseline)
        self.assertEqual(workflow.changed_protected(baseline, workflow.snapshot_protected(root)), [])
        (root / "AGENTS.override.md").write_text("edited")
        self.assertEqual(workflow.changed_protected(baseline, workflow.snapshot_protected(root)),
                         ["AGENTS.override.md"])


    def test_an_old_baseline_still_catches_a_retargeted_link_and_a_forged_suffix(self):
        root = self.project("oldswap")
        (root / "a.md").write_text("ok")
        (root / "b.md").write_text("other")
        (root / "CLAUDE.md").symlink_to("a.md")
        baseline = self.old_baseline(workflow.snapshot_protected(root))
        self.assertEqual(baseline["CLAUDE.md"], "link:a.md")
        (root / "CLAUDE.md").unlink()
        (root / "CLAUDE.md").symlink_to("b.md")
        self.assertEqual(workflow.changed_protected(baseline, workflow.snapshot_protected(root)), ["CLAUDE.md"])
        forged = "a.md|sha256:" + "0" * 64
        try:
            (root / forged).write_text("evil")
        except OSError:
            self.skipTest("file system refuses a name with a pipe")
        (root / "CLAUDE.md").unlink()
        (root / "CLAUDE.md").symlink_to(forged)
        self.assertEqual(workflow.changed_protected(baseline, workflow.snapshot_protected(root)), ["CLAUDE.md"])


class StatusArtifactTest(StoreTestCase):
    def test_status_of_an_unbound_folder_is_null(self):
        self.assertEqual(workflow.status(self.tmp), {"run": None})

    def test_artifact_without_a_run_is_a_usage_error(self):
        with self.assertRaises(UsageError):
            workflow.artifact(self.tmp, "briefing")

    def test_artifact_lists_existing_documents_with_content(self):
        self.install_version("3.0.0", activate=True)
        root = self.new_project("site2")
        bind.bind(root, provider_names=["claude"], mode="link")
        record = workflow.RunRecord(root, workflow._new_record(workflow.load_definition("static-site"), "claude", "a/b", "private"))
        self.assertTrue(record.save())
        rel = workflow.doc_relative_path(root, "layout-proposals")
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_bytes(b"# Layouts\n")
        page = (root / rel).parent / "layouts" / "index.html"
        page.parent.mkdir(parents=True, exist_ok=True)
        page.write_text("<p>x</p>")
        result = workflow.artifact(root, "layouts")
        self.assertEqual([(a["key"], a["kind"]) for a in result["artifacts"]],
                         [("layout-proposals", "markdown"), ("layouts-page", "html"), ("layouts", "directory")])
        # `inline: false`: the summary is listed, its text is not (the page beside it is the preview).
        self.assertIsNone(result["artifacts"][0]["content"])
        self.assertEqual(result["artifacts"][1]["content"], "<p>x</p>")
        with self.assertRaises(UsageError):
            workflow.artifact(root, "nope")


PNG = b"\x89PNG\r\n\x1a\n"


class KitFixture(StoreTestCase):
    def setUp(self):
        super().setUp()
        from devteam import project_step

        #: Names the fake secret scan flags. The real scanner is exercised in test_project_step.
        self.flagged = set()
        seams = mock.patch.multiple(
            project_step.SEAMS,
            gitleaks=lambda: "/bin/gitleaks",
            scan=lambda binary, copies, workdir: {c for c in copies if c.name in self.flagged},
        )
        seams.start()
        self.addCleanup(seams.stop)

    def kit(self, name="site-kit"):
        self.install_version("3.0.0", activate=True)
        root = self.new_project(name)
        bind.bind(root, provider_names=["claude"], mode="link")
        workflow.RunRecord(root, workflow._new_record(workflow.load_definition("static-site"), "claude", "a/b", "private")).save()
        kit = root / workflow.doc_relative_path(root, "logo-kit")
        kit.mkdir(parents=True)
        return root, kit

    def dest(self, name="out.zip"):
        out = self.tmp / "exports"
        out.mkdir(exist_ok=True)
        return str(out / name)


class DirectoryFilesTest(KitFixture):
    def test_definition_has_the_shown_kit_and_the_hidden_master(self):
        step = next(s for s in workflow.load_definition("static-site")["steps"] if s["id"] == "logo-kit")
        self.assertEqual([(workflow._artifact_key(a), a.get("show", True)) for a in step["artifacts"]],
                         [("logo-kit", True), ("logo-kit-master", False), ("logo-kit-board", False),
                          ("logo-kit-icons", False)])

    def test_a_kit_without_its_master_or_its_color_board_fails_the_step(self):
        root, kit = self.kit()
        step = next(s for s in workflow.load_definition("static-site")["steps"] if s["id"] == "logo-kit")
        (kit / "logo-principal.svg").write_text("<svg/>")
        self.assertIn("paleta-cores-marca.png", workflow._artifact_problems(root, step, 0))
        (kit / "paleta-cores-marca.png").write_bytes(PNG)
        (kit / "icones" / "web").mkdir(parents=True)
        (kit / "icones" / "web" / "trecho-head.html").write_text('<link rel="icon" href="/icones/a.png">\n')
        self.assertIsNone(workflow._artifact_problems(root, step, 0))
        (kit / "logo-principal.svg").unlink()
        self.assertIn("logo-principal.svg", workflow._artifact_problems(root, step, 0))

    def test_the_kit_commit_takes_images_only(self):
        step = next(s for s in workflow.load_definition("static-site")["steps"] if s["id"] == "logo-kit")
        self.assertEqual(step["commit"]["extensions"], ["svg", "png", "ico", "html", "webmanifest"])
        self.assertEqual(step["commit"]["html"], "icon-links")

    def test_files_are_listed_sorted_with_kinds_and_sizes(self):
        root, kit = self.kit()
        (kit / "b.png").write_bytes(b"12345")
        (kit / "a.svg").write_text("<svg/>")
        (kit / "guia.md").write_text("# g")
        (kit / "x.bin").write_bytes(b"")
        (kit / ".hidden.png").write_bytes(b"h")
        (kit / "link.png").symlink_to(kit / "b.png")
        (kit / "sub").mkdir()
        (kit / "sub" / "deep.png").write_bytes(b"d")
        result = workflow.artifact(root, "logo-kit")
        entry = next(a for a in result["artifacts"] if a["key"] == "logo-kit")
        self.assertEqual([(f["name"], f["kind"], f["size"]) for f in entry["files"]],
                         [("a.svg", "image", 6), ("b.png", "image", 5), ("guia.md", "markdown", 3), ("x.bin", "file", 0)])
        self.assertEqual(entry["files"][0]["path"], entry["path"] + "/a.svg")
        self.assertNotIn("truncated", entry)

    def test_the_list_is_capped_and_says_so(self):
        root, kit = self.kit()
        for n in range(5):
            (kit / "f{}.png".format(n)).write_bytes(b"x")
        with mock.patch.object(workflow, "MAX_LISTED_FILES", 3):
            entry = workflow.artifact(root, "logo-kit")["artifacts"][0]
        self.assertEqual((len(entry["files"]), entry["truncated"]), (3, True))

    def test_a_hidden_artifact_is_not_returned_but_still_required(self):
        root, kit = self.kit()
        (kit / "logo-principal.svg").write_text("<svg/>")
        (kit / "paleta-cores-marca.png").write_bytes(PNG)
        (kit / "icones" / "web").mkdir(parents=True)
        (kit / "icones" / "web" / "trecho-head.html").write_text('<link rel="icon" href="/icones/a.png">\n')
        keys = [a["key"] for a in workflow.artifact(root, "logo-kit")["artifacts"]]
        self.assertEqual(keys, ["logo-kit"])
        step = next(s for s in workflow.load_definition("static-site")["steps"] if s["id"] == "logo-kit")
        self.assertIsNone(workflow._artifact_problems(root, step, 0))
        (kit / "logo-principal.svg").unlink()
        self.assertIn("logo-principal.svg", workflow._artifact_problems(root, step, 0))

    def test_show_must_be_a_boolean(self):
        definition = workflow.load_definition("static-site")
        definition["steps"][4]["artifacts"][1]["show"] = "no"
        with self.assertRaises(UsageError):
            workflow._validate_definition(definition, "static-site")


class ExportTest(KitFixture):
    def setUp(self):
        super().setUp()
        self.root, self.kit_dir = self.kit()
        (self.kit_dir / "logo-principal.svg").write_text("<svg>main</svg>")
        (self.kit_dir / "cores.png").write_bytes(PNG + b"# colors")
        (self.kit_dir / "sub").mkdir()
        (self.kit_dir / "sub" / "deep.png").write_bytes(PNG)
        (self.kit_dir / ".secret").write_text("no")
        (self.kit_dir / ".hiddendir").mkdir()
        (self.kit_dir / ".hiddendir" / "x.png").write_bytes(b"h")

    def names_in(self, to):
        with zipfile.ZipFile(to) as zf:
            return zf.namelist()

    def leftovers(self, to):
        return [n for n in os.listdir(os.path.dirname(to)) if n.startswith(".devteam-export-")]

    def test_an_export_starts_one_scanner_process_and_writes_nothing_before_its_verdict(self):
        from devteam import project_step

        to = self.dest()
        runs = []

        def gitleaks(argv, cwd, timeout):
            self.assertEqual(timeout, project_step.EXPORT_SCAN_TIMEOUT)
            written = [os.path.getsize(os.path.join(os.path.dirname(to), n)) for n in self.leftovers(to)]
            runs.append((written, os.path.exists(to)))
            return 0, "[]"

        with mock.patch.object(project_step.SEAMS, "scan", project_step._scan_copies), \
                mock.patch.object(project_step, "_run_scan", gitleaks):
            result = workflow.export(self.root, "logo-kit", to, key="logo-kit")
        self.assertEqual(result["files"], 3)
        self.assertEqual(runs, [([0], False)])

    def test_a_scan_that_does_not_complete_says_so_and_exports_nothing(self):
        from devteam import project_step

        to = self.dest()
        for label, file in (("zip", None), ("one file", "logo-principal.svg")):
            with self.subTest(label), mock.patch.object(project_step.SEAMS, "scan", project_step._scan_copies), \
                    mock.patch.object(project_step, "_run_scan", lambda argv, cwd, timeout: (None, "")):
                with self.assertRaisesRegex(EnvError, "secret scan could not complete"):
                    workflow.export(self.root, "logo-kit", to, key="logo-kit", file=file)
                self.assertFalse(os.path.exists(to))
                self.assertEqual(self.leftovers(to), [])

    def test_the_next_export_sweeps_only_stale_temporary_files(self):
        from devteam import project_step

        to = self.dest()
        folder = Path(to).parent
        stale, fresh = folder / ".devteam-export-0123456789abcdef", folder / ".devteam-export-fedcba9876543210"
        foreign = [folder / ".devteam-export-notes", folder / ".devteam-export-0123456789abcdef.bak"]
        directory = folder / ".devteam-export-aaaaaaaaaaaaaaaa"
        directory.mkdir()
        target = self.tmp / "kept.txt"
        target.write_text("kept")
        link = folder / ".devteam-export-bbbbbbbbbbbbbbbb"
        link.symlink_to(target)
        old = time.time() - project_step.STALE_AFTER - 60
        for path in [stale, fresh] + foreign:
            path.write_text("x")
        for path in [stale, directory, target] + foreign:
            os.utime(str(path), (old, old))
        workflow.export(self.root, "logo-kit", to, key="logo-kit")
        self.assertFalse(stale.exists())
        self.assertTrue(all(p.exists() for p in [fresh, directory, target] + foreign))
        self.assertTrue(link.is_symlink())

    def test_the_zip_of_a_site_layout_kit_is_named_after_its_folder(self):  # ADR-0122
        project.set_docs_layout(self.root, "site")
        kit = self.root / workflow.doc_relative_path(self.root, "logo-kit")
        kit.mkdir(parents=True)
        (kit / "logo-principal.svg").write_text("<svg>main</svg>")
        to = self.dest()
        self.assertEqual(workflow.export(self.root, "logo-kit", to)["files"], 1)
        self.assertEqual(self.names_in(to), ["logo-kit/logo-principal.svg"])

    def test_zip_holds_every_regular_file_under_the_folder_name(self):
        outside = self.tmp / "outside.txt"
        outside.write_text("SECRET")
        (self.kit_dir / "link.txt").symlink_to(outside)
        (self.kit_dir / "linkdir").symlink_to(self.tmp, target_is_directory=True)
        to = self.dest()
        result = workflow.export(self.root, "logo-kit", to)
        self.assertEqual((result["archive"], result["files"], result["key"], result["skipped"]),
                         (True, 3, "logo-kit", 0))
        self.assertEqual(self.names_in(to), ["kit-logomarca/cores.png", "kit-logomarca/logo-principal.svg",
                                              "kit-logomarca/sub/deep.png"])
        with zipfile.ZipFile(to) as zf:
            self.assertEqual(zf.read("kit-logomarca/sub/deep.png"), PNG)
        self.assertEqual(result["bytes"], len(PNG + b"# colors") + len("<svg>main</svg>") + len(PNG))
        self.assertEqual(self.leftovers(to), [])

    def test_the_icon_kit_files_are_vetted_on_export(self):
        web = self.kit_dir / "icones" / "web"
        web.mkdir(parents=True)
        good_head = '<link rel="manifest" href="/icones/web/site.webmanifest">\n'
        (web / "trecho-head.html").write_text(good_head)
        (web / "bad-head.html").write_text(good_head + "<script>x</script>\n")
        (web / "site.webmanifest").write_text(
            '{"name": "A", "short_name": "A", "theme_color": "#000000", "background_color": "#000000", '
            '"icons": [{"src": "i.png", "sizes": "1x1", "type": "image/png", "purpose": "any"}]}')
        (web / "bad.webmanifest").write_text('{"name": "A", "icons": []}')
        (web / "fake.png").write_bytes(b"<html>")
        to = self.dest()
        result = workflow.export(self.root, "logo-kit", to)
        names = self.names_in(to)
        for kept in ("icones/web/trecho-head.html", "icones/web/site.webmanifest"):
            self.assertIn("kit-logomarca/" + kept, names)
        for left_out in ("bad-head.html", "bad.webmanifest", "fake.png"):
            self.assertNotIn("kit-logomarca/icones/web/" + left_out, names)
        self.assertEqual(result["skipped"], 3)
        for name in ("bad-head.html", "bad.webmanifest", "fake.png"):
            (self.kit_dir / name).write_bytes((web / name).read_bytes())
            with self.assertRaises(UsageError):
                workflow.export(self.root, "logo-kit", self.dest(name), file=name)

    def test_one_file_is_copied_byte_for_byte_with_key(self):
        to = self.dest("logo.svg")
        result = workflow.export(self.root, "logo-kit", to, key="logo-kit", file="logo-principal.svg")
        self.assertEqual((result["archive"], result["files"]), (False, 1))
        self.assertEqual(Path(to).read_bytes(), b"<svg>main</svg>")

    def test_file_refusals(self):
        (self.kit_dir / "link.png").symlink_to(self.kit_dir / "cores.png")
        for name in ("sub/deep.png", "..", "../x", ".secret", "link.png", "nope.png", "a\\b", "sub"):
            with self.assertRaises(UsageError, msg=name):
                workflow.export(self.root, "logo-kit", self.dest(), file=name)
        self.assertEqual(os.listdir(os.path.dirname(self.dest())), [])

    def test_hardlinks_are_neither_listed_nor_exported(self):
        outside = self.tmp / "outside.png"
        outside.write_bytes(b"outside")
        os.link(str(outside), str(self.kit_dir / "smuggled.png"))
        entry = workflow.artifact(self.root, "logo-kit")["artifacts"][0]
        self.assertNotIn("smuggled.png", [f["name"] for f in entry["files"]])
        to = self.dest()
        workflow.export(self.root, "logo-kit", to)
        self.assertNotIn("kit-logomarca/smuggled.png", self.names_in(to))
        with self.assertRaises(UsageError):
            workflow.export(self.root, "logo-kit", self.dest("one.png"), file="smuggled.png")

    def test_a_file_swapped_for_a_symlink_before_the_read_is_not_followed(self):
        secret = self.tmp / "secret.md"
        secret.write_text("TOP SECRET")
        target = self.kit_dir / "cores.png"
        real_open = os.open
        swapped = []

        def hook(path, flags, *args, **kwargs):
            # POSIX opens the name through the directory descriptor; Windows opens the whole path.
            if os.path.basename(path) == "cores.png" and not swapped:
                swapped.append(True)
                target.unlink()
                target.symlink_to(secret)
            return real_open(path, flags, *args, **kwargs)

        to = self.dest()
        with mock.patch.object(workflow.os, "open", side_effect=hook):
            workflow.export(self.root, "logo-kit", to)
        self.assertTrue(swapped)
        self.assertNotIn("kit-logomarca/cores.png", self.names_in(to))
        with zipfile.ZipFile(to) as zf:
            self.assertNotIn(b"TOP SECRET", b"".join(zf.read(n) for n in zf.namelist()))

    @unittest.skipUnless(hasattr(os, "mkfifo"), "no mkfifo")
    def test_a_fifo_does_not_hang_the_export(self):
        os.mkfifo(str(self.kit_dir / "pipe.png"))
        result = workflow.export(self.root, "logo-kit", self.dest())
        self.assertEqual(result["files"], 3)

    def test_a_file_growing_past_the_cap_stops_the_export_cleanly(self):
        to = self.dest()
        real = workflow._Copy.read

        def grow(copy, fd, name):
            with open(str(self.kit_dir / "cores.png"), "ab") as f:
                f.write(b"x" * (6 * 1024 * 1024))
            return real(copy, fd, name)

        with mock.patch.object(workflow._Copy, "read", grow):
            with self.assertRaisesRegex(UsageError, "grew"):
                workflow.export(self.root, "logo-kit", to)
        self.assertEqual(os.listdir(os.path.dirname(to)), [])

    def test_the_total_cap_is_counted_while_copying(self):
        to = self.dest()
        with mock.patch.object(workflow, "MAX_EXPORT_BYTES", 10):
            with self.assertRaisesRegex(UsageError, "MB"):
                workflow.export(self.root, "logo-kit", to)
        self.assertEqual(os.listdir(os.path.dirname(to)), [])

    def test_file_count_cap(self):
        with mock.patch.object(workflow, "MAX_EXPORT_FILES", 1):
            with self.assertRaisesRegex(UsageError, "files"):
                workflow.export(self.root, "logo-kit", self.dest())

    def test_disallowed_extensions_and_oversized_files_are_skipped_and_counted(self):
        (self.kit_dir / "run.sh").write_text("#!/bin/sh")
        (self.kit_dir / "big.png").write_bytes(b"x" * 6 * 1024 * 1024)
        to = self.dest()
        result = workflow.export(self.root, "logo-kit", to)
        self.assertEqual(result["skipped"], 2)
        self.assertEqual(result["files"], 3)
        self.assertNotIn("kit-logomarca/run.sh", self.names_in(to))
        with self.assertRaises(UsageError):
            workflow.export(self.root, "logo-kit", self.dest("o.sh"), file="run.sh")

    def test_a_step_without_a_commit_uses_the_default_allow_list(self):
        step = {"id": "x", "artifacts": []}
        copy = workflow._Copy(frozenset(workflow.EXPORT_EXTENSIONS), workflow.EXPORT_FILE_BYTES)
        self.assertTrue(copy.allows("a.PDF", 10))
        self.assertFalse(copy.allows("a.exe", 10))
        self.assertFalse(copy.allows("a.pdf", workflow.EXPORT_FILE_BYTES + 1))
        self.assertIsNone(step.get("commit"))

    def test_zip_members_have_fixed_modes_and_dates(self):
        script = self.kit_dir / "logo-principal.svg"
        script.chmod(0o755)
        os.utime(str(script), (0, 0))
        to = self.dest()
        workflow.export(self.root, "logo-kit", to)
        with zipfile.ZipFile(to) as zf:
            for info in zf.infolist():
                self.assertEqual(info.external_attr >> 16, 0o100644)
                self.assertEqual(info.date_time, (1980, 1, 1, 0, 0, 0))

    def test_bad_names_are_left_out_of_the_listing_and_the_export(self):
        bad = ["a:b.png", "end.png.", "sp ", "-dash.png", "CON.png", "nul", "ctl\x01.png", "bidi\u202e.png",
               "lpt1.svg"]
        for name in bad:
            try:
                (self.kit_dir / name).write_bytes(b"x")
            except OSError:
                self.skipTest("file system refuses {!r}".format(name))
        (self.kit_dir / "bs\\x.png").write_bytes(b"x")
        entry = workflow.artifact(self.root, "logo-kit")["artifacts"][0]
        self.assertEqual([f["name"] for f in entry["files"]], ["cores.png", "logo-principal.svg"])
        to = self.dest()
        self.assertEqual(workflow.export(self.root, "logo-kit", to)["files"], 3)
        for name in bad:
            self.assertFalse(workflow._exportable_name(name), name)
        self.assertTrue(workflow._exportable_name("logo-principal.svg"))

    def test_names_that_collide_after_case_folding_fail_the_export(self):
        (self.kit_dir / "sub" / "Deep.png").write_bytes(PNG)
        if not (self.kit_dir / "sub" / "deep.png").exists() or len(os.listdir(str(self.kit_dir / "sub"))) < 2:
            self.skipTest("case-insensitive file system")
        to = self.dest()
        with self.assertRaisesRegex(UsageError, "collide"):
            workflow.export(self.root, "logo-kit", to)
        self.assertEqual(os.listdir(os.path.dirname(to)), [])

    def test_names_that_collide_after_nfc_fail_the_export(self):
        try:
            (self.kit_dir / "caf\u00e9.png").write_bytes(PNG + b"1")
            (self.kit_dir / "cafe\u0301.png").write_bytes(PNG + b"2")
        except OSError:
            self.skipTest("file system refuses the names")
        if len([n for n in os.listdir(str(self.kit_dir)) if n.startswith("caf")]) < 2:
            self.skipTest("normalising file system")
        with self.assertRaisesRegex(UsageError, "collide"):
            workflow.export(self.root, "logo-kit", self.dest())

    def test_destination_must_be_absolute_and_in_an_existing_folder(self):
        with self.assertRaises(UsageError):
            workflow.export(self.root, "logo-kit", "relative.zip")
        with self.assertRaises(UsageError):
            workflow.export(self.root, "logo-kit", str(self.tmp / "missing" / "x.zip"))

    def test_destination_inside_the_project_or_the_store_is_refused(self):
        (self.root / ".git").mkdir(exist_ok=True)
        for place in (self.root / ".git" / "x.zip", self.root / "x.zip", self.kit_dir / "x.png",
                      Path(paths.data_dir()) / "x.zip", Path(paths.core_dir()) / "x.zip"):
            place.parent.mkdir(parents=True, exist_ok=True)
            with self.assertRaises(UsageError, msg=str(place)):
                workflow.export(self.root, "logo-kit", str(place), overwrite=True)
            self.assertFalse(place.exists())

    def test_destination_inside_a_differently_cased_git_folder_is_refused(self):
        (self.root / ".git").mkdir(exist_ok=True)
        probe = self.root / ".GIT"
        if not probe.exists():
            self.skipTest("case-sensitive file system")
        with self.assertRaises(UsageError):
            workflow.export(self.root, "logo-kit", str(probe / "x.zip"))

    def test_destination_inside_a_symlinked_route_to_the_project_is_refused(self):
        link = self.tmp / "alias"
        link.symlink_to(self.root, target_is_directory=True)
        with self.assertRaises(UsageError):
            workflow.export(self.root, "logo-kit", str(link / "x.zip"))

    def test_destination_symlink_dangling_symlink_and_directory_are_refused(self):
        out = Path(self.dest()).parent
        real = out / "real.zip"
        real.write_text("keep")
        (out / "link.zip").symlink_to(real)
        (out / "dangling.zip").symlink_to(out / "nowhere")
        (out / "adir").mkdir()
        for name in ("link.zip", "dangling.zip", "adir"):
            with self.assertRaises(UsageError, msg=name):
                workflow.export(self.root, "logo-kit", str(out / name), overwrite=True)
        self.assertEqual(real.read_text(), "keep")
        self.assertFalse((out / "nowhere").exists())

    def test_existing_destination_needs_overwrite_and_leaves_no_temp_file(self):
        existing = Path(self.dest("there.zip"))
        existing.write_text("old")
        with self.assertRaises(ConflictError):
            workflow.export(self.root, "logo-kit", str(existing))
        self.assertEqual(existing.read_text(), "old")
        workflow.export(self.root, "logo-kit", str(existing), overwrite=True)
        self.assertTrue(zipfile.is_zipfile(str(existing)))
        self.assertEqual(self.leftovers(str(existing)), [])

    def test_a_name_that_appears_while_copying_is_not_replaced_without_overwrite(self):
        to = self.dest("race.zip")
        real = workflow._Copy.read

        def appear(copy, fd, name):
            Path(to).write_text("someone else")
            return real(copy, fd, name)

        with mock.patch.object(workflow._Copy, "read", appear):
            with self.assertRaises(ConflictError):
                workflow.export(self.root, "logo-kit", to)
        self.assertEqual(Path(to).read_text(), "someone else")
        self.assertEqual(self.leftovers(to), [])

    def test_an_svg_that_is_not_a_plain_drawing_stays_out_of_the_zip_and_cannot_be_exported_alone(self):
        (self.kit_dir / "logo-horizontal.svg").write_text('<svg><script>x()</script></svg>')
        to = self.dest("checked.zip")
        result = workflow.export(self.root, "logo-kit", to)
        self.assertNotIn("kit-logomarca/logo-horizontal.svg", self.names_in(to))
        self.assertEqual((result["files"], result["skipped"]), (3, 1))
        alone = self.dest("alone.svg")
        with self.assertRaises(UsageError):
            workflow.export(self.root, "logo-kit", alone, file="logo-horizontal.svg")
        self.assertFalse(os.path.exists(alone))

    def test_html_that_is_not_plain_meta_tags_stays_out_when_the_step_commits_with_html_meta_tags(self):
        definition = workflow.load_definition("static-site")
        commit = next(s for s in definition["steps"] if s["id"] == "logo-kit")["commit"]
        commit["extensions"] = ["svg", "png", "html"]
        commit["html"] = "meta-tags"
        (self.kit_dir / "tags.html").write_text('<meta property="og:title" content="Acme">\n')
        (self.kit_dir / "evil.html").write_text('<meta property="og:title" content="Acme">\n<script>x()</script>\n')
        to = self.dest("html.zip")
        with mock.patch.object(workflow, "load_definition", lambda name: definition):
            result = workflow.export(self.root, "logo-kit", to)
            self.assertEqual((result["files"], result["skipped"]), (4, 1))
            with self.assertRaises(UsageError):
                workflow.export(self.root, "logo-kit", self.dest("alone.html"), file="evil.html")
        names = self.names_in(to)
        self.assertIn("kit-logomarca/tags.html", names)
        self.assertNotIn("kit-logomarca/evil.html", names)

    def test_a_file_the_secret_scan_flags_stays_out(self):
        self.flagged.add("cores.png")
        to = self.dest("scanned.zip")
        result = workflow.export(self.root, "logo-kit", to)
        self.assertEqual(self.names_in(to), ["kit-logomarca/logo-principal.svg", "kit-logomarca/sub/deep.png"])
        self.assertEqual(result["skipped"], 1)

    def test_without_the_secret_scanner_nothing_is_exported(self):
        from devteam import project_step

        to = self.dest("unscanned.zip")
        with mock.patch.object(project_step.SEAMS, "gitleaks", lambda: None):
            with self.assertRaises(EnvError):
                workflow.export(self.root, "logo-kit", to)
        self.assertEqual(os.listdir(os.path.dirname(to)), [])

    def test_cleanup_when_the_rename_fails(self):
        to = self.dest("rename.zip")
        with mock.patch.object(workflow.os, "replace", side_effect=OSError("boom")):
            with self.assertRaises(OSError):
                workflow.export(self.root, "logo-kit", to, overwrite=True)
        self.assertEqual(os.listdir(os.path.dirname(to)), [])

    def test_cleanup_when_the_single_file_copy_fails(self):
        to = self.dest("one.svg")
        with mock.patch.object(workflow._Copy, "read", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                workflow.export(self.root, "logo-kit", to, file="logo-principal.svg")
        self.assertEqual(os.listdir(os.path.dirname(to)), [])

    def test_cleanup_when_the_zip_write_fails(self):
        to = self.dest("fail.zip")
        with mock.patch.object(workflow._Copy, "read", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                workflow.export(self.root, "logo-kit", to)
        self.assertEqual(os.listdir(os.path.dirname(to)), [])

    def test_an_empty_folder_is_refused_and_leaves_nothing(self):
        for child in list(self.kit_dir.iterdir()):
            if child.is_dir():
                import shutil
                shutil.rmtree(str(child))
            else:
                child.unlink()
        to = self.dest()
        with self.assertRaisesRegex(UsageError, "no files"):
            workflow.export(self.root, "logo-kit", to)
        self.assertEqual(os.listdir(os.path.dirname(to)), [])

    def test_step_without_a_directory_unknown_key_and_no_run(self):
        with self.assertRaises(UsageError):
            workflow.export(self.root, "briefing", self.dest())
        with self.assertRaises(UsageError):
            workflow.export(self.root, "logo-kit", self.dest(), key="nope")
        with self.assertRaises(UsageError):
            workflow.export(self.tmp, "logo-kit", self.dest())

    @unittest.skipIf(os.name == "nt", "POSIX umask")
    def test_the_file_mode_honours_the_umask(self):
        to = self.dest("mode.zip")
        old = os.umask(0o027)
        try:
            workflow.export(self.root, "logo-kit", to)
        finally:
            os.umask(old)
        self.assertEqual(os.stat(to).st_mode & 0o777, 0o640)

    def test_the_cli_exports_and_reports(self):
        from devteam import project_step

        if project_step._find_gitleaks() is None:
            self.skipTest("the real CLI needs gitleaks, and an export without it is refused")
        to = self.dest("cli.zip")
        code, out, _ = self.run_cli("--json", "workflow", "export", "logo-kit", "--to", to, "--path", str(self.root))
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["files"], 3)

    def test_the_cli_exit_codes_for_a_usage_error_and_an_existing_destination(self):
        code, _, _ = self.run_cli("--json", "workflow", "export", "logo-kit", "--to", "relative.zip",
                                  "--path", str(self.root))
        self.assertEqual(code, 2)
        to = self.dest("exists.zip")
        Path(to).write_text("old")
        code, _, _ = self.run_cli("--json", "workflow", "export", "logo-kit", "--to", to, "--path", str(self.root))
        self.assertEqual(code, ConflictError.exit_code)
        self.assertEqual(Path(to).read_text(), "old")

    def test_the_cli_overwrites_an_existing_destination_when_asked(self):
        from devteam import project_step

        if project_step._find_gitleaks() is None:
            self.skipTest("an export that writes is refused without gitleaks (exit 3)")
        to = self.dest("exists.zip")
        Path(to).write_text("old")
        code, _, _ = self.run_cli("--json", "workflow", "export", "logo-kit", "--to", to, "--overwrite",
                                  "--path", str(self.root))
        self.assertEqual(code, 0)


class CliTest(StoreTestCase):
    def test_list_and_status_through_the_real_entry_point(self):
        self.install_version("3.0.0", activate=True)
        code, out, _ = self.run_cli("--json", "workflow", "list")
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["workflows"][0]["name"], "static-site")
        code, _, _ = self.run_cli("--json", "workflow", "status", "--all", "--path", str(self.tmp))
        self.assertEqual(code, 2)
        code, out, _ = self.run_cli("--json", "workflow", "status", "--all")
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["runs"], [])
        code, out, _ = self.run_cli("--json", "workflow", "status", "--path", str(self.tmp))
        self.assertEqual((code, json.loads(out)["run"]), (0, None))


    def test_the_parser_accepts_every_bind_mode_and_refuses_another(self):
        from devteam import cli
        parser = cli.build_parser()
        base = ["workflow", "preflight", "static-site", "--path", str(self.tmp / "x")]
        for mode in bind.MODES:
            self.assertEqual(parser.parse_args(base + ["--mode", mode]).mode, mode)
        self.assertIsNone(parser.parse_args(base).mode)
        code, _, _ = self.run_cli("--json", *base, "--mode", "bogus")
        self.assertEqual(code, 2)

    def test_a_run_not_written_as_workflow_run_is_refused_before_anything_starts(self):
        target = self.tmp / "never-created"
        code, out, _ = self.run_cli("--json", "workflow", "run", "static-site", "--path", str(target))
        self.assertEqual(code, 2)
        self.assertIn("devteam workflow run <name>", out)
        self.assertFalse(target.exists())

    def test_closing_stdin_ends_the_real_cli_run_with_stdin_closed(self):
        self.install_version("3.0.0", activate=True)
        launcher = self.tmp / "launch.py"
        launcher.write_text(textwrap.dedent("""
            import sys, time
            from types import SimpleNamespace
            sys.path.insert(0, %r)
            from devteam import cli, workflow


            def run(ctx, emit, should_stop):
                emit({"event": "substep", "id": "folder", "title": "Folder", "status": "running", "message": None})
                while not should_stop():
                    time.sleep(0.05)
                return "stopped"


            seams = SimpleNamespace(
                project_step=SimpleNamespace(run=run, preflight_checks=lambda ctx: []),
                headless=SimpleNamespace(capability=lambda p, root=None: {"provider": p, "headless": True, "why": None},
                                         signin=lambda p, root=None: {"ok": True, "message": "signed in", "fix": None, "command": None},
                                         unattended_support=lambda c, root=None: {"ok": True, "message": "can run", "fix": None,
                                                                       "command": None},
                                         run_command=None),
                inputs=SimpleNamespace(check=lambda d, i: [], intake=None, inputs_dir=None),
            )
            workflow.default_seams = lambda: seams
            sys.exit(cli.main(sys.argv[1:]))
        """ % str(Path(devteam_lib()))))
        proc = subprocess.Popen(
            [sys.executable, str(launcher), "workflow", "run", "static-site", "--json", "--path",
             str(self.tmp / "fresh"), "--provider", "claude", "--repo", "acme/site"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        )
        self.addCleanup(proc.kill)
        self.addCleanup(proc.stdout.close)
        self.addCleanup(proc.stderr.close)
        lines = []
        while True:
            line = proc.stdout.readline()
            if not line:
                self.fail("the run ended before the project step started")
            lines.append(json.loads(line))
            if lines[-1].get("event") == "substep":
                break
        proc.stdin.close()
        for line in proc.stdout:
            lines.append(json.loads(line))
        self.assertEqual(proc.wait(timeout=30), 0)
        self.assertEqual(lines[0]["event"], "run")
        self.assertEqual({k: lines[-1][k] for k in ("event", "reason")}, {"event": "end", "reason": "stdin-closed"})
        self.assertTrue(all(entry["ok"] for entry in lines))


def devteam_lib():
    return str(Path(workflow.__file__).resolve().parent.parent)


if __name__ == "__main__":
    unittest.main()


def _step_def(definition, step_id):
    return next(s for s in definition["steps"] if s["id"] == step_id)


class _ApprovalFixture(StoreTestCase):
    """A bound static-site project run up to its approval step (ADR-0086)."""

    def setUp(self):
        super().setUp()
        self.install_version("3.0.0", activate=True)
        self.root = self.tmp / "site"
        self.events = []

    def binder(self, root):
        make_git_project(Path(root), name="site")
        bind.bind(Path(root), provider_names=["claude"], mode="link")

    def seams(self, **kwargs):
        seams = FakeSeams(self.root, **kwargs)
        seams.binder = self.binder
        seams.stop = workflow.StopFlag()
        seams.has_commits, seams.origin = (True, "acme/site") if (self.root / ".git").exists() else (False, None)
        return seams

    def go(self, seams, **extra):
        kwargs = dict(provider="claude", repository="acme/site", inputs=INPUTS, emit=self.events.append,
                      should_stop=seams.stop, seams=seams.namespace)
        kwargs.update(extra)
        return workflow.run(self.root, "static-site", **kwargs)

    def resume(self, **extra):
        seams = self.seams()
        return seams, self.go(seams, provider=None, repository=None, inputs=None, resume=True, **extra)

    def directions_path(self):
        return self.root / Path(workflow.doc_relative_path(self.root, "layout-proposals")).parent / "layout-directions.json"


class ApprovalStepTest(_ApprovalFixture):
    """The approval step, `workflow answer` and the intake options (ADR-0086)."""

    def test_the_five_documents_are_committed_with_their_own_filters(self):  # ADR-0122
        """In a public repository too: there is no visibility condition."""
        for count, visibility in enumerate(("private", "public")):
            with self.subTest(visibility=visibility):
                self.root = self.tmp / "commits{}".format(count)
                first = self.seams()
                self.go(first, visibility=visibility)
                workflow.answer(self.root, "approval", "a")
                seams, result = self.resume()
                self.assertEqual(result["reason"], "completed")
                by_message = {c["message"]: (c, limits) for c, limits in zip(
                    first.commits + seams.commits, first.commit_limits + seams.commit_limits)}

                def doc(key):
                    return workflow.doc_relative_path(self.root, key).rstrip("/")

                system = doc("design-system-full")
                expected = {
                    "docs(product): add the client briefing": ([doc("client-briefing")], ["md"], None, 1),
                    "docs(product): add the SEO guide": ([doc("seo-guide")], ["md"], None, 1),
                    "docs(product): add the content map": ([doc("content-map")], ["md"], None, 1),
                    "docs(design): add the design system": (
                        [system, system.rsplit("/", 1)[0] + "/tokens.css"], ["md", "css"], "prototype", 2),
                    "docs(backlog): add the implementation plan": (
                        [doc("specs"), doc("overview"), doc("reuse-guidelines")], ["md"], None, 300),
                }
                for message, (files, extensions, html, max_files) in expected.items():
                    with self.subTest(message=message):
                        commit, limits = by_message[message]
                        self.assertEqual((commit["paths"], commit["allow_extensions"], commit["html"]),
                                         (files, extensions, html))
                        self.assertEqual((commit["max_file_bytes"], limits["max_files"], commit["forbid_copies_of"]),
                                         (1048576, max_files, "client-inputs"))

    def test_the_plan_commit_takes_only_what_its_attempts_wrote(self):
        self.go(self.seams())
        workflow.answer(self.root, "approval", "a")
        specs = self.root / workflow.doc_relative_path(self.root, "specs")
        specs.mkdir(parents=True, exist_ok=True)
        (specs / "hand.md").write_text("mine\n")

        def writes(*names):
            return lambda root: [(specs / name).write_text(name) for name in names]

        def resume(**kwargs):
            seams = self.seams(**kwargs)
            return seams, self.go(seams, provider=None, repository=None, inputs=None, resume=True)

        _, result = resume(mutate={"site-plan": writes("first.md", "edited.md")},
                           results={"site-plan": {"status": "failed", "message": "boom"}})
        self.assertEqual(result["reason"], "failed")
        (specs / "edited.md").write_text("now mine\n")
        seams, result = resume(mutate={"site-plan": writes("second.md")})
        self.assertEqual(result["reason"], "completed")
        only = {Path(rel).name for rel in seams.commits[-1]["only"] if "/specs/" in rel}
        self.assertEqual(only, {"first.md", "second.md"})
        self.assertNotIn("step_writes", workflow.status(self.root)["run"])

    def test_a_dead_run_s_fresh_lock_blocks_neither_an_answer_nor_a_resume(self):
        import socket

        self.go(self.seams())
        ended = subprocess.Popen([sys.executable, "-c", "pass"])
        ended.wait()
        owner = {"pid": ended.pid, "host": socket.gethostname(), "acquired_at": time.time(), "token": "t"}
        path = lock.store_lock(workflow.run_lock_name(self.root.resolve())).path

        def plant():
            path.mkdir(parents=True)
            (path / "owner.json").write_text(json.dumps(owner), encoding="utf-8")

        plant()
        self.assertEqual(workflow.answer(self.root, "approval", "a")["choice"], "a")
        plant()
        _, result = self.resume()
        self.assertEqual(result["reason"], "completed")

    def test_the_run_stops_at_the_approval_then_an_answer_and_a_resume_finish_it(self):
        result = self.go(self.seams())
        self.assertEqual((result["reason"], result["failed_step"]), ("needs-input", "approval"))
        entry = next(s for s in workflow.status(self.root)["run"]["steps"] if s["id"] == "approval")
        self.assertEqual((entry["status"], [c["id"] for c in entry["choices"]]), ("needs-input", ["a", "b", "c"]))

        answered = workflow.answer(self.root, "approval", "b", notes="  Bigger logo on the hero.  ")
        self.assertEqual(answered, {"step": "approval", "choice": "b", "label": "Bold grid"})

        seams, result = self.resume()
        self.assertEqual(result["reason"], "completed")
        calls = [c for c in seams.calls if isinstance(c, tuple)]
        self.assertEqual(calls, [("prototype", ["b", "--cms", "none"]), ("site-plan", ["--cms", "none"])])
        record = self.directions_path().with_name("layout-approval.json")
        written = json.loads(record.read_text())
        self.assertEqual((written["choice"], written["label"], written["notes"], written["step"]),
                         ("b", "Bold grid", "Bigger logo on the hero.", "approval"))
        self.assertEqual(workflow.status(self.root)["run"]["answers"]["approval"]["choice"], "b")
        self.assertEqual(seams.profiles["prototype"], "max")
        prototype_commit = next(c for c in seams.commits if c["message"].startswith("feat(design): add the prototype"))
        self.assertNotIn("png", prototype_commit["allow_extensions"])
        self.assertIn(record.relative_to(self.root).as_posix(), prototype_commit["paths"])

    def test_an_answer_is_refused_when_it_does_not_fit_the_waiting_step(self):
        with self.assertRaises(UsageError):
            workflow.answer(self.root, "approval", "a")  # no run recorded yet
        self.go(self.seams())
        for step, choice, notes in (("approval", "z", None), ("layouts", "a", None),
                                    ("approval", "a", "x" * (workflow.MAX_ANSWER_NOTES + 1)),
                                    ("approval", "a", "bad\x00notes"), ("nope", "a", None)):
            with self.subTest(step=step, choice=choice):
                with self.assertRaises(UsageError):
                    workflow.answer(self.root, step, choice, notes=notes)
        self.assertEqual(workflow.status(self.root)["run"]["answers"], {})

    def test_an_answer_is_refused_while_a_run_holds_the_project(self):
        self.go(self.seams())
        held = lock.store_lock(workflow.run_lock_name(self.root.resolve()), timeout=0)
        held.acquire()
        try:
            with self.assertRaises(ConflictError):
                workflow.answer(self.root, "approval", "a")
        finally:
            held.release()

    def test_a_step_already_past_its_approval_takes_no_new_answer(self):
        self.go(self.seams())
        workflow.answer(self.root, "approval", "a")
        self.resume()
        with self.assertRaises(UsageError):
            workflow.answer(self.root, "approval", "c")

    def test_an_invalid_choices_file_fails_the_step_and_reaches_no_stream(self):
        cases = {
            "missing": None,
            "not json": "{",
            "one direction": json.dumps({"schema": 1, "directions": [{"id": "a", "label": "A", "thesis": "T"}]}),
            "markup in a label": json.dumps({"schema": 1, "directions": [
                {"id": "a", "label": "<img src=x>", "thesis": "T"}, {"id": "b", "label": "B", "thesis": "T"}]}),
            "duplicate id": json.dumps({"schema": 1, "directions": [
                {"id": "a", "label": "A", "thesis": "T"}, {"id": "a", "label": "B", "thesis": "T"}]}),
            "bad id": json.dumps({"schema": 1, "directions": [
                {"id": "../x", "label": "A", "thesis": "T"}, {"id": "b", "label": "B", "thesis": "T"}]}),
            "wrong schema": json.dumps({"schema": 2, "directions": []}),
        }
        for name, text in cases.items():
            with self.subTest(case=name):
                def write(root, text=text):
                    path = self.directions_path()
                    if text is None:
                        path.unlink()
                    else:
                        path.write_text(text)
                rmtree(self.root) if self.root.exists() else None
                self.events.clear()
                result = self.go(self.seams())
                self.assertEqual(result["failed_step"], "approval")
                write(self.root)
                _, result = self.resume()
                self.assertEqual((result["reason"], result["failed_step"]), ("failed", "approval"))
                self.assertNotIn("<img", json.dumps(self.events))

    def test_options_reach_the_steps_and_a_resume_keeps_them(self):
        result = self.go(self.seams(), options={"cms": "nuvicms"})
        self.assertEqual(result["failed_step"], "approval")
        self.assertEqual(workflow.status(self.root)["run"]["options"], {"cms": "nuvicms"})
        workflow.answer(self.root, "approval", "a")
        self.events.clear()
        seams, result = self.resume(options={"cms": "none"})
        self.assertEqual(result["reason"], "completed")
        calls = dict(c for c in seams.calls if isinstance(c, tuple))
        self.assertEqual(calls["site-plan"], ["--cms", "nuvicms"])
        warnings = [e["message"] for e in self.events if e["event"] == "activity" and e.get("level") == "warn"]
        self.assertTrue(any("keeps the options" in m for m in warnings))

    def test_an_unknown_option_or_value_fails_the_preflight(self):
        for options in ({"cms": "wordpress"}, {"theme": "dark"}):
            with self.subTest(options=options):
                report = workflow.preflight(self.root, "static-site", "claude", "acme/site", inputs=INPUTS,
                                            seams=self.seams().namespace, options=options)
                check = next(c for c in report["checks"] if c["id"] == "options")
                self.assertFalse(check["ok"])
                self.assertFalse(report["ready"])
        report = workflow.preflight(self.root, "static-site", "claude", "acme/site", inputs=INPUTS,
                                    seams=self.seams().namespace)
        self.assertEqual(next(c for c in report["checks"] if c["id"] == "options")["message"], "cms=none")

    def test_the_content_map_gets_the_briefing_the_guide_and_the_cms_option(self):
        self.go(self.seams())
        definition = workflow.load_definition("static-site")
        self.assertEqual(_step_def(definition, "content-map")["args"],
                         ["{doc:client-briefing}", "{doc:seo-guide}", "--cms", "{option:cms}"])

    def test_the_listed_workflow_offers_its_options(self):
        listed = next(w for w in workflow.list_workflows() if w["name"] == "static-site")
        self.assertEqual(listed["options"][0]["key"], "cms")
        self.assertEqual([c["value"] for c in listed["options"][0]["choices"]], ["none", "nuvicms"])
        self.assertEqual(next(s for s in listed["steps"] if s["id"] == "approval")["kind"], "approval")


class ApprovalDefinitionTest(unittest.TestCase):
    def definition(self):
        return json.loads(json.dumps(workflow.load_definition("static-site")))

    def assertRefused(self, definition):
        with self.assertRaises(UsageError):
            workflow._validate_definition(definition, "static-site")

    def test_an_approval_step_needs_both_files_beside_a_document(self):
        for field, value in (("choices", None), ("record", {"beside": "nope", "path": "a.json"}),
                             ("choices", {"beside": "layout-proposals", "path": "../a.json"}),
                             ("record", {"beside": "layout-proposals", "path": "a.md"}),
                             ("record", {"beside": "layout-proposals", "path": "layout-directions.json"})):
            with self.subTest(field=field, value=value):
                definition = self.definition()
                _step_def(definition, "approval")[field] = value
                self.assertRefused(definition)

    def test_answer_and_option_placeholders_name_what_exists(self):
        for args in (["{answer:layouts}"], ["{answer:nope}"], ["{option:nope}"], ["{option}"], ["{answer}"],
                     ["{option:cms:x}"]):
            with self.subTest(args=args):
                definition = self.definition()
                _step_def(definition, "prototype")["args"] = args
                self.assertRefused(definition)

    def test_an_answer_placeholder_before_its_approval_step_is_refused(self):
        definition = self.definition()
        _step_def(definition, "layouts")["args"] = ["{answer:approval}"]
        self.assertRefused(definition)

    def test_options_are_validated(self):
        for options in ([{"key": "cms", "label": "x", "choices": [{"value": "a", "label": "A"}], "default": "a"}],
                        [{"key": "cms", "label": "x", "choices": [{"value": "a", "label": "A"}, {"value": "a", "label": "B"}], "default": "a"}],
                        [{"key": "cms", "label": "x", "choices": [{"value": "a", "label": "A"}, {"value": "b", "label": "B"}], "default": "c"}],
                        [{"key": "Bad Key", "label": "x", "choices": [{"value": "a", "label": "A"}, {"value": "b", "label": "B"}], "default": "a"}]):
            with self.subTest(options=options):
                definition = self.definition()
                definition["options"] = options
                self.assertRefused(definition)


class AnswerCliTest(StoreTestCase):
    def test_a_global_option_before_workflow_answer_is_refused(self):
        code, out, err = self.run_cli("--json", "workflow", "answer", "approval", "--choice", "a", "--path", str(self.tmp))
        self.assertNotEqual(code, 0)
        self.assertIn("workflow answer", out + err)


class ApprovalHardeningTest(_ApprovalFixture):
    """Review follow-ups to ADR-0086: what the approval accepts, keeps and refuses."""

    def run_to_approval(self, **extra):
        result = self.go(self.seams(), **extra)
        self.assertEqual(result["failed_step"], "approval")

    def write_directions(self, entries):
        self.directions_path().write_text(json.dumps({"schema": 1, "directions": entries}))

    def test_control_format_characters_and_too_many_directions_fail_the_step(self):
        base = [{"id": "a", "label": "A", "thesis": "T"}, {"id": "b", "label": "B", "thesis": "T"}]
        cases = {
            "escape": [{"id": "a", "label": "A\x1b[31m", "thesis": "T"}] + base[1:],
            "bidi": [{"id": "a", "label": "A", "thesis": "T‮evil"}] + base[1:],
            "trailing newline id": [{"id": "a\n", "label": "A", "thesis": "T"}] + base[1:],
            "five": [{"id": c, "label": c, "thesis": "T"} for c in "abcde"],
        }
        for name, entries in cases.items():
            with self.subTest(case=name):
                rmtree(self.root) if self.root.exists() else None
                self.events.clear()
                self.run_to_approval()
                self.write_directions(entries)
                _, result = self.resume()
                self.assertEqual((result["reason"], result["failed_step"]), ("failed", "approval"))
                self.assertNotIn("\x1b", json.dumps(self.events))

    def test_a_choices_file_that_is_a_link_fails_the_step(self):
        self.run_to_approval()
        outside = self.tmp / "elsewhere.json"
        outside.write_text(DIRECTIONS)
        self.directions_path().unlink()
        self.directions_path().symlink_to(outside)
        _, result = self.resume()
        self.assertEqual((result["reason"], result["failed_step"]), ("failed", "approval"))

    def test_an_answer_given_for_other_choices_is_dropped_and_asked_again(self):
        self.run_to_approval()
        workflow.answer(self.root, "approval", "a")
        changed = json.loads(DIRECTIONS)
        changed["directions"][0]["thesis"] = "A different design under the same id."
        self.directions_path().write_text(json.dumps(changed))
        self.events.clear()
        _, result = self.resume()
        self.assertEqual((result["reason"], result["failed_step"]), ("needs-input", "approval"))
        self.assertEqual(workflow.status(self.root)["run"]["answers"], {})
        self.assertTrue(any("choose again" in e.get("message", "") for e in self.events if e["event"] == "activity"))
        self.assertFalse(self.directions_path().with_name("layout-approval.json").exists())

    def test_answering_twice_before_the_resume_keeps_the_last_answer(self):
        self.run_to_approval()
        workflow.answer(self.root, "approval", "a")
        workflow.answer(self.root, "approval", "c", notes="Line one\nline two")
        seams, result = self.resume()
        self.assertEqual(result["reason"], "completed")
        self.assertEqual(dict(c for c in seams.calls if isinstance(c, tuple))["prototype"][0], "c")
        written = json.loads(self.directions_path().with_name("layout-approval.json").read_text())
        self.assertEqual(written["notes"], "Line one\nline two")

    def test_notes_with_control_characters_are_refused(self):
        self.run_to_approval()
        for notes in ("bad\x1b[2J", "rtl‮", "nul\x00"):
            with self.subTest(notes=notes):
                with self.assertRaises(UsageError):
                    workflow.answer(self.root, "approval", "a", notes=notes)

    def test_an_unattended_session_cannot_answer(self):
        self.run_to_approval()
        with mock.patch.dict(os.environ, {"DEVTEAM_UNATTENDED_RUN": "1"}):
            with self.assertRaises(UsageError):
                workflow.answer(self.root, "approval", "a")
        self.assertEqual(workflow.status(self.root)["run"]["answers"], {})

    def test_a_bad_option_given_on_resume_is_refused(self):
        self.run_to_approval()
        for options in ({"cms": "wordpress"}, {"theme": "dark"}):
            with self.subTest(options=options):
                with self.assertRaises(UsageError):
                    self.resume(options=options)

    def test_a_record_written_before_options_and_answers_resumes(self):
        self.run_to_approval()
        path = Path(project.state_dir(self.root)) / "workflow-run.json"
        data = json.loads(path.read_text())
        data.pop("options")
        data.pop("answers")
        path.write_text(json.dumps(data))
        _, result = self.resume()
        self.assertEqual(result["failed_step"], "approval")
        run = workflow.status(self.root)["run"]
        self.assertEqual((run["options"], run["answers"]), ({"cms": "none"}, {}))

    def test_the_approval_names_the_page_to_preview(self):
        self.run_to_approval()
        event = next(e for e in self.events if e["event"] == "approval")
        self.assertEqual(event["preview"], {"step": "layouts", "key": "layouts-page"})
        entry = next(s for s in workflow.status(self.root)["run"]["steps"] if s["id"] == "approval")
        self.assertEqual(entry["preview"], event["preview"])

    def test_a_preview_must_name_an_artifact_of_an_earlier_step(self):
        for preview in ({"step": "layouts", "key": "nope"}, {"step": "site-plan", "key": "specs"}, "layouts"):
            with self.subTest(preview=preview):
                definition = json.loads(json.dumps(workflow.load_definition("static-site")))
                _step_def(definition, "approval")["preview"] = preview
                with self.assertRaises(UsageError):
                    workflow._validate_definition(definition, "static-site")
