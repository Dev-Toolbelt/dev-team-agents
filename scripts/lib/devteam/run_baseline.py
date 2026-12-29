"""Move an unfinished run's protected-files baseline along with devteam's own bind (ADR-0073).

A run records its protected files before its first command step, a linked bind artifact by the
core version folder it points at, so a bind to another version would refuse every later resume.
The baseline is replaced only when the project matched it before the bind's first write and
every protected file that differs afterwards holds what the bind writes. A file the user owns
part of is compared with the bind's own writers replayed over its earlier content, in a
temporary folder. Anything else leaves the stored baseline alone, and the resume refuses as it
did before. Nothing here raises: the refresh never decides whether a bind succeeds.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from . import bind as bind_module
from . import (claude_grant, default_agent, hooks, instruction_setup, jsonio, lock, paths, permissions,
               plugin_instructions, plugin_mcp, plugins as plugins_module, prefs, project, provider_binary, providers,
               registry, shells, versions, workflow)
from .errors import ConflictError, DevteamError

#: Instruction files a bind writes its blocks into, whichever providers it has.
INSTRUCTION_FILES = ("CLAUDE.md", ".claude/CLAUDE.md", "AGENTS.md")
#: The protected files a bind merges into, per provider. The user owns part of each.
SHARED_FILES = {
    "claude": (".claude/settings.json", ".claude/settings.local.json", ".mcp.json"),
    "opencode": (".opencode/opencode.json",),
    "codex": (".codex/config.toml", ".codex/hooks.json"),
}
#: Manifest kinds an installer renders. Only the files `_rendered_ok` knows have their content
#: checked; the generated agents and command skills are accepted as the installer left them.
RENDERED_KINDS = ("delegated", "codex-hooks")
OPENCODE_PLUGIN = ".opencode/plugins/dev-team-agents.ts"
#: The command keys `install-opencode.sh` merges in from its rendered snippet; not checked.
OPENCODE_COMMAND_PREFIX = "devteam:"

#: The two writes the delegated installers append to ``AGENTS.md``, through the bound core's modules.
#: An older installer has no `append_to_file` (it uses `cat >>`) or writes no compact rule.
_AGENTS_MD = """
root, agents, template = sys.argv[1:]
banner = sys.stdin.buffer.read()
if banner:
    try:
        from devteam.plugin_instructions import append_to_file
    except ImportError:
        with open(agents, "ab") as handle:
            handle.write(banner)
    else:
        append_to_file(agents, banner.decode("utf-8"))
if template:
    try:
        from devteam.instruction_setup import sync_compact_rule
    except ImportError:
        pass
    else:
        sync_compact_rule(root, agents, template)
