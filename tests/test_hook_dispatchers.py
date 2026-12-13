"""Hook dispatchers and the PreToolUse guards, across every provider's payload shape.

Dispatchers: a refusal (exit 2) must survive another sub-script's exit 1, and a Stop block must
not repeat once Claude Code reports ``stop_hook_active``. Guards: each provider spells the same
Bash call differently, and a guard that only knows one spelling silently stops guarding.
"""

import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from devteam_support import REPO_ROOT, requires_bash
from devteam.providers import ALL_PROVIDERS

HOOKS = REPO_ROOT / "scripts" / "hooks"
CRED = "credentials.local.json"

DISPATCHERS = {
    "pre-tool-use.sh": "pre-tool-use",
    "post-tool-use.sh": "post-tool-use",
    "user-prompt-submit.sh": "user-prompt-submit",
    "stop.sh": "stop",
}


def _stub(path, code, message=""):
    path.parent.mkdir(parents=True, exist_ok=True)
    body = "#!/usr/bin/env bash\ncat >/dev/null || true\n"
    if message:
        body += f"echo '{message}' >&2\n"
    path.write_text(body + f"exit {code}\n")


@requires_bash()
class DispatcherTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.hooks = self.tmp / "hooks"
        self.hooks.mkdir()
        for name in DISPATCHERS:
            shutil.copy(HOOKS / name, self.hooks / name)
        self.work = self.tmp / "work"
        self.work.mkdir()

    def run_dispatcher(self, name, codes, payload="{}"):
        sub = self.hooks / DISPATCHERS[name]
        for i, code in enumerate(codes, 1):
            _stub(sub / f"0{i}-s.sh", code, f"msg-{i}" if code else "")
        return subprocess.run(
            ["bash", str(self.hooks / name)], input=payload, capture_output=True, text=True, cwd=self.work
        )

    def test_exit_2_wins_over_an_earlier_exit_1(self):
        for name in DISPATCHERS:
            with self.subTest(dispatcher=name):
                for sub in (self.hooks / DISPATCHERS[name],):
                    shutil.rmtree(sub, ignore_errors=True)
                self.assertEqual(self.run_dispatcher(name, [1, 2, 1]).returncode, 2)

    def test_exit_2_first_is_kept(self):
        for name in DISPATCHERS:
            with self.subTest(dispatcher=name):
                shutil.rmtree(self.hooks / DISPATCHERS[name], ignore_errors=True)
                self.assertEqual(self.run_dispatcher(name, [2, 1]).returncode, 2)

    def run_marking(self, name, codes):
        """Run a dispatcher over stubs that each leave a file behind when they run; returns (result, [indexes that ran])."""
        sub = self.hooks / DISPATCHERS[name]
        shutil.rmtree(sub, ignore_errors=True)
        sub.mkdir(parents=True)
        marks = self.tmp / "marks"
        shutil.rmtree(marks, ignore_errors=True)
        marks.mkdir()
        for i, code in enumerate(codes, 1):
            (sub / f"0{i}-s.sh").write_text(
                f"#!/usr/bin/env bash\ncat >/dev/null || true\ntouch '{marks}/{i}'\nexit {code}\n")
        result = subprocess.run(
            ["bash", str(self.hooks / name)], input="{}", capture_output=True, text=True, cwd=self.work)
        return result, sorted(int(p.name) for p in marks.iterdir())

    def test_a_refusal_stops_the_pre_tool_use_run(self):
        result, ran = self.run_marking("pre-tool-use.sh", [0, 2, 0, 1])
        self.assertEqual(result.returncode, 2)
        self.assertEqual(ran, [1, 2])

    def test_a_refusal_first_runs_nothing_after_it(self):
        result, ran = self.run_marking("pre-tool-use.sh", [2, 0, 0])
        self.assertEqual((result.returncode, ran), (2, [1]))

    def test_an_earlier_exit_1_does_not_stop_the_run_but_is_overridden_by_the_refusal(self):
        result, ran = self.run_marking("pre-tool-use.sh", [1, 2, 0])
        self.assertEqual((result.returncode, ran), (2, [1, 2]))

    def test_an_exit_1_never_stops_the_run(self):
        for name in DISPATCHERS:
            with self.subTest(dispatcher=name):
                result, ran = self.run_marking(name, [1, 0, 3, 0])
                self.assertEqual(ran, [1, 2, 3, 4])
                self.assertEqual(result.returncode, 1)

    def test_a_pre_tool_use_run_with_no_failure_runs_every_script(self):
        result, ran = self.run_marking("pre-tool-use.sh", [0, 0, 0])
        self.assertEqual((result.returncode, ran), (0, [1, 2, 3]))

    def test_first_non_zero_wins_when_there_is_no_refusal(self):
        for name in DISPATCHERS:
            with self.subTest(dispatcher=name):
                shutil.rmtree(self.hooks / DISPATCHERS[name], ignore_errors=True)
                self.assertEqual(self.run_dispatcher(name, [0, 3, 1]).returncode, 3)

    def test_all_zero_is_zero(self):
        shutil.rmtree(self.hooks / "stop", ignore_errors=True)
        self.assertEqual(self.run_dispatcher("stop.sh", [0, 0]).returncode, 0)

    def test_stop_blocks_without_stop_hook_active(self):
        for payload in ("{}", '{"stop_hook_active": false}'):
            with self.subTest(payload=payload):
                shutil.rmtree(self.hooks / "stop", ignore_errors=True)
                result = self.run_dispatcher("stop.sh", [2], payload)
                self.assertEqual(result.returncode, 2)

    def test_stop_hook_active_reports_but_does_not_block_again(self):
        for payload in ('{"stop_hook_active": true}', '{"stop_hook_active":true,"session_id":"s"}'):
            with self.subTest(payload=payload):
                shutil.rmtree(self.hooks / "stop", ignore_errors=True)
                result = self.run_dispatcher("stop.sh", [1, 2], payload)
                self.assertEqual(result.returncode, 0)
                self.assertIn("msg-2", result.stderr)

    def test_an_autopilot_continuation_survives_stop_hook_active(self):
        # ADR-0089: stop-check owns the loop caps, so its block is the one that is kept.
        for payload in ('{"stop_hook_active": true}', '{"stop_hook_active":true,"session_id":"s"}'):
            with self.subTest(payload=payload):
                shutil.rmtree(self.hooks / "stop", ignore_errors=True)
                _stub(self.hooks / "stop" / "01-s.sh", 2, "msg-other")
                _stub(self.hooks / "stop" / "98-autopilot-continue.sh", 2, "[DEVTEAM:AUTOPILOT] go on")
                result = subprocess.run(
                    ["bash", str(self.hooks / "stop.sh")], input=payload, capture_output=True, text=True, cwd=self.work
                )
                self.assertEqual(result.returncode, 2)
                self.assertIn("[DEVTEAM:AUTOPILOT] go on", result.stderr)

    def test_another_script_named_like_it_does_not_keep_a_block_past_stop_hook_active(self):
        shutil.rmtree(self.hooks / "stop", ignore_errors=True)
        _stub(self.hooks / "stop" / "97-autopilot-continue.sh", 2, "msg-impostor")
        result = subprocess.run(
            ["bash", str(self.hooks / "stop.sh")], input='{"stop_hook_active": true}', capture_output=True, text=True, cwd=self.work
        )
        self.assertEqual(result.returncode, 0)

    def test_stop_hook_active_does_not_hide_other_failures(self):
        result = self.run_dispatcher("stop.sh", [1], '{"stop_hook_active": true}')
        self.assertEqual(result.returncode, 1)

    def test_stop_payload_temp_file_honours_tmpdir(self):
        self.assertIn('"${TMPDIR:-/tmp}/devteam-stop-payload', (HOOKS / "stop.sh").read_text())


