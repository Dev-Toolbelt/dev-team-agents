"""Migrate a v2 vendored install to a v3 bind.

Two rules govern this module, and both come from the No-Destruction Rule:

* The vendored framework trees are **moved** into a dated quarantine under the
  data store, never deleted. A wrong move is recoverable; a wrong delete is not.
* ``user-data/`` and ``docs/`` are not touched. Memory and project knowledge are
  the two things a migration must not be able to lose. Relocating memory into the
  data store is a later milestone with its own migration.

The vendored tree is tracked by git in a v2 install. This module reports every
path that has to leave the index, and removes them from it only when asked
(``untrack=True``, `devteam migrate --apply --untrack`): ``git rm -r --cached`` on
exactly the paths the plan listed, which touches the index and never the working
tree. Committing stays with the user.

Two v2 shapes are converted:

``root``
    The framework vendored at ``.dev-team-agents/`` (v2.1.0 and later).
``pre-root``
    The framework at ``.claude/dev-team-agents/``, memory at ``.claude/user-data/``
    and docs at ``.claude/docs/`` (before v2.1.0). The tree is quarantined like the
    root one; the memory is moved to ``.dev-team-agents/user-data/`` (layout 1, which
    `devteam upgrade` then takes into the store); the docs stay where they are and
    are added to ``context_paths``.

A pre-root install can also sit beside a root tree, when an update vendored the
new layout without removing the old one. ``detect`` reports that root tree as the
``secondary`` install and both are quarantined, each in its own group.

Either shape can also carry its ``.claude/`` links as **real copies** — a tool that
copied the project dereferencing links, or a checkout without symlink support,
materialized them (see ``bind.v2_copy``) — and the real files a v2 Codex or
opencode installer rendered under ``.codex/`` or ``.opencode/`` (see
``providers.is_v2_render``), with the ledger that installer may have kept. Those
copies are quarantined with the tree. A project left with only the copies — an
earlier migration that quarantined the tree and then had its bind refused on
them — is migrated the same way. Files a v3 bind manifest claims are never copies:
they are that bind's own output.

Every check the bind runs happens before the first move: a refused bind leaves the
project exactly as it was found.
"""

from __future__ import annotations

import os
import subprocess
import time
from pathlib import Path

from . import bind as bind_module
from . import credentials_local, paths, project, providers, quarantine, registry, versions
from .errors import ConflictError, UsageError

#: Everything a v2 install placed under ``.dev-team-agents/`` that a bind
#: replaces. Anything else found there is reported and left alone. ``plugins``
#: shipped with v2 from ADR-0019 on, and the bind refuses a real tree there
#: (`bind.RUNTIME_TREES`), so leaving it out made every such migration fail.
VENDORED_TREES = versions.CORE_TREES + ("CLAUDE-md", "plugins")
VENDORED_FILES = ("VERSION", "CHANGELOG.md", "CLAUDE.md", "README.md")

#: What the release archives carried by mistake until ADR-0071 (decision 5): this
#: repository's own `.dev-team-agents/` and three root dot files, so a v2 install left a
#: nested `.dev-team-agents/.dev-team-agents/` holding another project's `project.json`
#: and a `core-dir` from the machine that committed it. Nothing in a bind writes these
#: names there. They leave with the tree they arrived with, and only with it: found
#: without a vendored tree beside them they stay `unrecognised`, because a name alone
#: does not make a project a v2 install.
PACKAGING_LEFTOVERS = (project.PROJECT_DIR, ".gitattributes", ".gitleaks.toml", ".gitleaksignore")

#: Never quarantined, never rewritten.
PRESERVED = ("user-data", "project.json", ".worktree-session", ".learn-last-run")


#: Where a v2 install lived before v2.1.0 moved it to the project root.
PRE_ROOT_DIR = Path(project.PRE_ROOT_DIR)

#: The two v2 shapes, by where the framework was vendored.
LAYOUT_ROOT = "root"
LAYOUT_PRE_ROOT = "pre-root"

#: Paths per `git rm` call: a Claude install commits ~155 links, and an argv has a
#: ceiling on every platform.
UNTRACK_BATCH = 100


def pre_root_install(project_root):
    """True when a pre-v2.1.0 install still sits at ``.claude/dev-team-agents/``.

    The single answer for `bind`, `migrate` and `doctor`. It passed `bind`'s v2
    refusal once, which only looked at the project root, and collided halfway
    through on the relative links it had committed.
    """
    return (Path(project_root) / PRE_ROOT_DIR).is_dir()


