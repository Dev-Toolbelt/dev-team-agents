#!/usr/bin/env python3
"""Merge the dev-team-agents hook entries into a project's Codex ``hooks.json``.

Run by ``scripts/install-codex.sh``:

    codex_hooks_merge.py <hooks.json> <hooks-dir> [--check]

``--check`` only validates the existing file. Exit codes: 0 ok, 4 the file is not a shape
this installer can merge into (it is left untouched and named on stderr — the same code the
ownership guard uses for a conflict), 1 anything else.
"""

import json
import os
import sys
import tempfile

# The Git Bash rules (never WSL's System32 launcher) live in the CLI package beside this file.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from devteam.shells import find_git_bash, is_windows  # noqa: E402,F401  (find_git_bash is part of this module's API)

CONFLICT_EXIT = 4

# Per Codex spec (developers.openai.com/codex/hooks), the shape is:
#   { "hooks": { "<Event>": [ { "matcher": "...", "hooks": [ { type, command, ... } ] } ] } }
# — an OBJECT keyed by event name, each value an array of matcher groups.
# Each hook `command` is a STRING, not an array.
#
# `SubagentStart` / `SubagentStop` are Codex-only: the task board links a child's agent id to the
# task its spawn recorded and settles that task, and a review agent's window, the moment the child
# stops. Claude Code is deliberately not given these events — its `Agent`/`Task` tool calls already
# reach PreToolUse/PostToolUse, so a second source would settle every spawn twice — and opencode has
# no such event. Neither hook feeds the execution trace (ADR-0041): the spawn's own hooks do.
MANAGED_EVENTS = (
    "SessionStart", "PreToolUse", "PostToolUse", "UserPromptSubmit", "PreCompact", "Stop", "SessionEnd",
    "SubagentStart", "SubagentStop", "PermissionRequest",
)
MANAGED_MARKER = "_dev_team_agents_managed"

SCRIPTS = {
    "SessionStart": "session-start.sh",
    "PreToolUse": "pre-tool-use.sh",
    "PostToolUse": "post-tool-use.sh",
    "UserPromptSubmit": "user-prompt-submit.sh",
    "PreCompact": "pre-compact.sh",
    "Stop": "stop.sh",
    "SessionEnd": "session-end.sh",
    "SubagentStart": "subagent-start.sh",
    "SubagentStop": "subagent-stop.sh",
    # ADR-0080: an approval prompt raises `session.waiting`; the script returns no decision.
    "PermissionRequest": "session-waiting.sh",
}

# Scripts that run beside the event's own one, in the same matcher group and listed first: Codex starts
# every matching command hook of an event, and relays a `PermissionRequest` decision from whichever one
# prints it. ADR-0089: `autopilot-permission.sh` prints a deny while an autopilot run is active and
# nothing otherwise, so `session-waiting.sh` (which prints nothing, and raises nothing during a run)
# keeps its place beside it. Both are idempotent and independent, so their start order does not matter.
ALONGSIDE = {"PermissionRequest": ("autopilot-permission.sh",)}

# PostToolUse is narrowed to `spawn_agent` (its response names the agent id a later wait settles),
# `wait_agent` (the agents' final states, and a review agent's report) and `close_agent` (an agent
# closed before it reported), `Bash` (an `exec_command` that finished: a PR/MR creation or merge is
# confirmed from its output; the repair ledger reads it too), `apply_patch` (every Codex file edit: the
# branch-overlap hint, ADR-0052) and the pull-request MCP tools. Tool names checked against openai/codex
# codex-rs/core/src/tools/hook_names.rs at commit 970111f: the shell tool is `Bash`, the edit tool
# `apply_patch`. The tools the task board reads are the agent tools and the PR ones. Codex feeds the todo list from PreToolUse (`update_plan`).
# `request_user_input` (and its `_async` variant) is the question tool: a chosen `Autopilot…` option arms
# autopilot (ADR-0089). Native sprint forks are admitted from the trusted PostToolUse chain of
# `fork_thread` -> `wait_threads` -> `read_thread`; the prompt never supplies a child session id.
# The matcher is a regex (it has `.*` and parentheses). Codex matches it unanchored (`matcher.rs`), so
# `request_user_input` also routes `request_user_input_async`. The leading `.*` is redundant but kept so
# already-installed `hooks.json` files do not drift.
MATCHERS = {"PostToolUse": ".*(wait_agent|spawn_agent|close_agent|wait_threads|fork_thread|read_thread|Bash|apply_patch|request_user_input|mcp__.*(create_pull_request|merge_pull_request))"}

