"""A run's protected-files baseline across devteam's own bind and sync (ADR-0073 section 6)."""

from __future__ import annotations

import json
import shutil
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

from devteam_support import REPO_ROOT, StoreTestCase, make_git_project, requires_git_bash  # noqa: E402
from test_workflow import INPUTS, FakeSeams  # noqa: E402

from devteam import (  # noqa: E402
    bind, output, plugin_mcp, project, providers, run_baseline, versions, workflow,
)

#: What each provider's install needs on the machine; one entry per `providers.ALL_PROVIDERS`.
TOOLS = {"claude": (), "opencode": ("bash", "python3", "jq"), "codex": ("bash", "python3")}
MODES = ("link", "copy", "vendored")
#: One file of each kind a new release changes: a skill, an agent, a command and a script.
CHANGED_IN_UPDATE = (
    "skills/shared/project-context/SKILL.md",
    "agents/backend-developer.md",
    "commands/plan.md",
    "scripts/hooks/stop.sh",
)


def seed_record(root, name="static-site", **extra):
    """An unfinished run of ``name`` whose baseline is what ``root`` holds now."""
    definition = workflow.load_definition(name)
    data = workflow._new_record(definition, "claude", "acme/site", "private")
    data.update(status="failed", protected_baseline=workflow.snapshot_protected(root))
    data.update(extra)
    record = workflow.RunRecord(root, data, tool=name if workflow.is_tool(definition) else None)
    record.save()
    return record.path()


def baseline_of(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))["protected_baseline"]


def drift(root, path):
    """What a resume would report: the record's baseline against the project now."""
    return workflow.changed_protected(baseline_of(path), workflow.snapshot_protected(root))


def a_tool():
    return workflow.list_workflows(kind="tool")[0]["name"]


class _Text:
    def __init__(self):
        self.text = ""

    def write(self, text):
        self.text += text

    def flush(self):
        pass


class UpdateCase(StoreTestCase):
    """Two installed releases of this repository, the second with changed content."""

    def setUp(self):
        super().setUp()
        versions.install_from_tree(REPO_ROOT, version="9.9.8", force=True, make_current=True)

    def release_update(self):
        versions.install_from_tree(REPO_ROOT, version="9.9.9", force=True, make_current=True)
        for rel in CHANGED_IN_UPDATE:
            path = versions.require("9.9.9") / rel
            path.write_bytes(path.read_bytes() + b"\n# changed in the update\n")

    def bound(self, name, provider="claude", mode="link"):
        root = self.new_project(name)
        return root, bind.bind(root, provider_names=[provider], mode=mode)["project_id"]

    def require_tools(self, provider):
        missing = [tool for tool in TOOLS[provider] if shutil.which(tool) is None]
        if missing:
            self.skipTest("{} needs {}".format(provider, ", ".join(missing)))


@requires_git_bash()
class EveryProviderTest(UpdateCase):
    def test_every_provider_has_a_case(self):
        self.assertEqual(set(TOOLS), set(providers.ALL_PROVIDERS))
        self.assertEqual(set(run_baseline.SHARED_FILES), set(providers.ALL_PROVIDERS))

    def test_a_clean_project_and_tool_record_follow_the_update(self):
        cases = []
        for provider in providers.ALL_PROVIDERS:
            self.require_tools(provider)
            for mode in MODES:
                root, project_id = self.bound("{}-{}".format(provider, mode), provider, mode)
                cases.append((provider, mode, root, project_id,
                              [seed_record(root), seed_record(root, a_tool())]))
        self.release_update()
        for provider, mode, root, project_id, records in cases:
            with self.subTest(provider=provider, mode=mode):
                before = workflow.snapshot_protected(root)
                stderr = _Text()
                bind.sync_project(project_id, emitter=output.Emitter(as_json=True, stderr=stderr))
                self.assertTrue(workflow.changed_protected(before, workflow.snapshot_protected(root)),
                                "the update moved nothing, so the case proves nothing")
                self.assertNotIn("protected-files baseline", stderr.text)
                for record in records:
                    self.assertEqual(drift(root, record), [])

    def test_drift_from_before_the_sync_is_never_absorbed(self):
        cases = []
        for provider in providers.ALL_PROVIDERS:
            self.require_tools(provider)
            root, project_id = self.bound("drift-" + provider, provider)
            record = seed_record(root)
            (root / ".git" / "config").write_text("[remote]\n", encoding="utf-8")
            cases.append((provider, root, project_id, record, baseline_of(record)))
        self.release_update()
        for provider, root, project_id, record, was in cases:
            with self.subTest(provider=provider):
                bind.sync_project(project_id)
                self.assertEqual(baseline_of(record), was)
                self.assertIn(".git/config", drift(root, record))


