"""Register the hook dispatchers a bound project needs.

v2's ``install.sh`` (Steps around :675-807) wrote four entries into
``.claude/settings.json``. The first cut of the v3 bind produced agents, commands
and skills and stopped there — so a bound project silently lost the session
banner, the ``Stop`` dispatcher (session-summary enforcement, orphan-skill scan,
agent-lint, ADR-gap check), the ``PreCompact`` summary gate and the update check.
``CLAUDE.md`` § Agent Memory System calls that dispatcher the reason three of its
rules are "enforced automatically after installation"; without it they are
enforced nowhere.

``settings.json`` is the project's own file and may be committed, so this module
merges into it and **never** rewrites it wholesale: it adds the entries it owns,
replaces a stale v2 path with the current one, and leaves every other key alone.
``unwire`` removes only the entries it recognises.

The same file carries the ``permissions.ask`` rules that make a write through
``devteam integration call`` prompt the user (ADR-0032); their text and merge live in
:mod:`.permissions`, and they ride on the same ``settings`` manifest record.
"""

from __future__ import annotations

import copy
import sys
from pathlib import Path

from . import jsonio, permissions, project
from .errors import EnvError

SETTINGS_FILE = Path(".claude") / "settings.json"

#: `env -u BASH_ENV -u ENV` keeps a WSL login shell from injecting
#: /etc/bash.bashrc noise into hook output — carried over from install.sh:676.
ENV_PREFIX = "env -u BASH_ENV -u ENV"

#: Paths resolve through the in-project `scripts` link, so they keep working after
#: an update re-points it and they stay relative, which a committed
#: settings.json requires. The same path a v2 install wrote, so the file does not
#: differ between the two layouts.
HOOK_DIR = "{}/scripts/hooks".format(project.PROJECT_DIR)
CORE_POINTER = "{}/{}".format(project.PROJECT_DIR, project.CORE_DIR_POINTER)
#: What binds wrote while the project carried one `core` pointer to the whole
#: version. Still recognised as ours, so a sync rewrites such an entry in place
#: instead of appending a second one beside it.
CORE_POINTER_HOOK_DIR = "{}/core/scripts/hooks".format(project.PROJECT_DIR)
#: What a pre-v2.1.0 install wrote. Recognised so a migration rewrites it in place:
#: left alone, each event would run a dispatcher from a tree the migration just
#: moved into quarantine, beside the new one.
PRE_ROOT_HOOK_DIR = "{}/scripts/hooks".format(project.PRE_ROOT_DIR)
OWNED_HOOK_DIRS = (HOOK_DIR, CORE_POINTER_HOOK_DIR, PRE_ROOT_HOOK_DIR)

EVENTS = (
    ("PreToolUse", "pre-tool-use.sh"),
    ("Stop", "stop.sh"),
    ("SessionStart", "session-start.sh"),
    ("PreCompact", "pre-compact.sh"),
    ("PostToolUse", "post-tool-use.sh"),
    ("SessionEnd", "session-end.sh"),
    ("UserPromptSubmit", "user-prompt-submit.sh"),
    # A subagent launch that failed never reaches PostToolUse; the same dispatcher retires it.
    ("PostToolUseFailure", "post-tool-use.sh"),
    # ADR-0062: the supervision gate. Not `subagent-stop.sh`: its task-board capture is Codex-only.
    ("SubagentStop", "subagent-supervise.sh"),
    # ADR-0080: an approval prompt left unanswered raises `session.waiting`. A single script, not a
    # dispatcher; questions reach it through PreToolUse (`pre-tool-use/06-session-waiting.sh`).
    ("Notification", "session-waiting.sh"),
    # ADR-0089: while an autopilot run is active an approval prompt is logged and denied; with no run the
    # script prints nothing and the prompt proceeds. No matcher: it reads the payload itself.
    ("PermissionRequest", "autopilot-permission.sh"),
)

