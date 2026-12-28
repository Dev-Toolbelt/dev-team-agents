"""The built-in ``project`` step of a workflow (ADR-0073 § 4).

``ctx`` is the workflow context (``workflow.Context``): ``root`` (``pathlib.Path`` of the project
folder), ``provider``, ``repository`` (``owner/name``), ``visibility`` (``private`` or ``public``),
``record`` (the run record handle) and ``inputs`` (project-relative paths per input key, empty until
intake). ``emit`` receives event dicts and the caller tags them with the step id.

* ``run(ctx, emit, should_stop)`` performs, in order and idempotently: folder, ``git init`` when no
  repository exists, bind, configure (the dev-team-agents instruction blocks the workflow's
  ``setup.routing`` declares, written create-if-absent, ADR-0093), the project health check with its
  repairs, GitHub repository, bootstrap commit, push. It emits ``substep`` events ``{"event": "substep", "id", "title", "status",
  "message"}`` and one ``finding`` event per health-check finding
  ``{"event": "finding", "finding": {...}, "fixed": bool}``. It returns ``None`` on success and
  raises a ``DevteamError`` on failure. It checks ``should_stop()`` between sub-steps and returns
  early when it is true, returning ``"stopped"`` (``None`` when every sub-step ran). It saves
  ``ctx.record`` right after the bind sub-step (ADR-0073 § 3).
* ``preflight_checks(ctx)`` returns ``[{"id", "ok", "message", "fix"}]``: git present, git identity
  configured, GitHub connected, repository name usable. It writes nothing and calls the GitHub API
  with GET requests only.
* ``commit_paths(ctx, paths, message, emit, ...)`` commits and pushes exactly the given files and
  returns ``{"committed", "pushed", "skipped", "error"}``.

The GitHub token is read through the integrations module and reaches exactly one place: the
environment of the ``git push`` child (``GIT_CONFIG_*`` carrying an ``http.<origin>/.extraheader``).
It is never in argv, the remote URL, ``.git/config``, an event or a message; everything git prints
goes through ``_scrub`` before it is put in a message.

Every ``git`` child runs with hooks (``core.hooksPath`` is the null device, not a directory anyone could plant a hook in), the fsmonitor and credential helpers switched off, from a
minimal environment (``_child_env``), so a hook in the project or in the user's config never sees the
token and never runs at all.

Process and network access go through ``SEAMS`` so tests need neither a real remote nor the network.
"""

from __future__ import annotations

import argparse
import base64
import contextvars
import hashlib
import io
import json
import os
import re
import shutil
import stat
import subprocess
import tempfile
import time
import unicodedata
from pathlib import Path
from html.parser import HTMLParser
from types import SimpleNamespace
from xml.etree import ElementTree

from . import bind as bind_module
from . import doctor, instruction_setup, integrations, output, paths as store_paths, project, tools
from .errors import ConflictError, DevteamError, EnvError, UsageError
from .integrations import github as github_module
from .integrations import http

import docs_root  # noqa: E402  (scripts/lib, on sys.path as in check.py)

GIT_TIMEOUT = 120
PUSH_TIMEOUT = 600
#: One gitleaks run covers every file of a commit or an export, so it gets longer than one git call.
SCAN_TIMEOUT = 600
#: An export's scan gets less: the app gives up on an export after five minutes, and the CLI must fail
#: and clean up before that.
EXPORT_SCAN_TIMEOUT = 120
_SCAN_DEADLINE = contextvars.ContextVar("devteam_scan_deadline", default=SCAN_TIMEOUT)
#: A private copy folder older than this was left by a killed run: no export or commit lasts this long.
STALE_AFTER = 24 * 60 * 60
_SNAPSHOT_NAME = re.compile(r"snapshot-[a-z0-9_]{8}")
BOOTSTRAP_MESSAGE = "chore: bootstrap project with dev-team-agents"
GITHUB_FIX = (
    "Connect GitHub in the app's Integrations screen, or run `devteam integration connect github`."
)
IDENTITY_FIX = (
    'git config --global user.name "Your Name"\n'
    'git config --global user.email "you@example.com"'
)
_REPOSITORY = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")


# ── seams ───────────────────────────────────────────────────────────────────


_ENV_ALLOW = frozenset((
    "PATH", "HOME", "USERPROFILE", "HOMEDRIVE", "HOMEPATH", "LANG", "LANGUAGE", "TMPDIR", "TEMP", "TMP",
    "SYSTEMROOT", "WINDIR", "COMSPEC", "PATHEXT", "APPDATA", "LOCALAPPDATA", "PROGRAMDATA",
    "HTTP_PROXY", "HTTPS_PROXY", "NO_PROXY", "ALL_PROXY", "SSL_CERT_FILE", "SSL_CERT_DIR",
    "CURL_CA_BUNDLE", "GIT_SSL_CAINFO", "GIT_SSL_CAPATH", "XDG_CONFIG_HOME", "GIT_CONFIG_GLOBAL",
    "GIT_CONFIG_SYSTEM", "GIT_CONFIG_NOSYSTEM", "GIT_EXEC_PATH", "GIT_AUTHOR_NAME", "GIT_AUTHOR_EMAIL",
    "GIT_COMMITTER_NAME", "GIT_COMMITTER_EMAIL",
))

def _child_env(extra=None):
    """The environment of a child: an allow-list of the process's, never a copy, plus ``extra``."""
    env = {}
    for key, value in os.environ.items():
        upper = key.upper()
        if upper in _ENV_ALLOW or upper.startswith("LC_"):
            env[key] = value
    env["LC_ALL"] = "C"
    env["GIT_TERMINAL_PROMPT"] = "0"
    env.update(extra or {})
    return env


def _run_process(argv, cwd, env=None, timeout=GIT_TIMEOUT):
    """Run ``argv`` (never through a shell); returns ``(returncode, stdout, stderr)``."""
    try:
        done = subprocess.run(
            argv, cwd=str(cwd), env=_child_env(env), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, timeout=timeout, check=False, shell=False,
        )
    except subprocess.TimeoutExpired:
        return SimpleNamespace(returncode=124, stdout="", stderr="timed out")
    except OSError as exc:
        return SimpleNamespace(returncode=127, stdout="", stderr=exc.strerror or "cannot run")
    return SimpleNamespace(
        returncode=done.returncode,
        stdout=done.stdout.decode("utf-8", "replace"),
        stderr=done.stderr.decode("utf-8", "replace"),
    )


def _find_gitleaks():
    return tools.find_existing({"name": "gitleaks", "binary": "gitleaks"})


def _scan_workdir(root):
    """A neutral directory under the project's machine-local state, with a fixed config.

    The scan runs from here and reads its ignore file and config from here, never from the
    scanned tree or from the project: an ignore file, a config or an inline allow comment planted
    next to the files cannot switch the scan off.
    """
    directory = Path(project.state_dir(root)) / ".secret-scan"
    directory.mkdir(parents=True, exist_ok=True)
    config = directory / "gitleaks.toml"
    wanted = "[extend]\nuseDefault = true\n"
    if not config.is_file() or config.read_text(encoding="utf-8") != wanted:
        config.write_text(wanted, encoding="utf-8")
    (directory / "ignore").mkdir(exist_ok=True)
    return directory


def _scan_argv(binary, target, workdir):
    """Pinned gitleaks 8.30.1 flags: ``--config`` is explicit (so ``<target>/.gitleaks.toml`` is never
    read), ``--gitleaks-ignore-path`` points at an empty folder (so no ``.gitleaksignore`` is read),
    and ``--ignore-gitleaks-allow`` disables inline ``gitleaks:allow`` comments.
    """
    return [binary, "dir", str(Path(target).resolve()), "--config", str(workdir / "gitleaks.toml"),
            "--gitleaks-ignore-path", str(workdir / "ignore"), "--ignore-gitleaks-allow",
            "--redact", "--no-banner", "--no-color", "--log-level", "error", "--exit-code", "3"]


class ScanIncomplete(EnvError):
    """The secret scan gave no verdict: nothing may leave, and nothing was found either."""

    def __init__(self):
        super().__init__("the secret scan could not complete, so nothing was written",
                         hint="Run it again; `devteam tools install` repairs the scanner.")


def _run_scan(argv, cwd, timeout):
    """``(returncode, stdout)`` of the scanner, ``(None, "")`` when it could not run or outlasted ``timeout``.

    Bounded for the whole process tree (``headless.run_bounded``): a launcher shim's child must not
    stay behind, holding the pipe, after the deadline.
    """
    from . import headless

    try:
        code, out = headless.run_bounded(argv, str(cwd), _child_env(None), timeout)
    except (OSError, RuntimeError, subprocess.SubprocessError):
        return None, ""
    return code, out.decode("utf-8", "replace") if code is not None else ""


