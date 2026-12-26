"""Project identity and the committed ``project.json`` (ADR-0008).

The file holds identity and topology, never a preference:

    {"schema": 1, "project_id": "<uuid4>", "context_paths": ["docs"]}

It is committed so the identity survives a re-clone, a directory move and a
machine change — the three events that would otherwise orphan the project's
memory in ``data/projects/<project_id>/``.

Under layout 2 the project's state is split in two (ADR-0013): portable memory in
``data/projects/<project_id>/`` and machine-local state in
``data/machines/<machine-id>/projects/<project_id>/``. Together with this committed
file they are enough to rebuild a bind from scratch, which is what makes a store
restored on a second machine usable.
"""

from __future__ import annotations

import json
import os
import posixpath
import re
import subprocess
import tempfile
import uuid
from pathlib import Path, PurePosixPath

from . import jsonio
from .errors import EnvError, UsageError

PROJECT_DIR = ".dev-team-agents"
#: Where a v2 install lived before v2.1.0 moved it to the project root, with its
#: memory beside it at ``.claude/user-data/`` and its docs at ``.claude/docs/``.
#: Recognised by `bind` (its links are v2 artifacts), `hooks` (its settings entries
#: are ours) and `migrate` (which converts it); never written.
PRE_ROOT_DIR = ".claude/dev-team-agents"
PRE_ROOT_MEMORY_DIR = ".claude/user-data"
PRE_ROOT_DOCS_DIR = ".claude/docs"
PROJECT_FILE = "project.json"
SCHEMA = 1
DEFAULT_CONTEXT_PATHS = ["docs"]

#: Where the project's own state lives. Distinct from ``schema``, which describes
#: this file's format: a project can be on the current schema and an older layout.
#:
#: 1 — memory in the project (``.dev-team-agents/user-data/``), the v2 and M1 shape
#: 2 — memory in the data store (``data/projects/<project_id>/``), project clean
#:
#: A project is **never** moved between layouts automatically. The CLI reports that
#: an upgrade is available and `devteam upgrade` performs it with confirmation, so
#: the fallback is scoped by an explicit recorded version rather than living
#: indefinitely in the readers.
LAYOUT_MEMORY_IN_PROJECT = 1
LAYOUT_MEMORY_IN_STORE = 2
CURRENT_LAYOUT = LAYOUT_MEMORY_IN_STORE
#: How long ``git rev-parse`` may take before the project root is reported as unresolvable.
GIT_ROOT_TIMEOUT_SECONDS = 10
#: The pointers the bash hooks and the agent context order read, each in one file
#: read instead of a subprocess per lookup. Two, because layout 2 has two
#: directories: `state-dir` names the machine-local one (`state.json`, the markers)
#: and `memory-dir` names the portable one (`session-summary.md`).
#:
#: `memory-dir` is not speculative: `skills/shared/project-context/SKILL.md` step 4 is
#: `<state-dir>/session-summary.md`, so every agent in the framework was reading a
#: pointer to find the episodic layer. Repointing `state-dir` at the machine subtree
#: without adding this one left them all looking in a directory that has no summary.
STATE_DIR_POINTER = "state-dir"
MEMORY_DIR_POINTER = "memory-dir"
#: The store's core directory, for the hook wrappers. Every other route to the store runs through
#: `.dev-team-agents/scripts`, a symlink git treats as expendable: a rebase onto a commit that still
#: vendored that tree deletes it, and every hook then fails unseen. A plain file next to the other
#: pointers survives that, and lets the wrapper run `scripts/hooks/lib/self-heal.sh` from the store.
#: Forward slashes on every platform: Git Bash reads it back, and so does Python.
CORE_DIR_POINTER = "core-dir"
LEGACY_MEMORY_DIR = "user-data"
#: The docs layout a project without a ``docs_layout`` key keeps (ADR-0045): every
#: project bound before the key existed reads exactly the paths it always did.
DEFAULT_DOCS_LAYOUT = "development"
#: ``scripts/lib/doc-layouts.json`` is the canonical list. This tuple is used only
#: where that file is not shipped (the Homebrew payload stages ``devteam/*.py``
#: alone); tests/test_doc_layouts.py fails when the two disagree.
_FALLBACK_DOCS_LAYOUTS = ("development", "gated", "site")
_DOC_LAYOUTS_FILE = Path(__file__).resolve().parent.parent / "doc-layouts.json"

