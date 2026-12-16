"""The single writer and parser of ``session-summary.md`` (ADR-0109).

The CLI and the hooks go through this module. Every write takes the summary lock and replaces the
file atomically; rotation runs on every write and still deletes whole dated blocks past the
configured limits (ADR-0109 section 2). ``session-summary.archive.md`` is only ever read.

Layout the parser relies on: blocks split at ``^## YYYY-MM-DD`` headings, newest first. A block
whose heading does not parse, and any text before the first heading, is kept verbatim where it is
and is never rotated.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import sqlite3
import stat
import sys
import unicodedata
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

from . import jsonio, lock, paths, providers, tasks

SUMMARY = "session-summary.md"
ARCHIVE = "session-summary.archive.md"
LOCK_NAME = ".session-summary.lock"
CHECKPOINT_MARKER = "devteam-session-checkpoint"
ANCHOR_MARKER = "devteam-session"
MAX_FIELD_TEXT = 4000
MAX_SESSION = 128

_BLOCK_SPLIT = re.compile(r"(?m)(?=^## \d{4}-\d{2}-\d{2})")
_HEADING = re.compile(r"^## (\d{4}-\d{2}-\d{2})(?: (\d{2}:\d{2}:\d{2}))?(?: *\| *(.*?))? *$")
_CHECKPOINT = re.compile(
    r"<!--\s*" + CHECKPOINT_MARKER + r":\s+id=(\S+)\s+(complete|incomplete)\s+branch=(\S+)\s+-->"
)
_ANCHOR = re.compile(r"<!--\s*" + ANCHOR_MARKER + r":((?:\s+\w+=\S+)*)\s*-->")
_BRANCH_TOKEN = re.compile(r"^b[0-9a-f]+$")
_DECISION = re.compile(r"(?mi)^\*\*(?:Decisions|What changed)\*\*:\s*(.+)$")
_FOOTER = re.compile(r"(?m)^---[ \t]*\r?\n*\Z")
_SAFE_SESSION = re.compile(r"[^A-Za-z0-9._-]+")


class MemoryWriteError(ValueError):
    """A write the module refuses (bad input, symlinked target)."""


@dataclass(frozen=True)
class Entry:
    raw: str
    parsed: bool
    date: str = ""
    time: str = ""
    title: str = ""
    kind: str = "text"  # text (unparsed), entry, checkpoint
    status: str = "complete"
    branch: str = ""
    provider: str = ""
    session: str = ""
    id: str = ""

    @property
    def key(self) -> tuple[str, str]:
        return (self.date, self.time or "00:00:00")

    @property
    def stub(self) -> bool:
        return self.kind == "checkpoint" and self.status == "incomplete"


def branch_token(name) -> str:
    """A reversible, delimiter-safe branch token for a trusted HTML comment."""
    return "b" + str(name).encode("utf-8", errors="replace").hex()


def format_anchor(provider: str = "", session: str = "", branch: str = "") -> str:
    """The one anchor comment; no path, host or user name ever enters it.

    Every field is optional so ``memory add`` can record ``branch`` before the Stop hook knows the
    provider and session. ``branch`` is a ``branch_token``; provider and session come together.
    """
    parts = []
    if provider or session:
        if provider not in providers.ALL_PROVIDERS:
            raise MemoryWriteError("unknown provider: {!r}".format(provider))
        token = _SAFE_SESSION.sub("-", str(session or "")).strip("-")[:MAX_SESSION]
        if not token:
            raise MemoryWriteError("empty session id")
        parts += ["provider=" + provider, "session=" + token]
    if branch:
        if not _BRANCH_TOKEN.match(str(branch)):
            raise MemoryWriteError("invalid branch token")
        parts.append("branch=" + branch)
    if not parts:
        raise MemoryWriteError("an anchor needs a session or a branch")
    return "<!-- {}: {} -->".format(ANCHOR_MARKER, " ".join(parts))


def _header_lines(text: str) -> list[str]:
    """The lines a marker may sit on: lines 2 and 3 of an entry block, or all of a bare marker text.

    Body text is agent-written, so a marker anywhere else in a block is never trusted.
    """
    lines = text.split("\n")
    return lines[1:3] if _HEADING.match(lines[0].rstrip("\r")) else lines


def parse_anchor_fields(text: str) -> dict:
    """``provider``, ``session`` and ``branch`` of the first anchor in ``text``; an absent or invalid field is ``""``."""
    found = _ANCHOR.search("\n".join(_header_lines(text or "")))
    fields = dict(re.findall(r"(\w+)=(\S+)", found.group(1))) if found else {}
    provider, session = fields.get("provider", ""), fields.get("session", "")
    if provider not in providers.ALL_PROVIDERS or not session:
        provider = session = ""
    branch = fields.get("branch", "")
    return {"provider": provider, "session": session, "branch": branch if _BRANCH_TOKEN.match(branch) else ""}


def parse_anchor(text: str):
    """``(provider, session)`` of the first anchor in ``text``, or ``None``."""
    fields = parse_anchor_fields(text)
    return (fields["provider"], fields["session"]) if fields["provider"] else None


def entry_id(raw: str) -> str:
    lines = raw.split("\n", 3)
    material = lines[0].rstrip("\r")
    if len(lines) > 1 and _CHECKPOINT.search(lines[1]):
        material += "\n" + lines[1].strip()
    return "e" + hashlib.sha256(material.encode("utf-8", errors="replace")).hexdigest()[:12]


def parse_block(raw: str) -> Entry:
    head = raw.partition("\n")[0].rstrip("\r")
    found = _HEADING.match(head)
    if not found:
        return Entry(raw=raw, parsed=False)
    try:
        datetime.strptime(found.group(1), "%Y-%m-%d")
    except ValueError:
        return Entry(raw=raw, parsed=False)
    marker = _CHECKPOINT.search("\n".join(_header_lines(raw)[:1]))
    anchor = parse_anchor_fields(raw)
    return Entry(
        raw=raw, parsed=True, date=found.group(1), time=found.group(2) or "",
        title=(found.group(3) or "").strip(),
        kind="checkpoint" if marker else "entry",
        status=marker.group(2) if marker else "complete",
        branch=marker.group(3) if marker else anchor["branch"],
        provider=anchor["provider"], session=anchor["session"],
        id=entry_id(raw),
    )


def split_blocks(content: str) -> list[str]:
    return [block for block in _BLOCK_SPLIT.split(content) if block]


def parse(content: str) -> list[Entry]:
    return [parse_block(block) for block in split_blocks(content)]


def iter_entries(content: str):
    """Parsed entries only, newest-first as stored: the unit a BM25 index ranks."""
    for entry in parse(content):
        if entry.parsed:
            yield entry


def read_text(path) -> str:
    """Text of a regular, non-symlinked file, else empty."""
    p = Path(path)
    if paths.is_link(p) or not p.is_file():
        return ""
    try:
        return p.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def read_archive(memory_dir) -> list[Entry]:
    """Blocks of ``session-summary.archive.md``; the archive is opened for reading only."""
    return list(iter_entries(read_text(Path(memory_dir) / ARCHIVE)))


def latest(entries, branch=None):
    """``(entry, branch_known)``: newest complete entry for ``branch``.

    A named branch matches the branch of a checkpoint marker or of an entry anchor: never another
    branch's entry and never a legacy entry with no branch. A branch that is unknown or detached
    returns the newest complete entry of any kind with ``branch_known`` false (ADR-0109 section 4).
    """
    complete = [e for e in entries if e.parsed and e.status == "complete"]
    if not branch or branch in ("detached", "unknown"):
        return (max(complete, key=lambda e: e.key, default=None), False)
    token = branch_token(branch)
    same = [e for e in complete if e.branch == token]
    return (max(same, key=lambda e: e.key, default=None), True)


def _neutral(text: str) -> str:
    """No ``<!`` survives, so agent text can never open an HTML comment marker (one pass is stable)."""
    return re.sub(r"<(?=!)", "&lt;", text)


def _text(value, limit=MAX_FIELD_TEXT) -> str:
    if not isinstance(value, str):
        return ""
    lines = []
    for line in value.splitlines():
        flat = tasks.clean_line(line, limit) or ""
        flat = _neutral(flat)
        if re.match(r"^#{2}\s+\d{4}-\d{2}-\d{2}", flat):
            flat = " " + flat
        lines.append(flat)
    return "\n".join(lines).strip("\n")


def _fields_block(fields) -> str:
    parts = []
    for key, label in (("done", "Done"), ("decisions", "Decisions"), ("next", "Next")):
        body = _text(fields.get(key))
        if body:
            parts.append("**{}**: {}".format(label, body))
    return "\n\n".join(parts)


def _agent_name(fields) -> str:
    agent = tasks.clean_line(fields.get("agent") or "", 80) if isinstance(fields.get("agent"), str) else None
    return re.sub(r"[^\w .-]", "", agent or "").strip()


def _stamp(now) -> str:
    return now.strftime("%Y-%m-%d %H:%M:%S")


def new_entry_text(fields, now, provider=None, session=None, branch=None) -> str:
    title = _neutral(tasks.clean_line(fields.get("title") or "", 200) or "")
    if not title:
        raise MemoryWriteError("title is required")
    lines = ["## {} | {}".format(_stamp(now), title)]
    token = branch_token(branch) if branch else ""
    for given in ((provider or "", session or "", token), ("", "", token)):
        if bool(given[0]) != bool(given[1]) or not (given[0] or given[2]):
            continue
        try:
            lines.append(format_anchor(*given))
            break
        except MemoryWriteError:
            continue
    agent = _agent_name(fields)
    body = _fields_block(fields)
    if agent:
        lines.append("### " + agent)
    if body:
        lines.append(body)
    return "\n".join(lines) + "\n\n---\n\n"


def insert_block(content: str, text: str) -> str:
    """Insert one formatted block in date order, newest first; text before the first entry stays on top."""
    blocks = split_blocks(content)
    new_key = parse_block(text).key
    position = len(blocks)
    for index, block in enumerate(blocks):
        existing = parse_block(block)
        if existing.parsed and existing.key <= new_key:
            position = index
            break
    if position > 0 and not blocks[position - 1].endswith("\n"):
        blocks[position - 1] += "\n"
    blocks.insert(position, text)
    return "".join(blocks)


def add_entry(content: str, fields, now, provider=None, session=None, branch=None):
    """``(content, entry_id)`` after adding ``fields`` as a new entry, or as an agent contribution."""
    title = _neutral(tasks.clean_line(fields.get("title") or "", 200) or "")
    if not title:
        raise MemoryWriteError("title is required")
    agent = _agent_name(fields)
    if agent:
        blocks = split_blocks(content)
        today = now.strftime("%Y-%m-%d")
        for index, block in enumerate(blocks):
            entry = parse_block(block)
            if entry.parsed and entry.kind == "entry" and entry.date == today and entry.title.casefold() == title.casefold():
                sub = "### {}\n{}".format(agent, _fields_block(fields)).rstrip()
                footer = _FOOTER.search(block)
                if footer:
                    blocks[index] = block[: footer.start()].rstrip("\n") + "\n\n" + sub + "\n\n" + block[footer.start():]
                else:
                    blocks[index] = block.rstrip("\n") + "\n\n" + sub + "\n\n"
                return "".join(blocks), entry.id
    text = new_entry_text(dict(fields, title=title), now, provider, session, branch)
    return insert_block(content, text), entry_id(text)


def stamp_anchor(content: str, target_id: str, provider: str, session: str) -> str:
    """Add provider and session to the entry ``target_id``, keeping its branch; one that has both is left as is."""
    format_anchor(provider, session)
    blocks = split_blocks(content)
    for index, block in enumerate(blocks):
        entry = parse_block(block)
        if not entry.parsed or entry.id != target_id:
            continue
        if parse_anchor(block):
            return content
        lines = block.split("\n")
        held = next((i for i in (1, 2) if i < len(lines) and _ANCHOR.search(lines[i])), None)
        if held is not None:
            lines[held] = format_anchor(provider, session, parse_anchor_fields(lines[held])["branch"])
        else:
            at = 2 if len(lines) > 1 and _CHECKPOINT.search(lines[1]) else 1
            lines.insert(at, format_anchor(provider, session))
        blocks[index] = "\n".join(lines)
        return "".join(blocks)
    return content


def retention(store) -> tuple[int, int]:
    """``(max_days, max_entries)`` from the project's preferences; 30 and 30 by default."""
    config = Path(store) / ".dev-team-agents"
    values = _read_prefs(config / "resolved" / "preferences.json") or _read_prefs(config / "user-data" / "preferences.json")
    days = values.get("session_summary_max_days", 30)
    entries = values.get("session_summary_max_entries", 30)
    return (days if isinstance(days, int) and not isinstance(days, bool) and days > 0 else 30,
            entries if isinstance(entries, int) and not isinstance(entries, bool) and entries > 0 else 30)


