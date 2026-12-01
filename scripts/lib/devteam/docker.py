"""``devteam docker``: which compose stacks belong to which bound checkout, and what to do about them (ADR-0081).

One answer for the terminal, the chat flows, the session-start hint and the desktop app. A stack is
attributed to a bound checkout by its ``com.docker.compose.project.working_dir`` label compared with the
registry, never by project name; whatever cannot be attributed is neither listed nor touched, and an
orphan is only ever declared when every check says so (fail closed).

Every engine call goes through :func:`run`: an argv list, no shell, a timeout, an environment override.
A test substitutes a fake ``docker`` executable earlier on ``PATH``. Reads use named template fields only
(never ``{{json .}}``, ``Config.Env``, ``Command``, mounts or ``Health.Log``); the row formats below are
tab-separated, in this field order:

* ``ps``      ID, Names, State, Status, Ports, project, working_dir, service, config_files (labels)
* ``inspect`` Id, State.Status, State.StartedAt, State.Health.Status (empty when there is no health check)
* ``network ls`` / ``volume ls``  ID or Name, project label
"""

from __future__ import annotations

import calendar
import errno
import hashlib
import ipaddress
import json
import ntpath
import os
import re
import shutil
import signal
import socket
import subprocess
import time
from pathlib import PurePosixPath, PureWindowsPath
from urllib.parse import urlsplit

from . import prefs, project, registry, tasks, versions
from .errors import ConflictError, DevteamError, EnvError, UsageError

DEFAULT_TIMEOUT = 20
HINT_DEADLINE = 2.0
DOWN_TIMEOUT = 180
DF_TIMEOUT = 60
TAIL_DEFAULT = 200
TAIL_MAX = 2000
LINE_LIMIT = 2000

LABEL_PROJECT = "com.docker.compose.project"
LABEL_WORKDIR = "com.docker.compose.project.working_dir"
LABEL_SERVICE = "com.docker.compose.service"
LABEL_CONFIG = "com.docker.compose.project.config_files"

