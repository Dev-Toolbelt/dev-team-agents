"""Parallel runs, the guard time budget and payload handling, path resolution and delete targets.

Part of the autopilot hook tests (ADR-0089); fixtures live in autopilot_hooks_support.py.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
import unittest
from pathlib import Path

import autopilot_hooks_support as support
from autopilot_hooks_support import CASES, HOOKS, PUSH, _bash, _shapes, _shell, git, autopilot_guard
from devteam_support import REPO_ROOT, requires_bash
from autopilot_cli_support import SESSION

from devteam import autopilot, hooks, project, providers
from devteam.errors import DevteamError


class ParallelGuardTest(support.HookCase):
    """The guard binds `start` to the session that runs it and keeps each run's verbs to its own session."""

    GUARD = "pre-tool-use/05b-autopilot-guard.sh"
    OTHER = "sess-b"
    SUBAGENT_MARKS = support.SUBAGENT_MARKS

    def as_session(self, payload, session):
        return dict(payload, session_id=session, sessionID=session)

    def worktree(self, name):
        git(self.root, "checkout", "-q", autopilot.base_branch(self.root))
        path = self.tmp / "wt-{}".format(name)
        git(self.root, "worktree", "add", "-q", "-b", "par/" + name, str(path))
        return path

    def two_runs(self):
        """A run per worktree: SESSION's in wt-a, OTHER's in wt-b, each started through the guard's own claim."""
        runs = {}
        for session, name in ((SESSION, "a"), (self.OTHER, "b")):
            path = self.worktree(name)
            self.assertTrue(self.arm(session=session)["armed"])
            result = self.run_hook(self.GUARD, self.as_session(
                _shell("claude", "devteam autopilot start --path {} --plan docs/plan.md --command sprint --step a --json".format(path)),
                session), cwd=self.root)
            self.assertEqual((result.returncode, result.stderr), (0, ""))
            runs[session] = (path, autopilot.start(path, "docs/plan.md", "sprint", steps=("a",), now=self.t0)["run"])
        return runs

    def test_the_guard_stamps_a_claim_on_the_sessions_own_start_on_every_provider_and_shape(self):
        for provider, shape in _shapes():
            with self.subTest(shape=shape):
                self.assertTrue(self.arm()["armed"])
                payload = _shell(shape, "devteam autopilot start --plan docs/plan.md --command sprint --step a --json")
                result = self.run_hook(self.GUARD, payload, provider, cwd=self.root)
                self.assertEqual((result.returncode, result.stderr), (0, ""))
                (armed,) = [a for _p, a in self.armings() if a["session_id"] == SESSION]
                self.assertEqual(armed["claim"]["path"], autopilot.checkout_top(self.root))
                run = autopilot.start(self.root, "docs/plan.md", "sprint", steps=("a",), now=int(time.time()))["run"]
                autopilot.end(self.root, run_id=run["run_id"], now=int(time.time()))

    def test_a_start_from_a_sub_agent_or_without_a_session_is_denied_and_claims_nothing(self):
        command = "devteam autopilot start --plan docs/plan.md --command sprint --step a --json"
        for provider, shape in _shapes():
            self.assertTrue(self.arm()["armed"])
            with self.subTest(shape=shape, case="sub-agent"):
                payload = dict(_shell(shape, command), **self.SUBAGENT_MARKS[provider])
                result = self.run_hook(self.GUARD, payload, provider, cwd=self.root)
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertIn("from a sub-agent", result.stderr)
            with self.subTest(shape=shape, case="no session"):
                payload = {k: v for k, v in _shell(shape, command).items() if k not in ("session_id", "sessionID")}
                self.assertEqual(self.run_hook(self.GUARD, payload, provider, cwd=self.root).returncode, 2)
            with self.subTest(shape=shape, case="not claimed"):
                (armed,) = [a for _p, a in self.armings()]
                self.assertNotIn("claim", armed)
                self.assertEqual(self.reason(autopilot.start, self.root, "docs/plan.md", "sprint", steps=("a",),
                                             now=self.t0)[0], "not_claimed")

    def test_the_claim_is_stamped_only_when_nothing_else_refuses_the_call(self):
        from unittest import mock
        self.assertTrue(self.arm()["armed"])
        payload = dict(_shell("claude", "devteam autopilot start --plan docs/plan.md --command sprint --step a --json"),
                       cwd=str(self.root))
        with mock.patch.object(autopilot_guard, "_owner_refusal", return_value=("end", "that is refused")):
            reason = autopilot_guard.pre_tool(str(self.root), payload)
        self.assertIn("that is refused", reason)
        (armed,) = [a for _p, a in self.armings()]
        self.assertNotIn("claim", armed)
        self.assertEqual(autopilot_guard.pre_tool(str(self.root), payload), "")
        (armed,) = [a for _p, a in self.armings()]
        self.assertEqual(armed["claim"]["path"], autopilot.checkout_top(self.root))

    def test_a_start_from_a_session_that_is_not_armed_claims_nothing(self):
        result = self.run_hook(self.GUARD, _shell("claude", "devteam autopilot start --plan p.md --command sprint --step a"),
                               cwd=self.root)
        self.assertEqual((result.returncode, result.stderr), (0, ""))
        self.assertEqual(self.armings(), [])

    def test_another_sessions_run_is_never_driven_on_every_provider_and_shape(self):
        runs = self.two_runs()
        (_path_a, run_a), (_path_b, run_b) = runs[SESSION], runs[self.OTHER]
        commands = ("devteam autopilot end --run {} --reason stopped", "devteam autopilot push --run {}",
                    "devteam autopilot wait --run {}", "devteam autopilot step 1 --status done --run {}",
                    "devteam autopilot defer --kind question --question q --run {}", "devteam autopilot note D-001 --run {}",
                    "devteam autopilot park 1 --entry D-001 --run {}", "devteam autopilot merge x --run {}",
                    "devteam autopilot draft-pr --run {}")
        for provider, shape in _shapes():
            for template in commands:
                with self.subTest(shape=shape, command=template, case="named run of another session"):
                    payload = _shell(shape, template.format(run_b["run_id"]))
                    result = self.run_hook(self.GUARD, payload, provider, cwd=self.root)
                    self.assertEqual(result.returncode, 2, result.stderr)
                    self.assertIn("other than the run's", result.stderr)
                with self.subTest(shape=shape, command=template, case="worktree of another session"):
                    payload = self.as_session(_shell(shape, template.format(run_a["run_id"])), self.OTHER)
                    self.assertEqual(self.run_hook(self.GUARD, payload, provider, cwd=self.root).returncode, 2)
            with self.subTest(shape=shape, case="own run"):
                for template in commands[:3]:
                    result = self.run_hook(self.GUARD, _shell(shape, template.format(run_a["run_id"])), provider, cwd=self.root)
                    self.assertEqual((result.returncode, result.stderr), (0, ""))
            with self.subTest(shape=shape, case="own run found by its worktree"):
                payload = _shell(shape, "devteam autopilot wait --path {}".format(runs[SESSION][0]))
                self.assertEqual(self.run_hook(self.GUARD, payload, provider, cwd=self.root).returncode, 0)
                payload = self.as_session(payload, self.OTHER)
                self.assertEqual(self.run_hook(self.GUARD, payload, provider, cwd=self.root).returncode, 2)

    def test_a_sub_agent_never_drives_a_run_and_a_call_without_a_session_neither(self):
        runs = self.two_runs()
        run_a = runs[SESSION][1]
        for provider, shape in _shapes():
            for template in ("devteam autopilot end --run {}", "devteam autopilot step 1 --status done --run {}"):
                with self.subTest(shape=shape, command=template, case="sub-agent"):
                    payload = dict(_shell(shape, template.format(run_a["run_id"])), **self.SUBAGENT_MARKS[provider])
                    result = self.run_hook(self.GUARD, payload, provider, cwd=self.root)
                    self.assertEqual(result.returncode, 2, result.stderr)
                    self.assertIn("from a sub-agent", result.stderr)
                with self.subTest(shape=shape, command=template, case="no session"):
                    payload = {k: v for k, v in _shell(shape, template.format(run_a["run_id"])).items()
                               if k not in ("session_id", "sessionID")}
                    self.assertEqual(self.run_hook(self.GUARD, payload, provider, cwd=self.root).returncode, 2)

    def test_a_refusal_is_logged_on_the_run_of_the_session_that_made_the_call(self):
        runs = self.two_runs()
        for provider in providers.ALL_PROVIDERS:
            for session, other in ((SESSION, self.OTHER), (self.OTHER, SESSION)):
                with self.subTest(provider=provider, session=session):
                    before = {s: len(self.entries(runs[s][1])) for s in runs}
                    payload = self.as_session(_bash(provider, "git push origin x-{}-{}".format(provider, session)), session)
                    result = self.run_hook(self.GUARD, payload, provider, cwd=runs[session][0])
                    self.assertEqual(result.returncode, 2, result.stderr)
                    self.assertEqual(len(self.entries(runs[session][1])), before[session] + 1)
                    self.assertEqual(len(self.entries(runs[other][1])), before[other])


    def test_a_repeated_run_or_path_an_unknown_run_a_cd_or_a_foreign_path_is_refused(self):
        runs = self.two_runs()
        (path_a, run_a), (path_b, run_b) = runs[SESSION], runs[self.OTHER]
        outside = self.tmp / "elsewhere"
        outside.mkdir()
        refused = {
            "repeated --run (victim last)": "devteam autopilot end --run ap-20200101-000000-abcd --run {b} --reason stopped",
            "repeated --run (victim first)": "devteam autopilot end --run {b} --run {a} --reason stopped",
            "repeated --path": "devteam autopilot end --path {a_path} --path {b_path}",
            "unknown --run": "devteam autopilot end --run ap-20200101-000000-abcd",
            "cd in the same line": "cd {b_path} && devteam autopilot end",
            "pushd in the same line": "pushd {b_path} >/dev/null; devteam autopilot end",
            "env -C": "env -C {b_path} devteam autopilot end",
            "--path outside the project": "devteam autopilot end --path {outside}",
            "--path outside, wait": "devteam autopilot wait --path {outside}",
        }
        values = {"a": run_a["run_id"], "b": run_b["run_id"], "a_path": path_a, "b_path": path_b, "outside": outside}
        for provider, shape in _shapes():
            for case, template in refused.items():
                with self.subTest(shape=shape, case=case):
                    result = self.run_hook(self.GUARD, _shell(shape, template.format(**values)), provider, cwd=self.root)
                    self.assertEqual(result.returncode, 2, result.stderr)
                    self.assertTrue(result.stderr.startswith("[DEVTEAM:AUTOPILOT] Refused: `devteam autopilot"), result.stderr)
            with self.subTest(shape=shape, case="own run, one --run"):
                result = self.run_hook(self.GUARD, _shell(shape, "devteam autopilot wait --run {}".format(run_a["run_id"])),
                                       provider, cwd=self.root)
                self.assertEqual((result.returncode, result.stderr), (0, ""))
            with self.subTest(shape=shape, case="own worktree, absolute --path"):
                result = self.run_hook(self.GUARD, _shell(shape, "devteam autopilot wait --path {}".format(path_a)),
                                       provider, cwd=self.root)
                self.assertEqual((result.returncode, result.stderr), (0, ""))

    def test_a_start_that_repeats_path_or_leaves_the_project_or_follows_a_cd_is_refused_and_claims_nothing(self):
        outside = self.tmp / "elsewhere"
        outside.mkdir()
        base = "devteam autopilot start --plan docs/plan.md --command sprint --step a --json"
        for provider, shape in _shapes():
            self.assertTrue(self.arm()["armed"])
            for case, command in (("repeated --path", base + " --path {0} --path {0}".format(self.root)),
                                  ("--path outside", base + " --path {}".format(outside)),
                                  ("cd first", "cd {} && {}".format(self.root, base))):
                with self.subTest(shape=shape, case=case):
                    result = self.run_hook(self.GUARD, _shell(shape, command), provider, cwd=self.root)
                    self.assertEqual(result.returncode, 2, result.stderr)
                    (armed,) = [a for _p, a in self.armings()]
                    self.assertNotIn("claim", armed)


    RUNTIME_BUILT = {
        "variable holds the option": "R=--run; devteam autopilot end $R {b}",
        "ANSI-C quoted option": "devteam autopilot end $'--run' {b}",
        "ANSI-C quoted --path": "devteam autopilot end $'--path' {b_path}",
        "variable in a path": "P={b_path}; devteam autopilot wait --path $P",
        "command substitution": "devteam autopilot end --run $(echo {b})",
        "backtick substitution": "devteam autopilot end --run `echo {b}`",
        "env -iC": "env -iC {b_path} devteam autopilot end",
        "sudo -D": "sudo -D {b_path} devteam autopilot end",
        "variables build the program": "a=c; b=d; $a$b {b_path}; devteam autopilot end",
        "joined by &&": "devteam autopilot wait && echo done",
        "joined by ||": "devteam autopilot wait || echo failed",
        "joined by a pipe": "devteam autopilot wait --json | cat",
        "joined by a newline": "echo go\ndevteam autopilot wait --json",
        "backgrounded": "devteam autopilot wait --json &",
        "inside bash -c": "bash -c 'devteam autopilot wait --json'",
        "inside eval": "eval 'devteam autopilot wait --json'",
        "a subshell": "(devteam autopilot wait --json)",
    }
    PLAIN = (
        "devteam autopilot wait --json 2>&1", "devteam autopilot wait --json >/dev/null 2>&1",
        "devteam autopilot wait --path {a_path} --json", "DEVTEAM_X=1 devteam autopilot wait --json",
        "devteam autopilot defer --kind question --question \"Push; or not?\" --json",
        "devteam autopilot step 1 --status done \\\n  --json",
    )

    def test_a_run_owned_verb_built_at_run_time_or_joined_to_another_command_is_refused_on_every_provider_and_shape(self):
        runs = self.two_runs()
        values = {"b": runs[self.OTHER][1]["run_id"], "b_path": runs[self.OTHER][0], "a_path": runs[SESSION][0]}
        for provider, shape in _shapes():
            for case, template in self.RUNTIME_BUILT.items():
                with self.subTest(shape=shape, case=case):
                    result = self.run_hook(self.GUARD, _shell(shape, template.format(**values)), provider, cwd=self.root)
                    self.assertEqual(result.returncode, 2, result.stderr)
                    self.assertTrue(result.stderr.startswith("[DEVTEAM:AUTOPILOT] Refused: `devteam autopilot"), result.stderr)
                    self.assertIn("one plain command, with literal arguments and an absolute --path", result.stderr)
            for command in self.PLAIN:
                with self.subTest(shape=shape, case="plain", command=command):
                    result = self.run_hook(self.GUARD, _shell(shape, command.format(**values)), provider, cwd=self.root)
                    self.assertEqual((result.returncode, result.stderr), (0, ""))

    def test_a_start_built_at_run_time_or_joined_to_another_command_is_refused_and_claims_nothing(self):
        base = "devteam autopilot start --plan docs/plan.md --command sprint --step a --json"
        cases = {
            "variable holds the option": "R=--path; " + base + " $R /tmp",
            "ANSI-C quoted option": base + " $'--path' /tmp",
            "env -iC": "env -iC /tmp " + base,
            "sudo -D": "sudo -D /tmp " + base,
            "variables build the cd": "a=c; b=d; $a$b /tmp; " + base,
            "joined by &&": "echo go && " + base,
            "joined by a pipe": base + " | cat",
            "inside bash -c": "bash -c '" + base + "'",
        }
        for provider, shape in _shapes():
            self.assertTrue(self.arm()["armed"])
            for case, command in cases.items():
                with self.subTest(shape=shape, case=case):
                    result = self.run_hook(self.GUARD, _shell(shape, command), provider, cwd=self.root)
                    self.assertEqual(result.returncode, 2, result.stderr)
                    self.assertIn("one plain command, with literal arguments and an absolute --path", result.stderr)
                    (armed,) = [a for _p, a in self.armings()]
                    self.assertNotIn("claim", armed)


