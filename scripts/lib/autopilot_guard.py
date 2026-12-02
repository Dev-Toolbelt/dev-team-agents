#!/usr/bin/env python3
"""The decision half of the autopilot hooks (ADR-0086).

The hook scripts gate in bash (string tests and an existence check) and call this once past the
gate. It reads the hook payload on stdin and the project's run record through ``devteam.autopilot``
(the same functions the ``devteam autopilot`` subcommands call), so no hook parses a record itself.

    autopilot_guard.py <mode> <project-root>

    pre-tool   prints the refusal reason of a tool call, else nothing (see below)
    permission an approval prompt (Claude Code / Codex ``PermissionRequest``, opencode
               ``permission.asked``): logs it and prints the provider's deny decision
    stop       the Stop payload: prints the continuation reason when ``stop-check`` blocks
    prime      prints the re-prime lines (at most five) of the session's active run
    active     prints nothing; exit 0 when the payload's session has an active run, else 1

``pre-tool`` refuses, in this order:

1. ALWAYS, run or no run (``<project-root>`` may be empty): a shell call that invokes a hook-only verb
   (``devteam autopilot arm|pause|stop-check|prime``, ``defer --from-hook``, the ``devteam.autopilot``
   module or this script run by python), and a shell, Write, Edit, MultiEdit, NotebookEdit or
   apply_patch call whose command or path names the ``autopilot-runs`` directory (the run records and
   the armings live there). The agent can neither arm itself nor forge a record.
2. While a run is active for the session: a question tool; a shell command whose RAW text names one of
   ``SHAPE_WORDS`` (or ``EXTRA_SHAPES``), except one simple invocation of an in-run ``devteam autopilot``
   leaf; a destructive command (``rm -r``, ``find -delete``/``-exec rm``, ``rmtree``) that is chained,
   changes directory, or targets anything outside the run's worktree; an MCP tool whose name carries
   one of ``MCP_WORDS``. Each refusal is logged (``defer --from-hook``).

The match is a coarse, case-insensitive text test over the whole command — every line, backtick,
heredoc and quoted string — not a shell parse: ``G=git; $G push`` and ``echo push | xargs git`` are
refused because the word is there. It denies too much by design; pushing, merging and opening a draft
PR go through ``devteam autopilot push|merge|draft-pr``, which check what the run authorizes.

Fails open until the run is known (a hook never breaks the provider on its own failure); once an active
run of the session is found, an internal error while judging a shell or MCP call denies it.
"""

import json
import os
import re
import shlex
import sys

# `python3 -I` drops the script's directory; the CLI package sits beside this file.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from devteam import autopilot  # noqa: E402

LOG = "[DEVTEAM:AUTOPILOT] Logged as {id}. "
QUESTION_REASON = (
    "Nobody is at the keyboard: apply skills/shared/autopilot/SKILL.md § Decision Policy "
    "(class A/B: decide and continue; class C: park this work with devteam autopilot park and "
    "continue with independent work)."
)
SHAPE_REASON = (
    "Class C, not run during autopilot: {what}. Push, merge and a draft PR go through `devteam autopilot "
    "push|merge|draft-pr`, which check what the run authorizes; anything else (publish, deploy, release) is "
    "parked: devteam autopilot park, then continue with independent work (skills/shared/autopilot/SKILL.md "
    "§ Decision Policy). If the word is only text (a commit message, a search), write the message to a file "
    "and use `git commit -F <file>`, or use the Grep and Read tools."
)
GENERIC_REASON = (
    "Class C: this call could not be checked during the autopilot run, so it was denied. Park this work with "
    "devteam autopilot park and continue with independent work (skills/shared/autopilot/SKILL.md § Decision Policy)."
)
ALWAYS_REASON = (
    "[DEVTEAM:AUTOPILOT] Refused: {what}. `devteam autopilot arm|pause|stop-check|prime` and `defer --from-hook` "
    "are run by the hooks only, and the records under autopilot-runs/ are written by the devteam CLI only. "
    "Autopilot is armed only by the user's own typed command or chosen option."
)
PERMISSION_REASON = (
    "Nobody is at the keyboard: this approval was denied. Class C: park this work with devteam "
    "autopilot park and continue with independent work (skills/shared/autopilot/SKILL.md § Decision Policy)."
)

SHELL_TOOLS = frozenset({"Bash", "bash", "exec_command", "shell", "local_shell"})
#: File-writing tools per provider: Claude Code, the opencode spellings, Codex apply_patch.
EDIT_TOOLS = frozenset({"Write", "Edit", "MultiEdit", "NotebookEdit", "write", "edit", "multiedit", "patch", "apply_patch"})
PATH_KEYS = ("file_path", "filePath", "notebook_path", "path")
PATCH_KEYS = ("patchText", "patch", "input", "command")
PATCH_HEADER = re.compile(r"^\*\*\* (?:Add|Update|Delete) File: (.+)$|^\*\*\* Move to: (.+)$", re.M)

