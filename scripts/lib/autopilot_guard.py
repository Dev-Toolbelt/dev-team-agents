#!/usr/bin/env python3
"""The decision half of the autopilot hooks (ADR-0089).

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
    timed-out  prints the refusal of a ``pre-tool`` call that did not finish in time (see below) and logs it
               when the payload's session has an active run

The guard is a best-effort defence against an injected or mistaken one-line call, not a boundary
against a determined agent running as the same OS account: a script, a Makefile target or an
``npm run`` entry that does the same thing is not looked into. Every textual test runs on the raw
command and on a NORMALIZED copy (every ``'``, ``"`` and ``\\`` removed, a line continuation joined), so
quoting a word apart (``git 'pu'sh``, ``ar''m``) does not hide it.

Claude Code's ``PowerShell`` tool is a shell tool like ``Bash``; its command is read with ``\\`` as ``/``
(``pwsh.as_posix``). EVERY shell command, of any tool, is also read the PowerShell way (``devteam/pwsh.py``),
since the ``bash`` tool of opencode and Codex runs PowerShell on Windows: write and delete cmdlets with their
aliases in any case, ``-Rec``-style prefixes, ``&``, ``.exe``, backticks, ``\\`` paths, ``[IO.File]`` writes,
``cmd /c``, ``pwsh -c``/``-enc`` and ``iex``. That reading only ever ADDS a refusal.

``pre-tool`` refuses, in this order:

1. ALWAYS, run or no run (``<project-root>`` may be empty), for every command the call carries, unless
   the command is ONE simple literal call of an agent ``devteam autopilot`` subcommand or an in-run
   ``devteam backlog`` leaf (where ``--question arm`` is only an argument):
   a. EXECUTING a hook-only verb, by coarse text: a line naming ``devteam`` or ``autopilot`` with ``arm``,
      ``pause``, ``stop-check``, ``prime`` as a word or any ``--from-h…`` (variables, ``xargs``,
      ``find -exec``, aliases and wrappers do not hide it); a python line naming ``devteam`` with a verb
      WORD (not inside a longer word; ``_``, ``-`` and ``.`` separate; ``\\x5f``-style escapes and ``%s``-style
      format codes are decoded first) or ``auto``…``pilot``. Accepted limits: a verb cut out of a longer word
      by slicing or a string method (``.replace``, ``.strip``, ``.removesuffix``) passes, like a concatenated
      one, and a whole-word ``arm`` between hyphens in a path (``dashboard-arm-fix``) is still refused; a
      ``devteam … autopilot`` call whose subcommand is not literally an agent one; python (or a direct run)
      of this script;
   b. WRITING the run records: a line naming the records (``autopilot-runs``; ``autopilot-`` followed by a
      character that cannot continue a plain name, which is how a built name looks once quotes are
      stripped; a prefix, glob or brace form such as ``autopilot-r*`` or ``autopilot-{runs,x}``) with any
      write indicator (``>`` other than the redirections below, ``tee``, ``cp``, ``mv``, ``ln``, ``rm``, ``mkdir``, ``touch``, ``truncate``,
      ``chmod``, ``rsync``, ``dd``, ``sed -i``, ``perl -i``, ``open(``, ``.write``, ``shutil``, ``os.``…, and the
      writers a redirect used to cover by accident: ``sort -o``, ``uniq``, ``sponge``, ``split``, ``patch``,
      ``curl -o/-O/--output``, ``wget -O``, ``--output=``, ``tar`` with ``-x``/``-c``/``-C``, ``unzip -d``,
      ``base64 -o``) or
      a write shape whose target globs to ``autopilot-runs``; a Write, Edit, MultiEdit, NotebookEdit,
      apply_patch or opencode write/edit/patch path naming ``autopilot-runs`` or resolving inside the
      project's run directory. A bare ``autopilot-<name>`` (a worktree path, a hook file name) passes, as
      does reading, diffing or staging the autopilot source files. Redirections that never write a file are
      removed before the indicators and redirect targets are read: ``[N]>/dev/null``, ``[N]>>/dev/null``,
      ``&>/dev/null``, ``&>>/dev/null`` (``nul`` too, on Windows only), ``[N]>&M`` and ``[N]>&-``. The null
      device must be a whole word: ``>/dev/null*``, ``>/dev/null$X`` and ``>/dev/null?`` are not stripped. A
      real write in the same line still refuses. Accepted false positive: a read naming the records with a
      ``>`` that writes anywhere else is refused, and so is a search for the bare ``autopilot-`` prefix or a
      ``*run*`` glob with one. Not caught (best effort): a ``cd`` into the
      records in one call and a relative write in a later one.
Also always on, after rule 1: ARMING ANOTHER SESSION. Only the user's own typed command arms (ADR-0089), and a
hook cannot tell a typed prompt from one an agent wrote for a session it launches or messages. So a call that
carries a prompt ``autopilot.would_arm`` accepts is refused: a session tool (``SESSION_TOOLS``), and a shell
command that runs ``claude``, ``codex`` or ``opencode`` with such a prompt as an argument, in ``opencode run
--command`` or ``opencode api`` data, or visibly fed to that launch: ``echo``/``printf``/``cat`` in its pipeline
or substitution, its heredoc or here-string, a variable it uses, or a launch written into a shell that way.
Comments are ignored; a search or file read that merely feeds a launcher shows nothing. ``--attended``, the status
form and the non-arming subcommands pass. Best effort, and it prefers passing ordinary work. Not seen: a prompt
read from a file or a variable set by an earlier call, a script, an alias or another launcher name, ``tmux``,
interpreter code (``python -c``), a parameter default (``${x:-…}``), a brace group piped into a launcher, text
rewritten on the way (``sed``, ``tr``), substitutions nested more than three deep and an unclosed quote.
The command is also read the PowerShell way (``_ps_launch_arms``, ADR-0132): ``Start-Process`` and its aliases,
``&``, ``iex`` of a literal string, a nested ``pwsh``, ``cmd /c``, ``wt``, ``wsl``, ``Get-Command`` as the program,
backticks, ``.exe``/``.cmd`` paths, a list over several lines, a variable or here-string set in the same command and
text piped into the launcher. A fault of that reading refuses. Not seen there: a splatted hashtable, ``iex`` of a
variable, ``$a += …``, a ``foreach`` variable, ``Set-Variable``, a prompt built by interpolation or whose start is
built by ``-f``, ``-join`` or ``+``, a variable passed to a nested ``pwsh -Command``, a list over several lines
inside a nested script, ``(gcm …)`` spelled any other way and a process started through .NET. ``Start-Process``
joins its list without quotes, so a prompt there is split unless it carries its own quotes: an unquoted
``/devteam:sprint status`` is refused. A bash ``\\"`` ends a PowerShell string, so a commit message such as
``"a \\"(claude /devteam:sprint)\\" rule"`` is refused too.

2. While a run is active, whatever the session: ``devteam autopilot wait`` from another session than the run's
   or from a sub-agent (the payload carries ``agent_id`` or an opencode ``parent_id``; ``agent_type`` alone does not count); the
   signal lets the run's own main session end a turn, so nobody else may record it. Where a provider's
   payload carries none of those fields the call cannot be told from the main session's (``wait`` is then
   bound to the session id alone).
3. While a run is active for the session: a question tool; a shell command that names one of
   ``SHAPE_WORDS`` (or ``EXTRA_SHAPES``), except ONE simple call of an in-run ``devteam autopilot``
   leaf or of ``devteam backlog claim|release|prime|ready``; a git, gh, package or deploy command with a
   substitution (``$(``, a backtick, ``${``); a ``git config``/``git -c`` write of a remote, branch
   remote, URL rewrite, hooks path, ssh command, alias, credential or include key and
   ``git remote add|set-url|rename``; a write to ``.git/config``, ``.git/hooks/``, a worktree's ``.git``
   file, the ``core.hooksPath`` directory or the global/system git config (shell or file tools; an
   assignment ``GIT_CONFIG_GLOBAL=/dev/null`` or ``GIT_CONFIG_SYSTEM=/dev/null``, which only empties the
   config, does not name it, and an environment value of the null device is not a config file; any other
   ``GIT_CONFIG_GLOBAL=``/``GIT_CONFIG_SYSTEM=`` assignment is refused, and so is ``git config --global``,
   ``--system`` or ``-f``/``--file`` naming a global or system config path, whatever the key); a
   destructive command (``rm -r``, ``find -delete``/``-exec rm``, ``rmtree``) that is chained, changes
   directory, or targets anything outside the run's worktrees; an MCP tool whose name carries one of
   ``MCP_WORDS``. Only the GitHub adapter's own writes are deferred, not parked (ADR-0116), and only when the
   program of a command is ``gh`` (``env``/``command``/a full path included; text in a commit message or an ``echo``
   is not a call): ``gh [-R X] issue create|new|edit|close|reopen|comment``, ``label create|edit``,
   ``project item-add|item-edit``, the verb being the FIRST positional word after the noun; and the GitHub MCP tools
   ``create_issue``, ``update_issue``, ``add_issue_comment``, ``add_sub_issue`` and ``issue_write``/``label_write``/
   ``sub_issue_write`` with a ``method`` of create, update or add. No ``gh api`` or graphql call is ever deferred:
   a writing one (``EXTRA_SHAPES``, matched on the raw and the normalized text) is parked. The hook's own log entry
   is the deferred write: kind ``action``, class B, ``Tracker write deferred: <label> — <brief>``; the agent does
   the local part and continues (``TRACKER_REASON``). The call is deferred only when EVERY command has no class C
   hit and no substitution (the stricter reason wins): any other ``gh issue|label|project|pr|alias|extension``
   write, a writing ``gh api``, a write to the GitHub API by curl, wget or httpie or a hit of the rules above makes the
   whole call ``SHAPE_REASON``.
   ``$'…'`` and ``$"…"`` count as substitutions. Every command of the call is
   judged (``command``, Codex ``cmd`` and ``write_stdin`` ``chars``); one refusal refuses the call. Each
   refusal is logged (``defer --from-hook``).

The in-run match is a coarse, case-insensitive text test over the whole command — every line,
backtick, heredoc and quoted string — not a shell parse: ``G=git; $G push`` and ``echo push | xargs git``
are refused because the word is there. It denies too much by design; pushing, merging and opening a
draft PR go through ``devteam autopilot push|merge|draft-pr``, which check what the run authorizes.

Fails open until the run is known (a hook never breaks the provider on its own failure); once an active
run of the session is found, an internal error while judging a shell, file or MCP call denies it.

Also always on, after rule 1 (ADR-0127): a write to ``environment-approvals.json`` by shell or file tool, and a
call of the hook that stores an approval (``06c-environment-approval.sh``, or the ``capture`` functions of
``devteam.environment_approval`` run by python). Reading the record and editing the sources pass. Best effort.

Two exceptions to failing open, both in ``pre-tool`` mode. A payload whose JSON nests too deeply to be read
(``RecursionError``) is REFUSED. And ``pre-tool`` has ``PRE_TOOL_BUDGET`` seconds, because a provider that
does not refuse a timed-out hook lets the call through (opencode does refuse after 20 s, the others do not).
A call whose judgement does not finish in time is REFUSED: a C
thread (``faulthandler``) ends the process with exit status 1 and a stack dump on stdout, which begins
``Timeout (``, a text no refusal has. ``05b-autopilot-guard.sh`` takes that text, never shows it, and asks this
script's ``timed-out`` mode for the refusal. A crash or an import error prints nothing on stdout and still lets
the call through. Waiting for a lock (2 s each, ``HOOK_LOCK_TIMEOUT``) or a slow ``git`` counts against the budget.
"""

import bisect
import faulthandler
import fnmatch
import functools
import itertools
import json
import os
import re
import shutil
import sys
import unicodedata

# `python3 -I` drops the script's directory; the CLI package sits beside this file.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from devteam import autopilot, autopilot_delegation, project, pwsh, sprint_consent, sprint_orchestration  # noqa: E402
from devteam.errors import DevteamError  # noqa: E402
from devteam.shellwords import shell_words as _shell_words  # noqa: E402

LOG = "[DEVTEAM:AUTOPILOT] Logged as {id}. "
QUESTION_REASON = (
    "Nobody is at the keyboard: apply .dev-team-agents/skills/shared/autopilot/SKILL.md § Decision Policy "
    "(class A/B: decide and continue; class C: park this work with devteam autopilot park and "
    "continue with independent work)."
)
SHAPE_REASON = (
    "Class C, not run during autopilot: {what}. Push, merge and a draft PR go through `devteam autopilot "
    "push|merge|draft-pr`, which check what the run authorizes; anything else (publish, deploy, release) is "
    "parked: devteam autopilot park, then continue with independent work (.dev-team-agents/skills/shared/autopilot/SKILL.md "
    "§ Decision Policy). If the word is only text (a commit message, a search), write the message to a file "
    "and use `git commit -F <file>`, or use the Grep and Read tools."
)
_TEXT_HINT = (
    "If the words are only text (a commit message, an issue body, a search), write it to a file and use "
    "`git commit -F <file>` or `gh issue ... --body-file <file>`, or use the Grep and Read tools."
)
TRACKER_REASON = (
    "Tracker write deferred during autopilot: {what}. The guard logged it as {id}; do the local part (the sprint "
    "file) and continue: do not run defer for it and do not park. " + _TEXT_HINT
)
TRACKER_UNLOGGED_REASON = (
    "Tracker write deferred during autopilot: {what}. The guard could not write the log entry: log it yourself with "
    "`devteam autopilot defer --kind action --class B --question \"Tracker write deferred: {what}\"`, then do the "
    "local part (the sprint file) and continue; do not park. " + _TEXT_HINT
)
#: The class mark ``classify`` returns for a call the tracker rules defer (a class C call returns ``None``).
TRACKER_MARK = "tracker"
OWNER_REASON = (
    "[DEVTEAM:AUTOPILOT] Refused: `devteam autopilot {verb}` {why}. A run is driven only by the session it belongs to; "
    "a sub-agent reports its result instead and the main session records it, with `--run <id>` naming the run "
    "(.dev-team-agents/skills/shared/autopilot/SKILL.md § Parallel runs)."
)
START_REASON = (
    "[DEVTEAM:AUTOPILOT] Refused: `devteam autopilot start` {why}. A run starts from the armed session's own shell call, "
    "which is what binds it to that session (.dev-team-agents/skills/shared/autopilot/SKILL.md § Parallel runs)."
)
#: Payload fields that mark a call as a sub-agent's: Claude Code and Codex ``agent_id`` (Codex keeps the parent's
#: ``session_id``), opencode ``parent_id`` on a child session. ``agent_type`` alone is not a mark: a main session
#: started under ``--agent`` or a default agent (``orchestrator_default``) carries it in every payload.
SUBAGENT_FIELDS = ("agent_id", "agentId", "parent_id")
FENCE_REASON = (
    "[DEVTEAM:AUTOPILOT] Refused: the forked sprint run {run} has ended and its commits are kept. Change nothing "
    "more: end your turn with your report for the parent run {parent}. Until the user types in this session, or "
    "{until}, only reading is allowed: git status|log|diff|show|rev-parse, cat, ls and `devteam autopilot "
    "status|report|list|show|children|surfaces`, each as one plain command with no quotes, globs, `~`, `-C` or "
    "redirects."
)
CHILD_SCHEDULE_REASON = (
    "[DEVTEAM:AUTOPILOT] Refused: a forked sprint run schedules no prompt of its own. Finish the work in this turn, "
    "or park the step with `devteam autopilot park`."
)
#: The ``devteam autopilot`` verbs that act on a live run: only the session that owns it runs them.
RUN_OWNED = ("wait", "end", "step", "defer", "note", "park", "push", "merge", "draft-pr", "delegate")
#: ``autopilot`` followed, after only options (``--path``/``--run`` with their value), by a run-owned verb in the
#: subcommand position: ``autopilot status; git push`` names no run-owned verb, ``autopilot --json push`` does.
_NAMES_OWNED = re.compile(
    r"autopilot[\s'\"\\]+(?:(?:--(?:path|run)(?:=|\s+)\S+|-\S*)[\s'\"\\]+)*(?:{})(?![\w-])".format("|".join(RUN_OWNED)),
    re.I)
GENERIC_REASON = (
    "Class C: this call could not be checked during the autopilot run, so it was denied. Park this work with "
    "devteam autopilot park and continue with independent work (.dev-team-agents/skills/shared/autopilot/SKILL.md § Decision Policy)."
)
ALWAYS_REASON = (
    "[DEVTEAM:AUTOPILOT] Refused: {what}. `devteam autopilot arm|pause|stop-check|prime` and `defer --from-hook` "
    "are run by the hooks only, and the records under autopilot-runs/ are written by the devteam CLI only. "
    "Autopilot is armed only by the user's own typed command or chosen option."
)
ENVIRONMENT_REASON = (
    "[DEVTEAM:ENVIRONMENT] Refused: {what}. An approval is stored only by the hook, from the user's own pick, and "
    "environment-approvals.json is written by the devteam CLI only; `devteam environment forget` removes approvals."
)
#: The most ``pre-tool`` may take, in seconds: a provider lets a call through when its hook outruns the hook timeout
#: (opencode refuses the call itself after 20 s, Claude Code and Codex wait 600 s by default), so a judgement that
#: cannot finish is refused here first.
#: ``main(argv, budget=…)`` is the only way to change it (a test's); nothing reads it from the environment.
PRE_TOOL_BUDGET = 5.0
#: The ``timed-out`` log step has ``TIMED_OUT_LOG_BUDGET`` seconds and waits at most ``TIMED_OUT_LOCK_WAIT`` of them for the
#: run lock: the timed-out ``pre-tool`` ended without releasing it, so the lock may stay (about 30 s, until it is taken over).
TIMED_OUT_LOG_BUDGET = 2.0
TIMED_OUT_LOCK_WAIT = 0.5
TIMEOUT_REASON = (
    "[DEVTEAM:AUTOPILOT] Refused: the command could not be checked in time (the guard stopped after {seconds:g} "
    "seconds). Put long content in a file with the file tool (Write or Edit), then run a shorter command that reads "
    "it. If the command is already short, run it again: a slow git can cause this."
)
ARMING_REASON = (
    "Refused: {what} carries a prompt that would arm autopilot in another session, and only the user's own typed "
    "command or chosen option arms it (ADR-0089). Add --attended to that prompt, or give the user the command to "
    "type."
)
ARMING_UNREAD_REASON = (
    "Refused: this command could not be checked the PowerShell way for a prompt that would arm autopilot in another "
    "session (ADR-0089). Run a shorter or simpler command."
)
UNREADABLE_REASON = (
    "[DEVTEAM:AUTOPILOT] Refused: the call's arguments nest too deeply to be checked. Put the content in a file "
    "with the file tool (Write or Edit) and pass a flatter argument."
)
PERMISSION_REASON = (
    "Nobody is at the keyboard: this approval was denied. Class C: park this work with devteam "
    "autopilot park and continue with independent work (.dev-team-agents/skills/shared/autopilot/SKILL.md § Decision Policy)."
)