# `fullmatch`, not `$`: `$` also matches before a trailing newline, so a
# project_id carrying one passed validation and then became a directory name
# with an embedded newline under data/projects/.
_UUID_RE = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")


def project_file(root):
    return Path(root) / PROJECT_DIR / PROJECT_FILE


def outside_project_dir(path):
    """``path``, or the parent of the outermost :data:`PROJECT_DIR` folder it is or sits in.

    ``path`` must be absolute. Components that belong to the data store's own location are
    not looked at: with ``$DEVTEAM_HOME`` inside a folder of that name, a run folder
    (ADR-0092) is still its own root. Neither are the components of a git top level that
    carries its own ``project.json``: it is a project wherever it is kept.
    """
    from . import paths

    path = Path(path)
    data_dir = paths.data_dir()
    floor = 0
    for store in (Path(os.path.abspath(str(data_dir))), Path(os.path.realpath(str(data_dir)))):
        if path == store or store in path.parents:
            floor = len(store.parts)
            break
    floor = max(floor, _own_checkout_depth(path))
    for index in range(floor, len(path.parts)):
        if path.parts[index].casefold() == PROJECT_DIR:
            return Path(*path.parts[:index])
    return path


def _own_checkout_depth(path):
    """Component count of the innermost bound git top level below a :data:`PROJECT_DIR` folder, or 0.

    The walk stops at a link: what a link inside that folder leads to is not kept there.
    """
    from . import paths

    names = [part.casefold() for part in path.parts]
    if PROJECT_DIR not in names:
        return 0
    depth = 0
    for index in range(names.index(PROJECT_DIR) + 1, len(names)):
        candidate = Path(*path.parts[: index + 1])
        if paths.is_link(candidate):
            break
        if names[index] == PROJECT_DIR or not project_file(candidate).is_file():
            continue
        if not os.path.lexists(str(candidate / ".git")):
            continue
        top = git_lines(candidate, "rev-parse", "--show-toplevel")
        try:
            if top and os.path.samefile(top[0].strip(), str(candidate)):
                depth = index + 1
        except OSError:
            continue
    return depth


def is_inside_project_dir(start=None):
    """Whether ``start`` is, or is inside, a :data:`PROJECT_DIR` folder, lexically or through links."""
    given = Path(start) if start else Path.cwd()
    lexical = Path(os.path.abspath(str(given)))
    if outside_project_dir(lexical) != lexical:
        return True
    resolved = given.resolve()
    return outside_project_dir(resolved) != resolved


def _is_home_or_filesystem_root(path):
    if path.parent == path:
        return True
    home = os.path.expanduser("~")
    try:
        return os.path.samefile(str(path), home)
    except OSError:
        return os.path.normcase(str(path)) == os.path.normcase(os.path.abspath(home))


def _root_outside_project_dir(path):
    outside = outside_project_dir(path)
    if outside != path and _is_home_or_filesystem_root(outside):
        raise UsageError(
            "{} is in the {} folder of {}, which is not a project".format(path, PROJECT_DIR, outside),
            hint="Pass the path of the project folder itself.",
        )
    return outside


