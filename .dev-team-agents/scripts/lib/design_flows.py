"""Readers of the gated design documents — one parser for `spec_lint.py` and `devteam design slice`.

ADR-0117: the flow (`design-flows`, `<feature>.md`) pins one prototype version in its frontmatter and
holds one `## Screen:` section per screen; the screen map (`design-map`) lists the screen inventory and
the design gaps `G<n>`; a gated sprint task names its screens in `**Screens**:`. Nothing here writes,
and every path it opens must resolve inside the repository (no `..`, no symlinked parent leading out)
and is read with the sprint reader's 1 MiB cap.
"""

import os
import re
from bisect import bisect_left

CONTROL_RE = re.compile(r"[\x00-\x1f\x7f]")

OPEN_POINTS_HEAD_RE = re.compile(r"^#{2,3}[ \t]+Open Points[ \t]*$", re.M | re.I)
STATES_HEAD_RE = re.compile(r"^#{2,3}[ \t]+States[ \t]*$", re.M | re.I)
ELEMENTS_HEAD_RE = re.compile(r"^#{2,3}[ \t]+Elements[ \t]*$", re.M | re.I)
ANY_HEAD_RE = re.compile(r"^#{1,6}[ \t]", re.M)
# Column 0 only: an indented sub-bullet details its parent point, it is not another one.
LIST_ITEM_RE = re.compile(r"^[-*][ \t]+(.*)$")
PNG_COLUMN = "frame / png"

SLUG = r"[A-Za-z0-9_]+(?:-[A-Za-z0-9_]+)*"
#: `<feature>/<screen>`; a state suffix `--<state>` never matches, so it is not part of an ID.
SCREEN_ID_RE = re.compile(SLUG + "/" + SLUG)
SCREEN_ID_FIND_RE = re.compile(r"(?<![\w/-])" + SLUG + "/" + SLUG + r"(?![\w/-])")
PIN_RE = re.compile(r"([A-Za-z0-9][A-Za-z0-9_-]*)/(\d{4}-\d{2}-\d{2})")
#: A dated prototype path as docs name it: `prototypes/<feature>/<YYYY-MM-DD>`.
PROTOTYPE_PATH_RE = re.compile(r"prototypes/([A-Za-z0-9][A-Za-z0-9_-]*)/(\d{4}-\d{2}-\d{2})(?![\w-])")
STATE_SLUG_RE = re.compile(r"[A-Za-z0-9_]+(?:-[A-Za-z0-9_]+)*")
FILE_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")

SCREEN_HEAD_RE = re.compile(r"^##[ \t]+Screen:(.*)$", re.M)
SCREEN_END_RE = re.compile(r"^(?:#{1,2}[ \t]|###[ \t]+Amendment Log\b)", re.M | re.I)
SCREEN_ID_LINE_RE = re.compile(r"^\*\*Screen ID:\*\*[ \t]*`?([^`\s]*)`?[ \t]*$", re.M)
PROTOTYPE_LINE_RE = re.compile(r"^\*\*Prototype:\*\*(.*)$", re.M)
GAPS_HEAD_RE = re.compile(r"^##[ \t]+Gaps[ \t]*$", re.M | re.I)
INVENTORY_HEAD_RE = re.compile(r"^##[ \t]+Screen Inventory[ \t]*$", re.M | re.I)


def safe(value, limit=60):
    """Repository text, quoted and stripped of control characters — the Stop hook
    feeds the report back to the model, so it must never read as an instruction."""
    return repr(CONTROL_RE.sub("?", str(value))[:limit])


# ── containment ─────────────────────────────────────────────────────────────


def regular(path):
    """A regular file, not a symlink — a committed link could point outside the repository."""
    return os.path.isfile(path) and not os.path.islink(path)


def read(path):
    """The file's text, or None when it cannot be read — one bad file never aborts the run.

    The sprint reader's guarded read (ADR-0044): no symlink, a regular file, at most
    ``MAX_FILE_BYTES`` (1 MiB), so a crafted document cannot make the lint slow or huge.
    """
    from devteam import backlog

    return backlog.read_text(path)


