"""Regression coverage for ADR-0102 GitHub project preparation."""

from __future__ import annotations

import os
import subprocess
import unittest
from pathlib import Path
from unittest import mock

from devteam_support import StoreTestCase
from devteam import bind, git_prepare, integrations
from devteam.errors import ConflictError


def git(root, *args, check=True):
    env = dict(
        os.environ,
        GIT_AUTHOR_NAME="test",
        GIT_AUTHOR_EMAIL="test@example.invalid",
        GIT_COMMITTER_NAME="test",
        GIT_COMMITTER_EMAIL="test@example.invalid",
    )
    return subprocess.run(["git", *args], cwd=str(root), env=env, check=check,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)


def local_network_patch(remote, authenticated_calls=None):
    """Replace only the authenticated network call with an isolated local fixture."""
    original = git_prepare._run

    def run(root, *args, env=None, avoid=()):
        if env is None:
            return original(root, *args, env=env, avoid=avoid)
        if authenticated_calls is not None:
            authenticated_calls.append((Path(root), args, dict(env)))
        arguments = list(args)
        fetch = arguments.index("fetch")
        remote_index = fetch + 1
        while arguments[remote_index].startswith("-"):
            remote_index += 1
        arguments[remote_index] = remote.as_uri()
        return original(root, "-c", "protocol.file.allow=always", *arguments,
                        env=None, avoid=avoid)

    return mock.patch.object(git_prepare, "_run", side_effect=run)


class GitPrepareTransportRegressionTest(StoreTestCase):
    """The transport import must never overwrite a caller's existing tag."""

    def setUp(self):
        super().setUp()
        self.remote = self.tmp / "remote.git"
        self.seed = self.tmp / "seed"
        self.local = self.tmp / "local"
        self.remote.mkdir()
        git(self.remote, "init", "--bare")
        self.seed.mkdir()
        git(self.seed, "init", "-b", "trunk")
        (self.seed / "README.md").write_text("remote\n", encoding="utf-8")
        git(self.seed, "add", "README.md")
        git(self.seed, "commit", "-m", "remote")
        git(self.seed, "tag", "v1")
        git(self.seed, "remote", "add", "origin", str(self.remote))
        git(self.seed, "push", "origin", "trunk", "v1")
        self.local.mkdir()
        git(self.local, "init", "-b", "trunk")
        (self.local / "README.md").write_text("local\n", encoding="utf-8")
        git(self.local, "add", "README.md")
        git(self.local, "commit", "-m", "local")
        git(self.local, "tag", "v1")

    def test_fetch_does_not_force_overwrite_an_existing_tag(self):
        """[spec:github-project-sync#S11]"""
        before = git(self.local, "rev-parse", "v1").stdout.strip()

        with local_network_patch(self.remote):
            git_prepare._secure_fetch(
                self.local, "https://github.invalid/owner/repo.git", {"AUTH": "secret"},
                "secret-token", None)

        self.assertEqual(git(self.local, "rev-parse", "v1").stdout.strip(), before)

    def test_authentication_reaches_only_the_isolated_network_fetch(self):
        calls = []
        with local_network_patch(self.remote, calls):
            git_prepare._secure_fetch(
                self.local, "https://github.invalid/owner/repo.git", {"AUTH": "secret"},
                "secret-token", None)

        self.assertEqual(len(calls), 1)
        root, args, env = calls[0]
        self.assertNotEqual(root, self.local)
        self.assertIn("fetch", args)
        self.assertEqual(env, {"AUTH": "secret"})


class LocalGitHub:
    name = "github"
    fields = [{"key": "repository", "scope": "project", "prepare": True}]

    def get_repository(self, _account, _token, _owner, _name):
        return {"default_branch": "trunk"}

    def normalize(self, _key, value):
        return value


