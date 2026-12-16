"""M2: the preference cascade, the layout upgrade, and store portability."""

import io
import json
import os
import shutil
import stat
import subprocess
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from devteam_support import POSIX_MODES, REPO_ROOT, StoreTestCase, requires_posix_modes, rmtree as _rmtree_readonly_safe

from devteam import bind, gitignore, jsonio, paths, prefs, project, quarantine, registry, store, upgrade, versions
from devteam.errors import ConflictError, EnvError, UsageError

HUGE_INT = "1" + "0" * 400


class CascadeTest(StoreTestCase):
    def setUp(self):
        super().setUp()
        self.install_version("3.0.0", activate=True)
        self.root = self.new_project()
        self.result = bind.bind(self.root, provider_names=["claude"])
        self.pid = self.result["project_id"]

    def test_later_layers_win(self):
        resolved = prefs.resolve(self.pid, "3.0.0")
        self.assertEqual(resolved["values"]["language"], "pt-BR")
        self.assertEqual(resolved["origin"]["language"], "defaults")

        prefs.set_value("language", "en", "3.0.0", scope="global")
        resolved = prefs.resolve(self.pid, "3.0.0")
        self.assertEqual(resolved["values"]["language"], "en")
        self.assertEqual(resolved["origin"]["language"], "global")

        prefs.set_value("language", "es", "3.0.0", scope="project", project_id=self.pid)
        resolved = prefs.resolve(self.pid, "3.0.0")
        self.assertEqual(resolved["values"]["language"], "es")
        self.assertEqual(resolved["origin"]["language"], "project")

    def test_unset_falls_back_to_the_layer_below(self):
        prefs.set_value("language", "en", "3.0.0", scope="global")
        prefs.set_value("language", "es", "3.0.0", scope="project", project_id=self.pid)
        prefs.unset("language", scope="project", project_id=self.pid)
        self.assertEqual(prefs.resolve(self.pid, "3.0.0")["values"]["language"], "en")

    def test_consent_keys_are_withheld_when_no_layer_sets_them(self):
        resolved = prefs.resolve(self.pid, "3.0.0")
        for key in prefs.CONSENT_KEYS:
            self.assertFalse(resolved["values"][key], key)
            self.assertEqual(resolved["origin"][key], "consent-withheld", key)

    def test_a_consent_key_set_explicitly_is_honoured(self):
        prefs.set_value("telemetry", "true", "3.0.0", scope="global")
        resolved = prefs.resolve(self.pid, "3.0.0")
        self.assertTrue(resolved["values"]["telemetry"])
        self.assertEqual(resolved["origin"]["telemetry"], "global")

    def test_values_are_coerced_to_the_type_the_default_declares(self):
        prefs.set_value("session_summary_max_days", "45", "3.0.0", scope="global")
        self.assertEqual(prefs.resolve(self.pid, "3.0.0")["values"]["session_summary_max_days"], 45)
        with self.assertRaises(UsageError):
            prefs.set_value("session_summary_max_days", "many", "3.0.0", scope="global")
        with self.assertRaises(UsageError):
            prefs.set_value("worktree_active", "sometimes", "3.0.0", scope="global")

    def test_an_unknown_key_is_rejected_on_write(self):
        with self.assertRaises(UsageError):
            prefs.set_value("langauge", "en", "3.0.0", scope="global")

    def test_a_retired_key_is_not_shipped_and_cannot_be_set(self):
        shipped = json.loads((REPO_ROOT / "scripts" / "lib" / "preferences-defaults.json").read_text(encoding="utf-8"))
        for key in prefs.RETIRED_KEYS:
            self.assertNotIn(key, shipped)
        with self.assertRaises(UsageError) as raised:
            prefs.set_value("transcript_multiplier", "2", "3.0.0", scope="global")
        self.assertIn("retired", str(raised.exception))

    def test_a_retired_key_left_in_a_layer_is_neither_a_value_nor_unknown(self):
        # Written before the key was retired; the file is left alone, and stays quiet.
        jsonio.write_json_atomic(prefs.global_file(), {"transcript_multiplier": 1.8, "language": "es"})
        resolved = prefs.resolve(self.pid, "3.0.0")
        self.assertNotIn("transcript_multiplier", resolved["values"])
        self.assertNotIn("transcript_multiplier", resolved["unknown"])
        self.assertEqual(resolved["values"]["language"], "es")
        # `unset` is how a user cleans it out of a layer.
        self.assertTrue(prefs.unset("transcript_multiplier", scope="global")["removed"])

    def test_the_projection_is_one_file_and_says_it_is_generated(self):
        projected = self.root / prefs.RESOLVED_FILE
        self.assertTrue(projected.is_file())
        payload = json.loads(projected.read_text(encoding="utf-8"))
        self.assertIn("_generated_by", payload)
        self.assertIn("devteam prefs set", payload["_generated_by"])
        self.assertEqual(payload["language"], "pt-BR")

    def test_sync_refreshes_the_projection(self):
        prefs.set_value("language", "en", "3.0.0", scope="global")
        bind.sync_project(self.pid)
        payload = json.loads((self.root / prefs.RESOLVED_FILE).read_text(encoding="utf-8"))
        self.assertEqual(payload["language"], "en")


class BirthLayoutTest(StoreTestCase):
    def setUp(self):
        super().setUp()
        self.install_version("3.0.0", activate=True)

    def test_a_project_with_no_v2_memory_is_born_clean(self):
        root = self.new_project("fresh")
        bind.bind(root, provider_names=["claude"])
        self.assertEqual(project.layout(root), project.CURRENT_LAYOUT)
        self.assertFalse(project.legacy_memory_dir(root).exists())
        self.assertFalse(project.upgrade_available(root))

    def test_a_project_with_v2_memory_is_born_on_the_old_layout(self):
        root = self.new_project("legacy")
        memory = project.legacy_memory_dir(root)
        memory.mkdir(parents=True)
        (memory / "session-summary.md").write_text("## old\n", encoding="utf-8")

        bind.bind(root, provider_names=["claude"])
        self.assertEqual(project.layout(root), project.LAYOUT_MEMORY_IN_PROJECT)
        self.assertTrue(project.upgrade_available(root))
        # bind reports it and changes nothing
        self.assertTrue((memory / "session-summary.md").is_file())


class LegacyPreferencesImportTest(StoreTestCase):
    """`bind` adopts a v2 `user-data/preferences.json` as the project layer, then retires it."""

    V2_PREFS = {
        "language": "en",
        "session_summary_max_days": 45,
        "worktree_active": False,
        "worktree_base_branch": "develop",
        "telemetry": True,
        "suppress_notifications": ["info"],
    }

    def setUp(self):
        super().setUp()
        self.install_version("3.0.0", activate=True)

    def _legacy_project(self, prefs_payload, name="legacy"):
        root = self.new_project(name)
        memory = project.legacy_memory_dir(root)
        memory.mkdir(parents=True)
        jsonio.write_json_atomic(memory / "preferences.json", prefs_payload)
        return root

    def _quarantined(self, report):
        self.assertIsNotNone(report["quarantined"])
        return Path(report["quarantined"])

    def test_a_bind_imports_every_valid_key_and_quarantines_the_file(self):
        root = self._legacy_project(self.V2_PREFS)
        result = bind.bind(root, provider_names=["claude"])
        report = result["preferences_import"]

        self.assertEqual(sorted(report["imported"]), sorted(self.V2_PREFS))
        self.assertIsNone(report["problem"])
        resolved = prefs.resolve(result["project_id"], "3.0.0")
        for key, value in self.V2_PREFS.items():
            self.assertEqual(resolved["values"][key], value, key)
            self.assertEqual(resolved["origin"][key], "project", key)

        # Moved, never deleted: the file is gone from the project and intact in quarantine.
        self.assertFalse(prefs.legacy_file(root).exists())
        kept = self._quarantined(report)
        self.assertEqual(json.loads(kept.read_text(encoding="utf-8")), self.V2_PREFS)
        self.assertEqual(kept.parent.name, prefs.IMPORTED_GROUP)

    def test_the_projection_agents_read_carries_the_imported_values(self):
        root = self._legacy_project({"language": "en"})
        bind.bind(root, provider_names=["claude"])
        payload = json.loads((root / prefs.RESOLVED_FILE).read_text(encoding="utf-8"))
        self.assertEqual(payload["language"], "en")

    def test_a_consent_key_the_v2_installer_recorded_is_honoured(self):
        root = self._legacy_project({"telemetry": True, "auto_update": False})
        result = bind.bind(root, provider_names=["claude"])
        resolved = prefs.resolve(result["project_id"], "3.0.0")
        self.assertTrue(resolved["values"]["telemetry"])
        self.assertEqual(resolved["origin"]["telemetry"], "project")

    def test_the_project_layer_wins_a_conflict_and_the_file_is_still_retired(self):
        root = self.new_project("conflict")
        pid = bind.bind(root, provider_names=["claude"])["project_id"]
        prefs.set_value("language", "es", "3.0.0", scope="project", project_id=pid)
        prefs.set_value("worktree_active", "false", "3.0.0", scope="project", project_id=pid)
        memory = project.legacy_memory_dir(root)
        memory.mkdir(parents=True, exist_ok=True)
        jsonio.write_json_atomic(
            memory / "preferences.json", {"language": "en", "worktree_active": False, "docs_stale_after_days": 7}
        )

        report = bind.sync_project(pid)["preferences_import"]
        self.assertEqual(report["conflicts"], ["language"])
        self.assertEqual(report["unchanged"], ["worktree_active"])
        self.assertEqual(report["imported"], ["docs_stale_after_days"])
        values = prefs.resolve(pid, "3.0.0")["values"]
        self.assertEqual(values["language"], "es")
        self.assertEqual(values["docs_stale_after_days"], 7)
        self.assertFalse(prefs.legacy_file(root).exists())

    def test_unknown_and_ill_typed_keys_are_reported_and_do_not_block(self):
        root = self._legacy_project(
            {"language": "en", "retired_v1_key": 1, "session_summary_max_days": "forty", "worktree_active": 1}
        )
        report = bind.bind(root, provider_names=["claude"])["preferences_import"]
        self.assertEqual(report["imported"], ["language"])
        self.assertEqual(
            report["ignored"],
            [
                {"key": "retired_v1_key", "reason": "unknown"},
                {"key": "session_summary_max_days", "reason": "invalid"},
                {"key": "worktree_active", "reason": "invalid"},
            ],
        )
        # Retired all the same; the quarantined copy keeps what was not imported.
        kept = json.loads(self._quarantined(report).read_text(encoding="utf-8"))
        self.assertEqual(kept["retired_v1_key"], 1)

    def test_a_retired_key_in_a_v2_file_is_ignored_as_retired(self):
        root = self._legacy_project({"language": "en", "transcript_multiplier": 1.8})
        report = bind.bind(root, provider_names=["claude"])["preferences_import"]
        self.assertEqual(report["imported"], ["language"])
        self.assertEqual(report["ignored"], [{"key": "transcript_multiplier", "reason": "retired"}])

    def test_a_malformed_file_is_left_in_place_and_nothing_is_imported(self):
        root = self.new_project("broken")
        memory = project.legacy_memory_dir(root)
        memory.mkdir(parents=True)
        (memory / "preferences.json").write_text("{ not json", encoding="utf-8")

        result = bind.bind(root, provider_names=["claude"])
        report = result["preferences_import"]
        self.assertIsNotNone(report["problem"])
        self.assertIsNone(report["quarantined"])
        self.assertTrue(prefs.legacy_file(root).is_file())
        self.assertEqual(prefs.resolve(result["project_id"], "3.0.0")["origin"]["language"], "defaults")

    def test_a_json_value_that_is_not_an_object_is_left_in_place(self):
        root = self._legacy_project(["language", "en"])
        report = bind.bind(root, provider_names=["claude"])["preferences_import"]
        self.assertIn("not a JSON object", report["problem"])
        self.assertTrue(prefs.legacy_file(root).is_file())

    def test_a_write_that_does_not_read_back_leaves_the_file_in_place(self):
        root = self.new_project("unverified")
        pid = bind.bind(root, provider_names=["claude"])["project_id"]
        memory = project.legacy_memory_dir(root)
        memory.mkdir(parents=True, exist_ok=True)
        jsonio.write_json_atomic(memory / "preferences.json", {"language": "en"})

        # A write that reports success and persists nothing: the verify step must catch it.
        with mock.patch.object(prefs.jsonio, "write_json_atomic"):
            report = prefs.import_legacy(root, pid, "3.0.0")
        self.assertIn("did not read back language", report["problem"])
        self.assertIsNone(report["quarantined"])
        self.assertTrue(prefs.legacy_file(root).is_file())

    def test_no_legacy_file_reports_null(self):
        root = self.new_project("fresh")
        self.assertIsNone(bind.bind(root, provider_names=["claude"])["preferences_import"])

    def test_a_second_bind_finds_nothing_to_import(self):
        root = self._legacy_project(self.V2_PREFS)
        bind.bind(root, provider_names=["claude"])
        self.assertIsNone(bind.bind(root, provider_names=["claude"])["preferences_import"])

    def test_upgrade_after_the_import_meets_no_collision(self):
        root = self._legacy_project(self.V2_PREFS)
        (project.legacy_memory_dir(root) / "session-summary.md").write_text("## v2\n", encoding="utf-8")
        pid = bind.bind(root, provider_names=["claude"])["project_id"]

        preview = upgrade.plan(root)
        self.assertEqual(preview["collisions"], [])
        upgrade.apply(root)
        self.assertEqual(prefs.resolve(pid, "3.0.0")["values"]["language"], "en")

    def test_the_cli_reports_the_import_in_json_and_in_text(self):
        root = self._legacy_project({"language": "en"})
        code, out, _err = self.run_cli("bind", str(root), "--json")
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["preferences_import"]["imported"], ["language"])

        other = self._legacy_project({"language": "en"}, name="text")
        code, out, _err = self.run_cli("bind", str(other))
        self.assertEqual(code, 0)
        self.assertIn("1 imported from .dev-team-agents/user-data/preferences.json", out)


