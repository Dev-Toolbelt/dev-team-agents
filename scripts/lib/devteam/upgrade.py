"""Move a project's memory into the data store, with the user's consent.

Nothing here runs automatically. `bind`, `sync` and `update` never relocate
memory — they report that an upgrade is available, and this module performs it
only when the user asks and passes ``--apply``. That keeps the layout fallback
scoped by an explicit recorded version instead of living forever in the readers,
which is the state-ownership defect a permanent dual path would have been.

Order is copy → verify → retire, never move-and-hope: the source is only given up
once every byte is confirmed present at the destination, and even then it goes to
quarantine rather than being deleted.

The v2 memory directory mixed the user's work with this machine's markers, so the
upgrade splits it (ADR-0013): ``session-summary.md`` and the project preferences go
to the portable subtree, ``state.json`` and the dot-markers to the machine subtree.
Names in ``paths.PROJECT_OWNED_RECORDS`` (``graphify.json``) go nowhere at all: they
are committed, shared project config rather than personal memory, so they are
excluded from the copy and the quarantine and left exactly where they are.
``plugin-settings/`` (ADR-0019) is project-owned too and never appears in this
inventory, because it lives beside ``user-data/`` rather than inside it.

A destination that already holds a file of the same name is not always a refusal
(ADR-0072). A project that was on layout 2, lost its ``project.json`` and came back on
layout 1 has memory on both sides, and neither side may overwrite the other. The
records below have a merge rule; every other name still refuses before anything is
written. The rules lean on one fact: a layout-1 project reads and writes only its
in-project directory, so the project's copy is the live one and the store's is what
was there when the project left. The store's previous copy of each merged file goes
to quarantine before it is rewritten. Nothing is merged for a path the registry does
not bind to this ``project_id``: a fork carries the same committed id, and its files
must not reach the original's memory.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import shutil
import time
import subprocess
import tempfile
from pathlib import Path

from . import bind as bind_module
from . import credentials_local, gitignore, jsonio, paths, project, quarantine, registry
from .errors import ConflictError, EnvError, UsageError
from .lock import store_lock

#: Entries the managed `.gitignore` block no longer needs once memory has left
#: the project. Removed from the block, never from the rest of the file.
#: `graphify.json`'s own exception line is deliberately absent here: it names a
#: `paths.PROJECT_OWNED_RECORDS` entry that never leaves the project on upgrade, so
#: the line that keeps it tracked by git for every other developer must survive too.
RETIRED_GITIGNORE_ENTRIES = (
    ".dev-team-agents/user-data/",
)

#: Quarantine group for the store's previous copy of a file the upgrade merged.
MERGED_GROUP = "pre-upgrade-store-memory"

#: What happens to a file both sides hold. ``identical`` writes nothing.
RULE_IDENTICAL = "identical"
RULE_ENTRIES = "entries"
RULE_LINES = "lines"
RULE_KEYS = "keys"
RULE_REPLACE = "replace"
RULE_NEWER = "newer"
_RULE_LABELS = {
    RULE_ENTRIES: "entries joined",
    RULE_LINES: "lines joined",
    RULE_KEYS: "keys joined",
    RULE_REPLACE: "replaced",
    RULE_NEWER: "newer record kept",
}

#: Dated ``## `` entries, newest first: both sides' entries are kept.
ENTRY_RECORDS = ("session-summary.md",)
#: Append-only logs, one record per line. `audit.log` is deliberately not one of them:
#: it is written in the store on every layout (`paths.audit_log`), by an appender that
#: holds no lock, so the store's copy is live and replacing it could drop a line.
LINE_SUFFIXES = (".jsonl",)
#: JSON objects whose keys are independent facts, so a union loses nothing. A closed
#: list, not "any JSON": a signed token (``entitlement.json``) or a file of the user's
#: decisions (``preferences.json``) joined key by key would be a third document neither
#: side wrote. Anything not named here still refuses.
KEY_RECORDS = ("state.json", "notifications-seen.json", "command-usage.json")
#: One record per session directly under the memory root's ``task-board/``
#: (``tasks.py``), each holding the whole state of its session, so the copy with the
#: later stamp supersedes the other and nothing is lost by keeping only it. The
#: comparison is ``updated_at``, then ``last_seen_at`` (missing counts as 0). An exact
#: tie keeps the project's copy. A missing, non-numeric or non-finite ``updated_at``,
#: or a non-numeric or non-finite ``last_seen_at``, refuses.
NEWER_RECORD_DIRS = ("task-board",)
#: The live copy replaces the stale one. The queue holds only unsent anonymous events
#: and a flush stamp; the anonymous ID is persisted in ``state.json``
#: (``telemetry_anon_id``, joined by RULE_KEYS), so replacing the queue loses at most
#: events that were never sent.
REPLACE_RECORDS = ("telemetry-queue.json",)
#: The queue's event cap: ``QUEUE_MAX_EVENTS`` in ``scripts/helpers/telemetry-send.sh``.
#: A project copy holding more is not a queue that script wrote, so it is not replaced.
QUEUE_MAX_EVENTS = 100
#: A file larger than this on either side is not merged. The project directory is a
#: checkout, so its sizes are whatever a repository put there, and a merge holds both
#: files in memory.
MERGE_MAX_BYTES = 8 * 1024 * 1024


def _digest(path):
    sha = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            sha.update(chunk)
    return sha.hexdigest()


def _inventory(root):
    """Every file under the legacy memory directory, with its digest."""
    source = project.legacy_memory_dir(root)
    if not source.is_dir():
        return {}
    found = {}
    for path in sorted(source.rglob("*")):
        if path.is_file() and not path.is_symlink():
            # "/" on every platform: these names go out in `--json` and the app reads them.
            rel = path.relative_to(source).as_posix()
            if rel == credentials_local.FILE_NAME:
                # ADR-0024: never copied into the store; `apply` relocates it to the root.
                continue
            found[rel] = _digest(path)
    return found


def _is_project_owned(rel):
    """True for a record that stays in the project instead of moving anywhere.

    `graphify.json` is a file a project kept from the retired Graphify plugin
    (ADR-0075 § 4): committed, shared config that every developer on the repository
    sees through a deliberate `.gitignore` exception. Copying it into the per-user
    store like the rest of the legacy directory — and retiring the exception that
    keeps it tracked — would drop the file for everyone else the next time they pull.
    """
    return Path(rel).name in paths.PROJECT_OWNED_RECORDS


def _destination_for(rel, portable, machine):
    """Which subtree a file from the legacy memory directory belongs to.

    Tests every path component via `paths.path_is_machine_local`, not just the
    first one: a review found that checking only `Path(rel).parts[0]` sent
    `env/credentials.local.json` to the portable subtree, because `"env"` itself
    isn't a machine-local name — only its child is. A user who organised their
    memory into subdirectories had a secret classified portable, exactly what
    ADR-0013 exists to prevent.
    """
    return machine if paths.path_is_machine_local(rel) else portable


def _text(path):
    return Path(path).read_bytes().decode("utf-8")


def _object(path):
    data = json.loads(_text(path))
    if not isinstance(data, dict):
        raise ValueError("not a JSON object")
    return data


def _lines(text):
    """``text`` cut at ``\\n`` only, each piece keeping its line end.

    Not `str.splitlines`: that also cuts at U+2028, U+0085 and the other Unicode line
    boundaries, which are legal inside a JSON string written with `ensure_ascii=False`
    and would split one record into two invalid ones.
    """
    pieces = text.split("\n")
    return [piece + "\n" for piece in pieces[:-1]] + ([pieces[-1]] if pieces[-1] else [])


def _split_entries(text):
    """``(preamble, entries)``: an entry runs from a ``## `` line to the next one."""
    preamble, entries, current = [], [], None
    for line in _lines(text):
        if line.startswith("## "):
            current = [line]
            entries.append(current)
        elif current is None:
            preamble.append(line)
        else:
            current.append(line)
    return "".join(preamble), ["".join(entry) for entry in entries]


