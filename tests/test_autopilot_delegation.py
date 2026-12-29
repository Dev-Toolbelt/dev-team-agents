"""Forked sprint runs (ADR-0135): the grant, its redemption by the prompt hook, the child's limits, the endings and
the guard. Disabled on every surface; the tests that need a grant patch the gate constant, never an environment
variable. Per provider over `providers.ALL_PROVIDERS`; `SURFACE_OF` fails the parity test without a case."""

from __future__ import annotations

import json
import multiprocessing
import os
import re
import shutil
import subprocess
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

# Importable as `tests.test_autopilot_delegation` too.
sys.path.insert(0, str(Path(__file__).resolve().parent))

import autopilot_hooks_support as support
from autopilot_hooks_support import _bash, autopilot_guard
from devteam_support import REPO_ROOT, requires_bash
from test_autopilot_cli import PROMPT_PAYLOADS, SESSION, AutopilotCase, git

from devteam import autopilot, autopilot_delegation as delegation, jsonio, providers

SURFACE_OF = {"claude": "claude-cli", "codex": "codex-desktop", "opencode": "opencode"}
CHILD = "child-session"
GUARD = "pre-tool-use/05b-autopilot-guard.sh"
PROMPT_HOOK = "user-prompt-submit.sh"
ONE, TWO = "sprint/a-1", "sprint/a-2"


def enabled():
    return mock.patch.dict(delegation.SURFACES, {name: dict(row, enabled=row["supported"])
                                                 for name, row in delegation.SURFACES.items()})


def _redeem_worker(root, payload, ready, out):
    ready.wait(60)  # every worker is up before any of them redeems
    with enabled():
        out.put(delegation.redeem(Path(root), payload, "claude")["armed"])


class SurfaceTest(unittest.TestCase):
    def test_every_provider_has_a_surface_and_a_case(self):
        self.assertEqual(set(SURFACE_OF), set(providers.ALL_PROVIDERS))
        self.assertEqual({row["provider"] for row in delegation.SURFACES.values()}, set(providers.ALL_PROVIDERS))
        for provider, surface in SURFACE_OF.items():
            self.assertEqual(delegation.SURFACES[surface]["provider"], provider)

    def test_every_surface_ships_disabled_and_the_listing_says_so(self):
        listed = delegation.surfaces()["surfaces"]
        self.assertEqual({s["surface"] for s in listed},
                         {"claude-desktop", "claude-cli", "opencode", "codex-desktop", "codex-cli"})
        self.assertFalse(any(s["enabled"] for s in listed))
        self.assertEqual([s["surface"] for s in listed if not s["supported"]], ["codex-cli"])
        self.assertTrue(all(s["reason"] for s in listed))

    def test_no_environment_or_preference_is_read(self):
        source = (REPO_ROOT / "scripts" / "lib" / "devteam" / "autopilot_delegation.py").read_text(encoding="utf-8")
        self.assertNotRegex(source, r"os\.environ|getenv|_prefs|prefs\.")

    def test_the_sub_agent_marks_match_the_guard(self):
        self.assertEqual(delegation.SUBAGENT_FIELDS, autopilot_guard.SUBAGENT_FIELDS)

    def test_the_marker_counts_only_as_the_first_line_of_a_prompt(self):
        token = "a" * 43
        marker = delegation.marker_line(token)
        for provider in providers.ALL_PROVIDERS:
            build = PROMPT_PAYLOADS[provider]
            self.assertEqual(delegation.marker_token(build(marker + "\nSPRINT_CHILD: x")), token)
            self.assertEqual(delegation.marker_token(build(marker + "\r\nbrief")), token)
            for text in ("brief\n" + marker, " " + marker, "\n" + marker, "> " + marker, "`{}`".format(marker),
                         marker + " and more", "Another Claude session sent a message:\n" + marker):
                with self.subTest(provider=provider, text=text):
                    self.assertEqual(delegation.marker_token(build(text)), "")
        for payload in ({"tool_name": "Read", "prompt": marker}, {"hook_event_name": "PostToolUse", "prompt": marker},
                        {"tool_response": marker}):
            self.assertEqual(delegation.marker_token(payload), "")


class DelegationCase(AutopilotCase):
    """A parent run of two sprint branches, each in its own worktree. No bash, so it runs on Windows too."""

    def armed_file(self, session):
        return autopilot._armed_dir(self.root) / "{}.json".format(session)

    def pause(self):
        self.assertTrue(autopilot.pause(self.root, PROMPT_PAYLOADS["claude"]("hello"))["paused"])

    def setUp(self):
        super().setUp()
        self.trees = {}
        for branch in (ONE, TWO):
            path = self.tmp / "wt" / branch.replace("/", "-")
            git(self.root, "worktree", "add", "-q", "-b", branch, str(path))
            self.trees[branch] = path

    def parent(self, provider="claude", **kwargs):
        self.assertTrue(self.arm(provider)["armed"])
        return self.start(branches=[(b, str(self.trees[b])) for b in (ONE, TWO)], **kwargs)

    def claim_delegate(self, run, now=None):
        payload = {"session_id": run["session_id"], "hook_event_name": "PreToolUse"}
        return delegation.claim_delegate(self.root, payload, run["run_id"], now=now or self.t0)["claimed"]

    def delegate(self, run, branch=ONE, surface="claude-cli", claim=True, now=None):
        if claim:
            self.claim_delegate(run, now)
        return delegation.delegate(self.root, branch, "a-1", surface, run_id=run["run_id"], now=now or self.t0)

    def brief(self, grant, provider="claude", session=CHILD, **extra):
        return dict(PROMPT_PAYLOADS[provider](grant["marker"] + "\nSPRINT_CHILD: a-1", session), **extra)

    def redeem(self, grant, provider="claude", session=CHILD, now=None, **extra):
        return autopilot.arm(self.root, self.brief(grant, provider, session, **extra), provider=provider,
                             now=now or self.t0)["armed"]

    def child_start(self, branch=ONE, session=CHILD, now=None, **kwargs):
        tree = self.trees[branch]
        autopilot.claim_start(self.root, {"session_id": session}, str(tree), now=now or self.t0)
        kwargs.setdefault("branches", [(branch, str(tree))])
        return autopilot.start(tree, str(self.root / "docs" / "plan.md"), "sprint", steps=("task",),
                               now=now or self.t0, **kwargs)["run"]

    def child(self, run, branch=ONE, session=CHILD, provider="claude"):
        grant = self.delegate(run, branch, SURFACE_OF[provider])
        self.assertTrue(self.redeem(grant, provider, session))
        return grant, self.child_start(branch, session)

    def work(self, branch=ONE, name="work.txt"):
        tree = self.trees[branch]
        (tree / name).write_text(name, encoding="utf-8")
        git(tree, "add", "-A")
        git(tree, "commit", "-qm", "work " + name)
        return git(tree, "rev-parse", "HEAD")

    def grants(self, run):
        return jsonio.read_json(self.run_dir(run) / delegation.DELEGATIONS_FILE)["grants"]

    def child_session_has_no_arming(self, session=CHILD):
        self.assertFalse(self.armed_file(session).exists())


