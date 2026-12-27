"""On real Windows: a decoy ``git.exe``/``bash.exe`` in the current folder is never run (skipped elsewhere).

Runs in the Windows legs of ``ci.yml``'s Python matrix, which discover every ``test*.py``.
"""

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from devteam_support import REPO_ROOT
from devteam import nocwd, shells

GIT_VERSION = "import subprocess; print(subprocess.run(['git', '--version'], capture_output=True, text=True).stdout)"


@unittest.skipUnless(sys.platform == "win32", "CreateProcess's current-folder search is Windows only")
class PlantedExecutablesTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(os.path.realpath(tmp.name))
        # A harmless program that answers `--version` unlike git or bash do.
        decoy = Path(os.environ["SystemRoot"]) / "System32" / "where.exe"
        for name in ("git.exe", "bash.exe"):
            shutil.copy(str(decoy), str(self.folder / name))
        self.env = {key: value for key, value in os.environ.items()
                    if key.upper() not in (nocwd.VARIABLE.upper(), nocwd.MARKER)}

    def python(self, code, *args):
        done = subprocess.run([sys.executable, "-c", code, *args], cwd=str(self.folder), env=self.env,
                              capture_output=True, text=True, timeout=120)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout

    def test_control_without_the_variable_windows_picks_the_decoy(self):
        # Unless Windows picks the decoy here, the checks below prove nothing.
        self.assertNotIn("git version", self.python(GIT_VERSION))

    def test_the_cli_entry_makes_a_bare_git_the_real_one(self):
        code = "import runpy, sys; runpy.run_path(sys.argv[1], run_name='entry'); " + GIT_VERSION
        self.assertIn("git version", self.python(code, str(REPO_ROOT / "scripts" / "cli" / "devteam")))

    def test_git_bash_is_found_past_a_decoy_first_on_path(self):
        environ = dict(self.env, PATH=str(self.folder) + os.pathsep + os.environ["PATH"])
        previous = os.getcwd()
        os.chdir(str(self.folder))
        try:
            found = shells.find_git_bash(environ=environ, avoid=[self.folder])
        finally:
            os.chdir(previous)
        self.assertIsNotNone(found)
        self.assertNotEqual(Path(os.path.realpath(found)).parent, self.folder)
        done = subprocess.run([found, "--version"], capture_output=True, text=True, timeout=60)
        self.assertIn("GNU bash", done.stdout)

    def test_python_sh_hands_the_variable_to_a_python_child(self):
        bash = shells.find_git_bash(avoid=[self.folder])
        self.assertIsNotNone(bash)
        code = "import os; print(os.environ.get('{}', 'unset'))".format(nocwd.VARIABLE)
        script = '. "$1" && python3 -c "$2" && python3 -c "$3"'
        done = subprocess.run(
            [bash, "-c", script, "_", (REPO_ROOT / "scripts" / "lib" / "python.sh").as_posix(), code, GIT_VERSION],
            cwd=str(self.folder), env=dict(self.env, DEVTEAM_PYTHON=sys.executable),
            capture_output=True, text=True, timeout=120)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(done.stdout.split()[0], "1")
        self.assertIn("git version", done.stdout)


if __name__ == "__main__":
    unittest.main()