#: THE word list: a shell command whose raw text names one of these is refused during a run.
SHAPE_WORDS = ("push", "merge", "publish", "deploy", "release", "upload", "update-ref")
#: Shapes the words miss, matched on the same raw text.
EXTRA_SHAPES = (
    (re.compile(r"(?<![\w-])branch\s+(?:-[a-z]*[fdmc][a-z]*|--force|--delete)\b", re.I), "git branch -f/-D"),
    (re.compile(r"(?<![\w-])(?:pr|mr)\s+create\b", re.I), "a pull request that is not the draft-pr wrapper's"),
    (re.compile(r"(?<![\w-])gh\s+api\b.*(?:-X\s*|--method[\s=]+)(?:post|put|patch|delete)\b", re.I | re.S), "a writing gh api call"),
    (re.compile(r"(?<![\w-])gh\s+api\b.*\s(?:-f|-F|--field|--raw-field|--input)\b", re.I | re.S), "a writing gh api call"),
    (re.compile(r"(?<![\w-])terraform\s+(?:apply|destroy)\b", re.I), "terraform apply/destroy"),
    (re.compile(r"(?<![\w-])kubectl\b.*\b(?:apply|delete|create|replace|patch|rollout|scale)\b", re.I | re.S), "kubectl"),
    (re.compile(r"(?<![\w-])helm\s+(?:install|upgrade|uninstall|rollback)\b", re.I), "helm"),
    (re.compile(r"(?<![\w-])pulumi\s+(?:up|destroy)\b", re.I), "pulumi"),
    (re.compile(r"--prod\b", re.I), "a production deploy"),
    (re.compile(r"--push\b", re.I), "an image push (`--push`)"),
)
#: The bash prefilter of 05b-autopilot-guard.sh is built from this list (a test keeps them equal): a
#: superset of every word above, matched case-insensitively against the command value only.
PREFILTER_WORDS = SHAPE_WORDS + ("branch", "create", "api", "terraform", "kubectl", "helm", "pulumi", "prod",
                                 "rebase", "reset", "rm", "find", "rmtree")
#: An MCP tool whose name carries one of these is refused during a run (a draft PR goes through the wrapper).
MCP_WORDS = ("merge", "push", "release", "publish", "deploy", "create_or_update_file", "update_ref", "create_pull_request")

_WORDS = re.compile(r"(?<![\w-])(" + "|".join(re.escape(w) for w in SHAPE_WORDS) + r")(?![\w]|-[a-z])", re.I)
#: `git stash push` stashes; it is the one use of a word above that never leaves the machine.
_STASH_PUSH = re.compile(r"\bstash\s+push\b", re.I)
_CHAIN = re.compile(r"[;&|`\n<>()]|\$\(")
_HOOK_ONLY = (
    (re.compile(r"\bautopilot\s+(?:arm|pause|stop-check|prime)\b", re.I), "a hook-only `devteam autopilot` verb"),
    (re.compile(r"--from-hook\b", re.I), "`defer --from-hook`, which only a hook runs"),
    (re.compile(r"autopilot_guard", re.I), "the autopilot guard script"),
    (re.compile(r"\bdevteam\s*[./]\s*autopilot\b|\bfrom\s+devteam\s+import\b[^\n;]*\bautopilot\b", re.I),
     "the devteam.autopilot module"),
)
_RECORDS = re.compile(r"autopilot-runs", re.I)
#: In-run leaves an agent may call during a run; a single simple call of one passes the word test.
AGENT_LEAVES = ("push", "merge", "draft-pr", "defer", "note", "step", "park", "end", "status", "report", "list", "show")
_CLI = re.compile(r"^(?:python3?\s+)?(?:\S*/)?devteam$")
_DESTRUCTIVE = re.compile(r"(?<![\w-])rm\s+(?:[^\n;&|]*\s)?(?:-[a-z]*r[a-z]*|--recursive)\b|(?<![\w-])find\b.*\s(?:-delete\b|-exec(?:dir)?\s+rm\b)|rmtree",
                          re.I | re.S)
_MOVES = re.compile(r"(?<![\w-])(?:cd|pushd|popd)\b|\s-C\b|--git-dir\b|--work-tree\b")


def _command_of(payload):
    for key in ("tool_input", "args"):
        value = payload.get(key)
        if isinstance(value, dict):
            command = value.get("command", value.get("cmd"))
            if isinstance(command, list):
                command = " ".join(str(c) for c in command)
            if isinstance(command, str) and command.strip():
                return command
    return ""


def _tool_of(payload):
    tool = payload.get("tool_name") or payload.get("tool") or ""
    return tool if isinstance(tool, str) else ""


