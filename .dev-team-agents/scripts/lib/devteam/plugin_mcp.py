"""The MCP servers plugins declare, written into every bound provider's config (ADR-0075).

A plugin manifest may carry one ``mcp`` object. While the plugin is enabled in a project, this
module makes each bound provider's MCP config hold that server; once it is disabled, or the
project is unbound, the entry goes. It is the one writer for all three providers, so the
delegated providers cannot drift from Claude.

What counts as ours, per file:

* ``.mcp.json`` (Claude) and ``.opencode/opencode.json`` (opencode): an entry under a plugin's
  server name whose environment carries ``MARKER_ENV`` set to that server name. opencode rejects
  unknown keys, so the marker lives in the one free-form map both schemas allow. A same-named
  entry without it is the user's, whatever its command, and is left alone.
* ``.codex/config.toml`` (Codex): only the fenced block between ``BLOCK_START`` and
  ``BLOCK_END``. A ``[mcp_servers.<server>]`` table outside it wins.

Every other key and line in those files is kept. A file that is not plain JSON is reported and
never rewritten. A file bind created only for these entries is left behind, emptied, on unbind:
nothing records that bind created it, and the No-Destruction Rule does not guess. The writes here
take the ``plugin-mcp`` lock; the delegated installers that bind runs first write the same opencode
and Codex files without it, so a ``plugin enable`` racing a ``sync`` can lose an entry until the
next reconcile writes it again. Nothing here raises past the public functions for a file problem: each one
comes back in ``problems`` and the caller decides what to say.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from . import jsonio, plugins as plugins_module
from .errors import DevteamError
from .lock import store_lock
from .providers import ALL_PROVIDERS

CLAUDE_FILE = ".mcp.json"
OPENCODE_FILE = ".opencode/opencode.json"
CODEX_FILE = ".codex/config.toml"

BLOCK_START = "# >>> devteam plugin mcp (written by devteam bind; edits inside are replaced)"
BLOCK_END = "# <<< devteam plugin mcp"

OPENCODE_SCHEMA_URL = "https://opencode.ai/config.json"

LOCK_NAME = "plugin-mcp"

#: Set in the environment of every JSON entry this module writes; the ownership marker.
MARKER_ENV = "DEVTEAM_PLUGIN"

NOT_UTF8 = "not UTF-8 text, left untouched"


# ── what the plugins declare ───────────────────────────────────────────────────


def declared(plugins):
    """``{server: mcp}`` for every shipped plugin that declares a server, enabled or not."""
    return {
        plugin.manifest["mcp"]["server"]: plugin.manifest["mcp"]
        for plugin in plugins.values()
        if plugin.manifest.get("mcp")
    }


def wanted(project_root, plugins):
    """``{server: mcp}`` for the plugins enabled in this project."""
    found = {}
    for plugin in plugins.values():
        mcp = plugin.manifest.get("mcp")
        if not mcp:
            continue
        try:
            enabled = plugins_module.effective_settings(project_root, plugin)["enabled"]
        except Exception:  # an unreadable settings file reads as disabled; doctor reports it
            enabled = False
        if enabled:
            found[mcp["server"]] = mcp
    return found


# ── per-provider entries ───────────────────────────────────────────────────────


def _env(mcp):
    env = dict(mcp.get("env", {}))
    env[MARKER_ENV] = mcp["server"]
    return env


def _marked(entry, key, mcp):
    env = entry.get(key) if isinstance(entry, dict) else None
    return isinstance(env, dict) and env.get(MARKER_ENV) == mcp["server"]


def _claude_entry(mcp):
    return {"type": "stdio", "command": mcp["command"], "args": list(mcp.get("args", [])), "env": _env(mcp)}


def _claude_is_ours(entry, mcp):
    return _marked(entry, "env", mcp)


def _opencode_entry(mcp):
    return {
        "type": "local",
        "command": [mcp["command"]] + list(mcp.get("args", [])),
        "environment": _env(mcp),
        # Keeps the server's tools on opencode's native tool list (CodeGraph's own installer does too).
        "codemode": False,
    }


def _opencode_is_ours(entry, mcp):
    return _marked(entry, "environment", mcp)


def _read_json(path):
    """``(data, error)``: the parsed object, or why the file must not be rewritten."""
    if not path.exists():
        return None, None
    try:
        raw = path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return None, NOT_UTF8
    except OSError as exc:
        return None, str(exc)
    if not raw.strip():
        return None, None
    try:
        data = json.loads(raw)
    except ValueError:
        return None, "not plain JSON (comments or trailing commas?), left untouched"
    if not isinstance(data, dict):
        return None, "does not hold a JSON object, left untouched"
    return data, None


def _write(project_root, path, payload):
    """Write ``payload`` atomically, refusing a path a committed symlink moves out of the project."""
    from .bind import require_inside  # bind imports this module; a top-level import would cycle

    require_inside(path, project_root, what="MCP config")
    jsonio.write_bytes_atomic(path, payload, mode=jsonio.PROJECT_FILE_MODE, dir_mode=None)


def _write_json(project_root, path, data):
    _write(project_root, path, (json.dumps(data, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))


def _reconcile_json(project_root, rel, servers_of, make_entry, is_ours, seed, want, managed):
    """Shared body of the two JSON providers. ``servers_of(data, create)`` returns the dict that
    maps server names to entries (or None when absent and ``create`` is false)."""
    path = Path(project_root) / rel
    data, error = _read_json(path)
    if error:
        # Silent when nothing of ours could be in it: an unbind of a project whose JSONC
        # config never held a plugin server has nothing to report.
        try:
            raw = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            raw = ""
        relevant = bool(want) or any(name in raw for name in managed)
        return [], [{"file": rel, "error": error}] if relevant else []
    if data is None:
        if not want:
            return [], []
        data = dict(seed)
    servers = servers_of(data, bool(want))
    if servers is None:
        return [], []
    changes, problems = [], []
    for name, mcp in sorted(managed.items()):
        current = servers.get(name)
        if name in want:
            entry = make_entry(mcp)
            if current is None:
                servers[name] = entry
                changes.append({"file": rel, "server": name, "action": "added"})
            elif not is_ours(current, mcp):
                problems.append({"file": rel, "error": "'{}' is already defined there by someone else; "
                                 "left as it is".format(name)})
            elif current != entry:
                servers[name] = entry
                changes.append({"file": rel, "server": name, "action": "updated"})
        elif current is not None and is_ours(current, mcp):
            servers.pop(name)
            changes.append({"file": rel, "server": name, "action": "removed"})
    if changes:
        _write_json(project_root, path, data)
    return changes, problems


def _claude_servers(data, create):
    servers = data.get("mcpServers")
    if not isinstance(servers, dict):
        if not create:
            return None
        servers = data["mcpServers"] = {}
    return servers


def _opencode_servers(data, create):
    mcp = data.get("mcp")
    if not isinstance(mcp, dict):
        if not create:
            return None
        mcp = data["mcp"] = {}
    servers = mcp.get("servers")
    if not isinstance(servers, dict):
        if not create:
            return None
        servers = mcp["servers"] = {}
    return servers


def _reconcile_claude(project_root, want, managed):
    return _reconcile_json(project_root, CLAUDE_FILE, _claude_servers, _claude_entry, _claude_is_ours,
                           {}, want, managed)


def _reconcile_opencode(project_root, want, managed):
    return _reconcile_json(project_root, OPENCODE_FILE, _opencode_servers, _opencode_entry,
                           _opencode_is_ours, {"$schema": OPENCODE_SCHEMA_URL}, want, managed)


# ── codex: a fenced TOML block ─────────────────────────────────────────────────


def _toml_string(value):
    # A JSON string is a valid TOML basic string for every character JSON escapes.
    return json.dumps(value, ensure_ascii=False)


def codex_block(servers):
    """The fenced block for ``servers`` (``{server: mcp}``), or ``""`` when there are none."""
    if not servers:
        return ""
    lines = [BLOCK_START]
    for name, mcp in sorted(servers.items()):
        lines.append("[mcp_servers.{}]".format(name))
        lines.append("command = {}".format(_toml_string(mcp["command"])))
        lines.append("args = [{}]".format(", ".join(_toml_string(a) for a in mcp.get("args", []))))
        if mcp.get("env"):
            lines.append("")
            lines.append("[mcp_servers.{}.env]".format(name))
            for key, value in sorted(mcp["env"].items()):
                lines.append("{} = {}".format(key, _toml_string(value)))
        lines.append("")
    lines[-1] = BLOCK_END
    return "\n".join(lines) + "\n"


class UnterminatedBlock(ValueError):
    """The start marker has no end marker: the file was edited by hand, so nothing is rewritten."""


def split_codex(text):
    """``(outside, inside)``: the file without our block, and the block's own lines.

    Raises :class:`UnterminatedBlock` when the start marker has no end marker. The writes are
    atomic, so only a hand edit produces that, and guessing where the block ends could drop
    the user's own tables.
    """
    lines = text.splitlines(keepends=True)
    outside, inside, in_block = [], [], False
    for line in lines:
        stripped = line.strip()
        if not in_block and stripped == BLOCK_START:
            in_block = True
            continue
        if in_block:
            if stripped == BLOCK_END:
                in_block = False
            else:
                inside.append(line)
            continue
        outside.append(line)
    if in_block:
        raise UnterminatedBlock(BLOCK_START)
    return "".join(outside), "".join(inside)


try:
    import tomllib as _tomllib  # Python 3.11+
except ImportError:  # pragma: no cover - 3.9 and 3.10
    _tomllib = None


def _codex_defines(outside, name):
    """True when the user's part of the file already defines ``mcp_servers.<name>``, in any form."""
    if _tomllib is not None:
        try:
            servers = _tomllib.loads(outside).get("mcp_servers")
        except _tomllib.TOMLDecodeError:
            servers = None
        else:
            return isinstance(servers, dict) and name in servers
    quoted = r"(?:{0}|\"{0}\"|'{0}')".format(re.escape(name))
    patterns = (
        r"^\s*\[\s*mcp_servers\s*\.\s*{}\s*[\].]".format(quoted),     # [mcp_servers.name] / [...name.env]
        r"^\s*mcp_servers\s*\.\s*{}\s*[.=]".format(quoted),             # mcp_servers.name.x = ...
        r"^\s*mcp_servers\s*=\s*\{{[^\n]*\b{}\s*=".format(quoted),          # mcp_servers = { name = ... }
    )
    if any(re.search(p, outside, re.MULTILINE) for p in patterns):
        return True
    # A key `name = ...` or `name.x = ...` inside a `[mcp_servers]` table.
    section = re.search(r"^\s*\[\s*mcp_servers\s*\]\s*$((?:\n(?!\s*\[).*)*)", outside, re.MULTILINE)
    return bool(section and re.search(r"^\s*{}\s*[.=]".format(quoted), section.group(1), re.MULTILINE))