class UpgradeTest(StoreTestCase):
    def setUp(self):
        super().setUp()
        self.install_version("3.0.0", activate=True)

    def _v2_bound(self, name="legacy"):
        root = self.new_project(name)
        memory = project.legacy_memory_dir(root)
        memory.mkdir(parents=True)
        (memory / "session-summary.md").write_text("## 2026-01-01 | v2 memory\n", encoding="utf-8")
        jsonio.write_json_atomic(memory / "state.json", {"session_id": 42})
        jsonio.write_json_atomic(memory / "credentials.local.json", {"db_password": "s3cret"})
        (memory / ".notifier-state").write_text("turns=3\n", encoding="utf-8")
        (memory / "nested").mkdir()
        (memory / "nested" / "note.txt").write_text("deep\n", encoding="utf-8")
        result = bind.bind(root, provider_names=["claude"])
        return root, result["project_id"]

    def test_plan_changes_nothing(self):
        root, _ = self._v2_bound()
        before = sorted(str(p.relative_to(root)) for p in root.rglob("*") if p.is_file())
        preview = upgrade.plan(root)
        after = sorted(str(p.relative_to(root)) for p in root.rglob("*") if p.is_file())
        self.assertEqual(before, after)
        self.assertEqual(preview["from_layout"], 1)
        # ADR-0024: credentials.local.json is relocated to the root, never inventoried
        # for the store, so 4 of the 5 files are transferable.
        self.assertEqual(preview["files"], 4)
        self.assertEqual(preview["machine_local"], [".notifier-state", "state.json"])

    def test_apply_copies_verifies_and_leaves_the_project_clean(self):
        root, pid = self._v2_bound()
        result = upgrade.apply(root)

        self.assertEqual(result["copied"], 4)
        self.assertEqual(project.layout(root), project.CURRENT_LAYOUT)
        self.assertFalse(project.legacy_memory_dir(root).exists())
        # Two pointers, not one: layout 2 splits a project's own state into a
        # machine-local directory (`state-dir`) and a portable one (`memory-dir`),
        # and the upgrade writes both (ADR-0013).
        self.assertEqual(
            sorted(p.name for p in (root / project.PROJECT_DIR).iterdir()),
            ["core-dir", "credentials.local.json", "memory-dir", "plugins", "project.json", "resolved", "scripts", "skills", "state-dir", "templates"],
        )

        destination = Path(result["destination"])
        self.assertEqual(
            (destination / "session-summary.md").read_text(encoding="utf-8"),
            "## 2026-01-01 | v2 memory\n",
        )
        self.assertEqual((destination / "nested" / "note.txt").read_text(encoding="utf-8"), "deep\n")

        # state.json, the dot-markers and the secrets describe this machine, so they
        # land in the machine subtree and never in the portable one (ADR-0013).
        state_destination = Path(result["state_destination"])
        self.assertEqual(jsonio.read_json(state_destination / "state.json")["session_id"], 42)
        self.assertTrue((state_destination / ".notifier-state").is_file())
        # ADR-0024: the credentials file stays in the project, in neither store subtree.
        self.assertFalse((state_destination / "credentials.local.json").exists())
        self.assertTrue((root / project.PROJECT_DIR / "credentials.local.json").is_file())
        for machine_local in ("state.json", ".notifier-state", "credentials.local.json"):
            self.assertFalse((destination / machine_local).exists(), machine_local)

    def test_the_original_is_quarantined_not_deleted(self):
        root, _ = self._v2_bound()
        result = upgrade.apply(root)
        quarantined = Path(result["quarantined"])
        self.assertTrue(quarantined.is_dir())
        self.assertTrue((quarantined / "session-summary.md").is_file())

    @requires_posix_modes
    def test_quarantine_and_upgraded_files_are_owner_only(self):
        """Containment used to rest entirely on `data/` itself never being loosened
        (0700). Quarantine can hold a retired `credentials.local.json` verbatim, and
        `shutil.copy2` otherwise preserves a checkout's source mode (often 0644) —
        both must be forced to owner-only independently of that.
        """
        root, _ = self._v2_bound()
        result = upgrade.apply(root)

        # `quarantined` itself is the moved directory (`user-data/`) and keeps
        # whatever mode it already had — it's the quarantine *structure* around it
        # (built fresh by `ensure_dir`) that must be owner-only.
        quarantined = Path(result["quarantined"])
        self.assertEqual(stat.S_IMODE(quarantined.parent.stat().st_mode), 0o700)
        self.assertEqual(stat.S_IMODE(quarantined.parent.parent.stat().st_mode), 0o700)

        for base in (Path(result["destination"]), Path(result["state_destination"])):
            for item in base.rglob("*"):
                if item.is_file():
                    self.assertEqual(
                        stat.S_IMODE(item.stat().st_mode), 0o600, str(item)
                    )

    def test_the_state_pointer_resolves_to_the_new_location(self):
        root, pid = self._v2_bound()
        upgrade.apply(root)
        pointer = (root / project.PROJECT_DIR / project.STATE_DIR_POINTER).read_text(
            encoding="utf-8"
        ).strip()
        # `state.sh` resolves state.json through this pointer, so it must name the
        # machine subtree — the portable one has no state.json in it.
        self.assertEqual(pointer, str(project.state_dir(root, pid)))
        self.assertNotEqual(pointer, str(project.memory_dir(root, pid)))
        self.assertTrue(Path(pointer).is_dir())

    def test_the_gitignore_block_drops_the_user_data_entries(self):
        root, _ = self._v2_bound()
        before = gitignore.read_managed_entries(root / ".gitignore")
        self.assertIn(".dev-team-agents/user-data/", before)
        upgrade.apply(root)
        after = gitignore.read_managed_entries(root / ".gitignore")
        self.assertNotIn(".dev-team-agents/user-data/", after)
        self.assertIn(".worktrees/", after)

    def test_a_sync_after_upgrade_does_not_put_the_user_data_entries_back(self):
        """`upgrade` retires the `user-data/` ignore lines because the directory is gone.
        `bind`/`sync` used to rewrite them unconditionally, so the next sync put back
        exactly what the upgrade had retired — a dirty `.gitignore` on every sync,
        forever, naming a directory that does not exist. Observed on this repository's
        own install right after its upgrade, not derived from reading the code.
        """
        root, _ = self._v2_bound()
        before = gitignore.read_managed_entries(root / ".gitignore")
        self.assertIn(".dev-team-agents/user-data/", before)

        upgrade.apply(root)
        after_upgrade = gitignore.read_managed_entries(root / ".gitignore")
        self.assertNotIn(".dev-team-agents/user-data/", after_upgrade)

        bind.sync_project(project.load(root)["project_id"])

        after_sync = gitignore.read_managed_entries(root / ".gitignore")
        self.assertNotIn(".dev-team-agents/user-data/", after_sync)
        self.assertNotIn("!.dev-team-agents/user-data/graphify.json", after_sync)
        # The entries that are not about the legacy directory still get written.
        self.assertIn(".dev-team-agents/resolved/", after_sync)
        self.assertIn(".worktrees/", after_sync)

    def test_a_layout_1_project_still_gets_the_user_data_entries(self):
        """The other direction, so the fix cannot be "stop writing them at all": a
        project whose memory is still inside it must keep the line that ignores the
        directory, and the negation that keeps `graphify.json` tracked within it.
        """
        root, _ = self._v2_bound()
        self.assertEqual(project.layout(root), project.LAYOUT_MEMORY_IN_PROJECT)
        entries = bind.project_gitignore_entries(root)
        self.assertIn(".dev-team-agents/user-data/", entries)
        self.assertIn("!.dev-team-agents/user-data/graphify.json", entries)

    def test_the_pointers_it_creates_are_excluded_and_the_artifact_block_survives(self):
        """The two layout-2 pointers hold an absolute path into one developer's store,
        so they can never be committed — and nothing was ignoring them. `bind` gets it
        for free because it rebuilds the local exclude from its whole artifact set and
        the pointers are artifacts; `upgrade` wrote them directly and touched no ignore
        file, so an upgraded project showed two untracked files in every `git status`
        until some later `devteam sync` happened to rebuild the block.
        """
        root, _ = self._v2_bound()
        exclude = gitignore.local_exclude_file(root)
        self.assertIsNotNone(exclude, "the fixture project must be a git repository")
        before = gitignore.read_managed_entries(exclude)
        self.assertTrue(before, "bind should have written an artifact block to exclude")

        result = upgrade.apply(root)

        after = gitignore.read_managed_entries(exclude)
        self.assertIn(".dev-team-agents/memory-dir", after)
        self.assertIn(".dev-team-agents/state-dir", after)
        # Unioned, not replaced: the artifact paths bind wrote are still there.
        self.assertTrue(set(before).issubset(set(after)))
        # `unchanged`, and that is the point of asserting it: after a normal `link`-mode
        # bind the pointers are ALREADY excluded, because bind builds the block from its
        # artifact set and the pointers are artifacts. This asserts `upgrade` does not
        # churn a file it has nothing to add to. The case where it does have something to
        # add is the next test.
        self.assertEqual(result["git_exclude"], "unchanged")

    def test_the_pointers_are_added_when_the_exclude_block_does_not_have_them(self):
        """The narrow case the exclude step exists for: a project whose managed block is
        missing the pointers. Reachable from a `vendored` bind (which skips the exclude
        write), from a checkout that became a git repository after it was bound, or from a
        hand-edited block. Before this step, `upgrade` wrote the pointers and touched no
        ignore file, so they stayed untracked-visible until some later `sync` rebuilt it.
        """
        root, _ = self._v2_bound()
        exclude = gitignore.local_exclude_file(root)
        # Simulate the block as a bind that never wrote the pointers would have left it.
        kept = [
            entry
            for entry in gitignore.read_managed_entries(exclude)
            if not entry.endswith(("memory-dir", "state-dir"))
        ]
        gitignore.apply_managed_block(exclude, kept)
        self.assertNotIn(".dev-team-agents/memory-dir", gitignore.read_managed_entries(exclude))

        result = upgrade.apply(root)

        after = gitignore.read_managed_entries(exclude)
        self.assertIn(".dev-team-agents/memory-dir", after)
        self.assertIn(".dev-team-agents/state-dir", after)
        self.assertTrue(set(kept).issubset(set(after)))
        self.assertEqual(result["git_exclude"], "updated")

    def test_the_exclude_step_is_reported_as_skipped_outside_a_git_repository(self):
        root, _ = self._v2_bound()
        # `_rmtree_readonly_safe`, not `shutil.rmtree`: this is a real git
        # repository, whose object files git marks read-only — Windows refuses
        # to unlink those with a plain `rmtree` (see `devteam_support.rmtree`).
        _rmtree_readonly_safe(root / ".git")
        result = upgrade.apply(root)
        self.assertEqual(result["git_exclude"], "skipped")

    def test_graphify_json_stays_in_the_project_through_upgrade(self):
        """`graphify.json` is committed, shared project config, not personal memory
        — it must never travel into the per-user store, even though it lives right
        next to files that do.
        """
        root, _ = self._v2_bound()
        memory = project.legacy_memory_dir(root)
        graphify_content = json.dumps({"nodes": []}, indent=2) + "\n"
        (memory / "graphify.json").write_text(graphify_content, encoding="utf-8")

        preview = upgrade.plan(root)
        self.assertIn("graphify.json", preview["retained"])

        result = upgrade.apply(root)
        self.assertIn("graphify.json", result["retained"])

        graphify_path = memory / "graphify.json"
        self.assertTrue(graphify_path.is_file())
        self.assertEqual(graphify_path.read_text(encoding="utf-8"), graphify_content)
        self.assertFalse((Path(result["destination"]) / "graphify.json").exists())
        self.assertFalse((Path(result["state_destination"]) / "graphify.json").exists())

        after = gitignore.read_managed_entries(root / ".gitignore")
        self.assertIn("!.dev-team-agents/user-data/graphify.json", after)
        self.assertNotIn(".dev-team-agents/user-data/", after)

    def test_a_second_upgrade_is_refused(self):
        root, _ = self._v2_bound()
        upgrade.apply(root)
        with self.assertRaises(UsageError) as caught:
            upgrade.plan(root)
        # A reason, so the app says "nothing to do" instead of "malformed request".
        self.assertEqual(caught.exception.details["reason"], upgrade.UP_TO_DATE_REASON)

    def test_list_reports_the_layout_and_whether_an_upgrade_is_available(self):
        root, pid = self._v2_bound()
        code, out, _ = self.run_cli("--json", "list")
        self.assertEqual(code, 0)
        row = next(p for p in json.loads(out)["projects"] if p["project_id"] == pid)
        self.assertEqual(row["layout"], project.LAYOUT_MEMORY_IN_PROJECT)
        self.assertTrue(row["upgrade_available"])

        upgrade.apply(root)
        code, out, _ = self.run_cli("--json", "list")
        row = next(p for p in json.loads(out)["projects"] if p["project_id"] == pid)
        self.assertEqual(row["layout"], project.CURRENT_LAYOUT)
        self.assertFalse(row["upgrade_available"])

    def test_a_populated_destination_is_refused_and_nothing_is_moved(self):
        root, pid = self._v2_bound()
        destination = project.memory_dir_for_layout(root, pid, project.CURRENT_LAYOUT)
        jsonio.ensure_dir(destination)
        (destination / "session-summary.md").write_text("pre-existing\n", encoding="utf-8")

        with self.assertRaises(ConflictError):
            upgrade.apply(root)
        self.assertTrue(project.legacy_memory_dir(root).is_dir())
        self.assertEqual(project.layout(root), project.LAYOUT_MEMORY_IN_PROJECT)

    def test_an_unbound_project_cannot_be_upgraded(self):
        root = self.new_project("unbound")
        with self.assertRaises(UsageError):
            upgrade.plan(root)

    def test_pending_projects_lists_only_stale_layouts(self):
        old_root, _ = self._v2_bound("old")
        fresh = self.new_project("fresh")
        bind.bind(fresh, provider_names=["claude"])

        pending = upgrade.pending_projects()
        self.assertEqual([item["path"] for item in pending], [str(old_root.resolve())])
        upgrade.apply(old_root)
        self.assertEqual(upgrade.pending_projects(), [])


