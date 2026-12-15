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
import os
import re
import sys
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

from . import jsonio, lock, providers, tasks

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
_ANCHOR = re.compile(r"<!--\s*" + ANCHOR_MARKER + r":\s+provider=(\S+)\s+session=(\S+)\s*-->")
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


def format_anchor(provider: str, session: str) -> str:
    """The one anchor comment; no path, host or user name ever enters it."""
    if provider not in providers.ALL_PROVIDERS:
        raise MemoryWriteError("unknown provider: {!r}".format(provider))
    token = _SAFE_SESSION.sub("-", str(session or "")).strip("-")[:MAX_SESSION]
    if not token:
        raise MemoryWriteError("empty session id")
    return "<!-- {}: provider={} session={} -->".format(ANCHOR_MARKER, provider, token)


def parse_anchor(text: str):
    """``(provider, session)`` of the first anchor in ``text``, or ``None``."""
    found = _ANCHOR.search(text or "")
    if not found or found.group(1) not in providers.ALL_PROVIDERS:
        return None
    return found.group(1), found.group(2)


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
    marker = _CHECKPOINT.search(raw)
    anchor = parse_anchor(raw)
    return Entry(
        raw=raw, parsed=True, date=found.group(1), time=found.group(2) or "",
        title=(found.group(3) or "").strip(),
        kind="checkpoint" if marker else "entry",
        status=marker.group(2) if marker else "complete",
        branch=marker.group(3) if marker else "",
        provider=anchor[0] if anchor else "", session=anchor[1] if anchor else "",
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
    if p.is_symlink() or not p.is_file():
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

    A branch that is unknown or detached returns the newest complete entry of any kind with
    ``branch_known`` false (ADR-0109 section 4).
    """
    complete = [e for e in entries if e.parsed and e.status == "complete"]
    if not branch or branch in ("detached", "unknown"):
        return (max(complete, key=lambda e: e.key, default=None), False)
    token = branch_token(branch)
    same = [e for e in complete if e.kind == "checkpoint" and e.branch == token]
    return (max(same, key=lambda e: e.key, default=None), True)


def _text(value, limit=MAX_FIELD_TEXT) -> str:
    if not isinstance(value, str):
        return ""
    lines = []
    for line in value.splitlines():
        flat = tasks.clean_line(line, limit) or ""
        flat = flat.replace("<!--", "<!-")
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


def new_entry_text(fields, now, provider=None, session=None) -> str:
    title = tasks.clean_line(fields.get("title") or "", 200)
    if not title:
        raise MemoryWriteError("title is required")
    lines = ["## {} | {}".format(_stamp(now), title)]
    if provider and session:
        try:
            lines.append(format_anchor(provider, session))
        except MemoryWriteError:
            pass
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


def add_entry(content: str, fields, now, provider=None, session=None):
    """``(content, entry_id)`` after adding ``fields`` as a new entry, or as an agent contribution."""
    title = tasks.clean_line(fields.get("title") or "", 200)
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
    text = new_entry_text(dict(fields, title=title), now, provider, session)
    return insert_block(content, text), entry_id(text)


def stamp_anchor(content: str, target_id: str, provider: str, session: str) -> str:
    """Add the anchor to the entry ``target_id`` when it has none; otherwise return ``content`` as is."""
    anchor = format_anchor(provider, session)
    blocks = split_blocks(content)
    for index, block in enumerate(blocks):
        entry = parse_block(block)
        if not entry.parsed or entry.id != target_id:
            continue
        if parse_anchor(block):
            return content
        lines = block.split("\n")
        at = 2 if len(lines) > 1 and _CHECKPOINT.search(lines[1]) else 1
        lines.insert(at, anchor)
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
    if p.is_symlink() or not p.is_file():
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


def queue_warning(state, store, message) -> None:
    """Append one Promotion Guard notification to the machine-local queue."""
    state = Path(state)
    if state.is_symlink():
        return
    config = Path(store) / ".dev-team-agents" / "project.json"
    try:
        project_data = jsonio.read_json(config, default={}) if config.is_file() and not config.is_symlink() else {}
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
            with (state / "notifications.jsonl").open("a", encoding="utf-8") as queue:
                queue.write(json.dumps(record, ensure_ascii=False) + "\n")
    except OSError:
        return


def commit(summary, build, *, store, state, base, now=None) -> dict:
    """Read, ``build(content, now)``, rotate and atomically replace the summary under its lock.

    ``build`` returns the new content, or ``None`` to leave the file alone. ``store`` is the
    directory holding ``.dev-team-agents``; ``state`` the machine-local state dir; ``base`` the
    checkout whose ADR and wiki indexes the Promotion Guard reads.
    """
    summary = Path(summary)
    if summary.is_symlink():
        raise MemoryWriteError("refusing a symlinked summary")
    now = now or datetime.now()
    days, entries = retention(store)
    state = Path(state)
    state.mkdir(parents=True, exist_ok=True)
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