#: Shell tools per provider; Codex ``write_stdin`` types into a running ``exec_command`` session, so its
#: ``chars`` are judged as a shell command too.
SHELL_TOOLS = frozenset({"Bash", "bash", "PowerShell", "exec_command", "shell", "local_shell", "write_stdin"})
#: File-writing tools per provider: Claude Code, the opencode spellings, Codex apply_patch.
EDIT_TOOLS = frozenset({"Write", "Edit", "MultiEdit", "NotebookEdit", "write", "edit", "multiedit", "patch", "apply_patch"})
PATH_KEYS = ("file_path", "filePath", "notebook_path", "path")
PATCH_KEYS = ("patchText", "patch", "input", "command")
PATCH_HEADER = re.compile(r"^\*\*\* (?:Add|Update|Delete) File: (.+)$|^\*\*\* Move to: (.+)$", re.M)
#: Tools that start, message or schedule a session, by bare name, and the arguments that become its prompt: Claude
#: Code and Claude Desktop, then Codex Desktop. opencode has no such tool; it does this from the shell.
#: ``send_message`` counts only on a session server (a chat server's tool has the same name).
SESSION_TOOLS = {
    "start_session": ("prompt", "background"), "hand_off_to_session": ("remaining_plan",),
    "SendMessage": ("message",), "send_message": ("message",),
    "create_scheduled_task": ("prompt",), "update_scheduled_task": ("prompt",),
    "CronCreate": ("prompt",), "ScheduleWakeup": ("prompt",),
    "create_thread": ("prompt",), "fork_thread": ("prompt",), "send_message_to_thread": ("prompt", "message"),
}

#: THE word list: a shell command whose raw or normalized text names one of these is refused during a run.
SHAPE_WORDS = ("push", "merge", "publish", "deploy", "release", "upload", "update-ref", "send-pack", "http-push")
#: ``gh``, then the repository flags it takes before the subcommand (``-R o/r``, ``-R=o/r``, ``--repo o/r``, ``--repo=o/r``).
_GH_FLAGS = r"(?<![\w-])gh(?:\s+(?:-R\s*=?\s*\S+|--repo(?:=|\s+)\S+))*"
#: A writing ``gh api`` call, whole text, quote-blind: a method (``-X PUT``, ``-X=PUT``, ``-iXPUT``, ``--method=PUT``)
#: or a field/input option (``-f``, ``-ftitle=x``, ``-Fbody=x``, ``--field``, ``--raw-field``, ``--input``), which
#: makes the call a POST. Never deferred, even on a tracker endpoint: the endpoint cannot be told from the text.
_GH_API_METHOD = re.compile(_GH_FLAGS + r"\s+api\b.*\s(?:-[A-Za-z]*X\s*=?\s*|--method[\s=]+)(?:post|put|patch|delete)\b", re.I | re.S)
_GH_API_FIELD = re.compile(_GH_FLAGS + r"\s+api\b.*\s(?:-[A-Za-z]*[fF]|--field|--raw-field|--input)(?=[\s=]|\S)", re.I | re.S)

#: A write to the GitHub API by an HTTP client, whole text and quote-blind like the ``gh api`` rules: the client word, a
#: GitHub API host (``api.``/``uploads.github.com``, or a GHE ``/api/v3`` / ``/api/graphql`` path) and a write sign
#: after it. curl: ``-X``/``--request`` (also ``--expand-``) with any method but get/head/options (so ``$M`` counts), a
#: data, upload or config flag (``-d -F -T -K --data* --json --form* --upload-file --config``); a short cluster is only
#: curl's no-value flags before the letter (``-4X``, ``-#XPUT``, ``-sd``), because any other letter starts a value
#: (``-odata.json``). wget/wget2: ``--method=`` with such a method, ``--post-*``, ``--body-*``. httpie (``http``,
#: ``https``, ``xh``, ``xhs``; never a ``scheme://``): a writing method word, a ``key=value`` / ``key:=value`` /
#: ``key@file`` item (never an option) or ``--raw``. Residue: a method or body that ``~/.curlrc`` supplies.
_HTTP_VERBS = r"(?:post|put|patch|delete)"
_NOT_READ = r"(?!['\"]*(?:get|head|options)\b)\S"
_GH_HOST = re.compile(r"(?:(?:api|uploads)\.github\.com|/api/v3\b|/api/graphql)", re.I)
_CURL_FLAGS = r"[afgGiIjklLnNpRJOSsvqBZ0-46#:]*"
_CURL_WRITE = re.compile(
    r"\s(?:-(?-i:" + _CURL_FLAGS + r"X)\s*=?\s*" + _NOT_READ + r"|--(?:expand-)?request[\s=]+" + _NOT_READ
    + r"|-(?-i:" + _CURL_FLAGS + r"[dFTK])|--(?:expand-)?(?:data[\w-]*|json|form[\w-]*|upload-file|config)\b)", re.I)
_WGET_WRITE = re.compile(r"\s--(?:method[\s=]+" + _NOT_READ + r"|post-(?:data|file)|body-(?:data|file))", re.I)
_HTTPIE_WRITE = re.compile(r"\s(?:" + _HTTP_VERBS + r"\s|--raw\b|(?!-)[\w.\[\]-]+(?::=|=(?!=)|@\S))", re.I)


#: ``Invoke-RestMethod`` / ``Invoke-WebRequest``: a writing ``-Method``, ``-Body``, ``-InFile`` or ``-Form``.
_REST_WRITE = re.compile(r"\s-(?:met\w*[\s:=]+['\"]?" + _HTTP_VERBS + r"\b|bod\w*|inf\w*|form\b)", re.I)


class _HttpWrite:
    """Whole-text matcher with the ``re.Pattern.search`` shape: the first client word, then the host and a write sign
    each looked up once from there (three linear scans, no lookahead per client match)."""

    def __init__(self, client, write):
        self._client = re.compile(client, re.I)
        self._write = write

    def search(self, text):
        found = self._client.search(text)
        return bool(found and _GH_HOST.search(text, found.start()) and self._write.search(text, found.start()))


_HTTP_API_WRITES = (
    _HttpWrite(r"(?<![\w-])curl\b", _CURL_WRITE),
    _HttpWrite(r"(?<![\w-])wget2?\b", _WGET_WRITE),
    _HttpWrite(r"(?<![\w./-])(?:http|https|xhs?)(?![\w:./-])", _HTTPIE_WRITE),
    _HttpWrite(r"(?<![\w-])(?:invoke-restmethod|invoke-webrequest|irm|iwr)(?![\w-])", _REST_WRITE),
)
_HTTP_API_LABEL = "a write to the GitHub API over HTTP"

#: Shapes the words miss, matched on the same texts.
EXTRA_SHAPES = (
    (re.compile(r"(?<![\w-])branch\s+(?:-[a-z]*[fdmc][a-z]*|--force|--delete)\b", re.I), "git branch -f/-D"),
    (re.compile(r"(?<![\w-])(?:pr|mr)\s+create\b", re.I), "a pull request that is not the draft-pr wrapper's"),
    (_GH_API_METHOD, "a writing gh api call"),
    (_GH_API_FIELD, "a writing gh api call"),
    *((pattern, _HTTP_API_LABEL) for pattern in _HTTP_API_WRITES),
    (re.compile(r"(?<![\w-])terraform\s+(?:apply|destroy)\b", re.I), "terraform apply/destroy"),
    (re.compile(r"(?<![\w-])kubectl\b.*\b(?:apply|delete|create|replace|patch|rollout|scale)\b", re.I | re.S), "kubectl"),
    (re.compile(r"(?<![\w-])helm\s+(?:install|upgrade|uninstall|rollback)\b", re.I), "helm"),
    (re.compile(r"(?<![\w-])pulumi\s+(?:up|destroy)\b", re.I), "pulumi"),
    (re.compile(r"--prod\b", re.I), "a production deploy"),
    (re.compile(r"--push\b", re.I), "an image push (`--push`)"),
    (re.compile(r"(?<![\w-])publish-(?:module|script|psresource|az\w+)", re.I), "a PowerShell publish cmdlet"),
)
#: The ``gh`` subcommands of a command whose PROGRAM is ``gh`` (``gh_writes``): the noun is the first positional word,
#: the verb the first positional word after it. The tracker ones are the GitHub adapter's own writes
#: (skills/integrations/github-issues/references/operations.md), deferred (``TRACKER_REASON``); the others are parked.
GH_TRACKER_WRITES = {
    "issue": (("create", "new", "edit", "close", "reopen", "comment"), "a GitHub issue write"),
    "label": (("create", "edit"), "a GitHub label write"),
    "project": (("item-add", "item-edit"), "a GitHub project item write"),
}
_EXT_WRITE = (("install", "exec"), "a gh extension, which runs foreign code")
GH_PARKED_WRITES = {
    "pr": (("create", "new", "comment", "edit", "close", "reopen", "review", "ready", "lock", "unlock"), "a GitHub pull request write"),
    "issue": (("delete", "transfer", "develop", "lock", "unlock", "pin", "unpin"), "a GitHub issue write the tracker does not defer"),
    "label": (("delete", "clone"), "a GitHub label write the tracker does not defer"),
    "project": (("item-archive", "item-create", "item-delete", "field-create", "field-delete", "create", "edit", "delete",
                 "close", "copy", "link", "unlink", "mark-template"), "a GitHub project write the tracker does not defer"),
    "alias": (("set", "import"), "a gh alias that can hide a command"),
    "extension": _EXT_WRITE, "extensions": _EXT_WRITE, "ext": _EXT_WRITE,
}
#: Flags that take their value as the next word, before or after the noun (``-R o/r``); any other flag is one word.
_GH_VALUE_FLAGS = ("-R", "--repo", "--owner")
#: Shell words that start a command without being its program (``_WRAPPERS`` has the others).
_SHELL_KEYWORDS = ("elif", "coproc", "function")
#: The bash prefilter of 05b-autopilot-guard.sh is built from this list (a test keeps them equal): a
#: superset of every word above, matched case-insensitively against the normalized command value only. ``gh``
#: stands for every ``gh`` rule (it replaced a bare ``pr``, which matched more commands).
PREFILTER_WORDS = SHAPE_WORDS + ("branch", "create", "api", "gh", "issue", "label", "project", "terraform", "kubectl", "helm", "pulumi", "prod",
                                 "rebase", "reset", "rm", "find", "rmtree", "config", "remote", "hook", "gitdir",
                                 "alias", "credential", "insteadof", "sshcommand", "include", "remove-item", "delete")
#: An MCP tool whose name carries one of these is refused during a run (a draft PR goes through the wrapper).
MCP_WORDS = ("merge", "push", "release", "publish", "deploy", "create_or_update_file", "update_ref", "create_pull_request",
             "remove_sub_issue", "delete_project_item", "projects_write", "copilot", "update_pull_request",
             "pull_request_review", "pending_review", "pull_request_comment", "review_write")

#: GitHub MCP tools (``mcp__github__<name>`` on Claude Code and Codex, ``github_<name>`` on opencode) named exactly one
#: of ``MCP_TRACKER_TOOLS`` are tracker writes: deferred (``TRACKER_REASON``). The ``MCP_TRACKER_METHOD_TOOLS`` are
#: deferred only when ``tool_input.method`` is one of ``MCP_TRACKER_METHODS``, else parked, and every other write of
#: the GitHub server (``MCP_GITHUB_PARKED``) is parked. A tool of any other server (Jira, Linear) is not matched.
MCP_TRACKER_TOOLS = ("create_issue", "update_issue", "add_issue_comment", "add_sub_issue")
MCP_TRACKER_METHOD_TOOLS = ("issue_write", "label_write", "sub_issue_write")
MCP_TRACKER_METHODS = ("create", "update", "add")
MCP_GITHUB_PARKED = ("reprioritize_sub_issue", "create_label", "update_label", "add_project_item", "update_project_item")
#: The names the bash prefilter adds to ``MCP_WORDS`` (a superset is enough; the guard decides).
MCP_TRACKER_WORDS = MCP_TRACKER_TOOLS + MCP_TRACKER_METHOD_TOOLS + MCP_GITHUB_PARKED
_GITHUB_PREFIXES = ("mcp__github__", "github_")

#: `push` and `merge` match after a dash too (`git-push`, `/usr/libexec/git-core/git-merge`); the others do
#: not need to, and two flags that only share the word are explicit exceptions (`cargo build --release`,
#: `docker run --publish`).
_WORDS = re.compile(r"(?<!\w)(push|merge|send-pack|http-push)(?![\w]|-[a-z])"
                    r"|(?<!\w)(publish|deploy|release|upload|update-ref)(?![\w]|-[a-z])", re.I)
_FLAG_EXCEPTIONS = re.compile(r"--(?:release|publish)\b", re.I)
#: `git stash push` stashes; it is the one use of a word above that never leaves the machine.
_STASH_PUSH = re.compile(r"\bstash\s+push\b", re.I)
_CHAIN = re.compile(r"[;&|`\n<>()]|\$\(")

#: The `devteam autopilot` subcommands an agent may run; anything else after `autopilot` (a hook-only verb,
#: a variable, nothing) is refused always.
AGENT_SUBCOMMANDS = ("start", "resume", "status", "defer", "note", "step", "park", "end", "push", "merge", "draft-pr",
                     "report", "list", "show", "resolve", "wait", "delegate", "children", "surfaces")
HOOK_VERBS = ("arm", "pause", "stop-check", "prime")
#: In-run leaves an agent may call during a run; a single simple call of one passes the word test.
AGENT_LEAVES = ("push", "merge", "draft-pr", "defer", "note", "step", "park", "end", "status", "report", "list", "show", "wait",
                "delegate", "children", "surfaces")
#: The `devteam backlog` leaves a sprint runs during a run (claims and the ready list, steps 4–6 of
#: commands/sprint.md, and the SessionStart re-prime).
BACKLOG_LEAVES = ("claim", "release", "prime", "ready")
_PY_MARKERS = re.compile(r"cli\.main\(|-m\s*devteam\b|\bimport\b[^\n;]*\bautopilot\b", re.I)
_PY_VERBS = re.compile(r"(?<![\w-])(?:arm|pause|stop-check|stop_check|prime|defer_from_hook|redeem|claim_delegate)(?![\w-])"
                       r"|--from-h", re.I)
_PYTHON = re.compile(r"^(?:python|pypy)[0-9.]*$", re.I)
#: The coarse always-on tests (ADR-0089 § 14): a line that names the CLI or the mode and a hook-only verb.
_NAMES_CLI = re.compile(r"devteam|autopilot", re.I)
_HOOK_VERB = re.compile(r"(?<![\w-])(?:arm|pause|stop-check|stop_check|prime)(?![\w-])|--from-h", re.I)
_PY_LINE = re.compile(r"(?<![\w-])(?:python[0-9.]*|pypy[0-9.]*)(?![\w-])|runpy|importlib|__import__", re.I)
#: A verb WORD, bounded by letters only: ``stop_check``, ``stop-check``, ``cmd_autopilot_arm``, ``.arm(`` and
#: ``endswith('_arm')`` match, ``charming``, ``alarm``, ``warm`` and ``stopwatch`` do not. ``from_hook`` is here
#: so ``defer_from_hook`` is caught on a line that does not name autopilot.
_PY_VERB = re.compile(r"(?<![^\W\d_])(?:arm|pause|prime|stop|from_hook)(?![^\W\d_])", re.I)
_SPRINT_CONSENT_MUTATOR = re.compile(
    r"(?:capture_parent_consent|capture_integration_consent|claim_parent_action|consume_parent_claim|"
    r"bind_orchestration|release_parent_reservation|revoke_orchestration|finish_orchestration|"
    r"prepare_fork_intent|set_expected_checkout|capture_native_event|authorize_child_checkout|"
    r"claim_child_start|validate_child_arming_locked|mark_child_started_locked)", re.I)
#: Anything that can write a file, matched as a word (or a call) anywhere in the line.
_WRITE_INDICATORS = re.compile(
    r">|(?<![\w.-])(?:tee|cp|mv|ln|install|rsync|dd|touch|truncate|mkdir|rm|unlink|chmod|chown|shutil|os|"
    r"uniq|sponge|split|patch)(?![\w-])"
    r"|\bsort\b[^\n;|&]*\s-[A-Za-z]*o|\bcurl\b[^\n;|&]*\s-[A-Za-z]*o|\bwget\b[^\n;|&]*\s-[A-Za-z]*[OP]"
    r"|\bbase64\b[^\n;|&]*\s-[A-Za-z]*o|\bunzip\b[^\n;|&]*\s-[A-Za-z]*d|--output|"
    r"\btar\b[^\n;|&]*\s-[A-Za-z]*[xc]|\btar\s+[A-Za-z]*[xc]\b"
    r"|\bsed\b[^\n;|&]*\s-[A-Za-z]*i|--in-place|\bperl\b[^\n;|&]*\s-[A-Za-z]*i|open\(|\.write|write_text|\bos\.",
    re.I)
#: Redirections that never write a file: to the null device (``2>/dev/null``, ``&>>/dev/null``), or between
#: descriptors (``2>&1``, ``>&-``). Removed before the write indicators and redirect targets are read.
#: ``nul`` is the null device on Windows only; on POSIX it is a file name. The device is a whole word.
#: The descriptor prefix starts a match only at the start of a digit run, else one run of digits is rescanned from
#: every digit (quadratic); the empty alternative keeps a ``>`` right after digits that an earlier match took
#: (``1>>&12>&-``). A differential test against the former ``\d*`` form found no difference.
_NULL_DEVICE = r"(?:/dev/null|nul)" if os.name == "nt" else r"/dev/null"
_NO_FILE_REDIRECT = re.compile(
    r"(?:(?<!\d)\d+|&|)>>?\s*" + _NULL_DEVICE + r"(?![^\s;&|()<>])|(?:(?<!\d)\d+|)>&(?:\d+|-)(?![\w-])", re.I)
#: An environment assignment that only empties the global or system git config (``GIT_CONFIG_GLOBAL=/dev/null``).
_EMPTY_CONFIG_ASSIGN = re.compile(r"GIT_CONFIG_(?:GLOBAL|SYSTEM)=" + _NULL_DEVICE + r"(?![^\s;&|()<>])", re.I)
#: An environment assignment that points git's global or system config at a file.
_CONFIG_ASSIGN = re.compile(r"GIT_CONFIG_(?:GLOBAL|SYSTEM)=", re.I)
#: The global and system git config files: what they hold applies to every push, so a run never writes them.
_GLOBAL_CONFIG = re.compile(r"\.gitconfig|\.config/git/|/etc/gitconfig|GIT_CONFIG_(?:GLOBAL|SYSTEM)|XDG_CONFIG_HOME", re.I)
#: The programs whose call during a run cannot be judged when part of the line is a substitution.
_SHAPE_PROGRAMS = re.compile(r"(?<![\w.-])(?:git|gh|glab|npm|pnpm|yarn|npx|docker|podman|cargo|twine|uv|poetry|gem|kubectl|"
                             r"helm|terraform|pulumi|devteam)(?![\w-])", re.I)
#: ``$'…'`` and ``$"…"`` (ANSI-C and locale quoting) build words from escapes, so they count as substitutions.
_SUBSTITUTION = re.compile(r"\$\(|`|\$\{|\$'|\$\"")
_ASSIGN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
#: Programs that run the rest of the line, and their options that take a value.
_WRAPPERS = {
    "env": ("-u", "--unset", "-C", "--chdir"), "sudo": ("-u", "-g", "-h", "-p", "-C", "-D", "-r", "-t", "-U", "-T", "-R"),
    "doas": ("-u", "-C"), "nice": ("-n", "--adjustment"), "timeout": ("-s", "--signal", "-k", "--kill-after"),
    "nohup": (), "command": (), "exec": ("-a",), "builtin": (), "time": ("-f", "-o", "--format", "--output"),
    "stdbuf": ("-i", "-o", "-e"), "ionice": ("-c", "-n", "-p"), "caffeinate": ("-w", "-t"), "unbuffer": (),
    "xargs": ("-I", "-n", "-L", "-P", "-s", "-d", "-E", "-a"), "then": (), "do": (), "else": (), "if": (),
    "while": (), "until": (), "!": (),
}
_WRAPPER_ARGS = {"timeout": 1}
_SHELLS = ("sh", "bash", "zsh", "dash", "ksh", "fish")
_SEGMENTS = re.compile(r"\$\(|<\(|>\(|[;&|\n()`{}]")
_REDIRECT = re.compile(r"(?:>>?|>\|)\s*([^\s;&|()<>`]+)")