def _join_entries(project_text, store_text):
    """Both sides' entries, the project's first (they are the newer ones)."""
    preamble, entries = _split_entries(project_text)
    store_preamble, store_entries = _split_entries(store_text)
    seen = {entry.strip() for entry in entries}
    for entry in store_entries:
        if entry.strip() not in seen:
            seen.add(entry.strip())
            entries.append(entry)
    if not preamble.strip():
        preamble = store_preamble
    # "\r\n", not "\n": a file saved with CRLF line ends kept its "\r" here, and the
    # "\n\n" joined after it read as one blank line too many.
    parts = ([preamble.rstrip("\r\n")] if preamble.strip() else []) + [
        entry.rstrip("\r\n") for entry in entries
    ]
    return "\n\n".join(parts) + "\n" if parts else ""


def _join_lines(project_text, store_text):
    """The store's lines, then the project's lines the store does not already have."""
    def records(text):
        return [line.rstrip("\r\n") for line in _lines(text) if line.strip()]

    lines = records(store_text)
    seen = set(lines)
    lines += [line for line in records(project_text) if line not in seen]
    return "\n".join(lines) + "\n" if lines else ""


def _join_keys(project_value, store_value):
    """Union of two JSON objects at every depth; the project's value wins a leaf."""
    if isinstance(project_value, dict) and isinstance(store_value, dict):
        joined = dict(store_value)
        for key, value in project_value.items():
            joined[key] = _join_keys(value, store_value[key]) if key in store_value else value
        return joined
    return project_value


