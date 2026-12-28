"""devteam.shells — the bash a shell script runs with, never WSL's launcher on Windows."""

import json
import ntpath
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from devteam_support import REPO_ROOT  # also puts scripts/lib on sys.path
import codex_hooks_merge
from devteam import plugins, providers, shells
from devteam.errors import EnvError

GIT = "C:\\Program Files\\Git\\bin\\bash.exe"
WSL = "C:\\Windows\\System32\\bash.exe"
STORE = "C:\\Users\\u\\AppData\\Local\\Microsoft\\WindowsApps\\bash.exe"


def which(found):
    return lambda name: found if name == "bash" else None


class BashPathTest(unittest.TestCase):
    def test_posix_takes_bash_from_path_unchanged(self):
        self.assertEqual(shells.bash_path(windows=False, which=which("/usr/bin/bash")), "/usr/bin/bash")
        self.assertIsNone(shells.bash_path(windows=False, which=which(None)))

    def test_windows_takes_a_git_bash_found_on_path(self):
        self.assertEqual(shells.bash_path(windows=True, which=which(GIT), environ={}), GIT)

    def test_windows_never_takes_the_wsl_launcher_or_the_store_alias(self):
        env = {"ProgramFiles": "C:\\Program Files"}
        for stub in (WSL, STORE, WSL.lower(), WSL.replace("\\", "/")):
            with self.subTest(stub=stub):
                found = shells.bash_path(windows=True, which=which(stub), environ=env, isfile=lambda p: p == GIT)
                self.assertEqual(found, GIT)

    def test_windows_without_git_bash_finds_nothing_rather_than_wsl(self):
        self.assertIsNone(shells.bash_path(windows=True, which=which(WSL), environ={}, isfile=lambda p: False))

    def test_the_case_table_shared_with_the_opencode_plugin(self):
        # The same file drives the plugin in tests/js/opencode-plugin.test.mjs.
        table = REPO_ROOT / "tests" / "fixtures" / "git_bash_resolution.json"
        cases = json.loads(table.read_text(encoding="utf-8"))
        self.assertTrue(cases)
        for case in cases:
            if "project" in case:
                continue  # the `which` seam hands over one unfiltered hit; the walk below filters
            folders = [f.replace('"', "") for f in case["path"].split(";") if f]
            files = set(case["files"])

            def which(name, folders=folders, files=files):
                # `shutil.which` on Windows, over the case's files: the first folder on PATH that has it.
                found = (ntpath.join(folder, name + ".exe") for folder in folders)
                return next((path for path in found if path in files), None)

            with self.subTest(case["name"]):
                found = shells.find_git_bash(which=which, environ=case["env"], isfile=files.__contains__)
                self.assertEqual(found, case["expected"])

    def test_the_case_table_holds_for_the_walk_over_path_too(self):
        table = REPO_ROOT / "tests" / "fixtures" / "git_bash_resolution.json"
        for case in json.loads(table.read_text(encoding="utf-8")):
            with self.subTest(case["name"]):
                disk = FakeDisk(case["files"])
                environ = dict(case["env"], Path=case["path"])
                found = shells.find_git_bash(
                    environ=environ, isfile=disk.isfile, fs=disk, platform="win32",
                    avoid=(case.get("project"),), cwd="D:\\project", home="C:\\Users\\u",
                )
                self.assertEqual(found and ntpath.normcase(found),
                                 case["expected"] and ntpath.normcase(case["expected"]))


class FakeDisk:
    """The members of `provider_binary._RealFs` the walk uses, over a list of Windows paths."""

    def __init__(self, files):
        self.files = {ntpath.normcase(ntpath.normpath(path)) for path in files}

    def isfile(self, path):
        return ntpath.normcase(ntpath.normpath(path)) in self.files

    @staticmethod
    def realpath(path):
        return path


