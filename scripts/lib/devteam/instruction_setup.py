"""The framework text a workflow's project step writes into a new project's instruction files (ADR-0093).

A project the static-site workflow creates has no ``CLAUDE.md`` or ``AGENTS.md``, and an unattended
run never reaches ``/devteam:setup``. This module writes, create-if-absent, what that command would:

* the ``## dev-team-agents`` routing section into the file each bound provider loads (``CLAUDE.md``
  for Claude, ``AGENTS.md`` for opencode and Codex; one section when a link makes them one file);
* the ``pre-compact-auto-summary`` block in every provider's instruction file, and the
  ``commit-rule`` block only in the file Claude loads.

Every byte is rendered by the CLI from the core tree it runs: the routing section from the first
fenced block of ``skills/shared/auto-routing/SKILL.md`` § Instruction-File Template, the two rule
blocks from ``templates/instruction-blocks/``. The values come from the workflow definition's
``setup.routing`` object and are checked against the template's ``KEY: [a|b|c]`` options, never from
a client file or a model. A section or block that is already in a file is never rewritten: after
creation the routing section belongs to ``/devteam:setup`` and marker upgrades to the health check
(ADR-0065).

The writes take the ``instruction-setup`` lock and are atomic. Nothing raises past ``configure`` for a
file problem: each one comes back in ``problems``. A link is followed only when it stays inside the
project (``plugin_instructions.resolve``).
"""

from __future__ import annotations

import hashlib
import re
import stat
from pathlib import Path

from . import jsonio, plugin_instructions as pi
from .errors import DevteamError, EnvError, UsageError
from .lock import store_lock

LOCK_NAME = pi.LOCK_NAME
TEMPLATE_HEADING = "## Instruction-File Template"
ROUTING_SKILL = ("skills", "shared", "auto-routing", "SKILL.md")
BLOCKS_DIR = ("templates", "instruction-blocks")
ROUTING = "routing"
RULE_BLOCKS = ("pre-compact-auto-summary", "commit-rule")
COMPACT_RULE = "pre-compact-auto-summary"
CLAUDE_RULES = frozenset(("commit-rule",))
LEGACY_COMPACT_HEADING = "# Pre-compact Hook — Auto Session Summary"
LEGACY_COMPACT_END = "Do not ask for confirmation. Do not wait for user input. Write and notify immediately."
AGENTS_KEY = "INACTIVE_AGENTS"
EXCLUDED_AGENTS = frozenset(("orchestrator",))

#: Where a packaged CLI (Windows installer, Homebrew, ``install-cli.sh``) carries the few core files
#: this module reads: ``scripts/core`` beside ``scripts/lib``. A packaged CLI has no framework tree
#: around it, and ``scripts/`` is the one directory every installer owns outright.
PACKAGED_CORE = "core"


def _resolve_core_root(core_root=None):
    if core_root is not None:
        return Path(core_root)
    here = Path(__file__).resolve()
    packaged = here.parents[2] / PACKAGED_CORE
    # A source checkout, a core-store tree and a vendored project have no ``scripts/core``: the
    # core root is then ``scripts/lib/devteam`` three levels up.
    return packaged if packaged.is_dir() else here.parents[3]


CORE_ROOT = _resolve_core_root()


def packaged_files(core_root):
    """The files of ``core_root`` a packaged CLI must carry under ``scripts/core``, as POSIX paths.

    Exactly what this module reads: the routing skill, the rule block templates and the roster
    (``agents/*.md``, of which only the names are used). The one list every installer builds from;
    the Homebrew formula and ``install-cli.sh`` mirror it, and ``tests/test_cli_lib_packaging.py``
    fails when they drift.
    """
    root = Path(core_root)
    found = ["/".join(ROUTING_SKILL)]
    found += ["/".join(BLOCKS_DIR + ("{}.md".format(name),)) for name in RULE_BLOCKS]
    found += sorted("agents/{}".format(p.name) for p in (root / "agents").glob("*.md"))
    return found


_PLACEHOLDER = re.compile(r"^([A-Z][A-Z0-9_]*): \[([^\]]*)\]$")
_AGENT_NAME = re.compile(r"^[a-z][a-z0-9-]*$")


class TemplateError(EnvError):
    """The core tree does not hold a template this module needs."""


def block_marker(name):
    return "<!-- dev-team-agents: {} -->".format(name)


def _core(core_root):
    return Path(core_root) if core_root is not None else CORE_ROOT


# ── templates ──────────────────────────────────────────────────────────────────