@requires_bash()
class GuardFixtureCase(support.HookCase):
    """Fixture copies of the hooks and the guard under the test's temp directory, and a driver that runs ``main``."""

    GUARD = "pre-tool-use/05b-autopilot-guard.sh"
    REAL = REPO_ROOT / "scripts" / "lib" / "autopilot_guard.py"
    BUSY = '''
_real_pre_tool = pre_tool


def pre_tool(root, payload):
    import time
    until = time.monotonic() + 60
    while time.monotonic() < until:
        pass
    return _real_pre_tool(root, payload)
'''
    #: A pattern that backtracks for hours and never lets go of the interpreter.
    STUCK_IN_RE = '''
_real_pre_tool = pre_tool


def pre_tool(root, payload):
    import re as _re
    _re.match(r"(a+)+$", "a" * 80 + "b")
    return _real_pre_tool(root, payload)
'''
    SLOW_THEN_JUDGE = '''
_real_pre_tool = pre_tool


def pre_tool(root, payload):
    import time
    time.sleep(1.2)
    return _real_pre_tool(root, payload)
'''
    SLOW_STOP = '''
_real_stop = stop


def stop(root, payload):
    import time
    time.sleep(0.8)
    return _real_stop(root, payload)
'''
    CRASHES = '\nraise ImportError("the guard cannot load")\n'
    NO_REFUSAL_TEXT = '\ndef _timed_out(root):\n    return 0\n'

    def fixture(self, append="", budget=None):
        """A copy of the hooks and the guard under this test's temp directory, with ``append`` added to the guard."""
        base = self.tmp / "fixture-{}".format(len(list(self.tmp.glob("fixture-*"))))
        (base / "scripts" / "lib").mkdir(parents=True)
        shutil.copytree(HOOKS, base / "scripts" / "hooks", ignore=shutil.ignore_patterns("__pycache__"))
        # Everything else the hooks reach from scripts/ is the real thing, linked in; only the guard is a copy.
        for entry in (REPO_ROOT / "scripts" / "lib").iterdir():
            if entry.name not in ("autopilot_guard.py", "__pycache__"):
                (base / "scripts" / "lib" / entry.name).symlink_to(entry, target_is_directory=entry.is_dir())
        for entry in (REPO_ROOT / "scripts").iterdir():
            if entry.name not in ("hooks", "lib") and not (base / "scripts" / entry.name).exists():
                (base / "scripts" / entry.name).symlink_to(entry, target_is_directory=entry.is_dir())
        source = self.REAL.read_text(encoding="utf-8")
        if budget is not None:
            changed = source.replace("PRE_TOOL_BUDGET = 5.0", "PRE_TOOL_BUDGET = {!r}".format(budget))
            self.assertNotEqual(changed, source, "the budget constant is no longer `PRE_TOOL_BUDGET = 5.0`")
            source = changed
        # The edit goes before the `__main__` block, which runs `main` as soon as it is reached.
        entry = '\nif __name__ == "__main__":'
        self.assertEqual(source.count(entry), 1)
        head, tail = source.split(entry)
        (base / "scripts" / "lib" / "autopilot_guard.py").write_text(head + append + entry + tail, encoding="utf-8")
        return base

    def direct(self, base, budget, payload=None, settle=0.0, mode="pre-tool", root=None, raw=None, before=""):
        """Run the fixture guard's ``main`` in its own process with ``budget``; ``settle`` keeps it alive afterwards.

        ``raw`` is the text sent on stdin instead of ``payload``; ``before`` is code run in the driver, with the guard
        module bound to ``g``, before ``main`` (a stream's encoding, a stand-in for ``pre_tool``)."""
        driver = self.tmp / "driver.py"
        driver.write_text(
            "import sys, time\nsys.path.insert(0, {lib!r})\nimport autopilot_guard as g\n{before}\n"
            "status = g.main(['g', {mode!r}, {root!r}], budget={budget!r})\n"
            "time.sleep({settle!r})\nsys.stdout.write('after\\n')\nsys.stdout.flush()\nsys.exit(status)\n".format(
                lib=str(base / "scripts" / "lib"), mode=mode, root=str(root or self.root), budget=budget, settle=settle,
                before=before),
            encoding="utf-8")
        started = time.monotonic()
        text = raw if raw is not None else json.dumps(payload or _bash("claude", "ls"))
        result = subprocess.run([sys.executable, "-I", str(driver)], input=text, capture_output=True, text=True, timeout=60)
        return result, time.monotonic() - started

    def assert_no_dump(self, *streams):
        for text in streams:
            for marker in ("Timeout (", "most recent call", "Thread 0x", "File \""):
                self.assertNotIn(marker, text)


