"""The versioned core, pinning, garbage collection and the registry."""

import os
import shutil
import unittest

from devteam_support import REPO_ROOT, StoreTestCase, requires_bash

from devteam import bind, paths, providers, registry, versions
from devteam.errors import ConflictError, EnvError, UsageError


class VersionStoreTest(StoreTestCase):
    def test_install_detects_the_version_from_the_changelog(self):
        version = versions.install_from_tree(self.source)
        self.assertEqual(version, "3.0.0")
        self.assertTrue((versions.version_dir("3.0.0") / "agents").is_dir())

    def test_first_install_becomes_current_and_later_ones_do_not(self):
        self.install_version("3.0.0")
        self.assertEqual(versions.current(), "3.0.0")
        self.install_version("3.1.0")
        self.assertEqual(versions.current(), "3.0.0")

    def test_reinstalling_without_force_is_a_conflict(self):
        versions.install_from_tree(self.source, version="3.0.0")
        with self.assertRaises(ConflictError):
            versions.install_from_tree(self.source, version="3.0.0")

    def test_rejects_a_tree_that_is_not_dev_team_agents(self):
        empty = self.tmp / "empty"
        empty.mkdir()
        with self.assertRaises(UsageError):
            versions.install_from_tree(empty, version="3.0.0")

    def test_rejects_a_non_semver_version(self):
        with self.assertRaises(UsageError):
            versions.install_from_tree(self.source, version="latest")
        for sloppy in ("1.2.3-", "1.2.3\n"):
            with self.subTest(version=sloppy):
                with self.assertRaises(UsageError):
                    versions.install_from_tree(self.source, version=sloppy)

    def test_hostile_version_operands_are_rejected(self):
        self.install_version("3.0.0")
        for bad in ("../x", "/abs", "a/b", "..", "", "-x", "3.0.0/../..", "3.0", "..\\x", None):
            with self.subTest(version=bad):
                # Typed on the command line: a usage error.
                with self.assertRaises(UsageError):
                    paths.validate_version(bad)
                # Read back from the store: a broken store, which doctor reports.
                with self.assertRaises(EnvError):
                    versions.require(bad)
                with self.assertRaises(EnvError):
                    versions.resolve(bad or "..")

    def test_non_ascii_digits_are_not_a_version(self):
        self.assertFalse(paths.is_version_name("\u0661.\u0662.\u0663"))

    def test_a_stray_directory_the_guard_refuses_is_not_listed_as_installed(self):
        self.install_version("3.0.0")
        (paths.versions_dir() / "1.2.3-").mkdir()
        self.assertEqual(versions.installed(), ["3.0.0"])

    def test_valid_version_names_still_resolve(self):
        self.install_version("3.0.0")
        self.assertEqual(versions.resolve("3.0.0"), "3.0.0")
        self.assertTrue(versions.require("3.0.0").is_dir())

    def test_semver_ordering_is_numeric_not_lexicographic(self):
        for version in ("2.9.0", "2.10.0", "2.10.1"):
            self.install_version(version)
        self.assertEqual(versions.installed(), ["2.9.0", "2.10.0", "2.10.1"])

    def test_a_pre_release_sorts_before_its_release_per_semver(self):
        for version in ("2.49.0", "2.49.0-dev.10", "2.48.0", "2.49.0-dev.2", "2.49.0-alpha"):
            self.install_version(version)
        self.assertEqual(
            versions.installed(), ["2.48.0", "2.49.0-alpha", "2.49.0-dev.2", "2.49.0-dev.10", "2.49.0"]
        )

    def test_current_must_point_at_an_installed_version(self):
        self.install_version("3.0.0")
        with self.assertRaises(EnvError):
            versions.set_current("9.9.9")

    def test_resolve_without_any_version_is_an_environment_error(self):
        with self.assertRaises(EnvError):
            versions.resolve()

    def test_a_partial_install_never_becomes_visible(self):
        broken = self.tmp / "broken"
        broken.mkdir()
        for name in versions.CORE_TREES:
            (broken / name).mkdir()
        (broken / "skills").rmdir()
        with self.assertRaises(UsageError):
            versions.install_from_tree(broken, version="4.0.0")
        self.assertNotIn("4.0.0", versions.installed())


