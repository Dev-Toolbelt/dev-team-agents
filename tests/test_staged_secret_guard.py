"""`03b-staged-secret-guard.sh` refuses a commit that carries a secret, for every provider (ADR-0059).

gitleaks is replaced by a shim on PATH, so the suite needs no real scanner and the cases are
exact: the shim reports a finding, reports nothing, or crashes, and records how it was called.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

from devteam_support import REPO_ROOT, requires_bash
from devteam.providers import ALL_PROVIDERS
from test_hook_dispatchers import LONG_PADS

GUARD = REPO_ROOT / "scripts" / "hooks" / "pre-tool-use" / "03b-staged-secret-guard.sh"
SECRET = "FAKE-SECRET-VALUE-NEVER-PRINTED"

SHIM = """#!/bin/sh
echo "${GIT_INDEX_FILE:+[index] }$*" >> "$SHIM_LOG"
case "${SHIM_MODE:-clean}" in
  crash) exit 1 ;;
  clean) exit 0 ;;
esac
report=""
prev=""
for arg in "$@"; do
  [ "$prev" = "--report-path" ] && report="$arg"
  prev="$arg"
done
printf '[{"File":"config/app.py","StartLine":7,"RuleID":"generic-api-key","Secret":"%s"}]' "$SHIM_SECRET" > "$report"
exit 3
"""


def _payload(provider, command):
    """The shell call as each provider's hook (or, for opencode, its plugin) spells it."""
    return {
        "claude": {"session_id": "s1", "tool_name": "Bash", "tool_input": {"command": command, "description": "x"}},
        "codex": {"session_id": "s1", "tool_name": "Bash", "tool_input": {"command": command}},
        "codex-exec": {"session_id": "s1", "tool_name": "exec_command",
                       "tool_input": {"cmd": ["bash", "-lc", command]}},
        "opencode": {"sessionID": "s1", "tool": "bash", "args": {"command": command}},
        "claude-powershell": {"session_id": "s1", "tool_name": "PowerShell", "tool_input": {"command": command}},
    }[provider]


#: Payload spellings per provider; a provider added to ALL_PROVIDERS without one fails below.
PROVIDER_PAYLOADS = {"claude": ["claude", "claude-powershell"], "codex": ["codex", "codex-exec"], "opencode": ["opencode"]}
SHAPES = sorted(shape for shapes in PROVIDER_PAYLOADS.values() for shape in shapes)


