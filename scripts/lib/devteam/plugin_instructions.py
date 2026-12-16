"""The instruction text plugins declare, written into every bound provider's instruction file (ADR-0083).

A plugin manifest may name one Markdown file in ``instructions``. While the plugin is enabled in a
project, this module keeps that text in the instruction file each bound provider loads on every
turn — ``CLAUDE.md`` for Claude, ``AGENTS.md`` for opencode and Codex — between two marker lines:

    <!-- devteam:plugin <name> -->
    ...the plugin's text...
    <!-- /devteam:plugin <name> -->

Only the text between a plugin's own markers is ours. Everything else in the file is the
project's and is never rewritten, line endings and a BOM included; a new block takes the file's line
ending, and terminates a file that had no final newline. There is one narrow exception: when a plugin that replaced a retired
one (``plugins.RETIRED``) is enabled, the retired plugin's config line (``GRAPHIFY: enabled`` or
``GRAPHIFY: disabled``) is dropped from the ``## dev-team-agents`` section, the only section devteam
writes, and the retired plugin's settings file is moved to quarantine. Nothing is deleted.

A start marker with no end marker means a hand edit: the file is reported and left as it is. The
writes take the ``plugin-instructions`` lock and are atomic. Nothing raises past the public functions
for a file problem: each one comes back in ``problems`` and the caller decides what to say. A link
is followed only when it stays inside the project; a file devteam created for a block alone is left
behind, holding an empty line, when the block goes (as ``plugin_mcp`` leaves its emptied files).
"""

from __future__ import annotations

import os
import re
import stat
from pathlib import Path

from . import jsonio, plugins as plugins_module
from .errors import DevteamError
from .lock import store_lock
from .providers import ALL_PROVIDERS

#: One entry per provider in ``ALL_PROVIDERS``; a test fails when a provider has none.
FILES = {"claude": "CLAUDE.md", "opencode": "AGENTS.md", "codex": "AGENTS.md"}

LOCK_NAME = "plugin-instructions"
SECTION_HEADING = "## dev-team-agents"
RETIRED_GROUP = "retired-plugins"
#: An instruction file in another encoding is the project's to convert: it is never decoded with
#: replacement characters or re-encoded, so it is reported and left as it is.
NOT_UTF8 = "is not valid UTF-8; left as it is — save it as UTF-8, then run `devteam sync`"


def start_marker(name):
    return "<!-- devteam:plugin {} -->".format(name)


def end_marker(name):
    return "<!-- /devteam:plugin {} -->".format(name)


class UnterminatedBlock(ValueError):
    """A plugin's start marker has no end marker: the file was edited by hand."""


class DuplicateBlock(ValueError):
    """A plugin's block appears twice (a copy-paste or a merge): which one is ours is unknown."""


# ── what the plugins declare ───────────────────────────────────────────────────


def declared(plugins):
    """``{name: plugin}`` for every shipped plugin that declares instructions, enabled or not."""
    return {name: plugin for name, plugin in plugins.items() if plugin.manifest.get("instructions")}


def enabled_names(project_root, plugins):
    found = set()
    for plugin in plugins.values():
        try:
            enabled = plugins_module.effective_settings(project_root, plugin)["enabled"]
            if enabled:
                found.add(plugin.name)
        except Exception:  # an unreadable settings file reads as disabled; doctor reports it
            continue
    return found


def instruction_text(plugin):
    """The plugin's instruction text, stripped. Raises ``ValueError`` when it cannot be used."""
    base = os.path.realpath(str(plugin.dir))
    path = os.path.realpath(os.path.join(base, plugin.manifest["instructions"]))
    if not path.startswith(base + os.sep):
        raise ValueError("instructions file escapes the plugin directory")
    try:
        raw = Path(path).read_bytes()
    except OSError as exc:
        raise ValueError("instructions file unreadable: {}".format(exc))
    if len(raw) > plugins_module.INSTRUCTIONS_MAX_BYTES:
        raise ValueError("instructions file is over {} bytes".format(plugins_module.INSTRUCTIONS_MAX_BYTES))
    try:
        text = raw.decode("utf-8").replace("\r\n", "\n").strip()
    except UnicodeDecodeError:
        raise ValueError("instructions file is not UTF-8")
    if "<!-- devteam:plugin" in text or "<!-- /devteam:plugin" in text:
        raise ValueError("instructions file must not contain devteam:plugin markers")
    return text