class GuardBudgetTest(GuardFixtureCase):
    """`pre-tool` has a time budget; past it the call is refused (05b) and the stack dump is never shown."""

    def test_a_slow_judgement_ends_with_the_dump_on_stdout_and_no_refusal_text(self):
        result, took = self.direct(self.fixture(self.BUSY), 0.3)
        self.assertTrue(result.stdout.startswith("Timeout ("), result.stdout[:200])
        self.assertEqual(result.returncode, 1)
        self.assertNotIn("Refused", result.stdout)
        self.assertNotIn("after", result.stdout)
        self.assertLess(took, 20)

    def test_a_judgement_stuck_inside_a_regular_expression_is_ended_too(self):
        result, took = self.direct(self.fixture(self.STUCK_IN_RE), 0.3)
        self.assertTrue(result.stdout.startswith("Timeout ("), result.stdout[:200])
        self.assertEqual(result.returncode, 1)
        self.assertLess(took, 20)

    def test_a_judgement_inside_the_budget_is_never_cut_after_the_budget_has_passed(self):
        result, _took = self.direct(self.fixture(), 0.6, settle=1.5)
        self.assertEqual((result.returncode, result.stdout), (0, "after\n"))

    def test_only_the_pre_tool_mode_has_a_budget(self):
        result, _took = self.direct(self.fixture(self.SLOW_STOP), 0.2, mode="stop", payload={"session_id": "other"})
        self.assertEqual((result.returncode, result.stdout), (0, "after\n"))

    def test_the_timed_out_mode_prints_the_refusal_and_never_a_dump(self):
        result, _took = self.direct(self.fixture(), 0.3, mode="timed-out", root="")
        self.assertEqual(result.returncode, 0)
        self.assertIn("could not be checked in time (the guard stopped after 5 seconds)", result.stdout)
        self.assert_no_dump(result.stdout, result.stderr)

    def test_through_the_hook_a_timeout_is_a_refusal_and_the_dump_is_never_shown(self):
        self.started()
        hooks = self.fixture(self.BUSY, budget=0.4) / "scripts" / "hooks"
        for provider, shape in _shapes():
            with self.subTest(shape=shape):
                result = self.run_hook(self.GUARD, _shell(shape, PUSH), provider, hooks=hooks)
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertIn("could not be checked in time", result.stderr)
                self.assertIn("(the guard stopped after 0.4 seconds)", result.stderr)
                self.assertEqual(result.stdout, "")
                self.assert_no_dump(result.stdout, result.stderr)

    def test_through_the_hook_a_call_stuck_in_a_regular_expression_is_refused_too(self):
        self.started()
        hooks = self.fixture(self.STUCK_IN_RE, budget=0.4) / "scripts" / "hooks"
        result = self.run_hook(self.GUARD, _shell("claude", PUSH), hooks=hooks)
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("could not be checked in time", result.stderr)
        self.assert_no_dump(result.stdout, result.stderr)

    def test_a_timed_out_call_in_an_active_run_is_logged(self):
        run = self.started()
        hooks = self.fixture(self.BUSY, budget=0.4) / "scripts" / "hooks"
        self.assertEqual(self.entries(run), [])
        result = self.run_hook(self.GUARD, _shell("claude", PUSH), hooks=hooks)
        self.assertEqual(result.returncode, 2, result.stderr)
        entries = self.entries(run)
        self.assertEqual([e["kind"] for e in entries], ["blocked-tool"])
        self.assertIn("git push", entries[0]["question"])

    def test_a_timed_out_call_with_no_run_is_refused_and_logs_nothing(self):
        hooks = self.fixture(self.BUSY, budget=0.4) / "scripts" / "hooks"
        result = self.run_hook(self.GUARD, _shell("claude", "devteam autopilot arm"), hooks=hooks)
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("could not be checked in time", result.stderr)
        self.assert_no_dump(result.stdout, result.stderr)
        self.assertFalse(list(autopilot.runs_dir(self.root).glob("*/decisions.jsonl")))

    def test_a_guard_that_cannot_say_why_still_refuses_with_the_hooks_own_message(self):
        self.started()
        hooks = self.fixture(self.BUSY + self.NO_REFUSAL_TEXT, budget=0.4) / "scripts" / "hooks"
        result = self.run_hook(self.GUARD, _shell("claude", PUSH), hooks=hooks)
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("could not be checked in time", result.stderr)
        self.assertNotIn("the guard stopped after", result.stderr)
        self.assert_no_dump(result.stdout, result.stderr)

    def test_a_guard_that_crashes_at_import_lets_the_call_through(self):
        run = self.started()
        hooks = self.fixture(self.CRASHES) / "scripts" / "hooks"
        for provider, shape in _shapes():
            with self.subTest(shape=shape):
                result = self.run_hook(self.GUARD, _shell(shape, PUSH), provider, hooks=hooks)
                self.assertEqual((result.returncode, result.stdout, result.stderr), (0, "", ""))
        self.assertEqual(self.entries(run), [])

    def test_no_environment_variable_changes_the_budget(self):
        self.started()
        hooks = self.fixture(self.SLOW_THEN_JUDGE) / "scripts" / "hooks"
        names = ("PRE_TOOL_BUDGET", "DEVTEAM_PRE_TOOL_BUDGET", "DEVTEAM_AUTOPILOT_BUDGET", "DEVTEAM_GUARD_BUDGET",
                 "DEVTEAM_HOOK_TIMEOUT", "HOOK_TIMEOUT", "BUDGET", "PYTHONFAULTHANDLER", "DEVTEAM_UNATTENDED_RUN")
        result = self.run_hook(self.GUARD, _shell("claude", PUSH), hooks=hooks, env={n: "0.05" for n in names})
        # It took 1.2 s, far over the 0.05 the variables name, and was judged: the push is refused for what it is.
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertNotIn("could not be checked in time", result.stderr)
        self.assertIn("[DEVTEAM:AUTOPILOT] Logged as D-", result.stderr)
        source = self.REAL.read_text(encoding="utf-8")
        for line in source.splitlines():
            if "BUDGET" in line:
                self.assertNotRegex(line, r"environ|getenv")

    def test_the_default_budget_is_five_seconds(self):
        self.assertEqual(autopilot_guard.PRE_TOOL_BUDGET, 5.0)
        self.assertEqual(autopilot_guard.main.__defaults__, (autopilot_guard.PRE_TOOL_BUDGET,))


