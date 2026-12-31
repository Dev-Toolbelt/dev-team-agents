"""Project workflows: a definition read from data, run step by step with an event stream (ADR-0073).

A workflow is ``scripts/lib/devteam/workflows/<name>.json``. This module loads and validates it, expands its
step arguments, runs the steps in order and keeps the last run of a project as
``workflow-run.json`` in the project's machine-local state directory (a machine-local record, see
``paths.MACHINE_LOCAL_RECORDS``): step states, timestamps, provider, repository, the bind ``mode`` (a record
written without it means ``auto``), the resolved intake ``options``, the ``answers`` given to approval
steps (ADR-0086), the input paths as copied into the project and each step's reported events, redacted again
on the way in (ADR-0086 § 4). It holds no token and no file content.

Three seams belong to other modules and are reached through ``Seams``:

* ``project_step`` runs the built-in ``project`` step and contributes preflight checks;
* ``headless`` runs one provider command without a terminal and reports whether a provider can;
* ``inputs`` validates and copies the client's files into the project.

``Context`` is what the seams receive as ``ctx``: ``root`` (``Path`` of the project folder),
``provider``, ``repository`` (``owner/name``), ``visibility`` (``private`` or ``public``),
``mode`` (the bind mode, one of ``bind.MODES``), ``record`` (the ``RunRecord`` handle; ``record.data`` is the live dict), ``workflow`` (the loaded
definition) and ``inputs`` (project-relative paths per input key, empty until intake).

Events go to ``emit(event)`` as the ADR describes them: ``run``, ``step``, ``substep``, ``finding``,
``activity`` and ``end``, plus ``approval`` (the validated choices of an approval step, ADR-0086). ``should_stop()`` turns true when the run's stdin closes; a step that did not complete is then
marked ``interrupted`` (a step that came back ``done`` stays ``done``) and the run ends with reason
``stdin-closed`` before the next step. One run holds a per-project lock for its whole length.

Placeholders in a step's ``args`` are documented in the ``_comment`` of each definition.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import platform
import re
import secrets
import shutil
import stat
import subprocess
import sys
import threading
import time
import unicodedata
import zipfile
from pathlib import Path
from types import SimpleNamespace

from . import bind as bind_module
from . import console, jsonio, lock, paths, project, run_history
from .errors import ConflictError, DevteamError, UsageError

_LIB = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _LIB not in sys.path:
    sys.path.append(_LIB)
import docs_root  # noqa: E402

SCHEMA = 1
RUN_FILE = "workflow-run.json"
#: A standalone tool keeps its own record here, one file per tool, so a project's site run is never overwritten.
TOOL_RUNS_DIR = "tool-runs"
KINDS = ("project", "tool")
#: A run folder's path (the machine's ``tool-outputs/`` root included) may not pass this many characters
#: on Windows: the deepest file of a kit needs the rest under MAX_PATH (260).
WINDOWS_ROOT_MARGIN = 150
GIT_CEILING_ENV = "GIT_CEILING_DIRECTORIES"
WORKFLOWS_DIR = Path(__file__).resolve().parent / "workflows"
LOCK_TIMEOUT = 5.0
#: A document larger than this is reported by path and kind only.
MAX_ARTIFACT_BYTES = 256 * 1024
IMAGE_EXTENSIONS = ("png", "jpg", "jpeg", "webp", "svg")
LISTED_IMAGE_EXTENSIONS = ("png", "jpg", "jpeg", "webp", "svg", "gif")
MAX_LISTED_FILES = 200
MAX_EXPORT_BYTES = 200 * 1024 * 1024
MAX_EXPORT_FILES = 2000
MAX_EXPORT_DEPTH = 8
EXPORT_FILE_BYTES = 20 * 1024 * 1024
EXPORT_EXTENSIONS = ("png", "jpg", "jpeg", "webp", "svg", "gif", "md", "txt", "pdf", "html", "css", "json")
ZIP_DATE = (1980, 1, 1, 0, 0, 0)
ZIP_MODE = 0o100644
STEP_KINDS = ("builtin", "command", "approval")
#: What a step checked before the run (ADR-0120) may name in its `clarify_args`: only what exists before any step ran.
CLARIFY_ARG_KINDS = ("inputs", "inputs_dir", "option")
#: An approval step's choices file (ADR-0086 § 1): model output written from the client's briefing.
CHOICES_SCHEMA = 1
MIN_CHOICES = 2
MAX_CHOICES = 4
MAX_CHOICES_BYTES = 64 * 1024
MAX_CHOICE_LABEL = 60
MAX_CHOICE_THESIS = 240
MAX_ANSWER_NOTES = 2000
_CHOICE_ID = re.compile(r"[a-z0-9][a-z0-9-]{0,31}")  # used with fullmatch: `$` would let a trailing newline in
_OPTION_VALUE = re.compile(r"[a-z0-9][a-z0-9-]{0,31}")
VISIBILITIES = ("private", "public")
DEFAULT_MODE = "auto"

#: Names the operating system adds to a folder on its own; they do not make a folder non-empty.
OS_NOISE = frozenset({".DS_Store", ".localized", "Thumbs.db", "desktop.ini"})

#: What an unattended session must never change, as paths relative to the project. A directory
#: entry (trailing slash) is hashed file by file. The snapshot is taken before each command step
#: and compared after it; a difference fails the step and nothing is committed for it. A link (a bound
#: project links these into the store) is recorded by its target string and never followed. The
#: baseline is taken once per run, before the first command step, and kept in the run record: a
#: resumed run compares against it, so a change that failed one step never becomes the next session's
#: starting point. The settings
#: the provider launch map passes are the first barrier; this is the check that does not depend on
#: the provider's permission model holding.
PROTECTED_PATHS = (
    ".git/config",              # remotes, credential helpers, hooksPath: the next push or commit runs what it says
    ".git/hooks/",              # scripts git runs on commit and push
    ".husky/",                  # hook scripts a package manager installs into git
    ".claude/settings.json",    # Claude Code hooks, permissions and MCP servers
    ".claude/settings.local.json",  # the same, machine-local
    ".codex/config.toml",       # Codex hooks, MCP servers and sandbox mode
    ".opencode/opencode.json",  # opencode plugins, MCP servers and permissions
    ".opencode/opencode.jsonc",  # the same, with comments
    "opencode.json",            # opencode project config at the root
    "opencode.jsonc",           # the same, with comments
    ".claude/agents/",          # agent definitions the next Claude Code session loads (often links into the store)
    ".claude/commands/",        # slash commands the next session runs
    ".claude/skills/",          # skills the next session loads
    ".codex/agents/",           # Codex custom agents; the hash list is Codex's only barrier here
    ".codex/skills/",           # Codex skills and command skills the next session loads
    ".opencode/agents/",        # opencode agents the next session loads
    ".opencode/skills/",        # opencode skills the next session loads
    ".opencode/plugins/",       # opencode plugins: JavaScript the next opencode session runs
    ".github/workflows/",       # CI that runs with the repository's secrets after the push
    ".dev-team-agents/project.json",  # the project's identity and docs layout
    ".dev-team-agents/scripts/",  # hook scripts a session runs; real files in copy and vendored binds
    ".dev-team-agents/agents/",  # agent definitions the next session loads; vendored binds only (link and copy binds keep it under the provider's own folder)
    ".dev-team-agents/commands/",  # command bodies the next session runs; vendored binds only (link and copy binds keep it under the provider's own folder)
    ".dev-team-agents/skills/",  # skill bodies the next session loads; real files in copy and vendored binds
    ".dev-team-agents/templates/",  # templates agents copy from; real files in copy and vendored binds
    ".dev-team-agents/plugins/",  # plugin manifests and hooks; real files in copy and vendored binds
    ".codex/hooks.json",        # hooks a Codex session runs; a regular project file in every bind mode
    ".codex/rules/",            # permission rules a Codex session loads; regular project files in every bind mode
    # Instruction files every later session loads in full as the project's own rules, attended ones
    # included. A line a client file talked one step into writing here would stop being untrusted
    # content for every session after it. No command a workflow runs writes any of them.
    "CLAUDE.md",
    "CLAUDE.local.md",
    ".claude/CLAUDE.md",
    ".claude/rules/",
    "AGENTS.md",
    "AGENTS.override.md",
    ".agents/",
    ".mcp.json",                # MCP servers the next attended session would be offered
)

_EXT = re.compile(r"^[a-z0-9]+$")
_NAME = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
_ID = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
_TOKEN = re.compile(
    r"^\{(?P<kind>inputs|doc|inputs_dir|beside|inside|option|answers|answer)(?::(?P<key>[a-z0-9-]+))?(?::(?P<mode>[A-Za-z0-9._/-]+))?\}$"
)
_BESIDE_PATH = re.compile(r"^[A-Za-z0-9._-]+(?:/[A-Za-z0-9._-]+)*$")
_REPOSITORY = re.compile(r"^[A-Za-z0-9._-]+/[A-Za-z0-9._-]+$")


def _now():
    """Epoch seconds, the form the task-board records and the app already use."""
    return int(time.time())


#: Where a command in a workflow keeps its working files (interaction-patterns § Unattended Run).
#: Inside the project, so every provider's sandbox can write it, and git-ignored by `bind`.
SCRATCH_DIR = ".devteam-tmp"


def _writable_and_retry(function, target, _info):
    # A read-only entry (a copied template, a tool's output) stops `rmtree` on Windows.
    os.chmod(target, stat.S_IWRITE | stat.S_IREAD | (stat.S_IEXEC if os.path.isdir(target) else 0))
    function(target)


def _scratch_is_tracked(root):
    """Whether git tracks anything under the scratch path: then it is the project's own content."""
    from . import project_step

    try:
        res = project_step._git(Path(root), "ls-files", "-z", "--", SCRATCH_DIR)
    except (DevteamError, OSError):
        return False
    return res.returncode == 0 and bool((res.stdout or "").strip("\0").strip())


#: Waits between tries on Windows, where a program the ended session left behind can hold a file for a
#: moment. 3.5 seconds at most.
SCRATCH_RETRY_DELAYS = (0.2, 0.4, 0.9, 2.0)


def _scratch_problem(root, error):
    """``<first path>: <the system's reason>`` for the warning."""
    from . import tasks

    name = getattr(error, "filename", None)
    try:
        where = Path(os.path.relpath(str(name), str(root))).as_posix() if name else SCRATCH_DIR
    except ValueError:
        where = SCRATCH_DIR
    reason = getattr(error, "strerror", None) or getattr(error, "message", None) or type(error).__name__
    return tasks.clean_line("{}: {}".format(where, reason), 300)


def clear_scratch(root, problem=None, should_stop=None):
    """Remove the project's scratch directory before and after each step, whatever its outcome, and
    when the run ends. A symlink or a junction in its place is removed itself, never followed.

    Returns ``"cleared"`` when nothing is left, ``"tracked"`` when git tracks content there (the
    project's own files, left alone), ``"failed"`` when something could not be removed; ``problem``
    (a list) then receives the first such path and the reason. A run told to stop does not wait."""
    from .bind import require_inside

    path = Path(root) / SCRATCH_DIR
    delays = list(SCRATCH_RETRY_DELAYS) if _is_windows() else []
    while True:
        try:
            if not os.path.lexists(str(path)):
                return "cleared"
            if _scratch_is_tracked(root):
                return "tracked"
            # Asked again on every try: what stands there may have changed while waiting.
            require_inside(path, Path(root), "scratch directory")
            if paths.is_link(path):
                paths.remove_link(path)
            elif path.is_dir():
                if sys.version_info >= (3, 12):
                    shutil.rmtree(path, onexc=_writable_and_retry)
                else:
                    shutil.rmtree(path, onerror=_writable_and_retry)
            else:
                path.unlink()
            return "cleared"
        except (DevteamError, OSError) as error:
            if isinstance(error, OSError) and delays and not (should_stop and should_stop()):
                time.sleep(delays.pop(0))
                continue
            if problem is not None:
                problem.append(_scratch_problem(root, error))
            return "failed"


def _environment(seams, provider, root):
    """What a run ran on, for reading its log later: no path, name or setting of the user's."""
    from . import versions

    probe = getattr(seams.headless, "tool_version", None)
    return {"devteam_cli": versions.cli_version(), "devteam_core": versions.current(),
            "os": platform.platform(), "provider_version": probe(provider, root) if probe else None}


def default_seams():
    from . import headless, inputs, project_step

    return SimpleNamespace(project_step=project_step, headless=headless, inputs=inputs)


# ── definitions ─────────────────────────────────────────────────────────────


def _html_modes():
    from . import project_step

    return project_step.HTML_MODES