def _read_prefs(path) -> dict:
    p = Path(path)
    if paths.is_link(p) or not p.is_file():
        return {}
    try:
        result = jsonio.read_json(p, default={})
    except Exception:  # noqa: BLE001 — a bad preferences file means defaults
        return {}
    return result if isinstance(result, dict) else {}


def rotate(content: str, days: int, entries: int, now=None):
    """``(content, dropped)``: delete whole blocks past the limits; unparsed blocks are never touched.

    Incomplete compaction occurrences do not count toward ``entries``; only the newest one per
    branch is kept. ``dropped`` lists the removed blocks that may carry a decision.
    """
    now = now or datetime.now()
    cutoff = (now - timedelta(days=days)).strftime("%Y-%m-%d")
    items = parse(content)
    drop: set[int] = set()
    superseded: set[int] = set()
    for index, item in enumerate(items):
        if item.parsed and item.date < cutoff:
            drop.add(index)
    newest: dict[str, int] = {}
    for index, item in enumerate(items):
        if index in drop or not item.stub:
            continue
        held = newest.get(item.branch)
        if held is None or item.key > items[held].key:
            if held is not None:
                superseded.add(held)
            newest[item.branch] = index
        else:
            superseded.add(index)
    drop |= superseded
    counted = [i for i, item in enumerate(items) if item.parsed and not item.stub and i not in drop]
    ranked = sorted(counted, key=lambda i: (items[i].key, -i), reverse=True)
    drop |= set(ranked[entries:])
    dropped = [items[i].raw for i in sorted(drop) if i not in superseded and not items[i].stub]
    return "".join(item.raw for i, item in enumerate(items) if i not in drop), dropped