class DisabledTest(DelegationCase):
    def test_delegate_fails_closed_on_every_surface(self):
        run = self.parent()
        for name, row in delegation.SURFACES.items():
            with self.subTest(surface=name):
                reason, _exc = self.reason(self.delegate, run, ONE, name)
                self.assertEqual(reason, "surface_disabled" if row["supported"] else "surface_unsupported")
        self.assertEqual(self.reason(self.delegate, run, ONE, "nope")[0], "unknown_surface")
        with enabled():
            self.assertEqual(self.reason(self.delegate, run, ONE, "codex-cli")[0], "surface_unsupported")

    def test_a_grant_issued_while_enabled_is_not_redeemed_once_disabled(self):
        run = self.parent()
        with enabled():
            grant = self.delegate(run)
        self.assertFalse(self.redeem(grant))
        self.child_session_has_no_arming()


class GrantTest(DelegationCase):
    def setUp(self):
        super().setUp()
        patcher = enabled()
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_only_a_hash_is_stored_and_the_record_is_private(self):
        run = self.parent()
        grant = self.delegate(run)
        record = self.run_dir(run) / delegation.DELEGATIONS_FILE
        self.assertNotIn(grant["token"], record.read_text(encoding="utf-8"))
        self.assertEqual(grant["marker"], "[DEVTEAM:DELEGATION {}]".format(grant["token"]))
        self.assertEqual(grant["expires_at"], self.t0 + 600)
        if os.name == "posix":
            self.assertEqual(record.stat().st_mode & 0o077, 0)

    def test_delegate_needs_the_hook_claim_of_the_runs_session(self):
        run = self.parent()
        self.assertEqual(self.reason(self.delegate, run, claim=False)[0], "not_claimed")
        for payload in ({"session_id": "other"}, {"session_id": SESSION, "agent_id": "a-1"},
                        {"session_id": SESSION, "parent_id": "p"}):
            with self.subTest(payload=payload):
                self.assertFalse(delegation.claim_delegate(self.root, payload, run["run_id"])["claimed"])
        self.claim_delegate(run)
        self.delegate(run, claim=False)
        self.assertEqual(self.reason(self.delegate, run, TWO, claim=False)[0], "not_claimed")

    def test_delegate_refuses_bad_branches_dirty_trees_and_other_providers(self):
        run = self.parent()
        self.assertEqual(self.reason(self.delegate, run, "feat/overnight")[0], "not_run_branch")
        self.assertEqual(self.reason(self.delegate, run, ONE, "opencode")[0], "surface_mismatch")
        (self.trees[ONE] / "loose.txt").write_text("x", encoding="utf-8")
        self.assertEqual(self.reason(self.delegate, run)[0], "dirty_tree")

    def test_a_forged_or_quoted_marker_arms_nothing_and_pauses_nothing_else(self):
        run = self.parent()
        grant = self.delegate(run)
        forged = dict(grant, marker=delegation.marker_line("b" * 43))
        self.assertFalse(self.redeem(forged))
        for text in ("see:\n" + grant["marker"], "> " + grant["marker"]):
            self.assertFalse(autopilot.arm(self.root, PROMPT_PAYLOADS["claude"](text, CHILD), provider="claude")["armed"])
        self.child_session_has_no_arming()
        # The parent receiving its own brief back is not the user returning.
        self.assertFalse(self.redeem(grant, session=SESSION))
        self.assertFalse(autopilot.pause(self.root, self.brief(grant, session=SESSION))["paused"])
        self.assertEqual(self.stored(run)["status"], "active")
        self.assertEqual(self.grants(run)[0]["state"], "issued")

    def test_wrong_session_sub_agent_provider_and_project_are_refused(self):
        run = self.parent()
        grant = self.delegate(run)
        self.assertFalse(self.redeem(grant, session=SESSION))
        for mark in support.SUBAGENT_MARKS.values():
            mark = {k: v for k, v in mark.items() if k != "agent_type"}
            self.assertFalse(self.redeem(grant, **mark))
        self.assertFalse(self.redeem(grant, "codex"))
        elsewhere = self.tmp / "elsewhere"
        elsewhere.mkdir()
        git(elsewhere, "init", "-q")
        self.assertFalse(self.redeem(grant, cwd=str(elsewhere)))
        self.assertTrue(self.redeem(grant, cwd=str(self.root)))

    def test_a_moved_head_another_checkout_expiry_and_replay_are_refused(self):
        run = self.parent()
        grant = self.delegate(run)
        self.assertFalse(self.redeem(grant, now=self.t0 + 600))
        git(self.trees[ONE], "checkout", "-q", "--detach")
        self.assertFalse(self.redeem(grant))
        git(self.trees[ONE], "checkout", "-q", ONE)
        self.work()
        self.assertFalse(self.redeem(grant))
        grant = self.delegate(run)
        self.assertTrue(self.redeem(grant))
        self.assertFalse(self.redeem(grant))
        self.assertFalse(self.redeem(grant, session="second"))
        self.child_session_has_no_arming("second")

    def test_a_session_with_a_run_or_the_users_own_arming_is_not_taken_over(self):
        run = self.parent()
        grant = self.delegate(run)
        self.arm(session=CHILD)
        self.assertFalse(self.redeem(grant))
        self.assertEqual(jsonio.read_json(self.armed_file(CHILD))["source"], "typed")

    def test_paused_ended_and_expired_parents_redeem_nothing(self):
        run = self.parent()
        grant = self.delegate(run)
        self.pause()
        self.assertFalse(self.redeem(grant))
        self.assertEqual(self.reason(self.delegate, run, TWO)[0], "no_active_run")
        autopilot.end(self.root, "stopped", run_id=run["run_id"])
        self.assertFalse(self.redeem(grant))
        self.assertEqual(self.grants(run)[0]["state"], "revoked")

    def test_a_crashed_parent_past_its_deadline_redeems_nothing(self):
        run = self.parent(hours=0.05)
        grant = self.delegate(run)
        self.assertFalse(self.redeem(grant, now=run["until"]))

    def test_delegating_again_revokes_the_unused_grant_and_a_redeemed_one_blocks(self):
        run = self.parent()
        first = self.delegate(run)
        second = self.delegate(run)
        self.assertFalse(self.redeem(first))
        self.assertEqual([g["state"] for g in self.grants(run)], ["revoked", "issued"])
        self.assertTrue(self.redeem(second))
        self.assertEqual(self.reason(self.delegate, run)[0], "child_live")

    def test_two_processes_redeem_one_grant_and_exactly_one_wins(self):
        run = self.parent()
        grant = self.delegate(run)
        context = multiprocessing.get_context("spawn")
        ready, out = context.Barrier(2), context.Queue()
        workers = [context.Process(target=_redeem_worker, args=(str(self.root), self.brief(grant, session=name), ready, out))
                   for name in ("c-1", "c-2")]
        for worker in workers:
            worker.start()
        results = sorted(out.get(timeout=60) for _ in workers)
        for worker in workers:
            worker.join(30)
        self.assertEqual(results, [False, True])
        self.assertEqual(len(self.armings()), 1)

    def test_the_child_start_is_bound_to_the_branch_worktree_head_and_deadline(self):
        run = self.parent(hours=2)
        grant = self.delegate(run)
        self.assertTrue(self.redeem(grant))
        self.assertEqual(self.reason(self.child_start, TWO)[0], "delegation_mismatch")
        both = [(b, str(self.trees[b])) for b in (ONE, TWO)]
        self.assertEqual(self.reason(self.child_start, branches=both)[0], "delegation_mismatch")
        self.assertEqual(self.reason(self.child_start, allow=("push",))[0], "authorization_not_granted")
        self.work(name="moved.txt")
        self.assertEqual(self.reason(self.child_start)[0], "delegation_head_moved")
        git(self.trees[ONE], "reset", "-q", "--hard", "HEAD~1")
        child = self.child_start(hours=20)
        self.assertEqual(child["until"], run["until"])
        self.assertEqual(child["authorizations"], {"push": False, "draft_pr": False})
        self.assertEqual((child["parent_run_id"], child["parent_session_id"], child["sprint"]),
                         (run["run_id"], SESSION, "a-1"))
        self.assertEqual(self.grants(run)[0]["child_run_id"], child["run_id"])
        self.assertEqual(self.reason(self.child_start)[0], "not_armed")

    def test_the_child_start_needs_an_active_parent(self):
        run = self.parent()
        grant = self.delegate(run)
        self.assertTrue(self.redeem(grant))
        self.pause()
        self.assertEqual(self.reason(self.child_start)[0], "parent_inactive")

    def test_an_unrelated_run_still_cannot_take_a_held_branch(self):
        self.parent()
        self.arm(session="intruder")
        self.assertEqual(self.reason(self.child_start, session="intruder")[0], "run_active")

    def test_on_every_provider_a_child_runs_and_reports_to_its_parent(self):
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                run = self.parent(provider)
                grant, child = self.child(run, session="child-" + provider, provider=provider)
                self.assertEqual(child["provider"], provider)
                autopilot.end(self.root, "done", run_id=child["run_id"])
                autopilot.end(self.root, "done", run_id=run["run_id"])

    def test_the_child_cannot_delegate_merge_push_or_open_a_pr(self):
        run = self.parent()
        _grant, child = self.child(run)
        self.assertFalse(delegation.claim_delegate(self.root, {"session_id": CHILD}, child["run_id"])["claimed"])
        self.assertEqual(self.reason(delegation.delegate, self.root, ONE, "a-1", "claude-cli",
                                     run_id=child["run_id"])[0], "child_run")
        self.assertEqual(self.reason(autopilot.merge, self.trees[ONE], TWO, run_id=child["run_id"])[0], "child_run")
        for call in (autopilot.push, autopilot.draft_pr):
            self.assertEqual(self.reason(call, self.root, run_id=child["run_id"])[0], "authorization_not_granted")

    def test_the_parent_writes_no_delegated_branch_until_the_child_ends(self):
        run = self.parent(allow=())
        _grant, child = self.child(run)
        self.work()
        merge = lambda source, branch: autopilot.merge(self.root, source, branch=branch, run_id=run["run_id"])
        self.assertEqual(self.reason(merge, TWO, ONE)[0], "child_live")
        self.assertEqual(self.reason(merge, ONE, TWO)[0], "child_live")
        autopilot.end(self.trees[ONE], "done", run_id=child["run_id"])
        recorded = git(self.trees[ONE], "rev-parse", "HEAD")
        self.assertEqual(self.grants(run)[0]["head_end"], recorded)
        self.work(name="late.txt")
        self.assertEqual(self.reason(merge, ONE, TWO)[0], "delegated_head_moved")
        git(self.trees[ONE], "reset", "-q", "--hard", recorded)
        self.assertEqual(merge(ONE, TWO)["merged"]["into"], TWO)

    def test_the_childs_end_is_recorded_and_succeeds_without_the_parent(self):
        run = self.parent()
        _grant, child = self.child(run)
        entry = autopilot.defer(self.trees[ONE], "blocked-tool", {"question": "needs a push"}, run_id=child["run_id"])["entry"]
        autopilot.park(self.trees[ONE], "1", entry["id"], run_id=child["run_id"])
        autopilot.end(self.trees[ONE], "blocked", run_id=child["run_id"])
        grant = self.grants(run)[0]
        self.assertEqual((grant["state"], grant["result"], grant["parked"][0]["id"]), ("ended", "blocked", "1"))
        _grant2, other = self.child(run, TWO, session="second")
        shutil.rmtree(str(self.run_dir(run)))
        autopilot.end(self.trees[TWO], "done", run_id=other["run_id"])
        self.assertEqual(self.stored(other)["status"], "ended")

    def test_ending_the_parent_stops_its_children_and_keeps_their_commits(self):
        run = self.parent()
        _grant, child = self.child(run)
        head = self.work()
        pending = self.delegate(run, TWO)
        self.assertTrue(self.redeem(pending, session="second"))
        autopilot.end(self.root, "stopped", run_id=run["run_id"])
        stored = self.stored(child)
        self.assertEqual((stored["status"], stored["end_reason"]), ("ended", "stopped"))
        self.assertIn(run["run_id"], stored["end_detail"])
        self.assertEqual(git(self.root, "rev-parse", ONE), head)
        self.assertEqual([g["state"] for g in self.grants(run)], ["ended", "revoked"])
        self.child_session_has_no_arming("second")

    def test_an_expired_parent_stops_its_children_on_the_next_sweep(self):
        run = self.parent(hours=1)
        _grant, child = self.child(run)
        data = self.stored(run)
        data["started_at"] -= 30 * 3600
        jsonio.write_json_atomic(self.run_dir(run) / "run.json", data)
        self.assertEqual(autopilot.status(self.root)["runs"], [])
        self.assertEqual(self.stored(child)["status"], "ended")

    def test_a_resumed_child_stays_inside_the_parents_deadline(self):
        run = self.parent(hours=2)
        _grant, child = self.child(run)
        self.assertTrue(autopilot.pause(self.root, PROMPT_PAYLOADS["claude"]("hi", CHILD))["paused"])
        self.assertEqual(self.stored(run)["status"], "active")
        self.arm(session=CHILD)
        resumed = autopilot.resume(self.root, hours=20, now=self.t0, run_id=child["run_id"])["run"]
        self.assertEqual(resumed["until"], run["until"])

    def test_a_parent_waiting_on_children_is_not_stalled(self):
        run = self.parent()
        self.child(run)
        payload = {"session_id": SESSION, "hook_event_name": "Stop", "last_assistant_message": "waiting"}
        for _ in range(autopilot.NO_PROGRESS_STOPS + 2):
            result = autopilot.stop_check(self.root, payload)
            self.assertTrue(result["block"])
        self.assertIn("children --run {} --wait".format(run["run_id"]), result["reason"])
        self.assertEqual(self.stored(run)["status"], "active")

    def test_the_childs_closing_turn_asks_nothing(self):
        run = self.parent()
        _grant, child = self.child(run)
        payload = {"session_id": CHILD, "hook_event_name": "Stop", "last_assistant_message": "x"}
        result = autopilot.stop_check(self.root, payload, now=child["until"])
        self.assertIn("report for the parent", result["reason"])

    def test_children_wakes_on_a_change_and_times_out(self):
        run = self.parent()
        _grant, child = self.child(run)
        clock = iter(range(0, 1000))
        idle = delegation.children(self.root, run_id=run["run_id"], wait=True, timeout=3, sleep=lambda _s: None,
                                   clock=lambda: next(clock))
        self.assertEqual((idle["changed"], idle["timed_out"]), (False, True))

        def finish(_seconds):
            autopilot.end(self.trees[ONE], "done", run_id=child["run_id"])

        woke = delegation.children(self.root, run_id=run["run_id"], wait=True, timeout=30, sleep=finish)
        self.assertEqual((woke["changed"], woke["children"][0]["state"], woke["children"][0]["result"]),
                         (True, "ended", "done"))
        nothing = delegation.children(self.root, wait=True, timeout=30, sleep=self.fail)
        self.assertEqual((nothing["run_id"], nothing["changed"], nothing["timed_out"]), (run["run_id"], False, False))

    def test_status_and_report_carry_the_children(self):
        run = self.parent()
        _grant, child = self.child(run)
        self.assertEqual(autopilot.status(self.root, run_id=run["run_id"])["children"][0]["child_run_id"],
                         child["run_id"])
        self.assertNotIn("children", autopilot.status(self.root, run_id=child["run_id"]))
        report = autopilot.report(self.root, run_id=run["run_id"])
        self.assertIn("## Forked sprints", autopilot.render_report(report))

    def test_the_cli_exposes_the_verbs_as_json(self):
        run = self.parent()
        self.delegate(run)
        code, out, err = self.run_cli("autopilot", "surfaces", "--json")
        self.assertEqual(code, 0, err)
        self.assertNotIn('"enabled": true', out)
        code, out, err = self.run_cli("autopilot", "delegate", "--path", str(self.root), "--branch", ONE,
                                      "--sprint", "a-1", "--surface", "claude-cli", "--json")
        self.assertNotEqual(code, 0)
        self.assertIn("surface_disabled", out + err)
        code, out, err = self.run_cli("autopilot", "children", "--path", str(self.root), "--run", run["run_id"], "--json")
        self.assertEqual(code, 0, err)
        self.assertIn('"delegation_id"', out)


