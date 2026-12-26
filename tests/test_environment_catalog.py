"""The `environment` key of `project.json`: `record`, `show`'s catalog state and drift (ADR-0126)."""

from __future__ import annotations

import json
import os
import subprocess
import unittest

from devteam_support import REPO_ROOT  # puts scripts/lib on the path

import environment_support as support
from devteam import compat, project

step, mode = support.step, support.mode

README = "# App\n\nRun it.\n\n```bash\nnpm run dev\n```\n"
MODES = {"local": mode(step("npm run dev"))}


class RecordTest(support.EnvCase):
    def setUp(self):
        super().setUp()
        self.write("README.md", README)
        self.write("package.json", json.dumps({"scripts": {"dev": "vite"}, "version": "1"}))

    def git(self, *args):
        return subprocess.run(["git", "-C", str(self.app), *args], capture_output=True, text=True, check=True).stdout

    def test_round_trip_keeps_every_other_key_and_commits_nothing(self):  # [spec:local-environment-catalog#S1]
        # Arrange
        data = self.project_data()
        data["custom"] = {"keep": [1, 2]}
        project.project_file(self.app).write_text(json.dumps(data), encoding="utf-8")
        head = self.git("log", "--format=%H")
        # Act
        body = self.record(MODES)
        shown = self.show(None)
        # Assert
        after = self.project_data()
        stored = after.pop("environment")
        self.assertEqual(after, data)
        self.assertEqual(stored["modes"], MODES)
        self.assertEqual(sorted(stored["sources"]), ["README.md", "package.json"])
        self.assertEqual((body["changed"], body["committed"], body["state"]), (True, False, "fresh"))
        self.assertEqual((shown["state"], shown["commands"], shown["plan_digest"]), ("fresh", [], None))
        self.assertEqual(self.git("log", "--format=%H"), head)
        self.assertEqual(self.git("diff", "--cached", "--name-only"), "")

    def test_recording_the_same_catalog_writes_nothing(self):
        # Arrange
        self.record(MODES)
        before = os.stat(project.project_file(self.app)).st_mtime_ns
        # Act
        body = self.record(MODES)
        # Assert
        self.assertFalse(body["changed"])
        self.assertEqual(os.stat(project.project_file(self.app)).st_mtime_ns, before)

    def test_refusals_name_the_field_hide_the_value_and_write_nothing(self):  # [spec:local-environment-catalog#S3]
        # Arrange
        outside = self.tmp / "outside.md"
        outside.write_text("secret\n", encoding="utf-8")
        with_run = lambda run: {"local": mode(step(run))}  # noqa: E731
        with_key = lambda **kw: {"local": mode(step("npm run dev", **kw))}  # noqa: E731
        cases = {
            "parent source": ("invalid_path", MODES, ["README.md", "../outside.md"]),
            "parent cwd": ("invalid_path", with_key(cwd="a/../.."), ["README.md"]),
            "posix absolute": ("invalid_path", MODES, ["README.md", "/etc/hosts"]),
            "windows drive": ("invalid_path", MODES, ["README.md", "C:/x.md"]),
            "windows backslash": ("invalid_path", with_key(cwd="C:\\x"), ["README.md"]),
            "unc": ("invalid_path", MODES, ["README.md", "//host/share/x.md"]),
            "home": ("invalid_path", with_key(cwd="~/x"), ["README.md"]),
            "password option": ("secret_value", with_run("npm run dev --password=zz9"), ["README.md"]),
            "short -p": ("secret_value", with_run("mysql -pzz9"), ["README.md"]),
            "token variable": ("secret_value", with_run("API_TOKEN=zz9 npm run dev"), ["README.md"]),
            "separate value": ("secret_value", with_run("npm run dev --token zz9"), ["README.md"]),
            "newline": ("invalid_text", with_run("npm run dev\nrm zz9"), ["README.md"]),
            "zero width": ("invalid_text", with_run("npm run\u200b dev"), ["README.md"]),
            "bidi override": ("invalid_text", with_run("npm run dev \u202ezz9"), ["README.md"]),
            "no-break space": ("invalid_text", with_run("npm\u00a0run dev"), ["README.md"]),
            "unknown key": ("invalid_catalog", with_key(env="zz9"), ["README.md"]),
            "no start step": ("invalid_catalog", {"local": mode(step("make deps", "setup"))}, ["README.md"]),
            "unlisted source": ("invalid_catalog", with_key(source="other.md"), ["README.md"]),
            "port": ("invalid_catalog", with_key(port=70000), ["README.md"]),
            "missing source": ("source_unreadable", MODES, ["README.md", "gone.md"]),
        }
        before = project.project_file(self.app).read_bytes()
        for name, (reason, modes, sources) in cases.items():
            with self.subTest(case=name):
                # Act
                body = self.record(modes, sources, expect=2)
                # Assert
                self.assertEqual(body["details"]["reason"], reason, body)
                self.assertTrue(body["details"]["field"], body)
                self.assertNotIn("zz9", json.dumps(body))
                self.assertEqual(project.project_file(self.app).read_bytes(), before)

    def test_a_symlink_that_escapes_the_checkout_is_refused(self):  # [spec:local-environment-catalog#S3]
        # Arrange
        outside = self.tmp / "outside"
        outside.mkdir()
        (outside / "run.md").write_text(README, encoding="utf-8")
        try:
            os.symlink(str(outside), str(self.app / "docs-link"), target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("this platform or account cannot create symlinks")
        before = project.project_file(self.app).read_bytes()
        for name, modes, sources in (
            ("source", MODES, ["README.md", "docs-link/run.md"]),
            ("cwd", {"local": mode(step("npm run dev", cwd="docs-link"))}, ["README.md"]),
        ):
            with self.subTest(case=name):
                # Act
                body = self.record(modes, sources, expect=2)
                # Assert
                self.assertEqual(body["details"]["reason"], "invalid_path", body)
                self.assertEqual(project.project_file(self.app).read_bytes(), before)

    def test_only_the_form_the_ask_rule_matches_can_write(self):  # [spec:local-environment-catalog#S49]
        # Arrange
        source = self.write("c.json", json.dumps({"modes": MODES, "sources": ["README.md"]}))
        before = project.project_file(self.app).read_bytes()
        # Act
        code, body = self.cli("--json", "environment", "record", "--path", str(self.app), "--from", str(source))
        # Assert
        self.assertEqual((code, body["details"]["reason"]), (2, "non_canonical"), body)
        self.assertEqual(project.project_file(self.app).read_bytes(), before)

    def test_an_unbound_folder_is_refused(self):
        body = self.env("show", path=self.tmp, expect=3)
        self.assertEqual(body["details"]["reason"], "not_bound")

    def test_the_leaves_are_classified_as_the_contract_says(self):
        self.assertIn(("environment", "record"), compat.MUTATING)
        self.assertIn(("environment", "show"), compat.READ_ONLY)
        for leaf in ("request", "forget"):
            self.assertIn(("environment", leaf), compat.STORE_NEUTRAL)


class DriftTest(support.EnvCase):
    def setUp(self):
        super().setUp()
        self.write("README.md", README)
        self.write("package.json", json.dumps({"scripts": {"dev": "vite"}, "version": "1"}))
        self.write("Makefile", "dev:\n\tnpm run dev\n")
        self.write("compose.yaml", "services: {}\n")
        self.record(MODES)
        self.originals = {name: (self.app / name).read_bytes()
                          for name in ("README.md", "package.json", "Makefile", "compose.yaml")}

    def restore(self):
        for name, content in self.originals.items():
            (self.app / name).write_bytes(content)

    def test_edits_that_change_nothing_that_runs_stay_fresh(self):  # [spec:local-environment-catalog#S6]
        cases = {
            "README prose": ("README.md", README.replace("Run it.", "Run it, please.")),
            "README CRLF": ("README.md", README.replace("\n", "\r\n")),
            "package.json outside scripts": ("package.json", json.dumps({"version": "2", "scripts": {"dev": "vite"}})),
            "Makefile CRLF": ("Makefile", "dev:\r\n\tnpm run dev\r\n"),
            "compose content": ("compose.yaml", "services:\n  db:\n    image: x\n"),
        }
        for name, (rel, text) in cases.items():
            with self.subTest(case=name):
                # Arrange
                self.restore()
                self.write(rel, text)
                # Act
                shown = self.show(None)
                # Assert
                self.assertEqual((shown["state"], shown["changed"]), ("fresh", []))

    def test_edits_that_matter_are_drift_and_name_the_file(self):  # [spec:local-environment-catalog#S7] [spec:local-environment-catalog#S8]
        cases = {
            "code block": ("README.md", README.replace("npm run dev", "npm run start"), "changed"),
            "script": ("package.json", json.dumps({"scripts": {"dev": "vite --host"}}), "changed"),
            "run file": ("Makefile", "dev:\n\tnpm run other\n", "changed"),
            "new root file": ("justfile", "dev:\n  npm run dev\n", "added"),
            "new README": ("README.pt-BR.md", "```\nx\n```\n", "added"),
            "new docs/project.md": ("docs/project.md", "```\nx\n```\n", "added"),
            "removed": ("Makefile", None, "removed"),
        }
        for name, (rel, text, bucket) in cases.items():
            with self.subTest(case=name):
                # Arrange
                self.restore()
                target = self.app / rel
                if text is None:
                    target.unlink()
                else:
                    self.write(rel, text)
                # Act
                shown = self.show()
                # Assert
                self.assertEqual((shown["state"], shown[bucket]), ("drifted", [rel]))
                self.assertIn("catalog_drifted", self.reasons(shown))
                if rel not in self.originals:
                    target.unlink()

    def test_a_new_manifest_in_a_nested_folder_is_not_drift(self):  # [spec:local-environment-catalog#S8]
        self.write("apps/web/package.json", "{}")
        self.assertEqual(self.show(None)["state"], "fresh")

    def test_a_hand_edited_catalog_is_invalid_and_its_value_is_not_echoed(self):  # [spec:local-environment-catalog#S21]
        # Arrange
        data = self.project_data()
        data["environment"]["modes"]["local"]["steps"][0]["run"] = "npm run dev --password=zz9"
        project.project_file(self.app).write_text(json.dumps(data), encoding="utf-8")
        # Act
        shown = self.show()
        # Assert
        self.assertEqual((shown["state"], shown["commands"], shown["plan_digest"]), ("invalid", [], None))
        self.assertEqual(self.reasons(shown), ["catalog_invalid"])
        self.assertIn("modes.local.steps[0].run", shown["invalid_reason"])
        self.assertNotIn("zz9", json.dumps(shown))


class WatchedFileTest(support.EnvCase):
    """What `record` fingerprints, what it skips and what drifts afterwards."""

    MODES = {"local": mode(step("node server.js"))}
    PLUGIN = "<!-- devteam:plugin rtk -->\n```bash\nrtk init\n```\n<!-- /devteam:plugin rtk -->\n"

    def setUp(self):
        super().setUp()
        self.write("README.md", "```\nnode server.js\n```\n")

    def summary(self):
        shown = self.show(None)
        return shown["state"], shown["changed"], shown["added"]

    def test_a_watched_only_file_that_cannot_count_is_skipped(self):
        outside = self.tmp / "outside.md"
        outside.write_text("```\nx\n```\n", encoding="utf-8")
        os.symlink(str(outside), str(self.app / "CLAUDE.md"))
        self.write("README.png", b"\x89PNG")
        self.write("README.pt-BR.md", "x\n")
        self.record(self.MODES)
        self.assertEqual(sorted(self.project_data()["environment"]["sources"]), ["README.md", "README.pt-BR.md"])
        self.assertEqual(self.summary()[0], "fresh")
        refused = self.record(self.MODES, sources=("README.md", "CLAUDE.md"), expect=2)
        self.assertIn("CLAUDE.md", json.dumps(refused))

    def test_devteam_blocks_do_not_drift_the_catalog(self):
        self.write("CLAUDE.md", "# P\n")
        self.record(self.MODES)
        self.write("CLAUDE.md", "# P\n\n" + self.PLUGIN)
        rule = (REPO_ROOT / "templates" / "instruction-blocks" / "pre-compact-auto-summary.md").read_text("utf-8")
        self.write("AGENTS.md", "# P\n\n" + self.PLUGIN + "\n" + rule)
        self.assertEqual(self.summary(), ("fresh", [], []))
        for text in (self.PLUGIN.replace("<!-- /devteam:plugin rtk -->\n", ""), "```\nmake up\n```\n",
                     self.PLUGIN + "```\nmake up\n```\n", self.PLUGIN.replace("rtk", "mine")):
            with self.subTest(text=text):
                self.write("CLAUDE.md", "# P\n\n" + text)
                self.assertEqual(self.summary()[1], ["CLAUDE.md"])

    def test_an_indented_fence_does_not_close_a_block(self):
        self.write("README.md", "```\nnode server.js\n    ```\nold\n```\n")
        self.record(self.MODES)
        self.write("README.md", "```\nnode server.js\n    ```\nnew\n```\n")
        self.assertEqual(self.summary()[0], "drifted")

    def test_more_secret_spellings_are_refused(self):
        for run in ("DBPASS=zz9 node x.js", "node x.js --dbpassword zz9", "node x.js --passphrase=zz9"):
            with self.subTest(run=run):
                self.record({"local": mode(step(run))}, expect=2)

    def test_another_writer_of_project_json_keeps_the_environment(self):  # [spec:local-environment-catalog#S5]
        self.record(self.MODES)
        before = self.project_data()["environment"]
        self.write("compose.yaml", "services: {}\n")
        project.set_compose_files(str(self.app), ["compose.yaml"])
        self.assertEqual(self.project_data()["environment"], before)


if __name__ == "__main__":
    unittest.main()
