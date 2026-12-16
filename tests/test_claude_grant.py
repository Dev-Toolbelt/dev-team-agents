"""The read grant a link bind gives Claude Code on the store's `core/versions`, and its Edit deny."""

import json
import os
import shutil
import subprocess
import unittest
from pathlib import Path
from unittest import mock

from devteam_support import REPO_ROOT, StoreTestCase, requires_bash

from devteam import bind, claude_grant, headless, paths, providers, versions

SETTINGS = ".claude/settings.local.json"

#: Whether a link bind of this provider alone writes the grant. One entry per provider in
#: `providers.ALL_PROVIDERS`: a new provider needs a decision here.
GRANTED = {"claude": True, "opencode": False, "codex": False}

TOOLS = {"claude": (), "opencode": ("bash", "python3", "jq"), "codex": ("bash", "python3")}


class Base(StoreTestCase):
    def setUp(self):
        super().setUp()
        self.install_version("3.0.0", activate=True)
        self.root = self.new_project()

    def bind(self, mode="link"):
        return bind.bind(self.root, provider_names=["claude"], mode=mode)

    def settings(self, root=None):
        path = (root or self.root) / SETTINGS
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}

    def write_settings(self, data):
        path = self.root / SETTINGS
        path.parent.mkdir(exist_ok=True)
        path.write_text(json.dumps(data), encoding="utf-8")
        return path

    def assert_no_grant(self, root=None):
        permissions = self.settings(root).get("permissions", {})
        self.assertNotIn("additionalDirectories", permissions)
        self.assertNotIn("deny", permissions)


class DesiredEntriesTest(Base):
    def test_only_core_versions_is_named_and_every_spelling_is_denied(self):
        versions_dir = paths.versions_dir()
        desired = claude_grant.desired_entries()
        spellings = list(dict.fromkeys([str(versions_dir.resolve()), str(versions_dir)]))
        self.assertEqual(desired["additionalDirectories"], spellings)
        self.assertEqual(
            desired["deny"],
            ["Edit(/{}/**)".format(headless._posix_path(item)) for item in spellings],
        )

    def test_a_versions_directory_that_is_a_link_is_refused(self):
        with mock.patch.object(paths, "is_link", return_value=True):
            with self.assertRaises(ValueError):
                claude_grant.desired_entries()

    def test_a_path_no_rule_can_name_is_refused(self):
        with mock.patch.object(paths, "versions_dir", return_value=self.tmp / "st(ore)" / "versions"):
            with self.assertRaises(ValueError):
                claude_grant.desired_entries()