def inside(root, path):
    """Whether ``path`` resolves inside ``root`` — a `..` in a sprint reference or a
    symlinked parent folder (docs/specs -> /elsewhere) must never lead the lint out."""
    real_root = os.path.realpath(root)
    return os.path.realpath(path).startswith(real_root + os.sep)


def repo_file(root, rel):
    """``root/rel`` normalised, or None when it leaves the repository."""
    path = os.path.normpath(os.path.join(root, *rel.split("/")))
    return path if inside(root, path) else None


def contained(root, path):
    """A regular file (not a symlink) that resolves inside ``root``."""
    return bool(path) and regular(path) and inside(root, path)


def contained_dir(root, path):
    """A directory that resolves inside ``root`` (a symlink leading out fails ``inside``)."""
    return bool(path) and os.path.isdir(path) and inside(root, path)


def layout_dir(root, key):
    """The map's path for ``key`` under the project's layout, absolute, or None."""
    import docs_root

    rel = docs_root.doc_path(root, key)
    return os.path.join(root, *rel.strip("/").split("/")) if rel else None


# ── text helpers ────────────────────────────────────────────────────────────


def split_frontmatter(text):
    body = re.sub(r"^\s*<!--.*?-->\s*", "", text, count=1, flags=re.S)
    if not body.startswith("---\n"):
        return None, text
    end = body.find("\n---", 4)
    if end == -1:
        return None, text
    fields, last = {}, None
    for line in body[4:end].splitlines():
        line = line.split("#", 1)[0].rstrip()
        item = re.match(r"^\s+-\s+(.*)$", line) or re.match(r"^-\s+(.*)$", line)
        if item and last is not None:
            current = fields.get(last)
            fields[last] = (current if isinstance(current, list) else []) + [item.group(1).strip().strip("'\"")]
            continue
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        value = value.strip()
        if value.startswith("[") and value.endswith("]"):
            fields[key.strip()] = [v.strip().strip("'\"") for v in value[1:-1].split(",") if v.strip()]
        else:
            fields[key.strip()] = value.strip("'\"")
        last = key.strip()
    return fields, body[end + 4:]


def sections(text, heading_re):
    """The text under every heading ``heading_re`` matches, each up to the next heading."""
    found = []
    for head in heading_re.finditer(text):
        # Searched from an offset, never on a slice: a copy per heading was quadratic.
        nxt = ANY_HEAD_RE.search(text, head.end())
        found.append(text[head.end(): nxt.start() if nxt else len(text)])
    return found


def strip_comments(text):
    """``text`` without its `<!-- … -->` comments, in one linear pass.

    An unclosed `<!--` keeps the rest of the text, as the regex it replaces did, but
    without rescanning to the end once per unclosed opener.
    """
    out, pos = [], 0
    while True:
        start = text.find("<!--", pos)
        if start == -1:
            break
        end = text.find("-->", start + 4)
        if end == -1:
            break
        out.append(text[pos:start])
        pos = end + 3
    out.append(text[pos:])
    return "".join(out)


def mask_comments(text):
    """``strip_comments`` that keeps every line break, so a line number in the result is the file's."""
    out, pos = [], 0
    while True:
        start = text.find("<!--", pos)
        if start == -1:
            break
        end = text.find("-->", start + 4)
        if end == -1:
            break
        out.append(text[pos:start])
        out.append("\n" * text.count("\n", start, end + 3))
        pos = end + 3
    out.append(text[pos:])
    return "".join(out)


def open_points(text):
    """The items under a contract's `### Open Points` heading; the single `- none` is zero."""
    body = sections(strip_comments(text), OPEN_POINTS_HEAD_RE)
    items = [m.group(1).strip() for line in (body[0] if body else "").splitlines()
             for m in [LIST_ITEM_RE.match(line)] if m]
    if len(items) == 1 and items[0].rstrip(".").strip().lower() == "none":
        return []
    return items