def _kind(tool):
    bare = tool.rsplit(".", 1)[-1]
    if tool in autopilot.QUESTION_TOOLS or (autopilot.tasks.codex_tool(tool) if tool else "") in autopilot.QUESTION_TOOLS:
        return "question"
    if bare in SHELL_TOOLS:
        return "shell"
    if bare in EDIT_TOOLS:
        return "edit"
    if tool and _mcp_hit(tool):
        return "mcp"
    return None


def _mcp_hit(tool):
    """The MCP word in ``tool`` (``mcp__server__name`` on Claude Code and Codex, ``server_name`` on opencode)."""
    name = tool.lower()
    if not (name.startswith("mcp__") or "_" in name):
        return None
    return next((w for w in MCP_WORDS if w in name), None)


def _edit_paths(payload):
    paths = []
    for key in ("tool_input", "args"):
        value = payload.get(key)
        if not isinstance(value, dict):
            continue
        paths.extend(value[k] for k in PATH_KEYS if isinstance(value.get(k), str))
        for k in PATCH_KEYS:
            text = value.get(k)
            if isinstance(text, list):
                text = "\n".join(str(t) for t in text)
            if isinstance(text, str):
                paths.extend(a or b for a, b in PATCH_HEADER.findall(text))
        for edit in value.get("edits") or ():
            if isinstance(edit, dict) and isinstance(edit.get("file_path"), str):
                paths.append(edit["file_path"])
    return paths


def always_on(kind, payload):
    """What the call does that no agent may ever do, run or no run; else ``None``."""
    if kind == "shell":
        command = _command_of(payload)
        for pattern, what in _HOOK_ONLY:
            if pattern.search(command):
                return what
        if _RECORDS.search(command):
            return "a shell command on the autopilot-runs records"
    elif kind == "edit":
        if any(_RECORDS.search(p) for p in _edit_paths(payload)):
            return "a file write under autopilot-runs"
    return None


def _simple_words(command):
    """The words of ``command`` when it is ONE simple command with nothing the shell would expand, else ``None``."""
    if "$" in command or "`" in command or "\n" in command:
        return None
    try:
        lexer = shlex.shlex(command, posix=True, punctuation_chars=True)
        lexer.whitespace_split = True
        lexer.commenters = ""
        words = list(lexer)
    except ValueError:
        return None
    if not words or any(w and set(w) <= set(";&|<>()") for w in words):
        return None
    return words


def _in_run_cli(command):
    """Whether ``command`` is a single simple call of an in-run ``devteam autopilot`` leaf."""
    words = _simple_words(command)
    if not words:
        return False
    if len(words) > 1 and re.match(r"^python3?$", words[0]):
        words = words[1:]
    return (len(words) >= 3 and bool(_CLI.match(words[0])) and words[1] == "autopilot" and words[2] in AGENT_LEAVES)


def _inside(path, root):
    path, root = os.path.realpath(path), os.path.realpath(root)
    return path != root and (path + os.sep).startswith(root + os.sep)


def _destructive(command, ctx):
    """Why a destructive command is refused, else ``None`` (a plain ``rm -r`` inside the worktree passes)."""
    if not _DESTRUCTIVE.search(command):
        return None
    if _CHAIN.search(command) or _MOVES.search(command):
        return "a recursive delete chained with other commands or a change of directory"
    if re.search(r"rmtree", command, re.I):
        return "an rmtree"
    words = _simple_words(command)
    if not words:
        return "a recursive delete whose targets cannot be shown to be inside the worktree"
    worktree, cwd = ctx["worktree"], ctx["cwd"]
    name = os.path.basename(words[0])
    if name == "find":
        targets = []
        for word in words[1:]:
            if word.startswith(("-", "(", "!")):
                break
            targets.append(word)
        targets = targets or ["."]
    elif name == "rm":
        targets = [w for w in words[1:] if not w.startswith("-")] or ["."]
    else:
        return "a recursive delete through {}".format(name)
    for target in targets:
        if target.startswith("~"):
            return "a recursive delete outside the worktree"
        resolved = os.path.normpath(os.path.join(cwd, target))
        # `find <worktree> … -delete` removes what it matches inside; `rm -r <worktree>` removes the worktree.
        inside = bool(worktree) and (_inside(resolved, worktree)
                                     or (name == "find" and os.path.realpath(resolved) == os.path.realpath(worktree)))
        if not inside or ".git" in resolved.split(os.sep)[len(worktree.split(os.sep)):]:
            return "a recursive delete outside the worktree (or of the worktree itself or its .git)"
    return None


def _branch(cwd):
    lines = autopilot._git(cwd, "symbolic-ref", "--short", "-q", "HEAD") if cwd and os.path.isdir(cwd) else None
    return lines[0].strip() if lines else ""


