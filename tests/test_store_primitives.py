"""Atomic JSON, locking, identity and the managed ignore block."""

import json
import os
import socket
import subprocess
import sys
import time
import unittest
from unittest import mock

from devteam_support import StoreTestCase

from devteam import gitignore, jsonio, lock, project
from devteam.errors import ConflictError, EnvError


class JsonIoTest(StoreTestCase):
    def test_write_is_atomic_and_leaves_no_temp_file(self):
        target = self.tmp / "nested" / "file.json"
        jsonio.write_json_atomic(target, {"b": 1, "a": 2})
        self.assertEqual(jsonio.read_json(target), {"a": 2, "b": 1})
        leftovers = [p.name for p in target.parent.iterdir() if p.name != "file.json"]
        self.assertEqual(leftovers, [])

    def test_replace_is_retried_after_a_transient_permission_error(self):
        target = self.tmp / "out" / "retry.json"
        real = os.replace
        calls = []

        def flaky(src, dst):
            calls.append(src)
            if len(calls) == 1:
                raise PermissionError("sharing violation")
            return real(src, dst)

        with mock.patch.object(jsonio.os, "replace", side_effect=flaky), \
                mock.patch.object(jsonio.time, "sleep"):
            jsonio.write_json_atomic(target, {"a": 1})
        self.assertEqual(len(calls), 2)
        self.assertEqual(jsonio.read_json(target), {"a": 1})
        self.assertEqual([p.name for p in target.parent.iterdir() if p.name != "retry.json"], [])

    def test_a_permanent_permission_error_fails_and_cleans_the_temp_file(self):
        target = self.tmp / "out" / "locked.json"
        with mock.patch.object(jsonio.os, "replace", side_effect=PermissionError("denied")) as rep, \
                mock.patch.object(jsonio.time, "sleep"):
            with self.assertRaises(EnvError):
                jsonio.write_json_atomic(target, {"a": 1})
        self.assertGreater(rep.call_count, 1)
        self.assertEqual(list(target.parent.iterdir()), [])

    def test_missing_file_returns_default(self):
        self.assertIsNone(jsonio.read_json(self.tmp / "nope.json"))
        self.assertEqual(jsonio.read_json(self.tmp / "nope.json", default={}), {})

    def test_malformed_file_is_reported_not_overwritten(self):
        bad = self.tmp / "bad.json"
        bad.write_text("{not json", encoding="utf-8")
        with self.assertRaises(EnvError):
            jsonio.read_json(bad)
        self.assertEqual(bad.read_text(encoding="utf-8"), "{not json")