def _scan_copies(binary, copies, workdir):
    """The members of ``copies`` that gitleaks flags, from one run over the folder that holds them.

    Every copy is ``<folder>/<number>/<name>``, so no two collide and each keeps the file name that
    rules and allowlists read. A finding is mapped back by those last three parts, whatever the
    separators. A scan that does not answer (it did not run or ran too long, another exit code, a
    report that is not a list, a finding in no known copy, findings that disagree with the exit code)
    raises ``ScanIncomplete``: a scan that cannot say is not a pass, and not a finding either.
    """
    if not copies:
        return set()
    folders = {copy.parent.parent for copy in copies}
    if len(folders) != 1:
        raise ScanIncomplete()
    folder = folders.pop()
    code, report = _run_scan(
        _scan_argv(binary, folder, workdir) + ["--report-format", "json", "--report-path", "-"],
        workdir, _SCAN_DEADLINE.get(),
    )
    if code not in (0, 3):
        raise ScanIncomplete()
    try:
        findings = json.loads(report)
    except (ValueError, RecursionError):
        raise ScanIncomplete() from None
    if not isinstance(findings, list) or bool(findings) != (code == 3):
        raise ScanIncomplete()
    known = {(copy.parent.name, copy.name): copy for copy in copies}
    flagged = set()
    for finding in findings:
        path = finding.get("File") if isinstance(finding, dict) else None
        parts = path.replace("\\", "/").split("/") if isinstance(path, str) else []
        if len(parts) < 3 or parts[-3] != folder.name or (parts[-2], parts[-1]) not in known:
            raise ScanIncomplete()
        flagged.add(known[(parts[-2], parts[-1])])
    return flagged


def _nameable(name):
    """False for a name that is not valid Unicode: the scanner's report could not be matched to it."""
    try:
        name.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


def _flagged_bytes(binary, folder, items, workdir):
    """``(copies, flagged, unnamed)``: write each ``(name, bytes)`` under ``folder``, scan them in one run.

    ``flagged`` holds the indices of the items the scan found something in; ``unnamed`` those held back
    before it because their name cannot be matched (their copy is None). gitleaks passes over a file
    that is no longer there without a word, so a copy that is gone or changed after the run raises
    ``ScanIncomplete``.
    """
    copies = []
    unnamed = set()
    for index, (name, data) in enumerate(items):
        base = os.path.basename(name)
        if not _nameable(base):
            unnamed.add(index)
            copies.append(None)
            continue
        copy = folder / str(index) / base
        copy.parent.mkdir()
        copy.write_bytes(data)
        copies.append(copy)
    written = [copy for copy in copies if copy is not None]
    found = SEAMS.scan(binary, written, workdir) if written else set()
    flagged = set()
    for index, (copy, (_, data)) in enumerate(zip(copies, items)):
        if copy is None:
            continue
        try:
            intact = copy.read_bytes() == data
        except OSError:
            intact = False
        if not intact:
            raise ScanIncomplete()
        if copy in found:
            flagged.add(index)
    return copies, flagged, unnamed


def is_plain(info):
    """True when an ``lstat`` result is neither a symbolic link nor a Windows reparse point."""
    return not stat.S_ISLNK(info.st_mode) and not getattr(info, "st_file_attributes", 0) & store_paths._REPARSE_POINT


def _remove_plain_tree(path):
    """Remove a folder of regular files and folders; a link or junction inside it is left, never followed."""
    with os.scandir(path) as entries:
        children = [entry.path for entry in entries]
    for child in children:
        info = os.lstat(child)
        if not is_plain(info):
            continue
        if stat.S_ISDIR(info.st_mode):
            _remove_plain_tree(child)
        else:
            os.unlink(child)
    os.rmdir(path)


def _sweep_snapshots(workdir):
    """Remove the copy folders a killed run left behind (a hard kill on Windows cannot be caught).

    Only folders named as ``mkdtemp`` names them here, older than ``STALE_AFTER``, and no link: a
    live run's folder is far younger. A leftover that cannot be removed is tried again next time.
    """
    limit = time.time() - STALE_AFTER
    try:
        if not is_plain(os.lstat(str(workdir))):
            return
        names = os.listdir(str(workdir))
    except OSError:
        return
    for name in names:
        if not _SNAPSHOT_NAME.fullmatch(name):
            continue
        path = os.path.join(str(workdir), name)
        try:
            info = os.lstat(path)
            if stat.S_ISDIR(info.st_mode) and is_plain(info) and info.st_mtime < limit:
                _remove_plain_tree(path)
        except OSError:
            continue


def _github_access():
    """``(adapter, account, token)`` of the connected GitHub integration."""
    return integrations.ready("github")


def _bind_project(root, provider, emitter, mode="auto"):
    """The bind ``devteam start`` performs, with the workflow's bind mode."""
    from . import cli

    namespace = argparse.Namespace(
        path=str(root), provider=[provider] if provider else None, mode=mode, pin=None, no_tools=False
    )
    return cli.cmd_bind(namespace, emitter)[0]


SEAMS = SimpleNamespace(
    runner=_run_process, which=shutil.which, github=_github_access, bind=_bind_project,
    gitleaks=_find_gitleaks, scan=_scan_copies,
)


# ── helpers ─────────────────────────────────────────────────────────────────


def _git(root, *args, env=None, timeout=GIT_TIMEOUT):
    hardening = [
        "-c", "core.hooksPath={}".format(os.devnull),
        "-c", "core.fsmonitor=false",
        "-c", "credential.helper=",
    ]
    return SEAMS.runner(["git"] + hardening + list(args), root, env=env, timeout=timeout)


def _has_staged(root, *pathspec):
    """True when the index differs from HEAD; ``git diff --quiet`` answers 0 (same) or 1 (differs)."""
    res = _git(root, "diff", "--cached", "--quiet", *(["--"] + list(pathspec) if pathspec else []))
    if res.returncode not in (0, 1):
        raise EnvError("git diff failed: {}".format(_scrub(res.stderr)))
    return res.returncode == 1


def _scrub(text, *secrets):
    """One line of git's or the API's output with credentials removed, for a message."""
    out = text or ""
    for secret in secrets:
        if secret:
            out = out.replace(secret, "***")
    out = re.sub(r"(?i)(authorization:\s*\w+\s+)\S+", r"\1***", out)
    out = re.sub(r"://[^/@\s]+@", "://***@", out)
    return " ".join(out.split())[:300]


def _fetch_message(exc):
    if exc.state == "invalid_token":
        return "GitHub refused the stored token: {}".format(exc.summary)
    if exc.state == "rate_limited":
        return "GitHub's rate limit was reached: {}".format(exc.summary)
    return "The GitHub API could not be reached: {}".format(exc.summary)


def _nearest_existing(path):
    path = Path(path)
    while not path.exists() and path.parent != path:
        path = path.parent
    return path if path.is_dir() else Path.home()


def _repository_parts(repository):
    if not isinstance(repository, str) or not _REPOSITORY.match(repository):
        raise UsageError("the repository must look like owner/name")
    owner, _, name = repository.partition("/")
    if set(owner) == {"."} or set(name) == {"."}:
        raise UsageError("the repository must look like owner/name")
    return owner, name


def _remote_url(account, owner, name):
    return "{}/{}/{}.git".format(github_module.web_origin(account["api_url"]), owner, name)


def _auth_env(account, token):
    """The environment that authenticates one ``git`` child; the only place the token goes."""
    basic = base64.b64encode("x-access-token:{}".format(token).encode("utf-8")).decode("ascii")
    return {
        "GIT_TERMINAL_PROMPT": "0",
        "GIT_CONFIG_COUNT": "1",
        "GIT_CONFIG_KEY_0": "http.{}/.extraheader".format(github_module.web_origin(account["api_url"])),
        "GIT_CONFIG_VALUE_0": "Authorization: Basic {}".format(basic),
    }, basic


def _current_branch(root):
    res = _git(root, "symbolic-ref", "--short", "HEAD")
    branch = res.stdout.strip()
    if res.returncode != 0 or not branch:
        raise ConflictError(
            "the project is on a detached HEAD", hint="Check out a branch, then run the step again."
        )
    return branch


def _origin_url(root):
    res = _git(root, "remote", "get-url", "origin")
    return res.stdout.strip() if res.returncode == 0 else None


def _origin_points_at(account, url, owner, name):
    host = (github_module.web_origin(account["api_url"]).split("://", 1)[1]).split(":")[0]
    found = github_module.parse_remote(url, host.lower())
    return found is not None and found.lower() == "{}/{}".format(owner, name).lower()


def _push(root, account, token, branch, commit=None):
    """Push ``branch``, or exactly ``commit`` to it when the caller names the commit it made."""
    env, basic = _auth_env(account, token)
    what = ["-u", "origin", branch] if commit is None else ["origin", "{}:refs/heads/{}".format(commit, branch)]
    res = _git(root, "push", "--no-verify", *what, env=env, timeout=PUSH_TIMEOUT)
    if res.returncode != 0:
        raise EnvError(
            "git push failed: {}".format(_scrub(res.stderr or res.stdout, token, basic)),
            hint="Check that the repository exists and that the GitHub token may push to it.",
        )


