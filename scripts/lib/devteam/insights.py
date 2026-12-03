"""The optimization loop's numbers: execution traces aggregated across bound projects (ADR-0042).

Spec: ``docs/specs/optimization-loop.md``. :func:`report` reads every bound project's traces
(ADR-0041) and the board's review windows, computes the metrics, and hands them to
:mod:`devteam.insights_rules` for suggestions. Everything here is read-only except
:func:`dismiss`, which writes the user's decision to ``data/insights-decisions.json`` — portable,
because it is something the user decided (ADR-0013) — under a lock and atomically.

Nothing in this module edits the harness: a suggestion is a proposal, never a change.
"""

from __future__ import annotations

import json
import math
import os
import re
import time
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path

from . import catalog, insights_rules, jsonio, lock, model_pricing, paths, tasks, trace, usage
from .errors import DevteamError, UsageError

DECISIONS_FILE = "insights-decisions.json"
DECISIONS_SCHEMA = 1

_TREE = trace.TREE
_SUGGESTION_ID = re.compile(r"^[a-z-]+:[0-9a-f]{12}$")
#: What a trace may name, read back before it reaches a report, a suggestion title the model reads, or
#: a `devteam tasks trace <session>` the command hints at: anything else is crafted, and the trace or
#: span is skipped (the same charset `tasks.session_key` accepts for an id).
_SAFE_NAME = trace.SAFE_NAME
_SAFE_SESSION = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
_SAFE_VERSION = trace.SAFE_VERSION
#: A trace file larger than this is skipped unread: `trace.MAX_SPANS` keeps a real one far below it.
# JSON decoding materializes a trace, so keep its report read ceiling consistent with provider
# transcript reads. Larger traces remain visible through explicit exclusion coverage.
MAX_TRACE_BYTES = usage.READ_CAP


def _percentile(values, fraction):
    """Nearest-rank percentile of ``values``; ``None`` for no values."""
    if not values:
        return None
    ordered = sorted(values)
    return ordered[min(max(1, math.ceil(fraction * len(ordered))), len(ordered)) - 1]


def _mean(values):
    return round(sum(values) / len(values), 1) if values else None

def _cost_percentile(values, fraction):
    found = _percentile([Decimal(value) for value in values], fraction)
    return format(found, "f") if found is not None else None


def _tiers():
    """``{agent name: tier}`` from the agents' own frontmatter in this tree."""
    found = {}
    directory = _TREE / "agents"
    try:
        names = os.listdir(str(directory))
    except OSError:
        return found
    for name in names:
        if not name.endswith(".md"):
            continue
        try:
            with open(str(directory / name), "r", encoding="utf-8") as handle:
                meta, _ = catalog.parse_frontmatter(handle.read())
        except (OSError, ValueError, DevteamError):
            continue
        if isinstance(meta, dict) and isinstance(meta.get("tier"), str):
            found[name[: -len(".md")]] = meta["tier"]
    return found