class GitPrepareBoundProjectTest(StoreTestCase):
    """True bind fixtures beside local bare Git repositories only."""

    def setUp(self):
        super().setUp()
        self.install_version("3.0.0", activate=True)
        self.remote, self.seed, self.root = self.tmp / "remote.git", self.tmp / "seed", self.tmp / "project"
        git(self.tmp, "init", "--bare", str(self.remote))
        self.seed.mkdir()
        git(self.seed, "init", "-b", "trunk")
        (self.seed / "README.md").write_text("remote one\n", encoding="utf-8")
        git(self.seed, "add", "README.md")
        git(self.seed, "commit", "-m", "initial")
        git(self.seed, "remote", "add", "origin", str(self.remote))
        git(self.seed, "push", "origin", "trunk")
        git(self.remote, "symbolic-ref", "HEAD", "refs/heads/trunk")
        self.root.mkdir()
        self.project_id = bind.bind(self.root, provider_names=["claude"])["project_id"]
        self.adapter, self.original_fetch = LocalGitHub(), git_prepare._secure_fetch

    def prepare(self):
        with local_network_patch(self.remote):
            return git_prepare.prepare(self.root, self.project_id, self.adapter,
                                       {"api_url": "https://api.github.invalid"}, "token", "owner/repo")

    def remote_commit(self, relative, content):
        path = self.seed / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        git(self.seed, "add", relative)
        git(self.seed, "commit", "-m", "update " + relative)
        git(self.seed, "push", "origin", "trunk")

    def assert_conflict(self, reason):
        with self.assertRaises(ConflictError) as caught:
            self.prepare()
        self.assertEqual(caught.exception.details["reason"], reason)

    def test_bootstraps_bound_project_and_retries_with_tracking(self):
        """[spec:github-project-sync#S2] [spec:github-project-sync#S7]"""
        first = self.prepare()
        repeat = self.prepare()
        self.assertEqual((self.root / "README.md").read_text(encoding="utf-8"), "remote one\n")
        self.assertEqual(git(self.root, "rev-parse", "--abbrev-ref", "HEAD").stdout.strip(), "trunk")
        self.assertEqual(git(self.root, "rev-parse", "--abbrev-ref", "@{u}").stdout.strip(), "origin/trunk")
        self.assertTrue((self.root / ".claude").exists())
        self.assertEqual(first["default_branch"], "trunk")
        self.assertTrue(any(item["id"] == "git-init" and item["status"] == "skipped" for item in repeat["phases"]))

    def test_keeps_remote_ignore_managed_block_and_nonoverlap_user_file(self):
        """[spec:github-project-sync#S3]"""
        self.remote_commit(".gitignore", "dist/\n")
        (self.root / "notes.txt").write_text("local\n", encoding="utf-8")
        self.prepare()
        self.assertEqual((self.root / "notes.txt").read_text(encoding="utf-8"), "local\n")
        content = (self.root / ".gitignore").read_text(encoding="utf-8")
        self.assertIn("dist/\n", content)
        self.assertIn("# >>> dev-team-agents", content)

    def test_refuses_ignored_overlapping_path_before_checkout(self):
        """[spec:github-project-sync#S4]"""
        self.remote_commit(".gitignore", "dist/\n")
        path = self.seed / "dist" / "build.txt"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("remote\n", encoding="utf-8")
        git(self.seed, "add", "-f", "dist/build.txt")
        git(self.seed, "commit", "-m", "remote ignored path")
        git(self.seed, "push", "origin", "trunk")
        (self.root / "dist").mkdir()
        (self.root / "dist" / "build.txt").write_text("local\n", encoding="utf-8")
        self.assert_conflict("path_collision")
        self.assertEqual((self.root / "dist" / "build.txt").read_text(encoding="utf-8"), "local\n")

    def test_restores_managed_ignore_when_checkout_hygiene_fails(self):
        """[spec:github-project-sync#S11] Temporary ignore removal is failure-safe."""
        self.remote_commit(".gitignore", "dist/\n")
        before = (self.root / ".gitignore").read_text(encoding="utf-8")
        original = git_prepare._hygiene
        calls = 0

        def fail_after_checkout(root, project_id):
            nonlocal calls
            calls += 1
            if calls == 2:
                raise RuntimeError("hygiene failed")
            return original(root, project_id)

        with mock.patch.object(git_prepare, "_hygiene", side_effect=fail_after_checkout):
            with self.assertRaises(RuntimeError):
                self.prepare()

        self.assertEqual((self.root / ".gitignore").read_text(encoding="utf-8"), before)

    def test_fast_forwards_tracked_file_despite_bound_artifacts(self):
        """[spec:github-project-sync#S6]"""
        self.prepare()
        (self.root / "notes.txt").write_text("untracked\n", encoding="utf-8")
        self.remote_commit("README.md", "remote two\n")
        result = self.prepare()
        self.assertEqual((self.root / "README.md").read_text(encoding="utf-8"), "remote two\n")
        self.assertEqual((self.root / "notes.txt").read_text(encoding="utf-8"), "untracked\n")
        self.assertTrue(any(item["id"] == "fast-forward" for item in result["phases"]))

    def test_refuses_ignored_file_ancestor_before_fast_forward(self):
        self.prepare()
        exclude = self.root / ".git" / "info" / "exclude"
        exclude.write_text(exclude.read_text(encoding="utf-8") + "\nfolder\n", encoding="utf-8")
        local = self.root / "folder"
        local.write_bytes(b"local")
        self.remote_commit("folder/item", "incoming")

        self.assert_conflict("path_collision")
        self.assertEqual(local.read_bytes(), b"local")
        self.assertTrue(local.is_file())

    def test_refuses_ignored_equal_path_before_fast_forward(self):
        self.prepare()
        exclude = self.root / ".git" / "info" / "exclude"
        exclude.write_text(exclude.read_text(encoding="utf-8") + "\nconflict.txt\n", encoding="utf-8")
        local = self.root / "conflict.txt"
        local.write_bytes(b"local")
        self.remote_commit("conflict.txt", "incoming")

        self.assert_conflict("path_collision")
        self.assertEqual(local.read_bytes(), b"local")

    def test_refuses_symlink_ancestor_before_fast_forward(self):
        self.prepare()
        outside = self.tmp / "outside"
        outside.mkdir()
        link = self.root / "folder"
        link.symlink_to(outside, target_is_directory=True)
        self.remote_commit("folder/item", "incoming")

        self.assert_conflict("path_collision")
        self.assertTrue(link.is_symlink())

    def test_local_ahead_dirty_worktree_is_safe_fetch_only(self):
        self.prepare()
        (self.root / "ahead.txt").write_text("ahead\n", encoding="utf-8")
        git(self.root, "add", "ahead.txt")
        git(self.root, "commit", "-m", "ahead")
        (self.root / "dirty.txt").write_text("dirty\n", encoding="utf-8")

        self.prepare()

        self.assertEqual((self.root / "ahead.txt").read_text(encoding="utf-8"), "ahead\n")
        self.assertEqual((self.root / "dirty.txt").read_text(encoding="utf-8"), "dirty\n")

    def test_branch_without_upstream_or_remote_match_is_safe_fetch_only(self):
        self.prepare()
        git(self.root, "checkout", "-b", "mybranch")

        self.prepare()

        self.assertEqual(git(self.root, "branch", "--show-current").stdout.strip(), "mybranch")
        self.assertNotEqual(git(self.root, "rev-parse", "--abbrev-ref", "@{u}", check=False).returncode, 0)

    def test_fast_forward_merges_remote_ignore_changes_and_reapplies_managed_block(self):
        self.prepare()
        self.remote_commit(".gitignore", "dist/\n")
        self.prepare()
        self.remote_commit(".gitignore", "dist/\ncache/\n")

        self.prepare()

        content = (self.root / ".gitignore").read_text(encoding="utf-8")
        self.assertIn("dist/\ncache/\n", content)
        self.assertIn("# >>> dev-team-agents", content)

    def test_fast_forward_adds_and_removes_remote_ignore_around_managed_block(self):
        self.prepare()
        self.remote_commit(".gitignore", "dist/\n")
        self.prepare()
        git(self.seed, "rm", ".gitignore")
        git(self.seed, "commit", "-m", "remove ignore")
        git(self.seed, "push", "origin", "trunk")

        self.prepare()

        content = (self.root / ".gitignore").read_text(encoding="utf-8")
        self.assertIn("# >>> dev-team-agents", content)
        self.assertNotIn("dist/\n", content)

    def test_compatible_history_without_origin_fast_forwards_then_tracks(self):
        """[spec:github-project-sync#S5] Origin and upstream wait for safe ancestry checks."""
        self.prepare()
        git(self.root, "remote", "remove", "origin")
        git(self.root, "config", "--unset-all", "branch.trunk.remote", check=False)
        git(self.root, "config", "--unset-all", "branch.trunk.merge", check=False)
        self.remote_commit("README.md", "remote two\n")

        self.prepare()

        self.assertEqual((self.root / "README.md").read_text(encoding="utf-8"), "remote two\n")
        self.assertEqual(git(self.root, "remote", "get-url", "origin").returncode, 0)
        self.assertEqual(git(self.root, "rev-parse", "--abbrev-ref", "@{u}").stdout.strip(), "origin/trunk")

    def test_diverged_or_dirty_update_does_not_set_missing_upstream(self):
        """[spec:github-project-sync#S9] Rejection leaves a branch without tracking unchanged."""
        self.prepare()
        git(self.root, "config", "--unset-all", "branch.trunk.remote", check=False)
        git(self.root, "config", "--unset-all", "branch.trunk.merge", check=False)
        (self.root / "README.md").write_text("local commit\n", encoding="utf-8")
        git(self.root, "add", "README.md")
        git(self.root, "commit", "-m", "local")
        self.remote_commit("README.md", "remote two\n")
        self.assert_conflict("diverged")
        self.assertNotEqual(git(self.root, "rev-parse", "--abbrev-ref", "@{u}", check=False).returncode, 0)

    def test_refuses_dirty_and_origin_mismatch_without_mutating_files(self):
        """[spec:github-project-sync#S8] [spec:github-project-sync#S9]"""
        self.prepare()
        (self.root / "README.md").write_text("edited\n", encoding="utf-8")
        self.remote_commit("README.md", "remote two\n")
        self.assert_conflict("dirty_worktree")
        self.assertEqual((self.root / "README.md").read_text(encoding="utf-8"), "edited\n")
        git(self.root, "checkout", "--", "README.md")
        git(self.root, "remote", "set-url", "origin", str(self.tmp / "other.git"))
        self.assert_conflict("origin_mismatch")

    def test_rejects_remote_machine_local_artifact(self):
        """[spec:github-project-sync#S13]"""
        manifest = bind.read_manifest(self.project_id)
        artifact = next(item["path"] for item in manifest["artifacts"]
                        if item["kind"] in bind.MACHINE_LOCAL_KINDS)
        self.remote_commit(artifact, "remote artifact\n")
        self.assert_conflict("tracked_managed_artifact")

    def test_empty_remote_initializes_without_committing_user_files(self):
        """[spec:github-project-sync#S1]"""
        empty = self.tmp / "empty.git"
        git(self.tmp, "init", "--bare", str(empty))
        (self.root / "user.txt").write_text("keep\n", encoding="utf-8")
        self.remote = empty
        result = self.prepare()
        self.assertIsNone(result["default_branch"])
        self.assertEqual(git(self.root, "rev-list", "--count", "HEAD", check=False).returncode, 128)
        self.assertEqual((self.root / "user.txt").read_text(encoding="utf-8"), "keep\n")

    def test_stale_remote_tracking_ref_cannot_supply_a_missing_default_branch(self):
        """[spec:github-project-sync#S7] Only this fetch's branch set is authoritative."""
        self.prepare()
        git(self.seed, "checkout", "-b", "replacement")
        (self.seed / "replacement.txt").write_text("fresh\n", encoding="utf-8")
        git(self.seed, "add", "replacement.txt")
        git(self.seed, "commit", "-m", "replacement")
        git(self.seed, "push", "origin", "replacement")
        git(self.remote, "symbolic-ref", "HEAD", "refs/heads/replacement")
        git(self.seed, "push", "origin", ":trunk")

        self.assert_conflict("default_branch_missing")
        self.assertEqual(git(self.root, "show-ref", "--verify", "refs/remotes/origin/trunk").returncode, 0)