def pre_root_error(project_root):
    """`bind`'s refusal for a pre-root install, and `doctor`'s finding: migrate it."""
    root = Path(project_root)
    return ConflictError(
        "{} has a v2 install from before v2.1.0 at {}/ — binding would collide with the "
        "links it committed".format(root, PRE_ROOT_DIR.as_posix()),
        hint="Run `devteam migrate` — it shows a plan first, moves the old install into "
        "a dated quarantine, keeps its memory, and binds.",
        # The reason the desktop app keys its migrate repair on (ADR-0011).
        details={"path": str(root / PRE_ROOT_DIR), "reason": bind_module.V2_INSTALL_REASON},
    )


def detect(project_root):
    """What a v2 install looks like on disk, as a plain report.

    ``layout`` is ``root`` or ``pre-root`` (see the module docstring) and
    ``install_dir`` the project-relative directory the framework was vendored in.
    A pre-root install is quarantined whole, so every child but its own
    ``user-data`` counts as vendored — the tree carried directories (``workflows``)
    no later version shipped.
    """
    root = Path(project_root)
    root_install = _root_install(root)
    if pre_root_install(root):
        install_rel = PRE_ROOT_DIR.as_posix()
        install_dir = root / PRE_ROOT_DIR
        children = sorted(install_dir.iterdir(), key=lambda child: child.name)
        trees = [c.name for c in children if c.is_dir() and not paths.is_link(c) and c.name not in PRESERVED]
        files = [c.name for c in children if not (c.is_dir() and not paths.is_link(c)) and c.name not in PRESERVED]
        return {
            "is_v2": True,
            "layout": LAYOUT_PRE_ROOT,
            "install_dir": install_rel,
            "vendored_trees": trees,
            "vendored_files": files,
            "unrecognised": root_install["unrecognised"] if root_install["vendored_trees"] else [],
            "has_user_data": (root / project.PRE_ROOT_MEMORY_DIR).is_dir()
            or (install_dir / "user-data").is_dir(),
            "already_bound": project.load(root) is not None,
            # An update to v2.1.0+ that vendored the new tree at the root and never
            # removed the old one leaves both. Reported, so the migration vacates both:
            # the bind refuses any real tree at `.dev-team-agents/<name>`, and leaving
            # the root one out made every `migrate` refuse before it moved anything.
            "secondary": (
                {
                    "install_dir": project.PROJECT_DIR,
                    "vendored_trees": root_install["vendored_trees"],
                    "vendored_files": root_install["vendored_files"],
                }
                if root_install["vendored_trees"]
                else None
            ),
        }
    return {
        "is_v2": bool(root_install["vendored_trees"]),
        "layout": LAYOUT_ROOT,
        "install_dir": project.PROJECT_DIR,
        "vendored_trees": root_install["vendored_trees"],
        "vendored_files": root_install["vendored_files"],
        "unrecognised": root_install["unrecognised"],
        "has_user_data": (root / project.PROJECT_DIR / "user-data").is_dir(),
        "already_bound": project.load(root) is not None,
        "secondary": None,
    }


def _root_install(root):
    """The trees and files a v2.1.0+ install vendored at ``.dev-team-agents/``."""
    install_dir = Path(root) / project.PROJECT_DIR
    trees = [
        name
        for name in VENDORED_TREES
        if (install_dir / name).is_dir() and not paths.is_link(install_dir / name)
    ]
    files = [name for name in VENDORED_FILES if (install_dir / name).is_file()]
    leftovers = []
    if trees:
        # Real entries only, like the trees above: a link is somebody's decision, and
        # the move would carry what it points at.
        leftovers = [
            name
            for name in PACKAGING_LEFTOVERS
            if (install_dir / name).exists() and not paths.is_link(install_dir / name)
        ]
        files += leftovers
    unknown = []
    if install_dir.is_dir():
        known = (
            set(VENDORED_TREES) | set(VENDORED_FILES) | set(PRESERVED) | {"resolved"} | set(leftovers)
        )
        for child in sorted(install_dir.iterdir()):
            if child.name not in known:
                unknown.append(child.name)
    return {"vendored_trees": trees, "vendored_files": files, "unrecognised": unknown}


#: Quarantine group for the root tree that sits beside a pre-root install, kept apart
#: from it: both carry a `scripts/`, a `skills/` and so on.
SECONDARY_GROUP = "v2-install/root"