class GuardPayloadTest(GuardFixtureCase):
    """What the guard reads: bytes that are not UTF-8, the encoding of the python call, a refusal that cannot be
    printed, and a payload nested too deeply to parse (refused in `pre-tool` only).

    Already covered elsewhere and not repeated: a nested or non-UTF-8 hook CONFIG file is read without raising by
    `WiringTest.test_an_unreadable_or_odd_hook_config_names_nothing_and_never_raises` (a different reader, the
    wiring check); nothing before this class sent the guard a payload with such content.
    """

    # Deeper than any supported Python's JSON scanner accepts: 3.15 reads 100,000 levels, 3.9 stops at 1,000.
    NESTED = '{"tool_name":"Bash","tool_input":{"command":"git push origin feat/overnight"},"x":' + "[" * 1000000 + "]" * 1000000 + "}"

    def run_bytes(self, hooks, body, provider="claude", env=None):
        environ = {k: v for k, v in os.environ.items()
                   if k not in ("DEVTEAM_UNATTENDED_RUN", "DEVTEAM_PROVIDER", "DEVTEAM_HOOK_PAYLOAD", "CLAUDE_PROJECT_DIR")}
        environ.update(GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_SYSTEM="/dev/null", XDG_CONFIG_HOME=str(self.tmp / "xdg"))
        environ.update(CASES[provider]["env"])
        environ.update(env or {})
        done = subprocess.run(["bash", str(Path(hooks) / self.GUARD)], input=body, capture_output=True, cwd=str(self.root),
                              env=environ, timeout=120)
        return done.returncode, done.stdout.decode("utf-8", "replace"), done.stderr.decode("utf-8", "replace")

    def with_bad_bytes(self, payload):
        """The payload as JSON text with a value that is not UTF-8 (a latin-1 é and a stray 0xff) added to it."""
        return json.dumps(payload)[:-1].encode("utf-8") + b',"note":"caf\xe9 \xff"}'

    def test_a_payload_with_bytes_that_are_not_utf8_is_still_judged(self):
        self.started()
        for provider, shape in _shapes():
            with self.subTest(shape=shape):
                code, out, err = self.run_bytes(HOOKS, self.with_bad_bytes(_shell(shape, PUSH)), provider)
                self.assertEqual(code, 2, err)
                self.assertIn("[DEVTEAM:AUTOPILOT]", err)
                code, out, err = self.run_bytes(HOOKS, self.with_bad_bytes(_shell(shape, "git status")), provider)
                self.assertEqual((code, out, err), (0, "", ""))

    def test_bytes_that_are_not_utf8_inside_the_command_itself_are_judged_too(self):
        self.started()
        body = json.dumps(_shell("claude", "git push origin feat/XX")).encode("utf-8").replace(b"XX", b"\xff\xfe")
        code, _out, err = self.run_bytes(HOOKS, body)
        self.assertEqual(code, 2, err)

    def test_the_guard_reads_stdin_as_utf8_whatever_the_locale(self):
        self.started()
        for env in ({"LC_ALL": "C"}, {"LC_ALL": "C", "LANG": "C"}, {"LC_ALL": "POSIX"}):
            with self.subTest(env=env):
                code, _out, err = self.run_bytes(HOOKS, json.dumps(_shell("claude", "git push origin feat/caf\u00e9")).encode("utf-8"), env=env)
                self.assertEqual(code, 2, err)

    def test_both_python_calls_that_read_a_payload_ask_for_utf8(self):
        # `-I` ignores PYTHONUTF8 and a legacy code page (Windows cp1252) would read a payload with a character it
        # cannot decode as empty, so the flag is on the call itself.
        for script, call in (("lib/autopilot.sh", 'python3 -I -X utf8 "$AP_GUARD"'),
                             ("pre-tool-use/05-readonly-docs-guard.sh", 'python3 -I -X utf8 -c "$GUARD_PY"')):
            with self.subTest(script=script):
                text = (HOOKS / script).read_text(encoding="utf-8")
                self.assertIn(call, text)
                self.assertNotRegex(text, r"python3 -I (?!-X utf8)")

    def test_a_refusal_the_output_encoding_cannot_print_is_still_printed(self):
        before = ("g.pre_tool = lambda root, payload: '[DEVTEAM:AUTOPILOT] Refused: caf\\u00e9 \\udcff'\n"
                  "sys.stdout.reconfigure(encoding='ascii', errors='strict')")
        result, _took = self.direct(self.fixture(), 5.0, before=before)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("[DEVTEAM:AUTOPILOT] Refused: caf", result.stdout)
        self.assertNotIn("Traceback", result.stderr)
        self.assertTrue(result.stdout.endswith("after\n"), result.stdout)

    def test_a_payload_nested_too_deeply_is_refused_in_pre_tool(self):
        result, _took = self.direct(self.fixture(), 5.0, raw=self.NESTED)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, autopilot_guard.UNREADABLE_REASON + "\nafter\n")

    def test_a_payload_nested_too_deeply_is_refused_only_in_pre_tool(self):
        base = self.fixture()
        for mode, code in (("permission", 0), ("stop", 0), ("prime", 0), ("active", 1)):
            with self.subTest(mode=mode):
                result, _took = self.direct(base, 5.0, raw=self.NESTED, mode=mode)
                self.assertEqual((result.returncode, result.stdout), (code, "after\n"), result.stderr)

    def test_through_the_hook_a_payload_nested_too_deeply_is_refused(self):
        self.started()
        # One provider shape: the payload is two megabytes and the refusal does not depend on whose shape it is.
        code, out, err = self.run_bytes(HOOKS, self.NESTED.encode("utf-8"))
        self.assertEqual(code, 2, err)
        self.assertIn("nest too deeply", err)
        self.assertEqual(out, "")


