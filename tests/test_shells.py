"""devteam.shells — the bash a shell script runs with, never WSL's launcher on Windows."""

import json
import ntpath
import unittest

from devteam_support import REPO_ROOT  # also puts scripts/lib on sys.path
from devteam import shells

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
            folders, files = [f for f in case["path"].split(";") if f], set(case["files"])

            def which(name, folders=folders, files=files):
                # `shutil.which` on Windows, over the case's files: the first folder on PATH that has it.
                found = (ntpath.join(folder, name + ".exe") for folder in folders)
                return next((path for path in found if path in files), None)

            with self.subTest(case["name"]):
                found = shells.find_git_bash(which=which, environ=case["env"], isfile=files.__contains__)
                self.assertEqual(found, case["expected"])


if __name__ == "__main__":
    unittest.main()