"""


def _covering(artifacts, path):
    """``(artifact, rest)`` of the manifest record at or above ``path``, else ``(None, None)``."""
    parts = path.split("/")
    for length in range(len(parts), 0, -1):
        found = artifacts.get("/".join(parts[:length]))
        if found is not None:
            return found, "/".join(parts[length:])
    return None, None


def _core_source(version_dir, claude_sources, artifact_path):
    """The file or folder of the core a linked or copied artifact comes from, or ``None``."""
    parts = artifact_path.split("/")
    trees = set(versions.CORE_TREES) | set(bind_module.RUNTIME_TREES)
    if len(parts) == 2 and parts[0] == project.PROJECT_DIR and parts[1] in trees:
        return version_dir / parts[1]
    return claude_sources.get(artifact_path)


def _points_into(value, version_dir):
    """False for a link that leaves the project for anywhere but the bound core version."""
    link = workflow.split_link_value(value)
    if link is None or link[1] is None or not link[1].startswith("outside:"):
        return True
    return paths.is_inside(Path(link[1][len("outside:"):]), paths.realpath_normalized(version_dir))


def _matches_core(root, path, value, version_dir, source):
    """Whether the snapshot ``value`` of ``path`` is what binding ``source`` there produces."""
    if value is None:
        here = Path(root) / path
        if not os.path.lexists(str(source)):
            return True
        # A linked folder that is now a copy is recorded file by file, not under its own name.
        return os.path.isdir(str(source)) and here.is_dir() and not paths.is_link(here)
    link = workflow.split_link_value(value)
    if link is None:
        return os.path.isfile(str(source)) and value.isalnum() and value == workflow._hash_file(str(source))
    suffix = link[1] or ""
    if suffix.startswith("outside:"):
        return suffix == "outside:" + str(paths.realpath_normalized(source))
    if suffix.startswith("sha256:"):
        return os.path.isfile(str(source)) and suffix == "sha256:" + workflow._hash_file(str(source))
    if suffix == "dir":
        # A vendored bind's relative link: it must land on the vendored copy of the same folder.
        vendored = Path(root) / project.PROJECT_DIR / source.relative_to(version_dir)
        return paths.realpath_normalized(Path(root) / path) == paths.realpath_normalized(vendored)
    return False


def _missing(source, path, after):
    """Whether the copy of ``source`` recorded under ``path`` lacks one of its files."""
    if after.get(path) is not None or not os.path.isdir(str(source)):
        return False
    for folder, dirs, files in os.walk(str(source)):
        dirs[:] = [d for d in dirs if d != "__pycache__"]
        for name in files:
            rel = os.path.relpath(os.path.join(folder, name), str(source)).replace(os.sep, "/")
            if path + "/" + rel not in after:
                return True
    return False


def _read_as(root, path, value):
    """``(ok, bytes or None)``: the content of ``path``, only if it is what the snapshot ``value`` saw."""
    full = Path(root) / path
    if value is None:
        return not os.path.lexists(str(full)), None
    link = workflow.split_link_value(value)
    digest = value
    if link is not None:
        suffix = link[1] or ""
        digest = suffix[len("sha256:"):] if suffix.startswith("sha256:") else None
        # Windows opens no link whose target is written with forward slashes.
        full = paths.realpath_normalized(full)
    try:
        data = full.read_bytes()
    except OSError:
        return False, None
    return hashlib.sha256(data).hexdigest() == digest, data


def read_shared(root, snapshot):
    """``{path: (content, real path)}`` of the files a bind merges into, as ``snapshot`` saw them."""
    root_real = paths.realpath_normalized(root)
    found = {}
    for path in set(INSTRUCTION_FILES).union(*SHARED_FILES.values()):
        ok, data = _read_as(root, path, snapshot.get(path))
        if not ok:
            continue
        real = path
        if paths.is_link(Path(root) / path):
            target = paths.realpath_normalized(Path(root) / path)
            try:
                real = target.relative_to(root_real).as_posix()
            except ValueError:
                continue  # its name would lead the replay out of its temporary folder
        found[path] = (data, real)
    return found


class _ReplayError(Exception):
    pass


def _why(exc):
    return str(exc) if isinstance(exc, _ReplayError) else type(exc).__name__


class _Quiet:
    def warn(self, message):
        pass


def _run_bound(args, cwd, stdin=b"", env=None):
    """Run code of the bound core in its own interpreter: in this process its module names resolve
    to the running release's, whose rules may differ."""
    subprocess.run([sys.executable, "-I", "-B"] + [str(a) for a in args], cwd=str(cwd), input=stdin,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=60, check=True, env=env)


def _run_script(version_dir, folder, name, *args, env=None):
    """``scripts/lib/<name>`` with the command line the installers give it, which every release
    takes. Run from ``folder``, its target's: an older script fails on a path of another drive."""
    _run_bound([version_dir / "scripts" / "lib" / name] + list(args), folder, env=env)


def _run_agents_md(version_dir, root, agents, template, banner=""):
    _run_bound(["-c", "import sys\nsys.path.insert(0, sys.argv.pop(1))\n" + _AGENTS_MD,
                version_dir / "scripts" / "lib", root, agents, template], root, banner.encode("utf-8"))


