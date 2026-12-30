"""A sync moves the baseline of an unfinished run, and refuses when in doubt (ADR-0073 section 3)."""

from __future__ import annotations

import hashlib
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

from devteam_support import StoreTestCase, requires_git_bash  # noqa: E402
from run_baseline_support import TOOLS, seed_record, baseline_of, drift, a_tool, _Text, UpdateCase, _drop_rule  # noqa: E402

from devteam import bind, output, plugin_mcp, providers, run_baseline, workflow  # noqa: E402


MODES = ("link", "copy", "vendored")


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


class ReadSharedTest(StoreTestCase):
    def link(self, root, name, target):
        try:
            os.symlink(target, str(root / name))
        except (OSError, NotImplementedError):
            self.skipTest("this machine cannot create file symlinks")

    def test_a_link_written_with_forward_slashes_is_read(self):
        root = self.tmp / "site"
        (root / "docs").mkdir(parents=True)
        (root / "docs" / "rules.md").write_bytes(b"rules\n")
        self.link(root, "CLAUDE.md", "docs/rules.md")
        found = run_baseline.read_shared(root, workflow.snapshot_protected(root))
        self.assertEqual(found.get("CLAUDE.md"), (b"rules\n", "docs/rules.md"))

    def test_a_file_that_now_resolves_outside_the_project_is_left_out(self):
        """The link moved outside between the snapshot and the read: the value still says inside."""
        root = self.tmp / "site"
        root.mkdir()
        outside = self.tmp / "outside.md"
        outside.write_bytes(b"x")
        self.link(root, "CLAUDE.md", str(outside))
        self.assertNotIn("CLAUDE.md", run_baseline.read_shared(root, workflow.snapshot_protected(root)))
        value ="link:in.md|sha256:" + hashlib.sha256(b"x").hexdigest()
        self.assertNotIn("CLAUDE.md", run_baseline.read_shared(root, {"CLAUDE.md": value}))


class SharedLinkTest(UpdateCase):
    """A shared file that is, or becomes, a link. The values are the snapshot's own strings."""

    def test_only_the_same_link_is_compared_by_content(self):
        root = self.tmp / "site"
        root.mkdir()
        inside = "a" * 64
        same = "link:AGENTS.md|sha256:" + inside
        outside = "link:/elsewhere|outside:/elsewhere"
        for was, now in ((inside, outside), (same, outside), (same, "link:other.md|sha256:" + inside),
                         (same, inside), (None, same)):
            with self.subTest(was=was, now=now):
                self.assertFalse(run_baseline._shared_ok(root, "CLAUDE.md", was, now, {"CLAUDE.md": None}))

    def test_a_shared_file_swapped_for_a_link_out_of_the_project_is_not_accepted(self):
        root = self.new_project("swap")
        bind.bind(root, provider_names=["claude"], mode="link")
        record = seed_record(root)
        was = baseline_of(record)
        outside = self.tmp / "outside.md"
        outside.write_bytes((root / "CLAUDE.md").read_bytes())
        real = plugin_mcp.reconcile

        def reconcile(*args, **kwargs):
            result = real(*args, **kwargs)
            (root / "CLAUDE.md").unlink()
            (root / "CLAUDE.md").symlink_to(outside)
            return result

        probe = self.tmp / "probe"
        try:
            probe.symlink_to(outside)
        except (OSError, NotImplementedError):
            self.skipTest("this machine cannot create file symlinks")
        self.release_update()
        with mock.patch.object(plugin_mcp, "reconcile", reconcile):
            bind.bind(root, provider_names=["claude"], mode="link")
        self.assertEqual(baseline_of(record), was)


class ReplayFailureTest(UpdateCase):
    def test_a_replay_that_cannot_run_is_reported_as_such(self):
        root, project_id = self.bound("noreplay")
        _drop_rule(root)
        record = seed_record(root)
        was = baseline_of(record)
        stderr = _Text()
        with mock.patch.object(run_baseline, "_replay", side_effect=TypeError("old core")):
            bind.sync_project(project_id, emitter=output.Emitter(as_json=True, stderr=stderr))
        self.assertEqual(baseline_of(record), was)
        self.assertIn("could not be replayed (TypeError)", stderr.text)


if __name__ == "__main__":
    unittest.main()