#: Matchers for the events that filter by tool name. `PreToolUse` sees every tool
#: (its sub-scripts filter cheaply themselves); `PostToolUse` is narrowed to the todo
#: tools and the subagent tool (`Agent`, `Task` in older builds — where a review agent's
#: report comes back), `Bash` and `PowerShell` (a PR/MR creation or merge is confirmed; the repair ledger reads the
#: result) and the edit tools (`Edit`, `MultiEdit`, `Write`, `NotebookEdit`: the branch-overlap
#: hint, ADR-0052), the pull-request MCP tools and the question tool (`AskUserQuestion`: a chosen `Autopilot…`
#: option arms autopilot, ADR-0089) — every sub-script gates in bash before forking
#: anything — so no other tool call
#: forks the dispatcher at all; `PostToolUseFailure` is
#: narrowed to the subagent tool, the shell tools and the create tool (`gh pr create` exits non-zero when the PR
#: already exists, and its output then arrives on this event) for the same reason.
MATCHERS = {
    "PreToolUse": ".*",
    "PostToolUse": "TodoWrite|TaskCreate|TaskUpdate|Agent|Task|Bash|PowerShell|Edit|MultiEdit|Write|NotebookEdit|mcp__.*create_pull_request|mcp__.*merge_pull_request|AskUserQuestion",
    "PostToolUseFailure": "Agent|Task|Bash|PowerShell|mcp__.*create_pull_request",
    # Only the approval prompt: auth, idle and MCP elicitation notices are not ours to relay.
    "Notification": "permission_prompt",
}


#: Matchers a previous release of ours wrote, per event. Only these are rewritten to the current
#: one; any other matcher on our entry is the user's own choice and is left alone.
PREVIOUS_MATCHERS = {
    "PostToolUse": (
        "TodoWrite|TaskCreate|TaskUpdate",
        "TodoWrite|TaskCreate|TaskUpdate|Agent|Task",
        "TodoWrite|TaskCreate|TaskUpdate|Agent|Task|Bash|mcp__.*create_pull_request|mcp__.*merge_pull_request",
        "TodoWrite|TaskCreate|TaskUpdate|Agent|Task|Bash|Edit|MultiEdit|Write|NotebookEdit|mcp__.*create_pull_request|mcp__.*merge_pull_request",
        "TodoWrite|TaskCreate|TaskUpdate|Agent|Task|Bash|Edit|MultiEdit|Write|NotebookEdit|mcp__.*create_pull_request|mcp__.*merge_pull_request|AskUserQuestion",
    ),
    "PostToolUseFailure": ("Agent|Task", "Agent|Task|Bash|mcp__.*create_pull_request"),
}


#: The provider runs a hook in the session's CURRENT directory, and a Claude Code session keeps
#: the directory a Bash call `cd`-ed into — a relative path then names nothing, and every hook
#: (credential guard included) fails as a "non-blocking error" nobody reads. So the command first
#: walks up from there to the nearest directory holding the hooks — the project root, or a
#: worktree's own root when it has one, or a sub-project's own install even when Claude Code was
#: opened above it — and falls back to the root Claude Code was opened at. The logical path is
#: walked first, then the physical one, for a directory entered through a symlink; a step that
#: does not shorten the path (no `/` left) ends the walk instead of spinning.
#: Every hook already assumes it runs there. `bash -c` rather than bare shell syntax because the
#: hook shell is not ours to choose, and `env -u` comes before it so bash does not source
#: `BASH_ENV` either. `exec bash <script>`, like Codex's command, so a copy that lost its mode
#: bits still runs. Still relative: settings.json is committed. The walk is the same text as
#: `install-codex.sh` `cmd()`; `scripts/install.sh` `_hook_cmd` writes this exact command.
#: After the walk (and the nested guard) accepted a directory, a LINKED worktree (its `.git` is a
#: file) is swapped for the main checkout when that one has hooks too: a vendored bind commits a
#: copy of `.dev-team-agents/` into every worktree, and that copy can be older than the main one's
#: (missing newer hooks), while machine-local state already resolves to the main checkout. Only
#: the SCRIPT is loaded from there: the working directory stays the walked one, so a hook that reads
#: git state (staged index, branch, diff) still sees the worktree. The swap needs the main checkout's
#: own git dir to be the common dir (a bare or `--separate-git-dir` layout is not swapped); any git
#: failure keeps the walked directory. The main checkout is the parent of the git common dir.
#: When the swap target holds only the `core-dir` pointer, self-heal gets it as its second argument:
#: `devteam sync` binds that checkout, never the worktree the hook happens to run in.
ROOT_WALK = (
    'for d in "$PWD" "$(pwd -P)"; do '
    'while [ -n "$d" ] && [ ! -d "$d/{hooks}" ] && [ ! -f "$d/{pointer}" ]; do p=${{d%/*}}; [ "$p" = "$d" ] && p=; d=$p; done; '
    '[ -n "$d" ] && break; done; {guard}'
    'e=${{d:-{fallback}}}; s=$e; if [ -f "$e/.git" ]; then m=$(unset GIT_DIR GIT_COMMON_DIR GIT_WORK_TREE GIT_INDEX_FILE; '
    'x=$(git -C "$e" rev-parse --git-common-dir 2>/dev/null) && cd -P "$e" && cd -P "$x" && c=$(pwd -P) && cd -P .. && m=$(pwd -P) '
    '&& g=$(git -C "$m" rev-parse --absolute-git-dir 2>/dev/null) && g=$(cd -P "$g" && pwd -P) && [ "$g" = "$c" ] && echo "$m"); '
    '[ -n "$m" ] && {{ [ -d "$m/{hooks}" ] || [ -f "$m/{pointer}" ]; }} && s=$m; fi; '
    'cd "$e" && {{ [ -d "$s/{hooks}" ] || [ ! -f "$s/{pointer}" ] || {{ c=$(cat "$s/{pointer}") && exec bash "$c/versions/$(cat "$c/current")/scripts/hooks/lib/self-heal.sh" {script} "$s"; }}; exec bash "$s/{hooks}/{script}"; }}'
)

