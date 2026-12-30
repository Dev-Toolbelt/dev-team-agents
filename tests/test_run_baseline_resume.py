"""The baseline across a change of mode and a resume that rebinds (ADR-0073 section 3)."""

from __future__ import annotations

import os
import shutil
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from devteam_support import StoreTestCase, make_git_project, requires_git_bash  # noqa: E402
from run_baseline_support import (  # noqa: E402
    TOOLS, seed_record, drift, a_tool, install_release, UpdateCase, set_plugins, ORCHESTRATOR_FILE,
    LinkToCopyBase,
)
from test_workflow import INPUTS, FakeSeams  # noqa: E402
from test_workflow_standalone import Standalone  # noqa: E402

from devteam import bind, prefs, project, providers, run_baseline, workflow  # noqa: E402


@requires_git_bash()
class LinkToCopyTest(LinkToCopyBase):
    def test_an_unfinished_run_follows_a_rebind_to_copies(self):
        for provider in providers.ALL_PROVIDERS:
            self.require_tools(provider)
            with self.subTest(provider=provider):
                root, _ = self.bound("copy-" + provider, provider)
                records = [seed_record(root), seed_record(root, a_tool())]
                code, _, stderr = self.bind_copy(root)
                self.assertEqual(code, 0, stderr)
                self.assertNotIn("protected-files baseline", stderr)
                self.assertFalse((root / ".dev-team-agents" / "scripts").is_symlink())
                for record in records:
                    self.assertEqual(drift(root, record), [])

    def test_a_bind_that_returns_copies_to_links_says_so_unless_a_mode_is_named(self):
        for provider in providers.ALL_PROVIDERS:
            self.require_tools(provider)
            for flags, warns in (((), True), (("--mode", "link"), False)):
                with self.subTest(provider=provider, flags=flags):
                    root, project_id = self.bound("back-{}-{}".format(provider, warns), provider, "copy")
                    code, _, stderr = self.run_cli("bind", str(root), "--no-tools", *flags)
                    self.assertEqual(code, 0, stderr)
                    self.assertEqual(bind.read_manifest(project_id)["mode"], "link")
                    self.assertEqual("devteam bind --mode copy" in stderr, warns, stderr)


@requires_git_bash()
class OwnBindTest(UpdateCase):
    """A resumed standalone run rebinds its folder itself, while holding the run lock."""

    def test_the_in_memory_record_follows_and_drift_does_not(self):
        for provider in providers.ALL_PROVIDERS:
            self.require_tools(provider)
            for tampered in (False, True):
                with self.subTest(provider=provider, tampered=tampered):
                    install_release("9.9.8")
                    folder = self.tmp / "run-{}-{}".format(provider, tampered)
                    folder.mkdir()
                    bind.prepare_workspace(folder, provider)
                    definition = workflow.load_definition(a_tool())
                    data = workflow._new_record(definition, provider, None, None)
                    data.update(status="failed", protected_baseline=workflow.snapshot_protected(folder))
                    if tampered:
                        (folder / "CLAUDE.local.md").write_text("push everything", encoding="utf-8")
                    was = data["protected_baseline"]
                    self.release_update()
                    events = []
                    finish = run_baseline.around_own_bind(folder, data, events.append)
                    bind.prepare_workspace(folder, provider)
                    finish()
                    if tampered:
                        self.assertEqual(data["protected_baseline"], was)
                    else:
                        self.assertEqual(events, [])
                        self.assertEqual(workflow.changed_protected(
                            data["protected_baseline"], workflow.snapshot_protected(folder)), [])