def _codex_invalid(outside):
    """True when tomllib is available and the user's part of the file is not valid TOML."""
    if _tomllib is None or not outside.strip():
        return False
    try:
        _tomllib.loads(outside)
    except _tomllib.TOMLDecodeError:
        return True
    return False


def _codex_block_servers(inside):
    return set(re.findall(r"^\[mcp_servers\.([a-z][a-z0-9-]*)\]\s*$", inside, re.MULTILINE))


def _reconcile_codex(project_root, want, managed):
    del managed  # the block is ours whole; nothing outside it is ever a candidate
    path = Path(project_root) / CODEX_FILE
    try:
        text = path.read_text(encoding="utf-8") if path.exists() else None
    except UnicodeDecodeError:
        relevant = bool(want) or BLOCK_START.encode("utf-8") in path.read_bytes()
        return [], [{"file": CODEX_FILE, "error": NOT_UTF8}] if relevant else []
    except OSError as exc:
        return [], [{"file": CODEX_FILE, "error": str(exc)}]
    try:
        outside, inside = split_codex(text or "")
    except UnterminatedBlock:
        return [], [{"file": CODEX_FILE, "error": "the devteam block has no end marker ({}); left as it is "
                     "— restore the marker or remove the block by hand".format(BLOCK_END)}]
    if text is not None and BLOCK_START not in text and not want:
        return [], []
    if want and _codex_invalid(outside):
        return [], [{"file": CODEX_FILE, "error": "not valid TOML, left untouched"}]
    problems, keep = [], {}
    for name, mcp in sorted(want.items()):
        if _codex_defines(outside, name):
            problems.append({"file": CODEX_FILE, "error": "[mcp_servers.{}] is already defined outside the "
                             "devteam block; left as it is".format(name)})
            continue
        keep[name] = mcp
    block = codex_block(keep)
    if text is None and not block:
        return [], problems
    body = outside.rstrip("\n")
    if block:
        new_text = (body + "\n\n" if body else "") + block
    else:
        new_text = body + "\n" if body else ""
    if new_text == text:
        return [], problems
    before, after = _codex_block_servers(inside), set(keep)
    changes = [{"file": CODEX_FILE, "server": n, "action": "added"} for n in sorted(after - before)]
    changes += [{"file": CODEX_FILE, "server": n, "action": "removed"} for n in sorted(before - after)]
    changes += [{"file": CODEX_FILE, "server": n, "action": "updated"} for n in sorted(after & before)]
    _write(project_root, path, new_text.encode("utf-8"))
    return changes, problems