# ── preflight ───────────────────────────────────────────────────────────────


def _github_state(ctx):
    """What the GitHub checks share: the connection, the login and the call outcome."""
    try:
        adapter, account, token = SEAMS.github()
    except DevteamError as exc:
        return {"ok": False, "message": "GitHub is not connected: {}".format(exc.message), "fix": GITHUB_FIX}
    try:
        login = adapter.login(account, token)
    except http.FetchError as exc:
        return {"ok": False, "message": _fetch_message(exc), "fix": GITHUB_FIX if exc.state == "invalid_token" else None}
    return {"ok": True, "adapter": adapter, "account": account, "token": token, "login": login}


def _inspect_repository(state, owner, name):
    """``"create"`` or ``"reuse"``; raises when the name cannot be used."""
    adapter, account, token, login = state["adapter"], state["account"], state["token"], state["login"]
    if owner.lower() != login.lower():
        orgs = [org.lower() for org in adapter.organizations(account, token)]
        if owner.lower() not in orgs:
            raise UsageError(
                "{} is neither the signed-in GitHub login nor an organisation the account belongs to".format(owner),
                hint="Use {}/{} or the name of one of your organisations.".format(login, name),
            )
    existing = adapter.get_repository(account, token, owner, name)
    if existing is None:
        return "create"
    permissions = existing.get("permissions")
    if isinstance(permissions, dict) and not permissions.get("push", True):
        raise ConflictError("{}/{} exists and the account cannot push to it".format(owner, name))
    if adapter.repository_has_commits(account, token, owner, name):
        raise ConflictError(
            "{}/{} already exists and has commits".format(owner, name),
            hint="Pick another repository name, or empty that repository first.",
        )
    return "reuse"


def preflight_checks(ctx):
    """Read-only checks for the ``project`` step; the GitHub API is only ever read."""
    checks = []
    has_git = SEAMS.which("git") is not None
    checks.append({
        "id": "git", "ok": has_git,
        "message": "git is installed" if has_git else "git was not found on this computer",
        "fix": None if has_git else "Install git from https://git-scm.com/downloads, then try again.",
    })
    identity_ok, identity_message = False, "git is needed to read the identity"
    if has_git:
        cwd = _nearest_existing(ctx.root)
        values = [_git(cwd, "config", "--get", key).stdout.strip() for key in ("user.name", "user.email")]
        identity_ok = all(values)
        identity_message = (
            "git commits as {} <{}>".format(*values) if identity_ok
            else "git has no user.name and user.email to commit with"
        )
    checks.append({"id": "git-identity", "ok": identity_ok, "message": identity_message,
                   "fix": None if identity_ok else IDENTITY_FIX})

    state = _github_state(ctx)
    checks.append({
        "id": "github", "ok": state["ok"],
        "message": "GitHub is connected as {}".format(state["login"]) if state["ok"] else state["message"],
        "fix": None if state["ok"] else state.get("fix"),
    })

    try:
        owner, name = _repository_parts(ctx.repository)
    except UsageError as exc:
        checks.append({"id": "repository", "ok": False, "message": exc.message, "fix": "Write it as owner/name."})
        return checks
    if not state["ok"]:
        checks.append({"id": "repository", "ok": False,
                       "message": "{} could not be checked: {}".format(ctx.repository, state["message"]),
                       "fix": state.get("fix")})
        return checks
    root = Path(ctx.root)
    origin = _origin_url(root) if has_git and (root / ".git").exists() else None
    if origin is not None and _origin_points_at(state["account"], origin, owner, name):
        checks.append({"id": "repository", "ok": True, "fix": None,
                       "message": "This project is already connected to {}".format(ctx.repository)})
        return checks
    try:
        action = _inspect_repository(state, owner, name)
        message = ("{} will be created".format(ctx.repository) if action == "create"
                   else "{} exists and is empty, it will be reused".format(ctx.repository))
        checks.append({"id": "repository", "ok": True, "message": message, "fix": None})
    except DevteamError as exc:
        checks.append({"id": "repository", "ok": False, "message": exc.message, "fix": exc.hint})
    except http.FetchError as exc:
        checks.append({"id": "repository", "ok": False, "message": _fetch_message(exc), "fix": None})
    return checks


# ── sub-steps ───────────────────────────────────────────────────────────────


def _step_folder(ctx, emit):
    root = Path(ctx.root)
    if root.exists():
        if not root.is_dir():
            raise UsageError("{} exists and is not a folder".format(root))
        return "skipped", "The folder already exists"
    missing, probe = [], root
    while not probe.exists() and probe.parent != probe:
        missing.append(probe)
        probe = probe.parent
    if not probe.is_dir():
        raise UsageError("{} is not a folder".format(probe))
    for directory in reversed(missing):
        directory.mkdir()
    return "done", "Created the project folder"


def _step_git(ctx, emit):
    root = Path(ctx.root)
    if (root / ".git").exists():
        return "skipped", "The folder is already a git repository"
    res = _git(root, "init")
    if res.returncode != 0:
        raise EnvError("git init failed: {}".format(_scrub(res.stderr)))
    return "done", "Initialised a git repository"


def _step_bind(ctx, emit):
    root = Path(ctx.root)
    data = project.load(root)
    if data is not None and bind_module.read_manifest(data["project_id"]):
        return "skipped", "The project is already bound"
    stderr = io.StringIO()
    emitter = output.Emitter(as_json=True, stdout=io.StringIO(), stderr=stderr)
    SEAMS.bind(root, ctx.provider, emitter, ctx.mode)
    for line in stderr.getvalue().splitlines():
        if line.startswith("devteam: "):
            emit({"event": "activity", "message": _scrub(line[len("devteam: "):]), "level": "warn"})
    return "done", "Bound the project to dev-team-agents"


#: What is written beside a document that ``site`` moves, archived versions included.
_BESIDE_MOVED = {
    "brand-guide": ("brand-guide-v*.md", "og-image", "og-image-v*"),
    "logo-kit": ("kit-logomarca-v*",),
    "layout-proposals": ("layout-proposals-v*", "layout-proposals.html", "layouts", "layouts-v*",
                         "layout-directions*.json", "layout-approval*.json"),
}


def _left_behind(root, value):
    """The first document or folder ``value`` would stop finding, project-relative, or None."""
    current, base = docs_root.layout(str(root)), Path(root) / docs_root.write_root(str(root))
    for key, entry in docs_root.layouts_map()["docs"].items():
        if not entry.get(current) or entry.get(current) == entry.get(value):
            continue
        old = base / entry[current].rstrip("/")
        found = [old] if os.path.lexists(str(old)) else []
        for pattern in _BESIDE_MOVED.get(key, ()):
            found += sorted(old.parent.glob(pattern))
        if found:
            return found[0].relative_to(root).as_posix()
    return None


def _record_docs_layout(root, value):
    """Record the workflow's docs layout in a new project: ``(written, note)``.

    Only when ``project.json`` names no layout, the repository has no commits and nothing sits
    at a path ``value`` would move: any other project keeps resolving its documents where they
    already are (ADR-0122). A git that cannot answer writes nothing. ``note`` is None unless the
    layout was written, or was kept because of such files.
    """
    data = project.load(root)
    if data is None or "docs_layout" in data:
        return False, None
    res = _git(root, "rev-list", "-n", "1", "--all")
    if res.returncode != 0 or res.stdout.strip():
        return False, None
    existing = _left_behind(root, value)
    if existing:
        return False, "Kept the current docs layout: {} exists and {} would not find it".format(existing, value)
    project.set_docs_layout(root, value)
    return True, "Recorded the {} docs layout".format(value)


def _step_configure(ctx, emit):
    root = Path(ctx.root)
    setup = (ctx.workflow or {}).get("setup") or {}
    routing, layout = setup.get("routing"), setup.get("docs_layout")
    # Before any client file is copied and any document is written: both resolve through it.
    recorded, note = _record_docs_layout(root, layout) if layout else (False, None)
    if note:
        emit({"event": "activity", "level": "info", "message": note})
    if not routing:
        if note:
            return "done" if recorded else "skipped", note
        return "skipped", "The workflow declares no dev-team-agents settings"
    data = project.load(root)
    manifest = bind_module.read_manifest(data["project_id"]) if data is not None else {}
    providers = list(manifest.get("providers") or []) or [ctx.provider]
    result = instruction_setup.configure(root, providers, routing)
    for problem in result["problems"]:
        emit({"event": "activity", "level": "warn",
              "message": _scrub("{}: {}".format(problem["path"], problem["error"]))})
    problems = result["problems"]
    if not result["written"]:
        if problems:
            message = "Nothing written: {} problem{} found in the instruction files".format(
                len(problems), "" if len(problems) == 1 else "s")
        else:
            message = "The instruction files already have the dev-team-agents settings"
        return "done" if recorded else "skipped", "{}. {}".format(note, message) if note else message
    parts = ["{} to {}".format(", ".join(item["blocks"]), item["path"]) for item in result["written"]]
    message = "Wrote {}".format("; ".join(parts))
    return "done", "{}. {}".format(note, message) if note else message


