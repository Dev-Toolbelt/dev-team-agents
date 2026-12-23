"""A watched stdin must not reach child processes.

On Windows a child that inherits a pipe with a pending synchronous read can block at startup, so
every watcher that runs beside subprocesses calls `console.detach_stdin`: the pipe moves to a private
descriptor and `os.devnull` takes fd 0. The subprocess cases use a real pipe and children started
without ``stdin=``. On POSIX they fail without the move because a child reads the pipe; on Windows
they are expected to time out.
"""

import ctypes
import io
import os
import stat
import subprocess
import sys
import textwrap
import time
import unittest
from pathlib import Path
from unittest import mock

from devteam_support import REPO_ROOT, StoreTestCase

from devteam import console, project
from devteam.errors import EnvError

TIMEOUT = 30
LIB = str(REPO_ROOT / "scripts" / "lib")

#: Prints what a child started without ``stdin=`` sees on fd 0.
CHILD = "import os, stat, sys; print(stat.S_ISFIFO(os.fstat(0).st_mode), repr(sys.stdin.read()), flush=True)"

PREAMBLE = textwrap.dedent("""
    import subprocess, sys, time
    sys.path.insert(0, sys.argv[1])

    def children():
        time.sleep(0.5)  # let the watcher block in its read
        # No stdin= anywhere. The first child takes subprocess's no-redirect path, the others redirect stdout.
        subprocess.run([sys.executable, "-c", {child!r}], timeout={timeout}, check=True)
        out = subprocess.run([sys.executable, "-c", {child!r}], stdout=subprocess.PIPE, timeout={timeout}, check=True)
        print(out.stdout.decode().strip())
        subprocess.run(["git", "--version"], stdout=subprocess.PIPE, timeout={timeout}, check=True)
        print("ready", flush=True)
""").format(child=CHILD, timeout=TIMEOUT)

RUN_PARENT = PREAMBLE + textwrap.dedent("""
    from devteam import workflow

    stop = workflow.StopFlag()
    workflow.start_stdin_watch(stop)
    children()
    while not stop():
        time.sleep(0.01)
    print(stop.stop_cause, stop.reason)
""")

STREAM_PARENT = PREAMBLE + textwrap.dedent("""
    import importlib

    def emit(event):
        if event["event"] == "ready":
            children()
        elif event["event"] == "end":
            print(event["reason"])

    importlib.import_module("devteam." + sys.argv[2]).watch(emit, interval=0.05)
""")


class ParentCase:
    def run_parent(self, script, text, *args):
        parent = subprocess.Popen(
            [sys.executable, "-c", script, LIB] + list(args),
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True)
        self.addCleanup(parent.stderr.close)
        self.addCleanup(parent.stdout.close)
        self.addCleanup(parent.wait)
        self.addCleanup(parent.kill)
        lines = []
        for line in iter(parent.stdout.readline, ""):
            if line.strip() == "ready":
                break
            lines.append(line.strip())
        else:
            self.fail(parent.stderr.read())
        out, err = parent.communicate(text, timeout=TIMEOUT)
        self.assertEqual(parent.returncode, 0, err)
        return lines, out.strip()


class WatchedRunStdinTest(ParentCase, unittest.TestCase):
    def test_children_get_an_empty_stdin_and_a_stop_line_still_stops(self):
        children, last = self.run_parent(RUN_PARENT, "cancel\n")
        self.assertEqual(children, ["False ''", "False ''"])
        self.assertEqual(last, "cancel stdin-closed")

    def test_closing_stdin_still_stops(self):
        _, last = self.run_parent(RUN_PARENT, "")
        self.assertEqual(last, "None stdin-closed")


class WatchedStreamStdinTest(ParentCase, StoreTestCase):
    """``devteam tasks watch`` and ``devteam notifications watch``."""

    def test_children_get_an_empty_stdin_and_closing_stdin_still_ends_the_stream(self):
        for module in ("tasks", "notifications"):
            with self.subTest(module=module):
                children, last = self.run_parent(STREAM_PARENT, "", module)
                self.assertEqual(children, ["False ''", "False ''"])
                self.assertEqual(last, "stdin-closed")