def table_rows(body):
    """``(header, rows)`` of the first Markdown table in ``body``; each row a dict by lower-cased header."""
    header, rows = None, []
    for line in body.splitlines():
        line = line.strip()
        if not line.startswith("|"):
            if header is not None:
                break
            continue
        cells = [c.strip().strip("`").strip() for c in line.strip("|").split("|")]
        if header is None:
            header = [c.lower() for c in cells]
            continue
        if all(re.fullmatch(r":?-+:?", c) for c in cells if c):
            continue
        rows.append(dict(zip(header, cells)))
    return header, rows


def state_rows(text):
    """``(rows, error)`` — each row a ``(state, png, status)`` from every `### States` table."""
    bodies = sections(strip_comments(text), STATES_HEAD_RE)
    if not bodies:
        return None, "has no ### States table"
    rows = []
    for body in bodies:
        header = None
        for line in body.splitlines():
            line = line.strip()
            if not line.startswith("|"):
                if header is not None:
                    break
                continue
            cells = [c.strip().strip("`").strip() for c in line.strip("|").split("|")]
            if header is None:
                header = [c.lower() for c in cells]
                if not {"state", PNG_COLUMN, "status"} <= set(header):
                    return None, "has a ### States table without State, Frame / PNG and Status columns"
                continue
            if all(re.fullmatch(r":?-+:?", c) for c in cells if c):
                continue
            cell = dict(zip(header, cells))
            rows.append((cell.get("state", ""), cell.get(PNG_COLUMN, ""), cell.get("status", "")))
    if not rows:
        return None, "has no rows in its ### States table"
    return rows, None


def screen_png(root, screens, feature, cell):
    """The PNG a `Frame / PNG` cell names, when it is a .png inside ``<screens>/<feature>/``."""
    if not screens or not cell.lower().endswith(".png") or CONTROL_RE.search(cell):
        return None
    folder = os.path.join(screens, feature)
    path = os.path.normpath(os.path.join(folder if "/" not in cell else root, cell))
    if not path.startswith(os.path.normpath(folder) + os.sep):
        return None
    return path


# ── the flow ────────────────────────────────────────────────────────────────


def flow_pin(text):
    """The flow's frontmatter `prototype:` value as written, or None when it has none.

    Not necessarily valid: ``valid_pin`` says whether it is `<feature>/<YYYY-MM-DD>`.
    """
    fields, _ = split_frontmatter(text)
    value = (fields or {}).get("prototype")
    if value is None or value == "" or value == []:
        return None
    return value


def valid_pin(value):
    """The ``(feature, date)`` of a well-formed pin, else None. `..`, `/` runs and spaces never match."""
    match = PIN_RE.fullmatch(value) if isinstance(value, str) else None
    return match.groups() if match else None


def screen_sections(text):
    """Every `## Screen:` section of a flow, in order, each a dict:

    ``name``, ``id`` (the `**Screen ID:**` value when it is `<feature>/<screen>`, else None),
    ``heading`` (the heading line), ``start`` / ``end`` (1-based lines of the file, the heading
    through the last non-blank line before the next `#`/`##` heading or the `### Amendment Log`),
    ``body`` (the section text with comments masked).
    """
    masked = mask_comments(text)
    newlines = [i for i, ch in enumerate(masked) if ch == "\n"]
    lines = masked.split("\n")

    def line_of(index):
        return bisect_left(newlines, index) + 1

    found = []
    for head in SCREEN_HEAD_RE.finditer(masked):
        nxt = SCREEN_END_RE.search(masked, head.end())
        stop = nxt.start() if nxt else len(masked)
        start = line_of(head.start())
        end = line_of(stop) - 1 if nxt else len(lines)
        while end > start and not lines[end - 1].strip():
            end -= 1
        name = head.group(1).strip()
        body = masked[head.end():stop]
        ident = SCREEN_ID_LINE_RE.search(body)
        value = ident.group(1) if ident else ""
        found.append({
            "name": name,
            "id": value if SCREEN_ID_RE.fullmatch(value) else None,
            "heading": "## Screen: {}".format(name),
            "start": start,
            "end": end,
            "body": body,
        })
    return found


def screen_components(body):
    """The distinct `Component` values of a screen's `### Elements` table, in order."""
    found = []
    for part in sections(body, ELEMENTS_HEAD_RE):
        header, rows = table_rows(part)
        if not header or "component" not in header:
            continue
        for row in rows:
            value = row.get("component", "")
            if value and not value.startswith("[") and not CONTROL_RE.search(value) and value not in found:
                found.append(value)
    return found


