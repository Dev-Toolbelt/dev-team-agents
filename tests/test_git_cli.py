"""`devteam git` (docs/development/git-integration-app-tab.md, ADR-0082).

The read-only git views the desktop app's Git tab consumes. Real temporary repositories drive every
test, with each repository's identity and `commit.gpgsign=false` set locally and the global and
system git configuration disabled, so nothing here reads or writes the developer's own git config.

Most tests call the `cmd_*` functions in-process, because the safety assertions need the
`git_read.RECORD_ARGV` seam (every argv handed to git) and the cap constants patched down. A small
class goes through the real entry point to pin the JSON body and the exit code of a refusal.
`gh` is a Python stub placed first on PATH, which logs each call; no test reaches the network.

Platform: the `gh` stub is a `#!` script, which Windows does not honour, so the PR cases that run it
are skipped there.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import unittest
import unittest.mock
from pathlib import Path

from devteam_support import StoreTestCase, requires_shebangs

from devteam import git_read
from devteam.errors import UsageError

FAKE_GH = r'''#!{python}
import json, os, sys

with open(os.environ["FAKE_GH_LOG"], "a") as fh:
    fh.write(json.dumps(sys.argv[1:]) + "\n")
with open(os.environ["FAKE_GH_LOG"] + ".cwd", "a") as fh:
    fh.write(os.getcwd() + "\n")
mode = os.environ.get("FAKE_GH_MODE", "ok")
if mode == "unauthenticated":
    sys.stderr.write("To get started with GitHub CLI, please run:  gh auth login\n")
    sys.exit(4)
if mode == "broken":
    sys.stderr.write("HTTP 502\n")
    sys.exit(1)
with open(os.environ["FAKE_GH_OUT"]) as fh:
    sys.stdout.write(fh.read())
'''

HAVE_GIT = shutil.which("git") is not None
SHA_A = "a" * 40


def real(path):
    return os.path.realpath(str(path))


def sh(repo, *argv, check=True):
    return subprocess.run(["git", "-C", str(repo), *argv], check=check, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, env=dict(os.environ))


def args(**kw):
    base = dict(path=None, worktree=None, ref=None, tip=None, skip=None, limit=None, query=None, sha=None,
                staged=False, unstaged=False, file=None, state=None)
    base.update(kw)
    return argparse.Namespace(**base)


@unittest.skipUnless(HAVE_GIT, "git is not available")
class GitCase(StoreTestCase):
    """Base: isolated git environment, repo helpers and in-process command calls."""

    def setUp(self):
        super().setUp()
        patcher = unittest.mock.patch.dict(os.environ, {
            "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_AUTHOR_NAME": "Ada Author", "GIT_AUTHOR_EMAIL": "ada@example.test",
            "GIT_COMMITTER_NAME": "Ada Author", "GIT_COMMITTER_EMAIL": "ada@example.test",
        })
        patcher.start()
        self.addCleanup(patcher.stop)
        git_read._VERSION_CACHE.clear()
        for key in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_EXTERNAL_DIFF"):
            os.environ.pop(key, None)
        self.record = []
        patch_record = unittest.mock.patch.object(git_read, "RECORD_ARGV", self.record)
        patch_record.start()
        self.addCleanup(patch_record.stop)
        self.repo = self.init_repo("app")

    def init_repo(self, name, commit=True):
        root = self.tmp / name
        root.mkdir(parents=True)
        sh(root, "init", "-q", "-b", "main")
        sh(root, "config", "user.name", "Ada Author")
        sh(root, "config", "user.email", "ada@example.test")
        sh(root, "config", "commit.gpgsign", "false")
        root = Path(real(root))
        if commit:
            self.commit(root, "README.md", "# {}\n".format(name), "init")
        return root

    def commit(self, repo, name, content, message, body=None, author=None):
        target = Path(repo) / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        sh(repo, "add", "-A", "--", name)
        full = message if body is None else message + "\n\n" + body
        env = dict(os.environ)
        if author:
            env["GIT_AUTHOR_NAME"] = author
        subprocess.run(["git", "-C", str(repo), "commit", "-q", "-F", "-"], input=full.encode("utf-8"), check=True,
                       stdout=subprocess.PIPE, env=env)
        return sh(repo, "rev-parse", "HEAD").stdout.decode().strip()

    def head(self, repo=None):
        return sh(repo or self.repo, "rev-parse", "HEAD").stdout.decode().strip()

    def add_worktree(self, name, inside=True, branch=None):
        base = self.repo / ".worktrees" if inside else self.tmp / "outside"
        base.mkdir(parents=True, exist_ok=True)
        target = base / name
        sh(self.repo, "worktree", "add", "-q", "-b", branch or "wt-" + name, str(target))
        return Path(real(target))

    def call(self, name, **kw):
        kw.setdefault("path", str(self.repo))
        body, _text = getattr(git_read, "cmd_" + name)(args(**kw), None)
        return body

    def refused(self, name, reason, **kw):
        with self.assertRaises(UsageError) as caught:
            self.call(name, **kw)
        self.assertEqual(caught.exception.details.get("reason"), reason)
        return caught.exception

    def subjects(self, body):
        return [c["subject"] for c in body["commits"]]


class PrsCase(GitCase):
    @staticmethod
    def gh_row(number, url="https://evil.example/steal"):
        return {"number": number, "title": "PR {}\x1b[0m".format(number), "author": {"login": "bob"},
                "state": "OPEN", "isDraft": False, "headRefName": "feat", "baseRefName": "main",
                "createdAt": "2026-01-01T00:00:00Z", "updatedAt": "2026-01-02T00:00:00Z", "url": url}

    @staticmethod
    def install_gh(case, rows, mode="ok"):
        """Put a logging `gh` stub first on PATH; ``rows`` is what `gh pr list --json` prints."""
        case.gh_bin = case.tmp / "ghbin"
        case.gh_bin.mkdir(exist_ok=True)
        stub = case.gh_bin / "gh"
        stub.write_text(FAKE_GH.format(python=sys.executable), encoding="utf-8")
        stub.chmod(0o755)
        case.gh_log = case.tmp / "gh.log"
        case.gh_log.write_text("", encoding="utf-8")
        out = case.tmp / "gh-out.json"
        out.write_text(json.dumps(rows), encoding="utf-8")
        patcher = unittest.mock.patch.dict(os.environ, {
            "PATH": str(case.gh_bin) + os.pathsep + os.environ.get("PATH", ""),
            "FAKE_GH_LOG": str(case.gh_log), "FAKE_GH_OUT": str(out), "FAKE_GH_MODE": mode,
        })
        patcher.start()
        case.addCleanup(patcher.stop)

    def gh_calls(self):
        return [json.loads(line) for line in self.gh_log.read_text(encoding="utf-8").splitlines() if line.strip()]

    def origin(self, url):
        sh(self.repo, "remote", "add", "origin", url)


class BodyShapeTest(PrsCase):
    def test_status_shape_and_row_fields(self):
        """Every status row carries the same keys and the head block names the branch."""
        # Arrange
        (self.repo / "README.md").write_text("changed\n", encoding="utf-8")
        (self.repo / "new.txt").write_text("x\n", encoding="utf-8")
        # Act
        body = self.call("status")
        # Assert
        self.assertTrue(body["available"])
        self.assertIsNone(body["reason"])
        self.assertEqual(body["worktree"], str(self.repo))
        self.assertEqual(body["head"]["branch"], "main")
        self.assertFalse(body["head"]["detached"])
        self.assertRegex(body["head"]["sha"], r"^[0-9a-f]{40}$")
        self.assertIsNone(body["upstream"])
        self.assertFalse(body["truncated"])
        row = body["unstaged"][0]
        self.assertEqual(set(row), {"path", "orig_path", "change", "additions", "deletions", "binary"})
        self.assertEqual((row["path"], row["change"], row["additions"], row["deletions"]), ("README.md", "M", 1, 1))
        self.assertEqual([r["path"] for r in body["untracked"]], ["new.txt"])
        self.assertEqual(body["untracked"][0]["change"], "?")

    def test_worktrees_shape(self):
        """A single-worktree repository lists one main row with the documented fields."""
        # Act
        body = self.call("worktrees")
        # Assert
        self.assertTrue(body["available"])
        self.assertEqual(body["common_dir"], str(self.repo / ".git"))
        self.assertEqual(len(body["worktrees"]), 1)
        row = body["worktrees"][0]
        self.assertEqual(set(row), {"path", "display_path", "main", "branch", "head", "detached", "locked",
                                    "locked_reason", "prunable", "prunable_reason", "devteam_task", "dirty_count",
                                    "ahead", "behind", "upstream"})
        self.assertTrue(row["main"])
        self.assertEqual(row["display_path"], ".")
        self.assertEqual(row["branch"], "main")
        self.assertEqual(row["dirty_count"], 0)
        self.assertFalse(row["devteam_task"])

    def test_branches_shape(self):
        """Local branches carry sha, subject and tracking fields; remote branches are listed separately."""
        # Arrange
        sh(self.repo, "branch", "topic")
        sh(self.repo, "update-ref", "refs/remotes/origin/main", self.head())
        sh(self.repo, "update-ref", "refs/remotes/origin/feature", self.head())
        sh(self.repo, "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/main")
        # Act
        body = self.call("branches")
        # Assert
        self.assertEqual(body["current"], "main")
        self.assertFalse(body["detached"])
        self.assertEqual([b["name"] for b in body["local"]], ["main", "topic"])
        local = body["local"][0]
        self.assertEqual(set(local), {"name", "sha", "subject", "committed_at", "upstream", "ahead", "behind",
                                      "gone", "worktree"})
        self.assertEqual(local["subject"], "init")
        self.assertEqual(local["worktree"], self.repo.as_posix())
        self.assertEqual([(b["remote"], b["name"]) for b in body["remote"]], [("origin", "feature"), ("origin", "main")])
        self.assertEqual(body["default_remote_head"], "origin/main")
        self.assertFalse(body["truncated"])

    def test_log_shape(self):
        """A log page names the ref, the tip it is anchored to and the paging cursor."""
        # Arrange
        self.commit(self.repo, "a.txt", "1\n", "second")
        # Act
        body = self.call("log")
        # Assert
        self.assertEqual(body["ref"], "main")
        self.assertEqual(body["tip"], self.head())
        self.assertIsNone(body["query"])
        self.assertFalse(body["has_more"])
        self.assertIsNone(body["next_skip"])
        self.assertEqual(self.subjects(body), ["second", "init"])
        first = body["commits"][0]
        self.assertEqual(set(first), {"sha", "short", "parents", "author_name", "authored_at", "committed_at", "subject"})
        self.assertEqual(first["short"], first["sha"][:7])
        self.assertEqual(first["author_name"], "Ada Author")
        self.assertEqual(len(first["parents"]), 1)

    def test_commit_shape(self):
        """A commit body carries message, parents, comparison base and its changed files."""
        # Arrange
        sha = self.commit(self.repo, "src/a.txt", "one\ntwo\n", "add a", body="the body line")
        # Act
        body = self.call("commit", sha=sha)
        # Assert
        self.assertEqual(body["sha"], sha)
        self.assertEqual(body["short"], sha[:7])
        self.assertEqual(body["message"], "add a\n\nthe body line")
        self.assertEqual(body["committer_name"], "Ada Author")
        self.assertEqual(body["compared_to"], "parent")
        self.assertFalse(body["truncated"])
        self.assertEqual([(f["path"], f["change"], f["additions"], f["deletions"]) for f in body["files"]],
                         [("src/a.txt", "A", 2, 0)])

    def test_diff_shape(self):
        """A file diff returns its text, line count and no flags set."""
        # Arrange
        sha = self.commit(self.repo, "a.txt", "one\ntwo\n", "add a")
        # Act
        body = self.call("diff", sha=sha, file="a.txt")
        # Assert
        self.assertEqual(body["path"], "a.txt")
        self.assertIsNone(body["orig_path"])
        self.assertFalse(body["binary"])
        self.assertFalse(body["untracked"])
        self.assertFalse(body["truncated"])
        self.assertIn("+one\n+two\n", body["text"])
        self.assertEqual(body["lines"], body["text"].count("\n"))

    @requires_shebangs
    def test_prs_shape(self):
        """A pull request list names the host, repository, source and normalized rows."""
        # Arrange
        self.install_gh(self, [self.gh_row(7)])
        self.origin("https://github.com/acme/widgets.git")
        # Act
        body = self.call("prs")
        # Assert
        self.assertTrue(body["available"])
        self.assertEqual((body["host"], body["repository"], body["source"]), ("github.com", "acme/widgets", "gh"))
        self.assertEqual(set(body["prs"][0]), {"number", "title", "author", "state", "draft", "head", "base",
                                               "created_at", "updated_at", "url", "body"})


class RepoStateTest(GitCase):
    def test_detached_head(self):
        """A detached HEAD is reported as detached by status, branches and log."""
        # Arrange
        sha = self.head()
        self.commit(self.repo, "a.txt", "1\n", "second")
        sh(self.repo, "checkout", "-q", "--detach", sha)
        # Act
        status, branches, log = self.call("status"), self.call("branches"), self.call("log")
        # Assert
        self.assertTrue(status["head"]["detached"])
        self.assertIsNone(status["head"]["branch"])
        self.assertEqual(status["head"]["sha"], sha)
        self.assertTrue(branches["detached"])
        self.assertIsNone(branches["current"])
        self.assertIsNone(log["ref"])
        self.assertEqual(log["tip"], sha)

    def test_empty_repository(self):
        """A repository with no commit answers every view with empty lists, not an error."""
        # Arrange
        empty = self.init_repo("empty", commit=False)
        # Act
        status = self.call("status", path=str(empty))
        log = self.call("log", path=str(empty))
        branches = self.call("branches", path=str(empty))
        worktrees = self.call("worktrees", path=str(empty))
        # Assert
        self.assertTrue(status["available"])
        self.assertIsNone(status["head"]["sha"])
        self.assertEqual(status["head"]["branch"], "main")
        self.assertEqual((log["commits"], log["tip"], log["has_more"]), ([], None, False))
        self.assertEqual(branches["local"], [])
        self.assertTrue(worktrees["available"])
        self.refused("commit", "sha_unknown", path=str(empty), sha=SHA_A)

    def test_not_a_repository(self):
        """A directory outside any repository is unavailable with `not_a_repository`."""
        # Arrange
        plain = self.tmp / "plain"
        plain.mkdir()
        # Act
        body = self.call("status", path=str(plain))
        # Assert
        self.assertFalse(body["available"])
        self.assertEqual(body["reason"], "not_a_repository")

    def test_git_missing(self):
        """No git on PATH is unavailable with `git_missing`."""
        # Arrange
        with unittest.mock.patch.object(git_read.shutil, "which", return_value=None):
            # Act
            body = self.call("status")
        # Assert
        self.assertFalse(body["available"])
        self.assertEqual(body["reason"], "git_missing")

    def test_git_too_old(self):
        """A git older than the minimum is unavailable with `git_too_old`."""
        # Arrange
        old = git_read.Result(0, b"git version 2.20.1\n")
        with unittest.mock.patch.object(git_read, "run_git", return_value=old):
            # Act
            body = self.call("status")
        # Assert
        self.assertEqual((body["available"], body["reason"]), (False, "git_too_old"))

    def test_timeout(self):
        """A git call that times out is unavailable with `timeout`."""
        # Arrange
        real_run = git_read.run_git

        def slow(argv, cwd, **kw):
            if argv and argv[0] == "status":
                return git_read.Result(-1, timed_out=True)
            return real_run(argv, cwd, **kw)

        with unittest.mock.patch.object(git_read, "run_git", side_effect=slow):
            # Act
            body = self.call("status")
        # Assert
        self.assertEqual((body["available"], body["reason"]), (False, "timeout"))

    def test_git_failed(self):
        """A git call that exits non-zero is unavailable with `git_failed`."""
        # Arrange
        real_run = git_read.run_git

        def failing(argv, cwd, **kw):
            if argv and argv[0] == "for-each-ref":
                return git_read.Result(128)
            return real_run(argv, cwd, **kw)

        with unittest.mock.patch.object(git_read, "run_git", side_effect=failing):
            # Act
            body = self.call("branches")
        # Assert
        self.assertEqual((body["available"], body["reason"]), (False, "git_failed"))

    def test_root_commit_files(self):
        """The root commit is compared to the empty tree and lists what it added."""
        # Arrange
        root = self.init_repo("rooty", commit=False)
        sha = self.commit(root, "a.txt", "1\n2\n", "first")
        # Act
        body = self.call("commit", path=str(root), sha=sha)
        diff = self.call("diff", path=str(root), sha=sha, file="a.txt")
        # Assert
        self.assertEqual(body["compared_to"], "root")
        self.assertEqual(body["parents"], [])
        self.assertEqual([(f["path"], f["change"]) for f in body["files"]], [("a.txt", "A")])
        self.assertIn("+2", diff["text"])

    def test_merge_commit_compares_to_first_parent(self):
        """A merge commit lists the files changed against its first parent."""
        # Arrange
        sh(self.repo, "checkout", "-q", "-b", "side")
        self.commit(self.repo, "side.txt", "s\n", "side work")
        sh(self.repo, "checkout", "-q", "main")
        self.commit(self.repo, "main.txt", "m\n", "main work")
        sh(self.repo, "merge", "-q", "--no-ff", "-m", "merge side", "side")
        sha = self.head()
        # Act
        body = self.call("commit", sha=sha)
        # Assert
        self.assertEqual(len(body["parents"]), 2)
        self.assertEqual(body["compared_to"], "first_parent")
        self.assertEqual([f["path"] for f in body["files"]], ["side.txt"])

    def test_staged_rename(self):
        """A staged rename is one row with the old path in `orig_path`."""
        # Arrange
        self.commit(self.repo, "old.txt", "some stable content\nfor similarity\n", "add old")
        sh(self.repo, "mv", "old.txt", "new.txt")
        # Act
        body = self.call("status")
        # Assert
        self.assertEqual([(r["change"], r["path"], r["orig_path"]) for r in body["staged"]],
                         [("R", "new.txt", "old.txt")])

    def test_binary_file(self):
        """A binary file is flagged in the file list and its diff has no text."""
        # Arrange
        (self.repo / "blob.bin").write_bytes(b"\x00\x01\x02binary\x00")
        sh(self.repo, "add", "blob.bin")
        sh(self.repo, "commit", "-q", "-m", "add blob")
        sha = self.head()
        # Act
        files = self.call("commit", sha=sha)["files"]
        diff = self.call("diff", sha=sha, file="blob.bin")
        # Assert
        self.assertEqual([(f["path"], f["binary"], f["additions"]) for f in files], [("blob.bin", True, None)])
        self.assertTrue(diff["binary"])
        self.assertEqual(diff["text"], "")

    def test_conflicted_file(self):
        """A merge conflict surfaces as a `U` row under `conflicted` and sets the operation."""
        # Arrange
        self.commit(self.repo, "c.txt", "base\n", "base")
        sh(self.repo, "checkout", "-q", "-b", "other")
        self.commit(self.repo, "c.txt", "theirs\n", "theirs")
        sh(self.repo, "checkout", "-q", "main")
        self.commit(self.repo, "c.txt", "ours\n", "ours")
        sh(self.repo, "merge", "-q", "other", check=False)
        # Act
        body = self.call("status")
        diff = self.call("diff", unstaged=True, file="c.txt")
        # Assert
        self.assertEqual([(r["path"], r["change"]) for r in body["conflicted"]], [("c.txt", "U")])
        self.assertEqual(body["operation"], "merge")
        self.assertEqual(diff["path"], "c.txt")

    def test_untracked_file_diff(self):
        """An untracked file goes through `--unstaged` and returns `untracked: true` with no text."""
        # Arrange
        (self.repo / "fresh.txt").write_text("hello\n", encoding="utf-8")
        # Act
        body = self.call("diff", unstaged=True, file="fresh.txt")
        # Assert
        self.assertTrue(body["untracked"])
        self.assertEqual((body["path"], body["text"]), ("fresh.txt", ""))
        self.refused("diff", "file_unknown", staged=True, file="fresh.txt")

    def test_staged_and_unstaged_diff(self):
        """The staged and unstaged diffs of one file are separate texts."""
        # Arrange
        (self.repo / "README.md").write_text("staged line\n", encoding="utf-8")
        sh(self.repo, "add", "README.md")
        (self.repo / "README.md").write_text("working line\n", encoding="utf-8")
        # Act
        staged = self.call("diff", staged=True, file="README.md")
        unstaged = self.call("diff", unstaged=True, file="README.md")
        # Assert
        self.assertIn("+staged line", staged["text"])
        self.assertNotIn("working line", staged["text"])
        self.assertIn("+working line", unstaged["text"])

    def test_diff_requires_exactly_one_target(self):
        """No target, two targets or no file is a usage error."""
        # Act
        # Assert
        for kw in ({"file": "a"}, {"sha": SHA_A, "staged": True, "file": "a"}, {"staged": True}):
            with self.assertRaises(UsageError):
                self.call("diff", **kw)


class CapsTest(GitCase):
    def test_status_entries_are_capped(self):
        """More entries than the cap truncate each list and set the flag."""
        # Arrange
        for index in range(4):
            (self.repo / "u{}.txt".format(index)).write_text("x\n", encoding="utf-8")
        with unittest.mock.patch.object(git_read, "MAX_STATUS_ENTRIES", 2):
            # Act
            body = self.call("status")
        # Assert
        self.assertEqual(len(body["untracked"]), 2)
        self.assertTrue(body["truncated"])

    def test_diff_is_cut_at_the_line_cap(self):
        """A diff longer than the line cap is cut and flagged."""
        # Arrange
        sha = self.commit(self.repo, "big.txt", "".join("line {}\n".format(i) for i in range(50)), "big")
        with unittest.mock.patch.object(git_read, "MAX_DIFF_LINES", 5):
            # Act
            body = self.call("diff", sha=sha, file="big.txt")
        # Assert
        self.assertTrue(body["truncated"])
        self.assertEqual(body["lines"], 5)

    def test_diff_is_cut_at_the_byte_cap(self):
        """A diff larger than the byte cap is cut on a line boundary and flagged."""
        # Arrange
        sha = self.commit(self.repo, "big.txt", "".join("line {}\n".format(i) for i in range(200)), "big")
        with unittest.mock.patch.object(git_read, "MAX_DIFF_BYTES", 300):
            # Act
            body = self.call("diff", sha=sha, file="big.txt")
        # Assert
        self.assertTrue(body["truncated"])
        self.assertLessEqual(len(body["text"].encode("utf-8")), 300)
        self.assertTrue(body["text"].endswith("\n"))

    def test_commit_files_are_capped(self):
        """A commit touching more files than the cap lists the cap and flags truncation."""
        # Arrange
        for index in range(4):
            (self.repo / "f{}.txt".format(index)).write_text("x\n", encoding="utf-8")
        sh(self.repo, "add", "-A")
        sh(self.repo, "commit", "-q", "-m", "many")
        with unittest.mock.patch.object(git_read, "MAX_COMMIT_FILES", 2):
            # Act
            body = self.call("commit", sha=self.head())
        # Assert
        self.assertEqual(len(body["files"]), 2)
        self.assertTrue(body["truncated"])

    def test_log_limit_bounds(self):
        """A limit outside 1 to 200 or a negative skip is a usage error."""
        # Act
        # Assert
        for kw in ({"limit": 0}, {"limit": 201}, {"skip": -1}):
            with self.assertRaises(UsageError):
                self.call("log", **kw)


class PagingTest(GitCase):
    def test_pages_are_anchored_to_the_tip(self):
        """A commit added after page 1 does not shift page 2 when the tip is passed back."""
        # Arrange
        for index in range(5):
            self.commit(self.repo, "f.txt", "{}\n".format(index), "c{}".format(index))
        everything = self.subjects(self.call("log"))
        page1 = self.call("log", limit=2)
        self.commit(self.repo, "f.txt", "late\n", "late")
        # Act
        page2 = self.call("log", limit=2, tip=page1["tip"], skip=page1["next_skip"])
        unanchored = self.call("log", limit=2, skip=page1["next_skip"])
        # Assert
        self.assertTrue(page1["has_more"])
        self.assertEqual(page1["next_skip"], 2)
        self.assertEqual(self.subjects(page1) + self.subjects(page2), everything[:4])
        self.assertEqual(page2["tip"], page1["tip"])
        self.assertNotEqual(self.subjects(unanchored), self.subjects(page2))

    def test_last_page_has_no_cursor(self):
        """The final page reports `has_more: false` and no `next_skip`."""
        # Arrange
        self.commit(self.repo, "f.txt", "1\n", "second")
        # Act
        body = self.call("log", limit=2)
        # Assert
        self.assertEqual((body["has_more"], body["next_skip"]), (False, None))

    def test_ref_selects_a_branch(self):
        """A local branch name selects that branch's history."""
        # Arrange
        sh(self.repo, "checkout", "-q", "-b", "topic")
        self.commit(self.repo, "t.txt", "t\n", "on topic")
        sh(self.repo, "checkout", "-q", "main")
        # Act
        body = self.call("log", ref="topic")
        # Assert
        self.assertEqual(body["ref"], "topic")
        self.assertEqual(self.subjects(body)[0], "on topic")