class DetachStdinTest(unittest.TestCase):
    def setUp(self):
        read_end, self.write_end = os.pipe()
        self.piped = os.fdopen(read_end, "r", encoding="utf-8")
        self.addCleanup(self.piped.close)
        self.addCleanup(self.close_writer)

    def close_writer(self):
        if self.write_end is not None:
            os.close(self.write_end)
            self.write_end = None

    def test_the_pipe_moves_to_a_private_non_inheritable_descriptor(self):
        with mock.patch.object(sys, "stdin", self.piped):
            stream = console.detach_stdin()
        self.addCleanup(stream.close)
        self.assertFalse(os.get_inheritable(stream.fileno()))
        self.assertEqual(stream.encoding, "utf-8")
        self.assertFalse(stat.S_ISFIFO(os.fstat(self.piped.fileno()).st_mode))
        os.write(self.write_end, b"cancel\n")
        self.close_writer()
        self.assertEqual(stream.read(), "cancel\n")

    def test_stdin_is_kept_when_it_cannot_be_moved(self):
        with mock.patch.object(sys, "stdin", self.piped), mock.patch.object(os, "dup2", side_effect=OSError):
            self.assertIs(console.detach_stdin(), self.piped)
        self.assertTrue(stat.S_ISFIFO(os.fstat(self.piped.fileno()).st_mode))

    def point_handle(self, results):
        """Run the Windows-only handle call against a fake console API; return (handles set, stderr)."""
        set_std_handle = mock.Mock(side_effect=results)
        windll = mock.Mock()
        windll.kernel32.SetStdHandle = set_std_handle
        msvcrt = mock.Mock()
        msvcrt.get_osfhandle.return_value = 42
        err = io.StringIO()
        with mock.patch.object(ctypes, "windll", windll, create=True), \
                mock.patch.dict(sys.modules, {"msvcrt": msvcrt}), mock.patch.object(sys, "stderr", err):
            console._point_std_input_handle_at(0)
        return [call[0][1] for call in set_std_handle.call_args_list], err.getvalue()

    def test_the_std_handle_is_set_to_the_null_device(self):
        self.assertEqual(self.point_handle([1]), ([42], ""))

    def test_a_refused_std_handle_is_cleared_and_reported(self):
        handles, warning = self.point_handle([0, 1])
        self.assertEqual(handles, [42, None])
        self.assertIn("it was cleared", warning)
        self.assertIn("could not be cleared either", self.point_handle([0, 0])[1])


class ProjectRootGitTest(StoreTestCase):
    def test_a_hung_git_is_an_error_and_never_a_guessed_root(self):
        hung = subprocess.TimeoutExpired("git", project.GIT_ROOT_TIMEOUT_SECONDS)
        with mock.patch.object(project, "project_file", return_value=Path(os.devnull) / "missing"), \
                mock.patch.object(project.subprocess, "run", side_effect=hung) as run:
            with self.assertRaises(EnvError) as caught:
                project.resolve_root(str(REPO_ROOT))
        self.assertIn("git did not answer", caught.exception.message)
        self.assertTrue(caught.exception.hint)
        self.assertEqual(run.call_args[1]["stdin"], subprocess.DEVNULL)
        self.assertNotEqual(run.call_args[1]["stdout"], subprocess.PIPE)

    def test_no_temporary_file_is_an_error_and_never_a_guessed_root(self):
        with mock.patch.object(project, "project_file", return_value=Path(os.devnull) / "missing"), \
                mock.patch.object(project.tempfile, "TemporaryFile", side_effect=OSError("disk full")), \
                mock.patch.object(project.subprocess, "run") as run:
            with self.assertRaises(EnvError) as caught:
                project.resolve_root(str(REPO_ROOT))
        self.assertIn("disk full", caught.exception.message)
        run.assert_not_called()

    def test_a_git_that_cannot_start_leaves_the_start_folder_as_the_root(self):
        with mock.patch.object(project, "project_file", return_value=Path(os.devnull) / "missing"), \
                mock.patch.object(project.subprocess, "run", side_effect=FileNotFoundError("git")):
            self.assertEqual(project.resolve_root(str(REPO_ROOT)), REPO_ROOT.resolve())

    @unittest.skipIf(os.name == "nt", "the stand-in git is a shell script")
    def test_the_limit_holds_while_a_process_git_started_is_still_running(self):
        shims = self.tmp / "shims"
        shims.mkdir()
        git = shims / "git"
        git.write_text("#!/bin/sh\nsleep 20 &\nwait\n", encoding="utf-8")
        git.chmod(0o755)
        folder = self.tmp / "plain"
        folder.mkdir()
        path = str(shims) + os.pathsep + os.environ["PATH"]
        started = time.monotonic()
        with mock.patch.dict(os.environ, {"PATH": path}), \
                mock.patch.object(project, "GIT_ROOT_TIMEOUT_SECONDS", 1):
            with self.assertRaises(EnvError):
                project.resolve_root(str(folder))
        self.assertLess(time.monotonic() - started, 10)


if __name__ == "__main__":
    unittest.main()
