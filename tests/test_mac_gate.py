"""Coverage for `helpers/mac-gate.sh` and `helpers/git-hooks/pre-push` (ADR-0134).

Every case runs in a throwaway repository whose three CI scripts are committed stubs, with fake
`node`, `uname`, `sw_vers`, `getconf` and `gh` first on PATH, so no macOS is needed.
The gate rebuilds PATH from fixed directories for what it runs and takes only node from the fakes,
so python3 and bash there are the machine's own. Every remote is a local
path (a github.com URL is redirected to one) and git may use the file protocol only.
"""

from __future__ import annotations

import os
import re
import shlex
import shutil
import signal
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

from devteam_support import BASH, REPO_ROOT

GATE = REPO_ROOT / "helpers" / "mac-gate.sh"
NODE = "24.21.0"
GITHUB_URL = "https://github.com/acme/thing.git"
ZERO = "0" * 40

FAKES = {
    "node": 'echo v' + NODE,
    "uname": "cat {t}/os",
    "sw_vers": "cat {t}/macver",
    "getconf": 'case "$1" in DARWIN_USER_TEMP_DIR) echo {t}/work/ ;; *) echo 2 ;; esac',
    "gh": 'echo "$*" >>{t}/gh.log\n[ ! -f {t}/gh.fail ]',
}

# A part fails when the commit under test holds `fail-<part>`.
PARTS = {
    ".github/scripts/ci/03-python.sh": (
        'env >{t}/env.python\npwd >{t}/clonedir\ngit remote >{t}/remotes\n'
        'if [ -f {t}/hold ]; then echo $$ >{t}/partpid; : >{t}/started; while [ -f {t}/hold ]; do sleep 0.1; done; fi\n'
        '[ ! -f fail-python ]'),
    ".github/scripts/ci/05-app.sh": 'env >{t}/env.app\n[ ! -f {t}/fail-app ] && [ ! -f fail-app ]',
    ".github/scripts/ci/provider/run-contracts.sh": 'env >{t}/env.contracts\n[ ! -f fail-contracts ]',
}


@unittest.skipUnless(os.name == "posix" and BASH,
                     "the gate is a macOS tool: it locks with fcntl and its fakes here are #! scripts")
class GateTestCase(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.t = Path(temp.name).resolve()
        for name in ("shim", "home", "tmp", "work"):
            (self.t / name).mkdir()
        self.say("os", "Darwin")
        self.say("macver", "26.5.0")
        quoted = {"t": shlex.quote(str(self.t))}
        for name, body in FAKES.items():
            self.script(self.t / "shim" / name, body.replace("{t}", quoted["t"]))
        self.env = {
            "PATH": str(self.t / "shim") + os.pathsep + os.environ["PATH"],
            "HOME": str(self.t / "home"), "TMPDIR": str(self.t / "tmp"), "LANG": "en_US.UTF-8",
            "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull, "GIT_ALLOW_PROTOCOL": "file",
            "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
            "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid",
        }
        self.repo = self.t / "repo"
        self.remote = self.t / "remote.git"
        self.git("init", "-q", "--bare", str(self.remote), cwd=self.t)
        self.git("init", "-q", str(self.repo), cwd=self.t)
        self.git("symbolic-ref", "HEAD", "refs/heads/main")
        self.write("app/.nvmrc", NODE)
        for path, body in PARTS.items():
            self.write(path, body.replace("{t}", quoted["t"]))
        self.commit("base")
        self.git("remote", "add", "origin", str(self.remote))
        self.hook = self.repo / ".git" / "hooks" / "pre-push"

    # ── helpers ──────────────────────────────────────────────────────────────

    def say(self, name, text):
        (self.t / name).write_text(text + "\n", encoding="utf-8")

    def read(self, name):
        path = self.t / name
        return path.read_text(encoding="utf-8") if path.exists() else ""

    def script(self, path, body):
        path.write_text("#!/bin/sh\n" + body + "\n", encoding="utf-8")
        path.chmod(0o755)

    def write(self, relative, text):
        path = self.repo / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text + "\n", encoding="utf-8")

    def git(self, *args, cwd=None, check=True):
        done = subprocess.run(["git"] + list(args), cwd=str(cwd or self.repo), env=self.env,
                              capture_output=True, text=True, timeout=120)
        if check:
            self.assertEqual(done.returncode, 0, done.stderr)
            return done.stdout.strip()
        return done

    def commit(self, message):
        self.git("add", "-A")
        self.git("commit", "-q", "--allow-empty", "-m", message)
        return self.git("rev-parse", "HEAD")

    def bash(self, *args, cwd=None, stdin="", **extra):
        done = subprocess.run([BASH] + [str(a) for a in args], cwd=str(cwd or self.repo),
                              env=dict(self.env, **extra), input=stdin, capture_output=True,
                              text=True, timeout=120)
        done.output = done.stdout + done.stderr
        return done

    def gate(self, *args, expect=0, **options):
        done = self.bash(GATE, *args, **options)
        self.assertEqual(done.returncode, expect, done.output)
        return done

    def passes(self):
        return sorted(p.name for p in (self.repo / ".git" / "mac-gate" / "passes").glob("*"))

    def tree(self, rev="HEAD"):
        return self.git("rev-parse", rev + "^{tree}")