def resolve_root(start=None):
    """Find the project root for ``start``.

    Preference order: an existing ``project.json`` at or above ``start``, then
    the git top level, then ``start`` itself. Looking for the marker first means
    running the CLI from a subdirectory of an already-bound project never
    creates a second identity.

    A ``start`` that is, or is inside, a ``.dev-team-agents`` folder is resolved from
    that folder's parent. Checked before and after symlinks are followed: the links
    inside that folder lead into the store, and a link elsewhere can lead into it.
    It is refused when that parent is the home folder or a filesystem root.
    """
    given = Path(start) if start else Path.cwd()
    lexical = Path(os.path.abspath(str(given)))
    outside = _root_outside_project_dir(lexical)
    base = _root_outside_project_dir((given if outside == lexical else outside).resolve())
    for candidate in [base] + list(base.parents):
        if project_file(candidate).exists():
            return candidate
    # git's stdout goes to a file, never a pipe: on Windows the kill at the time limit ends only the
    # `git.exe` launcher, and `run` would then wait on a pipe the real git still holds.
    try:
        captured = tempfile.TemporaryFile()
    except OSError as exc:
        # Not the "git cannot start" case below: git was never asked, so `base` would be a guess.
        raise EnvError(
            "no temporary file could be created to find the project root: {}".format(exc),
            hint="Free disk space or fix the permissions of the temporary folder, then run the command again.",
        )
    try:
        with captured:
            out = subprocess.run(
                ["git", "rev-parse", "--show-toplevel"],
                cwd=str(base),
                stdin=subprocess.DEVNULL,
                stdout=captured,
                stderr=subprocess.DEVNULL,
                check=False,
                timeout=GIT_ROOT_TIMEOUT_SECONDS,
            )
            captured.seek(0)
            output = captured.read()
    except subprocess.TimeoutExpired:
        # Guessing `base` here could give one repository a second identity from a subfolder.
        raise EnvError(
            "git did not answer within {} seconds in {}".format(GIT_ROOT_TIMEOUT_SECONDS, base),
            hint="Run `git rev-parse --show-toplevel` in that folder to see what holds git, "
                 "then run the command again.",
        )
    except OSError:
        return base
    if out.returncode == 0:
        top = output.decode("utf-8", "replace").strip()
        if top:
            return Path(top).resolve()
    return base


def docs_layouts():
    """The layout names ``docs_layout`` may hold, read from ``doc-layouts.json``."""
    try:
        with open(_DOC_LAYOUTS_FILE, encoding="utf-8") as handle:
            names = json.load(handle).get("layouts")
    except (OSError, ValueError, AttributeError):
        return _FALLBACK_DOCS_LAYOUTS
    if isinstance(names, list) and names and all(isinstance(n, str) for n in names):
        return tuple(names)
    return _FALLBACK_DOCS_LAYOUTS


def validate(data, source="project.json"):
    """Raise on anything the rest of the CLI would have to defend against."""
    if not isinstance(data, dict):
        raise EnvError("{}: expected a JSON object".format(source))

    schema = data.get("schema")
    if not isinstance(schema, int) or isinstance(schema, bool) or schema < 1:
        raise EnvError("{}: 'schema' must be a positive integer".format(source))
    if schema > SCHEMA:
        raise EnvError(
            "{}: schema {} is newer than this CLI understands (max {})".format(
                source, schema, SCHEMA
            ),
            hint="Update dev-team-agents — an older CLI must not rewrite a newer file.",
        )

    pid = data.get("project_id")
    if not isinstance(pid, str) or not _UUID_RE.fullmatch(pid):
        raise EnvError("{}: 'project_id' must be a lowercase UUID string".format(source))

    layout_value = data.get("layout", LAYOUT_MEMORY_IN_PROJECT)
    if not isinstance(layout_value, int) or isinstance(layout_value, bool) or layout_value < 1:
        raise EnvError("{}: 'layout' must be a positive integer".format(source))
    if layout_value > CURRENT_LAYOUT:
        raise EnvError(
            "{}: layout {} is newer than this CLI understands (max {})".format(
                source, layout_value, CURRENT_LAYOUT
            ),
            hint="Update dev-team-agents.",
        )

    paths_value = data.get("context_paths", DEFAULT_CONTEXT_PATHS)
    if not isinstance(paths_value, list) or not paths_value:
        raise EnvError("{}: 'context_paths' must be a non-empty list".format(source))
    # Imported locally: `paths` is not otherwise a dependency of this module, and
    # `state_dir_for_layout` below already imports it the same way to sidestep a
    # cycle risk rather than take it on at module load time.
    from . import paths

    for item in paths_value:
        if not isinstance(item, str) or not item.strip():
            raise EnvError("{}: every context path must be a non-empty string".format(source))
        candidate = Path(item)
        # `candidate.is_absolute()` alone only answers for the platform this
        # process happens to run on: `WindowsPath("/etc").is_absolute()` is
        # False (no drive letter), which let a POSIX-absolute string through a
        # committed `project.json` read on Windows. `project.json` is committed
        # and can be authored on any platform, so both flavours are checked
        # regardless of which one is running this validation.
        if candidate.is_absolute() or paths.is_absolute_on_any_platform(item):
            raise EnvError(
                "{}: context path '{}' must be relative to the project root".format(
                    source, item
                )
            )
        if ".." in candidate.parts:
            raise EnvError(
                "{}: context path '{}' must stay inside the project".format(source, item)
            )

    if "docs_layout" in data:
        known = docs_layouts()
        value = data["docs_layout"]
        if not isinstance(value, str) or value not in known:
            raise EnvError(
                "{}: 'docs_layout' must be one of {}".format(source, ", ".join(known))
            )
    return data


