"""Per-run metrics from Claude Code transcripts (main session plus its subagent files)."""

from __future__ import annotations

import datetime
import json
import re
from pathlib import Path

# USD per million tokens at API list prices, as recorded in docs/development/plan-agent-token-cost.md.
PRICES = {
    "sonnet": {"input": 2.0, "write_5m": 2.5, "write_1h": 4.0, "read": 0.2, "output": 10.0},
    "opus": {"input": 4.0, "write_5m": 5.0, "write_1h": 8.0, "read": 0.4, "output": 20.0},
    "haiku": {"input": 1.0, "write_5m": 1.25, "write_1h": 2.0, "read": 0.1, "output": 5.0},
}
TTL_SECONDS = 300
MAIN_SPAN = "main"

_SKILL_PATH_RE = re.compile(r"(?:^|[/\s'\"])([a-z0-9][a-z0-9-]*)/SKILL\.md")


def price_family(model):
    text = (model or "").lower()
    for family in PRICES:
        if family in text:
            return family
    return None


def read_jsonl(path):
    rows = []
    with open(str(path), encoding="utf-8") as handle:
        for line in handle:
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if isinstance(row, dict):
                rows.append(row)
    return rows


def _timestamp(value):
    try:
        return datetime.datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()
    except (AttributeError, ValueError):
        return None


def requests_of(rows):
    """One dict per API request. A message is written once per content block, with the same id."""
    by_id, order = {}, []
    for row in rows:
        message = row.get("message")
        if row.get("type") != "assistant" or not isinstance(message, dict):
            continue
        usage = message.get("usage")
        if not isinstance(usage, dict) or message.get("model") == "<synthetic>":
            continue
        key = message.get("id") or row.get("uuid")
        creation = usage.get("cache_creation") or {}
        written = int(usage.get("cache_creation_input_tokens") or 0)
        write_1h = int(creation.get("ephemeral_1h_input_tokens") or 0)
        request = {
            "model": message.get("model"),
            "at": _timestamp(row.get("timestamp")),
            "input": int(usage.get("input_tokens") or 0),
            "write_5m": max(written - write_1h, 0),
            "write_1h": write_1h,
            "read": int(usage.get("cache_read_input_tokens") or 0),
            "output": int(usage.get("output_tokens") or 0),
        }
        if key in by_id:
            request["at"] = by_id[key]["at"]
            request["output"] = max(request["output"], by_id[key]["output"])
        else:
            order.append(key)
        by_id[key] = request
    return [by_id[key] for key in order]


def prompt_tokens(request):
    return request["input"] + request["write_5m"] + request["write_1h"] + request["read"]


def request_cost(request):
    # An unknown model is priced at the most expensive family, never at zero.
    rates = PRICES[price_family(request["model"]) or "opus"]
    return sum(request[key] * rates[key] for key in rates) / 1e6


def cold_first_cost(requests):
    """Span cost with the first request's cache reads repriced as writes.

    Back-to-back runs share a warm server-side prefix, so the raw cost of a run depends on what
    ran just before it. This figure does not.
    """
    if not requests:
        return 0.0
    first = dict(requests[0])
    first["write_5m"] += first["read"]
    first["read"] = 0
    return request_cost(first) + sum(request_cost(item) for item in requests[1:])


def count_rewrites(requests):
    """Requests that re-wrote most of the previous prompt after the cache TTL had passed."""
    count = 0
    for previous, current in zip(requests, requests[1:]):
        if previous["at"] is None or current["at"] is None:
            continue
        expired = current["at"] - previous["at"] > TTL_SECONDS
        if expired and current["read"] < prompt_tokens(previous) / 2:
            count += 1
    return count


def skill_loads(rows):
    """``(loaded names, failed load count)`` over Skill calls, Reads and shell reads of SKILL.md."""
    pending, loaded, failed = {}, set(), 0
    for row in rows:
        content = (row.get("message") or {}).get("content") if isinstance(row.get("message"), dict) else None
        if not isinstance(content, list):
            continue
        for block in content:
            if not isinstance(block, dict):
                continue
            if block.get("type") == "tool_use":
                data = block.get("input") or {}
                name = block.get("name")
                if name == "Skill":
                    skill = str(data.get("skill") or "").split(":")[-1]
                    names = {skill} if skill else set()
                elif name == "Read":
                    names = set(_SKILL_PATH_RE.findall(str(data.get("file_path") or "")))
                elif name == "Bash":
                    names = set(_SKILL_PATH_RE.findall(str(data.get("command") or "")))
                else:
                    continue
                if names:
                    pending[block.get("id")] = names
            elif block.get("type") == "tool_result":
                names = pending.pop(block.get("tool_use_id"), None)
                if not names:
                    continue
                if block.get("is_error"):
                    failed += 1
                else:
                    loaded |= names
    return loaded, failed