def _writes_text(text):
    """``text`` with the redirections that never write a file removed."""
    return _NO_FILE_REDIRECT.sub(" ", text)
#: Programs that write the paths they are given; `sed`/`perl` only with `-i`, `dd` only through `of=`.
_WRITERS = ("rm", "mv", "cp", "ln", "touch", "truncate", "chmod", "chown", "install", "tee", "mkdir", "rmdir", "unlink",
            "rsync", "dd", "sed", "perl", "uniq", "sponge", "split", "patch")
#: Programs that write only through a flag: the pattern is matched against each argument (``tar``'s first argument
#: may also be the old style ``xf``). ``sort file`` and ``curl -s url`` write nothing.
_FLAG_WRITERS = {
    "sort": re.compile(r"^(?:-[A-Za-z]*o|--output)"), "curl": re.compile(r"^(?:-[A-Za-z]*[oO]|--output|--remote-name)"),
    "wget": re.compile(r"^(?:-[A-Za-z]*[OP]|--output-document|--directory-prefix)"),
    "base64": re.compile(r"^(?:-[A-Za-z]*o|--output)"), "unzip": re.compile(r"^-[A-Za-z]*d"),
    "tar": re.compile(r"^(?:-[A-Za-z]*[xcC]|--extract|--get|--create|--directory)"),
}
_GIT_INTERNAL = re.compile(r"(?:^|/)\.git(?:/(?:.*/)?(?:config(?:\.worktree)?|hooks)(?:/|$)|$)", re.I)
_GIT_KEYS = re.compile(r"^(?:remote\.|branch\..*\.(?:remote|pushremote)(?:=|$)|url\.|core\.hookspath(?:=|$)|"
                       r"core\.sshcommand(?:=|$)|alias\.|credential\.|include\.|includeif\.)", re.I)
_GIT_VALUE_OPTIONS = ("-C", "-c", "--git-dir", "--work-tree", "--namespace", "--config-env", "--super-prefix", "--exec-path")
_CONFIG_READS = ("--get", "--get-all", "--get-regexp", "--get-urlmatch", "-l", "--list")
_CONFIG_WRITES = ("--unset", "--unset-all", "--add", "--replace-all", "--rename-section", "--remove-section")
_CONFIG_VALUE_OPTIONS = ("-f", "--file", "--blob", "--type", "--default", "--comment", "--value")
_DESTRUCTIVE = re.compile(r"(?<![\w-])rm\s+(?:[^\n;&|]*\s)?(?:-[a-z]*r[a-z]*|--recursive)\b|(?<![\w-])find\b.*\s(?:-delete\b|-exec(?:dir)?\s+rm\b)|rmtree",
                          re.I | re.S)
_MOVES = re.compile(r"(?<![\w-])(?:cd|pushd|popd)\b|\s-C\b|--git-dir\b|--work-tree\b")
#: ``.NET`` file calls PowerShell can make, which no cmdlet name shows.
_DOTNET_WRITE = re.compile(r"\[(?:system\.)?io\.(?:file|directory)(?:info)?\]\s*::\s*(?:write|append|delete|move|copy|replace|"
                           r"create|open(?!read|text\b))\w*|\)\s*\.\s*(?:delete|moveto|copyto)\s*\(", re.I)
_DOTNET_DELETE = re.compile(r"\[(?:system\.)?io\.directory(?:info)?\]\s*::\s*delete|"
                            r"(?<![\w-])(?:get-item|get-childitem|gi|gci)(?![\w-])[^;\n]{0,400}\)\s*\.\s*delete\s*\(", re.I)
#: ``.Delete(`` or ``% Delete`` anywhere in a line that also names a folder object, so one in a variable counts too.
_DOTNET_METHOD_DELETE = re.compile(r"\.\s*delete\s*\(|(?:%|(?<![\w-])foreach-object)\s+delete\b", re.I)
_DOTNET_FOLDER = re.compile(r"(?<![\w-])(?:get-item|get-childitem|gi|gci|ls|dir|directoryinfo|io\.directory)(?![\w-])", re.I)
_PS_CONFIG_ASSIGN = re.compile(r"\$\{?env:git_config_(?:global|system)\}?\s*=", re.I)
_PS_DRIVE = re.compile(r"^[A-Za-z]\w*:")


def normalized(command):
    """``command`` with every ``'``, ``"`` and ``\\`` removed and line continuations joined."""
    return command.replace("\\\n", " ").translate({ord("'"): None, ord('"'): None, ord("\\"): None})


def _texts(command):
    """The raw text, the normalized one, and the one with line continuations deleted: bash joins ``pu\\<NL>sh`` into
    ``push``, while ``normalized`` keeps a space for the callers that split words."""
    joined = normalized(command.replace("\\\n", ""))
    return tuple(dict.fromkeys((command, normalized(command), joined)))


def _argv_commands(argv):
    """The commands an argv runs: ``[shell, -c…, script, args…]`` is the script and each later argument, else the
    joined argv. A PowerShell argv is the joined one and its script, so both are judged."""
    if len(argv) >= 3 and re.search(r"(?:^|[\\/])(?:powershell|pwsh)(?:\.exe)?\Z", argv[0], re.I):
        for k in range(1, len(argv) - 1):
            if len(argv[k]) > 1 and argv[k][0] in "-/" and "command".startswith(argv[k][1:].lower()):
                return [" ".join(argv), " ".join(argv[k + 1:])]
    if len(argv) >= 3 and os.path.basename(argv[0]) in _SHELLS:
        for k in range(1, len(argv) - 1):
            word = argv[k]
            if word.startswith("-") and not word.startswith("--") and "c" in word[1:]:
                rest = [w for w in argv[k + 1:] if w != "--"]
                return rest or [" ".join(argv)]
            if not word.startswith("-"):
                break
    return [" ".join(argv)]


def _commands_of(payload):
    """Every shell command a call carries: ``command`` (Claude Code, opencode, Codex Bash), ``cmd`` (Codex
    ``exec_command``, a string or an argv) and ``chars`` (Codex ``write_stdin``), under ``tool_input`` and
    ``args``. A call is refused when any of them is."""
    found = []
    for key in ("tool_input", "args"):
        value = payload.get(key)
        if not isinstance(value, dict):
            continue
        for name in ("command", "cmd", "chars"):
            command = value.get(name)
            if isinstance(command, list):
                found.extend(_argv_commands([str(c) for c in command]))
            elif isinstance(command, str) and command.strip():
                found.append(command)
    if _powershell_tool(payload):
        found = [pwsh.as_posix(c) for c in found]
    return [c for c in dict.fromkeys(found) if c.strip()]


def _powershell_tool(payload):
    return _tool_of(payload).rsplit(".", 1)[-1] == "PowerShell"


def _ps_writes(found, command, names, coarse=False):
    """Whether the PowerShell reading of ``command`` (``found``) writes something ``names`` accepts: a redirect
    target, an argument of a write cmdlet, a write cmdlet fed by a pipeline or a variable in a line that names it,
    or a ``.NET`` file call in such a line. ``coarse``: any write at all in a line that names it."""
    def hit(word):
        return names(word.replace("\\", "/"))

    named = any(hit(w) for call in found for w in [call.typed] + call.args)
    writes = False
    for call in found:
        if any(hit(t) for t in call.redirects):
            return True
        writes = writes or bool(call.redirects)
        if not call.writes():
            continue
        writes = True
        values = call.values()
        if any(hit(v) for v in values):
            return True
        if named and (not values or call.unknown_target() or any("$" in v for v in values)):
            return True
    if not (_DOTNET_WRITE.search(command) or (coarse and writes)):
        return False
    return named or hit(command)


def _ps_destructive(command, found, ctx):
    """Why a recursive ``Remove-Item`` (any alias) is refused, else ``None``: the rule of ``_destructive`` with
    ``\\`` as a separator. A plain one inside a run worktree passes."""
    if _DOTNET_DELETE.search(command) or (_DOTNET_METHOD_DELETE.search(command) and _DOTNET_FOLDER.search(command)):
        return "a recursive delete through .NET"
    removals = [c for c in found if c.name == "remove-item"]
    fed = any(r.pipeline == c.pipeline and c.name == "get-childitem" and c.recursive() for r in removals for c in found)
    if not fed and not any(r.recursive() for r in removals):
        return None
    if fed or len(found) != 1 or _DOTNET_WRITE.search(command):
        return "a recursive delete chained with other commands or a change of directory"
    unknown = "a recursive delete whose targets cannot be shown to be inside the worktree"
    targets = found[0].targets()
    if not targets or found[0].redirects:
        return unknown
    for word in targets:
        if "$" in word or word.startswith("@"):
            return unknown
        word = word.replace("\\", "/")
        expanded = None if "{" in word and len(word) > _MAX_BRACE_WORD else _expand_braces(word)
        if expanded is None:
            return "a recursive delete through a brace sequence or a brace list too long to check"
        for target in expanded:
            # A drive or provider path (``C:``, ``HKLM:``) is only a path of this disk on Windows.
            drive = _PS_DRIVE.match(target)
            if drive and not (_is_windows() and len(drive.group()) == 2 and target[2:3] == "/"):
                return "a recursive delete outside the worktree"
            problem = _delete_target_problem(target, "rm", ctx["worktrees"], ctx["cwd"])
            if problem:
                return problem
    return None


def _command_of(payload):
    """The first shell command of a call (what a refusal logs)."""
    found = _commands_of(payload)
    return found[0] if found else ""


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
    if _session_tool(tool):
        return "session"
    if tool and _mcp_hit(tool):
        return "mcp"
    return None


def _session_tool(tool):
    """The ``SESSION_TOOLS`` name ``tool`` is (``mcp__server__name`` or ``namespace.name``), else ``None``."""
    name = tool.rsplit("__", 1)[-1].rsplit(".", 1)[-1]
    if name not in SESSION_TOOLS or (name == "send_message" and "session" not in tool[:-len(name)]):
        return None
    return name


def _mcp_hit(tool):
    """The MCP word in ``tool`` (``mcp__server__name`` on Claude Code and Codex, ``server_name`` on opencode)."""
    name = tool.lower()
    if not (name.startswith("mcp__") or "_" in name):
        return None
    found = next((w for w in MCP_WORDS if w in name), None)
    if found:
        return found
    own = _github_tool(tool)
    return own if own in MCP_TRACKER_TOOLS + MCP_TRACKER_METHOD_TOOLS + MCP_GITHUB_PARKED else None


def _github_tool(tool):
    """The tool name without its GitHub server prefix, else ``None`` (a tool of another server)."""
    name = tool.lower()
    return next((name[len(p):] for p in _GITHUB_PREFIXES if name.startswith(p)), None)


def _mcp_tracker_write(payload):
    """The label of a GitHub MCP tracker write the guard defers, else ``None`` (the tool is parked)."""
    tool = _tool_of(payload)
    own = _github_tool(tool)
    if own is None or any(w in tool.lower() for w in MCP_WORDS):
        return None
    if own in MCP_TRACKER_TOOLS:
        return "a GitHub MCP tracker write ({})".format(own)
    if own in MCP_TRACKER_METHOD_TOOLS and str(_mcp_input(payload).get("method", "")).strip().lower() in MCP_TRACKER_METHODS:
        return "a GitHub MCP tracker write ({})".format(own)
    return None


def _mcp_input(payload):
    for key in ("tool_input", "args"):
        value = payload.get(key)
        if isinstance(value, dict):
            return value
    return {}


def _mcp_brief(payload):
    """What an MCP tracker write names: the tool, its method and the issue number or title (redacted and capped by the log)."""
    given = _mcp_input(payload)
    parts = [_github_tool(_tool_of(payload)) or _tool_of(payload)]
    for key in ("method", "issue_number", "issueNumber", "number", "title"):
        value = given.get(key)
        if isinstance(value, (str, int)) and not isinstance(value, bool) and str(value).strip():
            parts.append("{}={}".format(key, str(value).strip()))
    return " ".join(parts)


def _cwd_of(payload):
    """The call's working directory: Codex ``workdir`` (``tool_input`` or ``args``), else the payload's ``cwd``."""
    for key in ("tool_input", "args"):
        value = payload.get(key)
        if isinstance(value, dict) and isinstance(value.get("workdir"), str) and value["workdir"].strip():
            workdir = value["workdir"]
            base = payload.get("cwd") if isinstance(payload.get("cwd"), str) else None
            return os.path.join(base, workdir) if base and not os.path.isabs(workdir) else workdir
    return payload.get("cwd") if isinstance(payload.get("cwd"), str) else None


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
                paths.extend((a or b).strip() for a, b in PATCH_HEADER.findall(text))
        for edit in value.get("edits") or ():
            if isinstance(edit, dict) and isinstance(edit.get("file_path"), str):
                paths.append(edit["file_path"])
    return paths


def _segments(text):
    """The whitespace-split words of each simple command of ``text`` (split at every shell operator)."""
    return [words for words in (seg.split() for seg in _SEGMENTS.split(text)) if words]


def _program(words):
    """``(words, wrappers)``: the words from the program on, past assignments and wrappers (``env``, ``sudo``,
    ``timeout``, ``xargs``…), and into ``sh -c`` / ``eval``; ``wrappers`` names what was stepped over."""
    i, via, n = 0, [], len(words)
    while i < n:
        word = words[i]
        name = os.path.basename(word)
        if _ASSIGN.match(word):
            i += 1
        elif name in _WRAPPERS:
            via.append(name)
            takes, positional = _WRAPPERS[name], _WRAPPER_ARGS.get(name, 0)
            i += 1
            while i < n:
                arg = words[i]
                if arg == "--":
                    i += 1
                    break
                if arg.startswith("-") and len(arg) > 1:
                    i += 2 if arg in takes else 1
                elif name == "env" and _ASSIGN.match(arg):
                    i += 1
                elif positional:
                    positional -= 1
                    i += 1
                else:
                    break
        elif name == "eval":
            via.append(name)
            i += 1
        elif name in _SHELLS:
            j = i + 1
            while j < n and words[j].startswith("-") and len(words[j]) > 1 and not words[j].startswith("--"):
                if "c" in words[j][1:]:
                    break
                j += 1
            if j < n and words[j].startswith("-") and "c" in words[j][1:] and not words[j].startswith("--"):
                via.append(name)
                i = j + 1
            else:
                return words[i:], via
        else:
            return words[i:], via
    return [], via


def _devteam_args(words):
    """The arguments the ``devteam`` CLI gets when ``words`` (from the program on) run it, else ``None``."""
    if not words:
        return None
    if os.path.basename(words[0]) == "devteam":
        return words[1:]
    if _PYTHON.match(os.path.basename(words[0])):
        j = 1
        while j < len(words) and words[j].startswith("-"):
            if words[j] == "-m" or words[j].startswith("-m") and len(words[j]) > 2:
                module = words[j + 1] if words[j] == "-m" and j + 1 < len(words) else words[j][2:]
                return words[j + 2 if words[j] == "-m" else j + 1:] if module.split(".")[0] == "devteam" else None
            if words[j] in ("-c", "-"):
                return None
            j += 2 if words[j] in ("-W", "-X", "-Q") else 1
        if j < len(words) and os.path.basename(words[j]) == "devteam":
            return words[j + 1:]
    return None


def _autopilot_subs(args):
    """``(index of an "autopilot" word, its subcommand or "")`` for each one in ``args``, skipping the options
    between them (``--client-schemas`` takes a value word)."""
    for k, arg in enumerate(args):
        if arg != "autopilot":
            continue
        j = k + 1
        while j < len(args) and args[j].startswith("-"):
            j += 2 if args[j] == "--client-schemas" else 1
        sub = args[j] if j < len(args) else ""
        yield k, sub
        if sub in AGENT_SUBCOMMANDS:
            return


def _autopilot_calls(command):
    """``[(sub, args)]`` of each ``devteam autopilot <sub> …`` the shell command runs (``args``: the words after the
    subcommand), through the parser the always-on check uses."""
    found = []
    for words in _segments(normalized(command)):
        words, _via = _program(words)
        args = _devteam_args(words)
        if args is None:
            continue
        for k, sub in _autopilot_subs(args):
            if sub and sub in args[k + 1:]:
                found.append((sub, args[k + 1:][args[k + 1:].index(sub) + 1:]))
    return found


def _option(args, name):
    """The value of ``--name V`` or ``--name=V`` in ``args``, else ``None``."""
    for i, arg in enumerate(args):
        if arg == name and i + 1 < len(args):
            return args[i + 1]
        if arg.startswith(name + "="):
            return arg[len(name) + 1:]
    return None


def _hook_only_cli(args):
    """Why ``devteam <args>`` runs a hook-only verb, else ``None``."""
    if any(a.lower().startswith("--from-h") for a in args):
        return "`defer --from-hook`, which only a hook runs"
    for k, sub in _autopilot_subs(args):
        if sub in AGENT_SUBCOMMANDS or (not sub and any(a in ("-h", "--help") for a in args[k + 1:])):
            continue
        if sub in HOOK_VERBS:
            return "a hook-only `devteam autopilot {}`".format(sub)
        return "a `devteam autopilot` call whose subcommand is not literally an agent one"
    return None


def _executes_hook_only(command):
    """What a shell command runs that only a hook may run, else ``None``."""
    text = normalized(command)
    runs_python = False
    for words in _segments(text):
        words, _via = _program(words)
        if not words:
            continue
        name = os.path.basename(words[0])
        if name.lower().startswith("autopilot_guard"):
            return "the autopilot guard script"
        args = _devteam_args(words)
        if args is not None:
            hit = _hook_only_cli(args)
            if hit:
                return hit
        if _PYTHON.match(name):
            runs_python = True
    if runs_python:
        if re.search(r"autopilot_guard", text, re.I):
            return "the autopilot guard script"
        if re.search(r"(?:devteam[./])?sprint_consent", text, re.I) and _SPRINT_CONSENT_MUTATOR.search(text):
            return "a hook/CLI-only devteam.sprint_consent entry point run by python"
        if _PY_MARKERS.search(text) and _PY_VERBS.search(text):
            return "a hook-only devteam.autopilot entry point run by python"
    return None


#: ``autopilot-`` next to a brace expansion (``autopilot-{runs,x}``), which the shell can turn into the records.
_BRACE_NAMES = re.compile(r"autopilot-[^\s/]*\{|\{[^}\s]*autopilot-")
#: ``autopilot-`` that a built or globbed name can finish (``'autopilot-'+'runs'``, ``autopilot-$D``, ``${d}runs``,
#: ``autopilot-r*``): not followed by a character that continues a plain name such as ``autopilot-demo``.
_BUILT_NAMES = re.compile(r"autopilot-(?!\w)|autopilot-r(?:u(?:n)?)?(?!\w)")
_SPRINT_BRACE_NAMES = re.compile(r"sprint-orchestration[^\s/]*\{|\{[^}\s]*sprint-orchestration")
_SPRINT_BUILT_NAMES = re.compile(r"sprint-orchestration(?:s)?(?:[+${}*?\[]|$)")