class IsCliTest(unittest.TestCase):
    """`_is_cli` and `_realpath` survive a path that no filesystem call accepts (NUL, a lone surrogate)."""

    BAD_WORDS = ("a\x00/devteam", "\x00devteam", "/x/\x00/devteam", "\udcff/devteam", "dir\ud800/devteam", "./\udfff/devteam")

    def test_a_word_with_a_nul_or_a_lone_surrogate_is_not_the_cli(self):
        for word in self.BAD_WORDS:
            for cwd in (None, "/tmp", "/tmp/\x00x", "\udcff"):
                with self.subTest(word=word, cwd=cwd):
                    self.assertIs(autopilot_guard._is_cli(word, cwd), False)

    def test_the_plain_word_is_still_the_cli_and_another_word_is_not(self):
        self.assertTrue(autopilot_guard._is_cli("devteam", None))
        self.assertFalse(autopilot_guard._is_cli("ls", "/tmp"))
        self.assertFalse(autopilot_guard._is_cli("/nowhere/devteam", "/tmp"))

    def test_the_real_path_of_such_a_path_never_raises_and_keeps_its_last_name(self):
        # Which Python raises differs (a NUL on all, a lone surrogate from 3.13 on); where it does not, the path
        # is resolved as usual, so only "no exception, same final name, absolute" holds everywhere.
        for path in ("a\x00b", "/x/\x00/y", "\udcff", "/tmp/\ud800"):
            with self.subTest(path=path):
                resolved = autopilot_guard._realpath(path)
                self.assertTrue(os.path.isabs(resolved))
                self.assertEqual(os.path.basename(resolved), os.path.basename(path))
        self.assertEqual(autopilot_guard._realpath("a\x00b"), os.path.abspath("a\x00b"))

    def test_a_ordinary_path_is_resolved_as_before(self):
        self.assertEqual(autopilot_guard._realpath("/tmp/.."), os.path.realpath("/tmp/.."))

    def test_resolves_tells_a_path_realpath_raises_on_from_one_it_does_not(self):
        from unittest import mock

        with mock.patch.object(os.path, "realpath", side_effect=ValueError("embedded null byte")):
            self.assertFalse(autopilot_guard._resolves("a"))
        self.assertTrue(autopilot_guard._resolves("/tmp/.."))


class UnresolvablePathTest(unittest.TestCase):
    """A path `realpath` cannot resolve never turns a refusal into an allowance: it may run through a link."""

    def setUp(self):
        import tempfile

        self.tmp = Path(tempfile.mkdtemp(prefix="devteam-unresolvable-")).resolve()
        self.addCleanup(shutil.rmtree, str(self.tmp), ignore_errors=True)
        self.wt = self.tmp / "wt"
        self.outside = self.tmp / "outside"
        (self.outside / "victim").mkdir(parents=True)
        self.wt.mkdir()
        os.symlink(str(self.outside), str(self.wt / "link"))
        self.ctx = {"worktrees": [str(self.wt)], "cwd": str(self.wt)}

    def raising(self):
        """`os.path.realpath` as a Python that raises on a lone surrogate or a NUL, whatever the running one does."""
        from unittest import mock

        real = os.path.realpath

        def fake(path, *args, **kwargs):
            if "\ud800" in str(path) or "\x00" in str(path):
                raise ValueError("embedded null byte")
            return real(path, *args, **kwargs)

        return mock.patch.object(os.path, "realpath", fake)

    def test_a_recursive_delete_of_such_a_target_is_refused(self):
        with self.raising():
            self.assertIsNotNone(autopilot_guard._destructive("rm -rf link/x\ud800", self.ctx))
            self.assertIsNotNone(autopilot_guard._destructive("rm -rf build/\x00", self.ctx))
            self.assertIsNone(autopilot_guard._destructive("rm -rf build", self.ctx))

    def test_the_real_input_through_a_link_out_of_the_worktree_is_refused(self):
        command = "rm -rf link/{victim,\ud800}"
        run = {"worktree": str(self.wt)}
        with self.raising():
            self.assertIsNotNone(autopilot_guard.classify(command, run, cwd=str(self.wt)))
        self.assertIsNotNone(autopilot_guard.classify(command, run, cwd=str(self.wt)))
        self.assertTrue((self.outside / "victim").is_dir())

    def test_such_a_path_is_a_git_internal_one(self):
        with self.raising():
            self.assertTrue(autopilot_guard._git_internal("link/x\ud800", [], cwd=str(self.wt)))
            self.assertFalse(autopilot_guard._git_internal("src/a.txt", [], cwd=str(self.wt)))

    def test_such_a_path_is_a_record_path(self):
        from unittest import mock

        runs = self.tmp / "autopilot-runs"
        with self.raising(), mock.patch.object(autopilot_guard.autopilot, "runs_dir", return_value=runs):
            self.assertTrue(autopilot_guard._record_path("x\ud800", str(self.tmp), str(self.wt)))
            self.assertFalse(autopilot_guard._record_path("src/a.txt", str(self.tmp), str(self.wt)))

    def test_the_always_on_rules_still_judge_a_command_that_carries_such_a_path(self):
        command = "devteam autopilot arm; rm -rf link/\ud800"
        with self.raising():
            self.assertIsNotNone(autopilot_guard.always_on("shell", _bash("claude", command)))