def promotion_warnings(base, dropped) -> list[str]:
    """Expiring decisions that no ADR or wiki index row covers; it only reports (ADR-0109 section 2)."""
    decisions = []
    for block in dropped:
        found = _DECISION.search(block)
        line = tasks.clean_line(found.group(1), 240) if found else None
        if line:
            decisions.append(line)
    if not decisions:
        return []
    candidates = _index_candidates(str(base))
    if candidates is None:
        return []
    messages = []
    for line in decisions:
        spoken = recall_stems(line)
        if not any(score(spoken, [k.strip() for k in kws if k.strip()], set(title)) for kws, title in candidates):
            messages.append("Expiring session decision not found in ADR/wiki: {}".format(line))
    return messages


def _recall():
    lib = str(Path(__file__).resolve().parents[1])
    if lib not in sys.path:
        sys.path.append(lib)
    import docs_root  # noqa: PLC0415
    import recall  # noqa: PLC0415
    return recall, docs_root


def recall_stems(text):
    return _recall()[0].stems(text)


def score(prompt_stems, keywords, title_stems):
    return _recall()[0].score(prompt_stems, keywords, title_stems)


def _index_candidates(base):
    """``[(keywords, title_stems)]`` of ADR and wiki index rows, or ``None`` when unreadable."""
    try:
        recall, docs_root = _recall()
        docs = docs_root.write_root(base)
        rows = list(recall.adr_candidates(base, docs)) + list(recall.wiki_candidates(base, docs))
    except Exception:  # noqa: BLE001 — an unreadable index must not block a write
        return None
    return [(row[2], row[3]) for row in rows]