def _step_health(ctx, emit):
    root = Path(ctx.root)
    findings, actions = doctor.check_project(root)
    cred_findings, cred_actions, _report = doctor.check_credentials_local(root)
    findings, actions = list(findings) + list(cred_findings), list(actions) + list(cred_actions)
    for action in actions:
        label = ", ".join("{}".format(v) for k, v in sorted(action.items()) if k != "action")
        emit({"event": "finding", "fixed": True, "finding": {
            "level": doctor.OK, "category": "repair",
            "message": "{}{}".format(action.get("action", "repaired"), " ({})".format(label) if label else ""),
        }})
    problems = [f for f in findings if f.get("level") != doctor.OK]
    for item in problems:
        emit({"event": "finding", "fixed": False, "finding": item})
    errors = [f for f in problems if f.get("level") == doctor.FAIL]
    doctor.record_health_check(root)
    if errors:
        raise EnvError(
            "the health check found errors: {}".format(", ".join(sorted({f["category"] for f in errors}))),
            hint="Run `devteam doctor` in the project to see them.",
        )
    return "done", "{} repaired, {} to review".format(len(actions), len(problems))


def _step_repository(ctx, emit):
    root = Path(ctx.root)
    owner, name = _repository_parts(ctx.repository)
    adapter, account, token = SEAMS.github()
    url = _remote_url(account, owner, name)
    origin = _origin_url(root)
    if origin is not None:
        if _origin_points_at(account, origin, owner, name):
            return "skipped", "origin already points at {}/{}".format(owner, name)
        raise ConflictError(
            "origin already points somewhere else: {}".format(_scrub(origin, token)),
            hint="Remove or change that remote, or use the repository it points at.",
        )
    try:
        action = _inspect_repository(
            {"adapter": adapter, "account": account, "token": token, "login": adapter.login(account, token)},
            owner, name,
        )
        if action == "create":
            adapter.create_repository(account, token, owner, name, ctx.visibility != "public")
    except http.FetchError as exc:
        if exc.http_status == 422:
            raise ConflictError("GitHub rejected {}/{}: the name is taken or not allowed".format(owner, name)) from None
        raise EnvError(_fetch_message(exc)) from None
    res = _git(root, "remote", "add", "origin", url)
    if res.returncode != 0:
        raise EnvError("git remote add failed: {}".format(_scrub(res.stderr, token)))
    return "done", "{} {}/{}".format("Created" if action == "create" else "Reusing the empty", owner, name)


def _has_head(root):
    return _git(root, "rev-parse", "--verify", "-q", "HEAD").returncode == 0


def _commit(root, message, *pathspec):
    res = _git(root, "commit", "--no-verify", "-m", message, *(["--"] + list(pathspec) if pathspec else []))
    if res.returncode != 0:
        raise EnvError("git commit failed: {}".format(_scrub(res.stderr or res.stdout)))


def _step_commit(ctx, emit):
    root = Path(ctx.root)
    if _has_head(root):
        return "skipped", "The repository already has commits; nothing is added to them"
    # Precondition: this is the first run of the workflow, and preflight refused a folder that was
    # not empty, so everything in the tree is what the bind and the health check just wrote.
    # `add -A` still never stages what git ignores.
    res = _git(root, "add", "-A")
    if res.returncode != 0:
        raise EnvError("git add failed: {}".format(_scrub(res.stderr)))
    # The pointer files hold absolute machine paths; no bind mode may publish them.
    pointers = ["{}/{}".format(project.PROJECT_DIR, name) for name in (
        project.STATE_DIR_POINTER, project.MEMORY_DIR_POINTER, project.CORE_DIR_POINTER)]
    res = _git(root, "rm", "--cached", "-q", "--ignore-unmatch", "--", *pointers)
    if res.returncode != 0:
        raise EnvError("git rm --cached failed: {}".format(_scrub(res.stderr)))
    staged = _has_staged(root)
    res = _git(root, "commit", "--no-verify", "-m", BOOTSTRAP_MESSAGE, *([] if staged else ["--allow-empty"]))
    if res.returncode != 0:
        raise EnvError(
            "git commit failed: {}".format(_scrub(res.stderr or res.stdout)),
            hint="Check `git config user.name` and `git config user.email`.",
        )
    return "done", "Committed the bootstrap files"


def _step_push(ctx, emit):
    root = Path(ctx.root)
    branch = _current_branch(root)
    local = _git(root, "rev-parse", "HEAD").stdout.strip()
    remote = _git(root, "rev-parse", "-q", "--verify", "refs/remotes/origin/{}".format(branch))
    if remote.returncode == 0 and remote.stdout.strip() == local:
        return "skipped", "Already pushed"
    _adapter, account, token = SEAMS.github()
    _push(root, account, token, branch)
    return "done", "Pushed {} to origin".format(branch)


_STEPS = (
    ("folder", "Project folder", _step_folder),
    ("git", "Git repository", _step_git),
    ("bind", "Bind dev-team-agents", _step_bind),
    ("configure", "Configure dev-team-agents", _step_configure),
    ("health-check", "Health check", _step_health),
    ("repository", "GitHub repository", _step_repository),
    ("commit", "Bootstrap commit", _step_commit),
    ("push", "Push to GitHub", _step_push),
)


def run(ctx, emit, should_stop):
    """``None`` when every sub-step ran, ``"stopped"`` when ``should_stop()`` ended it early."""
    for sid, title, function in _STEPS:
        if should_stop():
            return "stopped"

        def substep(status, message=None, sid=sid, title=title):
            emit({"event": "substep", "id": sid, "title": title, "status": status, "message": message})

        substep("running")
        try:
            status, message = function(ctx, emit)
        except DevteamError as exc:
            substep("failed", exc.message)
            raise
        except OSError as exc:
            substep("failed", exc.strerror or "file system error")
            raise EnvError("{}: {}".format(title, exc.strerror or "file system error")) from None
        except Exception as exc:
            # The engine turns this into a failed step; the sub-step must not stay `running`.
            substep("failed", "unexpected {}".format(type(exc).__name__))
            raise
        substep(status, message)
        if sid == "bind" and ctx.record is not None:
            ctx.record.save()
    return None


# ── commit paths ────────────────────────────────────────────────────────────


def _sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _walk_files(root, rel, skip):
    """Project-relative files under ``rel`` (a file or a directory); symlinks are skipped, never followed."""
    absolute = root / rel
    if os.path.islink(str(absolute)):
        skip(rel, "is a symlink")
        return []
    if absolute.is_file():
        return [rel]
    if not absolute.is_dir():
        skip(rel, "does not exist")
        return []
    found = []
    for current, dirs, files in os.walk(str(absolute), followlinks=False):
        dirs[:] = sorted(d for d in dirs if d != ".git")
        for name in sorted(files):
            full = os.path.join(current, name)
            relative = Path(os.path.relpath(full, str(root))).as_posix()
            if os.path.islink(full):
                skip(relative, "is a symlink")
            else:
                found.append(relative)
        for name in list(dirs):
            full = os.path.join(current, name)
            if os.path.islink(full):
                skip(Path(os.path.relpath(full, str(root))).as_posix(), "is a symlink")
                dirs.remove(name)
    return found


def _digest(root, rel):
    """SHA-256 of the regular file ``rel``, read without following a link; None when it cannot be."""
    try:
        fd = _open_under(root, rel)
    except OSError:
        return None
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            return None
        digest = hashlib.sha256()
        for chunk in iter(lambda: os.read(fd, 1 << 20), b""):
            digest.update(chunk)
        return digest.hexdigest()
    except OSError:
        return None
    finally:
        os.close(fd)


def file_digests(root, paths):
    """``{project-relative path: SHA-256}`` of the files under ``paths``, as ``commit_paths`` walks them."""
    root = Path(root)
    found = {}
    for rel in paths:
        bind_module.require_inside(root / rel, root, what="path")
        for name in _walk_files(root, rel, lambda *_: None):
            digest = _digest(root, name)
            if digest is not None:
                found[name] = digest
    return found


def _uncommitted(root, paths):
    """The files under ``paths`` that git reports as new or modified (ignored ones are not)."""
    res = _git(root, "--literal-pathspecs", "status", "--porcelain", "-z", "--no-renames",
               "--untracked-files=all", "--", *paths)
    if res.returncode != 0:
        raise EnvError("git status failed: {}".format(_scrub(res.stderr)))
    return {entry[3:] for entry in res.stdout.split("\0") if entry}


