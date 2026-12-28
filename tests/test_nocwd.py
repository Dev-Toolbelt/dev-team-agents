"""devteam.nocwd — on Windows our processes never search the current folder; the user's commands are unaffected."""

import importlib.util
import os
import runpy
import subprocess
import sys
import tempfile
import unittest
from argparse import Namespace
from pathlib import Path
from unittest import mock

from devteam_support import BASH, REPO_ROOT  # also puts scripts/lib on sys.path
from devteam import (cli, credentials_local, docker, git_read, headless, model_availability, nocwd, project_step,
                     provider_binary, providers, qa_auth, sprint_orchestration)
import render_provider

OURS = {nocwd.VARIABLE: "1", nocwd.MARKER: "1"}


def names(env):
    return {key.upper() for key in env} & {nocwd.VARIABLE.upper(), nocwd.MARKER}


class CleanEnvTest(unittest.TestCase):
    """The process environment without either variable, restored afterwards."""

    def setUp(self):
        patcher = mock.patch.dict(os.environ)
        patcher.start()
        self.addCleanup(patcher.stop)
        for key in (nocwd.VARIABLE, nocwd.MARKER, nocwd.VARIABLE.upper()):
            os.environ.pop(key, None)

    def windows(self, value=True):
        return mock.patch.object(nocwd, "is_windows", return_value=value)


class ProtectTest(CleanEnvTest):
    def test_windows_sets_it_and_posix_does_not(self):
        with self.windows(False):
            nocwd.protect()
        self.assertEqual(names(os.environ), set())
        with self.windows():
            nocwd.protect()
        self.assertEqual({key: os.environ.get(key) for key in OURS}, OURS)

    def test_the_users_own_setting_is_kept_for_their_commands(self):
        os.environ[nocwd.VARIABLE] = "theirs"
        with self.windows():
            nocwd.protect()
        self.assertEqual(os.environ[nocwd.VARIABLE], "theirs")
        # A copy of os.environ has upper-cased keys on Windows.
        kept = {key.upper(): value for key, value in nocwd.user_env().items()}
        self.assertEqual(kept[nocwd.VARIABLE.upper()], "theirs")

    def test_ours_is_taken_out_whatever_the_case_of_the_keys(self):
        env = {nocwd.VARIABLE.upper(): "1", nocwd.MARKER: "1", "Path": "x"}
        self.assertEqual(nocwd.user_env(env), {"Path": "x"})
        self.assertEqual(len(env), 3)

    def test_the_cli_entry_sets_it(self):
        entry = str(REPO_ROOT / "scripts" / "cli" / "devteam")
        for windows in (False, True):
            with self.subTest(windows=windows), self.windows(windows):
                runpy.run_path(entry, run_name="entry")
                self.assertEqual(nocwd.VARIABLE in os.environ, windows)

    def test_the_git_lookup_uses_the_same_helper(self):
        with self.windows(), mock.patch.object(provider_binary, "exe_search", return_value=(lambda n: iter(()), None)):
            git_read._which("git")
        self.assertIn(nocwd.MARKER, os.environ)

    def test_a_planted_git_or_gh_does_not_hide_the_real_one(self):
        real_search = provider_binary.exe_search
        msys = not sys.platform.startswith("win")  # off Windows the fixture's paths are POSIX ones
        with tempfile.TemporaryDirectory() as tmp:
            planted, project, real = (Path(os.path.realpath(tmp)) / name for name in ("cwd", "site", "tools"))
            for folder in (planted, project, real):
                folder.mkdir()
                for name in ("git.exe", "gh.exe"):
                    (folder / name).write_bytes(b"")
            os.environ["PATH"] = os.pathsep.join(str(folder) for folder in (planted, project, real))
            search = mock.patch.object(
                provider_binary, "exe_search",
                side_effect=lambda env, avoid=(): real_search(env, avoid, win=not msys, cwd=str(planted), home=tmp + "/h"))
            with self.windows(), search:
                for name in ("git", "gh"):
                    with self.subTest(name):
                        self.assertEqual(Path(git_read._which(name, (project,))), real / (name + ".exe"))

    def test_the_render_engine_sets_it_before_anything_else(self):
        with mock.patch.object(nocwd, "protect") as protect, mock.patch.object(sys, "argv", ["render"]), \
                mock.patch.object(sys, "stderr"), self.assertRaises(SystemExit):
            render_provider.main()
        protect.assert_called_once_with()