def tool_uses(rows, name):
    found = {}
    for row in rows:
        content = (row.get("message") or {}).get("content") if isinstance(row.get("message"), dict) else None
        for block in content if isinstance(content, list) else []:
            if isinstance(block, dict) and block.get("type") == "tool_use" and block.get("name") in name:
                found[block.get("id")] = block.get("input") or {}
    return list(found.values())


def final_text(rows):
    text = ""
    for row in rows:
        if row.get("type") != "assistant":
            continue
        content = (row.get("message") or {}).get("content")
        parts = [b.get("text", "") for b in content if isinstance(b, dict) and b.get("type") == "text"] \
            if isinstance(content, list) else []
        joined = "\n".join(part for part in parts if part.strip())
        if joined:
            text = joined
    return text


def span_metrics(agent, rows):
    requests = requests_of(rows)
    loaded, failed = skill_loads(rows)
    return {
        "agent": agent,
        "models": sorted({item["model"] for item in requests if item["model"]}),
        "turns": len(requests),
        "first_request_tokens": prompt_tokens(requests[0]) if requests else 0,
        "input": sum(item["input"] for item in requests),
        "cache_write": sum(item["write_5m"] + item["write_1h"] for item in requests),
        "cache_read": sum(item["read"] for item in requests),
        "output": sum(item["output"] for item in requests),
        "rewrites": count_rewrites(requests),
        "cost_usd": sum(request_cost(item) for item in requests),
        "cost_cold_usd": cold_first_cost(requests),
        "unpriced_models": sorted({str(i["model"]) for i in requests if price_family(i["model"]) is None}),
        "skills_loaded": sorted(loaded),
        "skill_loads_failed": failed,
    }


def collect_session(projects_root, session_id):
    """``(spans, texts)`` for one session, or ``None`` when its transcript cannot be found."""
    mains = sorted(Path(projects_root).glob("*/{}.jsonl".format(session_id)))
    if not mains:
        return None
    main_rows = read_jsonl(mains[0])
    spans = [span_metrics(MAIN_SPAN, main_rows)]
    texts = [final_text(main_rows)]
    messages_sent = len(tool_uses(main_rows, {"SendMessage"}))
    for path in sorted((mains[0].parent / session_id).glob("**/agent-*.jsonl")):
        agent = "unknown"
        meta = path.with_name(path.stem + ".meta.json")
        if meta.exists():
            try:
                agent = json.loads(meta.read_text(encoding="utf-8")).get("agentType") or agent
            except ValueError:
                pass
        rows = read_jsonl(path)
        spans.append(span_metrics(agent, rows))
        texts.append(final_text(rows))
        messages_sent += len(tool_uses(rows, {"SendMessage"}))
    return spans, texts, messages_sent


def summarize(spans, messages_sent, required_skills):
    subagents = [span for span in spans if span["agent"] != MAIN_SPAN]
    by_type = {}
    for span in subagents:
        by_type[span["agent"]] = by_type.get(span["agent"], 0) + 1
    loaded = set()
    for span in spans:
        loaded |= set(span["skills_loaded"])
    required = sorted(set(required_skills))

    def total(key):
        return sum(span[key] for span in spans)

    firsts = sorted(span["first_request_tokens"] for span in subagents if span["turns"])
    return {
        "spans": len(spans),
        "subagent_spans": len(subagents),
        "agents": by_type,
        "cost_usd": round(total("cost_usd"), 4),
        "cost_cold_usd": round(total("cost_cold_usd"), 4),
        "subagent_cost_usd": round(sum(span["cost_usd"] for span in subagents), 4),
        "first_request_tokens": _median(firsts),
        "input": total("input"),
        "cache_write": total("cache_write"),
        "cache_read": total("cache_read"),
        "output": total("output"),
        "turns": total("turns"),
        "rewrites": total("rewrites"),
        "skill_loads_failed": total("skill_loads_failed"),
        "skills_loaded": sorted(loaded),
        "required_skills": required,
        "skill_compliance": (len(loaded & set(required)) / len(required)) if required else None,
        "rework": sum(count - 1 for count in by_type.values()) + messages_sent,
    }


def _median(values):
    if not values:
        return 0
    middle = len(values) // 2
    return values[middle] if len(values) % 2 else (values[middle - 1] + values[middle]) / 2
