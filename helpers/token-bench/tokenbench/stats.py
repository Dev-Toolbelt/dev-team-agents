"""Before/after statistics over per-task runs: medians, geometric-mean ratio, bootstrap CI, sign test."""

from __future__ import annotations

import math
import random
import statistics

RATIO_METRICS = (
    "cost_usd", "cost_cold_usd", "subagent_cost_usd", "first_request_tokens",
    "cache_write", "cache_read", "output", "turns",
)
MEAN_METRICS = ("rewrites", "rework", "skill_compliance", "skill_loads_failed")
BOOTSTRAP_SAMPLES = 5000
BOOTSTRAP_SEED = 20261215


def geomean(values):
    return math.exp(sum(math.log(value) for value in values) / len(values))


def sign_test(pairs):
    """Exact two-sided p-value for ``[(before, after)]``; ties are dropped."""
    down = sum(1 for before, after in pairs if after < before)
    up = sum(1 for before, after in pairs if after > before)
    n = down + up
    if n == 0:
        return {"down": 0, "up": 0, "ties": len(pairs), "p": 1.0}
    tail = sum(math.comb(n, k) for k in range(min(down, up) + 1)) / 2 ** n
    return {"down": down, "up": up, "ties": len(pairs) - n, "p": min(1.0, 2 * tail)}


def ratio_summary(before, after, samples=BOOTSTRAP_SAMPLES, seed=BOOTSTRAP_SEED):
    """``before`` and ``after`` map task id -> list of per-run values.

    The CI resamples tasks, then runs within each task, so it carries both sources of variance.
    Tasks with a zero median on either side have no ratio and are listed under ``skipped``.
    """
    tasks, skipped = [], []
    for task in sorted(set(before) & set(after)):
        b, a = before[task], after[task]
        if b and a and statistics.median(b) > 0 and statistics.median(a) > 0:
            tasks.append(task)
        else:
            skipped.append(task)
    if not tasks:
        return {"tasks": 0, "skipped": skipped, "geomean_ratio": None, "ci95": None, "sign": None}
    medians = [(statistics.median(before[t]), statistics.median(after[t])) for t in tasks]
    rng = random.Random(seed)
    draws = []
    for _ in range(samples):
        ratios = []
        for task in rng.choices(tasks, k=len(tasks)):
            b = statistics.median(rng.choices(before[task], k=len(before[task])))
            a = statistics.median(rng.choices(after[task], k=len(after[task])))
            if a > 0 and b > 0:
                ratios.append(a / b)
        if ratios:
            draws.append(geomean(ratios))
    draws.sort()
    ci = [draws[int(0.025 * (len(draws) - 1))], draws[int(0.975 * (len(draws) - 1))]] if draws else None
    return {
        "tasks": len(tasks),
        "skipped": skipped,
        "geomean_ratio": geomean([a / b for b, a in medians]),
        "ci95": ci,
        "sign": sign_test(medians),
    }


def compare(before_runs, after_runs):
    """``*_runs`` are lists of run records with ``task`` and ``summary`` keys."""

    def series(runs, metric):
        out = {}
        for run in runs:
            value = run["summary"].get(metric)
            if value is not None:
                out.setdefault(run["task"], []).append(value)
        return out

    report = {"ratios": {}, "means": {}}
    for metric in RATIO_METRICS:
        report["ratios"][metric] = ratio_summary(series(before_runs, metric), series(after_runs, metric))
    for metric in MEAN_METRICS:
        b, a = series(before_runs, metric), series(after_runs, metric)
        shared = sorted(set(b) & set(a))
        report["means"][metric] = {
            "before": statistics.mean([statistics.mean(b[t]) for t in shared]) if shared else None,
            "after": statistics.mean([statistics.mean(a[t]) for t in shared]) if shared else None,
            "tasks": len(shared),
        }
    return report