#: The walk can land BELOW the opened project, in a directory the agent `cd`-ed into — and the
#: script it finds there is what runs, unprompted. A cloned repository or an installed package
#: carrying its own `.dev-team-agents/` would then replace the project's hooks (credential guard
#: included) with its own. So a match is kept only when it is the opened project or one of its
#: ancestors, or lies below it in a work tree the PROJECT's own `.git` vouches for: its git dir is
#: the project's (then the toplevel must be the project's too), or one of the project's
#: `worktrees/<name>` whose back-link names that very work tree. Asking the nested directory's git
#: alone is not enough: a planted `.git` gitfile can claim the project's git dir. Inside the work
#: tree, a git-ignored directory (`node_modules/<pkg>`) is refused. Anything else — outside the
#: project, another repository, git failing — falls back to the opened project (ADR-0043). It all
#: runs in one subshell with the `GIT_*` overrides unset; only a match below the project pays for it.
#: `case` patterns open with `(`: bash 3.2 (macOS `/bin/bash`) cannot parse a bare `pat)` inside `$(…)`.
NESTED_GUARD = (
    'r=${{CLAUDE_PROJECT_DIR:-}}; '
    'if [ -n "$d" ] && [ -n "$r" ]; then v=$(unset GIT_DIR GIT_COMMON_DIR GIT_WORK_TREE GIT_INDEX_FILE; '
    'dp=$(cd "$d" && pwd -P) && rp=$(cd "$r" && pwd -P) || exit; '
    'case "$rp/" in ("$dp"/*) echo ok; exit;; esac; case "$dp" in ("$rp"/*) ;; (*) exit;; esac; '
    'a=$(cd "$d" && x=$(git rev-parse --absolute-git-dir 2>/dev/null) && cd "$x" && pwd -P) || exit; '
    't=$(cd "$d" && git rev-parse --show-toplevel 2>/dev/null) || exit; '
    'g=$(cd "$r" && x=$(git rev-parse --absolute-git-dir 2>/dev/null) && cd "$x" && pwd -P) || exit; '
    'c=$(cd "$r" && x=$(git rev-parse --git-common-dir 2>/dev/null) && cd "$x" && pwd -P) || exit; '
    'if [ "$a" = "$g" ]; then w=$(cd "$r" && git rev-parse --show-toplevel 2>/dev/null) || exit; '
    'else case "$a" in ("$c"/worktrees/*) b=$(cat "$a/gitdir") && w=$(cd "${{b%/.git}}" && pwd -P) || exit;; (*) exit;; esac; fi; '
    '[ -n "$w" ] && [ "$t" = "$w" ] || exit; [ "$dp" = "$w" ] || ! git -C "$w" check-ignore -q "$dp" || exit; echo ok); '
    '[ "$v" = ok ] || {{ echo "dev-team-agents: ignored the hooks in $d (not part of this project); running the project ones" >&2; d=; }}; fi; '
)


def command_for(script):
    body = ROOT_WALK.format(
        hooks=HOOK_DIR, pointer=CORE_POINTER, guard=NESTED_GUARD.format(), fallback="${CLAUDE_PROJECT_DIR:-.}", script=script,
    )
    return "{} bash -c '{}'".format(ENV_PREFIX, body)


