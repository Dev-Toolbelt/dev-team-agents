"""`devteam doctor` warns about an enabled plugin whose required binary is missing (ADR-0106, ADR-0107)."""

import json
import os
import shutil
import stat
import unittest
from unittest import mock

from devteam_support import REPO_ROOT, StoreTestCase, requires_bash

from devteam import bind, doctor, paths, providers, versions

BINARY = "devteam-doctor-probe-binary"


def manifest_of(name, **extra):
    return dict({
        "schema": 1, "name": name, "title": "Needy", "description": "d",
        "requires": [{"binary": BINARY, "install_hint": "Install the probe binary."}],
    }, **extra)


def write_plugin(tree, name, **extra):
    directory = tree / "plugins" / name
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "plugin.json").write_text(json.dumps(manifest_of(name, **extra)) + "\n")


def requirement_findings(findings):
    return [f for f in findings if "required binary" in f["message"]]


class DoctorPluginRequirementTest(StoreTestCase):
    def setUp(self):
        super().setUp()
        write_plugin(self.source, "needy")
        write_plugin(self.source, "needy-global", scope="global")
        self.install_version("3.0.0", activate=True)
        self.root = self.new_project()
        self.manifest = bind.read_manifest(bind.bind(self.root, provider_names=["claude"])["project_id"])

    def cli(self, *args):
        code, _out, err = self.run_cli("plugin", *args, "--json")
        self.assertEqual(code, 0, err)

    def enable(self):
        self.cli("enable", "needy", "--force", "--path", str(self.root))

    def findings(self):
        return requirement_findings(
            doctor._plugin_findings(self.root, self.manifest["providers"], self.manifest["version"]))

    def test_a_disabled_plugin_is_not_warned_about(self):
        self.assertEqual(self.findings(), [])

    def test_the_hint_names_the_install_path_and_the_project_disable(self):
        self.enable()
        (finding,) = self.findings()
        self.assertEqual(finding["level"], doctor.WARN)
        self.assertEqual(finding["category"], "plugins")
        self.assertIn("'needy'", finding["message"])
        self.assertEqual(
            finding["hint"],
            "Install it with {}: Install the probe binary, or run `devteam plugin disable needy`.".format(BINARY),
        )

    def test_a_plugin_enabled_by_the_global_settings_is_disabled_globally(self):
        self.cli("global", "enable", "needy-global", "--force")
        (finding,) = self.findings()
        self.assertIn("'needy-global'", finding["message"])
        self.assertIn("`devteam plugin global disable needy-global`", finding["hint"])

    def test_a_binary_found_on_the_path_clears_the_warning(self):
        self.enable()
        bin_dir = self.tmp / "probe-bin"
        bin_dir.mkdir()
        probe = bin_dir / (BINARY + (".exe" if os.name == "nt" else ""))
        probe.write_text("#!/bin/sh\n")
        probe.chmod(probe.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        with mock.patch.dict(os.environ, {"PATH": str(bin_dir) + os.pathsep + os.environ.get("PATH", "")}):
            self.assertEqual(self.findings(), [])


#: What each provider's installer needs to run; a provider added without an entry fails the parity assertion.
TOOLS = {"claude": (), "opencode": ("bash", "python3", "jq"), "codex": ("bash", "python3")}


@requires_bash()
class DoctorPluginRequirementProviderTest(StoreTestCase):
    """A real bind per provider, then `devteam doctor --json` on it."""

    def setUp(self):
        super().setUp()
        versions.install_from_tree(REPO_ROOT, version="9.9.9", force=True, make_current=True)
        write_plugin(paths.version_dir("9.9.9"), "needy")
        fake_home = self.tmp / "fake-home"
        fake_home.mkdir()
        patcher = mock.patch.dict(os.environ, {"HOME": str(fake_home)})
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_the_warning_reaches_doctor_json_on_every_bound_provider(self):
        self.assertEqual(set(TOOLS), set(providers.ALL_PROVIDERS))
        ran = []
        for provider in providers.ALL_PROVIDERS:
            if any(shutil.which(tool) is None for tool in TOOLS[provider]):
                continue  # one provider's missing tool must not skip the others
            ran.append(provider)
            with self.subTest(provider=provider):
                root = self.new_project("needy-{}".format(provider))
                bind.bind(root, provider_names=[provider], mode="link")
                code, out, err = self.run_cli("plugin", "enable", "needy", "--force", "--path", str(root), "--json")
                self.assertEqual(code, 0, err)
                _code, out, _err = self.run_cli("doctor", str(root), "--json")
                body = json.loads(out)
                self.assertEqual(set(body), {"ok", "status", "findings", "actions", "credentials_local", "memory"})
                (finding,) = requirement_findings(body["findings"])
                self.assertEqual(finding["level"], doctor.WARN)
                self.assertEqual(finding["category"], "plugins")
                self.assertIn(BINARY, finding["message"])
        self.assertIn("claude", ran)


if __name__ == "__main__":
    unittest.main()