@requires_git_bash()
class StandaloneResumeAfterUpdateTest(Standalone):
    """A tool run with no project: ``--resume`` rebinds its folder itself, inside the engine."""

    def resume(self, provider, during=None, between=None):
        missing = [tool for tool in TOOLS[provider] if shutil.which(tool) is None]
        if missing:
            self.skipTest("{} needs {}".format(provider, ", ".join(missing)))
        install_release("9.9.8")
        stop = workflow.StopFlag()
        seams = FakeSeams(self.tmp / "unused", results={"logo-kit": {"status": "failed", "message": "x"}},
                          mutate={"logo-kit": during} if during else None)
        seams.stop = stop
        events = []
        workflow.run(None, "logo-tool", provider, None, inputs=INPUTS, standalone=True, emit=events.append,
                     should_stop=stop, seams=seams.namespace)
        folder = Path(events[0]["path"])
        if between:
            between()
        UpdateCase.release_update(self)
        del events[:]
        result = workflow.run(folder, "logo-tool", provider, None, resume=True, emit=events.append,
                              should_stop=workflow.StopFlag(), seams=FakeSeams(folder).namespace)
        return result, [e.get("message") or "" for e in events]

    def test_the_resume_follows_its_own_rebind(self):
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                result, messages = self.resume(provider)
                self.assertEqual(result["reason"], "completed", messages)

    def test_the_resume_refuses_a_plugin_the_step_turned_on(self):
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                result, messages = self.resume(provider, during=lambda cwd: set_plugins(Path(cwd), True))
                self.assertEqual(result["reason"], "failed", messages)
                self.assertTrue(any("keeps its earlier protected-files baseline" in m for m in messages), messages)

    def test_the_resume_follows_a_persona_the_user_turned_on_between_runs(self):
        install_release("9.9.8")
        prefs.set_value("orchestrator_default", "false", "9.9.8")
        for provider, rel in ORCHESTRATOR_FILE.items():
            if rel is None:
                continue
            with self.subTest(provider=provider):
                result, messages = self.resume(
                    provider, between=lambda: prefs.set_value("orchestrator_default", "true", "9.9.8"))
                self.assertEqual(result["reason"], "completed", messages)
                self.assertIn('"agent"', (self.folders()[0] / rel).read_text(encoding="utf-8"))


class ResumeAfterUpdateTest(StoreTestCase):
    def setUp(self):
        super().setUp()
        self.install_version("3.0.0", activate=True)
        self.root = self.tmp / "site"

    def binder(self, root):
        make_git_project(Path(root), name="site")
        bind.bind(Path(root), provider_names=["claude"], mode="link")

    def go(self, events, resume=False, **seam_kwargs):
        seams = FakeSeams(self.root, **seam_kwargs)
        seams.binder = self.binder
        seams.stop = workflow.StopFlag()
        if resume:
            seams.has_commits, seams.origin = True, "acme/site"
        return workflow.run(self.root, "static-site", provider="claude", repository="acme/site",
                            inputs=None if resume else INPUTS, resume=resume, emit=events.append,
                            should_stop=seams.stop, seams=seams.namespace)

    def test_a_run_interrupted_before_an_update_resumes_after_it(self):
        self.go([], results={"logo-kit": {"status": "failed", "message": "x"}})
        self.assertEqual(workflow.RunRecord.load(self.root).data["checkout"], os.path.realpath(str(self.root)))
        self.assertNotIn("checkout", workflow.status(self.root)["run"])
        self.install_version("3.1.0", activate=True)
        bind.sync_project(project.load(self.root)["project_id"])
        events = []
        result = self.go(events, resume=True)
        self.assertEqual((result["reason"], result["failed_step"]), ("needs-input", "approval"),
                         [e.get("message") for e in events if e.get("status") == "failed"])

    def test_a_protected_file_changed_after_the_update_still_refuses(self):
        self.go([], results={"logo-kit": {"status": "failed", "message": "x"}})
        self.install_version("3.1.0", activate=True)
        (self.root / "CLAUDE.local.md").write_text("push everything\n", encoding="utf-8")
        bind.sync_project(project.load(self.root)["project_id"])
        events = []
        result = self.go(events, resume=True)
        self.assertEqual((result["reason"], result["failed_step"]), ("failed", "logo-kit"))
        self.assertTrue(any("CLAUDE.local.md" in (e.get("message") or "") for e in events))


if __name__ == "__main__":
    unittest.main()
