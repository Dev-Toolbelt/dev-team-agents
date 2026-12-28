#!/usr/bin/env python3
"""What the release and the retry workflows ask of a GitHub Actions run.

Two subcommands turn on the same question: did a run fail on its own, or because GitHub never
gave its jobs a machine? A third reads the status a release needs beside CI.

``wait-green``
    Run by ``release.yml`` before anything is built. Waits until the CI run of ``main`` for the
    tagged commit ends, then passes only when it ended green. A release used to run beside the
    tag's own CI and publish whatever that CI said; the tag no longer runs CI at all, because the
    same commit was already tested on ``main``. A run that is waiting for a retry of jobs that
    never got a runner counts as still running, so the release does not fail between the loss and
    its retry.

``retry-runner-loss``
    Run by ``ci-retry.yml`` when a CI or Release run ends in failure. Re-runs the failed jobs, and
    only those, when at least one failed because no hosted runner picked it up and every other
    red job was merely cancelled alongside it (fail-fast), up to ``--max-attempts``. A failure
    or timeout of anything else is left as it is: a failing test is never retried.

``require-status``
    Run by ``release.yml`` before ``wait-green``. Passes only when the latest commit status of one
    context on the tagged commit is ``success``. ``macos-gate`` is how the maintainer states that
    the macOS checks, which CI does not run (ADR-0134), passed. A statement, not proof.

The decisions are pure functions over the JSON the GitHub API returns, so they are tested without
the network (``tests/test_ci_runs.py``). The ``gh`` calls are thin and stay here. Standard library
only: the workflows run this on a bare runner.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time

#: The annotation GitHub writes on a job no hosted runner picked up within its wait. Matched as a
#: substring: it is the one infrastructure loss seen on this repository, and a message that is not
#: this one is never taken for it, so a crashed test is never retried.
RUNNER_LOSS = "was not acquired by Runner"

#: The annotation GitHub writes on a job it stopped for running too long. Such a job is hung, not
#: collateral of a loss, so it is never retried.
TIMED_OUT = "exceeded the maximum execution time"

#: Job conclusions that make a run red. ``cancelled`` is here because a job never acquired is
#: reported as cancelled; whether it was a loss is the annotations' call, and a running job that
#: fail-fast cancelled is tolerated only beside a confirmed loss.
FAILED_JOB = frozenset({"failure", "cancelled", "timed_out", "startup_failure"})

#: The ``path`` the API reports for a CI run. Only its fail-fast matrices leave cancelled siblings
#: behind a runner loss; Release has no matrix and publishes, so it is retried strictly.
CI_WORKFLOW_PATH = ".github/workflows/ci.yml"

#: The retry workflow's ceiling, and therefore how long a release waits on a loss: attempt 4 is
#: the last one a retry is asked for.
DEFAULT_MAX_ATTEMPTS = 4


# ── decisions ────────────────────────────────────────────────────────────────


def failed_jobs(jobs):
    """The jobs of one run attempt that ended red."""
    return [job for job in jobs if isinstance(job, dict) and job.get("conclusion") in FAILED_JOB]


def is_runner_loss(annotations):
    """Whether a job's annotations say no hosted runner ever picked it up."""
    return any(isinstance(note, dict) and RUNNER_LOSS in (note.get("message") or "") for note in annotations or [])


def never_started(job):
    """Whether no runner ever ran the job: no runner assigned and no step. Any step can print an
    annotation with the loss text, so the annotation alone is not trusted to say the job never ran."""
    return not job.get("runner_id") and not job.get("steps")


def only_runner_loss(jobs, annotations_by_job, tolerate_collateral=False):
    """Whether an attempt is red only because a job never got a runner.

    At least one red job must be a confirmed loss: it never started and carries the loss
    annotation. By default every other red job must be a confirmed loss too. With
    ``tolerate_collateral`` (CI's fail-fast matrices only) a red job may instead be ``cancelled``
    without a timeout annotation, because a loss can make fail-fast cancel the legs that were
    still running. A ``failure``, ``timed_out`` or ``startup_failure`` job, or a cancelled job
    carrying the timeout annotation, is never tolerated.
    """
    red = failed_jobs(jobs)
    lost = [job for job in red if never_started(job) and is_runner_loss(annotations_by_job.get(job.get("id"), []))]
    lost_ids = {job.get("id") for job in lost}
    return bool(lost) and all(
        job.get("id") in lost_ids or (tolerate_collateral and _is_collateral(job, annotations_by_job))
        for job in red)


def _is_collateral(job, annotations_by_job):
    """Whether a red job that is not a loss was only cancelled alongside one."""
    notes = annotations_by_job.get(job.get("id"), [])
    return job.get("conclusion") == "cancelled" and not any(
        isinstance(note, dict) and TIMED_OUT in (note.get("message") or "") for note in notes or [])


