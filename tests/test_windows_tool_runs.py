"""Windows behaviour of an unattended tool run, checked on every OS through seams: Git Bash on the
session PATH, a reader that closes standard output early, and the opencode refusal."""

from __future__ import annotations

import errno
import io
import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from devteam_support import REPO_ROOT, StoreTestCase  # noqa: E402  (puts scripts/lib on sys.path)
from test_provider_binary import FakeDisk  # noqa: E402

from devteam import cli, headless, output, providers  # noqa: E402

SYSTEM32 = "C:\\Windows\\System32"
STORE_ALIAS = "C:\\Users\\dev\\AppData\\Local\\Microsoft\\WindowsApps"
GIT = "C:\\Program Files\\Git"
GIT_BIN = GIT + "\\bin"
GIT_CMD = GIT + "\\cmd"
MSYS = "C:\\msys64\\usr\\bin"
NPM = "C:\\npm"
TOOLS = "C:\\Tools"
RUN = "D:\\Projects\\site"


def disk_with(*paths):
    return FakeDisk({path: "" for path in paths})


def git_for_windows(*extra):
    return disk_with(SYSTEM32 + "\\bash.exe", GIT_BIN + "\\bash.exe", GIT_BIN + "\\git.exe",
                     GIT_CMD + "\\git.exe", *extra)


class GitBashOnPathTest(unittest.TestCase):
    def path_of(self, disk, *entries, platform="win32", program_files="C:\\Program Files"):
        env = {"Path": ";".join(entries), "OTHER": "1"}
        with mock.patch.dict("os.environ", {"ProgramFiles": program_files}):
            result = headless.with_git_bash(env, [RUN], platform, fs=disk)
        self.assertEqual(result["OTHER"], "1")
        return result["Path"].split(";")

    def test_a_wsl_launcher_or_store_alias_first_on_path_puts_git_bash_first(self):
        for stub in (SYSTEM32, STORE_ALIAS):
            with self.subTest(stub=stub):
                disk = git_for_windows(stub + "\\bash.exe")
                self.assertEqual(self.path_of(disk, stub, GIT_CMD), [GIT_BIN, stub, GIT_CMD])

    def test_a_real_bash_already_first_leaves_path_alone(self):
        disk = git_for_windows(MSYS + "\\bash.exe")
        self.assertEqual(self.path_of(disk, TOOLS, MSYS, SYSTEM32, GIT_CMD), [TOOLS, MSYS, SYSTEM32, GIT_CMD])

    def test_a_wsl_launcher_first_does_not_hide_a_bash_later_on_path(self):
        usr_bin = "E:\\Git\\usr\\bin"
        disk = disk_with(SYSTEM32 + "\\bash.exe", usr_bin + "\\bash.exe")
        self.assertEqual(self.path_of(disk, SYSTEM32, usr_bin), [usr_bin, SYSTEM32])

    def test_a_bash_in_a_repository_around_the_run_folder_is_not_accepted(self):
        for run, repo, hostile in (("D:\\outer\\vendor\\in", "D:\\outer", "D:\\outer\\bin"),
                                   ("C:\\repo\\app", "C:\\repo", "C:\\repo\\tools")):
            with self.subTest(run=run), mock.patch.object(
                    headless.shells, "_repositories_of",
                    side_effect=lambda folder, run=run, repo=repo: [repo] if folder == run else []):
                # The planted git must not veto the reorder either.
                disk = git_for_windows(hostile + "\\bash.exe", hostile + "\\git.exe")
                env = {"Path": ";".join([hostile, SYSTEM32, GIT_CMD])}
                with mock.patch.dict("os.environ", {"ProgramFiles": "C:\\Program Files"}):
                    result = headless.with_git_bash(env, [run], "win32", fs=disk)
                self.assertEqual(result["Path"].split(";"), [GIT_BIN, hostile, SYSTEM32, GIT_CMD])

    def test_without_git_bash_path_is_unchanged(self):
        self.assertEqual(self.path_of(disk_with(SYSTEM32 + "\\bash.exe"), SYSTEM32), [SYSTEM32])

    def test_a_bash_planted_inside_the_project_is_never_put_first(self):
        disk = disk_with(SYSTEM32 + "\\bash.exe", RUN + "\\bin\\bash.exe", RUN + "\\Git\\bin\\bash.exe")
        self.assertEqual(self.path_of(disk, RUN + "\\bin", SYSTEM32, program_files=RUN),
                         [RUN + "\\bin", SYSTEM32])

    def test_a_folder_that_would_shadow_another_git_node_or_python_is_left_alone(self):
        for program in ("git", "node", "python"):
            with self.subTest(program=program):
                disk = disk_with(SYSTEM32 + "\\bash.exe", GIT_BIN + "\\bash.exe",
                                 "{}\\{}.exe".format(GIT_BIN, program), "{}\\{}.exe".format(TOOLS, program))
                self.assertEqual(self.path_of(disk, SYSTEM32, TOOLS), [SYSTEM32, TOOLS])

    def test_posix_is_unchanged(self):
        for platform in ("linux", "darwin"):
            with self.subTest(platform=platform):
                self.assertEqual(self.path_of(git_for_windows(), SYSTEM32, platform=platform), [SYSTEM32])