def routing_template(core_root=None):
    """The routing section template: the first ```markdown fence after the template heading."""
    path = _core(core_root).joinpath(*ROUTING_SKILL)
    try:
        lines = path.read_text(encoding="utf-8").replace("\r\n", "\n").split("\n")
    except (OSError, UnicodeDecodeError) as exc:
        raise TemplateError("cannot read the routing template: {}".format(exc)) from None
    found = False
    body = None
    for line in lines:
        if body is None:
            if line.startswith(TEMPLATE_HEADING):
                found = True
            elif found and line.startswith("```markdown"):
                body = []
            continue
        if line.rstrip() == "```":
            return "\n".join(body)
        body.append(line)
    raise TemplateError("{} holds no fenced template under `{}`".format("/".join(ROUTING_SKILL), TEMPLATE_HEADING))


def block_template(name, core_root=None):
    """One rule block template, exactly as shipped: it starts with its marker line."""
    path = _core(core_root).joinpath(*BLOCKS_DIR, "{}.md".format(name))
    try:
        text = path.read_text(encoding="utf-8").replace("\r\n", "\n")
    except (OSError, UnicodeDecodeError) as exc:
        raise TemplateError("cannot read the {} template: {}".format(name, exc)) from None
    text = text.strip("\n")
    if text.split("\n", 1)[0] != block_marker(name):
        raise TemplateError("the {} template must start with its marker line".format(name))
    return text


def template_options(template):
    """``{KEY: [options]}`` for every ``KEY: [a|b|c]`` line; a literal ``KEY: value`` line is not one."""
    found = {}
    for line in template.split("\n"):
        match = _PLACEHOLDER.match(line)
        if match:
            found[match.group(1)] = match.group(2).split("|")
    return found


def known_agents(core_root=None):
    """Agent names the roster knows (``agents/<name>.md``), without the orchestrator."""
    directory = _core(core_root) / "agents"
    try:
        names = {p.stem for p in directory.glob("*.md")}
    except OSError:
        return set()
    return names - EXCLUDED_AGENTS


# ── values ─────────────────────────────────────────────────────────────────────


def _agent_list(value, core_root):
    """``(names, problem)``: ``none`` is an empty list."""
    if value.strip() == "none":
        return [], None
    names = [part.strip() for part in value.split(",")]
    if not names or not all(_AGENT_NAME.match(n) for n in names):
        return [], "{} must be `none` or comma-separated agent names".format(AGENTS_KEY)
    unknown = sorted(n for n in set(names) if n not in known_agents(core_root))
    if unknown:
        return [], "{} names unknown agents: {}".format(AGENTS_KEY, ", ".join(unknown))
    return names, None


def validate_routing(values, template, core_root=None):
    """Problem strings for ``values`` against ``template``; an empty list means it can be rendered."""
    if not isinstance(values, dict) or not all(isinstance(k, str) and isinstance(v, str) for k, v in values.items()):
        return ["the routing values must be an object of string values"]
    options = template_options(template)
    problems = []
    for key in sorted(set(values) - set(options)):
        problems.append("unknown key {}".format(key))
    for key in sorted(options):
        if key not in values:
            problems.append("missing key {}".format(key))
        elif key == AGENTS_KEY:
            problem = _agent_list(values[key], core_root)[1]
            if problem:
                problems.append(problem)
        elif values[key] not in options[key]:
            problems.append("{} must be one of: {}".format(key, ", ".join(options[key])))
    return problems


def render_routing(values, template):
    """The template with each ``KEY: [a|b]`` line replaced by ``KEY: value``."""
    lines = []
    for line in template.split("\n"):
        match = _PLACEHOLDER.match(line)
        if match:
            if match.group(1) not in values:
                raise UsageError("no value for {}".format(match.group(1)))
            value = values[match.group(1)]
            if match.group(1) == AGENTS_KEY:
                value = ",".join(part.strip() for part in value.split(","))
            line = "{}: {}".format(match.group(1), value)
        lines.append(line)
    text = "\n".join(lines)
    if any(_PLACEHOLDER.match(line) for line in text.split("\n")):
        raise UsageError("the rendered routing section still holds a placeholder")
    return text


# ── one file ───────────────────────────────────────────────────────────────────


def _has_marker(lines, marker):
    return any(not code and pi.line_text(line) == marker for line, code in zip(lines, pi.code_flags(lines)))


#: ``(name, line count, sha256)`` of each earlier shipped text of a rule block.
SUPERSEDED_BLOCKS = (
    (COMPACT_RULE, 20, "6ccb5f536ca417a6bf51ed9aba5b01b24feb8a7769814549527dd21fb34f2833"),
    ("commit-rule", 8, "bbaa2e9e2707aaba845da81ef85a5208e449464a2b508d7704e590333d88cf4a"),
)