# Codex runs a hook through the user's own shell (`$SHELL -lc`) in the session's working
# directory, which is not the project root when Codex was started in a subdirectory: a relative
# path then names nothing and every hook fails unseen. So the command walks up from there to the
# nearest directory holding the hooks — the same walk as `scripts/lib/devteam/hooks.py`
# (ROOT_WALK), with the working directory as its fallback. `bash -c '…'` because that shell may
# be zsh or fish; single quotes are literal in all of them, and `env -u BASH_ENV -u ENV` (the
# prefix hooks.py puts on the Claude command) stops a WSL login shell sourcing bashrc into the
# hook's output. A linked worktree is swapped for the main checkout when that has hooks too (see the
# comment on `ROOT_WALK` in hooks.py).
ROOT_WALK = (
    'for d in "$PWD" "$(pwd -P)"; do '
    'while [ -n "$d" ] && [ ! -d "$d/{hooks}" ] && [ ! -f "$d/{pointer}" ]; do p=${{d%/*}}; [ "$p" = "$d" ] && p=; d=$p; done; '
    '[ -n "$d" ] && break; done; '
    'e=${{d:-.}}; s=$e; if [ -f "$e/.git" ]; then m=$(unset GIT_DIR GIT_COMMON_DIR GIT_WORK_TREE GIT_INDEX_FILE; '
    'x=$(git -C "$e" rev-parse --git-common-dir 2>/dev/null) && cd -P "$e" && cd -P "$x" && c=$(pwd -P) && cd -P .. && m=$(pwd -P) '
    '&& g=$(git -C "$m" rev-parse --absolute-git-dir 2>/dev/null) && g=$(cd -P "$g" && pwd -P) && [ "$g" = "$c" ] && echo "$m"); '
    '[ -n "$m" ] && {{ [ -d "$m/{hooks}" ] || [ -f "$m/{pointer}" ]; }} && s=$m; fi; '
    'cd "$e" && {{ [ -d "$s/{hooks}" ] || [ ! -f "$s/{pointer}" ] || {{ c=$(cat "$s/{pointer}") && exec bash "$c/versions/$(cat "$c/current")/scripts/hooks/lib/self-heal.sh" {script} "$s"; }}; exec bash "$s/{hooks}/{script}"; }}'
)
ENV_PREFIX = "env -u BASH_ENV -u ENV"

# Windows: Codex runs the command through `cmd.exe /C`, where single quotes do not quote and a
# bare `bash` resolves to WSL's System32\bash.exe (or nothing). So the same walk is wrapped as
# `"<absolute Git Bash>" -c "<walk>"`, with the walk's own double quotes backslash-escaped.
# The whole command gets one more pair of quotes: `cmd /C` strips the first and last quote of a
# command line that holds more than two, which would otherwise eat the quotes around the path.


def core_pointer(hooks_dir):
    """The `core-dir` pointer beside the hooks: `.dev-team-agents/scripts/hooks` → `.dev-team-agents/core-dir`."""
    base = hooks_dir[: -len("/scripts/hooks")] if hooks_dir.endswith("/scripts/hooks") else ".dev-team-agents"
    return base + "/core-dir"


def unix_command(hooks_dir, script):
    walk = ROOT_WALK.format(hooks=hooks_dir, pointer=core_pointer(hooks_dir), script=script)
    return "{} bash -c '{}'".format(ENV_PREFIX, walk)


def windows_command(hooks_dir, script, bash_path):
    walk = ROOT_WALK.format(hooks=hooks_dir, pointer=core_pointer(hooks_dir), script=script)
    return '""{}" -c "{}""'.format(bash_path, walk.replace('"', '\\"'))


def command_for(hooks_dir, script, windows=None, bash_path=None):
    windows = is_windows() if windows is None else windows
    if not windows:
        return unix_command(hooks_dir, script)
    return windows_command(hooks_dir, script, bash_path or "bash")


