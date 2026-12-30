"""The versioned core: install, select, pin and garbage-collect (ADR-0007)."""

from __future__ import annotations

import json
import os
import re
import shutil
from pathlib import Path

from . import paths
from .errors import ConflictError, EnvError, UsageError
from .lock import store_lock


def cli_version():
    """The installer stamps this file beside the Python package; source trees do not."""
    stamp = Path(__file__).resolve().parent.parent / "cli-version.json"
    try:
        value = json.loads(stamp.read_text(encoding="utf-8")).get("version")
    except (OSError, ValueError, AttributeError):
        return None
    return value if isinstance(value, str) and parse_semver(value) is not None else None

#: Trees copied into ``core/versions/<v>/``. Everything an agent, command or
#: script needs at runtime, and nothing that only matters in the repository.
#:
#: ``opencode`` carries the provider plugin that ``install-opencode.sh:88`` hard
#: requires — without it ``devteam bind --provider opencode`` could never succeed,
#: and `providers.detect` selects that provider automatically for any project with
#: an `.opencode/` directory. ``CLAUDE-md`` holds the companion sections that the
#: copied ``CLAUDE.md`` links to; without it every one of those links dangles.
CORE_TREES = ("agents", "commands", "skills", "scripts", "templates")
#: Required for a tree to be a valid source; ``OPTIONAL_TREES`` are copied when present.
OPTIONAL_TREES = ("opencode", "CLAUDE-md", "plugins")
#: Root files copied next to the trees. Together with the trees this is everything an
#: installed version holds, so it is also what ``devteam update`` extracts from a tarball.
INSTALLED_ROOT_FILES = ("CHANGELOG.md", "CLAUDE.md")
INSTALLED_ENTRIES = CORE_TREES + OPTIONAL_TREES + INSTALLED_ROOT_FILES

_SEMVER_RE = re.compile(r"^(\d+)\.(\d+)\.(\d+)(?:[-+].*)?$")
_CHANGELOG_RE = re.compile(r"^##\s*\[(\d+\.\d+\.\d+)\]", re.MULTILINE)


def parse_semver(version):
    match = _SEMVER_RE.match(version or "")
    if not match:
        return None
    return tuple(int(part) for part in match.groups())


def _prerelease_key(version):
    """Semver precedence for the pre-release part: none ranks above any (``2.49.0-dev.1`` < ``2.49.0``),
    numeric identifiers compare as numbers and rank below alphanumeric ones. Build metadata is ignored."""
    match = re.match(r"^v?\d+\.\d+\.\d+(?:-([0-9A-Za-z.-]+))?(?:\+.*)?$", version or "")
    if not match or match.group(1) is None:
        return (1,)
    parts = tuple((0, int(p), "") if p.isdigit() else (1, 0, p) for p in match.group(1).split("."))
    return (0,) + parts


def sort_key(version):
    parsed = parse_semver(version)
    return (parsed, _prerelease_key(version)) if parsed else ((-1, -1, -1), (0,))


def installed():
    """Versions present in the core, newest last."""
    root = paths.versions_dir()
    if not root.is_dir():
        return []
    # Only semver directories are versions. A `<v>.incoming` staging directory
    # left by a killed install would otherwise be listed as installed, and
    # `set_current` would happily activate it.
    # `is_version_name` as well: a stray `1.2.3-` passes the looser semver test but would
    # be refused by `paths.version_dir`, and doctor iterates this list.
    found = [
        p.name
        for p in root.iterdir()
        if p.is_dir() and parse_semver(p.name) and paths.is_version_name(p.name)
    ]
    return sorted(found, key=sort_key)


def current():
    """The version named by ``core/current``, or ``None``."""
    marker = paths.current_file()
    if not marker.is_file():
        return None
    try:
        value = marker.read_text(encoding="utf-8").strip()
    except OSError as exc:
        raise EnvError("cannot read {}: {}".format(marker, exc)) from exc
    return value or None


