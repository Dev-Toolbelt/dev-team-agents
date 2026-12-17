"""The machine-local run history and the kept record of every finished run (ADR-0094).

Two machine-local records, both written only by ``devteam workflow run``:

  workflow-runs/<run_id>.json   the live record as it stood at the run's last ``end`` (beside the live record)
  run-history.jsonl             ``data/machines/<machine-id>/``: one ``start`` and one ``end`` line per run

and read by ``devteam workflow history``, ``--run`` on ``status`` and ``artifact``, and ``workflow
outputs``. The contract is ``docs/specs/app-run-center-contract.md``. The index holds no input path, option
value, answer note or file content.
"""

from __future__ import annotations

import base64
import binascii
import json
import math
import os
import re
import time
from pathlib import Path

from . import jsonio, lock, paths, project
from .errors import DevteamError, EnvError, UsageError

RUNS_DIR = "workflow-runs"
INDEX_FILE = "run-history.jsonl"
INDEX_LOCK = "run-history"
INDEX_VERSION = 1
LOCK_TIMEOUT = 5.0

RUN_ID = re.compile(r"[0-9a-f]{16}")
LABEL_MAX = 80
QUERY_MAX = 80
DEFAULT_LIMIT = 50
MAX_LIMIT = 200
CURSOR_MAX = 200
_CURSOR = re.compile(r"[A-Za-z0-9_-]+")

STATUSES = ("running", "completed", "failed", "cancelled", "interrupted", "needs-input")
END_STATUSES = ("completed", "failed", "needs-input", "interrupted")
STOP_CAUSES = ("cancel", "app-quit")
KINDS = ("project", "tool")

#: What ``workflow list`` reports so a client of an older CLI can tell what is missing (S59).
FEATURES = ("history", "outputs", "run-ref", "label", "origin", "stop-cause", "clarify")


# ── labels ──────────────────────────────────────────────────────────────────


def _unsafe(char):
    """A control, a lone surrogate, or a bidi/format control: nothing a label may hold."""
    code = ord(char)
    return (code < 0x20 or code == 0x7F or 0x80 <= code <= 0x9F or 0xD800 <= code <= 0xDFFF
            or 0x202A <= code <= 0x202E or 0x2066 <= code <= 0x2069 or code in (0x061C, 0x200E, 0x200F, 0x2028, 0x2029))


def _label_problem(label):
    if not 1 <= len(label) <= LABEL_MAX:
        return "a label is 1 to {} characters".format(LABEL_MAX)
    if any(_unsafe(c) for c in label):
        return "a label holds no control, surrogate or bidirectional formatting character"
    return None


def clean_label(text):
    """The trimmed label, or ``UsageError`` (``details.reason: invalid_label``)."""
    label = text.strip() if isinstance(text, str) else ""
    problem = _label_problem(label)
    if problem:
        raise UsageError("not a valid run label: {}".format(problem), hint="--label \"Logo of Acme\"",
                         details={"reason": "invalid_label"})
    return label


def default_label(title, inputs, root):
    """``<title> · <basename of the first input>``, or of the run folder when the run has no input."""
    first = next((values[0] for values in (inputs or {}).values() if values), None)
    tail = os.path.basename(str(first if first else root).rstrip("/\\"))
    tail = "".join(" " if _unsafe(c) else c for c in tail).strip()
    label = "{} · {}".format(title, tail) if tail else str(title)
    label = "".join(" " if _unsafe(c) else c for c in label)
    return label[:LABEL_MAX].strip() or "run"


# ── where things live ───────────────────────────────────────────────────────


def kept_dir_of(root):
    """The ``workflow-runs/`` directory of the folder ``root`` (a bound project or a run folder), or ``None``.

    A run folder is read only through its validated identity, as ``workflow._workspace_record_path`` does.
    """
    from . import bind as bind_module
    from . import workflow

    root = Path(root)
    if workflow.is_workspace(root):
        identity = bind_module.workspace_identity(root)
        if identity is None:
            return None
        return paths.machine_project_dir(identity["project_id"]) / RUNS_DIR
    if project.load(root) is None:
        return None
    return _guarded(Path(project.state_dir(root)) / RUNS_DIR, root)