def managed_groups(hooks_dir, windows=None, bash_path=None):
    # Each managed hook carries a statusMessage with the MANAGED_MARKER so we can
    # idempotently strip our own entries on re-install without touching user hooks.
    # (Codex spec does NOT define a per-hook id field — statusMessage is the
    # documented human-readable surface; we encode our marker there.)
    return {
        event: [
            {
                "matcher": MATCHERS.get(event, "*"),
                "hooks": [
                    {
                        "type": "command",
                        "command": command_for(hooks_dir, script, windows, bash_path),
                        "statusMessage": "dev-team-agents {} hook {}".format(event.lower(), MANAGED_MARKER),
                        **({"timeout": 60} if event == "PreCompact" else {}),
                    }
                    for script in ALONGSIDE.get(event, ()) + (SCRIPTS[event],)
                ],
            }
        ]
        for event in MANAGED_EVENTS
    }


class Conflict(Exception):
    pass


def load_existing(hooks_file):
    """The parsed file, ``{"hooks": {}}`` when absent. Raises ``Conflict`` for anything unmergeable."""
    if not os.path.exists(hooks_file):
        return {"hooks": {}}
    try:
        with open(hooks_file, encoding="utf-8-sig") as handle:
            existing = json.load(handle)
    except (OSError, ValueError) as exc:
        raise Conflict("cannot read it as JSON ({})".format(exc))
    if not isinstance(existing, dict):
        raise Conflict("the top level is not a JSON object")
    hooks_obj = existing.setdefault("hooks", {})
    if not isinstance(hooks_obj, dict):
        raise Conflict('"hooks" is not an object keyed by event name')
    for event in MANAGED_EVENTS:
        if event in hooks_obj and not isinstance(hooks_obj[event], list):
            raise Conflict('"hooks.{}" is not an array'.format(event))
    return existing


def _is_managed(hook):
    message = hook.get("statusMessage") if isinstance(hook, dict) else None
    return isinstance(message, str) and MANAGED_MARKER in message


def merge(existing, groups):
    hooks_obj = existing["hooks"]
    # Strip any previously-managed entries (idempotent refresh) — detect ours by
    # the encoded marker in statusMessage.
    for event in list(hooks_obj.keys()):
        entries = hooks_obj[event]
        if not isinstance(entries, list):
            continue
        kept = []
        for grp in entries:
            hook_list = grp.get("hooks") if isinstance(grp, dict) else None
            if not isinstance(hook_list, list):
                kept.append(grp)
                continue
            # Ours are dropped hook by hook: a hook the user added to the same group survives.
            theirs = [h for h in hook_list if not _is_managed(h)]
            if len(theirs) == len(hook_list):
                kept.append(grp)
            elif theirs:
                kept.append(dict(grp, hooks=theirs))
        if kept:
            hooks_obj[event] = kept
        else:
            hooks_obj.pop(event, None)
    # Merge managed groups into existing (append into each event's array).
    for event, event_groups in groups.items():
        hooks_obj.setdefault(event, []).extend(event_groups)
    return existing


def write_atomic(path, data):
    directory = os.path.dirname(os.path.abspath(path))
    fd, tmp = tempfile.mkstemp(prefix=".hooks.json.", dir=directory)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(data, handle, indent=2)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def main(argv):
    args = [a for a in argv[1:] if a != "--check"]
    check_only = "--check" in argv[1:]
    if len(args) != 2:
        sys.stderr.write("usage: codex_hooks_merge.py <hooks.json> <hooks-dir> [--check]\n")
        return 1
    hooks_file, hooks_dir = args
    try:
        existing = load_existing(hooks_file)
    except Conflict as exc:
        sys.stderr.write(
            "install-codex: ERROR: {} {}; it was left untouched.\n"
            "  Fix or move it and re-run — dev-team-agents never rewrites a hooks file it cannot merge into.\n".format(
                hooks_file, exc
            )
        )
        return CONFLICT_EXIT
    if check_only:
        return 0
    windows = is_windows()
    bash_path = None
    if windows:
        # <project>/.codex/hooks.json
        bash_path = find_git_bash(avoid=(os.path.dirname(os.path.dirname(os.path.abspath(hooks_file))),))
        if bash_path is None:
            sys.stderr.write(
                "install-codex: WARNING: no Git Bash found (looked on PATH, skipping System32/WindowsApps, "
                "and in the Git for Windows default folders); hooks will call a bare `bash`.\n"
            )
    merged = merge(existing, managed_groups(hooks_dir, windows, bash_path))
    write_atomic(hooks_file, merged)
    try:
        shown = os.path.relpath(hooks_file)
    except ValueError:  # Windows: the file and the working directory are on different drives
        shown = hooks_file
    print("  + wrote {} managed hook events to {}".format(len(MANAGED_EVENTS), shown))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