class ParentLimitTest(DelegationCase):
    def setUp(self):
        super().setUp()
        patcher = enabled()
        patcher.start()
        self.addCleanup(patcher.stop)

    def merge(self, run, source, into=TWO, **kwargs):
        kwargs.setdefault("now", self.t0)
        return autopilot.merge(self.root, source, branch=into, run_id=run["run_id"], **kwargs)

    def finish(self, child, branch=ONE):
        autopilot.end(self.trees[branch], "done", run_id=child["run_id"])

    def commit_in(self, branch, name, text):
        tree = self.trees[branch]
        (tree / name).write_text(text, encoding="utf-8")
        git(tree, "add", "-A")
        git(tree, "commit", "-qm", "edit " + name)

    def live_child_runs(self):
        return [r for _d, r in autopilot._live_runs(self.root) if r.get("parent_run_id")]

    def test_no_other_name_of_a_live_childs_work_merges(self):
        run = self.parent()
        self.child(run)
        head = self.work()
        git(self.root, "branch", "copy/of-one", head)
        aliases = ("heads/" + ONE, ONE + "~0", ONE + "^{}", head, head[:9], ONE.upper())
        for source in aliases:
            with self.subTest(source=source):
                self.assertEqual(self.reason(self.merge, run, source)[0], "source_not_branch")
        for source in (ONE, "refs/heads/" + ONE, "copy/of-one"):
            with self.subTest(source=source):
                self.assertEqual(self.reason(self.merge, run, source)[0], "child_live")
        git(self.trees[ONE], "branch", "-m", ONE, "x/renamed")
        self.assertEqual(self.reason(self.merge, run, "x/renamed")[0], "child_live")
        self.assertNotEqual(git(self.trees[TWO], "rev-parse", "HEAD"), head)

    def test_the_base_still_merges_while_a_child_is_live(self):
        run = self.parent()
        self.child(run)
        self.work()
        self.assertEqual(self.merge(run, run["base_branch"])["merged"]["into"], TWO)

    def test_a_lapsed_child_is_ended_and_recorded_before_the_parent_merges(self):
        run = self.parent(hours=5)
        grant = self.delegate(run)
        self.assertTrue(self.redeem(grant))
        child = self.child_start(hours=1)
        head = self.work()
        later = child["until"] + 5
        self.assertEqual(delegation.rows(self.root, self.run_dir(run), later)[0]["state"], "started")
        self.assertEqual(self.merge(run, ONE, now=later)["merged"]["into"], TWO)
        self.assertEqual((self.stored(child)["status"], self.stored(child)["end_reason"]), ("ended", "expired"))
        self.assertEqual(self.grants(run)[0]["head_end"], head)

    def test_a_crash_in_the_childs_start_leaves_no_run_the_parent_cannot_stop(self):
        run = self.parent()
        grant = self.delegate(run)
        self.assertTrue(self.redeem(grant))
        with mock.patch.object(autopilot, "_write_run", side_effect=OSError("crash")):
            self.assertRaises(OSError, self.child_start)
        self.assertEqual(self.live_child_runs(), [])
        self.assertEqual(self.reason(self.child_start)[0], "delegation_invalid")

    def test_the_parents_end_stops_a_child_its_grant_never_recorded(self):
        run = self.parent()
        grant = self.delegate(run)
        self.assertTrue(self.redeem(grant))
        with mock.patch.object(delegation, "mark_started"):
            child = self.child_start()
        autopilot.end(self.root, "stopped", run_id=run["run_id"])
        self.assertEqual(self.stored(child)["status"], "ended")

    def test_one_child_that_fails_to_end_does_not_keep_the_others_running(self):
        run = self.parent()
        _g, one = self.child(run)
        _g, two = self.child(run, TWO, session="second")
        real = delegation._end_child

        def flaky(root, child_id, *args):
            if child_id == one["run_id"]:
                raise OSError("busy")
            return real(root, child_id, *args)

        with mock.patch.object(delegation, "_end_child", side_effect=flaky):
            autopilot.end(self.root, "stopped", run_id=run["run_id"])
        self.assertEqual(self.stored(two)["status"], "ended")

    def test_push_and_draft_pr_refuse_a_head_that_moved_after_the_child(self):
        run = self.parent()
        _g, child = self.child(run)
        self.work()
        self.finish(child)
        self.work(name="late.txt")
        gate = lambda: autopilot._refuse_delegated(self.root, self.run_dir(run), ONE, self.t0)
        self.assertEqual(self.reason(gate)[0], "delegated_head_moved")

    def test_the_parents_own_merge_moves_the_recorded_head(self):
        run = self.parent()
        _g, child = self.child(run)
        self.work()
        self.finish(child)
        git(self.root, "branch", "extra", run["base_branch"])
        merged = self.merge(run, "extra", into=ONE)["merged"]
        self.commit_in(TWO, "two.txt", "two")
        merged = self.merge(run, TWO, into=ONE)["merged"]
        self.assertEqual(self.grants(run)[0]["head_end"], merged["head"])
        autopilot._refuse_delegated(self.root, self.run_dir(run), ONE, self.t0)

    def test_a_dependent_sprint_builds_on_its_predecessor(self):
        run = self.parent()
        _g, child = self.child(run)
        head = self.work()
        self.finish(child)
        self.assertEqual(self.merge(run, ONE)["merged"]["into"], TWO)
        git(self.trees[TWO], "merge-base", "--is-ancestor", head, "HEAD")
        _g2, second = self.child(run, TWO, session="second")
        self.assertEqual(second["branches"][0]["branch"], TWO)

    def test_a_conflicting_predecessor_is_aborted_and_the_sprint_still_delegates(self):
        run = self.parent()
        _g, child = self.child(run)
        self.commit_in(ONE, "same.txt", "one")
        self.finish(child)
        self.commit_in(TWO, "same.txt", "two")
        self.assertEqual(self.reason(self.merge, run, ONE)[0], "merge_conflict")
        self.assertEqual(git(self.trees[TWO], "status", "--porcelain"), "")
        self.assertEqual(self.delegate(run, TWO)["branch"], TWO)

    def test_a_delegation_disabled_or_revoked_before_start_is_invalid(self):
        run = self.parent()
        grant = self.delegate(run)
        self.assertTrue(self.redeem(grant))
        off = {name: dict(row, enabled=False) for name, row in delegation.SURFACES.items()}
        with mock.patch.dict(delegation.SURFACES, off):
            self.assertEqual(self.reason(self.child_start)[0], "delegation_invalid")

    def revoke(self, run, delegation_id, claim=True):
        if claim:
            self.claim_delegate(run)
        return delegation.revoke(self.root, delegation_id, run_id=run["run_id"], now=self.t0)

    def test_revoke_frees_an_unused_grant_and_ends_one_running_child(self):
        run = self.parent()
        unused = self.delegate(run)
        self.assertEqual(self.reason(self.revoke, run, unused["delegation_id"], False)[0], "not_claimed")
        self.assertEqual(self.revoke(run, unused["delegation_id"])["state"], "revoked")
        self.assertFalse(self.redeem(unused))
        self.assertEqual(self.reason(self.revoke, run, unused["delegation_id"])[0], "delegation_not_live")
        self.assertEqual(self.reason(self.revoke, run, "dg-nope")[0], "no_such_delegation")
        grant, child = self.child(run)
        _g, other = self.child(run, TWO, session="second")
        head = self.work()
        ended = self.revoke(run, grant["delegation_id"])
        self.assertEqual((ended["state"], ended["head_end"]), ("ended", head))
        self.assertEqual(self.stored(child)["end_reason"], "stopped")
        self.assertEqual(self.stored(other)["status"], "active")
        self.assertEqual(self.delegate(run)["branch"], ONE)
        self.assertEqual(self.reason(delegation.revoke, self.root, grant["delegation_id"],
                                     run_id=other["run_id"], now=self.t0)[0], "child_run")

    def test_a_grant_started_before_its_run_is_readable_is_not_reported_ended(self):
        run = self.parent()
        self.child(run)
        real, seen = delegation._child_run, []

        def late(root, grant):
            seen.append(grant["id"])
            return None if len(seen) == 1 else real(root, grant)

        with mock.patch.object(delegation, "_child_run", side_effect=late):
            row = delegation.rows(self.root, self.run_dir(run), self.t0)[0]
        self.assertEqual((row["state"], row["run_status"]), ("started", "active"))

    def test_revoke_works_while_the_parent_is_paused_and_nothing_else_does(self):
        run = self.parent()
        grant, child = self.child(run)
        self.pause()
        payload = dict(_bash("claude", "devteam autopilot delegate --run {} --revoke {}".format(
            run["run_id"], grant["delegation_id"])), session_id=SESSION, cwd=str(self.root))
        self.assertEqual(autopilot_guard.pre_tool(str(self.root), dict(payload, session_id="intruder")) == "", False)
        self.assertEqual(self.reason(self.revoke, run, grant["delegation_id"], False)[0], "not_claimed")
        with mock.patch.object(autopilot, "_now", return_value=self.t0):
            self.assertEqual(autopilot_guard.pre_tool(str(self.root), payload), "")
        self.assertEqual(self.revoke(run, grant["delegation_id"], False)["state"], "ended")
        self.assertEqual(self.stored(child)["status"], "ended")
        self.assertEqual(self.reason(self.delegate, run, TWO)[0], "no_active_run")

    def test_a_merge_whose_record_could_not_be_written_is_still_accepted(self):
        run = self.parent()
        _g, child = self.child(run)
        self.work()
        self.finish(child)
        self.commit_in(TWO, "two.txt", "two")
        before = self.grants(run)[0]["head_end"]
        with mock.patch.object(delegation, "record_merge", side_effect=lambda *a: None):
            self.merge(run, TWO, into=ONE)
        self.assertEqual(self.grants(run)[0]["head_end"], before)
        autopilot._refuse_delegated(self.root, self.run_dir(run), ONE, self.t0)
        self.commit_in(TWO, "more.txt", "more")
        self.merge(run, TWO, into=ONE)
        autopilot._refuse_delegated(self.root, self.run_dir(run), ONE, self.t0)
        self.work(name="late.txt")
        self.assertEqual(self.reason(autopilot._refuse_delegated, self.root, self.run_dir(run), ONE, self.t0)[0],
                         "delegated_head_moved")

    def test_a_busy_lock_after_the_merge_does_not_fail_it(self):
        run = self.parent()
        _g, child = self.child(run)
        self.work()
        self.finish(child)
        head = git(self.trees[ONE], "rev-parse", "HEAD")
        with mock.patch.object(autopilot, "_lock", side_effect=delegation.ConflictError("busy")):
            delegation.record_merge(self.root, self.run_dir(run), ONE, head, head)

    def test_revoke_from_the_cli_takes_no_grant_arguments(self):
        run = self.parent()
        grant = self.delegate(run)
        call = ("autopilot", "delegate", "--path", str(self.root), "--run", run["run_id"], "--revoke",
                grant["delegation_id"], "--json")
        code, out, err = self.run_cli(*call, "--branch", ONE)
        self.assertNotEqual(code, 0, out)
        self.claim_delegate(run, int(time.time()))
        code, out, err = self.run_cli(*call)
        self.assertEqual(code, 0, err)
        self.assertIn('"revoked"', out)

    def test_the_step_ids_of_a_start_are_the_ones_step_takes(self):
        run = self.parent()
        self.assertEqual([s["id"] for s in run["steps"]], ["1", "2", "3"])
        for step in run["steps"]:
            done = autopilot.set_step(self.root, step["id"], "done", run_id=run["run_id"], now=self.t0)["run"]
        self.assertTrue(all(s["status"] == "done" for s in done["steps"]))


