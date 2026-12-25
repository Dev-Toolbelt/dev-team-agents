"""`devteam temp` (docs/specs/teardown.md § E, ADR-0125).

Everything lives under a temporary directory with a fake HOME and a fake temp root, and the process
table is in memory: no real session, transcript or temporary folder is read or deleted.
"""

from __future__ import annotations

import io
import json
import os
import shutil
import subprocess
import time
import unittest
import unittest.mock
from pathlib import Path

from devteam_support import StoreTestCase, make_git_project

from devteam import cli, docker, local_process, providers, temp_files
from devteam.local_process import Proc

ME, AGENT = 500, 400
OLD = time.time() - 3 * 24 * 3600


class FakeReader:
    source = "lsof"

    def __init__(self):
        self.procs = {AGENT: self.proc(AGENT, "claude", 1), ME: self.proc(ME, "devteam", AGENT)}

    @staticmethod
    def proc(pid, name, ppid, cwd="/"):
        return Proc(pid, ppid, os.getuid(), os.getuid(), exe=name, argv=[name], cwd=cwd)

    def table(self, deadline):
        return dict(self.procs)


@unittest.skipUnless(shutil.which("git") and hasattr(os, "getuid") and os.listdir in os.supports_fd,
                     "needs git and descriptor-relative file calls")