class SearchTest(GitCase):
    def setUp(self):
        super().setUp()
        self.commit(self.repo, "a.txt", "1\n", "Fix Parser Crash", body="mentions the Zebra pipeline")
        self.commit(self.repo, "b.txt", "2\n", "Add widget", author="Grace Hopper")
        self.commit(self.repo, "c.txt", "3\n", "Tidy docs")

    def found(self, query, **kw):
        return self.subjects(self.call("log", query=query, **kw))

    def test_matches_subject_body_and_author(self):
        """A literal substring matches the subject, the body or the author name."""
        # Act
        # Assert
        self.assertEqual(self.found("parser"), ["Fix Parser Crash"])
        self.assertEqual(self.found("zebra"), ["Fix Parser Crash"])
        self.assertEqual(self.found("hopper"), ["Add widget"])

    def test_case_is_folded(self):
        """The search ignores case on both sides."""
        # Act
        # Assert
        self.assertEqual(self.found("PARSER CRASH"), ["Fix Parser Crash"])

    def test_hex_prefix_matches_the_hash(self):
        """A 4 to 40 digit hex query also matches the start of a commit id."""
        # Arrange
        sha = self.head()
        # Act
        # Assert
        self.assertEqual(self.found(sha[:8]), ["Tidy docs"])

    def test_query_is_literal_not_a_pattern(self):
        """Regex and glob characters are matched literally."""
        # Act
        # Assert
        self.assertEqual(self.found(".*"), [])

    def test_scan_cap_yields_a_cursor(self):
        """When the scan cap is hit before a match, the page is empty and `next_skip` continues it."""
        # Arrange
        with unittest.mock.patch.object(git_read, "MAX_SCAN", 2):
            # Act
            first = self.call("log", query="parser")
            second = self.call("log", query="parser", tip=first["tip"], skip=first["next_skip"])
        # Assert
        self.assertEqual(first["commits"], [])
        self.assertTrue(first["has_more"])
        self.assertEqual((first["scanned"], first["next_skip"]), (2, 2))
        self.assertEqual(self.subjects(second), ["Fix Parser Crash"])
        self.assertFalse(second["has_more"])

    def test_invalid_queries_are_refused(self):
        """A control character, an empty query or one over 200 characters is a usage error."""
        # Act
        # Assert
        for query in ("a\x07b", "a\nb", "   ", "x" * 201):
            with self.assertRaises(UsageError, msg=repr(query)):
                self.call("log", query=query)
        self.assertEqual(self.found("x" * 200), [])

    def test_query_never_reaches_git(self):
        """The search text is matched in Python and never appears in any git argv."""
        # Arrange
        self.record.clear()
        # Act
        self.found("zebra-needle-unique")
        # Assert
        self.assertTrue(self.record)
        self.assertFalse([a for argv in self.record for a in argv if "zebra-needle-unique" in a])