class LockTest(StoreTestCase):
    def test_second_holder_times_out(self):
        with lock.store_lock("registry") as held:
            other = lock.Lock(held.path, timeout=0.2)
            with self.assertRaises(ConflictError):
                other.acquire()

    def test_lock_is_released_on_exit(self):
        first = lock.store_lock("registry")
        with first:
            pass
        with lock.Lock(first.path, timeout=0.5):
            pass

    def test_stale_lock_is_reclaimed(self):
        held = lock.store_lock("registry")
        held.acquire()
        # Simulate a process killed while holding the lock.
        owner = held.path / "owner.json"
        owner.write_text(json.dumps({"pid": 1, "acquired_at": 0}), encoding="utf-8")
        taker = lock.Lock(held.path, timeout=1.0, stale_after=1.0)
        with taker:
            self.assertIsNotNone(taker.stolen_from)

    def plant_dead_lock(self):
        ended = subprocess.Popen([sys.executable, "-c", "pass"])
        ended.wait()
        held = lock.store_lock("run", timeout=0, break_dead=True)
        held.path.mkdir(parents=True)
        (held.path / "owner.json").write_text(json.dumps(
            {"pid": ended.pid, "host": socket.gethostname(), "acquired_at": time.time(), "token": "dead"}),
            encoding="utf-8")

    def assert_one_holder(self, first, second):
        with self.assertRaises(ConflictError):
            second()
        first.check_still_held()
        self.assertTrue(first._held)
        self.assertEqual([p.name for p in first.path.parent.iterdir()], [first.path.name], "nothing left aside")
        first.release()
        self.assertFalse(first.path.exists())

    def test_a_taker_that_judged_the_dead_lock_leaves_the_new_one_alone(self):
        self.plant_dead_lock()
        first, late = (lock.store_lock("run", timeout=0, break_dead=True) for _ in range(2))
        real, asked = late._holder_is_alive, []

        def alive():
            value = real()
            asked.append(value)
            if len(asked) == 2:  # `late` has decided; `first` takes the lock before `late` acts
                first.acquire()
            return value

        late._holder_is_alive = alive
        self.assert_one_holder(first, late.acquire)

    def test_a_lock_taken_while_it_was_being_moved_aside_is_put_back(self):
        self.plant_dead_lock()
        first, late = (lock.store_lock("run", timeout=0, break_dead=True) for _ in range(2))
        real = os.rename
        moves = []

        def rename(source, target):
            moves.append(source)
            if len(moves) == 1:  # after `late`'s last look, before its move
                first.acquire()
            real(source, target)

        with mock.patch.object(lock.os, "rename", rename):
            self.assert_one_holder(first, late.acquire)

    def test_release_retries_a_sharing_violation_instead_of_leaving_the_lock(self):
        # Windows refuses to delete a file a waiter has open; release must not give up on it.
        held = lock.store_lock("registry")
        held.acquire()
        real_unlink = type(held.path).unlink
        calls = []

        def flaky_unlink(path, *args, **kwargs):
            calls.append(path)
            if len(calls) <= 2:
                raise PermissionError("in use")
            return real_unlink(path, *args, **kwargs)

        with mock.patch.object(type(held.path), "unlink", flaky_unlink), mock.patch.object(lock.time, "sleep"):
            held.release()
        self.assertFalse(held.path.exists())
        self.assertEqual(len(calls), 3)

    def _acquire_with_denied_mkdir(self, windows, denials, timeout=1.0):
        path = lock.store_lock("registry").path
        attempts = []
        real_mkdir = type(path).mkdir

        def denied_mkdir(p, *args, **kwargs):
            if p != path:
                return real_mkdir(p, *args, **kwargs)
            attempts.append(p)
            if denials is None or len(attempts) <= denials:
                raise PermissionError(5, "Access is denied")
            return real_mkdir(p, *args, **kwargs)

        taker = lock.Lock(path, timeout=timeout)
        with mock.patch.object(lock, "_is_windows", return_value=windows), \
                mock.patch.object(type(path), "mkdir", denied_mkdir), mock.patch.object(lock, "time", mock.Mock(wraps=time, sleep=lambda _s: None)):
            try:
                taker.acquire()
            finally:
                if taker._held:
                    self.addCleanup(taker.release)
        return attempts

    def test_windows_access_denied_on_mkdir_is_retried_as_contention(self):
        attempts = self._acquire_with_denied_mkdir(windows=True, denials=3)
        self.assertEqual(len(attempts), 4)

    def test_windows_persistent_access_denied_times_out_as_conflict(self):
        with self.assertRaises(ConflictError) as ctx:
            self._acquire_with_denied_mkdir(windows=True, denials=None, timeout=0.05)
        self.assertIn("cannot create lock", str(ctx.exception))
        self.assertIsInstance(ctx.exception.__cause__, PermissionError)

    def test_posix_permission_error_on_mkdir_still_fails_fast(self):
        with self.assertRaises(ConflictError) as ctx:
            self._acquire_with_denied_mkdir(windows=False, denials=None)
        self.assertIn("cannot create lock", str(ctx.exception))

    def test_the_liveness_probe_never_signals_a_process_on_windows(self):
        # os.kill(pid, 0) is TerminateProcess there: it would kill the lock's holder.
        held = lock.store_lock("registry")
        held.acquire()
        self.addCleanup(held.release)
        owner = held.path / "owner.json"
        owner.write_text(json.dumps({"pid": 4242, "host": socket.gethostname()}), encoding="utf-8")
        with mock.patch.object(lock.os, "name", "nt"), mock.patch.object(lock, "_windows_pid_alive", return_value=True) as probe, \
                mock.patch.object(lock.os, "kill") as kill:
            self.assertTrue(held._holder_is_alive())
        probe.assert_called_once_with(4242)
        kill.assert_not_called()