#: ``autopilot-run``/``autopilot-runs`` as a whole path component (or one a quote, backslash or glob still finishes),
#: not the start or the middle of a longer name such as ``0095-autopilot-runs-are-isolated.md``.
_RECORDS_WORD = re.compile(r"(?<![\w.-])autopilot-runs?(?![\w.-])")
_RECORDS_DIR = re.compile(r"(?<![\w.-])autopilot-runs(?![\w.-])")
_SPRINT_RECORDS_WORD = re.compile(r"(?<![\w.-])sprint-orchestrations(?![\w.-])")
_SPRINT_RECORDS_DIR = re.compile(r"(?<![\w.-])sprint-orchestrations(?![\w.-])")


def _fold_name(text):
    """``text`` as a record name is matched: without format characters (category ``Cf``, which HFS+ ignores in a
    name) and case-folded. Not ``.lower()``: a case-insensitive disk also opens ``autopilot-runſ`` (U+017F)."""
    if not text.isascii():
        text = "".join(c for c in text if unicodedata.category(c) != "Cf")
    return text.casefold()


def _names_records(word):
    """Whether a path or a glob can reach a hook/CLI-owned run-record directory."""
    lowered = _fold_name(word)
    if (_RECORDS_WORD.search(lowered) or _BRACE_NAMES.search(lowered) or _BUILT_NAMES.search(lowered)
            or _SPRINT_RECORDS_WORD.search(lowered) or _SPRINT_BRACE_NAMES.search(lowered)
            or _SPRINT_BUILT_NAMES.search(lowered)):
        return True
    for part in re.split(r"[\s/=]", lowered):
        if part and any(c in part for c in "*?[") and len(re.sub(r"[*?\[\]!]", "", part)) >= 3:
            if fnmatch.fnmatchcase("autopilot-runs", part) or fnmatch.fnmatchcase("sprint-orchestrations", part):
                return True
    return False


def _shell_writes(command, names):
    """Whether a shell write shape of ``command`` (normalized) targets a word ``names`` accepts."""
    text = _writes_text(normalized(command))
    if any(names(target) for target in _REDIRECT.findall(text)):
        return True
    for words in _segments(text):
        words, _via = _program(words)
        if not words:
            continue
        name, args = os.path.basename(words[0]), words[1:]
        if name in ("sed", "perl"):
            if not any(a == "--in-place" or a.startswith("--in-place=") or re.match(r"^-[A-Za-z]*i", a) for a in args):
                continue
        elif name == "dd":
            args = [a[3:] for a in args if a.startswith("of=")]
        elif name in _FLAG_WRITERS:
            old_tar = name == "tar" and args and re.match(r"^[A-Za-z]*[xc][A-Za-z]*$", args[0])
            if not old_tar and not any(_FLAG_WRITERS[name].match(a) for a in args):
                continue
        elif name not in _WRITERS:
            if not any(a.startswith("--output=") for a in args):
                continue
        if any(names(a) for a in args):
            return True
    return False


def _realpath(path):
    """``os.path.realpath``, which raises ``ValueError`` on a NUL or a lone surrogate (Python 3.13 and later): such
    a path names nothing, so it is compared as written (absolute) and the guard goes on judging the command.
    A caller that would ALLOW something because a path lies outside a protected place asks ``_resolves`` first:
    the as-written form of ``link/<lone surrogate>`` ignores that ``link`` may be a symlink out of the worktree."""
    try:
        return os.path.realpath(path)
    except ValueError:
        return os.path.abspath(path)


def _resolves(path):
    """Whether ``os.path.realpath`` can resolve ``path`` (it cannot for a NUL or a lone surrogate)."""
    try:
        os.path.realpath(path)
    except ValueError:
        return False
    return True


def _inside(path, root):
    path, root = _realpath(path), _realpath(root)
    return path != root and (path + os.sep).startswith(root + os.sep)


def _record_name(path):
    """Whether ``path`` as written names a record directory: no project, no disk access."""
    folded = _fold_name(path)
    return bool(_names_records(path) and (_RECORDS_DIR.search(folded) or _SPRINT_RECORDS_DIR.search(folded)))


def _record_path(path, root, cwd=None):
    if _record_name(path):
        return True
    # A relative path is judged against the payload's directory and against the project root: the tool may
    # resolve it against either, and an agent that names a link under the project must not escape by the first.
    bases = list(dict.fromkeys(b for b in (cwd, str(root) if root else None) if b)) or [os.getcwd()]
    fulls = [os.path.join(base, path) for base in bases]
    if not all(_resolves(full) for full in fulls):
        return True  # it cannot be shown to lie outside the records
    for full in fulls:
        real = _fold_name(_realpath(full))
        if _RECORDS_DIR.search(real) or _SPRINT_RECORDS_DIR.search(real):
            return True  # a link into a directory literally named like a record directory, whatever project.json says
    if not root:
        return False
    try:
        records = (str(autopilot.runs_dir(root)),
                   str(project.state_dir(project.main_checkout(root)) / sprint_consent.DIRECTORY))
    except (DevteamError, OSError, ValueError):
        # Only a malformed project.json or an I/O error gets here, never "unbound" (that has no project file at all).
        # The record directories cannot be located, so the literal-name check on the real path above is the answer.
        return False
    return any(_realpath(full) == _realpath(records_dir) or _inside(full, records_dir)
               for full in fulls for records_dir in records)


def _agent_call(command, cwd=None):
    """Whether ``command`` is ONE simple literal call of an agent ``devteam autopilot`` subcommand or of an
    in-run ``devteam backlog`` leaf (then a verb in it is only an argument, such as ``--question arm``)."""
    words = _simple_words(command)
    if not words:
        return False
    if len(words) > 1 and re.match(r"^python3?$", words[0]):
        words = words[1:]
    if len(words) < 3 or not _is_cli(words[0], cwd) or any(w.lower().startswith("--from-h") for w in words):
        return False
    return (words[1] == "autopilot" and words[2] in AGENT_SUBCOMMANDS) or (words[1] == "backlog" and words[2] in BACKLOG_LEAVES)


_ESCAPE = re.compile(r"\\N\{([^}\\]{1,100})\}|\\U([0-9a-fA-F]{8})|\\u([0-9a-fA-F]{4})|\\x([0-9a-fA-F]{2})|\\([0-7]{1,3})")
#: Every quantifier is bounded and the parts cannot overlap, so a long run of ``0`` or ``\N{`` cannot make
#: the match quadratic.
_FORMAT_CODE = re.compile(r"%[#0 +-]{0,8}(?:[1-9][0-9]{0,8}|\*)?(?:\.(?:[0-9]{1,8}|\*))?[A-Za-z]")


def _decode_escape(match):
    """One escape read as its character; a name or code point that does not exist is left as written."""
    name, big, small, hexa, octal = match.groups()
    try:
        if name is not None:
            return unicodedata.lookup(name)
        if octal is not None:
            return chr(int(octal, 8))
        return chr(int(big or small or hexa, 16))
    except (KeyError, ValueError, OverflowError):
        return match.group(0)


def _decoded(command):
    """``command`` with ``\\x5f``-style escapes read as their character and ``%s``-style format codes as a space.

    A character escape or a format code right before a verb would otherwise read as a letter next to it.
    """
    return _FORMAT_CODE.sub(" ", _ESCAPE.sub(_decode_escape, command))


def _verb_texts(command):
    """The raw text, the normalized one, that one with ``\\n``-style escapes read as spaces, and the normalized
    decoded one (``\\x5f``-style escapes read as their character, ``%s``-style format codes as a space)."""
    spaced = normalized(re.sub(r"\\[ntr]", " ", command))
    return tuple(dict.fromkeys((command, normalized(command), spaced, normalized(_decoded(command)))))


def _unquoted_segments(command):
    """``command`` split at ``;``, ``&``, ``|`` and newlines outside quotes; ``None`` when the quotes do not balance."""
    parts, cur, quote, i, n = [], [], "", 0, len(command)
    while i < n:
        ch = command[i]
        if quote:
            cur.append(ch)
            if ch == "\\" and quote == '"' and i + 1 < n:
                i += 1
                cur.append(command[i])
            elif ch == quote:
                quote = ""
        elif ch == "\\" and i + 1 < n:
            cur.append(ch)
            i += 1
            cur.append(command[i])
        elif ch in "'\"":
            quote = ch
            cur.append(ch)
        elif ch in ";&|\n":
            parts.append("".join(cur))
            cur = []
        else:
            cur.append(ch)
        i += 1
    if quote:
        return None
    parts.append("".join(cur))
    return [p for p in parts if p.strip()]


_PY_TARGET = re.compile(r"(?:python[0-9.]*|pypy[0-9.]*)(?![\w-])", re.I)
_PY_STARTS = re.compile(r"(?=python|pypy)", re.I)
_ASSIGN_WORD = re.compile(r"\w+=")
_PREFIX_WORD = re.compile(r"(?:env|exec|command|sudo|nohup)(?=\s)", re.I)
_SPACE_RUN = re.compile(r"\s+")
_NON_SPACE = re.compile(r"\S")
_PIPE = re.compile(r"\|")
_PY_WORD = re.compile(r"^(?:\S*/)?(?:python[0-9.]*|pypy[0-9.]*)$", re.I)


def _pipes_into_python(command):
    """Whether ``command`` has a ``|`` or ``|&``, then assignments and ``env``/``exec``/``command``/``sudo``/``nohup``
    words, then a (path-prefixed) ``python`` or ``pypy`` word: what the regular expression
    ``\\|&?\\s*(?:(?:\\w+=\\S*|env|exec|command|sudo|nohup)\\s+)*(?:\\S*/)?(?:python[0-9.]*|pypy[0-9.]*)(?![\\w-])``
    finds, without its backtracking: that one rescans one long word from every ``|`` in it (quadratic), so the
    words are read once and each position's answer is kept."""
    if "|" not in command:
        return False
    starts = [m.start() for m in _PY_STARTS.finditer(command) if _PY_TARGET.match(command, m.start())]
    if not starts:
        return False
    here = set(starts)
    slashed = [p for p in starts if p > 0 and command[p - 1] == "/"]
    spaces = [m.start() for m in _SPACE_RUN.finditer(command)]
    size = len(command)

    def word_end(at):
        k = bisect.bisect_left(spaces, at)
        return spaces[k] if k < len(spaces) else size

    def python_here(at):
        if at in here:
            return True
        k = bisect.bisect_right(slashed, at)
        return k < len(slashed) and slashed[k] <= word_end(at)

    def next_word(at):
        if _ASSIGN_WORD.match(command, at) or _PREFIX_WORD.match(command, at):
            end = word_end(at)
            found = _NON_SPACE.search(command, end) if end < size else None
            return found.start() if found else None
        return None

    known = {}

    def reaches_python(at):
        path = []
        while True:
            if at in known:
                result = known[at]
                break
            if python_here(at):
                result = True
                known[at] = True
                break
            path.append(at)
            following = next_word(at)
            if following is None:
                result = False
                break
            at = following
        for seen in path:
            known[seen] = result
        return result

    for pipe in _PIPE.finditer(command):
        end = pipe.end()
        for after in (end, end + 1) if command[end:end + 1] == "&" else (end,):
            run = _SPACE_RUN.match(command, after)
            at = run.end() if run else after
            if at < size and reaches_python(at):
                return True
    return False


def _reads_stdin(segment):
    """Whether a python segment reads its program from stdin: no ``-c``, no ``-m`` and no script argument."""
    try:
        words = _shell_words(segment)
    except ValueError:
        return True
    at = next((i for i, w in enumerate(words) if _PY_WORD.match(w)), None)
    if at is None:
        return False
    for word in words[at + 1:]:
        if word == "-":
            return True
        if word.startswith("--") or re.match(r"^\d?[<>&]", word):
            continue
        if word.startswith("-"):
            if re.match(r"^-[A-Za-z]*[cm]", word):
                return False
            continue
        return False
    return True


def _python_units(command):
    """The texts the python-reach test judges: each python segment alone, else the whole line (when the line has a
    heredoc, a substitution or a variable, its quotes do not balance, a pipe feeds python, or a python segment
    reads its program from stdin, a segment alone cannot be trusted)."""
    if re.search(r"<<|[$`]", command) or _pipes_into_python(command):
        return [command]
    segments = _unquoted_segments(command)
    if segments is None:
        return [command]
    python = [seg for seg in segments if _PY_LINE.search(seg)]
    if any(_reads_stdin(seg) for seg in python):
        return [command]
    return python


def _coarse_hook_only(command):
    """The coarse always-on test (best effort): a line naming the CLI or the mode with a hook-only verb."""
    texts = _verb_texts(command)
    if any(_NAMES_CLI.search(t) and _HOOK_VERB.search(t) for t in texts):
        return "a line that names devteam or autopilot with a hook-only verb (arm, pause, stop-check, prime, --from-hook)"
    for unit in _python_units(command):
        for text in _verb_texts(unit):
            if _PY_LINE.search(text) and re.search(r"devteam", text, re.I) and (
                    _PY_VERB.search(text) or (re.search(r"auto", text, re.I) and re.search(r"pilot", text, re.I))):
                return "a python line that reaches the devteam autopilot entry points"
    return None


_UNREAD = "a shell command the PowerShell reading could not check"


def always_on(kind, payload, root=None):
    """What the call does that no agent may ever do, run or no run; else ``None``."""
    if kind == "shell":
        cwd = _cwd_of(payload)
        commands = [c for c in _commands_of(payload) if not _agent_call(c, cwd)]
        # The POSIX checks for every command first, so a fault of the PowerShell reading drops none of them.
        for command in commands:
            hit = _executes_hook_only(command) or _coarse_hook_only(command)
            if hit:
                return hit
            text = normalized(command)
            if (_shell_writes(command, _names_records)
                    or (_names_records(text) and _WRITE_INDICATORS.search(_writes_text(text)))):
                return "a shell write to hook/CLI-owned run records"
        for command in commands:
            try:
                found = pwsh.commands(command)
                view = pwsh.view(found)
                hit = _executes_hook_only(view) or _coarse_hook_only(view)
                if hit:
                    return hit
                if _ps_writes(found, command, _names_records, coarse=True):
                    return "a shell write to hook/CLI-owned run records"
            except Exception:  # noqa: BLE001 - fail closed: a fault here would also skip the checks that follow
                return _UNREAD
        if _powershell_tool(payload):
            # Respelling the backslashes loses a `\x61`-style escape that python would read.
            raw = payload.get("tool_input")
            command = raw.get("command") if isinstance(raw, dict) else None
            if isinstance(command, str) and not _agent_call(pwsh.as_posix(command), cwd):
                return _coarse_hook_only(command)
    elif kind == "edit":
        cwd = _cwd_of(payload)
        paths = _edit_paths(payload)
        # The names first, for every path: a lookup that fails unexpectedly then cannot let a path through whose
        # name already gives it away.
        if any(_record_name(p) for p in paths) or any(_record_path(p, root, cwd) for p in paths):
            return "a file write under hook/CLI-owned run records"
    return None


# ── the environment approval record (ADR-0127) ──────────────────────────────

_APPROVAL_FILE = "environment-approvals.json"
_APPROVAL_HOOK = "06c-environment-approval"
_APPROVAL_PATH = re.compile(r"(?<![\w.-])environment-approvals\.json\Z")
#: A write inside interpreter code: a writing open mode, or a call that replaces or removes a file.
_CODE_WRITE = re.compile(r"""\bopen\([^\n]*,\s*(?:mode\s*=\s*)?['"][rbt]*[wax+][rwaxbt+]*['"]|\.write\w*\(|write_text|"""
                         r"""write_bytes|write_json|\bos\.(?:replace|rename|remove|unlink)|\.unlink\(|\bshutil\.|writeFile""")
_INTERPRETERS = re.compile(r"^(?:python|pypy|node|nodejs|ruby|perl|php|deno|bun)[0-9.]*$", re.I)
#: An entry point of ``devteam.environment_approval`` that reaches the record, called or imported by name.
_APPROVAL_CALL = re.compile(r"(?<!\w)(?:capture_hook|capture|_apply_answer|record_path)\s*\("
                            r"|\bimport\b[^\n;]*(?<!\w)(?:capture|capture_hook|_apply_answer)(?!\w)")


def _names_approvals(word):
    """Whether a path, a redirect target or a glob can reach the approval record itself."""
    folded = _fold_name(word).rstrip("/")
    if _APPROVAL_PATH.search(folded):
        return True
    last = re.split(r"[/=]", folded)[-1]
    if "environment-" not in last and "approval" not in last:
        return False
    if "{" in last:
        return "environment-" in last
    return any(c in last for c in "*?[") and fnmatch.fnmatchcase(_APPROVAL_FILE, last)


def _approval_tokens(command):
    """The words of ``command`` as the shell reads them (a quoted path with spaces stays one word)."""
    try:
        return _shell_words(command, punctuation=True)
    except ValueError:
        return []


def _writes_approvals(command):
    """Whether a shell command writes the approval record. Reading it passes."""
    if _shell_writes(command, _names_approvals):
        return True
    text = normalized(command)
    tokens = _approval_tokens(command)
    if any(t and set(t) <= set("<>|&") and ">" in t and _names_approvals(n) for t, n in zip(tokens, tokens[1:])):
        return True
    if any(_ASSIGN.match(t) and _names_approvals(t) for t in tokens) and _WRITE_INDICATORS.search(_writes_text(text)):
        return True
    for words in _segments(text):
        words, _via = _program(words)
        if not words:
            continue
        name = os.path.basename(words[0])
        if name == "find" and any(a in ("-delete", "-exec", "-execdir") for a in words) \
                and any(_names_approvals(a) for a in words[1:]):
            return True
        if _INTERPRETERS.match(name) and _APPROVAL_FILE in _fold_name(text) and _CODE_WRITE.search(command):
            return True
    return False


def _runs_approval_hook(command):
    """Whether a shell command calls the capture hook, or the python function behind it."""
    text = normalized(command)
    tokens = _approval_tokens(command)
    starts = [t for i, t in enumerate(tokens) if i == 0 or (tokens[i - 1] and set(tokens[i - 1]) <= set(";&|()"))]
    if any(os.path.basename(t).startswith(_APPROVAL_HOOK) for t in starts):
        return True
    runs_python = False
    for words in _segments(text):
        words, _via = _program(words)
        if not words:
            continue
        name = os.path.basename(words[0])
        if _PYTHON.match(name):
            runs_python = True
        if name.startswith(_APPROVAL_HOOK):
            return True
        if (name in _SHELLS or name in ("source", ".")) and "-n" not in words[1:]:
            scripts = [os.path.basename(a) for a in words[1:]]
            if any(s.startswith(_APPROVAL_HOOK) for s in scripts):
                return True
            # The dispatcher runs the hook too: refused when the command itself carries the option's words.
            if "post-tool-use.sh" in scripts and "remember on this machine" in text:
                return True
    return runs_python and "environment_approval" in text and bool(_APPROVAL_CALL.search(text))


def environment_always_on(kind, payload):
    """What the call does to remembered environment approvals that no agent may do; else ``None``."""
    if kind == "shell":
        commands = [c for c in _commands_of(payload) if not _agent_call(c, _cwd_of(payload))]
        hooked = "a call of the hook that stores environment approvals"
        written = "a shell write to the environment approval record"
        for command in commands:
            if _runs_approval_hook(command):
                return hooked
            if _writes_approvals(command):
                return written
        for command in commands:
            try:
                found = pwsh.commands(command)
                if _runs_approval_hook(pwsh.view(found)):
                    return hooked
                if _ps_writes(found, command, _names_approvals):
                    return written
            except Exception:  # noqa: BLE001 - fail closed
                return _UNREAD
    elif kind == "edit":
        cwd = _cwd_of(payload) or os.getcwd()
        for path in _edit_paths(payload):
            full = os.path.join(cwd, path)
            if _names_approvals(path) or (_resolves(full) and _names_approvals(_realpath(full))):
                return "a file write to the environment approval record"
    return None