def _merge_rule(rel, source, target):
    """How ``source`` joins the ``target`` the store already holds, or ``None``.

    ``None`` is a collision: nothing here knows how to keep both, so the upgrade
    refuses. A link or a directory at the target is one too. Copying through a link
    would write wherever it points. A rule is returned only after the merge it names
    has been computed once, so a file that would fail halfway is refused in the
    preview instead of during the writes.
    """
    if paths.is_link(target) or not target.is_file():
        return None
    parts = Path(rel).parts
    name = parts[-1].lower()
    try:
        if _digest(source) == _digest(target):
            return RULE_IDENTICAL
        if max(Path(source).stat().st_size, target.stat().st_size) > MERGE_MAX_BYTES:
            return None
        if any(paths.is_marker_record(part) for part in parts[:-1]):
            # A dot directory is not a marker: `.git/config` or `.obsidian/app.json`
            # under the memory directory is somebody's tree, and nothing here knows it.
            return None
        if len(parts) == 1 and name in REPLACE_RECORDS:
            if not _valid_queue(source):
                return None
            rule = RULE_REPLACE
        elif paths.is_marker_record(name):
            # A cache, a stamp or a session marker: the live copy replaces the stale one.
            rule = RULE_REPLACE
        elif name in ENTRY_RECORDS:
            for text in (_text(source), _text(target)):
                if text.strip() and not _split_entries(text)[1]:
                    # Not the entry format: joining would drop whatever it holds.
                    return None
            rule = RULE_ENTRIES
        elif name.endswith(LINE_SUFFIXES):
            rule = RULE_LINES
        elif name in KEY_RECORDS:
            rule = RULE_KEYS
        elif (
            tuple(part.lower() for part in parts[:-1]) == NEWER_RECORD_DIRS
            and name.endswith(".json")
        ):
            if _newer_side(source, target) is None:
                return None
            rule = RULE_NEWER
        else:
            return None
        _merged(rule, source, target)
    except (OSError, ValueError, RecursionError):
        # Unreadable, not UTF-8, not the expected shape or nested past what the
        # parser and the serialiser take: left to the user.
        return None
    return rule


