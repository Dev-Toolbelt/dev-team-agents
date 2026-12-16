"""Mechanical check of the spec layer — skills/shared/spec-gate/SKILL.md § Mechanical Check.

Usage: python3 spec_lint.py <repo-root>

Prints one line per finding (`[spec-lint] ERROR|WARN <path>: <message>`) and exits 1 when any
ERROR was found, 0 otherwise. A repository without docs/specs/ is a no-op.

A file under docs/specs/ is a spec-gate spec when it has a frontmatter block or an
`### Acceptance Criteria` heading; any other document there is not this format and is skipped.
A spec without a `status:` key predates the field: its own structural findings, missing
`depends_on` targets included, are reported as WARN. A sprint task that links a missing spec, or
cites a scenario ID its spec does not define, is an ERROR whatever the spec's age.

In the gated docs layout only (project.json `docs_layout`, scripts/lib/doc-layouts.json), every
sprint task whose Status is not Done is also checked against the Definition of Ready
(skills/shared/doc-flow/SKILL.md § Definition of Ready). Each failure prints
`[NOT-READY] TASK-NNN: <reason>`. It does not change the exit code: a gap is normal while a
stage is still being planned, so the Stop hook reports it once per set like a WARN, and the
execution gate (spec-gate § Scope Lock) refuses the task on the line itself:

- Contract — `<feature>-contract.md` in the `specs` doc (linked from the task or beside its spec) has an
  open point under its `### Open Points` heading (.dev-team-agents/templates/contract-template.md): every `- ` or
  `* ` line at column 0 up to the next heading is one (an indented sub-bullet is not), except the
  single bullet `- none`.

Every path this check opens — a sprint task's reference or a map folder — must resolve inside the
repository (no `..`, no symlinked parent leading out) and is read with a 1 MiB cap.
- Design — a spec whose `touches` includes `frontend` needs the `design-flows` doc
  `<feature>.md` (.dev-team-agents/templates/design-flow-template.md) with at least one `### States` table whose
  header names `State`, `Frame / PNG` and `Status` columns; every row needs Status `approved`
  and its `Frame / PNG` cell must name an existing `.png` inside the `design-screens` doc's
  `<feature>/` folder (a bare file name is read relative to that folder).
  ADR-0117 adds, parsed by scripts/lib/design_flows.py: the task lists `**Screens**:` (`none — <reason>`
  skips the design checks); with IDs, the state check covers only those screens, each ID must be a
  `**Screen ID:**` in its feature's flow, the flow's frontmatter `prototype:` pin must name an existing
  `design-prototypes` folder, and no open `G<n>` of the `design-map` doc may touch a listed screen.
  WARN only, same gated layout: an `approved` frontend spec with no flow; `[DESIGN-DRIFT]` — a dated
  `prototypes/<feature>/<date>` path in a writable owner doc that differs from that feature's pin; a
  `design-prototypes` or `design-screens` folder with no `<feature>.md` spec.
- Evals — a spec with `ai: true` in its frontmatter needs the `evals` doc to hold a
  `## <feature>` heading.
"""

import os
import re
import subprocess
import sys

sys.path.append(os.path.dirname(os.path.abspath(__file__)))
from design_flows import (  # noqa: F401 — the readers moved to design_flows.py; re-exported for callers
    CONTROL_RE, contained, contained_dir, inside, layout_dir, open_points, read, regular, repo_file, safe,
    read_screen_map, screen_png, split_frontmatter, state_rows, strip_comments,
)
import design_flows

STATUSES = ("draft", "approved", "implemented")
LAYERS = ("backend", "frontend", "database", "mobile")
SCENARIO_RE = re.compile(r"^\*\*Scenario\b(.*?)\*\*", re.M)
SCENARIO_ID_RE = re.compile(r"^(?:\s*\[[^\]]*\])?\s*(S\d+)\s*(?:\[[^\]]*\]\s*)?:")
TOKEN_RE = re.compile(r"\[spec:([A-Za-z0-9._-]+)#(S\d+)\]")
TOKEN_GREP = r"\[spec:[A-Za-z0-9._-]+#S[0-9]+\]"
PLACEHOLDER_REASONS = ("", "-", "tbd", "todo", "n/a", "[why]", "...", "…")


class Report:
    def __init__(self, root):
        self.root = root
        self.lines = []
        self.errors = 0

    def add(self, level, path, message):
        rel = safe(os.path.relpath(path, self.root), 200)
        self.lines.append("[spec-lint] {} {}: {}".format(level, rel, message))
        if level == "ERROR":
            self.errors += 1

    def not_ready(self, task_id, reason):
        self.lines.append("[NOT-READY] {}: {}".format(CONTROL_RE.sub("?", str(task_id))[:20], reason))


