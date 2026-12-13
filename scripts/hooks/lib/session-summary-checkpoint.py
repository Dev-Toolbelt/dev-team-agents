#!/usr/bin/env python3
"""Persist bounded, idempotent hand-offs around interactive compaction."""
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path

LIB = Path(__file__).resolve().parents[2] / "lib"
sys.path.insert(0, str(LIB))
from devteam import jsonio, lock, tasks  # noqa: E402

FIELDS = ("Objective", "Stopped at", "Files involved", "What changed", "Failures and why", "Next step")
PROVIDERS = ("claude", "codex", "opencode")
MARKER = "devteam-session-checkpoint"
MAX_FIELD = 1200
MAX_ENTRY = 8192
MAX_TRANSCRIPT = 2_000_000


def payload():
    try:
        value = json.load(sys.stdin)
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}


def value(data, *names):
    for name in names:
        item = data.get(name)
        if isinstance(item, str) and item:
            return item
    return ""


def project(data):
    return Path(value(data, "cwd") or os.getcwd()).resolve()


def storage_root(cwd):
    """Find the nearest project, mapping a linked worktree to its main checkout."""
    def configured(path, pointers_only=False):
        config = path / ".dev-team-agents"
        pointers = (config / "state-dir").is_file() and (config / "memory-dir").is_file()
        return config.is_dir() and (pointers if pointers_only else (pointers or (config / "project.json").is_file() or (config / "user-data").is_dir()))

    def nearest(path, stop=None, pointers_only=False):
        while path != stop and path.parent != path:
            if configured(path, pointers_only):
                return path
            path = path.parent
        return path if configured(path, pointers_only) else None

    try:
        top = Path(subprocess.check_output(
            ("git", "-C", str(cwd), "rev-parse", "--show-toplevel"), text=True, stderr=subprocess.DEVNULL,
        ).strip())
        common = subprocess.check_output(
            ("git", "-C", str(cwd), "rev-parse", "--path-format=absolute", "--git-common-dir"),
            text=True, stderr=subprocess.DEVNULL,
        ).strip()
        common_dir = Path(common)
        if common_dir.name == ".git":
            # A committed project.json alone is common in a linked worktree; it
            # identifies topology but cannot point at machine-local storage.
            direct = nearest(cwd, top, pointers_only=True)
            if direct:
                return direct
            mapped = common_dir.parent / cwd.relative_to(top)
            return nearest(mapped, common_dir.parent) or mapped
    except (OSError, subprocess.SubprocessError):
        pass
    return nearest(cwd) or cwd


def directory(root, pointer):
    source = root / ".dev-team-agents" / pointer
    if source.is_symlink():
        return None
    if source.is_file():
        try:
            found = source.read_text(encoding="utf-8", errors="replace").strip()
        except OSError:
            return None
        if found:
            result = Path(found)
            return None if result.is_symlink() else result
    return root / ".dev-team-agents" / "user-data"


def provider_signal(data):
    configured = os.environ.get("DEVTEAM_PROVIDER")
    if configured in PROVIDERS:
        return configured
    if value(data, "turn_id"):
        return "codex"
    if value(data, "sessionID", "sessionId"):
        return "opencode"
    return None


def provider(data):
    return provider_signal(data) or "claude"


def branch(root):
    configured = os.environ.get("DEVTEAM_BRANCH")
    if configured:
        return configured
    try:
        name = subprocess.check_output(("git", "-C", str(root), "branch", "--show-current"), text=True, stderr=subprocess.DEVNULL).strip()
        return name or "detached"
    except (OSError, subprocess.SubprocessError):
        return "unknown"


def paths(root, selected_provider, session):
    store = storage_root(root)
    state, memory = directory(store, "state-dir"), directory(store, "memory-dir")
    if state is None or memory is None:
        return None, None, None
    key = hashlib.sha256((selected_provider + "\0" + session).encode()).hexdigest()[:32]
    pending = state / ".compact-checkpoints" / (key + ".json")
    return pending, memory / "session-summary.md", state / ".compact-checkpoints.lock"