def set_current(version):
    if version not in installed():
        raise EnvError(
            "version {} is not installed in the core".format(version),
            hint="Run `devteam store list` to see what is available.",
        )
    # A hand-made or half-copied directory used to be accepted here, after which
    # every bind failed with "core is missing .../agents". The install path
    # already validates a tree; activation has to apply the same test.
    missing = [name for name in CORE_TREES if not (version_dir(version) / name).is_dir()]
    if missing:
        raise EnvError(
            "version {} is incomplete (missing: {})".format(version, ", ".join(missing)),
            hint="Re-install it with `devteam store install --from <tree> --force`.",
        )
    marker = paths.current_file()
    marker.parent.mkdir(parents=True, exist_ok=True)
    tmp = marker.with_suffix(".tmp")
    tmp.write_text(version + "\n", encoding="utf-8")
    tmp.replace(marker)
    return version


def version_dir(version):
    return paths.version_dir(version)


def require(version):
    """The directory for ``version``, or an environment error."""
    target = version_dir(version)
    if not target.is_dir():
        raise EnvError(
            "version {} is not installed (looked in {})".format(version, target),
            hint="Run `devteam update` or `devteam store install --from <tree>`.",
        )
    return target


def resolve(pin=None):
    """A pin wins over ``current``; without either, the store is unusable."""
    if pin:
        require(pin)
        return pin
    active = current()
    if not active:
        raise EnvError(
            "no active version: {} is missing".format(paths.current_file()),
            hint="Run `devteam store install --from <tree>` or `devteam update`.",
        )
    require(active)
    return active


def version_from_tree(src):
    """Read the newest version from a source tree's ``CHANGELOG.md``."""
    changelog = Path(src) / "CHANGELOG.md"
    if not changelog.is_file():
        return None
    try:
        text = changelog.read_text(encoding="utf-8")
    except OSError:
        return None
    match = _CHANGELOG_RE.search(text)
    return match.group(1) if match else None


def install_from_tree(src, version=None, force=False, make_current=None):
    """``install`` for callers that only need the version it resolved."""
    return install(src, version=version, force=force, make_current=make_current)["version"]


def install(src, version=None, force=False, make_current=None, activate_if_newer=False):
    """Copy a canonical source tree into ``core/versions/<version>``.

    Used by the installers, by ``devteam update`` after a download, and by the
    test suite. A version already installed is left alone unless ``force``: that
    is a conflict, except under ``activate_if_newer`` (ADR-0121), which keeps the
    installed copy and activates it only when it sorts above ``current``.

    Returns ``version``, ``installed_now`` and ``activated`` (the version this
    call made current, or ``None``).
    """
    source = Path(src).resolve()
    if not source.is_dir():
        raise UsageError("source tree does not exist: {}".format(source))
    missing = [name for name in CORE_TREES if not (source / name).is_dir()]
    if missing:
        raise UsageError(
            "{} does not look like a dev-team-agents tree (missing: {})".format(
                source, ", ".join(missing)
            )
        )

    resolved_version = version or version_from_tree(source)
    if not resolved_version:
        raise UsageError(
            "cannot determine the version to install",
            hint="Pass --version X.Y.Z, or point --from at a tree with a CHANGELOG.md.",
        )
    if parse_semver(resolved_version) is None or not paths.is_version_name(resolved_version):
        raise UsageError("version must be X.Y.Z, got: {}".format(resolved_version))

    with store_lock("core"):
        target = version_dir(resolved_version)
        installed_now = force or not target.exists()
        if not installed_now and not activate_if_newer:
            raise ConflictError(
                "version {} is already installed".format(resolved_version),
                hint="Pass --force to replace it.",
                details={"version": resolved_version, "path": str(target)},
            )
        if installed_now:
            _copy_tree(source, target, resolved_version)

        # Compared and written under the lock, so two installers running at once
        # cannot move `current` back to the older of their versions.
        active = current()
        if activate_if_newer:
            activate = active is None or sort_key(resolved_version) > sort_key(active)
        else:
            activate = bool(make_current) or (make_current is None and active is None)
        if activate:
            set_current(resolved_version)

    return {
        "version": resolved_version,
        "installed_now": installed_now,
        "activated": resolved_version if activate else None,
    }