class WorktreeTest(GitCase):
    def test_main_and_linked_worktrees(self):
        """Linked worktrees inside `.worktrees/` are devteam tasks; one outside is not."""
        # Arrange
        inside = self.add_worktree("feat")
        outside = self.add_worktree("far", inside=False)
        (inside / "dirty.txt").write_text("x\n", encoding="utf-8")
        # Act
        body = self.call("worktrees")
        # Assert
        rows = {r["path"]: r for r in body["worktrees"]}
        self.assertEqual(len(rows), 3)
        self.assertTrue(body["worktrees"][0]["main"])
        self.assertEqual(rows[inside.as_posix()]["display_path"], ".worktrees/feat")
        self.assertTrue(rows[inside.as_posix()]["devteam_task"])
        self.assertEqual(rows[inside.as_posix()]["dirty_count"], 1)
        self.assertEqual(rows[inside.as_posix()]["branch"], "wt-feat")
        self.assertFalse(rows[outside.as_posix()]["devteam_task"])
        self.assertFalse(rows[self.repo.as_posix()]["devteam_task"])
        self.assertEqual(body["worktree_root"], str(self.repo / ".worktrees"))

    def test_locked_with_reason(self):
        """A locked worktree reports the lock and its reason."""
        # Arrange
        linked = self.add_worktree("held")
        sh(self.repo, "worktree", "lock", "--reason", "on a usb stick", str(linked))
        # Act
        row = [r for r in self.call("worktrees")["worktrees"] if r["path"] == linked.as_posix()][0]
        # Assert
        self.assertTrue(row["locked"])
        self.assertEqual(row["locked_reason"], "on a usb stick")
        self.assertFalse(row["prunable"])

    def test_prunable_when_directory_is_gone(self):
        """A worktree whose directory was deleted is prunable and has no status."""
        # Arrange
        linked = self.add_worktree("gone")
        shutil.rmtree(str(linked))
        # Act
        row = [r for r in self.call("worktrees")["worktrees"] if r["path"] == linked.as_posix()][0]
        # Assert
        self.assertTrue(row["prunable"])
        self.assertIsNone(row["dirty_count"])

    def test_worktree_flag_on_every_command(self):
        """`--worktree` points status, branches, log, commit and diff at the linked checkout."""
        # Arrange
        linked = self.add_worktree("feat")
        sha = self.commit(linked, "linked.txt", "l\n", "linked only")
        (linked / "wip.txt").write_text("w\n", encoding="utf-8")
        wt = str(linked)
        # Act
        status = self.call("status", worktree=wt)
        branches = self.call("branches", worktree=wt)
        log = self.call("log", worktree=wt)
        commit = self.call("commit", worktree=wt, sha=sha)
        diff = self.call("diff", worktree=wt, sha=sha, file="linked.txt")
        # Assert
        self.assertEqual((status["worktree"], status["head"]["branch"]), (wt, "wt-feat"))
        self.assertEqual([r["path"] for r in status["untracked"]], ["wip.txt"])
        self.assertEqual(branches["current"], "wt-feat")
        self.assertEqual(self.subjects(log)[0], "linked only")
        self.assertEqual([f["path"] for f in commit["files"]], ["linked.txt"])
        self.assertIn("+l", diff["text"])
        self.assertEqual(self.call("status")["worktree"], str(self.repo))

    def test_main_worktree_can_be_named_explicitly(self):
        """The project root is itself a listed worktree."""
        # Act
        body = self.call("status", worktree=str(self.repo))
        # Assert
        self.assertEqual(body["worktree"], str(self.repo))

    def test_unlisted_path_is_refused(self):
        """A directory that is not in `git worktree list` is refused."""
        # Arrange
        stranger = self.tmp / "stranger"
        stranger.mkdir()
        # Act
        # Assert
        self.refused("status", "worktree_not_listed", worktree=str(stranger))
        self.refused("log", "worktree_not_listed", worktree=str(self.repo / "docs"))

    def test_another_repository_is_refused(self):
        """A second repository is not a worktree of this project."""
        # Arrange
        other = self.init_repo("other")
        # Act
        # Assert
        self.refused("status", "worktree_not_listed", worktree=str(other))

    def test_prunable_worktree_is_refused(self):
        """A prunable worktree cannot be viewed."""
        # Arrange
        linked = self.add_worktree("gone")
        shutil.rmtree(str(linked))
        # Act
        # Assert
        self.refused("status", "worktree_prunable", worktree=str(linked))

    def test_forged_gitdir_is_foreign(self):
        """A listed worktree whose `.git` file points into another repository is refused."""
        # Arrange
        other = self.init_repo("other")
        linked = self.add_worktree("forged")
        # Git marks this file hidden on Windows; replace it instead of truncating it.
        (linked / ".git").unlink()
        (linked / ".git").write_text("gitdir: {}\n".format(other / ".git"), encoding="utf-8")
        # Act
        # Assert
        self.refused("status", "worktree_foreign", worktree=str(linked))

    def test_refused_worktree_runs_no_read_of_it(self):
        """A refused worktree never has a git command run inside it."""
        # Arrange
        stranger = self.tmp / "stranger"
        stranger.mkdir()
        self.record.clear()
        # Act
        self.refused("branches", "worktree_not_listed", worktree=str(stranger))
        # Assert
        self.assertFalse([argv for argv in self.record if str(stranger) in argv])


