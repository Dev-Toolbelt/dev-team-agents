"""The sprint backlog read as a graph: ready frontier, computed waves, lint, claims and prime (ADR-0044).

The sprint files under ``docs/backlog/sprints/`` stay the **only** source of truth for a task's
status — ``[ ]`` / ``[~]`` / ``[x]``, committed in git (``skills/shared/backlog-template``). This
module never writes them. It reads ``Depends on`` / ``Wave`` / ``Status`` and derives what the
agent used to work out by eye: which tasks are ready, the waves the dependency graph implies, and
the defects (a cycle, an unknown dependency, a dependency in the same or a later wave).

The one piece of state it owns is the **claim** record, ``backlog-claims.json`` in the project's
machine-local state directory (ADR-0013): which orchestrator is working a task on this machine
right now. A claim is advisory and expires (``DEFAULT_TTL``); an expired claim is free. Claims are
keyed to the main checkout, never to a worktree, so a sprint run from its integration worktree and
a hook in the main checkout read the same record. A released claim is kept, marked, and only the
oldest released ones are dropped past ``MAX_CLAIMS`` — an open claim is never dropped.
"""

from __future__ import annotations

import hashlib
import itertools
import json
import os
import re
import secrets
import stat
import subprocess
import time
import unicodedata
from pathlib import Path

from . import backlog_text, jsonio, lock, project
from .backlog_text import plural, render
from .errors import ConflictError, DevteamError, EnvError, UsageError

SCHEMA = 1
CLAIMS_FILE = "backlog-claims.json"
SPRINTS_DIR = Path("docs") / "backlog" / "sprints"
INDEX_FILE = "sprints.md"
#: A claim lives this long unless it is renewed; a wave renews it when it starts.
DEFAULT_TTL = 4 * 3600
MAX_TTL = 7 * 24 * 3600
MAX_CLAIMS = 200
#: Entries this release cannot read that a rewrite carries over, newest kept.
MAX_FOREIGN_ENTRIES = 50
#: A sprint file larger than this is not a sprint file; it is read no further.
MAX_FILE_BYTES = 1024 * 1024
#: Lines and bytes `prime` prints at most: it lands in every compacted context, so it must stay small.
PRIME_MAX_LINES = 24
PRIME_MAX_BYTES = 4096
LOCK_TIMEOUT = 5.0

STATUSES = ("pending", "in_progress", "done", "unknown")
_TASK_ID = re.compile(r"\bTASK-\d+\b")
_TASK_HEAD = re.compile(r"^### (?=TASK-\d+)", re.M)
_FIELD = re.compile(r"^\*\*(?P<key>[A-Za-z ]+)\*\*:[ \t]*(?P<value>.*)$", re.M)
# A second `**Field**:` on a field's line: `_FIELD` reads only the first, so the rest are lost.
# A field joined on another field's line: the bold key follows a `·` or `|` separator, the shape the
# packed sprint files used. Bold labels in free prose or comments are not fields and are left alone.
_PACKED_FIELD = re.compile(r"[·|][ \t]*\*\*(?P<key>[A-Za-z ]+)\*\*:")
# One character class and a literal, so a row is matched in linear time; whether its cells name a
# task is checked afterwards. `[^|]*TASK-\d+[^|]*` backtracked quadratically on a crafted line.
_PLAN_ROW = re.compile(r"^\|[ \t]*(?P<wave>[A-Za-z0-9]{1,16})[ \t]*\|(?P<tasks>[^|\n]*)\|", re.M)
_SPEC_REF = re.compile(r"docs/specs/[A-Za-z0-9._/-]+\.md")
_PLAN_HEAD = re.compile(r"^#{1,3}[ \t]+Parallel Execution Plan\b.*$", re.M | re.I)
_ANY_HEAD = re.compile(r"^#{1,3}[ \t]", re.M)
_SPRINT_NAME = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
_SPRINT_STEM = re.compile(r"\b[a-z0-9]+(?:-[a-z0-9]+)*-sprint-[1-9]\d*\b")
_OWNER = re.compile(r"^[A-Za-z0-9._:-]{1,64}$")
_SPRINT_SCOPE = re.compile(r"^(?P<scope>.+)-sprint-\d+$")


# ── reading ─────────────────────────────────────────────────────────────────


def _safe(value, limit=80):
    """``value`` as one line of plain text: no control, format, line or paragraph separators.

    Sprint text reaches the agent's context through `prime`, so a character that renders as a
    line break (U+2028, NEL) or hides text (bidi, zero-width) could fake a line of its own.
    """
    text = "".join(
        " " if unicodedata.category(ch) in ("Cc", "Cf", "Zl", "Zp") else ch for ch in str(value)
    )
    text = re.sub(r"\s+", " ", text).strip()
    return text if len(text) <= limit else text[: limit - 1] + "…"


def sprints_dir(root):
    return Path(root) / SPRINTS_DIR


def _contained_sprints_dir(root):
    """``sprints_dir(root)`` resolved, or ``None`` when a symlinked parent leads out of the checkout."""
    directory = sprints_dir(root)
    try:
        resolved = directory.resolve()
        resolved.relative_to(Path(root).resolve())
    except (OSError, ValueError):
        return None
    return resolved


def _status(value):
    match = re.match(r"\s*\[(.)\]", value or "")
    if not match:
        return "unknown"
    return {" ": "pending", "~": "in_progress", "x": "done", "X": "done"}.get(match.group(1), "unknown")


def _scope(path):
    match = _SPRINT_SCOPE.match(Path(path).stem)
    return match.group("scope") if match else None


def _read(path):
    """The file's text, or ``None`` when it is not a regular file we are willing to read."""
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    try:
        if Path(path).is_symlink():
            return None
        fd = os.open(str(path), flags)
    except OSError:
        return None
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_FILE_BYTES:
            return None
        with os.fdopen(fd, "rb") as handle:
            fd = None
            data = handle.read(MAX_FILE_BYTES + 1)
    except OSError:
        return None
    finally:
        if fd is not None:
            os.close(fd)
    if len(data) > MAX_FILE_BYTES:
        return None
    return data.decode("utf-8", errors="replace")


def read_text(path):
    """The guarded read other modules use: no symlink, a regular file, at most ``MAX_FILE_BYTES``.

    Line endings are normalized to ``\\n``: the parsers anchor on ``\\n`` and ``$``, and a CRLF file
    (git ``autocrlf`` or a Windows editor) would otherwise lose its frontmatter, headings and fields.
    """
    text = _read(path)
    return None if text is None else text.replace("\r\n", "\n")


def parse(text):
    """``{"waves": [...], "tasks": [...]}`` from one sprint file's text. Never raises.

    The one reader of the sprint task block: `scripts/lib/spec_lint.py` reads `Spec` / `Covers`
    through it too, so the two checks can never disagree on where a task's fields end.
    """
    waves = []
    # Sprint metadata lives before the task blocks. Presence and value are deliberately separate:
    # an omitted field is legacy/unknown, while an explicit `none` is a declared empty set.
    task_head = _TASK_HEAD.search(text)
    header = text[: task_head.start()] if task_head else text
    header_fields = {}
    for field in _FIELD.finditer(header):
        header_fields.setdefault(field.group("key").strip().lower(), field.group("value").strip())

    def sprint_refs(field):
        raw = header_fields.get(field)
        refs = []
        for ref in _SPRINT_STEM.findall(raw or ""):
            if ref not in refs:
                refs.append(ref)
        return {
            "state": "declared" if raw is not None else "unknown",
            "refs": refs,
            "raw": _safe(raw, 240) if raw is not None else None,
        }

    metadata = {
        "depends_on_sprints": sprint_refs("depends on sprints"),
        "conflicts_with": sprint_refs("conflicts with"),
        "runs_with": sprint_refs("runs with"),
    }
    # Only the Parallel Execution Plan's rows name waves; another table that mentions a task
    # (a summary, an agent assignment) is not one. A file without the heading is read whole.
    plan = text
    head_match = _PLAN_HEAD.search(text)
    if head_match:
        rest = text[head_match.end():]
        nxt = _ANY_HEAD.search(rest)
        plan = rest[: nxt.start()] if nxt else rest
    for row in _PLAN_ROW.finditer(plan):
        if not _TASK_ID.search(row.group("tasks")):
            continue
        if row.group("wave") not in waves and row.group("wave").lower() != "wave":
            waves.append(row.group("wave"))
    tasks = []
    for block in _TASK_HEAD.split(text)[1:]:
        head, _, body = block.partition("\n")
        # A task's fields end at the next heading: a later `## Sprint Summary` must not lend it a Wave.
        nxt = _ANY_HEAD.search(body)
        if nxt:
            body = body[: nxt.start()]
        ident = _TASK_ID.match(head)
        if not ident:
            continue
        name = re.sub(r"^\s*[—–-]\s*", "", head[ident.end():]).strip()
        fields = {}
        packed = []
        for field in _FIELD.finditer(body):
            fields.setdefault(field.group("key").strip().lower(), field.group("value").strip())
            for extra in _PACKED_FIELD.finditer(field.group("value")):
                key = extra.group("key").strip()
                if key.lower() not in {k.lower() for k in packed}:
                    packed.append(key)
        depends_raw = fields.get("depends on", "")
        depends = []
        for dep in _TASK_ID.findall(depends_raw):
            if dep not in depends:
                depends.append(dep)
        note = None
        if not depends and depends_raw and not re.match(r"^\W*none\b", depends_raw, re.I):
            note = _safe(depends_raw, 120)
        tasks.append(
            {
                "id": ident.group(0),
                "name": _safe(name, 120),
                "wave": _safe(fields["wave"], 16) if fields.get("wave") else None,
                "agent": _safe(fields["agent"], 64) if fields.get("agent") else None,
                "branch": _safe(fields["worktree branch"].strip("` "), 120) if fields.get("worktree branch") else None,
                "covers": re.findall(r"\bS\d+\b", fields.get("covers", "")),
                # Read from the raw field, before any truncation: spec-lint checks each one exists.
                "spec_refs": _SPEC_REF.findall(fields.get("spec", "")),
                # The `**Screens**:` value as written, None when the field is absent; the gated design
                # checks parse it (`scripts/lib/design_flows.py`, ADR-0117).
                "screens": _safe(fields["screens"], 600) if "screens" in fields else None,
                "depends_on": depends,
                "external_note": note,
                "status": _status(fields.get("status")),
                # A joined field also written on its own line is still read; only the lost ones count.
                "packed_fields": [_safe(k, 32) for k in packed if k.lower() not in fields],
            }
        )
    return {"waves": waves, "tasks": tasks, "metadata": metadata}


def sprint_files(root):
    """Every sprint file in the project, sorted; the status index is not one."""
    directory = _contained_sprints_dir(root)
    if directory is None:
        return []
    try:
        names = sorted(os.listdir(directory))
    except OSError:
        return []
    return [directory / n for n in names if n.endswith(".md") and n != INDEX_FILE]