class GuardTest(DelegationCase):
    CALL = "devteam autopilot delegate --run {run} --branch " + ONE + " --sprint a-1 --surface claude-cli --json"

    def refusal(self, payload):
        return autopilot_guard.pre_tool(str(self.root), payload)

    def call(self, run, provider="claude", session=SESSION, **extra):
        payload = _bash(provider, self.CALL.format(run=run["run_id"]))
        payload.update(session_id=session, cwd=str(self.root), **extra)
        if "sessionID" in payload:
            payload["sessionID"] = session
        return payload

    def claimed(self, run):
        path = self.run_dir(run) / delegation.DELEGATIONS_FILE
        return "claim" in jsonio.read_json(path, default={})

    def test_the_owner_is_claimed_and_others_and_sub_agents_are_refused_on_every_provider(self):
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                run = self.parent(provider)
                self.assertIn("from a session other", self.refusal(self.call(run, provider, session="intruder")))
                for mark, fields in support.SUBAGENT_MARKS.items():
                    self.assertIn("sub-agent", self.refusal(self.call(run, provider, **fields)), mark)
                self.assertFalse(self.claimed(run))
                self.assertEqual(self.refusal(self.call(run, provider)), "")
                self.assertTrue(self.claimed(run))
                autopilot.end(self.root, "done", run_id=run["run_id"])

    def test_a_child_run_is_refused_delegate_by_the_guard(self):
        run = self.parent()
        with enabled():
            _grant, child = self.child(run)
        refused = self.refusal(self.call(child, session=CHILD))
        self.assertIn("forked sprint run", refused)

    def test_the_revoke_form_is_gated_like_delegate(self):
        run = self.parent()
        command = "devteam autopilot delegate --run {} --revoke dg-00000000 --json".format(run["run_id"])
        payload = dict(_bash("claude", command), session_id=SESSION, cwd=str(self.root))
        self.assertIn("from a session other", self.refusal(dict(payload, session_id="intruder")))
        self.assertIn("sub-agent", self.refusal(dict(payload, agent_id="a-1")))
        self.assertEqual(self.refusal(payload), "")
        self.assertTrue(self.claimed(run))

    def test_a_delegate_that_is_not_one_plain_command_is_refused(self):
        run = self.parent()
        call = self.CALL.format(run=run["run_id"])
        for command in (call + " | cat", "bash -c '{}'".format(call), "cd /tmp && " + call, call.replace(ONE, "$B")):
            with self.subTest(command=command):
                payload = dict(_bash("claude", command), session_id=SESSION, cwd=str(self.root))
                self.assertTrue(self.refusal(payload))
        self.assertFalse(self.claimed(run))

    def test_the_wait_and_the_read_verbs_pass_during_a_run_also_in_the_background(self):
        self.parent()
        for command in ("devteam autopilot children --wait --timeout 600 --json", "devteam autopilot surfaces --json"):
            payload = dict(_bash("claude", command), session_id=SESSION, cwd=str(self.root))
            payload["tool_input"]["run_in_background"] = True
            self.assertEqual(self.refusal(payload), "", command)

    def test_the_record_is_protected_and_redemption_is_hook_only(self):
        run = self.parent()
        record = str(self.run_dir(run) / delegation.DELEGATIONS_FILE)
        calls = [_bash("claude", "echo x > " + record),
                 {"session_id": SESSION, "hook_event_name": "PreToolUse", "tool_name": "Write",
                  "tool_input": {"file_path": record, "content": "{}"}},
                 _bash("claude", "python3 -c 'from devteam import autopilot_delegation as d; d.redeem(1, 2)'"),
                 _bash("claude", "devteam autopilot arm --json")]
        for payload in calls:
            with self.subTest(payload=payload):
                self.assertIn("Refused", self.refusal(payload))