def _append_regular(path, line) -> None:
    """Append ``line`` to ``path`` without following a symlink; anything but a regular file is refused."""
    if paths.is_link(path):
        return
    flags = os.O_WRONLY | os.O_APPEND | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    descriptor = os.open(str(path), flags, 0o600)
    try:
        if not stat.S_ISREG(os.fstat(descriptor).st_mode):
            return
        os.write(descriptor, line.encode("utf-8"))
    finally:
        os.close(descriptor)


def queue_warning(state, store, message) -> None:
    """Append one Promotion Guard notification to the machine-local queue."""
    state = Path(state)
    if paths.is_link(state):
        return
    config = Path(store) / ".dev-team-agents" / "project.json"
    try:
        project_data = jsonio.read_json(config, default={}) if config.is_file() and not paths.is_link(config) else {}
    except Exception:  # noqa: BLE001
        project_data = {}
    digest = "h" + hashlib.sha256(message.encode("utf-8", errors="replace")).hexdigest()
    record = {"id": digest, "ts": datetime.now().timestamp(),
              "project_id": str((project_data or {}).get("project_id", "unknown")),
              "session_id": "", "level": "warning", "code": "session-summary.promotion-guard",
              "message": message, "dedupe_key": digest, "expires_at": None}
    try:
        state.mkdir(parents=True, exist_ok=True)
        with lock.Lock(str(state / ".session-summary-notifications.lock"), timeout=2.0, stale_after=30.0):
            _append_regular(state / "notifications.jsonl", json.dumps(record, ensure_ascii=False) + "\n")
    except OSError:
        return


def commit(summary, build, *, store, state, base, now=None) -> dict:
    """Read, ``build(content, now)``, rotate and atomically replace the summary under its lock.

    ``build`` returns the new content, or ``None`` to leave the file alone. ``store`` is the
    directory holding ``.dev-team-agents``; ``state`` the machine-local state dir; ``base`` the
    checkout whose ADR and wiki indexes the Promotion Guard reads.
    """
    summary = Path(summary)
    if paths.is_link(summary):
        raise MemoryWriteError("refusing a symlinked summary")
    now = now or datetime.now()
    days, entries = retention(store)
    state = Path(state)
    state.mkdir(parents=True, exist_ok=True)
    summary.parent.mkdir(parents=True, exist_ok=True)
    with lock.Lock(str(state / LOCK_NAME), timeout=5.0, stale_after=30.0):
        content = read_text(summary) if summary.is_file() else ""
        built = build(content, now)
        if built is None:
            return {"written": False, "dropped": 0, "warnings": []}
        final, dropped = rotate(built, days, entries, now)
        jsonio.write_bytes_atomic(summary, final.encode("utf-8"), mode=0o600)
    warnings = promotion_warnings(base, dropped)
    for message in warnings:
        queue_warning(state, store, message)
    return {"written": True, "dropped": len(dropped), "warnings": warnings}


# -- locating the memory of a checkout ------------------------------------------------------------