def _validate_definition(data, name):
    def bad(why):
        raise UsageError("workflow {!r} is malformed: {}".format(name, why))

    if not isinstance(data, dict) or data.get("name") != name:
        bad("`name` must equal the file name")
    if data.get("kind", "project") not in KINDS:
        bad("`kind` must be one of {}".format(", ".join(KINDS)))
    is_tool = data.get("kind") == "tool"
    input_keys = set()
    for item in data.get("inputs") or []:
        key = item.get("key") if isinstance(item, dict) else None
        if not isinstance(key, str) or not _ID.match(key) or key in input_keys:
            bad("each input needs a unique `key`")
        if not isinstance(item.get("min", 0), int) or not isinstance(item.get("extensions", []), list):
            bad("input {!r} has a bad `min` or `extensions`".format(key))
        input_keys.add(key)
    option_keys = set()
    for item in data.get("options") or []:
        key = item.get("key") if isinstance(item, dict) else None
        if not isinstance(key, str) or not _ID.match(key) or key in option_keys:
            bad("each option needs a unique `key`")
        choices = item.get("choices")
        values = [c.get("value") if isinstance(c, dict) else None for c in choices or []] if isinstance(choices, list) else []
        if (len(values) < 2 or len(set(values)) != len(values)
                or not all(isinstance(v, str) and _OPTION_VALUE.fullmatch(v) for v in values)
                or not all(isinstance(c.get("label"), str) for c in choices)):
            bad("option {!r} needs at least two `choices` with a unique `value` and a `label`".format(key))
        if item.get("default") not in values or not isinstance(item.get("label"), str):
            bad("option {!r} needs a `label` and a `default` that is one of its values".format(key))
        option_keys.add(key)
    steps = data.get("steps")
    if not isinstance(steps, list) or not steps:
        bad("`steps` must be a non-empty list")
    docs = docs_root.layouts_map()["docs"]
    seen = set()
    approvals = set()

    def check_args(sid, args, allowed=None):
        for arg in args:
            match = _TOKEN.match(arg) if isinstance(arg, str) and arg.startswith("{") else None
            if isinstance(arg, str) and arg.startswith("{") and not match:
                bad("step {!r} has an unknown placeholder {!r}".format(sid, arg))
            if match and allowed is not None and match["kind"] not in allowed:
                bad("step {!r} may not use the placeholder {!r} here".format(sid, arg))
            if match and match["kind"] == "inputs" and match["key"] not in input_keys:
                bad("step {!r} names the unknown input {!r}".format(sid, match["key"]))
            if match and match["kind"] in ("doc", "beside", "inside") and match["key"] not in docs:
                bad("step {!r} names the unknown document {!r}".format(sid, match["key"]))
            if match and match["kind"] in ("inputs", "doc", "beside", "inside", "option", "answer") and not match["key"]:
                bad("step {!r} has a placeholder without a key".format(sid))
            if match and match["kind"] == "option" and match["key"] not in option_keys:
                bad("step {!r} names the unknown option {!r}".format(sid, match["key"]))
            if match and match["kind"] == "answer" and match["key"] not in approvals:
                bad("step {!r} names {!r}, which is not an earlier approval step".format(sid, match["key"]))
            if match and match["kind"] == "inputs_dir" and (match["key"] or match["mode"]):
                bad("step {!r}: {{inputs_dir}} takes no key or mode".format(sid))
            if match and match["kind"] == "answers" and (match["key"] or match["mode"]):
                bad("step {!r}: {{answers}} takes no key or mode".format(sid))
            if match and not _mode_ok(match):
                bad("step {!r} has a placeholder with a bad suffix {!r}".format(sid, arg))
            if match and match["kind"] == "inside" and not _is_folder_doc(docs, match["key"]):
                bad("step {!r}: {!r} is not a folder, so nothing is inside it".format(sid, match["key"]))

    for step in steps:
        sid = step.get("id") if isinstance(step, dict) else None
        if not isinstance(sid, str) or not _ID.match(sid) or sid in seen:
            bad("each step needs a unique `id`")
        seen.add(sid)
        if step.get("kind") not in STEP_KINDS or not isinstance(step.get("title"), str):
            bad("step {!r} needs a `title` and a `kind` of builtin, command or approval".format(sid))
        if is_tool and step["kind"] != "command":
            bad("a tool has only command steps; {!r} is {}".format(sid, step["kind"]))
        if step["kind"] == "approval":
            for field in ("choices", "record"):
                spec = step.get(field)
                if not (isinstance(spec, dict) and spec.get("beside") in docs and _safe_relative(spec.get("path"))
                        and spec["path"].endswith(".json")):
                    bad("approval step {!r} needs `{}` as {{beside, path}} naming a .json file beside a document"
                        .format(sid, field))
            if step["choices"] == step["record"]:
                bad("approval step {!r} cannot record into its choices file".format(sid))
            preview = step.get("preview")
            if preview is not None:
                wanted = preview.get("step") if isinstance(preview, dict) else None
                source = next((s for s in steps if isinstance(s, dict) and s.get("id") == wanted), None)
                keys = [_artifact_key(a) for a in (source or {}).get("artifacts") or [] if isinstance(a, dict)
                        and ("beside" in a or "inside" in a or "doc" in a)] if source else []
                if not isinstance(preview, dict) or preview.get("step") not in seen or preview.get("key") not in keys:
                    bad("approval step {!r} has a `preview` that is not an artifact of an earlier step".format(sid))
            approvals.add(sid)
        if step["kind"] == "command":
            if not isinstance(step.get("command"), str) or not _ID.match(step["command"]) or not isinstance(step.get("args"), list):
                bad("command step {!r} needs `command` and `args`".format(sid))
            check_args(sid, step["args"])
            if "clarify" in step and (not is_tool or not isinstance(step["clarify"], bool)):
                bad("step {!r} has a `clarify` that is not a boolean, or is not in a tool".format(sid))
            if "clarify_args" in step:
                if step.get("clarify") is not True or not isinstance(step["clarify_args"], list):
                    bad("step {!r} has `clarify_args` without `clarify: true`, or not a list".format(sid))
                check_args(sid, step["clarify_args"], CLARIFY_ARG_KINDS)
            elif step.get("clarify") is True:
                # The check runs before any step: a document an earlier step writes does not exist yet.
                for arg in step["args"]:
                    match = _TOKEN.match(arg) if isinstance(arg, str) and arg.startswith("{") else None
                    if match and match["kind"] not in CLARIFY_ARG_KINDS + ("answers",):
                        bad("step {!r} is checked before the run but its arguments name {!r}, which exists only "
                            "once an earlier step ran: declare `clarify_args`".format(sid, arg))
            if "profile" in step and not isinstance(step["profile"], str):
                bad("step {!r} has a `profile` that is not a string".format(sid))
            commit = step.get("commit")
            if commit is not None and is_tool:
                bad("a tool never commits; step {!r} has a `commit`".format(sid))
            if commit is not None:
                paths = commit.get("paths") if isinstance(commit, dict) else None
                if not isinstance(commit.get("message") if isinstance(commit, dict) else None, str) or not paths:
                    bad("step {!r} needs a `commit` with a `message` and `paths`".format(sid))
                extensions = commit.get("extensions")
                if extensions is not None and (not isinstance(extensions, list) or not extensions
                                               or not all(isinstance(e, str) and _EXT.match(e) for e in extensions)):
                    bad("step {!r} has a commit `extensions` that is not a list of plain extensions".format(sid))
                for option in ("max_file_bytes", "max_text_bytes", "max_files"):
                    limit = commit.get(option)
                    if limit is not None and (not isinstance(limit, int) or isinstance(limit, bool) or limit < 1):
                        bad("step {!r} has a commit `{}` that is not a positive integer".format(sid, option))
                if not isinstance(commit.get("only_written", False), bool):
                    bad("step {!r} has a commit `only_written` that is not true or false".format(sid))
                html_mode = commit.get("html")
                if html_mode is not None and html_mode not in _html_modes():
                    bad("step {!r} has a commit `html` that is not a known mode".format(sid))
                for path in paths:
                    match = _TOKEN.match(path) if isinstance(path, str) else None
                    if (not match or match["kind"] not in ("doc", "beside", "inside") or match["key"] not in docs
                            or not _mode_ok(match)
                            or (match["kind"] == "inside" and not _is_folder_doc(docs, match["key"]))):
                        bad("step {!r} commits a path that is not a {{doc:…}}, {{beside:…}} or {{inside:…}} "
                            "placeholder".format(sid))
        keys = set()
        for artifact in step.get("artifacts") or []:
            if not isinstance(artifact, dict):
                bad("step {!r} has a malformed artifact".format(sid))
            if "inside" in artifact:
                ok = ("beside" not in artifact and artifact["inside"] in docs
                      and _is_folder_doc(docs, artifact["inside"]) and isinstance(artifact.get("key"), str)
                      and _safe_relative(artifact.get("path")))
            elif "beside" in artifact:
                ok = (artifact["beside"] in docs and isinstance(artifact.get("key"), str)
                      and _safe_relative(artifact.get("path")))
            else:
                ok = artifact.get("doc") in docs
            if ok and "ext" in artifact and not (isinstance(artifact["ext"], str) and _EXT.match(artifact["ext"])):
                ok = False
            if ok and any(flag in artifact and not isinstance(artifact[flag], bool) for flag in ("show", "inline")):
                ok = False
            if not ok:
                bad("step {!r} has an artifact naming an unknown document or an unsafe path".format(sid))
            key = _artifact_key(artifact)
            if key in keys:
                bad("step {!r} has two artifacts with the key {!r}".format(sid, key))
            keys.add(key)
    setup = data.get("setup")
    if setup is not None:
        if not any(isinstance(s, dict) and s.get("kind") == "builtin" and s.get("id") == "project" for s in steps):
            bad("`setup` needs a builtin step with the id `project`")
        if not isinstance(setup, dict) or "routing" not in setup or set(setup) - {"routing", "docs_layout"}:
            bad("`setup` takes only `routing` and an optional `docs_layout`")
        layouts = docs_root.layouts_map().get("layouts") or []
        if "docs_layout" in setup and setup["docs_layout"] not in layouts:
            bad("`setup.docs_layout` must be one of {}".format(", ".join(layouts)))
        from . import instruction_setup

        try:
            template = instruction_setup.routing_template()
        except DevteamError as exc:
            bad("`setup.routing` cannot be checked: {}".format(exc.message))
        problems = instruction_setup.validate_routing(setup["routing"], template)
        if problems:
            bad("`setup.routing` is not valid: {}".format("; ".join(problems)))
    return data


def _safe_relative(path):
    """A relative path of plain segments: no ``..``, no absolute path, no empty segment."""
    return (isinstance(path, str) and bool(_BESIDE_PATH.match(path))
            and not any(part in (".", "..") for part in path.split("/")))


def _mode_ok(match):
    mode = match["mode"]
    if match["kind"] == "inputs":
        return mode in (None, "first-image")
    if match["kind"] in ("beside", "inside"):
        return _safe_relative(mode)
    return mode is None  # {option:KEY} and {answer:STEP} take no suffix


def _is_folder_doc(docs, key):
    """Whether every layout that has the document ``key`` maps it to a folder (a trailing ``/``)."""
    paths_by_layout = [docs.get(key, {}).get(name) for name in docs_root.layouts_map().get("layouts") or []]
    return any(paths_by_layout) and all(path.endswith("/") for path in paths_by_layout if path)


def _artifact_key(artifact):
    if "beside" in artifact or "inside" in artifact:
        return artifact["key"]
    return artifact["doc"] + ("." + artifact["ext"] if artifact.get("ext") else "")


def _beside(doc_path, key, relative):
    """``relative`` inside the directory that holds the document ``key``."""
    path = doc_path(key)
    if not path:
        raise UsageError("the document {!r} has no path under this docs layout".format(key))
    parent = Path(path).parent.as_posix()
    return relative if parent in ("", ".") else "{}/{}".format(parent, relative)


def _inside(doc_path, key, relative):
    """``relative`` inside the folder that the document ``key`` is."""
    path = doc_path(key)
    if not path:
        raise UsageError("the document {!r} has no path under this docs layout".format(key))
    if not path.endswith("/"):
        raise UsageError("the document {!r} is not a folder under this docs layout".format(key))
    return "{}/{}".format(path.rstrip("/"), relative)


def load_definition(name):
    if not isinstance(name, str) or not _NAME.match(name):
        raise UsageError("not a workflow name: {!r}".format(name))
    path = WORKFLOWS_DIR / "{}.json".format(name)
    data = jsonio.read_json(path)
    if data is None:
        raise UsageError("no workflow named {!r}".format(name), hint="devteam workflow list")
    try:
        return _validate_definition(data, name)
    except (TypeError, AttributeError, KeyError) as exc:
        # A value of the wrong type in a field the checks index or iterate: the file is malformed,
        # which is the same answer as any other check, never a crash of the command.
        raise UsageError("workflow {!r} is malformed: a field has the wrong type ({}: {})".format(
            name, type(exc).__name__, exc)) from None


def _step_summary(step):
    summary = {
        "id": step["id"],
        "title": step["title"],
        "approx_minutes": step.get("approx_minutes"),
        "kind": step["kind"],
    }
    if step.get("clarify") is True:
        # Additive (ADR-0014): only a step with a pre-run check names it (ADR-0120).
        summary["clarify"] = True
    return summary


def _summary(definition):
    # What a client offers in its file picker: only what this machine can actually read.
    readable = default_seams().inputs.readable_extensions
    return {
        "name": definition["name"],
        "kind": definition.get("kind", "project"),
        "title": definition.get("title", definition["name"]),
        "description": definition.get("description", ""),
        "steps": [_step_summary(s) for s in definition["steps"]],
        "inputs": [
            {
                "key": i["key"],
                "label": i.get("label", i["key"]),
                "min": i.get("min", 0),
                "extensions": readable(list(i.get("extensions", []))),
            }
            for i in definition.get("inputs", [])
        ],
        "options": [
            {
                "key": o["key"],
                "label": o["label"],
                "default": o["default"],
                "choices": [{"value": c["value"], "label": c["label"]} for c in o["choices"]],
            }
            for o in definition.get("options", [])
        ],
    }


def resolve_options(definition, given):
    """The value of every option of ``definition``: ``given`` (``{key: value}``) over each default.

    Raises ``UsageError`` on a key the definition does not declare or a value outside its choices.
    """
    declared = {o["key"]: o for o in definition.get("options") or []}
    for key, value in (given or {}).items():
        if key not in declared:
            raise UsageError("the {} workflow has no option {!r}".format(definition["name"], key),
                             hint="Options: {}".format(", ".join(declared) or "none"))
        values = [c["value"] for c in declared[key]["choices"]]
        if value not in values:
            raise UsageError("{!r} is not a value of the option {!r}".format(value, key),
                             hint="Values: {}".format(", ".join(values)))
    return {key: (given or {}).get(key, option["default"]) for key, option in declared.items()}


def list_workflows(kind=None):
    """The definitions of one ``kind``: project workflows unless ``kind="tool"`` asks for the tools."""
    return list_workflows_report(kind)[0]


def list_workflows_report(kind=None):
    """``(summaries, problems)`` for one ``kind``.

    A definition that cannot be loaded is a ``{"name", "message"}`` problem, never an error of the
    listing: one broken file must not hide the others (the command then exits 1 with the payload). ``load_definition`` (preflight, run, status)
    still raises for it. A broken file whose ``kind`` cannot be read is reported under every kind.
    """
    kind = kind or "project"
    if kind not in KINDS:
        raise UsageError("not a workflow kind: {!r}".format(kind), hint="Kinds: {}".format(", ".join(KINDS)))
    names = sorted(p.stem for p in WORKFLOWS_DIR.glob("*.json")) if WORKFLOWS_DIR.is_dir() else []
    summaries = []
    problems = []
    for name in names:
        try:
            definition = load_definition(name)
        except DevteamError as exc:
            if _declared_kind(name) in (kind, None):
                problems.append({"name": name, "message": exc.message})
            continue
        if definition.get("kind", "project") == kind:
            summaries.append(_summary(definition))
    return summaries, problems


def _declared_kind(name):
    """The ``kind`` a definition file declares, or ``None`` when it cannot be read or is not a kind."""
    try:
        data = jsonio.read_json(WORKFLOWS_DIR / "{}.json".format(name))
    except DevteamError:
        return None
    declared = data.get("kind", "project") if isinstance(data, dict) else None
    return declared if declared in KINDS else None


def is_tool(definition):
    return definition.get("kind", "project") == "tool"


def has_pre_run_check(definition):
    """True when a step of the definition is checked before the run (``clarify: true``, ADR-0120)."""
    return any(isinstance(step, dict) and step.get("clarify") is True for step in definition["steps"])


# ── the run folder of a run with no project (ADR-0092) ───────────────────────


def is_workspace(root):
    """True for a standalone run folder: two levels below the machine's ``tool-outputs/`` and bound by
    ``prepare_workspace`` (it holds ``project.json``). The one answer every check asks."""
    try:
        machine = paths.known_machine_dir()
        if machine is None:
            return False
        base = os.path.realpath(str(machine / paths.TOOL_OUTPUTS_DIR))
        real = os.path.realpath(str(root))
        if os.path.dirname(os.path.dirname(real)) != base:
            return False
        return os.path.isfile(str(project.project_file(Path(real))))
    except (OSError, ValueError, DevteamError):
        return False


def git_ceiling(root):
    """``GIT_CEILING_DIRECTORIES`` for a run folder (its parent), else ``None``: an enclosing repository
    (a store under a versioned home) is never found from inside it."""
    return str(Path(os.path.realpath(str(root))).parent) if is_workspace(root) else None


@contextlib.contextmanager
def _ceiling(root, workspace):
    """The engine's own git calls stop at the run folder's parent while a workspace run is in flight.

    It sets a process-global variable, which assumes one run per process (``devteam workflow run`` is
    one process per run). Two workspace runs in one process would see each other's ceiling.
    """
    if not workspace:
        yield
        return
    previous = os.environ.get(GIT_CEILING_ENV)
    parent = str(Path(os.path.realpath(str(root))).parent)
    os.environ[GIT_CEILING_ENV] = parent + (os.pathsep + previous if previous else "")
    try:
        yield
    finally:
        if previous is None:
            os.environ.pop(GIT_CEILING_ENV, None)
        else:
            os.environ[GIT_CEILING_ENV] = previous


def _is_windows():
    return sys.platform == "win32"


def create_run_folder(tool):
    """A new ``tool-outputs/<tool>/<YYYYMMDD-HHMMSS>-<4 hex>/``, made with :func:`jsonio.mkdir_run_folder`.

    The only place a run folder's name is chosen; nothing a client passes reaches it. ``tool`` is a
    definition name (``_NAME``), so it is one path segment.
    """
    if not _NAME.match(tool):
        raise UsageError("not a tool name: {!r}".format(tool))
    base = paths.tool_outputs_dir() / tool
    jsonio.ensure_dir(base)
    for _ in range(16):
        folder = base / "{}-{}".format(time.strftime("%Y%m%d-%H%M%S"), secrets.token_hex(2))
        try:
            jsonio.mkdir_run_folder(folder)
        except FileExistsError:
            continue
        return Path(os.path.realpath(str(folder)))
    raise ConflictError("could not create a new run folder under {}".format(base))


def doc_relative_path(root, key):
    return docs_root.doc_path(str(root), key)


