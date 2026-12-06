"""Offline API-list pricing and lossless cost aggregation for execution traces.

Prices are estimates, never subscription invoices.  Values stay Decimal until the JSON boundary.
"""
from __future__ import annotations

import datetime
from decimal import Decimal, InvalidOperation
import json
import os
from . import usage as token_usage

_KEYS = ("input", "output", "cache_read", "cache_write")
MAX_USAGE_SEGMENTS = 1000
MAX_TOKENS = token_usage.MAX_TOKENS
MAX_CACHE_BYTES = 32 * 1024 * 1024
MAX_PRICE_TIERS = 64
SOURCE = "models.dev_cache"
_CACHE = {"path": None, "mtime": None, "data": None}

def _tokens(value):
    return {key: value.get(key, 0) for key in _KEYS} if token_usage.valid(value) else dict.fromkeys(_KEYS, 0)


def _has_invalid_tokens(value):
    """Whether a supplied usage object contains a token value outside our safe boundary."""
    return isinstance(value, dict) and not token_usage.valid(value)

def _string(value):
    value = value.normalize() if value else Decimal(0)
    return format(value, "f")

def _rate(value):
    """A bounded non-negative USD/MTok Decimal, or ``None`` for untrusted catalog data."""
    if isinstance(value, bool) or not isinstance(value, (str, int, float)):
        return None
    text = str(value)
    if len(text) > 40:
        return None
    try:
        result = Decimal(text)
    except InvalidOperation:
        return None
    if not result.is_finite() or result < 0 or result > Decimal("1000000000"):
        return None
    return result

def _models_cache(path):
    """Read one bounded models.dev cache once per mtime; a changed source invalidates it."""
    try:
        mtime = os.path.getmtime(path)
        if os.path.getsize(path) > MAX_CACHE_BYTES:
            return None, None
    except OSError:
        return None, None
    if _CACHE["path"] != path or _CACHE["mtime"] != mtime:
        try:
            with open(path, "rb") as handle:
                raw = handle.read(MAX_CACHE_BYTES + 1)
            if len(raw) > MAX_CACHE_BYTES:
                return None, None
            data = json.loads(raw.decode("utf-8"))
        except (OSError, UnicodeError, ValueError, RecursionError):
            return None, None
        _CACHE.update(path=path, mtime=mtime, data=data)
    return _CACHE["data"], datetime.datetime.fromtimestamp(mtime, datetime.timezone.utc).date().isoformat()

def snapshot(provider, model, context_tier=None):
    if not isinstance(provider, str) or not isinstance(model, str):
        return None
    normalized = model.lower().split("/", 1)[-1]
    # OpenCode persists models.dev data locally. It is only consulted at capture time; a resulting
    # snapshot freezes its rates, while unreadable/foreign cache content simply remains unknown.
    aliases = {"claude": "anthropic", "codex": "openai"}
    qualified = model if "/" in model else "{}/{}".format(aliases.get(provider, provider), model)
    if "/" in qualified and all(part and part.replace("-", "").replace("_", "").replace(".", "").isalnum() for part in qualified.split("/", 1)):
        source_provider, source_model = qualified.split("/", 1)
        cache = os.path.join(os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache"), "opencode", "models.json")
        try:
            data, as_of = _models_cache(cache)
            if isinstance(data, dict):
                providers = data.get(source_provider)
                models = providers.get("models") if isinstance(providers, dict) else None
                item = models.get(source_model) if isinstance(models, dict) else None
                if not isinstance(item, dict):
                    return None
                pricing = item.get("cost") or item.get("pricing")
                context = context_tier or 0
                tiers = item.get("tiers")
                if isinstance(tiers, list) and len(tiers) > MAX_PRICE_TIERS:
                    return None
                best_tier = None
                for tier in tiers if isinstance(tiers, list) else []:
                    threshold = ((tier.get("tier") or {}).get("size")) if isinstance(tier, dict) else None
                    if isinstance(threshold, int) and context >= threshold and (best_tier is None or threshold > best_tier[0]):
                        best_tier = (threshold, tier)
                if best_tier is not None:
                    threshold, tier = best_tier
                    tier_rates = tier.get("cost") if isinstance(tier.get("cost"), dict) else tier
                    if isinstance(tier_rates, dict):
                        pricing = tier_rates
                        context_tier = threshold
                if isinstance(pricing, dict) and all(_rate(pricing.get(k)) is not None for k in ("input", "output")):
                    rates = {"input": str(pricing["input"]), "output": str(pricing["output"])}
                    for old, new in (("cache_read", "cache_read"), ("cacheRead", "cache_read"), ("cache_write", "cache_write"), ("cacheWrite", "cache_write")):
                        if _rate(pricing.get(old)) is not None:
                            rates[new] = str(pricing[old])
                    return {"currency": "USD", "per_million": rates, "source": SOURCE, "as_of": as_of, "context_tier": context_tier}
        except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError):
            pass
    return None

