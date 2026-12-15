"""Coverage for the `APP_CHECKS` mode of `.github/scripts/ci/05-app.sh` and its use in ci.yml."""

from __future__ import annotations

import os
import re
import subprocess
import unittest

from devteam_support import REPO_ROOT

from devteam import shells

SCRIPT = REPO_ROOT / ".github" / "scripts" / "ci" / "05-app.sh"
WORKFLOW = REPO_ROOT / ".github" / "workflows" / "ci.yml"
BASH = shells.bash_path()
SKIPPED_PHASES = ("typecheck", "lint", "electron-builder config schema", "build (entry points emitted)")
KEPT_PHASES = ("preflight", "node pin", "npm script contract", "npm ci", "unit tests (non-vacuous)")


class ScriptTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text = SCRIPT.read_text(encoding="utf-8")

    def test_the_four_os_independent_phases_go_through_the_skip_wrapper(self):
        for phase in SKIPPED_PHASES:
            with self.subTest(phase=phase):
                self.assertRegex(self.text, r'(?m)^os_independent "app: %s' % re.escape(phase))

    def test_the_other_phases_always_run(self):
        for phase in KEPT_PHASES:
            with self.subTest(phase=phase):
                self.assertRegex(self.text, r'(?m)^blocking "app: %s' % re.escape(phase))

    def test_the_default_is_the_full_run(self):
        self.assertIn('APP_CHECKS="${APP_CHECKS:-full}"', self.text)

    @unittest.skipUnless(BASH, "needs bash")
    def test_an_unknown_mode_cannot_run(self):
        env = dict(os.environ, APP_CHECKS="everything")
        proc = subprocess.run([BASH, str(SCRIPT)], capture_output=True, text=True, env=env, cwd=REPO_ROOT)
        self.assertEqual(proc.returncode, 2)
        self.assertIn("APP_CHECKS", proc.stderr)

    @unittest.skipUnless(BASH, "needs bash")
    def test_the_preflight_mode_ignores_the_variable(self):
        env = dict(os.environ, APP_CHECKS="tests-only")
        proc = subprocess.run([BASH, str(SCRIPT), "--preflight"], capture_output=True, text=True,
                              env=env, cwd=REPO_ROOT)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("preflight OK", proc.stdout)


    @unittest.skipUnless(BASH, "needs bash")
    def test_the_skip_path_runs_no_phase_and_the_full_mode_runs_them(self):
        start = self.text.index("APP_CHECKS=\"${APP_CHECKS:-full}\"")
        end = self.text.index("# ── Preflight")
        segment = self.text[start:end]
        harness = (
            'blocking() { echo "RAN $1"; }\n' + segment + "\n"
            'os_independent "app: typecheck" npm run typecheck\n'
            'os_independent "app: lint" npm run lint\n'
            'os_independent "app: electron-builder config schema" npm run validate:builder\n'
            'os_independent "app: build (entry points emitted)" run_build\n'
        )
        for mode, ran, skipped in (("tests-only", 0, 4), ("full", 4, 0)):
            with self.subTest(mode=mode):
                proc = subprocess.run([BASH, "-c", harness], capture_output=True, text=True,
                                      env=dict(os.environ, APP_CHECKS=mode))
                self.assertEqual(proc.returncode, 0, proc.stderr)
                self.assertEqual(proc.stdout.count("[SKIPPED"), skipped)
                self.assertEqual(proc.stdout.count("RAN app:"), ran)

    def test_the_final_line_says_when_phases_were_skipped(self):
        self.assertIn("app OK ✓ (tests-only: typecheck, lint, builder schema, build skipped)", self.text)


class WorkflowTest(unittest.TestCase):
    def _jobs(self):
        text = WORKFLOW.read_text(encoding="utf-8")
        linux = text[text.index("\n  app-linux:\n"):].split("\n  app-cross:", 1)[0]
        cross = text[text.index("\n  app-cross:\n"):].split("\n  # One job per provider", 1)[0]
        return linux, cross

    def test_only_the_linux_job_runs_the_full_checks(self):
        linux, cross = self._jobs()
        self.assertIn("APP_CHECKS: full", linux)
        self.assertIn("runs-on: ubuntu-latest", linux)
        self.assertIn("APP_CHECKS: tests-only", cross)
        self.assertNotIn("APP_CHECKS: full", cross)
        listed = re.search(r"os: \[([^\]]+)\]", cross).group(1)
        self.assertEqual({item.strip() for item in listed.split(",")}, {"windows-latest", "macos-latest"})
        for job in (linux, cross):
            self.assertIn("bash .github/scripts/ci/05-app.sh", job)


if __name__ == "__main__":
    unittest.main()
