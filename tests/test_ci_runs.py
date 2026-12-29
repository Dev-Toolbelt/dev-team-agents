"""Coverage for `.github/scripts/ci/ci_runs.py` and the workflows that call it.

The decisions are pure functions over the JSON the GitHub API returns, so they are tested here
without the network. The workflows themselves can only run on GitHub, so `WorkflowContractTest`
reads them as text and checks what this change relies on: a tag no longer runs CI, every job of a
release waits for `ci-passed`, the retry reacts to the right workflows and only for this
repository, the provider contracts still cover every provider, no workflow uses a macOS runner
at all, and a release requires the `macos-gate` status (ADR-0134).
"""

from __future__ import annotations

import importlib.util
import itertools
import json
import re
import unittest
from pathlib import Path
from unittest import mock

from devteam_support import REPO_ROOT

from devteam import providers

WORKFLOWS = REPO_ROOT / ".github" / "workflows"
SCRIPT = REPO_ROOT / ".github" / "scripts" / "ci" / "ci_runs.py"

_spec = importlib.util.spec_from_file_location("ci_runs", SCRIPT)
ci_runs = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ci_runs)

LOSS = [{"annotation_level": "failure",
         "message": "The job was not acquired by Runner of type hosted even after multiple attempts"},
        {"annotation_level": "notice", "message": "Due to capacity constraints, jobs targeting macOS arm64 runners "
                                                   "may experience longer queue times."}]
TEST_FAILURE = [{"annotation_level": "failure", "message": "Process completed with exit code 1."}]
TIMED_OUT = [{"annotation_level": "failure",
              "message": "The job running on runner X has exceeded the maximum execution time of 360 minutes."}]


def job(job_id, conclusion, ran=None):
    """A job as the API lists it. A red job that never got a runner has no runner and no step,
    which is how the API showed the lost macOS jobs of 2026-11-30."""
    if ran is None:
        ran = conclusion not in ("cancelled",)
    return {"id": job_id, "name": "job %s" % job_id, "conclusion": conclusion,
            "runner_id": 1000004245 if ran else 0, "steps": [{"name": "step"}] if ran else []}


def run(run_id=1, conclusion="failure", status="completed", attempt=1, path=None):
    found = {"id": run_id, "status": status, "conclusion": conclusion, "run_attempt": attempt,
            "html_url": "https://example.test/run/%s" % run_id, "head_sha": "abc"}
    if path is not None:
        found["path"] = path
    return found