def _guarded(directory, root):
    """``directory``, refused when it sits under ``root`` (layout 1) but resolves out of it."""
    real_root = os.path.realpath(str(root))
    lexical = os.path.abspath(str(directory))
    if lexical == real_root or lexical.startswith(real_root + os.sep) or lexical.startswith(os.path.abspath(str(root)) + os.sep):
        from .bind import require_inside

        require_inside(directory, root, "run record")
    return directory


def kept_dir_of_record(record):
    """Beside the live record: ``<state>/workflow-runs`` for ``workflow-run.json`` and for ``tool-runs/<tool>.json``."""
    path = record.path()
    if path is None:
        return None
    return _guarded((path.parent.parent if record.tool else path.parent) / RUNS_DIR, record.root)


def index_path(create=False):
    if create:
        return paths.machine_dir() / INDEX_FILE
    machine = paths.known_machine_dir()
    return None if machine is None else machine / INDEX_FILE


# ── writing ─────────────────────────────────────────────────────────────────


def write_kept(record):
    """Write the live record's data as ``workflow-runs/<run_id>.json``; the live record is already saved."""
    data = record.data
    directory = kept_dir_of_record(record)
    if directory is None or not isinstance(data, dict) or not RUN_ID.fullmatch(str(data.get("run_id") or "")):
        return False
    jsonio.ensure_dir(directory)
    with lock.Lock(str(directory) + ".lock", timeout=LOCK_TIMEOUT, stale_after=30.0):
        jsonio.write_json_atomic(directory / "{}.json".format(data["run_id"]), data)
    return True