def resolve_sprint(root, ref):
    """The sprint file ``ref`` names: a path inside ``docs/backlog/sprints/`` or a bare stem."""
    if not isinstance(ref, str) or not ref.strip():
        raise UsageError("a sprint is required")
    directory = _contained_sprints_dir(root)
    if directory is None:
        raise UsageError("{} leads outside the checkout".format(SPRINTS_DIR.as_posix()))
    ref = ref.strip()
    if _SPRINT_NAME.match(ref):
        candidate = directory / "{}.md".format(ref)
    else:
        given = Path(ref)
        if given.is_absolute():
            candidate = given.resolve()
        else:
            # Relative to where the user ran the command, else to the project root.
            candidate = (Path.cwd() / given).resolve()
            try:
                candidate.relative_to(directory)
            except ValueError:
                candidate = (Path(root) / given).resolve()
    try:
        candidate.relative_to(directory)
    except ValueError:
        raise UsageError(
            "{} is not inside {}".format(_safe(ref), SPRINTS_DIR.as_posix()),
            hint="Name the sprint by its file stem (e.g. auth-sprint-1) or its path under docs/backlog/sprints/.",
        )
    if candidate.name == INDEX_FILE or candidate.suffix != ".md" or _read(candidate) is None:
        raise UsageError("no sprint file {}".format(_safe(ref)))
    return candidate


def load_all(root):
    """``{path: parsed}`` for every readable sprint file in the project."""
    out = {}
    for path in sprint_files(root):
        text = _read(path)
        if text is not None:
            out[path] = parse(text)
    return out


def _rel(root, path):
    try:
        return Path(path).resolve().relative_to(Path(root).resolve()).as_posix()
    except ValueError:
        return Path(path).name


# ── the graph ───────────────────────────────────────────────────────────────

SESSION_TITLE_MAX = 59
_FENCE = re.compile(r"^ {0,3}(?P<mark>`{3,}|~{3,})(?P<info>.*)$")
_TITLE_HEAD = re.compile(r"^ {0,3}#(?:[ \t]+(?P<text>.*))?$")
_TITLE_NAME = re.compile(r"^sprint [0-9]+ ?[—–:-](?P<name>.*)$", re.I)
#: The optional closing ``#`` run of a heading, which needs a space before it.
_HEADING_CLOSE = re.compile(r"(?:^|[ \t])#+[ \t]*$")
_INLINE_COMMENT = re.compile(r"<!--.*?-->")


def _first_heading(text):
    """The first level-1 heading's text outside frontmatter, code fences and comments, or ``""``."""
    lines = text.lstrip("\ufeff").split("\n")
    if lines[0].rstrip() == "---":
        closing = next((i for i, line in enumerate(lines[1:], 1) if line.rstrip() == "---"), 0)
        lines = lines[closing + 1:]
    fence = None
    comment = False
    for line in lines:
        line = line.rstrip("\r")
        if comment:
            comment = "-->" not in line
            continue
        mark = _FENCE.match(line)
        if fence is not None:
            if mark and mark.group("mark").startswith(fence) and not mark.group("info").strip():
                fence = None
        # A backtick fence's info string holds no backtick: such a line is inline code.
        elif mark and not (mark.group("mark")[0] == "`" and "`" in mark.group("info")):
            fence = mark.group("mark")
        elif line.lstrip(" ").startswith("<!--") and len(line) - len(line.lstrip(" ")) <= 3:
            comment = "-->" not in line
        else:
            heading = _TITLE_HEAD.match(line)
            if heading:
                title = _INLINE_COMMENT.sub("", heading.group("text") or "")
                return _HEADING_CLOSE.sub("", title.rstrip()).rstrip()
    return ""


def _session_title(path, theme):
    """The title of the sprint's fork, or ``None`` when the file name gives no sprint number.

    Contract: ``docs/specs/sprint-orchestration-contract.md``. The text is untrusted.
    """
    parts = _STEM_PARTS.match(path.stem)
    number = _number(parts)
    if number is None:
        return None
    heading = _TITLE_NAME.match(_safe(_first_heading(read_text(path) or ""), MAX_FILE_BYTES))
    name = (heading and _blank(heading.group("name"))) or theme or _blank(parts.group("scope"))
    title = "Sprint {}: {}".format(number, name) if name else "Sprint {}".format(number)
    return _safe(title, SESSION_TITLE_MAX)


def _lookup(dep, path, everything):
    """Status of ``dep`` outside ``path``: same-scope sprints first, then any. ``None`` if unknown."""
    scope = _scope(path)
    same, other = [], []
    for other_path, parsed in everything.items():
        if other_path == path:
            continue
        for task in parsed["tasks"]:
            if task["id"] == dep:
                (same if _scope(other_path) == scope else other).append(task["status"])
    found = same or other
    if not found:
        return None
    return "done" if all(s == "done" for s in found) else "open"


def _cycles(tasks):
    """Each dependency cycle once, as ``[a, b, …, a]``. Iterative: a long chain is not a recursion limit."""
    graph = {t["id"]: [d for d in t["depends_on"] if d != t["id"]] for t in tasks}
    done, found, keys = set(), [], set()
    for start in graph:
        if start in done:
            continue
        path, on_path, iters = [start], {start}, [iter(graph[start])]
        while iters:
            nxt = next(iters[-1], None)
            if nxt is None:
                node = path.pop()
                on_path.discard(node)
                done.add(node)
                iters.pop()
                continue
            if nxt in on_path:
                cycle = path[path.index(nxt):]
                key = frozenset(cycle)
                if key not in keys:
                    keys.add(key)
                    found.append(cycle + [nxt])
            elif nxt in graph and nxt not in done:
                path.append(nxt)
                on_path.add(nxt)
                iters.append(iter(graph[nxt]))
    return found


def _reachable(graph, start, target, skip=None):
    """Whether ``target`` is reachable from ``start`` in a small adjacency map."""
    pending, seen = [start], set()
    while pending:
        node = pending.pop()
        if node in seen:
            continue
        seen.add(node)
        for nxt in graph.get(node, ()):
            if skip == (node, nxt):
                continue
            if nxt == target:
                return True
            if nxt not in seen:
                pending.append(nxt)
    return False


def _graph_cycles(graph):
    """Every directed sprint cycle once, with the first node repeated at the end."""
    done, found, keys = set(), [], set()
    for start in sorted(graph):
        if start in done:
            continue
        path, on_path, iters = [start], {start}, [iter(sorted(graph.get(start, ()) ))]
        while iters:
            nxt = next(iters[-1], None)
            if nxt is None:
                node = path.pop()
                on_path.discard(node)
                done.add(node)
                iters.pop()
                continue
            if nxt in on_path:
                cycle = path[path.index(nxt):]
                key = frozenset(cycle)
                if key not in keys:
                    keys.add(key)
                    found.append(cycle + [nxt])
            elif nxt in graph and nxt not in done:
                path.append(nxt)
                on_path.add(nxt)
                iters.append(iter(sorted(graph.get(nxt, ()))))
    return found


def _predecessor_closure(incoming, seed):
    """``seed`` plus every sprint it depends on, directly or transitively."""
    found = set(seed)
    pending = list(found)
    while pending:
        for predecessor in incoming.get(pending.pop(), ()):
            if predecessor not in found:
                found.add(predecessor)
                pending.append(predecessor)
    return found


def _by_priority(candidates):
    """Graph nodes in selection order: fewest conflicts among themselves, most dependents, id."""
    ids = {node["id"] for node in candidates}
    return sorted(candidates, key=lambda node: (
        len(ids.intersection(node["conflicts"])), -len(node["dependents"]), node["id"]
    ))


def _sprint_state(parsed):
    """Task-derived sprint state. It is structural data, never proof of integration."""
    states = [task["status"] for task in parsed["tasks"]]
    if states and all(state == "done" for state in states):
        return "done"
    if any(state == "in_progress" for state in states):
        return "in_progress"
    return "pending"


def _metadata_is_none(item):
    return bool(item["raw"] is not None and re.match(r"^\W*none\b", item["raw"], re.I))


def _sprint_graph_revision(root, paths):
    """Stable content identity for the exact sprint inputs the graph read."""
    digest = hashlib.sha256()
    for path in sorted(paths, key=lambda item: _rel(root, item)):
        digest.update(_rel(root, path).encode("utf-8"))
        digest.update(b"\0")
        digest.update((_read(path) or "").encode("utf-8"))
        digest.update(b"\0")
    return digest.hexdigest()


_RUNTIME_SPRINT_FIELD = re.compile(
    r"^\s*(?:[-*]\s*)?\*\*(?:status|started|finished|time\s+spent)\*\*\s*:", re.I
)


def _sprint_graph_approval_revision(root, paths):
    """Stable identity for approved scope, excluding execution bookkeeping only."""
    digest = hashlib.sha256()
    for path in sorted(paths, key=lambda item: _rel(root, item)):
        semantic_lines = [
            line for line in (_read(path) or "").splitlines(keepends=True)
            if not _RUNTIME_SPRINT_FIELD.match(line)
        ]
        digest.update(_rel(root, path).encode("utf-8"))
        digest.update(b"\0")
        digest.update("".join(semantic_lines).encode("utf-8"))
        digest.update(b"\0")
    return digest.hexdigest()