def vendored_paths(found):
    """Every vendored path the migration moves, as ``(project-relative path, group)``.

    The single answer for the plan's actions, its tracked list, the bind's ``vacated``
    set and the moves themselves, so the four can never name different paths.
    """
    entries = [
        ("{}/{}".format(found["install_dir"], name), "v2-install")
        for name in found["vendored_trees"] + found["vendored_files"]
    ]
    secondary = found.get("secondary")
    if secondary:
        entries += [
            ("{}/{}".format(secondary["install_dir"], name), SECONDARY_GROUP)
            for name in secondary["vendored_trees"] + secondary["vendored_files"]
        ]
    return entries


def leftover_trees(project_root):
    """The v2 trees still vendored under ``.dev-team-agents/``, or ``[]``.

    A registered vendored- or copy-mode bind puts real trees there on purpose, and
    reporting them would tell the user to quarantine the layout they chose. A vendored
    bind owns every tree; a copy bind writes only ``bind.RUNTIME_TREES``, so an
    ``agents/`` or ``commands/`` beside it is still a leftover. `bind`'s refusal reads
    this; `doctor`, which also reports a pre-root install, reads `leftover_installs`.
    """
    found = detect(project_root)
    if not found["is_v2"] or found["layout"] != LAYOUT_ROOT:
        return []
    identity = project.load(project_root)
    entry = registry.get(identity["project_id"]) if identity is not None else None
    if not _bind_owns_root_tree(entry):
        return found["vendored_trees"]
    if entry.get("mode") == "vendored":
        return []
    return [name for name in found["vendored_trees"] if name not in bind_module.RUNTIME_TREES]


#: Bind modes that write real trees at `.dev-team-agents/<name>` themselves.
ROOT_TREE_MODES = ("vendored", "copy")


def _bind_owns_root_tree(entry):
    """Whether a registered bind wrote the real trees at the root itself."""
    return entry is not None and entry.get("mode") in ROOT_TREE_MODES


def leftover_installs(project_root):
    """Every v2 install still on disk, as ``[{"install_dir", "trees"}]``.

    `doctor`'s answer for a bound project, where `leftover_trees` sees only the root
    layout: a pre-root install, and a root tree left beside one, are reported with the
    directory each sits in. ``trees`` holds the vendored files too — `migrate` moves
    both. The root tree of a vendored- or copy-mode bind is that bind's own.
    """
    root = Path(project_root)
    pre_root_dir = root / PRE_ROOT_DIR
    if paths.is_link(pre_root_dir) or (
        pre_root_dir.exists()
        and os.path.commonpath([os.path.realpath(str(root)), os.path.realpath(str(pre_root_dir))])
        != os.path.realpath(str(root))
    ):
        # Listing it would print the names of a directory outside the project, and
        # `migrate` refuses to move it anyway.
        return [{"install_dir": PRE_ROOT_DIR.as_posix(), "trees": [], "note": "a symlink, not inspected"}]
    try:
        found = detect(root)
    except OSError as exc:
        where = Path(exc.filename) if exc.filename else root
        try:
            where = where.relative_to(root)
        except ValueError:
            pass
        return [{"install_dir": where.as_posix(), "trees": [], "note": "not readable: {}".format(exc.strerror or exc)}]
    if not found["is_v2"]:
        return []
    installs = []
    if found["layout"] == LAYOUT_PRE_ROOT:
        pre_root = found["vendored_trees"] + found["vendored_files"]
        if pre_root:
            installs.append({"install_dir": found["install_dir"], "trees": pre_root})
        secondary = found["secondary"] or {}
        root_names = secondary.get("vendored_trees", []) + secondary.get("vendored_files", [])
    else:
        root_names = found["vendored_trees"] + found["vendored_files"]
    if root_names:
        identity = project.load(project_root)
        entry = registry.get(identity["project_id"]) if identity is not None else None
        if not _bind_owns_root_tree(entry):
            installs.append({"install_dir": project.PROJECT_DIR, "trees": root_names})
    return installs


#: Names listed per install before the rest are counted: a pre-root install lists
#: every child, so a hostile repository controls how many there are.
DESCRIBE_LIMIT = 8


def _printable(name):
    """A name with control characters replaced: it ends up in terminal output."""
    return "".join(char if char.isprintable() else "?" for char in name)