def load(root):
    """Return the validated project file, or ``None`` when absent."""
    data = jsonio.read_json(project_file(root))
    if data is None:
        return None
    return validate(data, source=str(project_file(root)))


def _with_write_root(paths, write_root):
    """``paths`` with ``write_root`` first and the rest in their order."""
    if not write_root:
        return paths
    return [write_root] + [item for item in paths if item != write_root]


#: Said by `migrate` (plan and apply) and `bind` when a registered project's
#: ``project.json`` is rebuilt from the id alone. The registry records nothing else about
#: that file, so the keys it carried are the user's to put back.
NO_COMMITTED_IDENTITY = (
    "git has no committed copy with that id, so `docs_layout` and any extra "
    "`context_paths` it carried are not recovered; set them again if the project had them"
)


def committed_identity(root, project_id):
    """The ``project.json`` of the last commit, when it is this project's; else ``None``.

    The registry knows a project's id and nothing else about its committed file. When
    that file is deleted from the working tree, rebuilding it from the id alone drops
    ``docs_layout`` and every ``context_paths`` entry past the default, and a ``gated``
    project then resolves its documents through the wrong layout. The commit still has
    the file, so that copy is the one to put back.

    Used only when its ``project_id`` equals the registered one: a fork or a copied
    tree carries someone else's committed identity, and adopting it would point this
    path at another project's memory. Validated like any other read of the file.
    """
    if not project_id:
        return None
    lines = git_lines(root, "show", "HEAD:./{}/{}".format(PROJECT_DIR, PROJECT_FILE))
    if not lines:
        return None
    try:
        data = validate(json.loads("\n".join(lines)), source="HEAD:" + PROJECT_FILE)
    except (ValueError, EnvError):
        return None
    if data.get("project_id") != project_id:
        return None
    return data


def ensure(root, context_paths=None, project_id=None, write_root=None):
    """Create ``project.json`` when absent; never regenerate an existing one.

    Returns ``(data, created)``. An existing identity is preserved, which is
    what makes ``devteam bind`` idempotent. ``project_id`` is the id to restore
    when the file is absent but the registry already knows this path; it is
    ignored when the file exists. A restore starts from the committed copy of the
    file when there is one (:func:`committed_identity`), so the keys the registry
    does not record come back with the id. ``write_root``, when given, becomes the
    first ``context_paths`` entry — the folder agents write to.
    """
    existing = load(root)
    if existing is not None:
        if context_paths or write_root:
            merged = list(existing.get("context_paths", DEFAULT_CONTEXT_PATHS))
            for item in context_paths or []:
                if item not in merged:
                    merged.append(item)
            merged = _with_write_root(merged, write_root)
            if merged != existing.get("context_paths"):
                existing["context_paths"] = merged
                validate(existing, source=str(project_file(root)))
                jsonio.write_json_atomic(
                    project_file(root), existing, mode=jsonio.PROJECT_FILE_MODE, dir_mode=None
                )
        return existing, False

    # A project that already carries in-project memory starts on layout 1 and needs
    # an explicit `devteam upgrade`; one that never had a v2 install is born on the
    # current layout, so it is clean from the first bind and has nothing to move.
    born_layout = (
        LAYOUT_MEMORY_IN_PROJECT if legacy_memory_dir(root).is_dir() else CURRENT_LAYOUT
    )
    committed = committed_identity(root, project_id)
    if committed is not None:
        # The layout is never taken from the commit: it records where the memory was
        # when the file was written, and what matters now is where it is. In-project
        # memory found beside a file that said layout 2 would be invisible to every
        # reader, and `devteam upgrade` would never offer to take it into the store.
        restored_paths = list(committed.get("context_paths", DEFAULT_CONTEXT_PATHS))
        for item in context_paths or []:
            if item not in restored_paths:
                restored_paths.append(item)
        data = dict(committed)
        data["layout"] = born_layout
        data["context_paths"] = _with_write_root(restored_paths, write_root)
    else:
        data = {
            "schema": SCHEMA,
            "project_id": project_id or str(uuid.uuid4()),
            "layout": born_layout,
            "context_paths": _with_write_root(
                list(context_paths or DEFAULT_CONTEXT_PATHS), write_root
            ),
        }
    validate(data, source=str(project_file(root)))
    jsonio.write_json_atomic(
        project_file(root), data, mode=jsonio.PROJECT_FILE_MODE, dir_mode=None
    )
    return data, True