def _replay_codex_installer(root, tmp, version_dir, compact):
    """What `install-codex.sh` writes into ``hooks.json`` and, unless ``compact`` is None, ``AGENTS.md``."""
    target = tmp / providers.CODEX_HOOKS_FILE
    target.parent.mkdir(parents=True, exist_ok=True)
    # The merger looks up bash on PATH and skips only the folder it writes in, here the temp one
    # (before 2.61.0, nothing): the project's own folders go, as the installer skips them.
    env = provider_binary.with_filtered_path(os.environ, avoid=shells.avoided_folders((root,)), cwd=str(root))
    _run_script(version_dir, tmp, "codex_hooks_merge.py", target, ".dev-team-agents/scripts/hooks", env=env)
    if compact is None:
        return
    agents = tmp / "AGENTS.md"
    try:
        text = agents.read_bytes().decode("utf-8") if agents.exists() else ""
    except UnicodeDecodeError:
        return  # the installer leaves such a file alone
    banner = ""
    if "<!-- dev-team-agents: codex-session-banner -->" not in text:
        script = (version_dir / "scripts" / "install-codex.sh").read_text(encoding="utf-8")
        banner = script.split("<<'AGENTSEOF'\n", 1)[1].split("\nAGENTSEOF\n", 1)[0] + "\n"
    else:
        agents.write_bytes(text.replace(
            "reproduce the next three lines **verbatim, unmodified**",
            "reproduce the lines that follow it, up to the first blank line, **verbatim, unmodified**",
        ).encode("utf-8"))
    _run_agents_md(version_dir, tmp, agents, compact, banner)


def _replay(root, contents, old_manifest, new_manifest):
    """``{path: content or None}``: what the bind makes of ``contents``, written into a temporary
    folder in the order the bind runs its writers. The opencode and Codex ask rules, the Codex hooks
    and the delegated ``AGENTS.md`` blocks come from the bound core; the rest from this process,
    including two installer writes: the opencode `jq` command merge and the old Codex banner upgrade."""
    version = new_manifest["version"]
    version_dir = Path(versions.require(version))
    selected = list(new_manifest.get("providers") or [])
    template = version_dir.joinpath(*instruction_setup.BLOCKS_DIR, instruction_setup.COMPACT_RULE + ".md")
    shipped, _invalid = plugins_module.discover(version_dir)
    real = {path: item[1] for path, item in contents.items()}
    with tempfile.TemporaryDirectory() as folder:
        tmp = Path(folder).resolve()
        for data, name in contents.values():
            if data is not None:
                (tmp / name).parent.mkdir(parents=True, exist_ok=True)
                (tmp / name).write_bytes(data)
        if "claude" in selected or new_manifest.get("mode") == "vendored":
            hooks.wire(tmp, emitter=_Quiet())
            enabled = prefs.resolve(new_manifest["project_id"], version)["values"].get("orchestrator_default")
            try:
                default_agent.apply_project(tmp, "claude", enabled is True)
            except DevteamError:
                pass  # the bind leaves such a file alone too
        # The delegated installers append their rules to a real AGENTS.md, never through a link.
        compact = template if real.get("AGENTS.md") == "AGENTS.md" else None
        if "opencode" in selected:
            config = tmp / plugin_mcp.OPENCODE_FILE
            # The installer's `jq` merge: it drops a BOM, fills a null `command` and keeps the key order.
            data = (json.loads(config.read_bytes().decode("utf-8-sig")) if config.is_file()
                    else {"$schema": plugin_mcp.OPENCODE_SCHEMA_URL})
            if data.get("command") is None:
                data["command"] = {}
            config.parent.mkdir(parents=True, exist_ok=True)
            config.write_bytes(json.dumps(data).encode("utf-8"))
            _run_script(version_dir, tmp, "permission_rules.py", "opencode", config)
            if compact is not None:
                _run_agents_md(version_dir, tmp, tmp / "AGENTS.md", compact)
        if "codex" in selected:
            _replay_codex_installer(root, tmp, version_dir, compact)
        elif any(a.get("kind") == "codex-hooks" for a in (old_manifest or {}).get("artifacts") or []):
            providers.unwire_codex_hooks(tmp)

        managed = plugin_mcp.declared(shipped)
        if managed:
            want = plugin_mcp.wanted(root, shipped)
            for name in selected:
                plugin_mcp.RECONCILERS[name](tmp, want, managed)

        blocks = plugin_instructions.declared(shipped)
        enabled = plugin_instructions.enabled_names(root, shipped)
        texts = {n: plugin_instructions.instruction_text(blocks[n]) for n in sorted(set(blocks) & enabled)}
        retired = [plugin_instructions.retired_key(n) for n in plugin_instructions._replaced(enabled)]
        targets = list(dict.fromkeys(real[plugin_instructions.FILES[p]] for p in selected
                                     if plugin_instructions.FILES[p] in real))
        if blocks or retired:
            for name in targets:
                plugin_instructions._reconcile_file(tmp, tmp / name, name, texts, blocks, retired)

        key = str(Path(root).resolve())
        old, new = [(m or {}).get(claude_grant.MANIFEST_KEY) or {} for m in (old_manifest, new_manifest)]
        try:
            claude_grant.reconcile(tmp, old.get(key), claude_grant.desired_entries() if key in new else None)
        except (OSError, DevteamError):
            pass  # the bind warns and leaves such a file alone

        for name in targets:
            instruction_setup.sync_compact_rule(tmp, tmp / name, template)
        # A bind that no longer wires Claude retires the settings file the earlier one wired.
        kept = {a["path"] for a in new_manifest.get("artifacts") or []}
        retired = {a["path"] for a in (old_manifest or {}).get("artifacts") or []
                   if a.get("kind") == "settings"} - kept
        return {path: (tmp / name).read_bytes() if path not in retired and (tmp / name).is_file() else None
                for path, name in real.items()}