@unittest.skipIf(os.name == "nt", "link binds need symlinks")
class BindGrantTest(Base):
    def test_bind_writes_grant_and_deny_together_and_records_them(self):
        result = self.bind()
        desired = claude_grant.desired_entries()
        permissions = self.settings()["permissions"]
        self.assertEqual(permissions["additionalDirectories"], desired["additionalDirectories"])
        self.assertEqual(permissions["deny"], desired["deny"])
        self.assertNotIn("allow", permissions)
        records = bind.read_manifest(result["project_id"])[claude_grant.MANIFEST_KEY]
        record = records[str(self.root.resolve())]
        self.assertEqual(record["additionalDirectories"], desired["additionalDirectories"])
        self.assertEqual(record["deny"], desired["deny"])

    def test_the_committed_settings_file_gets_nothing(self):
        self.bind()
        committed = (self.root / ".claude" / "settings.json").read_text(encoding="utf-8")
        self.assertNotIn("additionalDirectories", committed)
        self.assertNotIn(str(paths.versions_dir()), committed)

    def test_sync_is_idempotent(self):
        result = self.bind()
        first = (self.root / SETTINGS).read_bytes()
        record = bind.read_manifest(result["project_id"])[claude_grant.MANIFEST_KEY]
        for _ in range(2):
            bind.sync_project(result["project_id"])
            self.assertEqual((self.root / SETTINGS).read_bytes(), first)
            self.assertEqual(bind.read_manifest(result["project_id"])[claude_grant.MANIFEST_KEY], record)

    def test_sync_restores_a_missing_deny(self):
        result = self.bind()
        data = self.settings()
        del data["permissions"]["deny"]
        self.write_settings(data)
        bind.sync_project(result["project_id"])
        self.assertEqual(self.settings()["permissions"]["deny"], claude_grant.desired_entries()["deny"])

    def test_sync_replaces_the_entries_of_a_store_that_moved(self):
        desired = {"additionalDirectories": ["/old/versions"], "deny": ["Edit(///old/versions/**)"]}
        with mock.patch.object(claude_grant, "desired_entries", return_value=desired):
            result = self.bind()
        bind.sync_project(result["project_id"])
        permissions = self.settings()["permissions"]
        current = claude_grant.desired_entries()
        self.assertEqual(permissions["additionalDirectories"], current["additionalDirectories"])
        self.assertEqual(permissions["deny"], current["deny"])

    def test_unbind_removes_grant_deny_and_record(self):
        result = self.bind()
        unbound = bind.unbind(self.root)
        self.assert_no_grant()
        self.assertIn("{} (read grant)".format(SETTINGS), unbound["unlinked"])
        self.assertEqual(unbound["problems"], [])
        self.assertNotIn(claude_grant.MANIFEST_KEY, bind.read_manifest(result["project_id"]))

    def test_unbind_keeping_artifacts_keeps_the_grant(self):
        self.bind()
        before = (self.root / SETTINGS).read_bytes()
        bind.unbind(self.root, keep_artifacts=True)
        self.assertEqual((self.root / SETTINGS).read_bytes(), before)

    def test_user_entries_survive_bind_sync_and_unbind(self):
        mine = {
            "env": {"MINE": "1"},
            "permissions": {
                "allow": ["Bash(ls:*)"],
                "additionalDirectories": ["/my/notes"],
                "deny": ["Read(./.env)"],
            },
        }
        path = self.write_settings(mine)
        os.chmod(path, 0o600)
        result = self.bind()
        bind.sync_project(result["project_id"])
        data = self.settings()
        self.assertEqual(data["env"], mine["env"])
        self.assertEqual(data["permissions"]["allow"], mine["permissions"]["allow"])
        self.assertEqual(data["permissions"]["additionalDirectories"][0], "/my/notes")
        self.assertEqual(data["permissions"]["deny"][0], "Read(./.env)")
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        bind.unbind(self.root)
        self.assertEqual(self.settings(), mine)

    def test_entries_the_user_already_had_are_never_claimed(self):
        mine = {"permissions": dict(claude_grant.desired_entries())}
        self.write_settings(mine)
        result = self.bind()
        self.assertNotIn(claude_grant.MANIFEST_KEY, bind.read_manifest(result["project_id"]))
        bind.unbind(self.root)
        self.assertEqual(self.settings(), mine)

    def test_entries_the_user_adds_after_an_unbind_are_not_claimed_by_the_next(self):
        self.bind()
        bind.unbind(self.root)
        mine = {"permissions": dict(claude_grant.desired_entries())}
        self.write_settings(mine)
        self.bind()
        bind.unbind(self.root)
        self.assertEqual(self.settings(), mine)

    def test_copy_mode_gets_no_grant(self):
        self.bind(mode="copy")
        self.assert_no_grant()

    def test_vendored_mode_gets_no_grant(self):
        self.bind(mode="vendored")
        self.assert_no_grant()

    def test_leaving_link_mode_removes_the_grant(self):
        self.bind()
        self.bind(mode="copy")
        self.assert_no_grant()

    def test_no_grant_when_the_deny_cannot_be_written(self):
        emitter = mock.Mock()
        with mock.patch.object(headless, "_rule_paths", side_effect=ValueError("no rule")):
            bind.bind(self.root, provider_names=["claude"], mode="link", emitter=emitter)
        self.assert_no_grant()
        self.assertTrue(any("deny rule" in str(call) for call in emitter.warn.call_args_list))

    def track_settings(self):
        subprocess.run(["git", "add", "-f", "--", SETTINGS], cwd=str(self.root), check=True)

    def test_no_grant_when_git_tracks_the_settings_file(self):
        path = self.write_settings({"env": {"TEAM": "1"}})
        self.track_settings()
        before = path.read_bytes()
        emitter = mock.Mock()
        result = bind.bind(self.root, provider_names=["claude"], mode="link", emitter=emitter)
        self.assertEqual(path.read_bytes(), before)
        self.assertNotIn(claude_grant.MANIFEST_KEY, bind.read_manifest(result["project_id"]))
        self.assertTrue(any("tracked by git" in str(call) for call in emitter.warn.call_args_list))

    def test_an_owned_grant_is_withdrawn_once_git_tracks_the_settings_file(self):
        result = self.bind()
        self.track_settings()
        bind.sync_project(result["project_id"])
        self.assert_no_grant()
        self.assertNotIn(claude_grant.MANIFEST_KEY, bind.read_manifest(result["project_id"]))

    def test_no_grant_when_only_one_spelling_can_be_denied(self):
        real = headless._rule_path
        calls = []

        def only_first(path):
            calls.append(path)
            return real(path) if len(calls) == 1 else None

        with mock.patch.object(headless, "_rule_path", side_effect=only_first):
            self.bind()
        self.assert_no_grant()

    def test_an_owned_grant_is_withdrawn_when_the_deny_stops_being_writable(self):
        self.bind()
        with mock.patch.object(headless, "_rule_paths", side_effect=ValueError("no rule")):
            self.bind()
        self.assert_no_grant()

    def test_no_grant_when_the_settings_write_fails(self):
        real = claude_grant.jsonio.write_json_atomic

        def refuse(path, data, **kwargs):
            if Path(path).name == "settings.local.json":
                raise PermissionError("read-only")
            return real(path, data, **kwargs)

        with mock.patch.object(claude_grant.jsonio, "write_json_atomic", side_effect=refuse):
            result = self.bind()
        self.assert_no_grant()
        self.assertNotIn(claude_grant.MANIFEST_KEY, bind.read_manifest(result["project_id"]))

    def test_an_unexpected_shape_is_left_byte_for_byte(self):
        for text in ('{"permissions": {"deny": "all"}}', '{"permissions": []}', "[]", "{not json"):
            with self.subTest(text=text):
                path = self.root / SETTINGS
                path.parent.mkdir(exist_ok=True)
                path.write_text(text, encoding="utf-8")
                desired = claude_grant.desired_entries()
                with self.assertRaises(claude_grant.DevteamError):
                    claude_grant.reconcile(self.root, None, desired)
                self.assertEqual(path.read_text(encoding="utf-8"), text)

    def test_a_settings_link_is_not_followed(self):
        outside = self.tmp / "outside.json"
        outside.write_text("{}", encoding="utf-8")
        (self.root / ".claude").mkdir()
        (self.root / SETTINGS).symlink_to(outside)
        records = claude_grant.apply(self.root, {}, ["claude"], "link")
        self.assertEqual(records, {})
        self.assertEqual(outside.read_text(encoding="utf-8"), "{}")

    def bind_with_worktree(self):
        result = self.bind()
        env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")
        subprocess.run(["git", "add", "-f", ".dev-team-agents/project.json"], cwd=str(self.root), check=True)
        subprocess.run(
            ["git", "-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null", "commit", "-qm", "identity"],
            cwd=str(self.root), env=env, check=True,
        )
        worktree = self.tmp / "app-worktree"
        subprocess.run(
            ["git", "-c", "core.hooksPath=/dev/null", "worktree", "add", "-q", "-b", "side", str(worktree)],
            cwd=str(self.root), check=True,
        )
        bind.bind(worktree, provider_names=["claude"], mode="link")
        self.assertEqual(self.recorded(result), {str(self.root.resolve()), str(worktree.resolve())})
        return result, worktree

    def recorded(self, result):
        return set(bind.read_manifest(result["project_id"]).get(claude_grant.MANIFEST_KEY, {}))

    def test_unbinding_a_worktree_leaves_the_grant_of_the_main_checkout(self):
        result, worktree = self.bind_with_worktree()
        before = (self.root / SETTINGS).read_bytes()
        bind.unbind(worktree)
        self.assert_no_grant(worktree)
        self.assertEqual((self.root / SETTINGS).read_bytes(), before)
        self.assertEqual(self.recorded(result), {str(self.root.resolve())})
        bind.unbind(self.root)
        self.assert_no_grant()
        self.assertEqual(self.recorded(result), set())

    def test_unbinding_the_main_checkout_leaves_the_grant_of_a_worktree(self):
        result, worktree = self.bind_with_worktree()
        before = (worktree / SETTINGS).read_bytes()
        bind.unbind(self.root)
        self.assert_no_grant()
        self.assertEqual((worktree / SETTINGS).read_bytes(), before)
        self.assertEqual(self.recorded(result), {str(worktree.resolve())})
        bind.unbind(worktree)
        self.assert_no_grant(worktree)
        self.assertEqual(self.recorded(result), set())

    def test_a_checkout_that_is_away_keeps_its_record(self):
        record = {"deny": ["Edit(///x/**)"]}
        away = self.tmp.resolve() / "unmounted"
        manifest = {claude_grant.MANIFEST_KEY: {str(away): record}}
        self.assertEqual(claude_grant.remove("id", manifest, away), ({str(away): record}, False, []))


