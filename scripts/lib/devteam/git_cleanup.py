"""``devteam git cleanup``: remove stale local branches, linked worktrees and merged remote branches (ADR-0084).

Without ``--apply`` it only previews. The preview lists what would be removed, what was skipped and why,
and a ``digest`` over the candidate set. The apply form is ``devteam git cleanup --apply --path P --digest D
[--branch B]... [--worktree W]... [--remote B]...``: it recomputes the preview, refuses with exit 2
(``details.reason: preview_stale``) when the digest differs, and acts only on selected items that are still
candidates. Each selected item is reported as ``done``, ``skipped`` or ``failed`` with a reason.

Reads go through ``git_read.run_git`` (ADR-0082). Writes go through :func:`run_git_write`, a separate runner
with its own allowlist that keeps ADR-0082's environment and fixed ``-c`` guards and adds an empty
``core.hooksPath``, so no repository hook runs. There is no git network call and no ``git push``: a remote
branch is deleted only through the connected GitHub integration.

ADR-0125 adds: a merged pull request at the same SHA needs no idle wait, long-lived and protected branches are
never candidates, and a worktree in use (``worktree_use``) is never removed.
"""

from __future__ import annotations

import datetime
import fnmatch
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import time

from . import autopilot, creds, docker, integrations, project, worktree_use
from .errors import DevteamError, EnvError, UsageError
from .integrations import http as integration_http
from . import git_read
from .git_read import Unavailable, clean, run_git

#: A worktree or branch whose last recorded move (reflog entry, else tip commit date) is more recent than this
#: is never offered (a fresh agent worktree's tip equals its base, so it looks merged).
IDLE_DAYS = 7
#: Unmerged branches whose last commit is older than this are counted on the banner, never offered.
OLD_DAYS = 90
PREVIEW_BUDGET = 100
WRITE_TIMEOUT = 60
WRITE_BUDGET = 240
MAX_SELECTED = 500
REMOTE = "origin"
#: Long-lived branch names that are never candidates, local or remote (with every ``release/`` branch).
PROTECTED_NAMES = frozenset(("main", "master", "trunk", "develop", "development", "dev", "staging", "stage",
                             "homolog", "production", "prod", "release", "beta"))
PROTECTED_LIST_MAX = 100

_DIGEST_RE = re.compile(r"^[0-9a-f]{64}$")
_UNSAFE_NAME = re.compile("[\x00-\x1f\x7f]")
_BRANCH_FORMAT = "%(refname)%1f%(objectname)%1f%(committerdate:unix)%1f%(worktreepath)"
_DEFAULT_BODY = {
    "available": False, "reason": None, "applied": False, "default_branch": None, "digest": None,
    "branches": [], "worktrees": [], "worktree_status": [], "remote": {"integration": False, "reason": None, "repository": None, "branches": []},
    "skipped": [], "unmerged_old": 0, "docker": {"checked": False, "reason": None},
    "idle_days": IDLE_DAYS, "old_days": OLD_DAYS, "results": [], "counts": {"done": 0, "skipped": 0, "failed": 0},
    "use": {"processes_checked": False}, "after_stack": [],
}


def is_canonical_git_cleanup(argv):
    """True when ``argv`` (the words after ``devteam``) is the literal form the ask rule matches (ADR-0032)."""
    return list(argv)[:3] == ["git", "cleanup", "--apply"]


# ── the write runner ─────────────────────────────────────────────────────────

def _safe_name(value):
    return isinstance(value, str) and bool(value) and not value.startswith("-") and not _UNSAFE_NAME.search(value)


def check_write_argv(args):
    """Raise ``ValueError`` unless ``args`` is one of the five write forms this module may run."""
    a = list(args)
    if len(a) == 4 and a[0] == "branch" and a[1] in ("-d", "-D") and a[2] == "--" and _safe_name(a[3]):
        return
    if (len(a) == 5 and a[:4] == ["branch", "-d", "-r", "--"] and _safe_name(a[4])
            and a[4].startswith(REMOTE + "/")):
        return
    if len(a) == 4 and a[:3] == ["worktree", "remove", "--"] and _safe_name(a[3]):
        return
    if a == ["worktree", "prune"]:
        return
    raise ValueError("git write not allowed: {!r}".format(a[:3]))


class WriteResult:
    def __init__(self, rc, err="", timed_out=False, missing=False, refused=None):
        self.rc = rc
        self.err = err
        self.timed_out = timed_out
        self.missing = missing
        self.refused = refused

    @property
    def ok(self):
        return self.rc == 0 and not self.timed_out


def run_git_write(args, cwd, *, timeout=WRITE_TIMEOUT, filters_for=None):
    """Run one allowlisted git write in ``cwd``; it never raises for a failed call.

    The argv carries ADR-0082's fixed ``-c`` guards and environment allowlist, plus
    ``-c core.hooksPath=<empty temporary directory>`` so ``reference-transaction`` and every other hook
    stays silent. Nothing here passes ``--force``.

    ``filters_for`` names a worktree whose clean/smudge/process filter drivers are switched off for the call
    (the read path does the same): ``git worktree remove`` runs ``git status`` inside that worktree, which
    would otherwise run a driver the repository's config names. A driver that cannot be switched off refuses
    the call (``filters_present``).
    """
    args = list(args)
    check_write_argv(args)
    exe = git_read._which("git", (cwd,))
    if exe is None:
        return WriteResult(127, missing=True)
    extra = []
    if filters_for is not None:
        try:
            extra = git_read._filter_flags(filters_for if os.path.isdir(filters_for) else cwd)
        except Unavailable as exc:
            return WriteResult(-1, timed_out=exc.reason == "timeout", refused=None if exc.reason == "timeout" else "filters_present")
    with tempfile.TemporaryDirectory() as hooks:
        argv = [exe, *git_read.GUARD_ARGV, *extra, "-c", "core.hooksPath=" + hooks, "-C", str(cwd), *args]
        if git_read.RECORD_ARGV is not None:
            git_read.RECORD_ARGV.append(list(argv))
        popen = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.PIPE,
                 "env": git_read._env()}
        if os.name != "nt":
            popen["start_new_session"] = True
        try:
            # nosemgrep: dangerous-subprocess-use-tainted-env-args -- an argv list with shell=False; check_write_argv bounds it
            proc = subprocess.Popen(argv, **popen)
        except OSError:
            return WriteResult(127, missing=True)
        try:
            _out, err = proc.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            git_read._kill(proc)
            try:
                proc.communicate(timeout=5)
            except (subprocess.TimeoutExpired, OSError):
                pass
            return WriteResult(-1, timed_out=True)
    return WriteResult(proc.returncode, (err or b"").decode("utf-8", "replace"))