class RunnerLossTest(unittest.TestCase):
    def test_only_the_runner_loss_annotation_counts(self):
        self.assertTrue(ci_runs.is_runner_loss(LOSS))
        self.assertFalse(ci_runs.is_runner_loss(TEST_FAILURE))
        self.assertFalse(ci_runs.is_runner_loss([]))
        self.assertFalse(ci_runs.is_runner_loss([{"message": None}, "not a dict"]))

    def test_every_red_job_must_be_a_loss_and_one_at_least(self):
        jobs = [job(1, "cancelled"), job(2, "success"), job(3, "skipped")]
        self.assertTrue(ci_runs.only_runner_loss(jobs, {1: LOSS}))
        mixed = jobs + [job(4, "failure")]
        self.assertFalse(ci_runs.only_runner_loss(mixed, {1: LOSS, 4: TEST_FAILURE}))
        self.assertFalse(ci_runs.only_runner_loss([job(1, "success")], {}))
        # A red job whose annotations could not be read is not a loss.
        self.assertFalse(ci_runs.only_runner_loss([job(1, "cancelled")], {}))

    def test_a_job_that_ran_is_never_a_loss_whatever_it_printed(self):
        # Any step can print an `::error::` line with the loss text.
        forged = [job(1, "failure", ran=True)]
        self.assertFalse(ci_runs.only_runner_loss(forged, {1: LOSS}))
        self.assertFalse(ci_runs.retry_decision(run(), forged, {1: LOSS})[0])

    def test_a_cancelled_sibling_is_tolerated_only_as_collateral_of_a_loss(self):
        sibling = job(2, "cancelled", ran=True)
        self.assertTrue(ci_runs.only_runner_loss([job(1, "cancelled"), sibling], {1: LOSS}, tolerate_collateral=True))
        self.assertTrue(ci_runs.only_runner_loss([job(1, "cancelled"), sibling], {1: LOSS, 2: []}, tolerate_collateral=True))
        self.assertFalse(ci_runs.only_runner_loss([job(1, "cancelled"), sibling], {1: LOSS, 2: TIMED_OUT}, tolerate_collateral=True))
        self.assertFalse(ci_runs.only_runner_loss([job(1, "cancelled"), job(2, "failure")], {1: LOSS}, tolerate_collateral=True))
        for conclusion in ("timed_out", "startup_failure"):
            self.assertFalse(ci_runs.only_runner_loss([job(1, "cancelled"), job(2, conclusion, ran=True)], {1: LOSS}, tolerate_collateral=True))

    def test_strict_by_default_every_red_job_must_be_a_confirmed_loss(self):
        sibling = job(2, "cancelled", ran=True)
        self.assertFalse(ci_runs.only_runner_loss([job(1, "cancelled"), sibling], {1: LOSS}))
        self.assertTrue(ci_runs.only_runner_loss([job(1, "cancelled"), job(2, "cancelled")], {1: LOSS, 2: LOSS}))

    def test_cancelled_jobs_without_a_confirmed_loss_are_not_collateral(self):
        siblings = [job(1, "cancelled", ran=True), job(2, "cancelled", ran=True)]
        self.assertFalse(ci_runs.only_runner_loss(siblings, {}, tolerate_collateral=True))
        self.assertFalse(ci_runs.only_runner_loss(siblings, {1: LOSS}, tolerate_collateral=True))


class RetryDecisionTest(unittest.TestCase):
    def test_retries_a_failed_run_whose_red_jobs_never_got_a_runner(self):
        retry, reason = ci_runs.retry_decision(run(attempt=2), [job(1, "cancelled"), job(2, "success")], {1: LOSS})
        self.assertTrue(retry)
        self.assertIn("attempt 2", reason)

    def test_leaves_a_real_failure_red(self):
        jobs = [job(1, "cancelled"), job(2, "failure")]
        self.assertFalse(ci_runs.retry_decision(run(), jobs, {1: LOSS, 2: TEST_FAILURE})[0])

    def test_retries_when_a_loss_cancelled_its_running_siblings(self):
        jobs = [job(1, "cancelled"), job(2, "cancelled", ran=True), job(3, "success")]
        self.assertTrue(ci_runs.retry_decision(run(), jobs, {1: LOSS}, tolerate_collateral=True)[0])
        self.assertFalse(ci_runs.retry_decision(run(), jobs, {1: LOSS}, tolerate_collateral=False)[0])
        self.assertFalse(ci_runs.retry_decision(run(), jobs, {1: LOSS, 2: TIMED_OUT}, tolerate_collateral=True)[0])

    def test_stops_at_the_last_attempt_and_on_runs_that_did_not_fail(self):
        jobs, notes = [job(1, "cancelled")], {1: LOSS}
        self.assertFalse(ci_runs.retry_decision(run(attempt=4), jobs, notes)[0])
        self.assertTrue(ci_runs.retry_decision(run(attempt=3), jobs, notes)[0])
        self.assertFalse(ci_runs.retry_decision(run(conclusion="cancelled"), jobs, notes)[0])
        self.assertFalse(ci_runs.retry_decision(run(conclusion="success"), jobs, notes)[0])
        self.assertFalse(ci_runs.retry_decision(run(), [job(1, "success")], {})[0])