def spec_name(entry):
    entry = os.path.basename(entry.strip())
    return entry[:-3] if entry.endswith(".md") else entry


def scenario_ids(body):
    found, missing = [], 0
    for match in SCENARIO_RE.finditer(body):
        ident = SCENARIO_ID_RE.match(match.group(1))
        if ident:
            found.append(ident.group(1))
        else:
            missing += 1
    return found, missing


def amendment_entries(body):
    section = re.search(r"^### Amendment Log\s*\n(.*?)(?=^#{1,3} |^---\s*$|\Z)", body, re.M | re.S)
    if not section:
        return []
    entries = []
    for line in section.group(1).splitlines():
        if line.startswith("- "):
            entries.append(line[2:])
        elif entries and line.startswith("  "):
            entries[-1] += " " + line.strip()
    return [e for e in entries if not e.startswith("YYYY-MM-DD")]


def check_amendments(report, path, body, level):
    for entry in amendment_entries(body):
        parts = [p.strip() for p in entry.split("|")]
        if len(parts) < 4 or parts[-1].lower() in PLACEHOLDER_REASONS:
            report.add(level, path, "Amendment Log entry without a reason: {}".format(safe(entry)))


def load_specs(report, spec_dir):
    specs, contracts = {}, []
    for name in sorted(os.listdir(spec_dir)):
        path = os.path.join(spec_dir, name)
        if not name.endswith(".md") or not regular(path):
            continue
        if name.endswith("-contract.md"):
            contracts.append(path)
            continue
        text = read(path)
        if text is None:
            report.add("WARN", path, "unreadable, skipped")
            continue
        fields, body = split_frontmatter(text)
        if fields is None and not re.search(r"^### Acceptance Criteria", text, re.M):
            continue
        specs[name[:-3]] = {"path": path, "fields": fields, "body": body}
    return specs, contracts


def check_spec(report, name, spec):
    path, fields, body = spec["path"], spec["fields"], spec["body"]
    if fields is None:
        report.add("WARN", path, "no frontmatter (legacy spec, treated as approved) — add status, touches and depends_on")
        fields = {}
    elif "status" not in fields:
        report.add("WARN", path, "no status: key (legacy spec) — treated as approved")
    legacy = "status" not in fields
    level = "WARN" if legacy else "ERROR"
    if not legacy and fields["status"] not in STATUSES:
        report.add("ERROR", path, "status {} is not one of {}".format(safe(fields["status"]), ", ".join(STATUSES)))
    touches = fields.get("touches", [])
    if not isinstance(touches, list):
        report.add(level, path, "touches must be a list ([a, b] or one '- item' per line)")
    else:
        for layer in touches:
            if layer not in LAYERS:
                report.add(level, path, "touches {} is not one of {}".format(safe(layer), ", ".join(LAYERS)))
    ids, missing = scenario_ids(body)
    spec["ids"] = set(ids)
    if missing:
        report.add(level, path, "{} scenario(s) without an S<n> ID".format(missing))
    for ident in sorted({i for i in ids if ids.count(i) > 1}):
        report.add(level, path, "scenario ID {} is used more than once".format(ident))
    if not legacy:
        check_amendments(report, path, body, "ERROR")
    return legacy


def check_dependencies(report, specs):
    graph = {}
    legacy = {n for n, s in specs.items() if "status" not in (s["fields"] or {})}
    for name, spec in specs.items():
        deps = (spec["fields"] or {}).get("depends_on", [])
        deps = deps if isinstance(deps, list) else [deps] if deps else []
        graph[name] = []
        for dep in deps:
            target = spec_name(dep)
            if target in specs:
                graph[name].append(target)
            else:
                report.add("WARN" if name in legacy else "ERROR", spec["path"],
                           "depends_on {} names no spec in docs/specs/".format(safe(dep)))
    state = {}

    def visit(node, trail):
        state[node] = "open"
        for nxt in graph[node]:
            if state.get(nxt) == "open":
                cycle = trail[trail.index(nxt):] + [nxt]
                level = "WARN" if set(cycle) <= legacy else "ERROR"
                report.add(level, specs[node]["path"], "dependency cycle: {}".format(" → ".join(safe(n) for n in cycle)))
            elif nxt not in state:
                visit(nxt, trail + [nxt])
        state[node] = "done"

    for node in sorted(graph):
        if node not in state:
            visit(node, [node])


