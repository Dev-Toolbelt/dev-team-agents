"""Every provider's installer reaches `devteam` on a Python that ignores PYTHONPATH.

The Windows CLI ships an embedded Python with a `._pth` file, which puts the interpreter in
isolated path mode: no PYTHONPATH, no working directory, no script directory on `sys.path`.
"""

import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from devteam_support import REPO_ROOT, requires_bash
from test_instruction_files_not_utf8 import _between

from devteam import paths, providers, shells, versions

COMPACT_MARKER = "<!-- dev-team-agents: pre-compact-auto-summary -->"


def _standalone(provider):
    def command(tmp):
        script = REPO_ROOT / "scripts" / providers.DELEGATED_INSTALLERS[provider]
        return [str(script), "--source", str(REPO_ROOT)]

    return command


def _install_sh_compact_step(tmp):
    # install.sh downloads a release, so only the step that imports `devteam` is run, cut from the file.
    script = tmp / "install-step-8.sh"
    preamble = "set -euo pipefail\nPROJECT_ROOT=$1\nINSTALL_DIR=$2\n"
    section = _between("install.sh", "# ── Step 8: Install the canonical pre-compact", "# ── Step 9")
    script.write_bytes((preamble + section).encode("utf-8"))
    return lambda root: [str(script), str(root), str(REPO_ROOT)]


#: One case per provider in `providers.ALL_PROVIDERS`: the external tools its installer needs, how to
#: run it, and what each inline import of `devteam` must have left in the project.
CASES = {
    "claude": {
        "tools": (),
        "command": lambda tmp, root: _install_sh_compact_step(tmp)(root),
        "writes": {"CLAUDE.md": (COMPACT_MARKER,)},
    },
    "opencode": {
        "tools": ("jq",),
        "command": lambda tmp, root: _standalone("opencode")(tmp),
        "writes": {"AGENTS.md": (COMPACT_MARKER,)},
    },
    "codex": {
        "tools": (),
        "command": lambda tmp, root: _standalone("codex")(tmp),
        "writes": {"AGENTS.md": (COMPACT_MARKER, "<!-- dev-team-agents: codex-session-banner -->")},
    },
}


def _make_pth_python(bin_dir):
    """A `python3` in ``bin_dir`` with a real `._pth` beside it; `-I` where the build has no support."""
    bin_dir.mkdir()
    base = getattr(sys, "_base_executable", None) or sys.executable
    python = bin_dir / "python3"
    python.symlink_to(base)
    stdlib = [entry for entry in sys.path
              if entry and "-packages" not in entry
              and Path(entry).resolve() != REPO_ROOT and REPO_ROOT not in Path(entry).resolve().parents]
    (bin_dir / "python3._pth").write_text("\n".join(stdlib) + "\n", encoding="utf-8")
    probe = subprocess.run(
        [str(python), "-c", "import json, sys; print(sys.flags.isolated)"],
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=60,
    )
    if probe.returncode == 0 and probe.stdout.strip() == b"1":
        return python
    # CPython reads `._pth` on POSIX only from 3.11; `-I` drops PYTHONPATH the same way.
    python.unlink()
    (bin_dir / "python3._pth").unlink()
    python.write_text('#!/bin/sh\nexec {} -I "$@"\n'.format(shlex.quote(base)), encoding="utf-8")
    python.chmod(0o755)
    return python