def _is_our_command(command, script):
    """True when a hook command runs our dispatcher for ``script``, in any layout we have shipped."""
    return script in command and any(owned in command for owned in OWNED_HOOK_DIRS)


def _is_devteam_entry(entry, script):
    """True when this settings entry is one we own, in any layout we have shipped."""
    if not isinstance(entry, dict):
        return False
    return any(
        isinstance(hook, dict) and _is_our_command(hook.get("command") or "", script)
        for hook in entry.get("hooks", []) or []
    )


def matcher_kind(event, has, wanted):
    """How an entry's matcher relates to the one this release ships: ``same``, ``previous`` or ``custom``.

    ``previous`` is one an earlier release wrote (``wire`` rewrites it); ``custom`` is anything else
    (``wire`` keeps it and warns). The one rule, shared by ``wire`` and ``stale_matchers``.
    """
    if has == wanted:
        return "same"
    return "previous" if isinstance(has, str) and has in PREVIOUS_MATCHERS.get(event, ()) else "custom"


#: Matchers that route every tool call to the dispatcher: a custom one of these loses nothing.
ROUTES_EVERYTHING = (None, "", "*", ".*")


def _warn(emitter, message):
    if emitter is not None:
        emitter.warn(message)
    else:
        print("-> NOTE: " + message, file=sys.stderr)


def wire(project_root, emitter=None):
    """Ensure every dispatcher in :data:`EVENTS` are registered. Returns manifest records.

    The returned records carry ``kind: "settings"``; ``unbind`` routes them to
    :func:`unwire` instead of removing a file the project owns.
    """
    settings_path = Path(project_root) / SETTINGS_FILE
    data = jsonio.read_json(settings_path, default=None)
    if data is None:
        data = {}
    if not isinstance(data, dict):
        raise EnvError(
            "{} is not a JSON object".format(settings_path),
            hint="Fix the file by hand; dev-team-agents will not overwrite it.",
        )

    hooks = data.setdefault("hooks", {})
    if not isinstance(hooks, dict):
        raise EnvError("{}: 'hooks' must be an object".format(settings_path))

    changed = False
    wired = []
    for event, script in EVENTS:
        entries = hooks.setdefault(event, [])
        if not isinstance(entries, list):
            raise EnvError("{}: hooks.{} must be a list".format(settings_path, event))
        desired = {"hooks": [{"type": "command", "command": command_for(script)}]}
        if event in MATCHERS:
            desired["matcher"] = MATCHERS[event]

        existing_index = next(
            (i for i, entry in enumerate(entries) if _is_devteam_entry(entry, script)), None
        )
        if existing_index is None:
            entries.append(desired)
            changed = True
        else:
            # A v2 entry pointing at the pre-pointer path, or a stale variant: rewrite it in
            # place rather than adding a second one. Only OUR hook's command changes — a sibling
            # hook the user put in the same entry, and any key on ours (`timeout`), are kept,
            # and so is a matcher we never shipped.
            current = entries[existing_index]
            merged = copy.deepcopy(current)
            for hook in merged.get("hooks") or []:
                if isinstance(hook, dict) and _is_our_command(hook.get("command") or "", script):
                    hook["command"] = command_for(script)
                    hook.setdefault("type", "command")
            has, wanted = current.get("matcher"), desired.get("matcher")
            kind = matcher_kind(event, has, wanted)
            if kind != "same":
                if kind == "previous":
                    merged["matcher"] = wanted
                else:
                    _warn(
                        emitter,
                        "{} matcher {!r} is not one dev-team-agents shipped, so it was left as is; the task "
                        "board (reviews, PR/MR Created) needs it to be {!r}".format(event, has, wanted),
                    )
            if current != merged:
                entries[existing_index] = merged
                changed = True
        wired.append(event)

    # v2 set this so Claude Code does not add a Co-Authored-By trailer. Only fill
    # it when absent — a project that deliberately set `true` keeps its choice.
    if "includeCoAuthoredBy" not in data:
        data["includeCoAuthoredBy"] = False
        changed = True

    try:
        if permissions.merge_claude(data):
            changed = True
    except EnvError as exc:
        raise EnvError("{}: {}".format(settings_path, exc.message), hint=exc.hint) from None

    if changed:
        jsonio.write_json_atomic(settings_path, data, mode=0o644)
    elif emitter is not None:
        emitter.warn("hooks already registered in {}".format(SETTINGS_FILE))

    # `.as_posix()`: see `project._write_pointer` — the manifest's "path" values
    # are forward-slash everywhere else.
    return [{"path": SETTINGS_FILE.as_posix(), "kind": "settings", "events": wired}]