class RecordPathThroughALinkTest(support.AutopilotCase):
    """No mocks: a real bound project and a real link into its run records. The guard fails closed when the project
    file is malformed, because the record directories can then no longer be located by asking the project."""

    def setUp(self):
        super().setUp()
        self.records = autopilot.runs_dir(self.root)
        (self.records / "armed").mkdir(parents=True)
        self.link = self.tmp / "innocent"
        os.symlink(str(self.records), str(self.link))
        self.target = str(self.link / "armed" / "x.json")
        self.ordinary = str(self.root / "src" / "a.py")

    def test_a_link_into_the_records_is_a_record_path(self):
        self.assertTrue(autopilot_guard._record_path(self.target, str(self.root), str(self.tmp)))
        self.assertFalse(autopilot_guard._record_path(self.ordinary, str(self.root), str(self.tmp)))

    def test_a_malformed_project_file_still_refuses_a_link_into_the_records(self):
        for text in ("{", '{"schema": 1, "layout": "x"}', '{"schema": 1, "layout": 2}'):
            with self.subTest(project_file=text):
                project.project_file(self.root).write_text(text, encoding="utf-8")
                with self.assertRaises((DevteamError, OSError, ValueError)):
                    autopilot.runs_dir(self.root)
                self.assertTrue(autopilot_guard._record_path(self.target, str(self.root), str(self.tmp)))
                self.assertFalse(autopilot_guard._record_path(self.ordinary, str(self.root), str(self.tmp)))

    def edit(self, *paths, cwd=None):
        return {"tool_name": "Edit", "tool_input": {"file_path": paths[0], "edits": [{"file_path": p} for p in paths[1:]]},
                "cwd": str(cwd or self.tmp)}

    def test_a_name_that_only_case_folding_reveals_is_a_record_path(self):
        # `ſ` (U+017F) lowercases to itself and case-folds to `s`; a case-insensitive disk opens it as `s`
        # (probed on macOS APFS with a neutral directory name). Linux and NTFS were not probed.
        for name in ("autopilot-runſ", "AUTOPILOT-RUNS", "Autopilot-Runſ", "sprint-orchestrationſ", "SPRINT-ORCHESTRATIONS"):
            with self.subTest(name=name):
                path = "{}/armed/x.json".format(name)
                self.assertTrue(autopilot_guard._names_records(path))
                self.assertTrue(autopilot_guard._record_path(path, str(self.root), str(self.tmp)))
                self.assertIsNotNone(autopilot_guard.always_on("edit", self.edit(path), self.root))
        for name in ("autopilot-runsx", "my-autopilot-runs-notes", "sprint-orchestrationsx"):
            with self.subTest(name=name):
                self.assertFalse(autopilot_guard._record_path(name + "/a.json", str(self.root), str(self.tmp)))

    def test_every_name_is_checked_before_any_lookup_so_a_failing_lookup_cannot_let_a_path_through(self):
        from unittest import mock

        with mock.patch.object(autopilot_guard.autopilot, "runs_dir", side_effect=RuntimeError("lookup broke")):
            with self.assertRaises(RuntimeError):
                autopilot_guard._record_path(self.ordinary, str(self.root), str(self.tmp))
            payload = self.edit(self.ordinary, "state/autopilot-runs/armed/x.json")
            self.assertIsNotNone(autopilot_guard.always_on("edit", payload, self.root))

    def test_a_format_character_in_a_name_does_not_hide_it(self):
        for name in ("auto‌pilot-runs", "autopilot-ru‍ns", "s‎print-orchestrations", "sprint-orchestra﻿tions"):
            with self.subTest(name=ascii(name)):
                path = "{}/armed/x.json".format(name)
                self.assertTrue(autopilot_guard._names_records(path))
                self.assertTrue(autopilot_guard._record_name(path))
                self.assertIsNotNone(autopilot_guard.always_on("edit", self.edit(path), self.root))

    def test_a_session_with_no_project_root_still_judges_where_a_link_leads(self):
        for root in (None, ""):
            with self.subTest(root=root):
                self.assertTrue(autopilot_guard._record_path(self.target, root, str(self.tmp)))
                self.assertIsNotNone(autopilot_guard.always_on("edit", self.edit(self.target), root))
                self.assertFalse(autopilot_guard._record_path(self.ordinary, root, str(self.tmp)))

    def test_the_lookup_branch_is_reached_when_no_name_gives_the_path_away(self):
        self.assertIsNone(autopilot_guard.always_on("edit", self.edit(self.ordinary, "docs/plan.md"), self.root))
        project.project_file(self.root).write_text("{", encoding="utf-8")
        self.assertIsNone(autopilot_guard.always_on("edit", self.edit(self.ordinary, "docs/plan.md"), self.root))
        self.assertIsNotNone(autopilot_guard.always_on("edit", self.edit(self.target), self.root))

    def test_a_relative_path_is_also_judged_against_the_project_root(self):
        os.symlink(str(self.records), str(self.root / "innocent"))
        elsewhere = self.tmp / "elsewhere"
        elsewhere.mkdir()
        relative = os.path.join("innocent", "armed", "x.json")
        self.assertTrue(autopilot_guard._record_path(relative, str(self.root), str(elsewhere)))
        self.assertIsNotNone(autopilot_guard.always_on("edit", self.edit(relative, cwd=elsewhere), self.root))
        self.assertIsNone(autopilot_guard.always_on("edit", self.edit("src/a.py", cwd=elsewhere), self.root))