#: The tools each provider's bind needs. A provider added to `providers.ALL_PROVIDERS`
#: without an entry here fails `test_every_provider_has_a_failed_sync_case`.
GC_PROVIDER_TOOLS = {"claude": (), "opencode": ("bash", "python3", "jq"), "codex": ("bash", "python3")}


class GarbageCollectionTest(StoreTestCase):
    def test_gc_keeps_current_the_previous_version_and_every_pinned_version(self):
        for version in ("3.0.0", "3.1.0", "3.2.0", "3.3.0"):
            self.install_version(version)
        versions.set_current("3.3.0")
        project_root = self.new_project("pinned")
        bind.bind(project_root, provider_names=["claude"], pin="3.0.0")

        preview = versions.gc(dry_run=True)
        self.assertEqual(preview["would_remove"], ["3.1.0"])
        self.assertEqual(preview["removed"], [])
        self.assertEqual(preview["kept"], ["3.0.0", "3.2.0", "3.3.0"])

        applied = versions.gc(dry_run=False)
        self.assertEqual(applied["removed"], ["3.1.0"])
        self.assertEqual(sorted(versions.installed()), ["3.0.0", "3.2.0", "3.3.0"])

    def test_the_previous_version_follows_semver_with_pre_releases(self):
        for version in ("2.49.0-dev.2", "2.49.0", "2.50.0-dev.1"):
            self.install_version(version)
        versions.set_current("2.50.0-dev.1")
        self.assertEqual(versions.gc(dry_run=True)["would_remove"], ["2.49.0-dev.2"])

    def test_a_version_newer_than_current_is_kept_until_it_is_activated(self):
        # Installed but not activated: `update --no-activate`, or `store install` staged.
        for version in ("3.0.0", "3.1.0", "3.2.0"):
            self.install_version(version)
        versions.set_current("3.1.0")
        self.assertEqual(versions.gc(dry_run=False)["removed"], [])
        self.assertEqual(versions.installed(), ["3.0.0", "3.1.0", "3.2.0"])

    def test_a_worktree_keeps_its_own_version_when_the_main_checkout_moves_on(self):
        for version in ("3.0.0", "3.1.0", "3.2.0", "3.3.0"):
            self.install_version(version)
        versions.set_current("3.0.0")
        root = self.new_project("main")
        bind.bind(root, provider_names=["claude"])
        project_id, _entry = registry.find_by_path(root)
        worktree = self.tmp / "worktree"
        worktree.mkdir()
        registry.add_worktree(project_id, worktree, "3.0.0")
        # The main checkout syncs to the new version; the worktree's sync never ran.
        versions.set_current("3.3.0")
        registry.touch_sync(project_id, "3.3.0")

        entry = registry.get(project_id)
        self.assertEqual(entry["last_synced_version"], "3.3.0")
        self.assertEqual(entry["worktree_versions"], {str(worktree.resolve()): "3.0.0"})
        self.assertEqual(versions.gc(dry_run=False)["removed"], ["3.1.0"])
        self.assertEqual(versions.installed(), ["3.0.0", "3.2.0", "3.3.0"])

    def test_a_version_that_cannot_be_moved_is_not_reported_as_removed(self):
        self.install_version("3.0.0")
        self.install_version("3.1.0")
        self.install_version("3.2.0")
        versions.set_current("3.2.0")
        self.install_version("2.0.0")
        original = versions.os.replace

        def held_open(src, dst):
            raise PermissionError("file in use")

        versions.os.replace = held_open
        self.addCleanup(setattr, versions.os, "replace", original)
        result = versions.gc(dry_run=False)
        self.assertEqual(result["removed"], [])
        self.assertIn("2.0.0", versions.installed())

    def test_a_removal_left_half_done_is_finished_and_never_listed(self):
        self.install_version("3.0.0", activate=True)
        leftover = paths.versions_dir() / ".2.0.0.removing"
        (leftover / "agents").mkdir(parents=True)
        self.assertEqual(versions.installed(), ["3.0.0"])
        versions.gc(dry_run=False)
        self.assertFalse(leftover.exists())