#: Where each provider's Stop and PreCompact events land, or None for a provider that cannot run
#: a workflow session at all. A provider added to ALL_PROVIDERS with no entry fails below.
def _session_close_wiring():
    import codex_hooks_merge
    from devteam import hooks

    return {"claude": dict(hooks.EVENTS), "codex": dict(codex_hooks_merge.SCRIPTS), "opencode": None}


@requires_bash()
class UnattendedRunTest(unittest.TestCase):
    """ADR-0073: a workflow session must end on its result marker, so no hook may hold it open."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.hooks = self.tmp / "hooks"
        self.hooks.mkdir()
        shutil.copy(HOOKS / "stop.sh", self.hooks / "stop.sh")
        _stub(self.hooks / "stop" / "00b-bookkeeping.sh", 2, "msg-bookkeeping")
        _stub(self.hooks / "stop" / "01-session-summary.sh", 2, "msg-summary")
        _stub(self.hooks / "stop" / "03-lint.sh", 1, "msg-lint")
        self.work = self.tmp / "work"
        self.work.mkdir()

    def stop(self, unattended):
        env = {k: v for k, v in os.environ.items() if k != "DEVTEAM_UNATTENDED_RUN"}
        if unattended is not None:
            env["DEVTEAM_UNATTENDED_RUN"] = unattended
        return subprocess.run(
            ["bash", str(self.hooks / "stop.sh")], input="{}", capture_output=True, text=True, cwd=self.work, env=env
        )

    def test_an_unattended_stop_runs_only_the_bookkeeping_tier_and_never_blocks(self):
        result = self.stop("1")
        self.assertEqual(result.returncode, 0)
        self.assertIn("msg-bookkeeping", result.stderr)
        self.assertNotIn("msg-summary", result.stderr)
        self.assertNotIn("msg-lint", result.stderr)

    def test_an_attended_stop_still_blocks(self):
        for value in (None, "", "0", "true"):
            with self.subTest(value=value):
                result = self.stop(value)
                self.assertEqual(result.returncode, 2)
                self.assertIn("msg-summary", result.stderr)

    def test_pre_compact_prepares_an_attended_checkpoint_and_skips_unattended_workflows(self):
        git = shutil.which("git")
        if not git:
            self.skipTest("git is not installed")
        subprocess.run([git, "init", "-q", str(self.work)], check=True)
        state = self.tmp / "checkpoint-state"
        dta = self.work / ".dev-team-agents"
        dta.mkdir()
        (dta / "state-dir").write_text(str(state) + "\n", encoding="utf-8")
        env = {k: v for k, v in os.environ.items() if k != "DEVTEAM_UNATTENDED_RUN"}
        env["DEVTEAM_PROVIDER"] = "codex"
        script = ["bash", str(HOOKS / "pre-compact.sh")]
        payload = json.dumps({"session_id": "attended", "cwd": str(self.work), "hook_event_name": "PreCompact"})
        attended = subprocess.run(script, input=payload, capture_output=True, text=True, cwd=self.work, env=env)
        self.assertEqual(attended.returncode, 0, attended.stderr)
        self.assertEqual(len(list((state / ".compact-checkpoints").glob("*.json"))), 1)
        env["DEVTEAM_UNATTENDED_RUN"] = "1"
        unattended = subprocess.run(script, input=payload.replace("attended", "unattended"), capture_output=True, text=True, cwd=self.work, env=env)
        self.assertEqual(unattended.returncode, 0, unattended.stderr)
        self.assertEqual(len(list((state / ".compact-checkpoints").glob("*.json"))), 1)

    def test_every_provider_has_a_wiring_case(self):
        self.assertEqual(set(_session_close_wiring()), set(ALL_PROVIDERS))

    def test_every_provider_that_runs_workflows_reaches_the_guarded_dispatchers(self):
        from devteam import headless

        launch = headless._load()["providers"]
        wiring = _session_close_wiring()
        for provider in ALL_PROVIDERS:
            with self.subTest(provider=provider):
                entry = launch.get(provider)
                runs_workflows = entry is not None and entry.get("shell") is not False
                if not runs_workflows:
                    self.assertIsNone(wiring[provider])
                    continue
                self.assertEqual(wiring[provider]["Stop"], "stop.sh")
                self.assertEqual(wiring[provider]["PreCompact"], "pre-compact.sh")


def _payload(provider, command):
    """The Bash call as each provider's hook (or, for opencode, its plugin) spells it."""
    return {
        "claude": {"tool_name": "Bash", "tool_input": {"command": command, "description": "x"}},
        "codex": {"tool_name": "Bash", "tool_input": {"command": command}},
        "opencode": {"sessionID": "s", "tool": "bash", "args": {"command": command}},
        "opencode-aliased": {
            "sessionID": "s",
            "tool": "bash",
            "tool_name": "Bash",
            "tool_input": {"command": command},
            "args": {"command": command},
        },
    }[provider]


