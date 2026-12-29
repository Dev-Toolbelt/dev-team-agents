"""Bind, sync and unbind a project against the versioned core (ADR-0007).

A bind is fully reconstructible: the only authoritative files in the project are
``project.json`` and ``user-data/``. Everything else — provider links or copies,
ignore blocks — is regenerated from the store by ``devteam sync``.

Every artifact this module creates is recorded in a per-project manifest, and it
only ever removes paths that manifest claims, or symlinks pointing into the
store. A path it does not recognise is a conflict, never something to overwrite.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from . import plugin_instructions, plugin_mcp, plugins as plugins_module
from . import claude_grant, credentials_local, default_agent, gitignore, hooks, instruction_setup, jsonio, paths, prefs, project, providers, quarantine, registry, versions
from .errors import ConflictError, DevteamError, EnvError, UsageError

MODES = ("auto", "link", "copy", "vendored")
MANIFEST_SCHEMA = 1

#: Ignored in the project's own ``.gitignore``: paths every developer on the
#: project needs ignored. ``project.json`` is deliberately absent — it is
#: committed (ADR-0008).
#:
#: The two ``user-data/`` lines are **layout-1 only** and live in their own tuple
#: below, because a layout-2 project has no ``user-data/`` at all: its memory moved
#: into the store, and ``upgrade.RETIRED_GITIGNORE_ENTRIES`` deliberately removes the
#: directory line when it goes. Writing them unconditionally meant the next ``bind``
#: or ``sync`` put back exactly what ``upgrade`` had just retired, so an upgraded
#: project got a dirty ``.gitignore`` on every sync, forever, naming a directory that
#: does not exist. Observed on this repository's own install, right after its upgrade.
PROJECT_GITIGNORE_ENTRIES = (
    ".dev-team-agents/resolved/",
    ".dev-team-agents/VERSION",
    ".dev-team-agents/.worktree-session",
    ".dev-team-agents/.learn-last-run",
    # ADR-0024: the one location of the local credentials file, on both layouts.
    ".dev-team-agents/credentials.local.json",
    ".dev-team-agents/credentials.local.json.*",
    ".worktrees/",
    # ADR-0062: the personal `orchestrator_default` lands here, never in the committed settings.json.
    ".claude/settings.local.json",
    # `devteam export` defaults to the cache directory, but `--to .` is one keystroke
    # away and the archive can hold credential references and a quarantined
    # pre-upgrade memory directory. Never a thing to commit.
    "devteam-data-*.tar.gz",
    # ADR-0075: the CodeGraph plugin's index is machine-built and regenerable.
    ".codegraph/",
    # A workflow command's working files (`workflow.SCRATCH_DIR`), removed after each step.
    "/.devteam-tmp/",
)

#: Ignore lines that only make sense while a project's memory is still inside it.
#: `graphify.json`'s negation travels with the directory line: it keeps a file a project
#: kept from the retired Graphify plugin tracked *inside* `user-data/`, so it is meaningless once there is no
#: `user-data/` — and `upgrade` keeps it out of its retired list for the opposite
#: reason, that a layout-1 project must not lose it.
LEGACY_MEMORY_GITIGNORE_ENTRIES = (
    ".dev-team-agents/user-data/",
    "!.dev-team-agents/user-data/graphify.json",
)


def project_gitignore_entries(project_root):
    """The `.gitignore` entries for this project, given the layout it records."""
    entries = list(PROJECT_GITIGNORE_ENTRIES)
    if project.layout(project_root) == project.LAYOUT_MEMORY_IN_PROJECT:
        entries = list(LEGACY_MEMORY_GITIGNORE_ENTRIES) + entries
    return entries



def manifest_file(project_id):
    # Machine-local (ADR-0013): every artifact path in it is absolute, and two
    # machines binding the same repository produce two different manifests.
    return paths.machine_project_dir(project_id) / "bind-manifest.json"


def read_manifest(project_id):
    return jsonio.read_json(manifest_file(project_id), default=None) or {}


def restore_git_hygiene(project_root, project_id, manifest=None):
    """Restore bind-owned ignore state after another command initialized Git."""
    root = Path(project_root)
    changed, action = gitignore.apply_managed_block(
        root / ".gitignore", project_gitignore_entries(root)
    )
    manifest = read_manifest(project_id) if manifest is None else manifest
    exclude = gitignore.local_exclude_file(root)
    exclude_action = "skipped"
    if exclude is not None and manifest.get("mode") != "vendored":
        entries = sorted({item["path"] for item in manifest.get("artifacts", [])
                          if item.get("kind") in MACHINE_LOCAL_KINDS})
        _, exclude_action = gitignore.apply_managed_block(exclude, entries)
    return changed, action, exclude_action


# The implementation moved to `gitignore.local_exclude_file`, because `upgrade` needs it
# too and a second copy of the linked-worktree walk is the kind of duplication that
# diverges. Kept as a module-level alias so the call sites below read unchanged.
_local_exclude_file = gitignore.local_exclude_file


#: Artifact kinds that belong to one machine and must never be in git: a link names
#: an absolute path into this machine's store, a copy is regenerated by every sync,
#: and a pointer, the resolved preferences and a delegated provider tree are
#: projections of machine-local state. An allowlist, not a denylist: a kind added
#: later is exempt until someone decides it is machine-local, rather than silently
#: telling users to untrack a file they own. `settings` is the one kind left out on
#: purpose — `.claude/settings.json` is the project's own file, merged into, and
#: committing it is how a teammate gets the hooks.
MACHINE_LOCAL_KINDS = frozenset({"link", "copy", "pointer", "resolved", "delegated"})


def tracked_artifacts(project_root, manifest):
    """Machine-local bind artifacts that git still tracks, sorted.

    A path in `.git/info/exclude` is ignored only while it is untracked — so a v2
    install, which committed its relative links, keeps them tracked after a bind has
    replaced them with absolute links into this machine's store, and the next commit
    hands every teammate a link to a directory they do not have. Empty in vendored
    mode, where committing the tree is the point, and outside a git repository.

    One `git ls-files` call for every path, not one per artifact: a Claude bind has
    ~160 of them and doctor runs on every session start.
    """
    if manifest.get("mode") == "vendored":
        return []
    candidates = sorted(
        {
            item["path"]
            for item in manifest.get("artifacts", [])
            if item.get("path") and item.get("kind") in MACHINE_LOCAL_KINDS
        }
    )
    if not candidates:
        return []
    try:
        result = subprocess.run(
            ["git", "ls-files", "-z", "--"] + candidates,
            cwd=str(project_root),
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            check=False,
        )
    except OSError:
        return []
    if result.returncode != 0:
        return []
    listed = [p for p in result.stdout.decode("utf-8", "replace").split("\0") if p]
    # `ls-files -- <dir>` lists the files under a tracked directory, not the directory
    # itself, so each listed file is mapped back to the artifact that contains it.
    tracked = set()
    for path in listed:
        for candidate in candidates:
            if path == candidate or path.startswith(candidate + "/"):
                tracked.add(candidate)
                break
    return sorted(tracked)


def symlink_supported(project_root):
    """Whether link mode can work here: probe, rather than guess from the platform name.

    Windows with Developer Mode on supports symlinks; Windows without it does not, but
    lets any user create a junction, which link mode falls back to (`paths.make_dir_link`).
    A filesystem mounted without either capability answers no. Only an attempt answers
    the question.
    """
    probe_root = Path(project_root) / project.PROJECT_DIR
    # A probe that created the directory removes it again: the bind may still be
    # refused, and a refused bind must leave no `.dev-team-agents/` behind (a pre-v2.1.0
    # install's `migrate-to-root.sh` refuses to move onto one).
    created = not probe_root.exists()
    try:
        probe_root.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=str(probe_root)) as tmp:
            target = Path(tmp) / "target"
            target.mkdir()
            link = Path(tmp) / "link"
            paths.make_dir_link(target, link)
            linked = paths.is_link(link)
            if linked:
                paths.remove_link(link)  # a junction must go before the temp dir is removed
            return linked
    except (OSError, NotImplementedError, AttributeError):
        return False
    finally:
        if created:
            try:
                probe_root.rmdir()  # only ever empty here; never removes content
            except OSError:
                pass


def resolve_mode(requested, project_root):
    """``(mode, reason)`` — reason is set only when ``auto`` had to fall back."""
    if requested not in MODES:
        raise UsageError("unknown mode {!r} (expected one of: {})".format(requested, ", ".join(MODES)))
    if requested == "vendored":
        return "vendored", None
    if requested == "copy":
        return "copy", None
    if requested == "link":
        if not symlink_supported(project_root):
            raise EnvError(
                "this filesystem cannot create symlinks or junctions, so --mode=link is impossible",
                hint="Use --mode=copy (or --mode=auto), or move the project to a local NTFS or "
                "APFS/ext4 volume and retry.",
            )
        return "link", None
    if symlink_supported(project_root):
        return "link", None
    return "copy", "symlinks and junctions are unavailable here"


def _is_managed_path(rel, path, previous_paths, project_root):
    """True when ``path`` is something dev-team-agents created and may replace.

    These count as managed: a path this project's own manifest claims, a symlink
    into the versioned core (a v3 artifact), a symlink into the project's own
    ``.dev-team-agents/`` (a **v2** artifact — the relative links `install.sh`
    created), and a symlink — or its checkout as a stub file — into *another*
    machine's core store (a v3 artifact committed elsewhere, `_is_core_link_text`).
    The v2 case is what lets a v2 install be taken over without asking the user to
    delete anything by hand.
    """
    path = Path(path)
    if rel and rel in previous_paths:
        return True
    if not paths.is_link(path):
        return _foreign_core_link_file(path, project_root)
    try:
        raw_target = os.readlink(str(path))
    except OSError:
        return False
    target = Path(raw_target)
    if not target.is_absolute():
        target = path.parent / target
    # The pre-v2.1.0 install directory too: `migrate` quarantines that tree and then
    # binds, and the links it committed (`.claude/agents/dev-team ->
    # ../dev-team-agents/agents`, one per skill) are v2 artifacts like any other.
    # `devteam bind` itself never gets here with one — it refuses that shape first.
    roots = [
        paths.core_dir(),
        Path(project_root) / project.PROJECT_DIR,
        Path(project_root) / project.PRE_ROOT_DIR,
    ]
    if any(_is_inside(target, root) for root in roots):
        return True
    return _is_core_link_text(raw_target)


#: A v3 bind artifact's link target in any machine's core store:
#: ``<absolute>/core/versions/<version>/<tree>``, where ``<tree>`` is a tree a bind links
#: (``skills`` itself for the opencode and Codex skills link) or up to two levels below
#: ``skills``. Absolute only (POSIX, MSYS
#: ``/c/…``, drive, UNC or ``\\?\``): a bind never writes a relative one.
_CORE_LINK_TARGET = re.compile(
    r"^(?:[A-Za-z]:|//\?/[A-Za-z]:)?/(?:.*/)?core/versions/\d+\.\d+\.\d+[0-9A-Za-z.+-]*/"
    r"(?:agents|commands|scripts|templates|plugins|skills(?:/[^/]+){0,2})/?$"
)


def _is_core_link_text(target):
    """True when a link target names a tree in *a* core store, this machine's or another's.

    A bind made on one machine and committed carries that machine's absolute store
    path (`/Users/<name>/Library/Application Support/dev-team-agents/core/versions/
    2.50.2/agents`). Another machine cannot resolve it, but the shape alone proves the
    link is a bind artifact: it holds no content, and the bind may replace it.
    """
    if not target:
        return False
    text = target.replace("\\", "/")
    # A bind never writes `.` or `..` into a link; one built from them is not its shape.
    if any(part in (".", "..") for part in text.split("/")):
        return False
    return _CORE_LINK_TARGET.search(text) is not None


def _foreign_core_link_file(path, project_root):
    """True when ``path`` is a committed core-store link that a checkout wrote as a file.

    Git without symlink support writes each link as a regular file holding its target
    (`providers.read_link_stub` decodes that and the MSYS and Cygwin shapes). The stub
    must live inside the project, as in `_v2_link_file`.
    """
    try:
        require_inside(path, project_root)
    except ConflictError:
        return False
    target = providers.read_link_stub(path)
    return target is not None and _is_core_link_text(target)


def _is_inside(candidate, root):
    r"""Containment by path components, on both sides fully resolved.

    ``realpath`` on both is what makes this correct on macOS, where ``/var`` is a
    symlink to ``/private/var``: comparing a resolved root against an unresolved
    target would report a path as foreign and refuse to replace an artifact
    dev-team-agents itself created. ``relative_to`` rather than ``startswith``
    compares whole components, so a sibling named ``core-backup`` is not read as
    living inside ``core``.

    ``paths.realpath_normalized`` rather than a bare ``os.path.realpath`` is what
    makes this correct on Windows: ``candidate`` is frequently a symlink target
    read back with ``os.readlink``, which always carries the ``\\?\`` extended
    prefix, while ``root`` is a plain, never-linked-through path that does not
    reliably pick up the same prefix from ``realpath``. Without normalizing both,
    a link this module created its own bind is read back as foreign.
    """
    return paths.is_inside(candidate, root)


def _resolved_location(path):
    """Where ``path`` lives, with its parents resolved but the leaf not followed."""
    path = Path(path)
    try:
        parent = Path(os.path.realpath(str(path.parent)))
    except OSError:
        parent = path.parent
    return parent / path.name


def require_inside(candidate, project_root, what="path"):
    """Refuse to touch anything that resolves outside the project.

    A repository can commit ``.dev-team-agents`` or ``.claude`` as a **symlink**
    — git tracks symlinks natively — and every write below used to follow it,
    because ``mkdir(parents=True)`` and ``rmtree`` traverse links. A clone of a
    hostile or merely careless repo could therefore have its bind land anywhere,
    and a vendored bind could delete a directory in the user's home.

    ``_is_inside`` already compared paths correctly and simply was not called on
    this question. This is that call.
    """
    # Resolve the PARENT, then re-attach the name. Resolving the artifact itself
    # would follow it: a bind artifact is a symlink into the store, so its
    # realpath is legitimately outside the project and every check would refuse
    # the very paths dev-team-agents created. Resolving the parent still catches
    # the case that matters — a symlinked `.claude` or `.dev-team-agents`
    # relocating the write out of the tree.
    # Compared directly rather than through `_is_inside`, which resolves the whole
    # candidate — and resolving a bind artifact follows it into the store.
    located = _resolved_location(candidate)
    try:
        root = Path(os.path.realpath(str(project_root)))
        located.relative_to(root)
        return Path(candidate)
    except (ValueError, OSError):
        pass
    raise ConflictError(
        "{} resolves outside the project: {}".format(what, candidate),
        hint=(
            "A path inside the project (or one of its parents) is a symlink pointing "
            "elsewhere. dev-team-agents will not write or delete through it."
        ),
        details={"path": str(candidate), "project_root": str(project_root)},
    )


def _mkdir_within(directory, project_root):
    """Create ``directory`` one component at a time, never through a symlink."""
    directory = Path(directory)
    require_inside(directory, project_root, what="artifact parent")
    root = Path(project_root).resolve()
    try:
        relative = directory.resolve().relative_to(root)
    except ValueError as exc:  # pragma: no cover - require_inside already checked
        raise ConflictError("cannot create {} outside the project".format(directory)) from exc
    current = root
    for part in relative.parts:
        current = current / part
        if paths.is_link(current):
            raise ConflictError(
                "{} is a symlink; refusing to create artifacts through it".format(current),
                hint="Remove or repoint that link, then run `devteam sync` again.",
            )
        if not current.exists():
            current.mkdir()
    return current


def _retire_artifact(path, project_id, project_root, group="replaced"):
    """Retire one artifact. Links (symlinks and junctions) are removed; real content is quarantined.

    A link holds no content and ``sync`` recreates it, so unlinking is free.
    A real file or directory is the only copy of whatever is inside it — in
    ``copy`` and ``vendored`` modes that includes anything the user added — so it
    is **moved**, never deleted. Returns ``("unlinked", None)`` or
    ``("quarantined", destination)``.
    """
    path = Path(path)
    require_inside(path, project_root, what="artifact")
    if paths.is_link(path):
        paths.remove_link(path)  # a junction too: removes the link, never the store's files
        return "unlinked", None
    destination = quarantine.move(path, project_id, group=group)
    return "quarantined", destination


def _foreign_path_error(dest):
    return ConflictError(
        "{} already exists and was not created by dev-team-agents".format(dest),
        # `bind`, not only `sync`: a first bind lands here too, on a project that has
        # nothing to sync yet.
        hint="Move or remove it, then run `devteam bind` again (or `devteam sync` for a "
        "project that is already bound).",
        details={"path": str(dest)},
    )


#: ``details.reason`` on every refusal whose answer is `devteam migrate` — machine-readable,
#: so a client offers the migration instead of parsing the hint.
V2_INSTALL_REASON = "v2-install"

#: ``details.reason`` on a command that needs a bound project and found no ``project.json``,
#: or found one the registry binds to no live directory while the store holds its id (`upgrade`).
NOT_BOUND_REASON = "not-bound"


def _v2_runtime_tree_error(dest, rel):
    return ConflictError(
        "{} is a v2 vendored tree, where this bind links {}".format(dest, rel),
        hint="Run `devteam migrate` — it shows a plan first, binds, and moves the "
        "old tree into a dated quarantine rather than deleting it.",
        details={"path": str(dest), "reason": V2_INSTALL_REASON},
    )


def _v2_copy_error(dest, rel):
    return ConflictError(
        "{} is a copy of a v2 install's {}, where this bind links it".format(dest, rel),
        hint="Run `devteam migrate` — it shows a plan first, binds, and moves the "
        "copy into a dated quarantine rather than deleting it.",
        details={"path": str(dest), "reason": V2_INSTALL_REASON},
    )


def _v2_link_file(path, project_root):
    """True when ``path`` is a v2 symlink that a checkout wrote as a plain file.

    The stub itself must live inside the project — a committed `.claude` or `.codex`
    symlink would otherwise hand migrate a file from another tree to move. Its
    target must land inside the project's v2 install directory (either layout),
    resolved lexically: it need not exist, the install may already be gone.
    """
    try:
        require_inside(path, project_root)
    except ConflictError:
        return False
    target = providers.read_link_stub(path)
    if target is None:
        return False
    target = paths.msys_drive_path(target.replace("\\", "/"))
    resolved = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(str(path))), target))
    root = os.path.abspath(str(project_root))
    for install in (project.PROJECT_DIR, project.PRE_ROOT_DIR):
        install_dir = os.path.normpath(os.path.join(root, install))
        try:
            if os.path.commonpath([install_dir, resolved]) == install_dir:
                return True
        except ValueError:
            continue
    return False


def _frontmatter_name(skill_file):
    try:
        with open(str(skill_file), encoding="utf-8") as stream:
            if stream.readline().strip() != "---":
                return None
            for _ in range(50):
                line = stream.readline()
                if not line or line.strip() == "---":
                    return None
                key, _, value = line.partition(":")
                if key.strip() == "name":
                    return value.strip().strip("\"'")
    except (OSError, UnicodeDecodeError):
        return None
    return None


#: Frontmatter `name` values a framework skill shipped under before `name` had to
#: equal its directory. A v2 copy made then still carries the old value
#: (`shadcn` was `shadcn-ui` from v1.0.0 to v2.18.x). A project's own skill under an
#: alias at that exact path is quarantined, not refused: moved, never deleted.
V2_SKILL_NAME_ALIASES = {
    "shadcn": ("shadcn-ui",),
}


def v2_copy(rel, dest, version_dir, project_root):
    """True when ``dest`` is a v2 install's ``rel`` link, materialized as real content.

    v2 committed relative links (`.claude/agents/dev-team -> ../../.dev-team-agents/
    agents`, one per skill). A tool that copies a project dereferencing links, or a
    checkout without symlink support, turns them into real directories or text files,
    which `_is_managed_path` cannot vouch for. Only content that is recognisably the
    framework's counts — the agents or commands directory holding nothing but `.md`
    files, at least one named like the framework's own; a skill whose frontmatter
    `name` is the framework skill's, or one it shipped under (`V2_SKILL_NAME_ALIASES`)
    — so a project's own directory at the same path is still refused as foreign.
    """
    dest = Path(dest)
    if paths.is_link(dest) or not dest.exists():
        return False
    if dest.is_file():
        return _v2_link_file(dest, project_root)
    parts = Path(rel).parts
    if len(parts) != 3 or parts[0] != ".claude":
        return False
    if parts[1] in ("agents", "commands"):
        known = {item.name for item in (Path(version_dir) / parts[1]).glob("*.md")}
        entries = list(dest.iterdir())
        return (
            bool(entries)
            and all(
                item.is_file() and not paths.is_link(item) and item.suffix == ".md" for item in entries
            )
            and any(item.name in known for item in entries)
        )
    if parts[1] == "skills":
        name = _frontmatter_name(dest / "SKILL.md")
        return name == parts[2] or name in V2_SKILL_NAME_ALIASES.get(parts[2], ())
    return False


def v2_copies(version_dir, project_root):
    """Every Claude artifact path holding a materialized v2 copy, project-relative."""
    root = Path(project_root)
    found = [
        rel_path.as_posix()
        for rel_path, source in providers.claude_artifacts(version_dir)
        # A real directory at a third-party skill's path is the project's own copy:
        # v2 never shipped that category, so it cannot be a v2 install's (ADR-0047).
        if not providers.is_third_party_skill(source)
        and v2_copy(rel_path.as_posix(), root / rel_path, version_dir, project_root)
    ]
    # The Codex / opencode skills link a v2 install made, written as a file.
    found += [rel for rel in providers.V2_SKILL_LINKS if _v2_link_file(root / rel, project_root)]
    return found


def kept_project_skills(version_dir, project_root, previous_paths):
    """Claude paths of vendored third-party skills the project already has its own copy of.

    A project that installed `impeccable` itself has a real `.claude/skills/impeccable`
    the framework did not create. Refusing the bind over it would break every sync of
    that project, and replacing it would swap the project's chosen version for ours —
    so the project's copy is kept, the framework's link is not written, and the bind
    warns (ADR-0047). Only the third-party category gets this: a framework skill name
    collision is still refused.
    """
    root = Path(project_root)
    kept = []
    for rel_path, source in providers.claude_artifacts(version_dir):
        if not providers.is_third_party_skill(source):
            continue
        rel = rel_path.as_posix()
        dest = root / rel_path
        if (dest.exists() or paths.is_link(dest)) and not _is_managed_path(
            rel, dest, previous_paths, project_root
        ):
            kept.append(rel)
    return kept


def _provider_ledger(provider, project_root):
    """Paths a standalone v2 installer recorded as its own, or an empty set."""
    ledger = Path(project_root) / project.PROJECT_DIR / (".provider-owned-" + provider)
    text = providers.read_regular_file(ledger)
    return {line.strip().rstrip("/") for line in (text or "").splitlines() if line.strip()}


def _in_ledger(rel, ledger):
    # An old ledger recorded whole directories, like the old manifest did.
    return any(rel == entry or rel.startswith(entry + "/") for entry in ledger)


def provider_ledgers(project_root, provider_names):
    """Project-relative ledger files the selected delegated providers left behind."""
    root = Path(project_root)
    found = []
    for provider_name in provider_names:
        if provider_name not in providers.DELEGATED_INSTALLERS:
            continue
        rel = "{}/.provider-owned-{}".format(project.PROJECT_DIR, provider_name)
        if (root / rel).is_file() and not paths.is_link(root / rel):
            found.append(rel)
    return found


def v2_delegated_copies(version_dir, project_root, provider_names, claimed=frozenset(), targets=None):
    """Every delegated-provider target holding real v2 installer output, project-relative.

    A target counts when it is real content that no bind manifest claims (``claimed``:
    a v3 bind writes these same files, and they are its own, not a v2 install's) and
    either the installer's ledger lists it or its content is recognisably a render
    (:func:`providers.is_v2_render`). A target under a symlinked parent is left to the
    preflight, which refuses it. ``targets`` reuses a ``{provider: [rel]}`` already
    computed, so the installer is not asked twice.
    """
    root = Path(project_root)
    found = []
    for provider_name in provider_names:
        if provider_name not in providers.DELEGATED_INSTALLERS:
            continue
        ledger = _provider_ledger(provider_name, project_root)
        listed = (targets or {}).get(provider_name)
        if listed is None:
            listed = providers.delegated_targets(provider_name, version_dir, project_root)
        for rel in listed:
            dest = root / rel
            if rel in claimed or paths.is_link(dest) or not dest.exists():
                continue
            try:
                require_inside(dest, project_root, what="artifact")
            except ConflictError:
                continue
            if _in_ledger(rel, ledger) or providers.is_v2_render(rel, dest, version_dir):
                found.append(rel)
    return found


def _v2_delegated_error(dest, rel):
    return ConflictError(
        "{} is a v2 installer's {}, where this bind installs it".format(dest, rel),
        hint="Run `devteam migrate` — it shows a plan first, binds, and moves the "
        "old file into a dated quarantine rather than deleting it.",
        details={"path": str(dest), "reason": V2_INSTALL_REASON},
    )


def _preflight(
    version_dir,
    project_root,
    mode,
    selected,
    previous_paths,
    previous_copies,
    previous_artifacts=(),
    vacated=frozenset(),
):
    """Refuse a bind that would collide, before anything is written.

    The same conditions `_materialize`, `_runtime_root` and the delegated installers
    refuse on, checked for every destination of every selected provider up front.
    Found in the middle of the bind, a collision left `project.json` behind on a
    project that was never bound — and a pre-v2.1.0 install's own
    `migrate-to-root.sh` then refused to run, because `.dev-team-agents/` existed.

    Every mode, vendored included: vendored re-vendors (quarantines) only its own
    trees under `.dev-team-agents/`. A provider path outside them that the project
    owns is refused there exactly as in link mode — moving a project's own agent out
    of the way to install one of the same name silently changes which agent runs.

    Returns ``{provider: targets}`` for the delegated providers, and the subset of
    those targets that already exist and are framework-owned, which the installer is
    told to trust. Both are computed once here and reused by the bind.
    """
    delegated = {}
    owned = {}
    root = Path(project_root)
    # Vendored links the Claude tree whatever the selection (`_vendored_tree`).
    if "claude" in selected or mode == "vendored":
        kept = set(kept_project_skills(version_dir, project_root, previous_paths))
        for rel_path, _source in providers.claude_artifacts(version_dir):
            rel = rel_path.as_posix()
            dest = root / rel_path
            if rel in vacated or rel in kept or not (dest.exists() or paths.is_link(dest)):
                continue
            if _is_managed_path(rel, dest, previous_paths, project_root):
                continue
            if v2_copy(rel, dest, version_dir, project_root):
                raise _v2_copy_error(dest, rel)
            raise _foreign_path_error(dest)
    # Vendored mode puts real trees at these paths on purpose; it has no runtime links.
    for name in RUNTIME_TREES if mode != "vendored" else ():
        rel = (Path(project.PROJECT_DIR) / name).as_posix()
        dest = root / rel
        if rel in vacated:
            continue
        if dest.is_dir() and not paths.is_link(dest) and rel not in previous_copies:
            raise _v2_runtime_tree_error(dest, rel)
        if name == "plugins" and not (Path(version_dir) / name).exists():
            continue  # `_runtime_root` skips it too
        if (dest.exists() or paths.is_link(dest)) and not _is_managed_path(rel, dest, previous_paths, project_root):
            raise _foreign_path_error(dest)
    for provider_name in selected:
        if provider_name not in providers.DELEGATED_INSTALLERS:
            continue
        targets = providers.delegated_targets(provider_name, version_dir, project_root)
        # A committed `.codex -> ~/.codex` would otherwise land the framework's files
        # in the user's global config: the installers write through the link.
        extra = list(providers.MERGED_PROJECT_FILES.get(provider_name, ()))
        if provider_name == "codex":
            extra.append(providers.CODEX_HOOKS_FILE)
        for rel in list(targets) + extra:
            require_inside(root / rel, project_root, what="artifact")
        claimed = set(previous_paths) | set(providers.legacy_owned(previous_artifacts, targets))
        # The installer's own ledger is proof of ownership in this layer too (ADR-0022,
        # Decision 2): a standalone install followed by a bind is not a collision.
        ledger = _provider_ledger(provider_name, project_root)
        claimed |= {rel for rel in targets if _in_ledger(rel, ledger)}
        existing = []
        for rel in targets:
            dest = root / rel
            if rel in vacated or not (dest.exists() or paths.is_link(dest)):
                continue
            if not _is_managed_path(rel, dest, claimed, project_root):
                if rel in providers.V2_SKILL_LINKS and _v2_link_file(dest, project_root):
                    raise _v2_copy_error(dest, rel)
                if providers.is_v2_render(rel, dest, version_dir):
                    raise _v2_delegated_error(dest, rel)
                raise _foreign_path_error(dest)
            existing.append(rel)
        delegated[provider_name] = targets
        owned[provider_name] = existing
    return delegated, owned


def _materialize(source, dest, mode, previous_paths, rel, project_root, project_id, retired):
    """Create one artifact, returning ``link`` or ``copy``.

    ``retired`` collects anything moved to quarantine, so a caller can report it.
    """
    source = Path(source)
    dest = Path(dest)
    if not source.exists():
        raise EnvError("core is missing {}".format(source))

    require_inside(dest, project_root, what="artifact")

    if dest.exists() or paths.is_link(dest):
        if not _is_managed_path(rel, dest, previous_paths, project_root):
            raise _foreign_path_error(dest)
        action, destination = _retire_artifact(dest, project_id, project_root)
        if action == "quarantined":
            retired.append({"path": rel, "to": str(destination)})

    _mkdir_within(dest.parent, project_root)
    try:
        if mode == "link":
            if source.is_dir():
                paths.make_dir_link(source, dest)  # a junction on Windows without symlinks
            else:
                os.symlink(str(source), str(dest))
            return "link"
        if source.is_dir():
            shutil.copytree(str(source), str(dest), symlinks=False)
        else:
            shutil.copy2(str(source), str(dest))
    except OSError as exc:
        raise EnvError(
            "cannot create {}: {}".format(dest, exc),
            hint="Check permissions on the project directory.",
        ) from exc
    return "copy"


def _vendored_tree(version_dir, project_root, previous_paths, project_id, retired):
    """v2 layout: the framework inside the project, with relative links.

    Every existing framework tree under `.dev-team-agents/` is **quarantined**, never
    deleted, and re-vendored. A Claude artifact path is replaced only when
    `_preflight` found it framework-owned; a project-owned one refused the bind before
    this ran. The previous code had
    a delete branch justified as "a v2 install being re-vendored is the
    documented update" — which is exactly the judgment call the No-Destruction
    Rule says not to make: a hand-written agent sitting in that directory is
    indistinguishable from a framework file, and it was destroyed.
    """
    install_dir = Path(project_root) / project.PROJECT_DIR
    require_inside(install_dir, project_root, what="install directory")
    created = []
    for name in versions.CORE_TREES:
        source = Path(version_dir) / name
        if not source.is_dir():
            continue
        dest = install_dir / name
        # `.as_posix()`, not `str()`: this path is stored in the manifest, the
        # local exclude block and `.gitignore` — all of which are read back by
        # `_is_managed_path`/`unbind`/`doctor` as plain strings, or interpreted by
        # git, which only understands forward slashes in an ignore pattern. A
        # native-separator string here matched nothing on Windows: bind's own
        # artifacts went un-ignored and every manifest lookup keyed on this
        # string missed.
        rel = Path(project.PROJECT_DIR, name).as_posix()
        if dest.exists() or paths.is_link(dest):
            action, destination = _retire_artifact(
                dest, project_id, project_root, group="revendored"
            )
            if action == "quarantined":
                retired.append({"path": rel, "to": str(destination)})
        _mkdir_within(dest.parent, project_root)
        shutil.copytree(str(source), str(dest), symlinks=False)
        created.append({"path": rel, "kind": "copy"})

    kept = set(kept_project_skills(install_dir, project_root, previous_paths))
    for rel_path, source in providers.claude_artifacts(install_dir):
        dest = Path(project_root) / rel_path
        rel = rel_path.as_posix()
        if rel in kept:
            continue
        require_inside(dest, project_root, what="artifact")
        if dest.exists() or paths.is_link(dest):
            action, destination = _retire_artifact(dest, project_id, project_root)
            if action == "quarantined":
                retired.append({"path": rel, "to": str(destination)})
        _mkdir_within(dest.parent, project_root)
        depth = len(rel_path.parts) - 1
        relative_target = Path(*([".."] * depth)) / source.relative_to(Path(project_root))
        # `.as_posix()`: this string is the symlink's on-disk target, not merely a
        # value this process reads back. A backslash target resolves fine on the
        # Windows checkout that created it, but the whole point of a *relative*
        # vendored link is that a POSIX clone of the same repository can follow
        # it too — and a POSIX symlink reader has no notion of `\` as a separator.
        try:
            os.symlink(relative_target.as_posix(), str(dest), target_is_directory=True)
        except OSError as exc:
            if os.name != "nt" or getattr(exc, "winerror", None) != paths._NO_SYMLINK_PRIVILEGE:
                raise
            # A junction is absolute, so it would not survive the commit vendored mode is
            # for. Without symlinks, vendor the tree itself: a clone gets real files.
            try:
                shutil.copytree(str(source), str(dest), symlinks=False)
            except OSError as copy_exc:
                raise EnvError("cannot create {}: {}".format(dest, copy_exc)) from copy_exc
            created.append({"path": rel, "kind": "copy"})
            continue
        created.append({"path": rel, "kind": "relative-link"})
    return created


def _stamp_installed_version(project_root, project_id, version):
    """Record the resolved version where the v2 readers already look.

    `/devteam:version`, the session banner and telemetry all read
    `installed_version` from `state.json`, and no v3 path wrote it — so a migrated
    project reported its v2 number forever. Retiring the key and repointing those
    four readers is a later decision; stamping it is what makes them truthful now.
    """
    state_file = project.state_dir(project_root, project_id) / "state.json"
    state = jsonio.read_json(state_file, default=None)
    if state is None:
        state = {}
    if not isinstance(state, dict):
        return None
    if state.get("installed_version") == version:
        return state_file
    state["installed_version"] = version
    jsonio.write_json_atomic(state_file, state)
    return state_file


def _other_checkouts_bound(project_id, project_root):
    """True when another live checkout of the same repository is still bound."""
    entry = registry.get(project_id) or {}
    candidates = [entry.get("path")] + list(entry.get("worktrees", []))
    target = str(Path(project_root).resolve())
    for candidate in candidates:
        if not candidate or candidate == target:
            continue
        if Path(candidate).is_dir():
            return True
    return False


def _git_common_dir(path):
    """The shared git directory for ``path``, or ``None`` outside a repository."""
    return project.git_common_dir(path)


def _same_git_repository(path_a, path_b):
    """True when both paths are checkouts of one repository (a linked worktree).

    A worktree of a bound repository carries the **committed** ``project.json``,
    so it presents the same ``project_id`` at a second path — which is exactly the
    shape of the fork collision. Telling the two apart matters because this
    repository's own CLAUDE.md mandates worktrees: treating one as a fork told the
    user to reassign an identity in a tracked file on a feature branch, which on
    merge would rename the main checkout's identity and orphan its memory.
    """
    common_a = _git_common_dir(path_a)
    common_b = _git_common_dir(path_b)
    return common_a is not None and common_a == common_b


#: The version trees the framework's own text reaches by a project-relative path:
#: 121 references to `.dev-team-agents/scripts/…` (hooks, `new-adr.sh`,
#: the reuse and design-token lints), 17 to
#: `.dev-team-agents/templates/…`, and the plugin manifests and hook scripts under
#: `.dev-team-agents/plugins/…` (ADR-0019; the per-project *settings* live beside it in
#: `plugin-settings/`, never inside this link). `skills` is here because shipped text loads
#: a skill body by path, `.dev-team-agents/skills/<category>/<name>/SKILL.md`: one literal
#: path for every provider, whatever that provider's own skills folder looks like. Agents
#: and commands are not read through `.dev-team-agents/`.
#: A core version without one of these trees (`plugins/` before ADR-0019) is skipped
#: rather than refused, so an older pinned version still binds.
RUNTIME_TREES = ("scripts", "templates", "plugins", "skills")


def _runtime_root(version_dir, project_root, mode, previous_paths, previous_copies, project_id, retired):
    """Link the trees the framework's text names, exactly where it names them.

    This used to be one `core` pointer to the whole version, on the claim that it
    resolved every project-relative reference. It resolved none of them: the text says
    `.dev-team-agents/scripts/new-adr.sh`, the pointer made
    `.dev-team-agents/core/scripts/new-adr.sh`, and the reuse and design-token Stop
    gates — which run the lint beside the hook under `.dev-team-agents/scripts/` and
    exit 0 when it is absent — were silently off in every v3 project. Linking each tree at the path
    the text already uses fixes all of them without rewriting a reference, and makes
    `settings.json`'s hook path the same one a v2 install used.

    A real directory at one of these paths is a v2 vendored tree unless the previous
    manifest records a `copy` there — the path alone is not enough: a link-mode bind
    lists the same path for its link, and trusting that would quarantine a real tree
    the bind never made. Replacing it would run the hooks from nothing and linking
    beside it is impossible, so it is refused with the one command that handles it.
    """
    created = []
    for name in RUNTIME_TREES:
        rel_path = Path(project.PROJECT_DIR) / name
        # `.as_posix()`: see the comment on the same pattern in `_vendored_tree` —
        # this string ends up in the manifest, the exclude block and `.gitignore`.
        rel = rel_path.as_posix()
        dest = Path(project_root) / rel_path
        if dest.is_dir() and not paths.is_link(dest) and rel not in previous_copies:
            raise _v2_runtime_tree_error(dest, rel)
        if not (Path(version_dir) / name).exists() and name == "plugins":
            # A core version older than ADR-0019 has no plugins tree; refusing the whole
            # bind for that would strand a project pinned to it.
            continue
        kind = _materialize(
            Path(version_dir) / name,
            dest,
            "link" if mode != "copy" else "copy",
            previous_paths,
            rel,
            project_root,
            project_id,
            retired,
        )
        created.append({"path": rel, "kind": kind})
    return created


def workspace_identity(root):
    """The identity in a run folder's ``project.json`` once validated, ``None`` when there is no file yet
    (ADR-0092). Raises ``ConflictError`` when it cannot be trusted.

    The provider runs inside the folder and can rewrite that file. The identity is the folder's own when
    it is on the current layout, no registry entry carries it, and the bind manifest under it exists and
    names this very folder. Callers use the returned identity, never a second read of the file: a random
    id, a copied id or a rewritten layout would make a run read or write another project's state.
    """
    root = Path(root)
    identity = project.load(root)
    if identity is None:
        return None
    problem = None
    if identity.get("layout") != project.CURRENT_LAYOUT:
        problem = "its project.json names layout {!r}, not the current one".format(identity.get("layout"))
    elif registry.get(identity["project_id"]) is not None:
        problem = "its project.json carries the identity of a project bound on this machine"
    else:
        bound = read_manifest(identity["project_id"]).get("path")
        if not bound:
            problem = "its project.json carries an identity this machine never prepared for it"
        elif os.path.realpath(bound) != os.path.realpath(str(root)):
            problem = "its project.json carries the identity of {}".format(bound)
    if problem:
        raise ConflictError(
            "the run folder {} cannot be used again: {}".format(root, problem),
            hint="Start the tool again; this run folder is not reused.",
        )
    return identity


def _prepare(root, provider_names, mode, pin, emitter, vacated=frozenset(), workspace=False):
    """Every check that can refuse a bind, run before its first write.

    ``workspace`` is a standalone run folder (ADR-0092): it has no registry entry, so the identity
    in its ``project.json`` is the only one, and no other checkout can collide with it.

    ``vacated`` names project-relative paths the caller moves away before binding —
    `migrate` quarantines the v2 install first, and checks the bind with this before
    it moves anything, so a refused bind can no longer leave a half-migrated project.
    """
    project_root = project.resolve_root(root)
    if not project_root.is_dir():
        raise UsageError("not a directory: {}".format(project_root))

    requested = list(provider_names) if provider_names else providers.detect(project_root)
    unknown = [p for p in requested if p not in providers.ALL_PROVIDERS]
    if unknown:
        raise UsageError(
            "unknown provider(s): {} (expected: {})".format(
                ", ".join(unknown), ", ".join(providers.ALL_PROVIDERS)
            )
        )
    selected = [p for p in providers.ALL_PROVIDERS if p in set(requested)]

    # Everything that can refuse the bind runs BEFORE the first write. A missing
    # `jq` used to surface from inside the opencode installer, after 154 Claude
    # symlinks already existed and before the manifest, registry entry or exclude
    # block recorded them — leaving artifacts nothing could clean up and nothing
    # kept out of git.
    for provider_name in selected:
        providers.require_tools(provider_name, project_root)

    resolved_mode, fallback_reason = resolve_mode(mode, project_root)
    if fallback_reason and emitter:
        emitter.warn("mode=copy: {}".format(fallback_reason))

    # The identity is READ here and written only after the preflight below: a first
    # bind that collides must leave the project exactly as it found it. `known_id` is
    # None for a project never bound, which has no registry entry and no manifest.
    identity = workspace_identity(project_root) if workspace else project.load(project_root)
    known_id = identity["project_id"] if workspace and identity else (
        None if workspace else registry.registered_id(project_root, identity))

    # `pin=None` means "leave the pin alone", not "clear it". Reading the stored
    # pin here is what stops a bare `devteam bind` from silently moving a pinned
    # project to `current` — the spec calls bind idempotent, and it is the one
    # command a user re-runs casually.
    existing = registry.get(known_id) if known_id is not None and not workspace else None
    effective_pin = pin if pin is not None else (existing or {}).get("pin")

    # The registry collision check must also precede the writes, so a refused
    # bind (a fork inheriting an identity) leaves nothing behind.
    is_worktree_of_bound = False
    if existing and existing.get("path") != str(project_root.resolve()):
        other = Path(existing["path"])
        if other.exists():
            if _same_git_repository(other, project_root):
                # A linked worktree of an already-bound repository. It carries the
                # same committed project_id, which used to be read as a fork
                # collision — and following that advice would have written a new
                # identity into a tracked file on a feature branch, renaming the
                # main checkout's identity on merge.
                is_worktree_of_bound = True
            else:
                raise registry.bound_elsewhere_error(known_id, other, project_root.resolve())

    version = versions.resolve(effective_pin)
    version_dir = versions.require(version)

    previous = read_manifest(known_id) if known_id is not None else {}
    previous_paths = {item.get("path") for item in previous.get("artifacts", [])}
    previous_copies = {
        item.get("path") for item in previous.get("artifacts", []) if item.get("kind") == "copy"
    }
    delegated_targets, delegated_owned = _preflight(
        version_dir,
        project_root,
        resolved_mode,
        selected,
        previous_paths,
        previous_copies,
        previous.get("artifacts", []),
        vacated=vacated,
    )

    return {
        "project_root": project_root,
        "identity": identity,
        "fallback_reason": fallback_reason,
        "selected": selected,
        "resolved_mode": resolved_mode,
        "known_id": known_id,
        "effective_pin": effective_pin,
        "is_worktree_of_bound": is_worktree_of_bound,
        "version": version,
        "version_dir": version_dir,
        "previous": previous,
        "previous_paths": previous_paths,
        "previous_copies": previous_copies,
        "delegated_targets": delegated_targets,
        "delegated_owned": delegated_owned,
    }


def check(root=None, provider_names=None, mode="auto", pin=None, vacated=frozenset()):
    """Raise what :func:`bind` would refuse with, writing nothing."""
    _prepare(root, provider_names, mode, pin, None, vacated=frozenset(vacated))


def refuse_while_workflow_runs(project_root, action):
    """Raise when another process is running a workflow in ``project_root`` (ADR-0073 § 3)."""
    # Imported here: `workflow` imports this module.
    from . import workflow

    # The run named its lock after the path it was given. The registry holds that spelling (the
    # run's own bind wrote it), which a path typed in another letter case on a case-insensitive
    # file system does not repeat, so both spellings are asked.
    spellings = [str(project_root)]
    try:
        entry = registry.get(registry.registered_id(project_root, project.load(project_root)))
    except (DevteamError, OSError, ValueError, TypeError):
        entry = None
    if isinstance(entry, dict) and entry.get("path") and entry["path"] not in spellings:
        spellings.append(entry["path"])
    for spelling in spellings:
        workflow.refuse_while_running(spelling, action)


def prepare_workspace(root, provider, emitter=None):
    """Prepare a standalone run folder for ``provider`` (ADR-0092 § 3).

    The same bind as ``devteam bind --provider <provider>`` in ``auto`` mode, for that provider only,
    except that it never writes the registry, adds no ``.gitignore`` or ``.git/info/exclude`` block,
    no credentials starter, and installs no helper tool (those belong to ``cmd_bind``, not here).
    Idempotent: a resumed run prepares the folder again.
    """
    if provider not in providers.ALL_PROVIDERS:
        raise UsageError(
            "unknown provider: {} (expected: {})".format(provider, ", ".join(providers.ALL_PROVIDERS))
        )
    return bind(root, [provider], mode="auto", emitter=emitter, workspace=True)


def bind(root=None, provider_names=None, mode="auto", pin=None, emitter=None, workspace=False):
    """Bind ``root`` to the store. Idempotent, and safe to re-run."""
    # First of all, before a provider's installer is even asked what it would write: `sync`,
    # `sync --all` and `update` all arrive here, and none of them may move a bind a workflow is
    # running on.
    refuse_while_workflow_runs(project.resolve_root(root), "bound")
    ready = _prepare(root, provider_names, mode, pin, emitter, workspace=workspace)
    # Imported here: it imports `workflow`, which imports this module.
    from . import run_baseline

    # Before the first write: what an unfinished run recorded is compared with what is there now,
    # and follows the bind only when the bind succeeds (ADR-0073 section 3).
    refresh = run_baseline.begin(ready["project_root"], emitter, asked=provider_names)
    try:
        result = _apply(ready, emitter, workspace)
        if (emitter and mode == "auto" and result["mode"] == "link"
                and ready["previous"].get("mode") == "copy"):
            emitter.warn("this project was bound with copies and is now linked to the store; "
                         "run `devteam bind --mode copy` to keep copies")
        if refresh is not None:
            refresh.commit()
        return result
    finally:
        if refresh is not None:
            refresh.close()


def _apply(ready, emitter, workspace):
    """The writes of :func:`bind`, over what :func:`_prepare` accepted."""
    project_root = ready["project_root"]
    selected = ready["selected"]
    resolved_mode = ready["resolved_mode"]
    fallback_reason = ready["fallback_reason"]
    known_id = ready["known_id"]
    effective_pin = ready["effective_pin"]
    is_worktree_of_bound = ready["is_worktree_of_bound"]
    version = ready["version"]
    version_dir = ready["version_dir"]
    previous = ready["previous"]
    previous_paths = ready["previous_paths"]
    previous_copies = ready["previous_copies"]
    delegated_targets = ready["delegated_targets"]
    delegated_owned = ready["delegated_owned"]

    # The first write.
    data, created_identity = project.ensure(project_root, project_id=known_id)
    if workspace and ready["identity"] is not None and data["project_id"] != ready["identity"]["project_id"]:
        raise ConflictError("the run folder's project.json changed while it was being prepared")
    project_id = data["project_id"]
    if (
        emitter
        and created_identity
        and known_id is not None
        and project.committed_identity(project_root, known_id) is None
    ):
        emitter.warn("project.json is rebuilt from the registry: " + project.NO_COMMITTED_IDENTITY)

    artifacts = []
    retired = []
    merged = []
    if "claude" in selected or resolved_mode == "vendored":
        kept = kept_project_skills(version_dir, project_root, previous_paths)
        for rel in kept:
            if emitter:
                emitter.warn(
                    "{} is the project's own copy of a vendored third-party skill; kept it "
                    "and did not link the framework's (ADR-0047)".format(rel)
                )
    else:
        kept = []
    if resolved_mode == "vendored":
        artifacts.extend(
            _vendored_tree(version_dir, project_root, previous_paths, project_id, retired)
        )
    elif "claude" in selected:
        for rel_path, source in providers.claude_artifacts(version_dir):
            # `.as_posix()`: see the comment on the same pattern in `_vendored_tree`.
            rel = rel_path.as_posix()
            if rel in kept:
                continue
            kind = _materialize(
                source,
                Path(project_root) / rel_path,
                resolved_mode,
                previous_paths,
                rel,
                project_root,
                project_id,
                retired,
            )
            artifacts.append({"path": rel, "kind": kind})

    # Every provider, not only Claude: the Codex hooks.json and the opencode plugin
    # call `.dev-team-agents/scripts/hooks/…` too. Not in vendored mode, where the
    # real trees are already at these paths.
    if resolved_mode != "vendored":
        artifacts.extend(
            _runtime_root(
                version_dir,
                project_root,
                resolved_mode,
                previous_paths,
                previous_copies,
                project_id,
                retired,
            )
        )
    # Before the projection and before `hooks.wire` reads `orchestrator_default`, so both already
    # carry what a v2 preferences file held.
    preferences_import = prefs.import_legacy(project_root, project_id, version, emitter=emitter)
    if "claude" in selected or resolved_mode == "vendored":
        artifacts.extend(hooks.wire(project_root, emitter=emitter))
        # ADR-0062: personal, so it goes to settings.local.json, never the committed settings.json.
        # A local file we cannot read or write is the user's; it never aborts a bind half done.
        try:
            default_agent.apply_project(
                project_root,
                "claude",
                prefs.resolve(project_id, version)["values"].get("orchestrator_default") is True,
            )
        except (OSError, EnvError, ConflictError) as exc:
            if emitter:
                emitter.warn("{}: orchestrator_default not applied: {}".format(default_agent.CLAUDE_FILE, exc))

    # Resolved preferences and the state pointer are written on every bind and
    # every sync: both are projections of state that lives elsewhere, so a stale
    # one is a bug rather than a user edit to preserve.
    artifacts.append(prefs.materialize(project_root, project_id, version))
    # Plugin settings files still in the pre-plugin location (`LEGACY_FILES`); reported,
    # never overwritten.
    plugins_migration = plugins_module.migrate_legacy(project_root)
    for leftover in plugins_migration["skipped"]:
        if emitter:
            emitter.warn("plugin {}: {}".format(leftover["plugin"], leftover["reason"]))
    shipped_plugins, _invalid_plugins = plugins_module.discover(version_dir)
    if emitter:
        enabled_plugins = plugin_instructions.enabled_names(project_root, shipped_plugins)
        for item in plugins_module.retired_settings(project_root, set(shipped_plugins)):
            # A retired plugin whose replacement is enabled is cleaned up below, not reported.
            if item.get("replacement") not in enabled_plugins:
                emitter.warn(plugins_module.retired_message(item))
    artifacts.extend(project.write_pointers(project_root, project_id))
    _stamp_installed_version(project_root, project_id, version)

    if project.upgrade_available(project_root) and emitter is not None:
        emitter.warn(
            "this project still keeps its memory in {}/{} — run `devteam upgrade` to move it "
            "into the store and leave the project clean".format(
                project.PROJECT_DIR, project.LEGACY_MEMORY_DIR
            )
        )

    # Owned paths the installers are about to rewrite. A symlink is unlinked: `cp -f` would
    # write through it, out of the project, and the installer recreates the path anyway. A
    # committed core link that a checkout wrote as a stub file would be `rm -rf`ed by the
    # installer, so it is quarantined here instead, as `_materialize` does for Claude.
    for provider_name, owned_paths in delegated_owned.items():
        if provider_name not in selected:
            continue
        for rel in owned_paths:
            dest = Path(project_root) / rel
            if not paths.is_link(dest) and not (dest.is_file() and _foreign_core_link_file(dest, project_root)):
                continue
            action, destination = _retire_artifact(dest, project_id, project_root)
            if action == "quarantined":
                retired.append({"path": rel, "to": str(destination)})

    # Every mode. In vendored mode the installers find the vendored `skills/` and link
    # it relatively, and the hook paths they write point into the vendored `scripts/`,
    # so everything they produce is portable and committed with the rest of the tree.
    if "opencode" in selected:
        providers.install_opencode(
            version_dir, project_root, owned=delegated_owned.get("opencode")
        )
        artifacts.extend(
            providers.delegated_artifacts(
                "opencode", project_root, delegated_targets.get("opencode", [])
            )
        )
        merged.extend(providers.merged_project_files("opencode", project_root))
    if "codex" in selected:
        providers.install_codex(version_dir, project_root, owned=delegated_owned.get("codex"))
        artifacts.extend(
            providers.delegated_artifacts(
                "codex", project_root, delegated_targets.get("codex", [])
            )
        )
        merged.extend(providers.merged_project_files("codex", project_root))

    # After the installers, which merge into the same opencode and Codex files: the plugin
    # servers are reconciled last, for every bound provider, by one writer (ADR-0075).
    mcp_result = plugin_mcp.reconcile(project_root, selected, shipped_plugins)
    if emitter:
        for item in mcp_result["problems"]:
            emitter.warn(plugin_mcp.describe(item))
    # Same lifecycle for the plugins' instruction blocks in CLAUDE.md / AGENTS.md (ADR-0083).
    instructions_result = plugin_instructions.reconcile(project_root, selected, shipped_plugins, project_id=project_id)
    if emitter:
        for item in instructions_result["problems"]:
            emitter.warn(plugin_instructions.describe(item))

    # The manifest records those paths now, and a bind runs the installers with
    # `--owned`, so nothing would ever update the ledger again: retired once the
    # install succeeded, never before, so a refused bind leaves it where it was.
    for rel in provider_ledgers(project_root, selected):
        action, destination = _retire_artifact(
            Path(project_root) / rel, project_id, project_root, group="ledger"
        )
        if action == "quarantined":
            retired.append({"path": rel, "to": str(destination)})

    stale = _prune_stale(
        project_root, previous, {item["path"] for item in artifacts}, project_id, version_dir
    )

    manifest = {
        "schema": MANIFEST_SCHEMA,
        "project_id": project_id,
        "path": str(project_root),
        "version": version,
        "mode": resolved_mode,
        "providers": selected,
        "artifacts": artifacts,
    }
    # Last before the manifest that records it: an entry written and never recorded would pass
    # for the user's own. A run folder is not a bound project and gets no grant.
    if not workspace:
        grants = claude_grant.apply(project_root, read_manifest(project_id), selected, resolved_mode, emitter)
        if grants:
            manifest[claude_grant.MANIFEST_KEY] = grants
    jsonio.write_json_atomic(manifest_file(project_id), manifest)

    if workspace:
        pass
    elif is_worktree_of_bound:
        registry.add_worktree(project_id, project_root, version)
    else:
        registry.upsert(
            project_id,
            project_root,
            selected,
            resolved_mode,
            pin=effective_pin,
            extra={"last_synced_version": version},
        )

    if workspace:
        # A run folder is never a repository: nothing here is ignored or tracked (ADR-0092 § 3).
        ignore_changed, ignore_action = False, "skipped"
        exclude_file = None
    else:
        ignore_changed, ignore_action, exclude_action = restore_git_hygiene(
            project_root, project_id, {"mode": resolved_mode, "artifacts": artifacts}
        )

    exclude_action = "skipped" if workspace else exclude_action
    if not workspace:
        exclude_file = _local_exclude_file(project_root)
    if exclude_file is None and emitter and not workspace:
        emitter.warn(
            "not a git repository: bind artifacts were not added to any ignore file"
        )

    # Ignoring them has no effect while git tracks them: a bind committed on another machine
    # comes back on every clone, and on Windows a `git add -A` after this bind would commit
    # the copies. Same wording and command as `doctor`.
    tracked = [] if workspace else tracked_artifacts(project_root, {"mode": resolved_mode, "artifacts": artifacts})
    if tracked and emitter:
        emitter.warn(
            "{} bind artifact(s) are tracked by git; untrack them (the files stay on disk) and "
            "commit the removal: git rm -r --cached {}".format(len(tracked), " ".join(tracked))
        )

    compact_instructions = instruction_setup.ensure_compact_rules(project_root, selected, version_dir)
    if emitter:
        for item in compact_instructions["problems"]:
            emitter.warn("{}: {}".format(item["path"], item["error"]))

    return {
        "credentials_local": (
            {"path": None, "created": False, "skipped": "workspace", "error": None}
            if workspace else _ensure_credentials_starter(project_root, project_id)
        ),
        "project_id": project_id,
        "path": str(project_root),
        "version": version,
        "mode": resolved_mode,
        "providers": selected,
        "artifacts": len(artifacts),
        "retired": retired,
        "tracked_artifacts": tracked,
        "merged_project_files": sorted(set(merged)),
        "pin": effective_pin,
        "identity_created": created_identity,
        "pruned": stale,
        "gitignore": ignore_action if ignore_changed else "unchanged",
        "git_exclude": exclude_action,
        "fallback_reason": fallback_reason,
        "preferences_import": preferences_import,
        "plugin_mcp": mcp_result,
        "plugin_instructions": instructions_result,
        "compact_instructions": compact_instructions,
    }


def _expand_legacy_delegated(item, version_dir, project_root):
    """The framework-owned paths hidden behind an old directory-level record.

    Never the directory itself — it may hold the project's own agents and skills.
    Only the targets the installer writes, under that directory. Without a core
    version to ask, nothing: leaving a framework file behind is recoverable,
    moving a project file is not what the user asked for.
    """
    if version_dir is None or item.get("provider") not in providers.DELEGATED_INSTALLERS:
        return []
    try:
        targets = providers.delegated_targets(item["provider"], version_dir, project_root)
    except (EnvError, ConflictError):
        return []
    base = item["path"]
    return [rel for rel in targets if rel.startswith(base + "/")]


def _stale_candidates(previous_artifacts, current_paths, version_dir, project_root):
    """``(rel, kind)`` pairs a previous manifest claims that the current bind does not.

    An old directory-level delegated record is expanded to the files under it that
    the installer owns (see :func:`_expand_legacy_delegated`); an old record of the
    Codex hooks file is treated as the merged file it is.
    """
    out = []
    for item in previous_artifacts:
        rel = item.get("path")
        if not rel or rel in current_paths:
            continue
        if providers.is_legacy_delegated(item):
            if rel == providers.CODEX_HOOKS_FILE:
                out.append((rel, "codex-hooks"))
                continue
            for child in _expand_legacy_delegated(item, version_dir, project_root):
                if child not in current_paths:
                    out.append((child, "delegated"))
            continue
        out.append((rel, item.get("kind")))
    return out


def _prune_stale(project_root, previous, current_paths, project_id, version_dir=None):
    """Retire artifacts a previous bind made that this one no longer needs."""
    unlinked = []
    quarantined = []
    for rel, kind in _stale_candidates(
        previous.get("artifacts", []), current_paths, version_dir, project_root
    ):
        if kind == "codex-hooks":
            try:
                events = providers.unwire_codex_hooks(project_root)
            except OSError:
                continue
            if events:
                unlinked.append("{} (hooks: {})".format(rel, ", ".join(events)))
            continue
        candidate = Path(project_root) / rel
        if not (candidate.exists() or paths.is_link(candidate)):
            continue
        try:
            action, destination = _retire_artifact(
                candidate, project_id, project_root, group="pruned"
            )
        except (OSError, ConflictError):
            continue
        if action == "unlinked":
            unlinked.append(rel)
        elif destination is not None:
            quarantined.append({"path": rel, "to": str(destination)})
    return {"unlinked": unlinked, "quarantined": quarantined}


def _ensure_credentials_starter(root, project_id):
    """Create the starter file when absent, unless a legacy copy still has to be relocated.

    ``bind`` does not relocate (``sync`` and ``doctor`` do), so a legacy copy is left for that
    step and no blank file is written next to it (ADR-0077).
    """
    try:
        legacy_present = any(
            os.path.lexists(str(p)) for p in credentials_local.legacy_paths(root, project_id)
        )
    except (EnvError, OSError) as exc:
        return {
            "path": None,
            "created": False,
            "skipped": None,
            "error": str(exc),
        }
    if legacy_present:
        return {
            "path": str(credentials_local.file_path(root)),
            "created": False,
            "skipped": "legacy-present",
            "error": None,
        }
    return credentials_local.ensure(root)


def _relocate_and_ensure(root, project_id):
    """Relocate legacy copies, then create the starter file when absent (ADR-0077).

    The ensure report is merged into the relocation report additively (``created``,
    ``skipped``, ``ensure_error``).
    """
    report = credentials_local.relocate_safely(root, project_id)
    legacy_left = report.get("error") and any(
        os.path.lexists(str(p)) for p in credentials_local.legacy_paths(root, project_id)
    )
    if report.get("conflicts") or legacy_left:
        # A legacy copy is still in place: no blank starter is written beside it.
        report["created"] = False
        report["skipped"] = "legacy-present"
        report["ensure_error"] = None
        return report
    ensured = credentials_local.ensure(root)
    report["created"] = ensured["created"]
    report["skipped"] = ensured["skipped"]
    report["ensure_error"] = ensured["error"]
    return report


def _merge_credentials_reports(first, second):
    """Fold the starter ``bind`` already wrote into the report ``sync`` returns."""
    merged = dict(second)
    if first and first.get("created"):
        merged["created"] = True
        merged["changed"] = True
    return merged


def sync_project(project_id, emitter=None):
    entry = registry.get(project_id)
    if entry is None:
        raise EnvError("project {} is not bound".format(project_id))
    root = Path(entry["path"])
    if not root.is_dir():
        raise EnvError(
            "bound path no longer exists: {}".format(root),
            hint="Run `devteam doctor` from the project's new location to reconcile it.",
        )
    # An entry recorded before `resolve_root` skipped the harness folder. Binding it now
    # would resolve to the parent, which nobody asked to bind.
    if project.outside_project_dir(root.resolve()) != root.resolve():
        raise EnvError(
            "bound path {} is inside a {} folder, which cannot be a project root".format(
                root, project.PROJECT_DIR
            ),
            hint="Run `devteam unbind --project-id {}`, then bind the folder above it.".format(
                project_id
            ),
        )
    # All of it or none of it: a run in a linked worktree has its own run lock, and a sync that
    # re-pointed the main checkout before being refused there would leave the project on two
    # core versions, with its registry entry never touched.
    worktrees = [worktree for worktree in entry.get("worktrees", []) if Path(worktree).is_dir()]
    for checkout in [root] + worktrees:
        refuse_while_workflow_runs(checkout, "synced")
    result = bind(
        root,
        provider_names=entry.get("providers"),
        mode=entry.get("mode", "auto"),
        pin=entry.get("pin"),
        emitter=emitter,
    )
    # Linked worktrees of the same repository carry their own artifacts and are
    # refreshed alongside the checkout that owns the registry entry.
    refreshed = []
    for worktree in entry.get("worktrees", []):
        if not Path(worktree).is_dir():
            continue
        bind(
            worktree,
            provider_names=entry.get("providers"),
            mode=entry.get("mode", "auto"),
            pin=entry.get("pin"),
            emitter=emitter,
        )
        refreshed.append(worktree)
    result["worktrees"] = refreshed
    result["credentials_local"] = _merge_credentials_reports(
        result.get("credentials_local"), _relocate_and_ensure(root, project_id)
    )
    registry.touch_sync(project_id, result["version"])
    return result


def sync_all(emitter=None):
    results = []
    problems = []
    for project_id in sorted(registry.entries()):
        try:
            results.append(sync_project(project_id, emitter=emitter))
        except (EnvError, ConflictError) as exc:
            # `reason` and `hint` are on every entry, null when the refusal carries none, so the
            # entry's shape never depends on the data. A client can act on a known reason (a
            # running workflow: sync the project again once the run has ended).
            problems.append(
                {
                    "project_id": project_id,
                    "error": exc.message,
                    "reason": exc.details.get("reason"),
                    "hint": exc.hint or None,
                }
            )
            if emitter:
                hint = " (hint: {})".format(exc.hint) if exc.hint else ""
                emitter.warn("{}: {}{}".format(project_id, exc.message, hint))
        except OSError as exc:
            # A read-only mount, an unmounted volume or a permission change is the
            # likeliest failure across many projects. Escaping as a traceback
            # aborted every project after this one and emitted zero bytes on
            # stdout, breaking the --json contract.
            message = "{}: {}".format(type(exc).__name__, exc)
            problems.append({"project_id": project_id, "error": message, "reason": None, "hint": None})
            if emitter:
                emitter.warn("{}: {}".format(project_id, message))
    return {"synced": results, "problems": problems}


def _prune_empty_dirs(project_root, relpaths):
    """Remove directories an unbind emptied, deepest first.

    `rmdir` is the whole safety argument: it refuses a directory that still has
    anything in it, so a user's own file in `.claude/` keeps its parent alive without
    this function needing to know about it. Bounded to paths inside the project, and
    never the project root.

    Without this, an unbind left `.claude/agents`, `.claude/commands`, `.claude/skills`
    and `.dev-team-agents/resolved` behind as empty directories — nothing broken, but
    four directories the project did not have before the bind and does not need after it.
    """
    root = Path(project_root).resolve()
    candidates = set()
    for rel in relpaths:
        # `rel` may carry a note appended for the report, e.g. the settings entry.
        rel = str(rel).split(" (", 1)[0]
        if not rel or Path(rel).is_absolute() or ".." in Path(rel).parts:
            continue
        current = (root / rel).parent
        while True:
            try:
                resolved = current.resolve()
            except OSError:
                break
            if resolved == root or root not in resolved.parents:
                break
            candidates.add(resolved)
            current = current.parent
    removed = []
    # Deepest first, so a parent becomes empty before it is tried.
    for directory in sorted(candidates, key=lambda d: len(d.parts), reverse=True):
        try:
            directory.rmdir()
        except OSError:
            continue
        # `.as_posix()`: `removed_dirs` is reported to the caller (and to the
        # `--json` contract) alongside every other artifact path in this module,
        # all of which are forward-slash. A native-separator entry here was the
        # one inconsistent value in that list on Windows.
        removed.append(directory.relative_to(root).as_posix())
    return sorted(removed)


def unbind(root=None, project_id=None, keep_artifacts=False):
    """Remove bind artifacts and the registry entry.

    ``project.json`` and everything under ``user-data/`` stay: identity and
    memory are never collateral damage of an unbind. Real directories — which in
    ``copy`` and ``vendored`` modes may contain files the user added — are moved
    to quarantine rather than deleted.
    """
    if project_id is None:
        # `resolve_root` would answer with the folder above, unbinding a project nobody named.
        if project.is_inside_project_dir(root):
            raise UsageError(
                "{} is inside a {} folder, so it does not name a project to unbind".format(
                    root or Path.cwd(), project.PROJECT_DIR
                ),
                hint="Run `devteam unbind --project-id <id>` (`devteam list` shows the ids), "
                "or pass the project folder itself.",
            )
        project_root = project.resolve_root(root)
        data = project.load(project_root)
        if data is None:
            raise UsageError("{} is not a bound project".format(project_root))
        project_id = data["project_id"]
    else:
        entry = registry.get(project_id)
        if entry is None:
            raise EnvError("project {} is not bound".format(project_id))
        bound_path = entry.get("path")
        if not bound_path:
            raise EnvError(
                "registry entry for {} has no path".format(project_id),
                hint="Remove the entry by hand, or re-bind the project.",
            )
        project_root = Path(bound_path)

    refuse_while_workflow_runs(project_root, "unbound")
    manifest = read_manifest(project_id)
    unlinked = []
    quarantined = []
    problems = []
    kept_pointers = []
    # A layout-2 project's memory lives in the store, and the two pointers are the only
    # record of where. Removing them leaves `project.json` still saying `layout: 2` while
    # nothing can resolve the store paths — and the resolvers then fall back to the
    # in-project layout-1 path, so the next writer creates a fresh, empty
    # `.dev-team-agents/user-data/state.json` beside a store copy holding the real state.
    # Observed on this repository's own unbind, not derived from reading the code.
    keep_pointers = project.layout(project_root) >= project.CURRENT_LAYOUT
    if not keep_artifacts:
        legacy_version_dir = None
        if any(providers.is_legacy_delegated(item) for item in manifest.get("artifacts", [])):
            try:
                legacy_version_dir = versions.require(manifest.get("version"))
            except (EnvError, UsageError, TypeError):
                legacy_version_dir = None
        items = []
        for item in manifest.get("artifacts", []):
            if not providers.is_legacy_delegated(item):
                items.append(item)
            elif item.get("path") == providers.CODEX_HOOKS_FILE:
                items.append(dict(item, kind="codex-hooks"))
            else:
                items.extend(
                    {"path": child, "kind": "delegated", "provider": item.get("provider")}
                    for child in _expand_legacy_delegated(item, legacy_version_dir, project_root)
                )
        for item in items:
            rel = item.get("path")
            # An entry with no path used to become `Path(project_root) / ""`,
            # which IS the project root — and the removal helper then deleted the
            # whole project, source code included, before crashing on the missing
            # key. `_prune_stale` already guarded this; unbind did not.
            if not rel or Path(rel).is_absolute() or ".." in Path(rel).parts:
                problems.append({"path": rel, "error": "not a relative artifact path"})
                continue
            if item.get("kind") == "pointer" and keep_pointers:
                # Kept, not unlinked. `pointer` used to be lumped in with `resolved`
                # below, on the reasoning that both are generated projections carrying no
                # state of their own. That is true of `resolved` — the preference cascade
                # regenerates it — and false of a pointer once the memory it names is
                # outside the project: nothing regenerates it after an unbind, and its
                # absence is worse than staleness, because the fallback writes *into* the
                # project. Same category as `project.json`: a record of where this
                # project's own data is, not an artifact of being bound.
                kept_pointers.append(rel)
                continue
            if item.get("kind") in ("resolved", "pointer"):
                # Generated projections: unlink and move on. They carry no state
                # of their own — the layers they project from are untouched.
                candidate = Path(project_root) / rel
                if candidate.exists():
                    try:
                        candidate.unlink()
                        unlinked.append(rel)
                    except OSError as exc:
                        problems.append({"path": rel, "error": str(exc)})
                continue
            if item.get("kind") == "codex-hooks":
                # Merged into, like `.claude/settings.json`: only our entries go.
                try:
                    events = providers.unwire_codex_hooks(project_root)
                except OSError as exc:
                    problems.append({"path": rel, "error": str(exc)})
                else:
                    if events:
                        unlinked.append("{} (hooks: {})".format(rel, ", ".join(events)))
                continue
            if item.get("kind") == "settings":
                # `.claude/settings.json` belongs to the project and may be
                # committed. Remove only the hook entries we registered.
                try:
                    events = hooks.unwire(project_root)
                except (OSError, EnvError) as exc:
                    problems.append({"path": rel, "error": str(exc)})
                else:
                    if events:
                        unlinked.append("{} (hooks: {})".format(rel, ", ".join(events)))
                try:
                    if default_agent.apply_project(project_root, "claude", False):
                        unlinked.append("{} (agent)".format(default_agent.CLAUDE_FILE))
                except (OSError, EnvError, ConflictError) as exc:
                    problems.append({"path": default_agent.CLAUDE_FILE, "error": str(exc)})
                continue
            candidate = Path(project_root) / rel
            if not (candidate.exists() or paths.is_link(candidate)):
                continue
            try:
                action, destination = _retire_artifact(
                    candidate, project_id, project_root, group="unbound"
                )
            except (OSError, ConflictError) as exc:
                problems.append({"path": rel, "error": str(exc)})
                continue
            if action == "unlinked":
                unlinked.append(rel)
            elif destination is not None:
                quarantined.append({"path": rel, "to": str(destination)})
        exclude_file = _local_exclude_file(project_root)
        if exclude_file is not None and not _other_checkouts_bound(project_id, project_root):
            # git reads only $GIT_COMMON_DIR/info/exclude for a linked worktree —
            # verified, the per-worktree file is ignored — so the block is shared
            # by every checkout of the repository. Clearing it while another
            # worktree is still bound would un-ignore that worktree's artifacts.
            # Cleared, except for anything unbind kept: an entry it leaves behind still
            # needs ignoring, or the unbind trades two untracked files for a clean block.
            gitignore.apply_managed_block(exclude_file, sorted(kept_pointers))

    if not keep_artifacts and (
        "opencode" in (manifest.get("providers") or ())
        or any(item.get("provider") == "opencode" for item in manifest.get("artifacts", []))
    ):
        try:
            _removed, untouched = providers.unwire_opencode_commands(project_root)
        except OSError as exc:
            problems.append({"path": "opencode.json", "error": str(exc)})
        else:
            for rel in untouched:
                problems.append(
                    {
                        "path": rel,
                        "error": "not plain JSON, left untouched; remove its `devteam:*` command keys by hand",
                    }
                )

    if not keep_artifacts:
        try:
            unbind_plugins, _ = plugins_module.discover(versions.require(manifest.get("version")))
        except (EnvError, UsageError, TypeError) as exc:
            unbind_plugins = {}
            problems.append({"path": plugin_mcp.CLAUDE_FILE, "error": "plugin MCP servers and instruction blocks "
                             "were not checked: the bound core version is unavailable ({}); remove any `{}`-marked "
                             "entry and any `<!-- devteam:plugin ... -->` block in CLAUDE.md / AGENTS.md by "
                             "hand".format(exc, plugin_mcp.MARKER_ENV)})
        mcp_removed = plugin_mcp.remove_all(project_root, manifest.get("providers") or (), unbind_plugins)
        for item in mcp_removed["changes"]:
            unlinked.append("{} (MCP server: {})".format(item["file"], item["server"]))
        for item in mcp_removed["problems"]:
            problems.append({"path": item["file"], "error": item["error"]})
        instructions_removed = plugin_instructions.remove_all(project_root, manifest.get("providers") or (), unbind_plugins)
        for item in instructions_removed["changes"]:
            unlinked.append("{} (instructions: {})".format(item["file"], item["plugin"]))
        for item in instructions_removed["problems"]:
            problems.append({"path": item["file"], "error": item["error"]})

    if not keep_artifacts and manifest.get(claude_grant.MANIFEST_KEY):
        left, cleaned, grant_problems = claude_grant.remove(project_id, manifest, project_root)
        problems.extend(grant_problems)
        if cleaned:
            unlinked.append("{} (read grant)".format(claude_grant.SETTINGS_FILE))
        # A record that outlived its entries would claim the same entries if the user added them later.
        remaining = dict(manifest, **{claude_grant.MANIFEST_KEY: left})
        if not left:
            del remaining[claude_grant.MANIFEST_KEY]
        try:
            jsonio.write_json_atomic(manifest_file(project_id), remaining)
        except OSError as exc:
            problems.append({"path": str(manifest_file(project_id)), "error": str(exc)})

    pruned_dirs = []
    if not keep_artifacts:
        pruned_dirs = _prune_empty_dirs(
            project_root,
            [item["path"] for item in quarantined] + list(unlinked),
        )

    registry.remove(project_id)
    return {
        "project_id": project_id,
        "removed_dirs": pruned_dirs,
        "path": str(project_root),
        "unlinked": unlinked,
        "quarantined": quarantined,
        "problems": problems,
        "kept": ["project.json", "user-data/"] + sorted(kept_pointers),
    }