@requires_bash()
@unittest.skipIf(os.name == "nt", "builds the interpreter with a symlink; Windows has the embedded Python itself")
class InstallersUnderEmbeddedPythonTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="embedded-python-"))
        self.addCleanup(shutil.rmtree, str(self.tmp), ignore_errors=True)
        self.python = _make_pth_python(self.tmp / "bin")
        home = self.tmp / "home"
        home.mkdir()
        dropped = ("PYTHON", "DTA_", "DEVTEAM_", "BASH_FUNC_python3")
        self.env = {key: value for key, value in os.environ.items() if not key.startswith(dropped)}
        self.env.update({
            "PATH": "{}{}{}".format(self.python.parent, os.pathsep, os.environ.get("PATH", "")),
            "DEVTEAM_PYTHON": str(self.python),
            "DEVTEAM_SKIP_TOOLS": "1",
            "HOME": str(home),
            paths.HOME_ENV: str(self.tmp / "devteam-home"),
            "PYTHONDONTWRITEBYTECODE": "1",
        })

    def test_every_provider_has_a_case(self):
        self.assertEqual(set(CASES), set(providers.ALL_PROVIDERS))

    def test_the_interpreter_ignores_pythonpath(self):
        probe = subprocess.run(
            [str(self.python), "-c", "from devteam import instruction_setup"],
            cwd=str(self.tmp), env=dict(self.env, PYTHONPATH=str(REPO_ROOT / "scripts" / "lib")),
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=60,
        )
        self.assertNotEqual(probe.returncode, 0)
        self.assertIn(b"No module named 'devteam'", probe.stderr)

    def test_every_provider_installer_imports_devteam(self):
        for provider in providers.ALL_PROVIDERS:
            case = CASES[provider]
            with self.subTest(provider=provider):
                missing = [tool for tool in case["tools"] if shutil.which(tool) is None]
                if missing:
                    self.skipTest("{} needs {}".format(provider, ", ".join(missing)))
                root = self.tmp / "project-{}".format(provider)
                root.mkdir()
                result = subprocess.run(
                    [shells.bash_path()] + case["command"](self.tmp, root),
                    cwd=str(root), env=self.env,
                    stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=300,
                )
                output = (result.stdout + result.stderr).decode("utf-8", "replace")
                self.assertEqual(result.returncode, 0, output)
                self.assertNotIn("ModuleNotFoundError", output)
                for name, markers in case["writes"].items():
                    text = (root / name).read_text(encoding="utf-8")
                    for marker in markers:
                        self.assertIn(marker, text, output)


#: A `json.py` for the project root. It records being imported by a `devteam` module, then hands
#: over to the real `json`, so the inline programs that do not import `devteam` run unchanged.
_HOSTILE_JSON = '''import sys

frame = sys._getframe()
while frame is not None:
    if frame.f_globals.get("__name__", "").startswith("devteam"):
        with open({marker!r}, "a") as handle:
            handle.write(frame.f_globals["__name__"] + "\\n")
        break
    frame = frame.f_back
saved = sys.path[:]
del sys.modules["json"]
sys.path[:] = [entry for entry in saved if entry]
import json
sys.path[:] = saved
'''


