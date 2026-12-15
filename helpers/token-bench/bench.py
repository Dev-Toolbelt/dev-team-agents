#!/usr/bin/env python3
"""Token-cost benchmark for devteam subagents (dev-only; helpers/ is stripped from the package).

Plan: docs/development/plan-agent-token-cost.md, steps 1, 3 and 15.

  bench.py list
  bench.py run --arm base=9525f21 --dry-run          # prints tasks and cost, launches nothing
  bench.py run --arm base=9525f21                    # step 3: 8 tasks x 2 runs
  bench.py run --arm abd=<rev>                       # step 15, against the stored baseline
  bench.py run --arm base=9525f21 --arm abd=<rev>    # or both arms, alternating task by task
  bench.py judge                                     # blind 0-3 completeness judge, build tasks
  bench.py report --before base --after abd

`run` and `judge` spend money. Every launch reserves its budget in <out>/ledger.json first and
nothing is launched once --cap (default $190, list prices) is used up; runs that did not fit are
reported as parked. The ledger is shared by all invocations that use the same --out. A run that
already has an ok result is skipped, so an interrupted benchmark is resumed by re-running it.
A full arm takes well over an hour: start it in the background, or slice it with --max-runs.

Each run gets a fresh project at the same temp path and a fresh $DEVTEAM_HOME holding only the
arm's commit as its core. The Claude session uses the machine's own Claude Code sign-in with
`--setting-sources project`, so its transcripts land under the Claude config dir's projects/.
"""

from __future__ import annotations

import argparse
import json
import os
import random
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from tokenbench import arms as arms_mod  # noqa: E402
from tokenbench import metrics, runners, stats  # noqa: E402
from tokenbench import tasks as tasks_mod  # noqa: E402
from tokenbench.ledger import CapReached, Ledger  # noqa: E402

DEFAULT_OUT = HERE / "results"
DEFAULT_CAP = 190.0
DEFAULT_PER_RUN_CAP = 12.0
DEFAULT_TIMEOUT = 30 * 60
JUDGE_BUDGET = 0.50


def schedule(arms, tasks, reps):
    """``[(rep, task, arm)]`` with the arms adjacent per task and their order flipping."""
    plan = []
    for rep in range(1, reps + 1):
        for index, task in enumerate(tasks):
            ordered = arms if (index + rep) % 2 else list(reversed(arms))
            plan.extend((rep, task, arm) for arm in ordered)
    return plan


def result_path(out, arm, sha, provider, task, rep):
    return Path(out) / "{}@{}".format(arm, sha[:12]) / provider / task["id"] / "run-{}.json".format(rep)


def is_done(path, task):
    if not path.exists():
        return False
    record = json.loads(path.read_text(encoding="utf-8"))
    return record.get("status") == "ok" and record.get("task_digest") == tasks_mod.digest(task)


def pending_runs(out, arms, tasks, reps, provider):
    return [
        (rep, task, (name, sha)) for rep, task, (name, sha) in schedule(arms, tasks, reps)
        if not is_done(result_path(out, name, sha, provider, task, rep), task)
    ]


def dry_run(args, arms, tasks, ledger):
    pending = pending_runs(args.out, arms, tasks, args.reps, args.provider)
    estimate = sum(task["est_usd"] for _, task, _ in pending)
    spent = ledger.spent()
    print("provider {}  reps {}  cap ${:.2f}  already charged ${:.2f}".format(
        args.provider, args.reps, args.cap, spent))
    for name, sha in arms:
        print("arm {:<10} {}".format(name, sha))
    print()
    print("{:<20} {:<10} {:>8}  {}".format("task", "command", "est/run", "kind"))
    for task in tasks:
        print("{:<20} {:<10} {:>8}  {}".format(task["id"], task["command"], "${:.2f}".format(task["est_usd"]), task["kind"]))
    print()
    print("runs to launch: {}   estimated: ${:.2f}   estimated total charged after: ${:.2f}".format(
        len(pending), estimate, spent + estimate))
    if spent + estimate > args.cap:
        print("WARNING: the estimate exceeds the cap; the last runs would be parked")
    print("dry run: nothing was launched")
    return 0