class RecordTest(GateTestCase):
    def test_a_pass_is_keyed_by_tree_and_another_tree_has_none(self):
        self.gate("check", "HEAD", expect=1)
        self.gate("run")
        self.assertEqual(self.passes(), [self.tree()])
        record = (self.repo / ".git" / "mac-gate" / "passes" / self.tree()).read_text(encoding="utf-8")
        for line in ("tree=" + self.tree(), "macos=26.5.0"):
            self.assertIn(line + "\n", record)
        for key in ("python", "bash"):
            self.assertRegex(record, r"(?m)^%s=\d+\.\d+" % key)
        self.commit("same tree")
        self.gate("check", "HEAD")
        self.write("other", "x")
        self.commit("other tree")
        self.gate("check", "HEAD", expect=1)

    def test_another_python_macos_or_bash_version_invalidates_the_pass(self):
        self.gate("run")
        record = self.repo / ".git" / "mac-gate" / "passes" / self.tree()
        original = record.read_text(encoding="utf-8")
        for key in ("python", "bash"):
            with self.subTest(key):
                record.write_text(re.sub(r"(?m)^%s=.*$" % key, key + "=0.0", original), encoding="utf-8")
                self.gate("check", "HEAD", expect=1)
                record.write_text(original, encoding="utf-8")
                self.gate("check", "HEAD")
        self.say("macver", "27.0")
        self.gate("check", "HEAD", expect=1)

    def test_ensure_does_not_run_again_and_run_does(self):
        self.gate("run")
        (self.t / "clonedir").unlink()
        self.gate("ensure", "HEAD")
        self.assertFalse((self.t / "clonedir").exists())
        self.gate("run")
        self.assertTrue((self.t / "clonedir").exists())

    def test_each_failing_part_records_nothing_and_keeps_its_log(self):
        for part in ("python", "app", "contracts"):
            with self.subTest(part=part):
                self.git("checkout", "-q", "-b", "f-" + part, "main")
                self.write("fail-" + part, "x")
                self.commit(part)
                done = self.gate("run", expect=1)
                self.assertRegex(done.output, r"FAILED after \d+s: %s\. Nothing was recorded" % part)
                logs = [line.split("log: ", 1)[1] for line in done.output.splitlines() if "log: " in line
                        and line.startswith("mac-gate:   ")]
                self.assertEqual([Path(log).name for log in logs], [part + ".log"])
                self.assertTrue(Path(logs[0]).is_file())
                self.assertEqual(self.passes(), [])
                self.assertEqual(os.listdir(self.t / "work"), [])

    def test_a_failing_rerun_removes_the_older_pass(self):
        self.gate("run")
        # Same commit, so same tree: only the outcome of the parts differs.
        self.say("fail-app", "x")
        self.gate("run", expect=1)
        self.assertEqual(self.passes(), [])

    def test_a_dirty_checkout_does_not_affect_the_result(self):
        self.write("fail-python", "untracked")
        self.write(".github/scripts/ci/05-app.sh", "exit 1")
        self.gate("run")
        self.assertEqual(self.passes(), [self.tree()])

    def test_the_parts_run_in_a_clean_copy_with_a_clean_environment(self):
        leaks = {"GH_TOKEN": "leak", "GITHUB_TOKEN": "leak", "NPM_TOKEN": "leak", "DEVTEAM_HOME": "leak",
                 "SSH_AUTH_SOCK": "/nonexistent", "GIT_DIR": str(self.repo / ".git"),
                 "GIT_WORK_TREE": str(self.repo), "GIT_INDEX_FILE": str(self.repo / ".git" / "index")}
        self.gate("run", **leaks)
        for part in ("python", "app", "contracts"):
            with self.subTest(part=part):
                seen = dict(line.split("=", 1) for line in self.read("env." + part).splitlines() if "=" in line)
                self.assertEqual([k for k in seen if k in leaks or k.startswith(("GIT_", "DEVTEAM_"))],
                                 ["GIT_SSH_COMMAND"])
                self.assertEqual(seen["GIT_SSH_COMMAND"], "false")
                self.assertNotEqual(seen["HOME"], self.env["HOME"])
                self.assertEqual(seen["CI"], "true")
        self.assertIn("APP_CHECKS=tests-only\n", self.read("env.app"))
        self.assertIn("PROVIDERS=claude opencode codex\n", self.read("env.contracts"))
        self.assertIn("PY_SHARDS=1\n", self.read("env.python"))
        self.assertEqual(self.read("remotes"), "", "nothing under test may reach the source repository")
        clone = Path(self.read("clonedir").strip())
        self.assertNotEqual(clone, self.repo)
        self.assertFalse(clone.exists())

    def test_the_parts_never_overlap_and_a_failure_does_not_stop_the_others(self):
        timeline = shlex.quote(str(self.t / "timeline"))
        for path, name in zip(PARTS, ("python", "app", "contracts")):
            self.write(path, "echo begin %s >>%s\nsleep 0.5\necho end %s >>%s\nexit 1"
                       % (name, timeline, name, timeline))
        self.commit("timed parts")
        done = self.gate("run", expect=1)
        self.assertEqual(self.read("timeline").splitlines(),
                         ["%s %s" % (edge, name) for name in ("app", "python", "contracts")
                          for edge in ("begin", "end")])
        self.assertRegex(done.output, r"FAILED after \d+s: app python contracts\.")

    def test_no_path_of_a_part_names_an_interpreter(self):
        self.gate("run")
        for part in ("python", "app", "contracts"):
            with self.subTest(part=part):
                seen = dict(line.split("=", 1) for line in self.read("env." + part).splitlines() if "=" in line)
                for key in ("HOME", "TMPDIR", "PWD"):
                    self.assertNotIn("python", seen[key])

    def test_the_copy_shares_no_object_file_with_the_source(self):
        objects = self.repo / ".git" / "objects"

        def snapshot():
            return {p: (p.stat().st_mode, p.stat().st_ino) for p in objects.rglob("*") if p.is_file()}

        inodes = shlex.quote(str(self.t / "inodes"))
        self.write(".github/scripts/ci/05-app.sh", "find .git/objects -type f -exec ls -i {} + >%s" % inodes)
        self.commit("list the copy's objects")
        before = snapshot()
        self.gate("run")
        copied = {int(line.split()[0]) for line in self.read("inodes").splitlines()}
        self.assertTrue(copied)
        self.assertEqual(copied & {inode for _, inode in before.values()}, set())
        self.assertEqual(snapshot(), before)

    def test_a_missing_node_version_stops_with_the_install_command(self):
        self.write("app/.nvmrc", "1.2.3")
        self.commit("node")
        done = self.gate("run", expect=1, NVM_DIR=str(self.t / "no-nvm"))
        self.assertIn("nvm install 1.2.3", done.output)
        self.assertEqual(self.passes(), [])

    def test_a_linked_worktree_shares_the_record(self):
        self.gate("run")
        self.git("worktree", "add", "-q", str(self.t / "wt"), "-b", "other")
        self.gate("check", "HEAD", cwd=self.t / "wt")