def expand_args(args, inputs, inputs_dir, doc_path, options=None, answers=None, pre_run_answers=None):
    """The concrete argument list for a step.

    ``inputs`` maps a key to its project-relative paths, ``inputs_dir`` is the project-relative
    client-inputs directory and ``doc_path(key)`` resolves a document key. ``options`` maps an
    option key to its value and ``answers`` an approval step id to its recorded answer.
    ``pre_run_answers`` is the ``answers=<path>`` argument of the user's pre-run answers (ADR-0120),
    which ``{answers}`` expands to, or ``None``, which makes it expand to nothing.
    """
    out = []
    for arg in args:
        match = _TOKEN.match(arg)
        if not match:
            out.append(arg)
        elif match["kind"] == "option":
            value = (options or {}).get(match["key"])
            if not value:
                raise UsageError("the option {!r} has no value in this run".format(match["key"]))
            out.append(value)
        elif match["kind"] == "answers":
            if pre_run_answers:
                out.append(pre_run_answers)
        elif match["kind"] == "answer":
            answer = (answers or {}).get(match["key"])
            if not isinstance(answer, dict) or not answer.get("choice"):
                raise UsageError("the approval step {!r} has no answer yet".format(match["key"]),
                                 hint="devteam workflow answer {} --choice <id>".format(match["key"]))
            out.append(answer["choice"])
        elif match["kind"] == "inputs_dir":
            out.append(inputs_dir)
        elif match["kind"] == "doc":
            path = doc_path(match["key"])
            if not path:
                raise UsageError("the document {!r} has no path under this docs layout".format(match["key"]))
            # A folder is named without its trailing slash, as a path beside a document is.
            out.append(path.rstrip("/"))
        elif match["kind"] == "beside":
            out.append(_beside(doc_path, match["key"], match["mode"]))
        elif match["kind"] == "inside":
            out.append(_inside(doc_path, match["key"], match["mode"]))
        else:
            files = list(inputs.get(match["key"]) or [])
            if match["mode"] == "first-image":
                files = [f for f in files if f.rsplit(".", 1)[-1].lower() in IMAGE_EXTENSIONS][:1]
            if not files:
                raise UsageError("no {} among the {!r} files".format(
                    "image" if match["mode"] else "file", match["key"]))
            out.extend(files)
    return out


# ── the run record ──────────────────────────────────────────────────────────


class RunRecord:
    """The run record of one project. ``data`` is the live dict; ``save`` persists it once bound.

    ``tool`` names a standalone tool: its record is ``tool-runs/<tool>.json`` beside the project's own
    ``workflow-run.json``, with the same schema.
    """

    def __init__(self, root, data=None, tool=None):
        self.root = Path(root)
        self.data = data
        self.tool = tool
        #: A run folder's record path, fixed once the folder is prepared: the provider can rewrite the
        #: folder's ``project.json`` afterwards, and the record must not follow the edit.
        self.pinned = None

    def pin(self, path=None):
        self.pinned = path or self.path()

    def path(self):
        if self.pinned is not None:
            return self.pinned
        try:
            if project.load(self.root) is None:
                return None
            base = Path(project.state_dir(self.root))
            return base / TOOL_RUNS_DIR / "{}.json".format(self.tool) if self.tool else base / RUN_FILE
        except DevteamError:
            return None

    def save(self):
        path = self.path()
        if path is None or self.data is None:
            return False
        jsonio.ensure_dir(path.parent)
        with lock.Lock(str(path)[: -len(".json")] + ".lock", timeout=LOCK_TIMEOUT, stale_after=30.0):
            jsonio.write_json_atomic(path, self.data)
        return True

    @classmethod
    def load(cls, root, tool=None, path=None):
        record = cls(root, tool=tool)
        if path is not None:
            record.pinned = path
        path = record.path()
        data = jsonio.read_json(path) if path is not None else None
        if isinstance(data, dict) and data.get("schema") == SCHEMA and isinstance(data.get("steps"), list):
            record.data = data
        return record


class Context:
    def __init__(self, root, provider, repository, visibility, record, workflow, inputs=None, mode=DEFAULT_MODE):
        self.root = Path(root)
        self.provider = provider
        self.repository = repository
        self.visibility = visibility
        self.mode = mode
        self.record = record
        self.workflow = workflow
        self.inputs = inputs or {}


class StopFlag:
    """Turns true once, with the reason; set by the stdin watcher or by a caller."""

    def __init__(self):
        self._event = threading.Event()
        self.reason = None
        #: ``cancel`` or ``app-quit``: the last valid stop line read from stdin (ADR-0094), else ``None``.
        self.stop_cause = None

    def set(self, reason):
        if self.reason is None:
            self.reason = reason
        self._event.set()

    def __call__(self):
        return self._event.is_set()


def _stdin_watchable():
    """True when closing stdin can mean "stop": a pipe or socket somebody holds, or a terminal.

    Anything else (no stdin, `/dev/null`, a file) is already at end of input when the run starts.
    Watching it would stop the run before its first step and report that as a clean end.
    """
    try:
        mode = os.fstat(sys.stdin.fileno()).st_mode
        return stat.S_ISFIFO(mode) or stat.S_ISSOCK(mode) or console.stdin_is_console()
    except (AttributeError, OSError, ValueError):
        return False


STOP_LINE_MAX = 16
_STOP_READ = STOP_LINE_MAX + 48


def start_stdin_watch(stop):
    """Watch stdin on a daemon thread for stop lines and close, when closing it can mean "stop"."""
    if _stdin_watchable():
        threading.Thread(target=_watch_stdin, args=(stop, console.detach_stdin()), daemon=True).start()


def _watch_stdin(stop, stream=None):
    """Read stdin line by line: a stop line sets the cause, closing stdin stops the run (ADR-0094)."""
    stream = sys.stdin if stream is None else stream
    discarding = False
    try:
        while True:
            line = stream.readline(_STOP_READ)
            if not line:
                break
            complete = line.endswith("\n")
            if discarding:
                discarding = not complete
                continue
            if not complete and len(line) >= _STOP_READ:
                discarding = True
                continue
            text = line.strip()
            if text.isascii() and len(text) <= STOP_LINE_MAX and text in run_history.STOP_CAUSES:
                stop.stop_cause = text
    except (OSError, ValueError):
        pass
    stop.set("stdin-closed")


# ── preflight ───────────────────────────────────────────────────────────────


def _check(check_id, ok, message, fix=None, reason=None):
    """``reason`` is a stable code a client maps with the id; absent where the id says it all."""
    check = {"id": check_id, "ok": bool(ok), "message": message, "fix": fix}
    if reason:
        check["reason"] = reason
    return check


def _content_names(root):
    return [n for n in os.listdir(str(root)) if n not in OS_NOISE and not n.startswith("._")]


def _is_this_project(root, name):
    """A bound project whose stored run record is of this workflow: the resume case."""
    record = RunRecord.load(root)
    return bool(record.data and record.data.get("workflow") == name)


def _folder_check(root, name):
    root = Path(root)
    if is_workspace(root):
        return _workspace_refusal(root)
    if root.exists() and not root.is_dir():
        return _check("folder", False, "{} is not a folder".format(root), "Choose a folder, not a file.")
    if root.is_dir():
        if not os.access(str(root), os.W_OK):
            return _check("folder", False, "{} is not writable".format(root), "Choose a folder you can write to.")
        if _content_names(root) and not _is_this_project(root, name):
            return _check("folder", False, "{} already has content".format(root),
                          "Choose a new or empty folder for the project.")
        return _check("folder", True, "{} exists".format(root))
    parent = root.parent
    if not parent.is_dir() or not os.access(str(parent), os.W_OK):
        return _check("folder", False, "{} cannot be created".format(root),
                      "Choose a folder inside a directory that exists and is writable.")
    return _check("folder", True, "{} will be created".format(root))


def _refuse_repository_flags(definition, repository, visibility, mode):
    """A tool has no repository: ``--repo``, ``--visibility`` and ``--mode`` are a usage error."""
    given = [flag for flag, value in (("--repo", repository), ("--visibility", visibility), ("--mode", mode)) if value]
    if given:
        raise UsageError("the {} tool takes no {}".format(definition["name"], ", ".join(given)),
                         hint="A tool runs in a project that is already bound; it has no repository.")


def _workspace_refusal(root):
    return _check("folder", False, "{} is the run folder of a run with no project".format(root),
                  "Run the tool with no project instead.")


def _tool_folder_check(root):
    root = Path(root)
    fix = "Bind it first: `devteam bind {}`".format(root)
    if not root.is_dir():
        return _check("folder", False, "{} is not a folder".format(root), fix)
    if is_workspace(root):
        return _workspace_refusal(root)
    if not _is_bound(root):
        return _check("folder", False, "{} is not a project bound on this machine".format(root), fix, "unbound")
    return _check("folder", True, "{} is a bound project".format(root))


def _workspace_check():
    """The root of the run folders can be created and written; writes nothing."""
    base = paths.tool_outputs_dir()
    if _is_windows() and len(str(base)) > WINDOWS_ROOT_MARGIN:
        return _check("workspace", False,
                      "{} is longer than {} characters, too long for a kit's deepest file".format(
                          base, WINDOWS_ROOT_MARGIN),
                      "Set `DEVTEAM_HOME` to a shorter folder inside your user profile, or one only you can open")
    probe = base
    while not probe.exists() and probe.parent != probe:
        probe = probe.parent
    if not probe.is_dir() or not os.access(str(probe), os.W_OK):
        return _check("workspace", False, "{} cannot be created or written".format(base),
                      "Make {} writable, or set `DEVTEAM_HOME` to a folder you can write to, inside your user "
                      "profile or one only you can open.".format(probe))
    return _check("workspace", True, "{} can hold the run folders.".format(base))


def _idle_check(root):
    holder = live_run(root)
    if holder is None:
        return _check("idle", True, "No workflow is running in this project.")
    return _check("idle", False, "A workflow or a bind is already running in this project (process {}).".format(holder.get("pid")),
                  "Wait for it to finish, or stop it, then run this again.")


def _bound_providers(root):
    try:
        data = project.load(Path(root))
        return (bind_module.read_manifest(data["project_id"]).get("providers") or []) if data else []
    except (DevteamError, OSError, KeyError, TypeError):
        return []


def _provider_bound_check(root, provider):
    if provider in _bound_providers(root):
        return _check("provider-bound", True, "{} is bound in this project.".format(provider))
    command = "devteam bind {} --provider {}".format(root, provider)
    check = _check("provider-bound", False, "{} is not bound in this project.".format(provider),
                   "Bind it first: `{}`".format(command), "provider-unbound")
    check["command"] = command
    return check


def _git_check(root):
    try:
        done = subprocess.run(["git", "-C", str(root), "rev-parse", "--is-inside-work-tree"],
                              capture_output=True, text=True, timeout=30)
        inside = done.returncode == 0 and done.stdout.strip() == "true"
    except (OSError, subprocess.SubprocessError):
        inside = False
    if inside:
        return _check("git", True, "{} is a git work tree.".format(root))
    return _check("git", False, "{} is not a git work tree.".format(root), "Run `git init` in the project folder.",
                  "no-git")


def preflight(root, name, provider=None, repository=None, visibility=None, inputs=None, seams=None,
              skip_inputs=False, mode=None, options=None, standalone=False):
    """The checks a run needs; writes nothing. ``ready`` is true only when every check is ok.

    A tool (``kind: tool``) runs in a project already bound on this machine: its checks are ``folder``,
    ``idle``, the inputs, ``options``, ``provider``, ``provider-auth``, ``provider-bound``, ``core`` and
    ``git``, and a repository, visibility or bind mode is refused.

    ``standalone`` (a tool only, ``root`` ignored) is the run with no project: ``workspace``, the inputs,
    ``options``, ``provider``, ``provider-auth`` and ``core``. The run folder does not exist yet, so the
    checks that need a folder, a run lock, a bound provider or a repository are not asked.
    """
    seams = seams or default_seams()
    definition = load_definition(name)
    tool = is_tool(definition)
    if standalone and not tool:
        raise UsageError("{} is a project workflow and cannot run with no project".format(name),
                         hint="Only tools run with --standalone.")
    if tool:
        _refuse_repository_flags(definition, repository, visibility, mode)
    visibility = visibility or "private"
    ctx = None if standalone else Context(
        root, provider, repository, visibility, RunRecord(root), definition, inputs, mode or DEFAULT_MODE)
    if standalone:
        checks = [_workspace_check()]
    else:
        checks = [_tool_folder_check(root), _idle_check(root)] if tool else [_folder_check(root, name)]
    if not skip_inputs:
        checks.extend(seams.inputs.check(definition, inputs or {}))
    if definition.get("options") or options:
        try:
            resolved = resolve_options(definition, options)
            checks.append(_check("options", True, ", ".join(
                "{}={}".format(k, v) for k, v in sorted(resolved.items())) or "no options"))
        except UsageError as exc:
            checks.append(_check("options", False, exc.message, exc.hint))
    if not provider:
        checks.append(_check("provider", False, "No provider chosen.", "Pass --provider."))
    else:
        # The same folder a run skips (`headless._launch_prefix`), so a pass here is a pass there.
        run_root = None if standalone else root
        cap = seams.headless.capability(provider, root=run_root)
        checks.append(_check(
            "provider",
            cap["headless"],
            "{} can run workflows.{}".format(provider, " " + cap["note"] if cap.get("note") else "") if cap["headless"]
            else cap.get("why") or "{} cannot run workflows yet.".format(provider),
            None if cap["headless"] else "Choose another provider.",
        ))
        if cap["headless"]:
            # Asked before anything is created: a run that finds this out at its second step has
            # already made the repository. A tool that cannot say (`ok` is None) does not block.
            signed = seams.headless.signin(provider, root=run_root)
            check = _check("provider-auth", signed["ok"] is not False, signed["message"], signed.get("fix"))
            check["command"] = signed.get("command")
            checks.append(check)
    if tool and provider and not standalone:
        checks.append(_provider_bound_check(root, provider))
    commands = [s["command"] for s in definition["steps"] if s["kind"] == "command"]
    if commands:
        # The session loads its commands from the installed core, which may be older than this
        # code: found here, before a repository exists, instead of at the first agent step.
        core = seams.headless.unattended_support(commands, root=None if standalone else root)
        check = _check("core", core["ok"], core["message"], core.get("fix"))
        check["command"] = core.get("command")
        checks.append(check)
    if tool:
        if not standalone:
            checks.append(_git_check(root))
        return {"workflow": name, "ready": all(c["ok"] for c in checks), "checks": checks}
    if not repository or not _REPOSITORY.match(repository):
        checks.append(_check("repository", False, "The repository must be written owner/name.",
                             "Pass --repo owner/name."))
    elif visibility not in VISIBILITIES:
        checks.append(_check("visibility", False, "Visibility must be private or public.", "Pass --visibility."))
    checks.extend(seams.project_step.preflight_checks(ctx))
    return {"workflow": name, "ready": all(c["ok"] for c in checks), "checks": checks}


# ── run ─────────────────────────────────────────────────────────────────────


def _new_record(definition, provider, repository, visibility, mode=DEFAULT_MODE, options=None, label=None,
                origin="cli"):
    # A tool has no repository, visibility or bind mode: the same schema, with those three null.
    if is_tool(definition):
        repository = visibility = mode = None
    return {
        "schema": SCHEMA,
        "run_id": secrets.token_hex(8),
        "workflow": definition["name"],
        "provider": provider,
        "repository": repository,
        "visibility": visibility,
        "mode": mode,
        "options": dict(options or {}),
        "answers": {},
        "inputs": {},
        "label": label,
        "origin": origin,
        "stop_cause": None,
        "started_at": _now(),
        "finished_at": None,
        "status": "running",
        "steps": [
            {"id": s["id"], "title": s["title"], "approx_minutes": s.get("approx_minutes"),
             "status": "pending", "started_at": None, "finished_at": None, "message": None}
            for s in definition["steps"]
        ],
    }


#: Events the record keeps per step so a run reopened later shows what each step did: the same
#: shapes the live stream carries, replayed by the app. Bounded per step and per line.
KEPT_EVENTS = ("activity", "substep", "finding")
KEPT_EVENTS_PER_STEP = 300
KEPT_MESSAGE_CHARS = 2000
#: Seconds between two saves of the record for events alone; a step change always saves.
EVENT_SAVE_INTERVAL = 2.0


#: The keys each kept event keeps (without ``event`` and ``step``); anything else is dropped.
KEPT_KEYS = {
    "activity": ("level", "message", "detail", "at", "exit_code"),
    "substep": ("id", "title", "status", "message", "at"),
    "finding": ("finding", "fixed", "at"),
}
#: Strings other than an activity's ``message`` and ``detail`` (ids, titles, a finding's fields).
KEPT_SHORT_CHARS = 500


def _kept_text(value, limit, block=False):
    """A string redacted and cut the way the trace's excerpts are; any other value as it is."""
    if not isinstance(value, str):
        return value
    from . import tasks

    return (tasks.clean_block if block else tasks.clean_line)(value, limit)


def _kept_event(event):
    """The stored copy of a stream event, or ``None`` when it is not kept.

    The record outlives the stream, so a copy is not trusted to its producer's redaction: every
    string goes through ``tasks.clean_line`` / ``clean_block`` (secrets redacted, invisible
    characters deleted, length capped) and only the keys the app reads are kept.
    """
    if not isinstance(event, dict) or event.get("event") not in KEPT_EVENTS:
        return None
    kind = event["event"]
    kept = {"event": kind}
    for key in KEPT_KEYS[kind]:
        if key not in event:
            continue
        value = event[key]
        if key == "finding" and isinstance(value, dict):
            value = {k: _kept_text(v, KEPT_SHORT_CHARS) for k, v in value.items()
                     if isinstance(k, str) and (v is None or isinstance(v, (str, bool, int)))}
        elif kind == "activity" and key in ("message", "detail"):
            value = _kept_text(value, KEPT_MESSAGE_CHARS, block=key == "detail")
        else:
            value = _kept_text(value, KEPT_SHORT_CHARS)
        kept[key] = value
    return kept