class TempCase(StoreTestCase):
    def setUp(self):
        super().setUp()
        self.install_version("3.0.0", activate=True)
        self.base = Path(os.path.realpath(str(self.tmp)))
        self.root = self.bound("one/app")
        self.temp_root = self.base / "systmp" / "claude-{}".format(os.getuid())
        self.temp_root.mkdir(parents=True)
        self.config = self.base / "home" / ".claude"
        (self.config / "sessions").mkdir(parents=True)
        (self.config / "projects").mkdir()
        self.reader = FakeReader()
        self.live = {AGENT}
        for patcher in (
            unittest.mock.patch.dict(os.environ, {"HOME": str(self.base / "home")}),
            unittest.mock.patch.object(temp_files, "_temp_roots", lambda: [str(self.temp_root)]),
            unittest.mock.patch.object(local_process, "_reader", lambda: self.reader),
            unittest.mock.patch.object(local_process, "_caller_pid", lambda: ME),
            unittest.mock.patch.object(local_process, "_exists", lambda pid: pid in self.live),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)
        for name in ("CLAUDE_CONFIG_DIR", temp_files.SESSION_ENV):
            os.environ.pop(name, None)   # restored by the `patch.dict` above

    def bound(self, rel):
        root = make_git_project(self.tmp / rel, name=Path(rel).name)
        code, out, err = self.run_cli("bind", str(root), "--json")
        self.assertEqual(code, 0, err + out)
        return Path(os.path.realpath(str(root)))

    def folder(self, name, content="hello", age=OLD):
        path = self.temp_root / "s" / name / "scratchpad"
        (path / "sub").mkdir(parents=True)
        (path / "sub" / "file.txt").write_text(content)
        self.age(path, age)
        return path

    def age(self, path, moment=OLD):
        for directory, dirs, names in os.walk(str(path)):
            for name in dirs + names:
                os.utime(os.path.join(directory, name), (moment, moment), follow_symlinks=False)

    def transcript(self, session, folder, cwd=None, age=OLD, extra=()):
        directory = self.config / "projects" / "slug"
        directory.mkdir(exist_ok=True)
        records = [{"type": "user", "cwd": str(cwd or self.root)}, *extra]
        if folder is not None:
            records.append({"type": "attachment", "attachment": {
                "type": "environment", "snapshot": {"scratchpadDirectory": str(folder)}}})
        file = directory / (session + ".jsonl")
        file.write_text("".join(json.dumps(r) + "\n" for r in records))
        os.utime(str(file), (age, age))
        return file

    def register(self, pid, session):
        self.live.add(pid)
        (self.config / "sessions" / "{}.json".format(pid)).write_text(json.dumps({"pid": pid, "sessionId": session}))

    def devteam(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        code = cli.main(list(argv) + ["--json"], stdout=out, stderr=err)
        return code, json.loads(out.getvalue())

    def listed(self, *flags):
        code, body = self.devteam("temp", "list", "--path", str(self.root), *flags)
        self.assertEqual(code, 0, body)
        return body

    def clean(self, items, *flags):
        argv = ["temp", "clean", "--apply", "--path", str(self.root), *flags]
        for item in items:
            argv += ["--folder", "{}:{}".format(item["id"], item["path"])]
        code, body = self.devteam(*argv)
        self.assertEqual(code, 0, body)
        return body

    def paths(self, body):
        return [item["path"] for item in body["folders"]]

    def reasons(self, body):
        return {item["path"]: item["reason"] for item in body["kept"]}


class ListTest(TempCase):
    def test_an_ended_idle_session_folder_is_listed_with_its_size(self):
        path = self.folder("1")
        self.transcript("aaa", path)
        self.register(77, "aaa")
        self.live.discard(77)   # a registry entry left by a process that is gone
        body = self.listed()
        (item,) = body["folders"]
        self.assertEqual((item["path"], item["kind"], item["bytes"], item["files"], item["sessions"]),
                         (str(path), "ended", 5, 1, 1))
        self.assertEqual(body["bytes_total"], 5)
        self.assertEqual(body["providers"], {p: "checked" if p == "claude" else "not_checked"
                                             for p in providers.ALL_PROVIDERS})

    def test_a_path_mentioned_in_text_or_elsewhere_is_never_read(self):
        path = self.folder("1")
        key = {"scratchpadDirectory": str(path)}
        self.transcript("aaa", None, extra=[
            {"type": "user", "message": {"content": "scratchpadDirectory " + str(path)}},
            {"type": "user", "toolUseResult": key},
            {"type": "attachment", "attachment": {"content": key}},
        ])
        self.register(77, "other")
        self.assertEqual(self.listed()["folders"], [])

    def test_a_shared_folder_needs_every_session_ended_and_idle(self):
        path = self.folder("1")
        self.transcript("aaa", path)
        self.transcript("fork", path)
        self.register(77, "fork")
        body = self.listed()
        self.assertEqual((body["folders"], self.reasons(body)), ([], {str(path): "session_live"}))
        self.live.discard(77)
        self.transcript("fork", path, age=time.time() - 3600)
        self.assertEqual(self.reasons(self.listed()), {str(path): "recent_activity"})

    def test_a_sub_agent_transcript_counts_as_activity_of_its_session(self):
        path = self.folder("1")
        self.transcript("aaa", path)
        nested = self.config / "projects" / "slug" / "aaa" / "subagents"
        nested.mkdir(parents=True)
        (nested / "agent-1.jsonl").write_text("{}\n")
        self.assertEqual(self.reasons(self.listed()), {str(path): "recent_activity"})

    def test_a_freshly_written_file_keeps_the_folder(self):
        path = self.folder("1", age=time.time())
        self.transcript("aaa", path)
        self.assertEqual(self.reasons(self.listed()), {str(path): "recent_activity"})

    def test_scope_is_this_project_unless_all(self):
        other = self.bound("two/other")
        theirs, shared, unbound = self.folder("1"), self.folder("2"), self.folder("3")
        self.transcript("aaa", theirs, cwd=other)
        self.transcript("bbb", shared, cwd=other)
        self.transcript("ccc", shared)
        self.transcript("ddd", unbound, cwd=self.base / "elsewhere")
        self.assertEqual(self.listed()["folders"], [])
        self.assertEqual(self.paths(self.listed("--all")), [str(theirs), str(shared)])

    def test_what_is_never_offered(self):
        worktree, process, registered = self.folder("1"), self.folder("2"), self.folder("3")
        (worktree / "wt").mkdir()
        (worktree / "wt" / ".git").write_text("gitdir: /somewhere\n")
        self.reader.procs[600] = FakeReader.proc(600, "node", 1, cwd=str(process / "sub"))
        subprocess.run(["git", "-C", str(self.root), "worktree", "add", "-q", "-b", "x", str(registered / "w")],
                       check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        (registered / "w" / ".git").unlink()   # still registered, with no pointer file left to find
        outside = self.base / "outside" / "scratchpad"
        outside.mkdir(parents=True)
        (outside / "f").write_text("x")
        misnamed = self.temp_root / "s" / "4" / "notes"
        misnamed.mkdir(parents=True)
        link = self.temp_root / "s" / "5" / "scratchpad"
        link.parent.mkdir(parents=True)
        link.symlink_to(outside)
        hostile = self.folder("od'd")
        for number, path in enumerate((worktree, process, registered, outside, misnamed, link, hostile)):
            self.transcript("s{}".format(number), path)
        body = self.listed()
        self.assertEqual(body["folders"], [])
        self.assertEqual(self.reasons(body), {
            str(worktree): "worktree_inside", str(process): "process_inside", str(registered): "worktree_inside",
            str(hostile): "unsafe_name"})

    def test_without_a_session_registry_nothing_is_checked(self):
        self.transcript("aaa", self.folder("1"))
        (self.config / "sessions").rmdir()
        body = self.listed()
        self.assertEqual((body["available"], body["reason"], body["folders"]), (False, "sessions_unreadable", []))

    def test_an_unreadable_registry_entry_means_not_checked(self):
        (self.config / "sessions" / "9.json").write_text("{")
        self.assertEqual(self.listed()["reason"], "sessions_unreadable")


class CurrentSessionTest(TempCase):
    def setUp(self):
        super().setUp()
        self.path = self.folder("1", age=time.time())
        self.transcript("me", self.path, age=time.time())
        self.register(AGENT, "me")

    def test_it_is_offered_only_when_asked_and_proved(self):
        os.environ[temp_files.SESSION_ENV] = "me"
        self.assertEqual(self.listed()["folders"], [])
        body = self.listed("--current")
        self.assertEqual([(i["path"], i["kind"]) for i in body["folders"]], [(str(self.path), "current")])
        self.assertEqual(body["current_session"], {"offered": True, "reason": None})

    def test_an_unknown_or_inherited_session_is_not_offered(self):
        self.assertEqual(self.listed("--current")["current_session"],
                         {"offered": False, "reason": "session_unknown"})
        os.environ[temp_files.SESSION_ENV] = "me"
        # Another agent sits between the caller and the session's process, as codex inside Claude would.
        self.reader.procs[450] = FakeReader.proc(450, "codex", AGENT)
        self.reader.procs[ME] = FakeReader.proc(ME, "devteam", 450)
        body = self.listed("--current")
        self.assertEqual((body["folders"], body["current_session"]["reason"]), ([], "session_unknown"))

    def test_shared_with_a_recently_active_session_it_is_kept(self):
        os.environ[temp_files.SESSION_ENV] = "me"
        self.transcript("fork", self.path, age=time.time() - 3600)
        self.assertEqual(self.reasons(self.listed("--current")), {str(self.path): "recent_activity"})

    def test_shared_with_another_live_session_it_is_kept(self):
        os.environ[temp_files.SESSION_ENV] = "me"
        self.transcript("fork", self.path)
        self.register(77, "fork")
        self.assertEqual(self.reasons(self.listed("--current")), {str(self.path): "session_live"})

    def test_it_is_emptied_and_the_folder_stays(self):
        os.environ[temp_files.SESSION_ENV] = "me"
        body = self.listed("--current")
        (self.path / "written-since.txt").write_text("x")   # the session keeps writing: same identity
        result = self.clean(body["folders"], "--current")
        self.assertEqual(result["counts"], {"done": 1, "skipped": 0, "failed": 0})
        self.assertTrue(self.path.is_dir())
        self.assertEqual(os.listdir(str(self.path)), [])


class CleanTest(TempCase):
    def setUp(self):
        super().setUp()
        self.path = self.folder("1")
        self.transcript("aaa", self.path)
        self.register(77, "bystander")

    def test_the_folder_is_removed_and_no_link_is_followed(self):
        keep = self.base / "keep"
        keep.mkdir()
        (keep / "precious").write_text("x")
        (self.path / "dir-link").symlink_to(keep)
        (self.path / "file-link").symlink_to(keep / "precious")
        self.age(self.path)
        body = self.listed()
        result = self.clean(body["folders"])
        self.assertEqual(result["results"], [{"path": str(self.path), "status": "done", "reason": None}])
        self.assertFalse(self.path.exists())
        self.assertTrue(self.path.parent.is_dir())
        self.assertEqual((keep / "precious").read_text(), "x")

    def test_the_recheck_skips_what_changed(self):
        (item,) = self.listed()["folders"]
        (self.path / "new.txt").write_text("x")
        os.utime(str(self.path / "new.txt"), (OLD + 60, OLD + 60))
        self.assertEqual(self.clean([item])["results"][0]["reason"], "identity_changed")
        self.register(78, "aaa")
        self.assertEqual(self.clean([item])["results"][0]["reason"], "session_live")
        self.assertEqual(self.clean([{"id": item["id"], "path": str(self.base / "keep")}])["results"][0]["reason"],
                         "not_in_preview")
        self.assertTrue((self.path / "sub" / "file.txt").exists())

    def test_refusals(self):
        good = "a" * 64 + ":" + str(self.path)
        for argv, reason in (
            (["temp", "clean", "--path", str(self.root), "--apply", "--folder", good], "non_canonical"),
            (["temp", "clean", "--apply", "--path", str(self.root)], "nothing_selected"),
            (["temp", "clean", "--apply", "--path", str(self.root), "--folder", str(self.path)], "invalid_folder"),
        ):
            with self.subTest(reason=reason):
                code, body = self.devteam(*argv)
                self.assertEqual((code, body["details"]["reason"]), (2, reason), body)
        self.assertTrue(self.path.exists())

    def clean_after(self, change):
        """Clean what was listed, with ``change`` applied between the listing and the delete."""
        (item,) = self.listed()["folders"]
        original = temp_files.Listing.recheck

        def recheck(listing, path):
            change()
            return original(listing, path)

        with unittest.mock.patch.object(temp_files.Listing, "recheck", recheck):
            return self.clean([item])["results"][0]

    def test_a_session_or_process_appearing_before_the_delete_skips_it(self):
        def process():
            self.reader.procs[600] = FakeReader.proc(600, "node", 1, cwd=str(self.path))

        for reason, change in (
            ("session_live", lambda: self.register(78, "aaa")),
            ("recent_activity", lambda: self.transcript("late", self.path, age=time.time())),
            ("identity_changed", lambda: self.transcript("late", self.path)),
            ("process_inside", process),
        ):
            with self.subTest(reason=reason):
                self.assertEqual(self.clean_after(change)["reason"], reason)
                self.assertTrue((self.path / "sub" / "file.txt").exists())
                self.live.discard(78)
                self.reader.procs.pop(600, None)
                (self.config / "projects" / "slug" / "late.jsonl").unlink(missing_ok=True)
                self.transcript("aaa", self.path)

    def test_a_folder_swapped_before_the_delete_is_left(self):
        def swap():
            self.path.rename(self.path.with_name("moved"))
            self.path.mkdir()
            (self.path / "theirs").write_text("x")

        self.assertEqual(self.clean_after(swap)["reason"], "identity_changed")
        self.assertTrue((self.path / "theirs").exists())

    def test_an_unplaced_agent_or_an_unreadable_worktree_list_means_not_checked(self):
        self.reader.procs[600] = FakeReader.proc(600, "codex", 1, cwd=None)
        self.assertEqual(self.listed()["reason"], "process_unreadable")
        del self.reader.procs[600]
        with unittest.mock.patch.object(docker.Checkout, "git_worktrees", lambda checkout: None):
            body = self.listed()
        self.assertEqual((body["available"], body["reason"], body["folders"]), (False, "worktrees_unreadable", []))

    def test_unsupported_platform_lists_with_exit_0_and_cleans_with_exit_3(self):
        def unavailable():
            raise local_process.Unavailable("unsupported_platform")

        with unittest.mock.patch.object(local_process, "_reader", unavailable):
            self.assertEqual(self.listed()["reason"], "unsupported_platform")
            code, body = self.devteam("temp", "clean", "--apply", "--path", str(self.root), "--folder",
                                      "a" * 64 + ":" + str(self.path))
        self.assertEqual(code, 3, body)


if __name__ == "__main__":
    unittest.main()
