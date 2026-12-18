"""`store install --activate-if-newer` and the remedies `sync` reports (ADR-0121)."""

import argparse
import json
import os
import shutil
import unittest
from unittest import mock

from devteam_support import REPO_ROOT, StoreTestCase, make_source_tree, requires_bash, rmtree

from devteam import bind, cli, providers, registry, versions
from devteam.errors import ConflictError, EnvError

#: The rendered agent a sync must refresh from the newly activated version. One entry per
#: provider in `providers.ALL_PROVIDERS`; the guard below fails when one is added without it.
RENDERED_AGENT = {
    "claude": ".claude/agents/dev-team/backend-developer.md",
    "opencode": ".opencode/agents/backend-developer.md",
    "codex": ".codex/agents/backend-developer.toml",
}

TOOLS = {"claude": (), "opencode": ("bash", "python3", "jq"), "codex": ("bash", "python3")}

MARKER = "activated-version-marker-9f3a"


class ActivateIfNewerTest(StoreTestCase):
    def _install(self, version):
        source = make_source_tree(self.tmp / ("source-" + version), version=version)
        return versions.install(source, version=version, activate_if_newer=True)

    def test_the_first_install_of_an_empty_store_is_activated(self):
        result = self._install("3.0.0")
        self.assertEqual(result, {"version": "3.0.0", "installed_now": True, "activated": "3.0.0"})
        self.assertEqual(versions.current(), "3.0.0")

    def test_a_newer_version_is_activated(self):
        for active, bundled in (("3.0.0", "3.1.0"), ("3.9.0", "3.10.0"), ("3.1.0-dev.1", "3.1.0")):
            with self.subTest(active=active, bundled=bundled):
                self.install_version(active, activate=True)
                result = self._install(bundled)
                self.assertEqual(result["activated"], bundled)
                self.assertEqual(versions.current(), bundled)
                rmtree(str(self.home))

    def test_a_newer_active_version_is_kept(self):
        for active, bundled in (("3.1.0", "3.0.0"), ("3.1.0-dev.1", "3.0.0"), ("3.1.0", "3.1.0-dev.1")):
            with self.subTest(active=active, bundled=bundled):
                self.install_version(active, activate=True)
                result = self._install(bundled)
                self.assertEqual(result, {"version": bundled, "installed_now": True, "activated": None})
                self.assertEqual(versions.current(), active)
                self.assertIn(bundled, versions.installed())
                rmtree(str(self.home))

    def test_an_already_installed_newer_version_is_activated_without_being_replaced(self):
        self.install_version("3.0.0", activate=True)
        self.install_version("3.1.0", activate=False)
        kept = versions.version_dir("3.1.0") / "agents" / "kept.md"
        kept.write_text("kept\n", encoding="utf-8")

        result = self._install("3.1.0")

        self.assertEqual(result, {"version": "3.1.0", "installed_now": False, "activated": "3.1.0"})
        self.assertEqual(versions.current(), "3.1.0")
        self.assertTrue(kept.is_file())

    def test_an_already_installed_version_that_is_not_newer_changes_nothing(self):
        self.install_version("3.0.0", activate=False)
        self.install_version("3.1.0", activate=True)
        for bundled in ("3.0.0", "3.1.0"):
            with self.subTest(bundled=bundled):
                result = self._install(bundled)
                self.assertEqual(result, {"version": bundled, "installed_now": False, "activated": None})
                self.assertEqual(versions.current(), "3.1.0")

    def test_without_the_flag_an_installed_version_is_still_a_conflict(self):
        self.install_version("3.0.0", activate=True)
        with self.assertRaises(ConflictError):
            versions.install(self.tmp / "source", version="3.0.0")

    def test_the_json_output_reports_what_this_call_did(self):
        self.install_version("3.0.0", activate=True)
        source = make_source_tree(self.tmp / "bundled", version="3.1.0")
        args = ("store", "install", "--from", str(source), "--activate-if-newer", "--json")
        for installed_now, activated in ((True, "3.1.0"), (False, None)):
            code, out, err = self.run_cli(*args)
            self.assertEqual(code, 0, err)
            body = json.loads(out)
            self.assertEqual(
                (body["installed_now"], body["activated"], body["current"]), (installed_now, activated, "3.1.0")
            )

    def test_version_prints_the_cli_and_hints_only_at_a_newer_inactive_version(self):
        self.install_version("3.0.0", activate=True)
        code, out, err = self.run_cli("version")
        self.assertEqual(code, 0, err)
        self.assertIn("cli: ", out)
        self.assertNotIn("hint:", out)

        self.install_version("3.1.0", activate=False)
        _code, out, _err = self.run_cli("version")
        self.assertIn("devteam store use 3.1.0", out)
        self.assertIn("devteam sync --all", out)