class CiStateTest(unittest.TestCase):
    def test_states(self):
        self.assertEqual(ci_runs.ci_state([])[0], "missing")
        self.assertEqual(ci_runs.ci_state([run(conclusion=None, status="in_progress")])[0], "pending")
        self.assertEqual(ci_runs.ci_state([run(conclusion=None, status="queued")])[0], "pending")
        self.assertEqual(ci_runs.ci_state([run(conclusion="success")])[0], "green")
        # Any green run of the commit is enough: a later re-run that passed counts.
        self.assertEqual(ci_runs.ci_state([run(1, "failure"), run(2, "success")])[0], "green")

    def test_a_run_waiting_for_its_runner_loss_retry_is_still_pending(self):
        state, detail = ci_runs.ci_state([run(7, "failure", attempt=2)], {7: True})
        self.assertEqual(state, "pending")
        self.assertIn("retry", detail)
        # Its last attempt gets no retry, so the failure is final.
        self.assertEqual(ci_runs.ci_state([run(7, "failure", attempt=4)], {7: True})[0], "red")
        # A real failure is final at once.
        self.assertEqual(ci_runs.ci_state([run(7, "failure", attempt=1)], {7: False})[0], "red")

    def test_a_cancelled_run_says_how_to_recover(self):
        state, detail = ci_runs.ci_state([run(9, "cancelled")])
        self.assertEqual(state, "red")
        self.assertIn("Re-run it", detail)
        self.assertIn("https://example.test/run/9", detail)


class GhJsonTest(unittest.TestCase):
    def call(self, stdout):
        done = mock.Mock(stdout=stdout)
        with mock.patch.object(ci_runs.subprocess, "run", return_value=done) as called:
            result = ci_runs.gh_json("repos/x/y")
        self.assertEqual(called.call_args[0][0][:3], ["gh", "api", "--paginate"])
        return result

    def test_merges_the_pages_of_a_paginated_answer(self):
        self.assertEqual(self.call('{"total": 2, "jobs": [1]}\n{"total": 2, "jobs": [2]}')["jobs"], [1, 2])
        self.assertEqual(self.call('[{"a": 1}][{"a": 2}]'), [{"a": 1}, {"a": 2}])
        self.assertEqual(self.call('{"id": 5}'), {"id": 5})
        self.assertIsNone(self.call(""))


def status(state, at, status_id=1, context="macos-gate"):
    return {"id": status_id, "state": state, "context": context, "created_at": at}


class RequireStatusTest(unittest.TestCase):
    def decide(self, *statuses):
        return ci_runs.required_status(list(statuses), "macos-gate")

    def test_only_a_success_of_the_context_passes(self):
        self.assertTrue(self.decide(status("success", "2026-01-01T00:00:00Z"))[0])
        for state in ("failure", "pending", "error"):
            with self.subTest(state=state):
                ok, detail = self.decide(status(state, "2026-01-01T00:00:00Z"))
                self.assertFalse(ok)
                self.assertIn(state, detail)

    def test_a_missing_status_fails(self):
        for statuses in ([], None, [status("success", "2026-01-01T00:00:00Z", context="macos-gate-2")]):
            with self.subTest(statuses=statuses):
                ok, detail = ci_runs.required_status(statuses, "macos-gate")
                self.assertFalse(ok)
                self.assertIn("no `macos-gate` status", detail)

    def test_the_latest_of_the_context_decides_whatever_the_order(self):
        old_ok = status("success", "2026-01-01T00:00:00Z", 1)
        new_bad = status("failure", "2026-01-02T00:00:00Z", 2)
        other = status("success", "2026-01-03T00:00:00Z", 3, context="other")
        for order in itertools.permutations([old_ok, new_bad, other]):
            self.assertFalse(self.decide(*order)[0])
        # Within the same second, the higher id is the newer post.
        first, second = status("failure", "2026-01-01T00:00:00Z", 1), status("success", "2026-01-01T00:00:00Z", 2)
        self.assertTrue(self.decide(second, first)[0])
        self.assertTrue(self.decide(first, second)[0])

    def test_the_command_reads_every_page(self):
        pages = json.dumps([status("failure", "2026-01-01T00:00:00Z", 1)]) + "\n" \
            + json.dumps([status("success", "2026-01-02T00:00:00Z", 2)])
        with mock.patch.object(ci_runs.subprocess, "run", return_value=mock.Mock(stdout=pages)) as called, \
                mock.patch("builtins.print"):
            code = ci_runs.main(["require-status", "--repo", "o/r", "--sha", "abc", "--context", "macos-gate"])
        self.assertEqual(code, 0)
        self.assertEqual(called.call_args[0][0], ["gh", "api", "--paginate", "repos/o/r/commits/abc/statuses?per_page=100"])

    def test_the_command_fails_with_an_error_line(self):
        with mock.patch.object(ci_runs, "gh_json", return_value=[]), mock.patch("builtins.print") as printed:
            code = ci_runs.main(["require-status", "--repo", "o/r", "--sha", "abc", "--context", "macos-gate"])
        self.assertEqual(code, 1)
        self.assertTrue(printed.call_args[0][0].startswith("::error::"))