def upgrade_point(recorded_ids, definition_ids):
    """Where a stored run meets a definition that gained steps.

    ``None`` when the ids are the same; the index of the first step the definition added when the
    recorded ids are the definition's in the same order with steps missing; ``-1`` when they cannot
    be matched (a step removed, renamed or moved). Every step from that index on runs again: a step
    after an added one may depend on what the added one writes (ADR-0086 § 4).
    """
    recorded_ids, definition_ids = list(recorded_ids), list(definition_ids)
    if recorded_ids == definition_ids:
        return None
    position = 0
    for step_id in definition_ids:
        if position < len(recorded_ids) and recorded_ids[position] == step_id:
            position += 1
    if position != len(recorded_ids) or len(set(recorded_ids)) != len(recorded_ids):
        return -1
    return next(i for i, (a, b) in enumerate(zip(recorded_ids + [None], definition_ids)) if a != b)


def _upgraded_steps(stored_steps, definition, at):
    """The stored steps before ``at``, then fresh pending entries for every step from ``at`` on."""
    fresh = _new_record(definition, None, None, "private")["steps"]
    kept = []
    for entry, defined in zip(stored_steps[:at], definition["steps"][:at]):
        kept.append(dict(entry, title=defined["title"], approx_minutes=defined.get("approx_minutes")))
    return kept + fresh[at:]


def resumable(data):
    """Whether ``devteam workflow run --resume`` continues this stored run instead of refusing."""
    if not isinstance(data, dict) or not isinstance(data.get("steps"), list):
        return False
    try:
        definition = load_definition(data.get("workflow"))
    except DevteamError:
        return False
    recorded = [e.get("id") if isinstance(e, dict) else None for e in data["steps"]]
    point = upgrade_point(recorded, [s["id"] for s in definition["steps"]])
    if point == -1:
        return False
    return point is not None or data.get("status") != "completed"


def _step_view(record_step):
    return {k: record_step[k] for k in ("id", "title", "approx_minutes", "status")}


def _hash_file(path):
    """sha256 of a regular file; ``special`` for any other type (a FIFO would block the open)."""
    try:
        if not stat.S_ISREG(os.lstat(path).st_mode):
            return "special"
        digest = hashlib.sha256()
        with open(path, "rb") as stream:
            for chunk in iter(lambda: stream.read(65536), b""):
                digest.update(chunk)
        return digest.hexdigest()
    except OSError:
        return "unreadable"


#: Key of the marker `snapshot_protected` puts in every snapshot. No project-relative path can be
#: it (every protected path is a named file or lives under a named folder), and drift never lists it.
SNAPSHOT_VERSION_KEY = "_snapshot_version"
#: 2: every link value is ``link:<target>|<suffix>``, and a link resolving inside the project is
#: hashed by its target's content too.
SNAPSHOT_VERSION = "2"
#: One walk behind a link stops at this many files or bytes and records ``|too-large``, which is
#: always drift: a step cannot hide an edit in a tree too big to hash.
LINK_WALK_MAX_FILES = 5000
LINK_WALK_MAX_BYTES = 256 * 1024 * 1024
_SHA_SUFFIX = re.compile(r"sha256:[0-9a-f]{64}")
_FIXED_SUFFIXES = ("unreadable", "dir", "missing", "too-large", "special")
_TOO_LARGE = "|too-large"


def _is_suffix(token):
    return token in _FIXED_SUFFIXES or token.startswith("outside:") or bool(_SHA_SUFFIX.fullmatch(token))


def split_link_value(value):
    """``(target, suffix)`` of a ``link:`` value, or ``None`` for any other value.

    The suffix is the single token after the last ``|`` (``sha256:<hex>``, ``unreadable``,
    ``outside:<realpath>``, ``dir``, ``missing``, ``too-large``, ``special``); a target may itself hold a ``|``
    and never changes where the suffix starts. A value of a baseline taken before snapshot v2 has
    no suffix: ``(target, None)``.
    """
    if not isinstance(value, str) or not value.startswith("link:"):
        return None
    body = value[len("link:"):]
    head, sep, tail = body.rpartition("|")
    if sep and _is_suffix(tail):
        return head, tail
    return body, None


class _Budget:
    def __init__(self):
        self.files = 0
        self.size = 0
        self.over = False

    def add(self, path):
        self.files += 1
        try:
            self.size += os.lstat(path).st_size
        except OSError:
            pass
        return self.charge(0)

    def charge(self, size):
        """Count ``size`` bytes (a link's target is hashed in full, whatever the link weighs)."""
        self.size += size
        self.over = self.over or self.files > LINK_WALK_MAX_FILES or self.size > LINK_WALK_MAX_BYTES
        return not self.over


def _record_protected(root_real, path, rel, state, visited, budget=None):
    """Record ``path`` (a file or a link) under ``rel``; walk a linked in-project directory."""
    if not paths.is_link(path):
        state[rel] = _hash_file(path)
        return
    try:
        value = "link:" + paths.read_link(path)
    except OSError:
        state[rel] = "unreadable"
        return
    real = paths.realpath_normalized(path)
    walk = False
    if not paths.is_inside(real, root_real):
        value += "|outside:" + str(real)
    elif os.path.isfile(real):
        try:
            charged = budget is None or budget.charge(os.stat(real).st_size)
        except OSError:
            charged = True
        if not charged:
            value += _TOO_LARGE
        else:
            digest = _hash_file(real)
            value += "|unreadable" if digest == "unreadable" else (
                "|special" if digest == "special" else "|sha256:" + digest)
    elif os.path.isdir(real):
        value += "|dir"
        walk = True
    elif os.path.exists(real):
        value += "|special"
    else:
        value += "|missing"
    state[rel] = value
    # A directory is walked once: `visited` also ends a link that points at its own ancestor.
    if not walk or str(real) in visited:
        return
    budget = budget or _Budget()
    if not _walk_protected_dir(root_real, str(real), rel, state, visited, budget):
        state[rel] = value.rpartition("|")[0] + _TOO_LARGE


def _walk_protected_dir(root_real, folder_path, rel, state, visited, budget=None):
    """Record every file under ``folder_path`` keyed ``rel/...``; a link inside goes back through
    `_record_protected`, so a linked in-project directory is walked and any other link is a leaf.
    False when ``budget`` ran out."""
    visited.add(str(paths.realpath_normalized(folder_path)))
    for folder, dirs, files in os.walk(folder_path, followlinks=False):
        linked = [d for d in dirs if paths.is_link(os.path.join(folder, d))]
        dirs[:] = sorted(d for d in dirs if d not in linked)
        for name in sorted(files + linked):
            path = os.path.join(folder, name)
            if budget is not None and not budget.add(path):
                return False
            sub = os.path.relpath(path, folder_path).replace(os.sep, "/")
            _record_protected(root_real, path, rel + "/" + sub, state, visited, budget)
            if budget is not None and budget.over:
                return False
    return True


def snapshot_protected(root):
    """``{project-relative path: value}`` over ``PROTECTED_PATHS``, plus ``_snapshot_version``.

    A value is the file's sha256, ``None`` for an absent path, ``"unreadable"``, or for a link
    ``"link:<target>|<suffix>"`` (see `split_link_value`). A link that resolves inside the project
    is followed by content: a file target adds ``sha256:<hex>`` (or ``unreadable``), a directory
    target adds ``dir`` and is walked, its files recorded under the path as the project sees it
    (``.claude/rules/x.md``), so an edit through ``CLAUDE.md -> AGENTS.md`` or
    ``.claude/rules -> docs/rules`` is drift. A link that resolves outside the project (the core
    store) records its resolved path as ``outside:<realpath>`` and is never followed. A walk behind
    a link past ``LINK_WALK_MAX_FILES`` / ``LINK_WALK_MAX_BYTES`` records ``too-large``.
    """
    root = str(root)
    root_real = paths.realpath_normalized(root)
    state = {SNAPSHOT_VERSION_KEY: SNAPSHOT_VERSION}
    visited = set()
    for entry in PROTECTED_PATHS:
        full = os.path.join(root, *entry.rstrip("/").split("/"))
        key = entry.rstrip("/")
        if not os.path.lexists(full):
            state[key] = None
        elif entry.endswith("/") and os.path.isdir(full) and not paths.is_link(full):
            _walk_protected_dir(root_real, full, key, state, visited)
        else:
            # `paths.is_link` also sees an NTFS junction, which `os.path.islink` does not
            # (ADR-0069): a link-mode bind on Windows must not be walked into the store.
            _record_protected(root_real, full, key, state, visited)
    return state


def _same_link(was, now):
    """An old ``link:X`` against a new value for the same target ``X`` and a valid suffix."""
    old, new = split_link_value(was), split_link_value(now)
    return (old is not None and new is not None and old[1] is None and new[1] not in (None, "special")
            and old[0] == new[0])


def changed_protected(before, after):
    """Sorted paths whose value differs; the version marker is never listed.

    A path whose new value is ``|too-large`` is always listed. A baseline without the marker was
    taken before links were followed by content, so it keeps its own guarantee: ``link:X`` matches
    a new value for the same target ``X`` with any suffix, and keys that exist only because a
    linked directory is now walked (a path under a ``link:`` entry of the baseline) are ignored.
    """
    old = SNAPSHOT_VERSION_KEY not in before
    links = [k for k, v in before.items() if split_link_value(v) is not None] if old else []
    changed = []
    for path in set(before) | set(after):
        if path == SNAPSHOT_VERSION_KEY:
            continue
        was, now = before.get(path), after.get(path)
        split = split_link_value(now)
        if split is not None and split[1] == "too-large":
            changed.append(path)
            continue
        if was == now:
            continue
        if old:
            if _same_link(was, now):
                continue
            appeared = path not in before and (split or (now,))[-1] != "special"
            if appeared and any(path.startswith(k + "/") for k in links):
                continue
        changed.append(path)
    return sorted(changed)


def run_lock_name(root):
    digest = hashlib.sha256(os.path.realpath(str(root)).encode("utf-8")).hexdigest()[:24]
    return "workflow-run-{}".format(digest)


#: Longer than any run: each step is bounded by ``headless.RUN_TIMEOUT_SECONDS`` and a workflow
#: has a handful of them.
LIVE_RUN_MAX_AGE_SECONDS = 24 * 60 * 60


def live_run(root):
    """The process running a workflow in ``root`` right now (``{"pid", "host", "path"}``, the
    last being its run lock), or ``None``.

    A run holds its run lock from start to end, so the lock's live holder is the answer; the
    record's ``status`` is not, because a run that was killed leaves it saying ``running``.
    The calling process never counts: the run's own project step binds the project it runs in.
    """
    holder = lock.store_lock(run_lock_name(root)).holder()
    if holder is None or holder.get("pid") == os.getpid():
        return None
    # A run that was killed leaves its lock behind, and the process id it recorded can be given
    # to something else that lives for weeks. No run lasts this long, so an older lock is not one.
    age = holder.get("age")
    if isinstance(age, (int, float)) and age > LIVE_RUN_MAX_AGE_SECONDS:
        return None
    return holder


#: `details.reason` of the refusal below: part of the `--json` contract (ADR-0011).
WORKFLOW_RUNNING_REASON = "workflow_running"


def refuse_while_running(root, action):
    """Raise when a workflow is running in ``root`` and ``action`` would move its bind.

    A run compares the project's protected files with the baseline it took at its start, and a
    linked bind artifact is compared by its target. Re-pointing the bind to another core version
    (or removing it) therefore reads as every one of those files changed, and fails the step
    that happens to be running, however long it has run.
    """
    holder = live_run(root)
    if holder is None:
        return
    raise ConflictError(
        "a workflow is running in {}, or a bind of it is in progress, so it cannot be {} now".format(root, action),
        hint="Wait for the run to finish, or stop it, then run this again (a bind in progress ends by itself). "
             "Until then the project's bind stays as it is. If neither is running there and process {} is "
             "something else, a run or bind that was killed left its lock behind: remove {}.".format(
                 holder.get("pid"), holder.get("path")),
        details={"reason": WORKFLOW_RUNNING_REASON, "pid": holder.get("pid"), "lock": holder.get("path")},
    )


def run(root, name, provider, repository, visibility=None, inputs=None, resume=False, emit=None,
        should_stop=None, watch_stdin=True, seams=None, mode=None, options=None, standalone=False,
        label=None, env_label=None, origin="cli", answers_file=None):
    """Run the workflow; returns ``{"reason", "failed_step", "run_id"}``.

    ``label`` (``--label``) is validated before anything else; ``env_label`` (``DEVTEAM_RUN_LABEL``) is used
    when ``label`` is absent and an invalid one is ignored with a warn ``activity`` (ADR-0094).

    Raises ``UsageError`` before the first event when a preflight check fails and ``ConflictError``
    when another run of the same project holds the run lock. On ``resume`` the provider, repository
    and bind mode come from the stored record unless the arguments give them (visibility always
    from the record: the repository already exists with it). ``mode=None`` means not given: the stored
    mode, else ``auto``. A given mode replaces the stored one only while the ``project`` step is not
    done; after that the stored mode stays and one warn ``activity`` says so. A stored mode outside
    ``bind.MODES`` is a ``UsageError`` before any step runs. ``options`` (``{key: value}``) are
    resolved against the definition's defaults on a new run; a resumed run keeps its stored values
    and one warn ``activity`` says so when different ones were given (ADR-0086 § 2).

    ``standalone`` (a tool, ``root`` is ``None``) is the run with no project (ADR-0092): the standalone
    checks run first and nothing is created when one fails; then a new run folder is made and prepared.
    A run folder is reopened only with ``resume`` and ``root`` set to it.

    ``answers_file`` (``--answers-file``, ADR-0120) is the user's answers to the tool's pre-run check: it is
    validated again here, before anything is created, and handed to every command as ``{answers}``. It is
    valid only for a tool with a pre-run check, and never with ``resume`` (a resumed run keeps its own).
    """
    seams = seams or default_seams()
    emit = emit or (lambda event: None)
    given_label = run_history.clean_label(label) if label is not None else None
    label_warnings = []
    if given_label is None and isinstance(env_label, str) and env_label.strip():
        try:
            given_label = run_history.clean_label(env_label)
        except UsageError:
            label_warnings.append("DEVTEAM_RUN_LABEL is not a valid label; the default label is used.")
    definition = load_definition(name)
    tool = is_tool(definition)
    if tool:
        _refuse_repository_flags(definition, repository, visibility, mode)
    visibility = visibility or "private"
    pre_answers = None
    if answers_file is not None:
        from . import clarify

        if not tool or not has_pre_run_check(definition):
            raise UsageError("the {} workflow has no pre-run check, so it takes no answers".format(name),
                             hint="--answers-file belongs to a tool whose steps carry `clarify: true`.")
        if resume:
            raise UsageError("a resumed run keeps the answers it started with",
                             hint="Leave --answers-file out of a --resume.")
        pre_answers = clarify.read_answers_file(answers_file, definition)
    checked = False
    created = None
    emitted = []
    if standalone:
        if not tool:
            raise UsageError("{} is a project workflow and cannot run with no project".format(name),
                             hint="Only tools run with --standalone.")
        if root is not None or resume:
            raise UsageError("--standalone starts a new run folder",
                             hint="Resume a run folder with --path <run folder> --resume instead.")
        report = preflight(None, name, provider, None, None, inputs, seams, options=options, standalone=True)
        if not report["ready"]:
            failing = [c for c in report["checks"] if not c["ok"]]
            raise UsageError("the workflow cannot start: {}".format(failing[0]["message"]),
                             hint=failing[0].get("fix"), details={"checks": report["checks"]})
        root = create_run_folder(name)
        workspace, checked = True, True
        created = root
        emitted = []
        sink = emit

        def emit(event, sink=sink):
            emitted.append(True)
            sink(event)
    else:
        root = Path(root).resolve()
        workspace = is_workspace(root)
        if workspace and not (resume and tool):
            raise UsageError("{} is the run folder of a run with no project".format(root),
                             hint="Reopen it with `devteam workflow run <tool> --path <run folder> --resume`.")
    held = lock.store_lock(run_lock_name(root), timeout=0, break_dead=True)
    try:
        try:
            held.acquire()
        except ConflictError as exc:
            raise ConflictError(
                "another workflow run or bind is already in progress for {}".format(root),
                hint="Wait for it to finish, or stop it, before starting another.",
            ) from exc
        try:
            with _ceiling(root, workspace):
                return _run_locked(root, name, provider, repository, visibility, inputs, resume, emit,
                                   should_stop, watch_stdin, seams, mode, options, workspace=workspace,
                                   checked=checked, label=given_label, origin=origin,
                                   label_warnings=label_warnings, pre_answers=pre_answers)
        finally:
            held.release()
    except BaseException:
        if created is not None and not emitted:
            # The run never announced its folder, so nobody can find it: take back the empty one just made.
            try:
                os.rmdir(str(created))
            except OSError:
                pass
        raise