def _git_dirs(root):
    """``(top, git_dir, common_dir)`` of the checkout holding ``root``, or None outside git."""
    from . import project  # noqa: PLC0415

    lines = project.git_lines(
        root, "rev-parse", "--path-format=absolute", "--show-toplevel", "--git-dir", "--git-common-dir")
    if lines is None or len(lines) != 3:
        return None
    return tuple(Path(line.strip()).resolve() for line in lines)


def _is_linked_worktree(top, git_dir, common) -> bool:
    """True only for a worktree git itself registered under ``common/worktrees`` and pointing back at ``top``.

    A committed or crafted ``.git`` file can name any ``commondir``; requiring the back-pointer in
    ``<common>/worktrees/<name>/gitdir`` keeps such a file from redirecting the store.
    """
    if git_dir.parent != common / "worktrees":
        return False
    try:
        back = (git_dir / "gitdir").read_text(encoding="utf-8").strip()
    except (OSError, UnicodeDecodeError):
        return False
    return bool(back) and Path(back).resolve() == top / ".git"


def _inside(path, parent) -> bool:
    try:
        path.relative_to(parent)
    except ValueError:
        return False
    return True


def _holds_project(path) -> bool:
    config = path / ".dev-team-agents"
    return (config / "project.json").is_file() or (config / "memory-dir").is_file()


def storage_root(root) -> Path:
    """The checkout holding ``.dev-team-agents``: a linked worktree always maps to its main checkout.

    ``project.json`` is committed, so a linked worktree carries one too; it identifies topology and
    never makes the worktree the home of machine-local memory. The mapping uses git's common dir,
    the same one ``scripts/hooks/lib/session-summary-detect.sh`` takes.
    """
    root = Path(root).resolve()
    dirs = _git_dirs(root)
    if dirs is not None:
        top, git_dir, common = dirs
        main = common.parent
        if common.name == ".git" and (main / ".dev-team-agents").is_dir() and _is_linked_worktree(top, git_dir, common):
            try:
                walk = main / root.relative_to(top)
            except ValueError:
                walk = main
            while True:
                if _holds_project(walk) and _inside(walk.resolve(), main):
                    return walk.resolve()
                if walk == main or walk.parent == walk:
                    return main
                walk = walk.parent
        if git_dir == common and common.name == ".git" and (main / ".dev-team-agents").is_dir():
            return root if _holds_project(root) else main
    return root


def locate(root):
    """``(store, memory_dir, state_dir)`` for the checkout ``root``.

    Both directories come from the project's recorded layout and identity (``project.memory_dir`` and
    ``project.state_dir``), never from the committed pointer files, which a repository controls. A
    layout-1 directory must sit inside the checkout and must not be a link.
    """
    from . import bind, project  # noqa: PLC0415

    store = storage_root(root)
    memory_dir = Path(project.memory_dir(store))
    state_dir = Path(project.state_dir(store))
    if project.layout(store) < project.LAYOUT_MEMORY_IN_STORE:
        bind.require_inside(memory_dir, store, "the memory directory")
    for held in (memory_dir, state_dir):
        if paths.is_link(held):
            raise MemoryWriteError("refusing a linked memory or state directory")
    return store, memory_dir, state_dir


# -- pending anchors (written by ``devteam memory add``, claimed by the Stop hook) ----------------

PENDING_NAME = ".memory-pending-anchors.json"
PENDING_LOCK = ".memory-pending-anchors.lock"
#: A pending entry older than this when it is claimed is expired and never stamped (fail-open).
PENDING_WINDOW = timedelta(hours=6)
PENDING_TTL = timedelta(days=7)
PENDING_MAX = 50


def _pending_read(state_dir) -> dict:
    path = Path(state_dir) / PENDING_NAME
    if paths.is_link(path) or not path.is_file():
        return {}
    try:
        data = jsonio.read_json(path, default={})
    except Exception:  # noqa: BLE001 — a damaged record is a lost hint, not a failure
        return {}
    return data if isinstance(data, dict) else {}


def _pending_items(data, checkout):
    items = data.get(str(checkout))
    return [i for i in items if isinstance(i, dict) and i.get("entry_id")] if isinstance(items, list) else []


def _pending_write(state_dir, data) -> None:
    path = Path(state_dir) / PENDING_NAME
    if data:
        jsonio.write_json_atomic(path, data)
    elif path.is_file() and not paths.is_link(path):
        path.unlink()


def _pending_lock(state_dir):
    return lock.Lock(str(Path(state_dir) / PENDING_LOCK), timeout=3.0, stale_after=30.0)


def _parse_stamp(value):
    try:
        return datetime.fromisoformat(str(value))
    except ValueError:
        return None