class LockTest(GateTestCase):
    def start(self, name):
        out = open(self.t / name, "w", encoding="utf-8")
        self.addCleanup(out.close)
        process = subprocess.Popen([BASH, str(GATE), "ensure", "HEAD"], cwd=str(self.repo), env=self.env,
                                   stdout=out, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                   start_new_session=True)
        self.addCleanup(self.reap, process)
        return process

    def reap(self, process):
        (self.t / "hold").unlink(missing_ok=True)
        if process.poll() is None:
            process.kill()
        process.wait(timeout=60)

    def wait_for(self, condition):
        deadline = time.monotonic() + 60
        while not condition():
            self.assertLess(time.monotonic(), deadline, "timed out: " + self.read("first") + self.read("second"))
            time.sleep(0.05)

    def test_a_second_gate_waits_and_reuses_the_pass(self):
        self.say("hold", "x")
        first = self.start("first")
        self.wait_for(lambda: (self.t / "started").exists())
        second = self.start("second")
        self.wait_for(lambda: "another gate is running" in self.read("second"))
        self.assertIsNone(second.poll())
        (self.t / "hold").unlink()
        self.assertEqual(first.wait(timeout=60), 0, self.read("first"))
        self.assertEqual(second.wait(timeout=60), 0, self.read("second"))
        self.assertIn("pass already recorded", self.read("second"))

    def alive(self, pid):
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return False
        return True

    def test_an_interrupted_gate_cleans_up_and_records_nothing(self):
        self.say("hold", "x")
        process = self.start("first")
        self.wait_for(lambda: (self.t / "started").exists())
        process.send_signal(signal.SIGTERM)
        self.assertEqual(process.wait(timeout=60), 143, self.read("first"))
        self.assertFalse(self.alive(int(self.read("partpid"))), "the running part must be stopped")
        self.assertEqual(os.listdir(self.t / "work"), [])
        self.assertEqual(self.passes(), [])

    def test_the_lock_of_a_killed_gate_is_not_stale(self):
        self.say("hold", "x")
        process = self.start("first")
        self.wait_for(lambda: (self.t / "started").exists())
        process.kill()
        process.wait(timeout=60)
        # The orphaned part is still running here, and must not be holding the lock either.
        second = self.start("second")
        self.wait_for(lambda: "gate for commit" in self.read("second"))
        self.assertNotIn("another gate", self.read("second"))
        (self.t / "hold").unlink()
        self.assertEqual(second.wait(timeout=60), 0, self.read("second"))