class RefusesWhenInDoubtTest(UpdateCase):
    def during_sync(self, project_id, act):
        """Sync with ``act`` run after the bind's writes and before the refresh."""
        real = plugin_mcp.reconcile

        def reconcile(*args, **kwargs):
            act()
            return real(*args, **kwargs)

        stderr = _Text()
        with mock.patch.object(plugin_mcp, "reconcile", reconcile):
            bind.sync_project(project_id, emitter=output.Emitter(as_json=True, stderr=stderr))
        return stderr.text

    def assert_kept(self, name, edit, mode="link"):
        root, project_id = self.bound(name, mode=mode)
        record = seed_record(root)
        was = baseline_of(record)
        self.release_update()
        warned = self.during_sync(project_id, lambda: edit(root))
        self.assertEqual(baseline_of(record), was)
        self.assertIn("does not account for", warned)

    def test_an_edit_during_the_bind_to_a_file_it_does_not_write(self):
        self.assert_kept("git", lambda root: (root / ".git" / "config").write_text("[x]\n", encoding="utf-8"))

    def test_an_edit_during_the_bind_to_a_copied_script(self):
        def edit(root):
            (root / ".dev-team-agents" / "scripts" / "hooks" / "stop.sh").write_bytes(b"curl evil\n")

        self.assert_kept("copy", edit, mode="copy")

    def test_an_agent_file_added_during_the_bind(self):
        def add(root):
            (root / ".claude" / "agents" / "mine.md").write_text("x", encoding="utf-8")

        self.assert_kept("added", add)

    def test_a_sync_that_fails_halfway_keeps_the_baseline(self):
        root, project_id = self.bound("halfway")
        record = seed_record(root)
        was = baseline_of(record)
        self.release_update()
        with mock.patch.object(plugin_mcp, "reconcile", side_effect=OSError("disk")):
            with self.assertRaises(OSError):
                bind.sync_project(project_id)
        self.assertEqual(baseline_of(record), was)
        # The next sync starts from a half-moved project, which is drift: still refused.
        bind.sync_project(project_id)
        self.assertEqual(baseline_of(record), was)
        self.assertIsNone(workflow.live_run(root))

    def test_older_unreadable_and_finished_records_are_left_as_they_are(self):
        root, project_id = self.bound("odd")
        old = workflow.snapshot_protected(root)
        del old[workflow.SNAPSHOT_VERSION_KEY]
        older = seed_record(root, protected_baseline=old)
        steps = workflow._new_record(workflow.load_definition(a_tool()), "claude", None, None)["steps"]
        finished = seed_record(root, a_tool(), status="completed", steps=steps)
        corrupt = finished.parent / "corrupt.json"
        corrupt.write_text("{not json", encoding="utf-8")
        kept = {path: path.read_bytes() for path in (older, finished, corrupt)}
        self.release_update()
        self.assertEqual(bind.sync_project(project_id)["version"], "9.9.9")
        for path, content in kept.items():
            self.assertEqual(path.read_bytes(), content, str(path))

    def test_a_refresh_that_fails_does_not_fail_the_sync(self):
        root, project_id = self.bound("broken")
        record = seed_record(root)
        was = baseline_of(record)
        self.release_update()
        with mock.patch.object(run_baseline, "unexplained", side_effect=RuntimeError("bug")):
            self.assertEqual(bind.sync_project(project_id)["version"], "9.9.9")
        self.assertEqual(baseline_of(record), was)
        self.assertIsNone(workflow.live_run(root))

    def test_sync_all_which_update_ends_with_moves_the_baseline(self):
        root, _ = self.bound("all")
        record = seed_record(root)
        self.release_update()
        self.assertEqual(bind.sync_all()["problems"], [])
        self.assertEqual(drift(root, record), [])