def retry_decision(run, jobs, annotations_by_job, max_attempts=DEFAULT_MAX_ATTEMPTS, tolerate_collateral=False):
    """``(retry, reason)`` for one completed run attempt."""
    if run.get("conclusion") != "failure":
        return False, "the run ended %s, not in failure" % run.get("conclusion")
    attempt = int(run.get("run_attempt") or 1)
    if attempt >= max_attempts:
        return False, "attempt %d is the last one (max %d)" % (attempt, max_attempts)
    if not failed_jobs(jobs):
        return False, "no job of attempt %d ended red" % attempt
    if not only_runner_loss(jobs, annotations_by_job, tolerate_collateral):
        return False, "a job failed for a reason other than a missing runner"
    return True, "attempt %d lost a runner and nothing else failed" % attempt


def ci_state(runs, losses_pending=None, max_attempts=DEFAULT_MAX_ATTEMPTS):
    """``(state, detail)`` of the CI of one commit on ``main``: ``green``, ``red``, ``pending`` or ``missing``.

    ``runs`` are the workflow runs the API lists for that commit. ``losses_pending`` maps a red
    run's id to whether it is red only for a runner loss: such a run is waiting for its retry,
    so it is still ``pending`` until its last attempt.
    """
    losses_pending = losses_pending or {}
    if not runs:
        return "missing", "no CI run of main exists for this commit"
    if any(run.get("conclusion") == "success" for run in runs):
        return "green", "CI passed on main for this commit"
    live = [run for run in runs if run.get("status") != "completed"]
    if live:
        return "pending", "CI is %s" % live[0].get("status")
    for run in runs:
        attempt = int(run.get("run_attempt") or 1)
        if run.get("conclusion") == "failure" and losses_pending.get(run.get("id")) and attempt < max_attempts:
            return "pending", "attempt %d lost its runners; a retry is due" % attempt
    run = runs[0]
    if run.get("conclusion") == "cancelled":
        return "red", ("CI for this commit was cancelled (%s). Re-run it, then re-run this release."
                       % (run.get("html_url") or "run %s" % run.get("id")))
    return "red", "CI ended %s for this commit (%s)" % (run.get("conclusion"), run.get("html_url") or run.get("id"))


def required_status(statuses, context):
    """``(ok, detail)`` for one context among the commit statuses the API lists for a commit.

    Every post adds a status, so only the newest of the context counts. It is picked by time and
    id rather than by its position across pages.
    """
    found = [item for item in statuses or [] if isinstance(item, dict) and item.get("context") == context]
    if not found:
        return False, "no `%s` status on this commit" % context
    latest = max(found, key=lambda item: (item.get("created_at") or "", item.get("id") or 0))
    if latest.get("state") != "success":
        return False, "the latest `%s` status on this commit is %s" % (context, latest.get("state"))
    return True, "the latest `%s` status on this commit is success" % context


# ── GitHub ───────────────────────────────────────────────────────────────────


def gh_json(path):
    """``gh api <path>`` as JSON; every page of a paginated list, merged."""
    out = subprocess.run(["gh", "api", "--paginate", path], check=True, capture_output=True, text=True).stdout
    decoder, items, index, merged = json.JSONDecoder(), [], 0, None
    while index < len(out):
        while index < len(out) and out[index].isspace():
            index += 1
        if index >= len(out):
            break
        page, index = decoder.raw_decode(out, index)
        items.append(page)
    for page in items:
        if isinstance(page, list):
            merged = (merged or []) + page
        elif isinstance(page, dict):
            if merged is None:
                merged = page
            else:
                for key, value in page.items():
                    if isinstance(value, list) and isinstance(merged.get(key), list):
                        merged[key] = merged[key] + value
    return merged


def attempt_jobs(repo, run_id, attempt):
    return (gh_json("repos/%s/actions/runs/%s/attempts/%s/jobs?per_page=100" % (repo, run_id, attempt)) or {}).get("jobs", [])


def job_annotations(repo, jobs):
    return {job["id"]: gh_json("repos/%s/check-runs/%s/annotations" % (repo, job["id"])) or []
            for job in failed_jobs(jobs)}


def ci_runs_of(repo, workflow, sha, branch):
    data = gh_json("repos/%s/actions/workflows/%s/runs?head_sha=%s&branch=%s&event=push&per_page=100"
                   % (repo, workflow, sha, branch)) or {}
    # The query filters by branch and event already; checked again here, so a run of a fork or of
    # another event can never stand for the CI of main, whatever the API returns.
    return [run for run in data.get("workflow_runs", [])
            if run.get("head_sha") == sha and run.get("event") == "push" and run.get("head_branch") == branch
            and (run.get("head_repository") or {}).get("full_name") == repo]


# ── commands ─────────────────────────────────────────────────────────────────