def record_pending(state_dir, entry_id, checkout, now=None) -> None:
    """Remember an entry written without an anchor so the Stop hook can anchor it later."""
    now = now or datetime.now()
    state_dir = Path(state_dir)
    state_dir.mkdir(parents=True, exist_ok=True)
    key = str(checkout)
    with _pending_lock(state_dir):
        data = _pending_read(state_dir)
        items = [i for i in _pending_items(data, key)
                 if i["entry_id"] != entry_id and (_parse_stamp(i.get("created_at")) or now) > now - PENDING_TTL]
        items.append({"entry_id": entry_id, "checkout": key, "created_at": now.isoformat(timespec="seconds")})
        data[key] = items[-PENDING_MAX:]
        _pending_write(state_dir, data)


def pending_count(state_dir, checkout) -> int:
    return len(_pending_items(_pending_read(state_dir), str(checkout)))


def claim_pending(state_dir, summary, checkout, provider, session, *, store, base, now=None) -> dict:
    """Anchor this checkout's pending entries with ``provider``/``session`` and forget them.

    The pending items are removed first, so a crash loses an anchor and never repeats a stamp. A
    ``created_at`` spread wider than ``PENDING_WINDOW`` may be several sessions: nothing is stamped.
    An item older than ``PENDING_WINDOW`` at claim time is expired: dropped, never stamped, because
    the session that wrote it is over. Two live sessions in one checkout inside the window are a
    known limitation: the first Stop to run claims the entries.
    """
    now = now or datetime.now()
    state_dir = Path(state_dir)
    key = str(checkout)
    with _pending_lock(state_dir):
        data = _pending_read(state_dir)
        if key not in data:
            return {"claimed": 0, "dropped": 0}
        items = _pending_items(data, key)
        data.pop(key)
        _pending_write(state_dir, data)
    total = len(items)
    parsed = [(i, _parse_stamp(i.get("created_at"))) for i in items]
    if not items or any(stamp is None for _i, stamp in parsed):
        return {"claimed": 0, "dropped": total}
    live = [(i, stamp) for i, stamp in parsed if now - stamp <= PENDING_WINDOW]
    items = [i for i, _stamp in live]
    stamps = [stamp for _i, stamp in live]
    if not items or max(stamps) - min(stamps) > PENDING_WINDOW:
        return {"claimed": 0, "dropped": total}
    try:
        format_anchor(provider, session)
    except MemoryWriteError:
        return {"claimed": 0, "dropped": total}
    ids = [i["entry_id"] for i in items]

    def build(content, _now):
        text = content
        for target in ids:
            text = stamp_anchor(text, target, provider, session)
        return None if text == content else text

    try:
        written = commit(summary, build, store=store, state=state_dir, base=base)["written"]
    except (MemoryWriteError, OSError):
        written = False
    return {"claimed": len(ids) if written else 0, "dropped": total - len(ids) if written else total}


# -- reading: status, search, show -----------------------------------------------------------------

SNIPPET = 200
SHOW_FIELD_CHARS = 8000
SHOW_TEXT_CHARS = 40000
BM25_K1 = 1.2
BM25_B = 0.75
_COMMENT = re.compile(r"^\s*<!--.*-->\s*$")
_LABEL = re.compile(r"^\*\*([^*:]+)\*\*:\s*(.*)$")


def _body_lines(raw):
    lines = raw.split("\n")[1:]
    return [ln for ln in lines if ln.strip() and not _COMMENT.match(ln) and ln.strip() != "---"]


def _branch_name(token):
    if token.startswith("b"):
        try:
            return bytes.fromhex(token[1:]).decode("utf-8")
        except ValueError:
            return token
    return token


def _fields(raw):
    found, label = {}, None
    for line in _body_lines(raw):
        match = _LABEL.match(line)
        if match:
            label = re.sub(r"[^a-z0-9]+", "_", match.group(1).lower()).strip("_")
            found[label] = match.group(2).strip()
        elif label and not line.startswith("#"):
            found[label] += "\n" + line
    return found


def entry_view(entry, source="summary", full=True) -> dict:
    anchor = parse_anchor(entry.raw)
    view = {
        "id": entry.id, "date": entry.date, "time": entry.time, "title": tasks.clean_line(entry.title, 200) or "",
        "kind": entry.kind, "status": entry.status, "source": source,
        "branch": _branch_name(entry.branch) if entry.branch else None,
        "anchor": {"provider": anchor[0], "session": anchor[1]} if anchor else None,
    }
    if full:
        view["fields"] = {k: tasks.clean_block(v, SHOW_FIELD_CHARS) or "" for k, v in _fields(entry.raw).items()}
        view["text"] = tasks.clean_block(entry.raw.rstrip().removesuffix("---").rstrip(), SHOW_TEXT_CHARS) or ""
    return view


def load(memory_dir):
    """``(summary_entries, archive_entries)``; a missing file is an empty list, never an error."""
    memory_dir = Path(memory_dir)
    return list(iter_entries(read_text(memory_dir / SUMMARY))), read_archive(memory_dir)