class InstallTest(GateTestCase):
    def foreign_hook(self):
        self.script(self.hook, 'echo "$1 $2" >{t}/chain.args\ncat >{t}/chain.stdin\n[ ! -f {t}/chain.fail ]'
                    .replace("{t}", shlex.quote(str(self.t))))
        return self.hook.read_bytes()

    def test_an_existing_hook_is_never_overwritten_or_removed(self):
        original = self.foreign_hook()
        self.gate("install", expect=1)
        self.gate("uninstall", expect=1)
        self.assertEqual(self.hook.read_bytes(), original)

    def test_chain_keeps_the_hook_runs_it_first_and_uninstall_restores_it(self):
        original = self.foreign_hook()
        self.gate("install", "--chain")
        self.gate("install", "--chain")
        chained = self.hook.with_name("pre-push.mac-gate-chained")
        self.assertEqual(chained.read_bytes(), original)
        self.git("push", "-q", "origin", "main:refs/heads/topic")
        self.assertIn("refs/heads/topic", self.read("chain.stdin"))
        self.assertTrue(self.read("chain.args").startswith("origin "))
        self.say("chain.fail", "x")
        self.assertNotEqual(self.git("push", "-q", "origin", "main", check=False).returncode, 0)
        self.assertFalse((self.t / "clonedir").exists(), "a failing chained hook stops before the gate")
        self.gate("uninstall")
        self.assertEqual(self.hook.read_bytes(), original)
        self.assertFalse(chained.exists())

    def test_uninstall_removes_our_hook(self):
        self.gate("install")
        self.gate("uninstall")
        self.assertFalse(self.hook.exists())
        self.assertFalse((self.repo / ".git" / "mac-gate" / "bin").exists())

    def test_install_from_a_linked_worktree_gates_every_worktree(self):
        self.git("worktree", "add", "-q", str(self.t / "wt"), "-b", "other")
        self.gate("install", cwd=self.t / "wt")
        self.assertTrue(self.hook.is_file())
        self.write("fail-app", "x")
        self.commit("bad")
        self.assertNotEqual(self.git("push", "-q", "origin", "main", cwd=self.t / "wt", check=False).returncode, 0)

    def test_hooks_path_must_be_unset_or_this_repository_hooks(self):
        for value in (".husky", str(self.t / "shared-hooks")):
            with self.subTest(value):
                self.git("config", "core.hooksPath", value)
                self.assertIn("--unset core.hooksPath", self.gate("install", expect=1).output)
                self.assertIn("--unset core.hooksPath", self.gate("status").output)
                self.assertFalse(self.hook.exists())
        self.git("config", "core.hooksPath", str(self.hook.parent))
        self.gate("install")
        self.assertTrue(os.access(self.hook, os.X_OK))

    def assert_push_is_gated(self, directory):
        self.write("fail-app", "x")
        self.git("add", "-A", cwd=directory)
        self.git("commit", "-q", "-m", "bad", cwd=directory)
        done = self.bash("-c", 'cd "$1" && git push origin main', "-", str(directory), cwd=self.t)
        self.assertNotEqual(done.returncode, 0, done.output)
        self.assertIn("the gate failed", done.output)

    def test_a_path_typed_in_another_letter_case_is_still_gated(self):
        variant = self.t / "REPO"
        if not variant.exists():
            self.skipTest("the file system is case-sensitive")
        self.gate("install")
        self.assert_push_is_gated(variant)

    def move_repo(self):
        self.repo.rename(self.t / "moved")
        self.repo = self.t / "moved"
        self.hook = self.repo / ".git" / "hooks" / "pre-push"

    def test_a_moved_repository_is_still_gated_and_can_be_reinstalled(self):
        self.gate("install")
        self.move_repo()
        self.assert_push_is_gated(self.repo)
        self.gate("install")

    def test_a_hooks_path_left_stale_by_a_move_is_reported(self):
        self.git("config", "core.hooksPath", str(self.hook.parent))
        self.gate("install")
        self.move_repo()
        self.assertIn("would not run the gate's hook", self.gate("status").output)
        self.gate("install", expect=1)
        self.git("config", "--unset", "core.hooksPath")
        self.gate("install")

    def test_away_from_macos_nothing_is_installed_run_or_refused(self):
        original = self.foreign_hook()
        self.say("os", "Linux")
        self.assertIn("not needed", self.gate("install").output)
        self.assertEqual(self.hook.read_bytes(), original)
        self.assertIn("not needed", self.gate("status").output)
        self.gate("run", expect=1)
        self.gate("check", "HEAD", expect=1)
        self.say("os", "Darwin")
        self.gate("install", "--chain")
        self.say("os", "MINGW64_NT")
        self.write("fail-app", "x")
        self.commit("bad")
        self.git("push", "-q", "origin", "main")
        self.assertFalse((self.t / "clonedir").exists())