class RefusalTest(GitCase):
    def test_revision_syntax_ref_is_refused(self):
        """Only a branch name the repository lists is accepted, never a revision expression."""
        # Arrange
        self.commit(self.repo, "a.txt", "1\n", "second")
        # Act
        # Assert
        for ref in ("main~1", "HEAD", "main^", "--all", "main..HEAD", "refs/heads/nope", ""):
            self.refused("log", "ref_unknown", ref=ref)

    def test_malformed_and_unknown_sha_are_refused(self):
        """A short, upper-case, ref-like or absent commit id is refused with the matching reason."""
        # Arrange
        sha = self.head()
        # Act
        # Assert
        for bad in (sha[:7], sha.upper(), "HEAD", "main", "--stat", sha + "a"):
            self.refused("commit", "sha_invalid", sha=bad)
            self.refused("log", "sha_invalid", tip=bad)
        self.refused("commit", "sha_unknown", sha=SHA_A)
        self.refused("diff", "sha_unknown", sha=SHA_A, file="README.md")

    def test_file_must_be_in_the_change(self):
        """A path that is not in the commit's or the worktree's change list is refused."""
        # Arrange
        sha = self.head()
        # Act
        # Assert
        self.refused("diff", "file_unknown", sha=sha, file="nope.txt")
        self.refused("diff", "file_unknown", sha=sha, file="../../etc/passwd")
        self.refused("diff", "file_unknown", unstaged=True, file="README.md")

    def test_control_characters_are_stripped(self):
        """A commit subject, author and message never carry control characters."""
        # Arrange
        sha = self.commit(self.repo, "a.txt", "1\n", "bad\x1b[31m red\x07 subject", author="Mal\x1b[0mory")
        # Act
        log = self.call("log")
        commit = self.call("commit", sha=sha)
        # Assert
        self.assertEqual(log["commits"][0]["subject"], "bad[31m red subject")
        self.assertEqual(log["commits"][0]["author_name"], "Mal[0mory")
        self.assertNotRegex(json.dumps(commit), r"\\u001b|\\u0007")