class CiRunsOfTest(unittest.TestCase):
    def test_only_push_runs_of_main_in_this_repository_count(self):
        mine = dict(run(1, "success"), event="push", head_branch="main", head_repository={"full_name": "o/r"})
        others = [dict(mine, id=2, event="pull_request"), dict(mine, id=3, head_branch="feature"),
                  dict(mine, id=4, head_repository={"full_name": "fork/r"}), dict(mine, id=5, head_sha="other")]
        with mock.patch.object(ci_runs, "gh_json", return_value={"workflow_runs": [mine] + others}):
            self.assertEqual([r["id"] for r in ci_runs.ci_runs_of("o/r", "ci.yml", "abc", "main")], [1])


class WaitGreenTest(unittest.TestCase):
    def wait(self, answers, losses=None, **options):
        args = mock.Mock(repo="o/r", sha="abc123", workflow="ci.yml", branch="main", timeout_minutes=90,
                         missing_minutes=5, interval=0, max_attempts=4, retry_grace_minutes=10)
        for key, value in options.items():
            setattr(args, key, value)
        clock = itertools.count(0, 30)
        with mock.patch.object(ci_runs, "ci_runs_of", side_effect=answers), \
                mock.patch.object(ci_runs, "attempt_jobs", return_value=[job(1, "cancelled")]), \
                mock.patch.object(ci_runs, "job_annotations", return_value={1: LOSS if losses else TEST_FAILURE}), \
                mock.patch.object(ci_runs.time, "monotonic", side_effect=lambda: next(clock)), \
                mock.patch.object(ci_runs.time, "sleep"), \
                mock.patch("builtins.print"):
            return ci_runs.cmd_wait_green(args)

    def test_waits_through_a_late_start_and_a_runner_loss_then_passes(self):
        answers = [[], [run(conclusion=None, status="queued")], [run(conclusion="failure", attempt=1)],
                   [run(conclusion="success", attempt=2)]]
        self.assertEqual(self.wait(answers, losses=True), 0)

    def test_fails_when_the_runner_loss_retry_never_starts(self):
        # The clock moves 30 s per call; the same lost attempt stays put well past the grace.
        stuck = itertools.repeat([run(conclusion="failure", attempt=1)])
        with mock.patch("builtins.print") as printed:
            self.assertEqual(self.wait(stuck, losses=True, retry_grace_minutes=2), 1)

    def test_fails_on_a_real_failure(self):
        self.assertEqual(self.wait([[run(conclusion="failure")]], losses=False), 1)

    def test_fails_when_main_never_ran_ci_for_the_commit(self):
        self.assertEqual(self.wait(itertools.repeat([]), missing_minutes=1), 1)

    def test_fails_at_the_deadline(self):
        pending = itertools.repeat([run(conclusion=None, status="in_progress")])
        self.assertEqual(self.wait(pending, timeout_minutes=2), 1)