class FenceTest(DelegationCase):
    """A forked run that ended leaves its session with reads and the report, until the user types there."""

    def setUp(self):
        super().setUp()
        # The guard reads the real clock, the fixtures run on `t0`.
        for patcher in (enabled(), mock.patch.object(autopilot, "_now", return_value=self.t0)):
            patcher.start()
            self.addCleanup(patcher.stop)

    def tool(self, provider, command, session=CHILD):
        payload = dict(_bash(provider, command), cwd=str(self.root))
        payload["sessionID" if "sessionID" in payload else "session_id"] = session
        return payload

    def named(self, tool, session=CHILD, **extra):
        return dict({"session_id": session, "hook_event_name": "PreToolUse", "tool_name": tool,
                     "tool_input": {"file_path": str(self.root / "a.txt"), "content": "x", "message": "go"},
                     "cwd": str(self.root)}, **extra)

    def refusal(self, payload):
        return autopilot_guard.pre_tool(str(self.root), payload)

    def fenced(self, session=CHILD, now=None):
        return autopilot.fence(self.root, {"session_id": session}, now or self.t0)

    def refused(self, payload):
        return "the forked sprint run" in self.refusal(payload)

    def ended_child(self, provider="claude"):
        run = self.parent(provider)
        grant, child = self.child(run, provider=provider)
        return run, grant, child

    def finish(self, child):
        autopilot.end(self.trees[ONE], "done", run_id=child["run_id"])

    def prompt(self, text, provider="claude", session=CHILD):
        return autopilot.pause(self.root, PROMPT_PAYLOADS[provider](text, session), provider=provider, now=self.t0)

    def test_every_way_a_child_ends_fences_its_session(self):
        def own_end(run, grant, child):
            self.finish(child)

        def parent_end(run, grant, child):
            autopilot.end(self.root, "stopped", run_id=run["run_id"])

        def revoke(run, grant, child):
            self.claim_delegate(run)
            delegation.revoke(self.root, grant["delegation_id"], run_id=run["run_id"], now=self.t0)

        for name, ending in (("own end", own_end), ("parent end", parent_end), ("revoke", revoke)):
            with self.subTest(ending=name):
                run, grant, child = self.ended_child()
                self.assertIsNone(self.fenced())
                ending(run, grant, child)
                self.assertEqual((self.fenced()["run_id"], self.fenced()["until"]), (child["run_id"], child["until"]))
                self.assertIn("commits are kept", self.refusal(self.named("Write")))
                self.assertIsNone(self.fenced(SESSION))
                self.prompt("thanks")
                self.assertIsNone(self.fenced())
                self.assertEqual(self.stored(child)["fence_released_at"], self.t0)
                if name != "parent end":
                    autopilot.end(self.root, "done", run_id=run["run_id"])

    def test_the_deadline_lifts_the_fence_and_a_deadline_ending_raises_none(self):
        run, _grant, child = self.ended_child()
        self.finish(child)
        self.assertIsNotNone(self.fenced(now=child["until"] - 1))
        self.assertIsNone(self.fenced(now=child["until"]))
        self.assertIsNone(self.fenced())  # removed, not only ignored
        _g, other = self.child(run, TWO, session="second")
        payload = {"session_id": "second", "hook_event_name": "Stop", "last_assistant_message": "x"}
        result = autopilot.stop_check(self.root, payload, now=other["until"])
        self.assertIn("report for the parent", result["reason"])
        self.assertIsNone(self.fenced("second"))

    def test_on_every_provider_only_the_reports_reads_pass(self):
        cli = REPO_ROOT / "scripts" / "cli" / "devteam"
        allowed = ("git status --porcelain", "git --no-pager log --oneline -5", "git diff --stat main HEAD",
                   "git log -n 3 --format=%h main..HEAD", "git show --name-only HEAD", "git rev-parse --short HEAD",
                   "cat a.txt", "ls -la", "devteam autopilot report ap-x --json", "devteam autopilot status --json",
                   "python3 {} autopilot children --run ap-x --json".format(cli.as_posix()))
        denied = ("git commit -m x", "git add -A", "echo x > a.txt", "rm a.txt", "cat a > b", "ls; rm a",
                  "git log | tee a", "git diff --output=a.txt", "git -c core.pager=x log", "sed -i s/a/b/ a",
                  "cat $(rm a)", "git status\nrm a", "devteam autopilot end --reason done", "python3 x.py",
                  "X=1 git status")
        denied += (
            # What the shell expands after a word split: braces, globs, tilde, `=cmd`, quotes.
            "git diff {--output=a.txt,HEAD}", "git log -1 -p {--output=a.txt,HEAD}",
            'git -C {.,-c,"diff.external=touch x #"} diff', 'git -C {.,-c,"core.fsmonitor=touch x;false"} status',
            "git diff HEAD~1", "git diff HEAD^", "cat a*", "cat ?", "cat [a]", "cat ~/x", "cat =touch", "cat 'a.txt'",
            "git diff --o'utput'=a.txt", "ls a#b", "ls \\; rm a", "ls\trm", "ls\rrm",
            # Options that write or execute, their abbreviations, and any option not on the verb's list.
            "git diff --outp=a.txt", "git diff --ou=a.txt", "git diff -o a.txt", "git diff --ext-diff",
            "git diff --ext", "git diff --textconv", "git log --exec-path=x", "git --git-dir=x status",
            "git --work-tree=x status", "git --config-env=a.b=C diff", "git status --unknown",
            # `-C` runs an embedded repository's configuration.
            "git -C sub status", "git -C . status",
            # A script named like the CLI in the working directory.
            "python3 devteam autopilot status", "python3 ./devteam autopilot status",
            "./devteam autopilot status", "devteam autopilot report ap-x --out a.txt")
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                run, _grant, child = self.ended_child(provider)
                self.finish(child)
                (self.trees[ONE] / "devteam").write_text("", encoding="utf-8")
                for command in allowed:
                    self.assertEqual(self.refusal(self.tool(provider, command)), "", command)
                for command in denied:
                    self.assertTrue(self.refused(self.tool(provider, command)), command)
                self.assertFalse(self.refused(self.tool(provider, "git commit -m x", session=SESSION)))
                self.assertFalse(self.refused(self.tool(provider, "git commit -m x", session="unrelated")))
                self.prompt("go on", provider)
                self.assertEqual(self.refusal(self.tool(provider, "git commit -m x")), "")
                autopilot.end(self.root, "done", run_id=run["run_id"])
                (self.trees[ONE] / "devteam").unlink()  # the next provider delegates from a clean worktree

    def test_writes_launches_and_remote_writes_are_refused_also_from_a_sub_agent(self):
        _run, _grant, child = self.ended_child()
        self.finish(child)
        for tool in ("Write", "Edit", "apply_patch", "patch", "Agent", "Task", "task", "spawn_agent", "SendMessage",
                     "CronCreate", "Monitor", "mcp__ccd_session__start_session", "mcp__github__create_pull_request",
                     "mcp__trello__trelloWriteCard", "mcp__drive__update_file", "slack_send_message"):
            with self.subTest(tool=tool):
                self.assertTrue(self.refused(self.named(tool)))
        for tool in ("Read", "Grep", "mcp__github__get_issue", "mcp__drive__read_file_content", "update_plan",
                     "todowrite", "AskUserQuestion", "mcp__ccd_turn__end_without_answer"):
            with self.subTest(tool=tool):
                self.assertFalse(self.refused(self.named(tool)))
        self.assertTrue(self.refused(self.named("Write", agent_id="a-1")))
        self.assertTrue(self.refused(self.named("Write", session="sub", parent_id=CHILD)))

    def test_reading_stays_inside_this_projects_repository(self):
        _run, _grant, child = self.ended_child()
        self.finish(child)
        evil = self.trees[ONE] / "fixture"
        for name in ("objects", "refs"):
            (evil / name).mkdir(parents=True)
        (evil / "HEAD").write_text("ref: refs/heads/main\n", encoding="utf-8")
        (evil / "config").write_text("[core]\n\tbare = false\n\tworktree = ..\n", encoding="utf-8")
        for cwd, refused in ((self.root, False), (self.trees[ONE], False), (evil, True)):
            with self.subTest(cwd=cwd.name):
                call = dict(self.tool("claude", "git status"), cwd=str(cwd))
                self.assertEqual(self.refused(call), refused)

    def test_unknown_tools_and_mcp_writes_are_refused(self):
        _run, _grant, child = self.ended_child()
        self.finish(child)
        for tool in ("Skill", "SlashCommand", "exec", "functions.exec", "container.exec", "unified_exec", "js_repl",
                     "multi_tool_use.parallel", "KillShell", "TaskStop", "TeamCreate", "CronDelete", "str_replace_editor",
                     "shell_command", "mcp__x__find_and_replace", "mcp__x__read_and_execute", "mcp__x__get_or_insert",
                     "mcp__x__search_replace", "mcp__x__fetch_and_index", "mcp__x__list_and_kill", "mcp__a__view_edit",
                     "mcp__ctx__ctx_execute", "mcp__ccd_turn__x", "mcp__s__get_file__overwrite", "bash_output",
                     "mcp__terminal__run_in_terminal", "mcp__b__javascript_tool", "slack_update_message"):
            with self.subTest(tool=tool):
                self.assertTrue(self.refused(self.named(tool)))
        for tool in ("Read", "Glob", "Grep", "LS", "WebFetch", "WebSearch", "ToolSearch", "TodoWrite", "BashOutput",
                     "read", "glob", "grep", "list", "webfetch", "todoread", "question", "update_plan", "view_image",
                     "request_user_input", "mcp__ctx__ctx_search", "mcp__trello__trelloReadCard"):
            with self.subTest(tool=tool):
                self.assertFalse(self.refused(self.named(tool)))

    def test_a_live_child_schedules_no_prompt_of_its_own(self):
        _run, _grant, child = self.ended_child()
        tools = ("ScheduleWakeup", "CronCreate", "RemoteTrigger", "mcp__scheduled-tasks__create_scheduled_task",
                 "mcp__scheduled-tasks__run_scheduled_task", "mcp__scheduled-tasks__update_scheduled_task",
                 "codex_app.automation_update")
        for tool in tools:
            with self.subTest(tool=tool):
                self.assertIn("schedules no prompt", self.refusal(self.named(tool)))
                self.assertIn("schedules no prompt", self.refusal(self.named(tool, agent_id="a-1")))
                self.assertNotIn("schedules no prompt", self.refusal(self.named(tool, session=SESSION)))

    def test_a_sub_agents_prompt_does_not_lift_it(self):
        _run, _grant, child = self.ended_child()
        self.finish(child)
        for provider in providers.ALL_PROVIDERS:
            for mark in ({"agent_id": "a-1"}, {"agentId": "a-1"}, {"parent_id": "p"}):
                with self.subTest(provider=provider, mark=mark):
                    autopilot.pause(self.root, dict(PROMPT_PAYLOADS[provider]("go", CHILD), **mark),
                                    provider=provider, now=self.t0)
                    self.assertIsNotNone(self.fenced())

    def test_a_child_the_user_paused_ends_without_a_fence(self):
        run, _grant, child = self.ended_child()
        self.prompt("wait")
        self.assertEqual(self.stored(child)["status"], "paused-by-user")
        autopilot.end(self.root, "stopped", run_id=run["run_id"])
        self.assertEqual(self.stored(child)["status"], "ended")
        self.assertIsNone(self.fenced())

    def test_automation_and_the_parents_message_do_not_lift_it(self):
        run, grant, child = self.ended_child()
        self.finish(child)
        for text in ("Another Claude session sent a message:\ngo on", "<agent-message from=\"p\">go</agent-message>",
                     "<task-notification>x</task-notification>", "[DEVTEAM:AUTOPILOT] continue",
                     grant["marker"] + "\nSPRINT_CHILD: a-1"):
            with self.subTest(text=text):
                self.prompt(text)
                self.assertIsNotNone(self.fenced())
        self.prompt("hello", session=SESSION)
        self.assertIsNotNone(self.fenced())
        self.assertEqual(self.stored(run)["status"], "paused-by-user")

    def test_stop_never_continues_a_fenced_session(self):
        _run, _grant, child = self.ended_child()
        payload = {"session_id": CHILD, "hook_event_name": "Stop", "last_assistant_message": "x",
                   "cwd": str(self.trees[ONE])}
        data = self.stored(child)
        data["counters"]["continuations"] = data["caps"]["max_continuations"]
        jsonio.write_json_atomic(self.run_dir(child) / "run.json", data)
        self.assertFalse(autopilot.stop_check(self.root, payload, now=self.t0)["block"])
        self.assertEqual(self.stored(child)["end_reason"], "stalled")
        self.assertFalse(autopilot.stop_check(self.root, payload, now=self.t0)["block"])

    def test_an_ordinary_run_that_ends_fences_nothing(self):
        run = self.parent()
        autopilot.end(self.root, "done", run_id=run["run_id"])
        self.assertIsNone(self.fenced(SESSION))
        self.assertFalse((autopilot.runs_dir(self.root) / autopilot.FENCES_DIR).exists())