class SecurityTest(GitCase):
    def plant(self, name):
        marker = self.tmp / (name + ".marker")
        script = self.tmp / (name + ".sh")
        script.write_text("#!/bin/sh\necho ran > '{}'\nexit 0\n".format(marker), encoding="utf-8")
        script.chmod(0o755)
        return script, marker

    @requires_shebangs
    def test_planted_fsmonitor_never_runs(self):
        """A `core.fsmonitor` program named by repository config is not executed."""
        # Arrange
        script, marker = self.plant("fsmonitor")
        sh(self.repo, "config", "core.fsmonitor", str(script))
        (self.repo / "dirty.txt").write_text("x\n", encoding="utf-8")
        # Act
        self.call("status")
        self.call("worktrees")
        self.call("branches")
        # Assert
        self.assertFalse(marker.exists())

    @requires_shebangs
    def test_planted_external_diff_never_runs(self):
        """A `diff.external` program named by repository config or environment is not executed."""
        # Arrange
        script, marker = self.plant("extdiff")
        sh(self.repo, "config", "diff.external", str(script))
        (self.repo / "README.md").write_text("changed\n", encoding="utf-8")
        sha = self.commit(self.repo, "a.txt", "1\n", "second")
        os.environ["GIT_EXTERNAL_DIFF"] = str(script)
        self.addCleanup(os.environ.pop, "GIT_EXTERNAL_DIFF", None)
        # Act
        committed = self.call("diff", sha=sha, file="a.txt")
        working = self.call("diff", unstaged=True, file="README.md")
        # Assert
        self.assertFalse(marker.exists())
        self.assertIn("+1", committed["text"])
        self.assertIn("+changed", working["text"])

    def test_views_do_not_touch_the_index(self):
        """Status, worktrees, branches, log and diff leave the index mtime alone and take no lock."""
        # Arrange
        (self.repo / "README.md").write_text("changed content\n", encoding="utf-8")
        index = self.repo / ".git" / "index"
        future = index.stat().st_mtime + 100
        os.utime(str(self.repo / "README.md"), (future, future))
        before = index.stat().st_mtime_ns
        # Act
        self.call("status")
        self.call("worktrees")
        self.call("branches")
        self.call("log")
        self.call("diff", unstaged=True, file="README.md")
        self.call("diff", sha=self.head(), file="README.md")
        # Assert
        self.assertEqual(index.stat().st_mtime_ns, before)
        self.assertFalse((self.repo / ".git" / "index.lock").exists())

    def test_every_argv_is_read_only(self):
        """Each git call uses an allowlisted subcommand with the guards, and `worktree` only lists."""
        # Arrange
        linked = self.add_worktree("feat")
        sha = self.head()
        (self.repo / "README.md").write_text("changed\n", encoding="utf-8")
        self.record.clear()
        # Act
        self.call("status")
        self.call("worktrees")
        self.call("branches")
        self.call("log", query="init")
        self.call("log")
        self.call("commit", sha=sha)
        self.call("diff", sha=sha, file="README.md")
        self.call("diff", unstaged=True, file="README.md")
        self.call("status", worktree=str(linked))
        # Assert
        self.assertTrue(self.record)
        for argv in self.record:
            if argv[-1] == "--version":
                continue
            self.assertEqual(argv[1:4], ["--no-pager", "--no-optional-locks", "--literal-pathspecs"], argv)
            for guard in ("core.fsmonitor=false", "log.showSignature=false", "protocol.allow=never"):
                self.assertIn(guard, argv, argv)
            at = argv.index("-C") + 2
            sub = argv[at]
            self.assertIn(sub, git_read.ALLOWED_SUBCOMMANDS, argv)
            if sub == "worktree":
                self.assertEqual(argv[at + 1], "list", argv)
            if sub in git_read.DIFF_SUBCOMMANDS:
                for flag in ("--no-ext-diff", "--no-textconv", "--no-color"):
                    self.assertIn(flag, argv[at:], argv)
            if sub == "log":
                self.assertIn("--no-show-signature", argv[at:], argv)
        self.assertTrue([a for a in self.record if a[-1] != "--version" and a[a.index("-C") + 2] == "worktree"])

    def test_allowlist_rejects_writers(self):
        """The runner refuses a subcommand outside the allowlist and any worktree or config form that writes."""
        # Act
        # Assert
        for bad in (["commit", "-m", "x"], ["checkout", "main"], ["fetch"], ["reset", "--hard"], ["add", "."],
                    ["worktree", "add", "x"], ["worktree", "remove", "x"], ["config", "user.name", "x"],
                    ["config", "--unset", "x"], [], ["--version", "x"]):
            with self.assertRaises(ValueError, msg=bad):
                git_read.check_argv(bad)
            with self.assertRaises(ValueError):
                git_read.run_git(bad, str(self.repo))
        git_read.check_argv(["--version"])
        git_read.check_argv(["worktree", "list", "--porcelain"])
        git_read.check_argv(["config", "--get", "remote.origin.url"])
        git_read.check_argv(["config", "--show-scope", "--name-only", "--get-regexp", "^filter\\."])
        with self.assertRaises(ValueError):
            git_read.check_argv(["config", "--name-only", "--get-regexp", "^filter\\."])
        with self.assertRaises(ValueError):
            git_read.check_argv(["config", "--show-scope", "--name-only", "--get-regexp", "^core\\."])

    def test_inherited_git_environment_is_dropped(self):
        """A `GIT_DIR` in the caller's environment does not redirect a view to another repository."""
        # Arrange
        other = self.init_repo("other")
        self.commit(other, "o.txt", "o\n", "only in other")
        os.environ["GIT_DIR"] = str(other / ".git")
        self.addCleanup(os.environ.pop, "GIT_DIR", None)
        # Act
        body = self.call("log")
        # Assert
        self.assertNotIn("only in other", self.subjects(body))