def _is_finite_number(value):
    """Whether ``value`` is a real, finite number (an int too large for a float is not)."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    try:
        return math.isfinite(value)
    except OverflowError:
        return False


def _stamps(path):
    """``(updated_at, last_seen_at)`` of a task-board record, or raise ``ValueError``."""
    data = _object(path)
    values = []
    for key in ("updated_at", "last_seen_at"):
        value = data.get(key, 0 if key == "last_seen_at" else None)
        if not _is_finite_number(value):
            raise ValueError("no usable {}".format(key))
        values.append(value)
    return tuple(values)


def _valid_queue(path):
    """Whether ``path`` is shaped like the queue ``telemetry-send.sh`` writes."""
    try:
        data = _object(path)
    except (OSError, ValueError, RecursionError):
        return False
    events = data.get("events")
    if not isinstance(events, list) or len(events) > QUEUE_MAX_EVENTS:
        return False
    if not all(isinstance(event, dict) for event in events):
        return False
    if "last_flush" in data:
        if not _is_finite_number(data["last_flush"]):
            return False
    return True


def _newer_side(source, target):
    """``"source"`` or ``"target"`` for the later record, ``None`` when a record is unusable.

    An exact tie keeps the project's copy (``source``): it is the live one (ADR-0072)."""
    try:
        mine, theirs = _stamps(source), _stamps(target)
    except ValueError:
        return None
    return "target" if theirs > mine else "source"


def _merged(rule, source, target):
    """The bytes ``target`` holds after ``source`` is merged into it under ``rule``."""
    if rule == RULE_REPLACE:
        return Path(source).read_bytes()
    if rule == RULE_NEWER:
        side = _newer_side(source, target)
        if side is None:
            raise ValueError("no later record")
        return Path(source if side == "source" else target).read_bytes()
    if rule == RULE_ENTRIES:
        return _join_entries(_text(source), _text(target)).encode("utf-8")
    if rule == RULE_LINES:
        return _join_lines(_text(source), _text(target)).encode("utf-8")
    if rule == RULE_KEYS:
        joined = _join_keys(_object(source), _object(target))
        return (json.dumps(joined, indent=2, ensure_ascii=False, sort_keys=True) + "\n").encode(
            "utf-8"
        )
    raise ValueError("no merge for rule {!r}".format(rule))


#: What this checkout is to the project, by the registry's account. See :func:`_checkout_role`.
ROLE_BOUND = "bound"
ROLE_WORKTREE = "worktree"
ROLE_UNCLAIMED = "unclaimed"


def _same_directory(left, right):
    """Whether two paths name one directory. A string compare misses a path typed in
    another letter case on a case-insensitive volume."""
    try:
        return os.path.samefile(str(left), str(right))
    except OSError:
        return False


def _holds_files(directory):
    directory = Path(directory)
    return directory.is_dir() and any(
        path.is_file() or paths.is_link(path) for path in directory.rglob("*")
    )


def _checkout_role(project_root, project_id):
    """One of the ``ROLE_*`` values; raises for a checkout that has no claim on the id.

    Two checkouts of one repository carry the same committed id, and `bind` refuses
    the second while the first is still there. `upgrade` reads the id from the
    project, so without this check a fork would copy its memory directory into the
    store of the project it was forked from and receive pointers into that store: an
    entry in the summary every agent reads at startup, written by whoever published
    the fork.

    The bound path comes from the machine-local registry, never from the checkout.
    Only ``ROLE_BOUND`` is merged. A linked worktree of the bound checkout is copied.
    So is a checkout whose id this store has never seen, since there is nothing of
    anyone's to write into. An id the store knows but no live path holds (the project
    was moved or unbound, its volume is away, the store was imported) has to be bound
    first: `bind` re-points the registry, and that is the record the original
    checkout meets if this one turns out to be a copy.
    """
    entry = registry.get(project_id)
    bound = (entry or {}).get("path")
    bound = Path(bound) if isinstance(bound, str) and bound else None
    if bound is not None and bound.exists():
        if _same_directory(bound, project_root):
            return ROLE_BOUND
        if project.is_worktree_of(bound, project_root):
            return ROLE_WORKTREE
        raise registry.bound_elsewhere_error(project_id, bound, Path(project_root).resolve())
    known = (
        entry is not None
        or _holds_files(paths.project_data_dir(project_id))
        or _holds_files(paths.machine_project_dir(project_id))
    )
    if not known:
        return ROLE_UNCLAIMED
    raise UsageError(
        "{} is not a bound project".format(project_root),
        hint=(
            "The data store already holds this project_id and the registry binds it to "
            "no directory that exists{}. Run `devteam bind` here, then upgrade.".format(
                " (it names {})".format(bound) if bound is not None else ""
            )
        ),
        details={"reason": bind_module.NOT_BOUND_REASON},
    )


