"""`devteam git cleanup` (ADR-0084): what is offered, what is never offered, and how an apply is bounded.

Real temporary repositories drive every case. Nothing reaches the network: the GitHub adapter is a fake
object handed back by a patched `integrations.ready`, `gh` is made unfindable, and the docker engine probe
and container listing are replaced, so no real engine is touched. `origin` is a URL that is never contacted;
its remote-tracking refs are created with `update-ref`.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import tempfile
import sys
import time
import unittest
import unittest.mock
from pathlib import Path

from devteam_support import requires_shebangs

import test_git_cli as base
from devteam import autopilot, docker, git_cleanup, git_read, integrations, project, tasks, worktree_use
from devteam.errors import DevteamError, EnvError, UsageError
from devteam.integrations import github as github_module
from devteam.integrations import http as integration_http

LINK = {"account": {"api_url": "https://api.github.com"}, "project": {}}
sh = base.sh


class ProbeInterruptTest(unittest.TestCase):
    """An interrupt during the probe's retries must not leave a folder under the probe name silently."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.real = os.path.join(self._tmp.name, "wt")
        os.mkdir(self.real)

    def tearDown(self):
        self._tmp.cleanup()

    def _interrupt_during_retries(self, back_ok_on_extra):
        real_rename = os.rename
        calls = []

        def rename(source, target):
            calls.append(target)
            if len(calls) == 1:
                return real_rename(source, target)
            if len(calls) == 2 or not back_ok_on_extra:
                raise PermissionError("held")
            return real_rename(source, target)

        def sleep(_delay):
            raise KeyboardInterrupt

        with unittest.mock.patch.object(git_cleanup.os, "rename", side_effect=rename), \
                unittest.mock.patch.object(git_cleanup.time, "sleep", side_effect=sleep):
            return git_cleanup._probe_held(self.real)

    def test_an_interrupt_gives_the_name_back_and_propagates(self):
        with self.assertRaises(KeyboardInterrupt):
            self._interrupt_during_retries(back_ok_on_extra=True)
        self.assertTrue(os.path.isdir(self.real))

    def test_when_the_name_cannot_be_given_back_the_folder_is_named_on_stderr(self):
        import io
        err = io.StringIO()
        with unittest.mock.patch("sys.stderr", err), self.assertRaises(KeyboardInterrupt):
            self._interrupt_during_retries(back_ok_on_extra=False)
        self.assertIn("git cleanup was interrupted", err.getvalue())
        self.assertIn(".devteam-probe-", err.getvalue())


class FakeEngine:
    def __init__(self, available, reason=None):
        self.available, self.reason, self.pin, self.remote = available, reason, [], False


class FakeGitHub:
    """Stands in for the GitHub adapter: pull requests, branch lookups and deletions are all in memory."""

    def __init__(self):
        self.prs, self.branches, self.deleted = [], {}, []
        self.get_errors, self.delete_errors = {}, {}
        self.open_error = None
        self.protected, self.protected_error, self.protected_reads = [], None, 0

    def protected_branches(self, values, token, owner, name):
        self.protected_reads += 1
        if self.protected_error is not None:
            raise self.protected_error
        return [{"name": n, "protected": True} for n in self.protected]

    def pull_requests(self, values, token, owner, name, state):
        if state == "open" and self.open_error is not None:
            raise self.open_error
        return list(self.prs), False

    def get_branch(self, values, token, owner, name, branch):
        if branch in self.get_errors:
            raise self.get_errors[branch]
        return self.branches[branch]

    def delete_branch(self, values, token, owner, name, branch):
        if branch in self.delete_errors:
            raise self.delete_errors[branch]
        self.deleted.append(branch)


def fetch_error(status):
    return integration_http.FetchError("unreachable", "refused", http_status=status)


class CleanupCase(base.GitCase):
    def setUp(self):
        super().setUp()
        sh(self.repo, "remote", "add", "origin", "https://github.com/acme/widgets.git")
        self.sync_origin()
        sh(self.repo, "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/main")
        self.gh = FakeGitHub()
        self.link = LINK
        self.ready_error = None
        self.engine = (False, "not_installed")
        self.containers = []
        self.containers_error = None
        self.hosts = None  # what the process check answers; None is "not checked"
        real_which = git_read._which
        for target in (
            unittest.mock.patch.object(integrations, "link_config", side_effect=lambda *a, **k: self.link),
            unittest.mock.patch.object(integrations, "ready", side_effect=self._ready),
            unittest.mock.patch.object(git_read, "_which", side_effect=lambda n, *a: None if n == "gh" else real_which(n, *a)),
            unittest.mock.patch.object(docker, "probe", side_effect=lambda **k: FakeEngine(*self.engine)),
            unittest.mock.patch.object(docker, "list_containers", side_effect=self._list),
            unittest.mock.patch.object(worktree_use, "hosts_in", side_effect=lambda paths, deadline=None: self.hosts),
        ):
            target.start()
            self.addCleanup(target.stop)

    def _ready(self, *a, **k):
        if self.ready_error:
            raise self.ready_error
        return self.gh, {"api_url": "https://api.github.com"}, "tok"

    def _list(self, **k):
        if self.containers_error:
            raise self.containers_error
        return self.containers

    # ── repository helpers ──
    def commit(self, repo, *a, **k):
        """Commits are dated 30 days back unless the test sets a date: a worktree's tip date is part of its activity."""
        if "GIT_COMMITTER_DATE" in os.environ:
            return super().commit(repo, *a, **k)
        stamp = "{} +0000".format(int(time.time() - 30 * 86400))
        with unittest.mock.patch.dict(os.environ, {"GIT_AUTHOR_DATE": stamp, "GIT_COMMITTER_DATE": stamp}):
            return super().commit(repo, *a, **k)

    def sync_origin(self):
        sh(self.repo, "update-ref", "refs/remotes/origin/main", "refs/heads/main")

    @staticmethod
    def rewrite_reflog(file, stamp):
        """Set the committer time of every entry of a reflog file, as if the entries were written then."""
        text = open(file, encoding="utf-8").read()
        text = re.sub(r"(> )\d+( [+-]\d{4})", lambda m: "{}{}{}".format(m.group(1), int(stamp), m.group(2)), text)
        with open(file, "w", encoding="utf-8") as handle:
            handle.write(text)

    def age_ref(self, name, days=30):
        old = time.time() - days * 86400
        common = self.repo / ".git"
        for rel in (os.path.join("logs", "refs", "heads", name), os.path.join("refs", "heads", name)):
            if (common / rel).exists():
                if rel.startswith("logs"):
                    self.rewrite_reflog(str(common / rel), old)
                os.utime(str(common / rel), (old, old))

    def branch(self, name, merged=False, days=0, idle=True):
        """A branch with one commit of its own, optionally merged into main, optionally committed ``days`` ago.

        The ref is aged past the idle window unless ``idle`` is false.
        """
        stamp = "{} +0000".format(int(time.time() - days * 86400))
        sh(self.repo, "checkout", "-q", "-b", name)
        with unittest.mock.patch.dict(os.environ, {"GIT_AUTHOR_DATE": stamp, "GIT_COMMITTER_DATE": stamp}):
            sha = self.commit(self.repo, name.replace("/", "_") + ".txt", name, "work on " + name)
        sh(self.repo, "checkout", "-q", "main")
        if merged:
            sh(self.repo, "merge", "-q", "--no-ff", "-m", "merge " + name, name)
            self.sync_origin()
        if idle:
            self.age_ref(name)
        return sha

    def exists(self, ref):
        return sh(self.repo, "rev-parse", "--verify", "--quiet", ref, check=False).returncode == 0

    def dangling(self):
        return sh(self.repo, "commit-tree", "HEAD^{tree}", "-p", "HEAD", "-m", "x").stdout.decode().strip()

    def remote_ref(self, name, sha=None):
        sha = sha or self.dangling()
        sh(self.repo, "update-ref", "refs/remotes/origin/" + name, sha)
        return sha

    def pr(self, number, head, sha, merged=True, same_repo=True, base="main"):
        self.gh.prs.append({
            "number": number, "title": "PR {}".format(number), "state": "closed" if merged else "open",
            "merged_at": "2026-01-01T00:00:00Z" if merged else None,
            "head": {"ref": head, "sha": sha, "repo": {"full_name": "acme/widgets" if same_repo else "fork/widgets"}},
            "base": {"ref": base}, "user": {"login": "bob"},
            "created_at": "2026-01-01T00:00:00Z", "updated_at": "2026-01-02T00:00:00Z",
        })

    def age(self, worktree, days=30):
        admin = sh(worktree, "rev-parse", "--absolute-git-dir").stdout.decode().strip()
        old = time.time() - days * 86400
        for name in ("index", "HEAD", "gitdir", os.path.join("logs", "HEAD")):
            path = os.path.join(admin, name)
            if os.path.exists(path):
                if name != "index":
                    self.rewrite_reflog(path, old) if name.endswith("HEAD") and "logs" in path else None
                os.utime(path, (old, old))

    def idle_worktree(self, name, days=30):
        wt = self.add_worktree(name)
        self.age(wt, days)
        return wt

    # ── command helpers ──
    def ns(self, **kw):
        values = dict(path=str(self.repo), apply=False, digest=None, branch=[], worktree=[], remote=[],
                      raw_argv=None)
        values.update(kw)
        return argparse.Namespace(**values)

    def preview(self):
        body, _text = git_cleanup.cmd_cleanup(self.ns(), None)
        return body

    def apply(self, digest=None, branch=(), worktree=(), remote=(), raw=None, **kw):
        namespace = self.ns(apply=True, digest=digest or self.preview()["digest"], branch=list(branch),
                            worktree=[str(w) for w in worktree], remote=list(remote),
                            raw_argv=raw or ["git", "cleanup", "--apply"], **kw)
        body, _text = git_cleanup.cmd_cleanup(namespace, None)
        return body

    def refused_with(self, reason, **kw):
        with self.assertRaises(DevteamError) as caught:
            self.apply(**kw)
        self.assertEqual(caught.exception.details.get("reason"), reason)
        return caught.exception

    @staticmethod
    def names(rows):
        return sorted(r["name"] for r in rows)

    @staticmethod
    def results(body):
        return {(r["kind"], r["name"]): (r["status"], r["reason"]) for r in body["results"]}

    @staticmethod
    def skipped(body):
        return {(s["kind"], s["name"]): s["reason"] for s in body["skipped"]}

    def skipped_worktree(self, body, worktree):
        """The one skip reason of ``worktree``, reported exactly as git spells its real path: forward slashes,
        on Windows too."""
        expected = Path(os.path.realpath(str(worktree))).as_posix()
        reasons = [s["reason"] for s in body["skipped"] if s["kind"] == "worktree" and s["name"] == expected]
        self.assertEqual(len(reasons), 1, (str(worktree), body["skipped"]))
        return reasons[0]