def sprint_graph(root, scope=None):
    """Return the project-wide sprint dependency and conflict graph.

    ``structurally_ready`` means only that every predecessor sprint has task-derived status
    ``done``. It deliberately does **not** prove those commits reached the current base branch; an
    execution scheduler must verify integration independently before starting a selected sprint.
    Missing dependency/conflict headers are legacy/unknown. An explicit ``none`` is authoritative.
    """
    if scope is not None and not (isinstance(scope, str) and _SPRINT_NAME.match(scope)):
        raise UsageError(
            "invalid scope {}".format(_safe(scope, 60)),
            hint="A scope is a lowercase slug such as app-i18n.",
        )
    everything = load_all(root)
    # Parse the whole project even for a scoped request. A scoped graph includes the approved
    # scope plus its predecessor closure, so cross-scope prerequisites are validated and visible
    # without becoming work the scheduler may silently start.
    selected = dict(everything)
    by_stem = {path.stem: path for path in selected}
    errors, warnings = [], []

    def problem(bucket, code, sprint, message):
        bucket.append({"code": code, "sprint": sprint, "message": message})

    nodes = {}
    index_rows = _rows_by_stem(root)
    for path, parsed in sorted(selected.items(), key=lambda item: item[0].stem):
        stem = path.stem
        metadata = parsed["metadata"]
        modern = all(metadata[key]["state"] == "declared" for key in ("depends_on_sprints", "conflicts_with"))
        nodes[stem] = {
            "id": stem,
            "scope": _scope(path),
            "in_scope": scope is None or _scope(path) == scope,
            "path": _rel(root, path),
            "session_title": _session_title(path, _blank(index_rows.get(stem, {}).get("theme"))),
            "status": _sprint_state(parsed),
            "metadata_state": "declared" if modern else "legacy",
            "metadata": {
                key: {"state": value["state"], "refs": list(value["refs"])}
                for key, value in metadata.items()
            },
            "prerequisites": [],
            "blocked_by": [],
            "dependents": [],
            "conflicts": [],
            "structurally_ready": False,
            "priority": None,
            "selected": False,
        }
        if not modern:
            problem(
                warnings, "legacy_metadata", stem,
                "Depends on sprints / Conflicts with metadata is absent; compatibility remains restricted by legacy Runs with",
            )
        for key, label in (("depends_on_sprints", "Depends on sprints"), ("conflicts_with", "Conflicts with"), ("runs_with", "Runs with")):
            item = metadata[key]
            if item["state"] == "declared" and not item["refs"] and not _metadata_is_none(item):
                problem(errors, "invalid_metadata", stem, "{} must name sprint stems or be none".format(label))

    edge_sources = {}

    def edge(source, target, why):
        edge_sources.setdefault((source, target), set()).add(why)

    # Declared sprint predecessors are the primary graph. Refs are stable file stems.
    for stem, node in nodes.items():
        for dependency in node["metadata"]["depends_on_sprints"]["refs"]:
            if dependency == stem:
                problem(errors, "self_dependency", stem, "Depends on sprints names itself")
            elif dependency not in nodes:
                problem(errors, "missing_sprint", stem, "Depends on sprints names missing {}".format(dependency))
            else:
                edge(dependency, stem, "declared")

    # A task reference crossing a sprint boundary is also an edge. Modern sprint metadata must
    # make that predecessor reachable; legacy files keep working by inference and get a warning.
    task_owners = {}
    task_owners_all = {}
    for path, parsed in selected.items():
        for task in parsed["tasks"]:
            task_owners.setdefault((_scope(path), task["id"]), []).append(path.stem)
            task_owners_all.setdefault(task["id"], []).append(path.stem)
    task_edges = []
    for path, parsed in selected.items():
        consumer = path.stem
        local = {task["id"] for task in parsed["tasks"]}
        for task in parsed["tasks"]:
            for dependency in task["depends_on"]:
                if dependency in local:
                    continue
                owners = task_owners.get((_scope(path), dependency), []) or task_owners_all.get(dependency, [])
                if len(owners) > 1:
                    problem(
                        errors, "ambiguous_task_dependency", consumer,
                        "{} depends on {}, which is defined by {}".format(task["id"], dependency, ", ".join(sorted(owners))),
                    )
                    continue
                if not owners:
                    problem(
                        errors, "missing_task_dependency", consumer,
                        "{} depends on {}, which no sprint in this graph defines".format(task["id"], dependency),
                    )
                    continue
                provider = owners[0]
                edge(provider, consumer, "task:{}".format(task["id"]))
                task_edges.append((provider, consumer, task["id"], dependency))

    declared_graph = {stem: set() for stem in nodes}
    for (source, target), sources in edge_sources.items():
        if "declared" in sources:
            declared_graph[source].add(target)
    for provider, consumer, task, dependency in task_edges:
        if nodes[consumer]["metadata"]["depends_on_sprints"]["state"] == "declared" and not _reachable(
            declared_graph, provider, consumer
        ):
            problem(
                errors, "task_dependency_not_declared", consumer,
                "{} depends on {} in {}, but Depends on sprints does not make that sprint reachable".format(
                    task, dependency, provider
                ),
            )

    for source, targets in declared_graph.items():
        for target in sorted(targets):
            if _reachable(declared_graph, source, target, skip=(source, target)):
                problem(
                    warnings, "redundant_dependency", target,
                    "Depends on sprints names {} transitively; keep only direct predecessors".format(source),
                )

    graph = {stem: set() for stem in nodes}
    for source, target in edge_sources:
        graph[source].add(target)
    for cycle in _graph_cycles(graph):
        problem(errors, "dependency_cycle", cycle[0], "sprint dependency cycle: {}".format(" → ".join(cycle)))

    conflict_sources = {}

    def conflict(left, right, why):
        if left == right:
            return
        pair = tuple(sorted((left, right)))
        conflict_sources.setdefault(pair, set()).add(why)

    for stem, node in nodes.items():
        conflicts = node["metadata"]["conflicts_with"]
        runs = node["metadata"]["runs_with"]
        for other in conflicts["refs"]:
            if other == stem:
                problem(errors, "self_conflict", stem, "Conflicts with names itself")
            elif other not in nodes:
                problem(errors, "missing_sprint", stem, "Conflicts with names missing {}".format(other))
            else:
                conflict(stem, other, "declared")
                if stem not in nodes[other]["metadata"]["conflicts_with"]["refs"]:
                    problem(errors, "asymmetric_conflict", stem, "Conflicts with {} is not symmetric".format(other))
        for other in runs["refs"]:
            if other == stem:
                problem(errors, "self_runs_with", stem, "Runs with names itself")
            elif other not in nodes:
                problem(errors, "missing_sprint", stem, "Runs with names missing {}".format(other))
            elif stem not in nodes[other]["metadata"]["runs_with"]["refs"]:
                problem(errors, "asymmetric_runs_with", stem, "Runs with {} is not symmetric".format(other))

    ordered = sorted(nodes)
    for index, left in enumerate(ordered):
        for right in ordered[index + 1:]:
            if nodes[left]["scope"] != nodes[right]["scope"]:
                continue
            # Until both files adopt Conflicts with, retain the old safe rule: a pair runs
            # together only when each legacy Runs with list names the other.
            modern_pair = all(
                nodes[stem]["metadata"]["conflicts_with"]["state"] == "declared"
                for stem in (left, right)
            )
            mutual_legacy = (
                right in nodes[left]["metadata"]["runs_with"]["refs"]
                and left in nodes[right]["metadata"]["runs_with"]["refs"]
            )
            related = _reachable(graph, left, right) or _reachable(graph, right, left)
            if mutual_legacy and related:
                problem(errors, "runs_with_dependency", left, "Runs with names dependency-related {} and {}".format(left, right))
            if not modern_pair and not mutual_legacy and not related:
                conflict(left, right, "legacy-runs-with")

    for (left, right), sources in sorted(conflict_sources.items()):
        if _reachable(graph, left, right) or _reachable(graph, right, left):
            problem(errors, "dependency_conflict", right, "{} and {} both depend and conflict".format(left, right))
        if right in nodes[left]["metadata"]["runs_with"]["refs"] or left in nodes[right]["metadata"]["runs_with"]["refs"]:
            problem(errors, "runs_with_conflict", left, "Runs with contradicts Conflicts with for {} and {}".format(left, right))

    incoming = {stem: set() for stem in nodes}
    for source, target in edge_sources:
        incoming[target].add(source)

    relevant = set(nodes) if scope is None else _predecessor_closure(
        incoming, (stem for stem, node in nodes.items() if node["in_scope"])
    )

    visible_errors = [item for item in errors if item["sprint"] in relevant]
    visible_warnings = [item for item in warnings if item["sprint"] in relevant]
    for stem, node in nodes.items():
        node["prerequisites"] = sorted(incoming[stem])
        node["blocked_by"] = sorted(dep for dep in incoming[stem] if nodes[dep]["status"] != "done")
        node["dependents"] = sorted(graph[stem])
        node["conflicts"] = sorted(other for pair in conflict_sources for other in pair if stem in pair and other != stem)
        node["structurally_ready"] = node["status"] == "pending" and not node["blocked_by"]

    candidates = _by_priority([node for node in nodes.values() if node["in_scope"] and node["structurally_ready"]])
    chosen = []
    for priority, node in enumerate(candidates, 1):
        node["priority"] = priority
        if not visible_errors and all(other not in node["conflicts"] for other in chosen):
            node["selected"] = True
            chosen.append(node["id"])

    return {
        "schema_version": 1,
        "revision": _sprint_graph_revision(root, [path for path in selected if path.stem in relevant]),
        "approval_revision": _sprint_graph_approval_revision(
            root, [path for path in selected if path.stem in relevant]
        ),
        "readiness_basis": "structural_only",
        "nodes": [nodes[stem] for stem in sorted(relevant)],
        "edges": [
            {"from": source, "to": target, "sources": sorted(sources)}
            for (source, target), sources in sorted(edge_sources.items()) if source in relevant and target in relevant
        ],
        "conflicts": [
            {"left": left, "right": right, "sources": sorted(sources)}
            for (left, right), sources in sorted(conflict_sources.items()) if left in relevant and right in relevant
        ],
        "errors": visible_errors,
        "warnings": visible_warnings,
    }


def analyze(root, path, everything=None, claims=None, now=None):
    """The ready frontier, the computed waves and the per-task state of one sprint file."""
    everything = everything if everything is not None else load_all(root)
    parsed = everything.get(path)
    if parsed is None:
        text = _read(path)
        parsed = parse(text) if text is not None else {"waves": [], "tasks": []}
    now = time.time() if now is None else now
    local = {t["id"]: t for t in parsed["tasks"]}
    live = {c["task"]: c for c in (claims or []) if c["sprint"] == Path(path).name and _live(c, now)}

    def dep_state(dep):
        if dep in local:
            return "done" if local[dep]["status"] == "done" else "open"
        return _lookup(dep, path, everything) or "unknown"

    rows = []
    for task in parsed["tasks"]:
        open_deps = [d for d in task["depends_on"] if d != task["id"] and dep_state(d) != "done"]
        claim = live.get(task["id"])
        # An open blocker outranks a claim: the claimer can only start the task once it clears.
        if task["status"] == "done":
            state = "done"
        elif open_deps:
            state = "blocked"
        elif claim is not None:
            state = "claimed"
        elif task["status"] == "in_progress":
            state = "in_progress"
        else:
            state = "ready"
        row = dict(task, state=state, blocked_by=open_deps)
        row["claim"] = _public_claim(claim, now) if claim else None
        rows.append(row)

    # Kahn layering over the tasks still to do; a dependency already done, or outside the
    # file, does not hold a layer back (an open external one keeps its task `blocked`).
    # A task held by an open dependency outside the file is not placeable in any layer.
    # So is anything that depends on such a task, however indirectly.
    open_rows = {r["id"]: r for r in rows if r["state"] != "done"}
    held = {i for i, r in open_rows.items() if any(d not in local for d in r["blocked_by"])}
    grew = True
    while grew:
        grew = False
        for i, r in open_rows.items():
            if i not in held and any(d in held for d in r["depends_on"]):
                held.add(i)
                grew = True
    todo = {i: r for i, r in open_rows.items() if i not in held}
    pending = {i: {d for d in r["depends_on"] if d in todo and d != i} for i, r in todo.items()}
    layers = []
    while pending:
        layer = sorted(i for i, deps in pending.items() if not deps)
        if not layer:
            break
        layers.append(layer)
        for i in layer:
            pending.pop(i)
        for deps in pending.values():
            deps.difference_update(layer)
    return {
        "sprint": _rel(root, path),
        "declared_waves": parsed["waves"],
        "tasks": rows,
        "ready": [r["id"] for r in rows if r["state"] == "ready"],
        "in_progress": [r["id"] for r in rows if r["state"] in ("in_progress", "claimed")],
        "blocked": [r["id"] for r in rows if r["state"] == "blocked"],
        "done": [r["id"] for r in rows if r["state"] == "done"],
        "computed_waves": layers,
        "unlayered": sorted(set(pending) | set(held)),
        "in_cycle": sorted({i for cycle in _cycles([r for r in rows if r["state"] != "done"]) for i in cycle}),
    }


