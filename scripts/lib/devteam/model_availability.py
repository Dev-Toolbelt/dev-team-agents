"""Provider model catalogs and ordered-priority resolution.

``tiers.json`` stores a priority list per tier and provider (a plain string is
a one-item list). This module resolves the first entry the provider's local
catalog reports as available, so a renderer never pins an agent to a model id
that is not installed on the machine.

Availability is a *catalog* check, not an auth or quota check: ``opencode
models`` lists configured models, ``codex debug models`` lists catalog slugs,
and Claude Code exposes only its three known aliases locally. When a probe
fails, or nothing in the list matches, the caller gets index 0 plus a warning
(fail-open) — an offline or partially configured machine must still install.

The catalog lookup is cached per process and can be replaced in tests with
``set_catalog``. ``DEVTEAM_MODEL_AVAILABILITY=off`` skips probing entirely.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from functools import lru_cache

from . import nocwd

CLAUDE_ALIASES = ("opus", "sonnet", "haiku")
_CODEX_PREFIX = "openai/"
_TIMEOUT_SECONDS = 5

_CATALOG_OVERRIDES = {}
_WARNED = set()


def warn(message):
    """Emit a deduplicated, provider-facing warning on stderr."""
    if message in _WARNED:
        return
    _WARNED.add(message)
    sys.stderr.write("render-provider: WARNING: {}\n".format(message))


def set_catalog(provider, models):
    """Inject a catalog for tests. ``None`` models mean "unverifiable" (no probe)."""
    _CATALOG_OVERRIDES[provider] = models
    _opencode_catalog.cache_clear()
    _codex_catalog.cache_clear()


def reset_catalogs():
    """Clear all test overrides and caches."""
    _CATALOG_OVERRIDES.clear()
    _WARNED.clear()
    _opencode_catalog.cache_clear()
    _codex_catalog.cache_clear()


def _run(argv):
    try:
        return subprocess.run(argv, capture_output=True, encoding="utf-8", env=nocwd.user_env(),
                              errors="replace", timeout=_TIMEOUT_SECONDS, check=False)
    except (OSError, subprocess.SubprocessError):
        return None


@lru_cache(maxsize=1)
def _opencode_catalog():
    if "opencode" in _CATALOG_OVERRIDES:
        return _CATALOG_OVERRIDES["opencode"]
    result = _run(["opencode", "models"])
    if result is None or result.returncode != 0:
        return None
    return {line.strip() for line in result.stdout.splitlines() if line.strip()} or None


@lru_cache(maxsize=1)
def _codex_catalog():
    if "codex" in _CATALOG_OVERRIDES:
        return _CATALOG_OVERRIDES["codex"]
    result = _run(["codex", "debug", "models"])
    if result is None or result.returncode != 0:
        return None
    try:
        data = json.loads(result.stdout)
    except (TypeError, ValueError):
        return None
    return {entry["slug"] for entry in data.get("models", [])
            if isinstance(entry, dict) and entry.get("slug")} or None


def available_models(provider):
    """Return a set of available model ids, or ``None`` when unverifiable.

    ``None`` means there is no evidence to judge availability from; the caller
    then falls back to index 0 and warns (fail-open).
    """
    if os.environ.get("DEVTEAM_MODEL_AVAILABILITY", "").lower() in ("off", "0", "false", "no"):
        return None
    if provider == "opencode":
        return _opencode_catalog()
    if provider == "codex":
        return _codex_catalog()
    if provider == "claude":
        return set(CLAUDE_ALIASES)
    return None


def normalize_priority(value):
    """Accept a string or a non-empty list of strings; return a list.

    Raises ``ValueError`` for anything else so a malformed ``tiers.json`` fails
    the render instead of silently resolving to a wrong model.
    """
    if isinstance(value, str) and value.strip():
        return [value.strip()]
    if isinstance(value, (list, tuple)) and value:
        items = [item.strip() for item in value if isinstance(item, str) and item.strip()]
        if len(items) == len(value):
            return items
    raise ValueError("model priority must be a non-empty model id or list of model ids, got {!r}".format(value))


def _catalog_key(model, provider):
    """Normalize a tier id into the form used by the provider's catalog."""
    if provider == "codex" and model.startswith(_CODEX_PREFIX):
        return model[len(_CODEX_PREFIX):]
    return model


def resolve_priority(value, provider, warn_fn=None):
    """Return the first available model id from `value`, preserving priority.

    A string (or one-item list) resolves without probing. A failed probe or an
    exhausted list falls back to index 0 with a warning (fail-open).
    """
    priority = normalize_priority(value)
    if len(priority) == 1:
        return priority[0]
    catalog = available_models(provider)
    if catalog is not None:
        for model in priority:
            if _catalog_key(model, provider) in catalog:
                return model
    emit = warn_fn or warn
    emit("no model from the {} priority list is available (probe failed or list exhausted); using index 0 '{}'".format(
        provider, priority[0]))
    return priority[0]