def reassign_identity(root):
    """Give the project a brand-new ``project_id``.

    Used by ``doctor`` on the fork case, where two checkouts inherited the same
    identity. The old memory is left where it is — it belongs to whichever
    checkout keeps the original id.
    """
    data = load(root)
    if data is None:
        raise UsageError("{} has no {} to reassign".format(root, PROJECT_FILE))
    previous = data["project_id"]
    data["project_id"] = str(uuid.uuid4())
    jsonio.write_json_atomic(
        project_file(root), data, mode=jsonio.PROJECT_FILE_MODE, dir_mode=None
    )
    return previous, data["project_id"]


def context_paths(root):
    data = load(root)
    if data is None:
        return list(DEFAULT_CONTEXT_PATHS)
    return list(data.get("context_paths", DEFAULT_CONTEXT_PATHS))


def docs_layout(root):
    """The project's docs layout — ``development`` when the key or the file is absent."""
    data = load(root)
    if data is None:
        return DEFAULT_DOCS_LAYOUT
    return data.get("docs_layout", DEFAULT_DOCS_LAYOUT)


def set_docs_layout(root, value):
    """Record ``docs_layout`` in ``project.json``, keeping every other key."""
    data = load(root)
    if data is None:
        raise UsageError("{} is not a bound project".format(root))
    data["docs_layout"] = value
    validate(data, source=str(project_file(root)))
    jsonio.write_json_atomic(
        project_file(root), data, mode=jsonio.PROJECT_FILE_MODE, dir_mode=None
    )
    return data


def layout(root):
    """The recorded layout, defaulting to 1 for a project that predates the key."""
    data = load(root)
    if data is None:
        return LAYOUT_MEMORY_IN_PROJECT
    return int(data.get("layout", LAYOUT_MEMORY_IN_PROJECT))


def set_layout(root, value):
    data = load(root)
    if data is None:
        raise UsageError("{} is not a bound project".format(root))
    data["layout"] = int(value)
    validate(data, source=str(project_file(root)))
    jsonio.write_json_atomic(
        project_file(root), data, mode=jsonio.PROJECT_FILE_MODE, dir_mode=None
    )
    return data


#: ``docker.compose_files`` (ADR-0085): committed topology naming the compose files a checkout keeps
#: outside its root. Optional and additive — ``validate()`` ignores it so a bad value never makes the
#: whole file unreadable; ``docker.py`` reports it instead (``files_source: "invalid"``).
COMPOSE_FILE_SUFFIXES = (".yml", ".yaml")
MAX_COMPOSE_FILES = 20


def compose_files_value(data):
    """The raw ``docker.compose_files`` of a loaded ``project.json``; ``None`` when the key is absent."""
    block = data.get("docker") if isinstance(data, dict) else None
    if not isinstance(block, dict):
        return None
    return block.get("compose_files")