def _failure(result):
    """``(reason, detail)`` for a failed write."""
    if result.refused:
        return result.refused, None
    if result.timed_out:
        return "timeout", None
    if result.missing:
        return "git_missing", None
    line = clean(next((ln.strip() for ln in result.err.splitlines() if ln.strip()), ""))[:200] or None
    text = result.err.lower()
    if "not fully merged" in text:
        return "not_fully_merged", line
    if "contains modified or untracked" in text or "uncommitted" in text:
        return "not_clean", line
    if "locked" in text:
        return "locked", line
    if "submodule" in text:
        return "has_submodules", line
    return "git_refused", line


# ── reading ──────────────────────────────────────────────────────────────────

def _iso(stamp):
    try:
        return datetime.datetime.fromtimestamp(int(stamp), datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    except (ValueError, OverflowError, OSError):
        return None


def _list_refs(workdir):
    """``{full refname: (sha, committer unix time, worktree path)}`` for local branches and origin's remote-tracking refs."""
    out = git_read._need(run_git(["for-each-ref", "--format=" + _BRANCH_FORMAT + "%00", "refs/heads",
                                  "refs/remotes/" + REMOTE], workdir))
    refs = {}
    for record in out.split("\0"):
        parts = record.lstrip("\n").split("\x1f")
        if len(parts) != 4 or not parts[0]:
            continue
        try:
            when = int(parts[2])
        except ValueError:
            when = 0
        refs[parts[0]] = (parts[1], when, parts[3])
    return refs


def _default_branch(workdir, refs):
    head = run_git(["symbolic-ref", "-q", "refs/remotes/{}/HEAD".format(REMOTE)], workdir)
    prefix = "refs/remotes/{}/".format(REMOTE)
    if head.timed_out:
        raise Unavailable("timeout")
    if head.rc == 0 and head.out.strip().startswith(prefix):
        name = head.out.strip()[len(prefix):]
        if name and ("refs/heads/" + name in refs or prefix + name in refs):
            return name
    for candidate in ("main", "master"):
        if "refs/heads/" + candidate in refs:
            return candidate
    return None


def _merged_refs(workdir, tips):
    """Full refnames that are an ancestor of any ref in ``tips``."""
    merged = set()
    for tip in tips:
        out = git_read._need(run_git(["for-each-ref", "--merged=" + tip, "--format=%(refname)%00", "refs/heads",
                                      "refs/remotes/" + REMOTE], workdir))
        merged.update(name.strip("\n") for name in out.split("\0") if name.strip("\n"))
    return merged


class Evidence:
    """Pull requests of the origin repository: the squash-merge proof for a branch, and the bases of open ones."""

    def __init__(self):
        self.source = None
        self.reason = None
        self.repository = None
        self.truncated = False
        self.link = None
        self.prs = []
        self.target = None
        self.open_bases = set()
        self.failed = False

    def match(self, branch, sha, default, *, same_repo=False):
        """The number of a merged pull request into ``default`` whose head is ``branch`` at ``sha``, else ``None``."""
        for pr in self.prs:
            if (pr["head"] == branch and pr.get("head_sha") == sha and pr.get("base") == clean(default)
                    and (pr.get("same_repo") or not same_repo)):
                return pr["number"]
        return None


def _fetch_prs(target, source, state):
    """The pull requests of ``state`` through ``source`` (``integration`` or ``gh``), or ``None`` / ``{"error": ...}``."""
    host, repo = target["host"], target["repo"]
    if source == "integration":
        if target["link"] is None:
            return None
        return git_read._prs_via_integration(target["link"], host, repo, state, git_read.MAX_PR_LIMIT, evidence=True)
    return git_read._prs_via_gh(host, repo, state, git_read.MAX_PR_LIMIT, evidence=True)


def read_open_bases(target, source):
    """The set of branch names that are the base of an open pull request, or ``None`` when that cannot be told.

    A truncated listing is unknown too: a base could be on the page that was cut off.
    """
    data = _fetch_prs(target, source, "open")
    if data is None or "error" in data or data["truncated"]:
        return None
    return {pr["base"] for pr in data["prs"] if pr.get("base")}


def _pr_evidence(root):
    found = Evidence()
    target = git_read.pr_target(root)
    found.link = target["link"]
    if target["reason"] is not None:
        found.reason = target["reason"]
        return found
    found.repository = target["repo"]
    found.target = target
    failure = None
    for source in ("integration", "gh"):
        data = _fetch_prs(target, source, "merged")
        if data is None:
            continue
        if "error" in data:
            failure = failure or data["error"]
            continue
        bases = read_open_bases(target, source)
        if bases is None:
            # Without the open pull requests there is no telling whether a branch is still a base, so no
            # pull request counts as proof (fail closed).
            failure = failure or "open_prs_unavailable"
            continue
        found.source, found.prs, found.truncated, found.open_bases = source, data["prs"], data["truncated"], bases
        return found
    found.reason = failure or "no_source"
    found.failed = failure is not None
    return found


# ── protected branches ───────────────────────────────────────────────────────

def _protected_via_gh(host, repo):
    """The protected-branch rows of ``repo`` through ``gh api``, or ``None`` when they cannot be read."""
    exe = git_read._which("gh")
    if exe is None:
        return None
    env = dict(os.environ)
    env.update({"GH_PROMPT_DISABLED": "1", "NO_COLOR": "1", "GH_NO_UPDATE_NOTIFIER": "1", "GH_SPINNER_DISABLED": "1"})
    argv = [exe, "api", "--method", "GET", "--hostname", host,
            "repos/{}/branches?protected=true&per_page={}".format(repo, PROTECTED_LIST_MAX)]
    deadline = git_read._DEADLINE[0]
    timeout = git_read.GH_TIMEOUT if deadline is None else max(1, min(git_read.GH_TIMEOUT, deadline - time.monotonic()))
    try:
        with tempfile.TemporaryDirectory() as neutral:
            # nosemgrep: dangerous-subprocess-use-tainted-env-args -- an argv list with shell=False; gh was found on PATH
            done = subprocess.run(argv, cwd=neutral, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                  stderr=subprocess.PIPE, timeout=timeout, check=False)
        return json.loads(done.stdout.decode("utf-8", "replace")) if done.returncode == 0 else None
    except (subprocess.TimeoutExpired, OSError, ValueError):
        return None


def _protected_list(target, source):
    """The names GitHub lists as protected, through the source that supplied the pull requests.

    An empty set when there is no source; ``None`` when the list cannot be read or may be cut off.
    """
    if source is None:
        return set()
    if source == "integration":
        try:
            adapter, values, token = integrations.ready("github", None)
            owner, name = target["repo"].split("/", 1)
            rows = adapter.protected_branches(values, token, owner, name)
        except Exception:  # noqa: BLE001 - any failure means the list is unknown (fail closed)
            return None
    else:
        rows = _protected_via_gh(target["host"], target["repo"])
    if not isinstance(rows, list) or len(rows) >= PROTECTED_LIST_MAX:
        return None
    if not all(isinstance(row, dict) and isinstance(row.get("name"), str) for row in rows):
        return None
    return {row["name"] for row in rows}


def _base_preference(root):
    """``(branch name or None, readable)`` of the ``worktree_base_branch`` preference."""
    try:
        value = autopilot._prefs(project.main_checkout(root)).get("worktree_base_branch")
    except (DevteamError, OSError):
        return None, False
    if not isinstance(value, str) or not value.strip():
        return None, True
    name = value.strip()
    for prefix in ("refs/heads/", REMOTE + "/"):
        if name.startswith(prefix):
            name = name[len(prefix):]
    return name, True


def _protection(name, base, listed):
    """``protected``, ``protection_unknown`` (``listed`` is ``None``) or ``None`` when ``name`` may be offered."""
    if name in PROTECTED_NAMES or name.startswith("release/") or name == base or (listed and name in listed):
        return "protected"
    return "protection_unknown" if listed is None else None


_REFLOG_WINDOW = 65536
_TZ_RE = re.compile(r"^[+-]\d{4}$")
#: Listing of the ignored files a worktree holds (informational only, never a blocker): how many paths are
#: returned, and the time one worktree's listing may spend.
IGNORED_LIST_MAX = 10
IGNORED_LIST_SECONDS = 10.0
_DIGITS = re.compile(rb"[0-9]+")


def _last_reflog_time(file):
    """Committer time (unix seconds) of the last entry of the reflog ``file``; ``None`` when it cannot be read.

    Only the tail of the file is read. The file's own mtime is never used: other tools touch reflog files
    without recording an entry.
    """
    try:
        with open(file, "rb") as handle:
            size = handle.seek(0, os.SEEK_END)
            start = max(0, size - _REFLOG_WINDOW)
            handle.seek(start)
            data = handle.read(_REFLOG_WINDOW)
    except (OSError, ValueError):
        return None
    data = data.rstrip(b"\n")
    if b"\n" not in data and start > 0:
        return None
    line = data.rsplit(b"\n", 1)[-1]
    head = line.split(b"\t", 1)[0].decode("utf-8", "replace")
    parts = head.rsplit(" ", 2)
    if len(parts) != 3 or not _TZ_RE.match(parts[2]) or not _DIGITS.fullmatch(parts[1].encode("utf-8", "replace")):
        return None
    try:
        stamp = int(parts[1])
    except ValueError:
        return None
    return stamp if stamp > 0 else None


def _tip_time(workdir, sha):
    """Committer time of ``sha`` through the guarded read runner; ``None`` when it cannot be read."""
    if not git_read.SHA_RE.fullmatch(sha or ""):
        return None
    result = run_git(["log", "-1", "--format=%ct", "--end-of-options", sha, "--"], workdir)
    if result.timed_out:
        raise Unavailable("timeout")
    text = result.out.strip()
    return int(text) if result.rc == 0 and text.isdigit() else None


def _admin_activity(path, head):
    """When the worktree was last active: the latest of its last reflog entry, its tip commit's date and the
    mtime of its admin ``HEAD`` / ``gitdir`` files (a creation proxy); ``None`` if none can be read.

    The ``index`` file is not consulted: git rewrites it on a plain status.
    """
    result = run_git(["rev-parse", "--git-dir"], path)
    if result.timed_out:
        raise Unavailable("timeout")
    if result.rc != 0:
        return None
    admin = os.path.join(path, result.out.strip())
    stamps = [_last_reflog_time(os.path.join(admin, "logs", "HEAD")), _tip_time(path, head)]
    for name in ("HEAD", "gitdir"):
        try:
            stamps.append(int(os.stat(os.path.join(admin, name)).st_mtime))
        except OSError:
            pass
    known = [stamp for stamp in stamps if stamp is not None]
    return max(known) if known else None


def _ref_activity(common, name, root=None, sha=None):
    """When a local branch last moved: its last reflog entry, else its tip commit's date; ``None`` if neither."""
    stamp = None
    if common:
        stamp = _last_reflog_time(os.path.join(common, "logs", "refs", "heads", name))
    return stamp if stamp is not None else _tip_time(root, sha) if root else None


_SECRET_PATTERNS = (".env*", "*.pem", "*.key", "id_*", "*.p12", "*.pfx", "credentials*", "*.sqlite", "*.db")
NESTED_SCAN_DIRS = 2000


def _secret_rank(rec):
    name = rec.rstrip("/").rsplit("/", 1)[-1].lower()
    return 0 if any(fnmatch.fnmatchcase(name, pattern) for pattern in _SECRET_PATTERNS) else 1


def _nested_repos(path, dirs, deadline):
    """``(paths, complete)``: ignored directories among ``dirs`` that hold a nested ``.git``, found by a walk
    bounded by :data:`NESTED_SCAN_DIRS` directories and ``deadline``; ``complete`` is false when it was cut."""
    found, seen = [], 0
    for rel in dirs:
        top = os.path.join(path, rel)
        if os.path.islink(top.rstrip("/")):
            continue
        for here, names, files in os.walk(top, followlinks=False):
            seen += 1
            if seen > NESTED_SCAN_DIRS or time.monotonic() >= deadline:
                return found, False
            if ".git" in names or ".git" in files:
                found.append(os.path.relpath(here, path).replace(os.sep, "/") + "/")
                names[:] = []
                continue
            names[:] = [n for n in names if not os.path.islink(os.path.join(here, n))]
    return found, True


def _ignored_listing(path):
    """``(listed, count, truncated, nested)`` for the git-ignored entries in ``path``.

    Informational: ignored files never block removing a worktree. ``listed`` holds up to IGNORED_LIST_MAX
    relative paths, secret-looking names first (git's order within each group). A directory that git collapses
    counts as one entry. ``nested`` lists up to IGNORED_LIST_MAX ignored directories that contain a ``.git``.
    A listing that timed out, was cut, or cannot be read reports what was found with ``truncated`` true.
    """
    started = time.monotonic()
    deadline = started + IGNORED_LIST_SECONDS
    result = run_git(["status", "--porcelain=v2", "-z", "--ignored=matching", "--untracked-files=normal"], path,
                     timeout=min(git_read.STATUS_TIMEOUT, IGNORED_LIST_SECONDS), worktree=True)
    if result.timed_out or not result.ok:
        return [], 0, True, []
    found = [rec[2:] for rec in result.out.split("\0") if rec.startswith("! ")]
    truncated = bool(result.truncated) or time.monotonic() >= deadline
    nested, complete = _nested_repos(path, [rec for rec in found if rec.endswith("/")], deadline)
    ordered = sorted(found, key=_secret_rank)
    return ([clean(p) for p in ordered[:IGNORED_LIST_MAX]], len(found), truncated or not complete,
            [clean(p) for p in nested[:IGNORED_LIST_MAX]])


def _running_stacks(deadline):
    """``({normalized working dir: [project names]}, info)`` of running compose containers, or ``(None, info)``
    when that cannot be told.

    An engine that is not there (Docker missing, daemon down, no permission) means nothing of ours runs, so
    the check degrades to "not running" and ``info`` says it did not run. An engine that timed out, or a
    listing that failed, is unknown, which is not the same as "not running".
    """
    engine = docker.probe(deadline=deadline)
    if not engine.available:
        if engine.reason == "timeout":
            return None, {"checked": False, "reason": "timeout"}
        return {}, {"checked": False, "reason": engine.reason}
    try:
        rows = docker.list_containers(deadline=deadline, pin=engine.pin)
    except DevteamError:
        return None, {"checked": False, "reason": "list_failed"}
    running = {}
    for row in rows:
        if row.get("state") == "running" and row.get("wd_norm"):
            running.setdefault(row["wd_norm"], set()).add(row["project"])
    return {k: sorted(v) for k, v in running.items()}, {"checked": True, "reason": None}


# ── the plan ─────────────────────────────────────────────────────────────────

class Plan:
    def __init__(self):
        self.root = None
        self.body = None
        self.branches = {}
        self.worktrees = {}
        self.remote = {}
        self.repository = None
        self.source = None
        self.target = None
        self.open_bases = set()
        self.open_prs_failed = False
        self.entries = []
        self.base_preference = None


def _digest(plan):
    material = {
        "default": plan.body["default_branch"],
        "branches": sorted([b["name"], b["sha"], b["worktree"]] for b in plan.body["branches"]),
        "worktrees": sorted([k, w["reason"], w["branch"], w["head"], w.get("ignored", [0, False])]
                      for k, w in plan.worktrees.items()),
        "remote": sorted([r["name"], r["sha"], r["pr"]] for r in plan.body["remote"]["branches"] if r["deletable"]),
    }
    return hashlib.sha256(json.dumps(material, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


def _skip(body, kind, name, reason, detail=None):
    body["skipped"].append({"kind": kind, "name": clean(name), "reason": reason, "detail": detail})


def build_plan(args):
    """Compute the preview. Raises :class:`Unavailable` (git missing, a timeout) or ``UsageError``."""
    git_read.git_version()
    ctx = git_read._open(args, with_worktree=False)
    body = json.loads(json.dumps(_DEFAULT_BODY))
    plan = Plan()
    plan.root, plan.body = ctx.root, body
    refs = _list_refs(ctx.root)
    default = _default_branch(ctx.root, refs)
    if default is None:
        body["reason"] = "no_default_branch"
        return plan
    body.update({"available": True, "default_branch": clean(default)})
    tips = [ref for ref in ("refs/heads/" + default, "refs/remotes/{}/{}".format(REMOTE, default)) if ref in refs]
    merged = _merged_refs(ctx.root, tips)
    now = time.time()
    local = {ref[len("refs/heads/"):]: info for ref, info in refs.items() if ref.startswith("refs/heads/")}
    prefix = "refs/remotes/{}/".format(REMOTE)
    remote = {ref[len(prefix):]: info for ref, info in refs.items()
              if ref.startswith(prefix) and ref[len(prefix):] not in ("HEAD", default)}
    evidence = _pr_evidence(ctx.root)
    plan.repository = evidence.repository
    plan.source = evidence.source
    plan.target = evidence.target
    plan.open_bases = set(evidence.open_bases)
    plan.open_prs_failed = evidence.failed
    plan.base_preference, readable = _base_preference(ctx.root)
    listed = _protected_list(evidence.target, evidence.source) if readable else None
    common = git_read._common_dir(ctx.root)

    def stale(name, sha):
        """``(reason, pr number)`` when the local branch is stale, else ``(None, None)``."""
        number = evidence.match(name, sha, default)
        if "refs/heads/" + name in merged:
            return "merged", number
        return ("pr_merged", number) if number is not None else (None, None)

    # local branches
    deferred = []

    def blocker(name, sha, reason, number):
        """Why a stale branch is not offered, else ``None``. A merged pull request at ``sha`` needs no idle
        wait; ancestry alone does."""
        if not docker.safe_branch(name):
            return "unsafe_name"
        protection = _protection(name, plan.base_preference, listed)
        if protection is not None:
            return protection
        if reason == "merged" and evidence.failed:
            return "open_prs_unavailable"
        if name in evidence.open_bases:
            return "open_pr_base"
        if number is None:
            activity = _ref_activity(common, name, ctx.root, sha)
            if activity is None:
                return "activity_unknown"
            if now - activity < IDLE_DAYS * 86400:
                return "recent_activity"
        return None

    def offer(name, sha, when, reason, number):
        """Apply the branch rules; return the offered branch's entry, or ``None`` after recording the skip."""
        why = blocker(name, sha, reason, number)
        if why is not None:
            _skip(body, "branch", name, why)
            return None
        entry = {"name": clean(name), "sha": sha, "committed_at": _iso(when), "reason": reason, "pr": number,
                 "worktree": None}
        body["branches"].append(entry)
        plan.branches[name] = (sha, number, None)
        return entry

    def leaves_with(branch):
        """Whether ``branch`` would be offered once its worktree can be removed."""
        if branch not in local or branch == default:
            return False
        sha = local[branch][0]
        reason, number = stale(branch, sha)
        return reason is not None and blocker(branch, sha, reason, number) is None

    for name in sorted(local):
        sha, when, checked_out = local[name]
        if name == default:
            continue
        reason, number = stale(name, sha)
        if reason is None:
            if now - when >= OLD_DAYS * 86400:
                body["unmerged_old"] += 1
            continue
        # Checked here too, so a protected branch in a checkout reads `protected`, not `checked_out`.
        protection = _protection(name, plan.base_preference, listed) if docker.safe_branch(name) else "unsafe_name"
        if protection is not None:
            _skip(body, "branch", name, protection)
        elif checked_out:
            deferred.append((name, sha, when, reason, number, checked_out))
        else:
            offer(name, sha, when, reason, number)

    # worktrees
    _plan_worktrees(plan, ctx, now, lambda branch, head: evidence.match(branch, head, default), leaves_with,
                    lambda branch: "protected" if branch == default
                    else _protection(branch, plan.base_preference, listed))

    # a branch checked out in a worktree that is itself offered leaves with it; any other checkout keeps it
    for name, sha, when, reason, number, checked_out in deferred:
        real = os.path.realpath(checked_out)
        entry = plan.worktrees.get(real)
        if entry is None or entry["reason"] != "stale" or entry["branch"] != name:
            _skip(body, "branch", name, "checked_out", clean(checked_out))
            continue
        offered = offer(name, sha, when, reason, number)
        if offered is not None:
            plan.branches[name] = (sha, number, real)
            offered["worktree"] = entry["path"]
    body["branches"].sort(key=lambda b: b["name"])
    for item in body["worktrees"]:
        item["keeps_branch"] = bool(item["branch"]) and item["branch"] not in plan.branches
    _worktree_status(plan, ctx, stale)

    # remote branches
    section = body["remote"]
    section["repository"] = evidence.repository
    section["integration"] = evidence.source == "integration"
    if evidence.link is None:
        section["reason"] = "no_integration"
    elif evidence.source is None:
        section["reason"] = evidence.reason or "prs_unavailable"
    elif evidence.source != "integration":
        section["reason"] = "integration_unavailable"
    elif evidence.truncated:
        section["reason"] = "pr_list_truncated"
    for name in sorted(remote):
        sha = remote[name][0]
        number = evidence.match(name, sha, default, same_repo=True) if evidence.source == "integration" else None
        candidate = number is not None or prefix + name in merged
        protection = _protection(name, plan.base_preference, listed) if candidate else None
        if candidate and not docker.safe_branch(name):
            protection = "unsafe_name"
        if protection is not None:
            _skip(body, "remote", name, protection)
        elif candidate and name in evidence.open_bases:
            _skip(body, "remote", name, "open_pr_base")
        elif number is not None:
            section["branches"].append({"name": clean(name), "sha": sha, "pr": number, "deletable": True, "reason": None})
            plan.remote[name] = (sha, number)
        elif prefix + name in merged:
            section["branches"].append({"name": clean(name), "sha": sha, "pr": None, "deletable": False,
                                        "reason": section["reason"] or "no_merged_pr"})
    body["digest"] = _digest(plan)
    return plan


def _plan_worktrees(plan, ctx, now, merged_pr, leaves_with, protection):
    body = plan.body
    entries = git_read.list_worktrees(ctx.root)
    plan.entries = entries
    here = os.path.realpath(ctx.root)
    running, docker_info = None, None
    pending = []
    for entry in entries:
        if entry["main"] or entry["bare"]:
            continue
        path = entry["path"]
        real = os.path.realpath(path)
        if real == here:
            _skip(body, "worktree", path, "current")
            continue
        if not docker.safe_path(path) or (entry["branch"] and not docker.safe_branch(entry["branch"])):
            _skip(body, "worktree", path, "unsafe_name")
            continue
        if entry["locked"]:
            _skip(body, "worktree", path, "locked", entry["locked_reason"])
            continue
        if entry["prunable"]:
            plan.worktrees[real] = {"reason": "prunable", "branch": entry["branch"], "head": entry["head"],
                                    "path": clean(path)}
            body["worktrees"].append({"path": clean(path), "display_path": clean(git_read._display(path, ctx.root)),
                                      "branch": clean(entry["branch"]), "head": entry["head"], "reason": "prunable", "pr": None,
                                      "keeps_branch": False, "ignored_files": [], "ignored_count": 0,
                                      "ignored_truncated": False, "ignored_nested_repos": []})
            continue
        pending.append((entry, path, real))
    clean_ones = []
    for entry, path, real in pending:
        if git_read._common_dir(path) != ctx.common:
            _skip(body, "worktree", path, "foreign")
            continue
        if not entry["branch"] or entry["detached"]:
            _skip(body, "worktree", path, "no_branch")
            continue
        # A worktree of a long-lived branch is kept, by the rule that keeps the branch itself.
        guarded = protection(entry["branch"])
        if guarded is not None:
            _skip(body, "worktree", path, guarded)
            continue
        try:
            status = git_read._status_raw(path)
        except Unavailable as exc:
            if exc.reason == "timeout":
                raise
            _skip(body, "worktree", path, "status_unavailable")
            continue
        if any(status[k] for k in ("staged", "unstaged", "untracked", "conflicted")):
            _skip(body, "worktree", path, "dirty")
            continue
        clean_ones.append((entry, path, real))
    used, checked = worktree_use.inspect(ctx.root, [real for _e, _p, real in clean_ones], git_read._DEADLINE[0])
    body["use"] = {"processes_checked": checked}
    for entry, path, real in clean_ones:
        branch = entry["branch"]
        if real in used:
            _skip(body, "worktree", path, *used[real])
            continue
        number = merged_pr(branch, entry["head"])
        # Without the process check there is no telling that nothing runs there, so the wait stays.
        waived = number is not None and checked
        if not waived:
            activity = _admin_activity(path, entry["head"])
            if activity is None:
                _skip(body, "worktree", path, "activity_unknown")
                continue
            if now - activity < IDLE_DAYS * 86400:
                _skip(body, "worktree", path, "recent_activity")
                continue
        if running is None:
            running, docker_info = _running_stacks(git_read._DEADLINE[0])
            body["docker"] = docker_info
        if running is None:
            _skip(body, "worktree", path, "docker_unchecked", docker_info["reason"])
            continue
        norm_path = docker.norm(real)
        names = sorted({p for wd, ps in running.items()
                        if wd == norm_path or docker.within(wd, norm_path) for p in ps})
        listed, count, truncated, nested = _ignored_listing(path)
        item = {"path": clean(path), "display_path": clean(git_read._display(path, ctx.root)),
                "branch": clean(branch), "head": entry["head"], "reason": "stale", "pr": number, "keeps_branch": True,
                "ignored_files": listed, "ignored_count": count, "ignored_truncated": truncated,
                "ignored_nested_repos": nested}
        if names:
            _skip(body, "worktree", path, "docker_stack_running", ", ".join(names))
            item.update({"stacks": [clean(n) for n in names], "keeps_branch": not leaves_with(branch)})
            body["after_stack"].append(item)
            continue
        plan.worktrees[real] = {"reason": "stale", "branch": branch, "head": entry["head"], "path": clean(path),
                                "ignored": [count, truncated], "waived": waived}
        body["worktrees"].append(item)


def _worktree_status(plan, ctx, stale):
    """``body["worktree_status"]``: one entry per linked worktree, whether or not it is offered.

    ``merged`` is the cleanup's own criterion for the worktree's branch, independent of idleness and dirt.
    """
    body = plan.body
    offered = {w["path"] for w in body["worktrees"]}
    why = {s["name"]: (s["reason"], s["detail"]) for s in body["skipped"] if s["kind"] == "worktree"}
    for entry in plan.entries:
        if entry["main"] or entry["bare"]:
            continue
        path, branch = clean(entry["path"]), entry["branch"]
        merged, number = (None, None)
        if branch and not entry["detached"]:
            merged, number = stale(branch, entry["head"])
        eligible = path in offered
        reason, detail = (None, None) if eligible else why.get(path, (None, None))
        body["worktree_status"].append({
            "path": path, "display_path": clean(git_read._display(entry["path"], ctx.root)),
            "branch": clean(branch) if branch and not entry["detached"] else None, "merged": merged, "pr": number,
            "eligible": eligible, "reason": reason, "detail": detail})


# ── apply ────────────────────────────────────────────────────────────────────

def _result(body, kind, name, status, reason=None, detail=None):
    body["results"].append({"kind": kind, "name": clean(name), "status": status, "reason": reason, "detail": detail})
    body["counts"][status] += 1


def _tip(root, ref):
    result = run_git(["rev-parse", "--verify", "--quiet", "--end-of-options", ref + "^{commit}"], root)
    if result.timed_out:
        raise Unavailable("timeout")
    text = result.out.strip()
    return text if result.rc == 0 and git_read.SHA_RE.fullmatch(text) else None


def _deadline_left(started):
    return WRITE_BUDGET - (time.monotonic() - started)


def _selected(values, label):
    if not isinstance(values, list):
        return []
    if any(not isinstance(v, str) or not v for v in values):
        raise UsageError("{} must be a non-empty name".format(label))
    return list(dict.fromkeys(values))


def _recheck_open_bases(plan):
    """The open-pull-request bases read again right before a write: a set, or ``None`` when that failed.

    A plan whose preview could not read them is unknown too, never an empty set. A plan with no pull-request
    source at all has nothing to compare against.
    """
    if plan.open_prs_failed:
        return None
    if plan.source is None:
        return set()
    return read_open_bases(plan.target, plan.source)


def _recheck_use(plan, real, started):
    """``(reason, detail)`` when the worktree may no longer be removed, read right before the removal."""
    used, checked = worktree_use.inspect(plan.root, [real], time.monotonic() + _deadline_left(started))
    if real in used:
        return used[real]
    item = plan.worktrees[real]
    if item["waived"] and not checked:
        activity = _admin_activity(real, item["head"])
        if activity is None:
            return "activity_unknown", None
        if time.time() - activity < IDLE_DAYS * 86400:
            return "recent_activity", None
    return None


def _windows():
    return os.name == "nt"


#: Waits between the attempts to give a probed folder its name back.
_RESTORE_DELAYS = (0.1, 0.25, 0.5, 1.0, 2.0)


def _probe_held(real):
    """``(status, reason, detail)`` when something holds the folder ``real`` open, else ``None``.

    Windows only: ``git worktree remove`` on a held folder deletes what it can, the ``.git`` link included, and
    then fails. Windows refuses to rename a folder while anything below it is open or is a process's current
    directory, so renaming it away and back finds that out without changing it.
    """
    probe = "{}.devteam-probe-{}".format(real, os.urandom(3).hex())
    try:
        os.rename(real, probe)
    except PermissionError:
        return "skipped", "in_use", None
    except OSError as exc:
        return "skipped", "use_unknown", clean(exc.strerror or "")[:200] or None
    try:
        for delay in _RESTORE_DELAYS + (None,):
            try:
                os.rename(probe, real)
                return None
            except OSError:
                if delay is not None:
                    time.sleep(delay)
    except BaseException:
        # An interrupt during the retries must not leave the folder under the probe name without a word.
        try:
            os.rename(probe, real)
        except OSError:
            sys.stderr.write("git cleanup was interrupted: the folder is at {}; rename it back to {}\n".format(probe, real))
        raise
    return "failed", "restore_failed", "the folder is now at {}; rename it back to {}".format(probe, real)


def _apply_worktrees(plan, selected, body, started):
    """Remove the selected worktrees; returns the real paths removed (a prune counts too)."""
    removed = set()
    prunable = {k for k, w in plan.worktrees.items() if w["reason"] == "prunable"}
    wanted_prunable = []
    listed, read = None, False
    for given in selected:
        if _UNSAFE_NAME.search(given):
            _result(body, "worktree", given, "failed", "unsafe_name")
            continue
        if not os.path.isabs(given):
            _result(body, "worktree", given, "skipped", "not_absolute")
            continue
        real = os.path.realpath(given)
        if real not in plan.worktrees:
            _result(body, "worktree", given, "skipped", "not_in_preview")
        elif real in prunable:
            wanted_prunable.append((given, real))
        elif _deadline_left(started) <= 0:
            _result(body, "worktree", given, "skipped", "timeout")
        else:
            if not read:   # once, before the first worktree removal
                listed, read = _protected_list(plan.target, plan.source), True
            guarded = _protection(plan.worktrees[real]["branch"], plan.base_preference, listed)
            blocked = (guarded, None) if guarded else _recheck_use(plan, real, started)
            if blocked is not None:
                _result(body, "worktree", given, "skipped", *blocked)
                continue
            held = _probe_held(real) if _windows() else None
            if held is not None:
                _result(body, "worktree", given, *held)
                continue
            done = run_git_write(["worktree", "remove", "--", real], plan.root, filters_for=real)
            if done.ok:
                removed.add(real)
                _result(body, "worktree", given, "done")
            else:
                reason, detail = _failure(done)
                if os.path.isdir(real) and not os.path.lexists(os.path.join(real, ".git")):
                    reason, detail = "partially_removed", real
                _result(body, "worktree", given, "failed", reason, detail)
    if not wanted_prunable:
        return removed
    # `git worktree prune` has no path filter: it removes every prunable entry, so the selection must cover them all.
    if {real for _given, real in wanted_prunable} != prunable:
        for given, _real in wanted_prunable:
            _result(body, "worktree", given, "skipped", "prune_is_all_or_nothing")
        return removed
    done = run_git_write(["worktree", "prune"], plan.root)
    for given, _real in wanted_prunable:
        if done.ok:
            removed.add(_real)
            _result(body, "worktree", given, "done", "pruned")
        else:
            reason, detail = _failure(done)
            _result(body, "worktree", given, "failed", reason, detail)
    return removed


def _apply_branches(plan, selected, body, started, removed):
    wanted = any(n in plan.branches for n in selected)
    open_bases = _recheck_open_bases(plan) if wanted else set()
    listed = _protected_list(plan.target, plan.source) if wanted else set()
    for name in selected:
        if _UNSAFE_NAME.search(name):
            _result(body, "branch", name, "failed", "unsafe_name")
            continue
        if name not in plan.branches:
            _result(body, "branch", name, "skipped", "not_in_preview")
            continue
        sha, number, worktree = plan.branches[name]
        if worktree is not None and worktree not in removed:
            _result(body, "branch", name, "skipped", "checked_out")
            continue
        if _deadline_left(started) <= 0:
            _result(body, "branch", name, "skipped", "timeout")
            continue
        if open_bases is None:
            _result(body, "branch", name, "skipped", "open_prs_unavailable")
            continue
        if name in open_bases:
            _result(body, "branch", name, "skipped", "open_pr_base")
            continue
        protection = _protection(name, plan.base_preference, listed)
        if protection is not None:
            _result(body, "branch", name, "skipped", protection)
            continue
        if _tip(plan.root, "refs/heads/" + name) != sha:
            _result(body, "branch", name, "skipped", "branch_moved")
            continue
        # `-D` only with a merged pull request as proof, and the tip was just checked against it.
        done = run_git_write(["branch", "-D" if number is not None else "-d", "--", name], plan.root)
        if done.ok:
            _result(body, "branch", name, "done")
        else:
            why, detail = _failure(done)
            _result(body, "branch", name, "failed", why, detail)


def _apply_remote(plan, selected, body, started):
    if not selected:
        return
    adapter = values = token = None
    owner = repo_name = None
    open_bases = _recheck_open_bases(plan) if any(n in plan.remote for n in selected) else set()
    for name in selected:
        if _UNSAFE_NAME.search(name):
            _result(body, "remote", name, "failed", "unsafe_name")
            continue
        if name not in plan.remote:
            _result(body, "remote", name, "skipped", "not_in_preview")
            continue
        if _deadline_left(started) <= 0:
            _result(body, "remote", name, "skipped", "timeout")
            continue
        sha, _number = plan.remote[name]
        if open_bases is None:
            _result(body, "remote", name, "skipped", "open_prs_unavailable")
            continue
        if name in open_bases:
            _result(body, "remote", name, "skipped", "open_pr_base")
            continue
        if adapter is None:
            try:
                adapter, values, token = integrations.ready("github", None)
                owner, repo_name = plan.repository.split("/", 1)
            except (UsageError, EnvError, AttributeError, ValueError):
                _result(body, "remote", name, "failed", "integration_not_ready")
                adapter = None
                continue
        _delete_remote(plan, adapter, values, token, owner, repo_name, name, sha, body)


def _audit_remote(plan, name, sha, outcome, http_status=None):
    """One line per remote delete attempt in the global audit log (ADR-0010, ADR-0031); never the token."""
    detail = {"repository": plan.repository, "branch": clean(name), "sha": sha}
    if http_status is not None:
        detail["http_status"] = http_status
    try:
        creds.audit(None, "git-cleanup-remote-delete", integrations.token_key("github"), outcome=outcome, detail=detail)
    except OSError:
        pass


def _delete_remote(plan, adapter, values, token, owner, repo_name, name, sha, body):
    try:
        info = adapter.get_branch(values, token, owner, repo_name, name)
    except integration_http.FetchError as exc:
        if exc.http_status == 404:
            _audit_remote(plan, name, sha, "refused", 404)
            _result(body, "remote", name, "skipped", "already_gone")
            _drop_tracking_ref(plan, name)
            return
        _audit_remote(plan, name, sha, "failed", exc.http_status)
        _result(body, "remote", name, "failed", _fetch_reason(exc))
        return
    except UsageError:
        _audit_remote(plan, name, sha, "refused")
        _result(body, "remote", name, "skipped", "unsafe_name")
        return
    commit = info.get("commit") if isinstance(info, dict) else None
    if not isinstance(info, dict) or info.get("protected") is not False:
        _audit_remote(plan, name, sha, "refused")
        _result(body, "remote", name, "skipped", "protected" if isinstance(info, dict) and info.get("protected") else "protection_unknown")
        return
    if not isinstance(commit, dict) or commit.get("sha") != sha:
        _audit_remote(plan, name, sha, "refused")
        _result(body, "remote", name, "skipped", "remote_tip_moved")
        return
    try:
        adapter.delete_branch(values, token, owner, repo_name, name)
    except integration_http.FetchError as exc:
        if exc.http_status == 404:
            _audit_remote(plan, name, sha, "refused", 404)
            _result(body, "remote", name, "skipped", "already_gone")
            _drop_tracking_ref(plan, name)
        else:
            _audit_remote(plan, name, sha, "failed", exc.http_status)
            _result(body, "remote", name, "failed", _fetch_reason(exc))
        return
    except UsageError:
        _audit_remote(plan, name, sha, "refused")
        _result(body, "remote", name, "skipped", "unsafe_name")
        return
    _audit_remote(plan, name, sha, "ok")
    kept = _drop_tracking_ref(plan, name)
    _result(body, "remote", name, "done", None if kept else "tracking_ref_not_removed")


def _drop_tracking_ref(plan, name):
    done = run_git_write(["branch", "-d", "-r", "--", "{}/{}".format(REMOTE, name)], plan.root)
    return done.ok


def _fetch_reason(exc):
    if exc.http_status == 403:
        return "forbidden"
    if exc.http_status == 422:
        return "refused_by_server"
    return exc.state


# ── the command ──────────────────────────────────────────────────────────────

def cmd_cleanup(args, emitter):
    apply = bool(args.apply)
    if apply:
        if not is_canonical_git_cleanup(getattr(args, "raw_argv", None) or []):
            raise UsageError(
                "a git cleanup write must be written as `devteam git cleanup --apply ...`",
                hint="devteam git cleanup --apply --path <dir> --digest <digest> [--branch B] [--worktree W] [--remote B]",
                details={"reason": "non_canonical"},
            )
        if not isinstance(args.digest, str) or _DIGEST_RE.fullmatch(args.digest) is None:
            raise UsageError("`git cleanup --apply` needs --digest <digest> from the preview",
                             hint="Run `devteam git cleanup --path <dir> --json` first.", details={"reason": "digest_required"})
        branches = _selected(args.branch, "--branch")
        worktrees = _selected(args.worktree, "--worktree")
        remotes = _selected(args.remote, "--remote")
        if not (branches or worktrees or remotes):
            raise UsageError("nothing selected: pass at least one --branch, --worktree or --remote from the preview",
                             details={"reason": "nothing_selected"})
        if len(branches) + len(worktrees) + len(remotes) > MAX_SELECTED:
            raise UsageError("too many items selected (at most {})".format(MAX_SELECTED))
    elif args.digest or args.branch or args.worktree or args.remote:
        raise UsageError("--digest, --branch, --worktree and --remote are for `--apply`")
    git_read._DEADLINE[0] = time.monotonic() + PREVIEW_BUDGET
    try:
        plan = build_plan(args)
    except Unavailable as exc:
        body = json.loads(json.dumps(_DEFAULT_BODY))
        body["reason"] = exc.reason
        if apply:
            raise EnvError("git cleanup is unavailable: {}".format(exc.reason), details={"reason": exc.reason}) from None
        return body, "git cleanup unavailable: {}".format(exc.reason)
    finally:
        git_read._DEADLINE[0] = None
    body = plan.body
    if not body["available"]:
        if apply:
            raise EnvError("git cleanup is unavailable: {}".format(body["reason"]), details={"reason": body["reason"]})
        return body, "git cleanup unavailable: {}".format(body["reason"])
    if not apply:
        return body, _human(body)
    if plan.body["digest"] != args.digest:
        raise UsageError("the repository changed since the preview; nothing was removed",
                         hint="Preview again and review the new list.", details={"reason": "preview_stale"})
    body["applied"] = True
    started = time.monotonic()
    removed = _apply_worktrees(plan, worktrees, body, started)
    _apply_branches(plan, branches, body, started, removed)
    _apply_remote(plan, remotes, body, started)
    counts = body["counts"]
    lines = ["{} done, {} skipped, {} failed".format(counts["done"], counts["skipped"], counts["failed"])]
    lines += ["{} {}: {} ({})".format(r["kind"], r["name"], r["reason"], r["detail"]) for r in body["results"]
              if r["reason"] in ("partially_removed", "restore_failed")]
    return body, "\n".join(lines)


def _plain(text):
    """``text`` safe for one line of preview: tabs and newlines escaped, other control characters dropped."""
    return clean(text.replace("\\", "\\\\").replace("\t", "\\t").replace("\n", "\\n").replace("\r", "\\r"))


def _ignored_note(item):
    """The "what will be deleted with it" suffix of a worktree line in the text preview."""
    count, listed = item.get("ignored_count", 0), item.get("ignored_files", [])
    if not count:
        return ("; ignored files could not be listed; any present will be deleted"
                if item.get("ignored_truncated") else "")
    note = "; including {}{} ignored files (e.g. {})".format(
        count, "+" if item.get("ignored_truncated") else "", ", ".join(_plain(p) for p in listed[:3]))
    nested = item.get("ignored_nested_repos", [])
    if nested:
        note += "; nested repositories: " + ", ".join(_plain(p) for p in nested[:3])
    return note


def _human(body):
    lines = ["default branch: {}".format(body["default_branch"])]
    lines += ["branch   {}  ({})".format(b["name"], b["reason"]) for b in body["branches"]]
    lines += ["worktree {}  ({}){}".format(w["display_path"], w["reason"], _ignored_note(w)) for w in body["worktrees"]]
    lines += ["after    {}  (stack running: {}){}".format(
        w["display_path"], ", ".join(w["stacks"]), _ignored_note(w)) for w in body["after_stack"]]
    lines += ["remote   {}{}".format(r["name"], "" if r["deletable"] else "  (read-only: {})".format(r["reason"]))
              for r in body["remote"]["branches"]]
    lines += ["skipped  {} {}: {}".format(s["kind"], s["name"], s["reason"]) for s in body["skipped"]]
    if body["unmerged_old"]:
        lines.append("{} unmerged branch(es) older than {} days are left alone".format(body["unmerged_old"], OLD_DAYS))
    if len(lines) == 1:
        lines.append("nothing to clean up")
    return "\n".join(lines)