class RetryCommandTest(unittest.TestCase):
    def retry(self, current_attempt, jobs, notes, path=None):
        args = mock.Mock(repo="o/r", run_id="42", attempt="2", max_attempts=4)
        with mock.patch.object(ci_runs, "gh_json", return_value=run(42, "failure", attempt=current_attempt, path=path)), \
                mock.patch.object(ci_runs, "attempt_jobs", return_value=jobs), \
                mock.patch.object(ci_runs, "job_annotations", return_value=notes), \
                mock.patch.object(ci_runs.subprocess, "run") as called, \
                mock.patch("builtins.print"):
            self.assertEqual(ci_runs.cmd_retry_runner_loss(args), 0)
        return called

    def test_re_runs_only_the_failed_jobs_of_this_repository_s_run(self):
        called = self.retry(2, [job(1, "cancelled")], {1: LOSS})
        self.assertEqual(called.call_args[0][0], ["gh", "run", "rerun", "42", "--failed", "--repo", "o/r"])

    def test_tolerates_cancelled_siblings_only_for_the_ci_workflow(self):
        jobs = [job(1, "cancelled"), job(2, "cancelled", ran=True)]
        self.assertTrue(self.retry(2, jobs, {1: LOSS}, path=".github/workflows/ci.yml").called)
        self.assertTrue(self.retry(2, jobs, {1: LOSS}, path=".github/workflows/ci.yml@refs/heads/main").called)
        self.assertFalse(self.retry(2, jobs, {1: LOSS}, path=".github/workflows/release.yml").called)
        self.assertFalse(self.retry(2, jobs, {1: LOSS}).called)

    def test_does_nothing_for_a_real_failure_or_a_superseded_attempt(self):
        self.assertFalse(self.retry(2, [job(1, "failure")], {1: TEST_FAILURE}).called)
        self.assertFalse(self.retry(3, [job(1, "cancelled")], {1: LOSS}).called)


def _jobs(text):
    """``{job_id: block}`` for the top-level jobs of a workflow file read as text."""
    body = text[text.index("\njobs:\n") + len("\njobs:\n"):]
    starts = [(m.group(1), m.start()) for m in re.finditer(r"^  ([A-Za-z0-9_-]+):\s*$", body, re.M)]
    return {name: body[start:(starts[i + 1][1] if i + 1 < len(starts) else len(body))]
            for i, (name, start) in enumerate(starts)}


def _needs(block):
    """The jobs named on the ``needs:`` line, as ``needs: a`` or ``needs: [a, b]``; a job with no
    ``needs:`` line needs nothing. The block-list form is refused, not guessed at."""
    line = re.search(r"^    needs:[ \t]*(.*)$", block, re.M)
    if not line:
        return set()
    value = line.group(1).strip()
    if value.startswith("["):
        value = value[1:-1] if value.endswith("]") else ""
    names = {part.strip() for part in value.split(",") if part.strip()}
    if not names:
        raise AssertionError("needs: must be an inline list (needs: [a, b]) or a single job on the same line")
    return names


def _workflow_name(text):
    return re.search(r"^name:\s*(.+)$", text, re.M).group(1).strip()