class OfferedTest(CleanupCase):
    def test_ancestry_merged_branch_is_offered_and_deleted_with_a_safe_delete(self):
        # Arrange
        self.branch("done", merged=True)
        # Act
        body = self.preview()
        result = self.apply(branch=["done"])
        # Assert
        self.assertEqual([(b["name"], b["reason"], b["pr"]) for b in body["branches"]], [("done", "merged", None)])
        self.assertEqual(self.results(result), {("branch", "done"): ("done", None)})
        self.assertFalse(self.exists("refs/heads/done"))
        self.assertIn(["branch", "-d", "--", "done"], [a[-4:] for a in self.record])

    def test_pr_merged_branch_with_a_matching_tip_is_offered(self):
        # Arrange
        sha = self.branch("squashed")
        self.pr(12, "squashed", sha)
        # Act
        body = self.preview()
        result = self.apply(branch=["squashed"])
        # Assert
        self.assertEqual([(b["name"], b["reason"], b["pr"]) for b in body["branches"]], [("squashed", "pr_merged", 12)])
        self.assertEqual(self.results(result)[("branch", "squashed")], ("done", None))
        self.assertFalse(self.exists("refs/heads/squashed"))
        self.assertIn(["branch", "-D", "--", "squashed"], [a[-4:] for a in self.record])

    def test_pr_merged_branch_whose_tip_moved_is_not_offered(self):
        # Arrange
        old = self.branch("squashed")
        self.pr(12, "squashed", old)
        sh(self.repo, "checkout", "-q", "squashed")
        self.commit(self.repo, "more.txt", "more", "later work")
        sh(self.repo, "checkout", "-q", "main")
        # Act
        body = self.preview()
        # Assert
        self.assertEqual(body["branches"], [])

    def test_a_tip_that_moves_after_the_preview_changes_the_digest(self):
        # Arrange
        sha = self.branch("squashed")
        self.pr(12, "squashed", sha)
        digest = self.preview()["digest"]
        sh(self.repo, "checkout", "-q", "squashed")
        self.commit(self.repo, "more.txt", "more", "later work")
        sh(self.repo, "checkout", "-q", "main")
        # Act
        # Assert
        self.refused_with("preview_stale", digest=digest, branch=["squashed"])
        self.assertTrue(self.exists("refs/heads/squashed"))

    def test_a_tip_that_moves_during_the_apply_is_skipped(self):
        # Arrange
        sha = self.branch("squashed")
        self.pr(12, "squashed", sha)
        digest = self.preview()["digest"]
        with unittest.mock.patch.object(git_cleanup, "_tip", return_value="f" * 40):
            # Act
            body = self.apply(digest=digest, branch=["squashed"])
        # Assert
        self.assertEqual(self.results(body)[("branch", "squashed")], ("skipped", "branch_moved"))
        self.assertTrue(self.exists("refs/heads/squashed"))

    def test_prunable_worktree_is_offered_and_pruned(self):
        # Arrange
        wt = self.add_worktree("gone")
        shutil.rmtree(wt)
        # Act
        body = self.preview()
        result = self.apply(worktree=[wt])
        # Assert
        self.assertEqual([(w["path"], w["reason"]) for w in body["worktrees"]], [(wt.as_posix(), "prunable")])
        self.assertEqual(self.results(result)[("worktree", str(wt))], ("done", "pruned"))
        self.assertNotIn(wt.as_posix(), sh(self.repo, "worktree", "list", "--porcelain").stdout.decode())

    def test_prune_is_all_or_nothing(self):
        # Arrange
        first, second = self.add_worktree("one"), self.add_worktree("two")
        shutil.rmtree(first)
        shutil.rmtree(second)
        # Act
        body = self.apply(worktree=[first])
        # Assert
        self.assertEqual(self.results(body), {("worktree", str(first)): ("skipped", "prune_is_all_or_nothing")})
        self.assertIn(second.as_posix(), sh(self.repo, "worktree", "list", "--porcelain").stdout.decode())
        self.assertNotIn(["worktree", "prune"], [a[-2:] for a in self.record])

    def test_idle_clean_worktree_on_a_merged_branch_is_offered_and_removed(self):
        # Arrange
        wt = self.idle_worktree("stale")
        # Act
        body = self.preview()
        result = self.apply(worktree=[wt])
        # Assert
        self.assertEqual([(w["path"], w["reason"]) for w in body["worktrees"]], [(wt.as_posix(), "stale")])
        self.assertEqual(self.results(result)[("worktree", str(wt))], ("done", None))
        self.assertFalse(wt.exists())


class ActivityTest(CleanupCase):
    def test_a_reflog_file_touched_by_another_tool_does_not_count_as_activity(self):
        # Arrange
        wt = self.idle_worktree("stale")
        self.branch("old", merged=True)
        now = time.time()
        admin = sh(wt, "rev-parse", "--absolute-git-dir").stdout.decode().strip()
        for file in (self.repo / ".git" / "logs" / "refs" / "heads" / "old", os.path.join(admin, "logs", "HEAD"),
                     os.path.join(admin, "index")):
            os.utime(str(file), (now, now))
        # Act
        body = self.preview()
        # Assert
        self.assertEqual(self.names(body["branches"]), ["old"])
        self.assertEqual([w["path"] for w in body["worktrees"]], [wt.as_posix()])

    def test_a_recent_last_reflog_entry_still_holds_the_branch_back(self):
        # Arrange
        self.branch("busy", merged=True, idle=False)
        # Act
        body = self.preview()
        # Assert
        self.assertEqual(self.skipped(body)[("branch", "busy")], "recent_activity")

    def test_without_a_reflog_the_tip_commit_date_decides(self):
        # Arrange
        self.branch("ancient", merged=True, days=30)
        self.branch("fresh", merged=True, days=1)
        for name in ("ancient", "fresh"):
            os.remove(str(self.repo / ".git" / "logs" / "refs" / "heads" / name))
        # Act
        body = self.preview()
        # Assert
        self.assertEqual(self.names(body["branches"]), ["ancient"])
        self.assertEqual(self.skipped(body)[("branch", "fresh")], "recent_activity")

    def test_activity_is_unknown_when_neither_reflog_nor_tip_date_can_be_read(self):
        # Arrange
        self.branch("done", merged=True)
        # Act
        with unittest.mock.patch.object(git_cleanup, "_last_reflog_time", return_value=None), \
                unittest.mock.patch.object(git_cleanup, "_tip_time", return_value=None):
            body = self.preview()
        # Assert
        self.assertEqual(self.skipped(body)[("branch", "done")], "activity_unknown")

    def test_a_truncated_or_malformed_last_line_is_unreadable(self):
        # Arrange
        garbage = self.tmp / "reflog"
        garbage.write_bytes(b"x" * 200000)
        broken = self.tmp / "reflog2"
        broken.write_bytes(b"not a reflog line\n")
        good = self.tmp / "reflog3"
        good.write_bytes(b"a b Name <n@e> 1700000000 +0100\tcommit: x\n" * 3)
        # Act / Assert
        self.assertIsNone(git_cleanup._last_reflog_time(str(garbage)))
        self.assertIsNone(git_cleanup._last_reflog_time(str(broken)))
        self.assertEqual(git_cleanup._last_reflog_time(str(good)), 1700000000)
        self.assertIsNone(git_cleanup._last_reflog_time(str(self.tmp / "missing")))

    def test_a_worktree_without_a_reflog_falls_back_to_the_tip_date(self):
        # Arrange
        wt = self.add_worktree("nolog")
        admin = sh(wt, "rev-parse", "--absolute-git-dir").stdout.decode().strip()
        if os.path.exists(os.path.join(admin, "logs", "HEAD")):
            os.remove(os.path.join(admin, "logs", "HEAD"))
        # Act
        body = self.preview()
        # Assert (the base commit was made just now)
        self.assertEqual(self.skipped(body)[("worktree", wt.as_posix())], "recent_activity")


class UnmergedWorktreeTest(CleanupCase):
    def test_a_clean_idle_worktree_with_unmerged_work_is_offered_and_its_branch_kept(self):
        # Arrange
        wt = self.add_worktree("work", branch="unmerged-work")
        self.commit(wt, "u.txt", "u", "unmerged work")
        self.age(wt)
        # Act
        body = self.preview()
        result = self.apply(worktree=[wt])
        # Assert
        item = body["worktrees"][0]
        self.assertEqual((item["path"], item["reason"], item["keeps_branch"]), (wt.as_posix(), "stale", True))
        self.assertEqual(self.results(result)[("worktree", str(wt))], ("done", None))
        self.assertFalse(wt.exists())
        self.assertTrue(self.exists("refs/heads/unmerged-work"))
        self.assertEqual(body["branches"], [])

    # [spec:git-cleanup#S1]
    def test_keeps_branch_is_false_when_the_worktrees_branch_is_offered_with_it(self):
        # Arrange
        wt = self.idle_worktree("stale")
        self.age_ref("wt-stale")
        # Act
        body = self.preview()
        # Assert
        self.assertEqual(self.names(body["branches"]), ["wt-stale"])
        self.assertFalse(body["worktrees"][0]["keeps_branch"])
        self.assertEqual(body["branches"][0]["worktree"], wt.as_posix())