def check_contracts(report, specs, contracts):
    for path in contracts:
        feature = os.path.basename(path)[: -len("-contract.md")]
        if feature not in specs:
            report.add("ERROR", path, "contract has no spec {} beside it".format(safe(feature + ".md")))
        text = read(path)
        if text is None:
            report.add("WARN", path, "unreadable, skipped")
            continue
        fields, body = split_frontmatter(text)
        if fields is not None:
            check_amendments(report, path, body, "ERROR")


def check_tasks(report, root, specs):
    # The sprint task block has one reader, shared with `devteam backlog` (ADR-0044): it decides
    # where a task's fields end and which files are sprint files (no symlink, no oversized file).
    from devteam import backlog

    for sprint in backlog.sprint_files(root):
        # Named from the root as given, so a report path never turns into `../../private/var/…`.
        path = os.path.join(root, "docs", "backlog", "sprints", sprint.name)
        if not regular(path):
            continue
        text = backlog.read_text(sprint)
        if text is None:
            report.add("WARN", path, "unreadable, skipped")
            continue
        for task in backlog.parse(text)["tasks"]:
            linked = []
            for ref in task["spec_refs"]:
                if not contained(root, repo_file(root, ref)):
                    report.add("ERROR", path, "{} links {}, which does not exist".format(safe(task["id"]), safe(ref)))
                elif not ref.endswith("-contract.md"):
                    linked.append(spec_name(ref))
            if not task["covers"] or not linked:
                continue
            known = set().union(*(specs.get(n, {}).get("ids", set()) for n in linked))
            for ident in task["covers"]:
                if ident not in known:
                    report.add("ERROR", path, "{} covers {}, which {} does not define".format(
                        safe(task["id"]), ident, ", ".join(safe(n + ".md") for n in linked)))


def contracts_for(root, task, linked):
    """The task's contracts: the ones it links plus each linked spec's, in the `specs` doc."""
    paths = [repo_file(root, ref) for ref in task["spec_refs"] if ref.endswith("-contract.md")]
    specs_dir = layout_dir(root, "specs")
    for name in linked if specs_dir else []:
        beside = os.path.normpath(os.path.join(specs_dir, name + "-contract.md"))
        if beside not in paths:
            paths.append(beside)
    return [p for p in paths if contained(root, p)]


def state_reasons(root, screens, feature, rows, label):
    """Why the ``(state, png, status)`` rows of one flow or screen are not all approved with a PNG."""
    reasons = []
    for state, cell, status in rows:
        png = screen_png(root, screens, feature, cell)
        if status.lower() != "approved":
            reasons.append("state {} of {} is not approved".format(safe(state), label))
        elif png is None:
            reasons.append("state {} of {} names no PNG inside the design-screens {}/ folder".format(
                safe(state), label, safe(feature)))
        elif not contained(root, png):
            reasons.append("state {} of {} is approved but {} does not exist".format(
                safe(state), label, safe(os.path.relpath(png, root), 200)))
    return reasons


def pin_reasons(root, protos, feature, text):
    """Why a flow has no usable prototype pin: absent, malformed, or naming a folder that is not there."""
    label = safe(feature)
    pin = design_flows.flow_pin(text)
    if pin is None:
        return ["screen flow of {} has no prototype: pin (doc-flow § Canonical Version)".format(label)]
    parts = design_flows.valid_pin(pin)
    if parts is None:
        return ["screen flow of {} has prototype: {}, which is not <feature>/<YYYY-MM-DD>".format(
            label, safe(pin if isinstance(pin, str) else ", ".join(pin), 80))]
    folder = os.path.join(protos, *parts) if protos else None
    if not design_flows.contained_dir(root, folder):
        return ["screen flow of {} pins {}, but the design-prototypes doc has no {} folder".format(
            label, safe(pin), safe("/".join(parts)))]
    return []