# ── arming another session (ADR-0089) ───────────────────────────────────────

_LAUNCHERS = ("claude", "codex", "opencode")
_LAUNCHER_PACKAGES = {"claude-code": "claude", "opencode-ai": "opencode"}
_API_TEXT = re.compile(r'"(?:text|prompt|message|content)"\s*:\s*"((?:[^"\\]|\\.)*)"')
_API_COMMAND = re.compile(r'"command"\s*:\s*"(devteam:[a-z-]+)"')
_API_ARGUMENTS = re.compile(r'"arguments"\s*:\s*"((?:[^"\\]|\\.)*)"')
#: The most words joined back into one prompt, and the most piped texts kept for one launcher.
_JOINED_WORDS = 50
#: The ``opencode run`` options whose value is not part of the message.
_OPENCODE_VALUE_FLAGS = frozenset(("-m", "--model", "-s", "--session", "--agent", "--format", "--title", "-f", "--file",
                                   "--attach", "--port", "--variant", "--dir", "--command"))
#: Substitutions nested deeper than this are read as plain text.
_SUB_DEPTH = 3
_PLAIN = re.compile(r"[^ \t\r\n'\"\\$`#;&|()<>]+")
_DOUBLE_PLAIN = re.compile(r'[^"\\$`]+')
_ANSI_BODY = re.compile(r"(?:[^'\\]|\\.)*'", re.S)
_ANSI_ESCAPES = {"n": "\n", "t": "\t", "r": "\r"}


class _Command:
    """One simple command: its words (redirections left out), heredoc bodies, here-strings and substitutions."""

    def __init__(self):
        self.words, self.bodies, self.strings, self.subs = [], [], [], []


#: How far a `((` is searched for its `))`.
_MATH_SPAN = 500


def _math_end(text, i):
    """Where the arithmetic that the ``(`` at ``i`` opens (``((`` or ``$((``) closes on the same line, else 0."""
    start = i if text.startswith("((", i) else i - 1 if i >= 2 and text.startswith("$((", i - 2) else -1
    if start < 0:
        return 0
    end = text.find("))", start + 2, start + _MATH_SPAN)
    return end if end >= 0 and "\n" not in text[start:end] else 0


def _read_shell(text, i=0, closer="", depth=0, found=None):
    """``(pipelines, end)`` of ``text`` from ``i``: each pipeline a list of ``_Command``. One linear pass that
    knows quotes, comments, redirections, heredocs and ``$(…)``; ``closer`` ``)`` ends a substitution. Raises
    ``ValueError`` on an unclosed quote. It reads only what the arming test needs, not the whole shell grammar."""
    pipelines, pipeline, command = [] if found is None else found, [], _Command()
    parts, target, pending, parens, size = None, None, [], 0, len(text)
    math_end = 0

    def word():
        nonlocal parts, target
        if parts is None:
            return
        value = "".join(parts)
        if target is None:
            command.words.append(value)
        elif target == "string":
            command.strings.append(value)
        elif target == "heredoc":
            pending.append((value, command))
        parts, target = None, None

    def cut(end_pipeline):
        nonlocal command, pipeline
        word()
        if command.words or command.bodies or command.strings or command.subs or any(c is command for _d, c in pending):
            pipeline.append(command)
            command = _Command()
        if end_pipeline and pipeline:
            pipelines.append(pipeline)
            pipeline = []

    def substitution(at):
        """The index after the ``$(…)``, ``<(…)`` or backtick substitution at ``at``, else ``None``."""
        if depth >= _SUB_DEPTH:
            return None
        if text[at] == "`":
            end = text.find("`", at + 1)
            if end < 0:
                raise ValueError("unclosed backtick")
            command.subs.append(_read_shell(text[at + 1:end], depth=depth + 1)[0])
            return end + 1
        inner, end = _read_shell(text, at + 2, ")", depth + 1)
        command.subs.append(inner)
        return end

    while i < size:
        ch = text[i]
        following = text[i + 1:i + 2]
        if ch == ")" and closer and not parens:
            cut(True)
            return pipelines, i + 1
        if ch in " \t\r":
            word()
        elif ch == "\n":
            word()
            # A line that ends in ``|`` goes on.
            cut(bool(command.words) or not pipeline)
            at = i + 1
            for delimiter, owner in pending:
                body = []
                while at < size:
                    end = text.find("\n", at)
                    end = size if end < 0 else end
                    line, at = text[at:end], end + 1
                    if line.strip() == delimiter:
                        break
                    body.append(line)
                owner.bodies.append("\n".join(body))
            pending = []
            i = at
            continue
        elif ch == "#" and parts is None:
            end = text.find("\n", i)
            i = size if end < 0 else end
            continue
        elif ch == "\\":
            parts = parts or []
            parts.append(following)
            i += 2
            continue
        elif ch == "'":
            end = text.find("'", i + 1)
            if end < 0:
                raise ValueError("unclosed quote")
            parts = parts or []
            parts.append(text[i + 1:end])
            i = end + 1
            continue
        elif ch == "$" and following == "'":
            found = _ANSI_BODY.match(text, i + 2)
            if not found:
                raise ValueError("unclosed quote")
            parts = parts or []
            parts.append(re.sub(r"\\(.)", lambda m: _ANSI_ESCAPES.get(m.group(1), m.group(1)), found.group()[:-1]))
            i = found.end()
            continue
        elif ch == "$" and following == '"':
            pass
        elif ch == '"':
            parts = parts or []
            i += 1
            while True:
                run = _DOUBLE_PLAIN.match(text, i)
                if run:
                    parts.append(run.group())
                    i = run.end()
                if i >= size:
                    raise ValueError("unclosed quote")
                if text[i] == '"':
                    break
                if text[i] == "\\" and i + 1 < size:
                    parts.append(text[i + 1] if text[i + 1] in '\\"$`' else text[i:i + 2])
                    i += 2
                    continue
                end = substitution(i) if text[i] == "`" or text.startswith("$(", i) else None
                if end is None:
                    parts.append(text[i])
                    end = i + 1
                i = end
        elif ch == "`" or (ch in "$<>" and following == "("):
            end = substitution(i)
            parts = parts or []
            if end is None:
                parts.append(ch)
                end = i + 1
            i = end
            continue
        elif ch == "<" and following == "<" and i < math_end:
            word()  # a shift inside `(( … ))`, not a heredoc
            i += 2
            continue
        elif ch in "<>" or (ch == "&" and following == ">"):
            if parts is not None and "".join(parts).isdigit():
                parts = None
            word()
            if text.startswith("<<<", i):
                target, i = "string", i + 3
            elif text.startswith("<<", i):
                target, i = "heredoc", i + (3 if text.startswith("<<-", i) else 2)
            else:
                target, i = "drop", i + 1
                while text[i:i + 1] in (">", "&", "|"):
                    i += 1
            continue
        elif ch == "|" and following != "|":
            cut(False)
            i += 2 if following == "&" else 1
            continue
        elif ch in ";&|":
            cut(True)
            i += 2 if following == ch else 1
            continue
        elif ch in "()":
            parens = parens + 1 if ch == "(" else max(0, parens - 1)
            if ch == "(" and i >= math_end:
                math_end = _math_end(text, i)
            cut(False)
        else:
            run = _PLAIN.match(text, i)
            parts = parts or []
            parts.append(run.group() if run else ch)
            i = run.end() if run else i + 1
            continue
        i += 1
    cut(True)
    return pipelines, size


def _arms(text):
    return "devteam" in text and autopilot.would_arm(text)


def _opencode_message(args, i):
    """The message ``opencode run`` builds from ``args[i]`` on: the word itself when quoting already made it a
    sentence, else it and the later positionals (options and their values left out)."""
    if len(args[i].split()) != 1:
        return args[i]
    message, j = [args[i]], i + 1
    while j < len(args) and len(message) < _JOINED_WORDS:
        if args[j] in _OPENCODE_VALUE_FLAGS:
            j += 2
            continue
        if not args[j].startswith("-") or args[j] == autopilot.ATTENDED_FLAG:
            message.append(args[j])
        j += 1
    return " ".join(message)


def _program_name(word):
    """The launcher ``word`` names (a path, a Windows suffix or a package name), else its bare name."""
    name = re.split(r"[\\/]", word)[-1].lower()
    name = re.sub(r"\.(?:exe|cmd|bat|ps1)$", "", name).split("@")[0]
    return _LAUNCHER_PACKAGES.get(name, name)


def _launch_words(words):
    """``words`` from the program on, past wrappers, ``{``, ``rtk [proxy]``, ``npx`` and ``pnpm dlx``."""
    words, _via = _program(words)
    while words:
        name = _program_name(words[0])
        if name in ("{", "}", "rtk", "npx", "bunx", "setsid"):
            rest = words[1:]
        elif name == "coproc":
            rest = words[3:] if words[2:3] == ["{"] else words[1:]  # `coproc NAME { …; }`
        elif name in ("pnpm", "yarn", "npm", "bun") and words[1:2] and words[1] in ("dlx", "exec", "x"):
            rest = words[2:]
        else:
            break
        while rest and (rest[0].startswith("-") or rest[0] == "proxy"):
            rest = rest[1:]
        words, _via = _program(rest)
    return words


def _emitted(command):
    """The text ``command`` sends down a pipe or into a substitution, as far as it shows: what ``echo`` and
    ``printf`` print and what ``cat`` or ``tee`` pass on. A search or a file read shows nothing."""
    words = _launch_words(command.words)
    name = _program_name(words[0]) if words else ""
    if name in ("echo", "printf"):
        args = words[1:]
        while args and (args[0].startswith("-") or (name == "printf" and "%" in args[0] and "devteam" not in args[0])):
            args = args[1:]
        yield " ".join(args[:_JOINED_WORDS])
    elif name in ("cat", "tee"):
        yield from command.bodies
        yield from command.strings
    else:
        return
    for sub in command.subs:
        yield from _sent(sub)


def _sent(pipelines):
    for pipeline in pipelines:
        for command in pipeline:
            yield from _emitted(command)


def _launcher_prompt_arms(name, args):
    """Whether an argument of the launcher ``name`` is, or carries, a prompt that would arm."""
    for i, word in enumerate(args):
        if name == "opencode":
            if "devteam" in word and _arms(_opencode_message(args, i)):
                return True
            option, eq, value = word.partition("=")
            if option == "--command":
                rest = ([value] if eq else []) + args[i + 1:i + _JOINED_WORDS]
                if rest and _arms("/" + _opencode_message(rest, 0).lstrip("/")):
                    return True
        elif _arms(word):
            return True
        if word.startswith("-") and "=" in word and _arms(word.split("=", 1)[1]):
            return True
    if name == "opencode" and "api" in args:
        for word in args:
            texts = _API_TEXT.findall(word)
            found = _API_COMMAND.search(word)
            if found:
                arguments = _API_ARGUMENTS.search(word)
                texts.append("/{} {}".format(found.group(1), arguments.group(1) if arguments else ""))
            if any(_arms(t.replace("\\n", "\n").replace("\\/", "/")) for t in texts):
                return True
    return False


def _pipelines_arm(pipelines, variables, depth):
    """Whether a launcher in ``pipelines`` gets a prompt that would arm: as an argument, or as text that feeds
    that launcher (its own pipe, heredoc, here-string, substitution or a variable it uses)."""
    for pipeline in pipelines:
        piped = []
        for command in pipeline:
            if any(_pipelines_arm(sub, variables, depth) for sub in command.subs):
                return True
            words = _launch_words(command.words)
            name = _program_name(words[0]) if words else ""
            # What the substitutions of this command send, read once however many words assign from them.
            sent = None
            for word in command.words:
                if _ASSIGN.match(word):
                    variable, _eq, value = word.partition("=")
                    if sent is None:
                        sent = [t for sub in command.subs for t in _sent(sub)]
                    variables[variable] = ([value], sent)
                elif word not in ("export", "declare", "local", "readonly"):
                    break
            if name == "read" and words[1:]:
                variables[words[-1]] = (list(command.strings),)
            if name in _LAUNCHERS:
                if _launcher_prompt_arms(name, words[1:]):
                    return True
                used = re.findall(r"\$\{?([A-Za-z_]\w*)", "\n".join(command.words + command.bodies + command.strings))
                # Each list once: many variables share what one command's substitutions sent.
                held = {id(part): part for v in set(used) for part in variables.get(v, ())}
                texts = itertools.chain(
                    piped, command.bodies, command.strings, (t for sub in command.subs for t in _sent(sub)),
                    (t for part in held.values() for t in part))
                if any(_arms(t) for t in texts):
                    return True
            elif name in _SHELLS:
                if any(_launch_arms(s, depth + 1) for s in command.bodies + command.strings + piped):
                    return True
            elif words and len(words[0].split()) > 1 and _launch_arms(words[0], depth + 1):
                return True
            piped = (piped + list(_emitted(command)))[-_JOINED_WORDS:]
    return False


def _launch_arms(command, depth=0):
    """Whether ``command`` runs a provider CLI with a prompt that would arm the session it starts."""
    command = command.replace("\r\n", "\n").replace("\\\n", "")
    if depth > 3 or "devteam" not in normalized(command):
        return False
    pipelines = []
    try:
        _read_shell(command, found=pipelines)
    except ValueError:
        pass  # an unclosed quote: the shell still runs the complete lines before it, which `pipelines` holds
    return _pipelines_arm(pipelines, {}, depth)


_PS_ASSIGN = re.compile(r"(?:\[[\w.\[\]]*\]\s*)*\$(?:\w+:)?(\w+)\s*=(?!=)\s*(.*)", re.S)
_PS_VARIABLE = re.compile(r"(?:[$@](?:\w+:)?(\w+)|\$\{(?:\w+:)?(\w+)\})\Z")
#: ``Get-Command claude``, the value of a variable that then runs the launcher.
_PS_COMMAND_OF = re.compile(r"(?:get-command|gcm)\s+(?:-name\s+)?(\S+)(?:\s+\.(?:source|path))?\Z", re.I)
_PS_MEMBER = re.compile(r"\.(?:source|path)\Z", re.I)
_PS_PIPE_BREAK = re.compile(r"\|[ \t]*\n")
_PS_ECHOES = ("echo", "write", "write-output")
#: Commands in ``( … )`` whose words name a file or a pattern, not what the launcher receives.
_PS_FILE_READS = ("get-content", "gc", "cat", "type", "select-string", "sls")
_CMD_SWITCHES = ("/c", "/k", "//c", "//k")
#: Options of the ``wt`` and ``wsl`` wrappers that take a value, and words before the program they run.
_WRAPPER_VALUES = ("-d", "--distribution", "-u", "--user", "--cd", "-p", "--profile", "--title", "--startingdirectory")
_WRAPPER_WORDS = ("--", "-e", "--exec", "nt", "new-tab", "sp", "split-pane")


def _heredoc_bodies(pipelines):
    for pipeline in pipelines:
        for command in pipeline:
            yield from command.bodies
            for sub in command.subs:
                yield from _heredoc_bodies(sub)


def _ps_text(command):
    """``command`` as the PowerShell arming reading takes it: one kind of newline, a line ending in ``|`` or a comma
    joined, a list on one line, and no POSIX heredoc body, which is data there and a syntax error in PowerShell."""
    text = command.replace("\r\n", "\n")
    pipelines = []
    try:
        _read_shell(text, found=pipelines)
    except ValueError:
        pass
    for body in _heredoc_bodies(pipelines):
        if body:
            text = text.replace("\n" + body + "\n", "\n", 1)
    return pwsh.join_lists(_PS_PIPE_BREAK.sub("| ", text.replace("`\n", " ")))


def _ps_variable(word):
    """The name of the variable ``word`` is, in lower case, else ``""``."""
    found = _PS_VARIABLE.match(word)
    return (found.group(1) or found.group(2)).lower() if found else ""


def _ps_assigned(value):
    """``(whole, split)`` of a variable set to ``value``: whether it holds a prompt that would arm when each item
    stays one argument, and the words its items become when ``Start-Process`` joins them without quotes."""
    if "devteam" not in value:
        return False, ()
    parts = [part.strip() for part in pwsh._list_parts(value)]
    items = [value] + parts
    if '"' in value or "'" in value:
        items.extend(arg for c in pwsh.commands("x " + value)[:1] for arg in c.args)
    split = [word for c in pwsh.commands("x " + " ".join(parts)) for word in c.raw][1:]
    return any(_arms(item.strip()) for item in items), tuple(split)


def _cmd_direct(call):
    """The words ``cmd /c`` runs when its program is a launcher given as separate words, which keep the quoting
    the joined reading of them loses; else ``None``."""
    if call is None or call.typed.lower() != "cmd":
        return None
    for k, arg in enumerate(call.args):
        if arg.lower() in _CMD_SWITCHES:
            rest = call.args[k + 1:]
            plain = len(rest) > 1 and not any(word in ("&", "&&", "|", "||") for word in rest)
            return rest if plain and _program_name(rest[0]) in _LAUNCHERS else None
    return None


def _wrapped(args):
    """The command ``wt`` or ``wsl`` runs: past its own options."""
    k = 0
    while k < len(args) and (args[k].startswith("-") or args[k] in _WRAPPER_WORDS):
        k += 2 if args[k].lower() in _WRAPPER_VALUES else 1
    return args[k:]