class WorktreeBranchTest(CleanupCase):
    def stale_pair(self, name="pair"):
        wt = self.idle_worktree(name)
        self.age_ref("wt-" + name)
        return wt

    # [spec:git-cleanup#S1]
    def test_a_merged_idle_worktree_and_its_branch_are_offered_together(self):
        # Arrange
        wt = self.stale_pair()
        # Act
        body = self.preview()
        # Assert
        self.assertEqual([(b["name"], b["reason"], b["worktree"]) for b in body["branches"]],
                         [("wt-pair", "merged", wt.as_posix())])
        self.assertEqual([(w["path"], w["keeps_branch"]) for w in body["worktrees"]], [(wt.as_posix(), False)])
        self.assertNotIn(("branch", "wt-pair"), self.skipped(body))

    # [spec:git-cleanup#S2]
    def test_apply_removes_the_worktree_before_its_branch(self):
        # Arrange
        wt = self.stale_pair()
        # Act
        result = self.apply(branch=["wt-pair"], worktree=[wt])
        # Assert
        self.assertEqual(self.results(result), {("worktree", str(wt)): ("done", None),
                                                ("branch", "wt-pair"): ("done", None)})
        self.assertEqual([r["kind"] for r in result["results"]], ["worktree", "branch"])
        self.assertFalse(wt.exists())
        self.assertFalse(self.exists("refs/heads/wt-pair"))

    # [spec:git-cleanup#S3]
    def test_the_branch_is_kept_when_its_worktree_was_not_selected(self):
        # Arrange
        wt = self.stale_pair()
        # Act
        result = self.apply(branch=["wt-pair"])
        # Assert
        self.assertEqual(self.results(result)[("branch", "wt-pair")], ("skipped", "checked_out"))
        self.assertTrue(wt.exists())
        self.assertTrue(self.exists("refs/heads/wt-pair"))

    # [spec:git-cleanup#S3]
    def test_the_branch_is_kept_when_the_worktree_removal_fails(self):
        # Arrange
        wt = self.stale_pair()
        real = git_cleanup.run_git_write

        def failing(args, cwd, **kw):
            if args[:2] == ["worktree", "remove"]:
                return git_cleanup.WriteResult(1, "fatal: cannot remove")
            return real(args, cwd, **kw)

        # Act
        with unittest.mock.patch.object(git_cleanup, "run_git_write", side_effect=failing):
            result = self.apply(branch=["wt-pair"], worktree=[wt])
        # Assert
        self.assertEqual(self.results(result)[("worktree", str(wt))][0], "failed")
        self.assertEqual(self.results(result)[("branch", "wt-pair")], ("skipped", "checked_out"))
        self.assertTrue(self.exists("refs/heads/wt-pair"))

    def test_a_branch_still_obeys_its_own_idle_rule_when_its_worktree_is_offered(self):
        # Arrange
        wt = self.idle_worktree("fresh")
        # Act
        body = self.preview()
        # Assert
        self.assertEqual([w["path"] for w in body["worktrees"]], [wt.as_posix()])
        self.assertTrue(body["worktrees"][0]["keeps_branch"])
        self.assertEqual(self.skipped(body)[("branch", "wt-fresh")], "recent_activity")

    # [spec:git-cleanup#S4]
    def test_a_branch_in_a_worktree_that_is_not_offered_stays_checked_out(self):
        # Arrange
        wt = self.stale_pair("busy")
        (wt / "scratch.txt").write_text("x\n", encoding="utf-8")
        # Act
        body = self.preview()
        # Assert
        self.assertEqual(self.skipped(body)[("branch", "wt-busy")], "checked_out")
        self.assertEqual(self.skipped(body)[("worktree", wt.as_posix())], "dirty")
        self.assertEqual(body["branches"], [])

    # [spec:git-cleanup#S4]
    def test_a_branch_checked_out_in_the_main_checkout_stays_checked_out(self):
        # Arrange
        self.branch("here", merged=True)
        sh(self.repo, "checkout", "-q", "here")
        # Act
        body = self.preview()
        # Assert
        self.assertEqual(self.skipped(body)[("branch", "here")], "checked_out")

    # [spec:git-cleanup#S8]
    def test_the_digest_covers_the_branch_to_worktree_link(self):
        # Arrange
        self.stale_pair()
        args = self.ns()
        git_cleanup.git_read._DEADLINE[0] = None
        plan = git_cleanup.build_plan(args)
        before = git_cleanup._digest(plan)
        # Act
        plan.body["branches"][0]["worktree"] = "/elsewhere"
        # Assert
        self.assertNotEqual(git_cleanup._digest(plan), before)
        self.assertEqual(before, plan.body["digest"])

    # [spec:git-cleanup#S7]
    def test_worktree_status_reports_merged_unmerged_and_detached_worktrees(self):
        # Arrange
        merged = self.stale_pair("done")
        unmerged = self.add_worktree("work", branch="unmerged-work")
        self.commit(unmerged, "u.txt", "u", "unmerged work")
        self.age(unmerged)
        squashed = self.add_worktree("squash", branch="squashed")
        sha = self.commit(squashed, "s.txt", "s", "squash work")
        self.age(squashed)
        self.pr(9, "squashed", sha)
        detached = self.idle_worktree("loose")
        sh(detached, "checkout", "-q", "--detach")
        # Act
        body = self.preview()
        # Assert
        status = {w["path"]: w for w in body["worktree_status"]}
        self.assertEqual(len(status), 4)
        self.assertEqual((status[merged.as_posix()]["merged"], status[merged.as_posix()]["eligible"],
                          status[merged.as_posix()]["reason"]), ("merged", True, None))
        self.assertEqual((status[unmerged.as_posix()]["merged"], status[unmerged.as_posix()]["eligible"]), (None, True))
        self.assertEqual((status[squashed.as_posix()]["merged"], status[squashed.as_posix()]["pr"]), ("pr_merged", 9))
        self.assertEqual((status[detached.as_posix()]["branch"], status[detached.as_posix()]["merged"],
                          status[detached.as_posix()]["eligible"], status[detached.as_posix()]["reason"]),
                         (None, None, False, "no_branch"))
        self.assertEqual(status[merged.as_posix()]["display_path"], ".worktrees/done")
        self.assertEqual(status[merged.as_posix()]["branch"], "wt-done")

    # [spec:git-cleanup#S7]
    def test_worktree_status_carries_the_skip_reason_and_detail_of_a_merged_blocked_worktree(self):
        # Arrange
        locked = self.stale_pair("held")
        sh(self.repo, "worktree", "lock", "--reason", "in use", str(locked))
        dirty = self.stale_pair("messy")
        (dirty / "scratch.txt").write_text("x\n", encoding="utf-8")
        # Act
        body = self.preview()
        # Assert
        status = {w["path"]: w for w in body["worktree_status"]}
        self.assertEqual((status[locked.as_posix()]["merged"], status[locked.as_posix()]["eligible"],
                          status[locked.as_posix()]["reason"], status[locked.as_posix()]["detail"]),
                         ("merged", False, "locked", "in use"))
        self.assertEqual((status[dirty.as_posix()]["merged"], status[dirty.as_posix()]["reason"]), ("merged", "dirty"))

    # [spec:git-cleanup#S7]
    def test_worktree_status_is_empty_without_linked_worktrees(self):
        # Arrange / Act
        body = self.preview()
        # Assert
        self.assertEqual(body["worktree_status"], [])


class NeverOfferedTest(CleanupCase):
    def test_unmerged_branches_of_any_age_are_never_offered(self):
        # Arrange
        self.branch("young", days=1)
        self.branch("ancient", days=200)
        # Act
        body = self.preview()
        # Assert
        self.assertEqual(body["branches"], [])
        self.assertEqual(body["unmerged_old"], 1)

    def test_a_branch_checked_out_somewhere_is_skipped(self):
        # Arrange
        self.branch("here", merged=True)
        sh(self.repo, "checkout", "-q", "here")
        wt = self.add_worktree("wt", branch="elsewhere")
        # Act
        body = self.preview()
        # Assert
        skipped = self.skipped(body)
        self.assertEqual(skipped[("branch", "here")], "checked_out")
        self.assertEqual(skipped[("branch", "elsewhere")], "checked_out")
        self.assertNotIn("here", self.names(body["branches"]))
        self.assertNotIn("elsewhere", self.names(body["branches"]))
        self.assertTrue(wt.exists())

    def test_the_default_branch_is_never_offered(self):
        # Arrange
        self.branch("done", merged=True)
        # Act
        body = self.preview()
        # Assert
        self.assertEqual(body["default_branch"], "main")
        self.assertEqual(self.names(body["branches"]), ["done"])
        self.assertEqual(self.results(self.apply(branch=["main"]))[("branch", "main")], ("skipped", "not_in_preview"))
        self.assertTrue(self.exists("refs/heads/main"))

    def test_dirty_untracked_locked_and_recent_worktrees_are_skipped(self):
        # Arrange
        unstaged, staged = self.idle_worktree("unstaged"), self.idle_worktree("staged")
        untracked, locked = self.idle_worktree("untracked"), self.idle_worktree("locked")
        recent, unmerged = self.add_worktree("recent"), self.add_worktree("unmerged")
        offered = self.idle_worktree("offered")
        (unstaged / "README.md").write_text("changed\n", encoding="utf-8")
        (staged / "new.txt").write_text("x\n", encoding="utf-8")
        sh(staged, "add", "new.txt")
        (untracked / "scratch.txt").write_text("x\n", encoding="utf-8")
        sh(self.repo, "worktree", "lock", "--reason", "in use", str(locked))
        sh(unmerged, "checkout", "-q", "-b", "unmerged-work")
        self.commit(unmerged, "u.txt", "u", "unmerged work")
        self.age(unmerged)
        # Act
        body = self.preview()
        # Assert
        skipped = self.skipped(body)
        self.assertEqual(skipped[("worktree", unstaged.as_posix())], "dirty")
        self.assertEqual(skipped[("worktree", staged.as_posix())], "dirty")
        self.assertEqual(skipped[("worktree", untracked.as_posix())], "dirty")
        self.assertEqual(skipped[("worktree", locked.as_posix())], "locked")
        self.assertEqual(skipped[("worktree", recent.as_posix())], "recent_activity")
        self.assertEqual(sorted(w["path"] for w in body["worktrees"]), sorted([offered.as_posix(), unmerged.as_posix()]))

    def test_the_activity_guard_is_seven_days(self):
        # Arrange
        young, old = self.idle_worktree("young", days=6), self.idle_worktree("old", days=8)
        # Act
        body = self.preview()
        # Assert
        self.assertEqual(self.skipped(body)[("worktree", young.as_posix())], "recent_activity")
        self.assertEqual([w["path"] for w in body["worktrees"]], [old.as_posix()])

    def test_an_unselectable_item_is_skipped_and_left_alone_on_apply(self):
        # Arrange
        dirty = self.idle_worktree("dirty")
        (dirty / "scratch.txt").write_text("x\n", encoding="utf-8")
        self.branch("work", days=3)
        # Act
        body = self.apply(branch=["work", "ghost"], worktree=[dirty])
        # Assert
        self.assertEqual(self.results(body), {
            ("worktree", str(dirty)): ("skipped", "not_in_preview"),
            ("branch", "work"): ("skipped", "not_in_preview"),
            ("branch", "ghost"): ("skipped", "not_in_preview"),
        })
        self.assertTrue(dirty.exists())
        self.assertTrue(self.exists("refs/heads/work"))


class DockerGuardTest(CleanupCase):
    def stack(self, where, state="running"):
        self.containers = [{"state": state, "wd_norm": docker.norm(str(where)), "project": "app-wt-x"}]

    def test_a_running_isolated_stack_skips_the_worktree(self):
        # Arrange
        wt = self.idle_worktree("busy")
        self.engine = (True, None)
        self.stack(wt)
        # Act
        body = self.preview()
        # Assert
        self.assertEqual(self.skipped(body)[("worktree", wt.as_posix())], "docker_stack_running")
        self.assertEqual(body["worktrees"], [])
        self.assertEqual(body["docker"], {"checked": True, "reason": None})

    def test_a_stack_started_below_the_worktree_root_counts(self):
        # Arrange
        wt = self.idle_worktree("busy")
        self.engine = (True, None)
        self.stack(wt / "infra")
        # Act
        body = self.preview()
        # Assert
        self.assertEqual(self.skipped(body)[("worktree", wt.as_posix())], "docker_stack_running")

    def test_a_stopped_stack_does_not_block(self):
        # Arrange
        wt = self.idle_worktree("quiet")
        self.engine = (True, None)
        self.stack(wt, state="exited")
        # Act
        body = self.preview()
        # Assert
        self.assertEqual([w["path"] for w in body["worktrees"]], [wt.as_posix()])

    def test_no_engine_means_unchecked_but_offered(self):
        # Arrange
        wt = self.idle_worktree("quiet")
        self.engine = (False, "not_installed")
        # Act
        body = self.preview()
        # Assert
        self.assertEqual(body["docker"], {"checked": False, "reason": "not_installed"})
        self.assertEqual([w["path"] for w in body["worktrees"]], [wt.as_posix()])

    def test_an_engine_that_times_out_or_cannot_list_skips_the_worktree(self):
        # Arrange
        wt = self.idle_worktree("unknown")
        for engine, error, reason in (((False, "timeout"), None, "timeout"),
                                      ((True, None), EnvError("boom"), "list_failed")):
            with self.subTest(reason=reason):
                self.engine, self.containers_error = engine, error
                # Act
                body = self.preview()
                # Assert
                self.assertEqual(self.skipped(body)[("worktree", wt.as_posix())], "docker_unchecked")
                self.assertEqual(body["docker"], {"checked": False, "reason": reason})


class DefaultBranchTest(CleanupCase):
    def test_origin_head_wins(self):
        # Arrange
        self.branch("develop")
        self.age_ref("main")
        sh(self.repo, "checkout", "-q", "develop")
        sh(self.repo, "update-ref", "refs/remotes/origin/develop", "develop")
        sh(self.repo, "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/develop")
        # Act
        body = self.preview()
        # Assert
        self.assertEqual(body["default_branch"], "develop")
        # `main` is judged against `develop`, and as a long-lived name it is never a candidate
        self.assertEqual(body["branches"], [])
        self.assertEqual(self.skipped(body)[("branch", "main")], "protected")

    def test_master_is_the_fallback(self):
        # Arrange
        sh(self.repo, "symbolic-ref", "--delete", "refs/remotes/origin/HEAD")
        sh(self.repo, "update-ref", "-d", "refs/remotes/origin/main")
        sh(self.repo, "branch", "-m", "main", "master")
        # Act
        body = self.preview()
        # Assert
        self.assertEqual((body["available"], body["default_branch"]), (True, "master"))

    def test_no_default_branch_makes_the_view_unavailable(self):
        # Arrange
        sh(self.repo, "symbolic-ref", "--delete", "refs/remotes/origin/HEAD")
        sh(self.repo, "update-ref", "-d", "refs/remotes/origin/main")
        sh(self.repo, "branch", "-m", "main", "trunk")
        # Act
        body = self.preview()
        # Assert
        self.assertEqual((body["available"], body["reason"], body["digest"]), (False, "no_default_branch", None))
        with self.assertRaises(EnvError) as caught:
            self.apply(digest="0" * 64, branch=["x"])
        self.assertEqual(caught.exception.details["reason"], "no_default_branch")


