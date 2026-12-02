#!/usr/bin/env python3
"""The decision half of the autopilot hooks (ADR-0086).

The hook scripts gate in bash (a string test and an existence check) and call this once past
the gate. It reads the hook payload on stdin and the project's run record through
``devteam.autopilot`` (the same functions the ``devteam autopilot`` subcommands call), so no
hook parses a record itself.

    autopilot_guard.py <mode> <project-root>

    pre-tool   a question tool, or a shell command with a push/merge/publish/destructive shape the
               run does not authorize: logs it (``defer --from-hook``) and prints the refusal
               reason; prints nothing when there is no active run for the session or nothing matches
    permission an approval prompt (Claude Code / Codex ``PermissionRequest``, opencode
               ``permission.asked``): logs it and prints the provider's deny decision
    stop       the Stop payload: prints the continuation reason when ``stop-check`` blocks
    prime      prints the re-prime lines (at most five) of the session's active run
    active     prints nothing; exit 0 when the payload's session has an active run, else 1

Fails open: any error prints nothing and exits 0 (1 for ``active``), because a hook never breaks
or blocks the provider on its own failure. A refusal is only ever a deny; nothing here approves.

THE SHAPE LIST. ``SHAPES`` below is the one place the shell-command shapes live. It is defence in
depth: ``skills/shared/autopilot/SKILL.md`` § Decision Policy is the policy, and the list only
catches the class-C commands (push, merge, publish, release, deploy, destructive) that an agent
reaches for by habit. A shape is matched per simple command (``&&``, ``;``, ``|`` split a line and
``bash -c "…"`` is looked into), so ``cd x && git push`` is caught. ``git push`` and
``gh pr create --draft`` are covered when the run authorizes them (``authorizations``); every
other shape is refused whatever the run authorizes.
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
    "Class C, not authorized in this run: {what}. Nobody is at the keyboard: park this work with "
    "devteam autopilot park and continue with independent work "
    "(skills/shared/autopilot/SKILL.md § Decision Policy)."
)
PERMISSION_REASON = (
    "Nobody is at the keyboard: this approval was denied. Class C: park this work with devteam "
    "autopilot park and continue with independent work (skills/shared/autopilot/SKILL.md § Decision Policy)."
)

SHELL_TOOLS = frozenset({"Bash", "bash", "exec_command", "shell", "local_shell"})
#: Commands that wrap another command: the wrapped one is what is matched.
WRAPPERS = frozenset({"sudo", "command", "exec", "time", "nohup", "env", "nice", "xargs"})
SHELLS = frozenset({"bash", "sh", "zsh", "dash"})
OPERATORS = frozenset({"&&", "||", ";", "|", "&", "(", ")", "|&", ";;", "\n"})

#: (name, matcher(words, ctx) -> bool, authorization that covers it or None)
# Matchers take the simple command's words (wrappers and env assignments stripped) and a context
# holding the run, the working directory and the current branch. The list is ordered by how often
# an agent reaches for each; the first match decides.


def _git_args(words):
    """The words after ``git``, skipping its global options; ``[]`` when this is not a git call."""
    if not words or os.path.basename(words[0]) != "git":
        return []
    index = 1
    while index < len(words):
        word = words[index]
        if word in ("-C", "-c", "--git-dir", "--work-tree", "--namespace"):
            index += 2
        elif word.startswith("-"):
            index += 1
        else:
            break
    return words[index:]


def _is(words, program, *subcommand):
    if not words or os.path.basename(words[0]) != program:
        return False
    rest = [w for w in words[1:] if not w.startswith("-")]
    return tuple(rest[: len(subcommand)]) == subcommand


def _flags(words):
    return [w for w in words if w.startswith("-")]


def _short(words, *letters):
    for word in words:
        if word.startswith("-") and not word.startswith("--") and any(c in word[1:] for c in letters):
            return True
    return False


def _is_force_push(args, rest):
    if any(w in ("--force", "--force-with-lease", "--force-if-includes", "--mirror", "--delete") or w.startswith("--force-with-lease=")
           for w in rest):
        return True
    if _short(rest, "f", "d"):
        return True
    return any(w.startswith("+") or (w.startswith(":") and len(w) > 1) for w in rest if not w.startswith("-"))


def _targets_base(rest, base):
    if not base:
        return False
    for word in rest:
        if word.startswith("-"):
            continue
        ref = word.split(":")[-1].replace("refs/heads/", "")
        if ref == base:
            return True
    return False


def _push(words, ctx):
    args = _git_args(words)
    if not args or args[0] != "push":
        return None
    rest = args[1:]
    if _is_force_push(args, rest):
        return ("git push --force / --delete / --mirror", None)
    if _targets_base(rest, ctx["base"]):
        return ("git push to the base branch {}".format(ctx["base"]), None)
    return ("git push", "push")


def _draft_pr(words, ctx):
    if not (_is(words, "gh", "pr", "create") or _is(words, "glab", "mr", "create")):
        return None
    if "--draft" in words or "-d" in words:
        return ("a draft pull request", "draft-pr")
    return ("a pull request that is not a draft", None)


def _merge(words, ctx):
    if _is(words, "gh", "pr", "merge") or _is(words, "glab", "mr", "merge"):
        return ("a pull request merge", None)
    args = _git_args(words)
    if args and args[0] == "merge" and "--abort" not in args and "--quit" not in args:
        if ctx["on_base"]:
            return ("git merge into the base branch", None)
    return None


def _release(words, ctx):
    if _is(words, "gh", "release"):
        return ("gh release", None)
    for tool in ("npm", "pnpm", "yarn", "cargo", "poetry", "gem"):
        if _is(words, tool, "publish") or (tool == "gem" and _is(words, tool, "push")):
            return ("{} publish".format(tool), None)
    if _is(words, "twine", "upload"):
        return ("twine upload", None)
    if _is(words, "docker", "push") or _is(words, "docker", "image", "push") or _is(words, "podman", "push"):
        return ("docker push", None)
    return None


_DEPLOY = (
    ("terraform", ("apply", "destroy")), ("kubectl", ("apply", "delete", "rollout", "scale")),
    ("helm", ("install", "upgrade", "uninstall", "rollback")), ("firebase", ("deploy",)),
    ("flyctl", ("deploy",)), ("fly", ("deploy",)), ("wrangler", ("deploy", "publish")),
    ("serverless", ("deploy", "remove")), ("sls", ("deploy", "remove")), ("vercel", ("deploy", "--prod", "promote")),
    ("netlify", ("deploy",)), ("cdk", ("deploy", "destroy")), ("pulumi", ("up", "destroy")),
)


def _deploy(words, ctx):
    for tool, verbs in _DEPLOY:
        if words and os.path.basename(words[0]) == tool:
            rest = words[1:]
            if any(v in rest for v in verbs):
                return ("{} {}".format(tool, next(v for v in verbs if v in rest)), None)
    if words and os.path.basename(words[0]) == "vercel" and "--prod" in words:
        return ("vercel --prod", None)
    return None


def _reset_hard(words, ctx):
    args = _git_args(words)
    if args and args[0] == "reset" and "--hard" in args and ctx["on_base"]:
        return ("git reset --hard on the base branch", None)
    return None


def _branch_delete(words, ctx):
    args = _git_args(words)
    if args and args[0] == "branch":
        rest = args[1:]
        if _short(rest, "D") or (("--delete" in rest or _short(rest, "d")) and ("--force" in rest or _short(rest, "f"))):
            return ("git branch -D", None)
    return None


def _inside(path, root):
    path, root = os.path.realpath(path), os.path.realpath(root)
    return path != root and (path + os.sep).startswith(root + os.sep)


def _rm(words, ctx):
    if not words or os.path.basename(words[0]) != "rm":
        return None
    if not (any(f == "--recursive" for f in _flags(words)) or _short(words, "r", "R")):
        return None
    worktree, cwd = ctx["worktree"], ctx["cwd"]
    for target in [w for w in words[1:] if not w.startswith("-")] or ["."]:
        if re.search(r"[$`]", target):
            return ("rm -r on a path that cannot be shown to be inside the worktree", None)
        resolved = os.path.normpath(os.path.join(cwd, os.path.expanduser(target)))
        if not worktree or not _inside(resolved, worktree) or os.path.basename(resolved) == ".git":
            return ("rm -r outside the worktree (or of the worktree itself)", None)
    return None


SHAPES = (_push, _draft_pr, _merge, _release, _deploy, _reset_hard, _branch_delete, _rm)


def _tokens(text):
    lexer = shlex.shlex(text, posix=True, punctuation_chars=True)
    lexer.whitespace_split = True
    lexer.commenters = ""
    return list(lexer)


def _simple_commands(text, depth=0):
    """Every simple command of a shell line as a list of words, ``bash -c "…"`` bodies included."""
    try:
        tokens = _tokens(text)
    except ValueError:
        tokens = text.split()
    commands, current = [], []
    for token in tokens + [";"]:
        if token in OPERATORS or (token and set(token) <= set("();&|")):
            if current:
                commands.append(current)
            current = []
        else:
            current.append(token)
    found = []
    for words in commands:
        while words and (re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", words[0]) or os.path.basename(words[0]) in WRAPPERS):
            words = words[1:]
            while words and words[0].startswith("-") and len(words[0]) > 1 and os.path.basename(words[0]) not in WRAPPERS:
                words = words[1:]
        if not words:
            continue
        found.append(words)
        if depth < 3 and os.path.basename(words[0]) in SHELLS | {"eval"}:
            for index, word in enumerate(words[1:], 1):
                if word == "-c" or (word.startswith("-") and word.endswith("c") and not word.startswith("--")):
                    if index + 1 < len(words):
                        found.extend(_simple_commands(words[index + 1], depth + 1))
                    break
            else:
                if os.path.basename(words[0]) == "eval":
                    found.extend(_simple_commands(" ".join(words[1:]), depth + 1))
    return found


def _command_of(payload):
    for key in ("tool_input", "args"):
        value = payload.get(key)
        if isinstance(value, dict):
            command = value.get("command", value.get("cmd"))
            if isinstance(command, list):
                command = shlex.join(str(c) for c in command)
            if isinstance(command, str) and command.strip():
                return command
    return ""


def _branch(cwd):
    lines = autopilot._git(cwd, "symbolic-ref", "--short", "-q", "HEAD") if cwd and os.path.isdir(cwd) else None
    return lines[0].strip() if lines else ""


def classify(command, run, cwd=None):
    """``(what, covered_by)`` of the first refused shape in ``command``, else ``None``.

    ``covered_by`` is the authorization that would have allowed it; a shape the run authorizes is
    not returned at all.
    """
    worktree = run.get("worktree") or ""
    cwd = cwd or worktree or os.getcwd()
    base = run.get("base_branch") or ""
    commands = _simple_commands(command)
    # `git checkout main && git merge x`: a switch to the base branch earlier in the line counts.
    switched = any(
        (len(_git_args(w)) > 1 and _git_args(w)[0] in ("checkout", "switch") and _git_args(w)[-1] == base) for w in commands
    )
    ctx = {"run": run, "cwd": cwd, "worktree": worktree, "base": base,
           "on_base": bool(base) and (switched or _branch(cwd) == base)}
    authorized = run.get("authorizations") or {}
    for words in commands:
        for shape in SHAPES:
            hit = shape(words, ctx)
            if hit is None:
                continue
            what, covered = hit
            if covered and authorized.get({"push": "push", "draft-pr": "draft_pr"}[covered]):
                continue
            return what, covered
    return None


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


def _tool_of(payload):
    return payload.get("tool_name") or payload.get("tool") or ""


def pre_tool(root, payload):
    event = payload.get("hook_event_name")
    if event and event != "PreToolUse":
        return ""
    tool = _tool_of(payload)
    question = tool in autopilot.QUESTION_TOOLS or (autopilot.tasks.codex_tool(tool) if tool else "") in autopilot.QUESTION_TOOLS
    shell = tool in SHELL_TOOLS
    if not question and not shell:
        return ""
    run = _active_run(root, payload)
    if run is None:
        return ""
    what = None
    if not question:
        hit = classify(_command_of(payload), run, payload.get("cwd") if isinstance(payload.get("cwd"), str) else None)
        if hit is None:
            return ""
        what = hit[0]
    entry = autopilot.defer_from_hook(root, payload)["id"]
    head = LOG.format(id=entry) if entry else "[DEVTEAM:AUTOPILOT] "
    return head + (QUESTION_REASON if question else SHAPE_REASON.format(what=what))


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
            return 0 if _active_run(root, payload) is not None else 1
        out = {"pre-tool": pre_tool, "permission": permission, "stop": stop, "prime": prime}[mode](root, payload)
        if out:
            print(out)
    except Exception:  # noqa: BLE001 - a hook fails open
        return 1 if mode == "active" else 0
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