def head(root):
    """The commit id ``HEAD`` points at, or None when there is none (no repository, no commit)."""
    res = _git(Path(root), "rev-parse", "--verify", "-q", "HEAD^{commit}")
    return res.stdout.strip() or None if res.returncode == 0 else None


def _open_under(root, rel):
    """A read descriptor for ``rel`` under ``root``, following no link in any part of the path.

    Opened one path part at a time from a descriptor of the root, so a folder swapped for a link
    between the walk and this call leads nowhere (`O_NOFOLLOW` on a whole path guards only its last
    part). `O_NONBLOCK` keeps a FIFO planted under that name from blocking the open forever. Where
    the platform has no descriptor-relative open, every part is checked for a link first instead.
    """
    parts = Path(rel).parts
    if not parts or any(part in ("", ".", "..") for part in parts):
        raise OSError("not a path inside the project")
    binary = getattr(os, "O_BINARY", 0)
    if not (hasattr(os, "O_NOFOLLOW") and hasattr(os, "O_DIRECTORY") and os.open in os.supports_dir_fd):
        current = Path(root)
        for part in parts:
            current = current / part
            if os.path.islink(str(current)):
                raise OSError("a symbolic link is in the path")
        return os.open(str(current), os.O_RDONLY | binary)
    cloexec = getattr(os, "O_CLOEXEC", 0)
    folder = os.open(str(root), os.O_RDONLY | os.O_DIRECTORY | cloexec)
    try:
        for part in parts[:-1]:
            deeper = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | cloexec, dir_fd=folder)
            os.close(folder)
            folder = deeper
        return os.open(parts[-1], os.O_RDONLY | os.O_NOFOLLOW | getattr(os, "O_NONBLOCK", 0) | cloexec, dir_fd=folder)
    finally:
        os.close(folder)


def _read_regular(root, rel, limit):
    """``(bytes, None)`` of a regular file with one name, or ``(None, why)``.

    One read through one descriptor (``_open_under``): every later check, the secret scan and the
    commit all work on these bytes, so a file swapped after this call changes nothing. A second
    hard link is refused because the other name can sit outside the project, where nothing else
    here looks.
    """
    try:
        fd = _open_under(root, rel)
    except OSError:
        return None, "could not be opened as a plain file"
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode):
            return None, "is not a regular file"
        if info.st_nlink != 1:
            return None, "has more than one hard link"
        if limit is not None and info.st_size > limit:
            return None, "is larger than the size limit"
        cap = limit if limit is not None else info.st_size
        with os.fdopen(os.dup(fd), "rb") as stream:
            data = stream.read(cap + 1)
        if len(data) > cap:
            return None, "is larger than the size limit"
        return data, None
    except OSError:
        return None, "could not be read"
    finally:
        os.close(fd)


_SVG_NS = "http://www.w3.org/2000/svg"
_XLINK_NS = "http://www.w3.org/1999/xlink"
_XML_NS = "http://www.w3.org/XML/1998/namespace"
#: What a logo is drawn with. Anything else is refused: a list of what is allowed cannot be walked
#: around the way a list of what is forbidden can.
_SVG_ELEMENTS = frozenset({
    "svg", "g", "defs", "symbol", "use", "title", "desc", "style",
    "path", "rect", "circle", "ellipse", "line", "polyline", "polygon", "text", "tspan",
    "lineargradient", "radialgradient", "stop", "clippath", "mask", "pattern",
})
_SVG_ATTRIBUTES = frozenset({
    "id", "class", "style", "d", "points", "transform", "viewbox", "preserveaspectratio", "version",
    "width", "height", "x", "y", "x1", "y1", "x2", "y2", "cx", "cy", "r", "rx", "ry", "fx", "fy", "dx", "dy",
    "fill", "fill-rule", "fill-opacity", "stroke", "stroke-width", "stroke-linecap", "stroke-linejoin",
    "stroke-miterlimit", "stroke-dasharray", "stroke-dashoffset", "stroke-opacity", "opacity", "color",
    "display", "visibility", "vector-effect", "paint-order", "shape-rendering", "offset", "stop-color",
    "stop-opacity", "gradientunits", "gradienttransform", "spreadmethod", "clip-path", "clip-rule",
    "clippathunits", "mask", "maskunits", "maskcontentunits", "patternunits", "patterntransform",
    "patterncontentunits", "font-family", "font-size", "font-weight", "font-style", "text-anchor",
    "letter-spacing", "dominant-baseline", "role", "aria-label", "aria-hidden", "aria-labelledby",
    "focusable", "href",
})
_SVG_REFERENCE = re.compile(r"url\(\s*['\"]?\s*([^)'\"\s]*)", re.IGNORECASE)
_SVG_ACTIVE_TEXT = re.compile(r"@import|expression\s*\(|javascript:|\\", re.IGNORECASE)


def _split_name(name):
    """``(namespace, lower-case local name)`` of an ElementTree tag or attribute name."""
    if name.startswith("{"):
        namespace, _, local = name[1:].partition("}")
        return namespace, local.lower()
    return "", name.lower()


def _svg_text_problem(text):
    if _SVG_ACTIVE_TEXT.search(text):
        return "active styling or an escape sequence"
    if any(not found.strip().startswith("#") for found in _SVG_REFERENCE.findall(text)):
        return "a reference outside the file"
    return None


def svg_problem(data):
    """Why an SVG is not a plain drawing, or None.

    The kit's SVGs are pushed and later placed in the client's site, often inlined into a page,
    where a browser reads them by HTML rules and not by XML ones. So this is an allow-list: UTF-8
    text, no DOCTYPE, comment, CDATA section or processing instruction (each can hide markup from
    an XML parser that an HTML parser then sees), only SVG drawing elements, only known
    attributes, and no reference that leaves the file. A file that does not parse is refused too.
    """
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return "an encoding other than UTF-8"
    if "\x00" in text:
        return "an encoding other than UTF-8"
    body = text.lstrip("﻿").lstrip()
    if body.startswith("<?xml"):
        body = body[body.find("?>") + 2:] if "?>" in body else ""
    lowered = body.lower()
    for marker, what in (("<!doctype", "a DOCTYPE"), ("<!entity", "an entity declaration"), ("<!--", "a comment"),
                         ("<![cdata[", "a CDATA section"), ("<?", "a processing instruction")):
        if marker in lowered:
            return what
    try:
        tree = ElementTree.fromstring(data)
    except (ElementTree.ParseError, ValueError):
        return "markup that does not parse"
    if _split_name(tree.tag)[1] != "svg":
        return "a root element that is not <svg>"
    for element in tree.iter():
        if not isinstance(element.tag, str):
            return "markup that is not an element"
        namespace, name = _split_name(element.tag)
        if namespace not in ("", _SVG_NS) or name not in _SVG_ELEMENTS:
            return "a <{}> element".format(name)
        for attribute, value in element.attrib.items():
            attr_namespace, key = _split_name(attribute)
            if attr_namespace == _XML_NS and key in ("space", "lang"):
                continue
            if attr_namespace not in ("", _XLINK_NS) or (attr_namespace == _XLINK_NS and key != "href"):
                return "an attribute from another vocabulary ({})".format(key)
            if key not in _SVG_ATTRIBUTES and not key.startswith("data-"):
                return "an attribute that is not allowed ({})".format(key)
            if key == "href" and not value.strip().startswith("#"):
                return "a reference outside the file"
            problem = _svg_text_problem(value)
            if problem:
                return problem
        if name == "style":
            problem = _svg_text_problem("".join(element.itertext()))
            if problem:
                return problem
    return None


def _unstage(root, paths, has_head):
    """Take ``paths`` back out of the index; the working files are not touched."""
    if not paths:
        return
    if has_head:
        _git(root, "reset", "-q", "--", *paths)
    else:
        _git(root, "rm", "--cached", "-q", "--ignore-unmatch", "--", *paths)


class BytesScan:
    """The secret scan for bytes already read, used where no file may be read a second time.

    The items are written to a private folder outside the project, scanned there in one run and
    removed. Raises ``EnvError`` when the scanner is missing: a scan that cannot run is not a pass.
    """

    def __init__(self, root):
        self.binary = SEAMS.gitleaks()
        if self.binary is None:
            raise EnvError("the secret scanner is not installed", hint="Run `devteam tools install`.")
        self.workdir = _scan_workdir(root)
        _sweep_snapshots(self.workdir)
        self.folder = Path(tempfile.mkdtemp(prefix="snapshot-", dir=str(self.workdir)))

    def flagged(self, items):
        """The indices of the ``(name, bytes)`` items the scan keeps back; ``ScanIncomplete`` when it cannot say."""
        folder = Path(tempfile.mkdtemp(prefix="batch-", dir=str(self.folder)))
        deadline = _SCAN_DEADLINE.set(EXPORT_SCAN_TIMEOUT)
        try:
            _, flagged, unnamed = _flagged_bytes(self.binary, folder, items, self.workdir)
            return flagged | unnamed
        finally:
            _SCAN_DEADLINE.reset(deadline)
            shutil.rmtree(str(folder), ignore_errors=True)

    def close(self):
        shutil.rmtree(str(self.folder), ignore_errors=True)