class ProjectIdentityTest(StoreTestCase):
    def test_ensure_creates_then_preserves_identity(self):
        root = self.new_project()
        first, created = project.ensure(root)
        self.assertTrue(created)
        second, created_again = project.ensure(root)
        self.assertFalse(created_again)
        self.assertEqual(first["project_id"], second["project_id"])

    def test_context_paths_default_to_docs_and_merge_without_duplicates(self):
        root = self.new_project()
        data, _ = project.ensure(root)
        self.assertEqual(data["context_paths"], ["docs"])
        merged, _ = project.ensure(root, context_paths=["rfcs", "docs"])
        self.assertEqual(merged["context_paths"], ["docs", "rfcs"])

    def test_write_root_goes_first_on_a_new_file(self):
        root = self.new_project()
        data, _ = project.ensure(root, context_paths=["docs", ".claude/docs"], write_root=".claude/docs")
        self.assertEqual(data["context_paths"], [".claude/docs", "docs"])

    def test_write_root_alone_reorders_an_existing_file_and_inserts_a_new_entry(self):
        root = self.new_project()
        project.ensure(root, context_paths=["docs", "rfcs"])
        data, _ = project.ensure(root, write_root="rfcs")
        self.assertEqual(data["context_paths"], ["rfcs", "docs"])
        data, _ = project.ensure(root, write_root="handbook")
        self.assertEqual(data["context_paths"], ["handbook", "rfcs", "docs"])
        self.assertEqual(project.context_paths(root), ["handbook", "rfcs", "docs"])

    def test_ensure_does_not_rewrite_the_file_when_nothing_changes(self):
        root = self.new_project()
        project.ensure(root, context_paths=["docs", "rfcs"], write_root="docs")
        path = project.project_file(root)
        before = (path.read_bytes(), path.stat().st_mtime_ns)
        project.ensure(root)
        project.ensure(root, write_root="docs")
        self.assertEqual((path.read_bytes(), path.stat().st_mtime_ns), before)

    def test_an_escaping_write_root_is_rejected(self):
        root = self.new_project()
        project.ensure(root)
        for bad in ("../outside", "/etc"):
            with self.assertRaises(EnvError, msg=bad):
                project.ensure(root, write_root=bad)
        self.assertEqual(project.context_paths(root), ["docs"])

    def test_rejects_absolute_and_escaping_context_paths(self):
        pid = "8f14e45f-ea0c-4c2b-9c1f-2b1f9a7d3e10"
        for bad in (["/etc"], ["../outside"], [""], []):
            with self.assertRaises(EnvError):
                project.validate({"schema": 1, "project_id": pid, "context_paths": bad})

    def test_rejects_a_context_path_absolute_only_on_the_other_platform(self):
        """A `project.json` is committed, so it crosses platforms by design.

        Each shape below is absolute on exactly one flavour and relative on the
        other, which is why the host's own `Path` was not enough to catch them:
        `PurePosixPath("C:\\x").is_absolute()` is False, and
        `PureWindowsPath("/etc").is_absolute()` is False. Asserted here on every
        host — a check that only runs on Windows would not have caught the
        Windows shapes being accepted on macOS either.
        """
        pid = "8f14e45f-ea0c-4c2b-9c1f-2b1f9a7d3e10"
        for bad in ("C:\\Windows", "c:/windows", "\\\\server\\share", "\\etc", "//server/share"):
            with self.assertRaises(EnvError, msg=bad):
                project.validate(
                    {"schema": 1, "project_id": pid, "context_paths": [bad]}
                )

    def test_rejects_a_newer_schema_instead_of_rewriting_it(self):
        pid = "8f14e45f-ea0c-4c2b-9c1f-2b1f9a7d3e10"
        with self.assertRaises(EnvError):
            project.validate({"schema": 99, "project_id": pid, "context_paths": ["docs"]})

    def test_resolve_root_from_a_subdirectory_finds_the_marker(self):
        root = self.new_project()
        project.ensure(root)
        nested = root / "src" / "deep"
        nested.mkdir(parents=True)
        self.assertEqual(project.resolve_root(nested), root.resolve())

    def test_reassign_identity_changes_the_id(self):
        root = self.new_project()
        before, _ = project.ensure(root)
        previous, new = project.reassign_identity(root)
        self.assertEqual(previous, before["project_id"])
        self.assertNotEqual(previous, new)


class ManagedBlockTest(StoreTestCase):
    def test_append_to_file_without_trailing_newline_does_not_join_lines(self):
        target = self.tmp / ".gitignore"
        target.write_text("node_modules\ncredentials.local.json", encoding="utf-8")
        gitignore.apply_managed_block(target, [".claude/agents/dev-team"])
        text = target.read_text(encoding="utf-8")
        self.assertIn("credentials.local.json\n", text)
        self.assertNotIn("credentials.local.json#", text)

    def test_second_apply_is_a_noop(self):
        target = self.tmp / ".gitignore"
        entries = [".claude/agents/dev-team", ".worktrees/"]
        gitignore.apply_managed_block(target, entries)
        changed, action = gitignore.apply_managed_block(target, entries)
        self.assertFalse(changed)
        self.assertEqual(action, "unchanged")

    def test_replacing_the_block_preserves_surrounding_content(self):
        target = self.tmp / ".gitignore"
        target.write_text("first\n", encoding="utf-8")
        gitignore.apply_managed_block(target, ["a"])
        target.write_text(target.read_text(encoding="utf-8") + "last\n", encoding="utf-8")
        gitignore.apply_managed_block(target, ["b"])
        text = target.read_text(encoding="utf-8")
        self.assertIn("first\n", text)
        self.assertIn("last\n", text)
        self.assertEqual(text.count(gitignore.BEGIN), 1)
        self.assertEqual(gitignore.read_managed_entries(target), ["b"])

    def test_empty_entries_clear_the_block(self):
        target = self.tmp / ".gitignore"
        target.write_text("keep\n", encoding="utf-8")
        gitignore.apply_managed_block(target, ["a"])
        gitignore.apply_managed_block(target, [])
        self.assertEqual(gitignore.read_managed_entries(target), [])
        self.assertIn("keep", target.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
