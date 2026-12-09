"""`devteam design slice TASK-NNN` — a gated task's design slice, derived on demand (ADR-0097).

Read-only: it reads the sprint files, the spec's flow, the screen map and the pinned prototype folder
and writes nothing, in the store or in the project. The parsers are `scripts/lib/design_flows.py`, the
same ones `spec-lint` uses, so the slice and the Definition of Ready can never disagree on a screen.
"""

from __future__ import annotations

import os
import re
import sys

from . import backlog
from .errors import UsageError

_LIB = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _LIB not in sys.path:
    sys.path.append(_LIB)
import design_flows as flows  # noqa: E402
import docs_root  # noqa: E402

_TASK = re.compile(r"TASK-\d+")


def _rel(root, path):
    return os.path.relpath(path, root).replace(os.sep, "/")


def _find_task(root, task_id):
    for sprint in backlog.sprint_files(root):
        text = backlog.read_text(sprint)
        for task in (backlog.parse(text)["tasks"] if text is not None else []):
            if task["id"] == task_id:
                return sprint.stem, task
    return None, None


def _empty(task_id, sprint, **extra):
    result = {"task": task_id, "sprint": sprint, "applicable": True, "reason": None, "spec": None, "flow": None,
              "pin": None, "screens": [], "gaps": [], "problems": []}
    result.update(extra)
    return result


def _pin_problem(root, protos, feature, value):
    """``(pin, folder, problem)`` — the pin when it is well formed and its folder exists inside the repository."""
    if value is None:
        return None, None, "the flow of {} has no prototype: pin".format(flows.safe(feature))
    parts = flows.valid_pin(value)
    if parts is None:
        return None, None, "the flow of {} has prototype: {}, which is not <feature>/<YYYY-MM-DD>".format(
            flows.safe(feature), flows.safe(value if isinstance(value, str) else ", ".join(value), 80))
    folder = os.path.join(protos, *parts) if protos else None
    pin = "/".join(parts)
    if not flows.contained_dir(root, folder):
        return pin, None, "the pin {} of {} has no folder in the design-prototypes doc".format(
            flows.safe(pin), flows.safe(feature))
    return pin, folder, None


def _states(root, screens_dir, feature, screen, body, pin, folder, problems):
    rows, _error = flows.state_rows(body)
    file = flows.screen_prototype_file(body)
    known = bool(pin and folder and file and flows.contained(root, os.path.join(folder, file)))
    if pin and folder and file and not known:
        problems.append("prototype file {} named by {} is not in the pinned folder {}".format(
            flows.safe(file), flows.safe(feature + "/" + screen), flows.safe(pin)))
    states = []
    for state, cell, status in rows or []:
        png = flows.screen_png(root, screens_dir, feature, cell)
        slug = bool(flows.STATE_SLUG_RE.fullmatch(state))
        url = None
        if known and slug:
            url = "design-prototypes/{}/{}?screen={}&state={}".format(pin, file, screen, state)
        states.append({
            "state": flows.CONTROL_RE.sub("?", state),
            "png": _rel(root, png) if png else None,
            "png_exists": bool(png and flows.contained(root, png)),
            "status": flows.CONTROL_RE.sub("?", status).lower(),
            "prototype_url": url,
        })
    return states


