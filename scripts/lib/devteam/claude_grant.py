"""Let Claude Code read the skills a link bind points at.

A link bind's skill paths are links into the store, and Claude Code judges a Read by the link's
target: outside the project it is refused. ``permissions.additionalDirectories`` is what admits it.
Naming a directory there also lets ``acceptEdits`` approve edits in it, so the grant is never
written without an ``Edit`` deny rule on the same directory.

Only ``core/versions`` is named, in the uncommitted ``.claude/settings.local.json`` (the path is
this machine's). The bind manifest records, per checkout, the entries this module added; an entry
that was already there belongs to the user and is never claimed or removed.
"""

from __future__ import annotations

import stat
import subprocess
from pathlib import Path

from . import jsonio, paths, project
from .errors import ConflictError, DevteamError, EnvError

MANIFEST_KEY = "claude_read_grant"
SETTINGS_FILE = ".claude/settings.local.json"

_LISTS = ("additionalDirectories", "deny")
_PARENT = "permissions"


def wanted(selected, mode):
    """Only a link bind reaches outside the project; copy and vendored binds hold real files."""
    return mode == "link" and "claude" in selected


def _tracked(root):
    """Whether git tracks the settings file. The grant names this machine's paths, and a tracked
    file would carry them into a commit whatever the ignore rules say."""
    try:
        result = subprocess.run(
            ["git", "ls-files", "--error-unmatch", "--", SETTINGS_FILE],
            cwd=str(root),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
    except OSError:
        return False
    return result.returncode == 0


def desired_entries():
    """``{list name: entries}``. Raises ``ValueError`` when the deny rule cannot be written safely."""
    # Lazy: only this path needs the rule spelling.
    from .headless import _rule_paths

    versions_dir = paths.versions_dir()
    if paths.is_link(versions_dir):
        # Its target would be what is granted, and that can be any directory at all.
        raise ValueError("{} is a link".format(versions_dir))
    rules = _rule_paths(versions_dir, required=True)
    return {
        "additionalDirectories": list(dict.fromkeys([str(versions_dir.resolve()), str(versions_dir)])),
        "deny": ["Edit(/{}/**)".format(rule) for rule in rules],
    }


def _load(root):
    from .bind import require_inside  # bind imports this module

    path = require_inside(Path(root) / SETTINGS_FILE, root, what=SETTINGS_FILE)
    if paths.is_link(path):
        raise ConflictError("{} is a link; it was not changed".format(path))
    data = jsonio.read_json(path, default=None)
    exists = data is not None
    data = {} if data is None else data
    if not isinstance(data, dict) or not isinstance(data.get(_PARENT, {}), dict):
        raise EnvError("{} does not hold a JSON object with an object `permissions`; it was not changed".format(path))
    for name in _LISTS:
        if not isinstance(data.get(_PARENT, {}).get(name, []), list):
            raise EnvError("{}: permissions.{} is not a list; the file was not changed".format(path, name))
    return path, data, exists


def reconcile(root, record, desired):
    """Make the settings file of ``root`` hold ``desired``, touching only entries ``record`` owns.

    ``desired`` of ``None`` removes what ``record`` owns. Returns the new record, or ``None`` when
    nothing is owned any more. The file is written once, so grant and deny land together.
    """
    record = record or {}
    if desired is None and not record:
        return None
    path, data, exists = _load(root)
    had_parent = _PARENT in data
    permissions = data.get(_PARENT, {})
    created = set(record.get("created") or ())
    result = {}
    changed = False
    for name in _LISTS:
        owned = list(record.get(name) or ())
        want = list((desired or {}).get(name) or ())
        had_list = name in permissions
        entries = list(permissions.get(name, []))
        kept = [entry for entry in entries if entry not in owned or entry in want]
        mine = [entry for entry in want if entry in owned or entry not in kept]
        kept += [entry for entry in want if entry not in kept]
        if kept != entries:
            changed = True
            if not had_list:
                created.add(name)
            permissions[name] = kept
        if not kept and name in created and name in permissions:
            del permissions[name]
            changed = True
        if mine:
            result[name] = mine
    if permissions and not had_parent:
        created.add(_PARENT)
        data[_PARENT] = permissions
    if not permissions and had_parent and _PARENT in created:
        del data[_PARENT]
    if changed and (exists or data):
        if not path.parent.is_dir():
            path.parent.mkdir()
        mode = stat.S_IMODE(path.stat().st_mode) if exists else 0o644
        jsonio.write_json_atomic(path, data, mode=mode, dir_mode=None)
    if not result:
        return None
    if created:
        result["created"] = sorted(created)
    return result


def apply(project_root, previous, selected, mode, emitter=None):
    """The manifest's per-checkout records after binding ``project_root``.

    Never aborts a bind: a settings file that cannot be read or written is the user's, and the
    bind is complete without the grant.
    """
    records = dict(previous.get(MANIFEST_KEY) or {})
    key = str(Path(project_root).resolve())
    desired = None
    if wanted(selected, mode):
        if _tracked(project_root):
            if emitter:
                emitter.warn(
                    "Claude Code was not granted read access to devteam's skills: {0} is tracked by git, "
                    "and the grant holds paths of this machine. Untrack it and sync again: "
                    "git rm --cached {0}".format(SETTINGS_FILE)
                )
        else:
            try:
                desired = desired_entries()
            except ValueError as exc:
                if emitter:
                    emitter.warn(
                        "Claude Code was not granted read access to devteam's skills: the Edit deny rule "
                        "that must come with it cannot be written ({})".format(exc)
                    )
    try:
        record = reconcile(project_root, records.get(key), desired)
    except (OSError, DevteamError) as exc:
        if emitter:
            emitter.warn("{}: read access to devteam's skills not updated: {}".format(SETTINGS_FILE, exc))
        return records
    if record:
        records[key] = record
    else:
        records.pop(key, None)
    return records


def remove(project_id, manifest, project_root):
    """Remove the owned entries from the checkout being unbound, and from no other.

    An unbind takes away one checkout's links; the others keep theirs and still need their grant.
    Returns ``(records left, cleaned, problems)``; a checkout that could not be cleaned keeps its
    record.
    """
    left = dict(manifest.get(MANIFEST_KEY) or {})
    root = Path(project_root).resolve()
    key = str(root)
    # An absent root may be an unmounted volume, which comes back with its settings file.
    if key not in left or not root.is_dir():
        return left, False, []
    try:
        identity = project.load(root)
        # The path may hold another project by now; its settings are not ours to edit.
        if identity is not None and identity.get("project_id") != project_id:
            del left[key]
            return left, False, []
        reconcile(root, left[key], None)
    except (OSError, DevteamError) as exc:
        return left, False, [{"path": str(root / SETTINGS_FILE), "error": str(exc)}]
    del left[key]
    return left, True, []