@requires_bash()
class FailedSyncGarbageCollectionTest(StoreTestCase):
    """A project whose sync failed still links into its old version (ADR-0076)."""

    def setUp(self):
        super().setUp()
        # The bound version is the real tree: the delegated providers run its installers.
        versions.install_from_tree(REPO_ROOT, version="3.0.0", force=True, make_current=True)
        self.install_version("3.1.0")
        self.install_version("3.2.0")
        # The Codex installer looks at ~/.codex; keep it off the real home.
        self._home = os.environ.get("HOME")
        fake_home = self.tmp / "fake-home"
        fake_home.mkdir()
        os.environ["HOME"] = str(fake_home)
        self.addCleanup(self._restore_home)

    def _restore_home(self):
        if self._home is None:
            os.environ.pop("HOME", None)
        else:
            os.environ["HOME"] = self._home

    def test_every_provider_has_a_failed_sync_case(self):
        self.assertEqual(set(GC_PROVIDER_TOOLS), set(providers.ALL_PROVIDERS))

    def test_a_project_whose_sync_failed_keeps_its_version(self):
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                missing = [t for t in GC_PROVIDER_TOOLS[provider] if shutil.which(t) is None]
                if missing:
                    self.skipTest("{} needs {}".format(provider, ", ".join(missing)))
                versions.set_current("3.0.0")
                root = self.new_project("stale-" + provider)
                bind.bind(root, provider_names=[provider])
                # `current` moves on and this project's sync never ran: it still links
                # into 3.0.0, which is neither current, pinned nor the rollback version.
                versions.set_current("3.2.0")

                result = versions.gc(dry_run=False)

                self.assertEqual(result["removed"], [])
                self.assertIn("3.0.0", versions.installed())
                _project_id, entry = registry.find_by_path(root)
                self.assertEqual(entry["last_synced_version"], "3.0.0")
                bind.unbind(root)


class RegistryTest(StoreTestCase):
    def test_upsert_then_update_keeps_one_entry(self):
        root = self.new_project()
        registry.upsert("id-1", root, ["claude"], "link")
        registry.upsert("id-1", root, ["claude", "codex"], "copy")
        entries = registry.entries()
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries["id-1"]["mode"], "copy")
        self.assertEqual(entries["id-1"]["providers"], ["claude", "codex"])

    def test_same_identity_at_a_second_existing_path_is_refused(self):
        first = self.new_project("one")
        second = self.new_project("two")
        registry.upsert("id-1", first, ["claude"], "link")
        with self.assertRaises(ConflictError):
            registry.upsert("id-1", second, ["claude"], "link")

    def test_relocate_moves_an_identity_to_a_new_path(self):
        first = self.new_project("one")
        second = self.new_project("two")
        registry.upsert("id-1", first, ["claude"], "link")
        previous, now = registry.relocate("id-1", second)
        self.assertEqual(previous, str(first.resolve()))
        self.assertEqual(now, str(second.resolve()))
        self.assertEqual(len(registry.entries()), 1)

    def test_rejects_an_unknown_mode(self):
        with self.assertRaises(EnvError):
            registry.upsert("id-1", self.new_project(), ["claude"], "teleport")

    def test_malformed_registry_is_reported_not_replaced(self):
        from devteam import paths

        paths.registry_file().parent.mkdir(parents=True, exist_ok=True)
        paths.registry_file().write_text("[]", encoding="utf-8")
        with self.assertRaises(EnvError):
            registry.entries()


if __name__ == "__main__":
    unittest.main()