def classify(command, run, cwd=None):
    """``(what, None)`` when ``command`` is refused during ``run``, else ``None``.

    The second item is kept for callers that read it; nothing a shell command does is authorized by the
    run any more (the wrappers check the authorizations).
    """
    worktree = run.get("worktree") or ""
    cwd = cwd or worktree or os.getcwd()
    base = run.get("base_branch") or ""
    if not command.strip():
        return None
    if _in_run_cli(command):
        return None
    text = _STASH_PUSH.sub("stash", command)
    found = _WORDS.search(text)
    if found:
        return ("a command naming `{}`".format(found.group(1).lower()), None)
    for pattern, what in EXTRA_SHAPES:
        if pattern.search(text):
            return (what, None)
    names_base = bool(base) and re.search(r"(?<![\w./-]){}(?![\w/-])".format(re.escape(base)), text) is not None
    if re.search(r"(?<![\w-])rebase\b", text, re.I) and names_base:
        return ("a rebase onto the base branch {}".format(base), None)
    if re.search(r"(?<![\w-])reset\s+--hard\b", text, re.I) and (names_base or _branch(cwd) == base):
        return ("git reset --hard on the base branch", None)
    hit = _destructive(command, {"worktree": worktree, "cwd": cwd})
    return (hit, None) if hit else None


def _read_payload():
    try:
        data = json.loads(sys.stdin.read() or "{}")
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def _active_run(root, payload):
    """The project's run when it is active and belongs to the payload's session, else ``None``."""
    run = autopilot.status(root)["run"]
    if run is None or run["status"] != "active":
        return None
    ids = autopilot._session_ids(payload)
    if ids and run.get("session_id") not in ids:
        return None
    return run


def _logged(root, payload):
    try:
        entry = autopilot.defer_from_hook(root, payload)["id"] if root else None
    except Exception:  # noqa: BLE001 - logging never decides
        entry = None
    return LOG.format(id=entry) if entry else "[DEVTEAM:AUTOPILOT] "


def pre_tool(root, payload):
    event = payload.get("hook_event_name")
    if event and event != "PreToolUse":
        return ""
    kind = _kind(_tool_of(payload))
    if kind is None:
        return ""
    forbidden = always_on(kind, payload)
    if forbidden:
        if root and _active_run(root, payload) is not None:
            autopilot.defer_from_hook(root, payload)
        return ALWAYS_REASON.format(what=forbidden)
    if not root or kind == "edit":
        return ""
    run = _active_run(root, payload)
    if run is None:
        return ""
    # From here on the session has an active run: an error denies instead of letting the call through.
    try:
        if kind == "question":
            return _logged(root, payload) + QUESTION_REASON
        if kind == "mcp":
            what = "the MCP tool {} ({})".format(_tool_of(payload), _mcp_hit(_tool_of(payload)))
        else:
            cwd = payload.get("cwd") if isinstance(payload.get("cwd"), str) else None
            hit = classify(_command_of(payload), run, cwd)
            if hit is None:
                return ""
            what = hit[0]
        return _logged(root, payload) + SHAPE_REASON.format(what=what)
    except Exception:  # noqa: BLE001 - fail closed once the run is known
        return _logged(root, payload) + GENERIC_REASON


def permission(root, payload):
    event = payload.get("hook_event_name")
    if event not in ("PermissionRequest", "permission.asked", "permission.v2.asked"):
        return ""
    run = _active_run(root, payload)
    if run is None:
        return ""
    entry = autopilot.defer_from_hook(root, payload)["id"]
    message = (LOG.format(id=entry) if entry else "[DEVTEAM:AUTOPILOT] ") + PERMISSION_REASON
    if event == "PermissionRequest":
        return json.dumps({"hookSpecificOutput": {"hookEventName": "PermissionRequest",
                                                  "decision": {"behavior": "deny", "message": message}}},
                          ensure_ascii=False, separators=(",", ":"))
    return json.dumps({"status": "deny", "id": entry, "message": message}, ensure_ascii=False, separators=(",", ":"))


def stop(root, payload):
    result = autopilot.stop_check(root, payload)
    return result["reason"] if result.get("block") else ""


def prime(root, payload):
    return "\n".join(autopilot.prime(root, payload).get("lines", []))


def main(argv):
    if len(argv) != 3 or argv[1] not in ("pre-tool", "permission", "stop", "prime", "active"):
        sys.stderr.write(__doc__)
        return 0
    mode, root = argv[1], argv[2]
    try:
        payload = _read_payload()
        if mode == "active":
            return 0 if root and _active_run(root, payload) is not None else 1
        if not root and mode != "pre-tool":
            return 0
        out = {"pre-tool": pre_tool, "permission": permission, "stop": stop, "prime": prime}[mode](root, payload)
        if out:
            print(out)
    except Exception:  # noqa: BLE001 - a hook fails open until the run is known (pre_tool closes after)
        return 1 if mode == "active" else 0
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