#: ``(line count, sha256)`` of each text of the compact rule an earlier release wrote, marker line through
#: the ``LEGACY_COMPACT_END`` line: the ``scripts/install.sh`` heredoc (``.dev-team-agents/user-data`` and
#: ``.claude/user-data`` paths) and the template before the checkpoint rule (``memory-dir`` path).
LEGACY_COMPACT_BLOCKS = (
    (21, "f97a12dda496e462bf05e9614275858b3447c503f35a980e1717b2a3145fb8dc"),
    (21, "a17188bf7b8f0345e18799e46430a7a6a0acd0c5991af347aadf199c8d37f7d8"),
    (21, "9084a18a1a7e6ae828ddc2a83d45bcf661a080300de5323c35f70237db3de0f0"),
)


def digest_lines(lines):
    """The sha256 of ``lines`` (no line endings) joined by LF, as ``SUPERSEDED_BLOCKS`` and
    ``LEGACY_COMPACT_BLOCKS`` record it."""
    return hashlib.sha256("\n".join(lines).encode("utf-8")).hexdigest()


def _legacy_compact_span(text, marker):
    """``(start, end)`` offsets of the legacy compact rule in ``text``, or ``None``.

    The rule is a whole-line marker outside a code fence, the legacy heading on the next line, and
    everything through the ``LEGACY_COMPACT_END`` line, and only when those lines read exactly as a
    release shipped them (line endings aside). Any other marker line is skipped and scanning goes on;
    text that matches no shipped digest is the project's and is not a match.
    """
    lines = re.findall(r"[^\n]*\n|[^\n]+", text)
    offsets = [0]
    for line in lines:
        offsets.append(offsets[-1] + len(line))
    for index, (line, code) in enumerate(zip(lines, pi.code_flags(lines))):
        if code or pi.line_text(line) != marker:
            continue
        for count, digest in LEGACY_COMPACT_BLOCKS:
            span = [pi.line_text(x) for x in lines[index:index + count]]
            if (len(span) == count and span[1] == LEGACY_COMPACT_HEADING and span[-1] == LEGACY_COMPACT_END
                    and digest_lines(span) == digest):
                return offsets[index], offsets[index + count - 1] + len(span[-1])
    return None


def _has_legacy_heading(text, marker):
    """Whether a whole-line marker outside a code fence is followed at once by the legacy heading."""
    lines = re.findall(r"[^\n]*\n|[^\n]+", text)
    return any(
        not code and pi.line_text(line) == marker and index + 1 < len(lines)
        and pi.line_text(lines[index + 1]) == LEGACY_COMPACT_HEADING
        for index, (line, code) in enumerate(zip(lines, pi.code_flags(lines)))
    )


def _upgrade_unedited(text, templates):
    """``text`` with each rule block that still reads exactly as an earlier release shipped it replaced
    by the current template. A block the project edited matches no digest and is left as it is."""
    lines = text.splitlines(keepends=True)
    for name, count, digest in SUPERSEDED_BLOCKS:
        template = templates / "{}.md".format(name)
        if not template.is_file():
            continue
        for start, code in enumerate(pi.code_flags(lines)):
            old = [pi.line_text(x) for x in lines[start:start + count]]
            if code or digest_lines(old) != digest:
                continue
            newline = lines[start][len(old[0]):] or "\n"
            new = [x + newline for x in template.read_text(encoding="utf-8").strip("\n").splitlines()]
            last = lines[start + count - 1]
            if last == pi.line_text(last):
                new[-1] = pi.line_text(new[-1])
            lines[start:start + count] = new
            break
    return "".join(lines)


def sync_compact_rule(project_root, path, template_path):
    """Install the canonical compact rule, replacing only unedited shipped blocks.

    Returns ``kept-legacy`` for an edited legacy block left as it is, ``preserved`` for a current or
    overridden one.
    """
    path = Path(path)
    template = Path(template_path).read_text(encoding="utf-8").rstrip("\n")
    marker = block_marker(COMPACT_RULE)
    if path.is_symlink():
        return "rejected"
    before = pi.file_stamp(path)
    try:
        # Bytes, not read_text: universal-newline reading would turn a CRLF file into LF.
        raw = path.read_bytes().decode("utf-8") if before is not None else ""
    except UnicodeDecodeError:
        return "not-utf8"
    bom, text = pi.split_bom(raw)
    if marker not in text:
        updated, result = pi.append_block(text, template, pi.line_ending(text)), "inserted"
    else:
        span = _legacy_compact_span(text, marker)
        if span is None:
            updated = _upgrade_unedited(text, Path(template_path).parent)
            if updated == text:
                return "kept-legacy" if _has_legacy_heading(text, marker) else "preserved"
            result = "migrated"
        else:
            start, end = span
            newline = pi.ending_of(text[start:text.find("\n", start) + 1]) or pi.line_ending(text)
            rest = text[end:] or newline
            updated, result = text[:start] + newline.join(template.split("\n")) + rest, "migrated"
    from .bind import require_inside

    require_inside(path, project_root, what="instruction file")
    if pi.file_stamp(path) != before:
        return "changed"
    mode = jsonio.PROJECT_FILE_MODE if before is None else stat.S_IMODE(path.stat().st_mode)
    jsonio.write_bytes_atomic(path, (bom + updated).encode("utf-8"), mode=mode, dir_mode=None)
    return result