def settle_paths(root, data, session):
    """Resolve a compact completion without guessing an ambiguous provider."""
    selected_provider = provider_signal(data)
    if selected_provider:
        return paths(root, selected_provider, session)

    store = storage_root(root)
    state, memory = directory(store, "state-dir"), directory(store, "memory-dir")
    if state is None or memory is None:
        return None, None, None
    guard = state / ".compact-checkpoints.lock"
    matches = []
    for candidate in PROVIDERS:
        key = hashlib.sha256((candidate + "\0" + session).encode()).hexdigest()[:32]
        pending = state / ".compact-checkpoints" / (key + ".json")
        record = read_json(pending, {})
        if record and not record.get("settled") and record.get("provider") == candidate and record.get("session") == session:
            matches.append(pending)
    if len(matches) != 1:
        return None, None, None
    return matches[0], memory / "session-summary.md", guard


def read_json(path, default):
    if path.is_symlink() or not path.is_file():
        return default
    try:
        result = jsonio.read_json(path, default=default)
        return result if isinstance(result, type(default)) else default
    except Exception:
        return default


def extract(content):
    begin_pattern = re.compile(r"<!--\s*" + MARKER + r"\s*-->", re.I)
    end_pattern = re.compile(r"<!--\s*/" + MARKER + r"\s*-->", re.I)
    latest = None
    offset = 0
    while (start := begin_pattern.search(content, offset)) is not None:
        end = end_pattern.search(content, start.end())
        if not end:
            break
        fields = {}
        block = content[start.end():end.start()]
        for field in FIELDS:
            found = re.search(r"(?mi)^\s*" + re.escape(field) + r"\s*:\s*(.+)$", block)
            if not found:
                break
            fields[field] = tasks.clean_line(found.group(1), MAX_FIELD) or "Not recorded"
        if len(fields) == len(FIELDS) and any(
            value.strip().rstrip(".").casefold() != "not recorded" for value in fields.values()
        ):
            latest = fields
        offset = end.end()
    return latest


def transcript_boundary(path):
    if not path:
        return None
    candidate = Path(path)
    try:
        if candidate.is_symlink() or not candidate.is_file():
            return None
        stat = candidate.stat()
        return {"path": str(candidate.resolve()), "offset": stat.st_size, "device": stat.st_dev, "inode": stat.st_ino}
    except OSError:
        return None


def transcript_tail(record, path):
    boundary = record.get("transcript")
    if not isinstance(boundary, dict) or not path:
        return None
    candidate = Path(path)
    try:
        if candidate.is_symlink() or str(candidate.resolve()) != boundary.get("path"):
            return None
        stat = candidate.stat()
        if (stat.st_dev, stat.st_ino) != (boundary.get("device"), boundary.get("inode")) or stat.st_size < boundary.get("offset", 0):
            return None
        start = max(int(boundary["offset"]), stat.st_size - MAX_TRANSCRIPT)
        with candidate.open("rb") as handle:
            handle.seek(start)
            return handle.read(MAX_TRANSCRIPT).decode("utf-8", errors="replace")
    except (OSError, TypeError, ValueError):
        return None


def native_checkpoint(selected_provider, content):
    """Return the newest provider-native compact summary from a new transcript slice."""
    if not content or selected_provider not in ("claude", "codex"):
        return None
    compact_boundary = False
    latest = None
    for line in content.splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if not isinstance(event, dict):
            continue
        if selected_provider == "claude":
            compact_boundary = compact_boundary or any(event.get(key) == "compact_boundary" for key in ("type", "subtype", "event"))
            message = event.get("message")
            if compact_boundary and event.get("isCompactSummary") is True and isinstance(message, dict):
                candidate = message.get("content")
                if isinstance(candidate, str):
                    latest = candidate
        elif event.get("type") == "compacted":
            payload = event.get("payload")
            if isinstance(payload, dict) and isinstance(payload.get("message"), str):
                latest = payload["message"]
    return extract(latest) if latest else None


def marker_hash(value):
    return "h" + hashlib.sha256(str(value).encode("utf-8", errors="replace")).hexdigest()


def branch_marker(value):
    """A reversible, delimiter-safe branch token for a trusted HTML comment."""
    return "b" + str(value).encode("utf-8", errors="replace").hex()


def entry_marker(record, state=None):
    status = state or ("complete" if not record.get("incomplete") else "incomplete")
    return "<!-- {}: id={} {} branch={}".format(
        MARKER, marker_hash(record.get("checkpoint_id", "")), status, branch_marker(record.get("branch", "unknown")),
    )


