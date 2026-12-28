"""`devteam process` (docs/specs/teardown.md § C, ADR-0125).

The rules are tested against an in-memory process table with `os.kill` patched out, so no real
process can be signalled. The last class reads the real platform and signals only processes it
spawned itself, selecting them by their own PID.
"""

from __future__ import annotations

import io
import json
import os
import shutil
import signal
import subprocess
import sys
import time
import unittest
import unittest.mock
from pathlib import Path

from devteam_support import StoreTestCase, make_git_project

from devteam import cli, compat, docker, local_process
from devteam.local_process import Proc

UID = os.getuid() if hasattr(os, "getuid") else 0
ME = 500
STARTED = "2026-12-25T10:00:00Z"


def proc(pid, argv, cwd=None, ppid=1, uid=UID, **fields):
    found = os.stat(cwd) if cwd and os.path.isdir(cwd) else None
    fields.setdefault("dev", found.st_dev if found else None)
    fields.setdefault("ino", found.st_ino if found else None)
    fields.setdefault("exe", argv[0])
    fields.setdefault("started", STARTED)
    return Proc(pid, ppid, uid, fields.pop("euid", uid), argv=argv, cwd=cwd, **fields)


class FakeReader:
    source = "lsof"

    def __init__(self, procs=()):
        self.procs = {p.pid: p for p in procs}
        self.later = {}      # pid -> what `one` answers instead

    def add(self, *procs):
        self.procs.update({p.pid: p for p in procs})

    def table(self, deadline):
        return dict(self.procs)

    def one(self, pid, deadline):
        return self.later[pid] if pid in self.later else self.procs.get(pid)

    def ports(self, pids, deadline):
        return {pid: [] for pid in pids}