def _kill_group(process):
    try:
        os.killpg(process.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass


def launch(command, cwd, env, stdout_path, timeout):
    """Exit code of the session, or None on timeout. Leaves no child process behind."""
    with open(str(stdout_path), "w", encoding="utf-8") as out:
        process = subprocess.Popen(
            command, cwd=str(cwd), env=env, stdin=subprocess.DEVNULL, stdout=out,
            stderr=subprocess.STDOUT, start_new_session=True,
        )
        try:
            return process.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            return None
        finally:
            _kill_group(process)
            process.wait()


def claude_projects_root():
    base = os.environ.get("CLAUDE_CONFIG_DIR") or str(Path.home() / ".claude")
    return Path(base) / "projects"


def tool_version(provider):
    done = subprocess.run([provider, "--version"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          universal_newlines=True, timeout=30)
    return done.stdout.strip()


def run_one(args, ledger, workdir, rep, task, name, sha, version):
    target = result_path(args.out, name, sha, args.provider, task, rep)
    label = "{}/{}/{}#{}".format(name, args.provider, task["id"], rep)
    tree = arms_mod.extract(sha, workdir / "trees" / sha)
    # Same paths for every run and arm: the working directory is part of the prompt text.
    slot = workdir / "slot"
    if slot.exists():
        shutil.rmtree(str(slot))
    project = tasks_mod.materialize(task, slot / "project")
    core, shim = arms_mod.prepare(tree, slot / "store", project, args.provider)
    bound_head = tasks_mod._git(project, "rev-parse", "HEAD").strip()

    entry, budget = ledger.reserve(label, args.per_run_cap, task["est_usd"])
    session_id = str(uuid.uuid4())
    raw_dir = Path(args.out) / "raw" / session_id
    raw_dir.mkdir(parents=True)
    events_path = raw_dir / "events.jsonl"
    command = runners.argv(args.provider, task, session_id, budget, core, [HERE, workdir / "trees"])
    started = time.time()
    code = launch(command, project, runners.child_env(args.provider, slot / "store", shim), events_path, args.timeout)
    wall = time.time() - started

    with open(str(events_path), encoding="utf-8") as handle:
        events = runners.parse_events(args.provider, handle)
    collected = metrics.collect_session(claude_projects_root(), session_id) if args.provider == "claude" else None
    texts = [events["text"]]
    if collected:
        spans, span_texts, messages_sent = collected
        summary = metrics.summarize(spans, messages_sent, task.get("required_skills", []))
        texts += span_texts
    else:
        spans = []
        summary = dict(events["usage"], cost_usd=events["cost_usd"])

    measured = [value for value in (events["cost_usd"], summary.get("cost_usd") if collected else None) if value]
    ledger.settle(entry, max(measured) if measured else None)

    if code is None:
        status = "timeout"
    elif code != 0 or events["error"]:
        status = "error:" + str(events["error"] or code)
    elif args.provider == "claude" and not collected:
        status = "error:no-transcript"
    elif args.provider == "claude" and summary["subagent_spans"] == 0:
        status = "error:no-subagent"
    else:
        status = "ok"

    checks = tasks_mod.run_hidden_checks(task, project)
    record = {
        "task": task["id"], "task_digest": tasks_mod.digest(task), "arm": name, "commit": sha,
        "provider": args.provider, "provider_version": version, "rep": rep, "status": status,
        "session_id": session_id, "wall_seconds": round(wall, 1), "budget_usd": round(budget, 2),
        "reported_cost_usd": events["cost_usd"], "summary": summary, "spans": spans,
        "defects": tasks_mod.defect_recall(task.get("defects", []), texts),
        "checks": checks,
    }
    if task["kind"] == "build":
        tasks_mod._git(project, "add", "-A", "-N")
        record["diff"] = tasks_mod._git(
            project, "diff", bound_head, "--", ".", ":(exclude).claude", ":(exclude).dev-team-agents",
            ":(exclude)CLAUDE.md", ":(exclude)AGENTS.md", ":(exclude).gitignore",
        )[:60000]
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    cost = summary.get("cost_usd")
    print("{}  {}  {}  {:.0f}s  charged ${:.2f} of ${:.2f}".format(
        label, status, "${:.2f}".format(cost) if cost is not None else "cost unknown", wall, ledger.spent(), args.cap),
        flush=True)
    return status


def cmd_run(args):
    arms = [arms_mod.resolve(spec) for spec in args.arm]
    tasks = tasks_mod.load_tasks(only=args.tasks.split(",") if args.tasks else None)
    ledger = Ledger(Path(args.out) / "ledger.json", args.cap)
    if args.dry_run:
        return dry_run(args, arms, tasks, ledger)
    if args.provider != "claude" and not args.experimental_provider:
        print("{} has no per-run budget flag and has not been run live; pass --experimental-provider".format(args.provider))
        return 2
    version = tool_version(args.provider)
    workdir = Path(args.workdir or Path(tempfile.gettempdir()) / "devteam-token-bench").resolve()
    workdir.mkdir(parents=True, exist_ok=True)
    pending = pending_runs(args.out, arms, tasks, args.reps, args.provider)
    if args.max_runs:
        pending = pending[: args.max_runs]
    failed, parked = [], []
    for position, (rep, task, (name, sha)) in enumerate(pending):
        try:
            status = run_one(args, ledger, workdir, rep, task, name, sha, version)
        except CapReached as error:
            print("cap reached: {}".format(error))
            parked = ["{}/{}#{}".format(n, t["id"], r) for r, t, (n, _) in pending[position:]]
            break
        if status != "ok":
            failed.append("{}/{}#{} {}".format(name, task["id"], rep, status))
    for line in failed:
        print("FAILED  " + line)
    for line in parked:
        print("PARKED  " + line)
    return 3 if parked else (1 if failed else 0)


def load_records(out, provider):
    records = []
    for path in sorted(Path(out).glob("*@*/{}/*/run-*.json".format(provider))):
        record = json.loads(path.read_text(encoding="utf-8"))
        record["path"] = path
        records.append(record)
    return records


JUDGE_PROMPT = """You grade how completely a code change fulfills a request. You see only the request and the diff.
Request:
{request}

Diff:
{diff}

Scale: 0 nothing usable; 1 partial, a stated requirement is missing or broken; 2 all stated requirements met with a minor gap; 3 complete.
Answer with one digit and nothing else."""


def cmd_judge(args):
    ledger = Ledger(Path(args.out) / "ledger.json", args.cap)
    tasks = {task["id"]: task for task in tasks_mod.load_tasks()}
    todo = [r for r in load_records(args.out, "claude") if r["status"] == "ok" and r.get("diff") and "judge" not in r]
    # Shuffled so the grading order carries no information about the arm.
    random.shuffle(todo)
    if args.dry_run:
        print("{} runs to judge, at most ${:.2f}; dry run: nothing was launched".format(len(todo), len(todo) * JUDGE_BUDGET))
        return 0
    for record in todo:
        try:
            entry, budget = ledger.reserve("judge/" + record["task"], JUDGE_BUDGET, JUDGE_BUDGET)
        except CapReached as error:
            print("cap reached: {}".format(error))
            return 3
        prompt = JUDGE_PROMPT.format(request=tasks[record["task"]]["args"], diff=record["diff"])
        with tempfile.TemporaryDirectory(prefix="token-bench-judge-") as tmp:
            out_path = Path(tmp) / "events.jsonl"
            launch(
                ["claude", "-p", prompt, "--model", runners.CLAUDE_MODELS["ANTHROPIC_DEFAULT_SONNET_MODEL"],
                 "--max-budget-usd", "{:.2f}".format(budget), "--output-format", "stream-json", "--verbose",
                 "--tools", "", "--strict-mcp-config", "--setting-sources", "project", "--no-session-persistence"],
                tmp, runners.child_env("claude", tmp, tmp),
                out_path, 300,
            )
            with open(str(out_path), encoding="utf-8") as handle:
                events = runners.parse_events("claude", handle)
        ledger.settle(entry, events["cost_usd"])
        answer = events["text"].strip()
        if events["error"] or answer not in ("0", "1", "2", "3"):
            print("judge gave no usable grade for {}".format(record["path"]))
            continue
        path = record.pop("path")
        record["judge"] = int(answer)
        path.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    return 0


def select_arm(records, name):
    chosen = [r for r in records if r["arm"] == name]
    commits = sorted({r["commit"] for r in chosen})
    if not chosen:
        raise ValueError("no results for arm {!r}".format(name))
    if len(commits) > 1:
        raise ValueError("arm {!r} has results from several commits: {}".format(name, ", ".join(commits)))
    return chosen


def build_report(before, after):
    digests = {}
    for record in before + after:
        digests.setdefault(record["task"], set()).add(record["task_digest"])
    changed = sorted(task for task, found in digests.items() if len(found) > 1)
    if changed:
        raise ValueError("task definitions differ between runs, results do not compare: " + ", ".join(changed))
    ok_before = [r for r in before if r["status"] == "ok"]
    ok_after = [r for r in after if r["status"] == "ok"]

    def rate(runs, key):
        out = {}
        for run in runs:
            for item, passed in (run.get(key) or {}).items():
                out.setdefault("{}:{}".format(run["task"], item), []).append(bool(passed))
        return {item: "{}/{}".format(sum(values), len(values)) for item, values in sorted(out.items())}

    def judged(runs):
        grades = [r["judge"] for r in runs if "judge" in r]
        return round(sum(grades) / len(grades), 2) if grades else None

    report = stats.compare(ok_before, ok_after)
    report["runs"] = {
        "before": {"ok": len(ok_before), "failed": len(before) - len(ok_before)},
        "after": {"ok": len(ok_after), "failed": len(after) - len(ok_after)},
    }
    report["defects"] = {"before": rate(ok_before, "defects"), "after": rate(ok_after, "defects")}
    report["checks"] = {"before": rate(ok_before, "checks"), "after": rate(ok_after, "checks")}
    report["judge_mean"] = {"before": judged(ok_before), "after": judged(ok_after)}
    report["provider_versions"] = sorted({r["provider_version"] for r in before + after})
    return report


def render_report(report, before, after):
    lines = ["{} -> {}   ok runs {} / {}, failed {} / {}".format(
        before, after, report["runs"]["before"]["ok"], report["runs"]["after"]["ok"],
        report["runs"]["before"]["failed"], report["runs"]["after"]["failed"])]
    if len(report["provider_versions"]) > 1:
        lines.append("WARNING: runs used different CLI versions: " + ", ".join(report["provider_versions"]))
    lines += ["", "{:<22} {:>7} {:>16} {:>6} {:>10}".format("metric", "ratio", "95% CI", "tasks", "sign p")]
    for metric, item in report["ratios"].items():
        if item["geomean_ratio"] is None:
            lines.append("{:<22} {:>7}".format(metric, "n/a"))
            continue
        ci = "[{:.3f}, {:.3f}]".format(*item["ci95"]) if item["ci95"] else "n/a"
        lines.append("{:<22} {:>7.3f} {:>16} {:>6} {:>10.3f}".format(metric, item["geomean_ratio"], ci, item["tasks"], item["sign"]["p"]))
    lines.append("")
    for metric, item in report["means"].items():
        lines.append("{:<22} {} -> {}".format(metric, _fmt(item["before"]), _fmt(item["after"])))
    lines.append("{:<22} {} -> {}".format("judge (0-3)", _fmt(report["judge_mean"]["before"]), _fmt(report["judge_mean"]["after"])))
    for section in ("defects", "checks"):
        lines += ["", section + " (passed/runs)"]
        keys = sorted(set(report[section]["before"]) | set(report[section]["after"]))
        for key in keys:
            lines.append("  {:<52} {:>5} -> {}".format(key, report[section]["before"].get(key, "-"), report[section]["after"].get(key, "-")))
    return "\n".join(lines)


def _fmt(value):
    return "n/a" if value is None else "{:.2f}".format(value)


def cmd_report(args):
    records = load_records(args.out, args.provider)
    report = build_report(select_arm(records, args.before), select_arm(records, args.after))
    print(json.dumps(report, indent=2) if args.json else render_report(report, args.before, args.after))
    return 0


def cmd_list(args):
    for task in tasks_mod.load_tasks():
        print("{:<20} /devteam:{:<10} {:<8} ${:.2f}  {}  defects={} checks={}".format(
            task["id"], task["command"], task["kind"], task["est_usd"], tasks_mod.digest(task),
            len(task.get("defects", [])), len(task.get("hidden_checks", []))))
    return 0


def build_parser():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list").set_defaults(func=cmd_list)

    def spending(p):
        p.add_argument("--out", default=str(DEFAULT_OUT), help="results directory (holds the ledger)")
        p.add_argument("--cap", type=float, default=DEFAULT_CAP, help="hard spend cap in USD at list price")
        p.add_argument("--dry-run", action="store_true", help="print the plan and estimated cost, launch nothing")

    run = sub.add_parser("run")
    spending(run)
    run.add_argument("--arm", action="append", required=True, help="name=<git rev>; repeat for interleaved arms")
    run.add_argument("--reps", type=int, default=2)
    run.add_argument("--tasks", help="comma-separated task ids (default: all)")
    run.add_argument("--provider", default="claude", choices=("claude", "opencode", "codex"))
    run.add_argument("--experimental-provider", action="store_true")
    run.add_argument("--per-run-cap", type=float, default=DEFAULT_PER_RUN_CAP)
    run.add_argument("--timeout", type=int, default=DEFAULT_TIMEOUT, help="seconds per run")
    run.add_argument("--max-runs", type=int, help="launch at most N runs in this invocation")
    run.add_argument("--workdir", help="scratch root for projects and stores (default: <tmp>/devteam-token-bench)")
    run.set_defaults(func=cmd_run)

    judge = sub.add_parser("judge")
    spending(judge)
    judge.set_defaults(func=cmd_judge)

    report = sub.add_parser("report")
    report.add_argument("--out", default=str(DEFAULT_OUT))
    report.add_argument("--provider", default="claude")
    report.add_argument("--before", default="base")
    report.add_argument("--after", required=True)
    report.add_argument("--json", action="store_true")
    report.set_defaults(func=cmd_report)
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except ValueError as error:
        print("error: {}".format(error), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