def status(root) -> dict:
    store, memory_dir, state_dir = locate(root)
    summary = memory_dir / SUMMARY
    content = read_text(summary)
    entries = list(iter_entries(content))
    archive = read_archive(memory_dir)
    days, cap = retention(store)
    counted = [e for e in entries if not e.stub]
    disorder = sum(1 for a, b in zip(entries, entries[1:]) if a.key < b.key)
    archive_file = memory_dir / ARCHIVE
    return {
        "present": bool(content), "entries": len(counted), "cap": cap, "days": days,
        "bytes": len(content.encode("utf-8")),
        "incomplete_stubs": len(entries) - len(counted), "out_of_order": disorder,
        "over_cap": len(counted) > cap,
        "archive": {"present": archive_file.is_file() and not paths.is_link(archive_file), "entries": len(archive)},
        "pending_anchors": pending_count(state_dir, Path(root).resolve()),
    }


def _fold(text) -> str:
    """``text`` without diacritics, so "migracao" finds "migração"."""
    return "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))


def _stems(text):
    return recall_stems(_fold(text))


def search(memory_dir, query, limit=5) -> dict:
    """BM25 over summary then archive entries (the archive is read, never written)."""
    summary, archive = load(memory_dir)
    seen, docs = set(), []
    for source, group in (("summary", summary), ("archive", archive)):
        for entry in group:
            if entry.stub or entry.id in seen:
                continue
            seen.add(entry.id)
            body = "\n".join(_body_lines(entry.raw))
            docs.append((entry, source, body, _stems(entry.title + "\n" + body)))
    terms = list(dict.fromkeys(_stems(query)))
    if not terms or not docs:
        return {"query": query, "total": 0, "corpus": len(docs), "results": []}
    average = sum(len(d[3]) for d in docs) / len(docs) or 1.0
    frequency = {t: sum(1 for d in docs if t in d[3]) for t in terms}
    rows = []
    for entry, source, body, tokens in docs:
        total = 0.0
        for term in terms:
            n = tokens.count(term)
            if not n:
                continue
            idf = math.log(1 + (len(docs) - frequency[term] + 0.5) / (frequency[term] + 0.5))
            total += idf * n * (BM25_K1 + 1) / (n + BM25_K1 * (1 - BM25_B + BM25_B * len(tokens) / average))
        if total > 0:
            rows.append((total, entry, source, body))
    rows.sort(key=lambda r: r[1].key, reverse=True)
    rows.sort(key=lambda r: r[0], reverse=True)
    matched = len(rows)
    results = []
    for total, entry, source, body in rows[:max(1, limit)]:
        lines = [ln for ln in body.split("\n") if not ln.startswith("#")] or [entry.title]
        pick = next((ln for ln in lines if set(terms) & set(_stems(ln))), lines[0])
        results.append({"id": entry.id, "date": entry.date, "title": tasks.clean_line(entry.title, 200) or "",
                        "snippet": tasks.clean_line(pick, SNIPPET) or "", "source": source,
                        "score": round(total, 4)})
    return {"query": query, "total": matched, "corpus": len(docs), "results": results}


def find(memory_dir, target):
    """``(entry, source)`` of the entry with this id, or ``(None, None)``."""
    summary, archive = load(memory_dir)
    for source, group in (("summary", summary), ("archive", archive)):
        for entry in group:
            if entry.id == target:
                return entry, source
    return None, None


# -- L3: the transcript of the session an entry is anchored to -------------------------------------

TRANSCRIPT_TURNS = 6
TRANSCRIPT_MAX_TURNS = 50
TURN_CHARS = 2000
_SAFE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
_NOISE = ("<environment_context", "<user_instructions", "<permissions", "<system-reminder",
          "<bash-stdout", "<local-command-stdout")


class TranscriptUnreadable(Exception):
    """A transcript that was located but cannot be read."""


def _turn(role, text):
    if not isinstance(text, str) or role not in ("user", "assistant"):
        return None
    if text.lstrip().startswith(_NOISE) or not text.strip():
        return None
    return {"role": role, "text": text}


def _claude_turns(session, roots, home):
    from . import mining  # noqa: PLC0415

    base = Path(home or Path.home()) / ".claude" / "projects"
    slugs = {re.sub(r"[^A-Za-z0-9]", "-", str(r)) for r in roots}
    try:
        names = sorted(os.listdir(base))
    except OSError:
        return None
    path = None
    for name in names:
        if name in slugs or any(name.startswith(s + "--worktrees-") for s in slugs):
            candidate = base / name / (session + ".jsonl")
            if candidate.is_file() and not paths.is_link(candidate):
                path = candidate
                break
    if path is None:
        return None
    if path.stat().st_size > mining.MAX_FILE_BYTES:
        raise TranscriptUnreadable("transcript too large")
    turns = []
    for obj in mining._lines(path):
        if obj.get("type") not in ("user", "assistant") or obj.get("isSidechain") or obj.get("isMeta"):
            continue
        content = (obj.get("message") or {}).get("content")
        if isinstance(content, list):
            content = "\n".join(b.get("text", "") for b in content if isinstance(b, dict) and b.get("type") == "text")
        item = _turn(obj["type"], content)
        if item:
            turns.append(item)
    return turns