class WorkflowContractTest(unittest.TestCase):
    def setUp(self):
        self.ci = (WORKFLOWS / "ci.yml").read_text(encoding="utf-8")
        self.release = (WORKFLOWS / "release.yml").read_text(encoding="utf-8")
        self.retry = (WORKFLOWS / "ci-retry.yml").read_text(encoding="utf-8")
        self.tag_name = _jobs(self.release)["tag-name"]

    def test_a_tag_does_not_run_ci_and_main_runs_are_never_cancelled(self):
        trigger = self.ci[self.ci.index("\non:\n"):self.ci.index("\nconcurrency:")]
        self.assertNotRegex(trigger, r"(?m)^\s+tags:", "a tag push must not start CI")
        self.assertIn("cancel-in-progress: ${{ github.event_name == 'pull_request' }}", self.ci)
        # A push to main is grouped by its own commit, so a newer merge never supersedes it.
        self.assertIn("group: ${{ github.workflow }}-${{ github.event.pull_request.number || github.sha }}", self.ci)
        self.assertNotIn("tag-name", _jobs(self.ci))

    def test_a_release_tag_gets_its_name_checked_before_anything_builds(self):
        self.assertFalse((WORKFLOWS / "tag-name.yml").exists(), "the check lives in release.yml now")
        self.assertIn('tags: ["v*.*.*", "app-v*.*.*"]', self.release)
        self.assertEqual({"tag-name"}, _needs(_jobs(self.release)["ci-passed"]))
        self.assertIn("contents: read", self.tag_name)
        self.assertNotIn("contents: write", self.tag_name)
        pattern = re.search(r"grep -Eq '([^']+)'", self.tag_name).group(1)
        for good in ("v2.51.1", "app-v0.2.0"):
            self.assertRegex(good, pattern)
        for bad in ("v.1.4.0", "2.51.1", "v2.51", "app-v0.2"):
            self.assertNotRegex(bad, pattern)

    def test_every_release_job_waits_for_ci_on_main(self):
        jobs = _jobs(self.release)
        gate = jobs["ci-passed"]
        self.assertIn("ci_runs.py wait-green", gate)
        self.assertIn('--sha "$GITHUB_SHA"', gate)
        self.assertIn("--branch main", gate)
        self.assertIn("--workflow ci.yml", gate)
        self.assertIn("actions: read", gate)

        def waits(name, seen=()):
            needs = _needs(jobs[name])
            return "ci-passed" in needs or any(waits(other, seen + (name,)) for other in needs if other not in seen)

        for name in jobs:
            if name not in ("ci-passed", "tag-name"):
                with self.subTest(job=name):
                    self.assertTrue(waits(name), "%s can start before CI is known to be green" % name)

    def test_matrix_jobs_wait_for_every_cheap_gate_and_fail_fast(self):
        """A cheap failure must not start the expensive matrix runners (ADR-0079)."""
        jobs = _jobs(self.ci)
        gates = {name for name, block in jobs.items() if not _needs(block)}
        self.assertTrue(gates, "ci.yml needs at least one job without needs: to act as a gate")
        for name in gates:
            self.assertRegex(jobs[name], r"(?m)^    runs-on:\s*ubuntu-", "gate %s must run on an ubuntu runner" % name)
            self.assertNotRegex(jobs[name], r"(?m)^    if:",
                                "gate %s must not be conditional: a skipped gate skips every matrix and the run stays green" % name)
        for name, block in jobs.items():
            is_matrix = re.search(r"^    strategy:", block, re.M) and re.search(r"^      matrix:", block, re.M)
            with self.subTest(job=name):
                if is_matrix:
                    self.assertNotIn(name, gates, "%s is a matrix job and must not be a gate" % name)
                    self.assertRegex(block, r"(?m)^      fail-fast:\s*true\s*$", "%s must set fail-fast: true" % name)
                if name not in gates:
                    self.assertLessEqual(gates, _needs(block), "%s must need every gate job" % name)

    def test_python_and_the_app_jobs_wait_for_the_gates_only(self):
        """No app job is in the Python chain: `python`, `app-linux`, `app-cross` and
        `provider-contracts` each need exactly the cheap gates (ADR-0133, ADR-0134)."""
        jobs = _jobs(self.ci)
        gates = {name for name, block in jobs.items() if not _needs(block)}
        self.assertNotIn("app-linux", _needs(jobs["python"]), "python must not wait for app-linux")
        self.assertNotIn("app-cross", _needs(jobs["python"]), "python must not wait for the cross-OS app legs")
        for name in ("python", "app-linux", "app-cross", "provider-contracts"):
            with self.subTest(job=name):
                self.assertEqual(_needs(jobs[name]), gates, "%s must need exactly the gates" % name)
        self.assertEqual(_needs(jobs["python-gate"]), gates | {"python"})
        self.assertNotIn("app", jobs, "the app job was split into app-linux and app-cross")
        for name, block in jobs.items():
            for app in ("app-linux", "app-cross"):
                self.assertNotIn(app, _needs(block), "%s must not wait for %s" % (name, app))

    def test_the_app_legs_split_the_checks_by_operating_system(self):
        jobs = _jobs(self.ci)
        self.assertRegex(jobs["app-linux"], r"runs-on:\s*ubuntu-latest")
        self.assertIn("APP_CHECKS: full", jobs["app-linux"])
        self.assertNotIn("strategy:", jobs["app-linux"])
        self.assertIn("APP_CHECKS: tests-only", jobs["app-cross"])
        oses = re.search(r"os:\s*\[([^\]]+)\]", jobs["app-cross"]).group(1)
        self.assertEqual({o.strip() for o in oses.split(",")}, {"windows-latest"})

    def test_the_retry_reacts_to_ci_and_release_and_only_for_this_repository(self):
        listed = re.search(r"workflows:\s*\[([^\]]+)\]", self.retry).group(1)
        self.assertEqual({name.strip() for name in listed.split(",")},
                         {_workflow_name(self.ci), _workflow_name(self.release)})
        self.assertIn("github.event.workflow_run.conclusion == 'failure'", self.retry)
        self.assertIn("github.event.workflow_run.head_repository.full_name == github.repository", self.retry)
        self.assertIn("actions: write", self.retry)
        self.assertIn("ref: ${{ github.event.repository.default_branch }}", self.retry)
        self.assertIn("ci_runs.py retry-runner-loss", self.retry)

    def test_no_workflow_uses_a_macos_runner(self):
        label = re.compile(r"\bmacos-(?:latest|\d)", re.I)
        found = set()
        for path in sorted(WORKFLOWS.glob("*.y*ml")):
            text = re.sub(r"(?m)^\s*#.*$", "", path.read_text(encoding="utf-8"))
            jobs = _jobs(text)
            found |= {(path.name, name) for name, block in jobs.items() if label.search(block)}
            self.assertEqual(len(label.findall(text)), sum(len(label.findall(b)) for b in jobs.values()),
                             "%s names a macOS runner outside its jobs" % path.name)
        self.assertEqual(found, set())

    def test_the_app_release_takes_the_mac_files_from_the_draft_and_holds_no_apple_secret(self):
        jobs = _jobs(self.release)
        self.assertNotIn("app-build-mac", jobs)
        self.assertEqual(_needs(jobs["app-publish"]), {"app-prepare", "app-collect-mac", "app-build-win"})
        self.assertEqual(_needs(jobs["app-collect-mac"]), {"app-prepare"})
        code = re.sub(r"(?m)^\s*#.*$", "", self.release)
        self.assertNotRegex(code, r"(?:secrets|vars)\.(?:MAC_|APPLE_|CSC_)")
        self.assertNotIn("secrets: inherit", code)
        self.assertNotRegex(code, r"(?m)^\s+(?:MAC_CSC|APPLE_|CSC_)\w*:")

    def test_only_the_download_step_of_the_mac_job_receives_the_token(self):
        block = _jobs(self.release)["app-collect-mac"]
        header, *steps = re.split(r"(?m)^      - ", block)
        self.assertNotIn("github.token", header)
        holders = [step for step in steps if re.search(r"github\.token|secrets\.|GH_TOKEN", step)]
        self.assertEqual(len(holders), 1)
        self.assertTrue(holders[0].startswith("name: Download the Mac files"))
        for write in ("release create", "release upload", "release edit", "release delete", "--method", " -X "):
            self.assertNotIn(write, holders[0])
        self.assertIn("persist-credentials: false", block)
        order = [block.index(part) for part in
                 ("release download", "mac_release.py verify", "notarised=true", "actions/upload-artifact@")]
        self.assertEqual(order, sorted(order))

    def test_the_update_key_is_checked_before_anything_is_stamped_or_built(self):
        block = _jobs(self.release)["app-build-win"]
        check = block.index("check-cli-update-key.cjs packaging/cli-update-public-key.pem")
        for later in ("stamp-code-signed.cjs", "stamp-cli-update-key.cjs", "npm ci", "npm run build",
                      "electron-builder --win"):
            self.assertLess(check, block.index(later), later)
        step = block[block.rindex("      - ", 0, check):check]
        self.assertNotRegex(step, r"(?m)^\s+(?:if|continue-on-error):")

    def test_app_publish_checks_the_assets_around_the_upload(self):
        block = _jobs(self.release)["app-publish"]
        order = [block.index(part) for part in (
            'mac_release check-assets --tag "$TAG" "${names[@]}"',
            'gh release upload "$TAG"',
            'gh release delete-asset "$TAG" mac-build.json',
            'mac_release check-assets --tag "$TAG" --dir . "${names[@]:2}"',
            "--draft=false 2>&1")]
        self.assertEqual(order, sorted(order))

    def test_every_action_of_the_release_is_pinned_by_commit(self):
        used = re.findall(r"(?m)^\s*(?:- )?uses:\s*(\S+)", self.release)
        self.assertTrue(used)
        for action in used:
            if not action.startswith("./"):
                self.assertRegex(action, r"@[0-9a-f]{40}$")

    def test_a_release_requires_the_macos_gate_status_before_waiting_for_ci(self):
        gate = _jobs(self.release)["ci-passed"]
        self.assertIn("statuses: read", gate)
        self.assertRegex(gate, r"ci_runs\.py require-status \\\n\s+--repo \"\$GITHUB_REPOSITORY\" "
                               r"--sha \"\$GITHUB_SHA\" --context macos-gate\n")
        self.assertLess(gate.index("ci_runs.py require-status"), gate.index("ci_runs.py wait-green"))
        self.assertNotIn("continue-on-error", gate)
        self.assertNotRegex(gate, r"(?m)^\s+(?:- )?if:")
        hook = (REPO_ROOT / "helpers" / "git-hooks" / "pre-push").read_text(encoding="utf-8")
        self.assertIn("-f context=macos-gate ", hook, "the hook posts the context the release reads")

    def test_provider_contracts_cover_every_provider(self):
        jobs = _jobs(self.ci)
        python = jobs["python"]
        self.assertEqual(re.search(r"os:\s*\[([^\]]+)\]", python).group(1).strip(), "windows-latest")
        runners = re.findall(r"(?m)^\s*(?:-\s*)?(?:os|runs-on):\s*(.+)$", python)
        self.assertEqual({v for v in runners if "ubuntu" in v}, {"ubuntu-24.04"},
                         "the only Linux leg is the floor, on the pinned image")
        self.assertIn("shard: [1, 2, 3]", python)
        floor = re.findall(r"- os:\s*([\w.-]+)\n\s+python:\s*\"3\.9\"\n\s+shard:\s*(\d)", python)
        self.assertEqual(sorted(floor), [("ubuntu-24.04", n) for n in ("1", "2", "3")], "the 3.9 floor runs on Linux")
        # Linux runs every provider in one unconditional job; the local Mac gate runs the same list.
        contracts = jobs["provider-contracts"]
        self.assertRegex(contracts, r"(?m)^    runs-on: ubuntu-latest$")
        self.assertNotIn("strategy:", contracts)
        self.assertNotIn("continue-on-error", contracts)
        self.assertNotRegex(contracts, r"(?m)^\s+(?:- )?if:")
        self.assertIn("provider/run-contracts.sh", contracts)
        mac_gate = (REPO_ROOT / "helpers" / "mac-gate.sh").read_text(encoding="utf-8")
        for listed in (re.search(r"PROVIDERS:\s*(.+)", contracts).group(1),
                       re.search(r'PROVIDERS="([^"]+)"', mac_gate).group(1)):
            self.assertEqual(sorted(listed.split()), sorted(providers.ALL_PROVIDERS))
        # A provider that fails must turn the job red: no empty list, every step chained, the
        # failure recorded and the script ending in exit 1.
        script = (REPO_ROOT / ".github" / "scripts" / "ci" / "provider" / "run-contracts.sh").read_text(encoding="utf-8")
        self.assertIn('[ -n "${PROVIDERS:-}" ] ||', script)
        self.assertIn('if bash "$STEPS/10-render.sh"', script)
        self.assertEqual(script.count('&& bash "$STEPS/'), 4, "the five steps are one && chain")
        self.assertIn('failed="${failed} ${provider}"', script)
        self.assertRegex(script, r'if \[ -n "\$failed" \]; then\n.*\n\s+exit 1')
        for name in re.findall(r'\$STEPS/([\w.-]+\.sh)', script):
            with self.subTest(script=name):
                self.assertTrue((REPO_ROOT / ".github" / "scripts" / "ci" / "provider" / name).is_file())

    def test_the_script_answers_help_without_the_network(self):
        with mock.patch("sys.stdout"), self.assertRaises(SystemExit) as stop:
            ci_runs.main(["--help"])
        self.assertEqual(stop.exception.code, 0)


if __name__ == "__main__":
    unittest.main()