def unwire(project_root):
    """Remove only the entries :func:`wire` owns, keeping the rest of the file."""
    settings_path = Path(project_root) / SETTINGS_FILE
    data = jsonio.read_json(settings_path, default=None)
    if not isinstance(data, dict):
        return []
    hooks = data.get("hooks")

    removed = []
    # A `hooks` value that is not an object is the user's to fix, never ours to drop.
    for event, script in EVENTS if isinstance(hooks, dict) else ():
        entries = hooks.get(event)
        if not isinstance(entries, list):
            continue
        kept = [entry for entry in entries if not _is_devteam_entry(entry, script)]
        if len(kept) != len(entries):
            removed.append(event)
        if kept:
            hooks[event] = kept
        else:
            hooks.pop(event, None)
    if isinstance(hooks, dict) and not hooks:
        data.pop("hooks", None)

    rules_removed = permissions.unmerge_claude(data)
    if removed or rules_removed:
        jsonio.write_json_atomic(settings_path, data, mode=0o644)
    return removed


def registered_events(project_root):
    """Events whose dispatcher is currently registered, for ``doctor``."""
    settings_path = Path(project_root) / SETTINGS_FILE
    data = jsonio.read_json(settings_path, default=None)
    if not isinstance(data, dict):
        return []
    hooks_section = data.get("hooks")
    if not isinstance(hooks_section, dict):
        return []
    found = []
    for event, script in EVENTS:
        entries = hooks_section.get(event)
        if not isinstance(entries, list):
            continue
        if any(_is_devteam_entry(entry, script) for entry in entries):
            found.append(event)
    return found


def post_tool_use_matchers(project_root):
    """The matchers of our PostToolUse entries in the settings file (``[]``: none, or unreadable).

    Read only to explain a ``not_armed`` refusal of the autopilot ``start`` (ADR-0089); never written from.
    """
    try:
        data = jsonio.read_json(Path(project_root) / SETTINGS_FILE, default=None)
    except (EnvError, ValueError, RecursionError):
        return []
    section = data.get("hooks") if isinstance(data, dict) else None
    entries = section.get("PostToolUse") if isinstance(section, dict) else None
    if not isinstance(entries, list):
        return []
    return [e.get("matcher") for e in entries
            if isinstance(e, dict) and isinstance(e.get("hooks"), list) and _is_devteam_entry(e, "post-tool-use.sh")]


def stale_matchers(project_root):
    """Our entry per event whose matcher differs from the one this release ships (``[]``: none, or unreadable).

    Only the first entry of ours per event is looked at: the one ``wire`` rewrites. ``kind`` is
    ``"previous"`` (``sync`` rewrites it) or ``"custom"`` (``wire`` keeps it and warns); a custom
    matcher that routes every tool call is not reported. Read only, for ``doctor``.
    """
    try:
        data = jsonio.read_json(Path(project_root) / SETTINGS_FILE, default=None)
    except (EnvError, ValueError, RecursionError, OSError):
        return []
    section = data.get("hooks") if isinstance(data, dict) else None
    if not isinstance(section, dict):
        return []
    found = []
    for event, script in EVENTS:
        expected = MATCHERS.get(event)
        entries = section.get(event)
        if expected is None or not isinstance(entries, list):
            continue
        entry = next((e for e in entries if isinstance(e, dict) and isinstance(e.get("hooks"), list)
                      and _is_devteam_entry(e, script)), None)
        if entry is None:
            continue
        matcher = entry.get("matcher")
        kind = matcher_kind(event, matcher, expected)
        if kind == "same" or (kind == "custom" and matcher in ROUTES_EVERYTHING):
            continue
        found.append({"event": event, "matcher": matcher, "expected": expected, "kind": kind})
    return found


def missing_ask_rules(project_root):
    """Our ``permissions.ask`` rules absent from the settings file, for ``doctor``."""
    settings_path = Path(project_root) / SETTINGS_FILE
    try:
        data = jsonio.read_json(settings_path, default=None)
    except (EnvError, ValueError, RecursionError):
        return list(permissions.CLAUDE_ASK_RULES)
    return permissions.claude_rules_present(data if isinstance(data, dict) else {})