# ── one file ───────────────────────────────────────────────────────────────────


def line_text(line):
    """A line without its line ending."""
    return line.rstrip("\r\n")


def ending_of(line):
    """The line ending ``line`` carries, ``""`` for a last line without one."""
    if line.endswith("\r\n"):
        return "\r\n"
    return "\n" if line.endswith("\n") else ""


def _unterminate(line):
    ending = ending_of(line)
    return line[:len(line) - len(ending)]


BOM = "\ufeff"


def split_bom(raw):
    """``(bom, text)``: a marker or heading on the first line is found only without the BOM."""
    return (BOM, raw[1:]) if raw.startswith(BOM) else ("", raw)


def append_block(text, block, newline):
    """``text``, byte for byte, then a blank line and ``block`` in ``newline``.

    ``block`` is LF-separated with no final newline. Its last line is always terminated, so text a
    person appends later (``echo note >> CLAUDE.md``) cannot join an end marker; a file that had no
    final newline therefore keeps one after the block is removed.
    """
    body = newline.join(block.split("\n")) + newline
    if not text:
        return body
    return text + (newline if text.endswith("\n") else newline + newline) + body


def append_to_file(path, block):
    """Append ``block`` to the file at ``path`` as ``append_block`` does, without rewriting it.

    For the shell installers. A missing file is created.
    """
    try:
        with open(path, "rb") as handle:
            text = split_bom(handle.read().decode("utf-8"))[1]
    except FileNotFoundError:
        text = ""
    added = append_block(text, block.strip("\n"), line_ending(text))[len(text):]
    with open(path, "ab") as handle:
        handle.write(added.encode("utf-8"))


_FENCE_RE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")


def code_fences(lines):
    """``(flags, open)``: one flag per line, True inside a fenced code block (fence lines
    included), and whether the file ends inside one. CommonMark rules: at most three spaces of
    indentation, and a closing fence of the same character, at least as long, with nothing after.

    Markers quoted in a project's own code example are text, never a block of ours.
    """
    flags, fence = [], None
    for line in lines:
        match = _FENCE_RE.match(line_text(line))
        if fence is None:
            if match and not (match.group(1)[0] == "`" and "`" in match.group(2)):
                fence = match.group(1)
                flags.append(True)
            else:
                flags.append(False)
            continue
        flags.append(True)
        if (match and match.group(1)[0] == fence[0] and len(match.group(1)) >= len(fence)
                and not match.group(2).strip()):
            fence = None
    return flags, fence is not None


def code_flags(lines):
    return code_fences(lines)[0]


def _find_block(lines, name):
    """``(start, end)`` line indexes of the plugin's block (end inclusive), or ``None``.

    A marker counts only as a whole line at column 0 and outside a fenced code block, which is
    exactly how this module writes it.
    """
    start_line, end_line = start_marker(name), end_marker(name)
    start, span = None, None
    for index, (line, code) in enumerate(zip(lines, code_flags(lines))):
        if code:
            continue
        text = line_text(line)
        if span is None and start is None and text == start_line:
            start = index
        elif span is None and start is not None and text == end_line:
            span = (start, index)
        elif span is not None and text == start_line:
            raise DuplicateBlock(name)
    if span is None and start is not None:
        raise UnterminatedBlock(name)
    return span


def _block_lines(name, text, newline):
    return [line + newline for line in [start_marker(name)] + text.split("\n") + [end_marker(name)]]


def _drop_block(lines, span):
    start, end = span
    # Take the blank line the append put before the block with it. The line before that keeps its
    # ending: taking it too would eat a bare `\r` of the project's that had joined our newline.
    if start > 0 and not line_text(lines[start - 1]).strip():
        start -= 1
    return lines[:start] + lines[end + 1:]