#: Ways to push a command past the 1000 characters where lib/shell-text.sh switches from bash expansions to the stream
#: (a long word, many lines and quotes, backslash escapes, a long trailing comment). Shared with the other guard tests.
LONG_PADS = {
    "one long word": lambda c: "echo " + "x" * 1500 + "; " + c,
    "many lines and quotes": lambda c: "echo 'a' \"b\"\n" * 120 + c,
    "backslash escapes": lambda c: "printf '%s\\n' \\\\ a\\ b; " * 80 + c,
    "long trailing comment": lambda c: c + " # " + "x" * 1500,
}


#: One payload spelling per provider; a provider added to ALL_PROVIDERS with no entry fails below.
PROVIDER_PAYLOADS = {"claude": ["claude"], "codex": ["codex"], "opencode": ["opencode", "opencode-aliased"]}


@requires_bash()
class GuardPayloadShapeTest(unittest.TestCase):
    def setUp(self):
        self.repo = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.repo, True)
        env = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull}
        subprocess.run(["git", "init", "-q"], cwd=self.repo, env=env, check=True)

    def run_guard(self, script, shape, command):
        return subprocess.run(
            ["bash", str(HOOKS / "pre-tool-use" / script)],
            input=json.dumps(_payload(shape, command)),
            capture_output=True,
            text=True,
            cwd=self.repo,
        )

    def test_every_provider_has_a_fixture(self):
        self.assertEqual(set(PROVIDER_PAYLOADS), set(ALL_PROVIDERS))

    def test_credential_guard_refuses_a_dump_for_every_provider_shape(self):
        for provider in ALL_PROVIDERS:
            for shape in PROVIDER_PAYLOADS[provider]:
                with self.subTest(provider=provider, shape=shape):
                    result = self.run_guard("03-credential-guard.sh", shape, "cat " + CRED)
                    self.assertEqual(result.returncode, 2, result.stderr)

    def test_credential_guard_refuses_a_forced_add_for_every_provider_shape(self):
        for provider in ALL_PROVIDERS:
            for shape in PROVIDER_PAYLOADS[provider]:
                with self.subTest(provider=provider, shape=shape):
                    result = self.run_guard("03-credential-guard.sh", shape, "git add -f " + CRED)
                    self.assertEqual(result.returncode, 2, result.stderr)

    def test_credential_guard_allows_an_ordinary_command_for_every_provider_shape(self):
        for provider in ALL_PROVIDERS:
            for shape in PROVIDER_PAYLOADS[provider]:
                with self.subTest(provider=provider, shape=shape):
                    self.assertEqual(self.run_guard("03-credential-guard.sh", shape, "ls -la").returncode, 0)

    def test_full_suite_guard_blocks_an_untouched_full_run_for_every_provider_shape(self):
        for provider in ALL_PROVIDERS:
            for shape in PROVIDER_PAYLOADS[provider]:
                with self.subTest(provider=provider, shape=shape):
                    result = self.run_guard("02c-full-suite-guard.sh", shape, "pytest")
                    self.assertEqual(result.returncode, 2, result.stderr)

    def test_the_autopilot_guard_lets_every_provider_shape_through_without_a_run(self):
        for provider in ALL_PROVIDERS:
            for shape in PROVIDER_PAYLOADS[provider]:
                for command in ("git push origin feat", "gh pr create", "rm -rf /tmp/x", "npm publish"):
                    with self.subTest(provider=provider, shape=shape, command=command):
                        result = self.run_guard("05b-autopilot-guard.sh", shape, command)
                        self.assertEqual((result.returncode, result.stdout, result.stderr), (0, "", ""))

    def test_the_long_pads_are_long(self):
        for name, pad in LONG_PADS.items():
            with self.subTest(pad=name):
                self.assertGreaterEqual(len(pad("ls")), 1000)

    def assert_long_verdicts(self, script, refused_commands, ordinary_command):
        for provider in ALL_PROVIDERS:
            for shape in PROVIDER_PAYLOADS[provider]:
                for command in refused_commands:
                    short = self.run_guard(script, shape, command)
                    self.assertEqual(short.returncode, 2, (shape, command, short.stderr))
                    for name, pad in LONG_PADS.items():
                        with self.subTest(provider=provider, shape=shape, pad=name, command=command):
                            long = self.run_guard(script, shape, pad(command))
                            self.assertEqual(long.returncode, 2, long.stderr)
                            self.assertEqual(long.stderr, short.stderr)
                for name, pad in LONG_PADS.items():
                    with self.subTest(provider=provider, shape=shape, pad=name, command=ordinary_command):
                        long = self.run_guard(script, shape, pad(ordinary_command))
                        self.assertEqual((long.returncode, long.stdout, long.stderr), (0, "", ""))

    def test_the_credential_guard_refuses_a_long_command_like_its_short_form(self):
        self.assert_long_verdicts("03-credential-guard.sh", ("cat " + CRED, "git add -f " + CRED), "ls -la")

    def test_the_full_suite_guard_refuses_a_long_command_like_its_short_form(self):
        self.assert_long_verdicts("02c-full-suite-guard.sh", ("pytest",), "ls -la")

    def test_a_non_shell_tool_is_ignored(self):
        payload = {"sessionID": "s", "tool": "read", "args": {"command": "cat " + CRED}}
        for script in ("03-credential-guard.sh", "02c-full-suite-guard.sh", "05b-autopilot-guard.sh"):
            result = subprocess.run(
                ["bash", str(HOOKS / "pre-tool-use" / script)],
                input=json.dumps(payload), capture_output=True, text=True, cwd=self.repo,
            )
            self.assertEqual(result.returncode, 0, script)


if __name__ == "__main__":
    unittest.main()