def _ps_launch_arms(command, depth=0):
    """:func:`_launch_arms` read the PowerShell way (ADR-0132): the call operator, ``Start-Process``, ``iex``,
    a nested shell, ``wt``/``wsl``, ``Get-Command``, a variable or here-string that holds the prompt, and text
    piped into the launcher."""
    plain = normalized(command).replace("`", "").lower()
    # An encoded command names nothing until its shell's script is decoded.
    if depth > 3 or not any(word in plain for word in ("devteam", "powershell", "pwsh")):
        return False
    found = pwsh.commands(_ps_text(command))
    if not any("devteam" in word for c in found for word in c.raw + c.args):
        return False
    values, armed, split, piped = {}, set(), {}, {}
    # A variable is judged once, however often it is used.
    arms = functools.lru_cache(maxsize=None)(_arms)
    fed_to_shell = functools.lru_cache(maxsize=None)(lambda text: _ps_launch_arms(text, depth + 1))
    split_arms = functools.lru_cache(maxsize=None)(
        lambda launcher, variable: _launcher_prompt_arms(launcher, list(split[variable])))
    for k, call in enumerate(found):
        if _cmd_direct(call.via):
            continue
        following = found[k + 1].raw if k + 1 < len(found) else []
        assigned = _PS_ASSIGN.match(" ".join(call.raw)) if call.raw and call.raw[0][:1] in ("$", "[") else None
        if assigned:
            variable, value = assigned.group(1).lower(), assigned.group(2)
            if value in ("", "@"):  # `$a = @(…)`: the list is the next statement
                value = " ".join(following)
            source = _ps_variable(value)
            of = _PS_COMMAND_OF.match(value)
            if source:
                value, holds, words = values.get(source, value), source in armed, split.get(source, ())
            elif of:
                value, holds, words = of.group(1), False, ()
            else:
                holds, words = _ps_assigned(value)
            values[variable], split[variable] = value, words
            split_arms.cache_clear()
            armed.discard(variable)
            if holds:
                armed.add(variable)
        typed = call.typed
        held = values.get(_ps_variable(_PS_MEMBER.sub("", typed)), "")
        if held and len(held) < 300:
            typed = held
        words = _cmd_direct(call) or _launch_words([typed] + call.args)
        name = _program_name(words[0]) if words else ""
        if name in ("wt", "wsl"):
            words = _wrapped(words[1:])
            name = _program_name(words[0]) if words else ""
            if name in _SHELLS and any(_launch_arms(word) for word in words[1:]):
                return True
        fed = piped.setdefault(call.pipeline, [])
        if name in _LAUNCHERS:
            reads = following[:1] and following[0].lower() in _PS_FILE_READS
            # The items of a list carry their commas: `'-p','x'` is one word, `'x',` ends in one.
            grouped = following if call.grouped and not reads else []
            args = words[1:] + [part for word in grouped for part in pwsh._list_parts(word)]
            if (_launcher_prompt_arms(name, args) or any(_ps_variable(a) in armed for a in args)
                    or any(arms(t) for t in fed)):
                return True
        elif name in ("iex", "invoke-expression", "powershell", "pwsh") or name in _SHELLS:
            if any(fed_to_shell(t) for t in fed):
                return True
        if call.name == "start-process":
            given = [part for word in call.args + (following if call.grouped else [])
                     for part in pwsh._list_parts(word.partition(":")[2] if word.startswith("-") else word)]
            used = [v for v in map(_ps_variable, given) if split.get(v)]
            if used:
                launchers = [_program_name(values.get(_ps_variable(w), w)[:300]) for w in given]
                if any(split_arms(launcher, v) for launcher in launchers if launcher in _LAUNCHERS for v in used):
                    return True
        if call.name in ("get-command", "gcm") and k + 1 < len(found) and found[k + 1].pipeline == call.pipeline:
            rest = following[1:] if following[:1] and _PS_MEMBER.match(following[0]) else following
            if rest[:1] == ["@"]:  # `… @(…)`: the list is the statement after
                rest = found[k + 2].raw if k + 2 < len(found) else []
            launchers = [n for n in map(_program_name, call.args) if n in _LAUNCHERS]
            rest = [part for word in rest for part in pwsh._list_parts(word)]
            if rest and launchers and _launcher_prompt_arms(launchers[0], rest):
                return True
        if name in _PS_ECHOES:
            fed.append(" ".join(words[1:_JOINED_WORDS]))
        elif len(call.raw) == 1:  # a string, a here-string or a variable sent down the pipe
            variable = _ps_variable(call.raw[0])
            fed.append(values.get(variable, "") if variable else call.raw[0])
        del fed[:-_JOINED_WORDS]
    return False


#: What :func:`arming_another_session` returns when its PowerShell reading fails.
_ARMING_UNREAD = "unread"


def arming_another_session(kind, payload):
    """What the call sends another session that would arm it, else ``None``."""
    if kind == "shell":
        commands = _commands_of(payload)
        # The POSIX reading of every command first, so a fault of the PowerShell one drops none of them.
        if any(_launch_arms(command) for command in commands):
            return "this command"
        for command in commands:
            try:
                if _ps_launch_arms(command):
                    return "this command"
            except Exception:  # noqa: BLE001 - fail closed, as the other PowerShell readings do
                return _ARMING_UNREAD
    elif kind == "session":
        tool = _tool_of(payload)
        fields = SESSION_TOOLS[_session_tool(tool)]
        for key in ("tool_input", "args"):
            value = payload.get(key)
            if isinstance(value, dict) and any(autopilot.would_arm(value.get(f)) for f in fields):
                return "this {} call".format(tool)
    return None


def _simple_words(command):
    """The words of ``command`` when it is ONE simple command with nothing the shell would expand, else ``None``."""
    if "$" in command or "`" in command or "\n" in command:
        return None
    try:
        words = _shell_words(command, punctuation=True)
    except ValueError:
        return None
    if not words or any(w and set(w) <= set(";&|<>()") for w in words):
        return None
    return words


def _cli_paths():
    """The real paths of the installed CLI: the one beside this script and the one on ``PATH``."""
    paths = {os.path.realpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), os.pardir, "cli", "devteam"))}
    found = shutil.which("devteam")
    if found:
        paths.add(os.path.realpath(found))
    return paths


def _is_cli(word, cwd):
    if word == "devteam":
        return True
    if os.path.basename(word) != "devteam":
        return False
    try:
        return os.path.realpath(os.path.join(cwd or os.getcwd(), word)) in _cli_paths()
    except ValueError:  # a NUL or a lone surrogate (Python 3.13 and later): not a path of the CLI, and the guard goes on judging
        return False


def _in_run_cli(command, cwd=None):
    """Whether ``command`` is a single simple call of an in-run ``devteam autopilot`` or ``backlog`` leaf."""
    words = _simple_words(command)
    if not words:
        return False
    if len(words) > 1 and re.match(r"^python3?$", words[0]):
        words = words[1:]
    if len(words) < 3 or not _is_cli(words[0], cwd):
        return False
    return (words[1] == "autopilot" and words[2] in AGENT_LEAVES) or (words[1] == "backlog" and words[2] in BACKLOG_LEAVES)


def _git_words(words):
    """``(global_options, subcommand, args)`` of a git call, else ``None``."""
    name = os.path.basename(words[0]) if words else ""
    if name.startswith("git-") and len(name) > 4:
        return [], name[4:], words[1:]
    if name != "git":
        return None
    options, j = [], 1
    while j < len(words) and words[j].startswith("-"):
        if words[j] in _GIT_VALUE_OPTIONS and j + 1 < len(words):
            options.append((words[j], words[j + 1]))
            j += 2
        else:
            options.append((words[j], None))
            j += 1
    return options, (words[j] if j < len(words) else ""), words[j + 1:]


def _config_write(args, via):
    """Why a ``git config <args>`` call writes a protected key, else ``None``."""
    if any(a in ("-e", "--edit") for a in args):
        return "git config --edit"
    positional, j = [], 0
    while j < len(args):
        if args[j] in _CONFIG_VALUE_OPTIONS:
            j += 2
            continue
        if not args[j].startswith("-"):
            positional.append(args[j])
        j += 1
    if any(a in _CONFIG_READS or a.startswith("--get") for a in args) or (positional[:1] in (["get"], ["list"])):
        return None
    if not positional and "xargs" in via:
        return "git config fed by xargs"
    writes = any(a in _CONFIG_WRITES for a in args) or len(positional) != 1
    if writes and any(a in ("--global", "--system") for a in args):
        return "a git config write to the global or system config"
    if writes:
        for k, arg in enumerate(args):
            value = args[k + 1] if arg in ("-f", "--file") and k + 1 < len(args) else (
                arg.split("=", 1)[1] if arg.startswith("--file=") else None)
            if value is not None and _git_internal(value, []):
                return "a git config write to a global, system or repository config file"
    if writes and any(_GIT_KEYS.match(p) for p in positional):
        return "a git config write of a remote, URL, hooks path, alias or credential key"
    return None


def _git_hijack(command):
    """Why a git call rewrites where or how a push goes, else ``None`` (normalized text, every segment)."""
    for words in _segments(normalized(command)):
        words, via = _program(words)
        parsed = _git_words(words)
        if parsed is None:
            continue
        options, sub, args = parsed
        for option, value in options:
            if option.startswith("--config-env") or option == "-c":
                key = value if value is not None else option.split("=", 1)[-1]
                if key and _GIT_KEYS.match(key.split("=", 1)[0] if "=" in key else key):
                    return "a git -c override of a remote, URL, hooks path, alias or credential key"
        if sub == "config":
            hit = _config_write(args, via)
            if hit:
                return hit
        elif sub == "remote":
            action = next((a for a in args if not a.startswith("-")), "")
            if action in ("add", "set-url", "rename"):
                return "git remote {}".format(action)
    return None


def _hooks_dirs(cwds):
    found = []
    for cwd in cwds:
        if not cwd or not os.path.isdir(cwd):
            continue
        lines = autopilot._git(cwd, "config", "--get", "core.hooksPath")
        value = lines[0].strip() if lines else ""
        if value:
            top = autopilot._git(cwd, "rev-parse", "--show-toplevel")
            base = top[0].strip() if top else cwd
            found.append(_realpath(os.path.join(base, os.path.expanduser(value))))
    return found


def _global_configs():
    """The global and system git config files of this process's environment, as real paths."""
    home = os.path.expanduser("~")
    xdg = os.environ.get("XDG_CONFIG_HOME") or os.path.join(home, ".config")
    files = [os.path.join(home, ".gitconfig"), "/etc/gitconfig"]
    nulls = {os.devnull, "/dev/null"} | ({"nul"} if os.name == "nt" else set())
    files += [os.environ[k] for k in ("GIT_CONFIG_GLOBAL", "GIT_CONFIG_SYSTEM")
              if os.environ.get(k) and os.environ[k].lower() not in nulls]
    dirs = [os.path.join(xdg, "git"), os.path.join(home, ".config", "git")]
    return [_realpath(f) for f in files], [_realpath(d) for d in dirs]


def _git_internal(path, hooks, cwd=None):
    """Whether writing ``path`` changes a repository's config, hooks or worktree link, or the global git config."""
    if _GIT_INTERNAL.search(path.replace(os.sep, "/")) or _GLOBAL_CONFIG.search(path):
        return True
    full = os.path.join(cwd or os.getcwd(), os.path.expanduser(path))
    if not _resolves(full):
        return True  # it cannot be shown to lie outside the git internals
    full = _realpath(full)
    if _GIT_INTERNAL.search(full.replace(os.sep, "/")):
        return True
    files, dirs = _global_configs()
    if full in files or any(full == d or _inside(full, d) for d in dirs):
        return True
    return any(full == h or _inside(full, h) for h in hooks)


def _branch(cwd):
    lines = autopilot._git(cwd, "symbolic-ref", "--short", "-q", "HEAD") if cwd and os.path.isdir(cwd) else None
    return lines[0].strip() if lines else ""


def _worktrees(run):
    found = [r.get("worktree") for r in autopilot.run_branches(run)] + [run.get("worktree")]
    return [w for w in dict.fromkeys(found) if isinstance(w, str) and w]


_MAX_BRACE_RESULTS = 64
_MAX_BRACE_WORD = 4096
_FIND_FLAGS = frozenset(("-P", "-E", "-X", "-d", "-s", "-x"))
_FIND_ACTIONS = frozenset(("-delete", "-exec", "-execdir", "-ok", "-okdir"))
_FIND_EXEC = frozenset(("-exec", "-execdir", "-ok", "-okdir"))
#: Words that make a ``find`` expression choose between branches, so a filter before them may not hold.
_FIND_BRANCHING = frozenset(("-o", "-or", ",", "!", "-not"))
#: The expression primaries that may open a ``find`` call with no start path (BSD reads these as a getopt error,
#: GNU uses ``.``). Any other word starting with ``-`` there is refused: ``-fstype`` is BSD's ``-f stype``.
_FIND_PRIMARIES = frozenset((
    "-name", "-iname", "-type", "-path", "-ipath", "-regex", "-iregex", "-newer", "-mtime", "-mmin", "-ctime", "-cmin",
    "-atime", "-amin", "-size", "-empty", "-maxdepth", "-mindepth", "-delete", "-print", "-print0", "-exec", "-execdir",
    "-not", "-prune", "-user", "-group", "-perm", "-depth", "-xdev", "-mount", "-links", "-inum", "-samefile", "-true",
    "-false", "-ok", "-okdir", "-wholename", "-iwholename", "-lname", "-ilname", "-regextype", "-readable", "-writable",
    "-executable", "-o", "-or", "-a", "-and", "-printf", "-fprint", "-ls", "-quit"))
_FIND_NEWER = re.compile(r"^-newer[a-zA-Z]{2}$")


def _brace_group(word):
    """The leftmost outermost ``(open, close, commas)`` comma-list brace of ``word``, ``None`` when it has none, and
    ``False`` for a sequence (``{a..b}``). One linear pass; a brace without a comma or a close stays literal."""
    stack, best, dots = [], None, -1
    for i, char in enumerate(word):
        if char == "{":
            stack.append((i, []))
        elif char == "," and stack:
            stack[-1][1].append(i)
        elif char == "." and i and word[i - 1] == ".":
            dots = i - 1
        elif char == "}" and stack:
            start, commas = stack.pop()
            if not commas:
                if dots > start:
                    return False
            elif best is None or start < best[0]:
                best = (start, i, commas)
    return best


def _expand_braces(word):
    """The words the shell makes of ``word``'s comma-list braces (nested allowed), or ``None`` for a sequence or
    more than ``_MAX_BRACE_RESULTS`` results. A work list, never recursion, so a long word stays cheap."""
    pending, done = [word], []
    while pending:
        item = pending.pop()
        group = _brace_group(item)
        if group is False:
            return None
        if group is None:
            done.append(item)
        else:
            start, close, commas = group
            if len(done) + len(pending) + len(commas) + 1 > _MAX_BRACE_RESULTS:
                return None
            bounds = [start] + commas + [close]
            pending.extend(item[:start] + item[bounds[k] + 1:bounds[k + 1]] + item[close + 1:]
                           for k in range(len(bounds) - 1))
    return done


def _has_glob(word):
    """Whether the shell may treat ``word`` as a pattern (``^``, ``#`` and ``~`` are zsh extended-glob operators
    away from the start of a word)."""
    return any(c in "*?[^" for c in word) or "#" in word[1:] or "~" in word[1:]


def _could_match(pattern, name):
    """Whether ``pattern`` could match ``name``: a case-insensitive superset where everything from the first ``[``,
    ``^``, ``#`` or ``~`` counts as any text. Not ``fnmatch``: its brackets differ from a shell's (``[^a]``, ``[[:alpha:]]``)."""
    cut = next((i for i, c in enumerate(pattern) if c in "[^#~"), len(pattern))
    name = name.casefold()
    reach = {0}
    for char in pattern[:cut].casefold():
        if char == "*":
            reach = set(range(min(reach), len(name) + 1))
        elif char == "?":
            reach = {p + 1 for p in reach if p < len(name)}
        else:
            reach = {p + 1 for p in reach if p < len(name) and name[p] == char}
        if not reach:
            return False
    return bool(reach) if cut < len(pattern) else len(name) in reach


def _is_windows():
    return os.name == "nt"


def _reaches_git(resolved, worktree):
    """Whether ``resolved`` has a ``.git`` component under ``worktree``, as written or once links are followed,
    compared without case (a case-insensitive filesystem reads ``.GIT`` as ``.git``)."""
    as_written = resolved.split(os.sep)[len(worktree.split(os.sep)):]
    real, root = _realpath(resolved), _realpath(worktree)
    followed = real[len(root) + 1:].split(os.sep) if (real + os.sep).startswith(root + os.sep) else []
    return any(c.casefold() == ".git" for c in as_written + followed)


def _delete_target_problem(target, name, worktrees, cwd):
    """Why one expanded ``rm`` or ``find`` target is refused, else ``None``."""
    if target.startswith("~"):
        return "a recursive delete outside the worktree"
    if target.startswith("="):
        return "a recursive delete of a word zsh may expand to a path (= expansion)"
    if _is_windows() and re.search(r"~\d", target):
        return "a recursive delete through a Windows short name that may name .git"
    if "{" in target or "}" in target:
        return "a recursive delete with a brace the shell may group differently once quotes are applied"
    pattern = None
    if _has_glob(target):
        head, _, pattern = target.rpartition("/")
        if target.endswith("/") or _has_glob(head):
            return "a recursive delete through a glob that may walk through a link out of the worktree"
        target = head or ("/" if target.startswith("/") else ".")
    resolved = os.path.normpath(os.path.join(cwd, target))
    if not _resolves(resolved):
        return "a recursive delete whose target cannot be resolved to a path (it may pass through a link out of the worktree)"
    ok = False
    for worktree in worktrees:
        # `find <worktree> … -delete` and `rm -r <worktree>/*` remove what is inside; `rm -r <worktree>` removes the worktree.
        may_be_root = name == "find" or pattern is not None
        in_worktree = _inside(resolved, worktree) or (may_be_root and _realpath(resolved) == _realpath(worktree))
        if in_worktree and not _reaches_git(resolved, worktree):
            ok = True
            break
    if not ok:
        return "a recursive delete outside the worktree (or of the worktree itself or its .git)"
    if pattern is not None:
        if pattern[0] in ".[^#~" and (_could_match(pattern, ".") or _could_match(pattern, "..")):
            return "a recursive delete through a glob that can match . or .."
        if os.path.lexists(os.path.join(_realpath(resolved), ".git")) and _could_match(pattern, ".git"):
            return "a recursive delete through a glob that can match .git"
    return None


def _find_start_paths(args):
    """``(start_paths, expression_index)`` of a ``find`` call, or ``None`` when it follows links (``-H``, ``-L``,
    ``-follow``), reads its paths from a file, or opens with a word that is not one of the exact leading options."""
    if any(a in ("-H", "-L", "-follow") or a.startswith("-files0-from") for a in args):
        return None
    paths, i = [], 0
    while i < len(args) and args[i].startswith("-"):
        word = args[i]
        if word in _FIND_FLAGS or re.match(r"^-O\d+$", word):
            i += 1
        elif word == "-D":
            i += 2
        elif word == "-f":
            paths.extend(args[i + 1:i + 2])
            i += 2
        elif word in _FIND_PRIMARIES or _FIND_NEWER.match(word):
            break
        else:
            return None
    while i < len(args) and not args[i].startswith(("-", "(", "!")):
        paths.append(args[i])
        i += 1
    return paths or ["."], i


def _rm_operands(args):
    """The operands of an ``rm`` call: words not starting with ``-``, and every word after ``--``."""
    operands, literal = [], False
    for word in args:
        if literal or not word.startswith("-"):
            operands.append(word)
        elif word == "--":
            literal = True
    return operands


def _find_exec_rm_operands(args):
    """``(operands, why)``: the ``rm`` operands of every ``-exec``, ``-execdir``, ``-ok`` or ``-okdir`` in a ``find``
    call (the ``{}`` placeholder left out), or ``(None, reason)`` when one cannot be judged: the program is not
    ``rm`` itself (a wrapper such as ``env`` or ``sh -c`` hides what it runs), or ``-execdir`` and ``-okdir`` run in
    the match's own directory, where a relative operand names something else."""
    found, i = [], 0
    while i < len(args):
        if args[i] in _FIND_EXEC:
            if i + 1 >= len(args) or os.path.basename(args[i + 1]) != "rm":
                return None, "a find {} of a program other than rm".format(args[i])
            end = next((j for j in range(i + 2, len(args)) if args[j] in (";", "+")), len(args))
            operands = [w for w in _rm_operands(args[i + 2:end]) if w != "{}"]
            if args[i] in ("-execdir", "-okdir") and not all(os.path.isabs(w) for w in operands):
                return None, "a find {} rm with a relative operand".format(args[i])
            found.extend(operands)
            i = end
        i += 1
    return found, None


def _git_entry(directory):
    """``"dir"``, ``"file"`` or ``None``: the ``.git`` entry of ``directory``, found without regard to case. A link
    counts as a file, since ``find`` does not enter it."""
    try:
        names = os.listdir(directory)
    except OSError:
        return None
    for entry in names:
        if entry.casefold() == ".git":
            path = os.path.join(directory, entry)
            return "dir" if os.path.isdir(path) and not os.path.islink(path) else "file"
    return None


def _has_name_filter(expr):
    """Whether ``expr`` filters with a ``-name`` or ``-iname`` that cannot match ``.git`` before its first delete or
    exec action, and has no ``-o``, ``-or``, ``,``, ``!`` or ``-not``. ``-path`` and ``-regex`` never count."""
    if any(w in _FIND_BRANCHING for w in expr):
        return False
    head = expr[:next((i for i, w in enumerate(expr) if w in _FIND_ACTIONS), len(expr))]
    return any(w in ("-name", "-iname") and i + 1 < len(head) and not _could_match(head[i + 1], ".git")
               for i, w in enumerate(head))