class PathWalkTest(unittest.TestCase):
    """PATH walked over real files. Off Windows the MSYS form is used: ``:`` and ``/`` paths."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(os.path.realpath(tmp.name))
        self.platform = "win32" if sys.platform.startswith("win") else "cygwin"
        self.home = self.folder("home")
        self.project = self.folder("work/site")

    def folder(self, name):
        path = self.tmp / name
        path.mkdir(parents=True, exist_ok=True)
        return path

    def program(self, name):
        self.folder(os.path.dirname(name))
        path = self.tmp / name
        path.write_bytes(b"")
        return path

    def find(self, entries, cwd=None, avoid=None):
        found = shells.find_git_bash(
            environ={"PATH": os.pathsep.join(str(entry) for entry in entries)},
            avoid=(self.project,) if avoid is None else avoid, platform=self.platform,
            cwd=str(cwd or self.home), home=str(self.home),
        )
        return None if found is None else Path(found)

    def assert_skips(self, planted_entry, cwd=None, avoid=None):
        good = self.program("tools/bash.exe")
        self.assertEqual(self.find([planted_entry, good.parent], cwd, avoid), good)
        self.assertIsNone(self.find([planted_entry], cwd, avoid))

    def test_a_bash_or_git_in_the_current_folder_is_not_taken(self):
        cwd = self.folder("elsewhere")
        self.program("elsewhere/bash.exe")
        self.assert_skips(cwd, cwd=cwd)
        self.program("elsewhere/cmd/git.exe")
        self.program("elsewhere/bin/bash.exe")
        self.assertIsNone(self.find([cwd / "cmd"], cwd=cwd / "cmd", avoid=()))

    def test_empty_and_relative_entries_are_not_searched(self):
        self.program("work/site/rel/bash.exe")
        previous = os.getcwd()
        os.chdir(str(self.project))
        self.addCleanup(os.chdir, previous)
        for entry in ("", "rel", "."):
            with self.subTest(entry=entry):
                self.assert_skips(entry)

    def test_a_path_folder_inside_the_project_is_not_searched(self):
        planted = self.program("work/site/bin/bash.exe")
        self.assert_skips(planted.parent)

    def test_the_repository_around_the_project_is_avoided_as_well(self):
        self.folder("work/.git")
        planted = self.program("work/tools/bash.exe")
        self.assert_skips(planted.parent)

    def test_the_outer_repository_of_a_nested_one_is_avoided_as_well(self):
        self.folder("work/.git")
        self.folder("work/site/.git")
        planted = self.program("work/tools/bash.exe")
        self.assert_skips(planted.parent)

    def test_a_link_into_the_project_is_not_taken(self):
        planted = self.program("work/site/bin/bash.exe")
        links = self.folder("links")
        try:
            os.symlink(str(planted), str(links / "bash.exe"))
        except (OSError, NotImplementedError):
            self.skipTest("cannot create symlinks here")
        self.assert_skips(links)

    def test_a_git_inside_the_project_does_not_hide_a_later_one(self):
        self.program("work/site/Git/cmd/git.exe")
        self.program("work/site/Git/bin/bash.exe")
        self.program("Git/cmd/git.exe")
        bash = self.program("Git/bin/bash.exe")
        self.assertEqual(self.find([self.project / "Git" / "cmd", self.tmp / "Git" / "cmd"]), bash)

    def test_a_bash_beside_git_inside_the_project_is_not_taken(self):
        self.program("outer/cmd/git.exe")
        self.program("outer/bin/bash.exe")
        self.assertIsNone(self.find([self.tmp / "outer" / "cmd"], avoid=(self.tmp / "outer" / "bin",)))

    def test_a_stub_first_does_not_hide_a_real_bash_later(self):
        stub = self.program("Windows/System32/bash.exe")
        store = self.program("WindowsApps/bash.exe")
        good = self.program("tools/bash.exe")
        self.assertEqual(self.find([stub.parent, store.parent, good.parent]), good)

    def test_a_git_without_bash_does_not_hide_a_later_good_one(self):
        lone = self.program("shims/cmd/git.exe")
        git = self.program("Git/cmd/git.exe")
        bash = self.program("Git/bin/bash.exe")
        self.assertEqual(self.find([lone.parent, git.parent]), bash)

    def test_a_bin_wrapper_inside_the_project_is_not_swapped_in(self):
        bash = self.program("Git/usr/bin/bash.exe")
        wrapper = self.program("Git/bin/bash.exe")
        self.assertEqual(self.find([bash.parent], avoid=()), wrapper)
        self.assertEqual(self.find([bash.parent], avoid=(wrapper.parent,)), bash)

    def test_only_what_starts_without_a_shell_counts(self):
        self.program("shims/bash.cmd")
        self.program("shims/bash.bat")
        self.assertIsNone(self.find([self.tmp / "shims"]))
        com = self.program("other/bash.com")
        self.assertEqual(self.find([self.tmp / "shims", com.parent]), com)

    def test_a_project_that_holds_the_home_folder_is_not_filtered(self):
        bash = self.program("home/tools/bash.exe")
        for project in (self.home, self.tmp):
            with self.subTest(project=project):
                self.assertEqual(self.find([bash.parent], cwd=self.project, avoid=(project,)), bash)


class CallersPassTheProjectTest(unittest.TestCase):
    """Every caller that knows the project tells the lookup to stay out of it."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)

    def test_the_installer_run(self):
        script = self.tmp / "install.sh"
        script.write_text("", encoding="utf-8")
        with mock.patch.object(shells, "bash_path", return_value=None) as bash, self.assertRaises(EnvError):
            providers._run_installer(script, self.tmp, self.tmp)
        bash.assert_called_once_with(avoid=(self.tmp,))

    def test_the_tool_check_of_every_provider_that_needs_bash(self):
        needs_bash = {"claude": False, "opencode": True, "codex": True}
        self.assertEqual(set(needs_bash), set(providers.ALL_PROVIDERS))
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider), mock.patch.object(shells, "bash_path", return_value="bash") as bash, \
                    mock.patch.object(providers.shutil, "which", return_value="x"):
                providers.require_tools(provider, self.tmp)
                self.assertEqual(bash.call_args_list,
                                 [mock.call(avoid=(self.tmp,))] if needs_bash[provider] else [])

    def test_a_plugin_script(self):
        with mock.patch.object(shells, "bash_path", return_value="found") as bash:
            self.assertEqual(plugins._interpreter("bash", self.tmp), "found")
        bash.assert_called_once_with(avoid=(self.tmp,))

    def test_a_refused_bash_is_an_error_on_windows_not_a_bare_bash(self):
        with mock.patch.object(shells, "bash_path", return_value=None):
            with mock.patch.object(shells, "is_windows", return_value=True), self.assertRaises(EnvError) as caught:
                plugins._interpreter("bash", self.tmp)
            self.assertEqual(caught.exception.hint, shells.GIT_BASH_HINT)
            with mock.patch.object(shells, "is_windows", return_value=False):
                self.assertEqual(plugins._interpreter("bash", self.tmp), "bash")

    def test_a_status_script_without_git_bash_gives_no_status(self):
        plugin = mock.Mock(manifest={"status": {"script": "s.sh", "runtime": "bash"}})
        with mock.patch.object(shells, "bash_path", return_value=None), \
                mock.patch.object(shells, "is_windows", return_value=True), \
                mock.patch.object(plugins, "_script_path", return_value="s.sh"), \
                mock.patch.object(plugins, "_spawn") as spawn:
            self.assertIsNone(plugins._read_status(mock.Mock(root=self.tmp), plugin, {}))
        spawn.assert_not_called()

    def test_the_codex_hooks_merge(self):
        hooks = self.tmp / ".codex" / "hooks.json"
        hooks.parent.mkdir()
        with mock.patch.object(codex_hooks_merge, "is_windows", return_value=True), \
                mock.patch.object(codex_hooks_merge, "find_git_bash", return_value="C:\\bash.exe") as find:
            self.assertEqual(codex_hooks_merge.main(["x", str(hooks), ".dev-team-agents/scripts/hooks"]), 0)
        find.assert_called_once_with(avoid=(os.path.abspath(str(self.tmp)),))


if __name__ == "__main__":
    unittest.main()