#: ``meta-tags``: the og-image step's head fragment. ``prototype``: the static-site layouts and prototype
#: (ADR-0086), whose HTML, CSS and JS are checked by ``file_problem``.
HTML_MODES = ("meta-tags", "prototype", "icon-links")
#: The policy every prototype page declares, exactly, before any resource in its head. The browser then
#: refuses whatever the checks below miss: only the page's own files load (``'self'`` and ``file:``, for a
#: page served or opened from disk), the one web-font stylesheet and its fonts, no request a script can
#: make, no form post, no plugin, no base rewrite.
PROTOTYPE_CSP = (
    "default-src 'none'",
    "script-src 'self' file:",
    "style-src 'self' file: https://fonts.googleapis.com",
    "font-src 'self' file: https://fonts.gstatic.com",
    "img-src 'self' file:",
    "frame-src 'self' file:",
    "connect-src 'none'",
    "form-action 'none'",
    "base-uri 'none'",
    "object-src 'none'",
)
#: The one remote resource a prototype may load, from ``shared/fonts.css`` only.
_FONT_IMPORT = re.compile(r"""@import\s+(?:url\(\s*)?["']https://fonts\.googleapis\.com/css2\?[^"'\s()<>\\]*["']\s*\)?\s*;""")
_SCHEME = re.compile(r"^([a-z][a-z0-9+.\-]*):", re.I)
_URL_ATTRS = frozenset(("src", "srcset", "href", "action", "formaction", "poster", "data", "xlink:href",
                        "background", "ping", "manifest", "cite", "longdesc", "codebase", "archive", "lowsrc",
                        "dynsrc", "imagesrcset", "itemtype", "profile"))
_BANNED_TAGS = frozenset(("object", "embed", "base", "frame", "frameset", "applet", "portal", "noembed", "param"))
_SVG_ANIMATION = frozenset(("set", "animate", "animatemotion", "animatetransform", "discard"))
_JS_NETWORK = re.compile(
    r"""\b(?:fetch|eval|importScripts)\s*\(|\b(?:setTimeout|setInterval)\s*\(\s*["'`]|\bnew\s+Function\b|\bFunction\s*\("""
    r"""|\bimport\s*\(|\bimport\s+[\w{*"']|\bXMLHttpRequest\b|\bWebSocket\b|\bEventSource\b|\bsendBeacon\b"""
    r"""|\bWebTransport\b|\bRTCPeerConnection\b|https?://|["'`]//[^/\s]""")
_CSS_ESCAPE = re.compile(r"\\([0-9a-fA-F]{1,6})[ \t\n\r\f]?|\\(.)", re.S)
_CSS_REMOTE = re.compile(r"""url\(\s*["']?\s*(?:[a-z][a-z0-9+.\-]*:|//)|@import|["']\s*(?:[a-z][a-z0-9+.\-]*:)?//""", re.I)


def _text(data):
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return None
    return None if "\x00" in text else text.lstrip("\ufeff")


def _css_decoded(text):
    """CSS with its comments removed and its escapes resolved, the way the browser reads it."""
    text = re.sub(r"/\*.*?\*/", " ", text, flags=re.S)

    def resolve(match):
        if match.group(1):
            try:
                return chr(int(match.group(1), 16))
            except (ValueError, OverflowError):
                return "\ufffd"
        return match.group(2)

    return _CSS_ESCAPE.sub(resolve, text)


def _css_problem(text, rel):
    text = _css_decoded(text)
    if rel.replace("\\", "/").endswith("shared/fonts.css"):
        if len(_FONT_IMPORT.findall(text)) > 1:
            return "more than one font import"
        text = _FONT_IMPORT.sub("", text)
    if _CSS_REMOTE.search(text):
        return "an import, a url() or a URL outside the project"
    return None


def _js_problem(text):
    found = _JS_NETWORK.search(text)
    return "a network call, a remote URL or code built from a string ({})".format(found.group(0)[:30]) if found else None


def _url_problem(tag, attribute, value):
    """Why a URL-valued attribute leaves the project, or None. ``value`` is already entity-decoded."""
    url = re.sub(r"[\x00-\x20\x7f]", "", value)  # browsers drop these inside a URL
    if attribute in ("srcset", "imagesrcset"):
        parts = [part.strip().split(" ")[0] for part in value.split(",") if part.strip()]
        return next((p for p in (_url_problem(tag, "src", part) for part in parts) if p), None)
    scheme = _SCHEME.match(url)
    if url.startswith("//") or url.startswith("\\\\") or url.startswith("/\\") or url.startswith("\\/"):
        return "a {} on <{}> that leaves the project".format(attribute, tag)
    if scheme is None:
        return None
    if tag == "a" and attribute == "href" and scheme.group(1).lower() in ("https", "mailto", "tel"):
        return None  # a link the visitor follows, never a resource the page loads
    return "a {} on <{}> with a {}: URL".format(attribute, tag, scheme.group(1).lower())


