"""The central account gate (ADR-0029 SR-30): allowlist, warn vs enforce, the offline window."""

from __future__ import annotations

import argparse
import io
import json
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

from auth_support import AuthTestCase  # noqa: E402
from devteam_support import REPO_ROOT  # noqa: E402
from test_autopilot_delegation import ONE, SURFACE_OF, DelegationCase, enabled  # noqa: E402

from devteam import auth, autopilot, cli, entitlement, providers  # noqa: E402
from devteam import auth_gate as gate  # noqa: E402
from devteam.errors import EnvError  # noqa: E402
from devteam.output import Emitter  # noqa: E402

#: The command roots ADR-0029 never gates. A new subcommand is gated unless added here AND
#: to `gate.EXEMPT`, so this list changing is a reviewed decision, not a side effect.
EXEMPT_ROOTS = {"auth", "version", "path", "compat", "doctor", "unbind", "uninstall", "export", "tasks", "tools"}
#: Single leaves exempt under a gated root: hook plumbing (ADR-0044), and the autopilot leaves a hook or a
#: running autopilot run calls (ADR-0089), `report` included (read-only, written unattended at the run's end).
#: `start`, `resume` and the review leaves run attended and stay gated. `delegate` and `children` are exempt;
#: `surfaces`, the attended pre-flight of the same feature, is not (ADR-0135 point 11).
AUTOPILOT_IN_RUN = {"arm", "pause", "stop-check", "prime", "defer", "note", "step", "park", "end", "status",
                    "push", "merge", "draft-pr", "report", "wait", "delegate", "children"}
EXEMPT_LEAVES = {("backlog", "prime"), ("machine", "adopt")} | {("autopilot", leaf) for leaf in AUTOPILOT_IN_RUN}


def leaf_paths():
    parser = cli.build_parser()
    found = []

    def walk(node, path):
        action = next((a for a in node._actions if isinstance(a, argparse._SubParsersAction)), None)
        if action is None:
            found.append(path)
            return
        for name, child in action.choices.items():
            walk(child, path + (name,))

    walk(parser, ())
    return [p for p in found if p]


class AllowlistTest(unittest.TestCase):
    def test_every_real_command_is_gated_unless_it_is_on_the_list(self):
        paths = leaf_paths()
        self.assertGreater(len(paths), 50)
        for path in paths:
            with self.subTest(path=" ".join(path)):
                self.assertEqual(gate.is_exempt(path), path[0] in EXEMPT_ROOTS or path in EXEMPT_LEAVES)

    def test_the_exempt_list_names_only_known_roots(self):
        roots = {path[0] for path in leaf_paths()}
        unknown = {p[0] for p in gate.EXEMPT} - roots - {"quarantine"}
        self.assertEqual(unknown, set())

    def test_the_attended_autopilot_leaves_are_gated(self):
        for leaf in ("start", "resume", "list", "show", "resolve", "surfaces"):
            self.assertFalse(gate.is_exempt(("autopilot", leaf)), leaf)
        self.assertEqual(set(gate.AUTOPILOT_IN_RUN), AUTOPILOT_IN_RUN)

    def test_a_command_added_later_is_gated_by_default(self):
        for path in (("brand-new",), ("store", "frobnicate"), ("authx",), ("quarantine", "purge")):
            self.assertFalse(gate.is_exempt(path), path)

    def test_quarantine_restore_is_exempt(self):
        self.assertTrue(gate.is_exempt(("quarantine", "restore")))

    def test_gate_mode_defaults_to_warn_and_reads_anything_else_as_enforce(self):
        import os
        import tempfile

        def mode_of(config):
            with tempfile.TemporaryDirectory() as tmp:
                path = os.path.join(tmp, "c.json")
                with open(path, "w") as handle:
                    json.dump(config, handle)
                return gate.gate_mode(path)

        self.assertEqual(mode_of({}), "warn")
        self.assertEqual(mode_of({"gate_mode": "warn"}), "warn")
        self.assertEqual(mode_of({"gate_mode": "enforce"}), "enforce")
        self.assertEqual(mode_of({"gate_mode": "off"}), "enforce")
        self.assertEqual(mode_of({"gate_mode": None}), "enforce")

    def test_the_shipped_config_starts_in_warn(self):
        self.assertEqual(gate.gate_mode(), "warn")