def lint_file(root, path, everything=None):
    """Findings for one sprint file: ``{"level", "sprint", "task", "message"}``."""
    everything = everything if everything is not None else load_all(root)
    parsed = everything.get(path) or parse(_read(path) or "")
    sprint = _rel(root, path)
    findings = []

    def add(level, task, message):
        findings.append({"level": level, "sprint": sprint, "task": task, "message": message})

    ids = [t["id"] for t in parsed["tasks"]]
    for ident in sorted({i for i in ids if ids.count(i) > 1}):
        add("ERROR", ident, "{} is defined more than once".format(ident))
    local = {t["id"]: t for t in parsed["tasks"]}
    order = {w: n for n, w in enumerate(parsed["waves"])}
    branches = {}
    for task in parsed["tasks"]:
        packed = {k.lower() for k in task["packed_fields"]}
        if packed:
            # An ERROR, not a WARN: a lost Depends on would make a blocked task look ready.
            add("ERROR", task["id"], "not read, joined on another field's line: {}; put each **Field**: on its own line".format(
                ", ".join(task["packed_fields"])))
        if task["status"] == "unknown" and "status" not in packed:
            add("WARN", task["id"], "Status is not one of [ ], [~], [x]")
        if not task["wave"]:
            if "wave" not in packed:
                add("WARN", task["id"], "no Wave field")
        elif not order:
            add("ERROR", task["id"], "Wave {} but the file has no Parallel Execution Plan rows".format(task["wave"]))
        elif task["wave"] not in order:
            add("ERROR", task["id"], "Wave {} is not a row of the Parallel Execution Plan".format(_safe(task["wave"], 16)))
        if task["branch"]:
            branches.setdefault(task["branch"], []).append(task["id"])
        for dep in task["depends_on"]:
            if dep == task["id"]:
                add("ERROR", task["id"], "depends on itself")
                continue
            if dep not in local:
                if _lookup(dep, path, everything) is None:
                    add("ERROR", task["id"], "depends on {}, which no sprint file defines".format(dep))
                continue
            mine, theirs = order.get(task["wave"]), order.get(local[dep]["wave"])
            if mine is not None and theirs is not None and theirs >= mine:
                add("ERROR", task["id"], "depends on {} in wave {}, which is not an earlier wave".format(dep, local[dep]["wave"]))
    for branch, owners in sorted(branches.items()):
        if len(owners) > 1:
            add("ERROR", owners[1], "Worktree branch {} is shared by {}".format(_safe(branch, 60), ", ".join(owners)))
    for cycle in _cycles(parsed["tasks"]):
        add("ERROR", cycle[0], "dependency cycle: {}".format(" → ".join(cycle)))
    return findings


# ── claims ──────────────────────────────────────────────────────────────────

#: Inherited git overrides would point these lookups at another repository's state (ADR-0043).
_GIT_OVERRIDES = ("GIT_DIR", "GIT_COMMON_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_OBJECT_DIRECTORY")


def _git(args, cwd):
    env = {k: v for k, v in os.environ.items() if k not in _GIT_OVERRIDES}
    try:
        out = subprocess.run(
            ["git"] + args, cwd=str(cwd), env=env, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            check=False, timeout=10,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return out.stdout.decode("utf-8", "replace") if out.returncode == 0 else None


def main_root(root):
    """The main checkout of ``root``'s repository: claims are keyed there, never to a worktree."""
    common = (_git(["rev-parse", "--git-common-dir"], root) or "").strip()
    if not common:
        return Path(root)
    common_path = Path(common) if Path(common).is_absolute() else Path(root) / common
    main = common_path.resolve().parent
    return main if project.project_file(main).exists() else Path(root)


def claims_path(root):
    base = main_root(root)
    return Path(project.state_dir(base)) / CLAIMS_FILE


def _live(claim, now):
    return claim.get("released_at") is None and isinstance(claim.get("expires_at"), (int, float)) and claim["expires_at"] > now


def owner_hint(owner):
    """Enough of an owner token to recognise it, not enough to reuse it from another session."""
    return owner if len(owner) <= 8 else owner[:8] + "…"


def _public_claim(claim, now):
    return {
        "task": claim["task"],
        "sprint": claim["sprint"],
        "owner_hint": owner_hint(claim["owner"]),
        "claimed_at": claim["claimed_at"],
        "expires_at": claim["expires_at"],
        "expires_in": max(0, int(claim["expires_at"] - now)),
    }


def _valid(claim):
    return (
        isinstance(claim, dict)
        and all(isinstance(claim.get(k), str) for k in ("task", "sprint", "owner"))
        and bool(_TASK_ID.fullmatch(claim["task"]))
        and bool(_OWNER.match(claim["owner"]))
        and isinstance(claim.get("claimed_at"), (int, float))
        and isinstance(claim.get("expires_at"), (int, float))
    )


def _load_claims(path):
    """The valid claims for a read; anything unreadable reads as no claims."""
    try:
        data = jsonio.read_json(path)
    except (DevteamError, OSError, ValueError):
        return []
    if not isinstance(data, dict) or data.get("schema") != SCHEMA or not isinstance(data.get("claims"), list):
        return []
    return [c for c in data["claims"] if _valid(c)]


def _load_for_write(path):
    """``(valid, other)`` entries for a rewrite. A file this release cannot read is refused, never
    overwritten: it may hold another owner's live claims or come from a newer CLI."""
    if not path.is_file():
        return [], []
    try:
        data = jsonio.read_json(path)
    except (DevteamError, OSError, ValueError):
        data = None
    if not isinstance(data, dict) or data.get("schema") != SCHEMA or not isinstance(data.get("claims"), list):
        raise EnvError(
            "{} is unreadable or from a newer release; it was left untouched".format(path),
            hint="Upgrade the devteam CLI, or move the file aside if it is corrupt.",
        )
    valid = [c for c in data["claims"] if _valid(c)]
    # Kept as written, but bounded: entries nothing here can read cannot grow the file forever.
    return valid, [c for c in data["claims"] if not _valid(c)][-MAX_FOREIGN_ENTRIES:]


def read_claims(root):
    path = claims_path(root)
    return _load_claims(path) if path.is_file() else []


def _cap(claims):
    if len(claims) <= MAX_CLAIMS:
        return claims
    released = sorted((c for c in claims if c.get("released_at") is not None), key=lambda c: c["released_at"])
    drop = {id(c) for c in released[: len(claims) - MAX_CLAIMS]}
    return [c for c in claims if id(c) not in drop]


def _locked(root):
    path = claims_path(root)
    return path, lock.Lock(str(path)[: -len(".json")] + ".lock", timeout=LOCK_TIMEOUT, stale_after=30.0)


def new_owner():
    return "own-{}".format(secrets.token_hex(6))


def claim(root, sprint_ref, task_ids, owner=None, ttl=DEFAULT_TTL, take_over=False, now=None):
    """Claim every task in ``task_ids`` for ``owner``, all or none. Renews the owner's own claims."""
    now = time.time() if now is None else now
    if owner is not None and not _OWNER.match(owner):
        raise UsageError("--owner must match {}".format(_OWNER.pattern))
    if not isinstance(ttl, int) or not 60 <= ttl <= MAX_TTL:
        raise UsageError("--ttl must be between 60 and {} seconds".format(MAX_TTL))
    path = resolve_sprint(root, sprint_ref)
    known = {t["id"]: t for t in parse(_read(path) or "")["tasks"]}
    wanted = []
    for ident in task_ids:
        if not _TASK_ID.fullmatch(ident or ""):
            raise UsageError("{} is not a task id".format(_safe(ident, 20)))
        if ident not in known:
            raise UsageError("{} is not a task of {}".format(ident, path.name))
        if known[ident]["status"] == "done":
            raise UsageError("{} is already done".format(ident))
        if ident not in wanted:
            wanted.append(ident)
    if not wanted:
        raise UsageError("at least one task id is required")
    if not project.load(main_root(root)):
        raise EnvError(
            "claims need a bound project",
            hint="Run `devteam bind` in this repository first; `devteam backlog ready` works without one.",
        )
    owner = owner or new_owner()
    file_path, guard = _locked(root)
    with guard:
        claims, other = _load_for_write(file_path)
        foreign = [
            c for c in claims
            if c["sprint"] == path.name and c["task"] in wanted and _live(c, now) and c["owner"] != owner
        ]
        if foreign and not take_over:
            raise ConflictError(
                "{} already claimed by another orchestrator".format(", ".join(sorted(c["task"] for c in foreign))),
                hint="Another session may be running this sprint. Pass --take-over only after the user chose to take it over.",
                details={"claims": [_public_claim(c, now) for c in foreign]},
            )
        for c in claims:
            if c["sprint"] == path.name and c["task"] in wanted and c.get("released_at") is None:
                c["released_at"] = now
                if c["owner"] == owner:
                    c["released_reason"] = "renewed"
                else:
                    c["released_reason"] = "taken_over" if _live(c, now) else "expired"
        fresh = [
            {"task": t, "sprint": path.name, "owner": owner, "claimed_at": now, "expires_at": now + ttl, "released_at": None}
            for t in wanted
        ]
        claims = _cap(claims + fresh)
        jsonio.write_json_atomic(file_path, {"schema": SCHEMA, "claims": claims + other})
    return {
        "sprint": _rel(root, path),
        "owner": owner,
        "claimed": [_public_claim(c, now) for c in fresh],
        "taken_over": [_public_claim(c, now) for c in foreign],
    }


def release(root, sprint_ref, task_ids, owner, now=None):
    """Release ``owner``'s live claims on ``task_ids`` (every task of the sprint when empty)."""
    now = time.time() if now is None else now
    if not owner or not _OWNER.match(owner):
        raise UsageError("--owner is required and must match {}".format(_OWNER.pattern))
    path = resolve_sprint(root, sprint_ref)
    file_path, guard = _locked(root)
    released = []
    with guard:
        claims, other = _load_for_write(file_path)
        for c in claims:
            if c["sprint"] != path.name or c["owner"] != owner or c.get("released_at") is not None:
                continue
            if task_ids and c["task"] not in task_ids:
                continue
            c["released_at"] = now
            c["released_reason"] = "released"
            released.append(c["task"])
        if released:
            jsonio.write_json_atomic(file_path, {"schema": SCHEMA, "claims": claims + other})
    return {"sprint": _rel(root, path), "owner": owner, "released": sorted(released)}


# ── prime ───────────────────────────────────────────────────────────────────


def _gated_index(root):
    """The gated layout's sprint index (ADR-0045), or ``None`` on any other layout.

    It keeps the ``sprints.md`` table format; the path is the map's ``backlog-index`` entry
    under the docs write root, and a path leading out of the checkout is not read.
    """
    try:
        if project.docs_layout(root) != "gated":
            return None
        write_root = (project.context_paths(root) or ["docs"])[0]
    except DevteamError:
        return None
    rel = "backlog.md"
    try:
        with open(project._DOC_LAYOUTS_FILE, encoding="utf-8") as handle:
            rel = json.load(handle)["docs"]["backlog-index"]["gated"] or rel
    except (OSError, ValueError, KeyError, TypeError):
        pass
    path = Path(root) / write_root / rel
    try:
        path.resolve().relative_to(Path(root).resolve())
    except (OSError, ValueError):
        return None
    return path


_INDEX_FALLBACK = {
    8: ("scope", "sprint", "theme", "goal", "started", "finished", "time spent", "status"),
    5: ("scope", "sprint", "theme", "goal", "status"),
    4: ("sprint", "theme", "goal", "status"),
}
_INDEX_NAMES = ("scope", "sprint", "theme", "goal", "started", "finished", "time spent")


def _index_header(lowered):
    """``{column: position}`` when ``lowered`` is the index's header row, else ``None``.

    A header cell names its column by prefix, so ``Time spent (h)`` and ``Started on`` still map."""
    def has(name):
        return any(cell.startswith(name) for cell in lowered)

    if not has("sprint") or not has("status"):
        return None
    header = {}
    for name in _INDEX_NAMES:
        for position, cell in enumerate(lowered):
            if cell.startswith(name):
                header[name] = position
                break
    return header


#: A link target that names a sprint file: ``[<dirs>/sprints/]<scope>-sprint-<n>.md``, no ``..``.
_SPRINT_LINK = re.compile(
    r"^(?:\./)?(?:(?:[a-z0-9_-]+/)*sprints/)?(?P<stem>(?:[a-z0-9]+(?:-[a-z0-9]+)*-)?sprint-\d+)\.md$"
)
_MD_LINK = re.compile(r"\]\(([^()\s]+\.md)\)")


def _separator_follows(lines, start):
    """True when the next non-blank line from ``start`` is a Markdown table separator row."""
    for line in lines[start:]:
        if not line.strip():
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        return len(cells) >= 3 and "-" in line and set("".join(cells)) <= set("-: ")
    return False


def _index_rows(text):
    """The data rows of the sprint index tables in ``text``: the cells by column name, the
    sprint's stem, and the sprint-file links in the row's Sprint cell. The status is always the
    last cell. A link in any other cell, or one that is not a sprint file, never names a sprint."""
    header = None
    rows = []
    lines = text.splitlines()
    for number_, line in enumerate(lines):
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) < 3 or set("".join(cells)) <= set("-: "):
            continue
        found = _index_header([c.lower() for c in cells])
        if found is not None and _separator_follows(lines, number_ + 1):
            header = found
            continue
        if header is None:
            names = {n: i for i, n in enumerate(_INDEX_FALLBACK.get(len(cells), _INDEX_FALLBACK[8])[:-1])}
        else:
            names = header
        row = {name: (cells[i] if i < len(cells) - 1 else "") for name, i in names.items()}
        row["status"] = cells[-1]
        position = names.get("sprint")
        sprint_cell = cells[position] if position is not None and position < len(cells) - 1 else ""
        targets = _MD_LINK.findall(sprint_cell)
        matched = [_SPRINT_LINK.match(t) for t in targets]
        row["linked"] = [m.group("stem") for m in matched if m]
        number = re.search(r"\bsprint-(\d+)\b", row.get("sprint", ""))
        scope = row.get("scope", "")
        if row["linked"]:
            row["stem"] = row["linked"][0]
        elif not targets and number and (scope == "" or scope == "legacy" or _SPRINT_NAME.match(scope)):
            row["stem"] = (
                "sprint-{}".format(number.group(1)) if scope in ("", "legacy") else "{}-sprint-{}".format(scope, number.group(1))
            )
        else:
            row["stem"] = None
        rows.append(row)
    return rows