def _effort_map():
    """``(low, excluded)`` from ``tiers.json`` ``agent_effort``: agents with a ``low`` override, and
    agents a ``_why_not_<agent>`` note keeps off one (the note is the rule's only home)."""
    try:
        with open(str(_TREE / "scripts" / "lib" / "tiers.json"), "r", encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        return set(), set()
    overrides = data.get("agent_effort") if isinstance(data, dict) else None
    if not isinstance(overrides, dict):
        return set(), set()
    low = {
        name for name, entry in overrides.items()
        if not name.startswith("_") and isinstance(entry, dict) and "low" in entry.values()
    }
    excluded = {name[len("_why_not_"):].replace("_", "-") for name in overrides if name.startswith("_why_not_")}
    return low, excluded


def _int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def _tokens(value):
    """A span's token total, or ``None`` when its usage is unknown: no usage object, or one that
    carries no integer count at all (``{}``). A usage whose counts are all zero is a real 0."""
    if not usage.valid(value) or not any(_int(value.get(k)) for k in ("input", "output", "cache_read", "cache_write")):
        return None
    return usage.total(value)


def _bounded_trace(path):
    """A validated trace snapshot and whether the file exceeded the bounded read."""
    try:
        with open(str(path), "rb") as handle:
            raw = handle.read(MAX_TRACE_BYTES + 1)
        if len(raw) > MAX_TRACE_BYTES:
            return None, "size_limit"
        data = json.loads(raw.decode("utf-8"))
    except (OSError, UnicodeError, ValueError, RecursionError):
        return None, False
    if not isinstance(data, dict) or data.get("schema") != trace.SCHEMA or not isinstance(data.get("spans"), list):
        return None, False
    if len(data["spans"]) > trace.MAX_SPANS:
        return None, "span_limit"
    if not all(isinstance(span, dict) and isinstance(span.get("agent"), str) for span in data["spans"]):
        return None, False
    return data, False


def _spans(project_ids, since):
    """Every span of every trace in scope, flattened with its session's context."""
    out, excluded = [], {"total": 0, "size_limit": 0, "span_limit": 0}
    for project_id, root in tasks.bound_projects(project_ids):
        directory = trace.trace_dir(root, project_id)
        try:
            names = sorted(n for n in os.listdir(str(directory)) if n.endswith(".json") and n != "aliases.json")
        except OSError:
            continue
        for name in names:
            data, limit = _bounded_trace(directory / name)
            if limit:
                excluded["total"] += 1
                excluded[limit] += 1
                continue
            if data is None or not _SAFE_SESSION.match(str(data.get("session_id"))):
                continue
            updated = data.get("updated_at")
            if since is not None and not (_int(updated) and updated >= since):
                continue
            provider = data.get("provider") if data.get("provider") in tasks.PROVIDERS else None
            version = data.get("harness_version")
            version = version if isinstance(version, str) and _SAFE_VERSION.match(version) else None
            for span in data["spans"]:
                if not _SAFE_NAME.match(str(span.get("agent"))):
                    continue
                start, end = span.get("started_at"), span.get("ended_at")
                command = span.get("command")
                out.append({
                    "project_id": project_id,
                    "session_id": data.get("session_id"),
                    "provider": provider,
                    "harness_version": version,
                    "agent": span["agent"],
                    "kind": span.get("kind") if span.get("kind") in ("agent", "review", "builtin") else "agent",
                    "status": span.get("status") if isinstance(span.get("status"), str) else None,
                    "model": span.get("model") if isinstance(span.get("model"), str) and _SAFE_NAME.match(span["model"]) else None,
                    "turn_at": span.get("turn_at") if _int(span.get("turn_at")) else None,
                    "started_at": start if _int(start) else None,
                    "command": command if isinstance(command, str) and _SAFE_NAME.match(command) else None,
                    "tokens": None if any(
                        segment.get("incomplete") is True for segment in span.get("usage_segments", []) if isinstance(segment, dict)
                    ) else _tokens(span.get("usage")),
                    "duration_s": (end - start) if _int(start) and _int(end) else None,
                    "tool_uses": span.get("tool_uses") if _int(span.get("tool_uses")) else None,
                    "findings": span.get("findings") if _int(span.get("findings")) else None,
                    "ended_at": end if _int(end) else None,
                    "span_id": span.get("id") if isinstance(span.get("id"), str) else None,
                    "cost": model_pricing.cost(span, provider),
                })
    return out, excluded


def _review_windows(project_ids, since):
    """The board's review windows in scope, per provider: ``{provider: {windows, unread_rate,
    findings_mean, fixed_after_findings}}``.

    Kept apart per provider because a provider's capture gap must not read as a reliability signal
    of every provider: Codex multi-agent v2 reviewer windows are always settled unread today
    (task-board spec, Out of Scope).
    """
    groups = {}
    for project_id, root in tasks.bound_projects(project_ids):
        for rec in tasks.project_records(root, project_id):
            updated = rec.get("updated_at")
            if since is not None and not (_int(updated) and updated >= since):
                continue
            provider = rec.get("provider") if rec.get("provider") in tasks.PROVIDERS else None
            group = groups.setdefault(provider, {"windows": 0, "unread": 0, "fixed": 0, "findings": []})
            for window in rec.get("reviews") or []:
                if not isinstance(window, dict) or window.get("result_at") is None:
                    continue
                group["windows"] += 1
                count = window.get("findings")
                if _int(count):
                    group["findings"].append(count)
                    if count > 0 and window.get("resolution") == "fixed":
                        group["fixed"] += 1
                else:
                    group["unread"] += 1
    return {
        str(provider): {
            "windows": g["windows"],
            "unread_rate": round(g["unread"] / g["windows"], 3) if g["windows"] else None,
            "findings_mean": _mean(g["findings"]),
            "fixed_after_findings": g["fixed"],
        }
        for provider, g in sorted(groups.items(), key=lambda kv: str(kv[0])) if g["windows"]
    }


def _agents(spans, tiers):
    groups = {}
    for span in spans:
        groups.setdefault((span["agent"], span["provider"]), []).append(span)
    out = []
    for (agent, provider), members in sorted(groups.items(), key=lambda kv: (str(kv[0][0]), str(kv[0][1]))):
        tokens = [s["tokens"] for s in members if s["tokens"] is not None]
        durations = [s["duration_s"] for s in members if s["duration_s"] is not None]
        reviews = [s["findings"] for s in members if s["kind"] == "review" and s["findings"] is not None]
        models = {}
        for s in members:
            if s["model"]:
                models[s["model"]] = models.get(s["model"], 0) + 1
        known_tools = [s["tool_uses"] for s in members if s["tool_uses"] is not None]
        out.append({
            "agent": agent, "provider": provider, "kind": members[0]["kind"], "tier": tiers.get(agent),
            "spans": len(members),
            "sessions": len({s["session_id"] for s in members}),
            "failed_rate": round(sum(s["status"] == "failed" for s in members) / len(members), 3),
            "interrupted_rate": round(sum(s["status"] == "interrupted" for s in members) / len(members), 3),
            "duration_p50": _percentile(durations, 0.5), "duration_p90": _percentile(durations, 0.9),
            "tokens_mean": _mean(tokens), "tokens_p90": _percentile(tokens, 0.9),
            "usage_coverage": round(len(tokens) / len(members), 3),
            "tool_uses_known": len(known_tools),
            "zero_tool_share": round(sum(n == 0 for n in known_tools) / len(known_tools), 3) if known_tools else None,
            "models": models,
            "reviews": {
                "count": len(reviews),
                "zero_findings_rate": round(sum(n == 0 for n in reviews) / len(reviews), 3) if reviews else None,
                "findings_mean": _mean(reviews),
            },
            "examples": sorted({s["session_id"] for s in members})[:3],
        })
    return out


def _runs(spans, key):
    """``{group: {run: [spans]}}``: a run is one session's turn, grouped by ``key(span)``."""
    groups = {}
    for span in spans:
        run = (span["project_id"], span["session_id"], span["turn_at"])
        groups.setdefault(key(span), {}).setdefault(run, []).append(span)
    return groups


def _run_stats(runs):
    """Per-run token totals over the runs whose every span has usage, and their coverage."""
    complete = [members for members in runs.values() if all(s["tokens"] is not None for s in members)]
    totals = [sum(s["tokens"] for s in members) for members in complete]
    return totals, round(len(complete) / len(runs), 3) if runs else None


def _commands(spans):
    out = []
    for (command, provider), runs in sorted(_runs(spans, lambda s: (s["command"], s["provider"])).items(),
                                            key=lambda kv: (str(kv[0][0]), str(kv[0][1]))):
        totals, coverage = _run_stats(runs)
        members = [s for m in runs.values() for s in m]
        known = [s for s in members if s["tokens"] is not None]
        builtin = sum(s["tokens"] for s in known if s["kind"] == "builtin")
        out.append({
            "command": command, "provider": provider, "runs": len(runs),
            "sessions": len({run[1] for run in runs}),
            "tokens_per_run": _mean(totals),
            "agents_per_run": _mean([len(m) for m in runs.values()]),
            "builtin_token_share": round(builtin / sum(s["tokens"] for s in known), 3) if known and sum(s["tokens"] for s in known) else None,
            "usage_coverage": coverage,
            "examples": sorted({run[1] for run in runs})[:3],
        })
    return out


def _versions(spans):
    out = []
    groups = _runs(spans, lambda s: (s["harness_version"], s["command"], s["provider"]))
    for (version, command, provider), runs in sorted(groups.items(), key=lambda kv: tuple(str(k) for k in kv[0])):
        totals, coverage = _run_stats(runs)
        out.append({
            "harness_version": version, "command": command, "provider": provider, "runs": len(runs),
            "tokens_per_run": _mean(totals), "usage_coverage": coverage,
            "examples": sorted({run[1] for run in runs})[:3],
        })
    return out


def _metric_cost(items):
    return model_pricing.combine([item["cost"] for item in items])


def _sort_token_rows(rows):
    """Known token totals first, descending, with a stable label tie-breaker."""
    return sorted(rows, key=lambda item: (item.get("tokens") is None, -(item.get("tokens") or 0), item["id"]))


def _trend_range(value):
    if isinstance(value, date):
        return value
    if value is None:
        return None
    if not isinstance(value, str):
        raise UsageError("trend dates must use YYYY-MM-DD")
    try:
        parsed = date.fromisoformat(value)
    except ValueError:
        raise UsageError("trend dates must use a real YYYY-MM-DD date")
    if parsed.isoformat() != value:
        raise UsageError("trend dates must use YYYY-MM-DD")
    return parsed


def _bucket_label(moment, granularity):
    if granularity == "day":
        return moment.isoformat()
    if granularity == "month":
        return "{:04d}-{:02d}".format(moment.year, moment.month)
    return "{:04d}".format(moment.year)


def _next_bucket(moment, granularity):
    if granularity == "day":
        return date.fromordinal(moment.toordinal() + 1)
    if granularity == "month":
        return date(moment.year + (moment.month == 12), 1 if moment.month == 12 else moment.month + 1, 1)
    return date(moment.year + 1, 1, 1)


def _utc_date(seconds):
    if not _int(seconds) or seconds < 0:
        return None
    try:
        return datetime.fromtimestamp(seconds, timezone.utc).date()
    except (OverflowError, OSError, ValueError):
        return None


def _empty_trend_cost():
    return {"known_usd": "0", "state": "known", "priced_tokens": 0, "total_tokens": 0,
            "basis": "unavailable", "model_costs": []}


def _filtered_trend(spans, trend_from, trend_to):
    """Range-only UTC trend with empty calendar buckets; no history mutation."""
    if trend_from is None:
        dated = [s for s in spans if s.get("ended_at") is not None]
        buckets = {}
        for item in dated:
            moment = _utc_date(item.get("ended_at"))
            if moment is None:
                continue
            label = moment.isoformat()
            buckets.setdefault(label, []).append(item)
        ordered = sorted(buckets.items())
        if len(ordered) > 31:
            compact = {}
            for label, items in ordered:
                compact.setdefault(label[:7], []).extend(items)
            ordered = sorted(compact.items())
        if len(ordered) > 366:
            compact = {}
            for label, items in ordered:
                compact.setdefault(label[:4], []).extend(items)
            ordered = sorted(compact.items())
        if len(ordered) > 366:
            raise UsageError("trend history is too long; choose a date range with at most 366 calendar buckets")
        return [{"label": label, "activities": len(items), "tokens": _trend_tokens(items),
                 "estimated_cost": _metric_cost(items)} for label, items in ordered], None
    days = trend_to.toordinal() - trend_from.toordinal() + 1
    months = (trend_to.year - trend_from.year) * 12 + trend_to.month - trend_from.month + 1
    years = trend_to.year - trend_from.year + 1
    granularity = "day" if days <= 90 else ("month" if months <= 366 else "year")
    if granularity == "year" and years > 366:
        raise UsageError("trend date range is too long; choose at most 366 calendar buckets")
    start = trend_from if granularity == "day" else (date(trend_from.year, trend_from.month, 1) if granularity == "month" else date(trend_from.year, 1, 1))
    end = trend_to if granularity == "day" else (date(trend_to.year, trend_to.month, 1) if granularity == "month" else date(trend_to.year, 1, 1))
    labels = []
    cursor = start
    while cursor <= end:
        labels.append(_bucket_label(cursor, granularity))
        if len(labels) > 366:
            raise UsageError("trend date range is too long; choose at most 366 calendar buckets")
        if cursor == end:
            break
        cursor = _next_bucket(cursor, granularity)
    buckets = {label: [] for label in labels}
    for item in spans:
        ended = item.get("ended_at")
        if not _int(ended):
            continue
        moment = _utc_date(ended)
        if moment is not None and trend_from <= moment <= trend_to:
            buckets[_bucket_label(moment, granularity)].append(item)
    return [{"label": label, "activities": len(items), "tokens": _trend_tokens(items),
             "estimated_cost": _empty_trend_cost() if not items else _metric_cost(items)} for label, items in buckets.items()], {
                 "from": trend_from.isoformat(), "to": trend_to.isoformat(), "granularity": granularity, "timezone": "UTC"}


def _trend_tokens(items):
    """Empty calendar buckets are zero; incomplete activity usage stays unavailable."""
    if not items:
        return 0
    if any(item["tokens"] is None for item in items):
        return None
    return usage.safe_sum(item["tokens"] for item in items)


def _project_metrics(spans, now, excluded_traces=None, trend_from=None, trend_to=None):
    """Additive project-facing cost metrics. Unknown/partial rows are retained as coverage, never ranked."""
    trend_from = _trend_range(trend_from)
    trend_to = _trend_range(trend_to)
    if (trend_from is None) != (trend_to is None):
        raise UsageError("trend dates must be used together")
    if trend_from is not None and trend_from > trend_to:
        raise UsageError("trend start date must not be after the end date")
    completed = [s for s in spans if s["status"] == "completed"]
    completed_tokens = [s["tokens"] for s in completed if s["tokens"] is not None]
    completed_priced = [s for s in completed if s["cost"]["state"] == "known"]
    all_cost = _metric_cost(spans)
    if isinstance(excluded_traces, int) and excluded_traces and all_cost["state"] == "known":
        all_cost = dict(all_cost, state="partial")
    token_total = usage.safe_sum(s["tokens"] for s in spans if s["tokens"] is not None)
    def coverage(rows, predicate):
        return {"known": sum(predicate(s) for s in rows), "total": len(rows)}
    def segment_group(field):
        groups = {}
        for span in spans:
            for part in span["cost"].get("model_costs", []):
                name = part.get(field)
                if not isinstance(name, str) or not name:
                    continue
                group = groups.setdefault(name, {"parts": [], "activities": set()})
                group["parts"].append(part)
                group["activities"].add((span["project_id"], span["session_id"], span.get("span_id")))
        rows = [{"id": name, "activities": len(value["activities"]), "tokens": usage.safe_sum(part.get("tokens", 0) for part in value["parts"]),
                 "estimated_cost": model_pricing.combine(value["parts"])} for name, value in groups.items()]
        return _sort_token_rows(rows)
    ranked = sorted(completed_priced, key=lambda s: (Decimal(s["cost"]["known_usd"]), s.get("ended_at") or 0, s.get("span_id") or ""), reverse=True)[:5]
    status = []
    for name in sorted({s["status"] for s in spans if s["status"]}):
        members = [s for s in spans if s["status"] == name]
        status.append({"status": name, "activities": len(members), "tokens": usage.safe_sum(s["tokens"] or 0 for s in members), "estimated_cost": _metric_cost(members)})
    agent_rows = []
    identities = sorted({(s["agent"], s.get("provider") or "unknown", s.get("kind") or "agent") for s in spans})
    for name, provider_name, kind_name in identities:
        members = [s for s in spans if (s["agent"], s.get("provider") or "unknown", s.get("kind") or "agent") == (name, provider_name, kind_name)]
        completed_members = [s for s in members if s["status"] == "completed"]
        completed_priced_members = [s for s in completed_members if s["cost"]["state"] == "known"]
        priced_sum = _metric_cost(completed_priced_members)
        agent_rows.append({"id": "{}:{}:{}".format(provider_name, kind_name, name), "agent": name, "provider": provider_name, "kind": kind_name, "activities": len(members), "invocations": len(members),
                           "sessions": len({(s["project_id"], s["session_id"]) for s in members}),
                           "tokens": usage.safe_sum(s["tokens"] or 0 for s in members), "estimated_cost": _metric_cost(members),
                           "average_completed_tokens": _mean([s["tokens"] for s in completed_members if s["tokens"] is not None]),
                           "average_completed_cost_usd": format(Decimal(priced_sum["known_usd"]) / len(completed_priced_members), "f") if completed_priced_members else None,
                           "coverage": {"tokens": coverage(members, lambda s: s["tokens"] is not None), "pricing": coverage(members, lambda s: s["cost"]["state"] == "known")}})
    agent_rows.sort(key=lambda s: (-s["activities"], s["id"]))
    agent_names = set(_tiers())
    devteam_agent_rows = []
    for name in sorted(agent_names):
        members = [s for s in spans if s["agent"] == name and s.get("kind") != "builtin"]
        if not members:
            continue
        completed_members = [s for s in members if s["status"] == "completed"]
        completed_priced_members = [s for s in completed_members if s["cost"]["state"] == "known"]
        priced_sum = _metric_cost(completed_priced_members)
        devteam_agent_rows.append({"id": name, "agent": name, "provider": None, "kind": "agent", "activities": len(members), "invocations": len(members),
                                   "sessions": len({(s["project_id"], s["session_id"]) for s in members}),
                                   "tokens": usage.safe_sum(s["tokens"] for s in members) if all(s["tokens"] is not None for s in members) else None, "estimated_cost": _metric_cost(members),
                                   "average_completed_tokens": _mean([s["tokens"] for s in completed_members if s["tokens"] is not None]),
                                   "average_completed_cost_usd": format(Decimal(priced_sum["known_usd"]) / len(completed_priced_members), "f") if completed_priced_members else None,
                                   "coverage": {"tokens": coverage(members, lambda s: s["tokens"] is not None), "pricing": coverage(members, lambda s: s["cost"]["state"] == "known")}})
    devteam_agent_rows = _sort_token_rows(devteam_agent_rows)[:10]
    cache_values = []
    cached_tokens = 0
    cache_eligible = 0
    for s in spans:
        for part in s["cost"].get("model_costs", []):
            if part.get("tokens", 0) and part.get("cache_savings_usd") is not None:
                cache_values.append(Decimal(part["cache_savings_usd"]))
                cached_tokens += part.get("cache_read_tokens") if _int(part.get("cache_read_tokens")) else 0
            if part.get("cache_read_tokens", 0):
                cache_eligible += 1
    priced_total = model_pricing.combine([s["cost"] for s in completed_priced])
    mean_cost = (format(Decimal(priced_total["known_usd"]) / len(completed_priced), "f") if completed_priced else None)
    trend, trend_period = _filtered_trend(spans, trend_from, trend_to)
    history_candidates = []
    for span in spans:
        started, ended = span.get("started_at"), span.get("ended_at")
        if _int(started) and 0 <= started <= now:
            history_candidates.append(started)
        elif _int(ended) and 0 <= ended <= now:
            history_candidates.append(ended)
    bases = {s["cost"]["basis"] for s in spans if s["cost"]["known_usd"] is not None}
    return {
        "as_of": now,
        "summary": {"activities": len(spans), "completed_activities": len(completed), "tokens": token_total,
                    "estimated_cost": all_cost,
                    "average_completed_tokens": {"value": _mean(completed_tokens), "coverage": coverage(completed, lambda s: s["tokens"] is not None)},
                    "average_completed_cost": {"known_usd": mean_cost, "denominator": len(completed_priced), "coverage": coverage(completed, lambda s: s["cost"]["state"] == "known")}},
        "coverage": {"token_activities": coverage(spans, lambda s: s["tokens"] is not None), "fully_priced_activities": coverage(spans, lambda s: s["cost"]["state"] == "known")},
        "trace_coverage": {"included": len({(s["project_id"], s["session_id"]) for s in spans}), "excluded": excluded_traces if isinstance(excluded_traces, int) else 0},
        "history_started_at": min(history_candidates) if history_candidates else None,
        "status_costs": status, "providers": segment_group("provider"), "models": segment_group("model"),
        "top_completed": [{"activity": {k: s[k] for k in ("project_id", "session_id", "span_id", "agent", "status", "provider", "model", "ended_at")}, "tokens": s["tokens"], "estimated_cost": s["cost"]} for s in ranked],
        "top_completed_excluded": {"partial": sum(s["cost"]["state"] == "partial" for s in completed), "unknown": sum(s["cost"]["state"] == "unknown" for s in completed)},
        "agents": agent_rows, "devteam_agents": devteam_agent_rows,
        "percentiles": {"tokens": {"p50": _percentile(completed_tokens, .5), "p90": _percentile(completed_tokens, .9), "denominator": len(completed_tokens)},
                        "estimated_cost": {"p50": _cost_percentile([s["cost"]["known_usd"] for s in completed_priced], .5), "p90": _cost_percentile([s["cost"]["known_usd"] for s in completed_priced], .9), "denominator": len(completed_priced)}},
        "cache_savings": {"known_usd": format(sum(cache_values, Decimal(0)), "f") if cache_values else None,
                          "state": "unknown" if not cache_eligible else ("known" if len(cache_values) == cache_eligible else "partial"), "cached_tokens": usage.safe_sum([cached_tokens]),
                          "coverage": {"known": len(cache_values), "total": cache_eligible}},
        "pricing": {"source": next((part.get("source") for s in spans for part in s["cost"].get("model_costs", []) if part.get("source")), None), "as_of": next((part.get("as_of") for s in spans for part in s["cost"].get("model_costs", []) if part.get("as_of")), None),
                    "basis": "mixed" if len(bases) > 1 else (next(iter(bases)) if bases else "unavailable")},
        "trend": trend, **({"trend_period": trend_period} if trend_period is not None else {}),
    }


def decisions_path():
    return Path(paths.data_dir()) / DECISIONS_FILE


def _decisions():
    try:
        data = jsonio.read_json(decisions_path(), default={})
    except (DevteamError, OSError, ValueError):
        return {}  # a damaged record hides nothing, and is never rewritten by a read
    found = data.get("dismissed") if isinstance(data, dict) else None
    return found if isinstance(found, dict) else {}


def report(project_ids=None, since=None, include_dismissed=False, now=None, trend_from=None, trend_to=None):
    """Metrics and suggestions for every bound project in scope."""
    trend_from = _trend_range(trend_from)
    trend_to = _trend_range(trend_to)
    if (trend_from is None) != (trend_to is None):
        raise UsageError("trend dates must be used together")
    if trend_from is not None and trend_from > trend_to:
        raise UsageError("trend start date must not be after the end date")
    now = int(time.time() if now is None else now)
    spans, excluded_traces = _spans(project_ids, since)
    metrics = {
        "agents": _agents(spans, _tiers()),
        "commands": _commands(spans),
        "versions": _versions(spans),
        "reviews": _review_windows(project_ids, since),
        "project_metrics": _project_metrics(spans, now, excluded_traces["total"], trend_from=trend_from, trend_to=trend_to),
    }
    low, excluded = _effort_map()
    found, insufficient = insights_rules.evaluate(metrics, low, excluded)
    dismissed = _decisions()
    suggestions = []
    for suggestion in found:
        decision = dismissed.get(suggestion["id"])
        baseline = decision.get("sample_spans") if isinstance(decision, dict) else None
        hidden = _int(baseline) and suggestion["sample"]["spans"] < 2 * baseline
        if hidden and not include_dismissed:
            continue
        suggestions.append(dict(suggestion, dismissed=hidden))
    return dict(
        metrics,
        generated_at=now, since=since,
        sample={"spans": len(spans), "sessions": len({(s["project_id"], s["session_id"]) for s in spans}),
                "projects": len({s["project_id"] for s in spans})},
        suggestions=suggestions, insufficient=insufficient,
        excluded_traces=excluded_traces,
    )


def dismiss(suggestion_id, now=None):
    """Record the user's dismissal of a current suggestion; it returns once its sample doubles.

    Always measured over every bound project: a suggestion's id does not depend on scope, so a
    baseline taken from a narrower report would make it reappear in the first wider one. Dismissing
    a hidden suggestion again resets its baseline to the current sample.
    """
    if not isinstance(suggestion_id, str) or not _SUGGESTION_ID.match(suggestion_id):
        raise UsageError("not a suggestion id: {}".format(suggestion_id), hint="Copy the id from `devteam insights report`.")
    now = int(time.time() if now is None else now)
    current = {s["id"]: s for s in report(include_dismissed=True, now=now)["suggestions"]}
    if suggestion_id not in current:
        raise UsageError(
            "no current suggestion has id {}".format(suggestion_id),
            hint="Run `devteam insights report` and copy an id from its suggestions.",
        )
    path = decisions_path()
    jsonio.ensure_dir(path.parent)
    # A lock names a pid, so it is machine-local (the store's `locks/`), never beside the portable record.
    with lock.store_lock("insights-decisions"):
        data = jsonio.read_json(path, default={"schema": DECISIONS_SCHEMA, "dismissed": {}})
        if not isinstance(data, dict) or not isinstance(data.get("dismissed", {}), dict):
            raise UsageError("{} is not a decisions record".format(path), hint="Fix or move the file by hand.")
        data.setdefault("schema", DECISIONS_SCHEMA)
        data.setdefault("dismissed", {})[suggestion_id] = {
            "dismissed_at": now, "sample_spans": current[suggestion_id]["sample"]["spans"],
        }
        jsonio.write_json_atomic(path, data)
    return {"dismissed": suggestion_id, "sample_spans": current[suggestion_id]["sample"]["spans"]}
