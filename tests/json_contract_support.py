"""Shared parts of the `--json` contract sweep (ADR-0011).

Not a test module (its name does not start with `test`): `test_json_contract.py` pins the
discovery and the catalog/compat/app-facing surfaces, and one module per store state
(`test_json_contract_sweep_*.py`) runs the sweep itself. The split exists so a CI shard can run
the sweeps, the slowest tests in the suite, in parallel instead of one after another. The
installed-bound state is the slowest by far, so it is further split into `BOUND_PARTS` modules.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys

from devteam_support import CLI, StoreTestCase, make_git_project

from devteam import cli as devteam_cli
from devteam import errors


VALID_EXIT_CODES = {
    errors.EXIT_OK,
    errors.EXIT_FINDINGS,
    errors.EXIT_USAGE,
    errors.EXIT_ENVIRONMENT,
    errors.EXIT_CONFLICT,
}

# Payloads agents parse rather than the app (ADR-0031): `--json` is public output either
# way. Exercised against a fake API server in `test_integrations.IntegrationCallTest`,
# which is where a live success response can be produced.
AGENT_FACING_KEYS = {
    "integration call": {"integration", "method", "endpoint", "response"},
}

# Commands the bulk sweep invokes with no other arguments. Both are excluded,
# named explicitly rather than silently skipped:
#   - `update` reaches the network to fetch a release; run offline it can hang
#     or fail unpredictably instead of exercising the contract.
#   - `uninstall` removes the core store. Even though that store is this test's
#     own isolated $DEVTEAM_HOME, running it mid-sweep would pull the store out
#     from under every command that runs after it in the same state.
# Every other discovered command is safe bare: it either performs a read, or it
# fails validation (a missing required argument) before doing anything, which
# is exactly the path this sweep means to exercise.
SKIP_INVOCATION = {
    ("update",): "reaches the network to fetch a release",
    ("uninstall",): "removes the core store the rest of the sweep still needs",
    # Runs until its stdin closes or it is sent SIGTERM, and its `--json` stdout is
    # JSON Lines, not one document — the one streaming exception. Its contract (one
    # compact document per event, each with `ok`, `end` last) is pinned in
    # `test_notifications.WatchTest`, against a real stream.
    ("notifications", "watch"): "streams until stdin closes; covered by test_notifications",
    ("tasks", "watch"): "streams until stdin closes; covered by test_tasks",
}



def discover_commands(parser=None):
    """Walk the real parser's subparsers tree. Never a hardcoded command list.

    Returns ``(leaves, groups)``, both lists of path tuples (e.g. ``("cred",
    "get")``). A path is a *leaf* when its subparser has its own handler
    (``set_defaults(func=...)``) -- it is directly invocable. A path is a
    *group* when its subparser itself has a nested ``_SubParsersAction`` --
    it must be walked further. The two are not exclusive: `catalog` (added
    alongside `store`/`prefs`/`cred`, but a valid, meaningful call on its own
    the way those three are not) is both -- `devteam catalog` alone has a
    handler, and `devteam catalog agents|skills|commands|show` are its own
    invocable leaves.

    A hardcoded list is a list that goes stale the moment someone adds a
    command -- exactly the failure this suite exists to prevent.
    """
    if parser is None:
        parser = devteam_cli.build_parser()

    def walk(node, prefix):
        leaves = []
        groups = []
        for action in node._actions:
            if not isinstance(action, argparse._SubParsersAction):
                continue
            for name, sub in action.choices.items():
                path = prefix + (name,)
                has_handler = bool(getattr(sub, "_defaults", {}).get("func"))
                if has_handler:
                    leaves.append(path)
                nested = [a for a in sub._actions if isinstance(a, argparse._SubParsersAction)]
                if nested:
                    groups.append(path)
                    child_leaves, child_groups = walk(sub, path)
                    leaves.extend(child_leaves)
                    groups.extend(child_groups)
        return leaves, groups

    return walk(parser, ())


# The installed-bound state is swept by this many modules (`test_json_contract_sweep_bound_N.py`),
# each taking every BOUND_PARTS-th command.
BOUND_PARTS = 3


def sweep_commands(part=None):
    """The commands a sweep invokes: all of them, or one bound part (1..BOUND_PARTS).

    A part is cut from the sorted list, so separate processes agree on who sweeps what.
    """
    leaves, _groups = discover_commands()
    runnable = [path for path in leaves if path not in SKIP_INVOCATION]
    if part is None:
        return runnable
    if not 1 <= part <= BOUND_PARTS:
        raise ValueError("part {} is outside 1..{}".format(part, BOUND_PARTS))
    return sorted(runnable)[part - 1::BOUND_PARTS]


class ContractSweepBase(StoreTestCase):
    # No test_ methods here: each state of the sweep is a module of its own, so the CI shards
    # can run them at once. See test_json_contract_sweep_*.py.
    """Sweeps every discovered leaf command against three store states.

    Most commands fail validation with no arguments -- that is the point: the
    failure itself must still honour the contract. `run_cli_in` (unlike
    `StoreTestCase.run_cli`) always passes an explicit `cwd`, because several
    commands (`bind`, `unbind`, `sync`, `pin`, `migrate`, `upgrade`, `doctor`)
    default an omitted path argument to the process's current directory
    (`project.resolve_root`) -- inheriting the test runner's own cwd would let
    a bare sweep call operate on this repository itself instead of the
    isolated store. Every invocation below gets a *fresh* directory rather than
    a directory shared across commands in the same state: `bind` writes a
    project identity file even when it goes on to fail (no active version to
    resolve), so reusing one directory would let an earlier command's partial
    side effect change what a later command in the same state sees.
    """

    @staticmethod
    def run_cli_in(cwd, *args):
        # stdin is DEVNULL, never inherited: the sweep runs every leaf bare, and one that
        # reads a hook payload from stdin (`tasks record`) blocked forever on an open pipe.
        result = subprocess.run(
            [sys.executable, str(CLI), *args],
            cwd=str(cwd),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=dict(os.environ),
            check=False,
        )
        return (
            result.returncode,
            result.stdout.decode("utf-8", "replace"),
            result.stderr.decode("utf-8", "replace"),
        )

    def _fresh_dir(self):
        self._dir_counter = getattr(self, "_dir_counter", 0) + 1
        d = self.tmp / "cwd-{}".format(self._dir_counter)
        d.mkdir()
        return d

    def _fresh_bound_project(self):
        self._dir_counter = getattr(self, "_dir_counter", 0) + 1
        root = make_git_project(self.tmp / "bound-{}".format(self._dir_counter), name="p{}".format(self._dir_counter))
        code, out, err = self.run_cli("bind", str(root), "--json")
        self.assertEqual(code, 0, "sweep fixture: bind failed: {}".format(err))
        json.loads(out)
        return root

    def _assert_stdout_not_json_document(self, label, mode, out):
        if out.strip():
            with self.assertRaises(
                ValueError, msg="{}: {} mode wrote a JSON document to stdout".format(label, mode)
            ):
                json.loads(out)

    def _assert_json_contract(self, label, code, out, err):
        self.assertIn(
            code, VALID_EXIT_CODES, "{}: exit code {} is outside the documented set".format(label, code)
        )
        # Channels must not cross: stderr carries warnings and human text, never
        # the JSON document itself.
        self._assert_stdout_not_json_document(label + " (stderr)", "json", err)

        if not out.strip():
            return  # "empty or exactly one document" -- empty conforms too.

        try:
            body = json.loads(out)
        except ValueError:
            self.fail("{}: --json stdout is not one parseable document: {!r}".format(label, out[:300]))
        self.assertIsInstance(body, dict, "{}: --json stdout is not a JSON object".format(label))
        self.assertIn("ok", body, "{}: payload carries no 'ok' field".format(label))

        if code == errors.EXIT_OK:
            self.assertTrue(body["ok"], "{}: exit 0 but ok=False: {}".format(label, body))
        else:
            self.assertFalse(body["ok"], "{}: exit {} but ok=True: {}".format(label, code, body))
            if code != errors.EXIT_FINDINGS:
                # A genuine error (usage/environment/conflict) always carries the
                # error shape from `DevteamError.payload()`. Exit 1 ("findings")
                # is different -- e.g. `doctor`'s warn/fail status -- and is not
                # required to carry `error`/`exit_code`.
                self.assertIn("error", body, "{}: exit {} payload has no 'error'".format(label, code))
                self.assertTrue(body["error"], "{}: 'error' is empty".format(label))
                self.assertEqual(
                    body.get("exit_code"),
                    code,
                    "{}: payload exit_code does not match the process exit code".format(label),
                )

    def _sweep(self, state_label, cwd_factory, part=None):
        leaves, _groups = discover_commands()
        runnable = sweep_commands(part)
        self.assertTrue(runnable)
        for path in runnable:
            label = "{} [{}]".format(" ".join(path), state_label)
            with self.subTest(state=state_label, command=" ".join(path)):
                json_code, json_out, json_err = self.run_cli_in(cwd_factory(), *path, "--json")
                self._assert_json_contract(label, json_code, json_out, json_err)

                human_code, human_out, human_err = self.run_cli_in(cwd_factory(), *path)
                self.assertIn(
                    human_code,
                    VALID_EXIT_CODES,
                    "{}: human-mode exit code {} outside the documented set".format(label, human_code),
                )
                self._assert_stdout_not_json_document(label, "human", human_out)

        for path, reason in SKIP_INVOCATION.items():
            self.assertIn(path, leaves, "{} was expected to still be discoverable ({})".format(path, reason))