class GateBehaviourTest(AuthTestCase):
    def run_mode(self, mode, *argv):
        with mock.patch.object(gate, "gate_mode", return_value=mode):
            return self.run_inproc(list(argv))

    def test_enforce_blocks_a_gated_command_when_signed_out(self):
        for argv in (("list",), ("store", "list"), ("prefs", "list"), ("notifications", "list")):
            with self.subTest(argv=argv):
                code, out, _err = self.run_mode("enforce", *argv, "--json")
                body = json.loads(out)
                self.assertEqual(code, 1, body)
                self.assertFalse(body["ok"])
                self.assertEqual(body["entitled"], False)
                self.assertIn("devteam auth login", body["hint"])

    def test_enforce_human_message_names_the_remedy(self):
        code, _out, err = self.run_mode("enforce", "list")
        self.assertEqual(code, 1)
        self.assertIn("devteam list is blocked", err)
        self.assertIn("devteam auth login", err)

    def test_enforce_never_blocks_the_exempt_commands(self):
        for argv in (("version",), ("path",), ("compat",), ("auth", "status")):
            with self.subTest(argv=argv):
                code, _out, err = self.run_mode("enforce", *argv, "--json")
                self.assertEqual(code, 0, err)

    def test_warn_proceeds_and_stays_quiet_when_stderr_is_captured(self):
        # A script, CI job, hook or the app captures stderr; the notice is for a terminal
        # only (tests/test_auth_review_fixes.py covers the terminal case).
        code, out, err = self.run_mode("warn", "list", "--json")
        self.assertEqual(code, 0, err)
        self.assertTrue(json.loads(out)["ok"])
        self.assertEqual([line for line in err.splitlines() if "devteam list" in line], [], err)

    def test_warn_leaves_the_json_document_untouched(self):
        _code, gated, _ = self.run_mode("warn", "list", "--json")
        self.signed_in = self.sign_in()
        _code, entitled, err = self.run_mode("warn", "list", "--json")
        self.assertEqual(json.loads(gated), json.loads(entitled))
        self.assertNotIn("upcoming release", err)

    def test_an_entitled_account_passes_in_both_modes(self):
        self.sign_in()
        for mode in ("warn", "enforce"):
            code, _out, err = self.run_mode(mode, "list", "--json")
            self.assertEqual(code, 0, err)
            self.assertNotIn("blocked", err)

    def test_the_cached_license_inside_its_offline_window_does_not_block(self):
        self.sign_in()
        self.idp.stop()
        before = len(self.idp.calls)
        code, _out, err = self.run_mode("enforce", "list", "--json")
        self.assertEqual(code, 0, err)
        self.assertEqual(len(self.idp.calls), before)

    def test_an_online_check_that_cannot_be_made_blocks_in_enforce_with_exit_3(self):
        view = {"entitlement": {"reason": "expired", "status": "needs_online_check"}}
        refusal = auth.EntitlementRefusal(3, "an online license check is required", "Connect.", view)
        with mock.patch.object(auth, "cmd_check", side_effect=refusal):
            code, out, _err = self.run_mode("enforce", "list", "--json")
        self.assertEqual(code, 3)
        self.assertFalse(json.loads(out)["ok"])
        with mock.patch.object(auth, "cmd_check", side_effect=refusal):
            code, _out, err = self.run_mode("warn", "list", "--json")
        self.assertEqual(code, 0, err)

    def test_the_core_self_update_stays_allowed_but_withholds_the_project_sync(self):
        view = {"entitlement": {"reason": "no_session", "status": "signed_out"}}
        refusal = auth.EntitlementRefusal(1, "you are not signed in", "Run `devteam auth login`.", view)
        args = argparse.Namespace(no_sync=False)
        emitter = Emitter(as_json=True, stdout=io.StringIO(), stderr=io.StringIO())
        with mock.patch.object(auth, "cmd_check", side_effect=refusal):
            with mock.patch.object(gate, "gate_mode", return_value="enforce"):
                self.assertEqual(gate.apply(("update",), args, emitter), gate.CORE_ONLY)
                self.assertFalse(args.no_sync, "the gate reports a verdict; it does not edit args")
                for blocked in (("sync",), ("bind",), ("upgrade",)):
                    with self.assertRaises(auth.EntitlementRefusal, msg=blocked) as caught:
                        gate.apply(blocked, argparse.Namespace(), emitter)
                    self.assertEqual(caught.exception.details.get("gate"), gate.GATE_MARKER)

    def test_warn_mode_survives_a_check_that_cannot_run(self):
        from devteam.errors import EnvError
        emitter = Emitter(as_json=True, stdout=io.StringIO(), stderr=io.StringIO())
        broken = EnvError("auth-config.json is missing or malformed")
        with mock.patch.object(auth, "cmd_check", side_effect=broken):
            with mock.patch.object(gate, "gate_mode", return_value="warn"):
                self.assertEqual(gate.apply(("list",), argparse.Namespace(), emitter), gate.ALLOWED)
            with mock.patch.object(gate, "gate_mode", return_value="enforce"):
                with self.assertRaises(EnvError) as caught:
                    gate.apply(("list",), argparse.Namespace(), emitter)
                self.assertEqual(caught.exception.details.get("gate"), gate.GATE_MARKER)

    def test_the_shell_default_mode_matches_the_python_default(self):
        import re
        from devteam import entitlement
        text = (REPO_ROOT / "scripts" / "lib" / "auth-gate.sh").read_text(encoding="utf-8")
        match = re.search(r"^AG_DEFAULT_MODE=(\w+)$", text, re.M)
        self.assertIsNotNone(match)
        self.assertEqual(match.group(1), entitlement.DEFAULT_GATE_MODE)
        shipped = entitlement.gate_mode_of(entitlement.read_config(entitlement._CONFIG_PATH, dev_path=False))
        self.assertEqual(shipped, entitlement.DEFAULT_GATE_MODE, "flip auth-config.json and DEFAULT_GATE_MODE together")


