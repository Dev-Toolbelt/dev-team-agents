"""A `.dev-team-agents` folder, or anything inside one, is never a project root."""

import os
import shutil
import subprocess
import unittest
from pathlib import Path
from unittest import mock

from devteam_support import StoreTestCase

from devteam import bind, migrate, paths, project, providers, registry
from devteam.errors import EnvError, UsageError

#: What a user can pick by mistake, per provider. The guard is shared, so every
#: provider must reach its own code with the parent already resolved.
TARGETS = {
    "claude": Path(project.PROJECT_DIR),
    "opencode": Path(project.PROJECT_DIR) / "user-data",
    "codex": Path(project.PROJECT_DIR) / "user-data" / "nested",
}


def _snapshot(root):
    return sorted(
        (Path(current) / name).relative_to(root).as_posix()
        for current, dirs, files in os.walk(str(root))
        for name in dirs + files
    )


class _Reached(Exception):
    pass


class _Base(StoreTestCase):
    def setUp(self):
        super().setUp()
        self.root = (self.tmp / "plain").resolve()
        self.harness = self.root / project.PROJECT_DIR
        self.harness.mkdir(parents=True)

    def _symlink(self, link, target):
        try:
            os.symlink(str(target), str(link), target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("symlinks are not available")


class ResolveRootTest(_Base):
    def test_the_folder_itself_resolves_to_its_parent(self):
        self.assertEqual(project.resolve_root(self.harness), self.root)

    def test_a_path_inside_it_resolves_to_the_parent(self):
        inside = self.harness / "user-data" / "deep"
        inside.mkdir(parents=True)
        self.assertEqual(project.resolve_root(inside), self.root)

    def test_nested_harness_folders_resolve_above_the_outermost(self):
        nested = self.harness / "scratch" / project.PROJECT_DIR
        nested.mkdir(parents=True)
        self.assertEqual(project.resolve_root(nested), self.root)

    def test_a_trailing_separator_and_a_relative_path(self):
        self.assertEqual(project.resolve_root(str(self.harness) + os.sep), self.root)
        previous = os.getcwd()
        os.chdir(str(self.root))
        try:
            self.assertEqual(project.resolve_root(project.PROJECT_DIR), self.root)
        finally:
            os.chdir(previous)

    def test_the_working_directory_is_guarded_too(self):
        previous = os.getcwd()
        os.chdir(str(self.harness))
        try:
            self.assertEqual(project.resolve_root(), self.root)
        finally:
            os.chdir(previous)

    def test_the_name_is_matched_without_case(self):
        other = self.tmp.resolve() / "cased" / project.PROJECT_DIR.upper()
        other.mkdir(parents=True)
        self.assertEqual(project.resolve_root(other), other.parent)

    def test_an_identity_written_inside_the_folder_is_not_a_marker(self):
        project.ensure(self.harness)
        self.assertEqual(project.resolve_root(self.harness), self.root)

    def test_a_link_inside_the_folder_resolves_to_the_parent(self):
        elsewhere = self.tmp / "core" / "agents"
        elsewhere.mkdir(parents=True)
        self._symlink(self.harness / "agents", elsewhere)
        self.assertEqual(project.resolve_root(self.harness / "agents"), self.root)

    def test_a_link_into_the_folder_resolves_to_the_parent(self):
        link = self.tmp / "shortcut"
        self._symlink(link, self.harness)
        self.assertEqual(project.resolve_root(link), self.root)

    def test_a_plain_folder_is_unchanged(self):
        self.assertEqual(project.resolve_root(self.root), self.root)

    def test_a_similar_name_is_unchanged(self):
        for name in ("dev-team-agents", ".dev-team-agents-old"):
            folder = self.tmp.resolve() / name
            folder.mkdir()
            self.assertEqual(project.resolve_root(folder), folder)

    def test_a_subdirectory_of_a_marked_project_is_unchanged(self):
        project.ensure(self.root)
        nested = self.root / "src"
        nested.mkdir()
        self.assertEqual(project.resolve_root(nested), self.root)

    def test_a_run_folder_in_a_store_kept_under_that_name_is_unchanged(self):
        os.environ[paths.HOME_ENV] = str(self.tmp / "home" / project.PROJECT_DIR)
        folder = Path(os.path.realpath(str(paths.data_dir()))) / "outputs" / "tool" / "run"
        folder.mkdir(parents=True)
        self.assertEqual(project.resolve_root(folder), folder)


@unittest.skipIf(shutil.which("git") is None, "needs git")
class CheckoutKeptInsideTheFolderTest(_Base):
    def setUp(self):
        super().setUp()
        project.ensure(self.root)
        self.checkout = self.harness / "scratch" / "app"
        self.checkout.mkdir(parents=True)

    def _git_init(self, folder):
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        subprocess.run(["git", "init", "-q", str(folder)], env=env, check=True)

    def test_a_bound_git_top_level_resolves_to_itself(self):
        self._git_init(self.checkout)
        project.ensure(self.checkout)
        self.assertEqual(project.resolve_root(self.checkout), self.checkout)
        self.assertFalse(project.is_inside_project_dir(self.checkout))

    def test_a_subdirectory_and_its_own_harness_folder_resolve_to_it(self):
        self._git_init(self.checkout)
        project.ensure(self.checkout)
        nested = self.checkout / "src"
        nested.mkdir()
        self.assertEqual(project.resolve_root(nested), self.checkout)
        self.assertEqual(project.resolve_root(self.checkout / project.PROJECT_DIR), self.checkout)
        self.assertTrue(project.is_inside_project_dir(self.checkout / project.PROJECT_DIR))

    def test_a_git_top_level_without_an_identity_resolves_to_the_outer_project(self):
        self._git_init(self.checkout)
        self.assertEqual(project.resolve_root(self.checkout), self.root)

    def test_an_identity_without_a_git_top_level_resolves_to_the_outer_project(self):
        project.ensure(self.checkout)
        self.assertEqual(project.resolve_root(self.checkout), self.root)

    def test_a_link_to_a_bound_checkout_elsewhere_resolves_to_the_outer_project(self):
        elsewhere = self.tmp.resolve() / "elsewhere"
        elsewhere.mkdir()
        self._git_init(elsewhere)
        project.ensure(elsewhere)
        link = self.harness / "linked"
        self._symlink(link, elsewhere)
        self.assertEqual(project.resolve_root(link), self.root)


class BindTest(_Base):
    def setUp(self):
        super().setUp()
        self.install_version("3.0.0", activate=True)
        for target in TARGETS.values():
            (self.root / target).mkdir(parents=True, exist_ok=True)

    def test_every_provider_has_a_case(self):
        self.assertEqual(set(TARGETS), set(providers.ALL_PROVIDERS))

    def test_no_provider_is_reached_with_the_folder_as_the_root(self):
        before = _snapshot(self.root)
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                seen = []

                def preflight(version_dir, project_root, mode, selected, *args, **kwargs):
                    seen.append((project_root, selected))
                    raise _Reached

                with mock.patch.object(providers, "require_tools"), mock.patch.object(
                    bind, "_preflight", preflight
                ), self.assertRaises(_Reached):
                    bind.bind(self.root / TARGETS[provider], provider_names=[provider])
                self.assertEqual(seen, [(self.root, [provider])])
                self.assertEqual(_snapshot(self.root), before)

    def test_bind_writes_the_identity_at_the_parent(self):
        result = bind.bind(self.harness, provider_names=["claude"], mode="copy")
        self.assertEqual(result["path"], str(self.root))
        self.assertTrue(project.project_file(self.root).is_file())
        self.assertFalse(project.project_file(self.harness).exists())
        self.assertFalse((self.harness / ".claude").exists())

    def test_sync_refuses_an_entry_recorded_inside_the_folder(self):
        identity = "8f14e45f-ea0c-4c2b-9c1f-2b1f9a7d3e10"
        registry.upsert(identity, self.harness, ["claude"], "copy")
        before = _snapshot(self.root)
        with self.assertRaises(EnvError) as caught:
            bind.sync_project(identity)
        self.assertIn(project.PROJECT_DIR, caught.exception.message)
        self.assertEqual(_snapshot(self.root), before)


class HomeAndFilesystemRootTest(_Base):
    def setUp(self):
        super().setUp()
        patcher = mock.patch.dict(os.environ, {"HOME": str(self.root), "USERPROFILE": str(self.root)})
        patcher.start()
        self.addCleanup(patcher.stop)
        for target in TARGETS.values():
            (self.root / target).mkdir(parents=True, exist_ok=True)

    def _assert_refused(self, target):
        with self.assertRaises(UsageError) as caught:
            project.resolve_root(target)
        self.assertIn(project.PROJECT_DIR, caught.exception.message)
        self.assertIn("not a project", caught.exception.message)

    def test_the_folder_in_the_home_folder_is_refused(self):
        self._assert_refused(self.harness)

    def test_a_path_inside_it_is_refused(self):
        self._assert_refused(self.harness / "user-data" / "nested")

    def test_the_working_directory_is_refused_too(self):
        previous = os.getcwd()
        os.chdir(str(self.harness))
        try:
            self._assert_refused(None)
        finally:
            os.chdir(previous)

    def test_a_link_into_it_is_refused(self):
        link = self.tmp / "shortcut"
        self._symlink(link, self.harness)
        self._assert_refused(link)

    def test_the_folder_at_a_filesystem_root_is_refused(self):
        root = Path(self.root.anchor)
        self._assert_refused(root / project.PROJECT_DIR)
        self._assert_refused(root / project.PROJECT_DIR / "user-data")

    def test_the_home_folder_itself_is_unchanged(self):
        project.ensure(self.root)
        self.assertEqual(project.resolve_root(self.root), self.root)

    def test_a_project_below_the_home_folder_still_resolves(self):
        below = self.root / "code" / "app"
        (below / project.PROJECT_DIR).mkdir(parents=True)
        project.ensure(below)
        self.assertEqual(project.resolve_root(below / project.PROJECT_DIR), below)

    def test_no_provider_is_bound_and_nothing_is_written(self):
        self.install_version("3.0.0", activate=True)
        before = _snapshot(self.root)
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                with self.assertRaises(UsageError):
                    bind.bind(self.root / TARGETS[provider], provider_names=[provider], mode="copy")
                self.assertEqual(_snapshot(self.root), before)
                self.assertEqual(dict(registry.entries()), {})


class UnbindTest(_Base):
    def setUp(self):
        super().setUp()
        for target in TARGETS.values():
            (self.root / target).mkdir(parents=True, exist_ok=True)
        self.project_id = project.ensure(self.root)[0]["project_id"]

    def _assert_refused(self, provider, target):
        registry.upsert(self.project_id, self.root, [provider], "copy")
        before = _snapshot(self.root)
        entry = registry.get(self.project_id)
        with self.assertRaises(UsageError) as caught:
            bind.unbind(target)
        self.assertIn("inside a {} folder".format(project.PROJECT_DIR), caught.exception.message)
        self.assertIn("unbind --project-id", caught.exception.hint)
        self.assertEqual(_snapshot(self.root), before)
        self.assertEqual(registry.get(self.project_id), entry)

    def test_every_provider_has_a_case(self):
        self.assertEqual(set(TARGETS), set(providers.ALL_PROVIDERS))

    def test_a_path_inside_the_folder_is_refused_for_every_provider(self):
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                self._assert_refused(provider, self.root / TARGETS[provider])

    def test_a_link_into_the_folder_is_refused(self):
        link = self.tmp / "shortcut"
        self._symlink(link, self.harness)
        self._assert_refused("claude", link)

    def test_a_link_inside_the_folder_is_refused(self):
        elsewhere = self.tmp / "core" / "agents"
        elsewhere.mkdir(parents=True)
        self._symlink(self.harness / "agents", elsewhere)
        self._assert_refused("claude", self.harness / "agents")

    def test_no_path_from_a_working_directory_inside_the_folder_is_refused(self):
        previous = os.getcwd()
        os.chdir(str(self.harness))
        try:
            self._assert_refused("claude", None)
        finally:
            os.chdir(previous)

    def test_the_project_folder_is_unbound(self):
        registry.upsert(self.project_id, self.root, ["claude"], "copy")
        bind.unbind(self.root)
        self.assertIsNone(registry.get(self.project_id))

    def test_the_project_id_still_unbinds_an_entry_recorded_inside_the_folder(self):
        identity = "8f14e45f-ea0c-4c2b-9c1f-2b1f9a7d3e10"
        registry.upsert(identity, self.harness, ["claude"], "copy")
        bind.unbind(project_id=identity)
        self.assertIsNone(registry.get(identity))


class MigrateTest(_Base):
    def setUp(self):
        super().setUp()
        self.install_version("3.0.0", activate=True)
        bind.bind(self.root, provider_names=["claude"], mode="vendored")
        project_id = project.load(self.root)["project_id"]
        bind.unbind(self.root, keep_artifacts=True)
        bind.manifest_file(project_id).unlink()
        project.project_file(self.root).unlink()
        shutil.rmtree(str(self.root / ".claude"), ignore_errors=True)
        memory = self.harness / "user-data"
        memory.mkdir(parents=True, exist_ok=True)
        (memory / "session-summary.md").write_text("## old entry\n", encoding="utf-8")
        self.assertTrue(migrate.detect(self.root)["is_v2"])

    def test_plan_targets_the_parent_and_writes_nothing(self):
        before = _snapshot(self.root)
        preview = migrate.plan(self.harness, provider_names=["claude"], mode="copy")
        self.assertEqual(preview["path"], str(self.root))
        self.assertEqual(_snapshot(self.root), before)

    def test_apply_migrates_the_parent(self):
        result = migrate.apply(self.harness / "user-data", provider_names=["claude"], mode="copy")
        self.assertEqual(result["path"], str(self.root))
        self.assertTrue(project.project_file(self.root).is_file())
        self.assertFalse((self.harness / project.PROJECT_DIR).exists())
        self.assertFalse((self.harness / ".claude").exists())
        self.assertFalse(project.project_file(self.harness / "user-data").exists())


if __name__ == "__main__":
    unittest.main()