@requires_bash()
@unittest.skipIf(os.name == "nt", "link binds need symlinks")
class ProviderParityTest(StoreTestCase):
    def setUp(self):
        super().setUp()
        versions.install_from_tree(REPO_ROOT, version="9.9.9", force=True, make_current=True)
        fake_home = self.tmp / "fake-home"
        fake_home.mkdir()
        patcher = mock.patch.dict(os.environ, {"HOME": str(fake_home)})
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_every_provider_has_a_case(self):
        self.assertEqual(set(GRANTED), set(providers.ALL_PROVIDERS))
        self.assertEqual(set(TOOLS), set(providers.ALL_PROVIDERS))

    def test_only_claude_gets_the_grant(self):
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                missing = [tool for tool in TOOLS[provider] if shutil.which(tool) is None]
                if missing:
                    self.skipTest("{} needs {}".format(provider, ", ".join(missing)))
                root = self.new_project("app-" + provider)
                result = bind.bind(root, provider_names=[provider], mode="link")
                manifest = bind.read_manifest(result["project_id"])
                path = root / SETTINGS
                text = path.read_text(encoding="utf-8") if path.exists() else ""
                self.assertEqual("additionalDirectories" in text, GRANTED[provider])
                self.assertEqual(claude_grant.MANIFEST_KEY in manifest, GRANTED[provider])


if __name__ == "__main__":
    unittest.main()
