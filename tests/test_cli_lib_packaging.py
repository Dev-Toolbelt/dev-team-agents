"""Every installer ships each scripts/lib file the CLI package reads beside itself.

The three installers (packaging/windows-cli/build.py, the Homebrew formula and
scripts/install-cli.sh) copy an explicit list of scripts/lib files next to the
``devteam`` package. A file the package reads but the list omits works from a
checkout and fails only in an installed CLI (``stack-signals.json`` did, as a
FileNotFoundError from ``devteam detect``). This test derives the list from the
code, so a new sibling read fails here instead.
"""

import importlib.util
import re
import unittest

from devteam_support import REPO_ROOT  # noqa: F401  (also puts scripts/lib on sys.path)

LIB = REPO_ROOT / "scripts" / "lib"
SOURCES = sorted((LIB / "devteam").rglob("*.py")) + [LIB / "docs_root.py", LIB / "index_lint.py"]

#: The ways the package names a file beside itself in scripts/lib.
SIBLING_READS = (
    re.compile(r'Path\(__file__\)\.resolve\(\)\.parent\.parent / "([^"]+)"'),
    re.compile(r'\bLIB_DIR / "([^"]+)"'),
    re.compile(r'_load_json\("([^"]+)"'),
    re.compile(r'os\.path\.join\(_LIB, "([^"]+)"\)'),
)

# Release payloads generate this file from their immutable release version. It must
# remain absent from a source checkout so development executables identify as unknown.
RELEASE_GENERATED_READS = {"cli-version.json"}


SIBLING_IMPORT = re.compile(r"^\s*(?:import|from) (\w+)", re.MULTILINE)


def _sibling_imports():
    """scripts/lib modules the package imports, directly or through another of them."""
    names = set()
    pending = sorted((LIB / "devteam").rglob("*.py"))
    while pending:
        for module in SIBLING_IMPORT.findall(pending.pop().read_text(encoding="utf-8")):
            source = LIB / (module + ".py")
            if source.is_file() and source.name not in names:
                names.add(source.name)
                pending.append(source)
    return names


def _sibling_reads():
    names = set()
    for source in SOURCES:
        text = source.read_text(encoding="utf-8")
        for pattern in SIBLING_READS:
            names.update(pattern.findall(text))
    return names