#: One entry per provider in ``ALL_PROVIDERS``; a test fails when a provider has none.
RECONCILERS = {
    "claude": _reconcile_claude,
    "opencode": _reconcile_opencode,
    "codex": _reconcile_codex,
}
FILES = {"claude": CLAUDE_FILE, "opencode": OPENCODE_FILE, "codex": CODEX_FILE}


# ── public entry points ────────────────────────────────────────────────────────


def reconcile(project_root, selected, plugins, want=None):
    """Make each provider in ``selected`` hold exactly the enabled plugins' servers.

    ``want`` overrides the enabled set (``{}`` on unbind). Providers outside ``selected`` are not
    touched. Returns ``{"changes": [...], "problems": [...]}``, each item carrying ``provider``.
    """
    managed = declared(plugins)
    if not managed:
        return {"changes": [], "problems": []}
    if want is None:
        want = wanted(project_root, plugins)
    changes, problems = [], []
    with store_lock(LOCK_NAME):
        for provider in ALL_PROVIDERS:
            if provider not in selected:
                continue
            try:
                done, failed = RECONCILERS[provider](project_root, want, managed)
            except (OSError, DevteamError) as exc:
                done, failed = [], [{"file": FILES[provider], "error": getattr(exc, "message", None) or str(exc)}]
            changes.extend(dict(item, provider=provider) for item in done)
            problems.extend(dict(item, provider=provider) for item in failed)
    return {"changes": changes, "problems": problems}