def describe_installs(installs):
    """``agents, scripts under .claude/dev-team-agents/; scripts under .dev-team-agents/``.

    ``""`` for an empty list; callers only describe installs they found.
    """
    parts = []
    for item in installs:
        if item.get("note"):
            parts.append("{}/ is {}".format(_printable(item["install_dir"]), _printable(item["note"])))
            continue
        names = [_printable(name) for name in item["trees"][:DESCRIBE_LIMIT]]
        extra = len(item["trees"]) - DESCRIBE_LIMIT
        if extra > 0:
            names.append("and {} more".format(extra))
        parts.append("{} under {}/".format(", ".join(names), item["install_dir"]))
    return "; ".join(parts)


def _tracked_v2_links(project_root):
    """Tracked symlinks that point into a v2 install directory, either layout.

    What a v2 install committed, and what a bind replaces with links into this
    machine's store — before any bind has run there is no manifest to read, so the
    plan finds them from git's own record: mode 120000 entries whose target resolves
    inside the install directory.
    """
    root = Path(project_root)
    try:
        result = subprocess.run(
            ["git", "ls-files", "-s", "-z"],
            cwd=str(root),
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            check=False,
        )
    except OSError:
        return []
    if result.returncode != 0:
        return []
    links = []
    for record in result.stdout.decode("utf-8", "replace").split("\0"):
        meta, _, path = record.partition("\t")
        if path and meta.startswith("120000 "):
            links.append((path, meta.split()[1]))
    if not links:
        return []
    # The committed target, not the working tree's: after a bind the link on disk
    # already points into the store, and the plan must still name it. One
    # `cat-file --batch` for every blob — a Claude install commits ~155 links.
    try:
        shown = subprocess.run(
            ["git", "cat-file", "--batch"],
            cwd=str(root),
            input="".join(blob + "\n" for _, blob in links).encode("utf-8"),
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            check=False,
        )
    except OSError:
        return []
    output = shown.stdout
    install_dirs = [
        os.path.abspath(str(root / project.PROJECT_DIR)),
        os.path.abspath(str(root / PRE_ROOT_DIR)),
    ]
    found = []
    offset = 0
    for path, _blob in links:
        # Each answer is "<sha> <type> <size>\n<content>\n".
        header_end = output.index(b"\n", offset)
        size = int(output[offset:header_end].split()[2])
        start = header_end + 1
        target = Path(output[start : start + size].decode("utf-8", "replace"))
        offset = start + size + 1
        if not target.is_absolute():
            target = (root / path).parent / target
        resolved = os.path.normpath(os.path.abspath(str(target)))
        for install_dir in install_dirs:
            try:
                if os.path.commonpath([install_dir, resolved]) == install_dir:
                    found.append(path)
                    break
            except ValueError:
                continue
    return sorted(found)


def tracked_artifacts(project_root):
    """Bind artifacts git tracks — from the manifest once bound, from git before."""
    identity = project.load(project_root)
    # Only a registered project's manifest is current: an unbind that kept its
    # artifacts leaves the last manifest behind, and trusting it would report what a
    # bind that no longer exists once wrote.
    if identity is not None and registry.get(identity["project_id"]) is not None:
        manifest = bind_module.read_manifest(identity["project_id"])
        if manifest.get("artifacts"):
            return bind_module.tracked_artifacts(project_root, manifest)
    return _tracked_v2_links(project_root)