class RefusalTest(CleanupCase):
    def test_a_stale_digest_is_refused_and_nothing_is_removed(self):
        # Arrange
        self.branch("done", merged=True)
        # Act
        # Assert
        self.refused_with("preview_stale", digest="0" * 64, branch=["done"])
        self.assertTrue(self.exists("refs/heads/done"))

    def test_the_write_form_must_be_literal(self):
        # Arrange
        self.branch("done", merged=True)
        for raw in (["git", "cleanup", "--path", "x", "--apply"], ["--json", "git", "cleanup", "--apply"], [], None):
            with self.subTest(raw=raw):
                # Act
                # Assert
                self.refused_with("non_canonical", digest="0" * 64, branch=["done"], raw=raw or ["x"])
        self.assertTrue(self.exists("refs/heads/done"))

    def test_the_digest_is_required_and_must_look_like_one(self):
        for digest in (None, "", "abc", "Z" * 64):
            with self.subTest(digest=digest):
                namespace = self.ns(apply=True, digest=digest, branch=["x"], raw_argv=["git", "cleanup", "--apply"])
                with self.assertRaises(UsageError) as caught:
                    git_cleanup.cmd_cleanup(namespace, None)
                self.assertEqual(caught.exception.details["reason"], "digest_required")

    def test_something_must_be_selected(self):
        namespace = self.ns(apply=True, digest="0" * 64, raw_argv=["git", "cleanup", "--apply"])
        with self.assertRaises(UsageError) as caught:
            git_cleanup.cmd_cleanup(namespace, None)
        self.assertEqual(caught.exception.details["reason"], "nothing_selected")

    def test_selection_flags_are_for_apply_only(self):
        with self.assertRaises(UsageError):
            git_cleanup.cmd_cleanup(self.ns(branch=["x"]), None)

    def test_the_preview_changes_nothing(self):
        # Arrange
        self.branch("done", merged=True)
        before = sh(self.repo, "for-each-ref").stdout
        # Act
        self.preview()
        # Assert
        self.assertEqual(sh(self.repo, "for-each-ref").stdout, before)


class WriteSafetyTest(CleanupCase):
    def test_no_argv_forces_or_reaches_the_network(self):
        # Arrange
        sha = self.branch("squashed")
        self.pr(1, "squashed", sha)
        self.branch("done", merged=True)
        wt = self.idle_worktree("stale")
        gone = self.add_worktree("gone")
        shutil.rmtree(gone)
        # Act
        self.apply(branch=["squashed", "done"], worktree=[wt, gone])
        # Assert
        self.assertTrue(self.record)
        for argv in self.record:
            self.assertFalse({"--force", "-f", "--force-with-lease", "-ff"} & set(argv), argv)
            tail = argv[argv.index("-C") + 2:]
            self.assertNotIn(tail[0], {"fetch", "push", "pull", "ls-remote", "clone", "remote", "update", "submodule"})
        for argv in self.record:
            self.assertEqual(tuple(argv[1:1 + len(git_read.GUARD_ARGV)]), git_read.GUARD_ARGV)

    @requires_shebangs
    def test_a_reference_transaction_hook_never_runs(self):
        # Arrange
        marker = self.tmp / "hook-ran"
        hook = self.repo / ".git" / "hooks" / "reference-transaction"
        hook.write_text("#!/bin/sh\ntouch '{}'\n".format(marker), encoding="utf-8")
        hook.chmod(0o755)
        wt = self.idle_worktree("stale")
        gone = self.add_worktree("gone")
        self.branch("control", merged=True)
        sh(self.repo, "branch", "-d", "control")
        if not marker.exists():
            self.skipTest("this git does not run reference-transaction hooks")
        marker.unlink()
        self.branch("done", merged=True)
        shutil.rmtree(gone)
        marker.unlink(missing_ok=True)
        # Act
        result = self.apply(branch=["done"], worktree=[wt, gone])
        # Assert
        self.assertEqual(result["counts"]["failed"], 0, result["results"])
        self.assertEqual(result["counts"]["done"], 3, result["results"])
        self.assertFalse(marker.exists())

    def test_only_the_five_write_forms_are_allowed(self):
        for good in (["branch", "-d", "--", "x"], ["branch", "-D", "--", "x"], ["branch", "-d", "-r", "--", "origin/x"],
                     ["worktree", "remove", "--", "/a/b"], ["worktree", "prune"]):
            with self.subTest(good=good):
                git_cleanup.check_write_argv(good)
        for bad in (["push", "origin", "x"], ["worktree", "remove", "--force", "--", "/a"], ["worktree", "remove", "/a"],
                    ["branch", "-d", "x"], ["branch", "-d", "--", "-x"], ["branch", "-d", "-r", "--", "other/x"],
                    ["branch", "-M", "--", "x"], ["branch", "-d", "--", "a\nb"], ["worktree", "prune", "--expire=now"],
                    ["fetch"], []):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                git_cleanup.check_write_argv(bad)

    def test_the_canonical_check_matches_only_the_literal_form(self):
        self.assertTrue(git_cleanup.is_canonical_git_cleanup(["git", "cleanup", "--apply", "--digest", "d"]))
        for argv in (["git", "cleanup", "--digest", "d", "--apply"], ["--json", "git", "cleanup", "--apply"],
                     ["git", "cleanup"], []):
            self.assertFalse(git_cleanup.is_canonical_git_cleanup(argv))


class RemoteTest(CleanupCase):
    def setUp(self):
        super().setUp()
        self.sha = self.remote_ref("feat")
        self.pr(7, "feat", self.sha)
        self.gh.branches["feat"] = {"protected": False, "commit": {"sha": self.sha}}

    def rows(self, body):
        return {r["name"]: (r["deletable"], r["reason"], r["pr"]) for r in body["remote"]["branches"]}

    def test_only_a_merged_same_repository_pr_with_the_same_tip_is_deletable(self):
        # Arrange
        self.remote_ref("moved")
        self.pr(8, "moved", "a" * 40)
        self.remote_ref("open")
        self.pr(9, "open", self.sha, merged=False)
        forked = self.remote_ref("forked")
        self.pr(10, "forked", forked, same_repo=False)
        sh(self.repo, "branch", "merged-remote", "main")
        sh(self.repo, "update-ref", "refs/remotes/origin/merged-remote", "main")
        # Act
        body = self.preview()
        # Assert
        self.assertEqual(self.rows(body), {"feat": (True, None, 7), "merged-remote": (False, "no_merged_pr", None)})
        self.assertTrue(body["remote"]["integration"])
        self.assertEqual(body["remote"]["repository"], "acme/widgets")

    def test_delete_goes_through_the_adapter_and_removes_the_tracking_ref(self):
        # Act
        result = self.apply(remote=["feat"])
        # Assert
        self.assertEqual(self.results(result), {("remote", "feat"): ("done", None)})
        self.assertEqual(self.gh.deleted, ["feat"])
        self.assertFalse(self.exists("refs/remotes/origin/feat"))

    def test_every_remote_delete_attempt_is_audited_without_the_token(self):
        # Arrange
        other = self.remote_ref("other")
        self.pr(8, "other", other)
        self.gh.branches["other"] = {"protected": False, "commit": {"sha": other}}
        self.gh.delete_errors["other"] = fetch_error(403)
        # Act
        with unittest.mock.patch.object(git_cleanup.creds, "audit") as audit:
            self.apply(remote=["feat", "other"])
        # Assert
        key = integrations.token_key("github")
        audit.assert_any_call(None, "git-cleanup-remote-delete", key, outcome="ok",
                              detail={"repository": "acme/widgets", "branch": "feat", "sha": self.sha})
        audit.assert_any_call(None, "git-cleanup-remote-delete", key, outcome="failed",
                              detail={"repository": "acme/widgets", "branch": "other", "sha": other, "http_status": 403})
        self.assertNotIn("tok", [arg for call in audit.call_args_list for arg in call.args])

    def test_a_protected_or_unknown_protection_branch_is_refused(self):
        for info, reason in (({"protected": True, "commit": {"sha": self.sha}}, "protected"),
                             ({"commit": {"sha": self.sha}}, "protection_unknown"),
                             ({"protected": None, "commit": {"sha": self.sha}}, "protection_unknown")):
            with self.subTest(reason=reason):
                self.gh.branches["feat"] = info
                # Act
                result = self.apply(remote=["feat"])
                # Assert
                self.assertEqual(self.results(result)[("remote", "feat")], ("skipped", reason))
        self.assertEqual(self.gh.deleted, [])
        self.assertTrue(self.exists("refs/remotes/origin/feat"))

    def test_a_remote_tip_that_moved_is_refused(self):
        # Arrange
        self.gh.branches["feat"] = {"protected": False, "commit": {"sha": "b" * 40}}
        # Act
        result = self.apply(remote=["feat"])
        # Assert
        self.assertEqual(self.results(result)[("remote", "feat")], ("skipped", "remote_tip_moved"))
        self.assertEqual(self.gh.deleted, [])

    def test_the_default_branch_is_never_a_remote_candidate(self):
        # Arrange
        self.pr(1, "main", self.sha)
        self.gh.branches["main"] = {"protected": False, "commit": {"sha": self.sha}}
        # Act
        body = self.apply(remote=["main"])
        # Assert
        self.assertEqual(self.results(body)[("remote", "main")], ("skipped", "not_in_preview"))
        self.assertEqual(self.gh.deleted, [])

    def test_a_403_is_reported_per_item_and_the_rest_continues(self):
        # Arrange
        other = self.remote_ref("other")
        self.pr(11, "other", other)
        self.gh.branches["other"] = {"protected": False, "commit": {"sha": other}}
        self.gh.delete_errors["feat"] = fetch_error(403)
        # Act
        result = self.apply(remote=["feat", "other"])
        # Assert
        self.assertEqual(self.results(result), {("remote", "feat"): ("failed", "forbidden"),
                                                ("remote", "other"): ("done", None)})
        self.assertEqual(result["counts"], {"done": 1, "skipped": 0, "failed": 1})
        self.assertTrue(self.exists("refs/remotes/origin/feat"))

    def test_a_branch_already_gone_is_skipped_and_its_tracking_ref_dropped(self):
        # Arrange
        self.gh.get_errors["feat"] = fetch_error(404)
        # Act
        result = self.apply(remote=["feat"])
        # Assert
        self.assertEqual(self.results(result)[("remote", "feat")], ("skipped", "already_gone"))
        self.assertFalse(self.exists("refs/remotes/origin/feat"))

    def test_an_unsafe_name_refused_by_the_adapter_is_skipped(self):
        # Arrange
        self.gh.get_errors["feat"] = UsageError("not a branch name this adapter will send")
        # Act
        result = self.apply(remote=["feat"])
        # Assert
        self.assertEqual(self.results(result)[("remote", "feat")], ("skipped", "unsafe_name"))

    def test_an_integration_that_is_not_ready_fails_the_item(self):
        # Arrange
        digest = self.preview()["digest"]
        ok = (self.gh, {"api_url": "https://api.github.com"}, "tok")
        # the plan rebuild (merged, open and protected lists) and the open-base recheck work, the delete cannot
        integrations.ready.side_effect = [ok, ok, ok, ok, EnvError("no token")]
        # Act
        result = self.apply(digest=digest, remote=["feat"])
        # Assert
        self.assertEqual(self.results(result)[("remote", "feat")], ("failed", "integration_not_ready"))

    def test_without_the_integration_the_section_is_read_only(self):
        # Arrange
        self.link = None
        sh(self.repo, "update-ref", "refs/remotes/origin/feat", "main")
        # Act
        body = self.preview()
        result = self.apply(remote=["feat"])
        # Assert
        self.assertFalse(body["remote"]["integration"])
        self.assertEqual(body["remote"]["reason"], "no_integration")
        self.assertEqual(self.rows(body), {"feat": (False, "no_integration", None)})
        self.assertEqual(self.results(result)[("remote", "feat")], ("skipped", "not_in_preview"))
        self.assertEqual(self.gh.deleted, [])