@requires_bash()
class HookScriptTest(DelegationCase, support.HookCase):
    """Through the real hook scripts. The gate is patched in a copy of the scripts tree, since it ships disabled."""

    def hooks_with_surfaces_enabled(self):
        copy = self.tmp / "scripts"
        if not copy.exists():
            shutil.copytree(str(REPO_ROOT / "scripts"), str(copy))
            module = copy / "lib" / "devteam" / "autopilot_delegation.py"
            text = module.read_text(encoding="utf-8")
            module.write_text(re.sub(r'("supported": True, )"enabled": False', r'\1"enabled": True', text),
                              encoding="utf-8")
        return copy / "hooks"

    def submit(self, provider, grant, hooks=None):
        payload = self.brief(grant, provider)
        payload["cwd"] = str(self.root)
        if provider == "opencode":
            del payload["cwd"]
        kwargs = {"hooks": hooks} if hooks else {}
        done = self.run_hook(PROMPT_HOOK, payload, provider=provider, **kwargs)
        self.assertEqual(done.returncode, 0, done.stderr)

    def test_the_prompt_hook_redeems_on_every_provider_only_when_enabled(self):
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                run = self.parent(provider)
                with enabled():
                    grant = self.delegate(run, surface=SURFACE_OF[provider])
                self.submit(provider, grant)
                self.child_session_has_no_arming()
                self.submit(provider, grant, self.hooks_with_surfaces_enabled())
                armed = jsonio.read_json(self.armed_file(CHILD))
                self.assertEqual((armed["source"], armed["provider"]), ("delegation", provider))
                self.assertEqual(self.stored(run)["status"], "active")
                autopilot.end(self.root, "done", run_id=run["run_id"])

    def test_the_gates_hold_a_fenced_session_and_the_users_prompt_frees_it_on_every_provider(self):
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                run = self.parent(provider)
                with enabled():
                    _grant, child = self.child(run, provider=provider)
                autopilot.end(self.root, "stopped", run_id=run["run_id"])
                # No run is live now: only the fence can make the gates reach the guard.
                call = dict(_bash(provider, "git commit -m x"), cwd=str(self.trees[ONE]))
                key = "sessionID" if "sessionID" in call else "session_id"
                call[key] = CHILD
                done = self.run_hook(GUARD, call, provider=provider)
                self.assertEqual(done.returncode, 2, done.stderr)
                self.assertIn(child["run_id"], done.stderr)
                self.assertEqual(self.run_hook(GUARD, dict(call, **{key: "unrelated"}), provider=provider).returncode, 0)
                prompt = dict(PROMPT_PAYLOADS[provider]("carry on", CHILD), cwd=str(self.root))
                done = self.run_hook(PROMPT_HOOK, prompt, provider=provider)
                self.assertEqual(done.returncode, 0, done.stderr)
                self.assertEqual(self.run_hook(GUARD, call, provider=provider).returncode, 0)

    def test_an_unreadable_fence_lib_still_holds_a_fenced_session(self):
        run = self.parent()
        with enabled():
            _grant, child = self.child(run)
        autopilot.end(self.root, "stopped", run_id=run["run_id"])
        hooks = self.hooks_with_surfaces_enabled()
        (hooks / "lib" / "autopilot-fence.sh").unlink()
        call = {"session_id": CHILD, "hook_event_name": "PreToolUse", "tool_name": "Write", "cwd": str(self.trees[ONE]),
                "tool_input": {"file_path": str(self.trees[ONE] / "a.txt"), "content": "x"}}
        done = self.run_hook(GUARD, call, hooks=hooks)
        self.assertEqual(done.returncode, 2, done.stderr)
        self.assertIn(child["run_id"], done.stderr)
        self.assertIn("autopilot-fence.sh", done.stderr)

    def test_the_shell_gate_stamps_the_delegate_claim(self):
        run = self.parent()
        payload = dict(_bash("claude", GuardTest.CALL.format(run=run["run_id"])), session_id=SESSION, cwd=str(self.root))
        done = self.run_hook(GUARD, payload)
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        self.assertIn("claim", jsonio.read_json(self.run_dir(run) / delegation.DELEGATIONS_FILE))