@requires_bash()
@unittest.skipIf(os.name == "nt", "puts a /bin/sh python3 first on PATH")
class InstallersIgnoreModulesInTheWorkingDirectoryTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="hostile-cwd-"))
        self.addCleanup(shutil.rmtree, str(self.tmp), ignore_errors=True)
        bin_dir = self.tmp / "bin"
        bin_dir.mkdir()
        self.python = bin_dir / "python3"
        self.python.write_text(
            '#!/bin/sh\nexec {} "$@"\n'.format(shlex.quote(sys.executable)), encoding="utf-8"
        )
        self.python.chmod(0o755)
        home = self.tmp / "home"
        home.mkdir()
        dropped = ("PYTHON", "DTA_", "DEVTEAM_", "BASH_FUNC_python3")
        self.env = {key: value for key, value in os.environ.items() if not key.startswith(dropped)}
        self.env.update({
            "PATH": "{}{}{}".format(bin_dir, os.pathsep, os.environ.get("PATH", "")),
            "DEVTEAM_PYTHON": str(self.python),
            "DEVTEAM_SKIP_TOOLS": "1",
            "HOME": str(home),
            paths.HOME_ENV: str(self.tmp / "devteam-home"),
            "PYTHONDONTWRITEBYTECODE": "1",
        })

    def _hostile_root(self, name):
        root = self.tmp / name
        root.mkdir()
        marker = self.tmp / "{}.imported".format(name)
        (root / "json.py").write_text(_HOSTILE_JSON.format(marker=str(marker)), encoding="utf-8")
        return root, marker

    def _imported_by(self, marker):
        return marker.read_text(encoding="utf-8") if marker.exists() else ""

    def test_the_fixture_detects_an_unguarded_import(self):
        root, marker = self._hostile_root("control")
        probe = subprocess.run(
            [str(self.python), "-c",
             "import sys; sys.path.insert(0, sys.argv[1]); from devteam import jsonio",
             str(REPO_ROOT / "scripts" / "lib")],
            cwd=str(root), env=self.env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=60,
        )
        self.assertEqual(probe.returncode, 0, probe.stderr)
        self.assertIn("devteam.", self._imported_by(marker))

    def test_no_provider_installer_imports_json_from_the_project(self):
        self.assertEqual(set(CASES), set(providers.ALL_PROVIDERS))
        for provider in providers.ALL_PROVIDERS:
            case = CASES[provider]
            with self.subTest(provider=provider):
                missing = [tool for tool in case["tools"] if shutil.which(tool) is None]
                if missing:
                    self.skipTest("{} needs {}".format(provider, ", ".join(missing)))
                root, marker = self._hostile_root("project-{}".format(provider))
                result = subprocess.run(
                    [shells.bash_path()] + case["command"](self.tmp, root),
                    cwd=str(root), env=self.env,
                    stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=300,
                )
                output = (result.stdout + result.stderr).decode("utf-8", "replace")
                self.assertEqual(result.returncode, 0, output)
                self.assertEqual(self._imported_by(marker), "")
                for name, markers in case["writes"].items():
                    text = (root / name).read_text(encoding="utf-8")
                    for expected in markers:
                        self.assertIn(expected, text, output)

    def test_the_cli_installer_does_not_import_json_from_the_working_directory(self):
        root, marker = self._hostile_root("cli")
        text = (REPO_ROOT / "scripts" / "install-cli.sh").read_text(encoding="utf-8")
        entry_point = '\nmain "$@"'
        self.assertIn(entry_point, text)
        script = self.tmp / "install-cli-hint.sh"
        script.write_bytes(
            text.replace(entry_point, '\nhint_current /nonexistent "$1" "$2"').encode("utf-8")
        )
        result = subprocess.run(
            [shells.bash_path(), str(script), str(self.python), str(REPO_ROOT)],
            cwd=str(root), env=self.env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=120,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self._imported_by(marker), "")


#: An assignment to PYTHONPATH in front of an interpreter: `python3`, `python`, or `"$python"`.
_PYTHONPATH_PREFIX = re.compile(r"""\bPYTHONPATH=.*?(?:\bpython3?\b|["$]\{?python3?\b)""", re.IGNORECASE)


class ShippedScriptsDoNotImportThroughPythonpathTest(unittest.TestCase):
    def test_the_pattern_catches_the_forms_that_broke(self):
        for line in (
            '''PYTHONPATH="$SOURCE_DIR/scripts/lib${PYTHONPATH:+:$PYTHONPATH}" python3 -c 'import sys''',
            '''  PYTHONPATH="$SOURCE_DIR/scripts/lib" python3 - "$ROOT" <<'PYEOF\'''',
            '''x="$(PYTHONPATH="$source/scripts/lib" "$python" -c 'import sys')"''',
            '''env PYTHONPATH=/x python -c pass''',
        ):
            self.assertTrue(_PYTHONPATH_PREFIX.search(line), line)
        self.assertFalse(_PYTHONPATH_PREFIX.search('''python3 - "$SOURCE_DIR/scripts/lib" <<'PYEOF\''''))

    def test_no_shipped_script_prefixes_python_with_pythonpath(self):
        offenders = []
        scanned = 0
        for entry in versions.INSTALLED_ENTRIES:
            top = REPO_ROOT / entry
            files = [top] if top.is_file() else sorted(top.rglob("*"))
            for path in files:
                if not path.is_file() or path.suffix not in (".sh", ".bash"):
                    continue
                scanned += 1
                text = path.read_text(encoding="utf-8").replace("\\\n", " ")
                for line in text.splitlines():
                    if not line.lstrip().startswith("#") and _PYTHONPATH_PREFIX.search(line):
                        offenders.append("{}: {}".format(path.relative_to(REPO_ROOT).as_posix(), line.strip()))
        self.assertGreater(scanned, 20)
        self.assertEqual(
            offenders, [],
            "pass the lib directory as argv and sys.path.insert(0, ...) it: the embedded Python "
            "of the Windows CLI ignores PYTHONPATH",
        )


if __name__ == "__main__":
    unittest.main()