class HardeningTest(GitCase):
    """Repository config names programs and remotes; no view runs the one or reaches the other."""

    plant = SecurityTest.plant

    @requires_shebangs
    def test_planted_filter_driver_never_runs(self):
        """A clean/smudge/process filter named by `.gitattributes` and config does not run during status or an unstaged diff."""
        # Arrange
        script, marker = self.plant("filter")
        self.commit(self.repo, ".gitattributes", "*.dat filter=x\n", "attrs")
        self.commit(self.repo, "f.dat", "one\n", "data")
        sh(self.repo, "config", "filter.x.clean", str(script))
        sh(self.repo, "config", "filter.x.smudge", str(script))
        sh(self.repo, "config", "filter.x.process", str(script))
        (self.repo / "f.dat").write_text("two\n", encoding="utf-8")
        # Act
        status = self.call("status")
        diff = self.call("diff", unstaged=True, file="f.dat")
        self.call("worktrees")
        # Assert
        self.assertFalse(marker.exists())
        self.assertEqual([e["path"] for e in status["unstaged"]], ["f.dat"])
        self.assertIn("+two", diff["text"])

    def test_filter_driver_name_that_cannot_be_passed_is_refused(self):
        """A driver whose name carries `=` cannot be switched off with `-c`, so the view fails closed."""
        # Arrange
        sh(self.repo, "config", "filter.a=b.clean", "true")
        # Act
        body = self.call("status")
        # Assert
        self.assertEqual((body["available"], body["reason"]), (False, "git_failed"))

    @requires_shebangs
    def test_planted_gpg_program_never_runs(self):
        """`log.showSignature` with `gpg.program` named by config does not run on log, commit or diff."""
        # Arrange
        script, marker = self.plant("gpg")
        tree = sh(self.repo, "rev-parse", "HEAD^{tree}").stdout.decode().strip()
        text = ("tree {}\nparent {}\nauthor Ada <a@example.test> 1700000000 +0000\n"
                "committer Ada <a@example.test> 1700000000 +0000\n"
                "gpgsig -----BEGIN PGP SIGNATURE-----\n \n abcd\n -----END PGP SIGNATURE-----\n\nsigned\n"
                ).format(tree, self.head())
        made = subprocess.run(["git", "-C", str(self.repo), "hash-object", "-t", "commit", "-w", "--stdin"],
                              input=text.encode(), check=True, stdout=subprocess.PIPE).stdout.decode().strip()
        sh(self.repo, "update-ref", "refs/heads/main", made)
        for key in ("gpg.program", "gpg.ssh.program", "gpg.x509.program"):
            sh(self.repo, "config", key, str(script))
        sh(self.repo, "config", "log.showSignature", "true")
        # Act
        log = self.call("log")
        commit = self.call("commit", sha=made)
        # Assert
        self.assertFalse(marker.exists())
        self.assertEqual(log["commits"][0]["sha"], made)
        self.assertEqual(commit["message"], "signed")

    @requires_shebangs
    def test_partial_clone_never_fetches(self):
        """A missing blob in a partial clone is not fetched: the planted upload-pack program never runs."""
        # Arrange
        script, marker = self.plant("uploadpack")
        sh(self.repo, "config", "uploadpack.allowFilter", "true")
        sh(self.repo, "config", "uploadpack.allowAnySHA1InWant", "true")
        clone = self.tmp / "partial"
        subprocess.run(["git", "clone", "-q", "--no-checkout", "--filter=blob:none", "file://" + str(self.repo),
                        str(clone)], check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        clone = Path(real(clone))
        sh(clone, "config", "remote.origin.uploadpack", str(script))
        sh(clone, "config", "core.sshCommand", str(script))
        sha = self.head(clone)
        # Act
        self.call("commit", path=str(clone), sha=sha)
        self.call("diff", path=str(clone), sha=sha, file="README.md")
        self.call("status", path=str(clone))
        # Assert
        self.assertFalse(marker.exists())

    @requires_shebangs
    def test_repository_protocol_allow_cannot_reenable_a_fetch(self):
        """With `GIT_NO_LAZY_FETCH` ignored (git before 2.44), a repository's `protocol.file.allow=always` still fetches nothing."""
        # Arrange
        script, marker = self.plant("uploadpack2")
        sh(self.repo, "config", "uploadpack.allowFilter", "true")
        sh(self.repo, "config", "uploadpack.allowAnySHA1InWant", "true")
        clone = self.tmp / "partial2"
        subprocess.run(["git", "clone", "-q", "--no-checkout", "--filter=blob:none", "file://" + str(self.repo),
                        str(clone)], check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        clone = Path(real(clone))
        sh(clone, "config", "remote.origin.uploadpack", str(script))
        sh(clone, "config", "protocol.allow", "always")
        sh(clone, "config", "protocol.file.allow", "always")
        sha = self.head(clone)
        real_env = git_read._env

        def without_lazy_guard():
            env = real_env()
            env.pop("GIT_NO_LAZY_FETCH", None)
            return env

        with unittest.mock.patch.object(git_read, "_env", side_effect=without_lazy_guard):
            # Act
            self.call("commit", path=str(clone), sha=sha)
            self.call("diff", path=str(clone), sha=sha, file="README.md")
        # Assert
        self.assertFalse(marker.exists())
        self.assertEqual(git_read._env()["GIT_ALLOW_PROTOCOL"], "")

    @requires_shebangs
    def test_global_filter_driver_stays_active_and_local_one_is_blanked(self):
        """A driver only the user's global config defines is kept; one the repository defines is blanked."""
        # Arrange
        script, marker = self.plant("localfilter")
        glob_script, glob_marker = self.plant("globalfilter")
        global_cfg = self.tmp / "global.cfg"
        global_cfg.write_text("[filter \"lfs\"]\n\tclean = {}\n".format(glob_script), encoding="utf-8")
        self.commit(self.repo, ".gitattributes", "*.dat filter=x\n*.bin filter=lfs\n", "attrs")
        self.commit(self.repo, "f.dat", "one\n", "data")
        self.commit(self.repo, "g.bin", "one\n", "bin")
        sh(self.repo, "config", "filter.x.clean", str(script))
        (self.repo / "f.dat").write_text("two\n", encoding="utf-8")
        (self.repo / "g.bin").write_text("two\n", encoding="utf-8")
        with unittest.mock.patch.dict(os.environ, {"GIT_CONFIG_GLOBAL": str(global_cfg)}):
            # Act
            flags = git_read._filter_flags(str(self.repo))
            self.call("status")
        # Assert
        self.assertFalse(marker.exists())
        self.assertIn("filter.x.clean=", flags)
        self.assertFalse([f for f in flags if f.startswith("filter.lfs.")])
        self.assertTrue(glob_marker.exists())

    @requires_shebangs
    def test_local_redefinition_of_a_global_driver_is_blanked(self):
        """A repository that redefines a key of a global driver gets the whole driver blanked."""
        # Arrange
        script, marker = self.plant("redefined")
        global_cfg = self.tmp / "global2.cfg"
        global_cfg.write_text("[filter \"lfs\"]\n\tclean = true\n", encoding="utf-8")
        with unittest.mock.patch.dict(os.environ, {"GIT_CONFIG_GLOBAL": str(global_cfg)}):
            sh(self.repo, "config", "filter.lfs.process", str(script))
            # Act
            flags = git_read._filter_flags(str(self.repo))
        # Assert
        for key in ("clean", "smudge", "process"):
            self.assertIn("filter.lfs.{}=".format(key), flags)

    def test_names_that_look_like_pathspecs_are_literal(self):
        """`a[1].txt`, `*` and `:x` select exactly that file, not a glob or magic pathspec."""
        # Arrange
        names = {"a[1].txt": "bracket", "a1.txt": "plain", "b.txt": "other"}
        if os.name != "nt":
            names.update({"*": "star", ":x": "colon"})
        for name, content in names.items():
            (self.repo / name).write_text(content + "\n", encoding="utf-8")
        sh(self.repo, "add", "-A")
        subprocess.run(["git", "-C", str(self.repo), "commit", "-q", "-m", "literals"], check=True,
                       stdout=subprocess.PIPE)
        sha = self.head()
        for name, content in names.items():
            (self.repo / name).write_text(content + " edited\n", encoding="utf-8")
        # Act
        # Assert
        for name, content in names.items():
            committed = self.call("diff", sha=sha, file=name)
            working = self.call("diff", unstaged=True, file=name)
            self.assertIn("+" + content + "\n", committed["text"], name)
            self.assertIn("+" + content + " edited\n", working["text"], name)
            for other, other_content in names.items():
                if other != name:
                    self.assertNotIn("+" + other_content + "\n", committed["text"], (name, other))
                    self.assertNotIn("+" + other_content + " edited", working["text"], (name, other))
        if os.name == "nt":
            # These names cannot exist on Windows and must never select another file as a glob.
            for name in ("*", ":x"):
                self.refused("diff", "file_unknown", sha=sha, file=name)
                self.refused("diff", "file_unknown", unstaged=True, file=name)

    @requires_shebangs
    def test_worktree_of_another_repository_is_not_probed(self):
        """`worktrees` runs no `status` in an entry whose `.git` points into another repository."""
        # Arrange
        other = self.init_repo("other")
        linked = self.add_worktree("forged")
        (linked / ".git").write_text("gitdir: {}\n".format(other / ".git"), encoding="utf-8")
        self.record.clear()
        # Act
        body = self.call("worktrees")
        # Assert
        rows = {r["path"]: r for r in body["worktrees"]}
        self.assertIsNone(rows[linked.as_posix()]["dirty_count"])
        self.assertIsNotNone(rows[self.repo.as_posix()]["dirty_count"])
        statuses = [a for a in self.record if a[a.index("-C") + 2] == "status" and a[a.index("-C") + 1] == str(linked)]
        self.assertEqual(statuses, [])

    def test_bare_worktree_is_refused(self):
        """A bare entry has no files to view."""
        # Arrange
        ctx = git_read.Ctx()
        ctx.common = str(self.repo)
        ctx.entries = [{"path": str(self.tmp), "bare": True, "prunable": False}]
        # Act
        with self.assertRaises(UsageError) as caught:
            git_read._select_worktree(ctx, str(self.tmp))
        # Assert
        self.assertEqual(caught.exception.details.get("reason"), "worktree_bare")

    def test_environment_keeps_only_the_allowlisted_git_variables(self):
        """Config injected through `GIT_CONFIG_*` and other `GIT_*` variables is dropped; the user's config location stays."""
        # Arrange
        injected = {"GIT_CONFIG_PARAMETERS": "'core.fsmonitor=/x'", "GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "a.b",
                    "GIT_CONFIG_VALUE_0": "c", "GIT_SSH_COMMAND": "/x", "GIT_ASKPASS": "/x", "GIT_PAGER": "/x"}
        with unittest.mock.patch.dict(os.environ, injected):
            # Act
            env = git_read._env()
        # Assert
        for key in injected:
            self.assertNotIn(key, env)
        self.assertIn("GIT_CONFIG_GLOBAL", env)
        self.assertEqual((env["GIT_NO_LAZY_FETCH"], env["GIT_TERMINAL_PROMPT"]), ("1", "0"))

    def test_c1_and_bidi_controls_are_stripped(self):
        """C1 controls and bidirectional overrides never reach a field."""
        # Act
        # Assert
        self.assertEqual(git_read.clean("a\x85b\x9bc\u202ed\u2066e\u2069f\tg\nh"), "abcdef\tg\nh")
        self.assertEqual(git_read.clean("ok \u00e9\u4e2d"), "ok \u00e9\u4e2d")

    def test_hostile_branch_and_path_fields_are_cleaned(self):
        """A branch name with a bidi override is cleaned in status and worktrees."""
        # Arrange
        sh(self.repo, "branch", "-m", "main", "we\u202eird")
        # Act
        status = self.call("status")
        worktrees = self.call("worktrees")
        # Assert
        self.assertEqual(status["head"]["branch"], "weird")
        self.assertEqual(worktrees["worktrees"][0]["branch"], "weird")
        self.assertNotIn("202e", json.dumps([status, worktrees]))

    def test_command_budget_answers_timeout(self):
        """A command past its budget answers `available: false` with `timeout` instead of running on."""
        # Arrange
        with unittest.mock.patch.dict(git_read.COMMAND_BUDGET, {"status": -1}):
            # Act
            body = self.call("status")
        # Assert
        self.assertEqual((body["available"], body["reason"]), (False, "timeout"))

    def test_unavailable_views_keep_their_full_shape(self):
        """An unavailable log, commit or diff carries `available`, `reason` and the empty fields the app reads."""
        # Arrange
        sha = self.head()
        real_run = git_read.run_git

        def slow(argv, cwd, **kw):
            if argv and argv[0] in ("log", "diff"):
                return git_read.Result(-1, timed_out=True)
            return real_run(argv, cwd, **kw)

        with unittest.mock.patch.object(git_read, "run_git", side_effect=slow):
            # Act
            log = self.call("log")
            commit = self.call("commit", sha=sha)
            diff = self.call("diff", sha=sha, file="README.md")
        # Assert
        for body in (log, commit, diff):
            self.assertEqual((body["available"], body["reason"]), (False, "timeout"))
        self.assertEqual((log["tip"], log["commits"]), (None, []))
        self.assertEqual((commit["sha"], commit["files"]), (None, []))
        self.assertEqual((diff["path"], diff["text"]), (None, ""))

    def test_ahead_behind_are_null_without_a_count(self):
        """A branch whose upstream is gone reports no ahead/behind numbers rather than zeros."""
        # Arrange
        sh(self.repo, "remote", "add", "origin", str(self.repo))
        sh(self.repo, "fetch", "-q", "origin")
        sh(self.repo, "branch", "-u", "origin/main")
        sh(self.repo, "update-ref", "-d", "refs/remotes/origin/main")
        # Act
        status = self.call("status")
        # Assert
        self.assertEqual(status["upstream"]["ahead"], None)
        self.assertEqual(status["upstream"]["behind"], None)


class PureParserTest(unittest.TestCase):
    def test_origin_repo(self):
        """Remote URL forms resolve to the known host and `owner/name`; anything odd resolves to nothing."""
        # Act
        # Assert
        for url in ("https://github.com/acme/widgets.git", "git@github.com:acme/widgets.git",
                    "ssh://git@github.com/acme/widgets", "https://user:tok@github.com/acme/widgets/"):
            self.assertEqual(git_read._origin_repo(url, ["github.com"]), ("github.com", "acme/widgets"), url)
        self.assertEqual(git_read._origin_repo("https://GitHub.com/a/b", ["github.com"]), ("github.com", "a/b"))
        self.assertEqual(git_read._origin_repo("https://git.corp.test/a/b", ["github.com", "git.corp.test"]),
                         ("git.corp.test", "a/b"))
        self.assertEqual(git_read._origin_repo("https://gitlab.com/a/b", ["github.com"]), (None, None))
        self.assertEqual(git_read._origin_repo("https://github.com/a/b/c", ["github.com"]), (None, None))
        self.assertEqual(git_read._origin_repo("/local/path/repo", ["github.com"]), (None, None))
        self.assertEqual(git_read._origin_repo("https://github.com/../..", ["github.com"]), (None, None))

    def test_parse_status_splits_rows(self):
        """Porcelain v2 text splits into staged, unstaged, untracked and conflicted rows."""
        # Arrange
        text = "\0".join([
            "# branch.oid " + SHA_A, "# branch.head main", "# branch.upstream origin/main", "# branch.ab +2 -1",
            "1 MM N... 100644 100644 100644 aaaa bbbb both.txt",
            "2 R. N... 100644 100644 100644 aaaa bbbb R100 new.txt", "old.txt",
            "u UU N... 100644 100644 100644 100644 a b c clash.txt",
            "? loose.txt", "",
        ])
        # Act
        out = git_read.parse_status(text)
        # Assert
        self.assertEqual(out["upstream"], {"name": "origin/main", "ahead": 2, "behind": 1})
        gone = git_read.parse_status("\0".join(["# branch.oid " + SHA_A, "# branch.head main",
                                                 "# branch.upstream origin/gone", ""]))
        self.assertEqual(gone["upstream"], {"name": "origin/gone", "ahead": None, "behind": None})
        self.assertEqual([r["path"] for r in out["staged"]], ["both.txt", "new.txt"])
        self.assertEqual(out["staged"][1]["orig_path"], "old.txt")
        self.assertEqual([r["path"] for r in out["unstaged"]], ["both.txt"])
        self.assertEqual([(r["path"], r["change"]) for r in out["conflicted"]], [("clash.txt", "U")])
        self.assertEqual([r["path"] for r in out["untracked"]], ["loose.txt"])

    def test_parse_status_cleans_branch_and_upstream(self):
        """A ref name with a bidi override or C1 control is cleaned in the head and upstream."""
        # Arrange
        text = "\0".join(["# branch.oid " + SHA_A, "# branch.head ma\u202ein", "# branch.upstream or\x85igin/ma\u202ein",
                          "# branch.ab +1 -0", ""])
        # Act
        out = git_read.parse_status(text)
        # Assert
        self.assertEqual(out["head"]["branch"], "main")
        self.assertEqual(out["upstream"]["name"], "origin/main")

    def test_parse_numstat_binary_and_rename(self):
        """Numstat marks binary files and keys a rename by its new path."""
        # Arrange
        text = "3\t1\ta.txt\0-\t-\tb.bin\0" + "0\t0\t\0old.txt\0new.txt\0"
        # Act
        stats = git_read.parse_numstat(text)
        # Assert
        self.assertEqual(stats["a.txt"], (3, 1, False))
        self.assertEqual(stats["b.bin"], (None, None, True))
        self.assertEqual(stats["new.txt"], (0, 0, False))


class PrsTest(PrsCase):
    @requires_shebangs
    def test_gh_source_rebuilds_the_url(self):
        """The url comes from host, owner, name and number; a hostile `url` in `gh` output is dropped."""
        # Arrange
        self.install_gh(self, [self.gh_row(7), self.gh_row(8)])
        self.origin("git@github.com:acme/widgets.git")
        # Act
        body = self.call("prs", state="all", limit=10)
        # Assert
        self.assertEqual([p["url"] for p in body["prs"]],
                         ["https://github.com/acme/widgets/pull/7", "https://github.com/acme/widgets/pull/8"])
        self.assertNotIn("evil.example", json.dumps(body))
        self.assertEqual(body["prs"][0]["title"], "PR 7[0m")
        self.assertEqual((body["prs"][0]["state"], body["prs"][0]["author"]), ("open", "bob"))
        call = self.gh_calls()[0]
        self.assertEqual(call[:2], ["pr", "list"])
        self.assertIn("acme/widgets", call)
        self.assertEqual(call[call.index("--state") + 1], "all")
        cwds = (self.tmp / "gh.log.cwd").read_text(encoding="utf-8").split()
        self.assertTrue(cwds and all(real(c) != str(self.repo) for c in cwds))

    @requires_shebangs
    def test_limit_truncates(self):
        """More rows than the limit are cut and flagged."""
        # Arrange
        self.install_gh(self, [self.gh_row(n) for n in (1, 2, 3)])
        self.origin("https://github.com/acme/widgets.git")
        # Act
        body = self.call("prs", limit=2)
        # Assert
        self.assertEqual(len(body["prs"]), 2)
        self.assertTrue(body["truncated"])

    @requires_shebangs
    def test_integration_is_preferred_over_gh(self):
        """When the GitHub integration answers, `gh` is never run."""
        # Arrange
        self.install_gh(self, [self.gh_row(1)])
        self.origin("https://github.com/acme/widgets.git")
        answer = {"prs": [{"number": 3, "url": "https://github.com/acme/widgets/pull/3"}], "truncated": False}
        link = {"account": {"api_url": "https://api.github.com"}, "project": {}}
        with unittest.mock.patch.object(git_read.integrations, "link_config", return_value=link), \
                unittest.mock.patch.object(git_read, "_prs_via_integration", return_value=answer) as via:
            # Act
            body = self.call("prs")
        # Assert
        via.assert_called_once()
        self.assertEqual((body["available"], body["source"]), (True, "integration"))
        self.assertEqual(self.gh_calls(), [])

    @requires_shebangs
    def test_gh_is_the_fallback_when_integration_has_no_link(self):
        """An unlinked integration steps aside and `gh` answers."""
        # Arrange
        self.install_gh(self, [self.gh_row(1)])
        self.origin("https://github.com/acme/widgets.git")
        # Act
        body = self.call("prs")
        # Assert
        self.assertEqual(body["source"], "gh")

    def test_no_source_when_gh_is_absent(self):
        """With no integration and no `gh`, the view is unavailable with `no_source`."""
        # Arrange
        self.origin("https://github.com/acme/widgets.git")
        real_which = shutil.which
        absent = unittest.mock.patch.object(
            git_read.shutil, "which", side_effect=lambda n, *a, **k: None if n == "gh" else real_which(n, *a, **k))
        with absent:
            # Act
            body = self.call("prs")
        # Assert
        self.assertEqual((body["available"], body["reason"], body["prs"]), (False, "no_source", []))

    @requires_shebangs
    def test_unauthenticated_gh(self):
        """`gh` asking for a login is `gh_unauthenticated`."""
        # Arrange
        self.install_gh(self, [], mode="unauthenticated")
        self.origin("https://github.com/acme/widgets.git")
        # Act
        body = self.call("prs")
        # Assert
        self.assertEqual((body["available"], body["reason"]), (False, "gh_unauthenticated"))

    @requires_shebangs
    def test_failing_gh_is_unreachable(self):
        """Any other `gh` failure is `unreachable`."""
        # Arrange
        self.install_gh(self, [], mode="broken")
        self.origin("https://github.com/acme/widgets.git")
        # Act
        body = self.call("prs")
        # Assert
        self.assertEqual((body["available"], body["reason"]), (False, "unreachable"))

    @requires_shebangs
    def test_malformed_gh_output_is_unreachable(self):
        """A `gh` answer that is not the documented list is not trusted."""
        # Arrange
        self.install_gh(self, {"not": "a list"})
        self.origin("https://github.com/acme/widgets.git")
        # Act
        body = self.call("prs")
        # Assert
        self.assertEqual((body["available"], body["reason"]), (False, "unreachable"))

    @requires_shebangs
    def test_non_github_origin(self):
        """An origin on another host is `not_github` and `gh` is not asked."""
        # Arrange
        self.install_gh(self, [self.gh_row(1)])
        self.origin("https://gitlab.com/acme/widgets.git")
        # Act
        body = self.call("prs")
        # Assert
        self.assertEqual((body["available"], body["reason"], body["host"]), (False, "not_github", "gitlab.com"))
        self.assertEqual(self.gh_calls(), [])

    def test_no_remote(self):
        """A repository without an origin is `no_remote`."""
        # Act
        body = self.call("prs")
        # Assert
        self.assertEqual((body["available"], body["reason"]), (False, "no_remote"))

    def test_bad_state_and_limit_are_usage_errors(self):
        """An unknown state or a limit outside 1 to 100 is refused."""
        # Act
        # Assert
        for kw in ({"state": "weird"}, {"limit": 0}, {"limit": 101}):
            with self.assertRaises(UsageError):
                self.call("prs", **kw)

    def test_integration_rows_are_rebuilt_and_filtered(self):
        """The integration source builds its own urls and keeps only the requested state."""
        # Arrange
        link = {"account": {"api_url": "https://api.github.com"}, "project": {}}
        rows = [
            {"number": 1, "title": "open one", "state": "open", "html_url": "https://evil.example/1",
             "head": {"ref": "a"}, "base": {"ref": "main"}, "user": {"login": "u"}},
            {"number": 2, "title": "merged one", "state": "closed", "merged_at": "2026-01-01T00:00:00Z",
             "head": {"ref": "b"}, "base": {"ref": "main"}, "user": {"login": "u"}},
        ]
        adapter = unittest.mock.Mock()
        adapter.pull_requests.return_value = (rows, False)
        with unittest.mock.patch.object(git_read.integrations, "ready",
                                        return_value=(adapter, {"api_url": "https://api.github.com"}, "t")):
            # Act
            found = git_read._prs_via_integration(link, "github.com", "acme/widgets", "merged", 10)
        # Assert
        self.assertEqual([(p["number"], p["state"], p["url"]) for p in found["prs"]],
                         [(2, "merged", "https://github.com/acme/widgets/pull/2")])

    HOSTILE_BODY = "Fixes #1\n\ttabbed\x1b[31m red\x07 \x85 ‮evil⁦ end\x00"

    @requires_shebangs
    def test_gh_source_carries_a_sanitized_body(self):
        """The `gh` source returns `body` with C0, C1 and bidi controls stripped and newline and tab kept."""
        # Arrange
        row = dict(self.gh_row(5), body=self.HOSTILE_BODY)
        self.install_gh(self, [row])
        self.origin("https://github.com/acme/widgets.git")
        # Act
        body = self.call("prs")
        # Assert
        self.assertEqual(body["source"], "gh")
        self.assertEqual(body["prs"][0]["body"], "Fixes #1\n\ttabbed[31m red  evil end")
        self.assertIn("body", self.gh_calls()[0][self.gh_calls()[0].index("--json") + 1].split(","))

    def test_integration_source_carries_a_sanitized_body(self):
        """The integration source returns `body` sanitized the same way."""
        # Arrange
        self.origin("https://github.com/acme/widgets.git")
        link = {"account": {"api_url": "https://api.github.com"}, "project": {}}
        rows = [{"number": 4, "title": "t", "state": "open", "head": {"ref": "a"}, "base": {"ref": "main"},
                 "user": {"login": "u"}, "body": self.HOSTILE_BODY}]
        adapter = unittest.mock.Mock()
        adapter.pull_requests.return_value = (rows, False)
        with unittest.mock.patch.object(git_read.integrations, "link_config", return_value=link), \
                unittest.mock.patch.object(git_read.integrations, "ready",
                                           return_value=(adapter, {"api_url": "https://api.github.com"}, "t")):
            # Act
            body = self.call("prs")
        # Assert
        self.assertEqual(body["source"], "integration")
        self.assertEqual(body["prs"][0]["body"], "Fixes #1\n\ttabbed[31m red  evil end")

    @requires_shebangs
    def test_body_is_capped_and_empty_when_absent(self):
        """A body longer than the cap is cut to 20,000 characters; a missing or non-string one is `""`."""
        # Arrange
        self.assertEqual(git_read.MAX_PR_BODY, 20000)
        rows = [dict(self.gh_row(1), body="x" * 25000), self.gh_row(2), dict(self.gh_row(3), body=None),
                dict(self.gh_row(4), body=12)]
        self.install_gh(self, rows)
        self.origin("https://github.com/acme/widgets.git")
        # Act
        body = self.call("prs")
        # Assert
        self.assertEqual([len(p["body"]) for p in body["prs"]], [20000, 0, 0, 0])
        self.assertEqual({p["body"] for p in body["prs"][1:]}, {""})


class CliEntryPointTest(GitCase):
    """The real entry point: JSON body on stdout, exit 2 with `details.reason` on a refusal."""

    def setUp(self):
        super().setUp()
        self.install_version("3.0.0", activate=True)

    def run_git_cli(self, *argv):
        code, out, err = self.run_cli("git", *argv, "--path", str(self.repo), "--json")
        try:
            body = json.loads(out) if out.strip() else None
        except ValueError:
            self.fail("stdout is not JSON: {!r} (stderr {!r})".format(out, err))
        return code, body

    def test_each_command_exits_zero_with_a_body(self):
        """All six local commands answer exit 0 with `available: true`."""
        # Arrange
        sha = self.head()
        (self.repo / "README.md").write_text("changed\n", encoding="utf-8")
        calls = [("worktrees",), ("status",), ("branches",), ("log", "--limit", "5"), ("commit", "--sha", sha),
                 ("diff", "--unstaged", "--file", "README.md")]
        # Act
        # Assert
        for call in calls:
            code, body = self.run_git_cli(*call)
            self.assertEqual(code, 0, (call, body))
            self.assertTrue(body["available"], (call, body))

    def test_refusals_exit_two_with_a_reason(self):
        """Refused arguments exit 2 and carry `details.reason`."""
        # Arrange
        cases = [(("commit", "--sha", self.head()[:7]), "sha_invalid"),
                 (("commit", "--sha", SHA_A), "sha_unknown"),
                 (("log", "--ref", "main~1"), "ref_unknown"),
                 (("status", "--worktree", str(self.tmp)), "worktree_not_listed"),
                 (("diff", "--sha", self.head(), "--file", "nope"), "file_unknown")]
        # Act
        # Assert
        for call, reason in cases:
            code, body = self.run_git_cli(*call)
            self.assertEqual(code, 2, (call, body))
            self.assertEqual(body["details"]["reason"], reason)

    def test_bad_queries_exit_two(self):
        """A control-character query and a 201 character query exit 2."""
        # Act
        # Assert
        for query in ("a\x07b", "x" * 201):
            code, _body = self.run_git_cli("log", "--query", query)
            self.assertEqual(code, 2, repr(query))

    def test_unavailable_view_exits_zero(self):
        """A directory that is not a repository answers exit 0 with `available: false`."""
        # Arrange
        plain = self.tmp / "plain"
        plain.mkdir()
        # Act
        code, out, _err = self.run_cli("git", "status", "--path", str(plain), "--json")
        # Assert
        body = json.loads(out)
        self.assertEqual(code, 0)
        self.assertEqual((body["available"], body["reason"]), (False, "not_a_repository"))

    def test_abbreviated_flag_is_rejected(self):
        """The parser takes no abbreviations."""
        # Act
        code, _out, _err = self.run_cli("git", "log", "--que", "x", "--path", str(self.repo), "--json")
        # Assert
        self.assertEqual(code, 2)


if __name__ == "__main__":
    unittest.main()