def entry(record, fields=None):
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    state = "complete" if fields else "incomplete"
    marker = entry_marker(record, state) + " -->"
    lines = [f"## {stamp} | Compaction {'checkpoint' if fields else 'occurrence'}", marker]
    if fields:
        for field in FIELDS:
            lines.extend((f"**{field}**: {fields[field]}", ""))
    else:
        lines.extend(("**Checkpoint status**: Incomplete — structured compact output was not recorded.", ""))
    result = "\n".join(lines).rstrip() + "\n\n---\n\n"
    return result[:MAX_ENTRY]


def retention(root):
    store = storage_root(root)
    resolved = store / ".dev-team-agents" / "resolved" / "preferences.json"
    legacy = store / ".dev-team-agents" / "user-data" / "preferences.json"
    values = read_json(resolved, {})
    if not values:
        values = read_json(legacy, {})
    days = values.get("session_summary_max_days", 30)
    entries = values.get("session_summary_max_entries", 30)
    return (days if isinstance(days, int) and days > 0 else 30,
            entries if isinstance(entries, int) and entries > 0 else 30)


def _queue_warning(root, message):
    state = directory(storage_root(root), "state-dir")
    if state is None or state.is_symlink():
        return
    project_data = read_json(storage_root(root) / ".dev-team-agents" / "project.json", {})
    record = {"id": marker_hash(message), "ts": datetime.now().timestamp(), "project_id": str(project_data.get("project_id", "unknown")),
              "session_id": "", "level": "warning", "code": "session-summary.promotion-guard", "message": message,
              "dedupe_key": marker_hash(message), "expires_at": None}
    try:
        state.mkdir(parents=True, exist_ok=True)
        with lock.Lock(str(state / ".session-summary-notifications.lock"), timeout=2.0, stale_after=30.0):
            with (state / "notifications.jsonl").open("a", encoding="utf-8") as queue:
                queue.write(json.dumps(record, ensure_ascii=False) + "\n")
    except OSError:
        return


def _warn_unpromoted(root, blocks):
    for block in blocks:
        found = re.search(r"(?mi)^\*\*(?:Decisions|What changed)\*\*:\s*(.+)$", block)
        if not found:
            continue
        decision = tasks.clean_line(found.group(1), 240)
        if not decision:
            continue
        parts = []
        for folder in (root / "docs/development/adrs", root / "docs/wiki"):
            if not folder.is_dir():
                continue
            for path in list(folder.rglob("*.md"))[:50]:
                if path.is_file() and not path.is_symlink():
                    try: parts.append(path.read_text(encoding="utf-8", errors="replace")[:8192])
                    except OSError: continue
        durable = "\n".join(parts)
        if decision not in durable:
            _queue_warning(root, "Expiring session decision not found in ADR/wiki: {}".format(decision))