def _copy_tree(source, target, version):
    # Staging is built BEFORE the old tree is touched. Removing it up front
    # meant a failed copy left `current` pointing at a version that no longer
    # existed on disk.
    staging = target.with_name(target.name + ".incoming")
    if staging.exists():
        shutil.rmtree(str(staging))
    staging.mkdir(parents=True)
    try:
        for name in CORE_TREES:
            # symlinks=False: a symlink inside a downloaded archive would be
            # preserved into the store, and `providers` executes scripts from
            # there. Copy content, never links.
            shutil.copytree(str(source / name), str(staging / name), symlinks=False)
        for name in OPTIONAL_TREES:
            if (source / name).is_dir():
                shutil.copytree(str(source / name), str(staging / name), symlinks=False)
        for name in INSTALLED_ROOT_FILES:
            candidate = source / name
            if candidate.is_file():
                shutil.copy2(str(candidate), str(staging / name))
        (staging / "VERSION").write_text(version + "\n", encoding="utf-8")
        # Only now is the tree complete: promote it in one move so a killed
        # copy never leaves a half-populated version for bind to resolve.
        if target.exists():
            shutil.rmtree(str(target))
        staging.replace(target)
    except Exception:
        if staging.exists():
            shutil.rmtree(str(staging), ignore_errors=True)
        raise


def pinned_versions():
    """Every version some project pins, so GC cannot remove it."""
    from . import registry

    return {
        entry.get("pin")
        for entry in registry.entries().values()
        if entry.get("pin")
    }


def synced_versions():
    """The version every bound checkout last synced to: each main checkout, each worktree.

    A bind links into ``core/versions/<version>/`` by absolute path, and ``sync --all``
    re-points an unpinned project only when its sync succeeds. A checkout whose sync
    failed, or a worktree that was absent during the sync, still links into the version
    recorded here, so GC must keep it.
    """
    from . import registry

    found = set()
    for entry in registry.entries().values():
        if entry.get("last_synced_version"):
            found.add(entry["last_synced_version"])
        worktree_versions = entry.get("worktree_versions")
        if isinstance(worktree_versions, dict):
            found.update(v for v in worktree_versions.values() if isinstance(v, str) and v)
    return found


def previous_version(active, available):
    """The newest version in ``available`` older than ``active``, kept for a rollback."""
    if not active:
        return None
    older = [v for v in available if sort_key(v) < sort_key(active)]
    return max(older, key=sort_key) if older else None


#: Suffix of a version directory being removed. Not a version name, so `installed()`
#: never lists it; a leftover from an interrupted removal is finished by the next gc.
_REMOVING = ".removing"


def _remove_version(version):
    """Move the version out of the listing first, then delete it. True when it is gone.

    Renaming first means a removal that fails half-way (a file held open on Windows)
    never leaves a half-deleted tree that `installed()` would still list, offer as the
    rollback version or let `store use` activate.
    """
    root = paths.versions_dir()
    source = version_dir(version)
    target = root / ".{}{}".format(version, _REMOVING)
    if target.exists():
        shutil.rmtree(str(target), ignore_errors=True)
    try:
        os.replace(str(source), str(target))
    except OSError:
        return False
    shutil.rmtree(str(target), ignore_errors=True)
    return True


def _finish_interrupted_removals():
    root = paths.versions_dir()
    if not root.is_dir():
        return
    for leftover in root.iterdir():
        if leftover.name.startswith(".") and leftover.name.endswith(_REMOVING) and not leftover.is_symlink():
            shutil.rmtree(str(leftover), ignore_errors=True)


def gc(dry_run=True):
    """Remove the versions no checkout uses and that are not kept on purpose (ADR-0076).

    Kept: ``current``, every version newer than ``current`` (installed but not activated
    yet), every pin, every checkout's last-synced version, and the newest version older
    than ``current`` as the rollback target.

    The keep-set is computed **inside** the locks that protect the state it reads.
    Computing it outside let a `devteam pin` land between the read and the
    `rmtree`, deleting the version a project had just pinned itself to — after
    which every `sync` for that project failed.

    Lock order is registry-then-core everywhere, which is what keeps this from
    deadlocking against a bind.
    """
    with store_lock("registry"):
        with store_lock("core"):
            available = installed()
            keep = set(pinned_versions()) | synced_versions()
            active = current()
            if active:
                keep.add(active)
                keep.update(v for v in available if sort_key(v) > sort_key(active))
            rollback = previous_version(active, available)
            if rollback:
                keep.add(rollback)
            removable = [v for v in available if v not in keep]
            if dry_run:
                return {"removed": [], "would_remove": removable, "kept": sorted(keep)}
            _finish_interrupted_removals()
            removed = [version for version in removable if _remove_version(version)]
    return {"removed": removed, "would_remove": [], "kept": sorted(keep)}