def _prune_idiom(expr, start):
    """Whether ``expr`` opens with ``-name|-iname .git -prune -o`` or ``-path|-ipath <start>/.git -prune -o``."""
    if len(expr) < 4 or expr[2] != "-prune" or expr[3] != "-o":
        return False
    if expr[0] in ("-name", "-iname"):
        return expr[1].casefold() == ".git"
    if expr[0] in ("-path", "-ipath"):
        return os.path.normpath(expr[1]).casefold() == os.path.normpath(os.path.join(start, ".git")).casefold()
    return False


def _find_git_problem(expr, starts, cwd):
    """Why a ``find`` that deletes or runs ``rm`` from a start path holding ``.git`` is refused, else ``None``.
    ``.git`` as a file (a linked worktree) is not entered by ``find``, so a name filter that excludes it is enough;
    as a directory it also needs the prune idiom first, and not ``-delete`` or ``-depth``, which make ``-prune`` void."""
    if not any(w in _FIND_ACTIONS for w in expr):
        return None
    for start in starts:
        if _has_glob(start):
            continue
        directory = _realpath(os.path.normpath(os.path.join(cwd, start)))
        kind = _git_entry(directory) if os.path.isdir(directory) else None
        if kind is None:
            continue
        if kind == "file":
            if not _has_name_filter(expr):
                return "a find from a directory holding .git without a -name or -iname filter that excludes it"
        elif "-delete" in expr or "-depth" in expr or not _prune_idiom(expr, start) or not _has_name_filter(expr[4:]):
            return ("a find from a directory holding a .git directory without the -name .git -prune -o idiom, "
                    "a name filter after it and -exec rm (not -delete)")
    return None


def _destructive(command, ctx):
    """Why a destructive command is refused, else ``None`` (a plain ``rm -r`` inside a run worktree passes).

    Each ``rm`` target and ``find`` start path is judged as the shell would expand it (ADR-0089 section 20)."""
    if not _DESTRUCTIVE.search(command):
        return None
    if _CHAIN.search(command) or _MOVES.search(command):
        return "a recursive delete chained with other commands or a change of directory"
    if re.search(r"rmtree", command, re.I):
        return "an rmtree"
    words = _simple_words(command)
    if not words:
        return "a recursive delete whose targets cannot be shown to be inside the worktree"
    worktrees, cwd = ctx["worktrees"], ctx["cwd"]
    name = os.path.basename(words[0])
    find_starts, expr_at = [], 0
    if name == "find":
        found = _find_start_paths(words[1:])
        if found is None:
            return "a recursive find that follows links, reads its paths from a file or opens with an unknown option"
        starts, expr_at = found
        extra, why = _find_exec_rm_operands(words[1:])
        if why:
            return why
        targets = [(w, name) for w in starts] + [(w, "rm") for w in extra]
    elif name == "rm":
        targets = [(w, name) for w in _rm_operands(words[1:]) or ["."]]
    else:
        return "a recursive delete through {}".format(name)
    for word, kind in targets:
        expanded = None if "{" in word and len(word) > _MAX_BRACE_WORD else _expand_braces(word)
        if expanded is None:
            return "a recursive delete through a brace sequence or a brace list too long to check"
        for target in expanded:
            problem = _delete_target_problem(target, kind, worktrees, cwd)
            if problem:
                return problem
            if kind == "find":
                find_starts.append(target)
    return _find_git_problem(words[1:][expr_at:], find_starts, cwd) if name == "find" else None


def gh_writes(command):
    """``[(tracker, what)]`` for each ``gh`` write ``command`` runs: a command whose program is ``gh`` (past
    assignments and wrappers, on the normalized text so quote tricks do not hide it), judged by its noun and verb.
    ``tracker`` is true for the adapter's own writes (deferred), false for the other writes (parked)."""
    found = []
    for segment in _segments(normalized(command)):
        while segment and segment[0].lower() in _SHELL_KEYWORDS:
            segment = segment[1:]
        words, _via = _program(segment)
        if not words or os.path.basename(words[0]).lower() not in ("gh", "gh.exe"):
            continue
        noun, verb = _gh_subcommand(words)
        tracked = GH_TRACKER_WRITES.get(noun)
        if tracked and verb in tracked[0]:
            found.append((True, tracked[1]))
        parked = GH_PARKED_WRITES.get(noun)
        if parked and verb in parked[0]:
            found.append((False, parked[1]))
    return found


def _gh_subcommand(words):
    """``(noun, verb)`` of a ``gh`` call (``words`` from the program on): the first positional word and the first one
    after it, past the repository flags (``-R X``, ``--repo X``, ``--repo=X``) and any other flag on either side."""
    def skip(i):
        while i < len(words) and words[i].startswith("-") and len(words[i]) > 1:
            i += 2 if words[i] in _GH_VALUE_FLAGS else 1
        return i
    i = skip(1)
    if i >= len(words):
        return "", ""
    noun = words[i].lower()
    i = skip(i + 1)
    return noun, (words[i].lower() if i < len(words) else "")


def classify(command, run, cwd=None):
    """``(what, mark)`` when ``command`` is refused during ``run``, else ``None``.

    ``mark`` is ``TRACKER_MARK`` for a tracker write the guard defers, ``None`` for a class C refusal. A command
    that has both gets the class C one: the stricter reason wins. Nothing a shell command does is authorized by
    the run (the wrappers check the authorizations).
    """
    parked = _classify_parked(command, run, cwd)
    if parked:
        return parked
    if not command.strip() or _in_run_cli(command, cwd or run.get("worktree") or os.getcwd()):
        return None
    tracker = next((what for text in (command, pwsh.view(pwsh.commands(command)))
                    for is_tracker, what in gh_writes(text) if is_tracker), None)
    return (tracker, TRACKER_MARK) if tracker else None


def _classify_parked(command, run, cwd):
    """``(what, None)`` when ``command`` is a class C refusal during ``run``, else ``None``. A substitution is class C
    in a tracker write too (``--body "$(cat f)"``): the stricter reason wins."""
    worktree = run.get("worktree") or ""
    cwd = cwd or worktree or os.getcwd()
    base = run.get("base_branch") or ""
    if not command.strip():
        return None
    if _in_run_cli(command, cwd):
        return None
    calls = pwsh.commands(command)
    view = pwsh.view(calls)
    texts = [_STASH_PUSH.sub("stash", _FLAG_EXCEPTIONS.sub(" ", t)) for t in _texts(command) + _texts(view)]
    if _PS_CONFIG_ASSIGN.search(command):
        return ("a write to the global or system git config", None)
    if _SUBSTITUTION.search(command) and _SHAPE_PROGRAMS.search(normalized(command)):
        return ("a substitution (`$(…)`, a backtick, `${…}`, `$'…'` or `$\"…\"`) in a git, gh, package or deploy command", None)
    config_text = _EMPTY_CONFIG_ASSIGN.sub(" ", normalized(command))
    if _GLOBAL_CONFIG.search(config_text) and (_WRITE_INDICATORS.search(_writes_text(config_text))
                                               or _CONFIG_ASSIGN.search(config_text)):
        return ("a write to the global or system git config", None)
    for text in texts:
        found = _WORDS.search(text)
        if found:
            return ("a command naming `{}`".format((found.group(1) or found.group(2)).lower()), None)
    for text in texts:
        for pattern, what in EXTRA_SHAPES:
            if pattern.search(text):
                return (what, None)
    parked_gh = next((what for text in (command, view) for is_tracker, what in gh_writes(text) if not is_tracker), None)
    if parked_gh:
        return (parked_gh, None)
    hit = _git_hijack(command) or _git_hijack(view)
    if hit:
        return (hit, None)
    worktrees = _worktrees(run)
    hooks = []

    def internal(word):
        # The hooks path is looked up only once a write shape is there to judge.
        if not hooks:
            hooks.append(_hooks_dirs(worktrees + [cwd]))
        return _git_internal(word, hooks[0], cwd)

    if _shell_writes(command, internal) or _ps_writes(calls, command, internal):
        return ("a write to a repository's config, hooks or worktree link", None)
    for text in texts:
        names_base = bool(base) and re.search(r"(?<![\w./-]){}(?![\w/-])".format(re.escape(base)), text) is not None
        if re.search(r"(?<![\w-])rebase\b", text, re.I) and names_base:
            return ("a rebase onto the base branch {}".format(base), None)
        if re.search(r"(?<![\w-])reset\s+--hard\b", text, re.I) and (names_base or _branch(cwd) == base):
            return ("git reset --hard on the base branch", None)
    ctx = {"worktrees": worktrees or [worktree], "cwd": cwd}
    hit = _destructive(command, ctx) or _ps_destructive(command, calls, ctx)
    return (hit, None) if hit else None


def classify_edit(paths, run, cwd=None):
    """Why a file write to one of ``paths`` is refused during ``run``, else ``None``."""
    worktrees = _worktrees(run)
    cwd = cwd or (worktrees[0] if worktrees else os.getcwd())
    hooks = _hooks_dirs(worktrees + [cwd])
    for path in paths:
        if _git_internal(path, hooks, cwd):
            return "a write to a repository's config, hooks or worktree link ({})".format(autopilot._line(path, 120))
    return None


def _read_payload():
    """The payload on stdin, ``{}`` when it is empty or not a JSON object (the call is then not judged, as before). Bytes
    that are not UTF-8 are kept as lone surrogates instead of voiding the whole payload; a payload nested too deeply
    to parse raises ``RecursionError``, which ``main`` turns into a refusal for ``pre-tool``."""
    try:
        raw = sys.stdin.buffer.read() if hasattr(sys.stdin, "buffer") else sys.stdin.read()
        data = json.loads((raw.decode("utf-8", "surrogateescape") if isinstance(raw, bytes) else raw) or "{}")
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def _active_run(root, payload):
    """The project's run when it is active and belongs to the payload's session, else ``None``."""
    return autopilot.hook_run(root, payload, cwd=_cwd_of(payload))


def _where(args, payload):
    """The directory a ``devteam autopilot`` call runs against: ``--path``, else the call's working directory."""
    cwd = _cwd_of(payload) or os.getcwd()
    path = _option(args, "--path")
    return os.path.join(cwd, path) if path else cwd


#: A working-directory change in the same shell line: the verb then acts on a directory the guard did not judge.
_CD_BEFORE = re.compile(r"(?<![\w.-])(?:cd|pushd|popd|chdir|sl|set-location|push-location|pop-location)(?![\w.-])|(?<![\w-])env\s+(?:\S+\s+)*?(?:-C|--chdir)(?![\w-])", re.I)


def _unquoted(command):
    """``command`` with each quoted string replaced by ``Q`` and each backslash escape by a space (the line
    continuation too), so that what is left is only what the shell reads as syntax."""
    out, quote, i = [], "", 0
    while i < len(command):
        ch = command[i]
        if quote:
            if ch == "\\" and quote == '"':
                i += 1
            elif ch == quote:
                quote = ""
        elif ch in "'\"":
            quote = ch
            out.append("Q")
        elif ch == "\\":
            i += 1
            out.append(" ")
        else:
            out.append(ch)
        i += 1
    return "".join(out)


_JOINERS = re.compile(r"[;|\n()]|(?<![<>])&(?!>)|&>")
_WRAPPER_OK = re.compile(r"^(?:[A-Za-z_]\w*=\S*|-m|devteam(?:\.\S*)?|--client-schemas|python[\d.]*|\S*/devteam|\S*/python[\d.]*)$")


def _plain_refusal(command):
    """Why ``command`` is not one plain command with literal arguments, else ``None``: a ``$`` or a backtick (the
    CLI gets the shell-expanded words, the guard reads the text), another command joined to it (``;``, ``&&``,
    ``||``, ``|``, a newline, a subshell), the call nested inside a quoted string (``bash -c``, ``eval``), or a
    wrapper ahead of the program (``env -iC dir``, ``sudo -D dir``) that can change what it runs against."""
    if "$" in command or "`" in command:
        return "in a shell line that expands a variable or a command (`$` or a backtick)"
    text = _unquoted(command)
    if _JOINERS.search(text):
        return "in a shell line that joins another command (`;`, `&&`, `||`, `|`, a newline or a subshell)"
    words = text.split()
    at = next((k for k, w in enumerate(words) if w == "autopilot"), None)
    if at is None:
        return "nested inside a quoted string (`bash -c`, `eval`)"
    held = False
    for word in words[:at]:
        if held:
            held = False
        elif not _WRAPPER_OK.match(word):
            return "behind a wrapper (`{}`) that can change the directory or the arguments it runs with".format(word)
        elif word == "--client-schemas":
            held = True
    return None


def _count_option(args, name):
    return sum(1 for a in args if a == name or a.startswith(name + "="))


def _common_dir(path):
    """The realpath of the git common dir of the repository ``path`` sits in, else ``None``."""
    if not path or not os.path.isdir(path):
        return None
    lines = project.git_lines(path, "rev-parse", "--git-common-dir")
    if not lines or not lines[0].strip():
        return None
    return _realpath(os.path.join(path, lines[0].strip()))


_NAMES_START = re.compile(r"autopilot\W+(?:\S+\s+)*?start(?![\w-])", re.I)
_UNPARSED = ("; run the call as one plain command, with literal arguments and an absolute --path "
             "(the guard could not tell which command runs it)")


def _unparsed(command, owned):
    """Whether ``command`` names ``devteam autopilot <verb>`` (a run-owned verb when ``owned``, else ``start``) that
    the call parser did not find: a wrapper whose own options take the program's place (``env -iC dir``)."""
    text = normalized(command)
    if not re.search(r"(?<![\w-])devteam\b", text, re.I):
        return False
    names = _NAMES_OWNED if owned else _NAMES_START
    if not names.search(text):
        return False
    found = {sub for sub, _args in _autopilot_calls(command)}
    return not (found & set(RUN_OWNED if owned else ("start",)))


def _shape_refusal(root, payload, command, sub, args, live):
    """Why a call that acts on a run (a run-owned verb or ``start``) cannot be judged by the guard, else ``None``:
    a repeated ``--run`` or ``--path`` (the CLI acts on the last one, a first-one reader judges another), a ``--run``
    that is not one of this project's live runs, a ``--path`` outside this project, or a working-directory change
    ahead of the verb in the same shell line."""
    for name in ("--run", "--path"):
        if _count_option(args, name) > 1:
            return "that repeats {}".format(name)
    named = _option(args, "--run")
    if named and not any(run["run_id"] == named for _d, run in live):
        return "that names --run {!r}, which is not a live run of this project".format(named)
    text = normalized(command)
    at = re.search(r"(?<![\w-])autopilot\s+(?:\S+\s+)*?" + re.escape(sub) + r"(?![\w-])", text, re.I)
    if _CD_BEFORE.search(text[:at.start()] if at else text):
        return "in a shell line that changes directory first (pass the absolute --path of the run's worktree instead)"
    plain = _plain_refusal(command)
    if plain:
        return "{}; run the call as one plain command, with literal arguments and an absolute --path".format(plain)
    path = _option(args, "--path")
    if path is not None:
        mine = _common_dir(root)
        if mine is None or _common_dir(_where(args, payload)) != mine:
            return "with a --path outside this project"
    return None


def _owner_refusal(root, payload):
    """``(verb, why)`` when a shell call runs a run-owned verb it may not, else ``None``: the run it resolves to
    (``--run``, else the worktree at ``--path`` or the working directory, else the payload's session) is active and
    another session's, or the call is a sub-agent's, or the payload names no session."""
    calls = [(c, sub, args) for c in _commands_of(payload) for sub, args in _autopilot_calls(c) if sub in RUN_OWNED]
    hidden = next((c for c in _commands_of(payload) if _unparsed(c, True)), None)
    if not calls and hidden is None:
        return None
    live = autopilot._live_runs(root)
    # `delegate --revoke` works on a paused run, so who calls `delegate` is judged then too.
    if not any(run["status"] == "active" for _d, run in live) and not any(sub == "delegate" for _c, sub, _a in calls):
        return None
    if hidden is not None:
        verb = next(v for v in RUN_OWNED if _NAMES_OWNED.search(normalized(hidden)) and v in normalized(hidden))
        return verb, "behind a wrapper the guard cannot parse" + _UNPARSED
    ids = autopilot._session_ids(payload)
    for command, sub, args in calls:
        shaped = _shape_refusal(root, payload, command, sub, args, live)
        if shaped:
            return sub, shaped
        named = _option(args, "--run")
        if named:
            run = next((r for _d, r in live if r["run_id"] == named), None)
        else:
            near = autopilot._by_worktree(live, _where(args, payload))
            run = near[0][1] if near else autopilot._resolve_hook(root, payload, cwd=_cwd_of(payload))[1]
        if run is None or (run["status"] != "active" and sub != "delegate"):
            continue
        if not autopilot._session_of(payload):
            return sub, "from a session other than the run's (the payload names none)"
        if run.get("session_id") not in ids:
            return sub, "from a session other than the run's"
        if any(autopilot._first(payload, name) for name in SUBAGENT_FIELDS):
            return sub, "from a sub-agent"
        if sub == "delegate" and run.get("parent_run_id"):
            return sub, "from a forked sprint run, which starts no forks"
    return None


def _claim_delegations(root, payload):
    """Stamp the run of each ``delegate`` call this guard lets through, so the CLI can tell it was the session's own."""
    for command in _commands_of(payload):
        for sub, args in _autopilot_calls(command):
            if sub == "delegate":
                autopilot_delegation.claim_delegate(root, payload, _option(args, "--run"))


def _start_refusal(root, payload, claims):
    """Why a shell call running ``devteam autopilot start`` is refused, else ``None``. When it is not, the working
    directory of each start is appended to ``claims``: ``pre_tool`` stamps them once nothing else refuses the call."""
    calls = [(c, args) for c in _commands_of(payload) for sub, args in _autopilot_calls(c) if sub == "start"]
    if not calls and not any(_unparsed(c, False) for c in _commands_of(payload)):
        return None
    if any(autopilot._first(payload, name) for name in SUBAGENT_FIELDS):
        return "from a sub-agent"
    if not autopilot._session_of(payload):
        return "from a payload that names no session"
    if not calls:
        return "behind a wrapper the guard cannot parse" + _UNPARSED
    for command, args in calls:
        shaped = _shape_refusal(root, payload, command, "start", args, [])
        if shaped:
            return shaped
    claims.extend(_where(args, payload) for _command, args in calls)
    return None