@requires_bash()
class StagedSecretGuardTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.repo = self.tmp / "repo"
        self.repo.mkdir()
        self.shim_dir = self.tmp / "shim"
        self.shim_dir.mkdir()
        self.log = self.tmp / "shim.log"
        # git is linked in rather than its directory put on PATH: Homebrew's bin holds a real
        # gitleaks next to git, which would turn the no-gitleaks case into a real scan.
        (self.shim_dir / "git").symlink_to(shutil.which("git"))
        self.env = {
            "PATH": os.pathsep.join([str(self.shim_dir), "/usr/bin", "/bin"]),
            "HOME": str(self.tmp / "home"),
            "TMPDIR": str(self.tmp),
            "SHIM_LOG": str(self.log),
            "SHIM_SECRET": SECRET,
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_CONFIG_SYSTEM": os.devnull,
        }
        subprocess.run(["git", "init", "-q"], cwd=self.repo, env=self.env, check=True)

    def install_shim(self):
        shim = self.shim_dir / "gitleaks"
        shim.write_text(SHIM)
        shim.chmod(0o755)

    def run_guard(self, provider, command, mode="clean"):
        env = dict(self.env, SHIM_MODE=mode)
        return subprocess.run(
            ["bash", str(GUARD)], input=json.dumps(_payload(provider, command)), cwd=self.repo,
            env=env, capture_output=True, text=True, timeout=60,
        )

    def calls(self):
        return self.log.read_text().splitlines() if self.log.exists() else []

    def test_every_provider_has_a_payload(self):
        self.assertEqual(set(PROVIDER_PAYLOADS), set(ALL_PROVIDERS))

    def test_a_finding_refuses_the_commit_without_printing_the_value(self):
        self.install_shim()
        for provider in SHAPES:
            with self.subTest(provider=provider):
                result = self.run_guard(provider, 'git add . && git commit -m "wip"', mode="leak")
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertIn("config/app.py:7", result.stderr)
                self.assertIn("generic-api-key", result.stderr)
                self.assertNotIn(SECRET, result.stderr + result.stdout)
                self.assertEqual(result.stdout, "")

    def test_a_clean_scan_allows_the_commit(self):
        self.install_shim()
        for provider in SHAPES:
            with self.subTest(provider=provider):
                self.assertEqual(self.run_guard(provider, "git commit -m ok").returncode, 0)

    def test_the_scan_is_staged_and_redacted(self):
        self.install_shim()
        self.run_guard("claude", "git commit -m ok")
        (call,) = self.calls()
        for flag in ("git", "--pre-commit", "--staged", "--redact"):
            self.assertIn(flag, call.split())

    def test_commit_all_scans_a_copy_of_the_index_with_the_add_applied(self):
        self.install_shim()
        self.run_guard("claude", "git commit -am ok")
        (call,) = self.calls()
        self.assertTrue(call.startswith("[index] "), call)
        self.assertIn("--staged", call.split())

    def test_git_exe_and_a_quoted_path_scan_the_repository_named_by_dash_c(self):
        self.install_shim()
        outside = self.tmp
        for command in ('git.exe -C "{}" commit -m x', '& "C:\\Program Files\\Git\\cmd\\git.exe" -C "{}" commit -m x'):
            with self.subTest(command=command):
                result = subprocess.run(
                    ["bash", str(GUARD)], cwd=outside, env=dict(self.env, SHIM_MODE="leak"), capture_output=True,
                    text=True, timeout=60,
                    input=json.dumps(_payload("claude-powershell", command.format(self.repo))),
                )
                self.assertEqual(result.returncode, 2, result.stderr)

    def test_a_later_git_dash_c_does_not_move_the_scan_off_the_committed_repository(self):
        self.install_shim()
        other = self.tmp / "other"
        other.mkdir()
        command = 'git -C "{}" commit -m x && git.exe -C "{}" status'.format(self.repo, other)
        result = subprocess.run(
            ["bash", str(GUARD)], cwd=self.tmp, env=dict(self.env, SHIM_MODE="leak"), capture_output=True, text=True,
            timeout=60, input=json.dumps(_payload("claude", command)),
        )
        self.assertEqual(result.returncode, 2, result.stderr)

    def install_marker_shim(self):
        """A scanner that finds a leak only in a repository holding a ``LEAK`` file."""
        shim = self.shim_dir / "gitleaks"
        # The repository is the argument after `--staged`; the guard's own flags follow it, so it is not the last one.
        shim.write_text(SHIM.replace('case "${SHIM_MODE:-clean}" in',
                                     'for arg; do [ "$prev" = --staged ] && repo=$arg; prev=$arg; done\n'
                                     'if [ -f "$repo/LEAK" ]; then SHIM_MODE=leak; fi\ncase "${SHIM_MODE:-clean}" in'))
        shim.chmod(0o755)

    def judge_two(self, template, leaking=None):
        first, second = self.tmp / "a", self.tmp / "b"
        for repo in (first, second):
            repo.mkdir(exist_ok=True)
            subprocess.run(["git", "init", "-q"], cwd=repo, env=self.env, check=True)
            (repo / "LEAK").unlink(missing_ok=True)
        if leaking:
            (self.tmp / leaking / "LEAK").write_text("")
        command = template.format(a=first, b=second)
        return subprocess.run(
            ["bash", str(GUARD)], cwd=self.repo, env=dict(self.env, SHIM_MODE="clean"), capture_output=True, text=True,
            timeout=60, input=json.dumps(_payload("claude", command)),
        ).returncode

    def test_every_committed_repository_and_the_last_dash_c_one_are_scanned(self):
        self.install_marker_shim()
        two_commits = 'git -C "{a}" commit -m x && git -C "{b}" commit -m y'
        for command in (two_commits, 'git -C "{a}" commit -m x && git.exe -C "{b}" status'):
            for leaking, expected in (("a", 2), ("b", 2 if command == two_commits else 0), (None, 0)):
                with self.subTest(command=command, leaking=leaking):
                    self.assertEqual(self.judge_two(command, leaking), expected)
        self.assertEqual(self.judge_two('git commit -m x && git -C "{b}" status', "b"), 2)

    def test_three_committed_repositories_with_spaces_in_their_paths_are_each_scanned(self):
        self.install_shim()
        repos = [self.tmp / name for name in ("first repo", "second repo", "third repo")]
        for repo in repos:
            repo.mkdir()
            subprocess.run(["git", "init", "-q"], cwd=repo, env=self.env, check=True)
        command = " && ".join('git -C "{}" commit -m x'.format(repo) for repo in repos)
        self.assertEqual(self.run_guard("claude", command).returncode, 0)
        calls = self.calls()
        self.assertEqual(len(calls), len(repos), calls)
        for repo in repos:
            self.assertTrue(any("--staged {} --redact".format(repo.resolve().as_posix()) in call for call in calls), calls)

    def test_single_quoted_and_dash_c_values_with_spaces_do_not_hide_the_commit(self):
        self.install_shim()
        repo = self.tmp / "spaced repo"
        repo.mkdir()
        subprocess.run(["git", "init", "-q"], cwd=repo, env=self.env, check=True)
        for template in ("git -C '{}' commit -m x", 'git -C "{}" -c user.name="a b" commit -m x',
                         "git -c 'user.name=a b' -C '{}' commit -m x"):
            with self.subTest(template=template):
                result = self.run_guard("claude", template.format(repo), mode="leak")
                self.assertEqual(result.returncode, 2, result.stderr)

    def test_an_escaped_quote_in_a_dash_c_value_loses_no_repository(self):
        self.install_marker_shim()
        commit = "git -C ../{} -c {} commit -m {}"
        for value in (r"user.name=O\'Brien", r'user.name="a \" b"'):
            command = " && ".join((commit.format("a", value, "x"), commit.format("b", value, "y")))
            for leaking in ("a", "b"):
                with self.subTest(command=command, leaking=leaking):
                    self.assertEqual(self.judge_two(command, leaking), 2)
        # A spelling only the wider pattern reads must not merge the two commits either.
        command = (r"git -C ../a -c k='v w' -c user.name=O\'Brien commit -m x && "
                   r"git -C ../b -c user.name=O\'Brien commit -m y")
        with self.subTest(command=command):
            self.assertEqual(self.judge_two(command, "a"), 2)

    def test_a_command_naming_too_many_repositories_is_refused(self):
        self.install_shim()
        command = " && ".join("git -C r{} commit -m x".format(i) for i in range(9))
        self.assertEqual(self.run_guard("claude", command).returncode, 2)

    def test_a_command_that_is_not_a_commit_never_runs_the_scanner(self):
        self.install_shim()
        for command in ("git status", "echo 'remember to commit'", "git log --grep commit", "gitcommit"):
            with self.subTest(command=command):
                self.assertEqual(self.run_guard("claude", command, mode="leak").returncode, 0)
        self.assertEqual(self.calls(), [])

    def test_git_dash_c_and_a_multiline_command_are_recognised(self):
        self.install_shim()
        self.assertEqual(self.run_guard("codex", "git -C . commit -m x", mode="leak").returncode, 2)
        self.assertEqual(self.run_guard("claude", "git add a\ngit commit -m x", mode="leak").returncode, 2)

    def test_global_git_options_before_commit_are_recognised(self):
        self.install_shim()
        for command in ("git --no-pager commit -m x", "git --git-dir=.git commit -m x", "git --git-dir .git commit -m x",
                        "git -p commit -m x"):
            with self.subTest(command=command):
                self.assertEqual(self.run_guard("claude", command, mode="leak").returncode, 2)

    def test_a_glued_commit_all_flag_still_applies_the_add(self):
        self.install_shim()
        self.run_guard("claude", 'git commit -am"wip"')
        (call,) = self.calls()
        self.assertTrue(call.startswith("[index] "), call)

    def test_a_scanner_crash_allows_the_commit(self):
        self.install_shim()
        self.assertEqual(self.run_guard("claude", "git commit -m ok", mode="crash").returncode, 0)

    def test_without_gitleaks_the_commit_is_allowed(self):
        for provider in SHAPES:
            with self.subTest(provider=provider):
                result = self.run_guard(provider, "git commit -m ok", mode="leak")
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout, "")

    def test_a_long_commit_command_is_refused_like_its_short_form(self):
        self.install_shim()
        for provider in SHAPES:
            short = self.run_guard(provider, "git commit -m ok", mode="leak")
            self.assertEqual(short.returncode, 2, short.stderr)
            for name, pad in LONG_PADS.items():
                with self.subTest(provider=provider, pad=name):
                    result = self.run_guard(provider, pad("git commit -m ok"), mode="leak")
                    self.assertEqual(result.returncode, 2, result.stderr)
                    self.assertIn("config/app.py:7", result.stderr)
                    self.assertNotIn(SECRET, result.stderr + result.stdout)
                    self.assertEqual(result.stdout, "")

    def test_a_long_command_that_is_not_a_commit_passes_without_a_scan(self):
        self.install_shim()
        for provider in SHAPES:
            for name, pad in LONG_PADS.items():
                # The word is there, so the hot path does not stop it; the command is still not a commit.
                for command in ("ls", "echo 'remember to commit'", "git log --grep commit"):
                    with self.subTest(provider=provider, pad=name, command=command):
                        result = self.run_guard(provider, pad(command), mode="leak")
                        self.assertEqual((result.returncode, result.stdout, result.stderr), (0, "", ""))
        self.assertEqual(self.calls(), [])

    # Shapes that broke the former bash rewrites: segments of 990 characters, and lines of two, at 130,000 characters.
    # The old code took 7.5 to 34 s; the new one about 1.3 s under load. 5 s is nearly four times that, so a runner
    # twice as slow still meets it, and it is under the old code's best case.
    COST_LIMIT_SECONDS = 5.0
    COST_SHAPES = {
        "990-character segments": lambda tail: ("echo " + "x" * 984 + "; ") * 132 + tail,
        "990-character lines": lambda tail: ("echo " + "x" * 984 + "\n") * 132 + tail,
        "two-character lines": lambda tail: "a\n" * 65000 + tail,
        "two-character segments": lambda tail: "a;" * 65000 + tail,
    }

    def test_a_commit_at_the_end_of_a_very_long_command_is_scanned_in_time(self):
        self.install_shim()
        for name, shape in self.COST_SHAPES.items():
            for mode, code in (("leak", 2), ("clean", 0)):
                with self.subTest(shape=name, scan=mode):
                    started = time.monotonic()
                    result = self.run_guard("claude", shape("git commit -m ok"), mode=mode)
                    took = time.monotonic() - started
                    self.assertEqual(result.returncode, code, result.stderr[-300:])
                    self.assertLess(took, self.COST_LIMIT_SECONDS)

    def test_a_very_long_command_that_only_mentions_commit_passes_in_time(self):
        self.install_shim()
        for name, shape in self.COST_SHAPES.items():
            with self.subTest(shape=name):
                started = time.monotonic()
                result = self.run_guard("claude", shape("echo commit"), mode="leak")
                took = time.monotonic() - started
                self.assertEqual((result.returncode, result.stdout, result.stderr), (0, "", ""))
                self.assertLess(took, self.COST_LIMIT_SECONDS)
        self.assertEqual(self.calls(), [])

    def test_a_non_shell_tool_is_ignored(self):
        self.install_shim()
        payload = {"tool_name": "Edit", "tool_input": {"file_path": "x", "new_string": "git commit"}}
        result = subprocess.run(
            ["bash", str(GUARD)], input=json.dumps(payload), cwd=self.repo,
            env=dict(self.env, SHIM_MODE="leak"), capture_output=True, text=True, timeout=60,
        )
        self.assertEqual(result.returncode, 0)
        self.assertEqual(self.calls(), [])