def section_span(lines):
    """``(start, end)`` of the ``## dev-team-agents`` section (end exclusive), or ``None``."""
    code = code_flags(lines)
    for index, line in enumerate(lines):
        if not code[index] and line_text(line).rstrip() == SECTION_HEADING:
            for stop in range(index + 1, len(lines)):
                text = line_text(lines[stop])
                if not code[stop] and (text.startswith("# ") or text.startswith("## ")
                                       or text.startswith("<!-- dev-team-agents:")
                                       or text.startswith("<!-- devteam:plugin")):
                    return index, stop
            return index, len(lines)
    return None


def retired_key(name):
    """The routing-section config key a retired plugin left: ``graphify`` → ``GRAPHIFY``."""
    return name.upper().replace("-", "_")


def _drop_retired_keys(lines, keys):
    span = section_span(lines)
    if span is None or not keys:
        return lines, []
    start, stop = span
    pattern = re.compile(r"^({}):\s*(enabled|disabled)\s*$".format("|".join(re.escape(k) for k in keys)))
    code = code_flags(lines)
    kept, dropped = [], []
    for index, line in enumerate(lines):
        match = pattern.match(line_text(line).strip()) if start < index < stop and not code[index] else None
        if match:
            dropped.append(match.group(1))
        else:
            kept.append(line)
    if dropped and kept and not lines[-1].endswith(("\n", "\r")):
        kept[-1] = _unterminate(kept[-1])
    return kept, dropped


def _block_error(exc, name):
    if isinstance(exc, DuplicateBlock):
        return "the {} block appears more than once; left as it is — keep one copy by hand".format(name)
    return "the {} line has no matching {} line; left as it is — restore the end marker or remove the " \
        "block by hand".format(start_marker(name), end_marker(name))


def line_ending(raw):
    """The ending new lines get: CRLF when most of the file uses it. Existing lines keep theirs."""
    if not raw:
        return "\n"
    return "\r\n" if raw.count("\r\n") * 2 > raw.count("\n") else "\n"


def resolve(project_root, rel):
    """``(path, shown, error)``: the file to edit, following a link only when it stays in the project.

    ``CLAUDE.md -> AGENTS.md`` is a common setup: the target is edited and the link kept. A link
    out of the project, or to nothing, is never followed: replacing it would copy whatever it
    points at into a file every agent reads.
    """
    path = Path(project_root) / rel
    if not path.is_symlink():
        return path, rel, None
    root = os.path.realpath(str(project_root))
    target = os.path.realpath(str(path))
    if not target.startswith(root + os.sep):
        return None, rel, "is a symbolic link out of the project; left as it is"
    if not os.path.isfile(target):
        return None, rel, "is a symbolic link to a missing file; left as it is"
    shown = os.path.relpath(target, root).replace(os.sep, "/")
    if not shown.lower().endswith(".md") or shown.split("/")[0] == ".git":
        # Only another instruction file is followed: a link to `.env` or `.git/config` would
        # get a Markdown block appended to a file that is not one.
        return None, rel, "is a symbolic link to {}, not a Markdown file; left as it is".format(shown)
    return Path(target), os.path.relpath(target, root).replace(os.sep, "/"), None


def file_stamp(path):
    try:
        info = path.stat()
    except FileNotFoundError:
        return None
    return info.st_mtime_ns, info.st_size