class _PrototypePage(HTMLParser):
    """Walks a page the way a browser tokenizes it: entities decoded, every attribute seen."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.problem = None
        self.in_head = False
        self.csp = []
        self.resource_before_csp = False
        self.raw = None

    def fail(self, why):
        self.problem = self.problem or why

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        values = {}
        for key, value in attrs:
            values.setdefault(key.lower(), []).append(value or "")
        first = {key: items[0] for key, items in values.items()}
        if tag == "head":
            self.in_head = True
        if tag in _BANNED_TAGS:
            self.fail("a <{}> element".format(tag))
        if tag == "meta":
            equiv = first.get("http-equiv", "").strip().lower()
            if equiv == "refresh":
                self.fail("a meta refresh")
            if equiv == "content-security-policy":
                if self.in_head:
                    self.csp.append(first.get("content", ""))
                else:
                    self.fail("a Content-Security-Policy outside the head")
        elif self.in_head and not self.csp and tag in ("link", "script", "style", "base", "img", "iframe"):
            self.resource_before_csp = True
        if tag in _SVG_ANIMATION and first.get("attributename", "").strip().lower() in ("href", "xlink:href", "src"):
            self.fail("an SVG <{}> that changes a link".format(tag))
        if tag in ("form", "button", "input") and ("action" in values or "formaction" in values):
            self.fail("a form that posts somewhere")
        for key, items in values.items():
            for value in items:
                if key == "srcdoc":
                    self.fail("an <{}> with srcdoc".format(tag))
                elif key.startswith("on") and _js_problem(value):
                    self.fail("an event handler with {}".format(_js_problem(value)))
                elif key == "style" and _css_problem(value, ""):
                    self.fail("a style attribute with {}".format(_css_problem(value, "")))
                elif key in _URL_ATTRS and _url_problem(tag, key, value):
                    self.fail(_url_problem(tag, key, value))
        if tag in ("script", "style"):
            self.raw = (tag, [])

    def handle_endtag(self, tag):
        tag = tag.lower()
        if tag == "head":
            self.in_head = False
        if self.raw and self.raw[0] == tag:
            body = "".join(self.raw[1])
            if tag == "script" and _js_problem(body):
                self.fail("an inline script with {}".format(_js_problem(body)))
            if tag == "style" and _css_problem(body, ""):
                self.fail("a style block with {}".format(_css_problem(body, "")))
            self.raw = None

    def handle_data(self, data):
        if self.raw:
            self.raw[1].append(data)


def _directives(policy):
    return sorted(" ".join(part.split()) for part in policy.lower().split(";") if part.strip())


def _prototype_html_problem(text):
    page = _PrototypePage()
    try:
        page.feed(text)
        page.close()
    except Exception:  # noqa: BLE001 - a page the parser cannot read is not committed
        return "markup that cannot be parsed"
    if page.raw:
        page.handle_endtag(page.raw[0])
    if page.problem:
        return page.problem
    if len(page.csp) != 1 or _directives(page.csp[0]) != _directives("; ".join(PROTOTYPE_CSP)):
        return "not exactly one Content-Security-Policy meta in the head with: {}".format("; ".join(PROTOTYPE_CSP))
    if page.resource_before_csp:
        return "a resource in the head before the Content-Security-Policy meta"
    return None


def file_problem(rel, data, mode):
    """Why a file of a ``mode`` commit is not acceptable, or None (``html_problem`` for HTML)."""
    extension = os.path.splitext(rel)[1].lstrip(".").lower()
    if extension == "html":
        return html_problem(data, mode)
    if mode != "prototype" or extension not in ("js", "css"):
        return None
    text = _text(data)
    if text is None:
        return "an encoding other than UTF-8"
    return _js_problem(text) if extension == "js" else _css_problem(text, rel)
_META_LINE = re.compile(
    r'<meta (?:property|name)="(?P<key>(?:og|twitter):[a-z_:]{1,40})" content="(?P<value>[^"<>\x00-\x1f]*)"[ \t]*/?>')
_META_URL_KEYS = frozenset(("og:url", "og:image", "og:image:url", "og:image:secure_url", "twitter:image", "twitter:image:src"))
_META_MAX_LINES = 20
_ICON_LINE = re.compile(
    r'<link rel="(?P<rel>icon|apple-touch-icon|manifest)" href="(?P<href>/icones/[a-z0-9/._-]{1,120})"'
    r'(?: type="(?P<type>image/svg\+xml|image/png|image/x-icon)")?'
    r'(?: sizes="(?P<sizes>any|[0-9]{1,4}x[0-9]{1,4}(?: [0-9]{1,4}x[0-9]{1,4}){0,9})")?'
    r' ?/?>')
_ICON_THEME_LINE = re.compile(r'<meta name="theme-color" content="#[0-9A-Fa-f]{6}" ?/?>')
#: Per ``rel``, the extension its href must carry; per extension, the one ``type`` the tag may state.
_ICON_REL_EXTENSIONS = {"manifest": (".webmanifest",), "apple-touch-icon": (".png",), "icon": (".ico", ".svg", ".png")}
_ICON_TYPES = {".svg": "image/svg+xml", ".png": "image/png", ".ico": "image/x-icon"}
_ICON_MAX_BYTES = 2048
_ICON_MAX_LINES = 10
_HEX_COLOR = re.compile(r"#[0-9A-Fa-f]{6}")
_PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
_ICO_SIGNATURE = b"\x00\x00\x01\x00"
_MANIFEST_MAX_BYTES = 8192
_MANIFEST_KEYS = frozenset(("name", "short_name", "theme_color", "background_color", "icons"))
_MANIFEST_ICON_KEYS = frozenset(("src", "sizes", "type", "purpose"))
_MANIFEST_SRC = re.compile(r"[a-z0-9][a-z0-9._-]*\.png")
_MANIFEST_SIZES = re.compile(r"[0-9]{1,4}x[0-9]{1,4}")


_META_VALUE_ALLOWED = str.maketrans("", "", "\u200c\u200d\u00ad")
_META_CONTENT = re.compile(r'content="([^"]*)"')


def _raw_lines(text, max_lines, tolerated=None):
    """The lines of a head fragment read as written, or a reason it is not one.

    The text must equal its lines joined by LF or CRLF plus at most one final line ending: no BOM, no blank
    or whitespace-only line, no leading or trailing whitespace, no control, format or Unicode line-separator
    character (NBSP, VT, FF, U+2028 and U+2029 included), 1 to ``max_lines`` lines. ``tolerated`` is a
    function that removes the characters a mode accepts in some place before that check.
    """
    seen = tolerated(text) if tolerated else text
    if any(unicodedata.category(c) in ("Cc", "Cf", "Zl", "Zp") and c not in "\r\n" for c in seen):
        return None, "a control, format or line-separator character"
    body = text[:-2] if text.endswith("\r\n") else text[:-1] if text.endswith("\n") else text
    lines = re.split(r"\r?\n", body)
    if "\r" in body.replace("\r\n", ""):
        return None, "a line ending other than LF or CRLF"
    if len(lines) > max_lines:
        return None, "more than {} lines".format(max_lines)
    if any(not line or line != line.strip() for line in lines):
        return None, "a blank line or whitespace around a line"
    return lines, None


def _icon_line_ok(line):
    if _ICON_THEME_LINE.fullmatch(line):
        return True
    found = _ICON_LINE.fullmatch(line)
    if not found:
        return False
    rest = found["href"][len("/icones/"):]
    extension = os.path.splitext(rest)[1]
    if not rest or rest.startswith("/") or ".." in rest or "//" in rest or extension not in _ICON_REL_EXTENSIONS[found["rel"]]:
        return False
    if found["rel"] == "manifest" and (found["type"] or found["sizes"]):
        return False
    return found["type"] is None or _ICON_TYPES[extension] == found["type"]


def html_problem(data, mode):
    """Why an HTML file is not an acceptable fragment for ``mode``, or None.

    ``meta-tags`` allows UTF-8 text of at most 20 non-empty lines, each exactly one
    ``<meta property|name="og:…|twitter:…" content="…">`` tag. The file is pasted into the head of
    the client's pages, so no script, comment or other element can ride along: the content class
    excludes quotes, angle brackets and control characters, which leaves a value no way out of its
    attribute. Every URL-valued property (``og:url``, the image properties) must start with
    ``https://``.

    ``prototype`` allows a whole page written by a model from client files (ADR-0086): it must carry the
    ``PROTOTYPE_CSP`` directives, and no element, attribute, inline script or style may load or send
    anything outside the project. A link the visitor follows (``<a href="https://\u2026">``) is allowed.

    ``icon-links`` allows ASCII text of at most 2048 bytes and 10 lines, read as written (``_raw_lines``),
    each exactly one
    ``<link rel="icon|apple-touch-icon|manifest" href="/icones/\u2026" [type] [sizes]>`` or
    ``<meta name="theme-color" content="#RRGGBB">``: no comment, script, other element or attribute, every
    href stays under ``/icones/`` and carries the extension its ``rel`` takes (``manifest``: ``.webmanifest``,
    ``apple-touch-icon``: ``.png``, ``icon``: ``.ico``, ``.svg`` or ``.png``), and a ``type`` agrees with it.
    ``meta-tags`` is read the same way (``_raw_lines``, at most 20 lines) but may hold non-ASCII text, and
    its ``content`` values may hold U+200C, U+200D and U+00AD (joined emoji, Persian, soft hyphens).
    """
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return "an encoding other than UTF-8"
    if "\x00" in text:
        return "an encoding other than UTF-8"
    if mode == "prototype":
        return _prototype_html_problem(text.lstrip("\ufeff"))
    if mode == "icon-links":
        if len(data) > _ICON_MAX_BYTES or not data.isascii():
            return "more than {} bytes or characters outside ASCII".format(_ICON_MAX_BYTES)
        lines, problem = _raw_lines(text, _ICON_MAX_LINES)
        if problem:
            return problem
        return None if all(_icon_line_ok(line) for line in lines) else "a line that is not a single icon link or theme-color tag"
    lines, problem = _raw_lines(text, _META_MAX_LINES, lambda t: _META_CONTENT.sub(
        lambda m: 'content="' + m[1].translate(_META_VALUE_ALLOWED) + '"', t))
    if problem:
        return problem
    for line in lines:
        found = _META_LINE.fullmatch(line)
        if not found:
            return "a line that is not a single og: or twitter: meta tag"
        if found["key"] in _META_URL_KEYS and not found["value"].startswith("https://"):
            return "a {} value that is not an https URL".format(found["key"])
    return None


def image_problem(extension, data):
    """Why a ``.png`` or ``.ico`` file is not that kind of image (wrong signature), or None."""
    if extension == "png" and not data.startswith(_PNG_SIGNATURE):
        return "is a PNG whose content is not a PNG image"
    if extension == "ico" and not data.startswith(_ICO_SIGNATURE):
        return "is an ICO whose content is not an ICO image"
    return None


def _no_duplicate_keys(pairs):
    keys = [key for key, _ in pairs]
    if len(set(keys)) != len(keys):
        raise ValueError("duplicate key")
    return dict(pairs)


def _manifest_text(value):
    return (isinstance(value, str) and 0 < len(value) <= 60
            and not any(c in "<>" or unicodedata.category(c) in ("Cc", "Cf", "Zl", "Zp") for c in value))


def webmanifest_problem(data):
    """Why a web app manifest is not acceptable, or None.

    UTF-8 JSON object (no BOM) of at most 8 KB without duplicate keys, with exactly ``name``, ``short_name``,
    ``theme_color``, ``background_color`` and ``icons``. Each of the 1 to 8 icons has exactly ``src`` (a bare
    local ``.png`` file name), ``sizes``, ``type`` ``image/png`` and ``purpose`` ``any`` or ``maskable``.
    """
    if len(data) > _MANIFEST_MAX_BYTES:
        return "more than {} bytes".format(_MANIFEST_MAX_BYTES)
    text = _text(data)
    if text is None or data.startswith(b"\xef\xbb\xbf"):
        return "an encoding other than UTF-8 without a BOM"
    try:
        doc = json.loads(text, object_pairs_hook=_no_duplicate_keys)
    except (ValueError, RecursionError):
        return "invalid JSON or a duplicate key"
    if not isinstance(doc, dict) or set(doc) != _MANIFEST_KEYS:
        return "keys other than name, short_name, theme_color, background_color and icons"
    for key in ("name", "short_name"):
        if key in doc and not _manifest_text(doc[key]):
            return "a bad {}".format(key)
    for key in ("theme_color", "background_color"):
        if key in doc and not (isinstance(doc[key], str) and _HEX_COLOR.fullmatch(doc[key])):
            return "a {} that is not #RRGGBB".format(key)
    icons = doc["icons"]
    if not isinstance(icons, list) or not 1 <= len(icons) <= 8:
        return "an icons list that does not hold 1 to 8 entries"
    for icon in icons:
        if not isinstance(icon, dict) or set(icon) != _MANIFEST_ICON_KEYS:
            return "an icon without exactly the keys src, sizes, type and purpose"
        src, sizes = icon.get("src"), icon.get("sizes")
        if not isinstance(src, str) or not _MANIFEST_SRC.fullmatch(src) or ".." in src:
            return "an icon src that is not a local PNG file name"
        if not isinstance(sizes, str) or not _MANIFEST_SIZES.fullmatch(sizes):
            return "an icon with bad sizes"
        if icon["type"] != "image/png":
            return "an icon type other than image/png"
        if icon["purpose"] not in ("any", "maskable"):
            return "an icon purpose other than any or maskable"
    return None


def commit_paths(ctx, paths, message, emit, allow_extensions=None, max_file_bytes=None, forbid_copies_of=None,
                 max_files=None, max_text_bytes=None, html=None, only=None):
    """Commit exactly the files under ``paths`` (project-relative) and push that one commit.

    Returns ``{"committed", "pushed", "skipped", "error"}``. A failed push does not raise: the
    commit stands and ``error`` carries a scrubbed reason. A path outside the project raises.

    Each file is read once (``_read_regular``) and everything after works on those bytes: the
    filters, the secret scan (run on a private copy outside the project) and the blob that is
    committed. Filters, per file: symlinks, hard-linked files, extensions outside
    ``allow_extensions``, files over ``max_file_bytes`` (``max_text_bytes`` for Markdown),
    byte-for-byte copies of any file under ``forbid_copies_of``, SVGs that are not plain drawings,
    HTML files that are not plain meta tags when ``html="meta-tags"``, and with ``html="prototype"``
    HTML, JS and CSS that load or send anything outside the project (``file_problem``),
    git-ignored files and files gitleaks flags. More than ``max_files`` files, a missing gitleaks or
    changes somebody else staged commit nothing (fail closed).

    ``only`` maps a project-relative path to the SHA-256 the step left in it (``file_digests``). Any
    other file, or one whose bytes differ by now, is not committed and does not count toward
    ``max_files``; those git reports as new or modified are listed in an extra ``left_out`` key.
    """
    root = Path(ctx.root)
    result = {"committed": False, "pushed": False, "skipped": [], "error": None}

    def skip(rel, why):
        result["skipped"].append(rel)
        shown = rel.encode("utf-8", "replace").decode("utf-8")
        emit({"event": "activity", "message": "{} {}, not committed".format(shown, why), "level": "warn"})

    def refuse(why, hint=None):
        emit({"event": "activity", "level": "warn", "message": "Nothing was committed: {}".format(why)})
        result["error"] = why if hint is None else "{}; {}".format(why, hint)
        return result

    for rel in paths:
        bind_module.require_inside(root / rel, root, what="path")
    forbidden = set()
    if forbid_copies_of:
        bind_module.require_inside(root / forbid_copies_of, root, what="path")
        for rel in _walk_files(root, forbid_copies_of, lambda *_: None):
            forbidden.add(_sha256(root / rel))
    candidates = []
    for rel in paths:
        for found in _walk_files(root, rel, skip):
            if found not in candidates:
                candidates.append(found)
    if only is not None:
        others = {rel for rel in candidates
                  if only.get(rel) is None or only[rel] != _digest(root, rel)}
        candidates = [rel for rel in candidates if rel not in others]
        result["left_out"] = sorted(others & _uncommitted(root, paths))
        for rel in result["left_out"]:
            emit({"event": "activity", "level": "warn",
                  "message": "{} was not written by this step, not committed".format(rel)})
    chosen = []
    for rel in candidates:
        extension = os.path.splitext(rel)[1].lstrip(".").lower()
        if allow_extensions is not None and extension not in allow_extensions:
            skip(rel, "has a file type that is not allowed")
            continue
        if _git(root, "check-ignore", "-q", "--", rel).returncode == 0:
            skip(rel, "is git-ignored")
            continue
        data, why = _read_regular(root, rel, max_file_bytes)
        if data is None:
            skip(rel, why)
        elif only is not None and hashlib.sha256(data).hexdigest() != only[rel]:
            skip(rel, "changed after the step wrote it")
        elif max_text_bytes is not None and extension == "md" and len(data) > max_text_bytes:
            skip(rel, "is larger than the size limit for a text file")
        elif forbidden and hashlib.sha256(data).hexdigest() in forbidden:
            skip(rel, "is a copy of a protected file")
        elif extension == "svg" and svg_problem(data):
            skip(rel, "is an SVG with {}".format(svg_problem(data)))
        elif image_problem(extension, data):
            skip(rel, image_problem(extension, data))
        elif extension == "webmanifest" and webmanifest_problem(data):
            skip(rel, "is a web manifest with {}".format(webmanifest_problem(data)))
        elif html and file_problem(rel, data, html):
            skip(rel, "is {} file with {}".format("an HTML" if extension == "html" else "a " + extension.upper(),
                                                  file_problem(rel, data, html)))
        else:
            chosen.append((rel, data))
    if not chosen:
        return result
    if max_files is not None and len(chosen) > max_files:
        return refuse("the step wrote {} files where at most {} are expected".format(len(chosen), max_files))
    binary = SEAMS.gitleaks()
    if binary is None:
        return refuse("the secret scanner is not installed", "run `devteam tools install`")
    try:
        workdir = _scan_workdir(root)
        _sweep_snapshots(workdir)
        snapshot = Path(tempfile.mkdtemp(prefix="snapshot-", dir=str(workdir)))
    except (DevteamError, OSError):
        return refuse("the secret scan could not be prepared")
    try:
        try:
            copies, flagged, unnamed = _flagged_bytes(binary, snapshot, chosen, workdir)
        except ScanIncomplete:
            # Not the export's wording: the step did write the files, and a resume does not repeat a done step.
            result["error"] = ("the secret scan could not complete, so these files were not checked for secrets; "
                               "repair the scanner with `devteam tools install` and check them before committing "
                               "them by hand.")
            for rel, _ in chosen:
                skip(rel, "could not be secret-scanned (the scan did not complete)")
            return result
        clean = []
        for index, ((rel, _), copy) in enumerate(zip(chosen, copies)):
            if index in unnamed:
                skip(rel, "has a name the secret scan cannot handle")
            elif index in flagged:
                skip(rel, "was flagged by the secret scan")
            else:
                clean.append((rel, copy))
        if not clean:
            return result
        if _has_staged(root):
            return refuse("the repository has staged changes this workflow did not make",
                          "commit or unstage them, then commit the files by hand")
        before = head(root)
        staged = []
        try:
            for rel, copy in clean:
                stored = _git(root, "hash-object", "-w", "--no-filters", "--", str(copy))
                blob = stored.stdout.strip()
                if stored.returncode != 0 or not blob:
                    raise EnvError("git hash-object failed: {}".format(_scrub(stored.stderr)))
                staged.append(rel)
                res = _git(root, "update-index", "--add", "--cacheinfo", "100644,{},{}".format(blob, rel))
                if res.returncode != 0:
                    raise EnvError("git update-index failed: {}".format(_scrub(res.stderr)))
            if not _has_staged(root):
                return result
            # No pathspec: `git commit -- <path>` would read the working tree again, not these blobs.
            _commit(root, message)
        except Exception:
            # Leave the index as it was found: entries left staged here would make the next
            # attempt refuse its own leftovers as "changes this workflow did not make".
            _unstage(root, staged, before)
            raise
        made = head(root)
        parent = _git(root, "rev-parse", "--verify", "-q", "{}^".format(made)).stdout.strip() if made else ""
        if made is None or made == before or (before is not None and parent != before):
            raise EnvError("the repository's history changed while the files were being committed")
        result["committed"] = True
    finally:
        shutil.rmtree(str(snapshot), ignore_errors=True)
    if _origin_url(root) is None:
        emit({"event": "activity", "message": "No origin remote, committed without pushing", "level": "info"})
        return result
    try:
        _adapter, account, token = SEAMS.github()
        _push(root, account, token, _current_branch(root), commit=made)
        result["pushed"] = True
    except DevteamError as exc:
        result["error"] = _scrub(exc.message)
    return result