@requires_bash()
@unittest.skipUnless(shutil.which("gitleaks"), "needs the real gitleaks")
class RealGitleaksTest(unittest.TestCase):
    """The cases a shim cannot prove: what gitleaks actually sees before the command runs."""

    def setUp(self):
        self.repo = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.repo, True)
        self.env = dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_SYSTEM=os.devnull,
                        GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@e", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@e")
        for argv in (["git", "init", "-q"], ["git", "commit", "-q", "--allow-empty", "-m", "init"]):
            subprocess.run(argv, cwd=self.repo, env=self.env, check=True)
        # Built at runtime so no real-looking token is ever committed in this file.
        (self.repo / "settings.py").write_text('TOKEN = "ghp_' + "A1b2C3d4E5f6G7h8I9j0" + 'K1l2M3n4O5p6Q7r8"\n')

    def run_guard(self, command):
        return subprocess.run(
            ["bash", str(GUARD)], input=json.dumps(_payload("claude", command)), cwd=self.repo,
            env=self.env, capture_output=True, text=True, timeout=120,
        )

    def test_add_and_commit_in_one_command_is_scanned(self):
        # Nothing is staged yet when the hook runs; the file the add will stage must still count.
        result = self.run_guard("git add settings.py && git commit -m wip")
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("settings.py", result.stderr)

    def test_more_than_a_hundred_new_files_are_all_scanned(self):
        for index in range(120):
            (self.repo / "clean_{}.txt".format(index)).write_text("nothing here\n")
        result = self.run_guard("git add . && git commit -m wip")
        self.assertEqual(result.returncode, 2, result.stderr)

    def test_the_staged_version_is_scanned_when_suppressions_change(self):
        subprocess.run(["git", "add", "settings.py"], cwd=self.repo, env=self.env, check=True)
        (self.repo / ".gitleaksignore").write_text("unrelated\n")
        subprocess.run(["git", "add", ".gitleaksignore"], cwd=self.repo, env=self.env, check=True)
        (self.repo / "settings.py").write_text("TOKEN = None\n")  # clean copy; the secret stays staged
        result = self.run_guard("git commit -m wip")
        self.assertEqual(result.returncode, 2, result.stderr)

    def test_the_real_index_is_untouched(self):
        self.run_guard("git add . && git commit -m wip")
        staged = subprocess.run(["git", "diff", "--cached", "--name-only"], cwd=self.repo, env=self.env,
                                capture_output=True, text=True).stdout
        self.assertEqual(staged, "")

    def test_a_suppression_added_with_the_secret_is_not_honoured(self):
        subprocess.run(["git", "add", "settings.py"], cwd=self.repo, env=self.env, check=True)
        fingerprints = subprocess.run(
            ["gitleaks", "git", "--pre-commit", "--staged", "--redact", "--no-banner",
             "--report-format", "json", "--report-path", "-", "."],
            cwd=self.repo, env=self.env, capture_output=True, text=True,
        ).stdout
        (self.repo / ".gitleaksignore").write_text(
            "\n".join(f["Fingerprint"] for f in json.loads(fingerprints or "[]")) + "\n")
        subprocess.run(["git", "add", ".gitleaksignore"], cwd=self.repo, env=self.env, check=True)
        result = self.run_guard("git commit -m wip")
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("were not applied", result.stderr)