#: Why a checkout that is not ``ROLE_BOUND`` has nothing merged, for the plan and the hint.
_UNMERGED = {
    ROLE_WORKTREE: (
        "this checkout is a linked worktree, whose files are never merged into the "
        "project's memory",
        "This checkout is a linked worktree, and its files are not merged into the memory "
        "the main checkout wrote. Run the upgrade from the main checkout.",
    ),
    ROLE_UNCLAIMED: (
        "the registry does not bind the project to this path, so nothing is merged",
        "The registry does not bind this project to this path, so its files are not merged "
        "into what the store holds. Run `devteam bind` here, then upgrade.",
    ),
}


def _rules(source, transferable, destination, state_destination, mergeable):
    """``{rel: rule}`` for every transferable file whose target already exists.

    With ``mergeable`` false only an identical file escapes being a collision: it
    writes nothing, and every other rule would join this checkout's bytes with memory
    the registry does not say is its own (`_checkout_role`).
    """
    found = {}
    for rel in transferable:
        target = _destination_for(rel, destination, state_destination) / rel
        if target.exists() or paths.is_link(target):
            rule = _merge_rule(rel, source / rel, target)
            found[rel] = rule if mergeable or rule == RULE_IDENTICAL else None
    return found


def _git_tracked(root, relative):
    try:
        result = subprocess.run(
            ["git", "ls-files", "--error-unmatch", relative],
            cwd=str(root),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
    except OSError:
        return False
    return result.returncode == 0


#: ``details.reason`` when the project is already on the current layout — nothing to do,
#: not a malformed request, so a client can say so instead of reporting an error.
UP_TO_DATE_REASON = "up-to-date"


def plan(root=None):
    """Describe the upgrade. Reads only."""
    project_root = project.resolve_root(root)
    data = project.load(project_root)
    if data is None:
        registered, _entry = registry.find_by_path(project_root)
        raise UsageError(
            "{} is not a bound project".format(project_root),
            hint=(
                "It is registered but its project.json is gone — `devteam bind` restores it "
                "with the registered id (`devteam migrate` when a v2 tree is still there)."
                if registered is not None
                else "Run `devteam bind` first."
            ),
            details={"reason": bind_module.NOT_BOUND_REASON},
        )
    current = project.layout(project_root)
    if current >= project.CURRENT_LAYOUT:
        raise UsageError(
            "{} is already on layout {}".format(project_root, current),
            hint="Nothing to upgrade.",
            details={"reason": UP_TO_DATE_REASON, "layout": current},
        )

    project_id = data["project_id"]
    role = _checkout_role(project_root, project_id)
    bound_here = role == ROLE_BOUND
    inventory = _inventory(project_root)
    retained = sorted(rel for rel in inventory if _is_project_owned(rel))
    transferable = {rel: digest for rel, digest in inventory.items() if rel not in set(retained)}
    source = project.legacy_memory_dir(project_root)
    destination = project.memory_dir_for_layout(project_root, project_id, project.CURRENT_LAYOUT)
    state_destination = project.state_dir_for_layout(
        project_root, project_id, project.CURRENT_LAYOUT
    )
    machine_local = sorted(
        rel
        for rel in transferable
        if _destination_for(rel, destination, state_destination) is state_destination
    )
    rules = _rules(source, transferable, destination, state_destination, mergeable=bound_here)
    collisions = sorted(rel for rel, rule in rules.items() if rule is None)
    merges = sorted(
        rel for rel, rule in rules.items() if rule not in (None, RULE_IDENTICAL)
    )
    identical = sorted(rel for rel, rule in rules.items() if rule == RULE_IDENTICAL)
    plain = [rel for rel in transferable if rel not in rules]
    plain_machine = len(set(plain) & set(machine_local))

    actions = [
        "copy {} portable file(s) from .dev-team-agents/{}/ to {}".format(
            len(plain) - plain_machine, project.LEGACY_MEMORY_DIR, destination
        ),
        "copy {} machine-local file(s) to {}".format(plain_machine, state_destination),
    ]
    if merges:
        actions.append(
            "merge {} file(s) into the copy the data store already holds, the project's "
            "copy being the live one: {}".format(
                len(merges),
                ", ".join("{} ({})".format(rel, _RULE_LABELS[rules[rel]]) for rel in merges),
            )
        )
        actions.append(
            "keep the store's previous copy of each merged file in the data-store quarantine"
        )
    if identical:
        actions.append(
            "skip {} file(s) the data store already holds unchanged".format(len(identical))
        )
    actions += [
        "verify every copied or merged file by sha256",
        "move the original directory to the data-store quarantine",
        "set layout = {} in .dev-team-agents/project.json".format(project.CURRENT_LAYOUT),
        "rewrite the managed .gitignore block without the user-data entries",
    ]
    if retained:
        actions.append(
            "keep {} project-owned file(s) in .dev-team-agents/{}/: {}".format(
                len(retained), project.LEGACY_MEMORY_DIR, ", ".join(retained)
            )
        )
    if collisions:
        actions.insert(
            0,
            "REFUSE: {} file(s) already exist at the destination and {}".format(
                len(collisions),
                "have no merge rule"
                if bound_here
                else _UNMERGED[role][0],
            ),
        )

    return {
        "path": str(project_root),
        "project_id": project_id,
        "from_layout": current,
        "to_layout": project.CURRENT_LAYOUT,
        "files": len(inventory),
        "source": str(source),
        "destination": str(destination),
        "state_destination": str(state_destination),
        "machine_local": machine_local,
        "retained": retained,
        "collisions": collisions,
        "merges": merges,
        "bound_here": bound_here,
        "git_tracked": [
            rel
            for rel in (
                "{}/{}".format(project.PROJECT_DIR, project.LEGACY_MEMORY_DIR),
            )
            if _git_tracked(project_root, rel)
        ],
        "actions": actions,
    }


def apply(root=None, emitter=None):
    """Perform the upgrade described by :func:`plan`."""
    preview = plan(root)
    project_root = Path(preview["path"])
    project_id = preview["project_id"]
    # The upgrade rewrites the project's memory pointers and ignore entries, and a workflow that
    # is running there compares the project with the state it started from (ADR-0073 § 3).
    bind_module.refuse_while_workflow_runs(project_root, "upgraded")

    if preview["collisions"]:
        unmerged = _UNMERGED.get(_checkout_role(project_root, project_id))
        raise ConflictError(
            "{} file(s) already exist in the data store for this project and cannot be "
            "merged".format(len(preview["collisions"])),
            hint=(
                unmerged[1]
                if unmerged
                else "They have no merge rule. Compare each with its copy under {} or {}, "
                "move one of the two aside and run the upgrade again.".format(
                    preview["destination"], preview["state_destination"]
                )
            ),
            details={"collisions": preview["collisions"][:20]},
        )

    # ADR-0024: the credentials file stays in the project. It must leave `user-data/`
    # before that directory is quarantined, so the real file never lands in quarantine.
    early_credentials = credentials_local.relocate(project_root, project_id)
    if early_credentials["conflicts"]:
        raise ConflictError(
            "two different credentials.local.json copies exist; nothing was upgraded",
            hint=(
                "Resolve the two credentials.local.json copies first (run `devteam doctor` "
                "to see them), keep one at {} and retry.".format(early_credentials["path"])
            ),
            details={"conflicts": early_credentials["conflicts"]},
        )

    source = project.legacy_memory_dir(project_root)
    destination = Path(preview["destination"])
    state_destination = Path(preview["state_destination"])
    retained = set(preview["retained"])
    before = _inventory(project_root)

    copied = []
    merged_files = []
    merged_backup = None
    # What each target must hold afterwards. A plain copy and an unchanged file equal
    # the source; a merged file equals the merge computed here, not either original.
    expected = {}
    # This lock keeps a second upgrade of the project out. It does not stop a writer
    # that takes no lock, which is why each store file is compared again with what
    # the merge read before it is replaced.
    with store_lock("upgrade-{}".format(project_id)):
        rules = _rules(
            source,
            [rel for rel in before if rel not in retained],
            destination,
            state_destination,
            # Asked again under the lock: `bind` may have re-pointed the entry since.
            mergeable=_checkout_role(project_root, project_id) == ROLE_BOUND,
        )
        unmergeable = sorted(rel for rel, rule in rules.items() if rule is None)
        if unmergeable:
            # The destination changed between the preview above and this lock.
            raise ConflictError(
                "{} file(s) appeared in the data store while the upgrade was "
                "starting; nothing was copied".format(len(unmergeable)),
                hint="Run the upgrade again.",
                details={"collisions": unmergeable[:20]},
            )
        # Every merge is computed before the first write, so a file that cannot be
        # merged after all stops the upgrade with the store untouched.
        payloads = {}
        for rel, rule in rules.items():
            if rule == RULE_IDENTICAL:
                continue
            target = _destination_for(rel, destination, state_destination) / rel
            payloads[rel] = (_merged(rule, source / rel, target), _digest(target))
        stamp = time.strftime("%Y-%m-%d")
        for rel in before:
            if rel in retained:
                continue
            target = _destination_for(rel, destination, state_destination) / rel
            if rules.get(rel) == RULE_IDENTICAL:
                expected[rel] = before[rel]
                continue
            if rel in payloads:
                payload, read_digest = payloads[rel]
                if _digest(target) != read_digest:
                    raise ConflictError(
                        "{} changed in the data store while it was being merged".format(rel),
                        hint="Nothing was removed. Run the upgrade again.",
                        details={"collisions": [rel]},
                    )
                # The store's copy is in quarantine before the new bytes replace it.
                quarantine.keep_copy(target, project_id, rel, group=MERGED_GROUP, stamp=stamp)
                merged_backup = quarantine.target_dir(project_id, group=MERGED_GROUP, stamp=stamp)
                jsonio.write_bytes_atomic(target, payload)
                expected[rel] = hashlib.sha256(payload).hexdigest()
                merged_files.append(rel)
                continue
            expected[rel] = before[rel]
            jsonio.ensure_dir(target.parent)
            shutil.copy2(str(source / rel), str(target))
            try:
                # `shutil.copy2` preserves the source mode, which may be a checkout's
                # 0644 on a file that is now a copy of `credentials.local.json`.
                # Containment should not depend on every source file having already
                # been owner-only — force it here instead.
                target.chmod(jsonio.STORE_FILE_MODE)
            except OSError:
                # A filesystem that cannot chmod (e.g. some network shares) still
                # produced a correct, verified copy; don't fail the upgrade over it.
                pass
            copied.append(rel)

        # Verify before giving up the only copy. A mismatch leaves the source
        # exactly where it was.
        mismatched = [
            rel
            for rel, digest in expected.items()
            if not _destination_for(rel, destination, state_destination).joinpath(rel).is_file()
            or _digest(_destination_for(rel, destination, state_destination) / rel) != digest
        ]
        if mismatched:
            raise EnvError(
                "{} file(s) did not copy correctly; nothing was removed".format(len(mismatched)),
                hint="Check free space and permissions on the data store, then retry.",
                details={"mismatched": mismatched[:20]},
            )

    # `quarantine.move()` relocates the whole legacy directory in one shot, and a
    # project-owned record (graphify.json) must never leave the project. Stage it
    # aside before the move and put it back once the directory is gone, rather than
    # teaching quarantine.move() to pick and choose what it carries.
    staging = None
    if retained:
        staging = tempfile.mkdtemp(prefix="devteam-upgrade-retain-")
        for rel in retained:
            staged = Path(staging) / rel
            staged.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(str(source / rel), str(staged))

    quarantined = None
    if source.is_dir():
        quarantined = quarantine.move(source, project_id, group="pre-upgrade-memory")

    if staging is not None:
        try:
            for rel in retained:
                restored = source / rel
                restored.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(str(Path(staging) / rel), str(restored))
        except OSError as exc:
            # The staged copy is the only one outside quarantine at this point, so it
            # is kept and named rather than cleaned up: an unconditional `finally`
            # would delete it and leave the project's committed file recoverable only
            # from git or by digging through the quarantine tree.
            raise EnvError(
                "the upgrade completed but {} project-owned file(s) could not be put "
                "back: {}".format(len(retained), exc),
                hint=(
                    "They are intact at {} and in the quarantine copy. Move them back to "
                    "{}/{}/ by hand.".format(staging, project.PROJECT_DIR, project.LEGACY_MEMORY_DIR)
                ),
                details={"staged_at": staging, "files": sorted(retained)},
            ) from exc
        else:
            shutil.rmtree(staging, ignore_errors=True)

    project.set_layout(project_root, project.CURRENT_LAYOUT)
    pointers = project.write_pointers(project_root, project_id)

    gitignore_path = project_root / ".gitignore"
    kept = [
        entry
        for entry in gitignore.read_managed_entries(gitignore_path)
        if entry not in RETIRED_GITIGNORE_ENTRIES
    ]
    _, ignore_action = gitignore.apply_managed_block(gitignore_path, kept)

    # The two pointers `write_pointers` just created carry an absolute path into one
    # developer's store, so they can never be committed.
    #
    # **Usually they are already excluded and this step reports `unchanged`**: `bind`
    # rebuilds the local exclude block from its whole artifact set and the pointers are
    # artifacts, so any project bound in `link` or `copy` mode is covered before `upgrade`
    # runs. The narrower case this closes is a project whose block does **not** have them —
    # a `vendored` bind, where `bind` skips the exclude write entirely; a checkout that
    # became a git repository after it was bound, so `local_exclude_file` was `None` at
    # bind time; or a block someone edited. In those, `upgrade` wrote the pointers and
    # touched no ignore file, leaving two untracked entries in every `git status` until
    # some later `devteam sync` happened to rebuild the block.
    #
    # Unioned into the existing managed entries rather than written as the block: replacing
    # it would erase the 100+ artifact paths `bind` put there.
    exclude_file = gitignore.local_exclude_file(project_root)
    exclude_action = "skipped"
    if exclude_file is not None:
        pointer_paths = [pointer["path"] for pointer in pointers]
        existing = gitignore.read_managed_entries(exclude_file)
        merged = sorted(set(existing) | set(pointer_paths))
        if merged != sorted(set(existing)):
            _, exclude_action = gitignore.apply_managed_block(exclude_file, merged)
        else:
            exclude_action = "unchanged"

    final_credentials = credentials_local.relocate(project_root, project_id)
    credentials_report = {
        "path": final_credentials["path"],
        "changed": early_credentials["changed"] or final_credentials["changed"],
        "moved": early_credentials["moved"] + final_credentials["moved"],
        "quarantined": early_credentials["quarantined"] + final_credentials["quarantined"],
        "conflicts": final_credentials["conflicts"] or early_credentials["conflicts"],
    }

    if emitter is not None and preview["git_tracked"]:
        emitter.warn(
            "the old memory directory was tracked by git — commit its removal: "
            "git rm -r --cached {}".format(" ".join(preview["git_tracked"]))
        )

    return {
        "path": str(project_root),
        "project_id": project_id,
        "from_layout": preview["from_layout"],
        "to_layout": project.CURRENT_LAYOUT,
        "copied": len(copied),
        "merged": sorted(merged_files),
        "merged_backup": str(merged_backup) if merged_backup else None,
        "retained": sorted(retained),
        "destination": str(destination),
        "state_destination": str(state_destination),
        "quarantined": str(quarantined) if quarantined else None,
        "state_pointer": pointers[0]["path"],
        "memory_pointer": pointers[1]["path"],
        "gitignore": ignore_action,
        "git_exclude": exclude_action,
        "git_tracked": preview["git_tracked"],
        "credentials_local": credentials_report,
    }


def pending_projects():
    """Bound projects still on an older layout, for the banner and doctor."""
    stale = []
    for project_id, entry in sorted(registry.entries().items()):
        root = Path(entry.get("path", ""))
        if not root.is_dir():
            continue
        try:
            if project.upgrade_available(root):
                stale.append({"project_id": project_id, "path": str(root), "layout": project.layout(root)})
        except EnvError:
            continue
    return stale