class SyncRemedyTest(StoreTestCase):
    def setUp(self):
        super().setUp()
        self.install_version("3.0.0", activate=True)

    def test_a_refusal_with_a_hint_reaches_the_json_entry_and_the_plain_text(self):
        root = self.new_project("gone")
        project_id = bind.bind(root, provider_names=["claude"], mode="link")["project_id"]
        rmtree(str(root))

        _code, out, _err = self.run_cli("sync", "--all", "--json")
        (problem,) = json.loads(out)["problems"]
        self.assertEqual(problem["project_id"], project_id)
        self.assertIn("devteam doctor", problem["hint"])

        _code, out, _err = self.run_cli("sync", "--all")
        self.assertIn(project_id, out)
        self.assertIn(problem["error"], out)
        self.assertIn("hint: " + problem["hint"], out)

    def test_a_refusal_without_a_hint_carries_null_and_prints_no_hint_line(self):
        for error in (EnvError("refused"), ConflictError("refused"), OSError("read only")):
            with self.subTest(error=type(error).__name__):
                with mock.patch.object(registry, "entries", return_value={"one": {}}), \
                        mock.patch.object(bind, "sync_project", side_effect=error):
                    result, human = cli.cmd_sync(argparse.Namespace(all=True), None)
                self.assertIsNone(result["problems"][0]["hint"])
                self.assertIn("refused" if not isinstance(error, OSError) else "read only", human)
                self.assertNotIn("hint:", human)


@requires_bash()
class ActivationRepointsBindsTest(StoreTestCase):
    def setUp(self):
        super().setUp()
        # The Codex installer looks at ~/.codex/prompts; keep it off the real home.
        fake_home = self.tmp / "fake-home"
        fake_home.mkdir()
        patcher = mock.patch.dict(os.environ, {"HOME": str(fake_home)})
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_every_provider_has_a_case(self):
        self.assertEqual(set(RENDERED_AGENT), set(providers.ALL_PROVIDERS))
        self.assertEqual(set(TOOLS), set(providers.ALL_PROVIDERS))

    def test_sync_after_an_activation_repoints_unpinned_binds_for_every_provider(self):
        versions.install(REPO_ROOT, version="9.9.8", activate_if_newer=True)
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                missing = [tool for tool in TOOLS[provider] if shutil.which(tool) is None]
                if missing:
                    self.skipTest("{} needs {}".format(provider, ", ".join(missing)))
                versions.set_current("9.9.8")
                follows = self.new_project("follows-" + provider)
                pinned = self.new_project("pinned-" + provider)
                follows_id = bind.bind(follows, provider_names=[provider], mode="link")["project_id"]
                pinned_id = bind.bind(pinned, provider_names=[provider], mode="link", pin="9.9.8")["project_id"]

                if "9.9.9" not in versions.installed():
                    versions.install(REPO_ROOT, version="9.9.9")
                    agent = versions.version_dir("9.9.9") / "agents" / "backend-developer.md"
                    agent.write_text(agent.read_text(encoding="utf-8") + "\n" + MARKER + "\n", encoding="utf-8")
                result = versions.install(REPO_ROOT, version="9.9.9", activate_if_newer=True)
                self.assertEqual(result["activated"], "9.9.9")
                synced = bind.sync_all()

                self.assertEqual(synced["problems"], [])
                self.assertEqual(bind.read_manifest(follows_id)["version"], "9.9.9")
                self.assertIn(MARKER, (follows / RENDERED_AGENT[provider]).read_text(encoding="utf-8"))
                self.assertEqual(bind.read_manifest(pinned_id)["version"], "9.9.8")
                self.assertNotIn(MARKER, (pinned / RENDERED_AGENT[provider]).read_text(encoding="utf-8"))

                bind.unbind(follows)
                bind.unbind(pinned)


if __name__ == "__main__":
    unittest.main()