def check_compose_files(root, value):
    """``(relative paths, absolute paths, reason)`` for a ``docker.compose_files`` value.

    ``reason`` is ``None`` when the mapping is usable, else the first rule it breaks (ADR-0085 rule 2):
    a non-empty list of relative POSIX paths, none absolute on any platform, none with ``..``; each
    resolves (realpath) inside the checkout, is a regular file and ends in ``.yml`` or ``.yaml``.
    """
    from . import paths

    if not isinstance(value, list) or not value:
        return [], [], "docker.compose_files must be a non-empty list of paths"
    if len(value) > MAX_COMPOSE_FILES:
        return [], [], "docker.compose_files lists more than {} files".format(MAX_COMPOSE_FILES)
    real_root = os.path.realpath(str(root))
    relative, absolute = [], []
    for item in value:
        if not isinstance(item, str) or not item.strip() or "\0" in item:
            return [], [], "every compose file must be a non-empty string"
        if "\\" in item:
            return [], [], "compose file '{}' must use forward slashes".format(item)
        if paths.is_absolute_on_any_platform(item) or item.startswith("~"):
            return [], [], "compose file '{}' must be relative to the project root".format(item)
        parts = PurePosixPath(item).parts
        if not parts or ".." in parts:
            return [], [], "compose file '{}' must stay inside the project".format(item)
        if not item.lower().endswith(COMPOSE_FILE_SUFFIXES):
            return [], [], "compose file '{}' must end in .yml or .yaml".format(item)
        joined = os.path.join(str(root), *parts)
        real = os.path.realpath(joined)
        if real != real_root and not real.startswith(real_root.rstrip(os.sep) + os.sep):
            return [], [], "compose file '{}' resolves outside the project".format(item)
        if not os.path.isfile(real):
            return [], [], "compose file '{}' is not a regular file".format(item)
        norm_item = posixpath.normpath(item)
        if norm_item in relative:
            return [], [], "compose file '{}' is listed twice".format(item)
        relative.append(norm_item)
        absolute.append(os.path.normpath(joined))
    return relative, absolute, None


def compose_files_mapping(root):
    """``(state, relative, absolute, reason)`` of the mapping in ``root``'s ``project.json``.

    ``state`` is ``"none"`` (no key, or no readable file), ``"mapped"`` or ``"invalid"``.
    """
    try:
        data = load(root)
    except (EnvError, OSError):
        return "none", [], [], None
    value = compose_files_value(data)
    if value is None:
        return "none", [], [], None
    relative, absolute, reason = check_compose_files(root, value)
    if reason is not None:
        return "invalid", [], [], reason
    return "mapped", relative, absolute, None


def set_compose_files(root, files):
    """Write (or, with ``files=None``, remove) ``docker.compose_files``; every other key is kept.

    Locked and atomic; the file is never committed. Raises ``UsageError`` on an invalid ``files`` list.
    Returns the written ``project.json`` content.
    """
    from .lock import store_lock

    existing = load(root)
    if existing is None:
        raise UsageError("{} is not a bound project".format(root))
    relative = None
    if files is not None:
        relative, _absolute, reason = check_compose_files(root, list(files))
        if reason is not None:
            raise UsageError(reason, details={"reason": "invalid_mapping"})
    with store_lock("project-json-" + existing["project_id"]):
        data = load(root)
        if data is None:
            raise UsageError("{} is not a bound project".format(root))
        block = data.get("docker") if isinstance(data.get("docker"), dict) else {}
        block = dict(block)
        if relative is None:
            block.pop("compose_files", None)
        else:
            block["compose_files"] = relative
        if block:
            data["docker"] = block
        else:
            data.pop("docker", None)
        validate(data, source=str(project_file(root)))
        jsonio.write_json_atomic(
            project_file(root), data, mode=jsonio.PROJECT_FILE_MODE, dir_mode=None
        )
    return data