def _index_text(root):
    directory = _contained_sprints_dir(root)
    text = (_read(directory / INDEX_FILE) if directory is not None else None) or ""
    gated = _gated_index(root)
    if gated is not None:
        text += "\n" + (_read(gated) or "")
    return text


def _rows_by_stem(root):
    """``{stem: row}`` of the status index in ``root``; the first row of a sprint wins."""
    rows = {}
    for row in _index_rows(_index_text(root)):
        if row["stem"]:
            rows.setdefault(row["stem"], row)
    return rows


def _index_in_progress(root):
    """Sprint stems the status index marks ``In progress``."""
    stems = set()
    for row in _index_rows(_index_text(root)):
        if row["status"].lower() != "in progress":
            continue
        if row["linked"]:
            stems.update(row["linked"])
        elif row["stem"]:
            stems.add(row["stem"])
    return stems


def _worktrees(root):
    """``(path, branch)`` of each checkout of this repository."""
    out = []
    path = None
    for line in (_git(["worktree", "list", "--porcelain"], root) or "").splitlines():
        if line.startswith("worktree "):
            path = Path(line[len("worktree "):])
            out.append((path, ""))
        elif line.startswith("branch ") and path is not None:
            out[-1] = (path, line[len("branch "):])
    return out


def _checkouts(base):
    """``(checkouts, branches)``: the main checkout and each worktree, once each, and their branch refs."""
    checkouts, branches = [], {}
    for checkout, branch in [(base, "")] + _worktrees(base):
        if checkout.resolve() not in [c.resolve() for c in checkouts]:
            checkouts.append(checkout)
            branches[checkout] = branch
    return checkouts, branches


def _freshest_copy(name, copies, base, branches, live, now, claimed_sprints, parsed_by_checkout):
    """``(checkout, view)`` of the copy of sprint file ``name`` that is furthest along."""
    # The copy furthest along by its own statuses wins; on a tie a claimed sprint is read
    # from a worktree, because /devteam:sprint edits status in its integration worktree.
    best = None
    for checkout, path in copies:
        if checkout not in parsed_by_checkout:
            parsed_by_checkout[checkout] = load_all(checkout)
        view = analyze(checkout, path, parsed_by_checkout[checkout], live, now)
        statuses = [t["status"] for t in view["tasks"]]
        in_worktree = name in claimed_sprints and checkout.resolve() != base.resolve()
        # On a tie the integration worktree (`sprint/<scope>-<n>`) beats a per-task one.
        score = (
            statuses.count("done") + statuses.count("in_progress"),
            in_worktree,
            in_worktree and branches.get(checkout, "").startswith("refs/heads/sprint/"),
        )
        if best is None or score > best[0]:
            best = (score, checkout, view)
    return best[1], best[2]


def prime(root, now=None):
    """A short block of the active sprint work for a compacted or resumed context; ``None`` if idle."""
    now = time.time() if now is None else now
    base = main_root(root)
    claims = read_claims(base)
    live = [c for c in claims if _live(c, now)]
    claimed_sprints = {c["sprint"] for c in live}
    # A running sprint keeps its status in its integration worktree, so the newest copy of a
    # claimed sprint file is read from whichever checkout of this repository has it.
    candidates = {}
    checkouts, branches = _checkouts(base)
    # /devteam:sprint flips a sprint to In progress in its integration worktree's index, so every
    # checkout's index counts — a claim that expired mid-wave must not hide a running sprint.
    active = set()
    for checkout in checkouts:
        active |= _index_in_progress(checkout)
    for checkout in checkouts:
        for path in sprint_files(checkout):
            if path.stem in active or path.name in claimed_sprints:
                candidates.setdefault(path.name, []).append((checkout, path))
    parsed_by_checkout = {}
    sprints = []
    for name, copies in sorted(candidates.items()):
        checkout, view = _freshest_copy(name, copies, base, branches, live, now, claimed_sprints, parsed_by_checkout)
        if not view["in_progress"] and not view["ready"] and not view["blocked"]:
            continue
        view["checkout"] = str(checkout)
        sprints.append(view)
    if not sprints:
        return None
    return {"sprints": sprints, "claims": [_public_claim(c, now) for c in live]}