def _comparable(path, data):
    """``data`` as compared: JSON by value with its key order kept (opencode's last rule wins),
    anything else by its text."""
    if data is None:
        return None
    try:
        text = data.decode("utf-8").replace("\r\n", "\n")
        if not path.endswith(".json"):
            return text
        value = json.loads(text.lstrip("\ufeff"))
        if path == plugin_mcp.OPENCODE_FILE:
            if value.get("$schema") == plugin_mcp.OPENCODE_SCHEMA_URL:
                del value["$schema"]
            commands = value.get("command")
            if isinstance(commands, dict):
                for name in [n for n in commands if n.startswith(OPENCODE_COMMAND_PREFIX)]:
                    del commands[name]
                if not commands:
                    del value["command"]
        return json.dumps(value)
    except (ValueError, AttributeError):
        return data


def _shared_ok(root, path, was, now, expected):
    """Whether a changed shared file is the same link as before, if a link, and holds what the bind writes."""
    old, new = workflow.split_link_value(was), workflow.split_link_value(now)
    if old is not None or new is not None:
        if old is None or new is None or old[0] != new[0] or not (new[1] or "").startswith("sha256:"):
            return False
    ok, data = _read_as(root, path, now)
    return ok and path in expected and _comparable(path, data) == _comparable(path, expected[path])


def _rendered_ok(root, path, value, version_dir):
    """Checks the rendered files that are cheap to produce again; True for the others."""
    try:
        if path == OPENCODE_PLUGIN:
            wanted = (version_dir / "opencode" / "plugin" / "dev-team-agents.ts").read_bytes()
        elif path == permissions.CODEX_RULES_FILE:
            with tempfile.TemporaryDirectory() as folder:
                target = Path(folder) / "devteam.rules"
                _run_script(version_dir, folder, "permission_rules.py", "codex", target)
                wanted = target.read_bytes()
        else:
            return True
        ok, data = _read_as(root, path, value)  # what the snapshot saw, not what is there by now
        return ok and _comparable(path, data) == _comparable(path, wanted)
    except OSError:
        return False