def _run_locked(root, name, provider, repository, visibility, inputs, resume, emit, should_stop, watch_stdin,
                seams, mode=None, options=None, workspace=False, checked=False, label=None, origin="cli",
                label_warnings=(), pre_answers=None):
    definition = load_definition(name)
    tool = is_tool(definition)
    if should_stop is None:
        stop = StopFlag()
        should_stop = stop
        if watch_stdin:
            start_stdin_watch(stop)

    owner = name if tool else None
    pinned = None
    if workspace and resume:
        # Before anything is read or prepared: the folder's identity file is writable by the provider.
        # The identity validated here fixes the record's path for the whole run.
        pinned = _workspace_record_path(bind_module.workspace_identity(root), owner)
    stored = RunRecord.load(root, tool=owner, path=pinned) if resume else RunRecord(root, tool=owner)
    stored.pinned = pinned
    mode_locked = False
    resuming = bool(resume and stored.data and stored.data.get("workflow") == name and resumable(stored.data))
    upgraded_from = None
    if resume and stored.data and stored.data.get("workflow") == name and not resuming:
        if stored.data.get("status") != "completed":
            raise UsageError(
                "the workflow's steps changed since this run started",
                hint="Start a new run instead of resuming this one.",
            )
    if resuming:
        provider = provider or stored.data.get("provider")
        repository = repository or stored.data.get("repository")
        visibility = stored.data.get("visibility") or visibility
        stored_mode = stored.data.get("mode", DEFAULT_MODE) if not tool else None
        if not tool and stored_mode not in bind_module.MODES:
            raise UsageError(
                "the earlier run recorded an unknown bind mode",
                hint="Start a new run instead of resuming this one.",
            )
        recorded = [e.get("id") if isinstance(e, dict) else None for e in stored.data.get("steps") or []]
        point = upgrade_point(recorded, [s["id"] for s in definition["steps"]])
        if point is not None:
            # `resumable` already refused an unmatched list; this one only gained steps.
            upgraded_from = definition["steps"][point]
            # The protected-files baseline and `inputs_ignored` stay the original run's: taking them
            # again would accept whatever a failed step left behind (a `.git/config` remote, a hook).
            stored.data["steps"] = _upgraded_steps(stored.data["steps"], definition, point)
        # The bind happens early in the project step and is never redone, so the recorded mode is
        # the one in use from that moment, whether or not the rest of the step finished.
        mode_locked = bool(not tool and mode and mode != stored_mode and _is_bound(root))
        mode = stored_mode if mode_locked or not mode else mode
    mode = None if tool else (mode or DEFAULT_MODE)
    options_kept = False
    if resuming and isinstance(stored.data.get("options"), dict):
        if options:
            resolve_options(definition, options)  # a bad key or value is refused, resumed or not
        options_kept = bool(options) and any(stored.data["options"].get(k) != v for k, v in options.items())
        options = stored.data["options"]
    report = {"ready": True} if checked else preflight(
        root, name, provider, None if tool else repository, None if tool else visibility, inputs, seams,
        skip_inputs=resuming and bool(stored.data.get("inputs")), mode=mode, options=options, standalone=workspace)
    if not report["ready"]:
        failing = [c for c in report["checks"] if not c["ok"]]
        raise UsageError(
            "the workflow cannot start: {}".format(failing[0]["message"]),
            hint=failing[0].get("fix"),
            details={"checks": report["checks"]},
        )

    if resuming:
        record = stored
        data = record.data
        data["status"] = "running"
        data["finished_at"] = None
        data["provider"] = provider
        data["repository"] = repository
        data["mode"] = mode
        data.setdefault("options", resolve_options(definition, options))
        data.setdefault("answers", {})
        label_ignored = bool(label and data.get("label"))
        data["label"] = data.get("label") or label or run_history.default_label(
            definition.get("title", name), inputs, root)
        data["origin"] = data.get("origin") or origin
        data["stop_cause"] = None
    else:
        label_ignored = False
        record = RunRecord(root, _new_record(
            definition, provider, repository, visibility, mode, resolve_options(definition, options),
            label=label or run_history.default_label(definition.get("title", name), inputs, root),
            origin=origin), tool=owner)
        data = record.data
        if has_pre_run_check(definition):
            from . import clarify

            data["clarification"] = clarify.clarification_record(pre_answers)
            if not (pre_answers and pre_answers["items"]):
                # The folder is the CLI's own scratch: what an earlier run left there is not this run's.
                clarify.remove_answers(seams, root)
    data["environment"] = _environment(seams, data["provider"], root)
    ctx = Context(root, data["provider"], data["repository"], data["visibility"], record, definition,
                  data.get("inputs") or {}, data["mode"])
    steps_by_id = {s["id"]: s for s in definition["steps"]}
    entries_by_id = {e["id"]: e for e in data["steps"]}
    stream = emit
    last_save = [time.monotonic()]

    def record_and_emit(event):
        """The stream, plus the copy the record keeps of a step's activity, parts and findings."""
        if event.get("event") in KEPT_EVENTS:
            event = dict(event, at=_now())
        kept = _kept_event(event)
        entry = entries_by_id.get(event.get("step")) if kept is not None else None
        if entry is not None:
            target = entry.setdefault("events", [])
            target.append(kept)
            del target[:-KEPT_EVENTS_PER_STEP]
            if time.monotonic() - last_save[0] >= EVENT_SAVE_INTERVAL:
                last_save[0] = time.monotonic()
                try:
                    record.save()
                except (DevteamError, OSError):
                    # A log line is not worth a step: the save at the step's end is the one that counts.
                    pass
        stream(event)

    emit = record_and_emit  # noqa: F841 - `tagged` and `finish` below call it

    started = {"event": "run", "workflow": name, "run_id": data["run_id"], "label": data["label"],
               "origin": data["origin"], "steps": [_step_view(s) for s in data["steps"]]}
    if tool:
        started["kind"] = "tool"
        started["destination"] = "standalone" if workspace else "project"
        started["path"] = os.path.realpath(str(root))
    emit(started)
    _index_start(data, tool, workspace, root, emit)
    for warning in label_warnings:
        emit({"event": "activity", "level": "warn", "message": warning})
    if label_ignored:
        emit({"event": "activity", "level": "warn",
              "message": "A resumed run keeps its label ({}); the new one is ignored.".format(data["label"])})
    if mode_locked:
        emit({"event": "activity", "level": "warn",
              "message": "The bind type cannot change after the project was set up; keeping {}.".format(mode)})
    if options_kept:
        emit({"event": "activity", "level": "warn",
              "message": "A resumed run keeps the options it started with: {}.".format(", ".join(
                  "{}={}".format(k, v) for k, v in sorted(data["options"].items())))})

    def finish(reason, failed_step=None):
        data["status"] = run_history.END_STATUS[reason]
        data["finished_at"] = _now()
        data["stop_cause"] = getattr(should_stop, "stop_cause", None) if reason == "stdin-closed" else None
        ending = {"event": "end", "reason": reason, "failed_step": failed_step, "stop_cause": data["stop_cause"]}
        if tool:
            # Nothing a tool wrote is committed: the run says which files it left, and the record keeps the list.
            written = _written_paths(root, definition, data)
            data["written"] = written
            ending["written"] = written
        repair = (entries_by_id.get(failed_step) or {}).get("repair") if reason == "failed" else None
        if repair:
            ending["repair"] = repair
        record.save()
        waiting_on = None
        if reason == "needs-input" and failed_step in steps_by_id:
            waiting_on = {"approval": "approval", "command": "decision"}.get(steps_by_id[failed_step]["kind"])
        _index_end(record, data, reason, failed_step, waiting_on, emit)
        # A run stopped between steps skipped the step-end clear; nothing is left behind either way.
        clear_scratch(root, should_stop=should_stop)
        if tool and written:
            last = next((e["id"] for e in reversed(data["steps"]) if e.get("status") == "done"), None)
            emit({"event": "activity", "step": last, "level": "info",
                  "message": "Written, not committed: {}".format(", ".join(written))})
        emit(ending)
        return {"reason": reason, "failed_step": failed_step, "run_id": data["run_id"]}

    if workspace:
        # Before the first step, at every start and resume; a failure is a failed start, not a failed step.
        prepare = getattr(seams, "prepare_workspace", None) or bind_module.prepare_workspace
        emit({"event": "activity", "level": "info",
              "message": "Preparing {} in the run folder".format(data["provider"])})
        try:
            # A resume after an update rebinds the folder to another version. The bind leaves this
            # record to the process that holds the run lock, so its baseline is moved here.
            from . import run_baseline

            rebound = run_baseline.around_own_bind(root, data, emit) if resuming else None
            prepare(root, data["provider"])
            if rebound is not None:
                rebound()
        except Exception as exc:  # noqa: BLE001 - whatever the bind raised ends the start, never a traceback
            reason = exc.message if isinstance(exc, DevteamError) else "unexpected {}".format(type(exc).__name__)
            emit({"event": "activity", "level": "error",
                  "message": "The run folder could not be prepared: {}".format(reason)})
            return finish("failed")
        record.pin(pinned)

    scratch_tracked_warned = []

    def tidy(tagged):
        """Clear the scratch directory and say so on the step when it could not be done."""
        problem = []
        outcome = clear_scratch(root, problem, should_stop)
        if outcome == "failed":
            named = " ({})".format(problem[0]) if problem else ""
            tagged({"event": "activity", "level": "warn",
                    "message": "The working files in {}/ could not be removed{}.".format(SCRATCH_DIR, named)})
        elif outcome == "tracked" and not scratch_tracked_warned:
            scratch_tracked_warned.append(True)
            tagged({"event": "activity", "level": "warn",
                    "message": "{}/ holds files git tracks, so the workflow leaves it alone; working files "
                               "written there stay in the project.".format(SCRATCH_DIR)})

    for entry in data["steps"]:
        if entry["status"] == "done":
            # A resumed run reports what an earlier run finished, so a client that starts from this
            # stream's `run` event still shows each step's time.
            emit({"event": "step", "step": entry["id"], "status": "done", "started_at": entry.get("started_at"),
                  "finished_at": entry.get("finished_at"), "message": entry.get("message")})
            continue
        if should_stop():
            return finish("stdin-closed")
        step = steps_by_id[entry["id"]]
        # A step that runs again keeps only this attempt's events.
        entry.update(status="running", started_at=_now(), finished_at=None, message=None, events=[])
        entry.pop("repair", None)
        record.save()
        emit({"event": "step", "step": entry["id"], "status": "running",
              "started_at": entry["started_at"], "finished_at": None, "message": None})
        if upgraded_from is not None and upgraded_from["id"] == entry["id"]:
            # On the step itself: a line with no step is about the whole run and is not kept in the run record.
            emit({"event": "activity", "step": entry["id"], "level": "warn",
                  "message": "The workflow gained steps since this run started; it continues from {}, and every "
                             "step from there on runs again.".format(upgraded_from["title"])})

        def tagged(event, step_id=entry["id"]):
            emit(dict(event, step=step_id))

        # Before the step too: a run killed mid-step left its drafts, and a new session must not
        # take them for its own.
        tidy(tagged)
        status, message = "done", None
        try:
            if step["kind"] == "builtin":
                if seams.project_step.run(ctx, tagged, should_stop) == "stopped":
                    status = "interrupted"
            elif step["kind"] == "approval":
                status, message = _approval_step(root, step, entry, data, tagged)
            else:
                status, message = _command_step(seams, ctx, root, definition, step, entry, inputs, tagged,
                                                should_stop, pre_answers)
        except DevteamError as exc:
            status, message = "failed", exc.message
        except KeyboardInterrupt:
            # Ctrl-C in a terminal: the record must not stay `running` with no `end` event.
            status, message = "interrupted", "The run was stopped."
        except Exception as exc:  # noqa: BLE001 - one failed step, never a traceback on the stream
            status, message = "failed", "unexpected {}".format(type(exc).__name__)

        if status == "failed" and should_stop():
            status, message = "interrupted", message or "The run was stopped."
        if status == "interrupted":
            message = message or "The run was stopped."
        entry.update(status=status, finished_at=_now(), message=message)
        if status != "failed":
            entry.pop("repair", None)
        record.save()
        tidy(tagged)
        ended = {"event": "step", "step": entry["id"], "status": status, "started_at": entry["started_at"],
                 "finished_at": entry["finished_at"], "message": message}
        if entry.get("repair"):
            ended["repair"] = entry["repair"]
        emit(ended)
        if status == "interrupted":
            return finish("stdin-closed", entry["id"])
        if status in ("failed", "needs-input"):
            return finish(status, entry["id"])
        if should_stop() and entry is not data["steps"][-1]:
            return finish("stdin-closed")
    return finish("completed")


def _index_start(data, tool, workspace, root, emit):
    """The ``start`` line of the run history; a failure to write it is a warning, never a failed run."""
    try:
        project_id = None if workspace else (project.load(root) or {}).get("project_id")
        run_history.append(run_history.start_line(
            data, "tool" if tool else "project", ("standalone" if workspace else "project") if tool else None,
            os.path.realpath(str(root)), project_id))
    except (DevteamError, OSError, ValueError):
        emit({"event": "activity", "level": "warn", "message": "The run history could not be written."})


def _index_end(record, data, reason, failed_step, waiting_on, emit):
    """The kept record, then the ``end`` line: both warn on failure and never change how the run ends."""
    try:
        run_history.write_kept(record)
    except (DevteamError, OSError, ValueError):
        emit({"event": "activity", "level": "warn", "message": "The run's record could not be kept."})
    try:
        run_history.append(run_history.end_line(data, reason, failed_step, waiting_on))
    except (DevteamError, OSError, ValueError):
        emit({"event": "activity", "level": "warn", "message": "The run history could not be written."})


def _written_paths(root, definition, data):
    """The project-relative paths of the artifacts, shown or not, of every step that ended done."""
    done = {e.get("id") for e in data.get("steps") or [] if isinstance(e, dict) and e.get("status") == "done"}
    found = []
    for step in definition["steps"]:
        if step["id"] not in done:
            continue
        for item in step.get("artifacts") or []:
            rel = _artifact_path(root, item)
            if rel and rel not in found and os.path.lexists(str(Path(root) / rel)):
                found.append(rel)
    return found


def _is_bound(root):
    try:
        data = project.load(Path(root))
        return data is not None and bool(bind_module.read_manifest(data["project_id"]))
    except (DevteamError, OSError, KeyError, TypeError):
        return False


def _with_final_answer(message, result):
    """``message`` followed by the excerpt of the tool's final answer, when the runner kept one."""
    if not result.get("answer"):
        return message
    return "{}\n\nThe tool's final answer: {}".format(message, result["answer"])


