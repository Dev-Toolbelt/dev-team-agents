"""The baseline on an older core, with a project's own bash, across worktrees and locks (ADR-0073 section 3)."""

from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

from devteam_support import requires_git_bash  # noqa: E402
from run_baseline_support import (  # noqa: E402
    seed_record, baseline_of, drift, _Text, install_release, UpdateCase, _edit_json, _drop_rule,
    _drop_codex_hook,
)

from devteam import bind, lock, output, plugin_mcp, providers, run_baseline, workflow  # noqa: E402


def _drop_opencode_rule(root):
    (root / "AGENTS.md").write_bytes(b"# Mine\n")
    _edit_json(root / ".opencode" / "opencode.json", lambda d: d["permission"]["bash"].popitem())
    return ".opencode/opencode.json"


#: Per provider: something the sync writes back, so that the replay runs.
TO_REPAIR = {"claude": _drop_rule, "opencode": _drop_opencode_rule, "codex": _drop_codex_hook}


#: Releases whose installers lack what later ones have: `find_git_bash(avoid=)`, `append_to_file`,
#: `sync_compact_rule`.
OLDER_RELEASES = ("v2.60.1", "v2.56.0", "v2.55.2")


@requires_git_bash()
class OlderCoreTest(UpdateCase):
    """A project pinned to an earlier release: the replay runs that release's own installer code."""

    def test_every_provider_has_a_case(self):
        self.assertEqual(set(TO_REPAIR), set(providers.ALL_PROVIDERS))

    def test_a_sync_on_an_older_core_keeps_the_run_resumable(self):
        for tag in OLDER_RELEASES:
            self.install_tag(tag)
            for provider in providers.ALL_PROVIDERS:
                self.require_tools(provider)
                with self.subTest(tag=tag, provider=provider):
                    root = self.new_project(tag + "-" + provider)
                    project_id = bind.bind(root, provider_names=[provider], mode="link",
                                           pin=tag[1:])["project_id"]
                    changed = TO_REPAIR[provider](root)
                    record = seed_record(root)
                    was = workflow.snapshot_protected(root)
                    stderr = _Text()
                    bind.sync_project(project_id, emitter=output.Emitter(as_json=True, stderr=stderr))
                    self.assertIn(changed, workflow.changed_protected(was, workflow.snapshot_protected(root)))
                    self.assertNotIn("protected-files baseline", stderr.text)
                    self.assertEqual(drift(root, record), [])


def _point_hooks_at(path, bash):
    """Every managed hook of ``hooks.json`` run by ``bash`` instead of the one the installer chose."""
    def edit(data):
        for groups in data["hooks"].values():
            for hook in (h for group in groups for h in group["hooks"]):
                hook["command"] = hook["command"].replace(hook["command"].split('"')[2], str(bash))

    _edit_json(path, edit)


@unittest.skipUnless(os.name == "nt", "the Codex hooks name an absolute bash on Windows only")
@requires_git_bash()
class ProjectBashTest(UpdateCase):
    """A `bash.exe` the project ships, first on PATH, while Codex's hooks are written again."""

    def sync_with_project_bash(self, pin=None, tamper=False):
        self.require_tools("codex")
        if pin:
            self.install_tag(pin)
        root = self.new_project("planted-{}".format(pin))
        bash = root / "tools" / "bash.exe"
        bash.parent.mkdir()
        bash.write_bytes(b"MZ planted")
        project_id = bind.bind(root, provider_names=["codex"], mode="link",
                               pin=pin and pin[1:])["project_id"]
        _drop_codex_hook(root)
        record = seed_record(root)
        was = baseline_of(record)
        hooks_file = root / ".codex" / "hooks.json"
        real = plugin_mcp.reconcile

        def reconcile(*args, **kwargs):
            self.assertNotIn("planted", hooks_file.read_text(encoding="utf-8"))
            if tamper:
                # A release before 2.61.0 writes the extension as PATHEXT spells it (`bash.EXE`).
                spelled = str(bash.with_suffix(".EXE") if pin else bash)
                _point_hooks_at(hooks_file, spelled)
            return real(*args, **kwargs)

        stderr = _Text()
        path = str(bash.parent) + os.pathsep + os.environ["PATH"]
        with mock.patch.dict(os.environ, PATH=path), mock.patch.object(plugin_mcp, "reconcile", reconcile):
            bind.sync_project(project_id, emitter=output.Emitter(as_json=True, stderr=stderr))
        return root, record, was, stderr.text

    def test_the_project_bash_is_ignored_as_the_installer_ignores_it(self):
        root, record, _, warned = self.sync_with_project_bash()
        self.assertNotIn("protected-files baseline", warned)
        self.assertEqual(drift(root, record), [])

    def test_hooks_pointed_at_the_project_bash_are_not_accepted(self):
        for pin in (None, "v2.60.1"):
            with self.subTest(pin=pin):
                _, record, was, warned = self.sync_with_project_bash(pin=pin, tamper=True)
                self.assertEqual(baseline_of(record), was)
                self.assertIn(".codex/hooks.json", warned)