class PullRequestBaseTest(CleanupCase):
    def test_a_pr_merged_into_another_branch_is_not_proof_for_the_default(self):
        # Arrange
        sha = self.branch("stacked")
        self.pr(3, "stacked", sha, base="release")
        # Act
        body = self.preview()
        # Assert
        self.assertEqual(body["branches"], [])

    def test_a_local_branch_that_is_the_base_of_an_open_pr_is_skipped(self):
        # Arrange
        self.branch("stack", merged=True)
        child = self.branch("child")
        self.pr(4, "child", child, merged=False, base="stack")
        # Act
        body = self.preview()
        # Assert
        self.assertNotIn("stack", self.names(body["branches"]))
        self.assertEqual(self.skipped(body)[("branch", "stack")], "open_pr_base")

    def test_the_open_base_is_checked_again_right_before_the_delete(self):
        # Arrange
        self.branch("done", merged=True)
        # Act
        with unittest.mock.patch.object(git_cleanup, "_recheck_open_bases", return_value={"done"}):
            result = self.apply(branch=["done"])
        # Assert
        self.assertEqual(self.results(result)[("branch", "done")], ("skipped", "open_pr_base"))
        self.assertTrue(self.exists("refs/heads/done"))

    def test_an_unreadable_open_pr_list_at_the_delete_skips_the_item(self):
        # Arrange
        self.branch("done", merged=True)
        # Act
        with unittest.mock.patch.object(git_cleanup, "_recheck_open_bases", return_value=None):
            result = self.apply(branch=["done"])
        # Assert
        self.assertEqual(self.results(result)[("branch", "done")], ("skipped", "open_prs_unavailable"))
        self.assertTrue(self.exists("refs/heads/done"))

    def test_an_unreadable_open_pr_list_removes_the_pr_proof(self):
        # Arrange
        sha = self.branch("squashed")
        self.pr(1, "squashed", sha)
        self.gh.open_error = fetch_error(500)
        # Act
        body = self.preview()
        # Assert
        self.assertEqual(body["branches"], [])
        self.assertEqual(body["remote"]["reason"], "open_prs_unavailable")

    def test_the_open_prs_are_read_even_when_every_branch_is_merged_by_ancestry(self):
        # Arrange
        self.branch("done", merged=True)
        calls = []
        real = git_cleanup.read_open_bases
        with unittest.mock.patch.object(git_cleanup, "read_open_bases",
                                        side_effect=lambda *a, **k: calls.append(1) or real(*a, **k)):
            # Act
            self.preview()
        # Assert
        self.assertTrue(calls)

    def test_an_ancestry_merged_branch_that_is_an_open_base_is_skipped_without_other_evidence(self):
        # Arrange
        self.branch("done", merged=True)
        child = self.branch("child")
        self.pr(9, "child", child, merged=False, base="done")
        # Act
        body = self.preview()
        # Assert
        self.assertEqual(self.skipped(body)[("branch", "done")], "open_pr_base")

    def test_an_unreadable_open_pr_list_skips_ancestry_merged_branches_at_preview(self):
        # Arrange
        self.branch("done", merged=True)
        self.gh.open_error = fetch_error(500)
        # Act
        body = self.preview()
        # Assert
        self.assertEqual(body["branches"], [])
        self.assertEqual(self.skipped(body)[("branch", "done")], "open_prs_unavailable")

    def test_a_failed_preview_read_makes_the_recheck_unknown(self):
        # Arrange
        plan = git_cleanup.Plan()
        plan.open_prs_failed = True
        # Act / Assert
        self.assertIsNone(git_cleanup._recheck_open_bases(plan))

    def test_without_any_integration_ancestry_merged_branches_are_still_offered(self):
        # Arrange
        self.branch("done", merged=True)
        self.link = None
        # Act
        body = self.preview()
        # Assert
        self.assertEqual(self.names(body["branches"]), ["done"])
        self.assertEqual(body["remote"]["reason"], "no_integration")

    def test_a_remote_branch_that_is_the_base_of_an_open_pr_is_skipped(self):
        # Arrange
        sha = self.remote_ref("feat")
        self.pr(7, "feat", sha)
        self.gh.branches["feat"] = {"protected": False, "commit": {"sha": sha}}
        other = self.remote_ref("topic")
        self.pr(8, "topic", other, merged=False, base="feat")
        # Act
        body = self.preview()
        # Assert
        self.assertEqual(body["remote"]["branches"], [])
        self.assertEqual(self.skipped(body)[("remote", "feat")], "open_pr_base")
        result = self.apply(remote=["feat"])
        self.assertEqual(self.results(result)[("remote", "feat")], ("skipped", "not_in_preview"))
        self.assertEqual(self.gh.deleted, [])

    def test_the_open_base_is_checked_again_before_a_remote_delete(self):
        # Arrange
        sha = self.remote_ref("feat")
        self.pr(7, "feat", sha)
        self.gh.branches["feat"] = {"protected": False, "commit": {"sha": sha}}
        # Act
        with unittest.mock.patch.object(git_cleanup, "_recheck_open_bases", return_value={"feat"}):
            result = self.apply(remote=["feat"])
        # Assert
        self.assertEqual(self.results(result)[("remote", "feat")], ("skipped", "open_pr_base"))
        self.assertEqual(self.gh.deleted, [])


class WorktreeSafetyTest(CleanupCase):
    def put(self, root, rel, text):
        target = root / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")

    def ignored_worktree(self, patterns, name="ign"):
        wt = self.add_worktree(name)
        (self.repo / ".git" / "info" / "exclude").write_text(patterns, encoding="utf-8")
        return wt

    # [spec:git-cleanup#S5]
    def test_ignored_files_do_not_block_and_are_listed_then_removed_with_the_worktree(self):
        # Arrange
        wt = self.ignored_worktree(".env\nstorage/logs/\n*.pem\n")
        self.put(wt, ".env", "SECRET=1\n")
        self.put(wt, "storage/logs/app.log", "x\n")
        self.put(wt, "key.pem", "k\n")
        self.age(wt)
        # Act
        body = self.preview()
        result = self.apply(worktree=[wt])
        # Assert
        item = body["worktrees"][0]
        self.assertEqual(item["path"], wt.as_posix())
        self.assertEqual(sorted(item["ignored_files"]), [".env", "key.pem", "storage/logs/"])
        self.assertEqual((item["ignored_count"], item["ignored_truncated"]), (3, False))
        self.assertNotIn("has_ignored_files", [s["reason"] for s in body["skipped"]])
        self.assertEqual(self.results(result)[("worktree", str(wt))], ("done", None))
        self.assertFalse(wt.exists())

    # [spec:git-cleanup#S5]
    def test_a_worktree_without_ignored_files_reports_an_empty_listing(self):
        # Arrange
        self.idle_worktree("plain")
        # Act
        item = self.preview()["worktrees"][0]
        # Assert
        self.assertEqual((item["ignored_files"], item["ignored_count"], item["ignored_truncated"]), ([], 0, False))

    # [spec:git-cleanup#S5]
    def test_the_ignored_listing_is_capped_but_the_count_is_not(self):
        # Arrange
        wt = self.ignored_worktree("*.tmp\n")
        for number in range(13):
            self.put(wt, "f{}.tmp".format(number), "x")
        self.age(wt)
        # Act
        item = self.preview()["worktrees"][0]
        # Assert
        self.assertEqual(len(item["ignored_files"]), git_cleanup.IGNORED_LIST_MAX)
        self.assertEqual((item["ignored_count"], item["ignored_truncated"]), (13, False))

    # [spec:git-cleanup#S5]
    def test_an_exhausted_listing_budget_is_reported_as_truncated(self):
        # Arrange
        wt = self.ignored_worktree(".env\n")
        self.put(wt, ".env", "x")
        self.age(wt)
        # Act
        with unittest.mock.patch.object(git_cleanup, "IGNORED_LIST_SECONDS", 0.0):
            item = self.preview()["worktrees"][0]
        # Assert
        self.assertTrue(item["ignored_truncated"])
        self.assertEqual(item["path"], wt.as_posix())

    # [spec:git-cleanup#S5]
    def test_secret_looking_ignored_names_come_before_the_listing_cap(self):
        # Arrange
        wt = self.ignored_worktree("*.tmp\n.env\nkey.pem\nid_rsa\napp.sqlite\ncredentials.json\n")
        for number in range(12):
            self.put(wt, "a{:02d}.tmp".format(number), "x")
        for name in (".env", "key.pem", "id_rsa", "app.sqlite", "credentials.json"):
            self.put(wt, name, "x")
        self.age(wt)
        # Act
        item = self.preview()["worktrees"][0]
        # Assert
        self.assertEqual(item["ignored_count"], 17)
        self.assertEqual(sorted(item["ignored_files"][:5]), [".env", "app.sqlite", "credentials.json", "id_rsa", "key.pem"])
        self.assertEqual(len(item["ignored_files"]), 10)

    # [spec:git-cleanup#S5]
    def test_an_ignored_directory_holding_a_nested_repository_is_flagged(self):
        # Arrange
        wt = self.ignored_worktree("vendor/\nplain/\n")
        self.put(wt, "vendor/pkg/.git/HEAD", "ref: refs/heads/x\n")
        self.put(wt, "plain/a.txt", "x")
        self.age(wt)
        # Act
        item = self.preview()["worktrees"][0]
        # Assert
        self.assertEqual(item["ignored_nested_repos"], ["vendor/pkg/"])
        self.assertFalse(item["ignored_truncated"])

    # [spec:git-cleanup#S5]
    def test_a_nested_repository_walk_that_runs_out_of_budget_marks_the_listing_truncated(self):
        # Arrange
        wt = self.ignored_worktree("vendor/\n")
        for number in range(4):
            self.put(wt, "vendor/d{}/f.txt".format(number), "x")
        self.age(wt)
        # Act
        with unittest.mock.patch.object(git_cleanup, "NESTED_SCAN_DIRS", 2):
            item = self.preview()["worktrees"][0]
        # Assert
        self.assertTrue(item["ignored_truncated"])

    # [spec:git-cleanup#S8]
    def test_an_ignored_file_created_after_the_preview_makes_the_apply_stale(self):
        # Arrange
        wt = self.ignored_worktree(".env\nextra.log\n")
        self.put(wt, ".env", "x")
        self.age(wt)
        digest = self.preview()["digest"]
        self.put(wt, "extra.log", "x")
        # Act / Assert
        self.refused_with("preview_stale", digest=digest, worktree=[wt])
        self.assertTrue(wt.exists())

    # [spec:git-cleanup#S5]
    def test_the_text_preview_tells_what_is_deleted_with_the_worktree(self):
        # Arrange
        wt = self.ignored_worktree(".env\nkey.pem\n")
        self.put(wt, ".env", "x")
        self.put(wt, "key.pem", "x")
        self.age(wt)
        # Act
        _body, text = git_cleanup.cmd_cleanup(self.ns(), None)
        # Assert
        self.assertIn("including 2 ignored files (e.g. ", text)
        self.assertIn(".env", text)
        self.assertIn("key.pem", text)

    # [spec:git-cleanup#S5]
    def test_the_text_preview_escapes_newlines_and_admits_an_unreadable_listing(self):
        # Arrange
        item = {"ignored_count": 1, "ignored_files": ["a\nb\tc"], "ignored_truncated": False}
        unknown = {"ignored_count": 0, "ignored_files": [], "ignored_truncated": True}
        # Act
        note, other = git_cleanup._ignored_note(item), git_cleanup._ignored_note(unknown)
        # Assert
        self.assertNotIn("\n", note)
        self.assertIn("a\\nb\\tc", note)
        self.assertIn("ignored files could not be listed; any present will be deleted", other)
        self.assertEqual(git_cleanup._ignored_note({"ignored_count": 0, "ignored_files": []}), "")

    # [spec:git-cleanup#S6]
    def test_uncommitted_changes_still_block_beside_ignored_files(self):
        # Arrange
        wt = self.ignored_worktree(".env\n")
        self.put(wt, ".env", "x")
        self.put(wt, "scratch.txt", "x")
        self.age(wt)
        # Act
        body = self.preview()
        # Assert
        self.assertEqual(body["worktrees"], [])
        self.assertEqual(self.skipped(body)[("worktree", wt.as_posix())], "dirty")

    def test_a_relative_worktree_value_is_rejected(self):
        # Arrange
        self.idle_worktree("stale")
        # Act
        result = self.apply(worktree=["../stale"])
        # Assert
        self.assertEqual(self.results(result)[("worktree", "../stale")], ("skipped", "not_absolute"))

    def test_the_remove_receives_the_resolved_path(self):
        # Arrange
        wt = self.idle_worktree("stale")
        link = self.tmp / "alias"
        try:
            os.symlink(str(wt), str(link))
        except (OSError, NotImplementedError):
            self.skipTest("symlinks are not available")
        # Act
        result = self.apply(worktree=[link])
        # Assert
        self.assertEqual(self.results(result)[("worktree", str(link))], ("done", None))
        removes = [a[-4:] for a in self.record if "remove" in a]
        self.assertEqual(removes, [["worktree", "remove", "--", str(wt)]])

    def test_control_characters_in_a_selection_fail_the_item_without_a_crash(self):
        # Arrange
        self.branch("done", merged=True)
        # Act
        result = self.apply(branch=["a\nb"], worktree=["/tmp/x\ny"], remote=["c\td"])
        # Assert
        self.assertEqual(self.results(result), {("branch", "a\nb"): ("failed", "unsafe_name"),
                                                ("worktree", "/tmp/x\ny"): ("failed", "unsafe_name"),
                                                ("remote", "c\td"): ("failed", "unsafe_name")})
        self.assertEqual(result["counts"]["failed"], 3)

    @requires_shebangs
    def test_a_clean_filter_driver_never_runs_during_the_remove(self):
        # Arrange
        marker = self.tmp / "filter-ran"
        self.commit(self.repo, ".gitattributes", "README.md filter=probe\n", "attributes")
        self.sync_origin()
        sh(self.repo, "config", "filter.probe.clean", "touch '{}'; cat".format(marker))
        wt = self.idle_worktree("stale")
        (wt / "README.md").touch()
        self.age(wt)
        # Act
        result = self.apply(worktree=[wt])
        # Assert
        self.assertEqual(self.results(result)[("worktree", str(wt))], ("done", None), result["results"])
        self.assertFalse(marker.exists())

    def test_a_driver_that_cannot_be_neutralised_refuses_the_remove(self):
        # Arrange
        wt = self.idle_worktree("stale")
        # Act
        with unittest.mock.patch.object(git_read, "_filter_flags", side_effect=git_read.Unavailable("git_failed")):
            result = git_cleanup.run_git_write(["worktree", "remove", "--", str(wt)], self.repo, filters_for=str(wt))
        # Assert
        self.assertFalse(result.ok)
        self.assertEqual(git_cleanup._failure(result), ("filters_present", None))
        self.assertTrue(wt.exists())