@unittest.skipUnless(shutil.which("git") and hasattr(os, "getuid"), "needs git and a POSIX platform")
class ProcessCase(StoreTestCase):
    def setUp(self):
        super().setUp()
        self.install_version("3.0.0", activate=True)
        self.root = self.bound("one/app")
        self.worktree = self.add_worktree(self.root, "live")
        self.location = self.root / ".worktrees"
        self.gone = str(self.location / "gone" / "web")
        self.reader = FakeReader()
        self.in_use = {}
        self.killed = []
        self.on_kill = lambda pid: self.reader.procs.pop(pid, None)

        def kill(pid, sig):
            if sig == 0:
                if pid not in self.reader.procs:
                    raise ProcessLookupError()
                return
            self.killed.append((pid, sig))
            self.on_kill(pid)

        for patcher in (
            unittest.mock.patch.object(local_process, "_reader", lambda: self.reader),
            unittest.mock.patch.object(local_process, "_evidence", lambda root, paths, deadline: self.in_use),
            unittest.mock.patch.object(local_process, "_caller_pid", lambda: ME),
            unittest.mock.patch.object(local_process, "STOP_WAIT", 0.2),
            unittest.mock.patch.object(os, "kill", kill),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

    def bound(self, rel):
        root = make_git_project(self.tmp / rel, name=Path(rel).name)
        code, out, err = self.run_cli("bind", str(root), "--json")
        self.assertEqual(code, 0, err + out)
        return Path(os.path.realpath(str(root)))

    def add_worktree(self, root, name):
        target = root / ".worktrees" / name
        subprocess.run(["git", "-C", str(root), "worktree", "add", "-q", "-b", "wt-" + name, str(target)], check=True,
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        return Path(os.path.realpath(str(target)))

    def devteam(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        code = cli.main(list(argv) + ["--json"], stdout=out, stderr=err)
        return code, json.loads(out.getvalue())

    def listed(self, *flags, root=None):
        code, body = self.devteam("process", "list", "--path", str(root or self.root), *flags)
        self.assertEqual(code, 0, body)
        return body

    def pids(self, body):
        return {p["pid"]: p["scope"] for p in body["processes"]}

    def stop(self, *processes, flags=()):
        argv = ["process", "stop", "--path", str(self.root), *flags]
        for value in processes:
            argv += ["--process", value]
        return self.devteam(*argv)

    def selector(self, body, pid):
        return next("{}:{}".format(p["pid"], p["id"]) for p in body["processes"] if p["pid"] == pid)


class AttributionTest(ProcessCase):
    def test_a_server_whose_folder_was_deleted_is_an_orphan(self):  # T12
        self.reader.add(proc(10, ["node", "vite"], self.gone))
        body = self.listed()
        (item,) = body["processes"]
        self.assertEqual((item["pid"], item["scope"], item["root"], item["cwd"]),
                         (10, "orphan", str(self.location / "gone"), self.gone))
        self.assertEqual((item["name"], item["started_at"], item["ports"]), ("node", STARTED, []))
        self.assertRegex(item["id"], r"\A[0-9a-f]{64}\Z")

    def test_a_recreated_folder_is_uncertain_and_not_listed(self):  # T13
        folder = self.location / "gone"
        folder.mkdir(parents=True)
        self.reader.add(proc(10, ["node"], str(folder), ino=1), proc(11, ["node"], str(folder), deleted=True))
        body = self.listed()
        self.assertEqual(body["processes"], [])
        self.assertEqual(body["unchecked"]["uncertain"], 2)

    def test_a_deleted_folder_outside_the_location_or_inside_a_live_worktree_is_no_orphan(self):
        self.reader.add(proc(10, ["node"], str(self.tmp / "elsewhere" / "x")),
                        proc(11, ["node"], str(self.worktree / "removed")))
        self.assertEqual(self.listed()["processes"], [])

    def test_an_unreadable_folder_is_counted(self):
        self.reader.add(proc(10, ["node"]))
        self.assertEqual(self.listed()["unchecked"]["unreadable"], 1)

    def test_each_flag_adds_its_scope(self):
        sub = self.root / "web"
        sub.mkdir()
        self.reader.add(proc(10, ["node"], self.gone), proc(11, ["node"], str(self.worktree)),
                        proc(12, ["node"], str(sub)))
        self.assertEqual(self.pids(self.listed()), {10: "orphan"})
        self.assertEqual(self.pids(self.listed("--current")), {10: "orphan", 12: "checkout"})
        body = self.listed("--worktree", str(self.worktree), "--current")
        self.assertEqual(self.pids(body), {10: "orphan", 11: "worktree", 12: "checkout"})
        self.assertEqual(body["worktrees"], [{"path": str(self.worktree), "reason": None, "detail": None}])

    def test_all_lists_the_orphans_of_every_bound_project(self):
        other = self.bound("two/other")
        (other / ".worktrees").mkdir()
        self.reader.add(proc(10, ["node"], str(other / ".worktrees" / "old")))
        (self.location / "keep").mkdir()
        self.assertEqual(self.listed()["processes"], [])
        self.assertEqual(self.pids(self.listed("--all")), {10: "orphan"})

    def test_a_worktree_in_use_or_not_one_lists_nothing_and_says_why(self):
        self.reader.add(proc(11, ["node"], str(self.worktree)))
        self.in_use = {str(self.worktree): ("session_active", "claude")}
        body = self.listed("--worktree", str(self.worktree), "--worktree", str(self.root))
        self.assertEqual(body["processes"], [])
        self.assertEqual([(w["reason"], w["detail"]) for w in body["worktrees"]],
                         [("session_active", "claude"), ("not_a_worktree", None)])

    def test_more_than_the_cap_is_truncated(self):
        self.reader.add(*[proc(pid, ["node"], self.gone) for pid in range(10, 13)])
        with unittest.mock.patch.object(local_process, "MAX_PROCESSES", 2):
            body = self.listed()
        self.assertEqual((len(body["processes"]), body["truncated"]), (2, True))


class NeverOfferedTest(ProcessCase):
    def offered(self, *procs):
        self.reader = FakeReader(procs)
        return set(self.pids(self.listed("--worktree", str(self.worktree))))

    def test_shells_agents_editors_and_tools_by_name_or_script(self):  # T14
        where = str(self.worktree)
        commands = [["zsh"], ["-bash"], ["claude"], ["codex"], ["opencode"], ["nvim"], ["tmux"], ["ssh", "host"],
                    ["git", "log"], ["gh"], ["docker", "compose", "up"], ["devteam"],
                    ["node", "/x/node_modules/@anthropic-ai/claude-code/cli.js"], ["python3", "-m", "devteam"],
                    ["node", "/home/u/.vscode-server/bin/abc/out/server.js"], ["bash", "serve.sh"]]
        self.assertEqual(self.offered(*[proc(10 + i, argv, where) for i, argv in enumerate(commands)]), set())

    def test_a_child_of_an_editor_with_no_shell_between_is_left_alone(self):  # T14
        where = str(self.worktree)
        found = self.offered(proc(20, ["nvim"], where), proc(21, ["node", "tsserver.js"], where, ppid=20),
                             proc(22, ["node", "child.js"], where, ppid=21), proc(23, ["zsh"], where, ppid=20),
                             proc(24, ["node", "vite"], where, ppid=23))
        self.assertEqual(found, {24})

    def test_system_executables_services_other_users_and_pid_one(self):
        where = str(self.worktree)
        found = self.offered(
            proc(1, ["node"], where), proc(10, ["/usr/sbin/d"], where), proc(11, ["/System/x/d"], where),
            proc(12, ["/Applications/Foo.app/Contents/MacOS/Foo"], where), proc(13, ["node"], where, service=True),
            proc(14, ["node"], where, uid=UID + 1), proc(15, ["node"], where, euid=0),
            proc(16, ["node"], where, zombie=True))
        self.assertEqual(found, set())

    def test_a_macos_framework_python_is_offered_and_a_gui_app_is_not(self):
        where = str(self.worktree)
        tail = "/Versions/3.14/Resources/Python.app/Contents/MacOS/Python"
        interpreters = [
            "/opt/homebrew/Cellar/python@3.14/3.14.0/Frameworks/Python.framework" + tail,
            "/Library/Frameworks/Python.framework" + tail,
            "/Library/Developer/CommandLineTools/Library/Frameworks/Python3.framework" + tail,
        ]
        apps = [
            "/Applications/Foo.app/Contents/MacOS/Python",
            "/Applications/Foo.app/Contents/Resources/Python.app/Contents/MacOS/Python",
            "/Applications/Foo.app/Contents/Frameworks/Python.framework" + tail,
            "/System/Library/Frameworks/Python.framework" + tail,
            "/x/Python.framework/Versions/3.14/Resources/Other.app/Contents/MacOS/Python",
        ]
        found = self.offered(*[proc(10 + i, [exe, "-m", "http.server"], where)
                               for i, exe in enumerate(interpreters + apps)])
        self.assertEqual(found, {10, 11, 12})

    def test_the_callers_ancestors_and_its_agents_descendants(self):
        where = str(self.worktree)
        found = self.offered(
            proc(400, ["claude"], where), proc(450, ["zsh"], where, ppid=400),
            proc(ME, ["python3", "cli"], where, ppid=450), proc(460, ["zsh"], where, ppid=400),
            proc(461, ["node", "vite"], where, ppid=460), proc(470, ["node", "other"], where))
        self.assertEqual(found, {470})


class RedactionTest(ProcessCase):
    def test_a_password_is_redacted_in_every_output(self):  # T17
        self.reader.add(proc(10, ["node", "serve", "--password", "abc", "--token=tok12345",
                                  "postgres://u:hunter2@db/x", "API_KEY=zzz"], self.gone))
        body = self.listed()
        text = json.dumps(body) + local_process.cmd_list(
            cli.build_parser().parse_args(["process", "list", "--path", str(self.root)]), None)[1]
        for secret in ("abc ", "tok12345", "hunter2", "zzz"):
            self.assertNotIn(secret, text)
        self.assertIn("--password [redacted]", body["processes"][0]["command"])

    def test_the_command_is_cut(self):
        self.reader.add(proc(10, ["node"] + ["word"] * 200, self.gone))
        self.assertEqual(len(self.listed()["processes"][0]["command"]), local_process.COMMAND_LIMIT)


class StopTest(ProcessCase):
    def test_parents_are_signalled_first_with_sigterm_only(self):  # T12
        self.reader.add(proc(30, ["node"], self.gone, ppid=31), proc(31, ["node"], self.gone))
        body = self.listed()
        code, result = self.stop(self.selector(body, 30), self.selector(body, 31))
        self.assertEqual(code, 0)
        self.assertEqual(self.killed, [(31, signal.SIGTERM), (30, signal.SIGTERM)])
        self.assertEqual(result["counts"], {"done": 2, "skipped": 0, "failed": 0})
        self.assertEqual(result["results"][0], {"pid": 30, "status": "done", "reason": None})

    def test_a_reused_pid_gets_no_signal(self):  # T15
        self.reader.add(proc(10, ["node"], self.gone), proc(11, ["node"], self.gone))
        body = self.listed()
        first, second = self.selector(body, 10), self.selector(body, 11)
        self.reader.add(proc(10, ["node", "other"], self.gone))          # changed before the second listing
        self.reader.later[11] = proc(11, ["node"], self.gone, started="2026-12-25T11:00:00Z")   # right before the signal
        _code, result = self.stop(first, second)
        self.assertEqual(self.killed, [])
        self.assertEqual([r["reason"] for r in result["results"]], ["identity_changed"] * 2)

    def test_not_listed_in_use_and_already_exited(self):
        self.reader.add(proc(11, ["node"], str(self.worktree)), proc(12, ["node"], self.gone))
        body = self.listed("--worktree", str(self.worktree))
        busy, leaving = self.selector(body, 11), self.selector(body, 12)
        self.in_use = {str(self.worktree): ("autopilot_run_active", "r1")}
        self.reader.later[12] = None
        del_after_listing = self.reader.table

        def table(deadline):
            rows = del_after_listing(deadline)
            self.reader.procs.pop(12, None)
            return rows

        self.reader.table = table
        _code, result = self.stop(busy, leaving, "99:" + "a" * 64, flags=("--worktree", str(self.worktree)))
        self.assertEqual([(r["status"], r["reason"]) for r in result["results"]],
                         [("skipped", "in_use"), ("done", "already_exited"), ("skipped", "not_in_preview")])
        self.assertEqual(self.killed, [])

    def test_a_process_that_stays_is_failed_and_never_killed(self):  # T16
        self.reader.add(proc(10, ["node"], self.gone))
        self.on_kill = lambda pid: None
        code, result = self.stop(self.selector(self.listed(), 10))
        self.assertEqual(code, 0)
        self.assertEqual(result["results"][0], {"pid": 10, "status": "failed", "reason": "still_running"})
        self.assertEqual(self.killed, [(10, signal.SIGTERM)])

    def test_a_refused_signal_is_reported(self):
        self.reader.add(proc(10, ["node"], self.gone))
        selected = self.selector(self.listed(), 10)

        def refuse(pid):
            raise PermissionError()

        self.on_kill = refuse
        _code, result = self.stop(selected)
        self.assertEqual(result["results"][0]["reason"], "permission_denied")

    def test_refusals(self):
        for argv, reason in (
            (["process", "stop", "--path", str(self.root)], "nothing_selected"),
            (["process", "stop", "--path", str(self.root), "--process", "12"], "invalid_process"),
            (["--json", "process", "stop", "--process", "1:" + "a" * 64], "non_canonical"),
        ):
            with self.subTest(reason=reason):
                code, body = self.devteam(*argv)
                self.assertEqual((code, body["details"]["reason"]), (2, reason))
        self.assertEqual(self.killed, [])

    def test_unavailable_lists_with_exit_0_and_stops_with_exit_3(self):  # T18
        def unavailable():
            raise local_process.Unavailable("unsupported_platform")

        with unittest.mock.patch.object(local_process, "_reader", unavailable):
            body = self.listed()
            self.assertEqual((body["available"], body["reason"], body["processes"]),
                             (False, "unsupported_platform", []))
            code, refused = self.stop("10:" + "a" * 64)
            self.assertIsNone(local_process.hosts_in([str(self.worktree)]))
        self.assertEqual((code, refused["details"]["reason"]), (3, "unsupported_platform"))


class JsonContractTest(ProcessCase):
    def test_list_and_stop_keys(self):
        self.reader.add(proc(10, ["node"], self.gone))
        body = self.listed()
        self.assertEqual(set(body), {"ok", "available", "reason", "platform", "source", "processes", "worktrees",
                                     "skipped", "unchecked", "truncated"})
        self.assertEqual(set(body["processes"][0]), {"pid", "ppid", "id", "scope", "project_id", "root", "cwd",
                                                     "name", "command", "started_at", "ports"})
        self.assertEqual(set(body["unchecked"]), {"unreadable", "uncertain"})
        _code, result = self.stop(self.selector(body, 10))
        self.assertEqual(set(result), {"ok", "results", "counts"})

    def test_classification(self):
        self.assertEqual(compat.classify(("process", "list")), "read-only")
        self.assertEqual(compat.classify(("process", "stop")), "store-neutral")
        self.assertIn(("process", "list"), compat.NEEDS_MACHINE_LAYOUT)
        self.assertIn(("process", "stop"), compat.NEEDS_MACHINE_LAYOUT)

    def test_docker_volume_flags_parse(self):
        parse = cli.build_parser().parse_args
        self.assertTrue(parse(["docker", "status", "--volumes"]).volumes)
        down = parse(["docker", "down", "--project", "a", "--volumes", "--expect", "d"])
        self.assertEqual((down.volumes, down.expect), (True, "d"))
        plain = parse(["docker", "down", "--project", "a"])
        self.assertEqual((plain.volumes, plain.expect), (False, None))


class UnsafeNameTest(ProcessCase):
    def test_a_hostile_folder_is_never_offered(self):
        for name in ("a'b", 'a"b', "a`id`", "$(id)", "a\nb"):
            with self.subTest(name=name):
                self.reader = FakeReader([proc(10, ["node"], str(self.location / name / "web"))])
                body = self.listed()
                self.assertEqual(body["processes"], [])
                self.assertEqual([(s["pid"], s["reason"]) for s in body["skipped"]], [(10, "unsafe_name")])

    def test_a_hostile_worktree_argument_lists_nothing(self):
        wt = self.add_worktree(self.root, "$(id)")
        self.reader.add(proc(10, ["node"], str(wt)))
        body = self.listed("--worktree", str(wt))
        self.assertEqual((body["processes"], body["worktrees"][0]["reason"]), ([], "unsafe_name"))


class FailClosedTest(ProcessCase):
    def test_an_agent_with_an_unreadable_folder_means_not_checked(self):
        self.reader.add(proc(10, ["claude"], None))
        self.assertIsNone(local_process.hosts_in([str(self.worktree)]))
        self.reader.add(proc(11, ["nvim"], str(self.worktree)))
        found = local_process.hosts_in([str(self.worktree)])
        self.assertEqual((dict(found), found.complete), ({str(self.worktree): ["editor"]}, False))

    def test_a_failed_reread_after_the_signal_is_not_done(self):
        self.reader.add(proc(10, ["node"], self.gone))
        selected = self.selector(self.listed(), 10)
        self.on_kill = lambda pid: self.reader.later.update({pid: None})
        _code, result = self.stop(selected)
        self.assertEqual(result["results"][0]["reason"], "still_running")

    def test_a_failed_ps_read_is_unavailable_and_a_row_without_executable_is_left_out(self):
        row = "  {}  1  501  501 S    Fri Dec 25 10:00:00 2026\n"
        answers = {"pid=,ppid=,ruid=,uid=,stat=,lstart=": (0, row.format(42) + row.format(43)),
                   "pid=,comm=": (0, "  42 node\n"), "pid=,command=": (0, "  42 node x\n  43 node y\n")}

        def output(argv, deadline, locale="C"):
            return answers[argv[-1]] if "-o" in argv else (0, "")

        with unittest.mock.patch.object(local_process, "_tool", lambda name, fallback: name), \
                unittest.mock.patch.object(local_process, "_output", output), \
                unittest.mock.patch.object(os, "getuid", lambda: 501, create=True):
            self.assertEqual(list(local_process.MacReader().table(None)), [42])
            for column in ("pid=,comm=", "pid=,command="):
                kept, answers[column] = answers[column], (1, "")
                with self.subTest(column=column), self.assertRaises(local_process.Unavailable):
                    local_process.MacReader().table(None)
                answers[column] = kept

    def test_secret_flags_with_arguments_apart_or_joined(self):
        argv = ["x", "--requirepass", "-abc1", "--auth", "u:pw2", "--private-key", "k3", "--credential", "c4",
                "--credentials=c5 more6", "--password", "two words7", "--port", "80"]
        for command in ("\0".join(argv), " ".join(argv)):
            with self.subTest(command=command):
                text = local_process.redact_command(Proc(1, argv=argv, command=command))
                for secret in ("abc1", "pw2", "k3", "c4", "c5", "more6", "two", "words7"):
                    self.assertNotIn(secret, text)
                self.assertIn("--port 80", text)

    def test_a_passphrase_is_a_password(self):
        for argv in (["gpg", "--passphrase", "-s3cr", "--port", "80"], ["gpg", "--key-passphrase=s3cr", "--port", "80"]):
            for command in ("\0".join(argv), " ".join(argv)):
                with self.subTest(command=command):
                    text = local_process.redact_command(Proc(1, argv=argv, command=command))
                    self.assertNotIn("s3cr", text)
                    self.assertIn("--port 80", text)

    def test_dash_i_takes_no_value_for_python_only(self):
        self.assertEqual(local_process._script(["python3", "-I", "devteam/cli.py"]), "devteam/cli.py")
        self.assertEqual(local_process._script(["ruby", "-I", "lib", "app.rb"]), "app.rb")


class HostsInTest(ProcessCase):
    def test_agents_and_editors_in_a_path_or_below_it(self):
        below = self.worktree / "src"
        below.mkdir()
        self.reader.add(proc(10, ["claude"], str(below)), proc(11, ["nvim"], str(self.worktree)),
                        proc(12, ["node"], str(self.worktree)), proc(13, ["claude"], str(self.root)))
        self.assertEqual(local_process.hosts_in([str(self.worktree), str(self.location / "none")]),
                         {str(self.worktree): ["agent", "editor"]})


class ReaderTest(StoreTestCase):
    def test_lsof_fields_and_escaped_names(self):
        text = "p42\nfcwd\nD0x1000010\ni99\nn/tmp/caf\\xc3\\xa9\np43\nfcwd\nn/a b\n"
        self.assertEqual(local_process.parse_lsof(text), {
            42: {"cwd": "/tmp/café", "dev": 0x1000010, "ino": 99}, 43: {"cwd": "/a b"}})

    def test_macos_joins_ps_and_lsof(self):
        answers = {"pid=,ppid=,ruid=,uid=,stat=,lstart=": "  42  1  501  501 S    Fri Dec 25 10:00:00 2026\n",
                   "pid=,comm=": "  42 /opt/my tools/node\n",
                   "pid=,command=": "  42 /opt/my tools/node vite --port 1\n"}

        def output(argv, deadline, locale="C"):
            if "-o" in argv:
                return 0, answers[argv[-1]]
            return 0, "p42\nfcwd\nD0x1\ni2\nn/w\n"

        with unittest.mock.patch.object(local_process, "_tool", lambda name, fallback: name), \
                unittest.mock.patch.object(local_process, "_output", output), \
                unittest.mock.patch.object(os, "getuid", lambda: 501, create=True):
            (found,) = local_process.MacReader().table(None).values()
        self.assertEqual((found.ppid, found.cwd, found.exe, found.argv[1:]),
                         (1, "/w", "/opt/my tools/node", ["vite", "--port", "1"]))
        self.assertRegex(found.started, r"\A2026-12-2\dT\d\d:00:00Z\Z")

    @unittest.skipUnless(hasattr(os, "sysconf") and hasattr(os, "symlink") and os.name == "posix", "POSIX links")
    def test_linux_reads_proc_and_the_deleted_mark(self):
        root = self.tmp / "proc"
        base = root / "42"
        (base / "ns").mkdir(parents=True)
        (root / "self").mkdir()
        os.symlink("/", str(root / "self" / "cwd"))
        (root / "stat").write_text("cpu 0\nbtime 1000\n")
        (base / "status").write_text("Name:\tx\nUid:\t501\t502\t502\t502\n")
        (base / "stat").write_text("42 (a) b) S 7 " + "0 " * 17 + "200 0\n")
        (base / "cmdline").write_text("node\0vite\0")
        (base / "cgroup").write_text("0::/user.slice\n")
        os.symlink(str(self.tmp / "was") + " (deleted)", str(base / "cwd"))
        os.symlink("/usr/bin/node", str(base / "exe"))
        with unittest.mock.patch.object(local_process, "PROC", str(root)):
            found = local_process.LinuxReader().table(None)[42]
        self.assertEqual((found.ppid, found.ruid, found.euid, found.ticks), (7, 501, 502, 200))
        self.assertEqual((found.cwd, found.deleted, found.argv), (str(self.tmp / "was"), True, ["node", "vite"]))
        self.assertFalse(found.service)
        (base / "cgroup").write_text("0::/system.slice/x.service\n")
        with unittest.mock.patch.object(local_process, "PROC", str(root)):
            self.assertTrue(local_process.LinuxReader().table(None)[42].service)


def cgroup_of(pid):
    try:
        return local_process._read_text("{}/{}/cgroup".format(local_process.PROC, pid))
    except OSError:
        return None


@unittest.skipUnless(
    (sys.platform.startswith("linux") or (sys.platform == "darwin" and shutil.which("lsof"))) and UID != 0
    and shutil.which("git") and shutil.which("sleep"), "needs a real Linux or macOS process table")
class RealProcessTest(StoreTestCase):
    """Signals only the processes this class spawned: each test selects its own child's PID."""

    def setUp(self):
        super().setUp()
        self.install_version("3.0.0", activate=True)
        self.root = make_git_project(self.tmp / "app", name="app")
        code, out, err = self.run_cli("bind", str(self.root), "--json")
        self.assertEqual(code, 0, err + out)
        # No ancestors, so an agent running this suite does not hide the processes spawned here.
        patcher = unittest.mock.patch.object(local_process, "_caller_pid", lambda: 0)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.sessions = set()   # one per spawned shell; everything it starts stays in it
        self.ignore_the_suites_own_service()

    def ignore_the_suites_own_service(self):
        """A CI runner may run under a system service, which every process spawned here inherits.

        For those processes only, sharing that cgroup does not make them a service. Another mount
        namespace still does.
        """
        real, sessions = local_process.LinuxReader.one, self.sessions

        def one(reader, pid, deadline):
            found = real(reader, pid, deadline)
            if found is None or not found.service:
                return found
            try:
                spawned = os.getsid(pid) in sessions
            except OSError:
                return found
            if spawned and cgroup_of(pid) == cgroup_of("self"):
                namespace = reader._link("{}/ns/mnt".format(pid))
                found.service = bool(reader.namespace and namespace and namespace != reader.namespace)
            return found

        patcher = unittest.mock.patch.object(local_process.LinuxReader, "one", one)
        patcher.start()
        self.addCleanup(patcher.stop)

    def orphan(self, before="", program="sleep 60"):
        """A process in a deleted worktree folder, started by a shell so it is not this process's child."""
        folder = self.root / ".worktrees" / "old"
        folder.mkdir(parents=True)
        shell = subprocess.Popen(["/bin/sh", "-c", before + program + " & echo $!; wait", sys.executable], cwd=str(folder),
                                 stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, start_new_session=True)
        self.sessions.add(shell.pid)
        pid = int(shell.stdout.readline())

        def clean():
            if shell.poll() is None:
                os.killpg(shell.pid, signal.SIGKILL)   # the group this test created
            shell.wait()
            shell.stdout.close()

        self.addCleanup(clean)
        shutil.rmtree(str(folder))
        return pid

    def devteam(self, *argv):
        out = io.StringIO()
        code = cli.main(list(argv) + ["--json"], stdout=out, stderr=io.StringIO())
        return code, json.loads(out.getvalue())

    def find(self, pid, name="sleep"):
        for _attempt in range(50):    # the shell's child needs a moment to become the program
            code, body = self.devteam("process", "list", "--path", str(self.root))
            self.assertEqual(code, 0, body)
            item = next((p for p in body["processes"]
                         if p["pid"] == pid and p["name"].lower().startswith(name)), None)
            if item:
                return item
            time.sleep(0.1)
        self.fail("the orphan was not listed: {}\n{}".format(body, self.evidence(pid)))

    def evidence(self, pid):
        """What the reader says about our own child: the facts that decide why it was left out."""
        reader = local_process._reader()
        found = reader.one(pid, None)
        if found is None:
            said = "not readable"
        else:
            said = {name: getattr(found, name) for name in ("service", "cwd", "deleted", "exe", "ruid", "euid",
                                                            "zombie", "ppid")}
        text = "pid {}: {}".format(pid, said)
        if reader.source == "proc":
            text += "\ncgroup: {!r}\nsuite cgroup: {!r}".format(cgroup_of(pid), cgroup_of("self"))
        return text

    def stop(self, item):
        return self.devteam("process", "stop", "--path", str(self.root),
                            "--process", "{}:{}".format(item["pid"], item["id"]))[1]

    def test_an_orphan_is_listed_and_stopped(self):
        item = self.find(self.orphan())
        self.assertEqual(item["scope"], "orphan")
        self.assertEqual(self.stop(item)["results"][0]["status"], "done")

    # An interpreter inside another app (Xcode's python3) is one the rules leave alone.
    @unittest.skipIf(".app/Contents/" in os.path.realpath(sys.base_prefix), "this interpreter is part of a .app")
    def test_this_interpreter_is_listed_as_an_orphan(self):
        """Whatever runs this suite, a framework Python on macOS included, is a dev server's interpreter."""
        # -I: a relative PYTHONPATH cannot be resolved from a deleted folder, and the interpreter would not start.
        pid = self.orphan(program='"$0" -I -c "import time; time.sleep(60)"')
        item = self.find(pid, "python")
        self.assertEqual(self.stop(item)["results"][0]["status"], "done")

    def test_a_process_ignoring_sigterm_stays(self):  # T16
        pid = self.orphan("trap '' TERM; ")
        item = self.find(pid)
        with unittest.mock.patch.object(local_process, "STOP_WAIT", 0.5):
            result = self.stop(item)
        self.assertEqual(result["results"][0]["reason"], "still_running")
        os.kill(pid, 0)   # still there: no SIGKILL was sent


if __name__ == "__main__":
    unittest.main()