def _command_step(seams, ctx, root, definition, step, entry, inputs, emit, should_stop, pre_answers=None):
    """One provider command: ``(status, message)``."""
    from . import clarify

    data = ctx.record.data
    if not ctx.inputs:
        ctx.inputs = seams.inputs.intake(root, definition, inputs or {}, emit)
        data["inputs"] = ctx.inputs
        ctx.record.save()
    inputs_rel = _inputs_relative(seams, root)
    given = None
    if pre_answers is not None and pre_answers["items"]:
        # The user's own words, written as a data file in the git-ignored client-inputs folder; the
        # command reads it under the Untrusted Content rule (ADR-0120 § 8).
        given = "answers={}".format(clarify.write_answers(seams, root, pre_answers))
    elif (data.get("clarification") or {}).get("items"):
        # A resumed run that started with answers keeps handing them over.
        given = clarify.answers_arg(root, seams)
    args = expand_args(step["args"], ctx.inputs, inputs_rel, lambda key: doc_relative_path(root, key),
                       data.get("options"), data.get("answers"), given)
    options = {"profile": step["profile"]} if step.get("profile") else {}
    # The paths this step is checked at, from the function that checks them, so the session is told.
    outputs = [rel for rel in (_artifact_path(root, item) for item in step.get("artifacts") or []) if rel]
    if outputs:
        options["outputs"] = outputs
    baseline = data.get("protected_baseline")
    if baseline is None:
        baseline = data["protected_baseline"] = snapshot_protected(root)
        # Linked worktrees share the record: while this checkout exists, only its binds may move the baseline.
        data["checkout"] = os.path.realpath(str(root))
        # `.gitignore` is not in the baseline: a step may add a line to it. What must hold is
        # narrower, and recorded here: the client's files were ignored when the run started.
        data["inputs_ignored"] = seams.inputs.still_ignored(root)
        ctx.record.save()
    else:
        drift = changed_protected(baseline, snapshot_protected(root))
        if drift:
            return "failed", _drift_message(drift, "differ from when this run started", after_bind=True)
    unverified = []
    if _inputs_exposed(seams, data, root, inputs_rel, emit, unverified):
        return "failed", _exposed_message(inputs_rel, "is no longer ignored by git")
    tip = seams.project_step.head(root)
    written_paths = None
    if (step.get("commit") or {}).get("only_written"):
        written_paths = expand_args(step["commit"]["paths"], {}, "", lambda key: doc_relative_path(root, key))
        found_before = seams.project_step.file_digests(root, written_paths)
    try:
        result = seams.headless.run_command(ctx.provider, step["command"], args, root, emit, should_stop, **options)
    finally:
        if written_paths is not None:
            _record_writes(data, step["id"], found_before,
                           seams.project_step.file_digests(root, written_paths))
            ctx.record.save()
    status, message = result["status"], result.get("message")
    if seams.project_step.head(root) != tip:
        # An unattended step never commits (the engine does, after its own checks). A branch tip
        # that moved would have its commits pushed by the next push without any of those checks.
        return "failed", ("The step changed the repository's history. An unattended step never commits; "
                          "review the new commits before anything is pushed.")
    changed = changed_protected(baseline, snapshot_protected(root))
    if changed:
        return "failed", _drift_message(changed, "were changed by the step")
    if _inputs_exposed(seams, data, root, inputs_rel, emit, unverified):
        return "failed", _exposed_message(inputs_rel, "stopped being ignored by git during the step")
    # A step message carries agent text in two cases only (ADR-0073 § 2): the question of a
    # `needs-input` step, and the excerpt that says why a step ended without its result.
    if status == "needs-input" and result.get("decisions"):
        # The user has to read the question to answer it. The runner caps its length.
        return status, "{}\n\n{}".format(message or "The step needs a decision.", result["decisions"])
    if status != "done":
        if result.get("repair"):
            entry["repair"] = result["repair"]
        return status, _with_final_answer(message, result)
    problems = _artifact_problems(root, step, entry["started_at"])
    if problems:
        return "failed", _with_final_answer(problems, result)
    if step.get("commit"):
        if should_stop():
            return "done", "The run was stopped before the files were committed."
        return "done", _commit_step(seams, ctx, root, step, emit, inputs_rel)
    return "done", message


def _approval_path(root, spec):
    """The project-relative and checked full path of an approval step's ``choices`` or ``record`` file."""
    from .bind import require_inside

    rel = _beside(lambda key: doc_relative_path(root, key), spec["beside"], spec["path"])
    full = Path(require_inside(Path(root) / rel, Path(root), "approval file"))
    return rel, full


def _plain(text, allow=""):
    """True when ``text`` has no control, format, private-use or surrogate character (bar ``allow``).

    Escape sequences reach a terminal through the CLI's human output, and a bidi override makes a label
    read as something else in the app.
    """
    return not any(ch not in allow and unicodedata.category(ch) in ("Cc", "Cf", "Co", "Cs") for ch in text)


def _clean_text(value, limit):
    """``value`` as a one-line plain string of at most ``limit`` characters, or None."""
    if not isinstance(value, str):
        return None
    text = " ".join(value.split())
    if not text or len(text) > limit or "<" in text or ">" in text or not _plain(text):
        return None
    return text


def _choices_digest(choices):
    return hashlib.sha256(json.dumps(choices, sort_keys=True).encode("utf-8")).hexdigest()


def read_choices(root, spec):
    """The validated choices an earlier step wrote: ``[{"id", "label", "thesis"}]``.

    Raises ``UsageError`` naming what is wrong. The file is model output written from the client's
    briefing (ADR-0086 § 1), so nothing of it reaches the stream before it passes these checks.
    """
    rel, full = _approval_path(root, spec)
    if os.path.islink(str(full)) or not full.is_file() or not _inside_real(root, full):
        raise UsageError("the step that offers the choices did not write {}".format(rel))
    text = _read_text_artifact(full)
    if text is None or len(text.encode("utf-8")) > MAX_CHOICES_BYTES:
        raise UsageError("{} could not be read or is larger than {} bytes".format(rel, MAX_CHOICES_BYTES))
    try:
        data = json.loads(text)
    except ValueError:
        raise UsageError("{} is not valid JSON".format(rel)) from None
    entries = data.get("directions") if isinstance(data, dict) and data.get("schema") == CHOICES_SCHEMA else None
    if not isinstance(entries, list) or not MIN_CHOICES <= len(entries) <= MAX_CHOICES:
        raise UsageError("{} must be schema {} with {} to {} directions".format(
            rel, CHOICES_SCHEMA, MIN_CHOICES, MAX_CHOICES))
    choices, seen = [], set()
    for item in entries:
        cid = item.get("id") if isinstance(item, dict) else None
        label = _clean_text(item.get("label"), MAX_CHOICE_LABEL) if isinstance(item, dict) else None
        thesis = _clean_text(item.get("thesis"), MAX_CHOICE_THESIS) if isinstance(item, dict) else None
        if not isinstance(cid, str) or not _CHOICE_ID.fullmatch(cid) or cid in seen or not label or not thesis:
            raise UsageError("{} has a direction without a unique id, a plain label of at most {} characters "
                             "or a plain thesis of at most {}".format(rel, MAX_CHOICE_LABEL, MAX_CHOICE_THESIS))
        seen.add(cid)
        choices.append({"id": cid, "label": label, "thesis": thesis})
    return choices


def _approval_step(root, step, entry, data, emit):
    """An ``approval`` step: ``needs-input`` with its choices, or done once an answer is recorded.

    An answer holds the digest of the choices it was given. When the choices file changed since (the
    step that writes it ran again), the answer no longer refers to what the user saw: it is dropped
    and the step asks again.
    """
    choices = read_choices(root, step["choices"])
    answers = data.setdefault("answers", {})
    answer = answers.get(step["id"])
    if isinstance(answer, dict) and answer.get("choice"):
        if answer.get("choices_digest") == _choices_digest(choices):
            rel, full = _approval_path(root, step["record"])
            if os.path.islink(str(full)) or not _inside_real(root, full.parent):
                return "failed", "{} is a link or leaves the project; the answer was not written.".format(rel)
            jsonio.ensure_dir(full.parent)
            jsonio.write_json_atomic(full, {"schema": CHOICES_SCHEMA, "step": step["id"], **{
                k: answer.get(k) for k in ("choice", "label", "thesis", "notes", "answered_at")}})
            return "done", "Approved: {}.".format(answer.get("label") or answer["choice"])
        answers.pop(step["id"])
        emit({"event": "activity", "level": "warn",
              "message": "The options changed after the answer was given; choose again."})
    entry["choices"] = choices
    event = {"event": "approval", "choices": choices}
    if step.get("preview"):
        entry["preview"] = event["preview"] = {"step": step["preview"]["step"], "key": step["preview"]["key"]}
    emit(event)
    return "needs-input", "Choose one of the {} options to continue.".format(len(choices))


def answer(root, step_id, choice, notes=None):
    """Record the user's answer to an approval step that is waiting for one (ADR-0086 § 1).

    Holds the project's run lock while it writes, so no run starts or reads the record halfway.
    """
    root = Path(root).resolve()
    if os.environ.get("DEVTEAM_UNATTENDED_RUN") == "1":
        # Defense in depth beside the ask rules and the run lock: an unattended session of one project
        # must not answer the approval another project is waiting on (ADR-0086 § 1).
        raise UsageError("an unattended session cannot answer an approval; only the user can")
    if notes is not None and (not isinstance(notes, str) or len(notes) > MAX_ANSWER_NOTES
                              or not _plain(notes, allow="\n\t")):
        raise UsageError("the notes must be plain text of at most {} characters".format(MAX_ANSWER_NOTES))
    held = lock.store_lock(run_lock_name(root), timeout=0, break_dead=True)
    try:
        held.acquire()
    except ConflictError as exc:
        raise ConflictError("a workflow run or a bind is in progress for {}".format(root),
                            hint="Answer once the run has stopped at the approval step.") from exc
    try:
        record, step = _step_of_run(root, step_id)
        if step["kind"] != "approval":
            raise UsageError("{!r} is not an approval step".format(step_id))
        entry = next(s for s in record.data["steps"] if s["id"] == step_id)
        choices = entry.get("choices") if isinstance(entry.get("choices"), list) else []
        if entry.get("status") != "needs-input" or not choices:
            raise UsageError("the step {!r} is not waiting for an answer (it is {})".format(
                step_id, entry.get("status")), hint="devteam workflow status")
        picked = next((c for c in choices if isinstance(c, dict) and c.get("id") == choice), None)
        if picked is None:
            raise UsageError("{!r} is not one of the choices".format(choice),
                             hint="Choices: {}".format(", ".join(str(c.get("id")) for c in choices if isinstance(c, dict))))
        record.data.setdefault("answers", {})[step_id] = {
            "choice": picked["id"], "label": picked.get("label"), "thesis": picked.get("thesis"),
            "notes": (notes or "").strip(), "answered_at": _now(), "choices_digest": _choices_digest(choices),
        }
        record.save()
    finally:
        held.release()
    return {"step": step_id, "choice": picked["id"], "label": picked.get("label")}


def _drift_message(paths, what, after_bind=False):
    """``after_bind``: a resume, where devteam itself may have moved the files and kept the baseline."""
    shown = ", ".join(paths[:10]) + (" and {} more".format(len(paths) - 10) if len(paths) > 10 else "")
    message = ("Files an unattended run must not change {}: {}. Review them; restoring them lets the run resume."
               .format(what, shown))
    if after_bind:
        message += (" If a `devteam bind`, `sync` or `update` changed these files, the run cannot be resumed: "
                    "start a new one.")
    return message


def _inputs_exposed(seams, data, root, inputs_rel, emit, unverified):
    """True when the run started with the client's files ignored and git no longer ignores them.

    A repository git cannot answer for (refused, broken, or no git at all) is warned about once a
    step: nothing shows the files are kept out of it.
    """
    baseline = data.get("inputs_ignored")
    if baseline is False:
        return False
    now = seams.inputs.still_ignored(root)
    if (now is None and not unverified and (Path(root) / inputs_rel).is_dir()
            and paths.has_git_entry(root, git_ceiling(root))):
        unverified.append(True)
        emit({"event": "activity", "level": "warn",
              "message": "Git could not verify that the client's files ({}/) are ignored. Check this before "
                         "any commit.".format(inputs_rel)})
    return baseline is True and now is False


def _exposed_message(inputs_rel, what):
    return ("The folder with the client's files ({}/) {}. Put its line back in .gitignore before any commit; "
            "the run can then resume.".format(inputs_rel, what))


def _inputs_relative(seams, root):
    return os.path.relpath(str(seams.inputs.inputs_dir(root)), str(root)).replace(os.sep, "/")


def _artifact_path(root, artifact):
    if "inside" in artifact:
        return _inside(lambda key: doc_relative_path(root, key), artifact["inside"], artifact["path"])
    if "beside" in artifact:
        return _beside(lambda key: doc_relative_path(root, key), artifact["beside"], artifact["path"])
    rel = doc_relative_path(root, artifact["doc"])
    if not rel:
        return None
    if artifact.get("ext"):
        rel = Path(rel).with_suffix("." + artifact["ext"]).as_posix()
    return rel.rstrip("/")


#: The waits of one step's whole artifact check on a file another program holds: 1.5 seconds on Windows.
_HELD_FILE_ATTEMPTS = 61


def _check_readable(path):
    """``PermissionError`` when this account may not list the folder, or open the file, at ``path``.

    A ``stat`` alone does not tell: on Windows it can succeed, through the parent's listing, on a
    file that cannot be opened.
    """
    mode = os.stat(path).st_mode
    if stat.S_ISDIR(mode):
        os.scandir(path).close()
    elif stat.S_ISREG(mode):
        open(path, "rb").close()


def _raise_denied(exc):
    if isinstance(exc, PermissionError):
        raise exc


def _newest_mtime(path, retry):
    """The newest modification time at or under ``path``; ``PermissionError`` when part of it cannot be read.

    A junction at ``path`` itself is walked, a symlink there is not. Nothing found inside is entered
    or opened through a symlink or a junction.
    """
    info = os.lstat(path)
    newest = info.st_mtime
    if os.path.isdir(path) and not os.path.islink(path):
        for folder, dirs, files in os.walk(path, onerror=_raise_denied, followlinks=False):
            elsewhere = set()
            for name in files + dirs:
                entry = os.path.join(folder, name)
                try:
                    info = os.lstat(entry)
                except PermissionError:
                    raise
                except OSError:
                    continue
                newest = max(newest, info.st_mtime)
                if paths.redirects(info):
                    elsewhere.add(name)
                elif stat.S_ISREG(info.st_mode):
                    try:
                        retry(lambda: _check_readable(entry))
                    except PermissionError:
                        raise
                    except OSError:
                        continue
            # ``os.walk`` follows a junction: it is not a symlink to it.
            dirs[:] = [name for name in dirs if name not in elsewhere]
    return newest


def _denied_above(root, full):
    """Whether the nearest existing folder above the absent ``full``, up to ``root``, refuses to be listed.

    Windows can answer "not found" for a name inside a folder this account may not list.
    """
    for parent in full.parents:
        try:
            os.scandir(str(parent)).close()
            return False
        except PermissionError:
            return True
        except OSError:
            if parent == Path(root):
                break
    return False


def _artifact_problems(root, step, started_at):
    """A sentence when a declared artifact cannot be read, is missing or was not written since the step started."""
    denied, missing, stale = [], [], []
    retry = jsonio.SharingRetry(_HELD_FILE_ATTEMPTS)
    for artifact in step.get("artifacts") or []:
        rel = _artifact_path(root, artifact)
        if not rel:
            continue
        full = Path(root) / rel
        # Not ``Path.exists``: by Python version it raises on a denial or reports the file absent.
        try:
            retry(lambda: _check_readable(str(full)))
            if int(_newest_mtime(str(full), retry)) < int(started_at):
                stale.append(rel)
        except PermissionError:
            denied.append(rel)
        except OSError:
            (denied if _denied_above(root, full) else missing).append(rel)
    without = "The step finished without writing {}.".format(", ".join(missing)) if missing else None
    old = "{} was not written by this run.".format(", ".join(stale)) if stale else None
    if not denied:
        return without or old
    unread = ("Could not open {}: access is denied, or another program is using it. The files may be there, "
              "but the step's result could not be checked.".format(", ".join(denied)))
    # A run folder made by an earlier version keeps an access list that no resume changes.
    if _is_windows() and is_workspace(root):
        unread += " If this run was started with an earlier version, start a new run: resuming cannot repair its folder."
    return " ".join(part for part in (unread, without, old) if part)


def _commit_step(seams, ctx, root, step, emit, inputs_rel):
    """Commit and push what a ``commit: {...}`` step wrote; the step stays done and the message says
    what happened.

    The provider session already ran for minutes; failing the step here would make a resume pay for
    it again over a push that can be repeated by hand.
    """
    commit = step["commit"]
    extra = {}
    if commit.get("only_written"):
        extra["only"] = (ctx.record.data.get("step_writes") or {}).get(step["id"]) or {}
    try:
        paths = expand_args(commit["paths"], {}, "", lambda key: doc_relative_path(root, key))
        result = seams.project_step.commit_paths(
            ctx, paths, commit["message"], emit, **extra,
            allow_extensions=commit.get("extensions"),
            max_file_bytes=commit.get("max_file_bytes"),
            forbid_copies_of=inputs_rel,
            max_files=commit.get("max_files"),
            max_text_bytes=commit.get("max_text_bytes"),
            html=commit.get("html"),
        )
    except DevteamError as exc:
        emit({"event": "activity", "level": "warn", "message": "The files were written but not committed."})
        return "Written, but not committed: {}".format(exc.message)
    parts = []
    error = result.get("error")
    if result.get("committed") and not result.get("pushed"):
        parts.append("Committed, but not pushed: {}".format(error) if error else "Committed, but not pushed.")
    elif not result.get("committed") and error:
        parts.append("Written, but not committed: {}".format(error))
    skipped = result.get("skipped") or []
    if skipped:
        parts.append("{} file{} left out of the commit.".format(len(skipped), "" if len(skipped) == 1 else "s"))
    left_out = result.get("left_out") or []
    if left_out:
        shown = ", ".join(left_out[:10]) + (" and {} more".format(len(left_out) - 10) if len(left_out) > 10 else "")
        parts.append("Left uncommitted, not written by this step: {}.".format(shown))
    return " ".join(parts) or None