class DelegationVerbsGateTest(DelegationCase, AuthTestCase):
    """ADR-0135 point 11: `delegate` and `children` never ask the account; `start` and `surfaces` do."""

    #: A blocked account state -> (what the check raises, None for the real signed-out one; refusal exit code).
    BLOCKED = {
        "signed_out": (None, 1),
        "needs_online_check": (auth.EntitlementRefusal(
            3, "an online license check is required", "Connect.",
            {"entitlement": {"reason": "expired", "status": "needs_online_check"}}), 3),
        "check_cannot_run": (EnvError("auth-config.json is missing or malformed"), EnvError.exit_code),
    }

    def call(self, mode, check, *argv):
        spy = {"wraps": auth.cmd_check} if check is None else {"side_effect": check}
        with mock.patch.object(gate, "gate_mode", return_value=mode), \
                mock.patch.object(auth, "cmd_check", **spy) as checked:
            code, out, err = self.run_inproc(["autopilot", *argv, "--json"])
        self.assertTrue(out.strip(), err)
        return code, json.loads(out), checked

    def assert_delegation_verbs_skip_the_check(self, run, surface, mode, check):
        where = ("--path", str(self.root), "--run", run["run_id"])

        def verb(*argv):
            code, body, checked = self.call(mode, check, *argv, *where)
            checked.assert_not_called()
            self.assertEqual(code, 0, body)
            return body

        # The CLI reads the real clock and a claim lasts CLAIM_TTL, so the claim is stamped now, not at t0.
        self.claim_delegate(run, int(time.time()))
        grant = verb("delegate", "--branch", ONE, "--sprint", "a-1", "--surface", surface)
        rows = verb("children")["children"]
        self.assertIn(grant["delegation_id"], [row["delegation_id"] for row in rows])
        self.claim_delegate(run, int(time.time()))
        self.assertEqual(verb("delegate", "--revoke", grant["delegation_id"])["state"], "revoked")

    def assert_gated_verbs(self, mode, check, exit_code):
        # `--command` shares its dest with the root parser, so any other value hides the path from the gate (it
        # sees `()`, gated by default). `autopilot` is the one value that resolves to ("autopilot", "start").
        start = ("start", "--path", str(self.root), "--plan", "docs/plan.md", "--command", "autopilot",
                 "--step", "one")
        for argv in (("surfaces",), start):
            with self.subTest(gated=argv[0]):
                code, body, checked = self.call(mode, check, *argv)
                checked.assert_called_once()
                marker = (body.get("details") or {}).get("gate")
                if mode == "enforce" and exit_code:
                    self.assertEqual((code, marker), (exit_code, gate.GATE_MARKER), body)
                    self.assertIn("devteam autopilot {} is blocked".format(argv[0]), body["error"])
                else:
                    self.assertIsNone(marker, body)

    def for_each_provider(self, assertions):
        self.assertEqual(set(SURFACE_OF), set(providers.ALL_PROVIDERS))
        for provider in providers.ALL_PROVIDERS:
            run = self.parent(provider)
            for mode in ("warn", "enforce"):
                with self.subTest(provider=provider, mode=mode), enabled():
                    assertions(run, SURFACE_OF[provider], mode)
            autopilot.end(self.root, "done", run_id=run["run_id"], now=self.t0)

    def test_a_blocked_account_keeps_delegate_and_children_and_loses_start_and_surfaces(self):
        def assertions(run, surface, mode):
            for state, (check, exit_code) in self.BLOCKED.items():
                with self.subTest(state=state):
                    self.assert_delegation_verbs_skip_the_check(run, surface, mode, check)
                    self.assert_gated_verbs(mode, check, exit_code)

        self.for_each_provider(assertions)

    def test_an_entitled_account_passes_every_delegation_verb(self):
        self.sign_in()

        def assertions(run, surface, mode):
            self.assert_delegation_verbs_skip_the_check(run, surface, mode, None)
            self.assert_gated_verbs(mode, None, 0)

        self.for_each_provider(assertions)