class GitPrepareSafetyTest(StoreTestCase):
    def setUp(self):
        super().setUp()
        self.install_version("3.0.0", activate=True)

    def test_refuses_enclosing_repository_before_initializing_child(self):
        """[spec:github-project-sync#S12]"""
        parent, child = self.tmp / "parent", self.tmp / "parent" / "child"
        parent.mkdir()
        git(parent, "init", "-b", "trunk")
        child.mkdir()
        project_id = bind.bind(child, provider_names=["claude"])["project_id"]
        with self.assertRaises(ConflictError) as caught:
            git_prepare.prepare(child, project_id, LocalGitHub(),
                                {"api_url": "https://api.github.invalid"}, "token", "owner/repo")
        self.assertEqual(caught.exception.details["reason"], "enclosing_repository")
        self.assertFalse((child / ".git").exists())

    def test_refuses_git_symlink_before_mutating_project(self):
        """[spec:github-project-sync#S11] A gitdir symlink cannot redirect local writes."""
        root, outside = self.tmp / "project", self.tmp / "outside"
        root.mkdir()
        outside.mkdir()
        project_id = bind.bind(root, provider_names=["claude"])["project_id"]
        (root / ".git").symlink_to(outside, target_is_directory=True)

        with self.assertRaises(ConflictError) as caught:
            git_prepare.prepare(root, project_id, LocalGitHub(),
                                {"api_url": "https://api.github.invalid"}, "token", "owner/repo")

        self.assertEqual(caught.exception.details["reason"], "enclosing_repository")
        self.assertEqual(list(outside.iterdir()), [])

    def test_refuses_local_url_rewrite_before_fetch_or_origin_mutation(self):
        """[spec:github-project-sync#S11] Repository URL rewrites are never executed."""
        root = self.tmp / "project"
        root.mkdir()
        project_id = bind.bind(root, provider_names=["claude"])["project_id"]
        git(root, "init", "-b", "trunk")
        git(root, "config", "url.file:///tmp/unsafe.insteadOf", "https://")

        with self.assertRaises(ConflictError) as caught:
            git_prepare.prepare(root, project_id, LocalGitHub(),
                                {"api_url": "https://api.github.invalid"}, "token", "owner/repo")

        self.assertEqual(caught.exception.details["reason"], "git_failed")
        self.assertNotEqual(git(root, "remote", "get-url", "origin", check=False).returncode, 0)
        self.assertEqual(git(root, "show-ref", check=False).returncode, 1)

    def test_prepare_persists_binding_only_after_git_preparation_succeeds(self):
        """[spec:github-project-sync#S4]"""
        root = self.tmp / "project"
        root.mkdir()
        project_id = bind.bind(root, provider_names=["claude"])["project_id"]
        with mock.patch.object(integrations, "get_adapter", return_value=LocalGitHub()), \
             mock.patch.object(integrations, "_require_ready", return_value=({}, "token", None)), \
             mock.patch("devteam.git_prepare.prepare", side_effect=ConflictError("collision", details={"reason": "path_collision"})):
            with self.assertRaises(ConflictError):
                integrations.prepare("github", "repository", "owner/repo", root, project_id)
        self.assertNotIn("repository", integrations.read_project(root, "github"))

    def test_canonical_prepare_requires_literal_command_prefix(self):
        """[spec:github-project-sync#S10]"""
        self.assertTrue(integrations.is_canonical_prepare(
            ["integration", "prepare", "github", "repository"], "github", "repository"))
        self.assertFalse(integrations.is_canonical_prepare(
            ["--json", "integration", "prepare", "github", "repository"], "github", "repository"))


if __name__ == "__main__":
    unittest.main()