class LaunchPathTest(unittest.TestCase):
    """What ``run_command`` really starts, for every provider the launch table knows."""

    def setUp(self):
        headless._SANDBOX_PASSED.clear()
        self.addCleanup(headless._SANDBOX_PASSED.clear)
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.cwd = folder.name

    def launch(self, provider, disk, path):
        """``(outcome, [(argv, PATH entries), ...])`` of every process a Windows run starts."""
        started = []
        real = headless._spawn_process

        def spawn(argv, cwd, env):
            started.append((list(argv), env["PATH"].split(";")))
            return real([sys.executable, "-c", "pass"], cwd, dict(os.environ))

        with mock.patch.object(headless.provider_binary, "_RealFs", disk), \
                mock.patch.object(headless, "child_env", lambda *a, **k: {"PATH": path, "SYSTEMROOT": "C:\\Windows"}), \
                mock.patch.object(headless.detect, "probe_detail", return_value=(True, "v", None)), \
                mock.patch.object(headless, "_spawn_process", spawn):
            outcome = headless.run_command(provider, "briefing", [], self.cwd, lambda event: None,
                                           lambda: False, platform="win32", timeout=30)
        return outcome, started

    def test_every_provider_launches_its_own_binary_with_git_bash_first_or_not_at_all(self):
        table = headless._load()
        launched = 0
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                self.assertIn(provider, table["providers"], "a provider without a launch case")
                entry = table["providers"][provider]
                if headless._static_block(provider, table, "win32"):
                    outcome, started = self.launch(provider, git_for_windows(), SYSTEM32)
                    self.assertEqual((outcome["status"], started), ("failed", []))
                    continue
                launched += 1
                binary = entry["argv"][0]
                # The same program name in the Git Bash folder: resolving after the reorder would take it.
                disk = git_for_windows("{}\\{}.exe".format(NPM, binary), "{}\\{}.exe".format(GIT_BIN, binary))
                path = ";".join([SYSTEM32, NPM, GIT_CMD])
                _, started = self.launch(provider, disk, path)
                checks = 1 if headless._on_platform(entry.get("sandbox_check"), "win32") else 0
                self.assertEqual(len(started), checks + 1, "the sandbox check, then the session")
                for argv, entries in started:
                    self.assertEqual(argv[0], "{}\\{}.exe".format(NPM, binary))
                    self.assertEqual(entries, [GIT_BIN, SYSTEM32, NPM, GIT_CMD])
        self.assertGreater(launched, 0)


class _Broken(io.StringIO):
    """A standard output whose writes and flushes fail with ``error``."""

    def __init__(self, error):
        super().__init__()
        self.error = error

    def write(self, text):
        raise self.error

    def flush(self):
        if self.error is not None:  # None once a test is done with it, so closing stays quiet
            raise self.error

    def fileno(self):
        return 1


