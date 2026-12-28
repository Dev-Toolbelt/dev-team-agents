"""Move an unfinished run's protected-files baseline along with devteam's own bind (ADR-0073).

A run records its protected files before its first command step, a linked bind artifact by the
core version folder it points at, so a bind to another version would refuse every later resume.
The baseline is replaced only when the project matched it before the bind's first write and
every protected file that differs afterwards is one the bind writes. Anything else leaves the
stored baseline alone, and the resume refuses as it did before. Nothing here raises: the refresh
never decides whether a bind succeeds.
"""

from __future__ import annotations

import os
from pathlib import Path

from . import bind as bind_module
from . import jsonio, lock, paths, project, providers, registry, versions, workflow
from .errors import ConflictError

#: Instruction files a bind writes its blocks into, whichever providers it has.
INSTRUCTION_FILES = ("CLAUDE.md", ".claude/CLAUDE.md", "AGENTS.md")
#: The protected files a bind merges into, per provider. The user owns part of each, so their
#: content cannot be checked against the core: an edit made to one of them while the bind is
#: running is accepted with it.
SHARED_FILES = {
    "claude": (".claude/settings.json", ".claude/settings.local.json", ".mcp.json"),
    "opencode": (".opencode/opencode.json", ".opencode/opencode.jsonc", "opencode.json"),
    "codex": (".codex/config.toml", ".codex/hooks.json"),
}
#: Manifest kinds an installer renders: there is no core file to compare them with.
RENDERED_KINDS = ("delegated", "codex-hooks")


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


def unexplained(root, before, after, old_manifest, new_manifest):
    """The protected paths that changed between two snapshots and that the bind does not account for."""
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
    for path in workflow.changed_protected(before, after):
        value = after.get(path)
        if path in shared:
            continue
        artifact, rest = _covering(current, path)
        if artifact is not None:
            if artifact.get("kind") in RENDERED_KINDS:
                if _points_into(value, version_dir):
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


def _pending(root):
    """``[(record path, run id, baseline)]`` of the unfinished runs recorded for ``root``."""
    found = []
    for path in _record_files(root):
        try:
            data = jsonio.read_json(path)
            baseline = _usable_baseline(data)
        except Exception:  # noqa: BLE001 - a record that cannot be read is left exactly as it is
            continue
        if baseline is not None:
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
                                bind_module.read_manifest(self.project_id))
            if found:
                _warn(self.emitter, "changes this bind does not account for: " + _listed(found))
                return
            for path, run_id, baseline in self.clean:
                _replace_baseline(path, run_id, baseline, after)
        except Exception as exc:  # noqa: BLE001 - see the module docstring
            _warn(self.emitter, "it could not be updated ({})".format(type(exc).__name__))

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
    except Exception:  # noqa: BLE001 - see the module docstring
        return nothing

    def finish():
        try:
            after = workflow.snapshot_protected(root)
            if not workflow.changed_protected(before, after):
                return
            found = unexplained(root, before, after, manifest, bind_module.read_manifest(project_id))
            if not found:
                data["protected_baseline"] = after
                return
            message = "changes the bind does not account for: " + _listed(found)
        except Exception as exc:  # noqa: BLE001 - see the module docstring
            message = "it could not be updated ({})".format(type(exc).__name__)
        emit({"event": "activity", "level": "warn",
              "message": "The run keeps its earlier protected-files baseline: " + message})

    return finish