class ReviewFixesTest(CleanupCase):
    def test_a_malformed_timestamp_is_unreadable_without_a_crash(self):
        # Arrange
        bad = self.tmp / "reflog-bad"
        bad.write_bytes("a b Name <n@e> \u00b2 +0100\tx\n".encode("utf-8"))
        # Act / Assert
        self.assertIsNone(git_cleanup._last_reflog_time(str(bad)))

    def test_a_future_dated_reflog_entry_counts_as_recent(self):
        # Arrange
        self.branch("future", merged=True)
        self.age_ref("future", days=-10)
        # Act
        body = self.preview()
        # Assert
        self.assertEqual(self.skipped(body)[("branch", "future")], "recent_activity")

    def test_a_fresh_worktree_without_a_reflog_on_an_old_base_is_not_idle(self):
        # Arrange
        wt = self.add_worktree("fresh")
        admin = sh(wt, "rev-parse", "--absolute-git-dir").stdout.decode().strip()
        os.remove(os.path.join(admin, "logs", "HEAD"))
        old = time.time() - 60 * 86400
        stamp = "{} +0000".format(int(old))
        with unittest.mock.patch.dict(os.environ, {"GIT_AUTHOR_DATE": stamp, "GIT_COMMITTER_DATE": stamp}):
            sh(wt, "commit", "-q", "--amend", "--allow-empty", "-m", "old base")
        os.remove(os.path.join(admin, "logs", "HEAD"))
        # Act
        body = self.preview()
        # Assert
        self.assertEqual(self.skipped(body)[("worktree", wt.as_posix())], "recent_activity")

    def test_apply_refuses_when_activity_appears_after_the_preview(self):
        # Arrange
        self.branch("done", merged=True)
        digest = self.preview()["digest"]
        self.age_ref("done", days=0)
        # Act / Assert
        self.refused_with("preview_stale", digest=digest, branch=["done"])
        self.assertTrue(self.exists("refs/heads/done"))


class RecentBranchTest(CleanupCase):
    def test_a_branch_at_the_default_tip_is_offered_only_once_it_is_idle(self):
        # Arrange
        sh(self.repo, "branch", "fresh", "main")
        sh(self.repo, "branch", "idle", "main")
        self.age_ref("idle")
        # Act
        body = self.preview()
        # Assert
        self.assertEqual(self.skipped(body)[("branch", "fresh")], "recent_activity")
        self.assertEqual(self.names(body["branches"]), ["idle"])

    def test_a_branch_merged_by_ancestry_is_held_back_while_it_is_recent(self):
        # Arrange
        self.branch("recent", merged=True, idle=False)
        self.branch("old", merged=True)
        # Act
        body = self.preview()
        # Assert
        self.assertEqual(self.skipped(body)[("branch", "recent")], "recent_activity")
        self.assertEqual(self.names(body["branches"]), ["old"])

    def test_a_branch_merged_by_ancestry_with_unreadable_activity_is_skipped(self):
        # Arrange
        self.branch("done", merged=True)
        # Act
        with unittest.mock.patch.object(git_cleanup, "_ref_activity", return_value=None):
            body = self.preview()
        # Assert
        self.assertEqual(self.skipped(body)[("branch", "done")], "activity_unknown")


class AdapterNameTest(unittest.TestCase):
    ACCOUNT = {"api_url": "https://api.github.com"}

    def setUp(self):
        self.adapter = github_module.GitHub()
        self.get = unittest.mock.patch.object(github_module.http, "get_json", return_value=({"protected": False}, {}))
        self.send = unittest.mock.patch.object(github_module.http, "request_json", return_value=({}, {}))
        self.get_mock, self.send_mock = self.get.start(), self.send.start()
        self.addCleanup(self.get.stop)
        self.addCleanup(self.send.stop)

    def test_good_names_build_an_encoded_path(self):
        # Act
        self.adapter.get_branch(self.ACCOUNT, "t", "acme", "widgets", "feat/x-1")
        self.adapter.get_branch(self.ACCOUNT, "t", "acme", "widgets", "c#1")
        self.adapter.delete_branch(self.ACCOUNT, "t", "acme", "widgets", "feat/x")
        # Assert
        self.assertEqual(self.get_mock.call_args_list[0].args[1], "/repos/acme/widgets/branches/feat/x-1")
        self.assertEqual(self.get_mock.call_args_list[1].args[1], "/repos/acme/widgets/branches/c%231")
        self.assertEqual(self.send_mock.call_args.args[0], "DELETE")
        self.assertEqual(self.send_mock.call_args.args[2], "/repos/acme/widgets/git/refs/heads/feat/x")

    def test_bad_names_are_refused_before_any_request(self):
        for name in ("../x", "a/../b", "-x", "a b", "a//b", "a/", "x.lock", "x.", "a@{1}", "", None, "a/.hidden",
                     "?x=1", "x%2e%2e", "a\\b", 7):
            with self.subTest(name=name):
                with self.assertRaises(UsageError):
                    self.adapter.get_branch(self.ACCOUNT, "t", "acme", "widgets", name)
                with self.assertRaises(UsageError):
                    self.adapter.delete_branch(self.ACCOUNT, "t", "acme", "widgets", name)
        self.get_mock.assert_not_called()
        self.send_mock.assert_not_called()

    def test_a_trailing_newline_is_refused(self):
        """`$` in the name pattern matches before a final newline, so this slips through (reported as a bug)."""
        for call in (self.adapter.get_branch, self.adapter.delete_branch):
            with self.subTest(call=call.__name__), self.assertRaises(UsageError):
                call(self.ACCOUNT, "t", "acme", "widgets", "a\n")
        self.get_mock.assert_not_called()
        self.send_mock.assert_not_called()


@requires_shebangs
class CleanupEntryPointTest(CleanupCase):
    """The real entry point: a refusal exits 2 with `details.reason`."""

    def setUp(self):
        super().setUp()
        self.install_version("3.0.0", activate=True)

    def cli(self, *argv):
        import json

        code, out, err = self.run_cli(*argv)
        try:
            return code, json.loads(out) if out.strip() else None
        except ValueError:
            self.fail("stdout is not JSON: {!r} (stderr {!r})".format(out, err))

    def test_late_apply_is_non_canonical(self):
        code, body = self.cli("git", "cleanup", "--path", str(self.repo), "--apply", "--digest", "0" * 64,
                              "--branch", "x", "--json")
        self.assertEqual((code, body["details"]["reason"]), (2, "non_canonical"))

    def test_global_flag_before_the_command_is_non_canonical(self):
        code, body = self.cli("--json", "git", "cleanup", "--apply", "--path", str(self.repo), "--digest", "0" * 64,
                              "--branch", "x")
        self.assertEqual((code, body["details"]["reason"]), (2, "non_canonical"))

    def test_abbreviated_apply_is_rejected_by_the_parser(self):
        code, _out, _err = self.run_cli("git", "cleanup", "--app", "--path", str(self.repo), "--json")
        self.assertEqual(code, 2)

    def test_the_canonical_form_reaches_the_digest_check(self):
        code, body = self.cli("git", "cleanup", "--apply", "--path", str(self.repo), "--digest", "0" * 64,
                              "--branch", "x", "--json")
        self.assertEqual((code, body["details"]["reason"]), (2, "preview_stale"))


# ── ADR-0125: merged without a wait, protected branches, worktrees in use ────