def _git_tracked(project_root, relative):
    """Whether git has ``relative`` in the index — decides the advisory."""
    try:
        result = subprocess.run(
            ["git", "ls-files", "--error-unmatch", relative],
            cwd=str(project_root),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
    except OSError:
        return False
    return result.returncode == 0


def _memory_moves(project_root, found):
    """Where a pre-root install's memory goes: ``.dev-team-agents/user-data/``.

    Moved, never quarantined — memory is one of the two things a migration must not
    be able to lose — and to the layout-1 location rather than into the store, so
    `devteam upgrade` (reviewed, confirmed) stays the one path memory takes there.
    Refused when two candidates exist or the target is taken: merging two memory
    directories is a judgement this module does not make.
    """
    if found["layout"] != LAYOUT_PRE_ROOT:
        return []
    root = Path(project_root)
    target = "{}/{}".format(project.PROJECT_DIR, project.LEGACY_MEMORY_DIR)
    candidates = [
        rel
        for rel in (project.PRE_ROOT_MEMORY_DIR, "{}/user-data".format(PRE_ROOT_DIR.as_posix()))
        if (root / rel).is_dir() and not paths.is_link(root / rel)
    ]
    if not candidates:
        return []
    if len(candidates) > 1 or (root / target).exists():
        taken = candidates[1:] if len(candidates) > 1 else [target]
        raise ConflictError(
            "{}: memory would move from {} to {}, but {} already holds memory".format(
                root, candidates[0], target, taken[0]
            ),
            hint="Merge the two directories by hand, keep one, then run `devteam migrate` again.",
            details={"from": candidates, "to": target},
        )
    return [{"from": candidates[0], "to": target}]


def _context_paths_added(project_root, found):
    """A pre-root install's docs, left where they are and made visible to agents."""
    if found["layout"] != LAYOUT_PRE_ROOT or not (Path(project_root) / project.PRE_ROOT_DOCS_DIR).is_dir():
        return []
    identity = project.load(project_root)
    current = identity.get("context_paths", []) if identity else project.DEFAULT_CONTEXT_PATHS
    return [] if project.PRE_ROOT_DOCS_DIR in current else [project.PRE_ROOT_DOCS_DIR]


def _docs_write_root(project_root, added):
    """``.claude/docs`` when it is being added and the current write root does not exist.

    Appended after a missing ``docs/``, the pre-root docs would be a read-only extra while
    agents write to a folder the project does not have. A symlinked ``.claude/docs`` is never
    promoted: as the write root it would send agents' writes wherever the link points.
    """
    if project.PRE_ROOT_DOCS_DIR not in added:
        return None
    if paths.is_link(Path(project_root) / project.PRE_ROOT_DOCS_DIR):
        return None
    return None if (Path(project_root) / _current_write_root(project_root)).is_dir() else project.PRE_ROOT_DOCS_DIR


def _current_write_root(project_root):
    identity = project.load(project_root)
    return ((identity or {}).get("context_paths") or project.DEFAULT_CONTEXT_PATHS)[0]


def _git_tracked_many(project_root, relatives):
    """The subset of ``relatives`` (files or directories) git has in the index."""
    relatives = sorted(set(relatives))
    tracked = set()
    for start in range(0, len(relatives), UNTRACK_BATCH):
        batch = relatives[start : start + UNTRACK_BATCH]
        try:
            result = subprocess.run(
                ["git", "ls-files", "-z", "--", *batch],
                cwd=str(project_root),
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                check=False,
            )
        except OSError:
            return []
        if result.returncode != 0:
            return []
        for path in result.stdout.decode("utf-8", "replace").split("\0"):
            for rel in batch:
                if path == rel or path.startswith(rel + "/"):
                    tracked.add(rel)
    return sorted(tracked)


def _copy_group(rel):
    """Quarantine group for a v2 copy: its provider folder, kept apart from the tree."""
    path = Path(rel)
    if path.parent.as_posix() == project.PROJECT_DIR:
        return "v2-install"  # a provider ledger, beside the tree it belonged to
    if path.parts[0] != ".claude":
        return "v2-install/{}/{}".format(path.parts[0].lstrip("."), path.parent.name)
    return "v2-install/claude/{}".format(path.parent.name)


def plan(root=None, provider_names=None, mode="auto", pin=None):
    """Describe what a migration would do. Reads only."""
    project_root = project.resolve_root(root)
    found = detect(project_root)
    identity = project.load(project_root)
    known_id = registry.registered_id(project_root, identity)
    entry = registry.get(known_id) if known_id is not None else None
    # The copies a bind would refuse on, named against the version that bind resolves.
    version_dir = versions.require(
        versions.resolve(pin if pin is not None else (entry or {}).get("pin"))
    )
    selected = list(provider_names) if provider_names else providers.detect(project_root)
    manifest = bind_module.read_manifest(known_id) if known_id is not None else {}
    claimed = {item.get("path") for item in manifest.get("artifacts", [])}
    copies = bind_module.v2_copies(version_dir, project_root)
    delegated = bind_module.v2_delegated_copies(version_dir, project_root, selected, claimed=claimed)
    copies += delegated
    if delegated:
        # Its ledger would go on vouching for paths the bind now records itself.
        copies += bind_module.provider_ledgers(project_root, selected)
    if not found["is_v2"] and not copies:
        raise UsageError(
            "{} has no vendored v2 install to migrate".format(project_root),
            hint="Use `devteam bind` for a project that was never installed.",
        )

    # A v3 `--mode=vendored` bind looks exactly like a v2 install on disk: the
    # same trees in the same place. Without this check, migrating one silently
    # reversed the mode the user chose — and `vendored` exists precisely for CI,
    # containers and air-gapped repos where `link` into a per-developer absolute
    # path does not work.
    if entry is not None and entry.get("mode") == "vendored" and found["layout"] == LAYOUT_ROOT:
        raise UsageError(
            "{} is already bound in vendored mode, not a v2 install".format(project_root),
            hint=(
                "Nothing to migrate. To change modes run "
                "`devteam bind --mode link` (or --mode copy) instead."
            ),
        )
    if _bind_owns_root_tree(entry) and found.get("secondary"):
        # The same guard for a stale pre-root directory beside a vendored bind: the
        # root tree is that bind's own, not a second v2 install.
        found = dict(found, secondary=None)

    install_rel = found["install_dir"]
    memory = _memory_moves(project_root, found)
    added = _context_paths_added(project_root, found)
    tracked = [rel for rel, _group in vendored_paths(found) if _git_tracked(project_root, rel)]
    # Memory that git tracks leaves the index with the rest: its new home is
    # machine-local and excluded, so the old path would only ever show as deleted.
    tracked += [move["from"] for move in memory if _git_tracked(project_root, move["from"])]
    tracked += _git_tracked_many(project_root, copies)
    # An identity with no registry entry is ours but unbound — typically what an
    # earlier bind attempt left before it was refused. Adopted, not replaced: the id
    # may already be committed.
    adopts = identity is not None and entry is None

    # The reverse case: registered, but the file is gone. The registry's id is restored
    # so the bind keeps its manifest, preferences and memory instead of starting a
    # second entry for the same path.
    restores = identity is None and known_id is not None

    actions = []
    if restores and project.committed_identity(project_root, known_id) is not None:
        actions.append(
            "restore {}/project.json from the last commit (registered project_id {}); "
            "the layout follows where the memory is now".format(project.PROJECT_DIR, known_id)
        )
    elif restores:
        actions.append(
            "restore {}/project.json with the registered project_id {} — {}".format(
                project.PROJECT_DIR, known_id, project.NO_COMMITTED_IDENTITY
            )
        )
    elif identity is None:
        actions.append("create {}/project.json with a new project_id".format(project.PROJECT_DIR))
    elif adopts:
        actions.append(
            "adopt the existing {}/project.json — it is not registered, so an earlier "
            "bind attempt left it".format(project.PROJECT_DIR)
        )
    for move in memory:
        actions.append(
            "move the memory in {} to {} (kept, not quarantined; `devteam upgrade` then "
            "takes it into the store)".format(move["from"], move["to"])
        )
    write_root = _docs_write_root(project_root, added)
    for path in added:
        if path == write_root:
            actions.append(
                "add {} to context_paths as the write root — there is no {} folder "
                "(the docs stay where they are; /devteam:health-check can move them to "
                "docs/ later)".format(path, _current_write_root(project_root))
            )
        else:
            actions.append("add {} to context_paths (the docs stay where they are)".format(path))
    for rel, _group in vendored_paths(found):
        actions.append("move {} into the data-store quarantine".format(rel))
    if copies:
        # Every file by name: a file the project edited would otherwise be replaced
        # under a folder name nobody looked inside.
        actions.append(
            "move {} real copy(ies) of the v2 install's provider files into the "
            "data-store quarantine: {}".format(len(copies), ", ".join(sorted(copies)))
        )
    actions.append("bind providers: {} (mode={})".format(", ".join(selected), mode))
    if found["layout"] == LAYOUT_PRE_ROOT:
        actions.append(
            "repoint the hooks in .claude/settings.json and replace the links into {}/".format(
                install_rel
            )
        )
    actions.append("write the managed .gitignore block")
    tracked_links = tracked_artifacts(project_root)
    if tracked or tracked_links:
        actions.append(
            "{} path(s) are tracked by git: `--untrack` removes them from the index "
            "(the files stay on disk); otherwise commit a `git rm -r --cached`".format(
                len(tracked) + len(tracked_links)
            )
        )

    return {
        "path": str(project_root),
        "layout": found["layout"],
        "install_dir": install_rel,
        "detected": found,
        "providers": selected,
        "mode": mode,
        "actions": actions,
        "adopts_identity": adopts,
        "restores_identity": known_id if restores else None,
        "memory_moves": memory,
        "context_paths_added": added,
        "git_tracked": tracked,
        "git_tracked_artifacts": tracked_links,
        "v2_copies": copies,
        "preserved": list(PRESERVED),
    }


def _retire_pre_root_links(project_root):
    """Unlink what still points into the quarantined pre-root tree, after the bind.

    The bind replaced every link it recreates; these are the rest — a skill renamed
    or removed since v2.0 — now dangling. A symlink holds no content, which is why
    unlinking one is not a destruction (the same rule `bind._retire_artifact` uses).
    """
    root = Path(project_root)
    install_dir = os.path.abspath(str(root / PRE_ROOT_DIR))
    retired = []
    for folder in ("agents", "commands", "skills"):
        base = root / ".claude" / folder
        if not base.is_dir() or paths.is_link(base):
            continue
        for child in sorted(base.iterdir(), key=lambda item: item.name):
            if not paths.is_link(child):
                continue
            target = Path(os.readlink(str(child)))
            if not target.is_absolute():
                target = child.parent / target
            resolved = os.path.normpath(os.path.abspath(str(target)))
            try:
                inside = os.path.commonpath([install_dir, resolved]) == install_dir
            except ValueError:
                inside = False
            if inside:
                paths.remove_link(child)
                retired.append(child.relative_to(root).as_posix())
    return retired


def _in_git_work_tree(project_root):
    try:
        result = subprocess.run(
            ["git", "rev-parse", "--is-inside-work-tree"],
            cwd=str(project_root),
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            check=False,
        )
    except OSError:
        return False
    return result.returncode == 0 and result.stdout.strip() == b"true"


def untrack(project_root, relatives):
    """``git rm -r --cached`` on exactly ``relatives``. Returns ``(done, problem)``.

    The one git command this CLI runs on a user's repository, and only when asked:
    ``--cached`` removes index entries and never touches a file on disk, nothing is
    committed, and no path outside the plan's own list is ever named. A failure is
    reported, not raised — the migration itself already succeeded.
    """
    relatives = sorted(set(relatives))
    if not relatives:
        return [], None
    if not _in_git_work_tree(project_root):
        return [], "{} is not inside a git work tree; nothing to untrack".format(project_root)
    done = []
    for start in range(0, len(relatives), UNTRACK_BATCH):
        batch = relatives[start : start + UNTRACK_BATCH]
        try:
            result = subprocess.run(
                ["git", "rm", "-r", "--cached", "--quiet", "--ignore-unmatch", "--", *batch],
                cwd=str(project_root),
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
                check=False,
            )
        except OSError as exc:
            return done, "git could not run: {}".format(exc)
        if result.returncode != 0:
            detail = result.stderr.decode("utf-8", "replace").strip().splitlines()
            return done, "git rm --cached failed: {}".format(detail[-1] if detail else result.returncode)
        done.extend(batch)
    return done, None


def apply(root=None, provider_names=None, mode="auto", pin=None, emitter=None, untrack_paths=False):
    """Perform the migration described by :func:`plan`.

    ``untrack_paths`` also removes from git's index every path the plan reported as
    tracked (see :func:`untrack`); without it they are only reported.
    """
    preview = plan(root, provider_names=provider_names, mode=mode, pin=pin)
    project_root = Path(preview["path"])
    found = preview["detected"]

    # The bind's own refusals, before anything moves. Checked after the moves, a
    # refusal left the tree quarantined and `project.json` written on a project that
    # neither `bind` nor `migrate` could then take further.
    # A committed `.dev-team-agents` or `.claude/dev-team-agents` symlink would carry
    # the vendored moves, the memory move or `project.json` out of the tree; each is
    # refused here, before any of them is written.
    for rel, _group in vendored_paths(found):
        bind_module.require_inside(project_root / rel, project_root, what="v2 install")
    for move in preview["memory_moves"]:
        bind_module.require_inside(project_root / move["to"], project_root, what="memory target")
    bind_module.require_inside(
        project_root / project.PROJECT_DIR / "project.json", project_root, what="project identity"
    )
    vacated = {rel for rel, _group in vendored_paths(found)} | set(preview["v2_copies"])
    bind_module.check(
        project_root, provider_names=preview["providers"], mode=mode, pin=pin, vacated=vacated
    )
    # The bind at the end refuses a project a workflow is running in. Asked here, before the
    # first move, because a bind refused after the moves strands the project half migrated.
    bind_module.refuse_while_workflow_runs(project_root, "migrated")

    # Memory before identity: `project.ensure` picks layout 1 because memory is at
    # `.dev-team-agents/user-data/`, which is what makes `devteam upgrade` offer the
    # move into the store afterwards.
    for move in preview["memory_moves"]:
        target = project_root / move["to"]
        target.parent.mkdir(parents=True, exist_ok=True)
        os.rename(str(project_root / move["from"]), str(target))

    # Identity next: quarantine is keyed by project_id, and the vendored trees
    # move before the bind runs. Binding first would let the bind's own stale
    # pruning claim those trees, which is the wrong owner for them and would
    # report them under the wrong heading.
    context_paths = (
        project.DEFAULT_CONTEXT_PATHS + preview["context_paths_added"]
        if preview["context_paths_added"]
        else None
    )
    if (
        emitter is not None
        and preview["restores_identity"]
        and project.committed_identity(project_root, preview["restores_identity"]) is None
    ):
        emitter.warn("project.json is rebuilt from the registry: " + project.NO_COMMITTED_IDENTITY)
    identity, _created = project.ensure(
        project_root,
        context_paths=context_paths,
        project_id=preview["restores_identity"],
        # Recomputed rather than carried in the preview (whose --json shape is fixed): the
        # memory moves above never touch docs/, .claude/docs or a context path.
        write_root=_docs_write_root(project_root, preview["context_paths_added"]),
    )
    project_id = identity["project_id"]
    if (
        preview["memory_moves"]
        and preview["adopts_identity"]
        and identity.get("layout") != project.LAYOUT_MEMORY_IN_PROJECT
    ):
        # The adopted identity was born on layout 2 because, when the failed bind
        # wrote it, the project had no memory at `.dev-team-agents/user-data/`. It
        # has now, and a layout-2 project reads memory from the store only: left
        # alone, the memory just moved would be invisible, and `devteam upgrade`
        # would never offer to take it there.
        project.set_layout(project_root, project.LAYOUT_MEMORY_IN_PROJECT)

    stamp = time.strftime("%Y-%m-%d")
    quarantined = []
    # Through a symlinked `.claude` / `.codex` a copy would be another tree's; refuse
    # before anything has moved, not halfway through.
    for rel in preview["v2_copies"]:
        bind_module.require_inside(project_root / rel, project_root, what="v2 copy")
    for rel, group in vendored_paths(found):
        source = bind_module.require_inside(project_root / rel, project_root, what="v2 install")
        destination = quarantine.move(source, project_id, group=group, stamp=stamp)
        if destination is not None:
            quarantined.append({"from": rel, "to": str(destination)})
    for rel in preview["v2_copies"]:
        # Checked again at the move: the plan was read before the bind's preflight,
        # and a parent swapped for a link since would carry the move out of the tree.
        source = bind_module.require_inside(project_root / rel, project_root, what="v2 copy")
        if paths.is_link(source):
            continue
        destination = quarantine.move(
            project_root / rel, project_id, group=_copy_group(rel), stamp=stamp
        )
        if destination is not None:
            quarantined.append({"from": rel, "to": str(destination)})
    if preview["layout"] == LAYOUT_PRE_ROOT:
        try:
            # Emptied above; a leftover keeps it, and is reported.
            (project_root / preview["install_dir"]).rmdir()
        except OSError:
            pass

    bind_result = bind_module.bind(
        project_root,
        provider_names=preview["providers"],
        mode=mode,
        pin=pin,
        emitter=emitter,
    )
    retired_links = (
        _retire_pre_root_links(project_root) if preview["layout"] == LAYOUT_PRE_ROOT else []
    )

    # Recomputed from the manifest the bind just wrote: that is the authoritative
    # list, and it can differ from the plan's git-derived guess.
    tracked_links = tracked_artifacts(project_root)
    untracked, untrack_problem = [], None
    if untrack_paths:
        untracked, untrack_problem = untrack(
            project_root, preview["git_tracked"] + tracked_links + retired_links
        )

    credentials_report = credentials_local.relocate_safely(project_root, bind_result["project_id"])

    return {
        "path": str(project_root),
        "layout": preview["layout"],
        "project_id": bind_result["project_id"],
        "version": bind_result["version"],
        "mode": bind_result["mode"],
        "providers": bind_result["providers"],
        "adopted_identity": preview["adopts_identity"],
        "restored_identity": preview["restores_identity"],
        "memory_moved": preview["memory_moves"],
        "context_paths_added": preview["context_paths_added"],
        "quarantined": quarantined,
        "quarantine_dir": str(quarantine.target_dir(project_id, "v2-install", stamp))
        if quarantined
        else None,
        "retired_links": retired_links,
        "credentials_local": credentials_report,
        "git_tracked": preview["git_tracked"],
        "git_tracked_artifacts": tracked_links,
        "untracked": untracked,
        "untrack_problem": untrack_problem,
        "preserved": list(PRESERVED),
        "unrecognised": found["unrecognised"],
    }