@requires_bash()
class FencePathTest(support.HookCase):
    """The paths Git for Windows hands a hook, simulated with names only a POSIX filesystem can hold."""

    def test_a_hook_started_by_a_backslash_path_finds_the_fence_lib(self):
        hooks = self.tmp / "hooks-copy"
        shutil.copytree(str(REPO_ROOT / "scripts" / "hooks"), str(hooks))
        name = GUARD.replace("/", "\\")
        shutil.copy(str(hooks / GUARD), str(hooks / name))
        payload = {"session_id": CHILD, "hook_event_name": "PreToolUse", "tool_name": "Read", "tool_input": {}}
        done = subprocess.run([self.bash_exe, name], input=json.dumps(payload), capture_output=True, text=True,
                              cwd=str(hooks), timeout=120)
        self.assertEqual((done.returncode, done.stdout, done.stderr), (0, "", ""))

    def test_the_fence_is_found_from_windows_shaped_paths(self):
        project = self.tmp / "C:" / "proj"
        fences = project / ".dev-team-agents" / "user-data" / "autopilot-runs" / "fences"
        fences.mkdir(parents=True)
        (fences / "{}.json".format(CHILD)).write_text("{}", encoding="utf-8")
        (project / ".git").mkdir()
        (project / "sub").mkdir()
        outside = self.tmp / "nowhere"
        outside.mkdir()
        deep = "C:\\proj\\sub"
        lib = REPO_ROOT / "scripts" / "hooks" / "lib" / "autopilot-fence.sh"
        script = 'cd "$1" && PWD="$2" && . "$3" && devteam_autopilot_fenced "$4"'
        plain = json.dumps({"session_id": CHILD})
        for case, pwd, env, payload in (("PWD", deep, "", plain), ("CLAUDE_PROJECT_DIR", str(outside), deep, plain),
                                        ("payload cwd", str(outside), "",
                                         json.dumps({"session_id": CHILD, "cwd": deep}))):
            with self.subTest(case=case):
                done = subprocess.run([self.bash_exe, "-c", script, "-", str(self.tmp), pwd, str(lib), payload],
                                      capture_output=True, text=True, timeout=60,
                                      env=dict(os.environ, CLAUDE_PROJECT_DIR=env))
                self.assertEqual((done.returncode, done.stderr), (0, ""))


if __name__ == "__main__":
    unittest.main()