def segments(provider, model, value, supplied=None, capture=False):
    raw = supplied if isinstance(supplied, list) and supplied else [{"provider": provider, "model": model, "usage": value}]
    out = []
    truncated = len(raw) > MAX_USAGE_SEGMENTS
    for item in raw[:MAX_USAGE_SEGMENTS]:
        if not isinstance(item, dict):
            continue
        item_provider = item.get("provider") if isinstance(item.get("provider"), str) else provider
        item_model = item.get("model") if "model" in item else model
        if not isinstance(item_model, str):
            item_model = None
        item_usage = _tokens(item.get("usage") if isinstance(item.get("usage"), dict) else item)
        entry = {"provider": item_provider, "model": item_model, "usage": item_usage}
        if item.get("incomplete") is True or _has_invalid_tokens(item.get("usage") if isinstance(item.get("usage"), dict) else item):
            entry["incomplete"] = True
        existing = item.get("price_snapshot") if isinstance(item.get("price_snapshot"), dict) else None
        if existing is not None:
            entry["price_snapshot"] = existing
        elif capture:
            tier = item.get("context_tier") if isinstance(item.get("context_tier"), int) else item_usage["input"] + item_usage["cache_read"] + item_usage["cache_write"]
            price = snapshot(item_provider, item_model, tier)
            if price is not None:
                entry["price_snapshot"] = price
        if isinstance(item.get("context_tier"), (str, int)) and not isinstance(item.get("context_tier"), bool):
            entry["context_tier"] = item["context_tier"]
        out.append(entry)
    # A provider aggregate can include messages whose provider/model was unavailable. Preserve
    # that unpriceable remainder rather than silently turning a partial activity into known.
    aggregate = _tokens(value)
    covered = {key: sum(part["usage"][key] for part in out) for key in _KEYS}
    remainder = {key: max(aggregate[key] - covered[key], 0) for key in _KEYS}
    if supplied and any(remainder.values()):
        out.append({"provider": provider, "model": None, "usage": remainder})
    if supplied and truncated:
        out.append({"provider": provider, "model": None, "usage": dict.fromkeys(_KEYS, 0), "incomplete": True})
    return out

def _segment_cost(segment, legacy=False):
    usage = _tokens(segment.get("usage"))
    total = sum(usage.values())
    snap = segment.get("price_snapshot") if isinstance(segment.get("price_snapshot"), dict) else None
    basis = "legacy_current_catalog" if legacy else ("snapshot" if snap else "unavailable")
    if segment.get("incomplete") is True:
        return {"provider": segment.get("provider"), "model": segment.get("model"), "tokens": total, "total_tokens": total, "cache_read_tokens": usage["cache_read"], "priced_tokens": 0,
                "known_usd": None, "state": "unknown", "basis": basis, "source": None, "as_of": None}
    if snap is None and legacy:
        snap = snapshot(segment.get("provider"), segment.get("model"), segment.get("context_tier"))
    rates = snap.get("per_million") if isinstance(snap, dict) else None
    if not isinstance(rates, dict):
        return {"provider": segment.get("provider"), "model": segment.get("model"), "tokens": total, "total_tokens": total, "cache_read_tokens": usage["cache_read"], "priced_tokens": 0,
                "known_usd": None, "state": "unknown", "basis": basis, "source": None, "as_of": None}
    try:
        resolved = {k: _rate(rates.get(k)) for k in _KEYS}
        priced = [k for k in _KEYS if usage[k] and resolved[k] is not None]
        missing = [k for k in _KEYS if usage[k] and resolved[k] is None]
        amount = sum((Decimal(usage[k]) * resolved[k] / Decimal(1000000) for k in priced), Decimal(0))
    except (InvalidOperation, KeyError, TypeError):
        return {"provider": segment.get("provider"), "model": segment.get("model"), "tokens": total, "total_tokens": total, "cache_read_tokens": usage["cache_read"], "priced_tokens": 0,
                "known_usd": None, "state": "unknown", "basis": basis, "source": None, "as_of": None}
    if not priced:
        return {"provider": segment.get("provider"), "model": segment.get("model"), "tokens": total, "total_tokens": total, "cache_read_tokens": usage["cache_read"], "priced_tokens": 0,
                "known_usd": None, "state": "unknown", "basis": basis, "source": None, "as_of": None}
    result = {"provider": segment.get("provider"), "model": segment.get("model"), "tokens": total, "total_tokens": total, "cache_read_tokens": usage["cache_read"], "priced_tokens": sum(usage[k] for k in priced),
            "known_usd": _string(amount), "state": "partial" if missing else "known", "basis": basis,
            "source": snap.get("source"), "as_of": snap.get("as_of")}
    if usage["cache_read"] and resolved["input"] is not None and resolved["cache_read"] is not None:
        cache_saved = Decimal(usage["cache_read"]) * (resolved["input"] - resolved["cache_read"]) / Decimal(1000000)
        result["cache_savings_usd"] = _string(cache_saved)
    return result