def unexplained(root, before, after, old_manifest, new_manifest, contents):
    """The protected paths that changed between two snapshots and that the bind does not account for.

    ``contents`` is :func:`read_shared` of ``before``.
    """
    version_dir = Path(versions.require(new_manifest["version"]))
    claude_sources = {rel.as_posix(): Path(source) for rel, source in providers.claude_artifacts(version_dir)}
    current = {a["path"]: a for a in new_manifest.get("artifacts") or []}
    previous = {a["path"]: a for a in (old_manifest or {}).get("artifacts") or []}
    bound = set()
    for manifest in (old_manifest or {}, new_manifest):
        bound.update(manifest.get("providers") or [])
        if manifest.get("mode") == "vendored":
            bound.add("claude")  # a vendored bind wires the Claude hooks whatever was selected
    shared = set(INSTRUCTION_FILES)
    for name in bound:
        shared.update(SHARED_FILES.get(name, ()))

    found = []
    expected = None
    for path in workflow.changed_protected(before, after):
        value = after.get(path)
        if path in shared:
            if expected is None:
                try:
                    expected = _replay(root, contents, old_manifest, new_manifest)
                except Exception as exc:  # noqa: BLE001 - the baseline stays; the warning says why
                    raise _ReplayError("the bind could not be replayed ({})".format(type(exc).__name__))
            if not _shared_ok(root, path, before.get(path), value, expected):
                found.append(path)
            continue
        artifact, rest = _covering(current, path)
        if artifact is not None:
            if artifact.get("kind") in RENDERED_KINDS:
                if _points_into(value, version_dir) and _rendered_ok(root, path, value, version_dir):
                    continue
            else:
                source = _core_source(version_dir, claude_sources, artifact["path"])
                if source is None:
                    pass
                elif value is None and rest and paths.is_link(Path(root) / artifact["path"]):
                    continue  # a copy that is now a link; the link itself is checked under its own key
                elif _matches_core(root, path, value, version_dir, source / rest if rest else source):
                    # A new copy must be whole: a file it lacks has no key of its own to differ.
                    if artifact.get("kind") != "copy" or rest or not _missing(source, path, after):
                        continue
        elif value is None and _covering(previous, path)[0] is not None:
            continue  # pruned: the earlier bind made it and this one removed it
        found.append(path)
    return found


def _record_files(root):
    state = Path(project.state_dir(root))
    found = [state / workflow.RUN_FILE]
    tool_runs = state / workflow.TOOL_RUNS_DIR
    if tool_runs.is_dir():
        found.extend(sorted(tool_runs.glob("*.json")))
    return found


def _usable_baseline(data):
    """The baseline of a resumable run, when it is one this engine can compare exactly, else ``None``.

    A baseline without the current snapshot version compares links by target only, so matching it
    does not show that nothing changed behind them.
    """
    if not isinstance(data, dict) or data.get("schema") != workflow.SCHEMA:
        return None
    baseline = data.get("protected_baseline")
    if not isinstance(baseline, dict):
        return None
    if baseline.get(workflow.SNAPSHOT_VERSION_KEY) != workflow.SNAPSHOT_VERSION:
        return None
    return baseline if workflow.resumable(data) else None


def _same_checkout(recorded, root):
    """A record without ``checkout`` predates it and belongs to whichever checkout asks."""
    if not isinstance(recorded, str):
        return True
    here = os.path.realpath(str(root))
    if os.path.normcase(recorded) == os.path.normcase(here):
        return True
    try:
        return os.path.samefile(recorded, here)
    except OSError:
        # Moved or removed, so no other folder owns the run; the baseline still moves only for a
        # checkout that matched it exactly.
        return not os.path.lexists(recorded)


def _pending(root):
    """``[(record path, run id, baseline)]`` of the unfinished runs recorded for this checkout."""
    found = []
    for path in _record_files(root):
        try:
            data = jsonio.read_json(path)
            baseline = _usable_baseline(data)
        except Exception:  # noqa: BLE001 - a record that cannot be read is left exactly as it is
            continue
        if baseline is not None and _same_checkout(data.get("checkout"), root):
            found.append((path, data.get("run_id"), baseline))
    return found


def _replace_baseline(path, run_id, was, now):
    """Store ``now``, only if the record still holds the run and the baseline that were compared."""
    with lock.Lock(str(path)[: -len(".json")] + ".lock", timeout=workflow.LOCK_TIMEOUT, stale_after=30.0):
        data = jsonio.read_json(path)
        if not isinstance(data, dict) or data.get("run_id") != run_id or data.get("protected_baseline") != was:
            return
        data["protected_baseline"] = now
        jsonio.write_json_atomic(path, data)


def _checkouts(root, project_id):
    """``root`` and every other checkout of the project: they can share one run record."""
    entry = registry.get(project_id) or {}
    return [str(root)] + [p for p in [entry.get("path")] + list(entry.get("worktrees") or []) if p]