def rotate(content, root):
    blocks = re.split(r"(?m)(?=^## \d{4}-\d{2}-\d{2})", content)
    blocks = [block for block in blocks if block.strip()]
    days, entries = retention(root)
    cutoff = (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%d")
    kept = [block for block in blocks if (match := re.match(r"## (\d{4}-\d{2}-\d{2})", block)) is None or match.group(1) >= cutoff]
    final = kept[:entries]
    _warn_unpromoted(root, [block for block in blocks if block not in final])
    return "".join(final)


def latest():
    data = payload(); root = project(data)
    _, summary, _ = paths(root, "claude", "read")
    if not summary or summary.is_symlink() or not summary.is_file():
        print(json.dumps({"status": "missing"})); return
    current = branch_marker(branch(root))
    content = summary.read_text(encoding="utf-8", errors="replace")
    blocks = [item for item in re.split(r"(?m)(?=^## \d{4}-\d{2}-\d{2})", content) if item.strip()]
    pattern = re.compile(r"<!--\s*" + MARKER + r":\s+id=\S+\s+(complete|incomplete)\s+branch=" + re.escape(current) + r"\s+-->")
    same = [(match.group(1), block) for block in blocks if (match := pattern.search(block))]
    if same and same[0][0] == "incomplete":
        complete = next((block for status, block in same if status == "complete"), None)
        print(json.dumps({"status": "incomplete", "checkpoint": complete or ""})); return
    complete = next((block for status, block in same if status == "complete"), None)
    print(json.dumps({"status": "complete" if complete else "none", "checkpoint": complete or ""}))


def prepare():
    data = payload(); root = project(data); selected_provider = provider(data)
    session = value(data, "session_id", "sessionID", "sessionId")
    if not session:
        return
    pending, _, guard = paths(root, selected_provider, session)
    if not pending or not guard:
        return
    with lock.Lock(str(guard), timeout=2.0, stale_after=30.0):
        existing = read_json(pending, {})
        if existing and not existing.get("settled"):
            return
        cycle = int(existing.get("cycle", 0)) + 1
        record = {"schema": 1, "provider": selected_provider, "session": session, "branch": branch(root),
                  "cycle": cycle, "checkpoint_id": f"{selected_provider}:{session}:{cycle}", "settled": False}
        boundary = transcript_boundary(value(data, "transcript_path"))
        if boundary:
            record["transcript"] = boundary
        jsonio.write_json_atomic(pending, record)


def settle(public=False, data=None):
    data = data if isinstance(data, dict) else payload(); root = project(data)
    session = value(data, "session_id", "sessionID", "sessionId")
    if not session:
        return
    pending, summary, guard = settle_paths(root, data, session)
    if not pending or not summary or not guard:
        return
    with lock.Lock(str(guard), timeout=2.0, stale_after=30.0):
        record = read_json(pending, {})
        if not record or record.get("settled"):
            return
        expected = value(data, "checkpoint_id")
        if expected and record.get("checkpoint_id") != expected:
            return
        # A crash after the atomic summary replace but before pending state was
        # written must be repaired, never downgraded by a later native retry.
        existing_marker = entry_marker(record, "complete") + " -->"
        if summary.exists() and not summary.is_symlink() and summary.is_file():
            try:
                prior = summary.read_text(encoding="utf-8", errors="replace")
            except OSError:
                return
            if existing_marker in prior:
                record["settled"] = True
                record["incomplete"] = False
                jsonio.write_json_atomic(pending, record)
                return
        supplied = value(data, "checkpoint_text")
        if public and supplied:
            fields = extract(supplied)
        elif record.get("provider") == "opencode":
            fields = extract(value(data, "checkpoint_text"))
        else:
            fields = native_checkpoint(record.get("provider"), transcript_tail(record, value(data, "transcript_path")))
        old = ""
        if summary.exists() and not summary.is_symlink() and summary.is_file():
            try: old = summary.read_text(encoding="utf-8", errors="replace")
            except OSError: return
        elif summary.is_symlink():
            return
        marker = entry_marker(record).rsplit(" ", 2)[0]
        if marker not in old:
            jsonio.write_bytes_atomic(summary, rotate(entry(record, fields) + old, root).encode("utf-8"), mode=0o600)
        record["settled"] = True
        record["incomplete"] = fields is None
        jsonio.write_json_atomic(pending, record)


def pending_info():
    """Expose only the prepared cycle boundary needed by the Codex helper."""
    data = payload(); root = project(data)
    session = value(data, "session_id", "sessionID", "sessionId")
    if not session:
        return
    pending, _, _ = paths(root, "codex", session)
    record = read_json(pending, {}) if pending else {}
    boundary = record.get("transcript") if isinstance(record, dict) else None
    if record and not record.get("settled") and isinstance(boundary, dict):
        print(json.dumps({"checkpoint_id": record.get("checkpoint_id"), "transcript": boundary}))


def settle_public_confirm():
    """Confirm durable public settlement without changing native settle semantics."""
    data = payload(); root = project(data)
    session = value(data, "session_id", "sessionID", "sessionId")
    expected = value(data, "checkpoint_id")
    try:
        settle(public=True, data=data)
        pending, summary, _ = paths(root, "codex", session)
        record = read_json(pending, {}) if pending else {}
        marker = entry_marker(record, "complete") + " -->" if record else ""
        durable = bool(summary and summary.is_file() and not summary.is_symlink() and marker and marker in summary.read_text(encoding="utf-8", errors="replace"))
        saved = bool(record.get("settled") and not record.get("incomplete") and durable and record.get("checkpoint_id") == expected)
        print(json.dumps({"saved": saved, "checkpoint_id": record.get("checkpoint_id", ""), "reason": "" if saved else "not-durable"}))
    except Exception:
        print(json.dumps({"saved": False, "checkpoint_id": expected, "reason": "write"}))


if __name__ == "__main__":
    action = {"prepare": prepare, "pending-info": pending_info, "settle": settle, "settle-public": lambda: settle(public=True), "settle-public-confirm": settle_public_confirm, "latest": latest}.get(sys.argv[1] if len(sys.argv) == 2 else "")
    if action is None:
        raise SystemExit(2)
    try:
        action()
    except Exception:
        pass