def design_reasons(root, task, linked, specs):
    """The design rows of the Definition of Ready (doc-flow § Definition of Ready, ADR-0117).

    A task lists its screens in `**Screens**:`. Absent, the whole flow of each frontend spec it links is
    checked as before and the missing field is reported; `none — <reason>` skips the design checks; IDs
    restrict the state check to those screens and add the unknown-screen, pin and open-gap checks.
    """
    flows, screens, protos = (layout_dir(root, k) for k in ("design-flows", "design-screens", "design-prototypes"))
    frontend = []
    for name in linked:
        touches = ((specs.get(name) or {}).get("fields") or {}).get("touches", [])
        if isinstance(touches, list) and "frontend" in touches:
            frontend.append(name)
    ids, none_reason, invalid = design_flows.parse_task_screens(task.get("screens"))
    if none_reason is not None:
        return []
    reasons = []
    if frontend and task.get("screens") is None:
        reasons.append("frontend task has no **Screens**: field (screen IDs, or 'none — <reason>')")
    for token in invalid:
        reasons.append("**Screens**: {} is not a <feature>/<screen> ID".format(safe(token, 80)))
    listed = {}
    for ident in ids or []:
        listed.setdefault(design_flows.feature_of(ident), []).append(ident)
    for feature in frontend + [f for f in listed if f not in frontend]:
        label = safe(feature)
        flow = os.path.join(flows, feature + ".md") if flows else None
        text = read(flow) if contained(root, flow) else None
        if text is None:
            where = safe(os.path.relpath(flow, root), 200) if flow else "(no design-flows doc)"
            reasons.append(("spec {} touches frontend but has no screen flow {}" if feature in frontend
                            else "screens of {} are listed but there is no screen flow {}").format(label, where))
            continue
        reasons.extend(pin_reasons(root, protos, feature, text))
        if feature not in listed:
            if task.get("screens") is not None:
                continue
            rows, error = state_rows(text)
            if error:
                reasons.append("screen flow of {} {}".format(label, error))
            reasons.extend(state_reasons(root, screens, feature, rows or [], label))
            continue
        by_id = {s["id"]: s for s in design_flows.screen_sections(text) if s["id"]}
        for ident in listed[feature]:
            section = by_id.get(ident)
            if section is None:
                reasons.append("screen {} is not a **Screen ID:** in the flow of {}".format(safe(ident), label))
                continue
            rows, error = state_rows(section["body"])
            if error:
                reasons.append("screen {} {}".format(safe(ident), error))
            reasons.extend(state_reasons(root, screens, feature, rows or [], "screen " + safe(ident)))
    gap_map = read_screen_map(root)
    for gap in design_flows.open_gaps_for(gap_map, ids or []):
        reasons.append("open gap {} in the design-map touches {}".format(
            CONTROL_RE.sub("?", gap["id"])[:20], ", ".join(safe(s) for s in gap["screens"])))
    return reasons


def ready_reasons(root, task, linked, specs):
    reasons = []
    for path in contracts_for(root, task, linked):
        count = len(open_points(read(path) or ""))
        if count:
            reasons.append("contract {} has {} open point(s)".format(safe(os.path.relpath(path, root), 200), count))
    evals = layout_dir(root, "evals")
    reasons.extend(design_reasons(root, task, linked, specs))
    for name in linked:
        fields = (specs.get(name) or {}).get("fields") or {}
        label = safe(name)
        if str(fields.get("ai", "")).lower() == "true":
            text = read(evals) if contained(root, evals) else None
            heading = re.compile(r"^##[ \t]+" + re.escape(name) + r"[ \t]*$", re.M)
            if text is None or not heading.search(text):
                reasons.append("spec {} is ai: true but the evals doc has no ## {} section".format(label, label))
    return reasons


def check_ready(report, root, specs):
    """Definition of Ready for every open sprint task — gated layout only."""
    import docs_root
    from devteam import backlog

    if docs_root.layout(root) != "gated":
        return
    for sprint in backlog.sprint_files(root):
        text = backlog.read_text(sprint)
        if text is None:
            continue
        for task in backlog.parse(text)["tasks"]:
            if task["status"] == "done":
                continue
            linked = [spec_name(r) for r in task["spec_refs"]
                      if not r.endswith("-contract.md") and contained(root, repo_file(root, r))]
            for reason in ready_reasons(root, task, linked, specs):
                report.not_ready(task["id"], reason)


MAX_DRIFT_FILES = 5000


def flow_pins(root, flows):
    """``{feature: (pin, date)}`` for every flow file whose `prototype:` pin is well formed."""
    pins = {}
    if not design_flows.contained_dir(root, flows):
        return pins
    for name in sorted(os.listdir(flows)):
        path = os.path.join(flows, name)
        if not name.endswith(".md") or not contained(root, path):
            continue
        parts = design_flows.valid_pin(design_flows.flow_pin(read(path) or ""))
        if parts:
            pins[name[:-3]] = parts
    return pins


def owner_docs(root):
    """Every Markdown file under the writable owner docs of the layout map, contained, once each."""
    import docs_root

    seen, found = set(), []
    for rel in docs_root.writable_paths(root):
        top = os.path.normpath(os.path.join(root, *rel.strip("/").split("/")))
        if not inside(root, top):
            continue
        if os.path.isdir(top):
            candidates = (os.path.join(base, n) for base, _dirs, names in os.walk(top) for n in sorted(names))
        else:
            candidates = [top]
        for path in candidates:
            real = os.path.realpath(path)
            if path.endswith(".md") and real not in seen and contained(root, path):
                seen.add(real)
                found.append(path)
            if len(found) >= MAX_DRIFT_FILES:
                return found
    return found