class BraceGlobDeleteTest(unittest.TestCase):
    """The shell expands braces and globs before `rm` or `find` runs: the guard judges what they expand to."""

    def setUp(self):
        import tempfile

        self.tmp = Path(tempfile.mkdtemp(prefix="devteam-brace-glob-")).resolve()
        self.addCleanup(shutil.rmtree, str(self.tmp), ignore_errors=True)
        self.wt = self.tmp / "wt"
        self.outside = self.tmp / "outside"
        self.victim = self.outside / "victim"
        self.victim.mkdir(parents=True)
        (self.wt / ".git").mkdir(parents=True)
        (self.wt / "build" / "x").mkdir(parents=True)
        (self.wt / "dist" / "a").mkdir(parents=True)
        os.symlink(str(self.outside), str(self.wt / "link"))
        os.symlink(str(self.outside), str(self.wt / "build" / "back"))
        os.symlink(".git", str(self.wt / "g"))
        (self.wt / "-x").mkdir()
        self.wt2 = self.tmp / "wt2"
        (self.wt2 / "build").mkdir(parents=True)
        (self.wt2 / ".git").write_text("gitdir: elsewhere\n")

    def verdict(self, command, worktree=None):
        worktree = worktree or self.wt
        return autopilot_guard.classify(command, {"worktree": str(worktree)}, cwd=str(worktree))

    def test_a_brace_list_with_a_target_outside_the_worktree_is_refused(self):
        # Absolute targets use forward slashes (as_posix): bash, Git Bash included, reads an unquoted `C:\Users\x` as the
        # relative word `C:Usersx`, which names nothing outside the worktree.
        v = self.victim.as_posix()
        for command in ("rm -rf {%s,b}" % v, "rm -rf {b,{c,%s}}" % v, "rm -rf {lin,zz}k/victim", "rm -rf {a,{lin,x}k}/victim",
                        "find {%s,.} -delete" % v, "rm -rf {build,~}", "rm -rf {.git,x}"):
            with self.subTest(command=command):
                self.assertIsNotNone(self.verdict(command))

    def test_a_sequence_or_an_oversized_brace_is_refused(self):
        many = ",".join(str(i) for i in range(70))
        for command in ("rm -rf {1..3}", "rm -rf build/{a,{1..3}}", "rm -rf {%s}" % many,
                        "rm -rf {a,b}{c,d}{e,f}{g,h}{i,j}{k,l}{m,n}"):
            with self.subTest(command=command[:40]):
                self.assertIsNotNone(self.verdict(command))

    def test_a_glob_in_a_directory_part_or_before_a_trailing_slash_is_refused(self):
        for command in ("rm -rf lin*/victim", "rm -rf lin?/victim", "rm -rf l[i]nk/victim", "rm -rf l[!x]nk/victim",
                        "rm -rf lin*/", "rm -rf build/*/", "find lin*/victim -delete", "find l?nk/victim -exec rm -rf {} +"):
            with self.subTest(command=command):
                self.assertIsNotNone(self.verdict(command))

    def test_a_glob_that_can_match_a_dot_entry_or_the_git_entry_is_refused(self):
        for command in ("rm -rf .*", "rm -rf .gi?", "rm -rf *", "rm -rf .g*", "rm -rf .[a-z]*", "rm -rf build/.*",
                        "rm -rf .GIT", "rm -rf .Gi*", "rm -rf .git*", "rm -rf %s/*" % (self.wt / ".git").as_posix(), "rm -rf .^x"):
            with self.subTest(command=command):
                self.assertIsNotNone(self.verdict(command))

    def test_a_glob_in_the_last_component_of_a_directory_inside_the_worktree_is_allowed(self):
        for command in ("rm -rf build/*", "rm -rf dist/{a,b}", "rm -rf build", "rm -rf node_modules", "rm -rf build/*.o",
                        "rm -rf dist/{a,b}/*", "rm -rf %s/*.pyc" % self.wt.as_posix(), "rm -rf *.pyc", "find build -name '*.pyc' -delete",
                        "find build/* -delete", "find build -name x -exec rm -rf {} +"):
            with self.subTest(command=command):
                self.assertIsNone(self.verdict(command))

    def test_find_options_before_the_start_paths_do_not_hide_them(self):
        v = self.victim.as_posix()
        for command in ("find -L /outside -delete", "find -L . -delete", "find build -follow -delete", "find -H %s -delete" % v,
                        "find -P -x %s -delete" % v, "find -D tree %s -delete" % v, "find -O3 %s -delete" % v,
                        "find -f %s -delete" % v, "find -E -s -d %s -delete" % v, "find -f . %s -delete" % v,
                        "find . -name x -follow -delete"):
            with self.subTest(command=command):
                self.assertIsNotNone(self.verdict(command))
        for command in ("find -P build -delete", "find -D tree build -name x -delete", "find -O3 build -delete",
                        "find -f build -delete", "find -x build -type f -delete"):
            with self.subTest(command=command):
                self.assertIsNone(self.verdict(command))

    def test_quoting_that_changes_how_the_shell_groups_braces_is_refused(self):
        for command in ("rm -rf {a'}',..}/victim", "rm -rf {a\\},..}/victim", "rm -rf {..,x'{'}/victim",
                        "find {a'}',..}/victim -delete", "rm -rf {.}{.}/victim", "rm -rf {}", "rm -rf a}b", "rm -rf a{b"):
            with self.subTest(command=command):
                self.assertIsNotNone(self.verdict(command))
        self.assertIsNone(self.verdict("rm -rf dist/{a,b}"))
        self.assertIsNone(self.verdict("find build -exec rm -rf {} +"))

    def test_a_brace_target_over_4096_characters_is_refused(self):
        self.assertIsNotNone(self.verdict("rm -rf {a,b}" + "x" * 4100))
        self.assertIsNotNone(self.verdict("rm -rf " + "{a," * 3000 + "b" + "}" * 3000))
        self.assertIsNone(self.verdict("rm -rf " + "x" * 4100))

    def test_find_accepts_only_the_exact_leading_options(self):
        v = self.victim.as_posix()
        for command in ("find -H build/* -delete", "find -H lin* -delete", "find -H . -delete", "find -- %s -delete" % v,
                        "find -f%s -delete" % v, "find -sf%s -delete" % v, "find -sL . -delete", "find -HL . -delete",
                        "find -Px . -delete", "find -files0-from list . -delete", "find . -files0-from list -delete",
                        "find -Dtree %s -delete" % v, "find -fstype x -delete", "find -foo -delete", "find -f build -foo -delete",
                        "find -regextype posix-extended -delete"):
            with self.subTest(command=command):
                self.assertIsNotNone(self.verdict(command))

    def test_find_with_an_expression_primary_first_has_the_start_path_dot(self):
        for command in ("find -name x -delete", "find -type f -name '*.pyc' -delete", "find -mtime +3 -name x -delete",
                        "find -maxdepth 2 -name x -empty -delete"):
            with self.subTest(command=command):
                self.assertIsNone(self.verdict(command, self.wt2))
        self.assertIsNotNone(self.verdict("find -name x -delete"))

    def test_a_target_starting_with_an_equals_sign_is_refused(self):
        for command in ("rm -rf =python3", "rm -rf build =python3", "find =python3 -delete", "rm -rf {=python3,x}"):
            with self.subTest(command=command):
                self.assertIsNotNone(self.verdict(command))
        self.assertIsNone(self.verdict("rm -rf build/a=b"))

    def test_a_glob_under_a_link_is_refused(self):
        for command in ("rm -rf link/*", "rm -rf build/back/*"):
            with self.subTest(command=command):
                self.assertIsNotNone(self.verdict(command))

    def test_find_exec_rm_operands_are_judged_like_rm_targets(self):
        v = self.victim.as_posix()
        for command in ("find . -name zz -exec rm -rf %s {} +" % v, "find . -exec rm -rf ~ {} +",
                        "find . -exec rm -rf =python3 {} +", "find . -exec rm -rf {}/ +", "find . -exec rm -rf lin*/victim {} +",
                        "find . -exec rm -rf .git {} +", "find . -execdir rm -rf x {} +", "find . -exec rm -rf {a,%s} +" % v,
                        "find . -exec rm -rf -- -x/../../victim {} +", "find . -execdir rm -rf %s {} +" % v,
                        "find . -exec rm -rf {} \\;"):
            with self.subTest(command=command):
                self.assertIsNotNone(self.verdict(command))
        for command in ("find . -name x -exec rm -rf {} +", "find . -name x -execdir rm -rf {} +",
                        "find build -exec rm -rf build/x {} +", "find . -name x -exec rm -rf -- {} +"):
            with self.subTest(command=command):
                self.assertIsNone(self.verdict(command, self.wt2))

    def test_the_git_entry_is_found_by_case_and_through_a_link(self):
        for command in ("find .GIT -delete", "rm -rf .GIT/objects", "rm -rf g/objects", "rm -rf g", "find g -delete",
                        "rm -rf .Git/*", "rm -rf g/*"):
            with self.subTest(command=command):
                self.assertIsNotNone(self.verdict(command))
        self.assertIsNone(self.verdict("rm -rf build/x"))

    def test_the_operands_after_a_double_dash_are_all_targets(self):
        for command in ("rm -rf -- -x/../../victim build", "rm -rf -- -x/../../victim", "rm -rf -- build -x/../../victim"):
            with self.subTest(command=command):
                self.assertIsNotNone(self.verdict(command))
        for command in ("rm -rf -- -x build", "rm -rf -- build", "rm -rf -x -- build"):
            with self.subTest(command=command):
                self.assertIsNone(self.verdict(command))

    def test_a_windows_short_name_is_refused_on_windows_only(self):
        from unittest import mock

        commands = ("rm -rf GIT~1", "rm -rf GIT~1/objects", "rm -rf build/GIT~2", "find PROGRA~1 -delete")
        with mock.patch.object(autopilot_guard, "_is_windows", return_value=True):
            for command in commands:
                with self.subTest(command=command, windows=True):
                    self.assertIsNotNone(self.verdict(command))
        # Off Windows the short-name rule is silent. A real Windows filesystem can still resolve GIT~1 to .git, and the
        # git-internal rule then refuses it on its own merits, so only the short-name reason is excluded there.
        with mock.patch.object(autopilot_guard, "_is_windows", return_value=False):
            for command in ("rm -rf GIT~1", "rm -rf build/GIT~2", "find PROGRA~1 -delete"):
                with self.subTest(command=command, windows=False):
                    reason = (self.verdict(command) or ("", None))[0]
                    self.assertNotIn("Windows short name", reason)
                    if os.name != "nt":
                        self.assertIsNone(self.verdict(command))

    def test_a_find_exec_runs_rm_directly_or_is_refused(self):
        v = self.victim.as_posix()
        for command in ("find build -exec sh -c 'rm -rf %s' sh {} +" % v, "find build -exec env rm -rf %s {} +" % v,
                        "find build -exec nice rm -rf %s {} +" % v, "find build -exec xargs rm -rf %s {} +" % v,
                        "find build -execdir env rm -rf {} +", "find build -ok rm -rf ../out {} +",
                        "find build -okdir rm -rf x {} +", "find build -ok rm -rf %s {} +" % v,
                        "find build -ok env rm -rf {} +"):
            with self.subTest(command=command):
                self.assertIsNotNone(self.verdict(command))
        for command in ("find build -exec /bin/rm -rf {} +", "find build -ok rm -rf {} +", "find build -okdir rm -rf {} +",
                        "find build -exec rm -rf build/x {} +"):
            with self.subTest(command=command):
                self.assertIsNone(self.verdict(command))

    def test_a_find_from_a_main_checkout_needs_the_prune_idiom_and_a_filter(self):
        refused = ("find . -delete", "find . -exec rm -rf {} +", "find . -type f -delete",
                   "find . -name .git -exec rm -rf {} +", "find . -iname .GIT -delete",
                   "find . -path '*/.git*' -delete", "find . -mindepth 1 -delete", "find . -name '*.pyc' -delete",
                   "find . -name '*.pyc' -exec rm -rf {} +", "find -name x -delete",
                   "find . -name .git -prune -o -name '*.pyc' -delete",
                   "find . -name node_modules -prune -exec rm -rf {} +", "find . -name .git -prune -o -exec rm -rf {} +",
                   "find . -name .git -prune -o -name '*' -exec rm -rf {} +",
                   "find . -name .git -prune -o -path '*.pyc' -exec rm -rf {} +",
                   "find . -name .git -prune -o -exec rm -rf {} + -name x",
                   "find . -path ./build -prune -o -name x -exec rm -rf {} +",
                   "find . -name .git -prune -o -name x -o -exec rm -rf {} +", "find . -depth -name x -delete")
        for command in refused:
            with self.subTest(command=command):
                self.assertIsNotNone(self.verdict(command))
        allowed = ("find . -name .git -prune -o -name '*.pyc' -exec rm -rf {} +",
                   "find . -path ./.git -prune -o -name '*.pyc' -exec rm -rf {} +",
                   "find . -iname .GIT -prune -o -iname '*.pyc' -exec rm -rf {} +",
                   "find . -ipath ./.git -prune -o -name '*.pyc' -exec rm -rf {} +",
                   "find build -type f -delete", "find build -name x -delete")
        for command in allowed:
            with self.subTest(command=command):
                self.assertIsNone(self.verdict(command))

    def test_a_find_from_a_linked_worktree_needs_a_name_filter_before_the_action(self):
        refused = ("find . -delete", "find . -exec rm -rf {} +", "find . -type f -delete",
                   "find . -name .git -exec rm -rf {} +", "find . -iname .GIT -delete", "find . -path '*/.git*' -delete",
                   "find . -mindepth 1 -delete", "find . -regex '.*x' -delete", "find . -name '*' -delete",
                   "find . -name '.g*' -delete", "find . -name x -o -delete", "find . -name x -or -delete",
                   "find . ! -name x -delete", "find . -not -name x -delete", "find . -name x , -delete",
                   "find . -delete -name x", "find -delete", "find . -name x -exec rm -rf {} + -o -delete")
        for command in refused:
            with self.subTest(command=command):
                self.assertIsNotNone(self.verdict(command, self.wt2))
        allowed = ("find . -name '*.pyc' -delete", "find -type f -name '*.pyc' -delete",
                   "find . -type d -name __pycache__ -exec rm -rf {} +",
                   "find . -name node_modules -type d -prune -exec rm -rf {} +", "find build -type f -delete",
                   "find . -iname '*.PYC' -delete")
        for command in allowed:
            with self.subTest(command=command):
                self.assertIsNone(self.verdict(command, self.wt2))

    def test_the_equals_refusal_names_the_zsh_expansion(self):
        self.assertIn("zsh", self.verdict("rm -rf =python3")[0])

    def test_more_find_primaries_and_option_forms(self):
        for command in ("find -newermt 2020-01-01 -name x -delete", "find -newerXY x -name y -delete",
                        "find -wholename x -name y -delete", "find -printf x -name y -delete", "find -quit -name y -delete"):
            with self.subTest(command=command):
                self.assertIsNone(self.verdict(command, self.wt2))
        for command in ("find -O -name x -delete",):
            with self.subTest(command=command):
                self.assertIsNotNone(self.verdict(command, self.wt2))


if __name__ == "__main__":
    unittest.main()