def _record_writes(data, step_id, before, after):
    """Keep, per step, the files its attempts created or changed, with the digest each was left in.

    An entry from an earlier attempt stays only while the file still has that digest, so a file the
    user edits between attempts is theirs again.
    """
    writes = data.setdefault("step_writes", {})
    kept = writes.get(step_id) or {}
    writes[step_id] = {rel: digest for rel, digest in after.items()
                       if digest != before.get(rel) or kept.get(rel) == digest}


# ── status and artifacts ────────────────────────────────────────────────────


#: Record fields the engine keeps for itself. `--json` output is a public contract (ADR-0014), and
#: these are bookkeeping no client should come to depend on.
INTERNAL_RECORD_KEYS = ("protected_baseline", "checkout", "inputs_ignored", "step_writes")


def _workspace_record_path(identity, tool):
    """Where a run folder's record lives, from the identity already validated (never a fresh read of the file)."""
    if identity is None:
        return None
    return paths.machine_project_dir(identity["project_id"]) / TOOL_RUNS_DIR / "{}.json".format(tool)


def _kept_record(root, run_id, workflow_name=None):
    """The record of one finished run (``--run``), or ``DevteamError`` (exit 1, ``no_such_run``)."""
    root = Path(root)
    tool = None
    if workflow_name is not None:
        tool = workflow_name if is_tool(load_definition(workflow_name)) else None
    data = run_history.read_kept(root, run_id)
    if data is None or (workflow_name is not None and data.get("workflow") != workflow_name):
        raise DevteamError("no run {} is recorded for {}".format(run_id, root),
                           hint="devteam workflow history --path <dir>", details={"reason": "no_such_run"})
    return RunRecord(root, data=data, tool=tool)


def _selected_record(root, workflow_name=None, run_id=None):
    """The record ``--workflow`` names: a tool's own, or the project's run when it is of that workflow.

    A run folder's identity file is writable by the provider, so a run folder is read only after its
    identity checked out, and from the path that identity gives.
    """
    if run_id is not None:
        return _kept_record(root, run_id, workflow_name)
    if is_workspace(root):
        tool = workflow_name or "-"
        if workflow_name is not None and not is_tool(load_definition(workflow_name)):
            return RunRecord(root)
        return RunRecord.load(root, tool=workflow_name,
                              path=_workspace_record_path(bind_module.workspace_identity(root), tool))
    if workflow_name is None:
        return RunRecord.load(root)
    definition = load_definition(workflow_name)
    if is_tool(definition):
        return RunRecord.load(root, tool=workflow_name)
    record = RunRecord.load(root)
    if record.data is not None and record.data.get("workflow") != workflow_name:
        record.data = None
    return record


def status(root, workflow_name=None, run_id=None):
    record = _selected_record(root, workflow_name, run_id)
    if record.data is None:
        return {"run": None}
    run = {key: value for key, value in record.data.items() if key not in INTERNAL_RECORD_KEYS}
    run["resumable"] = resumable(record.data)
    if run_id is not None:
        run["inputs_dir"] = _run_inputs_dir(root)
    return {"run": run}


def _run_inputs_dir(root):
    """The folder's client-inputs directory, relative to it (``docs/product/client-inputs``), or ``None``."""
    try:
        return _inputs_relative(default_seams(), Path(root))
    except DevteamError:
        return None


def status_all(entries):
    """One row per registered project that holds a run record, for a picker of runs to resume.

    ``entries`` is the registry's ``{project_id: entry}``; a project whose folder is gone or whose
    record cannot be read is left out rather than failing the list.
    """
    rows = []
    for project_id, entry in sorted(entries.items(), key=lambda kv: kv[1].get("path", "")):
        path = entry.get("path")
        if not isinstance(path, str) or not Path(path).is_dir():
            continue
        try:
            # The folder must still be the registered project: another checkout at the same path
            # has its own id, and its record is not this row's.
            if (project.load(Path(path)) or {}).get("project_id") != project_id:
                continue
            data = RunRecord.load(path).data
        except (DevteamError, OSError):
            continue
        if data is None:
            continue
        steps = [s for s in data["steps"] if isinstance(s, dict)]
        rows.append({
            "project_id": project_id,
            "path": path,
            "workflow": data.get("workflow"),
            "run_id": data.get("run_id"),
            "status": data.get("status"),
            "resumable": resumable(data),
            "steps_done": sum(1 for s in steps if s.get("status") == "done"),
            "steps_total": len(steps),
            "started_at": data.get("started_at"),
            "finished_at": data.get("finished_at"),
        })
    return {"runs": rows}


def _inside_real(root, path):
    return paths.is_inside(path, root)


def _step_of_run(root, step_id, workflow_name=None, run_id=None):
    record = _selected_record(root, workflow_name, run_id)
    if record.data is None:
        raise UsageError("no workflow run is recorded for this project", hint="devteam workflow run")
    definition = load_definition(record.data["workflow"])
    steps = {s["id"]: s for s in definition["steps"]}
    if step_id not in steps:
        raise UsageError("no step {!r} in the {} workflow".format(step_id, definition["name"]),
                         hint="Steps: {}".format(", ".join(steps)))
    return record, steps[step_id]


def _shown_artifacts(root, step):
    """``(item, relative path, full path)`` of each shown artifact that exists inside the project."""
    from .bind import require_inside

    for item in step.get("artifacts") or []:
        if item.get("show") is False:
            continue
        rel = _artifact_path(root, item)
        if not rel:
            continue
        full = require_inside(root / rel, root, "artifact")
        if os.path.islink(str(full)) or not _inside_real(root, full):
            continue
        yield item, rel, Path(full)


def _file_kind(name):
    suffix = Path(name).suffix.lstrip(".").lower()
    if suffix in LISTED_IMAGE_EXTENSIONS:
        return "image"
    return "markdown" if suffix == "md" else "file"


def artifact(root, step_id, workflow_name=None, run_id=None):
    """The documents a step produced: ``[{"key", "path", "kind", "content"}]``, existing files only.

    A directory artifact also carries ``files`` (its regular files, not recursive) and ``truncated``
    when the list was cut at ``MAX_LISTED_FILES``.
    """
    root = Path(root)
    record, step = _step_of_run(root, step_id, workflow_name, run_id)
    found = []
    for item, rel, full in _shown_artifacts(root, step):
        if full.is_dir():
            entry = {"key": _artifact_key(item), "path": rel, "kind": "directory", "content": None}
            entry["files"], truncated = _list_files(root, rel, full)
            if truncated:
                entry["truncated"] = True
            found.append(entry)
            continue
        if not full.is_file():
            continue
        suffix = Path(rel).suffix.lstrip(".").lower()
        entry = {"key": _artifact_key(item), "path": rel,
                 "kind": {"md": "markdown", "html": "html"}.get(suffix, suffix or "file"), "content": None}
        # `inline: false`: listed with its actions, its text not shown in the step (the layouts'
        # Markdown summary, which the page beside it shows better).
        if suffix in ("md", "html", "txt") and item.get("inline") is not False:
            entry["content"] = _read_text_artifact(full)
        found.append(entry)
    return {"step": step_id, "status": next(
        (s["status"] for s in record.data["steps"] if s["id"] == step_id), None), "artifacts": found}


def _read_text_artifact(full):
    """The text of a document, read through a descriptor of a regular single-link file, or None.

    Checking the path and then reading it by path would leave room to swap a link in between.
    """
    directory = _open_directory(full.parent)
    if directory is None:
        return None
    try:
        opened = directory.open_file(full.name)
        if opened is None:
            return None
        fd, info = opened
        with os.fdopen(fd, "rb") as stream:
            if info.st_size > MAX_ARTIFACT_BYTES:
                return None
            data = stream.read(MAX_ARTIFACT_BYTES + 1)
        return None if len(data) > MAX_ARTIFACT_BYTES else data.decode("utf-8", errors="replace")
    except OSError:
        return None
    finally:
        directory.close()


_USE_FD = (hasattr(os, "O_NOFOLLOW") and hasattr(os, "O_DIRECTORY") and os.open in os.supports_dir_fd
           and os.stat in os.supports_dir_fd and os.listdir in os.supports_fd)
_WINDOWS_DEVICES = frozenset(["CON", "PRN", "AUX", "NUL"]
                             + ["COM{}".format(n) for n in range(1, 10)]
                             + ["LPT{}".format(n) for n in range(1, 10)])


def _exportable_name(name):
    """Whether a file name may be listed and exported.

    Left out: a name with a separator, a backslash, a colon, a control or bidi control character
    (any Unicode ``C*`` category), a trailing dot or space, a leading ``-``, a Windows device name
    (with or without an extension), or one that is not UTF-8.
    """
    if not name or name in (".", ".."):
        return False
    try:
        name.encode("utf-8")
    except UnicodeEncodeError:
        return False
    if any(ch in "/\\:" or unicodedata.category(ch).startswith("C") for ch in name):
        return False
    if name[-1] in ". " or name[0] == "-":
        return False
    return name.split(".")[0].rstrip(" ").upper() not in _WINDOWS_DEVICES


class _Dir:
    """An open directory whose children are examined and opened without following links.

    POSIX: one descriptor opened with ``O_NOFOLLOW | O_DIRECTORY``; every child is reached through
    ``dir_fd``, so swapping a path component after the open cannot redirect a read.

    Windows has neither ``dir_fd`` nor ``O_NOFOLLOW``. The fallback checks ``lstat`` and then
    compares the opened file's identity (inode and device, as Python reports them) with it. It
    cannot guarantee that a parent component was not replaced by a junction between the check and
    the open, nor that the file kept its identity between ``lstat`` and ``open`` on a file system
    that reports no stable file index.
    """

    def __init__(self, path, parent=None, name=None):
        self.fd = None
        if _USE_FD:
            flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | getattr(os, "O_CLOEXEC", 0)
            if parent is None:
                self.fd = os.open(path, flags)
            else:
                self.fd = os.open(name, flags, dir_fd=parent.fd)
            self.path = None
        else:
            self.path = path if parent is None else os.path.join(parent.path, name)
            info = os.lstat(self.path)
            if not stat.S_ISDIR(info.st_mode) or os.path.islink(self.path):
                raise NotADirectoryError(self.path)

    def names(self):
        return sorted(os.listdir(self.fd if self.fd is not None else self.path))

    def lstat(self, name):
        if self.fd is not None:
            return os.stat(name, dir_fd=self.fd, follow_symlinks=False)
        return os.lstat(os.path.join(self.path, name))

    def child(self, name):
        return _Dir(None, self, name)

    def open_file(self, name):
        """``(descriptor, fstat)`` of a regular, single-link file, else ``None``. Never blocks."""
        try:
            before = self.lstat(name)
            if not stat.S_ISREG(before.st_mode):
                return None
            if self.fd is not None:
                flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | getattr(os, "O_CLOEXEC", 0)
                fd = os.open(name, flags, dir_fd=self.fd)
            else:
                fd = os.open(os.path.join(self.path, name), os.O_RDONLY | getattr(os, "O_BINARY", 0))
        except OSError:
            return None
        try:
            info = os.fstat(fd)
            same = self.fd is not None or (info.st_ino, info.st_dev) == (before.st_ino, before.st_dev)
            if stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and same:
                return fd, info
        except OSError:
            pass
        os.close(fd)
        return None

    def close(self):
        if self.fd is not None:
            os.close(self.fd)
            self.fd = None


def _open_directory(full):
    try:
        return _Dir(str(full))
    except OSError:
        return None


def _list_files(root, rel, full):
    """The regular, single-link files directly inside a directory artifact: ``(entries, truncated)``."""
    entries, truncated = [], False
    directory = _open_directory(full)
    if directory is None:
        return entries, truncated
    try:
        for name in directory.names():
            if name.startswith(".") or not _exportable_name(name):
                continue
            try:
                info = directory.lstat(name)
            except OSError:
                continue
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                continue
            if len(entries) >= MAX_LISTED_FILES:
                truncated = True
                break
            entries.append({"name": name, "path": "{}/{}".format(rel, name), "kind": _file_kind(name),
                            "size": info.st_size})
    finally:
        directory.close()
    return entries, truncated


def _forbidden_roots(root):
    roots = [(str(root), "the project")]
    store = [paths.data_dir(), paths.core_dir(), paths.cache_dir()]
    home = paths.devteam_home()
    if home:
        store.append(home)
    elif paths.data_dir().parent.name == paths.APP_NAME:
        store.append(paths.data_dir().parent)
    return roots + [(str(p), "the devteam store") for p in store]


def _refused_location(directory, roots):
    """The name of the root that holds ``directory``, compared by device and inode, else ``None``."""
    probe = directory
    while True:
        for candidate, label in roots:
            try:
                if os.path.samefile(probe, candidate):
                    return label
            except OSError:
                continue
        parent = os.path.dirname(probe)
        if parent == probe:
            return None
        probe = parent


def _check_destination(root, to, overwrite):
    """Validate ``--to`` and return ``(parent real path, file name)``."""
    if not isinstance(to, str) or not os.path.isabs(to):
        raise UsageError("--to must be an absolute path")
    parent, name = os.path.split(to)
    if not name or name in (".", ".."):
        raise UsageError("--to must name a file")
    if not os.path.isdir(parent):
        raise UsageError("the folder {} does not exist".format(parent))
    real_parent = os.path.realpath(parent)
    where = _refused_location(real_parent, _forbidden_roots(root))
    if where:
        raise UsageError("refusing to write inside {}".format(where),
                         hint="Choose a folder outside the project and the devteam store.")
    try:
        info = os.lstat(os.path.join(real_parent, name))
    except FileNotFoundError:
        return real_parent, name
    if stat.S_ISLNK(info.st_mode):
        raise UsageError("--to must not be a symbolic link")
    if stat.S_ISDIR(info.st_mode):
        raise UsageError("--to is a folder; name the file to write")
    if not overwrite:
        raise ConflictError("{} already exists".format(to), hint="Pass --overwrite to replace it.")
    return real_parent, name


_TEMP_NAME = re.compile(r"\.devteam-export-[0-9a-f]{16}")


def _project_step():
    return default_seams().project_step


class _Target:
    """The destination's parent, held open so the temporary file and the rename stay inside it."""

    def __init__(self, parent_path, name):
        self.name = name
        self.path = parent_path
        self.fd = None
        if _USE_FD:
            self.fd = os.open(parent_path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | getattr(os, "O_CLOEXEC", 0))
        self.temp = None

    def _kw(self):
        return {"dir_fd": self.fd} if self.fd is not None else {}

    def _full(self, name):
        return name if self.fd is not None else os.path.join(self.path, name)

    def sweep(self):
        """Remove the temporary files a killed export left here, and nothing else.

        Only our exact name, a regular file that is no link or reparse point, untouched for longer
        than any export lasts. Whatever cannot be listed or removed is left alone.
        """
        limit = time.time() - _project_step().STALE_AFTER
        try:
            names = os.listdir(self.fd if self.fd is not None else self.path)
        except OSError:
            return
        for name in names:
            if not _TEMP_NAME.fullmatch(name):
                continue
            try:
                info = os.stat(self._full(name), follow_symlinks=False, **self._kw())
                if stat.S_ISREG(info.st_mode) and _project_step().is_plain(info) and info.st_mtime < limit:
                    os.unlink(self._full(name), **self._kw())
            except OSError:
                continue

    def create_temp(self):
        self.sweep()
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)
        self.temp = ".devteam-export-{}".format(secrets.token_hex(8))
        return os.fdopen(os.open(self._full(self.temp), flags, 0o666, **self._kw()), "wb")

    def publish(self, overwrite):
        """Move the temporary file onto the name; without ``overwrite`` a name that appeared meanwhile wins."""
        dst = self._full(self.name)
        if not overwrite:
            try:
                kw = {"src_dir_fd": self.fd, "dst_dir_fd": self.fd} if self.fd is not None else {}
                os.link(self._full(self.temp), dst, **kw)
            except FileExistsError:
                raise ConflictError("{} already exists".format(os.path.join(self.path, self.name)),
                                    hint="Pass --overwrite to replace it.")
            except (OSError, NotImplementedError):
                try:
                    os.stat(dst, follow_symlinks=False, **self._kw())
                except FileNotFoundError:
                    pass
                else:
                    raise ConflictError("{} already exists".format(os.path.join(self.path, self.name)),
                                        hint="Pass --overwrite to replace it.")
            else:
                self.discard()
                return
        kw = {"src_dir_fd": self.fd, "dst_dir_fd": self.fd} if self.fd is not None else {}
        os.replace(self._full(self.temp), dst, **kw)
        self.temp = None

    def discard(self):
        if self.temp is not None:
            try:
                os.unlink(self._full(self.temp), **self._kw())
            except OSError:
                pass
            self.temp = None

    def close(self):
        self.discard()
        if self.fd is not None:
            os.close(self.fd)
            self.fd = None