def _codex_turns(session, roots, home):
    from . import mining  # noqa: PLC0415

    base = Path(os.environ.get("CODEX_HOME") or Path(home or Path.home()) / ".codex") / "sessions"
    files = []
    for dirpath, _dirs, names in os.walk(base):
        files += [os.path.join(dirpath, n) for n in names if n.startswith("rollout-") and n.endswith(".jsonl")]
    files = [f for f in files if not os.path.islink(f)]
    named = mining._newest([f for f in files if session in os.path.basename(f)])
    ordered = named + mining._newest([f for f in files if f not in named])
    for path in ordered:
        first = next(iter(mining._lines(path)), None)
        payload = first.get("payload") if isinstance(first, dict) and isinstance(first.get("payload"), dict) else {}
        if not first or first.get("type") != "session_meta" or payload.get("id") != session:
            continue
        if not mining._under(payload.get("cwd"), roots):
            continue
        if os.path.getsize(path) > mining.MAX_FILE_BYTES:
            raise TranscriptUnreadable("transcript too large")
        turns = []
        for obj in mining._lines(path):
            body = obj.get("payload") if isinstance(obj.get("payload"), dict) else {}
            if obj.get("type") != "response_item" or body.get("type") != "message":
                continue
            blocks = body.get("content")
            if not isinstance(blocks, list):
                continue
            text = "\n".join(b.get("text", "") for b in blocks
                             if isinstance(b, dict) and b.get("type") in ("input_text", "output_text"))
            item = _turn(body.get("role"), text)
            if item:
                turns.append(item)
        return turns
    return None


def _opencode_turns(session, roots, home):
    from . import mining  # noqa: PLC0415

    db = mining._opencode_base(home) / "opencode.db"
    if not db.is_file() or paths.is_link(db):
        return None
    try:
        conn = sqlite3.connect("{}?mode=ro".format(Path(os.path.abspath(db)).as_uri()), uri=True, timeout=2)
    except sqlite3.Error as error:
        raise TranscriptUnreadable("database unreadable") from error
    try:
        owner = conn.execute("SELECT directory FROM session WHERE id = ?", (session,)).fetchone()
        if owner is None or not mining._under(owner[0], roots):
            return None
        rows = conn.execute(
            "SELECT m.id, json_extract(m.data, '$.role'), p.data FROM message m "
            "JOIN part p ON p.message_id = m.id WHERE m.session_id = ? "
            "ORDER BY m.time_created, m.id, p.time_created, p.id", (session,)).fetchall()
    except sqlite3.Error as error:
        raise TranscriptUnreadable("database unreadable") from error
    finally:
        conn.close()
    grouped, order = {}, []
    for message, role, data in rows:
        try:
            part = json.loads(data)
        except (TypeError, ValueError):
            continue
        if not isinstance(part, dict) or part.get("type") != "text" or part.get("synthetic"):
            continue
        if message not in grouped:
            grouped[message] = (role, [])
            order.append(message)
        grouped[message][1].append(part.get("text") if isinstance(part.get("text"), str) else "")
    turns = []
    for message in order:
        item = _turn(grouped[message][0], "\n".join(grouped[message][1]))
        if item:
            turns.append(item)
    return turns


#: One reader per provider in ``ALL_PROVIDERS``; ``tests/test_memory_cli.py`` fails on a gap.
TRANSCRIPT_READERS = {"claude": _claude_turns, "codex": _codex_turns, "opencode": _opencode_turns}


def transcript(entry, root, turns=TRANSCRIPT_TURNS, home=None) -> dict:
    """The last ``turns`` turns of the entry's anchored session on this machine; never a path."""
    turns = max(1, min(int(turns), TRANSCRIPT_MAX_TURNS))
    anchor = parse_anchor(entry.raw)
    result = {"id": entry.id, "status": "no-anchor", "provider": None, "session": None,
              "located": False, "turns": [], "total_turns": 0}
    if not anchor:
        return result
    provider, session = anchor
    result.update(provider=provider, session=session, status="not-on-this-machine")
    if not _SAFE_ID.match(session):
        return result
    from . import mining  # noqa: PLC0415

    try:
        found = TRANSCRIPT_READERS[provider](session, mining._roots(root), home)
    except (TranscriptUnreadable, OSError, sqlite3.Error):
        result.update(status="unreadable", located=True)
        return result
    if found is None:
        return result
    kept = []
    for item in found[-turns:]:
        text = tasks.clean_block(item["text"], TURN_CHARS)
        if text:
            kept.append({"role": item["role"], "text": text})
    result.update(status="ok", located=True, turns=kept, total_turns=len(found))
    return result