def _reconcile_file(project_root, path, rel, texts, managed, keys):
    """Make ``path`` hold exactly the blocks in ``texts`` among ``managed``; drop ``keys`` lines."""
    before = file_stamp(path)
    try:
        # Bytes, not read_text: universal-newline reading would turn a CRLF file into LF.
        raw = path.read_bytes().decode("utf-8") if before is not None else None
    except UnicodeDecodeError:
        return [], [{"file": rel, "error": NOT_UTF8}]
    except OSError as exc:
        return [], [{"file": rel, "error": str(exc)}]
    if raw is None and not texts:
        return [], []
    bom, text = split_bom(raw or "")
    newline = line_ending(text)
    lines = text.splitlines(keepends=True)
    changes, problems = [], []
    for name in sorted(managed):
        try:
            span = _find_block(lines, name)
        except (UnterminatedBlock, DuplicateBlock) as exc:
            problems.append({"file": rel, "error": _block_error(exc, name)})
            return [], problems
        if name in texts:
            if span is None and code_fences(lines)[1]:
                # Appended after an unclosed fence, the block would be invisible to the next run,
                # which would append another one.
                problems.append({"file": rel, "error": "ends inside an unclosed ``` code block; left as it "
                                 "is — close the code block, then run `devteam sync`"})
                return [], problems
            if span is None:
                block = "\n".join([start_marker(name), texts[name], end_marker(name)])
                lines = append_block("".join(lines), block, newline).splitlines(keepends=True)
                changes.append({"file": rel, "plugin": name, "action": "added"})
            elif [line_text(x) for x in lines[span[0]:span[1] + 1]] != [
                    line_text(x) for x in _block_lines(name, texts[name], "\n")]:
                ending = ending_of(lines[span[0]]) or newline
                block = _block_lines(name, texts[name], ending)
                block[-1] = line_text(block[-1]) + (ending_of(lines[span[1]]) or ending)
                lines = lines[:span[0]] + block + lines[span[1] + 1:]
                changes.append({"file": rel, "plugin": name, "action": "updated"})
        elif span is not None:
            lines = _drop_block(lines, span)
            changes.append({"file": rel, "plugin": name, "action": "removed"})
    lines, dropped = _drop_retired_keys(lines, keys)
    changes.extend({"file": rel, "key": key, "action": "retired key removed"} for key in dropped)
    if not changes:
        return [], problems
    from .bind import require_inside  # bind imports this module; a top-level import would cycle

    require_inside(path, project_root, what="instruction file")
    if file_stamp(path) != before:
        # Someone wrote the file while it was being read: writing now would drop their edit.
        return [], problems + [{"file": rel, "error": "changed while devteam was updating it; left as it is — "
                                "run `devteam sync` again"}]
    mode = jsonio.PROJECT_FILE_MODE if before is None else stat.S_IMODE(path.stat().st_mode)
    jsonio.write_bytes_atomic(path, (bom + "".join(lines)).encode("utf-8"), mode=mode, dir_mode=None)
    return changes, problems


# ── retired plugins ────────────────────────────────────────────────────────────


def _replaced(enabled):
    """Retired plugin names whose replacement is enabled."""
    return sorted(old for old, new in plugins_module.RETIRED.items() if new and new in enabled)


def _quarantine_settings(project_root, project_id, names):
    """Move the settings files of ``names`` into quarantine: ``(moved, problems)``."""
    from . import quarantine
    from .bind import require_inside

    moved, problems = [], []
    for name in names:
        rel = plugins_module.settings_rel(name)
        path = Path(project_root) / rel
        if not (path.exists() or path.is_symlink()):
            continue
        try:
            if path.is_symlink():
                raise OSError("is a symbolic link; move it by hand")
            require_inside(path, project_root, what="retired plugin settings")
            destination = quarantine.move(path, project_id, group=RETIRED_GROUP)
        except (OSError, DevteamError) as exc:
            problems.append({"file": rel, "error": getattr(exc, "message", None) or str(exc)})
            continue
        if destination is not None:
            moved.append({"plugin": name, "file": rel, "to": str(destination)})
    return moved, problems


# ── public entry points ────────────────────────────────────────────────────────


def files_for(project_root, selected):
    """``[(path, shown, providers, error)]`` for the bound providers, one per real file.

    Grouped by the resolved file, so ``CLAUDE.md -> AGENTS.md`` gets one block, not two.
    """
    grouped = {}
    for provider in ALL_PROVIDERS:
        if provider not in selected:
            continue
        path, shown, error = resolve(project_root, FILES[provider])
        key = os.path.realpath(str(path)) if path is not None else "!" + FILES[provider]
        entry = grouped.setdefault(key, [path, shown, [], error])
        entry[2].append(provider)
    return [tuple(entry) for entry in grouped.values()]