class PushTest(GateTestCase):
    def setUp(self):
        super().setUp()
        self.gate("install")

    def push(self, *refspecs):
        done = self.git("push", "origin", *refspecs, check=False)
        return done.returncode, done.stderr

    def remote_has(self, ref):
        return self.git("rev-parse", "--verify", "-q", ref, cwd=self.remote, check=False).returncode == 0

    def test_only_main_and_release_tags_are_gated(self):
        self.write("fail-app", "x")
        self.commit("bad")
        self.git("tag", "nightly")
        code, output = self.push("main:refs/heads/topic", "nightly")
        self.assertEqual(code, 0, output)
        self.git("push", "-q", "origin", ":refs/tags/nightly")
        self.assertFalse((self.t / "clonedir").exists())
        code, output = self.push("main")
        self.assertNotEqual(code, 0)
        self.assertIn("the gate failed", output)
        self.assertFalse(self.remote_has("refs/heads/main"))

    def test_a_source_typed_with_spaces_is_still_gated(self):
        self.write("fail-app", "x")
        self.commit("bad")
        code, output = self.push("HEAD@{0 seconds ago}:refs/heads/main")
        self.assertNotEqual(code, 0, output)
        self.assertIn("the gate failed", output)
        head = self.git("rev-parse", "HEAD")
        lines = "(delete) %s refs/heads/main %s\nHEAD@{1 second ago} %s refs/heads/main %s\n" % (
            ZERO, head, head, ZERO)
        done = self.bash(self.hook, "origin", "x", stdin=lines)
        self.assertNotEqual(done.returncode, 0, done.output)
        self.assertEqual(done.output.count("the gate failed"), 1, done.output)

    def test_a_deletion_of_main_is_not_gated(self):
        done = self.bash(self.hook, "origin", "x", stdin="(delete) %s refs/heads/main %s\n" % (ZERO, ZERO))
        self.assertEqual(done.returncode, 0, done.output)
        self.assertFalse((self.t / "clonedir").exists())

    def test_a_push_to_main_runs_the_gate_once_per_tree(self):
        code, output = self.push("main")
        self.assertEqual(code, 0, output)
        self.assertIn("running the gate now", output)
        self.assertIn("run it again", output)
        self.commit("same tree")
        code, output = self.push("main")
        self.assertEqual(code, 0, output)
        self.assertNotIn("running the gate now", output)
        self.assertEqual(self.read("gh.log"), "", "a branch push posts no status")

    def test_a_branch_that_predates_the_gate_is_gated_by_the_installed_copy(self):
        self.assertFalse((self.repo / "helpers").exists())
        self.assertTrue((self.repo / ".git" / "mac-gate" / "bin" / "pre-push").is_file())
        (self.repo / ".git" / "mac-gate" / "bin" / "pre-push").unlink()
        code, output = self.push("main")
        self.assertNotEqual(code, 0, "a missing gate script must refuse, not wave the push through")
        self.assertIn("is missing", output)