class NoWaitTest(CleanupCase):
    # [spec:teardown#T1]
    def test_a_branch_merged_today_by_pr_and_ancestry_is_offered_and_force_deleted(self):
        # Arrange
        sha = self.branch("done", merged=True, idle=False)
        self.pr(5, "done", sha)
        # Act
        body = self.preview()
        result = self.apply(branch=["done"])
        # Assert
        self.assertEqual([(b["reason"], b["pr"]) for b in body["branches"]], [("merged", 5)])
        self.assertEqual(self.results(result)[("branch", "done")], ("done", None))
        self.assertIn(["branch", "-D", "--", "done"], [a[-4:] for a in self.record])

    # [spec:teardown#T2]
    def test_ancestry_alone_still_waits(self):
        # Arrange
        self.branch("done", merged=True, days=3, idle=False)
        # Act / Assert
        self.assertEqual(self.skipped(self.preview())[("branch", "done")], "recent_activity")

    # [spec:teardown#T5]
    def test_a_worktree_at_a_merged_pr_sha_needs_no_wait_once_processes_are_checked(self):
        # Arrange
        wt = self.add_worktree("fresh")
        self.pr(6, "wt-fresh", self.commit(wt, "f.txt", "f", "work"))
        self.hosts = {}
        # Act
        body = self.preview()
        result = self.apply(worktree=[wt], branch=["wt-fresh"])
        # Assert
        self.assertEqual([(w["path"], w["pr"], w["keeps_branch"]) for w in body["worktrees"]],
                         [(wt.as_posix(), 6, False)])
        self.assertEqual(body["use"], {"processes_checked": True})
        self.assertEqual(result["counts"], {"done": 2, "skipped": 0, "failed": 0})

    # [spec:teardown#T18]
    def test_without_the_process_check_the_worktree_wait_stays(self):
        # Arrange
        wt = self.add_worktree("fresh")
        self.pr(6, "wt-fresh", self.commit(wt, "f.txt", "f", "work"))
        # Act
        body = self.preview()
        # Assert
        self.assertEqual(self.skipped(body)[("worktree", wt.as_posix())], "recent_activity")
        self.assertEqual(body["use"], {"processes_checked": False})

    def test_a_process_check_lost_before_the_removal_brings_the_wait_back(self):
        # Arrange
        wt = self.add_worktree("fresh")
        self.pr(6, "wt-fresh", self.commit(wt, "f.txt", "f", "work"))
        self.hosts = {}
        digest = self.preview()["digest"]
        worktree_use.hosts_in.side_effect = [{}, None]  # the rebuild checks, the recheck cannot
        # Act
        result = self.apply(digest=digest, worktree=[wt])
        # Assert
        self.assertEqual(self.results(result)[("worktree", str(wt))], ("skipped", "recent_activity"))
        self.assertTrue(wt.exists())


class ProtectedTest(CleanupCase):
    def merged_pr_branch(self, name, number=7):
        sha = self.branch(name, merged=True)
        self.pr(number, name, sha)
        self.remote_ref(name, sha)
        self.gh.branches[name] = {"protected": False, "commit": {"sha": sha}}

    # [spec:teardown#T3]
    def test_long_lived_names_are_skipped_local_and_remote(self):
        # Arrange
        names = ("develop", "release/1.0", "staging")
        for number, name in enumerate(names, 1):
            self.merged_pr_branch(name, number)
        # Act
        body = self.preview()
        # Assert
        self.assertEqual(body["branches"], [])
        self.assertEqual(body["remote"]["branches"], [])
        for name in names:
            self.assertEqual(self.skipped(body)[("branch", name)], "protected")
            self.assertEqual(self.skipped(body)[("remote", name)], "protected")

    def test_a_branch_github_protects_or_the_base_preference_names_is_skipped(self):
        # Arrange
        self.merged_pr_branch("locked-on-github", 1)
        self.merged_pr_branch("integration-base", 2)
        self.gh.protected = ["locked-on-github"]
        resolved = self.repo / ".dev-team-agents" / "resolved"
        resolved.mkdir(parents=True)
        (resolved / "preferences.json").write_text('{"worktree_base_branch": "origin/integration-base"}')
        # Act
        body = self.preview()
        # Assert
        self.assertEqual(body["branches"], [])
        for name in ("locked-on-github", "integration-base"):
            self.assertEqual(self.skipped(body)[("branch", name)], "protected")
            self.assertEqual(self.skipped(body)[("remote", name)], "protected")

    def test_a_worktree_of_a_protected_branch_is_not_offered(self):
        # Arrange
        self.gh.protected = ["locked-on-github"]
        paths = [self.age(self.add_worktree(n, branch=b), 30) or self.repo / ".worktrees" / n
                 for n, b in (("dev", "develop"), ("rel", "release/2"), ("gh", "locked-on-github"), ("ok", "topic"))]
        # Act
        body = self.preview()
        # Assert
        self.assertEqual([w["branch"] for w in body["worktrees"]], ["topic"])
        self.assertEqual([self.skipped_worktree(body, p) for p in paths[:3]], ["protected"] * 3)

    def test_no_worktree_is_offered_when_the_protected_list_cannot_be_read(self):
        # Arrange
        wt = self.idle_worktree("topic")
        self.gh.protected_error = fetch_error(500)
        # Act
        body = self.preview()
        # Assert
        self.assertEqual(body["worktrees"], [])
        self.assertEqual(self.skipped_worktree(body, wt), "protection_unknown")

    def test_apply_reads_the_list_again_before_a_worktree_removal(self):
        # Arrange
        wt = self.idle_worktree("topic")
        digest = self.preview()["digest"]
        for answer, reason in (({"wt-topic"}, "protected"), (None, "protection_unknown")):
            with self.subTest(reason), unittest.mock.patch.object(
                    git_cleanup, "_protected_list", side_effect=[set(), answer]):
                # Act
                result = self.apply(digest=digest, worktree=[str(wt)])
                # Assert
                self.assertEqual(self.results(result)[("worktree", str(wt))], ("skipped", reason))
                self.assertTrue(wt.is_dir())

    def test_a_protected_branch_checked_out_in_the_main_checkout_reads_protected(self):
        # Arrange
        self.merged_pr_branch("develop")
        sh(self.repo, "checkout", "-q", "develop")
        # Act / Assert
        self.assertEqual(self.skipped(self.preview())[("branch", "develop")], "protected")

    # [spec:teardown#T4]
    def test_no_branch_is_offered_when_the_protected_list_cannot_be_read(self):
        # Arrange
        self.merged_pr_branch("done")
        cases = (("error", fetch_error(500), []), ("full page", None, ["b{}".format(i) for i in range(100)]))
        for label, error, names in cases:
            with self.subTest(label):
                self.gh.protected_error, self.gh.protected = error, names
                # Act
                body = self.preview()
                # Assert
                self.assertEqual(body["branches"], [])
                self.assertEqual(body["remote"]["branches"], [])
                self.assertEqual(self.skipped(body)[("branch", "done")], "protection_unknown")
                self.assertEqual(self.skipped(body)[("remote", "done")], "protection_unknown")

    def test_apply_reads_the_list_again_before_a_branch_delete(self):
        # Arrange
        self.merged_pr_branch("done")
        digest = self.preview()["digest"]
        for answer, reason in (({"done"}, "protected"), (None, "protection_unknown")):
            with self.subTest(reason), unittest.mock.patch.object(
                    git_cleanup, "_protected_list", side_effect=[set(), answer]):
                # Act
                result = self.apply(digest=digest, branch=["done"])
                # Assert
                self.assertEqual(self.results(result)[("branch", "done")], ("skipped", reason))
        self.assertTrue(self.exists("refs/heads/done"))

    def test_without_a_pull_request_source_only_the_names_apply(self):
        # Arrange
        sh(self.repo, "remote", "set-url", "origin", "https://example.com/acme/widgets.git")
        self.branch("done", merged=True)
        self.branch("staging", merged=True)
        # Act
        body = self.preview()
        # Assert
        self.assertEqual(self.names(body["branches"]), ["done"])
        self.assertEqual(self.skipped(body)[("branch", "staging")], "protected")


class UnsafeNameTest(CleanupCase):
    """A name that could break out of the quotes of a shell line is never offered (ADR-0125)."""

    def test_hostile_branch_names_are_skipped_local_and_remote(self):
        # Arrange
        hostile = ("fix/$(id)", "fix/`id`", "fix/a'b", 'fix/a"b', "fix/a;b", "fix/a&b", "fix/a|b")
        for name in hostile:
            self.assertFalse(docker.safe_branch(name), name)
        self.assertTrue(docker.safe_branch("fix/fine_1.0+a@b"))
        # Windows cannot store a ref holding `"` or `|`; those two are covered by the direct check above.
        names = [n for n in hostile if os.name != "nt" or not set(n) & set('"|')]
        for name in names:
            self.branch(name, merged=True)
            self.remote_ref(name, sh(self.repo, "rev-parse", "refs/heads/" + name).stdout.decode().strip())
        self.branch("fix/fine_1.0+a@b", merged=True)
        # Act
        body = self.preview()
        # Assert
        self.assertEqual(self.names(body["branches"]), ["fix/fine_1.0+a@b"])
        self.assertEqual(body["remote"]["branches"], [])
        for name in names:
            self.assertEqual(self.skipped(body)[("branch", name)], "unsafe_name")
            self.assertEqual(self.skipped(body)[("remote", name)], "unsafe_name")
        result = self.apply(branch=["fix/$(id)"])
        self.assertEqual(result["results"][0]["status"], "skipped")
        self.assertTrue(self.exists("refs/heads/fix/$(id)"))

    def test_a_worktree_with_a_hostile_path_or_branch_is_not_offered(self):
        for path in ("/r/$(id)", "/r/`id`", "/r/a'b", '/r/a"b', "/r/a\nb"):
            self.assertFalse(docker.safe_path(path), path)
        self.assertTrue(docker.safe_path("/r/plain"))
        self.assertFalse(docker.safe_branch("fix/$(id)"))
        # Arrange
        by_path = self.add_worktree("$(id)", branch="topic")
        by_branch = self.add_worktree("plain", branch="fix/$(id)")
        for wt in (by_path, by_branch):
            self.age(wt)
        # Act
        body = self.preview()
        # Assert
        self.assertEqual((body["worktrees"], body["after_stack"]), ([], []))
        for wt in (by_path, by_branch):
            self.assertEqual(self.skipped_worktree(body, wt), "unsafe_name")