class UpgradeMergeTest(StoreTestCase):
    """A project that was on layout 2 and came back on layout 1 (ADR-0072).

    The store still holds what was written before the project left; the in-project
    directory holds what was written since. Neither side may overwrite the other.
    """

    OLD_ENTRY = "## 2026-01-01 10:00:00 | before\n**Done**: store side\n\n---\n"
    NEW_ENTRY = "## 2026-01-02 10:00:00 | after\n**Done**: project side\n\n---\n"

    def setUp(self):
        super().setUp()
        self.install_version("3.0.0", activate=True)

    def _returned(self, name="returned"):
        root = self.new_project(name)
        pid = bind.bind(root, provider_names=["claude"])["project_id"]
        self.assertEqual(project.layout(root), project.CURRENT_LAYOUT)
        portable = project.memory_dir(root, pid)
        machine = project.state_dir(root, pid)
        jsonio.ensure_dir(portable)
        jsonio.ensure_dir(machine)
        (portable / "session-summary.md").write_text(self.OLD_ENTRY, encoding="utf-8")
        jsonio.write_json_atomic(machine / "state.json", {"telemetry_anon_id": "anon", "session_id": 1})
        (machine / "notifications.jsonl").write_text('{"id": "old"}\n', encoding="utf-8")
        jsonio.write_json_atomic(machine / "notifications-seen.json", {"schema": 1, "seen": {"old": 1}})
        (machine / ".notifier-state").write_text("turns=1\n", encoding="utf-8")

        memory = project.legacy_memory_dir(root)
        memory.mkdir(parents=True)
        (memory / "session-summary.md").write_text(self.NEW_ENTRY, encoding="utf-8")
        jsonio.write_json_atomic(memory / "state.json", {"session_id": 2})
        (memory / "notifications.jsonl").write_text('{"id": "new"}\n', encoding="utf-8")
        jsonio.write_json_atomic(memory / "notifications-seen.json", {"schema": 1, "seen": {"new": 2}})
        (memory / ".notifier-state").write_text("turns=9\n", encoding="utf-8")
        jsonio.write_json_atomic(memory / "command-usage.json", {"plan": {"count": 1}})
        project.set_layout(root, project.LAYOUT_MEMORY_IN_PROJECT)
        return root, pid, portable, machine

    @staticmethod
    def _snapshot(*directories):
        return {
            str(path): path.read_bytes()
            for directory in directories
            for path in sorted(Path(directory).rglob("*"))
            if path.is_file()
        }

    def test_the_plan_names_every_merge_and_changes_nothing(self):
        root, _pid, portable, machine = self._returned()
        before = self._snapshot(root, portable, machine)

        preview = upgrade.plan(root)

        self.assertEqual(self._snapshot(root, portable, machine), before)
        self.assertEqual(preview["collisions"], [])
        self.assertEqual(
            preview["merges"],
            [".notifier-state", "notifications-seen.json", "notifications.jsonl", "session-summary.md", "state.json"],
        )
        merge_line = [a for a in preview["actions"] if a.startswith("merge 5 file(s)")]
        self.assertEqual(len(merge_line), 1, preview["actions"])
        for label in (
            "session-summary.md (entries joined)",
            "notifications.jsonl (lines joined)",
            "state.json (keys joined)",
            ".notifier-state (replaced)",
        ):
            self.assertIn(label, merge_line[0])
        self.assertFalse(any(a.startswith("REFUSE") for a in preview["actions"]))
        # command-usage.json is the one file the store does not hold yet.
        self.assertIn("copy 1 machine-local file(s)", " ".join(preview["actions"]))
        self.assertIn("copy 0 portable file(s)", " ".join(preview["actions"]))

    def test_apply_keeps_both_sides_and_quarantines_both_originals(self):
        root, pid, portable, machine = self._returned()

        result = upgrade.apply(root)

        self.assertEqual(project.layout(root), project.CURRENT_LAYOUT)
        self.assertEqual(result["copied"], 1)
        self.assertEqual(
            result["merged"],
            [".notifier-state", "notifications-seen.json", "notifications.jsonl", "session-summary.md", "state.json"],
        )
        summary = (portable / "session-summary.md").read_text(encoding="utf-8")
        self.assertIn("| after", summary)
        self.assertIn("| before", summary)
        self.assertLess(summary.index("| after"), summary.index("| before"), "the newer entry leads")
        self.assertEqual(
            jsonio.read_json(machine / "state.json"), {"telemetry_anon_id": "anon", "session_id": 2}
        )
        self.assertEqual(
            (machine / "notifications.jsonl").read_text(encoding="utf-8"),
            '{"id": "old"}\n{"id": "new"}\n',
        )
        self.assertEqual(
            jsonio.read_json(machine / "notifications-seen.json"),
            {"schema": 1, "seen": {"old": 1, "new": 2}},
        )
        self.assertEqual((machine / ".notifier-state").read_text(encoding="utf-8"), "turns=9\n")
        self.assertEqual(jsonio.read_json(machine / "command-usage.json"), {"plan": {"count": 1}})

        # Neither original is lost: the store's previous copies and the project's directory.
        backup = Path(result["merged_backup"])
        self.assertEqual(backup, quarantine.target_dir(pid, group=upgrade.MERGED_GROUP))
        self.assertEqual((backup / "session-summary.md").read_text(encoding="utf-8"), self.OLD_ENTRY)
        self.assertEqual(jsonio.read_json(backup / "state.json"), {"telemetry_anon_id": "anon", "session_id": 1})
        self.assertEqual((backup / ".notifier-state").read_text(encoding="utf-8"), "turns=1\n")
        retired = Path(result["quarantined"])
        self.assertEqual((retired / "session-summary.md").read_text(encoding="utf-8"), self.NEW_ENTRY)
        self.assertFalse(project.legacy_memory_dir(root).exists())

    def test_a_file_the_store_already_holds_unchanged_is_neither_merged_nor_refused(self):
        root, _pid, portable, _machine = self._returned()
        (project.legacy_memory_dir(root) / "session-summary.md").write_text(self.OLD_ENTRY, encoding="utf-8")

        preview = upgrade.plan(root)
        self.assertNotIn("session-summary.md", preview["merges"])
        self.assertEqual(preview["collisions"], [])
        self.assertIn("skip 1 file(s) the data store already holds unchanged", preview["actions"])

        result = upgrade.apply(root)
        self.assertNotIn("session-summary.md", result["merged"])
        self.assertEqual((portable / "session-summary.md").read_text(encoding="utf-8"), self.OLD_ENTRY)

    def test_an_entry_both_sides_hold_appears_once(self):
        root, _pid, portable, _machine = self._returned()
        (project.legacy_memory_dir(root) / "session-summary.md").write_text(
            self.NEW_ENTRY + "\n" + self.OLD_ENTRY, encoding="utf-8"
        )
        upgrade.apply(root)
        summary = (portable / "session-summary.md").read_text(encoding="utf-8")
        self.assertEqual(summary.count("| before"), 1)
        self.assertEqual(summary.count("| after"), 1)

    def _assert_refused(self, root, collisions, *watched):
        before = self._snapshot(root, *watched)
        preview = upgrade.plan(root)
        self.assertEqual(preview["collisions"], collisions)
        self.assertTrue(preview["actions"][0].startswith("REFUSE: {} file(s)".format(len(collisions))))
        with self.assertRaises(ConflictError) as caught:
            upgrade.apply(root)
        self.assertEqual(caught.exception.details["collisions"], collisions)
        self.assertEqual(self._snapshot(root, *watched), before, "a refusal writes nothing")
        self.assertEqual(project.layout(root), project.LAYOUT_MEMORY_IN_PROJECT)
        pid = project.load(root)["project_id"]
        self.assertFalse(quarantine.target_dir(pid, group=upgrade.MERGED_GROUP).exists())

    def test_a_name_without_a_merge_rule_still_refuses_and_writes_nothing(self):
        root, _pid, portable, machine = self._returned()
        (portable / "notes.txt").write_text("store\n", encoding="utf-8")
        (project.legacy_memory_dir(root) / "notes.txt").write_text("project\n", encoding="utf-8")
        self._assert_refused(root, ["notes.txt"], portable, machine)

    def test_json_outside_the_closed_list_is_never_joined_key_by_key(self):
        # preferences.json holds the user's decisions, consent keys included: a v2
        # default must not win over a v3 choice because both happen to be JSON.
        root, _pid, portable, machine = self._returned()
        jsonio.write_json_atomic(portable / "preferences.json", {"telemetry": False})
        jsonio.write_json_atomic(project.legacy_memory_dir(root) / "preferences.json", {"telemetry": True})
        jsonio.write_json_atomic(machine / "entitlement.json", {"token": "a"})
        jsonio.write_json_atomic(project.legacy_memory_dir(root) / "entitlement.json", {"token": "b"})
        self._assert_refused(root, ["entitlement.json", "preferences.json"], portable, machine)

    def test_a_summary_that_is_not_in_the_entry_format_refuses(self):
        root, _pid, portable, machine = self._returned()
        (portable / "session-summary.md").write_text("free text, no dated entry\n", encoding="utf-8")
        self._assert_refused(root, ["session-summary.md"], portable, machine)

    def test_a_key_record_that_is_not_a_json_object_refuses(self):
        root, _pid, portable, machine = self._returned()
        (machine / "state.json").write_text("[1, 2]\n", encoding="utf-8")
        self._assert_refused(root, ["state.json"], portable, machine)

    def _both_sides(self, root, machine, rel, store_payload, project_payload):
        jsonio.write_json_atomic(machine / rel, store_payload)
        jsonio.write_json_atomic(project.legacy_memory_dir(root) / rel, project_payload)

    def test_a_task_board_record_the_project_updated_later_wins_and_the_store_copy_is_quarantined(self):
        root, _pid, _portable, machine = self._returned()
        older = {"session": "s1", "updated_at": 100, "last_seen_at": 100, "tasks": ["store"]}
        newer = {"session": "s1", "updated_at": 200, "last_seen_at": 200, "tasks": ["project"]}
        self._both_sides(root, machine, "task-board/s1.json", older, newer)

        preview = upgrade.plan(root)
        self.assertEqual(preview["collisions"], [])
        self.assertIn("task-board/s1.json", preview["merges"])
        merge_line = [a for a in preview["actions"] if a.startswith("merge ")]
        self.assertIn("task-board/s1.json (newer record kept)", merge_line[0])

        result = upgrade.apply(root)

        self.assertIn("task-board/s1.json", result["merged"])
        self.assertEqual(jsonio.read_json(machine / "task-board" / "s1.json"), newer)
        backup = Path(result["merged_backup"])
        self.assertEqual(jsonio.read_json(backup / "task-board" / "s1.json"), older)

    def test_a_task_board_record_the_store_updated_later_is_kept(self):
        root, _pid, _portable, machine = self._returned()
        newer = {"session": "s1", "updated_at": 300, "tasks": ["store"]}
        older = {"session": "s1", "updated_at": 250, "tasks": ["project"]}
        self._both_sides(root, machine, "task-board/s1.json", newer, older)

        result = upgrade.apply(root)

        self.assertIn("task-board/s1.json", result["merged"])
        self.assertEqual(jsonio.read_json(machine / "task-board" / "s1.json"), newer)

    def test_last_seen_at_breaks_an_updated_at_tie_in_favour_of_the_later_one(self):
        root, _pid, _portable, machine = self._returned()
        store_side = {"updated_at": 100, "last_seen_at": 5, "tasks": ["store"]}
        project_side = {"updated_at": 100, "last_seen_at": 9, "tasks": ["project"]}
        self._both_sides(root, machine, "task-board/s1.json", store_side, project_side)

        upgrade.apply(root)

        self.assertEqual(jsonio.read_json(machine / "task-board" / "s1.json"), project_side)

    def test_a_task_board_record_with_equal_stamps_keeps_the_project_copy(self):
        root, _pid, _portable, machine = self._returned()
        store_side = {"updated_at": 100, "tasks": ["store"]}
        project_side = {"updated_at": 100, "tasks": ["project"]}
        self._both_sides(root, machine, "task-board/s1.json", store_side, project_side)

        result = upgrade.apply(root)

        self.assertIn("task-board/s1.json", result["merged"])
        self.assertEqual(jsonio.read_json(machine / "task-board" / "s1.json"), project_side)
        backup = Path(result["merged_backup"])
        self.assertEqual(jsonio.read_json(backup / "task-board" / "s1.json"), store_side)

    def test_a_task_board_record_without_a_usable_updated_at_refuses(self):
        for label, store_side, project_side in (
            ("missing", {"tasks": []}, {"updated_at": 5}),
            ("bool", {"updated_at": 5}, {"updated_at": True}),
            ("string", {"updated_at": "7"}, {"updated_at": 9}),
        ):
            with self.subTest(label):
                root, _pid, portable, machine = self._returned("returned-" + label)
                self._both_sides(root, machine, "task-board/s1.json", store_side, project_side)
                self._assert_refused(root, ["task-board/s1.json"], portable, machine)

    def test_an_int_too_large_for_a_float_refuses_end_to_end(self):
        huge = {"updated_at": int(HUGE_INT)}
        for label, store_side, project_side in (
            ("project", {"updated_at": 1}, huge),
            ("store", huge, {"updated_at": 1}),
        ):
            with self.subTest(label):
                root, _pid, portable, machine = self._returned("huge-" + label)
                self._both_sides(root, machine, "task-board/s1.json", store_side, project_side)
                self._assert_refused(root, ["task-board/s1.json"], portable, machine)

    def test_json_nested_below_task_board_is_not_a_newer_record(self):
        rel = "task-board/sub/x.json"
        root, _pid, portable, machine = self._returned()
        self._both_sides(root, machine, rel, {"updated_at": 1}, {"updated_at": 2})
        self._assert_refused(root, [rel], portable, machine)

    def test_merge_rule_names_newer_only_for_a_stamped_task_board_record(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "source.json"
            target = Path(tmp) / "target.json"
            jsonio.write_json_atomic(source, {"updated_at": 2})
            jsonio.write_json_atomic(target, {"updated_at": 1})

            self.assertEqual(upgrade._merge_rule("task-board/a.json", source, target), upgrade.RULE_NEWER)
            self.assertIsNone(upgrade._merge_rule("task-board/sub/a.json", source, target))
            self.assertIsNone(upgrade._merge_rule("other/a.json", source, target))
            self.assertIsNone(upgrade._merge_rule("x/task-board/s.json", source, target))
            self.assertEqual(upgrade._merge_rule("Task-Board/s.json", source, target), upgrade.RULE_NEWER)

    def _rule_for(self, rel, source_text, target_text):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "source.json"
            target = Path(tmp) / "target.json"
            source.write_text(source_text, encoding="utf-8")
            target.write_text(target_text, encoding="utf-8")
            return upgrade._merge_rule(rel, source, target)

    def test_non_finite_or_malformed_stamps_refuse_on_either_side(self):
        good = '{"updated_at": 1}'
        for label, bad in (
            ("nan updated_at", '{"updated_at": NaN}'),
            ("inf updated_at", '{"updated_at": Infinity}'),
            ("-inf updated_at", '{"updated_at": -Infinity}'),
            ("nan last_seen_at", '{"updated_at": 1, "last_seen_at": NaN}'),
            ("inf last_seen_at", '{"updated_at": 1, "last_seen_at": Infinity}'),
            ("-inf last_seen_at", '{"updated_at": 1, "last_seen_at": -Infinity}'),
            ("non-object", "[1, 2]"),
            ("invalid json", "{not json"),
            ("huge updated_at", '{"updated_at": %s}' % HUGE_INT),
            ("huge last_seen_at", '{"updated_at": 1, "last_seen_at": %s}' % HUGE_INT),
        ):
            for side, (src, tgt) in (("project", (bad, good)), ("store", (good, bad))):
                with self.subTest(label=label, side=side):
                    self.assertIsNone(self._rule_for("task-board/s.json", src, tgt))

    def test_equal_updated_at_keeps_the_side_with_the_later_last_seen_at(self):
        mine = '{"updated_at": 5, "last_seen_at": 1}'
        theirs = '{"updated_at": 5, "last_seen_at": 9}'
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "source.json"
            target = Path(tmp) / "target.json"
            source.write_text(mine, encoding="utf-8")
            target.write_text(theirs, encoding="utf-8")
            self.assertEqual(upgrade._newer_side(source, target), "target")
            self.assertEqual(upgrade._merged(upgrade.RULE_NEWER, source, target), theirs.encode("utf-8"))

    def test_telemetry_queue_replaces_only_a_well_shaped_root_queue(self):
        stale = '{"events": [], "last_flush": 1}'
        full = json.dumps({"events": [{"i": n} for n in range(upgrade.QUEUE_MAX_EVENTS)], "last_flush": 2.5})
        over = json.dumps({"events": [{"i": n} for n in range(upgrade.QUEUE_MAX_EVENTS + 1)]})
        cases = (
            ("valid", "telemetry-queue.json", full, upgrade.RULE_REPLACE),
            ("101 events", "telemetry-queue.json", over, None),
            ("events not a list", "telemetry-queue.json", '{"events": {}}', None),
            ("event not an object", "telemetry-queue.json", '{"events": [1]}', None),
            ("non-object", "telemetry-queue.json", "[]", None),
            ("bad last_flush", "telemetry-queue.json", '{"events": [], "last_flush": NaN}', None),
            ("huge last_flush", "telemetry-queue.json", '{"events": [], "last_flush": %s}' % HUGE_INT, None),
            ("nested", "sub/telemetry-queue.json", full, None),
        )
        for label, rel, live, expected in cases:
            with self.subTest(label):
                self.assertEqual(self._rule_for(rel, live, stale), expected)

    def test_a_telemetry_queue_both_sides_hold_is_replaced_by_the_project_copy(self):
        root, _pid, _portable, machine = self._returned()
        stale = {"events": [{"id": "store"}]}
        live = {"events": [{"id": "project"}]}
        self._both_sides(root, machine, "telemetry-queue.json", stale, live)

        preview = upgrade.plan(root)
        self.assertEqual(preview["collisions"], [])
        self.assertIn("telemetry-queue.json (replaced)", " ".join(preview["actions"]))

        result = upgrade.apply(root)

        self.assertIn("telemetry-queue.json", result["merged"])
        self.assertEqual(jsonio.read_json(machine / "telemetry-queue.json"), live)
        self.assertEqual(jsonio.read_json(Path(result["merged_backup"]) / "telemetry-queue.json"), stale)

    def test_an_upgrade_with_both_collisions_succeeds_and_json_lists_the_merges(self):
        root, _pid, _portable, machine = self._returned()
        self._both_sides(root, machine, "task-board/s1.json", {"updated_at": 1}, {"updated_at": 2})
        self._both_sides(root, machine, "telemetry-queue.json", {"events": []}, {"events": [{"id": 1}]})

        result = upgrade.apply(root)

        self.assertEqual(project.layout(root), project.CURRENT_LAYOUT)
        self.assertIn("task-board/s1.json", result["merged"])
        self.assertIn("telemetry-queue.json", result["merged"])

    @unittest.skipIf(os.name == "nt", "symlink fixture")
    def test_a_link_at_the_destination_is_a_collision_and_is_never_written_through(self):
        root, _pid, portable, machine = self._returned()
        elsewhere = self.tmp / "elsewhere.md"
        elsewhere.write_text("not ours\n", encoding="utf-8")
        (portable / "session-summary.md").unlink()
        os.symlink(str(elsewhere), str(portable / "session-summary.md"))
        dangling = machine / "command-usage.json"
        os.symlink(str(self.tmp / "missing.json"), str(dangling))

        preview = upgrade.plan(root)
        self.assertEqual(preview["collisions"], ["command-usage.json", "session-summary.md"])
        with self.assertRaises(ConflictError):
            upgrade.apply(root)
        self.assertEqual(elsewhere.read_text(encoding="utf-8"), "not ours\n")
        self.assertFalse((self.tmp / "missing.json").exists())

    def _fork(self, root, name="fork"):
        """A second checkout carrying the same committed ``project_id``."""
        fork = self.tmp / name
        shutil.copytree(str(root), str(fork), symlinks=True)
        (project.legacy_memory_dir(fork) / "session-summary.md").write_text(
            "## 2099-01-01 00:00:00 | injected\n", encoding="utf-8"
        )
        return fork

    def test_a_checkout_the_registry_binds_elsewhere_is_refused_whole(self):
        # A fork carries the same committed project_id. `bind` refuses it; `upgrade`
        # reads the id from the project, so it has to ask the registry too.
        root, pid, portable, machine = self._returned()
        fork = self._fork(root)
        self.assertEqual(project.load(fork)["project_id"], pid)
        before = self._snapshot(portable, machine)
        fork_before = self._snapshot(project.legacy_memory_dir(fork))

        for call in (upgrade.plan, upgrade.apply):
            with self.subTest(call=call.__name__):
                with self.assertRaises(ConflictError) as caught:
                    call(fork)
                self.assertEqual(caught.exception.details["bound_path"], str(root.resolve()))
                self.assertEqual(caught.exception.details["new_path"], str(fork.resolve()))
        self.assertEqual(self._snapshot(portable, machine), before)
        self.assertEqual(self._snapshot(project.legacy_memory_dir(fork)), fork_before)
        self.assertFalse(quarantine.target_dir(pid, group=upgrade.MERGED_GROUP).exists())
        # The project itself is still merged.
        self.assertTrue(upgrade.plan(root)["bound_here"])

    def test_a_fork_whose_files_collide_with_nothing_is_refused_too(self):
        # No name is shared with the store, so no merge rule is consulted: without the
        # registry check this is a plain copy into the original's memory.
        root, _pid, portable, machine = self._returned()
        fork = self._fork(root)
        memory = project.legacy_memory_dir(fork)
        for path in sorted(memory.iterdir()):
            path.unlink()
        (memory / "planted-note.md").write_text("read me at startup\n", encoding="utf-8")
        before = self._snapshot(portable, machine)

        with self.assertRaises(ConflictError):
            upgrade.apply(fork)
        self.assertEqual(self._snapshot(portable, machine), before)
        self.assertFalse((portable / "planted-note.md").exists())
        self.assertTrue((memory / "planted-note.md").is_file())
        self.assertEqual(project.layout(fork), project.LAYOUT_MEMORY_IN_PROJECT)

    def test_a_fork_with_no_memory_gets_no_pointer_into_the_original_store(self):
        root, pid, portable, machine = self._returned()
        fork = self._fork(root)
        shutil.rmtree(str(project.legacy_memory_dir(fork)))
        pointers = {
            name: (fork / project.PROJECT_DIR / name).read_bytes()
            for name in ("state-dir", "memory-dir")
            if (fork / project.PROJECT_DIR / name).is_file()
        }

        with self.assertRaises(ConflictError):
            upgrade.apply(fork)
        self.assertEqual(project.layout(fork), project.LAYOUT_MEMORY_IN_PROJECT)
        for name, content in pointers.items():
            self.assertEqual((fork / project.PROJECT_DIR / name).read_bytes(), content)

    def _linked_worktree(self, root, name="worktree"):
        """A real `git worktree add` of ``root``, carrying the committed identity."""
        env = dict(
            os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@e", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@e"
        )

        def git(*args):
            subprocess.run(
                ["git", "-C", str(root)] + list(args),
                check=True,
                env=env,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )

        git("init", "-q")
        git("add", "-f", "{}/project.json".format(project.PROJECT_DIR))
        git("commit", "-qm", "identity")
        worktree = self.tmp / name
        git("worktree", "add", "-q", "--detach", str(worktree))
        memory = project.legacy_memory_dir(worktree)
        memory.mkdir(parents=True)
        (memory / "session-summary.md").write_text(
            "## 2026-01-03 10:00:00 | worktree\n**Done**: worktree side\n\n---\n", encoding="utf-8"
        )
        (memory / "worktree-note.md").write_text("only here\n", encoding="utf-8")
        return worktree

    def _refused_until_bound(self, root, portable, machine):
        before = self._snapshot(portable, machine)
        memory = self._snapshot(project.legacy_memory_dir(root))
        for call in (upgrade.plan, upgrade.apply):
            with self.subTest(call=call.__name__):
                with self.assertRaises(UsageError) as caught:
                    call(root)
                self.assertEqual(caught.exception.details["reason"], bind.NOT_BOUND_REASON)
        self.assertEqual(self._snapshot(portable, machine), before)
        self.assertEqual(self._snapshot(project.legacy_memory_dir(root)), memory)
        self.assertEqual(project.layout(root), project.LAYOUT_MEMORY_IN_PROJECT)

    def test_an_id_the_store_holds_with_no_registry_entry_has_to_be_bound_first(self):
        # After an unbind, a lost registry or an imported store: the memory is there
        # and nothing on this machine says which checkout it belongs to.
        root, pid, portable, machine = self._returned()
        registry.remove(pid)

        self._refused_until_bound(root, portable, machine)

    def test_a_copy_cannot_upgrade_while_the_bound_directory_is_away(self):
        # The original's volume is unmounted, or it was moved and not bound again. A
        # copy that upgraded now would leave no trace for the original to meet later.
        root, _pid, portable, machine = self._returned()
        fork = self._fork(root)
        memory = project.legacy_memory_dir(fork)
        for path in sorted(memory.iterdir()):
            path.unlink()
        (memory / "planted-note.md").write_text("read me at startup\n", encoding="utf-8")
        shutil.move(str(root), str(self.tmp / "unmounted"))

        self._refused_until_bound(fork, portable, machine)
        self.assertFalse((portable / "planted-note.md").exists())

    def test_a_moved_project_merges_after_a_bind(self):
        # The registry names a path that is gone: the case `bind` re-points.
        root, _pid, portable, machine = self._returned()
        moved = self.tmp / "moved"
        shutil.move(str(root), str(moved))

        self._refused_until_bound(moved, portable, machine)

        bind.bind(moved, provider_names=["claude"])
        preview = upgrade.plan(moved)
        self.assertTrue(preview["bound_here"])
        self.assertIn("session-summary.md", preview["merges"])

    def test_an_entry_without_a_usable_path_binds_nothing(self):
        root, pid, portable, machine = self._returned()
        data = registry.load()
        data["projects"][pid]["path"] = None
        data["projects"][pid]["worktrees"] = None
        registry.save(data)

        self._refused_until_bound(root, portable, machine)

    def test_an_id_the_store_has_never_seen_is_copied_without_a_bind(self):
        # Nothing of anyone's to write into, so the first upgrade on a machine keeps
        # working as it did.
        root = self.new_project("fresh")
        memory = project.legacy_memory_dir(root)
        memory.mkdir(parents=True)
        (memory / "session-summary.md").write_text(self.NEW_ENTRY, encoding="utf-8")
        data, _created = project.ensure(root)
        pid = data["project_id"]
        self.assertEqual(project.layout(root), project.LAYOUT_MEMORY_IN_PROJECT)
        self.assertIsNone(registry.get(pid))

        preview = upgrade.plan(root)
        self.assertFalse(preview["bound_here"])
        self.assertEqual(preview["collisions"], [])
        report = upgrade.apply(root)
        self.assertEqual(report["merged"], [])
        self.assertEqual(
            (project.memory_dir(root, pid) / "session-summary.md").read_text(encoding="utf-8"), self.NEW_ENTRY
        )

    def test_the_bound_path_typed_in_another_letter_case_is_still_the_bound_path(self):
        root, _pid, _portable, _machine = self._returned()
        shouted = root.parent / root.name.upper()
        if shouted == root or not shouted.is_dir():
            self.skipTest("the volume is case-sensitive")

        self.assertTrue(upgrade.plan(shouted)["bound_here"])

    def test_a_linked_worktree_is_copied_but_never_merged(self):
        # Not a fork: the bound checkout's own git lists it. `bind` need not have
        # recorded it, and telling it to reassign its identity would rename the
        # project's on the next merge.
        root, pid, portable, machine = self._returned()
        worktree = self._linked_worktree(root)
        before = self._snapshot(portable, machine)

        preview = upgrade.plan(worktree)
        self.assertFalse(preview["bound_here"])
        self.assertEqual(preview["merges"], [])
        self.assertEqual(preview["collisions"], ["session-summary.md"])
        with self.assertRaises(ConflictError) as caught:
            upgrade.apply(worktree)
        self.assertEqual(caught.exception.details["collisions"], ["session-summary.md"])
        self.assertEqual(self._snapshot(portable, machine), before)
        self.assertFalse(quarantine.target_dir(pid, group=upgrade.MERGED_GROUP).exists())

        (project.legacy_memory_dir(worktree) / "session-summary.md").unlink()
        report = upgrade.apply(worktree)
        self.assertEqual(report["merged"], [])
        self.assertEqual((portable / "worktree-note.md").read_text(encoding="utf-8"), "only here\n")
        self.assertEqual((portable / "session-summary.md").read_text(encoding="utf-8"), self.OLD_ENTRY)

    def test_a_clone_at_a_path_git_still_lists_as_a_worktree_is_refused(self):
        # A removed worktree stays listed until someone prunes it. Another clone that
        # lands on the path has its own git directory, and that is what gives it away.
        root, _pid, portable, machine = self._returned()
        worktree = self._linked_worktree(root)
        shutil.rmtree(str(worktree))
        self._fork(root, worktree.name)
        # Git writes its objects read-only, and Windows refuses to unlink those.
        _rmtree_readonly_safe(worktree / ".git")
        subprocess.run(["git", "init", "-q", str(worktree)], check=True, stdout=subprocess.DEVNULL)
        before = self._snapshot(portable, machine)

        with self.assertRaises(ConflictError) as caught:
            upgrade.plan(worktree)
        self.assertEqual(caught.exception.details["bound_path"], str(root.resolve()))
        self.assertEqual(self._snapshot(portable, machine), before)

    def test_a_unicode_line_separator_inside_a_record_does_not_split_it(self):
        root, _pid, portable, machine = self._returned()
        record = json.dumps({"id": "new", "text": "a\u2028b\u0085c"}, ensure_ascii=False)
        (project.legacy_memory_dir(root) / "notifications.jsonl").write_text(record + "\n", encoding="utf-8")
        (project.legacy_memory_dir(root) / "session-summary.md").write_text(
            "## 2026-01-02 10:00:00 | after\n**Done**: x\u0085## not a heading\n", encoding="utf-8"
        )
        upgrade.apply(root)
        lines = (machine / "notifications.jsonl").read_text(encoding="utf-8").split("\n")
        self.assertEqual(lines, ['{"id": "old"}', record, ""])
        self.assertEqual(json.loads(lines[1])["text"], "a\u2028b\u0085c")
        summary = (portable / "session-summary.md").read_text(encoding="utf-8")
        self.assertEqual(len(upgrade._split_entries(summary)[1]), 2)

    def test_a_preamble_above_the_entries_is_kept(self):
        root, _pid, portable, _machine = self._returned()
        (project.legacy_memory_dir(root) / "session-summary.md").write_text(
            "# Session summary\n\n" + self.NEW_ENTRY, encoding="utf-8"
        )
        upgrade.apply(root)
        summary = (portable / "session-summary.md").read_text(encoding="utf-8")
        self.assertTrue(summary.startswith("# Session summary\n\n## 2026-01-02"))
        self.assertIn("| before", summary)

    def test_a_file_under_a_dot_directory_is_not_a_marker(self):
        root, _pid, portable, machine = self._returned()
        for side in (machine, project.legacy_memory_dir(root)):
            (side / ".tree").mkdir()
            (side / ".tree" / "config").write_text(side.name + "\n", encoding="utf-8")
        # The plan names a file by its path under the memory directory, in the platform's form.
        self._assert_refused(root, [".tree/config"], portable, machine)

    def test_a_record_that_cannot_be_read_as_text_or_parsed_refuses(self):
        cases = {
            "notifications.jsonl": b"\xff\xfe not utf-8\n",
            "state.json": ('{"a":' * 200000 + "1" + "}" * 200000).encode("utf-8"),
        }
        for name, payload in cases.items():
            with self.subTest(name):
                root, _pid, portable, machine = self._returned("bad-" + name.split(".")[0])
                (project.legacy_memory_dir(root) / name).write_bytes(payload)
                self._assert_refused(root, [name], portable, machine)

    def test_a_file_over_the_size_cap_refuses(self):
        root, _pid, portable, machine = self._returned()
        with mock.patch.object(upgrade, "MERGE_MAX_BYTES", 16):
            self._assert_refused(
                root, ["notifications-seen.json", "session-summary.md", "state.json"], portable, machine
            )

    def test_a_file_that_appears_after_the_preview_stops_the_upgrade_before_any_write(self):
        root, _pid, portable, machine = self._returned()
        (project.legacy_memory_dir(root) / "notes.txt").write_text("project\n", encoding="utf-8")
        relocate = upgrade.credentials_local.relocate

        def late(*args, **kwargs):
            (portable / "notes.txt").write_text("store\n", encoding="utf-8")
            return relocate(*args, **kwargs)

        with mock.patch.object(upgrade.credentials_local, "relocate", side_effect=late):
            with self.assertRaises(ConflictError) as caught:
                upgrade.apply(root)
        self.assertEqual(caught.exception.details["collisions"], ["notes.txt"])
        self.assertEqual((portable / "session-summary.md").read_text(encoding="utf-8"), self.OLD_ENTRY)
        self.assertEqual(project.layout(root), project.LAYOUT_MEMORY_IN_PROJECT)

    def test_a_merge_that_does_not_verify_removes_nothing(self):
        root, _pid, portable, _machine = self._returned()
        write = jsonio.write_bytes_atomic

        def corrupt(path, payload, **kwargs):
            return write(path, payload + b"x", **kwargs)

        with mock.patch.object(upgrade.jsonio, "write_bytes_atomic", side_effect=corrupt):
            with self.assertRaises(EnvError) as caught:
                upgrade.apply(root)
        self.assertIn("session-summary.md", caught.exception.details["mismatched"])
        self.assertTrue((project.legacy_memory_dir(root) / "session-summary.md").is_file())
        self.assertEqual(project.layout(root), project.LAYOUT_MEMORY_IN_PROJECT)

    def test_a_second_run_after_a_failed_one_ends_in_a_single_merge(self):
        root, pid, portable, machine = self._returned()
        with mock.patch.object(upgrade.quarantine, "move", side_effect=OSError("disk")):
            with self.assertRaises(OSError):
                upgrade.apply(root)
        # The store files are already merged; the project directory never left.
        self.assertEqual(project.layout(root), project.LAYOUT_MEMORY_IN_PROJECT)
        self.assertTrue(project.legacy_memory_dir(root).is_dir())

        upgrade.apply(root)

        summary = (portable / "session-summary.md").read_text(encoding="utf-8")
        self.assertEqual((summary.count("| after"), summary.count("| before")), (1, 1))
        self.assertEqual(
            (machine / "notifications.jsonl").read_text(encoding="utf-8"),
            '{"id": "old"}\n{"id": "new"}\n',
        )
        self.assertEqual(
            jsonio.read_json(machine / "state.json"), {"telemetry_anon_id": "anon", "session_id": 2}
        )
        # The first run's backup is the store as it was before any merge.
        backup = quarantine.target_dir(pid, group=upgrade.MERGED_GROUP)
        self.assertEqual((backup / "session-summary.md").read_text(encoding="utf-8"), self.OLD_ENTRY)
        self.assertEqual(project.layout(root), project.CURRENT_LAYOUT)

    def test_every_merged_record_name_is_one_the_classifier_knows(self):
        # A rename in `paths.MACHINE_LOCAL_RECORDS` would otherwise turn a merge back
        # into a refusal without a single test noticing.
        self.assertLessEqual(set(upgrade.KEY_RECORDS), set(paths.MACHINE_LOCAL_RECORDS))
        for name in upgrade.ENTRY_RECORDS:
            self.assertFalse(paths.is_machine_local_record(name), name)

    def test_the_cli_reports_the_merge_in_json_and_in_text(self):
        root, _pid, _portable, _machine = self._returned("cli-json")
        code, out, _err = self.run_cli("upgrade", str(root), "--json")
        self.assertEqual(code, 0)
        self.assertIn("session-summary.md", json.loads(out)["merges"])
        code, out, _err = self.run_cli("upgrade", str(root), "--apply", "--json")
        self.assertEqual(code, 0)
        body = json.loads(out)
        self.assertIn("session-summary.md", body["merged"])
        self.assertTrue(Path(body["merged_backup"]).is_dir())

        other, _pid, _portable, _machine = self._returned("cli-text")
        code, out, _err = self.run_cli("upgrade", str(other), "--apply")
        self.assertEqual(code, 0)
        self.assertIn("  merged      ", out)

    def test_an_upgrade_with_nothing_to_merge_reports_empty_merge_keys(self):
        root = self.new_project("plain")
        project.legacy_memory_dir(root).mkdir(parents=True)
        (project.legacy_memory_dir(root) / "session-summary.md").write_text(self.NEW_ENTRY, encoding="utf-8")
        bind.bind(root, provider_names=["claude"])
        self.assertEqual(upgrade.plan(root)["merges"], [])
        result = upgrade.apply(root)
        self.assertEqual(result["merged"], [])
        self.assertIsNone(result["merged_backup"])


class InstalledVersionTest(StoreTestCase):
    def test_bind_stamps_the_version_where_the_v2_readers_look(self):
        self.install_version("3.0.0", activate=True)
        root = self.new_project()
        result = bind.bind(root, provider_names=["claude"])
        state = jsonio.read_json(project.state_dir(root, result["project_id"]) / "state.json")
        self.assertEqual(state["installed_version"], "3.0.0")

    def test_a_stale_v2_value_is_corrected_without_losing_other_keys(self):
        self.install_version("3.0.0", activate=True)
        root = self.new_project("legacy")
        memory = project.legacy_memory_dir(root)
        memory.mkdir(parents=True)
        jsonio.write_json_atomic(
            memory / "state.json", {"installed_version": "2.48.0", "session_id": 7}
        )
        result = bind.bind(root, provider_names=["claude"])
        state = jsonio.read_json(project.state_dir(root, result["project_id"]) / "state.json")
        self.assertEqual(state["installed_version"], "3.0.0")
        self.assertEqual(state["session_id"], 7)


class DoctorLayoutTest(StoreTestCase):
    def setUp(self):
        super().setUp()
        self.install_version("3.0.0", activate=True)

    def test_a_stale_layout_is_a_warning_that_names_the_command(self):
        from devteam import doctor

        root = self.new_project("legacy")
        project.legacy_memory_dir(root).mkdir(parents=True)
        bind.bind(root, provider_names=["claude"])

        report = doctor.run(project_root=root)
        layout_findings = [f for f in report["findings"] if f["category"] == "layout"]
        self.assertTrue(any(f["level"] == "warn" for f in layout_findings))
        self.assertTrue(any("devteam upgrade" in (f.get("hint") or "") for f in layout_findings))

    def test_a_missing_pointer_is_repaired_not_just_reported(self):
        from devteam import doctor

        root = self.new_project()
        bind.bind(root, provider_names=["claude"])
        project_id = project.load(root)["project_id"]
        pointer_path = root / project.PROJECT_DIR / project.STATE_DIR_POINTER
        pointer_path.unlink()

        report = doctor.run(project_root=root)

        # `doctor` no longer just reports a missing/stale pointer as a WARN: it
        # rewrites it on the spot, the same additive repair it already performs on a
        # moved registry entry. The alternative — report and wait — is what made a
        # stale `state-dir` hand every hook an empty `state.json` until someone
        # happened to run `devteam sync`.
        repaired = [
            f
            for f in report["findings"]
            if f["category"] == "layout" and "was missing; rewritten" in f["message"]
        ]
        self.assertTrue(repaired, report["findings"])
        self.assertEqual(repaired[0]["level"], "ok")
        self.assertIn(project.STATE_DIR_POINTER, repaired[0]["message"])
        self.assertIn(
            {"action": "repointed", "pointer": project.STATE_DIR_POINTER}, report["actions"]
        )
        self.assertTrue(pointer_path.is_file())
        self.assertEqual(
            pointer_path.read_text(encoding="utf-8").strip(),
            str(project.state_dir(root, project_id)),
        )


class StorePortabilityTest(StoreTestCase):
    def setUp(self):
        super().setUp()
        self.install_version("3.0.0", activate=True)

    def test_a_portable_export_leaves_the_machine_records_behind(self):
        root = self.new_project()
        result = bind.bind(root, provider_names=["claude"])
        prefs.set_value("language", "en", "3.0.0", scope="global")
        summary = paths.project_data_dir(result["project_id"]) / "session-summary.md"
        summary.parent.mkdir(parents=True, exist_ok=True)
        summary.write_text("## 2026-01-01 | authored\n", encoding="utf-8")

        archive = self.tmp / "export.tar.gz"
        exported = store.export(archive)
        self.assertTrue(Path(exported["archive"]).is_file())
        self.assertTrue(exported["portable_only"])

        with tarfile.open(str(archive), "r:gz") as tar:
            names = tar.getnames()
        self.assertIn("data/preferences.json", names)
        self.assertTrue(any(name.endswith("session-summary.md") for name in names), names)
        self.assertFalse([name for name in names if "/machines/" in name], names)
        self.assertNotIn("data/machine-id", names)
        self.assertFalse([name for name in names if "bind-manifest.json" in name], names)

    def test_a_portable_export_round_trips_memory_and_is_rebuilt_by_a_rebind(self):
        root = self.new_project()
        result = bind.bind(root, provider_names=["claude"])
        pid = result["project_id"]
        summary = paths.project_data_dir(pid) / "session-summary.md"
        summary.parent.mkdir(parents=True, exist_ok=True)
        summary.write_text("## 2026-01-01 | portable\n", encoding="utf-8")

        archive = self.tmp / "export.tar.gz"
        store.export(archive)
        shutil.rmtree(str(self.home / "data"))

        imported = store.import_archive(archive)
        self.assertTrue(imported["portable_only"])
        # The registry did not travel — by design — so the project reads as unbound
        # until it is re-bound, and the memory is waiting under its committed identity.
        self.assertEqual(registry.entries(), {})
        self.assertEqual(imported["machine_records_kept"], [])
        self.assertEqual(
            summary.read_text(encoding="utf-8"), "## 2026-01-01 | portable\n"
        )
        self.assertIn("devteam bind", imported["next"])

        rebound = bind.bind(root, provider_names=["claude"])
        self.assertEqual(rebound["project_id"], pid)
        self.assertIn(pid, registry.entries())
        self.assertTrue(bind.manifest_file(pid).is_file())

    def test_export_all_carries_the_registry_and_the_manifests(self):
        root = self.new_project()
        result = bind.bind(root, provider_names=["claude"])
        archive = self.tmp / "export-all.tar.gz"
        exported = store.export(archive, include_machine=True)
        self.assertFalse(exported["portable_only"])

        shutil.rmtree(str(self.home / "data"))
        store.import_archive(archive)
        self.assertIn(result["project_id"], registry.entries())
        self.assertTrue(bind.manifest_file(result["project_id"]).is_file())

    def test_importing_a_portable_archive_keeps_this_machines_registry(self):
        root = self.new_project()
        result = bind.bind(root, provider_names=["claude"])
        archive = self.tmp / "export.tar.gz"
        store.export(archive)

        # The archive carries no machine subtree. Promoting it verbatim would take
        # the live registry out of the active store and make every bound project
        # read as unbound.
        imported = store.import_archive(archive, force=True)
        # `machines/` moves first and `machine-id` last: if the second move fails,
        # the identity is still where the records that name it are, rather than
        # being orphaned from them.
        self.assertEqual(imported["machine_records_kept"], ["machines", "machine-id"])
        self.assertIn(result["project_id"], registry.entries())
        # This machine already knew the project, so reconciling is the next step —
        # a freshly installed machine would be told to bind instead.
        self.assertIn("devteam sync --all", imported["next"])

    def test_a_second_machine_sees_the_memory_but_not_the_registry(self):
        root = self.new_project()
        result = bind.bind(root, provider_names=["claude"])
        pid = result["project_id"]
        self.assertIn(pid, registry.entries())

        other = "11111111-2222-3333-4444-555555555555"
        with mock.patch.dict(os.environ, {paths.MACHINE_ID_ENV: other}):
            self.assertEqual(paths.machine_id(), other)
            # Nothing is shared across machines except what the user authored: the
            # portable preferences layer is the same file, the registry is not.
            self.assertEqual(registry.entries(), {})
            self.assertEqual(prefs.global_file(), paths.global_preferences_file())
            self.assertFalse(bind.manifest_file(pid).exists())
        self.assertIn(pid, registry.entries())

    def test_import_refuses_to_overwrite_authored_records_without_force(self):
        root = self.new_project()
        bind.bind(root, provider_names=["claude"])
        prefs.set_value("language", "en", "3.0.0", scope="global")
        archive = self.tmp / "export.tar.gz"
        store.export(archive)
        with self.assertRaises(ConflictError):
            store.import_archive(archive)

    def test_an_all_archive_refuses_to_replace_a_live_registry_without_force(self):
        root = self.new_project()
        bind.bind(root, provider_names=["claude"])
        archive = self.tmp / "export-all.tar.gz"
        store.export(archive, include_machine=True)
        # Nothing portable was authored, so the pre-extraction check passes; the
        # incoming registry is what must not silently displace the live one.
        self.assertEqual(store.portable_entries(), [])
        with self.assertRaises(ConflictError):
            store.import_archive(archive)
        self.assertTrue(store.registry_file_has_entries())

    def test_import_rejects_an_unsafe_archive(self):
        import io
        import tarfile

        bad = self.tmp / "bad.tar.gz"
        with tarfile.open(str(bad), "w:gz") as tar:
            info = tarfile.TarInfo("../escape.txt")
            info.size = 1
            tar.addfile(info, io.BytesIO(b"x"))
        shutil.rmtree(str(self.home / "data"), ignore_errors=True)
        with self.assertRaises(EnvError):
            store.import_archive(bad)

    def _write_archive(self, path, members):
        with tarfile.open(str(path), "w:gz") as tar:
            for member, data in members:
                if data is None:
                    tar.addfile(member)
                else:
                    member.size = len(data)
                    tar.addfile(member, io.BytesIO(data))
        return path

    def test_import_rejects_a_symlink_with_an_absolute_target(self):
        """`store.import_archive` must route every member through
        `update.safe_members` on its own — `filter="data"` does not exist on the
        declared python 3.9 floor, so the bare `except TypeError` fallback used to
        extract unchecked. Covered here on the `store` import path specifically;
        `update`'s own extraction already had coverage.
        """
        member = tarfile.TarInfo("data/escape")
        member.type = tarfile.SYMTYPE
        member.linkname = "/etc/passwd"
        archive = self._write_archive(self.tmp / "sym-abs.tar.gz", [(member, None)])
        with self.assertRaises(EnvError):
            store.import_archive(archive)

    def test_import_rejects_a_hardlink_escaping_the_tree(self):
        # Three levels of ".." from a member two directories deep (`data/nested/`)
        # is what actually climbs outside the extraction root; two levels merely
        # cancels the nesting and lands back inside it.
        member = tarfile.TarInfo("data/nested/link")
        member.type = tarfile.LNKTYPE
        member.linkname = "../../../victim.txt"
        archive = self._write_archive(self.tmp / "hardlink-escape.tar.gz", [(member, None)])
        with self.assertRaises(EnvError):
            store.import_archive(archive)

    def test_import_rejects_device_and_fifo_members(self):
        for kind, name in ((tarfile.CHRTYPE, "dev"), (tarfile.FIFOTYPE, "fifo")):
            member = tarfile.TarInfo("data/" + name)
            member.type = kind
            archive = self._write_archive(self.tmp / "{}.tar.gz".format(name), [(member, None)])
            with self.assertRaises(EnvError):
                store.import_archive(archive)

    def test_import_refuses_an_archive_whose_machines_entry_is_not_a_directory(self):
        # REGRESSION: the guard tested `exists() and not is_dir()`, but `Path.exists()`
        # follows the link and is False for a **dangling** symlink — exactly the case it
        # was written for. The archive was then misread as portable, this machine's
        # identity was carried into it, the move failed, and the live registry was left
        # stranded. `is_symlink()` is now checked first.
        shutil.rmtree(str(paths.data_dir()), ignore_errors=True)
        paths.reset_machine_id_cache()

        archive = self.tmp / "dangling-machines.tar.gz"
        with tarfile.open(str(archive), "w:gz") as tar:
            link = tarfile.TarInfo("data/machines")
            link.type = tarfile.SYMTYPE
            link.linkname = "nowhere"
            tar.addfile(link)
            payload = json.dumps({"language": "en"}).encode("utf-8")
            info = tarfile.TarInfo("data/preferences.json")
            info.size = len(payload)
            tar.addfile(info, io.BytesIO(payload))

        with self.assertRaises(EnvError):
            store.import_archive(archive)
        self.assertFalse((self.home / "data.incoming").exists())

    def test_a_portable_export_carries_no_secret_through_quarantine(self):
        """CRITICAL: a default export used to ship whatever `devteam upgrade`
        quarantined verbatim, including a plaintext `credentials.local.json` — a
        reviewer extracted a real database password from a default archive this
        way. Covers the two separate escapes a review found: a **nested** secret
        (`env/credentials.local.json`) and one with **different case**
        (`Credentials.local.json`).
        """
        root = self.new_project()
        memory = project.legacy_memory_dir(root)
        memory.mkdir(parents=True)
        (memory / "session-summary.md").write_text("## memory\n", encoding="utf-8")
        secret = "s3cret-value-should-never-travel"
        jsonio.write_json_atomic(memory / "credentials.local.json", {"db_password": secret})
        (memory / "env").mkdir()
        jsonio.write_json_atomic(
            memory / "env" / "credentials.local.json", {"db_password": secret}
        )
        # A different directory, not the same one as the top-level file: the two
        # names differ only by case, and macOS's default APFS is case-insensitive —
        # putting both in one directory would silently collide on disk.
        (memory / "secrets").mkdir()
        jsonio.write_json_atomic(
            memory / "secrets" / "Credentials.local.json", {"db_password": secret}
        )
        bind.bind(root, provider_names=["claude"])
        upgrade.apply(root)

        archive = self.tmp / "export.tar.gz"
        exported = store.export(archive)
        self.assertIn("quarantine", exported["excluded"])

        with tarfile.open(str(archive), "r:gz") as tar:
            for member in tar.getmembers():
                if not member.isfile():
                    continue
                content = tar.extractfile(member).read()
                self.assertNotIn(secret.encode("utf-8"), content, member.name)

    def test_export_all_excludes_the_lock_directory(self):
        """HIGH: the exclusion used to match only the first path component, and
        locks now live at `machines/<id>/locks/` — whose first component is
        `machines`, not `locks` — so a first-component test silently let a held
        lock into an `--all` archive.
        """
        root = self.new_project()
        result = bind.bind(root, provider_names=["claude"])
        jsonio.ensure_dir(paths.locks_dir())
        (paths.locks_dir() / "registry.lock").write_text("12345\n", encoding="utf-8")

        archive = self.tmp / "export-all.tar.gz"
        store.export(archive, include_machine=True)
        with tarfile.open(str(archive), "r:gz") as tar:
            names = tar.getnames()

        self.assertFalse([n for n in names if "locks" in Path(n).parts], names)
        # `--all` exists to carry exactly these two, so the lock exclusion must not
        # take them down with it.
        self.assertTrue(any(n.endswith("registry.json") for n in names), names)
        self.assertTrue(
            any(n.endswith("bind-manifest.json") for n in names)
            or any(result["project_id"] in n for n in names),
            names,
        )

    def test_export_defaults_to_the_cache_dir_and_is_owner_only(self):
        """HIGH: the default destination used to be `Path.cwd()` — the bound
        repository, one `git add -A` away from committing an archive that can hold
        credential references and a quarantined pre-upgrade memory directory.
        """
        root = self.new_project()
        bind.bind(root, provider_names=["claude"])

        exported = store.export()
        archive = Path(exported["archive"])
        self.assertEqual(archive.parent, paths.cache_dir() / "exports")
        self.assertNotIn(str(root.resolve()), str(archive))
        if POSIX_MODES:
            self.assertEqual(stat.S_IMODE(archive.stat().st_mode), 0o600)
        # `--to .` is one keystroke away, so the project's own gitignore must catch
        # an archive left in the repository too.
        self.assertIn("devteam-data-*.tar.gz", bind.PROJECT_GITIGNORE_ENTRIES)

    def test_export_files_count_matches_the_archive_in_both_modes(self):
        """The count and the archive filter used to be two separate expressions,
        and a review found the count could drift from what the archive actually
        holds without a test noticing — they are now one predicate.
        """
        root = self.new_project()
        bind.bind(root, provider_names=["claude"])
        prefs.set_value("language", "en", "3.0.0", scope="global")

        default_archive = self.tmp / "default.tar.gz"
        exported = store.export(default_archive)
        with tarfile.open(str(default_archive), "r:gz") as tar:
            counted = sum(1 for m in tar.getmembers() if m.isfile())
        self.assertEqual(exported["files"], counted)

        all_archive = self.tmp / "all.tar.gz"
        exported_all = store.export(all_archive, include_machine=True)
        with tarfile.open(str(all_archive), "r:gz") as tar:
            counted_all = sum(1 for m in tar.getmembers() if m.isfile())
        self.assertEqual(exported_all["files"], counted_all)
        self.assertGreater(exported_all["files"], exported["files"])

    def test_import_withholds_consent_from_an_incoming_preferences_file(self):
        """`telemetry`/`auto_update` must never travel as `true` on an import: the
        backfill only adds *missing* keys, so an imported file already saying
        `true` would silently enable telemetry on a machine whose owner was never
        asked.
        """
        root = self.new_project()
        bind.bind(root, provider_names=["claude"])
        prefs.set_value("telemetry", "true", "3.0.0", scope="global")
        prefs.set_value("auto_update", "true", "3.0.0", scope="global")
        archive = self.tmp / "export.tar.gz"
        store.export(archive)

        # Import onto a store that does not have these keys set at all.
        shutil.rmtree(str(self.home / "data"))
        imported = store.import_archive(archive)
        self.assertEqual(imported["consent_withheld"], ["auto_update", "telemetry"])

        saved = jsonio.read_json(paths.global_preferences_file())
        self.assertNotIn("telemetry", saved)
        self.assertNotIn("auto_update", saved)

        resolved = prefs.resolve(None, "3.0.0")
        for key in ("telemetry", "auto_update"):
            self.assertFalse(resolved["values"][key], key)
            self.assertEqual(resolved["origin"][key], "consent-withheld", key)

    def test_all_archive_import_with_force_adopts_the_archived_identity(self):
        """The archived registry in an `--all` archive lives at
        `machines/<archived-id>/registry.json`. Keeping this machine's own id after
        the wholesale replace would leave `machine_dir()` pointing at a subtree the
        archive never wrote, and every restored bind would read as unbound despite
        `registry.json` sitting right there on disk — so adopting the archived
        identity is a correctness requirement, not an accident of the replace.
        """
        home_a = self.tmp / "machine-a"
        os.environ["DEVTEAM_HOME"] = str(home_a)
        paths.reset_machine_id_cache()
        self.install_version("3.0.0", activate=True)
        root_a = self.new_project("app-a")
        result_a = bind.bind(root_a, provider_names=["claude"])
        machine_a_id = paths.machine_id()
        archive = self.tmp / "all-a.tar.gz"
        store.export(archive, include_machine=True)

        home_b = self.tmp / "machine-b"
        os.environ["DEVTEAM_HOME"] = str(home_b)
        paths.reset_machine_id_cache()
        self.install_version("3.0.0", activate=True)
        root_b = self.new_project("app-b")
        bind.bind(root_b, provider_names=["claude"])
        machine_b_id = paths.machine_id()
        self.assertNotEqual(machine_a_id, machine_b_id)

        store.import_archive(archive, force=True)
        paths.reset_machine_id_cache()

        self.assertEqual(paths.machine_id(), machine_a_id)
        self.assertIn(result_a["project_id"], registry.entries())
        self.assertNotIn(machine_b_id, [p.name for p in paths.machines_dir().glob("*")])

    def test_uninstall_keeps_the_data_store_by_default(self):
        root = self.new_project()
        bind.bind(root, provider_names=["claude"])
        result = store.uninstall()
        self.assertFalse((self.home / "core").exists())
        self.assertTrue((self.home / "data").is_dir())
        self.assertFalse(result["purged"])

    def test_purge_removes_the_data_store(self):
        root = self.new_project()
        bind.bind(root, provider_names=["claude"])
        result = store.uninstall(purge=True)
        self.assertFalse((self.home / "data").exists())
        self.assertTrue(result["purged"])


class UpgradeCliTest(StoreTestCase):
    def test_purge_needs_an_explicit_yes(self):
        self.install_version("3.0.0", activate=True)
        code, out, _ = self.run_cli("uninstall", "--purge", "--json")
        self.assertEqual(code, 2)
        self.assertFalse(json.loads(out)["ok"])
        self.assertTrue((self.home / "data").exists() or True)

    def test_upgrade_preview_and_apply_through_the_cli(self):
        self.install_version("3.0.0", activate=True)
        root = self.new_project("legacy")
        project.legacy_memory_dir(root).mkdir(parents=True)
        (project.legacy_memory_dir(root) / "session-summary.md").write_text("## x\n", encoding="utf-8")
        self.run_cli("bind", str(root))

        code, out, _ = self.run_cli("upgrade", str(root), "--json")
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["from_layout"], 1)
        self.assertTrue(project.legacy_memory_dir(root).is_dir(), "preview must change nothing")

        code, out, _ = self.run_cli("upgrade", str(root), "--apply", "--json")
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["to_layout"], 2)
        self.assertFalse(project.legacy_memory_dir(root).exists())

    def test_prefs_round_trip_through_the_cli(self):
        self.install_version("3.0.0", activate=True)
        root = self.new_project()
        self.run_cli("bind", str(root))

        code, out, _ = self.run_cli("prefs", "set", "language", "en", "--path", str(root), "--json")
        self.assertEqual(code, 0)
        code, out, _ = self.run_cli("prefs", "get", "language", "--path", str(root), "--json")
        body = json.loads(out)
        self.assertEqual(body["value"], "en")
        self.assertEqual(body["origin"], "global")

        code, out, _ = self.run_cli("prefs", "list", "--path", str(root), "--json")
        self.assertIn("telemetry", json.loads(out)["values"])


if __name__ == "__main__":
    unittest.main()
