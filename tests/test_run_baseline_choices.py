"""The user's choices are followed and project files that imitate them are not (ADR-0073 section 3)."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from devteam_support import requires_git_bash  # noqa: E402
from run_baseline_support import (  # noqa: E402
    seed_record, baseline_of, _Text, write_files, ORCHESTRATOR_FILE, ProjectInputsBase,
)

from devteam import bind, global_plugins, jsonio, output, prefs, providers  # noqa: E402


#: Per provider, the folder whose presence makes a bind with no ``--provider`` add it.
DETECTED_BY = {"claude": ".claude", "opencode": ".opencode", "codex": ".codex"}


def write_legacy_preferences(root):
    write_files(root, {".dev-team-agents/user-data/preferences.json": '{"orchestrator_default": true}\n'})


@requires_git_bash()
class ProjectInputsTest(ProjectInputsBase):
    """Project files a step can write and no protected path covers must not decide what is accepted."""

    def test_every_provider_has_a_case(self):
        self.assertEqual(set(DETECTED_BY), set(providers.ALL_PROVIDERS))
        self.assertEqual(set(ORCHESTRATOR_FILE), set(providers.ALL_PROVIDERS))

    def test_a_global_choice_of_the_user_is_followed(self):
        def chosen(root, project_id):
            jsonio.write_json_atomic(global_plugins.settings_path("context-mode"),
                                     {"schema": global_plugins.SCHEMA, "enabled": True, "config": {}})

        for provider in providers.ALL_PROVIDERS:
            self.require_tools(provider)
            with self.subTest(provider=provider):
                root, record, _, warned = self.settled("global-" + provider, provider, before=chosen)
                self.assert_followed(root, record, warned)
                global_plugins.settings_path("context-mode").unlink()

    def test_a_preferences_file_written_during_the_run_is_not_accepted(self):
        """The user turned the persona off; the step writes a file that turns it on again."""
        def off(root, project_id):
            prefs.set_value("orchestrator_default", "false", "9.9.8")
            bind.sync_project(project_id)

        for provider, rel in ORCHESTRATOR_FILE.items():
            if rel is None:
                continue
            self.require_tools(provider)
            with self.subTest(provider=provider):
                root, record, was, warned = self.settled(
                    "prefs-" + provider, provider, before=off, during=write_legacy_preferences)
                self.assert_refused(root, record, was, warned)
                self.assertIn(rel, warned)
                prefs.unset("orchestrator_default")

    def test_a_preference_the_user_set_between_runs_is_followed(self):
        def off(root, project_id):
            prefs.set_value("orchestrator_default", "false", "9.9.8")

        for provider in providers.ALL_PROVIDERS:
            self.require_tools(provider)
            with self.subTest(provider=provider):
                root, record, _, warned = self.settled("chosen-" + provider, provider, before=off)
                self.assert_followed(root, record, warned)
                prefs.unset("orchestrator_default")

    def test_a_provider_detected_from_a_new_folder_is_not_accepted(self):
        for provider in providers.ALL_PROVIDERS:
            self.require_tools(provider)
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                root, project_id = self.bound("detect-" + provider, provider)
                record = seed_record(root)
                was = baseline_of(record)
                for other, folder in DETECTED_BY.items():
                    if other != provider:
                        (root / folder).mkdir(exist_ok=True)
                stderr = _Text()
                bind.bind(root, emitter=output.Emitter(as_json=True, stderr=stderr))
                self.assertGreater(len(bind.read_manifest(project_id)["providers"]), 1)
                self.assertEqual(baseline_of(record), was)
                self.assertIn("folders it found in the project", stderr.text)


if __name__ == "__main__":
    unittest.main()