SERVICE_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9._-]*$")
PROJECT_RE = re.compile(r"^[a-z0-9][a-z0-9_-]*$")
_GO_DURATION = re.compile(r"^(?:\d+(?:\.\d+)?(?:ns|us|µs|ms|s|m|h))+$")
_RFC3339 = re.compile(r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?(?:Z|[+-]\d\d:\d\d)$")
_ERROR_LINE = re.compile(r"(?i)\b(error|err|fatal|panic|exception|traceback|critical)\b")
_PEM_BEGIN = re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")
_PEM_END = re.compile(r"-----END [A-Z ]*PRIVATE KEY-----")
_KEY_VALUE = re.compile(
    r"(?i)([A-Za-z0-9_.-]*(?:PASSWORD|TOKEN|SECRET|KEY|CREDENTIAL)[A-Za-z0-9_.-]*[\"']?\s*[=:]\s*)"
    r"(\"[^\"]*\"|'[^']*'|[^\s,;&]+)"
)

COMPOSE_FILES = ("compose.yaml", "compose.yml", "docker-compose.yml", "docker-compose.yaml")
OVERRIDE_FILE = "docker-compose.override.yml"
WORKTREE_FILE = "docker-compose.worktree.yml"

PS_FORMAT = "\t".join(
    [
        "{{.ID}}", "{{.Names}}", "{{.State}}", "{{.Status}}", "{{.Ports}}",
        '{{.Label "%s"}}' % LABEL_PROJECT, '{{.Label "%s"}}' % LABEL_WORKDIR,
        '{{.Label "%s"}}' % LABEL_SERVICE, '{{.Label "%s"}}' % LABEL_CONFIG,
    ]
)
INSPECT_FORMAT = "{{.Id}}\t{{.State.Status}}\t{{.State.StartedAt}}\t{{if .State.Health}}{{.State.Health.Status}}{{end}}"
NETWORK_FORMAT = '{{.ID}}\t{{.Name}}\t{{.Label "%s"}}' % LABEL_PROJECT
VOLUME_FORMAT = '{{.Name}}\t{{.Label "%s"}}' % LABEL_PROJECT
DF_VERBOSE_FORMAT = (
    '{{range .Images}}I\t{{.ID}}\t{{.Size}}\t{{.Containers}}\t{{index .Labels "%(p)s"}}\n{{end}}'
    '{{range .Volumes}}V\t{{.Name}}\t{{.UsageData.Size}}\t{{.UsageData.RefCount}}\t{{index .Labels "%(p)s"}}\n{{end}}'
    "{{range .BuildCache}}B\t{{.ID}}\t{{.Size}}\t{{.InUse}}\n{{end}}" % {"p": LABEL_PROJECT}
)
DF_FORMAT = "{{.Type}}\t{{.Size}}"


# ── the one engine runner ────────────────────────────────────────────────────

class Result:
    def __init__(self, returncode, stdout="", stderr="", timed_out=False, missing=False):
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr
        self.timed_out = timed_out
        self.missing = missing

    @property
    def ok(self):
        return self.returncode == 0 and not self.timed_out and not self.missing

    def lines(self):
        return [line for line in self.stdout.splitlines() if line.strip()]


def _is_windows():
    return os.name == "nt"


def _kill_group(proc):
    try:
        if _is_windows():
            subprocess.run(
                ["taskkill", "/T", "/F", "/PID", str(proc.pid)],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False, timeout=5,
            )
        else:
            os.killpg(proc.pid, signal.SIGKILL)
    except (OSError, subprocess.SubprocessError):
        pass
    try:
        proc.kill()
    except OSError:
        pass


def run(args, *, pin=(), timeout=DEFAULT_TIMEOUT, env=None, deadline=None, merge_stderr=False, cwd=None):
    """Run ``docker [pin…] args…`` once and return a :class:`Result`; it never raises for a failed call.

    ``args`` and ``pin`` are argv lists (no shell). ``env`` overlays the process environment (a ``None``
    value removes the key). ``deadline`` is an absolute ``time.monotonic()`` instant shared by several calls;
    at it the child's whole process group is killed. A ``docker compose`` call always carries
    ``COMPOSE_REMOVE_ORPHANS=false``. The ``docker`` executable is looked up on ``PATH`` at each call.
    """
    child_env = dict(os.environ)
    for key, value in (env or {}).items():
        if value is None:
            child_env.pop(key, None)
        else:
            child_env[key] = value
    if args and args[0] == "compose":
        child_env["COMPOSE_REMOVE_ORPHANS"] = "false"
    exe = shutil.which("docker", path=child_env.get("PATH"))
    if exe is None:
        return Result(127, missing=True)
    remaining = timeout
    if deadline is not None:
        remaining = min(timeout, deadline - time.monotonic())
        if remaining <= 0:
            return Result(-1, timed_out=True)
    popen = {"stdin": subprocess.DEVNULL, "stdout": subprocess.PIPE, "env": child_env, "cwd": cwd}
    popen["stderr"] = subprocess.STDOUT if merge_stderr else subprocess.PIPE
    if _is_windows():
        popen["creationflags"] = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    else:
        popen["start_new_session"] = True
    try:
        # nosemgrep: dangerous-subprocess-use-tainted-env-args -- an argv list, no shell (ADR-0081 § 3); whoever sets PATH already runs code as this user
        proc = subprocess.Popen([exe, *pin, *args], **popen)
    except OSError:
        return Result(127, missing=True)
    try:
        out, err = proc.communicate(timeout=remaining)
    except subprocess.TimeoutExpired:
        _kill_group(proc)
        try:
            proc.communicate(timeout=2)
        except (subprocess.TimeoutExpired, OSError):
            pass
        return Result(-1, timed_out=True)
    return Result(
        proc.returncode,
        (out or b"").decode("utf-8", "replace"),
        (err or b"").decode("utf-8", "replace"),
    )


def _git_lines(path, args, deadline=None):
    """``git -C path args`` stdout lines, or ``None`` on any failure; shares ``deadline`` and dies with its group."""
    timeout = 10
    if deadline is not None:
        timeout = min(timeout, deadline - time.monotonic())
        if timeout <= 0:
            return None
    env = {k: v for k, v in os.environ.items() if k not in project._GIT_ENV_OVERRIDES}
    popen = {"stdin": subprocess.DEVNULL, "stdout": subprocess.PIPE, "stderr": subprocess.DEVNULL, "env": env}
    if _is_windows():
        popen["creationflags"] = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    else:
        popen["start_new_session"] = True
    try:
        proc = subprocess.Popen(["git", "-C", str(path), *args], **popen)
    except OSError:
        return None
    try:
        out, _ = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        _kill_group(proc)
        try:
            proc.communicate(timeout=2)
        except (subprocess.TimeoutExpired, OSError):
            pass
        return None
    return out.decode("utf-8", "replace").splitlines() if proc.returncode == 0 else None


# ── sanitising and text rules ────────────────────────────────────────────────

def sanitize_endpoint(endpoint):
    """``endpoint`` without userinfo, query or fragment, redacted and cut; ``None`` when empty or unparsable."""
    if not isinstance(endpoint, str) or not endpoint.strip():
        return None
    try:
        parts = urlsplit(endpoint.strip())
        host = parts.hostname or ""
        if ":" in host:
            host = "[{}]".format(host)
        netloc = host + (":{}".format(parts.port) if parts.port else "")
        text = "{}://{}{}".format(parts.scheme, netloc, parts.path) if parts.scheme else None
    except ValueError:
        return None
    return tasks.clean_line(text, 300) if text else None


def _safe(text, limit=300):
    return tasks.clean_line(text, limit) or ""


def _slug(text):
    return re.sub(r"[^a-z0-9-]", "-", text.lower().replace("/", "-").replace("_", "-"))


def _default_name(folder):
    """Compose's own normalisation: lowercase, drop invalid characters, trim leading ``_`` and ``-``."""
    name = re.sub(r"[^a-z0-9_-]", "", folder.lower()).lstrip("_-")
    return name


def is_canonical_docker_write(argv, leaf, apply=False):
    """True when ``argv`` (the words after ``devteam``) is the literal form the ask rules match (ADR-0032)."""
    words = list(argv)
    if words[:2] != ["docker", leaf]:
        return False
    return not apply or words[2:3] == ["--apply"]


def is_local_endpoint(endpoint):
    """The allowlist: ``unix://``, ``npipe://``, or ``tcp://`` on ``localhost`` or a loopback literal."""
    if not isinstance(endpoint, str) or not endpoint.strip():
        return False
    try:
        parts = urlsplit(endpoint.strip())
        scheme = parts.scheme.lower()
        if scheme in ("unix", "npipe"):
            return True
        if scheme != "tcp":
            return False
        host = (parts.hostname or "").lower()
    except ValueError:
        return False
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


# ── the engine ───────────────────────────────────────────────────────────────

_ENGINE_REASONS = {
    "not_installed": "Docker is not installed (no `docker` on PATH)",
    "daemon_down": "the Docker daemon is not running",
    "permission_denied": "permission denied on the Docker socket",
    "timeout": "the Docker engine did not answer in time",
}


class Engine:
    """What the engine probe found. ``body()`` is the contract's ``engine`` object."""

    def __init__(self):
        self.available = False
        self.reason = None
        self.product = None
        self.context = None
        self.endpoint = None
        self.remote = False
        self.server_version = None
        self.compose_version = None
        self.root_dir = None
        self.pin = []
        self.endpoint_raw = None

    def body(self):
        return {
            "available": self.available, "reason": self.reason, "product": self.product,
            "context": self.context, "endpoint": self.endpoint, "remote": self.remote,
            "server_version": self.server_version, "compose_version": self.compose_version,
        }


def _classify_failure(result):
    if result.timed_out:
        return "timeout"
    text = (result.stderr or "").lower()
    if "permission denied" in text:
        return "permission_denied"
    return "daemon_down"


def _product(os_name, name, context, endpoint):
    text = " ".join([os_name or "", name or "", context or "", endpoint or ""]).lower()
    if "orbstack" in text:
        return "orbstack"
    if "rancher" in text or "/.rd/" in text:
        return "rancher-desktop"
    if "colima" in text:
        return "colima"
    if "docker desktop" in text or context in ("desktop-linux", "desktop-windows") or "/.docker/run/" in text:
        return "docker-desktop"
    if (context in (None, "default")) and str(endpoint or "").startswith("unix://"):
        return "native"
    return "unknown"


def probe(deadline=None, hint=False):
    """Resolve the endpoint, then ask the engine. ``hint`` makes no engine call when the endpoint is remote."""
    eng = Engine()
    if shutil.which("docker", path=os.environ.get("PATH")) is None:
        eng.reason = "not_installed"
        return eng
    host = (os.environ.get("DOCKER_HOST") or "").strip()
    if host:
        eng.endpoint_raw = host
        eng.pin = ["--host", host]
    else:
        name = (os.environ.get("DOCKER_CONTEXT") or "").strip()
        if not name:
            shown = run(["context", "show"], timeout=10, deadline=deadline)
            if shown.timed_out:
                eng.reason = "timeout"
                return eng
            name = shown.stdout.strip() if shown.ok else ""
        eng.context = name or None
        if name:
            found = run(["context", "inspect", "--format", "{{.Endpoints.docker.Host}}", "--", name],
                        timeout=10, deadline=deadline)
            if found.timed_out:
                eng.reason = "timeout"
                return eng
            eng.endpoint_raw = found.stdout.strip() if found.ok else None
            eng.pin = ["--context", name]
    eng.endpoint = sanitize_endpoint(eng.endpoint_raw)
    eng.remote = not is_local_endpoint(eng.endpoint_raw)
    if hint and eng.remote:
        return eng
    info = run(["info", "--format", "{{.ServerVersion}}\t{{.OperatingSystem}}\t{{.Name}}\t{{.DockerRootDir}}"],
               timeout=15, deadline=deadline)
    if not info.ok:
        eng.reason = _classify_failure(info)
        if not hint:
            eng.compose_version = _compose_version(deadline)
        return eng
    fields = (info.stdout.strip().split("\t") + ["", "", "", ""])[:4]
    eng.available = True
    eng.server_version = _safe(fields[0], 60) or None
    eng.root_dir = fields[3].strip() or None
    eng.product = _product(fields[1], fields[2], eng.context, eng.endpoint_raw)
    if not hint:
        eng.compose_version = _compose_version(deadline)
    return eng


def _compose_version(deadline=None):
    result = run(["compose", "version", "--short"], timeout=10, deadline=deadline)
    version = result.stdout.strip() if result.ok else ""
    return _safe(version, 60) or None


# ── paths ────────────────────────────────────────────────────────────────────

_WINDOWS_STYLE = re.compile(r"^[A-Za-z]:[\\/]")


def norm(path):
    """The comparable form of ``path``: realpath (non-strict), plus ``normcase`` on a Windows host.

    ``None`` for what cannot be compared: empty, relative, or (on a non-Windows host) a Windows-style label.
    """
    if not isinstance(path, str) or not path.strip():
        return None
    path = path.strip()
    if _is_windows():
        if path.startswith(("/", "\\/")) or not ntpath.isabs(path):
            return None
        return ntpath.normcase(ntpath.realpath(path))
    if _WINDOWS_STYLE.match(path) or path.startswith("\\\\") or not os.path.isabs(path):
        return None
    return os.path.realpath(path)


def _parts(normalized):
    return PureWindowsPath(normalized).parts if _is_windows() else PurePosixPath(normalized).parts


def within(child, parent):
    """Whether ``child`` lies strictly under ``parent``, component by component."""
    if child is None or parent is None:
        return False
    c, p = _parts(child), _parts(parent)
    return len(c) > len(p) and c[: len(p)] == p


# ── checkouts ────────────────────────────────────────────────────────────────

class Checkout:
    def __init__(self, project_id, path, worktree_pref=".worktrees", deadline=None):
        self.project_id = project_id
        self.path = str(path)
        self.norm = norm(self.path)
        self.base = _slug(os.path.basename(self.path.rstrip("/\\")))
        self.location = norm(os.path.join(self.path, worktree_pref or ".worktrees"))
        self._git = None
        self.deadline = deadline

    def readable(self):
        return os.path.isdir(self.path) and os.access(self.path, os.R_OK | os.X_OK)

    def location_readable(self):
        """The worktree location resolves to an existing, readable directory (an unmounted target does not)."""
        return self.location is not None and os.path.isdir(self.location) and os.access(self.location, os.R_OK | os.X_OK)

    def git_worktrees(self):
        """``{normalized path: prunable}`` from ``git worktree list --porcelain``; ``None`` when git fails."""
        if self._git is None:
            lines = _git_lines(self.path, ["-c", "core.fsmonitor=false", "worktree", "list", "--porcelain"], self.deadline)
            if lines is None:
                self._git = False
            else:
                found, current = {}, None
                for line in lines:
                    if line.startswith("worktree "):
                        current = norm(line[len("worktree "):].strip())
                        if current is not None:
                            found[current] = False
                    elif line.startswith("prunable") and current is not None:
                        found[current] = True
                self._git = found
        return None if self._git is False else self._git

    def rank(self, working_dir_norm):
        """0 the checkout, 1 a git worktree of it, 2 a worktree location, ``None`` not ours."""
        if working_dir_norm is None or self.norm is None:
            return None
        if working_dir_norm == self.norm:
            return 0
        listed = self.git_worktrees()
        if listed is not None and working_dir_norm in listed:
            return 1
        if within(working_dir_norm, self.location):
            return 2
        return None

    def isolated_name(self, project_name):
        return re.fullmatch(re.escape(self.base) + r"-wt-[a-z0-9][a-z0-9-]*", project_name or "") is not None


def _worktree_pref(project_id):
    try:
        entry = registry.get(project_id) or {}
        version = versions.resolve(entry.get("pin"))
        value = prefs.resolve(project_id, version)["values"].get("worktree_path")
    except DevteamError:
        return ".worktrees"
    return value if isinstance(value, str) and value else ".worktrees"


def worktree_path_for_root(root):
    """The ``worktree_path`` preference of the project bound at ``root`` (``.worktrees`` when it has none)."""
    project_id, _entry = registry.find_by_path(root)
    if project_id is None:
        try:
            identity = project.load(root)
        except (DevteamError, OSError):
            identity = None
        project_id = identity["project_id"] if isinstance(identity, dict) else None
    return _worktree_pref(project_id) if project_id else ".worktrees"


def checkout_for(project_id, deadline=None):
    entry = registry.get(project_id)
    if not entry or not entry.get("path"):
        return None
    return Checkout(project_id, entry["path"], _worktree_pref(project_id), deadline)


def all_checkouts(deadline=None):
    return [c for c in (checkout_for(pid, deadline) for pid in sorted(registry.entries())) if c is not None]


# ── reading stacks ───────────────────────────────────────────────────────────

_PORT = re.compile(r"^(?P<host>.*):(?P<hp>\d+)(?:-\d+)?->(?P<cp>\d+)(?:-\d+)?/(?P<proto>[A-Za-z0-9]+)$")


def parse_ports(text):
    ports = []
    for item in (text or "").split(","):
        match = _PORT.match(item.strip())
        if not match:
            continue
        host_ip = match.group("host").strip("[]")
        proto = match.group("proto").lower()
        host_port = int(match.group("hp"))
        ports.append({
            "host_ip": host_ip, "host_port": host_port, "container_port": int(match.group("cp")),
            "protocol": proto, "all_interfaces": host_ip in ("", "0.0.0.0", "::"),
            "url": "http://localhost:{}".format(host_port) if proto == "tcp" else None,
        })
    return ports


def list_containers(deadline=None, pin=()):
    """Every compose container as a row dict. Raises ``EnvError`` when the listing fails."""
    result = run(
        ["ps", "-a", "--no-trunc", "--filter", "label=" + LABEL_PROJECT, "--format", PS_FORMAT],
        deadline=deadline, pin=pin,
    )
    if not result.ok:
        raise EnvError(
            "could not list containers ({})".format("timeout" if result.timed_out else "docker ps failed"),
            details={"reason": _classify_failure(result)},
        )
    rows = []
    for line in result.stdout.splitlines():
        cells = line.split("\t")
        if len(cells) != 9 or not PROJECT_RE.match(cells[5]) or not (cells[7] == "" or SERVICE_RE.match(cells[7])):
            continue
        rows.append({
            "id": cells[0], "name": _safe(cells[1].split(",")[0], 200), "state": _safe(cells[2], 40),
            "status": _safe(cells[3], 200), "ports": cells[4], "project": cells[5],
            "working_dir": _safe(cells[6], 500), "service": cells[7],
            "wd_norm": norm(cells[6]),
        })
    return rows


def _inspect(ids, deadline=None, pin=()):
    found = {}
    for start in range(0, len(ids), 40):
        chunk = ids[start:start + 40]
        result = run(["inspect", "--format", INSPECT_FORMAT, "--", *chunk], deadline=deadline, pin=pin)
        for line in result.stdout.splitlines():
            cells = line.split("\t")
            if len(cells) == 4:
                found[cells[0]] = cells
    return found


def _started(value):
    if not value or value.startswith("0001-"):
        return None
    return value[:19] + "Z" if len(value) >= 19 else None


def _epoch(started):
    try:
        return calendar.timegm(time.strptime(started, "%Y-%m-%dT%H:%M:%SZ"))
    except (ValueError, OverflowError):
        return None


def _service(row, detail):
    state, started, health = row["state"], None, None
    if detail:
        state = detail[1] or state
        started = _started(detail[2])
        health = detail[3] if detail[3] in ("healthy", "unhealthy", "starting") else None
    uptime = None
    if state == "running" and started:
        epoch = _epoch(started)
        uptime = max(0, int(time.time() - epoch)) if epoch is not None else None
    return {
        "service": row["service"], "container": row["name"], "state": state, "health": health,
        "ports": parse_ports(row["ports"]), "started_at": started, "uptime_seconds": uptime,
    }


class Stack:
    """One compose project attributed to a checkout, with the rows it was built from."""

    def __init__(self, project_name, working_dir, wd_norm, checkout, rank, rows):
        self.project = project_name
        self.working_dir = working_dir
        self.wd_norm = wd_norm
        self.checkout = checkout
        self.rank = rank
        self.rows = rows
        self.shared_name = False
        self.isolated = checkout.isolated_name(project_name)
        self.orphan = False
        self.services = []

    @property
    def worktree(self):
        return None if self.rank == 0 else self.working_dir

    def running(self):
        return any(r["state"] == "running" for r in self.rows)

    def body(self):
        return {
            "project": self.project, "working_dir": self.working_dir, "checkout_root": self.checkout.path,
            "project_id": self.checkout.project_id, "worktree": self.worktree, "isolated": self.isolated,
            "orphan": self.orphan, "shared_name": self.shared_name, "services": self.services,
        }


def _orphan(stack, remote):
    """The orphan rule; every clause must hold, any doubt means "not an orphan"."""
    checkout = stack.checkout
    if remote or not stack.isolated or stack.wd_norm is None:
        return False
    if not within(stack.wd_norm, checkout.location):
        return False
    try:
        os.lstat(stack.wd_norm)
        return False
    except FileNotFoundError:
        pass
    except OSError:
        return False
    if not checkout.readable() or not checkout.location_readable():
        return False
    listed = checkout.git_worktrees()
    if listed is None:
        return False
    return stack.wd_norm not in listed or listed[stack.wd_norm] is True


def build_stacks(rows, checkouts, remote=False, details=False, deadline=None, pin=()):
    """Attribute ``rows`` to ``checkouts``; ``shared_name`` is judged over every compose container."""
    groups = {}
    for row in rows:
        key = (row["project"], row["wd_norm"] if row["wd_norm"] is not None else "raw:" + row["working_dir"])
        groups.setdefault(key, []).append(row)
    by_project = {}
    for key in groups:
        by_project.setdefault(key[0], set()).add(key)
    stacks = []
    for key, members in groups.items():
        best = None
        for checkout in checkouts:
            rank = checkout.rank(members[0]["wd_norm"])
            if rank is not None and (best is None or rank < best[0]):
                best = (rank, checkout)
        if best is None:
            continue
        stack = Stack(key[0], members[0]["working_dir"], members[0]["wd_norm"], best[1], best[0], members)
        stack.shared_name = len(by_project[key[0]]) > 1
        stack.orphan = _orphan(stack, remote)
        stacks.append(stack)
    stacks.sort(key=lambda s: (s.checkout.project_id or "", s.working_dir, s.project))
    if details:
        info = _inspect([r["id"] for s in stacks for r in s.rows], deadline=deadline, pin=pin)
        for stack in stacks:
            stack.services = sorted(
                (_service(r, info.get(r["id"])) for r in stack.rows), key=lambda s: (s["service"], s["container"])
            )
    return stacks


# ── command context ──────────────────────────────────────────────────────────

class Ctx:
    def __init__(self):
        self.root = None
        self.project_id = None
        self.checkout = None
        self.checkouts = []
        self.engine = None
        self.scope = "checkout"

    def own(self, stacks):
        """Stacks attributed to this exact path (not its worktrees)."""
        return [s for s in stacks if s.wd_norm is not None and s.wd_norm == norm(str(self.root))]


def _resolve_path(path):
    """The directory a command acts on: the nearest bound root at or below the git top level of ``path``.

    A linked worktree is its own root (never the main checkout's ``project.json`` above it), so a command
    given a worktree sees the worktree.
    """
    base = os.path.abspath(path) if path else os.getcwd()
    if not os.path.isdir(base) or not os.access(base, os.R_OK | os.X_OK):
        raise EnvError("{} is not a readable directory".format(_safe(base)))
    lines = project.git_lines(base, "rev-parse", "--show-toplevel")
    if not lines or not lines[0].strip():
        return project.resolve_root(base)
    top = os.path.realpath(lines[0].strip())
    here = os.path.realpath(base)
    while True:
        if project.project_file(here).exists() or here == top:
            return type(project.project_file(here).parent)(here)
        parent = os.path.dirname(here)
        if parent == here or not (norm(parent) == norm(top) or within(norm(parent), norm(top))):
            return project.resolve_root(base)
        here = parent


def _open(args, *, need_bound=False, allow_all=False, probe_engine=True, hint=False, deadline=None):
    ctx = Ctx()
    use_all = bool(getattr(args, "all", False))
    if use_all and getattr(args, "path", None):
        raise UsageError("--all cannot be combined with --path")
    if use_all and not allow_all:
        raise UsageError("--all is not accepted here")
    if use_all:
        ctx.scope = "all"
        ctx.checkouts = all_checkouts(deadline)
    else:
        ctx.root = _resolve_path(getattr(args, "path", None))
        data = project.load(ctx.root)
        pid = data["project_id"] if data else (
            registry.find_by_path(ctx.root)[0] or registry.find_by_path(project.main_checkout(ctx.root))[0])
        ctx.checkout = checkout_for(pid, deadline) if pid else None
        if ctx.checkout is not None:
            ctx.project_id = pid
            ctx.checkouts = [ctx.checkout]
        if need_bound and not _is_bound_path(ctx):
            raise EnvError(
                "{} is not a bound checkout".format(_safe(str(ctx.root))),
                hint="Run `devteam bind` in the checkout first.", details={"reason": "not_bound"},
            )
    if probe_engine:
        ctx.engine = probe(deadline=deadline, hint=hint)
    return ctx


def _is_bound_path(ctx):
    if ctx.checkout is None or ctx.root is None:
        return False
    here = norm(str(ctx.root))
    if here is None:
        return False
    return ctx.checkout.rank(here) in (0, 1)


def _require_writable_engine(engine):
    if not engine.available:
        raise EnvError(
            "Docker is unavailable: {}".format(_ENGINE_REASONS.get(engine.reason, "unknown")),
            details={"reason": engine.reason},
        )
    if engine.remote:
        raise EnvError(
            "the active Docker endpoint is a remote context; this command only acts on a local engine",
            hint="Switch to a local context, then retry.",
            details={"reason": "remote_context", "endpoint": engine.endpoint},
        )


def _remote_warning(engine):
    return "remote Docker context ({}): results describe that engine, not this machine".format(engine.endpoint or "unknown endpoint")


# ── project ──────────────────────────────────────────────────────────────────

def discovery_files(root, isolated=False):
    """The compose files local-environment § Discovery Order names, absolute; ``[]`` without a compose file."""
    base = next((f for f in COMPOSE_FILES if os.path.isfile(os.path.join(root, f))), None)
    if base is None:
        return []
    files = [os.path.join(root, base)]
    if os.path.isfile(os.path.join(root, OVERRIDE_FILE)):
        files.append(os.path.join(root, OVERRIDE_FILE))
    if isolated and os.path.isfile(os.path.join(root, WORKTREE_FILE)):
        files.append(os.path.join(root, WORKTREE_FILE))
    return files


def compose_config(files, root):
    """The parsed ``docker compose config --format json`` of ``files``, or ``None``. Stderr is discarded."""
    args = ["compose"]
    for f in files:
        args += ["-f", f]
    result = run(args + ["config", "--format", "json"], env={"COMPOSE_PROJECT_NAME": None}, cwd=str(root))
    if not result.ok:
        return None
    try:
        data = json.loads(result.stdout)
    except ValueError:
        return None
    return data if isinstance(data, dict) else None


def _worktree_slug(root_norm, checkout):
    if within(root_norm, checkout.location):
        rel = os.path.relpath(root_norm, checkout.location)
        return _slug(rel.replace(os.sep, "/"))
    return _slug(os.path.basename(str(root_norm)))


def cmd_project(args, emitter):
    ctx = _open(args)
    engine, root = ctx.engine, str(ctx.root)
    root_norm = norm(root)
    checkout = ctx.checkout
    main = str(project.main_checkout(ctx.root))
    if checkout is None:
        checkout = Checkout(None, main)
    in_worktree = checkout.norm is not None and root_norm is not None and root_norm != checkout.norm
    rows = []
    if engine.available:
        try:
            rows = list_containers(pin=engine.pin)
        except EnvError:
            rows = []
    files = discovery_files(root)
    has_compose = bool(files)
    body = {
        "engine": engine.body(), "path": root, "checkout_root": checkout.path, "project_id": ctx.project_id,
        "worktree": root if in_worktree else None, "has_compose": has_compose, "project": None,
        "config_files": None, "working_dir": root, "isolated": False, "name_source": "default", "conflict": None,
    }
    if not has_compose:
        return body, "{}: no compose project".format(root)
    iso_name = None
    if in_worktree:
        iso_name = "{}-wt-{}".format(checkout.base, _worktree_slug(root_norm, checkout))
        has_stack = any(r["project"] == iso_name and r["wd_norm"] == root_norm for r in rows)
        if os.path.isfile(os.path.join(root, WORKTREE_FILE)) or has_stack:
            files = discovery_files(root, isolated=True)
            body.update(project=iso_name, config_files=files, isolated=True, name_source="isolated")
            return body, "{}  (isolated)".format(iso_name)
    folder = _default_name(os.path.basename(root.rstrip("/\\")))
    digest = hashlib.sha256((root_norm or root).encode("utf-8")).hexdigest()[:8]
    name, source = folder or digest, "default" if folder else "unique"
    if engine.available:
        config = compose_config(files, root)
        declared = config.get("name") if config else None
        if isinstance(declared, str) and declared:
            if declared != name:
                source = "declared"
            name = declared
        taken = sorted(
            {r["working_dir"] for r in rows if r["project"] == name and r["wd_norm"] != root_norm}
        )
        if taken:
            body["conflict"] = {"name": name, "working_dir": _safe(taken[0], 500)}
            name, source = "{}-{}".format(folder, digest) if folder else digest, "unique"
    body.update(project=name, config_files=files, name_source=source)
    human = name if body["conflict"] is None else "{}  (default name taken by {})".format(name, body["conflict"]["working_dir"])
    return body, human


# ── status ───────────────────────────────────────────────────────────────────

def _port_warnings(stacks):
    seen, warnings = set(), []
    for stack in stacks:
        for service in stack.services:
            for port in service["ports"]:
                key = (stack.project, service["service"], port["host_port"], port["protocol"])
                if port["all_interfaces"] and key not in seen:
                    seen.add(key)
                    warnings.append(_safe(
                        "{}/{}: port {} is published on all interfaces (reachable from other machines)".format(
                            stack.project, service["service"], port["host_port"])))
    return warnings


def _hint_lines(args):
    deadline = time.monotonic() + HINT_DEADLINE
    lines = []
    try:
        ctx = _open(args, hint=True, deadline=deadline)
        if ctx.engine.available and ctx.checkouts:
            rows = list_containers(deadline=deadline, pin=ctx.engine.pin)
            stacks = build_stacks(rows, ctx.checkouts, remote=ctx.engine.remote)
            running = [s for s in stacks if s.running() and not s.orphan]
            orphans = [s for s in stacks if s.orphan]
            if running:
                names = [s.project for s in running if PROJECT_RE.match(s.project)][:3]
                lines.append("Docker: {} stack(s) of this project running{}".format(
                    len(running), " ({})".format(", ".join(names)) if names else ""))
            if orphans:
                lines.append("Docker: {} orphan worktree stack(s) \u2014 /devteam:down orphans to review".format(len(orphans)))
    except Exception:  # noqa: BLE001 - a hint must never fail a session start
        return []
    return [] if time.monotonic() > deadline else lines[:2]


def _stack_human(stacks):
    out = []
    for stack in stacks:
        flags = " (orphan)" if stack.orphan else ""
        out.append("{}  {}{}".format(stack.project, stack.working_dir, flags))
        for s in stack.services:
            ports = ",".join(str(p["host_port"]) for p in s["ports"]) or "-"
            out.append("  {:<20} {:<10} {:<10} {}".format(s["service"], s["state"], s["health"] or "-", ports))
    return "\n".join(out)


def cmd_status(args, emitter):
    if args.hint:
        if emitter.as_json:
            raise UsageError("--hint prints text lines; it cannot be combined with --json")
        lines = _hint_lines(args)
        return {"hint": lines}, "\n".join(lines)
    ctx = _open(args, allow_all=True)
    engine = ctx.engine
    body = {
        "engine": engine.body(), "scope": ctx.scope, "path": str(ctx.root) if ctx.root else None,
        "stacks": [], "orphans": [] if args.orphans else None, "warnings": [],
        "checkouts": [{"project_id": c.project_id, "path": c.path, "stacks": []}
                      for c in sorted(ctx.checkouts, key=lambda c: c.path)],
    }
    if not engine.available:
        return body, "Docker is unavailable: {}".format(_ENGINE_REASONS.get(engine.reason, ""))
    rows = list_containers(pin=engine.pin)
    stacks = build_stacks(rows, ctx.checkouts, remote=engine.remote, details=True, pin=engine.pin)
    orphans = [s for s in stacks if s.orphan]
    shown = [s for s in stacks if not s.orphan]
    body["stacks"] = [s.body() for s in shown]
    for entry in body["checkouts"]:
        entry["stacks"] = sorted({s.project for s in shown if s.checkout.project_id == entry["project_id"]})
    if args.orphans:
        body["orphans"] = [s.body() for s in orphans]
    if engine.remote:
        body["warnings"].append(_remote_warning(engine))
    body["warnings"] += _port_warnings(stacks)
    human = _stack_human(shown + (orphans if args.orphans else [])) or "no stacks"
    return body, human


# ── doctor ───────────────────────────────────────────────────────────────────

_UNITS = {"B": 1, "KB": 1000, "MB": 1000 ** 2, "GB": 1000 ** 3, "TB": 1000 ** 4,
          "KIB": 1024, "MIB": 1024 ** 2, "GIB": 1024 ** 3, "TIB": 1024 ** 4}


def parse_size(text):
    match = re.fullmatch(r"\s*([0-9]*\.?[0-9]+)\s*([A-Za-z]+)\s*", text or "")
    if not match or match.group(2).upper() not in _UNITS:
        return 0
    return int(float(match.group(1)) * _UNITS[match.group(2).upper()])


def _check(cid, ok, message, fix=None, details=None):
    return {"id": cid, "ok": ok, "message": _safe(message, 400), "fix": fix, "details": details or {}}


def _bind_probe(host_ip, port):
    sock = socket.socket(socket.AF_INET6 if ":" in host_ip else socket.AF_INET, socket.SOCK_STREAM)
    try:
        if not _is_windows():
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind((host_ip, port))
        return False
    except OSError as exc:
        local = host_ip in ("", "0.0.0.0", "::", "127.0.0.1", "::1", "localhost")
        return exc.errno == errno.EADDRINUSE or (not local and exc.errno == errno.EADDRNOTAVAIL)
    finally:
        sock.close()


def _process_holder(port):
    if _is_windows() or shutil.which("lsof") is None:
        return {"kind": "unknown", "name": None, "pid": None, "project": None}
    try:
        done = subprocess.run(
            ["lsof", "-nP", "-iTCP:{}".format(port), "-sTCP:LISTEN", "-Fpc"],
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=5, check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return {"kind": "unknown", "name": None, "pid": None, "project": None}
    pid = name = None
    for line in done.stdout.decode("utf-8", "replace").splitlines():
        if line.startswith("p") and pid is None and line[1:].isdigit():
            pid = int(line[1:])
        elif line.startswith("c") and name is None:
            name = _safe(line[1:], 80) or None
    if pid is None:
        return {"kind": "unknown", "name": None, "pid": None, "project": None}
    return {"kind": "process", "name": name, "pid": pid, "project": None}


def _published_ports(config):
    ports = []
    for service in (config or {}).get("services", {}).values():
        for entry in service.get("ports", []) if isinstance(service, dict) else []:
            published = entry.get("published") if isinstance(entry, dict) else None
            try:
                ports.append((entry.get("host_ip") or "0.0.0.0", int(published)))
            except (TypeError, ValueError):
                continue
    return sorted(set(ports), key=lambda p: p[1])


def _ports_check(ctx, engine):
    files = discovery_files(str(ctx.root))
    if not files:
        return _check("ports", True, "no compose file here; no ports to check", details={"conflicts": []})
    config = compose_config(files, ctx.root) if engine.compose_version else None
    wanted = _published_ports(config)
    holders = {}
    if engine.available:
        listing = run(["ps", "--no-trunc", "--format",
                       '{{.Names}}\t{{.Ports}}\t{{.Label "%s"}}\t{{.Label "%s"}}' % (LABEL_PROJECT, LABEL_WORKDIR)],
                      pin=engine.pin)
        for line in listing.stdout.splitlines() if listing.ok else []:
            cells = line.split("\t")
            if len(cells) == 4:
                for port in parse_ports(cells[1]):
                    holders.setdefault(port["host_port"], []).append(cells)
    here, conflicts = norm(str(ctx.root)), []
    for host_ip, port in wanted:
        owners = holders.get(port, [])
        if owners:
            if all(norm(c[3]) == here for c in owners):
                continue
            first = next(c for c in owners if norm(c[3]) != here)
            conflicts.append({"port": port, "holder": {"kind": "container", "name": _safe(first[0], 80),
                                                       "pid": None, "project": _safe(first[2], 80) or None}})
        elif _bind_probe(host_ip if host_ip not in ("", "::") else "0.0.0.0", port):
            conflicts.append({"port": port, "holder": _process_holder(port)})
    ok = not conflicts
    return _check("ports", ok, "published ports are free" if ok else "{} published port(s) already in use".format(len(conflicts)),
                  None if ok else "Stop the holder or change the published port", {"conflicts": conflicts})


def _disk_check(engine):
    if not engine.available:
        return _check("disk", None, "not checked: the engine is unavailable")
    if engine.product == "native" and engine.root_dir and os.path.isdir(engine.root_dir):
        usage = shutil.disk_usage(engine.root_dir)
        low = usage.free < 5 * 1024 ** 3 or usage.free / usage.total < 0.10
        return _check("disk", not low, "{:.1f} GiB free of {:.1f} GiB".format(usage.free / 1024 ** 3, usage.total / 1024 ** 3),
                      "Free space with `docker system df` as a guide" if low else None,
                      {"free_bytes": usage.free, "total_bytes": usage.total})
    used = None
    df = run(["system", "df", "--format", DF_FORMAT], timeout=10, pin=engine.pin)
    if df.ok:
        used = sum(_int(line.split("\t")[1]) for line in df.lines() if "\t" in line)
    return _check("disk", None, "free space inside the engine VM is not readable without starting a container",
                  details={"used_bytes": used})


def cmd_doctor(args, emitter):
    ctx = _open(args)
    engine, reason = ctx.engine, ctx.engine.reason
    checks = [
        _check("docker-cli", reason != "not_installed",
               "the docker CLI is installed" if reason != "not_installed" else _ENGINE_REASONS["not_installed"],
               None if reason != "not_installed" else "Install Docker Desktop, OrbStack, Colima or Docker Engine"),
        _check("daemon", engine.available,
               "the daemon answered (server {})".format(engine.server_version) if engine.available
               else ("the daemon could not be reached: access to the socket was denied (see socket)"
                     if reason == "permission_denied" else _ENGINE_REASONS.get(reason, "the daemon is unreachable")),
               None if engine.available else "Start the engine, then retry"),
        _check("socket", False if reason == "permission_denied" else (True if engine.available else None),
               _ENGINE_REASONS["permission_denied"] if reason == "permission_denied"
               else ("the socket is readable" if engine.available else "not checked"),
               "Add your user to the docker group or fix the socket permissions; devteam never escalates"
               if reason == "permission_denied" else None),
        _check("context", bool(engine.context or engine.endpoint) and not engine.remote,
               "remote context {}".format(engine.endpoint or "unknown endpoint") if engine.remote
               else "local engine via context {} ({})".format(engine.context or "-", engine.product or "unknown"),
               "Switch to a local context" if engine.remote else None,
               {"context": engine.context, "endpoint": engine.endpoint, "product": engine.product}),
    ]
    compose = engine.compose_version
    checks.append(_check("compose", bool(compose),
                         "Compose v2 {}".format(compose) if compose else "Compose v2 (the `docker compose` plugin) is missing and required",
                         None if compose else "Install Docker Compose v2; the legacy `docker-compose` is not supported"))
    checks.append(_disk_check(engine))
    checks.append(_ports_check(ctx, engine))
    human = "\n".join("{:<4} {:<10} {}".format("ok" if c["ok"] else ("-" if c["ok"] is None else "FAIL"), c["id"], c["message"]) for c in checks)
    return {"engine": engine.body(), "checks": checks}, human


# ── usage ────────────────────────────────────────────────────────────────────

def _int(text):
    try:
        return max(0, int(float(text)))
    except (TypeError, ValueError):
        return parse_size(text)


def cmd_usage(args, emitter):
    ctx = _open(args, allow_all=True)
    engine = ctx.engine
    empty = {"images_bytes": 0, "volumes_bytes": 0, "build_cache_bytes": 0}
    body = {"engine": engine.body(), "projects": [], "unattributed": dict(empty),
            "totals": dict(empty, reclaimable_bytes=0)}
    if not engine.available:
        return body, "Docker is unavailable: {}".format(_ENGINE_REASONS.get(engine.reason, ""))
    stacks = build_stacks(list_containers(pin=engine.pin), ctx.checkouts, remote=engine.remote)
    owner = {}
    for stack in stacks:
        if not stack.shared_name:
            owner[stack.project] = stack
    per = {c.project_id: {"project_id": c.project_id, "path": c.path, "stacks": 0, "images_bytes": 0,
                          "volumes_bytes": 0, "reclaimable_bytes": 0} for c in ctx.checkouts}
    for stack in stacks:
        if not stack.shared_name:
            per[stack.checkout.project_id]["stacks"] += 1
    df = run(["system", "df", "-v", "--format", DF_VERBOSE_FORMAT], timeout=DF_TIMEOUT, pin=engine.pin)
    if not df.ok:
        raise EnvError("could not read disk usage ({})".format("timeout" if df.timed_out else "docker system df failed"),
                       details={"reason": _classify_failure(df)})
    for line in df.stdout.splitlines():
        cells = line.split("\t")
        kind = cells[0] if cells else ""
        if kind == "B" and len(cells) >= 3:
            body["unattributed"]["build_cache_bytes"] += _int(cells[2])
        elif kind in ("I", "V") and len(cells) >= 5:
            size, unused = _int(cells[2]), _int(cells[3]) == 0
            key = "images_bytes" if kind == "I" else "volumes_bytes"
            stack = owner.get(cells[4]) if cells[4] else None
            target = per[stack.checkout.project_id] if stack else body["unattributed"]
            target[key] += size
            if stack and unused:
                target["reclaimable_bytes"] += size
    body["projects"] = [per[pid] for pid in sorted(per, key=lambda p: per[p]["path"])]
    for key in ("images_bytes", "volumes_bytes"):
        body["totals"][key] = body["unattributed"][key] + sum(p[key] for p in body["projects"])
    body["totals"]["build_cache_bytes"] = body["unattributed"]["build_cache_bytes"]
    body["totals"]["reclaimable_bytes"] = sum(p["reclaimable_bytes"] for p in body["projects"])
    human = "\n".join(
        ["{}  images {}  volumes {}  reclaimable {}".format(p["path"], p["images_bytes"], p["volumes_bytes"], p["reclaimable_bytes"])
         for p in body["projects"]] + ["unattributed  {}".format(body["unattributed"])])
    return body, human


# ── logs ─────────────────────────────────────────────────────────────────────

def mask_log_lines(lines):
    """Redact ``lines``: PEM blocks first, then ``clean_line``, then ``KEY=value``. Returns ``(lines, count)``."""
    out, count, inside = [], 0, False
    for line in lines:
        if inside or _PEM_BEGIN.search(line):
            inside = not _PEM_END.search(line)
            out.append("[redacted]")
            count += 1
            continue
        cleaned = tasks.clean_line(line, LINE_LIMIT)
        if cleaned is None:
            continue
        masked = _KEY_VALUE.sub(r"\1[redacted]", cleaned)
        if "[redacted]" in masked and "[redacted]" not in line:
            count += 1
        out.append(masked)
    return out, count


def cmd_logs(args, emitter):
    service = args.service
    if not SERVICE_RE.match(service):
        raise UsageError("invalid service name {!r}".format(_safe(service, 60)))
    if args.tail is not None and args.tail < 1:
        raise UsageError("--tail must be a positive number")
    if args.since and not (_GO_DURATION.match(args.since) or _RFC3339.match(args.since)):
        raise UsageError("--since takes a duration such as 10m or 2h, or an RFC 3339 time")
    tail = TAIL_DEFAULT if args.tail is None else min(args.tail, TAIL_MAX)
    capped = args.tail is not None and args.tail > TAIL_MAX
    ctx = _open(args)
    engine = ctx.engine
    if not engine.available:
        raise EnvError("Docker is unavailable: {}".format(_ENGINE_REASONS.get(engine.reason, "unknown")),
                       details={"reason": engine.reason})
    stacks = ctx.own(build_stacks(list_containers(pin=engine.pin), ctx.checkouts, remote=engine.remote))
    if not stacks:
        raise EnvError("no stack is attributed to this checkout", hint="Start it with /devteam:up first.",
                       details={"reason": "no_stack"})
    valid = sorted({r["service"] for s in stacks for r in s.rows if r["service"]})
    matches = [(s, r) for s in stacks for r in s.rows if r["service"] == service]
    if not matches:
        raise UsageError("this checkout has no service {!r}".format(_safe(service, 60)),
                         details={"valid_services": valid})
    raw_lines, fetched = [], 0
    for stack, row in matches:
        cmd = ["logs", "--tail", str(tail)] + (["--since", args.since] if args.since else []) + ["--", row["id"]]
        result = run(cmd, merge_stderr=True, pin=engine.pin)
        if not result.ok:
            raise EnvError("could not read logs ({})".format("timeout" if result.timed_out else "docker logs failed"),
                           details={"reason": _classify_failure(result)})
        part = result.stdout.splitlines()
        fetched += len(part)
        raw_lines += part
    lines, redactions = mask_log_lines(raw_lines)
    if args.errors:
        lines = [line for line in lines if _ERROR_LINE.search(line)]
    lines = lines[-tail:]
    body = {"engine": engine.body(), "project": matches[0][0].project, "service": service, "tail": tail,
            "tail_capped": capped, "since": args.since, "errors_only": bool(args.errors), "lines": lines,
            "truncated": fetched >= tail * len(matches), "redactions": redactions}
    return body, "\n".join(lines)


# ── stop ─────────────────────────────────────────────────────────────────────

def _canonical_or_refuse(args, leaf, apply, form):
    if not is_canonical_docker_write(getattr(args, "raw_argv", None) or [], leaf, apply):
        raise UsageError(
            "a docker write must be written as `devteam docker {}{} ...`".format(leaf, " --apply" if apply else ""),
            hint=form, details={"reason": "non_canonical"},
        )


def _fresh_stack(ctx, engine, project_name, wd_norm):
    stacks = build_stacks(list_containers(pin=engine.pin), ctx.checkouts, remote=engine.remote)
    return next((s for s in stacks if s.project == project_name and s.wd_norm == wd_norm), None)


def cmd_stop(args, emitter):
    _canonical_or_refuse(args, "stop", False, "devteam docker stop --path {}".format(_safe(args.path or "<dir>", 200)))
    ctx = _open(args, need_bound=True)
    engine = ctx.engine
    _require_writable_engine(engine)
    own = ctx.own(build_stacks(list_containers(pin=engine.pin), ctx.checkouts, remote=engine.remote, details=True, pin=engine.pin))
    body = {"engine": engine.body(), "path": str(ctx.root), "stopped": [], "failed": [], "volumes_kept": True,
            "nothing_running": not own}
    shared = [s.project for s in own if s.shared_name]
    if shared:
        raise ConflictError(
            "a stack shares its project name with another checkout's stack; nothing was stopped",
            hint="Stop it from the checkout it belongs to, or rename one of the projects.",
            details={"reason": "shared_project_name", "projects": shared},
        )
    for stack in own:
        fresh = _fresh_stack(ctx, engine, stack.project, stack.wd_norm)
        if fresh is None:
            continue
        if fresh.shared_name:
            raise ConflictError("a stack shares its project name with another checkout's stack; stopped nothing further",
                                details={"reason": "shared_project_name", "projects": [fresh.project]})
        files = discovery_files(stack.wd_norm, isolated=stack.isolated)
        if not files:
            body["failed"].append({"project": stack.project, "kind": "stack", "name": stack.project,
                                   "reason": _safe("no compose file found in the working directory")})
            continue
        args_ = ["compose", "-p", stack.project]
        for f in files:
            args_ += ["-f", f]
        done = run(args_ + ["down"], pin=engine.pin, timeout=DOWN_TIMEOUT, cwd=stack.wd_norm)
        if done.ok:
            body["stopped"].append({"project": stack.project, "services": sorted({r["service"] for r in stack.rows if r["service"]})})
        else:
            body["failed"].append({"project": stack.project, "kind": "stack", "name": stack.project,
                                   "reason": _safe("timeout" if done.timed_out else "compose down failed (exit {})".format(done.returncode))})
    human = "stopped: {}{}".format(", ".join(s["project"] for s in body["stopped"]) or "nothing",
                                   "; volumes kept" if body["stopped"] else "")
    return body, human


# ── clean ────────────────────────────────────────────────────────────────────

def _owned(listing_format, kind, project_name, pin=()):
    """Names of ``kind`` ('network'|'volume') this project created and nothing else uses."""
    result = run([kind, "ls", "--filter", "label={}={}".format(LABEL_PROJECT, project_name), "--format", listing_format], pin=pin)
    names = []
    for line in result.stdout.splitlines() if result.ok else []:
        cells = line.split("\t")
        name, label = (cells[1], cells[2]) if kind == "network" else (cells[0], cells[1] if len(cells) > 1 else "")
        if label == project_name and name.startswith(project_name + "_"):
            names.append(name)
    return names


def _in_use(kind, name, own_ids, pin=()):
    result = run(["ps", "-a", "-q", "--no-trunc", "--filter", "{}={}".format(kind, name)], pin=pin)
    return (not result.ok) or any(i not in own_ids for i in result.lines())


def _orphan_stacks(ctx, engine, wanted):
    stacks = build_stacks(list_containers(pin=engine.pin), ctx.checkouts, remote=engine.remote, pin=engine.pin)
    return [s for s in stacks if s.orphan and (not wanted or s.project in wanted)]


def live_isolated_names(deadline=None):
    """Isolated project names that a live worktree of any registry checkout derives; ``None`` when any listing fails.

    ``_slug`` is lossy (``/`` and ``_`` both become ``-``) and checkouts can share a folder name, so an
    orphan's name may also belong to a live worktree whose volumes a stopped stack keeps.
    """
    names = set()
    for checkout in all_checkouts(deadline):
        listed = checkout.git_worktrees()
        if listed is None:
            return None
        for path, prunable in listed.items():
            if prunable or path == checkout.norm:
                continue
            names.add("{}-wt-{}".format(checkout.base, _worktree_slug(path, checkout)))
    return names


def _plan(stack, pin=()):
    ids = {r["id"] for r in stack.rows}
    networks = [n for n in _owned(NETWORK_FORMAT, "network", stack.project, pin) if not _in_use("network", n, ids, pin)]
    volumes = [v for v in _owned(VOLUME_FORMAT, "volume", stack.project, pin) if not _in_use("volume", v, ids, pin)]
    return networks, volumes


def cmd_clean(args, emitter):
    if args.apply:
        _canonical_or_refuse(args, "clean", True, "devteam docker clean --apply --orphans --project <name> --path {}".format(_safe(args.path or "<dir>", 200)))
    if not args.orphans:
        raise UsageError("`devteam docker clean` needs --orphans (the only mode)")
    if args.apply and args.volumes and not args.project:
        raise UsageError("--volumes with --apply needs at least one --project naming the confirmed stack")
    for name in args.project:
        if not PROJECT_RE.match(name):
            raise UsageError("invalid --project name {!r}".format(_safe(name, 60)))
    ctx = _open(args, allow_all=True, need_bound=bool(args.apply and not args.all) or (args.path is not None and not args.all))
    engine = ctx.engine
    body = {"engine": engine.body(), "applied": bool(args.apply), "volumes": bool(args.volumes), "orphans": [],
            "removed": [], "skipped": [], "failed": []}
    if args.apply:
        _require_writable_engine(engine)
    elif not engine.available:
        return body, "Docker is unavailable: {}".format(_ENGINE_REASONS.get(engine.reason, ""))
    wanted = set(args.project)
    rows = list_containers(pin=engine.pin)
    stacks = build_stacks(rows, ctx.checkouts, remote=engine.remote)
    candidates = []
    live = live_isolated_names() if any(s.orphan for s in stacks) else set()
    for stack in stacks:
        if not stack.orphan or (wanted and stack.project not in wanted):
            continue
        if stack.shared_name or (live is None and args.apply) or (live is not None and stack.project in live):
            body["skipped"].append({"project": stack.project, "reason": "shared_project_name"})
        else:
            candidates.append(stack)
    if args.apply:
        for name in sorted(wanted - {s.project for s in stacks if s.orphan}):
            body["skipped"].append({"project": name, "reason": "no longer an orphan"})
    for stack in candidates:
        networks, volumes = _plan(stack, engine.pin)
        body["orphans"].append({
            "project": stack.project, "worktree": stack.worktree,
            "containers": sorted(r["name"] for r in stack.rows), "networks": sorted(networks),
            "volumes": sorted(volumes), "volumes_action": "remove" if args.volumes else "keep",
        })
    if args.apply:
        for stack in candidates:
            _apply_one(ctx, engine, stack, args.volumes, body)
    human = "\n".join(
        "{}: {} container(s), {} network(s), volumes {}".format(o["project"], len(o["containers"]), len(o["networks"]),
                                                              o["volumes_action"]) for o in body["orphans"]) or "no orphan stacks"
    return body, human


def _apply_one(ctx, engine, stack, with_volumes, body):
    fresh = _fresh_stack(ctx, engine, stack.project, stack.wd_norm)
    if fresh is None or not fresh.orphan:
        body["skipped"].append({"project": stack.project, "reason": "no longer an orphan"})
        return
    live = live_isolated_names()
    if fresh.shared_name or live is None or stack.project in live:
        body["skipped"].append({"project": stack.project, "reason": "shared_project_name"})
        return
    ids = [r["id"] for r in fresh.rows]
    removed = {"project": stack.project, "containers": [], "networks": [], "volumes": []}
    done = run(["rm", "-f", "--", *ids], pin=engine.pin)
    if not done.ok:
        body["failed"].append({"project": stack.project, "kind": "container", "name": stack.project,
                               "reason": _safe("timeout" if done.timed_out else "docker rm failed")})
        return
    removed["containers"] = sorted(r["name"] for r in fresh.rows)
    networks, volumes = _plan(fresh, engine.pin)
    for kind, names in (("network", networks), ("volume", volumes if with_volumes else [])):
        if not names:
            continue
        done = run([kind, "rm", "--", *names], pin=engine.pin)
        if done.ok:
            removed[kind + "s"] = sorted(names)
        else:
            body["failed"] += [{"project": stack.project, "kind": kind, "name": n,
                                "reason": _safe("timeout" if done.timed_out else "removal failed")} for n in names]
    body["removed"].append(removed)
