"""Machine-local activation for manifests declared with ``scope: global``.

Global plugins are installed and configured once for this machine.  Their state is
then projected into every bound project by bind/sync; project records are deliberately
left untouched so an explicit global choice is the only operation that widens scope.
"""

from __future__ import annotations

from pathlib import Path

from . import jsonio, paths, plugins, registry, tools, versions
from .errors import EnvError, UsageError
from .lock import store_lock

SCHEMA = 1
SETTINGS_DIR = "global-plugin-settings"


def settings_dir():
    return paths.machine_dir() / SETTINGS_DIR


def settings_path(name):
    return settings_dir() / (name + ".json")


def settings_rel(name):
    return "data/machines/<machine>/{}{}.json".format(SETTINGS_DIR + "/", name)


def read_settings(name):
    data = jsonio.read_json(settings_path(name))
    if data is None:
        return {"enabled": False, "config": {}, "source": "none", "exists": False}
    if (not isinstance(data, dict) or data.get("schema") != SCHEMA
            or not isinstance(data.get("enabled"), bool) or not isinstance(data.get("config", {}), dict)):
        raise EnvError("{} must hold a JSON object with object config".format(settings_path(name)))
    return {"enabled": data.get("enabled") is True, "config": data.get("config", {}), "source": "global", "exists": True}


def _write(plugin, enabled, config):
    body = {"schema": SCHEMA, "enabled": bool(enabled), "config": plugins._trim(plugin, config)}
    jsonio.write_json_atomic(settings_path(plugin.name), body, mode=0o600, dir_mode=0o700)
    return body


class Context:
    def __init__(self):
        self.version = versions.resolve(None)
        self.version_dir = versions.require(self.version)
        self.plugins, self.invalid = plugins.discover(self.version_dir)
        self.root = Path.cwd()
        self.project_id = None

    def plugin(self, name):
        found = self.plugins.get(name)
        if found is None or plugins.scope_of(found) != "global":
            raise UsageError("unknown global plugin '{}'".format(name))
        return found


def build_view(ctx, plugin):
    state = read_settings(plugin.name)
    return plugins.build_view(ctx, plugin, with_status=False, state_override=state, settings_file=settings_rel(plugin.name))


def list_views(ctx):
    return [build_view(ctx, plugin) for name, plugin in sorted(ctx.plugins.items()) if plugins.scope_of(plugin) == "global"]


def install(ctx, name):
    plugin = ctx.plugin(name)
    spec = plugin.manifest.get("install")
    if spec is None:
        raise UsageError("global plugin '{}' has no managed installation".format(name))
    if spec["tool"] not in {item["name"] for item in tools.load_pins()}:
        raise EnvError("global plugin '{}' names unavailable managed tool '{}'".format(name, spec["tool"]))
    installation = tools.install([spec["tool"]], managed_only=True)
    return {"plugin": build_view(ctx, plugin), "installation": installation}


def _change(ctx, name, enabled=None, config_change=None):
    plugin = ctx.plugin(name)
    with store_lock("global-plugin-settings"):
        state = read_settings(name)
        config = dict(state["config"])
        if config_change is not None:
            config_change(config)
        wanted = state["enabled"] if enabled is None else enabled
        # An explicit disabled record must exist: it suppresses an older per-project
        # enabled setting instead of falling back to it on a later sync.
        changed = not state["exists"] or wanted != state["enabled"] or config != state["config"]
        if changed:
            _write(plugin, wanted, config)
        return {"plugin": build_view(ctx, plugin), "changed": changed, "reconciliation": reconcile_bound()}


def enable(ctx, name, force=False):
    plugin = ctx.plugin(name)
    reqs = plugins.requirements(plugin)
    if not force and not all(req["found"] for req in reqs):
        raise EnvError("cannot enable '{}': missing {}".format(name, ", ".join(r["binary"] for r in reqs if not r["found"])))
    return _change(ctx, name, enabled=True)


def disable(ctx, name):
    return _change(ctx, name, enabled=False)


def config_get(ctx, name, key=None):
    plugin = ctx.plugin(name)
    config = plugins.effective_config(plugin, read_settings(name)["config"])
    if key is None:
        return {"plugin": name, "config": config}
    if plugin.field(key) is None:
        raise UsageError("plugin '{}' has no config key '{}'".format(name, key))
    return {"plugin": name, "key": key, "value": config[key]}


def config_set(ctx, name, key, raw):
    plugin = ctx.plugin(name)
    value = plugins.coerce(plugin, key, raw)
    result = _change(ctx, name, config_change=lambda config: config.__setitem__(key, value))
    return dict(result, key=key, value=value)


def config_unset(ctx, name, key):
    plugin = ctx.plugin(name)
    if plugin.field(key) is None:
        raise UsageError("plugin '{}' has no config key '{}'".format(name, key))
    existed = key in read_settings(name)["config"]
    result = _change(ctx, name, config_change=lambda config: config.pop(key, None))
    return dict(result, key=key, removed=existed and result["changed"])


def enabled_names(available):
    """Global enabled names common to a project's resolved manifest set."""
    return {name for name, plugin in available.items() if plugins.scope_of(plugin) == "global" and read_settings(name)["enabled"]}


def declared_names():
    """Names the selected machine core declares global (for old project pins)."""
    try:
        return {name for name, plugin in Context().plugins.items() if plugins.scope_of(plugin) == "global"}
    except Exception:
        return set()


def reconcile_bound():
    """Project global selection into each bound project's managed provider files."""
    from . import bind, plugin_instructions, plugin_mcp
    selected_version = versions.resolve(None)
    report = {"applied": [], "unsupported": [], "failed": []}
    for project_id, entry in registry.entries().items():
        root = entry.get("path")
        if not root or not Path(root).is_dir():
            report["failed"].append({"project_id": project_id, "path": root, "error": "project path is unavailable"})
            continue
        try:
            manifest = bind.read_manifest(project_id)
            runtime_version = manifest.get("version")
            expected_version = versions.resolve(entry.get("pin"))
            if runtime_version != expected_version or runtime_version != selected_version:
                report["unsupported"].append({
                    "project_id": project_id, "path": root,
                    "reason": "sync this project to the selected core before applying global plugins",
                    "runtime_version": runtime_version, "selected_version": selected_version,
                })
                continue
            version = runtime_version
            available, _invalid = plugins.discover(versions.require(version))
            selected = plugin_mcp.bound_providers(project_id)
            mcp = plugin_mcp.reconcile(root, selected, available)
            instructions = plugin_instructions.reconcile(root, selected, available, project_id=project_id)
            problems = list(mcp["problems"]) + list(instructions["problems"])
            item = {"project_id": project_id, "path": root, "plugins": sorted(enabled_names(available))}
            if problems:
                report["failed"].append(dict(item, error="; ".join(str(problem) for problem in problems)))
            else:
                report["applied"].append(item)
        except Exception as exc:
            report["failed"].append({"project_id": project_id, "path": root, "error": str(exc)})
    return report


def legacy_count(ctx=None):
    """Count project-local records for global manifests; never migrates or mutates them."""
    ctx = ctx or Context()
    names = [name for name, plugin in ctx.plugins.items() if plugins.scope_of(plugin) == "global"]
    count = 0
    for entry in registry.entries().values():
        root = entry.get("path")
        if not root:
            continue
        for name in names:
            if plugins.read_settings(root, name)["exists"]:
                count += 1
    return count