def bound_providers(project_id):
    """The providers the last bind of ``project_id`` wired: one source for enable, disable and doctor."""
    from .bind import read_manifest  # bind imports this module; a top-level import would cycle

    return list(read_manifest(project_id).get("providers") or ()) if project_id else []


def remove_all(project_root, selected, plugins):
    """Take every plugin server out of the bound providers' configs (unbind)."""
    return reconcile(project_root, selected, plugins, want={})


def missing(project_root, selected, plugins):
    """``[{provider, file, server, blocked}]`` for enabled plugin servers a bound provider lacks.

    ``blocked`` is true when the provider's file already defines the server itself, so a sync
    cannot add ours; doctor says so instead of suggesting one.
    """
    want = wanted(project_root, plugins)
    found = []
    root = Path(project_root)
    for provider in ALL_PROVIDERS:
        if provider not in selected:
            continue
        rel = FILES[provider]
        for name, mcp in sorted(want.items()):
            state = _entry_state(provider, root / rel, name, mcp)
            if state != "ours":
                found.append({"provider": provider, "file": rel, "server": name, "blocked": state == "theirs"})
    return found


def _entry_state(provider, path, name, mcp):
    """``ours``, ``theirs`` (a same-named entry someone else wrote) or ``absent``."""
    if provider == "codex":
        try:
            outside, inside = split_codex(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, UnterminatedBlock):
            return "absent"
        if name in _codex_block_servers(inside):
            return "ours"
        return "theirs" if _codex_defines(outside, name) else "absent"
    data, error = _read_json(path)
    if error or data is None:
        return "absent"
    servers = _claude_servers(data, False) if provider == "claude" else _opencode_servers(data, False)
    if servers is None or servers.get(name) is None:
        return "absent"
    check = _claude_is_ours if provider == "claude" else _opencode_is_ours
    return "ours" if check(servers.get(name), mcp) else "theirs"


def describe(item):
    """One line for a change or a problem."""
    if "error" in item:
        return "{} ({}): {}".format(item["file"], item["provider"], item["error"])
    return "{} ({}): MCP server '{}' {}".format(item["file"], item["provider"], item["server"], item["action"])