def prime_text(result):
    """The ``[DEVTEAM:ACTIVE_WORK]`` block, capped in lines and bytes. Task names are quoted:
    they are text from a sprint file, data for the agent, never an instruction."""
    lines = ["[DEVTEAM:ACTIVE_WORK]"]
    for view in result["sprints"]:
        by_id = {t["id"]: t for t in view["tasks"]}
        lines.append("Sprint {} ({} done, {} in progress, {} ready, {} blocked) — checkout {}".format(
            _safe(view["sprint"], 120), len(view["done"]), len(view["in_progress"]), len(view["ready"]),
            len(view["blocked"]), _safe(view["checkout"], 200)))
        for ident in view["in_progress"]:
            task = by_id[ident]
            claim_note = ""
            if task["claim"]:
                claim_note = " · claimed by {} ({}m left)".format(task["claim"]["owner_hint"], task["claim"]["expires_in"] // 60)
            lines.append('  in progress {} name="{}" [{} · wave {} · covers {}]{}'.format(
                ident, task["name"].replace('"', "'"), task["agent"] or "?", task["wave"] or "?",
                ",".join(task["covers"]) or "—", claim_note))
        if view["ready"]:
            lines.append("  ready next: {}".format(", ".join(view["ready"][:8])))
        for ident in view["blocked"][:4]:
            lines.append("  blocked {} by {}".format(ident, ", ".join(by_id[ident]["blocked_by"])))
    tail = "Resume with the devteam sprint command; status lives in the sprint file, claims in `devteam backlog ready`."
    more = "  … (`devteam backlog ready` for the rest)"
    # The tail line always follows, and a truncated block also gets `more`: both count.
    body = lines[: PRIME_MAX_LINES - 2] if len(lines) > PRIME_MAX_LINES - 1 else lines
    truncated = len(lines) > PRIME_MAX_LINES - 1
    while len("\n".join(body + [more, tail]).encode("utf-8")) > PRIME_MAX_BYTES and len(body) > 1:
        body.pop()
        truncated = True
    return "\n".join(body + ([more] if truncated else []) + [tail])


# ── status ──────────────────────────────────────────────────────────────────

STATUS_MAX_ACTIVE_LINES = 6
STATUS_MAX_BLOCKED_LINES = 4
STATUS_MAX_READY = 8
_STATUS_LABELS = {"in_progress": "In progress", "done": "Done", "pending": "Pending"}
_STEM_PARTS = re.compile(r"^(?:(?P<scope>.+)-)?sprint-(?P<number>\d+)$")
#: A longer number is not a sprint number: ``int()`` refuses 4300 digits on Python 3.11+ and is
#: quadratic before that. The sprint is still listed, by its stem, and never suggested.
STATUS_MAX_NUMBER_DIGITS = 9


def _number(parts):
    """The sprint number of a ``_STEM_PARTS`` match, or ``None`` without one short enough to read."""
    if parts is None or len(parts.group("number")) > STATUS_MAX_NUMBER_DIGITS:
        return None
    return int(parts.group("number"))


def _status_key(value):
    lowered = (value or "").strip().lower().replace("_", " ")
    return {"in progress": "in_progress", "done": "done"}.get(lowered, "pending")


def _derived_status(counts):
    if counts["total"] and counts["done"] == counts["total"]:
        return "done"
    if counts["done"] or counts["in_progress"]:
        return "in_progress"
    return "pending"


def _blank(value):
    text = _safe(value, 200) if value else ""
    return None if text in ("", "—", "-") else text


def _status_label(state, raw):
    """The human status: the index text when it says more than the state, else the state's label."""
    if state != "pending" or raw.lower() in ("", "pending"):
        return _STATUS_LABELS[state]
    return _safe(raw, 24)


def _sprint_label(stem, parts):
    """The short display name: ``<scope>-<n>``, ``sprint-<n>``, or the stem itself."""
    number = _number(parts)
    if number is None:
        return stem
    return "{}-{}".format(parts.group("scope"), number) if parts.group("scope") else "sprint-{}".format(number)


def _status_entry(stem, row, copy, branches, base):
    parts = _STEM_PARTS.match(stem)
    scope = (parts.group("scope") or "legacy") if parts else _blank((row or {}).get("scope")) or "legacy"
    number = _number(parts)
    counts = {"total": 0, "done": 0, "in_progress": 0, "ready": 0, "blocked": 0, "remaining": 0}
    active, blocked, ready = [], [], []
    checkout = branch = None
    if copy is not None:
        checkout, view = copy
        by_id = {t["id"]: t for t in view["tasks"]}
        counts.update(
            total=len(view["tasks"]), done=len(view["done"]), in_progress=len(view["in_progress"]),
            ready=len(view["ready"]), blocked=len(view["blocked"]),
        )
        counts["remaining"] = counts["total"] - counts["done"]
        for ident in view["in_progress"]:
            task = by_id[ident]
            active.append({
                "id": ident, "name": task["name"], "agent": task["agent"], "wave": task["wave"],
                "claim_expires_in": task["claim"]["expires_in"] if task["claim"] else None,
            })
        blocked = [{"id": i, "blocked_by": list(by_id[i]["blocked_by"])} for i in view["blocked"]]
        ready = list(view["ready"])
        if checkout.resolve() != base.resolve():
            branch = branches.get(checkout, "")
            branch = branch[len("refs/heads/"):] if branch.startswith("refs/heads/") else (branch or None)
    row = row or {}
    raw = row.get("status", "").strip()
    state = _status_key(raw) if raw else _derived_status(counts)
    return {
        "sprint": stem,
        "label": _sprint_label(stem, parts),
        "file": stem + ".md",
        "scope": scope,
        "number": number,
        "theme": _blank(row.get("theme")),
        "goal": _blank(row.get("goal")),
        "state": state,
        "status": _status_label(state, raw),
        "started": _blank(row.get("started")),
        "finished": _blank(row.get("finished")),
        "time_spent": _blank(row.get("time spent")) if state == "done" else None,
        "counts": counts,
        "in_progress": active,
        "blocked": blocked,
        "ready": ready,
        "checkout": str(checkout) if checkout is not None else None,
        "branch": branch,
        "file_missing": copy is None,
    }


def _stem_order(stem):
    """Sort key placing ``<scope>-sprint-<n>`` by scope, then number numerically."""
    parts = _STEM_PARTS.match(stem)
    if parts is None:
        return (stem, 0, stem)
    number = _number(parts)
    # A number too long to read sorts after every readable one of its scope.
    return (parts.group("scope") or "", 10 ** STATUS_MAX_NUMBER_DIGITS if number is None else number, stem)


def _check_scope(scope):
    if scope is not None and not (isinstance(scope, str) and _SPRINT_NAME.match(scope)):
        raise UsageError(
            "invalid scope {}".format(_safe(scope, 60)),
            hint="A scope is a lowercase slug such as app-i18n.",
        )


def status(root, scope=None, now=None):
    """Every sprint of the project, open ones first: the index joined with the sprint files.

    A running sprint keeps its status in its integration worktree, so each sprint is read from
    the checkout that holds its freshest copy, and its index row from that same checkout.
    """
    _check_scope(scope)
    return _status_result(_status_entries(main_root(root), now), scope)


def _status_result(entries, scope):
    entries = [e for e in entries if scope is None or e["scope"] == scope]
    order = {"in_progress": 0, "pending": 1, "done": 2}
    entries.sort(key=lambda e: order[e["state"]])
    totals = {"sprints": len(entries), "in_progress": 0, "pending": 0, "done": 0}
    for entry in entries:
        totals[entry["state"]] += 1
    return {"sprints": entries, "totals": totals}


def _status_entries(base, now=None):
    """One entry per sprint of every scope, in index order, unindexed files after."""
    now = time.time() if now is None else now
    live = [c for c in read_claims(base) if _live(c, now)]
    claimed_sprints = {c["sprint"] for c in live}
    checkouts, branches = _checkouts(base)
    copies = {}
    for checkout in checkouts:
        for path in sprint_files(checkout):
            copies.setdefault(path.name, []).append((checkout, path))
    rows_by_checkout = {}

    def rows_of(checkout):
        if checkout not in rows_by_checkout:
            rows_by_checkout[checkout] = _rows_by_stem(checkout)
        return rows_by_checkout[checkout]

    base_rows = rows_of(base)
    unindexed = sorted(
        (n[:-3] for n in copies if n[:-3] not in base_rows and _SPRINT_NAME.match(n[:-3])), key=_stem_order
    )
    stems = list(base_rows) + unindexed
    parsed_by_checkout = {}
    entries = []
    for stem in stems:
        found = copies.get(stem + ".md")
        copy = None
        row = base_rows.get(stem)
        if found:
            copy = _freshest_copy(stem + ".md", found, base, branches, live, now, claimed_sprints, parsed_by_checkout)
            row = rows_of(copy[0]).get(stem) or row
        entries.append(_status_entry(stem, row, copy, branches, base))
    return entries


STATUS_MAX_DONE_LISTED = 10
_MD_ESCAPE = str.maketrans({"|": "\\|", "[": "\\[", "]": "\\]", "<": "&lt;", ">": "\\>", "`": "'", "\\": "\\\\"})


def _excerpt(value, limit):
    """``value`` as one line from the shared excerpt helper (redacts secrets), ``—`` when blank."""
    from . import tasks

    return (tasks.clean_line(str(value), limit) if value else None) or "—"


def _cell(value, limit=60):
    """``value`` as one Markdown-safe line. Not for a code span: see ``_code_cell``."""
    return _excerpt(value, limit).translate(_MD_ESCAPE)


def _code_cell(value, limit=60):
    """``value`` for inside an inline code span, where a backslash escape would print as written, so
    only the backtick that would close the span is replaced."""
    return _excerpt(value, limit).replace("`", "'")


def _tasks_cell(entry, language):
    if entry["file_missing"]:
        return "—"
    counts = entry["counts"]
    done, total = counts["done"], counts["total"]
    if entry["state"] != "in_progress":
        return "{}/{}".format(done, total)
    text = plural(language, "tasks_done", done, done=done, total=total)
    if counts["blocked"]:
        text += " · " + plural(language, "tasks_blocked", counts["blocked"], count=counts["blocked"])
    return text


def _period_cell(entry):
    started, finished = entry["started"], entry["finished"]
    if finished:
        return "{} - {}".format(_cell(started, 24) if started else "?", _cell(finished, 24))
    if not started or entry["state"] == "pending":
        return "—"
    return "{} - {}".format(_cell(started, 24), "…" if entry["state"] == "in_progress" else "?")


# ── status: dependencies and what can run in parallel ───────────────────────

STATUS_MAX_GRAPH_ERRORS = 4
_ICON_DONE, _ICON_IN_PROGRESS, _ICON_READY, _ICON_WAITING = "✅", "🔄", "🚀", "🔒"
_ICON_PENDING, _ICON_OTHER, _ICON_FILE_MISSING = "⏳", "❔", "⚠️"
#: Legend order, each icon with its ``legend_*`` catalog key.
_STATUS_ICONS = (
    (_ICON_DONE, "legend_done"), (_ICON_IN_PROGRESS, "legend_in_progress"), (_ICON_READY, "legend_ready"),
    (_ICON_WAITING, "legend_waiting"), (_ICON_PENDING, "legend_pending"), (_ICON_OTHER, "legend_other"),
    (_ICON_FILE_MISSING, "legend_file_missing"),
)
#: Bounds the search for the largest parallel set, which grows one set per seed.
STATUS_MAX_SET_SEEDS = 32
#: ``sprint_graph`` errors about what a sprint depends on; header errors are told by their message.
_DEPENDENCY_ERROR_CODES = (
    "self_dependency", "task_dependency_not_declared", "ambiguous_task_dependency", "missing_task_dependency",
)


def _index_graph(graph):
    """The project-wide ``sprint_graph`` as the maps each scope is derived from."""
    incoming, adjacent, scopes = {}, {}, {}
    for edge in graph["edges"]:
        incoming.setdefault(edge["to"], {})[edge["from"]] = edge["sources"]
        adjacent.setdefault(edge["from"], set()).add(edge["to"])
    for node in graph["nodes"]:
        scopes.setdefault(node["scope"], []).append(node["id"])
    return {
        "nodes": {node["id"]: node for node in graph["nodes"]},
        "incoming": incoming, "adjacent": adjacent, "scopes": scopes, "errors": graph["errors"],
    }


def _scope_graph(full, scope, entries):
    """What ``sprint_graph`` returns for one scope, cut from the unscoped graph so the files are read
    once per report. Old ``sprint-<n>`` files have no scope there, so ``legacy`` keeps the whole graph
    and only the errors of its own sprints and their predecessors."""
    if full is None or (scope != "legacy" and not _SPRINT_NAME.match(scope)):
        return {"nodes": {}, "incoming": {}, "adjacent": {}, "errors": []}
    if scope == "legacy":
        seed = (e["sprint"] for e in entries if e["scope"] == scope)
    else:
        seed = full["scopes"].get(scope, ())
    relevant = _predecessor_closure(full["incoming"], seed)
    errors = [item for item in full["errors"] if item["sprint"] in relevant]
    if scope == "legacy":
        return dict(full, errors=errors)
    adjacent = {stem: full["adjacent"].get(stem, set()) & relevant for stem in relevant}
    return {
        "nodes": {stem: full["nodes"][stem] for stem in relevant if stem in full["nodes"]},
        "incoming": {stem: full["incoming"][stem] for stem in relevant if stem in full["incoming"]},
        "adjacent": {stem: targets for stem, targets in adjacent.items() if targets},
        "errors": errors,
    }


def _direct_predecessors(graph, stem):
    """The predecessors a dependency line names, for a sprint that is in ``graph``."""
    declared = graph["nodes"][stem]["metadata"]["depends_on_sprints"]["state"] == "declared"
    # In a declared file a task edge only repeats a direct predecessor or reaches further back.
    incoming = graph["incoming"].get(stem, {})
    return [p for p, sources in incoming.items() if not declared or "declared" in sources]


def _dependencies(base, entries, result):
    """What the text needs beyond the result: every scope's entries, the graph of each listed
    scope with open sprints and of each other scope a shown predecessor's icon depends on, every
    edge and declared conflict of the project, the sprints whose done copy is only in a worktree,
    and whether the main checkout is off the base branch."""
    by_stem = {e["sprint"]: e for e in entries}
    open_entries = [e for e in result["sprints"] if e["state"] != "done"]
    full = _index_graph(sprint_graph(base)) if open_entries else None
    graphs = {scope: _scope_graph(full, scope, entries) for scope in {e["scope"] for e in open_entries}}
    for entry in open_entries:
        graph = graphs[entry["scope"]]
        if entry["sprint"] not in graph["nodes"]:
            continue
        for stem in _direct_predecessors(graph, entry["sprint"]):
            other = by_stem.get(stem)
            # Only a pending predecessor's icon reads a graph: its own scope's, filtered out or not.
            if other is None or other["scope"] in graphs:
                continue
            if other["state"] == "pending" and not other["file_missing"] and not _free_text(other):
                graphs[other["scope"]] = _scope_graph(full, other["scope"], entries)
    return {
        "entries": by_stem,
        "graphs": graphs,
        "adjacent": full["adjacent"] if full else {},
        "conflicts": _declared_conflicts(full["nodes"] if full else {}),
        "unmerged": _unmerged(base, entries),
        "off_base": _off_base(base) if any(e["state"] == "pending" for e in result["sprints"]) else None,
    }


def _declared_conflicts(nodes):
    """``Conflicts with`` as written, on either side; a missing ``Runs with`` is not one."""
    conflicts = {}
    for stem, node in nodes.items():
        for other in node["metadata"]["conflicts_with"]["refs"]:
            if other != stem:
                conflicts.setdefault(stem, set()).add(other)
                conflicts.setdefault(other, set()).add(stem)
    return conflicts


def _preferences(base):
    """The main checkout's resolved preferences: ``{}`` when the file is absent, ``None`` when it
    cannot be used. The file is project content, so nothing in it may break the command."""
    path = base / ".dev-team-agents" / "resolved" / "preferences.json"
    if not os.path.lexists(str(path)):
        return {}
    try:
        data = json.loads(_read(path) or "")
    except (ValueError, RecursionError):
        return None
    return data if isinstance(data, dict) else None


def _off_base(base):
    """``(branch, base branch)`` when the main checkout is not on the base branch, else ``None``;
    ``branch`` is empty for a detached HEAD. ``None`` too when either cannot be resolved, which
    covers a preferences file that is not safe to read."""
    from .autopilot import base_branch

    # `base_branch` reads the preferences unguarded.
    if _preferences(base) is None:
        return None
    try:
        expected = base_branch(base)
    except (DevteamError, OSError, ValueError, RecursionError):
        return None
    if not expected or not _encodable(expected):
        return None
    ref = (_git(["symbolic-ref", "-q", "HEAD"], base) or "").strip()
    if not ref:
        return ("", expected) if _git(["rev-parse", "--verify", "-q", "HEAD"], base) else None
    branch = ref[len("refs/heads/"):] if ref.startswith("refs/heads/") else ref
    return None if branch == expected or not _encodable(branch) else (branch, expected)


def _encodable(text):
    """Whether ``text`` can be printed: JSON can spell a lone surrogate, which UTF-8 cannot."""
    try:
        text.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


def _unmerged(base, entries):
    """Sprints read as done from a worktree while the main checkout's own copy is missing or not
    done. A tie between copies can pick the worktree even when both are done."""
    elsewhere = [
        e for e in entries
        if e["state"] == "done" and e["checkout"] and Path(e["checkout"]).resolve() != base.resolve()
    ]
    if not elsewhere:
        return set()
    own = {path.name: path for path in sprint_files(base)}
    rows = {}
    for row in _index_rows(_index_text(base)):
        if row["stem"]:
            rows.setdefault(row["stem"], row)

    def done_here(entry):
        path = own.get(entry["file"])
        text = _read(path) if path is not None else None
        if text is None:
            return False
        raw = rows.get(entry["sprint"], {}).get("status", "").strip()
        return (_status_key(raw) if raw else _sprint_state(parse(text))) == "done"

    return {e["sprint"] for e in elsewhere if not done_here(e)}


def _free_text(entry):
    return entry["state"] == "pending" and entry["status"].lower() not in ("pending", "planned")


def _merged(deps, stem):
    entry = deps["entries"].get(stem)
    return entry is not None and entry["state"] == "done" and stem not in deps["unmerged"]


def _known(deps, entry):
    """The sprint's graph, or ``None`` when its dependencies are unknown or invalid."""
    graph = deps["graphs"].get(entry["scope"]) if deps else None
    if graph is None or graph["errors"] or entry["sprint"] not in graph["nodes"]:
        return None
    return graph


def _startable(entry):
    """Whether a pending sprint can ever be suggested: it has a task left, and its stem is a whole
    sprint name (``$`` also matches before a final newline, which would split the typed command),
    and a number in the name is short enough to read."""
    stem = entry["sprint"]
    if entry["number"] is None and _STEM_PARTS.match(stem):
        return False
    return entry["counts"]["remaining"] > 0 and _SPRINT_NAME.fullmatch(stem) is not None


def _icon(entry, deps):
    if entry["file_missing"]:
        return _ICON_FILE_MISSING
    if entry["state"] != "pending":
        return _ICON_DONE if entry["state"] == "done" else _ICON_IN_PROGRESS
    if _free_text(entry):
        return _ICON_OTHER
    graph = _known(deps, entry)
    if graph is None:
        return _ICON_PENDING
    if not all(_merged(deps, p) for p in graph["incoming"].get(entry["sprint"], ())):
        return _ICON_WAITING
    return _ICON_READY if _startable(entry) else _ICON_PENDING


def _sprint_name(entry, scope=None):
    """``Sprint <n>`` from the file name, qualified when the sprint is of another scope than ``scope``."""
    name = "Sprint {}".format(entry["number"]) if entry["number"] is not None else _cell(entry["sprint"], 80)
    if scope is not None and entry["scope"] != scope:
        return "{} {}".format(_cell(entry["scope"], 80), name)
    return name


def _number_order(entry):
    return (entry["number"] is None, entry["number"] or 0, entry["sprint"])


def _and(names, language):
    if len(names) == 1:
        return names[0]
    return render(language, "list_pair", head=", ".join(names[:-1]), last=names[-1])


def _broken_dependencies(graph, stem):
    """Whether the graph has an error of ``stem``'s own about what it depends on."""
    return any(
        item["sprint"] == stem
        and (item["code"] in _DEPENDENCY_ERROR_CODES or item["message"].startswith("Depends on sprints "))
        for item in graph["errors"]
    )


def _dependency_lines(deps, scope, open_entries, language):
    graph = deps["graphs"][scope]
    lines = [render(language, "dependencies_heading"), ""]
    for entry in open_entries:
        stem, name = entry["sprint"], _sprint_name(entry)
        node = graph["nodes"].get(stem)
        if node is None:
            lines.append(render(language, "dependencies_unknown", name=name))
            continue
        if entry["state"] == "pending" and _broken_dependencies(graph, stem):
            lines.append(render(language, "dependencies_invalid", name=name))
            continue
        declared = node["metadata"]["depends_on_sprints"]["state"] == "declared"
        incoming = graph["incoming"].get(stem, {})
        direct = _direct_predecessors(graph, stem)
        if not direct:
            key = "dependencies_nothing" if declared else "dependencies_undeclared"
            lines.append(render(language, key, name=name))
            continue
        parts = []
        for predecessor in sorted(direct, key=_stem_order):
            other = deps["entries"].get(predecessor)
            if other is None:
                part = "{} {}".format(_ICON_PENDING, _cell(predecessor, 80))
            else:
                part = "{} {}".format(_icon(other, deps), _sprint_name(other, scope))
            if predecessor in deps["unmerged"]:
                part = render(language, "predecessor_unmerged", predecessor=part)
            if all(source.startswith("task:") for source in incoming[predecessor]):
                part = render(language, "predecessor_inferred", predecessor=part)
            parts.append(part)
        lines.append(render(language, "depends_on", name=name, predecessors=", ".join(parts)))
    return lines


def _clash(graph, left, right):
    """Why two sprints must not run together, as a code, or ``None``: the graph's paths and declared
    conflicts, then `/devteam:sprint`'s own rule that each names the other in ``Runs with``."""
    nodes, adjacent = graph["nodes"], graph["adjacent"]
    if _reachable(adjacent, left, right) or _reachable(adjacent, right, left):
        return "depends"
    if right in nodes[left]["metadata"]["conflicts_with"]["refs"]:
        return "conflicts"
    mutual = (
        right in nodes[left]["metadata"]["runs_with"]["refs"]
        and left in nodes[right]["metadata"]["runs_with"]["refs"]
    )
    return None if mutual else "no_mutual"


def _safe_set(graph, stems):
    """The largest set found by growing greedily from each of the first ``STATUS_MAX_SET_SEEDS``
    sprints, in selection order."""
    ordered = [node["id"] for node in _by_priority([graph["nodes"][stem] for stem in stems])]
    compatible = {stem: set() for stem in ordered}
    for left, right in itertools.combinations(ordered, 2):
        if _clash(graph, right, left) is None:
            compatible[left].add(right)
            compatible[right].add(left)
    best = []
    for seed in ordered[:STATUS_MAX_SET_SEEDS]:
        chosen, allowed = [seed], set(compatible[seed])
        for stem in ordered:
            if stem in allowed:
                chosen.append(stem)
                allowed &= compatible[stem]
        if len(chosen) > len(best):
            best = chosen
    return best


def _held_reason(graph, adjacent, entry, running):
    """Why a ready sprint cannot start next to a running one, as ``(catalog key, sprint name)``, or
    ``None``. ``adjacent`` holds every edge of the project: a scope's graph lacks the path to a
    dependent in another scope."""
    node = graph["nodes"][entry["sprint"]]
    for other in running:
        stem, name = other["sprint"], _sprint_name(other, entry["scope"])
        if _reachable(adjacent, entry["sprint"], stem):
            return "reason_dependent_running", name
        if _reachable(adjacent, stem, entry["sprint"]):
            return "reason_depends_running", name
        if other["scope"] != entry["scope"]:
            # Sets are per scope; across scopes only a path or a declared conflict holds a sprint.
            why = "conflicts" if stem in node["conflicts"] else None
        elif stem not in graph["nodes"]:
            why = "unknown"
        else:
            # Both paths are ruled out above, so this never answers ``depends``.
            why = _clash(graph, entry["sprint"], stem)
        if why:
            return "reason_{}_running".format(why), name
    return None


def _unmerged_reason(deps, entry):
    """Why a ready sprint waits for a merge, shaped like ``_held_reason``: a declared conflict with
    a sprint that is done only in a worktree, or ``None``."""
    clashing = deps["conflicts"].get(entry["sprint"], set()) & deps["unmerged"]
    if not clashing:
        return None
    other = min((deps["entries"][stem] for stem in clashing), key=_number_order)
    return "reason_conflicts_unmerged", _sprint_name(other, entry["scope"])


def _typed_arguments(entry):
    """What `/devteam:sprint` takes for this sprint: ``<scope> <n>``, else the file's path."""
    stem, scope = entry["sprint"], entry["scope"]
    if stem == "{}-sprint-{}".format(scope, entry["number"]) and _SPRINT_NAME.match(scope):
        return "{} {}".format(scope, entry["number"])
    return (SPRINTS_DIR / entry["file"]).as_posix()


def _parallel_lines(deps, scope, open_entries, prefix, language):
    graph = deps["graphs"][scope]
    lines = [render(language, "parallel_heading"), ""]
    if graph["errors"]:
        lines.append(render(language, "graph_errors"))
        lines += ["  - {}".format(_cell(item["message"], 200)) for item in graph["errors"][:STATUS_MAX_GRAPH_ERRORS]]
        more = len(graph["errors"]) - STATUS_MAX_GRAPH_ERRORS
        if more > 0:
            lines.append(plural(language, "graph_errors_more", more, count=more))
        command = "devteam backlog graph {}--json".format("" if scope == "legacy" else scope + " ")
        lines.append(render(language, "graph_details", command=command))
        return lines
    running = sorted((e for e in deps["entries"].values() if e["state"] == "in_progress"), key=_number_order)
    local = [e for e in running if e["scope"] == scope]
    waiting = [e for e in open_entries if e["state"] == "pending"]
    by_stem = {e["sprint"]: e for e in waiting}
    ready, held, held_by_running = [], [], True
    for entry in waiting:
        if _icon(entry, deps) != _ICON_READY:
            continue
        reason = _held_reason(graph, deps["adjacent"], entry, running)
        if not reason:
            reason = _unmerged_reason(deps, entry)
            held_by_running = held_by_running and not reason
        if reason:
            held.append((entry, reason))
        else:
            ready.append(entry["sprint"])

    def in_order(stems):
        return sorted(stems, key=lambda stem: _number_order(by_stem[stem]))

    def names(stems):
        return [_sprint_name(by_stem[stem]) for stem in in_order(stems)]

    held_lines = [
        render(language, "held", name=_sprint_name(entry), reason=render(language, key, other=other))
        for entry, (key, other) in held
    ]
    chosen = in_order(_safe_set(graph, ready))
    command, after = None, []
    if chosen:
        picked = " + ".join(names(chosen))
        if len(chosen) > 1:
            lines.append(render(language, "now", names=picked))
        elif local:
            alongside = _and([_sprint_name(e) for e in local], language)
            lines.append(render(language, "now_alongside", names=picked, running=alongside))
        else:
            lines.append(render(language, "now_alone", names=picked))
        # Only `_startable` stems get here, so nothing in the command can close its fence or add a line.
        command = "{}sprint {}".format(prefix, " ".join(_typed_arguments(by_stem[s]) for s in chosen))
        rest = [stem for stem in ready if stem not in chosen]
        if rest:
            after.append(plural(language, "also_ready", len(rest), names=", ".join(names(rest))))
        elsewhere = [_sprint_name(e, scope) for e in running if e["scope"] != scope]
        if elsewhere:
            after.append(render(language, "also_running", names=_and(elsewhere, language)))
    else:
        if held:
            key = "now_busy" if held_by_running else "now_all_held"
        elif not waiting:
            key = "now_none_open"
        elif all(_icon(e, deps) == _ICON_WAITING for e in waiting):
            key = "now_all_waiting"
        else:
            key = "now_none_ready"
        lines.append(render(language, key))
    after += held_lines

    # What opens once the running and not-yet-merged sprints are in the base branch.
    upstream = {p for e in open_entries for p in graph["incoming"].get(e["sprint"], ())}
    awaited = sorted(
        (e for e in deps["entries"].values()
         if (e["state"] == "in_progress" or e["sprint"] in deps["unmerged"])
         and (e["sprint"] in upstream or (e["scope"] == scope and e["state"] == "in_progress"))),
        key=_number_order,
    )
    assumed = {e["sprint"] for e in awaited}
    still_running = [e for e in running if e["sprint"] not in assumed]
    opened = [
        e["sprint"] for e in waiting
        if e["sprint"] not in ready and not _free_text(e) and not e["file_missing"] and _known(deps, e)
        and _startable(e)
        and all(p in assumed or _merged(deps, p) for p in graph["incoming"].get(e["sprint"], ()))
        and not _held_reason(graph, deps["adjacent"], e, still_running)
    ]
    # A sprint held by an unmerged conflict opens with that merge, so the line names it too.
    chosen = _safe_set(graph, opened)
    blockers = set().union(*(deps["conflicts"].get(stem, set()) & deps["unmerged"] for stem in chosen))
    awaited = sorted((deps["entries"][stem] for stem in assumed | blockers), key=_number_order)
    if awaited and chosen:
        merged = _and([_sprint_name(e, scope) for e in awaited], language)
        after.append(plural(language, "after_merge", len(awaited), names=merged, opened=" + ".join(names(chosen))))
    if command:
        # A block of its own, so the chat offers a copy button.
        lines += ["", "```", command, "```"]
        if after:
            lines.append("")
    return lines + after


def _running_lines(entry, name, language):
    if entry["checkout"] and entry["branch"] is not None:
        source = _code_cell(entry["branch"] or entry["checkout"], 120)
        lines = [render(language, "running_heading_worktree", name=name, source=source), ""]
    else:
        lines = [render(language, "running_heading", name=name), ""]
    for task in entry["in_progress"][:STATUS_MAX_ACTIVE_LINES]:
        claim = ""
        if task["claim_expires_in"] is not None:
            minutes = task["claim_expires_in"] // 60
            claim = plural(language, "task_claim", minutes, minutes=minutes)
        lines.append(render(
            language, "task_in_progress", id=_cell(task["id"], 32), name=_cell(task["name"], 120).replace('"', "'"),
            agent=_cell(task["agent"] or "?", 64), wave=_cell(task["wave"] or "?", 16), claim=claim))
    more = len(entry["in_progress"]) - STATUS_MAX_ACTIVE_LINES
    if more > 0:
        lines.append(plural(language, "tasks_more_in_progress", more, count=more))
    for task in entry["blocked"][:STATUS_MAX_BLOCKED_LINES]:
        blockers = ", ".join(_cell(b, 32) for b in task["blocked_by"])
        lines.append(render(language, "task_blocked", id=_cell(task["id"], 32), blockers=blockers))
    more = len(entry["blocked"]) - STATUS_MAX_BLOCKED_LINES
    if more > 0:
        lines.append(plural(language, "tasks_more_blocked", more, count=more))
    if entry["ready"]:
        shown = ", ".join(_cell(r, 32) for r in entry["ready"][:STATUS_MAX_READY])
        line = plural(language, "ready_next", len(entry["ready"]), ids=shown)
        more = len(entry["ready"]) - STATUS_MAX_READY
        lines.append(line + (" … +{}".format(more) if more > 0 else ""))
    return lines


def status_text(result, deps=None, provider="claude", language=backlog_text.DEFAULT_LANGUAGE):
    """The Markdown status: an icon legend with totals; per scope a table, the dependencies and
    what can run in parallel; then a block per sprint in progress. ``deps`` comes from
    ``status_report``; without it the dependency sections are left out. ``language`` names a
    ``backlog_text`` catalog. Task names, index cells and graph messages are sprint-file data:
    single line, `|` and backticks escaped."""
    from .autopilot import TYPED_PREFIX

    prefix = TYPED_PREFIX[provider]
    sprints = result["sprints"]
    if not sprints:
        return render(language, "no_sprints", command=prefix + "plan")
    icons = [_icon(e, deps) for e in sprints]
    totals = " · ".join(
        "{} {}".format(icon, plural(language, key, icons.count(icon), count=icons.count(icon)))
        for icon, key in _STATUS_ICONS if icon in icons)
    lines = [render(language, "title", totals=totals)]
    if deps and deps["off_base"]:
        branch, expected = deps["off_base"]
        key = "off_base_branch" if branch else "off_base_detached"
        lines += ["", render(language, key, branch=_code_cell(branch, 120), expected=_code_cell(expected, 120))]
    done = [e for e in sprints if e["state"] == "done"]
    hidden = {e["sprint"] for e in done[: max(0, len(done) - STATUS_MAX_DONE_LISTED)]}
    # The result is open-first, so first appearance already puts scopes with open work first.
    scopes = list(dict.fromkeys(e["scope"] for e in sprints))
    running = []
    for scope in scopes:
        entries = sorted((e for e in sprints if e["scope"] == scope), key=_number_order)
        listed = [e for e in entries if e["sprint"] not in hidden]
        lines += ["", "## {}".format(_cell(scope, 80))]
        if len(listed) < len(entries):
            earlier = len(entries) - len(listed)
            lines += ["", plural(language, "earlier_done", earlier, count=earlier)]
        if listed:
            lines += ["", render(language, "table_header"), "|---|---|---|---|---|---|"]
        for entry in listed:
            icon = _icon(entry, deps)
            if icon == _ICON_OTHER:
                icon = "{} {}".format(icon, _cell(entry["status"], 24))
            lines.append("| {} | {} | {} | {} | {} | {} |".format(
                _sprint_name(entry), _cell(entry["theme"]), icon, _tasks_cell(entry, language),
                _period_cell(entry), _cell(entry["time_spent"], 24)))
        open_entries = [e for e in entries if e["state"] != "done"]
        if deps and open_entries:
            lines += [""] + _dependency_lines(deps, scope, open_entries, language)
            lines += [""] + _parallel_lines(deps, scope, open_entries, prefix, language)
        running += [e for e in open_entries if e["state"] == "in_progress" and not e["file_missing"]]
    for entry in running:
        name = _sprint_name(entry)
        if len(scopes) > 1:
            name = "{} {}".format(_cell(entry["scope"], 80), name)
        lines += [""] + _running_lines(entry, name, language)
    return "\n".join(lines)


def status_report(root, scope=None, provider="claude", now=None):
    """``(status result, its Markdown text)``; the result is what ``status`` returns. The text is in
    the main checkout's ``language`` preference."""
    _check_scope(scope)
    base = main_root(root)
    # Kept unfiltered too, so a predecessor of another scope still has a known state.
    entries = _status_entries(base, now)
    result = _status_result(entries, scope)
    language = backlog_text.language_of((_preferences(base) or {}).get("language"))
    if scope and not result["sprints"]:
        return result, render(language, "no_sprints_for_scope", scope=scope)
    return result, status_text(result, _dependencies(base, entries, result), provider, language)