@requires_git_bash()
class LinkedWorktreeTest(UpdateCase):
    """Linked worktrees share the run record: it belongs to the checkout the run started in."""

    def test_only_the_runs_own_checkout_moves_or_warns_about_its_baseline(self):
        root, _ = self.bound("trees")
        other = self.tmp / "trees-wt"
        subprocess.run(["git", "worktree", "add", "-q", "-b", "side", str(other)], cwd=str(root), check=True)
        bind.bind(other, provider_names=["claude"], mode="link")
        record = seed_record(root, checkout=os.path.realpath(str(root)))
        was = baseline_of(record)
        self.release_update()
        for checkout in (other, root, other):
            stderr = _Text()
            bind.bind(checkout, emitter=output.Emitter(as_json=True, stderr=stderr))
            self.assertNotIn("protected-files baseline", stderr.text, str(checkout))
        self.assertNotEqual(baseline_of(record), was)
        self.assertEqual(drift(root, record), [])

    def test_a_bind_of_another_worktree_leaves_the_record_alone(self):
        root, _ = self.bound("alone")
        other = self.tmp / "alone-wt"
        subprocess.run(["git", "worktree", "add", "-q", "-b", "side", str(other)], cwd=str(root), check=True)
        bind.bind(other, provider_names=["claude"], mode="link")
        record = seed_record(root, checkout=os.path.realpath(str(root)))
        content = record.read_bytes()
        self.release_update()
        bind.bind(other)
        self.assertEqual(record.read_bytes(), content)

    def test_the_checkout_is_compared_by_location_and_old_records_match_any(self):
        self.assertTrue(run_baseline._same_checkout(None, self.tmp))
        self.assertTrue(run_baseline._same_checkout(os.path.realpath(str(self.tmp)), self.tmp))
        (self.tmp / "a").mkdir()
        (self.tmp / "b").mkdir()
        self.assertFalse(run_baseline._same_checkout(os.path.realpath(str(self.tmp / "a")), self.tmp / "b"))
        self.assertTrue(run_baseline._same_checkout(os.path.realpath(str(self.tmp / "gone")), self.tmp / "b"))
        if os.name == "nt":
            self.assertTrue(run_baseline._same_checkout(os.path.realpath(str(self.tmp)).upper(), self.tmp))


class DeadRunLockTest(UpdateCase):
    """A run killed moments ago leaves a lock that is not old enough to be stale."""

    @staticmethod
    def owner(host):
        ended = subprocess.Popen([sys.executable, "-c", "pass"])
        ended.wait()
        return json.dumps({"pid": ended.pid, "host": host, "acquired_at": time.time(), "token": "t"})

    def sync_over(self, name, owner):
        install_release("9.9.8")
        root, project_id = self.bound(name)
        record = seed_record(root)
        was = baseline_of(record)
        held = lock.store_lock(workflow.run_lock_name(root)).path
        held.mkdir(parents=True)
        if owner is not None:
            (held / "owner.json").write_text(owner, encoding="utf-8")
        self.release_update()
        stderr = _Text()
        bind.sync_project(project_id, emitter=output.Emitter(as_json=True, stderr=stderr))
        return root, record, was, stderr.text

    def test_a_dead_process_of_this_host_does_not_hold_the_lock(self):
        root, record, _, warned = self.sync_over("dead", self.owner(socket.gethostname()))
        self.assertNotIn("protected-files baseline", warned)
        self.assertEqual(drift(root, record), [])

    def test_another_host_and_a_half_written_lock_are_respected(self):
        for number, owner in enumerate((self.owner("another-host"), None, '{"pid": ')):
            with self.subTest(owner=owner):
                _, record, was, warned = self.sync_over("held-{}".format(number), owner)
                self.assertEqual(baseline_of(record), was)
                self.assertIn("run lock is taken", warned)
                self.assertIn("static-site (run ", warned)


if __name__ == "__main__":
    unittest.main()