def screen_prototype_file(body):
    """The prototype file a section's `**Prototype:**` line names under the pin, or None.

    ``docs/design/prototypes/<pin>/[file]?screen=…`` — the file is the last path segment before the
    query, and only a plain file name counts (a placeholder, a `..` or a nested path is not a file).
    """
    line = PROTOTYPE_LINE_RE.search(body)
    if not line:
        return None
    path = line.group(1).strip(" \t`").split("?", 1)[0].strip()
    name = path.rsplit("/", 1)[-1]
    if not FILE_RE.fullmatch(name) or ".." in name or "." not in name:
        return None
    return name


# ── the screen map ──────────────────────────────────────────────────────────


def screen_ids_in(cell):
    """Every `<feature>/<screen>` ID in a table cell."""
    return SCREEN_ID_FIND_RE.findall(cell.replace("`", " "))


def screen_map(text):
    """``{"gaps": [{id, gap, screens, status}], "inventory": [{id, route, flow}]}`` from the screen map.

    ``status`` is lower-cased; ``screens`` are the IDs of the *Affected screen IDs* cell.
    """
    masked = strip_comments(text)
    gaps, inventory = [], []
    for body in sections(masked, GAPS_HEAD_RE):
        header, rows = table_rows(body)
        if not header or "id" not in header:
            continue
        affected = next((h for h in header if h.startswith("affected")), None)
        for row in rows:
            ident = row.get("id", "")
            if not re.fullmatch(r"G\d+", ident):
                continue
            gaps.append({
                "id": ident,
                "gap": row.get("gap", ""),
                "screens": screen_ids_in(row.get(affected, "")) if affected else [],
                "status": row.get("status", "").strip().lower(),
            })
    for body in sections(masked, INVENTORY_HEAD_RE):
        header, rows = table_rows(body)
        if not header or "screen id" not in header:
            continue
        for row in rows:
            ident = row.get("screen id", "")
            if SCREEN_ID_RE.fullmatch(ident):
                inventory.append({"id": ident, "route": row.get("route", ""), "flow": row.get("flow", "")})
    return {"gaps": gaps, "inventory": inventory}


def read_screen_map(root):
    """The parsed `design-map` doc, or an empty map when it is absent, unreadable or outside the repository."""
    path = layout_dir(root, "design-map")
    text = read(path) if contained(root, path) else None
    return screen_map(text or "")


def open_gaps_for(gap_map, screen_ids):
    """The open gaps whose affected screens include one of ``screen_ids``, each with the touched IDs."""
    wanted = set(screen_ids)
    touching = []
    for gap in gap_map["gaps"]:
        hit = [s for s in gap["screens"] if s in wanted]
        if gap["status"] == "open" and hit:
            touching.append(dict(gap, screens=hit))
    return touching


# ── the task field ──────────────────────────────────────────────────────────


def parse_task_screens(raw):
    """``(ids, none_reason, invalid)`` from a task's `**Screens**:` value.

    ``raw`` None → the field is absent: ``(None, None, [])``. `none — <reason>` → ``([], reason, [])``.
    Otherwise the comma-separated tokens: well-formed `<feature>/<screen>` IDs (deduplicated, in order)
    and the tokens that are not — an ID is never used as a path unless it matched.
    """
    if raw is None:
        return None, None, []
    text = raw.strip()
    none = re.match(r"^\W*none(?:$|\s+|\s*[—–:])[\s—–:-]*(.*)$", text, re.I)
    if none and "/" not in none.group(1):
        return [], none.group(1).strip() or "(no reason given)", []
    ids, invalid = [], []
    for token in text.split(","):
        token = token.strip().strip("`").strip()
        if not token:
            continue
        if SCREEN_ID_RE.fullmatch(token):
            if token not in ids:
                ids.append(token)
        else:
            invalid.append(token)
    return ids, None, invalid


def feature_of(screen_id):
    return screen_id.split("/", 1)[0]


def screen_of(screen_id):
    return screen_id.split("/", 1)[1]