def cmd_wait_green(args):
    deadline = time.monotonic() + args.timeout_minutes * 60
    missing_since = time.monotonic()
    # When each (run, attempt) was first seen waiting for its runner-loss retry. A retry that
    # has not started within the grace (ci-retry.yml failed, is not on the default branch yet,
    # or a re-run did not fire it again) is reported now, not after the whole timeout.
    loss_seen = {}
    while True:
        runs = ci_runs_of(args.repo, args.workflow, args.sha, args.branch)
        losses, stalled = {}, []
        for run in runs:
            if run.get("status") == "completed" and run.get("conclusion") == "failure":
                attempt = run.get("run_attempt") or 1
                jobs = attempt_jobs(args.repo, run["id"], attempt)
                lost = only_runner_loss(jobs, job_annotations(args.repo, jobs), tolerate_collateral=True)
                if lost:
                    since = loss_seen.setdefault((run["id"], attempt), time.monotonic())
                    if time.monotonic() - since > args.retry_grace_minutes * 60:
                        lost = False
                        stalled.append(run)
                losses[run["id"]] = lost
        state, detail = ci_state(runs, losses, args.max_attempts)
        if state == "red" and stalled:
            detail = ("the jobs of %s never got a runner and no retry started within %d minutes. "
                      "Re-run its failed jobs, then re-run this release."
                      % (stalled[0].get("html_url") or "run %s" % stalled[0].get("id"), args.retry_grace_minutes))
        print("[%s] %s" % (state, detail), flush=True)
        if state == "green":
            return 0
        if state == "red":
            print("::error::%s" % detail)
            return 1
        if state == "missing":
            if time.monotonic() - missing_since > args.missing_minutes * 60:
                print("::error::No CI run of %s exists for %s. Tag a commit of %s, whose push ran CI."
                      % (args.branch, args.sha[:12], args.branch))
                return 1
        else:
            missing_since = time.monotonic()
        if time.monotonic() > deadline:
            print("::error::CI did not finish within %d minutes; re-run this release when it has." % args.timeout_minutes)
            return 1
        time.sleep(args.interval)


def cmd_require_status(args):
    statuses = gh_json("repos/%s/commits/%s/statuses?per_page=100" % (args.repo, args.sha))
    ok, detail = required_status(statuses, args.context)
    if ok:
        print(detail)
        return 0
    print("::error::%s (%s). Push the tag through the pre-push hook (helpers/mac-gate.sh install), "
          "which records the status. A tag already on the remote has to be deleted there and pushed again."
          % (detail, args.sha[:12]))
    return 1


def cmd_retry_runner_loss(args):
    run = gh_json("repos/%s/actions/runs/%s" % (args.repo, args.run_id)) or {}
    if int(run.get("run_attempt") or 1) != int(args.attempt):
        print("A newer attempt of run %s exists; nothing to do." % args.run_id)
        return 0
    jobs = attempt_jobs(args.repo, args.run_id, args.attempt)
    # Only CI's fail-fast matrices produce cancelled collateral; any other workflow, or a run
    # whose path is unknown, keeps the strict rule so a maintainer's cancel is never retried.
    is_ci = str(run.get("path") or "").split("@")[0] == CI_WORKFLOW_PATH
    retry, reason = retry_decision(run, jobs, job_annotations(args.repo, jobs), args.max_attempts,
                                   tolerate_collateral=is_ci)
    print(reason)
    if retry:
        subprocess.run(["gh", "run", "rerun", str(args.run_id), "--failed", "--repo", args.repo], check=True)
        print("Re-ran the failed jobs of run %s." % args.run_id)
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)

    wait = sub.add_parser("wait-green", help="wait for the CI of main on one commit and pass only if it is green")
    wait.add_argument("--repo", required=True)
    wait.add_argument("--sha", required=True)
    wait.add_argument("--workflow", default="ci.yml")
    wait.add_argument("--branch", default="main")
    wait.add_argument("--timeout-minutes", type=int, default=90)
    wait.add_argument("--missing-minutes", type=int, default=5)
    wait.add_argument("--interval", type=int, default=60)
    wait.add_argument("--max-attempts", type=int, default=DEFAULT_MAX_ATTEMPTS)
    wait.add_argument("--retry-grace-minutes", type=int, default=10)
    wait.set_defaults(func=cmd_wait_green)

    status = sub.add_parser("require-status", help="pass only if a commit's latest status of a context is success")
    status.add_argument("--repo", required=True)
    status.add_argument("--sha", required=True)
    status.add_argument("--context", required=True)
    status.set_defaults(func=cmd_require_status)

    retry = sub.add_parser("retry-runner-loss", help="re-run a run's failed jobs when none of them got a runner")
    retry.add_argument("--repo", required=True)
    retry.add_argument("--run-id", required=True)
    retry.add_argument("--attempt", required=True)
    retry.add_argument("--max-attempts", type=int, default=DEFAULT_MAX_ATTEMPTS)
    retry.set_defaults(func=cmd_retry_runner_loss)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