class BannerLineTest(AuthTestCase):
    def test_signed_out(self):
        self.assertIn("signed out", gate.banner_line())

    def test_signed_in_reads_the_cache_without_the_network(self):
        self.sign_in()
        before = len(self.idp.calls)
        self.idp.stop()
        line = gate.banner_line()
        self.assertTrue(line.startswith(("signed in", "trial ends in")), line)
        self.assertEqual(len(self.idp.calls), before)

    def test_it_never_raises(self):
        with mock.patch.object(entitlement, "load_identity", side_effect=RuntimeError("boom")):
            self.assertEqual(gate.banner_line(), "")


class ReadOnlyGateTest(unittest.TestCase):
    """A gated read-only command with no session must create nothing under DEVTEAM_HOME."""

    def test_gated_read_only_commands_leave_the_store_empty(self):
        import os
        import subprocess
        import tempfile

        cli_path = Path(__file__).resolve().parent.parent / "scripts" / "cli" / "devteam"
        for command in (["list"], ["catalog", "summary"]):
            with self.subTest(command=" ".join(command)), tempfile.TemporaryDirectory() as home:
                env = {k: v for k, v in os.environ.items() if not k.startswith("DEVTEAM_")}
                env["DEVTEAM_HOME"] = home
                subprocess.run(
                    [sys.executable, str(cli_path), *command, "--json"],
                    env=env, capture_output=True, check=False, timeout=60,
                )
                self.assertEqual(list(Path(home).rglob("*")), [])


if __name__ == "__main__":
    unittest.main()