class ReleaseTagTest(GateTestCase):
    def setUp(self):
        super().setUp()
        self.gate("install")
        for url in (GITHUB_URL, "git@github.com:acme/thing.git"):
            self.git("config", "--add", "url.%s.insteadOf" % self.remote, url)
        self.git("push", "-q", "--no-verify", "origin", "main")

    def push_tags(self, *names, url=GITHUB_URL):
        lines = "".join("refs/tags/%s %s refs/tags/%s %s\n" % (n, self.git("rev-parse", n), n, ZERO)
                        for n in names)
        return self.bash(self.hook, "origin", url, stdin=lines)

    def test_the_status_is_posted_after_a_pass_for_that_repository_and_commit(self):
        head = self.git("rev-parse", "HEAD")
        self.git("tag", "-a", "v1.0.0", "-m", "r")  # annotated: the status goes on the commit
        self.git("tag", "app-v1.0.0")
        for name, url in (("v1.0.0", GITHUB_URL), ("app-v1.0.0", "git@github.com:acme/thing.git")):
            with self.subTest(tag=name):
                (self.t / "gh.log").unlink(missing_ok=True)
                done = self.push_tags(name, url=url)
                self.assertEqual(done.returncode, 0, done.output)
                posted = self.read("gh.log").splitlines()
                self.assertEqual(len(posted), 1)
                self.assertIn("--method POST repos/acme/thing/statuses/%s " % head, posted[0])
                self.assertIn("-f state=success -f context=macos-gate ", posted[0])
                self.assertEqual(self.passes(), [self.tree()])

    def test_a_failing_gate_posts_nothing_even_for_the_tags_that_passed(self):
        self.git("tag", "v1.0.0")
        self.write("fail-contracts", "x")
        self.commit("bad")
        self.git("push", "-q", "--no-verify", "origin", "main")
        self.git("tag", "v1.0.1")
        done = self.push_tags("v1.0.0", "v1.0.1")
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("the gate failed", done.output)
        self.assertEqual(self.read("gh.log"), "")

    def test_a_tag_that_is_not_on_the_remote_main_is_refused(self):
        self.write("local-only", "x")
        self.commit("not pushed")
        self.git("tag", "v2.0.0")
        done = self.push_tags("v2.0.0")
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("not on the remote's main", done.output)
        self.assertEqual(self.read("gh.log"), "")
        self.assertFalse((self.t / "clonedir").exists())

    def test_a_remote_that_is_not_github_is_refused(self):
        self.git("tag", "v1.0.0")
        for url in ("git@gitlab.com:acme/thing.git", "https://github.com.example.invalid/acme/thing",
                    "https://github.com/acme/.."):
            with self.subTest(url=url):
                done = self.push_tags("v1.0.0", url=url)
                self.assertNotEqual(done.returncode, 0)
                self.assertIn("not a github.com repository", done.output)
        self.assertEqual(self.read("gh.log"), "")

    def test_a_failed_post_refuses_the_push(self):
        # Fed to the hook directly: in a real push git hands it the rewritten (local) URL.
        self.git("tag", "v1.0.0")
        self.say("gh.fail", "x")
        done = self.push_tags("v1.0.0")
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("could not post the macos-gate status", done.output)


if __name__ == "__main__":
    unittest.main()