def cost(value, provider=None):
    """Return a JSON-safe cost object; legacy traces use today's bundled catalogue without writes."""
    segments_value = value.get("usage_segments") if isinstance(value, dict) else None
    usage = value.get("usage") if isinstance(value, dict) else None
    if not isinstance(segments_value, list) and not isinstance(usage, dict):
        return {"known_usd": None, "state": "unknown", "priced_tokens": 0, "total_tokens": 0,
                "basis": "unavailable", "model_costs": []}
    legacy = not isinstance(segments_value, list)
    entries = segments(provider or (value.get("provider") if isinstance(value, dict) else None), value.get("model") if isinstance(value, dict) else None, usage, segments_value)
    if not entries and isinstance(usage, dict):
        entries = segments(provider, value.get("model") if isinstance(value, dict) else None, usage)
    parts = [_segment_cost(entry, legacy) for entry in entries]
    total_tokens = token_usage.safe_sum(part["tokens"] for part in parts)
    known = [part for part in parts if part["known_usd"] is not None]
    amount = sum((Decimal(part["known_usd"]) for part in known), Decimal(0))
    state = "unknown" if not known else ("known" if len(known) == len(parts) and all(part["state"] == "known" for part in known) else "partial")
    if total_tokens is None and state == "known":
        state = "partial"
    basis = "unavailable" if state == "unknown" else ("snapshot" if all(p["basis"] == "snapshot" for p in known) else "legacy_current_catalog")
    return {"known_usd": _string(amount) if known else None, "state": state, "priced_tokens": token_usage.safe_sum(p["priced_tokens"] for p in known),
            "total_tokens": total_tokens, "basis": basis, "model_costs": parts}

def combine(costs):
    costs = [item for item in costs if isinstance(item, dict)]
    known = [item for item in costs if item.get("known_usd") is not None]
    amount = sum((Decimal(item["known_usd"]) for item in known), Decimal(0))
    total = token_usage.safe_sum(item.get("total_tokens", 0) for item in costs)
    priced = token_usage.safe_sum(item.get("priced_tokens", 0) for item in costs)
    state = "unknown" if not known else ("known" if len(known) == len(costs) and all(item.get("state") == "known" for item in known) else "partial")
    if (total is None or priced is None) and state == "known":
        state = "partial"
    return {"known_usd": _string(amount) if known else None, "state": state, "priced_tokens": priced, "total_tokens": total,
            "basis": "snapshot" if known and all(item.get("basis") == "snapshot" for item in known) else ("legacy_current_catalog" if known else "unavailable")}

def _agreed(parts, key):
    """The group's shared value for ``key``; when segments disagree, the first non-null one."""
    values = [part.get(key) for part in parts if part.get(key) is not None]
    return values[0] if values else None

def group_model_costs(costs):
    """Merge per-segment ``model_costs`` into one entry per ``(provider, model)``, first-seen order.

    Sums are exact (Decimal for USD, ``safe_sum`` for tokens); ``state``/``basis`` follow ``combine``.
    ``source``/``as_of`` keep the shared value, or the first non-null when segments disagree.
    ``calls`` is the number of segments merged. ``cost()`` itself stays per-segment.
    Segments with no usable model (the unpriceable remainder) group under ``(provider, None)``;
    the desktop app's parser drops that entry on purpose, so it never reaches the model table.
    """
    groups = {}
    for part in costs if isinstance(costs, list) else []:
        if isinstance(part, dict):
            provider, model = part.get("provider"), part.get("model")
            key = (provider if isinstance(provider, str) else None, model if isinstance(model, str) else None)
            groups.setdefault(key, []).append(part)
    out = []
    for (provider, model), parts in groups.items():
        merged = combine(parts)
        entry = {"provider": provider, "model": model,
                 "tokens": token_usage.safe_sum(p.get("tokens", 0) for p in parts),
                 "total_tokens": merged["total_tokens"],
                 "cache_read_tokens": token_usage.safe_sum(p.get("cache_read_tokens", 0) for p in parts),
                 "priced_tokens": merged["priced_tokens"],
                 "known_usd": merged["known_usd"], "state": merged["state"], "basis": merged["basis"],
                 "source": _agreed(parts, "source"), "as_of": _agreed(parts, "as_of")}
        savings = [Decimal(p["cache_savings_usd"]) for p in parts if p.get("cache_savings_usd") is not None]
        if savings:
            entry["cache_savings_usd"] = _string(sum(savings, Decimal(0)))
        entry["calls"] = len(parts)
        out.append(entry)
    return out