def check_design_trace(report, root, specs):
    """Design trace of the gated layout (doc-flow § Canonical Version, § Design Consumption) — WARN only."""
    import docs_root

    if docs_root.layout(root) != "gated":
        return
    flows, protos, screens, specs_dir = (
        layout_dir(root, k) for k in ("design-flows", "design-prototypes", "design-screens", "specs"))
    for name, spec in sorted(specs.items()):
        fields = spec["fields"] or {}
        touches = fields.get("touches", [])
        if fields.get("status") == "approved" and isinstance(touches, list) and "frontend" in touches:
            flow = os.path.join(flows, name + ".md") if flows else None
            if flow and not contained(root, flow):
                report.add("WARN", spec["path"], "approved spec touches frontend but has no screen flow {}".format(
                    safe(os.path.relpath(flow, root), 200)))
    pins = flow_pins(root, flows)
    if pins:
        for path in owner_docs(root):
            text = read(path) or ""
            named = sorted({m.groups() for m in design_flows.PROTOTYPE_PATH_RE.finditer(text)})
            for feature, date in named:
                pin = pins.get(feature)
                if pin and date != pin[1]:
                    report.add("WARN", path, "[DESIGN-DRIFT] names prototype {} but the flow of {} pins {}".format(
                        safe("{}/{}".format(feature, date)), safe(feature), safe("/".join(pin))))
    for folder in (protos, screens):
        if not design_flows.contained_dir(root, folder):
            continue
        for name in sorted(os.listdir(folder)):
            path = os.path.join(folder, name)
            if name.startswith(".") or os.path.islink(path) or not os.path.isdir(path):
                continue
            if specs_dir and not regular(os.path.join(specs_dir, name + ".md")):
                report.add("WARN", path, "design folder has no matching spec {}".format(
                    safe(os.path.relpath(os.path.join(specs_dir, name + ".md"), root), 200)))


def tests_required(root):
    for name in ("CLAUDE.md", "AGENTS.md"):
        path = os.path.join(root, name)
        if regular(path) and re.search(r"TESTS_REQUIRED\s*[:=]\s*no\b", read(path) or ""):
            return False
    return True


def referenced_tokens(root):
    """Tokens in tracked and untracked, non-ignored files outside docs/ and Markdown.

    `git grep` on the worktree reads regular files only and skips symlinks, devices and
    FIFOs, so a link to a device or to a file outside the repository cannot hang the hook
    or widen what it reads. `-I` skips binaries. None when the search itself failed.
    """
    try:
        found = subprocess.run(
            ["git", "-C", root, "grep", "-I", "--untracked", "-hoE", TOKEN_GREP,
             "--", ".", ":!docs/", ":!.dev-team-agents/", ":!*.md"],
            capture_output=True, text=True, timeout=60,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if found.returncode not in (0, 1):
        return None
    return set(TOKEN_RE.findall(found.stdout))


def check_coverage(report, root, specs):
    implemented = {n: s for n, s in specs.items() if (s["fields"] or {}).get("status") == "implemented"}
    if not implemented or not tests_required(root):
        return
    tokens = referenced_tokens(root)
    if tokens is None:
        return
    for name, spec in sorted(implemented.items()):
        uncovered = sorted(i for i in spec["ids"] if (name, i) not in tokens)
        if uncovered:
            report.add("WARN", spec["path"], "implemented, but no test carries [spec:{}#…] for {}".format(
                CONTROL_RE.sub("?", name)[:60], ", ".join(uncovered)))


def main(argv):
    root = os.path.abspath(argv[1] if len(argv) > 1 else ".")
    spec_dir = os.path.join(root, "docs", "specs")
    # A symlinked docs/specs (or parent) that leads out of the repository is not this one's spec layer.
    if not os.path.isdir(spec_dir) or not inside(root, spec_dir):
        return 0
    report = Report(root)
    specs, contracts = load_specs(report, spec_dir)
    for name, spec in specs.items():
        check_spec(report, name, spec)
    check_dependencies(report, specs)
    check_contracts(report, specs, contracts)
    check_tasks(report, root, specs)
    check_ready(report, root, specs)
    check_design_trace(report, root, specs)
    check_coverage(report, root, specs)
    for line in report.lines:
        print(line)
    return 1 if report.errors else 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv))
    except Exception:  # a lint failure is not a spec finding: spec-lint.sh treats 3 as a no-op
        sys.exit(3)