def _windows_list():
    spec = importlib.util.spec_from_file_location(
        "windows_cli_build_for_lib_test", str(REPO_ROOT / "packaging" / "windows-cli" / "build.py")
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return set(module.CLI_LIB_FILES)


def _homebrew_list():
    formula = (REPO_ROOT / "packaging" / "homebrew" / "devteam.rb").read_text(encoding="utf-8")
    return set(re.findall(r'\(libexec/"scripts/lib"\)\.install "scripts/lib/([^"]+)"', formula))


def _install_cli_list():
    script = (REPO_ROOT / "scripts" / "install-cli.sh").read_text(encoding="utf-8")
    names = set(re.findall(r'"\$source/scripts/lib/([^"/$]+\.[a-z]+)"', script))
    for loop in re.findall(r"for name in ([^;\n]+); do\n\s+cp \"\$source/scripts/lib/\$name\"", script):
        names.update(loop.split())
    return names


class CliLibPackagingTest(unittest.TestCase):
    def test_the_scan_finds_the_known_sibling_reads(self):
        # Guards against a pattern drift that would make every assertion below vacuous.
        reads = _sibling_reads()
        for name in ("auth-config.json", "doc-layouts.json", "stack-signals.json", "commands.json"):
            self.assertIn(name, reads)

    def test_every_non_generated_sibling_read_exists_in_the_checkout(self):
        for name in sorted(_sibling_reads() - RELEASE_GENERATED_READS):
            self.assertTrue((LIB / name).is_file(), name)

    def test_every_installer_ships_every_sibling_read(self):
        reads = _sibling_reads()
        for installer, shipped in (
            ("packaging/windows-cli/build.py", _windows_list()),
            ("packaging/homebrew/devteam.rb", _homebrew_list()),
            ("scripts/install-cli.sh", _install_cli_list()),
        ):
            with self.subTest(installer=installer):
                self.assertEqual(sorted((reads - RELEASE_GENERATED_READS) - shipped), [], "add these to " + installer)

    def test_every_installer_ships_every_sibling_import(self):
        imports = _sibling_imports()
        self.assertTrue({"docs_root.py", "index_lint.py", "design_flows.py", "recall.py"} <= imports)
        for installer, shipped in (
            ("packaging/windows-cli/build.py", _windows_list()),
            ("packaging/homebrew/devteam.rb", _homebrew_list()),
            ("scripts/install-cli.sh", _install_cli_list()),
        ):
            with self.subTest(installer=installer):
                self.assertEqual(sorted(imports - shipped), [], "add these to " + installer)

    def test_the_three_installers_ship_the_same_list(self):
        self.assertEqual(sorted(_windows_list()), sorted(_homebrew_list()))
        self.assertEqual(sorted(_windows_list()), sorted(_install_cli_list()))


def _core_files(root):
    base = root / "core"
    return sorted(p.relative_to(base).as_posix() for p in base.rglob("*") if p.is_file())


class PackagedCoreFilesTest(unittest.TestCase):
    """The core files `instruction_setup` reads (ADR-0093) reach every packaged CLI under `scripts/core`."""

    def test_the_repository_has_no_scripts_core(self):
        # A committed scripts/core would shadow the reviewed templates for a checkout and a core store.
        self.assertFalse((REPO_ROOT / "scripts" / "core").exists())

    def test_the_list_holds_what_instruction_setup_reads(self):
        from devteam import instruction_setup as setup

        shipped = setup.packaged_files(REPO_ROOT)
        self.assertIn("skills/shared/auto-routing/SKILL.md", shipped)
        self.assertIn("templates/instruction-blocks/commit-rule.md", shipped)
        self.assertIn("agents/backend-developer.md", shipped)
        for relative in shipped:
            self.assertTrue((REPO_ROOT / relative).is_file(), relative)

    def test_the_formula_installs_exactly_that_list_under_scripts_core(self):
        import tempfile
        import shutil
        from pathlib import Path

        from devteam import instruction_setup as setup
        from test_packaging import FORMULA, parse_install_payload

        tmp = Path(tempfile.mkdtemp(prefix="formula-core-"))
        self.addCleanup(shutil.rmtree, str(tmp), True)
        for dest, sources in parse_install_payload(FORMULA.read_text(encoding="utf-8")):
            for source in sources:
                target = tmp / dest / Path(source).name
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(str(REPO_ROOT / source), str(target))
        self.assertEqual(_core_files(tmp / "scripts"), sorted(setup.packaged_files(REPO_ROOT)))


class PackageSubdirectoryTest(unittest.TestCase):
    """The Homebrew formula installs the package by glob, one directory at a time.

    `install-cli.sh` and the Windows build copy `scripts/lib/devteam` whole; the formula does not,
    so a new subdirectory with files the CLI reads is missing from that channel until it is named.
    """

    def test_formula_installs_every_package_subdirectory_that_holds_files(self):
        formula = (REPO_ROOT / "packaging" / "homebrew" / "devteam.rb").read_text(encoding="utf-8")
        package = REPO_ROOT / "scripts" / "lib" / "devteam"
        for child in sorted(package.iterdir()):
            if not child.is_dir() or child.name == "__pycache__":
                continue
            if not any(p.is_file() and p.suffix in (".py", ".json", ".mjs") for p in child.iterdir()):
                continue
            with self.subTest(directory=child.name):
                self.assertIn('(libexec/"scripts/lib/devteam/{}").install'.format(child.name), formula)


if __name__ == "__main__":
    unittest.main()