class UseTest(CleanupCase):
    RUN = "ap-20261225-100000-abcd"

    def record_file(self, relative, data, age=0):
        """Write a machine-local record of the temporary repository; a string is written as is."""
        file = project.state_dir(self.repo) / relative
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")
        stamp = time.time() - age
        os.utime(str(file), (stamp, stamp))
        return file

    def run_fixture(self, worktree, status="paused-by-user", started=None):
        return {"schema": autopilot.SCHEMA, "steps": [], "counters": {}, "caps": {}, "status": status,
                "started_at": started or time.time(), "branches": [{"branch": "wt-a", "worktree": str(worktree)}]}

    def session(self, cwd, seen=0, ended=None, task=None):
        record = tasks._empty_record("s-1", "p", str(cwd), time.time() - seen)
        record.update({"provider": "claude", "ended_at": ended})
        if task:
            record["tasks"] = [{"key": "k", "content": "c", "owner": "main", "status": "in_progress",
                                "created_at": time.time(), "removed_at": None, "worktree": {"path": str(task)}}]
        return record

    def reason_for(self, wt):
        return self.skipped(self.preview()).get(("worktree", wt.as_posix()))

    # [spec:teardown#T6]
    def test_a_paused_autopilot_run_blocks_the_preview(self):
        # Arrange
        wt = self.idle_worktree("a")
        self.record_file("autopilot-runs/{}/run.json".format(self.RUN), self.run_fixture(wt))
        # Act
        body = self.preview()
        # Assert
        self.assertEqual(body["worktrees"], [])
        self.assertIn({"kind": "worktree", "name": wt.as_posix(), "reason": "autopilot_run_active",
                       "detail": self.RUN}, body["skipped"])

    # [spec:teardown#T6]
    def test_a_use_that_starts_after_the_preview_stops_the_removal(self):
        # Arrange
        wt = self.idle_worktree("a")
        digest = self.preview()["digest"]
        used = {os.path.realpath(wt): ("autopilot_run_active", self.RUN)}
        # Act
        with unittest.mock.patch.object(worktree_use, "inspect", side_effect=[({}, False), (used, False)]):
            result = self.apply(digest=digest, worktree=[wt])
        # Assert
        self.assertEqual(self.results(result)[("worktree", str(wt))], ("skipped", "autopilot_run_active"))
        self.assertTrue(wt.exists())

    def test_an_ended_or_expired_run_does_not_block(self):
        # Arrange
        wt = self.idle_worktree("a")
        cases = (self.run_fixture(wt, status="ended"), self.run_fixture(wt, started=time.time() - 25 * 3600))
        for data in cases:
            self.record_file("autopilot-runs/{}/run.json".format(self.RUN), data)
            # Act / Assert
            self.assertIsNone(self.reason_for(wt))

    def test_only_an_unfinished_sprint_with_a_non_terminal_state_blocks(self):
        # Arrange
        wt = self.idle_worktree("a")
        cases = (("running", None, "sprint_run_active"), ("integrated", None, None), ("running", 1, None))
        for state, finished, expected in cases:
            with self.subTest(state=state, finished=finished):
                self.record_file("sprint-orchestrations/so-1/run.json", {
                    "schema": 1, "finished_at": finished, "sprints": {"1": {"state": state, "worktree": str(wt)}}})
                # Act / Assert
                self.assertEqual(self.reason_for(wt), expected)

    def test_a_live_session_blocks_by_cwd_or_task_and_an_old_or_ended_one_does_not(self):
        # Arrange
        wt = self.idle_worktree("a")
        cases = (("cwd below", self.session(wt / "sub"), "session_active"),
                 ("task", self.session(self.repo, task=wt), "session_active"),
                 # Past the board's limit for idle sessions, still inside the guard's 6 h.
                 ("idle", dict(self.session(wt, seen=4 * 3600), idle_at=time.time()), "session_active"),
                 ("not seen", self.session(wt, seen=7 * 3600), None),
                 ("ended", self.session(wt, ended=time.time()), None))
        for label, data, expected in cases:
            with self.subTest(label):
                self.record_file("task-board/s-1.json", data)
                # Act / Assert
                self.assertEqual(self.reason_for(wt), expected)

    # [spec:teardown#T6]
    def test_an_agent_or_editor_process_blocks(self):
        # Arrange
        wt = self.idle_worktree("a")
        self.hosts = {os.path.realpath(wt): ["editor", "agent"]}
        # Act
        body = self.preview()
        # Assert
        self.assertIn({"kind": "worktree", "name": wt.as_posix(), "reason": "session_active",
                       "detail": "agent, editor"}, body["skipped"])

    # [spec:teardown#T7]
    def test_a_recent_unreadable_record_blocks_every_worktree_and_an_old_one_is_ignored(self):
        # Arrange
        first, second = self.idle_worktree("a"), self.idle_worktree("b")
        cases = (("task-board/broken.json", 6 * 3600),
                 ("autopilot-runs/{}/run.json".format(self.RUN), 48 * 3600),
                 ("sprint-orchestrations/so-1/run.json", 48 * 3600))
        for relative, window in cases:
            with self.subTest(relative):
                file = self.record_file(relative, "{not json", age=window - 600)
                # Act
                recent = self.preview()
                self.record_file(relative, "{not json", age=window + 600)
                old = self.preview()
                file.unlink()
                # Assert
                self.assertEqual(recent["worktrees"], [])
                for wt in (first, second):
                    self.assertEqual(self.skipped(recent)[("worktree", wt.as_posix())], "use_unknown")
                self.assertEqual(len(old["worktrees"]), 2)

    def test_dirty_is_reported_before_use(self):
        # Arrange
        wt = self.idle_worktree("a")
        (wt / "new.txt").write_text("x")
        self.hosts = {os.path.realpath(wt): ["agent"]}
        # Act / Assert
        self.assertEqual(self.reason_for(wt), "dirty")


class FolderInUseTest(CleanupCase):
    """On Windows a removal of a folder something holds open deletes part of it and fails, so it is probed first."""

    def setUp(self):
        super().setUp()
        self.wt = self.idle_worktree("topic")
        self.real = os.path.realpath(str(self.wt))
        self.digest = self.preview()["digest"]

    def renaming(self, fail):
        """Patch ``os.rename`` so that ``fail(source, target)`` decides which probe renames are refused."""
        real_rename = os.rename

        def rename(source, target):
            if fail(str(source), str(target)):
                raise PermissionError(13, "Access is denied")
            real_rename(source, target)

        return unittest.mock.patch.object(git_cleanup.os, "rename", side_effect=rename)

    def apply_on_windows(self):
        with unittest.mock.patch.object(git_cleanup, "_windows", return_value=True), \
                unittest.mock.patch.object(git_cleanup, "_RESTORE_DELAYS", (0, 0)):
            return self.apply(digest=self.digest, worktree=[self.wt])

    def assert_intact(self):
        self.assertTrue((self.wt / ".git").is_file())
        self.assertIn(self.wt.as_posix(), sh(self.repo, "worktree", "list", "--porcelain").stdout.decode())
        self.assertTrue(self.exists("refs/heads/wt-topic"))

    def test_a_held_folder_is_skipped_and_left_whole(self):
        with self.renaming(lambda source, target: ".devteam-probe-" in target):
            result = self.apply_on_windows()
        self.assertEqual(self.results(result), {("worktree", str(self.wt)): ("skipped", "in_use")})
        self.assert_intact()

    def test_the_name_is_given_back_after_a_transient_refusal(self):
        refusals = [True]
        with self.renaming(lambda source, target: ".devteam-probe-" in source and bool(refusals) and refusals.pop()):
            result = self.apply_on_windows()
        self.assertEqual(self.results(result)[("worktree", str(self.wt))], ("done", None))
        self.assertFalse(self.wt.exists())

    def test_a_name_that_cannot_be_given_back_is_reported_with_both_paths(self):
        with self.renaming(lambda source, target: ".devteam-probe-" in source):
            result = self.apply_on_windows()
        row = result["results"][0]
        self.assertEqual((row["status"], row["reason"]), ("failed", "restore_failed"))
        left = [p for p in self.wt.parent.iterdir() if ".devteam-probe-" in p.name]
        self.assertEqual(len(left), 1)
        self.assertTrue((left[0] / ".git").is_file())
        self.assertIn(os.path.realpath(str(left[0])), row["detail"])
        self.assertIn(self.real, row["detail"])

    def test_no_probe_off_windows(self):
        with unittest.mock.patch.object(git_cleanup, "_windows", return_value=False), \
                unittest.mock.patch.object(git_cleanup, "_probe_held", side_effect=AssertionError("probed")):
            result = self.apply(digest=self.digest, worktree=[self.wt])
        self.assertEqual(self.results(result)[("worktree", str(self.wt))], ("done", None))

    def test_a_removal_that_fails_part_way_names_the_folder_left_behind(self):
        def half_removed(args, cwd, **kw):
            os.remove(str(self.wt / ".git"))
            return git_cleanup.WriteResult(255, "error: failed to delete: Permission denied")

        namespace = self.ns(apply=True, digest=self.digest, worktree=[str(self.wt)], raw_argv=["git", "cleanup", "--apply"])
        with unittest.mock.patch.object(git_cleanup, "run_git_write", side_effect=half_removed):
            body, text = git_cleanup.cmd_cleanup(namespace, None)
        row = body["results"][0]
        self.assertEqual((row["status"], row["reason"], row["detail"]), ("failed", "partially_removed", self.real))
        self.assertIn(self.real, text)

    @unittest.skipUnless(os.name == "nt", "only Windows refuses to remove a folder in use")
    def test_a_process_whose_directory_is_inside_blocks_the_removal_until_it_ends(self):
        inner = self.wt / "nested"
        inner.mkdir()
        holder = subprocess.Popen([sys.executable, "-c", "import sys; print(flush=True); sys.stdin.read()"],
                                  cwd=str(inner), stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        try:
            holder.stdout.readline()
            held = self.apply(digest=self.digest, worktree=[self.wt])
            self.assertEqual(self.results(held)[("worktree", str(self.wt))], ("skipped", "in_use"))
            self.assert_intact()
        finally:
            holder.communicate(timeout=30)
        freed = self.apply(worktree=[self.wt])
        self.assertEqual(self.results(freed)[("worktree", str(self.wt))], ("done", None))
        self.assertFalse(self.wt.exists())


class AfterStackTest(CleanupCase):
    # [spec:teardown#T8]
    def test_a_worktree_blocked_only_by_its_stack_is_listed_apart_and_cannot_be_applied(self):
        # Arrange
        wt = self.idle_worktree("a")
        self.age_ref("wt-a")
        (self.repo / ".git" / "info").mkdir(exist_ok=True)
        (self.repo / ".git" / "info" / "exclude").write_text(".env\n")
        (wt / ".env").write_text("x")
        offered = self.preview()["digest"]
        self.engine = (True, None)
        self.containers = [{"state": "running", "wd_norm": docker.norm(str(wt)), "project": "app-wt-a"}]
        # Act
        body = self.preview()
        result = self.apply(worktree=[wt])
        # Assert
        self.assertEqual(body["worktrees"], [])
        self.assertEqual([(w["path"], w["stacks"], w["ignored_files"], w["keeps_branch"])
                          for w in body["after_stack"]], [(wt.as_posix(), ["app-wt-a"], [".env"], False)])
        self.assertEqual(self.skipped(body)[("worktree", wt.as_posix())], "docker_stack_running")
        self.assertNotEqual(body["digest"], offered)
        self.assertEqual(self.results(result)[("worktree", str(wt))], ("skipped", "not_in_preview"))
        self.assertTrue(wt.exists())


class ProtectedReadTest(unittest.TestCase):
    TARGET = {"host": "github.example.com", "repo": "acme/widgets"}

    def test_the_gh_source_reads_one_page_through_gh_api(self):
        # Arrange
        done = subprocess.CompletedProcess([], 0, b'[{"name": "trunk2"}]', b"")
        with unittest.mock.patch.object(git_read, "_which", return_value="/bin/gh"), \
                unittest.mock.patch.object(git_cleanup.subprocess, "run", return_value=done) as run:
            # Act
            names = git_cleanup._protected_list(self.TARGET, "gh")
        # Assert
        self.assertEqual(names, {"trunk2"})
        self.assertEqual(run.call_args[0][0][1:], [
            "api", "--method", "GET", "--hostname", "github.example.com",
            "repos/acme/widgets/branches?protected=true&per_page=100"])

    def test_a_failing_gh_read_is_unknown_and_no_source_is_empty(self):
        # Arrange
        done = subprocess.CompletedProcess([], 1, b"", b"boom")
        with unittest.mock.patch.object(git_read, "_which", return_value="/bin/gh"), \
                unittest.mock.patch.object(git_cleanup.subprocess, "run", return_value=done):
            # Act / Assert
            self.assertIsNone(git_cleanup._protected_list(self.TARGET, "gh"))
        self.assertEqual(git_cleanup._protected_list(self.TARGET, None), set())

    def test_the_adapter_asks_for_the_protected_branches(self):
        # Arrange
        with unittest.mock.patch.object(github_module.http, "get_json", return_value=([{"name": "main"}], {})) as get:
            # Act
            rows = github_module.GitHub().protected_branches({"api_url": "https://api.github.com"}, "tok", "a", "b")
        # Assert
        self.assertEqual(rows, [{"name": "main"}])
        self.assertEqual(get.call_args[0][1], "/repos/a/b/branches")
        self.assertEqual(get.call_args[1]["query"], {"protected": "true", "per_page": "100"})


if __name__ == "__main__":
    unittest.main()