def reconcile(project_root, selected, plugins, project_id=None, want=None):
    """Make each bound provider's instruction file hold exactly the enabled plugins' blocks.

    ``want`` overrides the enabled set (``set()`` on unbind, which also skips the retired-plugin
    cleanup). With ``project_id``, the settings files of retired plugins whose replacement is
    enabled are moved to quarantine. Returns ``{"changes", "problems", "retired"}``; each change
    and problem carries ``providers``.
    """
    result = {"changes": [], "problems": [], "retired": []}
    managed = declared(plugins)
    unbinding = want is not None
    enabled = set(want) if unbinding else enabled_names(project_root, plugins)
    replaced = [] if unbinding else _replaced(enabled)
    if not managed and not replaced:
        return result
    texts = {}
    for name in sorted(set(managed) & enabled):
        try:
            texts[name] = instruction_text(managed[name])
        except ValueError as exc:
            result["problems"].append({"file": managed[name].manifest["instructions"], "providers": [],
                                       "error": "plugin '{}': {}".format(name, exc)})
    # A plugin whose text could not be read keeps whatever block it has: only the problem is new.
    managed = {name: plugin for name, plugin in managed.items() if name in texts or name not in enabled}
    keys = [retired_key(name) for name in replaced]
    with store_lock(LOCK_NAME):
        for path, rel, providers, error in files_for(project_root, selected):
            if error:
                if texts or keys:
                    result["problems"].append({"file": rel, "error": error, "providers": providers})
                continue
            try:
                done, failed = _reconcile_file(project_root, path, rel, texts, managed, keys)
            except (OSError, DevteamError) as exc:
                done, failed = [], [{"file": rel, "error": getattr(exc, "message", None) or str(exc)}]
            result["changes"].extend(dict(item, providers=providers) for item in done)
            result["problems"].extend(dict(item, providers=providers) for item in failed)
        if project_id and replaced:
            moved, failed = _quarantine_settings(project_root, project_id, replaced)
            result["retired"].extend(moved)
            result["problems"].extend(dict(item, providers=[]) for item in failed)
    return result


def remove_all(project_root, selected, plugins):
    """Take every plugin block out of the bound providers' instruction files (unbind)."""
    return reconcile(project_root, selected, plugins, want=set())


def missing(project_root, selected, plugins):
    """``[{file, providers, plugin, state}]`` for enabled plugins whose block a bound file does not hold
    as written: ``state`` is ``absent``, ``stale`` (other text), ``unterminated``, ``duplicate``,
    ``unclosed-fence`` or ``not-utf8``. The first two are what ``devteam sync`` fixes; the rest need a
    hand edit.
    """
    managed = declared(plugins)
    enabled = set(managed) & enabled_names(project_root, plugins)
    texts = {}
    for name in enabled:
        try:
            texts[name] = instruction_text(managed[name])
        except ValueError:
            continue
    found = []
    for path, rel, providers, error in files_for(project_root, selected):
        if error:
            continue
        try:
            raw = path.read_bytes().decode("utf-8")
        except UnicodeDecodeError:
            found.extend({"file": rel, "providers": providers, "plugin": name, "state": "not-utf8"}
                         for name in sorted(texts))
            continue
        except OSError:
            raw = ""
        lines = split_bom(raw)[1].splitlines(keepends=True)
        for name in sorted(texts):
            try:
                span = _find_block(lines, name)
            except UnterminatedBlock:
                state = "unterminated"
            except DuplicateBlock:
                state = "duplicate"
            else:
                if span is None:
                    state = "unclosed-fence" if code_fences(lines)[1] else "absent"
                elif [line_text(x) for x in lines[span[0]:span[1] + 1]] != [
                        line_text(x) for x in _block_lines(name, texts[name], "\n")]:
                    state = "stale"
                else:
                    continue
            found.append({"file": rel, "providers": providers, "plugin": name, "state": state})
    return found


def describe(item):
    """One line for a change, a retired move or a problem."""
    where = "{} ({})".format(item["file"], ", ".join(item["providers"])) if item.get("providers") else item["file"]
    if "error" in item:
        return "{}: {}".format(where, item["error"])
    if "to" in item:
        return "{}: plugin '{}' is retired; moved to {}".format(item["file"], item["plugin"], item["to"])
    if "key" in item:
        return "{}: {} line removed from the dev-team-agents section".format(where, item["key"])
    return "{}: instructions of plugin '{}' {}".format(where, item["plugin"], item["action"])