class ClosedPipeTest(StoreTestCase):
    PIPE = os.stat_result((0o010000,) + (0,) * 9)
    FILE = os.stat_result((0o100000,) + (0,) * 9)

    def write(self, error, platform="win32", kind=PIPE):
        stream = _Broken(error)
        with mock.patch.object(output.sys, "platform", platform), \
                mock.patch.object(output.os, "fstat", lambda fd: kind):
            try:
                output.Emitter(as_json=True, stdout=stream).emit({})
            finally:
                stream.error = None

    def test_epipe_and_a_windows_einval_on_a_pipe_are_a_closed_pipe(self):
        for error, platform in ((BrokenPipeError(), "linux"), (OSError(errno.EPIPE, "x"), "win32"),
                                (OSError(errno.EINVAL, "x"), "win32")):
            with self.subTest(error=error, platform=platform), self.assertRaises(output.ClosedPipe):
                self.write(error, platform)

    def test_other_write_errors_still_surface(self):
        for error, platform, kind in ((OSError(errno.EINVAL, "x"), "win32", self.FILE),
                                      (OSError(errno.EINVAL, "x"), "linux", self.PIPE),
                                      (OSError(errno.ENOSPC, "full"), "win32", self.PIPE)):
            with self.subTest(error=error, platform=platform):
                with self.assertRaises(OSError) as caught:
                    self.write(error, platform, kind)
                self.assertNotIsInstance(caught.exception, output.ClosedPipe)

    def run_main(self, argv):
        stream, err = _Broken(BrokenPipeError()), io.StringIO()
        try:
            return cli.main(argv, stdout=stream, stderr=err), err.getvalue()
        finally:
            stream.error = None

    def test_main_exits_1_without_a_traceback_for_json_and_human_output(self):
        for argv in (["--json", "version"], ["version"], ["--json", "no-such-command"]):
            with self.subTest(argv=argv):
                code, err = self.run_main(argv)
                self.assertEqual(code, 1)
                self.assertNotIn("Traceback", err)

    def test_main_exits_1_when_a_stream_loses_its_reader(self):
        def watch(emit, interval=None):
            emit({"event": "heartbeat"})
            return "stdin-closed"

        for argv in (["notifications", "watch", "--json"], ["notifications", "watch"]):
            with self.subTest(argv=argv), mock.patch.object(cli.notifications, "watch", watch):
                self.assertEqual(self.run_main(argv), (1, ""))

    def test_a_real_process_whose_reader_is_gone_exits_1_and_says_nothing(self):
        read, write = os.pipe()
        os.close(read)
        code = "import sys; from devteam import cli; sys.exit(cli.main(['--json', 'version']))"
        try:
            done = subprocess.run(
                [sys.executable, "-c", code], stdout=write, stderr=subprocess.PIPE, timeout=120,
                env=dict(os.environ, PYTHONPATH=os.path.join(str(REPO_ROOT), "scripts", "lib")))
        finally:
            os.close(write)
        self.assertEqual((done.returncode, done.stderr.decode("utf-8", "replace")), (1, ""))


class OpencodeRefusalTest(unittest.TestCase):
    def test_the_refusal_is_plain_and_names_what_to_choose(self):
        why = headless.capability("opencode", platform="win32")["why"]
        self.assertIn("Choose Codex", why)
        for internal in ("argv", "parser", "`shell`", "--auto", "_why_shell"):
            self.assertNotIn(internal, why)

    def test_the_message_ends_in_one_period(self):
        outcome = headless.run_command("opencode", "briefing", [], str(REPO_ROOT), lambda event: None,
                                       lambda: False, platform="win32")
        self.assertEqual(outcome["status"], "failed")
        self.assertTrue(outcome["message"].endswith("."))
        self.assertNotIn("..", outcome["message"])


if __name__ == "__main__":
    unittest.main()