def append(line):
    """Append one index line: one ``write`` of the whole line, under the ``run-history`` store lock."""
    path = index_path(create=True)
    jsonio.ensure_dir(path.parent)
    payload = (json.dumps(line, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")
    flags = os.O_WRONLY | os.O_APPEND | os.O_CREAT | getattr(os, "O_BINARY", 0)
    with lock.store_lock(INDEX_LOCK, timeout=LOCK_TIMEOUT):
        fd = os.open(str(path), flags, jsonio.STORE_FILE_MODE)
        try:
            payload = _torn_tail(path) + payload
            view = memoryview(payload)
            while view:
                view = view[os.write(fd, view):]
        finally:
            os.close(fd)


def _torn_tail(path):
    """``b"\\n"`` when the index does not end with one (a line a crash cut short), else ``b""``."""
    try:
        with open(str(path), "rb") as handle:
            handle.seek(0, os.SEEK_END)
            if handle.tell() == 0:
                return b""
            handle.seek(-1, os.SEEK_END)
            return b"" if handle.read(1) == b"\n" else b"\n"
    except OSError:
        return b""


#: One mapping from how a run ended to the status it records, for the record and the index alike.
END_STATUS = {"completed": "completed", "failed": "failed", "needs-input": "needs-input",
              "stdin-closed": "interrupted"}


def start_line(data, definition_kind, destination, path, project_id):
    line = {"v": INDEX_VERSION, "e": "start", "run_id": data["run_id"], "workflow": data["workflow"],
            "kind": definition_kind, "destination": destination, "path": path, "project_id": project_id,
            "provider": data.get("provider"), "label": data.get("label"), "origin": data.get("origin") or "cli",
            "at": time.time()}
    clarification = data.get("clarification")
    if isinstance(clarification, dict) and isinstance(clarification.get("items"), list):
        # Only how many questions were asked before the run, never their text or the user's answers (ADR-0120 § 9).
        line["clarified_questions"] = len(clarification["items"])
    return line


def end_line(data, reason, failed_step, waiting_on):
    status = END_STATUS[reason]
    written = data.get("written")
    return {"v": INDEX_VERSION, "e": "end", "run_id": data["run_id"], "at": time.time(), "status": status,
            "failed_step": failed_step, "waiting_on": waiting_on, "stop_cause": data.get("stop_cause"),
            "written_count": len(written) if isinstance(written, list) else 0}


# ── reading the kept record ─────────────────────────────────────────────────


def check_run_id(run_id):
    if not isinstance(run_id, str) or not RUN_ID.fullmatch(run_id):
        raise UsageError("not a run id: {!r}".format(run_id), hint="A run id is 16 lowercase hex digits.",
                         details={"reason": "invalid_run_id"})
    return run_id


def read_kept(root, run_id):
    """The kept record of ``run_id`` in ``root``'s state directory, or ``None``.

    A file that cannot be parsed raises ``DevteamError`` (exit 1, ``details.reason: unreadable_run``); a history
    entry reads that as not resumable."""
    from . import workflow

    check_run_id(run_id)
    directory = kept_dir_of(root)
    if directory is None:
        return None
    target = directory / "{}.json".format(run_id)
    try:
        data = jsonio.read_json(target)
    except EnvError:
        # A damaged kept file is the run's problem, not the environment's: exit 1 like an unknown run.
        raise DevteamError("the kept record of run {} cannot be read".format(run_id),
                           hint="The file is {}; fix or move it by hand.".format(target),
                           details={"reason": "unreadable_run"}) from None
    if (isinstance(data, dict) and data.get("schema") == workflow.SCHEMA and data.get("run_id") == run_id
            and isinstance(data.get("steps"), list)):
        return data
    return None


# ── reading the index ───────────────────────────────────────────────────────


def _number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def read_lines():
    """The valid index lines in file order; a line that is not JSON or lacks ``v``, ``e`` or ``run_id`` is skipped."""
    path = index_path()
    if path is None:
        return
    try:
        handle = open(str(path), "rb")
    except OSError:
        return
    with handle:
        for raw in handle:
            try:
                line = json.loads(raw.decode("utf-8"))
            except (ValueError, UnicodeDecodeError):
                continue
            if (isinstance(line, dict) and "v" in line and line.get("e") in ("start", "end")
                    and isinstance(line.get("run_id"), str) and RUN_ID.fullmatch(line["run_id"])
                    and _number(line.get("at"))):
                yield line


def _fold(lines):
    runs = {}
    for line in lines:
        state = runs.get(line["run_id"])
        if line["e"] == "start":
            if state is None:
                kind = line.get("kind") if line.get("kind") in KINDS else "project"
                state = runs[line["run_id"]] = {
                    "run_id": line["run_id"], "workflow": line.get("workflow"), "kind": kind,
                    "destination": line.get("destination"), "path": line.get("path"),
                    "project_id": line.get("project_id"), "provider": line.get("provider"),
                    "origin": line.get("origin") if line.get("origin") in ("app", "cli") else "cli",
                    "started_at": line["at"]}
            state["label"] = line.get("label")
        elif state is None:
            continue
        state["last"] = line
    return runs


def _entry(state, running):
    last = state["last"]
    entry = {key: state[key] for key in ("run_id", "workflow", "kind", "destination", "path", "project_id",
                                         "provider", "label", "origin", "started_at")}
    entry.update(finished_at=None, failed_step=None, waiting_on=None, stop_cause=None, written_count=0)
    if last["e"] == "start":
        entry["status"] = "running" if running(state["path"]) else "interrupted"
        return entry
    status = last.get("status") if last.get("status") in END_STATUSES else "interrupted"
    stop_cause = last.get("stop_cause") if last.get("stop_cause") in STOP_CAUSES else None
    if status == "interrupted" and stop_cause == "cancel":
        status = "cancelled"
    count = last.get("written_count")
    entry.update(finished_at=last["at"], status=status, failed_step=last.get("failed_step"),
                 waiting_on=last.get("waiting_on") if last.get("waiting_on") in ("approval", "decision") else None,
                 stop_cause=stop_cause, written_count=count if isinstance(count, int) and count >= 0 else 0)
    return entry


# ── the query ───────────────────────────────────────────────────────────────


def _usage(message, reason, hint=None):
    return UsageError(message, hint=hint, details={"reason": reason})


def _epoch(value, name):
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise _usage("{} is not an epoch time: {!r}".format(name, value), "invalid_period") from None
    if not math.isfinite(number):
        raise _usage("{} is not an epoch time: {!r}".format(name, value), "invalid_period")
    return number


def _encode_cursor(entry):
    raw = json.dumps([entry["started_at"], entry["run_id"]], separators=(",", ":"))
    return base64.urlsafe_b64encode(raw.encode("utf-8")).decode("ascii").rstrip("=")


def _decode_cursor(token):
    problem = _usage("not a cursor from a previous page", "invalid_cursor",
                     hint="Pass the next_cursor of the previous page with the same filters.")
    if not isinstance(token, str) or not 0 < len(token) <= CURSOR_MAX or not _CURSOR.fullmatch(token):
        raise problem
    try:
        decoded = json.loads(base64.urlsafe_b64decode(token + "=" * (-len(token) % 4)).decode("utf-8"))
    except (binascii.Error, ValueError, UnicodeDecodeError):
        raise problem from None
    if (not isinstance(decoded, list) or len(decoded) != 2 or not _number(decoded[0])
            or not isinstance(decoded[1], str)):
        raise problem
    return decoded[0], decoded[1]


def _casefold(text):
    return text.casefold()


def history(path=None, workflows=None, kind=None, projects=None, no_project=False, statuses=None, since=None,
            until=None, query=None, limit=None, cursor=None):
    """``{"runs", "next_cursor", "total", "facets"}`` from the index, filtered before paging."""
    from . import workflow

    if kind is not None and kind not in KINDS:
        raise _usage("not a workflow kind: {!r}".format(kind), "invalid_kind", hint="Kinds: project, tool")
    for status in statuses or ():
        if status not in STATUSES:
            raise _usage("not a run status: {!r}".format(status), "invalid_status",
                         hint="Statuses: {}".format(", ".join(STATUSES)))
    if limit is None:
        limit = DEFAULT_LIMIT
    else:
        try:
            limit = int(limit)
        except (TypeError, ValueError):
            limit = 0
        if not 1 <= limit <= MAX_LIMIT:
            raise _usage("--limit is 1 to {}".format(MAX_LIMIT), "invalid_limit")
    since = None if since is None else _epoch(since, "--since")
    until = None if until is None else _epoch(until, "--until")
    if since is not None and until is not None and since > until:
        raise _usage("--since is after --until", "invalid_period")
    needle = None
    if query is not None:
        text = query.strip() if isinstance(query, str) else ""
        if not 1 <= len(text) <= QUERY_MAX:
            raise _usage("--query is 1 to {} characters".format(QUERY_MAX), "invalid_query")
        needle = _casefold(text)
    real_path = None
    if path is not None:
        if not os.path.isdir(str(path)):
            raise _usage("no such folder: {}".format(path), "no_such_path")
        real_path = os.path.realpath(str(path))
    after = _decode_cursor(cursor) if cursor is not None else None

    states = _fold(read_lines())
    facets = {"projects": [], "standalone": False}
    seen = {}
    for state in states.values():
        if state["project_id"] is None:
            facets["standalone"] = True
        elif isinstance(state["project_id"], str):
            seen[state["project_id"]] = state["path"]
    facets["projects"] = [{"project_id": pid, "path": seen[pid]} for pid in sorted(seen, key=lambda p: (str(seen[p]), p))]

    live = {}

    def running(folder):
        if folder not in live:
            try:
                live[folder] = bool(folder and workflow.live_run(folder))
            except (DevteamError, OSError):
                live[folder] = False
        return live[folder]

    wanted_workflows = set(workflows or ())
    wanted_projects = set(projects or ())
    wanted_statuses = set(statuses or ())
    matched = []
    for state in states.values():
        if real_path is not None and state["path"] != real_path:
            continue
        if wanted_workflows and state["workflow"] not in wanted_workflows:
            continue
        if kind is not None and state["kind"] != kind:
            continue
        if (wanted_projects or no_project) and not (
                (state["project_id"] in wanted_projects) or (no_project and state["project_id"] is None)):
            continue
        if since is not None and state["started_at"] < since:
            continue
        if until is not None and state["started_at"] >= until:
            continue
        if needle is not None and not (isinstance(state.get("label"), str) and needle in _casefold(state["label"])):
            continue
        entry = _entry(state, running)
        if wanted_statuses and entry["status"] not in wanted_statuses:
            continue
        matched.append(entry)
    matched.sort(key=lambda e: (e["started_at"], e["run_id"]), reverse=True)
    total = len(matched)
    if after is not None:
        matched = [e for e in matched if (e["started_at"], e["run_id"]) < after]
    page = matched[:limit]
    for entry in page:
        _decorate(entry)
    return {"runs": page, "next_cursor": _encode_cursor(page[-1]) if len(matched) > limit else None,
            "total": total, "facets": facets}


def _decorate(entry):
    """``resumable``, ``folder_exists`` and ``workspace``, read at call time for one page entry."""
    from . import workflow

    folder = entry["path"] if isinstance(entry["path"], str) else ""
    entry["folder_exists"] = bool(folder) and os.path.isdir(folder)
    entry["workspace"] = False
    entry["resumable"] = False
    if not entry["folder_exists"]:
        return
    try:
        entry["workspace"] = bool(workflow.is_workspace(folder))
        data = read_kept(folder, entry["run_id"])
        entry["resumable"] = bool(data) and workflow.resumable(data)
    except (DevteamError, OSError, KeyError, TypeError):
        pass


# ── the Biblioteca of a project ─────────────────────────────────────────────

_TEXT = ("md", "txt", "json", "css", "csv")
_IMAGES = ("png", "jpg", "jpeg", "webp", "svg", "gif")


def output_kind(rel):
    suffix = Path(rel).suffix.lstrip(".").lower()
    if suffix in _IMAGES:
        return "image"
    if suffix in ("html", "htm"):
        return "html"
    if suffix in _TEXT:
        return "text"
    return "pdf" if suffix == "pdf" else "other"


def _item(root, step, key, title, rel):
    from .bind import require_inside

    exists = False
    folder = not Path(rel).suffix
    try:
        full = require_inside(Path(root) / rel, root, "artifact")
        if not os.path.islink(str(full)) and paths.is_inside(full, root) and os.path.exists(str(full)):
            exists = True
            folder = os.path.isdir(str(full))
    except (DevteamError, OSError):
        pass
    return {"step": step, "key": key, "title": title, "path": rel, "type": "folder" if folder else "file",
            "kind": "other" if folder else output_kind(rel), "exists": exists}


def _safe_rel(rel):
    return (isinstance(rel, str) and bool(rel) and not rel.startswith("/") and "\\" not in rel
            and not any(part in ("", ".", "..") for part in rel.split("/")))


def _group(root, data, tool):
    from . import workflow

    try:
        definition = workflow.load_definition(data.get("workflow"))
    except DevteamError:
        return None
    done = {e.get("id") for e in data.get("steps") or [] if isinstance(e, dict) and e.get("status") == "done"}
    listed = []
    for step in definition["steps"]:
        if step["id"] not in done:
            continue
        for artifact in step.get("artifacts") or []:
            if not tool and artifact.get("show") is False:
                continue
            rel = workflow._artifact_path(Path(root), artifact)
            if rel:
                listed.append((step["id"], workflow._artifact_key(artifact), rel))
    if tool:
        written = [r for r in (data.get("written") or []) if _safe_rel(r)]
        by_path = {rel: (step, key) for step, key, rel in listed}
        listed = [(*by_path.get(rel, (None, rel)), rel) for rel in dict.fromkeys(written)]
    items = [_item(root, step, key, Path(rel).name or key, rel) for step, key, rel in listed if _safe_rel(rel)]
    if not items:
        return None
    return {"workflow": definition["name"], "kind": "tool" if tool else "project",
            "title": definition.get("title", definition["name"]), "run_id": data.get("run_id"),
            "finished_at": data.get("finished_at"), "items": items}


def outputs(root):
    """What the live records of a bound project say its runs left, grouped by workflow or tool."""
    from . import workflow

    root = Path(root)
    try:
        bound = project.load(root) is not None and not workflow.is_workspace(root)
    except DevteamError:
        bound = False
    if not bound:
        raise UsageError("{} is not a bound project".format(root), hint="Pass a project folder, not a run folder.",
                         details={"reason": "not_a_project"})
    groups = []
    site = workflow.RunRecord.load(root).data
    if site is not None:
        groups.append(_group(root, site, tool=False))
    tool_dir = Path(project.state_dir(root)) / workflow.TOOL_RUNS_DIR
    try:
        names = sorted(p.stem for p in tool_dir.glob("*.json"))
    except OSError:
        names = []
    for name in names:
        data = workflow.RunRecord.load(root, tool=name).data
        if data is not None:
            groups.append(_group(root, data, tool=True))
    groups = [g for g in groups if g]
    return {"groups": groups, "count": sum(len(g["items"]) for g in groups)}