def slice_task(root, task_id):
    """The design slice of one task as a dict (the `--json` body); see CLAUDE-md/cli.md."""
    root = str(root)
    if not _TASK.fullmatch(task_id or ""):
        raise UsageError("{} is not a task id (TASK-NNN)".format(flows.safe(task_id)))
    if docs_root.layout(root) != "gated":
        return _empty(task_id, None, applicable=False, reason="not_gated")
    sprint, task = _find_task(root, task_id)
    if task is None:
        raise UsageError("no task {} in the sprint files".format(task_id), hint="see `devteam backlog ready`",
                         details={"reason": "unknown_task", "task": task_id})
    ids, none_reason, invalid = flows.parse_task_screens(task.get("screens"))
    spec = next((os.path.basename(r)[:-3] for r in task["spec_refs"] if not r.endswith("-contract.md")), None)
    if ids is None:
        return _empty(task_id, sprint, applicable=False, reason="no_screens_field", spec=spec)
    if none_reason is not None:
        return _empty(task_id, sprint, applicable=False, reason="screens_none", spec=spec, none_reason=none_reason)
    result = _empty(task_id, sprint, spec=spec)
    problems = result["problems"]
    for token in invalid:
        problems.append("**Screens**: {} is not a <feature>/<screen> ID".format(flows.safe(token, 80)))
    flows_dir, screens_dir, protos = (
        flows.layout_dir(root, k) for k in ("design-flows", "design-screens", "design-prototypes"))
    cache = {}

    def flow_of(feature):
        if feature not in cache:
            path = os.path.join(flows_dir, feature + ".md") if flows_dir else None
            text = flows.read(path) if flows.contained(root, path) else None
            if text is None:
                problems.append("no screen flow {} for {}".format(
                    flows.safe(_rel(root, path), 200) if path else "(no design-flows doc)", flows.safe(feature)))
                cache[feature] = None
            else:
                pin, folder, problem = _pin_problem(root, protos, feature, flows.flow_pin(text))
                if problem:
                    problems.append(problem)
                by_id = {s["id"]: s for s in flows.screen_sections(text) if s["id"]}
                cache[feature] = {"path": _rel(root, path), "pin": pin, "folder": folder, "by_id": by_id}
        return cache[feature]

    for ident in ids:
        feature, screen = flows.feature_of(ident), flows.screen_of(ident)
        flow = flow_of(feature)
        if flow is None:
            continue
        section = flow["by_id"].get(ident)
        if section is None:
            problems.append("screen {} is not a **Screen ID:** in {}".format(flows.safe(ident), flow["path"]))
            continue
        result["flow"] = result["flow"] or flow["path"]
        result["pin"] = result["pin"] or flow["pin"]
        result["screens"].append({
            "id": ident,
            "name": flows.CONTROL_RE.sub("?", section["name"]),
            "flow": flow["path"],
            "pin": flow["pin"],
            "section": {"heading": flows.CONTROL_RE.sub("?", section["heading"]), "start": section["start"],
                        "end": section["end"]},
            "states": _states(root, screens_dir, feature, screen, section["body"], flow["pin"], flow["folder"], problems),
            "components": flows.screen_components(section["body"]),
        })
    result["flow"] = result["flow"] or next((f["path"] for f in cache.values() if f), None)
    result["pin"] = result["pin"] or next((f["pin"] for f in cache.values() if f and f["pin"]), None)
    result["gaps"] = [
        {"id": g["id"], "gap": flows.CONTROL_RE.sub("?", g["gap"])[:200], "status": flows.CONTROL_RE.sub("?", g["status"]), "screens": g["screens"]}
        for g in flows.open_gaps_for(flows.read_screen_map(root), ids)
    ]
    return result


def slice_text(result):
    """The human form: a short table of screens, then the gaps and the problems."""
    head = "{}  spec {}  flow {}  pin {}".format(
        result["task"], result["spec"] or "-", result["flow"] or "-", result["pin"] or "-")
    if not result["applicable"]:
        why = {"not_gated": "not applicable: the project does not use the gated docs layout",
               "no_screens_field": "not applicable: the task has no **Screens**: field",
               "screens_none": "not applicable: **Screens**: none — {}".format(result.get("none_reason", ""))}
        return "{}\n{}".format(result["task"], why.get(result["reason"], "not applicable"))
    rows = [("screen", "lines", "states", "components")]
    for screen in result["screens"]:
        rows.append((
            screen["id"], "{}-{}".format(screen["section"]["start"], screen["section"]["end"]),
            ", ".join("{} {}".format(s["state"], s["status"]) for s in screen["states"]) or "-",
            ", ".join(screen["components"]) or "-"))
    widths = [max(len(r[i]) for r in rows) for i in range(3)]
    lines = [head]
    for row in rows:
        lines.append("  {}  {}  {}  {}".format(
            row[0].ljust(widths[0]), row[1].ljust(widths[1]), row[2].ljust(widths[2]), row[3]).rstrip())
    for gap in result["gaps"]:
        lines.append("  gap {} (open): {} — {}".format(gap["id"], gap["gap"], ", ".join(gap["screens"])))
    for problem in result["problems"]:
        lines.append("  problem: {}".format(problem))
    return "\n".join(lines)
