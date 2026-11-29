"""The context window a token count is measured against, per provider and model.

``stop/04-notifier.sh`` turns the size of the last request into a percentage. The
divisor is resolved here, first match wins:

1. ``preference`` — ``model_max_tokens`` set to a positive integer. ``0``, ``null`` and
   an absent key mean *auto*; ``200000`` is an explicit value like any other.
2. ``provider`` — the window the provider itself reported (Codex writes
   ``model_context_window`` into its rollout).
3. ``opencode`` — the models.dev cache opencode keeps (``limit.input``, else
   ``limit.context``) for a ``<provider>/<model>`` id.
4. ``catalog`` — ``scripts/lib/model-context.json``, longest matching prefix. Claude
   Code reports only the model id, so its models live there.
5. ``fallback`` — the catalog's ``fallback`` (the pre-catalog default).

Standard library only, and no I/O beyond the two JSON files: it runs inside the one
python fork the notifier allows per Stop.
"""

import json
import os
import re

CATALOG_FILE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "model-context.json")

#: The window used when nothing else answers, and when the catalog itself is unreadable.
FALLBACK = 200000

#: Claude Code's suffix for the 1M-context variant of a model (``claude-sonnet-4-5[1m]``).
_ONE_M = re.compile(r"\[1m\]$", re.IGNORECASE)
#: Any other bracketed suffix Claude Code may append.
_SUFFIX = re.compile(r"\[[^\]]*\]$")
#: Amazon Bedrock ids: ``anthropic.claude-…``, ``us.anthropic.claude-…``, ``global.anthropic.claude-…``.
_BEDROCK = re.compile(r"^(?:[a-z-]{2,8}\.)?anthropic\.")
#: What a model id may look like. Anything else (a control byte, a field separator) is dropped:
#: the id comes from a transcript and is printed into a ``\x1f``-separated hook line.
_MODEL_ID = re.compile(r"^[A-Za-z0-9._:/@\[\]-]{1,200}$")
#: The opencode cache is read whole; a file far past its real size is not read at all.
OPENCODE_CACHE_MAX_BYTES = 32 * 1024 * 1024


def _positive_int(value):
    if isinstance(value, bool):
        return 0
    if isinstance(value, int):
        return value if value > 0 else 0
    if isinstance(value, float) and value > 0:
        return int(value)
    if isinstance(value, str) and re.fullmatch(r"[0-9]+", value.strip()):
        return int(value.strip()) or 0
    return 0


def clean_model_id(value):
    """``value`` when it looks like a model id, else ``""``."""
    return value if isinstance(value, str) and _MODEL_ID.match(value) else ""


def explicit_preference(value):
    """The window a ``model_max_tokens`` value pins, or ``0`` when it means *auto*."""
    return _positive_int(value)


def load_catalog(path=None):
    try:
        with open(path or CATALOG_FILE, encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        return {"fallback": FALLBACK, "models": []}
    if not isinstance(data, dict):
        return {"fallback": FALLBACK, "models": []}
    rows = [
        (row["prefix"].lower(), _positive_int(row.get("tokens")))
        for row in data.get("models") or []
        if isinstance(row, dict) and isinstance(row.get("prefix"), str) and _positive_int(row.get("tokens"))
    ]
    return {"fallback": _positive_int(data.get("fallback")) or FALLBACK, "models": rows}


def _bare(model):
    """The catalog form of a model id: no ``provider/``, Bedrock or Vertex decoration."""
    name = model.strip().lower().rsplit("/", 1)[-1]
    name = _SUFFIX.sub("", name)
    name = _BEDROCK.sub("", name)
    return name.split("@", 1)[0]


def catalog_lookup(model, catalog):
    if not model:
        return 0
    if _ONE_M.search(model.strip()):
        return 1000000
    name = _bare(model)
    best, tokens = -1, 0
    for prefix, value in catalog.get("models", []):
        if name.startswith(prefix) and len(prefix) > best:
            best, tokens = len(prefix), value
    return tokens


def opencode_cache_file():
    # The XDG spec ignores a relative value; honouring one would let the project directory
    # supply its own models.json.
    base = os.environ.get("XDG_CACHE_HOME") or ""
    if not os.path.isabs(base):
        base = os.path.join(os.path.expanduser("~"), ".cache")
    return os.path.join(base, "opencode", "models.json")


def opencode_lookup(model, cache_path=None):
    """``limit.input`` (else ``limit.context``) for a ``<provider>/<model>`` id, else ``0``."""
    if not model or "/" not in model:
        return 0
    provider, _, name = model.strip().partition("/")
    path = cache_path or opencode_cache_file()
    try:
        if os.path.getsize(path) > OPENCODE_CACHE_MAX_BYTES:
            return 0
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
        limit = data[provider]["models"][name]["limit"]
    except (OSError, ValueError, KeyError, TypeError):
        return 0
    if not isinstance(limit, dict):
        return 0
    return _positive_int(limit.get("input")) or _positive_int(limit.get("context"))


def resolve(preference=None, model=None, reported=None, catalog=None, opencode_cache=None):
    """``(tokens, source)`` — see the module docstring for the order."""
    pinned = explicit_preference(preference)
    if pinned:
        return pinned, "preference"
    reported = _positive_int(reported)
    if reported:
        return reported, "provider"
    found = opencode_lookup(model, opencode_cache)
    if found:
        return found, "opencode"
    catalog = catalog if catalog is not None else load_catalog()
    found = catalog_lookup(model, catalog)
    if found:
        return found, "catalog"
    return catalog.get("fallback") or FALLBACK, "fallback"