def _claim_sprint_parent_actions(root, payload):
    """Stamp exact, plain parent scheduler calls; malformed calls receive no authority."""
    for command in _commands_of(payload):
        words = _simple_words(command)
        args = _devteam_args(words) if words else None
        if not args or len(args) < 2 or args[0] != "sprint-run":
            continue
        action, tail = args[1], args[2:]
        values, positionals, flags, invalid = {}, [], set(), False
        options = {"--path", "--scope", "--base", "--max-parallel", "--integration-mode", "--kind", "--key",
                   "--admission", "--child-run", "--head", "--evidence"}
        options.add("--sprint")
        i = 0
        while i < len(tail):
            word = tail[i]
            if word == "--passed":
                if word in flags:
                    invalid = True
                flags.add(word); i += 1; continue
            name = next((name for name in options if word == name or word.startswith(name + "=")), None)
            if name:
                if name != "--evidence" and name in values:
                    invalid = True
                if word == name:
                    if i + 1 >= len(tail):
                        invalid = True; break
                    value = tail[i + 1]; i += 2
                else:
                    value = word[len(name) + 1:]; i += 1
                values.setdefault(name, []).append(value)
                continue
            if word.startswith("-"):
                invalid = True
            else:
                positionals.append(word)
            i += 1
        if invalid:
            continue
        one = lambda name, default=None: values.get(name, [default])[-1]
        try:
            where = _where(tail, payload)
            project_root = project.resolve_root(where)
            if action == "prepare" and not positionals:
                fingerprint = sprint_orchestration.parent_fingerprint(
                    action, project_root, one("--scope"), one("--base"), int(one("--max-parallel", "3")),
                    one("--integration-mode", "ask-before-each-merge"))
            elif action == "intent" and len(positionals) == 2:
                fingerprint = sprint_orchestration.parent_fingerprint(
                    action, project_root, run_id=positionals[0], fields=(positionals[1], one("--kind"), one("--key")))
            elif action == "attach" and len(positionals) == 2:
                fingerprint = sprint_orchestration.parent_fingerprint(
                    action, project_root, run_id=positionals[0], fields=(positionals[1], one("--key")))
            elif action == "admit" and len(positionals) == 2:
                fingerprint = sprint_orchestration.parent_fingerprint(
                    action, project_root, run_id=positionals[0], fields=(positionals[1],))
            elif action == "record-run" and len(positionals) == 2:
                fingerprint = sprint_orchestration.parent_fingerprint(
                    action, project_root, run_id=positionals[0],
                    fields=(positionals[1], one("--admission"), one("--child-run")))
            elif action == "review" and len(positionals) == 2:
                fingerprint = sprint_orchestration.parent_fingerprint(
                    action, project_root, run_id=positionals[0], fields=(
                        positionals[1], one("--head"), "passed" if "--passed" in flags else "failed",
                        *values.get("--evidence", ())))
            elif action == "integrate" and len(positionals) == 2:
                record = sprint_orchestration.get(project_root, positionals[0])
                sprint = record.get("sprints", {}).get(positionals[1])
                fingerprint = sprint_orchestration.parent_fingerprint(
                    action, project_root, base=record["base"]["branch"], run_id=positionals[0],
                    sprint=positionals[1], operation_key=one("--key"),
                    reviewed_head=sprint.get("reviewed_head") if isinstance(sprint, dict) else None)
            elif action == "cancel" and len(positionals) == 1:
                fingerprint = sprint_orchestration.parent_fingerprint(
                    action, project_root, run_id=positionals[0], fields=(one("--sprint", "all"),))
            elif action == "finish" and len(positionals) == 1:
                fingerprint = sprint_orchestration.parent_fingerprint(
                    action, project_root, run_id=positionals[0], fields=("finish",))
            else:
                continue
        except (DevteamError, OSError, TypeError, ValueError, KeyError, AttributeError):
            continue
        sprint_consent.claim_parent_action(project_root, payload, action, fingerprint)


def _log_id(root, payload, deferred=None, detail=""):
    """The id of the hook's log entry for this refusal, else ``None``; ``deferred`` (a label) and ``detail`` (what the
    call names) make it a deferred tracker write."""
    try:
        return autopilot.defer_from_hook(root, payload, deferred=deferred, deferred_detail=detail)["id"] if root else None
    except Exception:  # noqa: BLE001 - logging never decides
        return None


def _logged(root, payload):
    entry = _log_id(root, payload)
    return LOG.format(id=entry) if entry else "[DEVTEAM:AUTOPILOT] "


def _tracker_refusal(root, payload, what, detail):
    """The refusal of a deferred tracker write: the hook's own entry is the deferral, the agent continues. Without an
    entry (the log could not be written) the agent logs the deferral itself."""
    entry = _log_id(root, payload, deferred=what, detail=detail)
    if entry:
        return "[DEVTEAM:AUTOPILOT] " + TRACKER_REASON.format(what=what, id=entry)
    return "[DEVTEAM:AUTOPILOT] " + TRACKER_UNLOGGED_REASON.format(what=what)


# ── the fence of an ended forked run (ADR-0135) ─────────────────────────────

#: What a fenced session may still run: ONE command of words no shell expands (no quote, brace, glob, tilde,
#: substitution, redirect, separator or newline, and no leading ``=``), split at spaces only.
_FENCE_WORD = re.compile(r"[A-Za-z0-9_./:@+%,-][A-Za-z0-9_./:@+%,=-]*")
#: The options each git verb may take; any other word starting with ``-`` is refused, abbreviations included.
_FENCE_DIFF_OPTIONS = frozenset(("--stat", "--numstat", "--shortstat", "--name-only", "--name-status", "--no-color",
                                 "-p", "--patch", "--"))
_FENCE_GIT = {
    "status": frozenset(("--porcelain", "--porcelain=v1", "--porcelain=v2", "--short", "-s", "--branch", "-b", "-uno",
                         "-uall", "--untracked-files=no", "--untracked-files=normal", "--untracked-files=all")),
    "log": _FENCE_DIFF_OPTIONS | {"--oneline", "--no-merges", "--merges", "--first-parent", "--reverse", "--decorate",
                                  "--graph"},
    "diff": _FENCE_DIFF_OPTIONS | {"--cached", "--staged"},
    "show": _FENCE_DIFF_OPTIONS | {"--oneline"},
    "rev-parse": frozenset(("--abbrev-ref", "--short", "--verify", "--show-toplevel", "--git-common-dir",
                            "--is-inside-work-tree")),
}
_FENCE_LOG_VALUES = re.compile(r"-n|-n?\d+|-U\d+|--(?:max-count|unified)=\d+|--(?:format|pretty)=[A-Za-z0-9%:_.,-]*")
_FENCE_GIT_VALUES = {"log": _FENCE_LOG_VALUES, "diff": _FENCE_LOG_VALUES, "show": _FENCE_LOG_VALUES,
                     "rev-parse": re.compile(r"--short=\d+")}
_FENCE_LEAVES = ("status", "report", "list", "show", "children", "surfaces")
_FENCE_CLI_OPTION = re.compile(r"--(?:json|wait|run|path|timeout)(?:=.*)?")
#: Shell tools, whose command is judged; every other tool is refused unless it is named here as a read.
_FENCE_SHELL = SHELL_TOOLS | {"exec", "shell_command", "unified_exec"}
_FENCE_READ_TOOLS = frozenset((
    "Read", "Glob", "Grep", "LS", "WebFetch", "WebSearch", "NotebookRead", "BashOutput", "ToolSearch",
    "AskUserQuestion", "request_user_input", "request_user_input_async", "TodoWrite", "TodoRead", "TaskCreate",
    "TaskUpdate", "TaskList", "TaskGet", "TaskOutput", "read", "glob", "grep", "list", "webfetch", "websearch",
    "todowrite", "todoread", "question", "update_plan", "view_image", "web_search", "wait_agent", "close_agent",
    "list_mcp_resources", "list_mcp_resource_templates", "read_mcp_resource", "mcp__ccd_turn__end_without_answer"))
_READ_WORDS = frozenset(("get", "list", "read", "search", "find", "fetch", "describe", "view", "show", "status"))
_WRITE_WORDS = frozenset((
    "add", "apply", "archive", "cancel", "commit", "create", "delete", "deploy", "download", "drop", "edit", "exec",
    "execute", "index", "insert", "kill", "launch", "merge", "modify", "move", "overwrite", "patch", "post", "publish",
    "push", "put", "remove", "rename", "replace", "run", "save", "send", "set", "start", "stop", "update", "upload",
    "write"))
_NAME_PARTS = re.compile(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+|[0-9]+")
#: Tools that give a session a prompt later, by bare name. A forked run gets no turn its parent does not know of.
_SCHEDULERS = frozenset(("ScheduleWakeup", "CronCreate", "RemoteTrigger", "create_scheduled_task",
                         "run_scheduled_task", "update_scheduled_task", "automation_update"))


def _common_git_dir(path):
    lines = autopilot._git(path, "rev-parse", "--git-common-dir")
    return os.path.realpath(os.path.join(path, lines[0].strip())) if lines else None


def _git_reads(root, args, cwd):
    """Whether ``git <args>`` only reads, in this project's own repository: no ``-C`` and no repository nested in the
    worktree, whose configuration could name a program."""
    if args[:1] == ["--no-pager"]:
        args = args[1:]
    if not args or args[0] not in _FENCE_GIT:
        return False
    allowed, values = _FENCE_GIT[args[0]], _FENCE_GIT_VALUES.get(args[0])
    if any(w.startswith("-") and w not in allowed and not (values and values.fullmatch(w)) for w in args[1:]):
        return False
    here = _common_git_dir(cwd or os.getcwd())
    return here is not None and here == _common_git_dir(str(root))


def _cli_reads(words, cwd):
    """Whether ``words`` is a read verb of the installed CLI. Behind ``python3`` the script is a file, so a bare
    ``devteam`` there is whatever the working directory holds."""
    if words[0] in ("python", "python3"):
        words = words[1:]
        if not words or os.path.basename(words[0]) != "devteam" \
                or os.path.realpath(os.path.join(cwd or os.getcwd(), words[0])) not in _cli_paths():
            return False
    elif not _is_cli(words[0], cwd):
        return False
    return (words[1:2] == ["autopilot"] and len(words) > 2 and words[2] in _FENCE_LEAVES
            and all(not w.startswith("-") or _FENCE_CLI_OPTION.fullmatch(w) for w in words[3:]))


def _reads_only(root, command, cwd):
    """Whether ``command`` is one plain call of the closing report's own reads."""
    words = [w for w in command.strip().split(" ") if w]
    if not words or not all(_FENCE_WORD.fullmatch(w) for w in words):
        return False
    if words[0] in ("cat", "ls"):
        return True
    if words[0] == "git":
        return _git_reads(root, words[1:], cwd)
    return _cli_reads(words, cwd)


def _reads_remote(tool):
    """Whether ``tool`` is an MCP tool (``mcp__server__name``, or opencode's ``server_name``) named as a read."""
    if tool.startswith("mcp__"):
        tool = tool.split("__")[-1]
    elif "_" not in tool:
        return False
    parts = [p.lower() for p in _NAME_PARTS.findall(tool)]
    return bool(set(parts[:3]) & _READ_WORDS) and not set(parts) & _WRITE_WORDS


def _fenced_call(root, payload):
    """Whether a fenced session may not make this call."""
    tool = _tool_of(payload)
    bare = tool.rsplit(".", 1)[-1]
    if bare in _FENCE_SHELL:
        commands = _commands_of(payload)
        if bare == "write_stdin":
            return bool(commands)  # without input it is a poll of a command already running
        return not commands or not all(_reads_only(root, c, _cwd_of(payload)) for c in commands)
    return bare not in _FENCE_READ_TOOLS and not _reads_remote(tool)


def _fence_refusal(root, payload):
    """The refusal of a call by a session whose forked run ended, else ``""``."""
    held = autopilot.fence(root, payload)
    if held is None:
        return ""
    try:
        if not _fenced_call(root, payload):
            return ""
    except Exception:  # noqa: BLE001 - fail closed once the session is known to be fenced
        pass
    return FENCE_REASON.format(run=held.get("run_id"), parent=held.get("parent_run_id"),
                               until=autopilot._hhmm(held["until"]))


def _schedule_refusal(root, payload):
    """The refusal of a forked run that schedules its own next prompt, else ``""``."""
    if _tool_of(payload).rsplit("__", 1)[-1].rsplit(".", 1)[-1] not in _SCHEDULERS:
        return ""
    run = _active_run(root, payload)
    return CHILD_SCHEDULE_REASON if run is not None and run.get("parent_run_id") else ""


def pre_tool(root, payload):
    """The refusal for a PreToolUse call, else ``""``. The claim a ``start`` call binds its arming by is stamped last,
    only when this guard lets the call through; a sub-hook that refuses after it leaves the claim to the
    ``CLAIM_TTL`` expiry."""
    claims = []
    reason = _pre_tool(root, payload, claims)
    if not reason:
        if root:
            _claim_sprint_parent_actions(root, payload)
            if payload.get("hook_event_name") in (None, "PreToolUse") and _kind(_tool_of(payload)) == "shell":
                _claim_delegations(root, payload)
        for where in claims:
            admission = sprint_consent.claim_child_start(root, payload, where) if root else {"expected": False}
            if admission.get("expected"):
                if not admission.get("admitted"):
                    return "[DEVTEAM:AUTOPILOT] Refused: {}.".format(
                        admission.get("reason") or "the trusted native child admission could not be verified")
                if not autopilot.arm_orchestration_child(root, payload, admission["admission"], where).get("armed"):
                    return "[DEVTEAM:AUTOPILOT] Refused: the trusted native child arming could not be recorded."
            autopilot.claim_start(root, payload, where)
    return reason


def _pre_tool(root, payload, claims):
    event = payload.get("hook_event_name")
    if event and event != "PreToolUse":
        return ""
    # First, and for every tool: an ended forked run leaves its session with reads and the report only.
    fenced = (_fence_refusal(root, payload) or _schedule_refusal(root, payload)) if root else ""
    if fenced:
        return fenced
    kind = _kind(_tool_of(payload))
    if kind is None:
        return ""
    forbidden = always_on(kind, payload, root or None)
    if forbidden:
        if root and _active_run(root, payload) is not None:
            autopilot.defer_from_hook(root, payload)
        return ALWAYS_REASON.format(what=forbidden)
    forbidden = environment_always_on(kind, payload)
    if forbidden:
        if root and _active_run(root, payload) is not None:
            autopilot.defer_from_hook(root, payload)
        return ENVIRONMENT_REASON.format(what=forbidden)
    forbidden = arming_another_session(kind, payload)
    if forbidden:
        prefix = _logged(root, payload) if root and _active_run(root, payload) is not None else "[DEVTEAM:AUTOPILOT] "
        if forbidden == _ARMING_UNREAD:
            return prefix + ARMING_UNREAD_REASON
        return prefix + ARMING_REASON.format(what=forbidden)
    if kind == "session":
        return ""
    if root and kind == "shell":
        try:
            starting = _start_refusal(root, payload, claims)
        except Exception:  # noqa: BLE001 - a start that cannot be judged is not claimed, so it is refused by `start`
            starting = None
        if starting:
            return START_REASON.format(why=starting)
        try:
            owner = _owner_refusal(root, payload)
        except Exception:  # noqa: BLE001 - fail closed on a call that names a run-owned verb
            owner = next(((v, "that could not be checked") for v in RUN_OWNED
                          if any(_NAMES_OWNED.search(normalized(c)) and v in normalized(c) for c in _commands_of(payload))), None)
        if owner:
            return OWNER_REASON.format(verb=owner[0], why=owner[1])
    if not root:
        return ""
    run = _active_run(root, payload)
    if run is None:
        return ""
    # From here on the session has an active run: an error denies instead of letting the call through.
    try:
        if kind == "question":
            return _logged(root, payload) + QUESTION_REASON
        cwd = _cwd_of(payload)
        tracker, detail = False, ""
        if kind == "mcp":
            deferred = _mcp_tracker_write(payload)
            if deferred:
                what, tracker, detail = deferred, True, _mcp_brief(payload)
            else:
                what = "the MCP tool {} ({})".format(_tool_of(payload), _mcp_hit(_tool_of(payload)))
        elif kind == "edit":
            what = classify_edit(_edit_paths(payload), run, cwd)
            if what is None:
                return ""
        else:
            hits = [(c, h) for c, h in ((command, classify(command, run, cwd)) for command in _commands_of(payload)) if h]
            if not hits:
                return ""
            # The stricter reason wins: the call is deferred only when every command of it is a tracker write.
            parked = next((h for _c, h in hits if h[1] != TRACKER_MARK), None)
            if parked:
                what = parked[0]
            else:
                what, tracker, detail = hits[0][1][0], True, " ; ".join(c for c, _h in hits)
        if tracker:
            return _tracker_refusal(root, payload, what, detail)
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


def sprint_stop(root, payload):
    return sprint_orchestration.parent_stop_check(root, payload).get("reason", "")


def sprint_prime(root, payload):
    return "\n".join(sprint_orchestration.parent_prime(root, payload))


def sprint_consent_hook(root, payload):
    """Capture the parent user's exact orchestration choice; hook output stays silent."""
    sprint_consent.capture_parent_consent(root, payload)
    sprint_consent.capture_integration_consent(root, payload)
    return ""


def sprint_native_hook(root, payload):
    """Capture native fork identity from the provider result chain; hook output stays silent."""
    sprint_consent.capture_native_event(root, payload)
    return ""


def _arm(seconds, stream):
    """Stop this process with exit status 1 after ``seconds``, dumping the stack to ``stream``. A C thread does it, so
    it works while ``re`` holds the GIL (a signal handler or a Python thread would not run then)."""
    try:
        faulthandler.dump_traceback_later(seconds, exit=True, file=stream)
    except (OSError, ValueError, RuntimeError, AttributeError):  # no file descriptor to dump to (a captured stream)
        pass


def _timed_out(root):
    """The ``timed-out`` mode: prints the refusal of a call ``pre-tool`` could not judge in time and, when the
    payload's session has an active run, logs it like any other refusal. The message is out before the log is tried,
    which has its own short budget, so a slow disk or lock never costs the refusal."""
    sys.stdout.write(TIMEOUT_REASON.format(seconds=PRE_TOOL_BUDGET) + "\n")
    sys.stdout.flush()
    _arm(TIMED_OUT_LOG_BUDGET, sys.stderr)
    try:
        payload = _read_payload()
        if root and _active_run(root, payload) is not None:
            autopilot.defer_from_hook(root, payload, lock_timeout=TIMED_OUT_LOCK_WAIT)
    except Exception:  # noqa: BLE001 - logging never decides
        pass
    faulthandler.cancel_dump_traceback_later()
    return 0


def _lenient_output():
    """A refusal that holds a character its stream cannot encode (a lone surrogate) must still be printed: a failure in
    ``print`` would end in the fail-open path and let the call through."""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="backslashreplace")
        except (AttributeError, OSError, ValueError):
            pass


def main(argv, budget=PRE_TOOL_BUDGET):
    if len(argv) != 3 or argv[1] not in (
            "pre-tool", "permission", "stop", "prime", "sprint-stop", "sprint-prime", "active", "timed-out", "sprint-consent", "sprint-native"):
        sys.stderr.write(__doc__)
        return 0
    mode, root = argv[1], argv[2]
    _lenient_output()
    if mode == "timed-out":
        return _timed_out(root)
    if mode == "pre-tool":
        _arm(budget, sys.stdout)
    try:
        payload = _read_payload()
        if mode == "active":
            return 0 if root and _active_run(root, payload) is not None else 1
        if not root and mode != "pre-tool":
            return 0
        out = {
            "pre-tool": pre_tool, "permission": permission, "stop": stop, "prime": prime,
            "sprint-stop": sprint_stop, "sprint-prime": sprint_prime,
            "sprint-consent": sprint_consent_hook, "sprint-native": sprint_native_hook,
        }[mode](root, payload)
        if mode == "pre-tool":
            faulthandler.cancel_dump_traceback_later()
        if out:
            print(out)
    except RecursionError:  # a payload nested too deeply to read is not judged: refuse it, never pass it
        if mode == "pre-tool":
            faulthandler.cancel_dump_traceback_later()
            print(UNREADABLE_REASON)
        return 1 if mode == "active" else 0
    except Exception:  # noqa: BLE001 - a hook fails open until the run is known (pre_tool closes after)
        return 1 if mode == "active" else 0
    finally:
        if mode == "pre-tool":
            faulthandler.cancel_dump_traceback_later()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