def set_environment(root, block):
    """Replace the ``environment`` key (ADR-0126); every other key is kept. True when the file was written.

    The caller has validated ``block``. Locked with the lock ``set_compose_files`` takes, atomic, never committed.
    """
    from .bind import require_inside
    from .lock import store_lock

    existing = load(root)
    if existing is None:
        raise UsageError("{} is not a bound project".format(root))
    with store_lock("project-json-" + existing["project_id"]):
        data = load(root)
        if data is None:
            raise UsageError("{} is not a bound project".format(root))
        if "environment" in data and json.dumps(data["environment"], sort_keys=True) == json.dumps(block, sort_keys=True):
            return False
        data["environment"] = block
        require_inside(project_file(root), root, "project.json")
        jsonio.write_json_atomic(project_file(root), data, mode=jsonio.PROJECT_FILE_MODE, dir_mode=None)
    return True


def legacy_memory_dir(root):
    """The in-project memory directory, whether or not it is still in use."""
    return Path(root) / PROJECT_DIR / LEGACY_MEMORY_DIR


#: Variables that would point git at another repository than the one ``root`` is in.
_GIT_ENV_OVERRIDES = ("GIT_DIR", "GIT_COMMON_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE")


def git_lines(root, *args):
    """Run ``git -C root <args>`` and return its stdout lines, or ``None`` on any failure.

    The repository is always the one ``root`` sits in: inherited ``GIT_DIR``-style
    variables (set inside a git hook, for instance) are dropped.
    """
    env = {k: v for k, v in os.environ.items() if k not in _GIT_ENV_OVERRIDES}
    try:
        done = subprocess.run(
            ["git", "-C", str(root)] + list(args),
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            env=env,
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if done.returncode != 0:
        return None
    return done.stdout.decode("utf-8", "replace").splitlines()


def git_common_dir(root):
    """The shared git directory for ``root``, resolved, or ``None`` outside a repository."""
    lines = git_lines(root, "rev-parse", "--git-common-dir")
    if not lines or not lines[0].strip():
        return None
    return Path(os.path.realpath(os.path.join(str(root), lines[0].strip())))


def main_checkout(root):
    """``root`` as seen from the main checkout when it sits inside a linked git worktree.

    A project bound in a subdirectory (``repo/apps/x``) keeps that offset: the answer for
    ``repo-wt/apps/x`` is ``repo/apps/x``, never the repository top. Falls back to
    ``root`` outside git, in a bare repository, or in the main checkout itself.
    """
    root = Path(root)
    lines = git_lines(root, "rev-parse", "--git-common-dir", "--git-dir", "--show-toplevel")
    if not lines or len(lines) < 3:
        return root
    common, git_dir, top = (
        Path(os.path.realpath(os.path.join(str(root), line.strip()))) for line in lines[:3]
    )
    if common == git_dir or common.name != ".git":
        return root
    try:
        offset = Path(os.path.realpath(str(root))).relative_to(top)
    except ValueError:
        return root
    return common.parent / offset


def is_worktree_of(bound, candidate):
    """Whether ``candidate`` is a linked worktree of the repository ``bound`` is in.

    Both sides have to agree. The repository of ``bound`` must list the path: a `.git`
    gitfile planted in a directory makes git inside it answer for whatever repository
    the file names, so a checkout cannot vouch for itself. And ``candidate`` must
    resolve to that same git directory: a listed path outlives its worktree until
    someone prunes it, and another clone can land there. A project bound in a
    subdirectory keeps its offset, as in :func:`main_checkout`. False outside git
    and on any failure.
    """
    common = git_common_dir(bound)
    if common is None or common != git_common_dir(candidate):
        return False
    top = git_lines(bound, "rev-parse", "--show-toplevel")
    listed = git_lines(bound, "-c", "core.fsmonitor=false", "worktree", "list", "--porcelain")
    if not top or not top[0].strip() or not listed:
        return False
    top = os.path.realpath(top[0].strip())
    try:
        offset = Path(os.path.realpath(str(bound))).relative_to(top)
    except ValueError:
        return False
    for line in listed:
        if not line.startswith("worktree "):
            continue
        base = os.path.realpath(line[len("worktree "):].strip())
        if base == top:
            continue
        try:
            if os.path.samefile(os.path.join(base, str(offset)), str(candidate)):
                return True
        except OSError:
            continue
    return False


def _require_id(root, project_id):
    pid = project_id
    if pid is None:
        data = load(root)
        pid = data["project_id"] if data else None
    if not pid:
        raise EnvError("cannot resolve the memory directory without a project_id")
    return pid


def memory_dir(root, project_id=None):
    """Where this project's **portable** memory lives, per its recorded layout.

    Session summary, project preferences — what the user wrote. Under layout 1 this
    is the same directory as :func:`state_dir`, because v2 kept both together.
    """
    from . import paths

    if layout(root) >= LAYOUT_MEMORY_IN_STORE:
        return paths.project_data_dir(_require_id(root, project_id))
    return legacy_memory_dir(root)


def state_dir(root, project_id=None):
    """Where this project's **machine-local** state lives (ADR-0013).

    ``state.json`` and the dot-markers: the installed version, the session id, the
    last update check — facts about this machine, not about the project.
    """
    from . import paths

    if layout(root) >= LAYOUT_MEMORY_IN_STORE:
        return paths.machine_project_dir(_require_id(root, project_id))
    return legacy_memory_dir(root)


def memory_dir_for_layout(root, project_id, target_layout):
    """Where portable memory lives under a given layout — used to plan a move."""
    from . import paths

    if target_layout >= LAYOUT_MEMORY_IN_STORE:
        return paths.project_data_dir(project_id)
    return legacy_memory_dir(root)


def state_dir_for_layout(root, project_id, target_layout):
    """Where machine-local state lives under a given layout."""
    from . import paths

    if target_layout >= LAYOUT_MEMORY_IN_STORE:
        return paths.machine_project_dir(project_id)
    return legacy_memory_dir(root)


def _write_pointer(root, name, resolved):
    target = Path(root) / PROJECT_DIR / name
    target.parent.mkdir(parents=True, exist_ok=True)
    # `with_name`, not `with_suffix`: `state-dir` has no suffix, but `memory-dir`
    # would have had `-dir` replaced rather than `.tmp` appended.
    tmp = target.with_name(name + ".tmp")
    tmp.write_text(str(resolved) + "\n", encoding="utf-8")
    tmp.replace(target)
    # `.as_posix()` on the manifest key only: this record's "path" feeds the
    # exclude block and the manifest alongside every artifact bind.py mints, all
    # of which are forward-slash (see bind.py's `_vendored_tree`). `resolved`
    # itself stays a native, absolute path — it is written to a pointer file a
    # shell hook reads back on this same machine, not compared as a string.
    return {"path": (Path(PROJECT_DIR) / name).as_posix(), "kind": "pointer"}


def write_pointers(root, project_id=None):
    """Record the resolved directories, for the hooks and the agent context order.

    `state-dir` names :func:`state_dir` because `scripts/lib/state.sh` resolves
    `state.json` through it; `memory-dir` names :func:`memory_dir` because the
    canonical context-loading order reads the session summary through it; `core-dir` names
    the store's core so a hook wrapper can heal a project whose `scripts` link vanished.

    Returns one manifest record per pointer. Both are projections of state that lives
    elsewhere, so a stale one is a bug rather than a user edit to preserve — which is
    why **every** path that changes where either directory resolves must call this.
    Missing that call from the store relocation made `state_get` return an empty
    string for every key, silently.
    """
    return [
        _write_pointer(root, STATE_DIR_POINTER, state_dir(root, project_id)),
        _write_pointer(root, MEMORY_DIR_POINTER, memory_dir(root, project_id)),
        _write_pointer(root, CORE_DIR_POINTER, core_dir_pointer()),
    ]


def core_dir_pointer():
    """What `core-dir` holds: the store's core directory, forward-slashed (see :data:`CORE_DIR_POINTER`)."""
    from . import paths

    return Path(paths.core_dir()).as_posix()


def write_state_pointer(root, project_id=None):
    """Backwards-compatible single-record form. Writes both pointers."""
    return write_pointers(root, project_id)[0]


def upgrade_available(root):
    """True when this project is on an older layout than the CLI implements."""
    return layout(root) < CURRENT_LAYOUT