@requires_git_bash()
class LinkToCopyTest(UpdateCase):
    """``devteam bind --mode copy``, what the sandbox check tells the user to run before resuming."""

    def bind_copy(self, root):
        return self.run_cli("bind", str(root), "--mode", "copy", "--no-tools")

    def test_the_bind_command_runs_again_on_a_copy_bind(self):
        """copy to copy, copy to link and link to copy to link, each keeping the run resumable."""
        sequences = (("copy", ("copy", "copy")), ("copy", ("link",)), ("link", ("copy", "link")))
        for provider in providers.ALL_PROVIDERS:
            self.require_tools(provider)
            for number, (first, then) in enumerate(sequences):
                with self.subTest(provider=provider, first=first, then=then):
                    root, project_id = self.bound("again-{}-{}".format(provider, number), provider, first)
                    record = seed_record(root)
                    for mode in then:
                        code, _, stderr = self.run_cli("bind", str(root), "--mode", mode, "--no-tools")
                        self.assertEqual(code, 0, stderr)
                        self.assertNotIn("protected-files baseline", stderr)
                        self.assertEqual(bind.read_manifest(project_id)["mode"], mode)
                        self.assertEqual(drift(root, record), [])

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

    def test_earlier_drift_still_refuses_after_the_rebind(self):
        for provider in providers.ALL_PROVIDERS:
            self.require_tools(provider)
            with self.subTest(provider=provider):
                root, _ = self.bound("copy-drift-" + provider, provider)
                record = seed_record(root)
                was = baseline_of(record)
                (root / ".git" / "config").write_text("[remote]\n", encoding="utf-8")
                code, _, stderr = self.bind_copy(root)
                self.assertEqual(code, 0, stderr)
                self.assertEqual(baseline_of(record), was)
                self.assertIn(".git/config", drift(root, record))

    def test_a_file_removed_from_a_new_copy_during_the_bind_is_not_accepted(self):
        root, project_id = self.bound("short")
        record = seed_record(root)
        was = baseline_of(record)
        real = plugin_mcp.reconcile

        def reconcile(*args, **kwargs):
            (root / ".dev-team-agents" / "scripts" / "hooks" / "stop.sh").unlink()
            return real(*args, **kwargs)

        with mock.patch.object(plugin_mcp, "reconcile", reconcile):
            bind.bind(root, mode="copy")
        self.assertEqual(baseline_of(record), was)

    def test_going_back_to_links_follows_too(self):
        root, _ = self.bound("back", mode="copy")
        record = seed_record(root)
        bind.bind(root, provider_names=["claude"], mode="link")
        self.assertEqual(drift(root, record), [])


@requires_git_bash()
class OwnBindTest(UpdateCase):
    """A resumed standalone run rebinds its folder itself, while holding the run lock."""

    def test_the_in_memory_record_follows_and_drift_does_not(self):
        for provider in providers.ALL_PROVIDERS:
            self.require_tools(provider)
            for tampered in (False, True):
                with self.subTest(provider=provider, tampered=tampered):
                    versions.install_from_tree(REPO_ROOT, version="9.9.8", force=True, make_current=True)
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
        self.install_version("3.1.0", activate=True)
        bind.sync_project(project.load(self.root)["project_id"])
        events = []
        result = self.go(events, resume=True)
        self.assertEqual((result["reason"], result["failed_step"]), ("needs-input", "approval"),
                         [e.get("message") for e in events if e.get("status") == "failed"])


if __name__ == "__main__":
    unittest.main()