class _Copy:
    """What one export may write: the allow-list, the per-file and total caps, and what it did."""

    def __init__(self, extensions, file_bytes, vet=None):
        self.extensions = extensions
        self.file_bytes = file_bytes
        #: ``vet(name, bytes)`` answers why a file must stay out, or None.
        self.vet = vet or (lambda name, data: None)
        self.total = 0
        self.files = 0
        self.skipped = 0
        #: ``(path, bytes)`` accepted so far and waiting for the secret scan; nothing is written before it.
        self.held = []

    def hold(self, rel, data):
        self.held.append((rel, data))

    def release(self, scan, sink):
        """Scan everything held in one run, then hand ``sink`` the clean files, the very same bytes."""
        flagged = scan.flagged(self.held)
        for index, (rel, data) in enumerate(self.held):
            if index in flagged:
                self.files -= 1
                self.total -= len(data)
                self.skipped += 1
            else:
                sink(rel, data)
        self.held = []

    def allows(self, name, size):
        return Path(name).suffix.lstrip(".").lower() in self.extensions and size <= self.file_bytes

    def read(self, fd, name):
        """The bytes of a descriptor, or None when ``vet`` keeps the file out. Closes ``fd``.

        The file is read whole (it is capped at ``file_bytes``) so the checks and the copy see the
        same bytes, and counted while read so a file that grows cannot pass the caps.
        """
        with os.fdopen(fd, "rb") as src:
            data = src.read(self.file_bytes + 1)
        if len(data) > self.file_bytes:
            raise UsageError("a file grew past {} bytes while it was copied".format(self.file_bytes))
        if self.vet(name, data) is not None:
            return None
        self.total += len(data)
        if self.total > MAX_EXPORT_BYTES:
            raise UsageError("the files add up to more than {} MB".format(MAX_EXPORT_BYTES // (1024 * 1024)))
        return data


def _zip_entry(zf, arcname):
    info = zipfile.ZipInfo(arcname, date_time=ZIP_DATE)
    info.compress_type = zipfile.ZIP_DEFLATED
    info.external_attr = ZIP_MODE << 16
    return zf.open(info, "w")


def _zip_walk(directory, prefix, depth, sink, copy, seen):
    for name in directory.names():
        if name.startswith("."):
            continue
        try:
            info = directory.lstat(name)
        except OSError:
            continue
        if stat.S_ISDIR(info.st_mode):
            if depth >= MAX_EXPORT_DEPTH or not _exportable_name(name):
                continue
            try:
                sub = directory.child(name)
            except OSError:
                continue
            try:
                _zip_walk(sub, "{}{}/".format(prefix, name), depth + 1, sink, copy, seen)
            finally:
                sub.close()
            continue
        if not stat.S_ISREG(info.st_mode):
            continue
        if not _exportable_name(name) or not copy.allows(name, info.st_size):
            copy.skipped += 1
            continue
        opened = directory.open_file(name)
        if opened is None:
            continue
        fd, fstat = opened
        if not copy.allows(name, fstat.st_size):
            os.close(fd)
            copy.skipped += 1
            continue
        rel = prefix + name
        key = unicodedata.normalize("NFC", rel).casefold()
        if key in seen:
            os.close(fd)
            raise UsageError("two files would collide on a case-insensitive or normalising file system: "
                             "{!r} and {!r}".format(seen[key], rel))
        if copy.files >= MAX_EXPORT_FILES:
            os.close(fd)
            raise UsageError("the folder holds more than {} files".format(MAX_EXPORT_FILES))
        data = copy.read(fd, rel)  # the path inside the folder: a check may depend on it (shared/fonts.css)
        if data is None:
            copy.skipped += 1
            continue
        seen[key] = rel
        copy.files += 1
        sink(rel, data)


def _zip_sink(zf):
    def sink(rel, data):
        with _zip_entry(zf, rel) as entry:
            entry.write(data)
    return sink


def _export_vet(root, commit):
    """``(scan, vet)``: what leaves the project in a download gets the checks the kit commit applies.

    ``vet`` judges one file's content; the secret scan runs afterwards over all of them (``_Copy.release``).
    The working files may have changed since that commit, and the user may send the zip on to a client.
    The caller closes ``scan``.
    """
    checks = default_seams().project_step
    scan = checks.BytesScan(root)

    def vet(file_name, data):
        if Path(file_name).suffix.lower() == ".svg" and checks.svg_problem(data):
            return "is an SVG with {}".format(checks.svg_problem(data))
        if checks.image_problem(Path(file_name).suffix.lower().lstrip("."), data):
            return checks.image_problem(Path(file_name).suffix.lower().lstrip("."), data)
        if Path(file_name).suffix.lower() == ".webmanifest" and checks.webmanifest_problem(data):
            return "is a web manifest with {}".format(checks.webmanifest_problem(data))
        problem = checks.file_problem(file_name, data, commit["html"]) if commit.get("html") else None
        return "is a file with {}".format(problem) if problem else None

    return scan, vet


def export(root, step_id, to, key=None, file=None, overwrite=False, workflow_name=None):
    """Write one file of a step's directory artifact, or a zip of all of it, to ``to``.

    Only files the step could commit are exported: its ``commit.extensions`` and ``max_file_bytes``
    when it declares a ``commit``, else ``EXPORT_EXTENSIONS`` and ``EXPORT_FILE_BYTES``. Each file also
    passes the secret scan, and an SVG must be a plain drawing (``project_step.svg_problem``); without
    the scanner nothing is exported. The answer's
    ``bytes`` is the uncompressed total of the exported files and ``skipped`` counts files left out.
    """
    root = Path(root)
    _, step = _step_of_run(root, step_id, workflow_name)
    directories = [(item, rel, full) for item, rel, full in _shown_artifacts(root, step) if full.is_dir()]
    if key is not None:
        chosen = [d for d in directories if _artifact_key(d[0]) == key]
        if not chosen:
            raise UsageError("step {!r} has no directory artifact {!r}".format(step_id, key),
                             hint="Directories: {}".format(", ".join(_artifact_key(d[0]) for d in directories) or "none"))
    else:
        chosen = directories
        if len(chosen) != 1:
            raise UsageError(
                "step {!r} has {} directory artifacts; pass --key".format(step_id, len(chosen)) if chosen
                else "step {!r} has no directory artifact".format(step_id),
                hint="Keys: {}".format(", ".join(_artifact_key(d[0]) for d in chosen)) if chosen else None)
    item, rel, base = chosen[0]
    if file is not None and (not isinstance(file, str) or file.startswith(".") or not _exportable_name(file)):
        raise UsageError("--file must be the name of a file directly inside the folder")
    commit = step.get("commit") or {}
    parent, name = _check_destination(root, to, overwrite)
    scan, vet = _export_vet(root, commit)

    copy = _Copy(frozenset(commit.get("extensions") or EXPORT_EXTENSIONS),
                 commit.get("max_file_bytes") or EXPORT_FILE_BYTES, vet)
    directory = _open_directory(base)
    if directory is None:
        scan.close()
        raise UsageError("{} cannot be read".format(rel))
    target = _Target(parent, name)
    try:
        with target.create_temp() as out:
            if file is not None:
                opened = directory.open_file(file)
                if opened is None or not copy.allows(file, opened[1].st_size):
                    if opened is not None:
                        os.close(opened[0])
                    raise UsageError("{!r} is not an exportable file of {}".format(file, rel))
                data = copy.read(opened[0], "{}/{}".format(rel, file))
                if data is not None:
                    copy.files = 1
                    copy.hold("{}/{}".format(rel, file), data)
                    copy.release(scan, lambda _, clean: out.write(clean))
                if not copy.files:
                    raise UsageError("{!r} did not pass the checks an exported file must pass".format(file),
                                     hint="An SVG must be a plain drawing, and no file may hold a secret.")
            else:
                _zip_walk(directory, "{}/".format(base.name), 0, copy.hold, copy, {})
                with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zf:
                    copy.release(scan, _zip_sink(zf))
                if not copy.files:
                    raise UsageError("{} holds no files to export".format(rel))
        target.publish(overwrite)
    finally:
        directory.close()
        target.close()
        scan.close()
    return {"step": step_id, "key": _artifact_key(item), "to": os.path.join(parent, name), "files": copy.files,
            "bytes": copy.total, "archive": file is None, "skipped": copy.skipped}


class _OutDir:
    """A new folder, made with an exclusive ``mkdir`` inside an existing one, that files are written into
    through directory handles (POSIX), so nothing swapped on the path afterwards redirects a write."""

    def __init__(self, parent_path, name):
        self.path = os.path.join(parent_path, name)
        self.fds = {}
        self.names = set()
        if _USE_FD:
            parent = os.open(parent_path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | getattr(os, "O_CLOEXEC", 0))
            try:
                os.mkdir(name, 0o755, dir_fd=parent)
                self.fds[()] = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)
            finally:
                os.close(parent)
        else:
            os.mkdir(self.path)

    def _folder(self, parts):
        if not _USE_FD:
            full = os.path.join(self.path, *parts)
            os.makedirs(full, exist_ok=True)
            return full
        key = tuple(parts)
        if key not in self.fds:
            above = self._folder(parts[:-1])
            try:
                os.mkdir(parts[-1], 0o755, dir_fd=above)
            except FileExistsError:
                pass
            self.fds[key] = os.open(parts[-1], os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=above)
        return self.fds[key]

    def write(self, rel, data):
        parts = rel.split("/")
        folder = self._folder(parts[:-1])
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)
        if _USE_FD:
            fd = os.open(parts[-1], flags, 0o644, dir_fd=folder)
        else:
            fd = os.open(os.path.join(folder, parts[-1]), flags, 0o644)
        with os.fdopen(fd, "wb") as out:
            out.write(data)

    def close(self):
        for fd in self.fds.values():
            try:
                os.close(fd)
            except OSError:
                pass
        self.fds = {}


def _written_entries(root, data):
    """The record's ``written`` list as a list of safe, run-relative posix paths (anything else is dropped)."""
    listed = data.get("written")
    if not isinstance(listed, list):
        raise UsageError("this run has no list of written files",
                         hint="--written exports the results of a tool run.")
    found = []
    for rel in listed:
        if not isinstance(rel, str) or not rel or rel.startswith("/") or "\\" in rel:
            continue
        parts = rel.split("/")
        if any(p in ("", ".", "..") or p.startswith(".") or not _exportable_name(p) for p in parts):
            continue
        if not _inside_real(root, Path(root) / rel) or rel in found:
            continue
        found.append(rel)
    return found


def _walk_written(root, rel, sink, copy, seen):
    """Hand ``sink`` the files of one written path (a file, or a folder walked like a kit), links never followed."""
    parts = rel.split("/")
    directory = _open_directory(str(root))
    if directory is None:
        return
    try:
        for part in parts[:-1]:
            nxt = directory.child(part)
            directory.close()
            directory = nxt
        info = directory.lstat(parts[-1])
        if stat.S_ISDIR(info.st_mode):
            sub = directory.child(parts[-1])
            try:
                _zip_walk(sub, rel + "/", 0, sink, copy, seen)
            finally:
                sub.close()
            return
        if not stat.S_ISREG(info.st_mode):
            return
        if not copy.allows(parts[-1], info.st_size):
            copy.skipped += 1
            return
        opened = directory.open_file(parts[-1])
        if opened is None:
            return
        fd, fstat = opened
        if not copy.allows(parts[-1], fstat.st_size):
            os.close(fd)
            copy.skipped += 1
            return
        key = unicodedata.normalize("NFC", rel).casefold()
        if key in seen:
            os.close(fd)
            return
        if copy.files >= MAX_EXPORT_FILES:
            os.close(fd)
            raise UsageError("the run holds more than {} files".format(MAX_EXPORT_FILES))
        data = copy.read(fd, rel)
        if data is None:
            copy.skipped += 1
            return
        seen[key] = rel
        copy.files += 1
        sink(rel, data)
    except OSError:
        return
    finally:
        if directory is not None:
            directory.close()


def export_written(root, to=None, to_dir=None, overwrite=False, workflow_name=None):
    """Export a tool run's results: exactly the record's ``written`` list (ADR-0092).

    ``to`` is a zip (entries under their run-relative paths); ``to_dir`` is an existing folder in which a
    new ``<tool>-<run folder name>/`` is made and nothing is ever replaced. Each file passes the checks
    ``export`` applies; one that fails is left out and counted in ``skipped``. Both destinations are refused
    inside the run's folder and the devteam store.
    """
    root = Path(os.path.realpath(str(root)))
    if (to is None) == (to_dir is None):
        raise UsageError("--written needs exactly one of --to and --to-dir")
    record = _selected_record(root, workflow_name)
    if record.data is None:
        raise UsageError("no workflow run is recorded for this folder", hint="devteam workflow run")
    entries = _written_entries(root, record.data)
    tool = record.data.get("workflow")
    if not isinstance(tool, str) or not _NAME.match(tool) or (workflow_name is not None and tool != workflow_name):
        raise UsageError("the run record does not name the tool that was asked for",
                         hint="Pass --workflow <tool> naming the run's own tool.")
    scan, vet = _export_vet(root, {})
    copy = _Copy(frozenset(EXPORT_EXTENSIONS), EXPORT_FILE_BYTES, vet)
    seen = {}
    try:
        if to is not None:
            parent, name = _check_destination(root, to, overwrite)
            target = _Target(parent, name)
            try:
                with target.create_temp() as out:
                    for rel in entries:
                        _walk_written(root, rel, copy.hold, copy, seen)
                    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zf:
                        copy.release(scan, _zip_sink(zf))
                    if not copy.files:
                        raise UsageError("the run has no files to export")
                target.publish(overwrite)
            finally:
                target.close()
            where = os.path.join(parent, name)
        else:
            if not isinstance(to_dir, str) or not os.path.isabs(to_dir) or not os.path.isdir(to_dir):
                raise UsageError("--to-dir must be the absolute path of an existing folder")
            parent = os.path.realpath(to_dir)
            if _refused_location(parent, _forbidden_roots(root)):
                raise UsageError("refusing to write inside {}".format(_refused_location(parent, _forbidden_roots(root))),
                                 hint="Choose a folder outside the run folder and the devteam store.")
            name = "{}-{}".format(tool, root.name)
            taken = "{} already exists".format(os.path.join(parent, name))
            elsewhere = "Nothing was written; choose another folder or rename the existing one."
            if os.path.lexists(os.path.join(parent, name)):
                raise ConflictError(taken, hint=elsewhere)
            for rel in entries:
                _walk_written(root, rel, copy.hold, copy, seen)
            clean = []
            copy.release(scan, lambda rel, data: clean.append((rel, data)))
            if not clean:
                raise UsageError("the run has no files to export")
            try:  # only now: a kill during the scan must not leave a folder that blocks the next export
                out = _OutDir(parent, name)
            except FileExistsError:
                raise ConflictError(taken, hint=elsewhere)
            try:
                for rel, data in clean:
                    out.write(rel, data)
            except BaseException:
                out.close()
                shutil.rmtree(out.path, ignore_errors=True)  # the folder this call just made, never an older one
                raise
            finally:
                out.close()
            where = out.path
    finally:
        scan.close()
    return {"to": where, "files": copy.files, "bytes": copy.total, "archive": to is not None,
            "skipped": copy.skipped}


__all__ = [
    "Context", "RunRecord", "StopFlag", "artifact", "default_seams", "expand_args", "export", "export_written",
    "is_workspace", "list_workflows", "list_workflows_report",
    "load_definition", "preflight", "run", "status",
]