@unittest.skipUnless(BASH, "needs bash")
class PythonShTest(CleanEnvTest):
    def source(self, platform, **env):
        script = '. "$1"; printf "%s|%s" "${NoDefaultCurrentDirectoryInExePath-unset}" "${DEVTEAM_SET_NOCWD-unset}"'
        done = subprocess.run(
            [BASH, "-c", script, "_", (REPO_ROOT / "scripts" / "lib" / "python.sh").as_posix()],
            env=dict(os.environ, DEVTEAM_PLATFORM=platform, **env), capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout

    def test_windows_exports_it_and_other_platforms_do_not(self):
        self.assertEqual(self.source("win32"), "1|1")
        for platform in ("darwin", "linux"):
            with self.subTest(platform):
                self.assertEqual(self.source(platform), "unset|unset")

    def test_the_include_guard_does_not_skip_it(self):
        self.assertEqual(self.source("win32", _DTA_PYTHON_SH="1"), "1|1")

    def test_the_users_own_setting_is_not_marked_as_ours(self):
        self.assertEqual(self.source("win32", **{nocwd.VARIABLE: "theirs"}), "theirs|unset")

    def test_the_users_own_upper_cased_setting_is_not_marked_as_ours(self):
        # Python upper-cases environment names on Windows before handing them to bash.
        self.assertTrue(self.source("win32", **{nocwd.VARIABLE.upper(): "theirs"}).endswith("|unset"))


class UserCommandsTest(CleanEnvTest):
    """Our setting is in this process, and not in the environment of a command that is the user's."""

    def setUp(self):
        super().setUp()
        os.environ.update(OURS)

    def assert_withheld(self, env):
        self.assertIsNotNone(env)
        self.assertEqual(names(env), set())

    def test_a_credentials_run(self):
        args = Namespace(command_argv=["--", "tool"], path=None, pointer="p", production=False)
        with mock.patch.object(cli, "_bound_project", return_value=(".", "id")), \
                mock.patch.object(credentials_local, "group_environment", return_value={}), \
                mock.patch("subprocess.call", return_value=0) as call:
            cli.cmd_cred_local_exec(args, Namespace(as_json=False))
        self.assert_withheld(call.call_args.kwargs["env"])

    def test_docker(self):
        self.assert_withheld(docker._child_env(["compose", "up"], None))

    def test_the_qa_sign_in(self):
        with mock.patch.object(qa_auth.shutil, "which", return_value="node"), \
                mock.patch.object(qa_auth.subprocess, "Popen", side_effect=RuntimeError) as popen:
            with self.assertRaises(RuntimeError):
                qa_auth._run_login({}, False)
        self.assert_withheld(popen.call_args.kwargs.get("env"))

    def test_a_sprint_merge(self):
        with mock.patch.object(sprint_orchestration.subprocess, "run") as run:
            sprint_orchestration._git(".", "merge")
        self.assert_withheld(run.call_args.kwargs.get("env"))

    def test_every_provider_cli(self):
        asks_the_cli_for_models = {"claude": False, "opencode": True, "codex": True}
        self.assertEqual(set(asks_the_cli_for_models), set(providers.ALL_PROVIDERS))
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider):
                self.assert_withheld(provider_binary.with_filtered_path(dict(os.environ), platform="win32"))
                if asks_the_cli_for_models[provider]:
                    with mock.patch.object(model_availability.subprocess, "run") as run:
                        model_availability._run([provider, "models"])
                    self.assert_withheld(run.call_args.kwargs.get("env"))

    def test_the_allow_listed_environments_never_carry_it(self):
        self.assert_withheld(headless.child_env())
        self.assert_withheld(project_step._child_env())

    def test_the_codex_compact_checkpoint(self):
        path = REPO_ROOT / "scripts" / "hooks" / "lib" / "codex-compact-checkpoint.py"
        spec = importlib.util.spec_from_file_location("compact_checkpoint_under_test", str(path))
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        with mock.patch.object(module.subprocess, "run", side_effect=OSError) as run:
            module.mcp_flags("codex", 1)
        self.assert_withheld(run.call_args.kwargs.get("env"))


if __name__ == "__main__":
    unittest.main()
