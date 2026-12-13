"""Regression coverage for ADR-0100 GitHub project preparation."""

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

        git_prepare._secure_fetch(self.local, str(self.remote), {}, "secret-token", None)

        self.assertEqual(git(self.local, "rev-parse", "v1").stdout.strip(), before)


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
        def local_fetch(root, _url, auth, token, basic):
            return self.original_fetch(root, str(self.remote), auth, token, basic)
        with mock.patch.object(git_prepare, "_secure_fetch", side_effect=local_fetch):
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

    def test_fast_forwards_tracked_file_despite_bound_artifacts(self):
        """[spec:github-project-sync#S6]"""
        self.prepare()
        (self.root / "notes.txt").write_text("untracked\n", encoding="utf-8")
        self.remote_commit("README.md", "remote two\n")
        result = self.prepare()
        self.assertEqual((self.root / "README.md").read_text(encoding="utf-8"), "remote two\n")
        self.assertEqual((self.root / "notes.txt").read_text(encoding="utf-8"), "untracked\n")
        self.assertTrue(any(item["id"] == "fast-forward" for item in result["phases"]))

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