def ensure_compact_rules(project_root, providers, core_root=None):
    """Ensure each bound provider receives the canonical compact rule without replacing overrides."""
    root = Path(project_root)
    template = _resolve_core_root(core_root).joinpath(*BLOCKS_DIR, COMPACT_RULE + ".md")
    result = {"written": [], "skipped": [], "problems": []}
    with store_lock(LOCK_NAME):
        for path, rel, _targets, error in pi.files_for(root, set(providers)):
            if error:
                result["problems"].append({"path": rel, "error": error})
                continue
            try:
                action = sync_compact_rule(root, path, template)
            except (OSError, DevteamError) as exc:
                result["problems"].append({"path": rel, "error": str(exc)})
                continue
            if action in ("inserted", "migrated"):
                result["written"].append({"path": rel, "action": action})
            elif action == "not-utf8":
                result["problems"].append({"path": rel, "error": pi.NOT_UTF8})
            elif action in ("rejected", "changed"):
                result["problems"].append({"path": rel, "error": action})
            else:
                result["skipped"].append({"path": rel, "reason": action})
    return result


def _configure_file(project_root, path, rel, wanted_rules, section, blocks):
    """``(added, problem)`` for one file: the block names appended, or why nothing was."""
    before = pi.file_stamp(path)
    try:
        # Bytes, not read_text: universal-newline reading would turn a CRLF file into LF.
        raw = path.read_bytes().decode("utf-8") if before is not None else ""
    except UnicodeDecodeError:
        return [], {"path": rel, "error": pi.NOT_UTF8}
    except OSError as exc:
        return [], {"path": rel, "error": "cannot be read as text; left as it is ({})".format(exc)}
    bom, body = pi.split_bom(raw)
    newline = pi.line_ending(body)
    lines = body.splitlines(keepends=True)
    chunks = []
    if pi.section_span(lines) is None:
        chunks.append((ROUTING, section))
    chunks.extend(
        (name, text) for name, text in blocks
        if name in wanted_rules and not _has_marker(lines, block_marker(name))
    )
    if not chunks:
        return [], None
    if pi.code_fences(lines)[1]:
        return [], {"path": rel, "error": "ends inside an unclosed ``` code block; left as it is"}
    for _name, text in chunks:
        body = pi.append_block(body, text, newline)
    from .bind import require_inside

    require_inside(path, project_root, what="instruction file")
    if pi.file_stamp(path) != before:
        return [], {"path": rel, "error": "changed while devteam was updating it; left as it is"}
    mode = jsonio.PROJECT_FILE_MODE if before is None else stat.S_IMODE(path.stat().st_mode)
    jsonio.write_bytes_atomic(path, (bom + body).encode("utf-8"), mode=mode, dir_mode=None)
    return [name for name, _text in chunks], None


# ── public entry point ─────────────────────────────────────────────────────────


def configure(project_root, providers, values, core_root=None):
    """Write the routing section and the rule blocks that are missing from the bound providers' files.

    Returns ``{"written": [{"path", "blocks"}], "skipped": [{"path", "reason"}], "problems":
    [{"path", "error"}]}``. Raises ``DevteamError`` only when ``values`` or a template cannot be used.
    """
    template = routing_template(core_root)
    problems = validate_routing(values, template, core_root)
    if problems:
        raise UsageError("the routing values are not valid: {}".format("; ".join(problems)))
    section = render_routing(values, template)
    blocks = [(name, block_template(name, core_root)) for name in RULE_BLOCKS]
    selected = set(providers)
    result = {"written": [], "skipped": [], "problems": []}
    with store_lock(LOCK_NAME):
        for path, rel, targets, error in pi.files_for(project_root, selected):
            if error:
                result["problems"].append({"path": rel, "error": error})
                continue
            try:
                wanted_rules = {COMPACT_RULE}
                if "claude" in targets:
                    wanted_rules.update(CLAUDE_RULES)
                added, problem = _configure_file(project_root, path, rel, wanted_rules, section, blocks)
            except (OSError, DevteamError) as exc:
                added, problem = [], {"path": rel, "error": getattr(exc, "message", None) or str(exc)}
            if problem:
                result["problems"].append(problem)
            elif added:
                result["written"].append({"path": rel, "blocks": added})
            else:
                result["skipped"].append({"path": rel, "reason": "already holds the dev-team-agents settings"})
    return result
