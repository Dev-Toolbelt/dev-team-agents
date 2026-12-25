"""`scripts/tree-state.sh`: one tree hash of the working tree content, with the real index untouched."""

from __future__ import annotations

import os
import re
import shutil
import signal
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

import autopilot_hooks_support as support
from autopilot_hooks_support import _shapes, _shell
from devteam_support import BASH, REPO_ROOT, requires_git_bash, rmtree

SCRIPT = REPO_ROOT / "scripts" / "tree-state.sh"
COMPARE = ("diff-tree", "-r", "--no-renames", "--ignore-submodules=none", "--name-only")
HASH = re.compile(r"^([0-9a-f]{40}|[0-9a-f]{64})\n$")


@requires_git_bash()
class TreeStateTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(rmtree, self.tmp, True)
        self.root = self.tmp / "repo"
        self.root.mkdir()
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        self.env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_SYSTEM=os.devnull,
                        XDG_CONFIG_HOME=str(self.tmp / "xdg"), GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@e",
                        GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@e")
        self.git("init", "-q")
        self.write("a.txt", "one\n")
        self.write("sub/b.txt", "two\n")
        self.write(".gitignore", "*.log\n")
        self.commit()

    def git(self, *args, cwd=None):
        return subprocess.run(["git", *args], cwd=str(cwd or self.root), env=self.env, check=True,
                              capture_output=True, text=True).stdout.strip()

    def write(self, name, text):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def commit(self):
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "c")

    def run_script(self, cwd=None, env=None):
        result = subprocess.run([BASH, SCRIPT.as_posix()], cwd=str(cwd or self.root), env=dict(self.env, **(env or {})),
                                capture_output=True, text=True, timeout=60)
        self.assertEqual((result.returncode, result.stderr), (0, ""))
        self.assertEqual(result.stdout.count("\n"), 1, result.stdout)
        return result.stdout

    def state(self, **kwargs):
        out = self.run_script(**kwargs)
        self.assertRegex(out, HASH)
        return out.strip()

    def changed(self, old, new, cwd=None):
        return self.git(*COMPARE, old, new, cwd=cwd).splitlines()

    def assert_not_stored(self, *names, cwd=None):
        for name in names:
            oid = self.git("hash-object", name, cwd=cwd)
            found = subprocess.run(["git", "cat-file", "-e", oid], cwd=str(cwd or self.root), env=self.env,
                                   capture_output=True)
            self.assertNotEqual(found.returncode, 0, name)

    def test_clean_tree_is_the_head_tree_from_any_directory(self):
        head = self.git("rev-parse", "HEAD^{tree}")
        self.assertEqual(self.state(), head)
        self.assertEqual(self.state(cwd=self.root / "sub"), head)

    def test_same_hash_before_and_after_committing(self):
        self.write("a.txt", "changed\n")
        self.write("new dir/new file.txt", "new\n")
        before = self.state()
        self.commit()
        self.assertEqual(self.state(), before)

    def test_tracked_untracked_and_deleted_changes_are_listed(self):
        first = self.state()
        self.write("a.txt", "uno\n")  # same size, written right after the commit
        second = self.state()
        self.assertEqual(self.changed(first, second), ["a.txt"])
        self.write("sub/new.txt", "x\n")
        third = self.state(cwd=self.root / "sub")
        self.assertEqual(self.changed(second, third), ["sub/new.txt"])
        self.write("sub/new.txt", "y\n")
        fourth = self.state()
        self.assertEqual(self.changed(third, fourth), ["sub/new.txt"])
        (self.root / "sub" / "b.txt").unlink()
        self.assertEqual(self.changed(fourth, self.state()), ["sub/b.txt"])

    def test_ignored_files_do_not_count_but_tracked_ignored_ones_do(self):
        first = self.state()
        self.write("noise.log", "x\n")
        self.assertEqual(self.state(), first)
        self.write("kept.log", "x\n")
        self.git("add", "-f", "kept.log")
        second = self.state()
        self.write("kept.log", "changed\n")
        self.assertEqual(self.changed(second, self.state()), ["kept.log"])

    def test_assume_unchanged_does_not_hide_an_edit(self):
        first = self.state()
        self.git("update-index", "--assume-unchanged", "a.txt")
        self.write("a.txt", "hidden edit\n")
        self.assertEqual(self.changed(first, self.state()), ["a.txt"])
        self.assertTrue(self.git("ls-files", "-v", "a.txt").startswith("h "))

    def test_index_head_and_worktree_untouched_and_temp_files_cleaned(self):
        self.write("a.txt", "staged\n")
        self.git("add", "a.txt")
        self.write("a.txt", "unstaged\n")
        self.write("untracked.txt", "u\n")
        index = self.root / ".git" / "index"
        refs = (self.git("rev-parse", "HEAD"), self.git("status", "--porcelain"))  # status may rewrite the index
        before = (index.read_bytes(), index.stat().st_mtime_ns)
        tmp = self.tmp / "tmpdir"
        tmp.mkdir()
        entries = sorted(os.listdir(str(self.root / ".git")))
        self.state(env={"TMPDIR": str(tmp)})
        self.assertEqual((index.read_bytes(), index.stat().st_mtime_ns), before)
        self.assertEqual(sorted(os.listdir(str(self.root / ".git"))), entries)
        self.assertEqual(os.listdir(str(tmp)), [])
        self.assertEqual((self.git("rev-parse", "HEAD"), self.git("status", "--porcelain")), refs)

    def test_non_latin_repo_path_under_the_c_locale(self):
        parent = self.tmp / "\u65e5\u672c"
        parent.mkdir()
        moved = parent / "repo"
        self.root.rename(moved)
        self.root = moved
        self.write("a.txt", "changed\n")

        def outside():
            return sorted(p.relative_to(self.tmp).as_posix() for p in self.tmp.rglob("*") if self.root not in p.parents)

        before = outside()
        tree = self.state(env={"LC_ALL": "C"})
        self.assertEqual(outside(), before)
        self.assertEqual(self.git("cat-file", "-t", tree), "tree")

    def test_linked_worktree(self):
        linked = self.tmp / "linked"
        self.git("worktree", "add", "-q", "-b", "other", str(linked))
        first = self.state(cwd=linked / "sub")
        self.assertEqual(first, self.state())
        (linked / "a.txt").write_text("linked\n", encoding="utf-8")
        self.assertEqual(self.changed(first, self.state(cwd=linked)), ["a.txt"])
        self.assertEqual(self.state(), first)
        (linked / "secret.txt").write_text("only in the linked worktree\n", encoding="utf-8")
        self.assertEqual(self.changed(first, self.state(cwd=linked)), ["a.txt", "secret.txt"])
        self.assert_not_stored("secret.txt", cwd=linked)

    def test_no_blob_stays_and_the_trees_survive_fsck_and_gc(self):
        first = self.state()
        secret = self.write("deep/er/secret.env", "TOKEN=not-for-the-object-store\n")
        second = self.state()
        self.assert_not_stored("deep/er/secret.env")
        secret.unlink()
        self.assertEqual(self.state(), first)
        self.git("fsck")
        self.git("gc", "-q")
        self.assertEqual(self.changed(first, second), ["deep/er/secret.env"])
        self.write("deep/er/secret.env", "TOKEN=not-for-the-object-store\n")
        self.commit()
        self.assertEqual(self.state(), second)
        self.git("fsck")

    @unittest.skipIf(os.name == "nt", "POSIX permissions")
    def test_tree_objects_follow_core_shared_repository(self):
        self.git("config", "core.sharedRepository", "group")
        self.write("shared/new.txt", "shared\n")
        self.addCleanup(os.umask, os.umask(0o077))
        tree = self.state()
        for oid in (tree, self.git("rev-parse", tree + ":shared")):
            path = self.root / ".git" / "objects" / oid[:2] / oid[2:]
            self.assertEqual(path.stat().st_mode & 0o040, 0o040, oid)

    def files_under(self, name):
        return sorted(p for p in (self.root / ".git" / name).rglob("*") if p.is_file())

    def test_split_index(self):
        self.git("config", "core.splitIndex", "true")
        self.git("update-index", "--split-index")
        self.write("a.txt", "split\n")
        for number in range(8):  # past splitIndex.maxPercentChange, where git writes a new shared index
            self.write("untracked {}.txt".format(number), "{}\n".format(number))
        git_dir = self.root / ".git"
        shared = sorted(git_dir.glob("sharedindex.*"))
        self.assertTrue(shared)
        before = (git_dir / "index").read_bytes()
        state = self.state()
        self.assertEqual(sorted(git_dir.glob("sharedindex.*")), shared)
        self.assertEqual((git_dir / "index").read_bytes(), before)
        self.commit()
        self.assertEqual(self.state(), state)

    def test_config_declared_hooks_are_disabled_without_a_writable_tmpdir(self):
        seen = self.tmp / "seen"
        self.git("config", "hook.my hook.event", "post-index-change")
        self.git("config", "hook.my hook.command", "true")
        self.git("config", "filter.probe.clean",
                 '{{ git config --get "hook.my hook.enabled" || echo unset; }} > "{}"; cat'.format(seen.as_posix()))
        self.write(".gitattributes", "*.dat filter=probe\n")
        self.write("x.dat", "x\n")
        self.state(env={"TMPDIR": str(self.tmp / "missing")})
        self.assertEqual(seen.read_text(encoding="utf-8").strip(), "false")
        self.git("config", "hook.a=b.event", "post-index-change")
        self.assertEqual(self.run_script(), "unavailable\n")

    def test_hooks_declared_in_config_do_not_run(self):
        version = tuple(int(n) for n in re.findall(r"\d+", self.git("--version"))[:2])
        if version < (2, 54):
            self.skipTest("config-declared hooks need git 2.54, this is {}.{}".format(*version))
        marker = self.tmp / "ran"
        self.git("config", "hook.my hook.event", "post-index-change")
        self.git("config", "hook.my hook.command", 'echo ran >> "{}"'.format(marker.as_posix()))
        self.write("a.txt", "x\n")
        self.state()
        self.assertFalse(marker.exists())
        self.git("add", "a.txt")  # the control: the hook does run for an ordinary index write
        self.assertTrue(marker.exists())

    @unittest.skipUnless(shutil.which("git-lfs"), "git-lfs is not installed")
    def test_lfs_leaves_no_copy_and_keeps_the_hash(self):
        for key, value in (("clean", "git-lfs clean -- %f"), ("smudge", "git-lfs smudge -- %f"),
                           ("process", "git-lfs filter-process"), ("required", "true")):
            self.git("config", "filter.lfs." + key, value)
        self.write(".gitattributes", "*.bin filter=lfs -text\n")
        self.write("tracked.bin", "first\n")
        self.commit()
        self.write("tracked.bin", "uncommitted secret\n")
        self.write("new.bin", "untracked secret\n")
        stored, config = self.files_under("lfs"), (self.root / ".git" / "config").read_bytes()
        state = self.state()
        self.assertEqual(self.files_under("lfs"), stored)
        self.assertEqual((self.root / ".git" / "config").read_bytes(), config)
        self.commit()
        self.assertEqual(self.state(), state)
        self.assertTrue(self.git("cat-file", "blob", "HEAD:new.bin").startswith("version https://git-lfs"))

    def test_rename_lists_both_paths(self):
        self.git("config", "diff.renames", "true")
        first = self.state()
        (self.root / "a.txt").rename(self.root / "renamed.txt")
        self.assertEqual(self.changed(first, self.state()), ["a.txt", "renamed.txt"])

    @unittest.skipIf(os.name == "nt", "no executable bit on Windows")
    def test_mode_only_change(self):
        first = self.state()
        (self.root / "a.txt").chmod(0o755)
        self.assertEqual(self.changed(first, self.state()), ["a.txt"])

    def test_nested_repository_and_submodule_count_by_their_head(self):
        inner = self.root / "inner"
        inner.mkdir()
        self.git("init", "-q", cwd=inner)
        (inner / "f").write_text("1\n", encoding="utf-8")
        self.git("add", "f", cwd=inner)
        self.git("commit", "-q", "-m", "c", cwd=inner)
        self.git("config", "diff.ignoreSubmodules", "all")
        for stage in ("nested", "submodule"):
            with self.subTest(stage):
                first = self.state()
                (inner / "f").write_text(stage + " edit\n", encoding="utf-8")
                self.assertEqual(self.state(), first)
                self.git("commit", "-q", "-a", "-m", stage, cwd=inner)
                self.assertEqual(self.changed(first, self.state()), ["inner"])
                if stage == "nested":
                    self.write(".gitmodules", '[submodule "inner"]\n\tpath = inner\n\turl = ./inner\n')
                    self.commit()

    def test_merge_conflict(self):
        self.git("checkout", "-q", "-b", "side")
        self.write("a.txt", "side\n")
        self.commit()
        self.git("checkout", "-q", "-")
        self.write("a.txt", "main\n")
        self.commit()
        first = self.state()
        with self.assertRaises(subprocess.CalledProcessError):
            self.git("merge", "side")
        index = (self.root / ".git" / "index").read_bytes()
        conflicted = self.state()
        self.assertEqual(self.changed(first, conflicted), ["a.txt"])
        self.assertEqual((self.root / ".git" / "index").read_bytes(), index)
        self.assertTrue(self.git("ls-files", "-u"))
        self.write("a.txt", "resolved\n")
        self.assertEqual(self.changed(conflicted, self.state()), ["a.txt"])

    @unittest.skipIf(os.name == "nt", "POSIX signals")
    def test_a_signal_prints_unavailable(self):
        started = self.tmp / "started"
        self.git("config", "filter.slow.clean", 'touch "{}"; sleep 2; cat'.format(started.as_posix()))
        self.write(".gitattributes", "*.dat filter=slow\n")
        self.write("x.dat", "x\n")
        for number in (signal.SIGHUP, signal.SIGINT, signal.SIGTERM):
            with self.subTest(number):
                process = subprocess.Popen([BASH, SCRIPT.as_posix()], cwd=str(self.root), env=self.env, text=True,
                                           stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                deadline = time.monotonic() + 30
                while not started.exists() and time.monotonic() < deadline:
                    time.sleep(0.02)
                process.send_signal(number)
                out, _ = process.communicate(timeout=60)
                self.assertEqual((process.returncode, out), (0, "unavailable\n"))
                self.assertEqual([e for e in os.listdir(str(self.root / ".git")) if e.startswith("tree-state.")], [])
                started.unlink()

    def test_unborn_repository(self):
        fresh = self.tmp / "fresh"
        fresh.mkdir()
        self.git("init", "-q", cwd=fresh)
        empty = self.state(cwd=fresh)
        (fresh / "f").write_text("f\n", encoding="utf-8")
        self.assertEqual(self.changed(empty, self.state(cwd=fresh), cwd=fresh), ["f"])

    def test_environment_exported_by_a_git_hook(self):
        self.write("a.txt", "x\n")
        expected = self.state()
        self.assertEqual(self.state(env={"GIT_DIR": ".git"}), expected)

    def test_unavailable(self):
        plain = self.tmp / "plain"
        plain.mkdir()
        ceiling = {"GIT_CEILING_DIRECTORIES": str(self.tmp)}
        self.assertEqual(self.run_script(cwd=plain, env=ceiling), "unavailable\n")
        self.assertEqual(self.run_script(cwd=self.root / ".git"), "unavailable\n")

    def test_a_failing_required_filter_is_unavailable_and_leaves_nothing(self):
        self.git("config", "filter.broken.clean", "false")
        self.git("config", "filter.broken.required", "true")
        self.write(".gitattributes", "*.bin filter=broken\n")
        self.write("x.bin", "x\n")
        self.assertEqual(self.run_script(), "unavailable\n")
        self.assertEqual([e for e in os.listdir(str(self.root / ".git")) if e.startswith("tree-state.")], [])

    def test_fsmonitor_and_hooks_do_not_run_and_clean_filters_do(self):
        marker = self.tmp / "ran"
        hook = self.tmp / "hooks" / "post-index-change"
        hook.parent.mkdir()
        hook.write_text('#!/bin/sh\necho hook >> "{}"\n'.format(marker.as_posix()), encoding="utf-8", newline="\n")
        hook.chmod(0o755)
        self.git("config", "core.hooksPath", hook.parent.as_posix())
        self.git("config", "core.fsmonitor", 'echo fsmonitor >> "{}"; false'.format(marker.as_posix()))
        self.git("config", "filter.mark.clean", 'echo filter >> "{}"; cat'.format(marker.as_posix()))
        self.write(".gitattributes", "*.dat filter=mark\n")
        self.write("x.dat", "x\n")
        self.state()
        self.assertEqual(set(marker.read_text(encoding="utf-8").split()), {"filter"})


@requires_git_bash()
class TreeStateGuardTest(support.HookCase):
    """The autopilot guard (ADR-0089) lets the call through during a run, on every provider."""

    # HookCase is skipped off POSIX and the flag is inherited; this class is gated on bash alone.
    __unittest_skip__ = BASH is None

    def test_the_guard_does_not_block_the_script(self):
        run = self.started()
        for provider, shape in _shapes():
            for command in ("bash .dev-team-agents/scripts/tree-state.sh",
                            "bash {}".format(SCRIPT.as_posix())):
                with self.subTest(shape=shape, command=command):
                    result = self.run_hook("pre-tool-use/05b-autopilot-guard.sh", _shell(shape, command), provider)
                    self.assertEqual((result.returncode, result.stdout, result.stderr), (0, "", ""))
        self.assertEqual(self.entries(run), [])


if __name__ == "__main__":
    unittest.main()