def _hold(root, project_id):
    """The run locks of every checkout, so no run starts or goes on while its record is rewritten."""
    held = []
    try:
        for name in dict.fromkeys(workflow.run_lock_name(p) for p in _checkouts(root, project_id)):
            one = lock.store_lock(name, timeout=0)
            one.acquire()
            held.append(one)
    except BaseException:
        for one in held:
            one.release()
        raise
    return held


def _warn(emitter, reason):
    if emitter is not None:
        emitter.warn("an unfinished workflow run here keeps its earlier protected-files baseline, "
                     "so resuming it may be refused: " + reason)


def _listed(found):
    return ", ".join(found[:5]) + (" and {} more".format(len(found) - 5) if len(found) > 5 else "")


class Refresh:
    """One bind of a checkout that has unfinished runs: what they recorded and what was there."""

    def __init__(self, root, project_id, emitter, pending, held):
        self.root = root
        self.project_id = project_id
        self.emitter = emitter
        self.held = held
        self.before = workflow.snapshot_protected(root)
        self.contents = read_shared(root, self.before)
        self.manifest = bind_module.read_manifest(project_id)
        self.clean = [r for r in pending if not workflow.changed_protected(r[2], self.before)]
        self.drifted = len(pending) - len(self.clean)

    def commit(self):
        """Called once the bind has succeeded."""
        try:
            after = workflow.snapshot_protected(self.root)
            if not workflow.changed_protected(self.before, after):
                return
            if self.drifted:
                _warn(self.emitter, "files already differed from it before this bind")
            if not self.clean:
                return
            found = unexplained(self.root, self.before, after, self.manifest,
                                bind_module.read_manifest(self.project_id), self.contents)
            if found:
                _warn(self.emitter, "changes this bind does not account for: " + _listed(found))
                return
            for path, run_id, baseline in self.clean:
                _replace_baseline(path, run_id, baseline, after)
        except Exception as exc:  # noqa: BLE001 - see the module docstring
            _warn(self.emitter, "it could not be updated ({})".format(_why(exc)))

    def close(self):
        for one in self.held:
            one.release()
        self.held = []


def begin(root, emitter=None):
    """Before a bind's first write: a :class:`Refresh`, or ``None`` when there is nothing to move.

    ``None`` as well inside the run's own process, which holds the run lock and keeps the record
    in memory, and while any checkout of the project has a run going.
    """
    held = []
    try:
        identity = project.load(root)
        if identity is None:
            return None
        project_id = identity["project_id"]
        if not _pending(root):
            return None
        holder = lock.store_lock(workflow.run_lock_name(root)).holder()
        if holder is not None and holder.get("pid") == os.getpid():
            return None
        try:
            held = _hold(root, project_id)
        except ConflictError:
            _warn(emitter, "the project's run lock is taken")
            return None
        # Read again now that no run can write: what was read before the locks may be stale.
        return Refresh(root, project_id, emitter, _pending(root), held)
    except Exception as exc:  # noqa: BLE001 - see the module docstring
        for one in held:
            one.release()
        _warn(emitter, "it could not be checked ({})".format(type(exc).__name__))
        return None


def around_own_bind(root, data, emit):
    """For the run that rebinds its own folder: call before the bind, call the result after it.

    The record is the in-memory ``data`` of the running process, which holds the run lock.
    """
    def nothing():
        return None

    try:
        baseline = _usable_baseline(data)
        if baseline is None:
            return nothing
        before = workflow.snapshot_protected(root)
        if workflow.changed_protected(baseline, before):
            return nothing
        project_id = project.load(root)["project_id"]
        manifest = bind_module.read_manifest(project_id)
        contents = read_shared(root, before)
    except Exception:  # noqa: BLE001 - see the module docstring
        return nothing

    def finish():
        try:
            after = workflow.snapshot_protected(root)
            if not workflow.changed_protected(before, after):
                return
            found = unexplained(root, before, after, manifest, bind_module.read_manifest(project_id), contents)
            if not found:
                data["protected_baseline"] = after
                return
            message = "changes the bind does not account for: " + _listed(found)
        except Exception as exc:  # noqa: BLE001 - see the module docstring
            message = "it could not be updated ({})".format(_why(exc))
        emit({"event": "activity", "level": "warn",
              "message": "The run keeps its earlier protected-files baseline: " + message})

    return finish
