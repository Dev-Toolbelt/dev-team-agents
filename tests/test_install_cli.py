"""scripts/install-cli.sh — the macOS/Linux CLI bootstrap (ADR-0028), run for real from this tree.

`--from` the repository, so nothing is downloaded; DEVTEAM_HOME, DEVTEAM_CLI_HOME and
DEVTEAM_BIN_DIR keep every write inside a temporary directory.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from devteam_support import REPO_ROOT, requires_bash

sys.path.insert(0, str(REPO_ROOT / "scripts" / "lib"))
from devteam.providers import ALL_PROVIDERS  # noqa: E402
from devteam.versions import version_from_tree  # noqa: E402

SCRIPT = REPO_ROOT / "scripts" / "install-cli.sh"

#: What a bind through the installed CLI must leave in a project, per provider. One entry per
#: provider in `ALL_PROVIDERS`: the parity guard below fails the moment a provider is added
#: without its own case.
BIND_ARTIFACT = {
    "claude": ".claude",
    "opencode": ".opencode",
    "codex": ".codex",
}


@requires_bash()
@unittest.skipIf(sys.platform.startswith("win"), "install-cli.sh is the macOS/Linux channel; Windows has the NSIS installer")
class InstallCliTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="install-cli-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.env = dict(
            os.environ,
            DEVTEAM_HOME=str(self.tmp / "home"),
            DEVTEAM_CLI_HOME=str(self.tmp / "cli"),
            DEVTEAM_BIN_DIR=str(self.tmp / "bin"),
            # The installer and every bind provision tools (ADR-0060); a test never downloads.
            DEVTEAM_SKIP_TOOLS="1",
        )
        self.bin = self.tmp / "bin" / "devteam"

    def _install(self, source=REPO_ROOT):
        return subprocess.run(
            ["bash", str(SCRIPT), "--from", str(source)],
            env=self.env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True, timeout=300,
        )

    def _devteam(self, *args):
        return subprocess.run(
            [str(self.bin), *args], env=self.env, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            universal_newlines=True, timeout=60,
        )

    def test_installs_the_cli_and_the_framework_into_the_store(self):
        result = self._install()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(os.access(str(self.bin), os.X_OK))
        listed = self._devteam("store", "list", "--json")
        self.assertEqual(listed.returncode, 0, listed.stderr)
        self.assertIn('"current"', listed.stdout)

    def test_the_account_identity_ships_beside_the_package(self):
        self.assertEqual(self._install().returncode, 0)
        self.assertTrue((self.tmp / "cli" / "scripts" / "lib" / "auth-config.json").is_file())

    def test_cli_only_installs_a_release_stamped_launcher_without_mutating_core_or_tools(self):
        result = subprocess.run(
            ["bash", str(SCRIPT), "--from", str(REPO_ROOT), "--version", "v1.2.3", "--cli-only"],
            env=self.env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True, timeout=300,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(os.access(str(self.bin), os.X_OK))
        self.assertEqual((self.tmp / "cli" / "scripts" / "lib" / "cli-version.json").read_text(), '{"version":"1.2.3"}\n')
        self.assertFalse((self.tmp / "home" / "core").exists())
        self.assertNotIn("tools install", result.stdout)

    def test_the_installed_cli_lists_every_workflow_without_the_framework_tree(self):
        from packaged_cli_support import assert_packaged_cli

        self.assertEqual(self._install().returncode, 0)
        assert_packaged_cli(self, [str(self.bin)], self.tmp / "cli" / "scripts", self.tmp)

    def test_the_script_ships_exactly_the_core_files_instruction_setup_lists(self):
        from devteam import instruction_setup as setup

        self.assertEqual(self._install().returncode, 0)
        core = self.tmp / "cli" / "scripts" / "core"
        found = sorted(p.relative_to(core).as_posix() for p in core.rglob("*") if p.is_file())
        self.assertEqual(found, sorted(setup.packaged_files(REPO_ROOT)))

    def _copy_source(self, name):
        """The CLI half of this tree, enough for `--from`: the installer reads only what it copies."""
        src = self.tmp / name
        for rel in ("scripts/cli", "scripts/lib", "templates", "skills/shared/auto-routing", "agents"):
            shutil.copytree(
                str(REPO_ROOT / rel), str(src / rel),
                ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
            )
        return src

    def _leftovers(self):
        cli = self.tmp / "cli"
        return sorted(p.name for p in cli.iterdir() if p.name.startswith(".scripts.")) if cli.is_dir() else []

    def test_a_release_before_instruction_setup_installs_without_core_files(self):
        src = self._copy_source("old")
        (src / "scripts" / "lib" / "devteam" / "instruction_setup.py").unlink()
        shutil.rmtree(str(src / "templates"))
        shutil.rmtree(str(src / "agents"))
        result = self._install(src)
        # The CLI itself installs; only the store install of this pruned tree may complain.
        self.assertTrue((self.tmp / "cli" / "scripts" / "cli" / "devteam").is_file(), result.stderr)
        self.assertFalse((self.tmp / "cli" / "scripts" / "core").exists())
        self.assertEqual(self._leftovers(), [])

    def test_a_tree_with_instruction_setup_but_a_missing_template_fails_and_leaves_no_staging(self):
        src = self._copy_source("broken")
        (src / "templates" / "instruction-blocks" / "commit-rule.md").unlink()
        result = self._install(src)
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse((self.tmp / "cli" / "scripts").exists())
        self.assertEqual(self._leftovers(), [])

    def test_the_core_files_live_under_scripts_and_the_cli_home_gets_nothing_else(self):
        # No-Destruction Rule: DEVTEAM_CLI_HOME may hold the user's own files, so the installer
        # writes and swaps only its own `scripts` directory there.
        (self.tmp / "cli").mkdir()
        (self.tmp / "cli" / "skills").mkdir()
        (self.tmp / "cli" / "skills" / "mine.md").write_text("mine")
        self.assertEqual(self._install().returncode, 0)
        self.assertEqual((self.tmp / "cli" / "skills" / "mine.md").read_text(), "mine")
        self.assertEqual(sorted(p.name for p in (self.tmp / "cli").iterdir()), ["scripts", "skills"])

    def test_the_launcher_names_the_verified_interpreter_by_absolute_path(self):
        self.assertEqual(self._install().returncode, 0)
        launcher = self.bin.read_text(encoding="utf-8")
        self.assertTrue(launcher.startswith("#!/bin/sh\n"), launcher)
        self.assertNotIn("env python3", launcher)

    def test_a_space_in_the_install_paths_does_not_break_the_launcher(self):
        spaced = self.tmp / "Ana Maria"
        self.env.update(DEVTEAM_CLI_HOME=str(spaced / "cli"), DEVTEAM_BIN_DIR=str(spaced / "bin"))
        self.bin = spaced / "bin" / "devteam"
        result = self._install()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self._devteam("store", "list", "--json").returncode, 0)

    def test_a_relative_bin_dir_still_gives_a_working_launcher(self):
        self.env.update(DEVTEAM_BIN_DIR="relative-bin")
        result = subprocess.run(
            ["bash", str(SCRIPT), "--from", str(REPO_ROOT)], cwd=str(self.tmp),
            env=self.env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True, timeout=300,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.bin = self.tmp / "relative-bin" / "devteam"
        self.assertEqual(self._devteam("store", "list", "--json").returncode, 0)

    def test_the_newest_release_is_picked_by_version_and_bare_tags_are_ignored(self):
        # A fake curl: the releases listing, then a failed download that names the tag.
        stubs = self.tmp / "stubs"
        stubs.mkdir()
        listing = (
            '[{"tag_name": "app-v9.0.0"}, {"tag_name": "v2.10.0"}, {"tag_name": "v2.9.0"},'
            ' {"tag_name": "v3.0.0", "draft": true}, {"tag_name": "v2.11.0", "prerelease": true}]'
        )
        curl = stubs / "curl"
        curl.write_text(
            '#!/bin/sh\ncase "$*" in *api.github.com*releases*) echo \'{}\' ;; *) echo "$*" >&2; exit 22 ;; esac\n'.format(listing)
        )
        curl.chmod(0o755)
        self.env["PATH"] = str(stubs) + os.pathsep + self.env["PATH"]
        result = subprocess.run(
            ["bash", str(SCRIPT)], env=self.env, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            universal_newlines=True, timeout=60,
        )
        self.assertIn("Downloading v2.10.0", result.stdout)
        self.assertIn("archive/refs/tags/v2.10.0.tar.gz", result.stderr)
        self.assertNotEqual(result.returncode, 0)

    def test_a_second_run_succeeds_and_leaves_the_store_alone(self):
        self.assertEqual(self._install().returncode, 0)
        before = sorted(p.name for p in (self.tmp / "home").rglob("*"))
        again = self._install()
        self.assertEqual(again.returncode, 0, again.stderr)
        self.assertIn("already in the store", again.stdout)
        self.assertEqual(sorted(p.name for p in (self.tmp / "home").rglob("*")), before)

    def _seed_store(self, version, source=REPO_ROOT, activate=True):
        """The CLI alone, then `version` in its store: the state an earlier install left."""
        if not self.bin.exists():
            cli_only = subprocess.run(
                ["bash", str(SCRIPT), "--from", str(REPO_ROOT), "--cli-only"],
                env=self.env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True, timeout=300,
            )
            self.assertEqual(cli_only.returncode, 0, cli_only.stderr)
        args = ["store", "install", "--from", str(source), "--version", version]
        seeded = self._devteam(*(args + (["--activate"] if activate else [])))
        self.assertEqual(seeded.returncode, 0, seeded.stderr)

    def _current(self):
        return json.loads(self._devteam("store", "list", "--json").stdout)["current"]

    def _bind(self, name, provider):
        project = self.tmp / name
        project.mkdir()
        subprocess.run(["git", "init", "-q", str(project)], check=True)
        bound = self._devteam("bind", str(project), "--provider", provider)
        self.assertEqual(bound.returncode, 0, bound.stderr)
        return project

    def test_a_newer_bundled_framework_becomes_current_and_every_providers_bind_is_synced(self):
        self._seed_store("0.0.1")
        for provider in ALL_PROVIDERS:
            self._bind("project-{}".format(provider), provider)

        result = self._install()

        bundled = version_from_tree(REPO_ROOT)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self._current(), bundled)
        self.assertIn("Framework {} is now active".format(bundled), result.stdout)
        self.assertIn("synced {} project(s)".format(len(ALL_PROVIDERS)), result.stdout)
        self.assertNotIn("not synced", result.stdout)

    def test_an_already_installed_inactive_framework_is_activated(self):
        bundled = version_from_tree(REPO_ROOT)
        self._seed_store("0.0.1")
        self._seed_store(bundled, activate=False)

        result = self._install()

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("already in the store", result.stdout)
        self.assertEqual(self._current(), bundled)

    def test_a_newer_current_is_kept_without_a_sync_and_the_switch_is_named(self):
        self._seed_store("999.0.0")

        result = self._install()

        bundled = version_from_tree(REPO_ROOT)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self._current(), "999.0.0")
        self.assertIn("devteam store use {} && devteam sync --all".format(bundled), result.stdout)
        self.assertNotIn("synced", result.stdout)

    def test_a_project_that_cannot_sync_warns_without_failing_the_install(self):
        self._seed_store("0.0.1")
        shutil.rmtree(str(self._bind("gone", "claude")))

        result = self._install()

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("synced 0 project(s); 1 problem(s)", result.stdout)
        self.assertIn("hint: ", result.stderr)
        self.assertIn("Run `devteam sync --all` to retry", result.stderr)

    def test_a_release_without_the_flag_keeps_current_and_names_the_switch(self):
        src = self._copy_source("flagless")
        # `store install` needs a whole tree, unlike the installer's own CLI copy.
        shutil.copytree(str(REPO_ROOT / "commands"), str(src / "commands"))
        shutil.copytree(str(REPO_ROOT / "skills"), str(src / "skills"), dirs_exist_ok=True)
        shutil.copytree(
            str(REPO_ROOT / "scripts"), str(src / "scripts"), dirs_exist_ok=True,
            ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
        )
        shutil.copy2(str(REPO_ROOT / "CHANGELOG.md"), str(src / "CHANGELOG.md"))
        cli = src / "scripts" / "lib" / "devteam" / "cli.py"
        text = cli.read_text(encoding="utf-8")
        self.assertIn('"--activate-if-newer",', text)
        renamed = '"--not-in-this-release", dest="activate_if_newer",'
        cli.write_text(text.replace('"--activate-if-newer",', renamed), encoding="utf-8")
        self._seed_store("0.0.1")

        result = self._install(src)

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self._current(), "0.0.1")
        self.assertIn("devteam store use {} && devteam sync --all".format(version_from_tree(src)), result.stdout)

    def test_every_provider_has_a_bind_case(self):
        self.assertEqual(set(BIND_ARTIFACT), set(ALL_PROVIDERS))

    def test_the_installed_cli_binds_a_project_for_every_provider(self):
        self.assertEqual(self._install().returncode, 0)
        for provider in ALL_PROVIDERS:
            with self.subTest(provider=provider):
                project = self.tmp / "project-{}".format(provider)
                project.mkdir()
                subprocess.run(["git", "init", "-q", str(project)], check=True)
                bound = self._devteam("bind", str(project), "--provider", provider)
                self.assertEqual(bound.returncode, 0, bound.stderr)
                self.assertTrue((project / BIND_ARTIFACT[provider]).is_dir(), provider)

    def test_a_directory_that_is_not_a_tree_is_refused_before_anything_is_written(self):
        result = self._install(source=self.tmp)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("not a dev-team-agents tree", result.stderr)
        self.assertFalse(self.bin.exists())


if __name__ == "__main__":
    unittest.main()
