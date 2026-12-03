"""The secrets directory denial of a headless run fails closed (ADR-0073 section 6): a path the
permission rule syntax could misread stops the run, and every spelling of the path is denied."""

import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from devteam_support import REPO_ROOT  # noqa: F401  (puts scripts/lib on sys.path)

from devteam import headless, paths


def _secrets_rules(settings):
    deny = [rule for rule in settings["permissions"]["deny"] if rule.endswith("/secrets/**)")]
    reads = [path for path in settings["sandbox"]["filesystem"]["denyRead"] if path.endswith("/secrets")]
    return deny, reads


class SecretsDenialTests(unittest.TestCase):
    def _home(self, name="home"):
        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        home = root / name
        home.mkdir()
        return home

    def _settings(self, home):
        with mock.patch.dict(os.environ, {"DEVTEAM_HOME": str(home)}):
            argv, _ = headless.build_argv("claude", "layout", ["a.png"], cwd="/work/site")
            secrets = headless._secrets_dir()
        text = argv[argv.index("--settings") + 1]
        self.assertNotIn("{store_secrets}", text)
        return json.loads(text), secrets

    def test_every_spelling_of_the_secrets_directory_is_denied(self):
        settings, secrets = self._settings(self._home())
        deny, reads = _secrets_rules(settings)
        spellings = list(dict.fromkeys([headless._posix_path(secrets.resolve()), headless._posix_path(secrets)]))
        self.assertEqual(deny, ["Read(/%s/**)" % spelling for spelling in spellings])
        self.assertEqual(reads, spellings)

    def test_a_link_on_the_way_denies_both_the_link_and_its_target(self):
        target = self._home("real")
        link = target.parent / "linked"
        try:
            link.symlink_to(target, target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("this machine cannot create a directory link")
        settings, secrets = self._settings(link)
        deny, reads = _secrets_rules(settings)
        given = headless._posix_path(secrets)
        resolved = headless._posix_path(secrets.resolve())
        self.assertNotEqual(given, resolved)
        for spelling in (given, resolved):
            self.assertIn("Read(/%s/**)" % spelling, deny)
            self.assertIn(spelling, reads)

    def test_a_secrets_path_the_rule_syntax_could_misread_stops_the_run(self):
        for name in ("a*b", "a)b", "a(b", "a[b]", "a?b", "a{b}"):
            if os.name == "nt" and set(name) & set('*?'):
                continue  # Windows cannot create a directory named with * or ?: the spelling cannot occur there
            home = self._home(name)
            with self.subTest(home=name), mock.patch.dict(os.environ, {"DEVTEAM_HOME": str(home)}):
                with self.assertRaises(ValueError) as caught:
                    headless.build_argv("claude", "layout", ["a.png"], cwd="/work/site")
                self.assertIn("secrets directories", str(caught.exception))
                self.assertIn("DEVTEAM_HOME", str(caught.exception))

                spawned = []
                outcome = headless.run_command(
                    "claude", "layout", ["a.png"], str(home), lambda event: None, lambda: False,
                    spawn=lambda *a: spawned.append(a),
                )
                self.assertEqual(outcome["status"], "failed")
                self.assertIn("cannot start", outcome["message"])
                self.assertEqual(spawned, [], "no session starts without the denial")

    def test_a_spelling_that_is_not_an_absolute_local_path_stops_the_run(self):
        # The resolved spelling may be fine while the one given is not: both are denied or none.
        for given in ("relative/home", "//server/share/home"):
            with self.subTest(given=given), mock.patch.object(
                headless, "_secrets_dir", return_value=Path(given) / "secrets",
            ):
                with self.assertRaises(ValueError) as caught:
                    headless._with_store_rules(json.dumps({"permissions": {"deny": ["Read(/{store_secrets}/**)"]}}))
                self.assertIn("absolute local path", str(caught.exception))

    def test_a_path_that_cannot_be_resolved_stops_the_run(self):
        plain = self._home() / "secrets"
        with mock.patch.object(Path, "resolve", side_effect=OSError("loop")):
            with self.assertRaises(ValueError):
                headless._rule_paths(plain, required=True)
            self.assertEqual(headless._rule_paths(plain), [headless._posix_path(plain)])

    def test_the_claude_entry_names_the_secrets_in_both_denial_lists(self):
        settings = json.loads(next(part for part in headless._entry("claude")["argv"] if "{store_secrets}" in part))
        self.assertIn("Read(/{store_secrets}/**)", settings["permissions"]["deny"])
        self.assertIn("{store_secrets}", settings["sandbox"]["filesystem"]["denyRead"])

    def test_a_bad_machine_id_fails_the_step_instead_of_raising(self):
        with mock.patch.object(headless, "_secrets_dir", side_effect=headless.DevteamError("bad machine id")):
            outcome = headless.run_command(
                "claude", "layout", ["a.png"], str(self._home()), lambda event: None, lambda: False,
                spawn=lambda *a: self.fail("no session starts"),
            )
        self.assertEqual(outcome["status"], "failed")

    def test_a_windows_drive_is_denied_the_posix_way(self):
        drive = Path("C:/Users/X/AppData/Roaming/dev-team-agents/data/machines/m/secrets")
        with mock.patch.object(Path, "resolve", return_value=drive):
            self.assertEqual(
                headless._rule_paths(drive, required=True),
                ["/c/Users/X/AppData/Roaming/dev-team-agents/data/machines/m/secrets"],
            )

    def test_a_placeholder_outside_the_denial_lists_stops_the_run(self):
        part = json.dumps({"permissions": {"deny": []}, "elsewhere": "{store_secrets}"})
        with mock.patch.dict(os.environ, {"DEVTEAM_HOME": str(self._home())}):
            with self.assertRaises(ValueError):
                headless._with_store_rules(part)

    def test_every_machines_secrets_directory_in_the_store_is_denied(self):
        home = self._home()
        with mock.patch.dict(os.environ, {"DEVTEAM_HOME": str(home)}):
            other = paths.machines_dir() / "0b6f2c1e-0000-4000-8000-000000000001" / "secrets"
            other.mkdir(parents=True)
            (paths.machines_dir() / "no-secrets-here").mkdir()
        settings, secrets = self._settings(home)
        deny, reads = _secrets_rules(settings)
        for directory in (secrets, other):
            for spelling in {headless._posix_path(directory.resolve()), headless._posix_path(directory)}:
                self.assertIn("Read(/%s/**)" % spelling, deny)
                self.assertIn(spelling, reads)
        self.assertFalse([rule for rule in deny if "no-secrets-here" in rule])
        self.assertEqual(len(deny), len(set(deny)))

    def test_a_store_that_cannot_be_listed_stops_the_run(self):
        with mock.patch.dict(os.environ, {"DEVTEAM_HOME": str(self._home())}), \
                mock.patch.object(Path, "iterdir", side_effect=PermissionError(13, "Permission denied")):
            with self.assertRaises(ValueError):
                headless.build_argv("claude", "layout", ["a.png"], cwd="/work/site")

    def test_the_secrets_directory_is_where_values_are_written(self):
        with mock.patch.dict(os.environ, {"DEVTEAM_HOME": str(self._home())}):
            self.assertIsNone(paths.machine_id(create=False))
            headless._secrets_dir()
            self.assertIsNone(paths.machine_id(create=False), "building a launch line records no machine id")
            where_values_go = paths.secrets_dir()
            self.assertEqual(headless._secrets_dir(), where_values_go)


if __name__ == "__main__":
    unittest.main()
