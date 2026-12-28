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
import contextlib
import errno
import hashlib
import ipaddress
import json
import ntpath
import os
import posixpath
import queue
import re
import shutil
import signal
import socket
import stat
import subprocess
import threading
import time
from pathlib import PurePosixPath, PureWindowsPath
from urllib.parse import urlsplit

from . import nocwd, paths, prefs, project, registry, tasks, versions
from .errors import ConflictError, DevteamError, EnvError, UsageError
from .lock import Lock

DEFAULT_TIMEOUT = 20
HINT_DEADLINE = 2.0
DOWN_TIMEOUT = 180
DF_TIMEOUT = 60
USAGE_DEADLINE = 15.0
UP_TIMEOUT = 900
#: After this long, the start lock of a process that is gone is taken over.
UP_LOCK_STALE = 30.0
TAIL_DEFAULT = 200
TAIL_MAX = 2000
LINE_LIMIT = 2000

LABEL_PROJECT = "com.docker.compose.project"
LABEL_WORKDIR = "com.docker.compose.project.working_dir"
LABEL_SERVICE = "com.docker.compose.service"
LABEL_CONFIG = "com.docker.compose.project.config_files"

SERVICE_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9._-]*\Z")
PROJECT_RE = re.compile(r"^[a-z0-9][a-z0-9_-]*\Z")
# Cleanup candidates reach a shell line written by an agent (ADR-0125): a branch or path that could break
# out of single quotes, or expand without them, is never offered.
_SAFE_BRANCH = re.compile(r"[A-Za-z0-9._/+@-]+\Z")
_UNSAFE_PATH = re.compile("['\"`$\x00-\x1f\x7f-\x9f]")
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
CANDIDATE_DIRS = ("infra", "docker", ".docker", "deploy", "ops")
_CANDIDATE_NAME = re.compile(r"(?:docker-)?compose[^/\\]*\.(?:yml|yaml)\Z")
MAX_CANDIDATES = 50

PS_FORMAT = "\t".join(
    [
        "{{.ID}}", "{{.Names}}", "{{.State}}", "{{.Status}}", "{{.Ports}}",
        '{{.Label "%s"}}' % LABEL_PROJECT, '{{.Label "%s"}}' % LABEL_WORKDIR,
        '{{.Label "%s"}}' % LABEL_SERVICE, '{{.Label "%s"}}' % LABEL_CONFIG,
    ]
)
PS_SIZE_FORMAT = PS_FORMAT + "\t{{.Size}}"
IMAGE_FORMAT = "{{.ID}}\t{{.Size}}"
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


def _child_env(args, env):
    """The process environment overlaid with ``env`` (``None`` removes a key); a compose call never removes orphans."""
    child_env = nocwd.user_env()
    for key, value in (env or {}).items():
        if value is None:
            child_env.pop(key, None)
        else:
            child_env[key] = value
    if args and args[0] == "compose":
        child_env["COMPOSE_REMOVE_ORPHANS"] = "false"
    return child_env


def _popen_options(child_env, cwd, stderr):
    popen = {"stdin": subprocess.DEVNULL, "stdout": subprocess.PIPE, "stderr": stderr, "env": child_env, "cwd": cwd}
    if _is_windows():
        popen["creationflags"] = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    else:
        popen["start_new_session"] = True
    return popen


def run(args, *, pin=(), timeout=DEFAULT_TIMEOUT, env=None, deadline=None, merge_stderr=False, cwd=None):
    """Run ``docker [pin…] args…`` once and return a :class:`Result`; it never raises for a failed call.

    ``args`` and ``pin`` are argv lists (no shell). ``env`` overlays the process environment (a ``None``
    value removes the key). ``deadline`` is an absolute ``time.monotonic()`` instant shared by several calls;
    at it the child's whole process group is killed. A ``docker compose`` call always carries
    ``COMPOSE_REMOVE_ORPHANS=false``. The ``docker`` executable is looked up on ``PATH`` at each call.
    """
    child_env = _child_env(args, env)
    exe = shutil.which("docker", path=child_env.get("PATH"))
    if exe is None:
        return Result(127, missing=True)
    remaining = timeout
    if deadline is not None:
        remaining = min(timeout, deadline - time.monotonic())
        if remaining <= 0:
            return Result(-1, timed_out=True)
    popen = _popen_options(child_env, cwd, subprocess.STDOUT if merge_stderr else subprocess.PIPE)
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


STREAM_READ = 8192
STREAM_POLL = 0.25
STREAM_PENDING_LIMIT = STREAM_READ * 4
_LINE_BREAK = re.compile(rb"\r\n|\r|\n")


class _LineSplitter:
    """Cuts a byte stream into lines; a line longer than the pending limit is emitted once, its tail dropped and counted."""

    def __init__(self, on_line, on_overflow):
        self.on_line = on_line
        self.on_overflow = on_overflow
        self.pending = b""
        self.skipping = False

    def feed(self, chunk):
        if self.skipping:
            match = re.search(rb"[\r\n]", chunk)
            if match is None:
                return
            chunk, self.skipping = chunk[match.end():], False
        *whole, self.pending = _LINE_BREAK.split(self.pending + chunk)
        for raw in whole:
            self.on_line(raw.decode("utf-8", "replace"))
        if len(self.pending) > STREAM_PENDING_LIMIT:
            self.on_line(self.pending.decode("utf-8", "replace"))
            self.pending, self.skipping = b"", True
            self.on_overflow()

    def flush(self):
        if self.pending:
            self.on_line(self.pending.decode("utf-8", "replace"))
        self.pending = b""


def run_stream(args, *, pin=(), timeout, on_line, on_overflow=lambda: None, env=None, cwd=None):
    """Like :func:`run`, but stdout and stderr are merged and handed to ``on_line`` one line at a time while the process runs.

    ``on_line`` is called from the calling thread only; ``on_overflow`` once for each line cut because it never ended.
    At ``timeout`` the child's whole process group is killed, exactly as :func:`run` does, and what it had written
    is still delivered. The returned :class:`Result` carries the exit code and no output.
    """
    child_env = _child_env(args, env)
    exe = shutil.which("docker", path=child_env.get("PATH"))
    if exe is None:
        return Result(127, missing=True)
    popen = _popen_options(child_env, cwd, subprocess.STDOUT)
    try:
        # nosemgrep: dangerous-subprocess-use-tainted-env-args -- an argv list, no shell (ADR-0081 § 3); whoever sets PATH already runs code as this user
        proc = subprocess.Popen([exe, *pin, *args], **popen)
    except OSError:
        return Result(127, missing=True)
    chunks = queue.Queue()

    def read():
        try:
            for chunk in iter(lambda: proc.stdout.read1(STREAM_READ), b""):
                chunks.put(chunk)
        except (OSError, ValueError):
            pass
        finally:
            chunks.put(None)

    reader = threading.Thread(target=read, daemon=True)
    reader.start()
    try:
        return _follow(proc, chunks, timeout, _LineSplitter(on_line, on_overflow))
    finally:
        reader.join(2)
        if not reader.is_alive():
            try:
                proc.stdout.close()
            except (OSError, ValueError):
                pass


def _follow(proc, chunks, timeout, lines):
    end = time.monotonic() + timeout
    timed_out = False
    while True:
        remaining = end - time.monotonic()
        if remaining <= 0:
            timed_out = True
            break
        try:
            chunk = chunks.get(timeout=min(STREAM_POLL, remaining))
        except queue.Empty:
            continue
        if chunk is None:
            break
        lines.feed(chunk)
    if timed_out:
        _kill_group(proc)
        try:
            proc.wait(timeout=2)
        except (subprocess.TimeoutExpired, OSError):
            pass
        # The reader may still hold a last chunk: wait (bounded) for its end-of-pipe sentinel.
        drain_end = time.monotonic() + 2
        while True:
            left = drain_end - time.monotonic()
            if left <= 0:
                break
            try:
                chunk = chunks.get(timeout=left)
            except queue.Empty:
                break
            if chunk is None:
                break
            lines.feed(chunk)
        lines.flush()
        return Result(-1, timed_out=True)
    lines.flush()
    try:
        return Result(proc.wait(timeout=max(end - time.monotonic(), 0.1)))
    except subprocess.TimeoutExpired:
        _kill_group(proc)
        try:
            proc.wait(timeout=2)
        except (subprocess.TimeoutExpired, OSError):
            pass
        return Result(-1, timed_out=True)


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


def safe_branch(name):
    return _SAFE_BRANCH.match(name or "") is not None


def safe_path(path):
    return _UNSAFE_PATH.search(str(path or "")) is None


def _safe_stack(stack):
    return all(safe_path(p) for p in (stack.checkout.path, stack.working_dir, stack.wd_norm, stack.root_norm))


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

    def locate(self, working_dir_norm):
        """``(rank, root)`` of the deepest root of this checkout that holds ``working_dir_norm`` (ADR-0085 rule 8).

        ``rank`` is 0 for the checkout itself, 1 for a git worktree of it, 2 for an unlisted path under the
        worktree location; ``root`` is the normalized directory the stack belongs to. ``None`` when not ours.
        Compose sets ``working_dir`` to the first file's directory, so a stack may sit below its root.
        """
        if working_dir_norm is None or self.norm is None:
            return None
        if working_dir_norm == self.norm:
            return 0, self.norm
        listed = self.git_worktrees() or {}
        if working_dir_norm in listed:
            return 1, working_dir_norm
        inside = [w for w in listed if w != self.norm and within(working_dir_norm, w)]
        if inside:
            return 1, max(inside, key=lambda w: len(_parts(w)))
        if within(working_dir_norm, self.location):
            return 2, working_dir_norm
        if within(working_dir_norm, self.norm):
            return 0, self.norm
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
    """One entry per ``(host_port, container_port, protocol)``; bindings that differ only by host IP merge."""
    merged = {}
    for item in (text or "").split(","):
        match = _PORT.match(item.strip())
        if not match:
            continue
        host_ip = match.group("host").strip("[]")
        key = (int(match.group("hp")), int(match.group("cp")), match.group("proto").lower())
        merged.setdefault(key, []).append(host_ip)
    ports = []
    for (host_port, container_port, proto), ips in sorted(merged.items()):
        unique = list(dict.fromkeys(ips))
        host_ips = [i for i in unique if ":" not in i] + [i for i in unique if ":" in i]
        ports.append({
            "host_ip": host_ips[0], "host_ips": host_ips, "host_port": host_port, "container_port": container_port,
            "protocol": proto, "all_interfaces": any(i in ("", "0.0.0.0", "::") for i in host_ips),
            "url": "http://localhost:{}".format(host_port) if proto == "tcp" else None,
        })
    return ports


def _first_size(text):
    """The first number of ``docker ps --size``'s ``12.3kB (virtual 1.2GB)``: the writable layer only."""
    return _int((text or "").split("(")[0].strip())


def list_containers(deadline=None, pin=(), size=False):
    """Every compose container as a row dict. Raises ``EnvError`` when the listing fails.

    ``size`` adds ``--size`` and a ``size_bytes`` per row (the writable layer, never the virtual part).
    """
    result = run(
        ["ps", "-a", "--no-trunc"] + (["--size"] if size else [])
        + ["--filter", "label=" + LABEL_PROJECT, "--format", PS_SIZE_FORMAT if size else PS_FORMAT],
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
        if len(cells) != (10 if size else 9) or not PROJECT_RE.match(cells[5]) or not (cells[7] == "" or SERVICE_RE.match(cells[7])):
            continue
        rows.append({
            "id": cells[0], "name": _safe(cells[1].split(",")[0], 200), "state": _safe(cells[2], 40),
            "status": _safe(cells[3], 200), "ports": cells[4], "project": cells[5],
            "working_dir": _safe(cells[6], 500), "service": cells[7],
            "wd_norm": norm(cells[6]), "config_label": cells[8],
            "size_bytes": _first_size(cells[9]) if size else None,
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

    def __init__(self, project_name, working_dir, wd_norm, checkout, rank, rows, root_norm=None):
        self.project = project_name
        self.working_dir = working_dir
        self.wd_norm = wd_norm
        self.root_norm = root_norm if root_norm is not None else wd_norm
        self.checkout = checkout
        self.rank = rank
        self.rows = rows
        self.shared_name = False
        self.isolated = checkout.isolated_name(project_name)
        self.orphan = False
        self.services = []

    @property
    def worktree(self):
        if self.rank == 0:
            return None
        return self.working_dir if self.root_norm == self.wd_norm else self.root_norm

    def running(self):
        return any(r["state"] == "running" for r in self.rows)

    def body(self):
        return {
            "project": self.project, "working_dir": self.working_dir, "checkout_root": self.checkout.path,
            "project_id": self.checkout.project_id, "worktree": self.worktree, "isolated": self.isolated,
            "orphan": self.orphan, "shared_name": self.shared_name, "config_files": self.config_files(),
            "services": self.services,
        }

    def config_files(self):
        """Discovery files of the stack's checkout or worktree root; ``[]`` when it is missing or unreadable."""
        if not self.root_norm:
            return []
        files = discovery_files(self.root_norm, isolated=self.isolated)
        if self.wd_norm != self.root_norm and not (files and norm(os.path.dirname(files[0])) == self.wd_norm):
            return []
        return files


def _orphan(stack, remote):
    """The orphan rule; every clause must hold, any doubt means "not an orphan"."""
    checkout = stack.checkout
    if remote or not stack.isolated or stack.root_norm is None:
        return False
    if not within(stack.root_norm, checkout.location):
        return False
    try:
        os.lstat(stack.root_norm)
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
    return stack.root_norm not in listed or listed[stack.root_norm] is True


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
            found = checkout.locate(members[0]["wd_norm"])
            if found is None:
                continue
            depth = len(_parts(found[1]))
            if best is None or (-depth, found[0]) < (-best[0], best[1]):
                best = (depth, found[0], found[1], checkout)
        if best is None:
            continue
        stack = Stack(key[0], members[0]["working_dir"], members[0]["wd_norm"], best[3], best[1], members, best[2])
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
        self.deadline = None
        self._roots = None

    def build(self, rows, **kwargs):
        """Stacks of ``rows`` attributed over every registered root, then limited to this scope (ADR-0085 rule 8).

        Attribution must see the deeper roots (a nested bound checkout) even when only one checkout is asked
        about; the scope only filters what is shown or acted on. The registry is read once per call.
        """
        if self.scope == "all":
            return build_stacks(rows, self.checkouts, **kwargs)
        if self._roots is None:
            mine = {c.project_id: c for c in self.checkouts}
            self._roots = [mine.get(c.project_id, c) for c in all_checkouts(self.deadline)]
            self._roots += [c for pid, c in mine.items() if pid not in {r.project_id for r in self._roots}]
        wanted = {c.project_id for c in self.checkouts}
        return [s for s in build_stacks(rows, self._roots, **kwargs) if s.checkout.project_id in wanted]

    def own(self, stacks):
        """Stacks attributed to this exact path (not its worktrees), including those started from a subfolder."""
        here = norm(str(self.root))
        return [s for s in stacks if s.root_norm is not None and s.root_norm == here]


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
    ctx.deadline = deadline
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

def discover(root, isolated=False):
    """``{source, files, mapped, error}`` for ``root``: a valid ``docker.compose_files`` mapping, then the root compose file (ADR-0085).

    ``source`` is ``mapped``, ``invalid``, ``root`` or ``none``; ``files`` are absolute and empty unless
    ``mapped`` or ``root``; ``mapped`` lists the ``project.json`` entries as written; ``error`` says why an
    invalid mapping was refused. A mapping wins over the root file, and an invalid one never falls back.
    """
    state, relative, absolute, reason = project.compose_files_mapping(root)
    if state == "mapped":
        return {"source": "mapped", "files": _with_extras(root, absolute, isolated), "mapped": relative, "error": None}
    if state == "invalid":
        return {"source": "invalid", "files": [], "mapped": _raw_mapping(root), "error": _safe(reason, 300)}
    base = _root_file(root)
    if base is not None:
        return {"source": "root", "files": _with_extras(root, [os.path.join(root, base)], isolated), "mapped": [], "error": None}
    return {"source": "none", "files": [], "mapped": [], "error": None}


def _root_file(root):
    """The name of the compose file at the top of ``root``, or ``None``."""
    return next((f for f in COMPOSE_FILES if os.path.isfile(os.path.join(root, f))), None)


def _relative_files(root, files):
    """``files`` relative to ``root`` with forward slashes (the path itself when it is not under ``root``)."""
    out = []
    for f in files:
        rel = os.path.relpath(f, root)
        out.append(f if rel.startswith("..") else rel.replace(os.sep, "/"))
    return out


def _with_extras(root, files, isolated):
    """``files`` plus the root override and, for an isolated worktree, ``docker-compose.worktree.yml``; never first."""
    files = list(files)
    if os.path.isfile(os.path.join(root, OVERRIDE_FILE)) and os.path.join(root, OVERRIDE_FILE) not in files:
        files.append(os.path.join(root, OVERRIDE_FILE))
    if isolated and os.path.isfile(os.path.join(root, WORKTREE_FILE)) and os.path.join(root, WORKTREE_FILE) not in files:
        files.append(os.path.join(root, WORKTREE_FILE))
    return files


def _raw_mapping(root):
    """The string entries of an invalid mapping, so the screen can show what is wrong (at most 20)."""
    try:
        value = project.compose_files_value(project.load(root))
    except (DevteamError, OSError):
        return []
    return [_safe(v, 300) for v in value[:project.MAX_COMPOSE_FILES] if isinstance(v, str)] if isinstance(value, list) else []


def discovery_files(root, isolated=False):
    """The compose files local-environment § Discovery Order names, absolute; ``[]`` without a usable mapping or file."""
    return discover(root, isolated)["files"]


def scan_candidates(root):
    """Compose files at the top of ``root``, then one level inside ``infra/``, ``docker/``, ``.docker/``, ``deploy/`` and ``ops/``.

    Relative to ``root``. Suggestions only: nothing here is used until the user maps it. No recursion, and no symlink is followed.
    """
    found = [name for name in COMPOSE_FILES if os.path.isfile(os.path.join(root, name))]
    for name in CANDIDATE_DIRS:
        folder = os.path.join(root, name)
        try:
            if os.path.islink(folder) or not os.path.isdir(folder):
                continue
            entries = sorted(os.listdir(folder))
        except OSError:
            continue
        for entry in entries:
            if not _CANDIDATE_NAME.match(entry):
                continue
            try:
                mode = os.lstat(os.path.join(folder, entry)).st_mode
            except OSError:
                continue
            if stat.S_ISREG(mode):
                found.append("{}/{}".format(name, entry))
    return found[:MAX_CANDIDATES]


def compose_config_digest(files, root, project_name=None, pin=()):
    """``(config, digest)``: the parsed ``docker compose config --format json`` of ``files`` and the sha256 hex of its stdout.

    Either is ``None`` when the call or the parse fails. Stderr is discarded.
    """
    args = ["compose"] + (["-p", project_name] if project_name else [])
    for f in files:
        args += ["-f", f]
    result = run(args + ["config", "--format", "json"], env={"COMPOSE_PROJECT_NAME": None}, cwd=str(root), pin=pin)
    if not result.ok:
        return None, None
    digest = hashlib.sha256(result.stdout.encode("utf-8")).hexdigest()
    try:
        data = json.loads(result.stdout)
    except ValueError:
        return None, digest
    return (data if isinstance(data, dict) else None), digest


def compose_config(files, root, project_name=None, pin=()):
    """The parsed ``docker compose config --format json`` of ``files``, or ``None``."""
    return compose_config_digest(files, root, project_name, pin)[0]


def _worktree_slug(root_norm, checkout):
    if within(root_norm, checkout.location):
        rel = os.path.relpath(root_norm, checkout.location)
        return _slug(rel.replace(os.sep, "/"))
    return _slug(os.path.basename(str(root_norm)))


def isolated_name(checkout, path_norm):
    """The isolated project name a worktree at ``path_norm`` of ``checkout`` derives."""
    return "{}-wt-{}".format(checkout.base, _worktree_slug(path_norm, checkout))


def cmd_project(args, emitter):
    ctx = _open(args)
    rows = []
    if ctx.engine.available:
        try:
            rows = list_containers(pin=ctx.engine.pin)
        except EnvError:
            rows = []
    return _project_body(ctx, rows)


def _map_stack_check(ctx, args, changes):
    """``"checked"`` or ``"skipped"`` (no engine to ask); refuses a change of files while this checkout's own stack runs."""
    ctx.engine = probe()
    if not ctx.engine.available:
        return "skipped"
    try:
        rows = list_containers(pin=ctx.engine.pin)
        stacks = ctx.build(rows, remote=ctx.engine.remote, pin=ctx.engine.pin)
    except EnvError:
        return "skipped"
    running = sorted({s.project for s in ctx.own(stacks) if any(r["state"] == "running" for r in s.rows)})
    if changes and running:
        raise ConflictError(
            "a stack of this checkout is running; its compose files cannot change now",
            hint="take the stack down first: devteam docker down --path {} --project {}".format(_safe(str(ctx.root), 200), running[0]),
            details={"reason": "stack_running", "projects": running},
        )
    return "checked"


def cmd_map(args, emitter):
    """Write or clear ``docker.compose_files`` in ``project.json`` (ADR-0085). Never commits the file."""
    path_text = _safe(args.path or "<dir>", 200)
    if not args.apply:
        raise UsageError(
            "`devteam docker map` has only a write form; read the mapping with `devteam docker project`",
            hint="devteam docker map --apply --path {} --file <relative path> [--file ...] | --clear".format(path_text),
            details={"reason": "apply_required"},
        )
    _canonical_or_refuse(args, "map", True,
                         "devteam docker map --apply --path {} --file <relative path> [--file ...] | --clear".format(path_text))
    files = list(args.file or [])
    if bool(files) == bool(args.clear):
        raise UsageError("pass either --file (one or more) or --clear", details={"reason": "file_or_clear"})
    ctx = _open(args, need_bound=True, probe_engine=False)
    root = str(ctx.root)
    if files:
        _, absolute, reason = project.check_compose_files(root, files)
        if reason is not None:
            raise UsageError(reason, details={"reason": "invalid_mapping"})
        after = _with_extras(root, absolute, False)
    else:
        base = _root_file(root)
        after = _with_extras(root, [os.path.join(root, base)], False) if base else []
    stack_check = _map_stack_check(ctx, args, discover(root)["files"] != after)
    project.set_compose_files(root, None if args.clear else files)
    found = discover(root)
    body = {
        "path": root, "project_file": project.PROJECT_DIR + "/" + project.PROJECT_FILE, "applied": True,
        "cleared": bool(args.clear), "committed": False, "files_source": found["source"],
        "mapped_files": [_safe(f, 500) for f in found["mapped"]], "config_files": found["files"], "stack_check": stack_check,
    }
    if args.clear:
        return body, "cleared the compose file mapping in {} (not committed)".format(body["project_file"])
    return body, "mapped {} compose file(s) in {} (not committed)".format(len(found["mapped"]), body["project_file"])


def _project_body(ctx, rows):
    """The ``project`` response for ``ctx.root`` given the engine's compose containers ``rows``."""
    engine, root = ctx.engine, str(ctx.root)
    root_norm = norm(root)
    checkout = ctx.checkout
    main = str(project.main_checkout(ctx.root))
    if checkout is None:
        checkout = Checkout(None, main)
    in_worktree = checkout.norm is not None and root_norm is not None and root_norm != checkout.norm
    found = discover(root)
    files = found["files"]
    has_compose = bool(files)
    own_wds = {root_norm, norm(os.path.dirname(files[0])) if files else root_norm}
    body = {
        "engine": engine.body(), "path": root, "checkout_root": checkout.path, "project_id": ctx.project_id,
        "worktree": root if in_worktree else None, "has_compose": has_compose, "project": None,
        "config_files": None, "working_dir": root, "isolated": False, "name_source": "default", "conflict": None,
        "files_source": found["source"], "mapped_files": [_safe(f, 500) for f in found["mapped"]], "mapping_error": found["error"],
        "candidates": [_safe(c, 500) for c in scan_candidates(root)],
        "files_in_use": [_safe(f, 500) for f in _relative_files(root, files)], "root_file": _root_file(root),
    }
    if not has_compose:
        return body, "{}: no compose project".format(root)
    iso_name = None
    if in_worktree:
        iso_name = isolated_name(checkout, root_norm)
        has_stack = any(r["project"] == iso_name and r["wd_norm"] in own_wds for r in rows)
        if os.path.isfile(os.path.join(root, WORKTREE_FILE)) or has_stack:
            files = discovery_files(root, isolated=True)
            body.update(project=iso_name, config_files=files, isolated=True, name_source="isolated",
                        files_in_use=[_safe(f, 500) for f in _relative_files(root, files)])
            return body, "{}  (isolated)".format(iso_name)
    folder = _default_name(os.path.basename(root.rstrip("/\\")))
    digest = hashlib.sha256((root_norm or root).encode("utf-8")).hexdigest()[:8]
    name, source = folder or digest, "default" if folder else "unique"
    if engine.available:
        if found["source"] == "mapped":
            declared = _declared_name(root)
        else:
            config = compose_config(files, root)
            declared = config.get("name") if config else None
        if isinstance(declared, str) and declared:
            if declared != name:
                source = "declared"
            name = declared
        taken = sorted(
            {r["working_dir"] for r in rows if r["project"] == name and r["wd_norm"] not in own_wds}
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
            stacks = ctx.build(rows, remote=ctx.engine.remote)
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
    stacks = ctx.build(rows, remote=engine.remote, details=True, pin=engine.pin)
    orphans = [s for s in stacks if s.orphan]
    shown = [s for s in stacks if not s.orphan]
    body["stacks"] = [s.body() for s in shown]
    if getattr(args, "volumes", False):
        roots = all_checkouts()
        for entry, stack in zip(body["stacks"], shown):
            safe = _safe_stack(stack)
            entry["skip_reason"] = None if safe else "unsafe_name"
            entry["volumes"] = _status_volumes(engine, stack, roots) if safe else None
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


def _usage_read(args, pin, deadline, timeout=DEFAULT_TIMEOUT):
    result = run(args, pin=pin, deadline=deadline, timeout=timeout)
    if not result.ok:
        raise EnvError("could not read disk usage ({})".format("timeout" if result.timed_out else "docker {} failed".format(args[0])),
                       details={"reason": _classify_failure(result)})
    return result.stdout.splitlines()


def _image_sizes(lines):
    sizes = {}
    for line in lines:
        cells = line.split("\t")
        if len(cells) >= 2 and cells[0].strip():
            sizes[cells[0].strip()] = _int(cells[1])
    return sizes


def _usage_projects(ctx):
    return {c.project_id: {"project_id": c.project_id, "path": c.path, "stacks": 0, "containers_bytes": 0,
                           "images_bytes": 0, "volumes_bytes": None, "volumes_count": 0, "reclaimable_bytes": None}
            for c in ctx.checkouts}


def _usage_body(engine, mode):
    measured = mode == "full"
    unattributed = {"containers_bytes": 0, "images_bytes": 0, "volumes_bytes": 0 if measured else None,
                    "build_cache_bytes": 0 if measured else None}
    return {"engine": engine.body(), "mode": mode, "projects": [], "unattributed": unattributed,
            "totals": dict(unattributed, reclaimable_bytes=0 if measured else None)}


def cmd_usage(args, emitter):
    full = bool(args.full)
    mode = "full" if full else "fast"
    deadline = None if full else time.monotonic() + USAGE_DEADLINE
    ctx = _open(args, allow_all=True, deadline=deadline)
    engine = ctx.engine
    body = _usage_body(engine, mode)
    if not engine.available:
        if engine.reason == "timeout" and not full:
            raise EnvError("could not read disk usage (timeout)", details={"reason": "timeout"})
        return body, "Docker is unavailable: {}".format(_ENGINE_REASONS.get(engine.reason, ""))
    rows = list_containers(deadline=deadline, pin=engine.pin, size=True)
    stacks = ctx.build(rows, remote=engine.remote, pin=engine.pin)
    owner = {s.project: s for s in stacks if not s.shared_name}
    per = _usage_projects(ctx)
    for stack in stacks:
        if not stack.shared_name:
            entry = per[stack.checkout.project_id]
            entry["stacks"] += 1
            entry["containers_bytes"] += sum(r["size_bytes"] for r in stack.rows)
    containers_total = sum(r["size_bytes"] for r in rows)
    attributed_containers = sum(p["containers_bytes"] for p in per.values())
    unattributed, totals = body["unattributed"], body["totals"]
    unattributed["containers_bytes"] = max(0, containers_total - attributed_containers)
    if full:
        _usage_full(engine, owner, per, body)
    else:
        _usage_fast(engine, owner, per, body, deadline)
    totals["containers_bytes"] = containers_total
    body["projects"] = [per[pid] for pid in sorted(per, key=lambda p: per[p]["path"])]
    human = "\n".join(
        ["{}  containers {}  images {}  volumes {}  reclaimable {}".format(
            p["path"], p["containers_bytes"], p["images_bytes"],
            p["volumes_bytes"] if p["volumes_bytes"] is not None else "not measured",
            p["reclaimable_bytes"] if p["reclaimable_bytes"] is not None else "not measured")
         for p in body["projects"]] + ["unattributed  {}".format(unattributed)])
    return body, human


def _usage_fast(engine, owner, per, body, deadline):
    """Container, image and volume-count reads under one shared deadline; volume and cache sizes stay ``None``."""
    pin = engine.pin
    attributed, by_checkout = {}, {}
    for name in sorted(owner):
        lines = _usage_read(["image", "ls", "--filter", "label={}={}".format(LABEL_PROJECT, name),
                             "--format", IMAGE_FORMAT], pin, deadline)
        sizes = _image_sizes(lines)
        by_checkout.setdefault(owner[name].checkout.project_id, {}).update(sizes)
        attributed.update(sizes)
    all_images = _image_sizes(_usage_read(["image", "ls", "--format", IMAGE_FORMAT], pin, deadline))
    for pid, sizes in by_checkout.items():
        per[pid]["images_bytes"] = sum(sizes.values())
    total = sum(all_images.values())
    body["totals"]["images_bytes"] = total
    body["unattributed"]["images_bytes"] = max(0, total - sum(attributed.values()))
    for line in _usage_read(["volume", "ls", "--filter", "label=" + LABEL_PROJECT, "--format", VOLUME_FORMAT], pin, deadline):
        cells = line.split("\t")
        stack = owner.get(cells[1]) if len(cells) > 1 else None
        if stack:
            per[stack.checkout.project_id]["volumes_count"] += 1


def _usage_full(engine, owner, per, body):
    """``docker system df -v``: every image, volume and build-cache size, attributed by compose label."""
    df = run(["system", "df", "-v", "--format", DF_VERBOSE_FORMAT], timeout=DF_TIMEOUT, pin=engine.pin)
    if not df.ok:
        raise EnvError("could not read disk usage ({})".format("timeout" if df.timed_out else "docker system df failed"),
                       details={"reason": _classify_failure(df)})
    unattributed, totals = body["unattributed"], body["totals"]
    for entry in per.values():
        entry["volumes_bytes"] = 0
        entry["reclaimable_bytes"] = 0
    for line in df.stdout.splitlines():
        cells = line.split("\t")
        kind = cells[0] if cells else ""
        if kind == "B" and len(cells) >= 3:
            unattributed["build_cache_bytes"] += _int(cells[2])
        elif kind in ("I", "V") and len(cells) >= 5:
            size, unused = _int(cells[2]), _int(cells[3]) == 0
            key = "images_bytes" if kind == "I" else "volumes_bytes"
            stack = owner.get(cells[4]) if cells[4] else None
            target = per[stack.checkout.project_id] if stack else unattributed
            target[key] += size
            if stack and kind == "V":
                target["volumes_count"] += 1
            if stack and unused:
                target["reclaimable_bytes"] += size
    for key in ("images_bytes", "volumes_bytes"):
        totals[key] = unattributed[key] + sum(p[key] for p in per.values())
    totals["build_cache_bytes"] = unattributed["build_cache_bytes"]
    totals["reclaimable_bytes"] = sum(p["reclaimable_bytes"] for p in per.values())


# ── logs ─────────────────────────────────────────────────────────────────────

def _mask_line(line, inside, limit=LINE_LIMIT):
    """``(text or None, inside, redacted)`` for one log line; ``inside`` carries a PEM block across calls."""
    if inside or _PEM_BEGIN.search(line):
        return "[redacted]", not _PEM_END.search(line), True
    cleaned = tasks.clean_line(line, limit)
    if cleaned is None:
        return None, False, False
    masked = _KEY_VALUE.sub(r"\1[redacted]", cleaned)
    return masked, False, "[redacted]" in masked and "[redacted]" not in line


def mask_log_lines(lines):
    """Redact ``lines``: PEM blocks first, then ``clean_line``, then ``KEY=value``. Returns ``(lines, count)``."""
    out, count, inside = [], 0, False
    for line in lines:
        text, inside, redacted = _mask_line(line, inside)
        if text is None:
            continue
        count += int(redacted)
        out.append(text)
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
    stacks = ctx.own(ctx.build(list_containers(pin=engine.pin), remote=engine.remote))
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
    stacks = ctx.build(list_containers(pin=engine.pin), remote=engine.remote)
    return next((s for s in stacks if s.project == project_name and s.wd_norm == wd_norm), None)


IDLE_STATES = frozenset({"exited", "created", "dead"})


def _require_idle(engine, project_name):
    """``down --if-idle``: refuse when any container of the project is in another state than ``IDLE_STATES``."""
    busy = sorted({r["service"] or "" for r in list_containers(pin=engine.pin)
                   if r["project"] == project_name and r["state"] not in IDLE_STATES})
    if busy:
        raise ConflictError(
            "{} is in use again; nothing was stopped".format(_safe(project_name, 80)),
            hint="Check `devteam docker status`; drop --if-idle only if the stack should go anyway.",
            details={"reason": "stack_not_idle", "project": project_name,
                     "services": [_safe(s, 80) for s in busy if s]})


NO_COMPOSE_FILES = "no_compose_files"
NO_COMPOSE_FILES_HUMAN = "the stack was started from files devteam cannot match; stop it from its own folder"


FILES_CHANGED = "files_changed"
FILES_CHANGED_HUMAN = "the compose files changed since this stack started; restore them or stop it from its own folder"


def _files_changed(stack, files):
    """The files the stack's containers were started with when they differ from ``files``, else ``None``.

    Compared as normalised sets (order does not matter) against the ``config_files`` label; with no label on any
    container there is nothing to compare and the answer is ``None``.
    """
    current = frozenset(norm(f) or f for f in files)
    started = [frozenset(norm(p) or p for p in row["config_label"].split(",") if p)
               for row in stack.rows if row.get("config_label")]
    differing = [labels for labels in started if labels and labels != current]
    return sorted(differing[0]) if differing and files else None


def _stopped_services(engine, stack):
    """Services of ``stack`` that no longer have a container after a successful ``compose down`` (read afresh)."""
    services = {r["service"] for r in stack.rows if r["service"]}
    try:
        left = {r["service"] for r in list_containers(pin=engine.pin)
                if r["project"] == stack.project and r["wd_norm"] == stack.wd_norm}
    except EnvError:
        return sorted(services)
    return sorted(services - left)


def _unmatched(stack):
    """A stack below its root whose directory no discovery file of the root explains (ADR-0081: never act on it)."""
    return not stack.orphan and stack.wd_norm != stack.root_norm and not stack.config_files()


def _skipped(stack):
    return {"project": stack.project, "kind": "stack", "name": stack.project, "reason": NO_COMPOSE_FILES,
            "message": NO_COMPOSE_FILES_HUMAN}


def cmd_stop(args, emitter):
    _canonical_or_refuse(args, "stop", False, "devteam docker stop --path {}".format(_safe(args.path or "<dir>", 200)))
    ctx = _open(args, need_bound=True)
    engine = ctx.engine
    _require_writable_engine(engine)
    own = ctx.own(ctx.build(list_containers(pin=engine.pin), remote=engine.remote, details=True, pin=engine.pin))
    body = {"engine": engine.body(), "path": str(ctx.root), "stopped": [], "failed": [], "skipped": [], "volumes_kept": True,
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
        files = stack.config_files()
        if not files:
            if _unmatched(stack):
                body["skipped"].append(_skipped(stack))
            else:
                body["failed"].append({"project": stack.project, "kind": "stack", "name": stack.project,
                                       "reason": _safe("no compose file found in the working directory")})
            continue
        if _files_changed(stack, files) is not None:
            body["skipped"].append({"project": stack.project, "kind": "stack", "name": stack.project, "reason": FILES_CHANGED,
                                    "message": FILES_CHANGED_HUMAN})
            continue
        args_ = ["compose", "-p", stack.project]
        for f in files:
            args_ += ["-f", f]
        done = run(args_ + ["down"], pin=engine.pin, timeout=DOWN_TIMEOUT, cwd=stack.wd_norm)
        if done.ok:
            body["stopped"].append({"project": stack.project, "services": _stopped_services(engine, stack)})
        else:
            body["failed"].append({"project": stack.project, "kind": "stack", "name": stack.project,
                                   "reason": _safe("timeout" if done.timed_out else "compose down failed (exit {})".format(done.returncode))})
    human = "stopped: {}{}".format(", ".join(s["project"] for s in body["stopped"]) or "nothing",
                                   "; volumes kept" if body["stopped"] else "")
    if body["skipped"]:
        human += "\nskipped: {}".format("; ".join("{} ({})".format(s["project"], s["message"]) for s in body["skipped"]))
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
    stacks = ctx.build(list_containers(pin=engine.pin), remote=engine.remote, pin=engine.pin)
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
            names.add(isolated_name(checkout, path))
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
    stacks = ctx.build(rows, remote=engine.remote)
    candidates = []
    live = live_isolated_names() if any(s.orphan for s in stacks) else set()
    for stack in stacks:
        if not stack.orphan or (wanted and stack.project not in wanted):
            continue
        if not _safe_stack(stack):
            body["skipped"].append({"project": stack.project, "reason": "unsafe_name"})
        elif stack.shared_name or (live is None and args.apply) or (live is not None and stack.project in live):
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


# ── volumes of an isolated worktree stack (ADR-0125) ─────────────────────────

def _isolated_worktree_stack(stack):
    """True when ``stack`` sits in a linked worktree or the worktree location and carries the name that root derives."""
    if stack.rank == 0 or stack.orphan or not stack.root_norm or stack.root_norm == stack.checkout.norm:
        return False
    return stack.project == isolated_name(stack.checkout, stack.root_norm)


def _name_is_shared(stack, checkouts):
    """True when something besides this stack's root may own its project name, or that cannot be read."""
    if stack.shared_name:
        return True
    for checkout in checkouts:
        listed = checkout.git_worktrees()
        if listed is None:
            if _not_a_repository(checkout.path):
                continue   # it has no worktrees to share the name with
            return True
        for path, prunable in listed.items():
            if not prunable and path not in (checkout.norm, stack.root_norm) and isolated_name(checkout, path) == stack.project:
                return True
    return bool(_checkout_clashes(stack.project, stack.wd_norm, stack.root_norm, checkouts))


def _not_a_repository(path):
    """True only when ``path`` is certainly gone, or neither it nor a parent has a ``.git``; any doubt is False."""
    current = os.path.abspath(path)
    try:
        os.lstat(current)
    except (FileNotFoundError, NotADirectoryError):
        return True
    except OSError:
        return False
    while True:
        try:
            os.lstat(os.path.join(current, ".git"))
            return False
        except (FileNotFoundError, NotADirectoryError):
            pass
        except OSError:
            return False
        parent = os.path.dirname(current)
        if parent == current:
            return True
        current = parent


def _confirmable_volumes(stack, pin=()):
    """Sorted volumes ``docker clean`` would remove for ``stack``; ``None`` when any read fails."""
    result = run(["volume", "ls", "--filter", "label={}={}".format(LABEL_PROJECT, stack.project), "--format", VOLUME_FORMAT],
                 pin=pin)
    if not result.ok:
        return None
    own_ids = {r["id"] for r in stack.rows}
    names = []
    for line in result.stdout.splitlines():
        cells = line.split("\t")
        if len(cells) < 2 or cells[1] != stack.project or not cells[0].startswith(stack.project + "_"):
            continue
        users = run(["ps", "-a", "-q", "--no-trunc", "--filter", "volume={}".format(cells[0])], pin=pin)
        if not users.ok:
            return None
        if all(i in own_ids for i in users.lines()):
            names.append(cells[0])
    return sorted(names)


def _volumes_digest(stack, names):
    payload = {"project": stack.project, "working_dir": stack.wd_norm, "volumes": sorted(names)}
    return hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


def _status_volumes(engine, stack, checkouts):
    if engine.remote or not _isolated_worktree_stack(stack) or _name_is_shared(stack, checkouts):
        return None
    names = _confirmable_volumes(stack, engine.pin)
    return None if names is None else {"names": names, "digest": _volumes_digest(stack, names)}


def _down_expect(args):
    """The ``--expect`` digest when ``--volumes`` was asked for, ``None`` for a plain ``down``."""
    volumes, expect = getattr(args, "volumes", False), getattr(args, "expect", None)
    if not volumes and expect is None:
        return None
    if not volumes or not isinstance(expect, str) or re.fullmatch(r"[0-9a-f]{64}", expect) is None:
        raise UsageError("`down --volumes` and `--expect <digest>` go together",
                         hint="Run `devteam docker status --volumes` first and pass the stack's volumes.digest.",
                         details={"reason": "expect_required"})
    return expect


def _confirmed_volumes(engine, stack, expect):
    """The volume names ``down --volumes`` may remove; every refusal here comes before anything stops."""
    if not _isolated_worktree_stack(stack):
        raise EnvError("only the volumes of a worktree's isolated stack can be removed; nothing was stopped",
                       details={"reason": "not_isolated", "project": stack.project})
    if _name_is_shared(stack, all_checkouts()):
        raise ConflictError(
            "another worktree may use the project name {}; nothing was stopped".format(_safe(stack.project, 80)),
            details={"reason": "shared_project_name", "projects": [stack.project], "cause": "checkout"})
    names = _confirmable_volumes(stack, engine.pin)
    if names is None or _volumes_digest(stack, names) != expect:
        raise ConflictError("the stack's volumes changed or cannot be read; nothing was stopped",
                            hint="Run `devteam docker status --volumes` again and confirm the new list.",
                            details={"reason": "volumes_changed", "project": stack.project})
    return names


def _remove_volumes(engine, project_name, names, body):
    """Remove each confirmed volume that no container uses any more."""
    for name in names:
        users = run(["ps", "-a", "-q", "--no-trunc", "--filter", "volume={}".format(name)], pin=engine.pin)
        if not users.ok:
            reason = "could not check that the volume is unused"
        elif users.lines():
            reason = "still used by a container"
        else:
            done = run(["volume", "rm", "--", name], pin=engine.pin)
            if done.ok:
                body["volumes_removed"].append(name)
                body["volumes_kept"] = False
                continue
            reason = "timeout" if done.timed_out else "removal failed"
        body["failed"].append({"project": project_name, "kind": "volume", "name": name, "reason": reason})


# ── up and down ──────────────────────────────────────────────────────────────

SENSITIVE_PREFIXES = ("/etc", "/proc", "/sys", "/dev", "/root", "/boot", "/var/lib/docker")
RUN_PREFIXES = ("/run", "/var/run")
UNCONFINED_OPTIONS = ("seccomp:unconfined", "apparmor:unconfined", "label:disable", "systempaths:unconfined")
WORKTREE_DOC = ".dev-team-agents/skills/shared/worktree/references/docker-isolation.md"
MAX_REF_FILES = 50
MAX_REF_DEPTH = 5
MAX_REF_BYTES = 1024 * 1024


def _bind_sources(volumes):
    """Host sources of the bind mounts in a service's ``volumes`` (long form, or ``src:dst`` strings)."""
    sources = []
    for entry in volumes if isinstance(volumes, list) else []:
        if isinstance(entry, dict):
            if entry.get("type") == "bind" and isinstance(entry.get("source"), str):
                sources.append(entry["source"])
        elif isinstance(entry, str) and ":" in entry:
            sources.append(entry.split(":", 1)[0])
    return sources


def _named_volume_sources(volumes):
    """Names of the top-level volumes a service mounts (long form ``type: volume``)."""
    return [e["source"] for e in volumes if isinstance(e, dict) and e.get("type") == "volume"
            and isinstance(e.get("source"), str)] if isinstance(volumes, list) else []


def _under(path, prefix):
    return path == prefix or path.startswith(prefix.rstrip("/") + "/")


_DRIVE_PATH = re.compile(r"^[A-Za-z]:(?:/|$)")
_DEVICE_PREFIX = re.compile(r"^//[?.]/(?=[A-Za-z]:)")


def _windows_form(text):
    """The normalised, forward-slashed form of a drive or UNC path; ``None`` for any other path."""
    text = _DEVICE_PREFIX.sub("", text)
    if not (_DRIVE_PATH.match(text) or (text.startswith("//") and text[2:3] not in ("", "/"))):
        return None
    return ntpath.normpath(text).replace("\\", "/")


def _inside(path, working_dir):
    """Whether the normalised bind source ``path`` is the checkout or lies under it."""
    text = (working_dir or "").replace("\\", "/")
    windows = _windows_form(path)
    wd = _windows_form(text)
    if windows is None or wd is None:
        if not (path.startswith("/") and text):
            return False
        return _under(path, posixpath.normpath(text))
    if not _under(windows.lower(), wd.lower()):
        return False
    # A junction or symlink below the checkout may point anywhere; only a Windows host can resolve it.
    if not _is_windows():
        return True
    real, root = norm(windows.replace("/", "\\")), norm(wd.replace("/", "\\"))
    return real is not None and (real == root or within(real, root))


def _mount_flags(source, working_dir):
    """``[(flag, detail)]`` for one bind source: at most one, the most specific that applies."""
    text = source.replace("\\", "/")
    if text.lower().startswith(("//./pipe/", "//?/pipe/")):
        return [("npipe_mount", _safe(source, 200))]
    windows = _windows_form(text)
    if text.rstrip("/") == "" or (windows is not None and re.fullmatch(r"[A-Za-z]:/?", windows)):
        return [("host_root_mount", None)]
    if source.endswith("docker.sock"):
        return [("docker_socket_mount", None)]
    path = windows or (posixpath.normpath(text) if text.startswith("/") else text)
    if path.endswith(".sock") or any(_under(path, p) for p in RUN_PREFIXES):
        return [("socket_mount", _safe(source, 200))]
    if _inside(path, working_dir):
        return []
    home = os.path.expanduser("~").replace("\\", "/").rstrip("/")
    if windows is not None:
        sensitive = bool(home) and _under(windows.lower(), home.lower())
    else:
        sensitive = any(_under(path, p) for p in SENSITIVE_PREFIXES) or bool(home and _under(path, home))
    if sensitive:
        return [("sensitive_mount", _safe(source, 200))]
    return [("bind_outside_checkout", _safe(source, 200))]


def _driver_binds_host(options):
    if not isinstance(options, dict) or not options.get("device"):
        return False
    mount_options = str(options.get("o") or "").replace(" ", "").split(",")
    return any(o in ("bind", "rbind") for o in mount_options) or str(options.get("type") or "") in ("none", "bind")


def _device_names(devices):
    names = []
    for entry in devices if isinstance(devices, list) else []:
        value = entry.get("source") if isinstance(entry, dict) else entry
        if isinstance(value, str) and value:
            names.append(value)
    return sorted(set(names))


def _hook_privileged(service):
    for key in ("post_start", "pre_stop"):
        hooks = service.get(key)
        if isinstance(hooks, list) and any(isinstance(h, dict) and h.get("privileged") is True for h in hooks):
            return True
    return False


def _service_risks(label, service, working_dir, bound_volumes, found):
    if service.get("privileged") is True:
        found.add((label, "privileged", None))
    for source in _bind_sources(service.get("volumes")):
        for flag, detail in _mount_flags(source, working_dir):
            found.add((label, flag, detail))
    for volume in _named_volume_sources(service.get("volumes")):
        if volume in bound_volumes:
            found.add((label, "volume_driver_bind", _safe(volume, 100)))
    if service.get("network_mode") == "host":
        found.add((label, "network_mode_host", None))
    if service.get("pid") == "host":
        found.add((label, "pid_host", None))
    for key, flag in (("userns_mode", "userns_host"), ("ipc", "ipc_host"), ("uts", "uts_host"), ("cgroup", "cgroup_host")):
        if service.get(key) == "host":
            found.add((label, flag, None))
    shared = sorted({service[k] for k in ("network_mode", "pid", "ipc")
                     if isinstance(service.get(k), str) and service[k].startswith(("container:", "service:"))})
    if shared:
        found.add((label, "shared_namespace", _safe(", ".join(shared), 200)))
    caps = [c for c in service.get("cap_add") or [] if isinstance(c, str)]
    if caps:
        found.add((label, "cap_add", _safe(", ".join(sorted(caps)), 200)))
    devices = _device_names(service.get("devices"))
    if devices:
        found.add((label, "devices", _safe(", ".join(devices), 200)))
    options = sorted({str(o) for o in service.get("security_opt") or []
                      if str(o).replace("=", ":", 1).lower() in UNCONFINED_OPTIONS})
    if options:
        found.add((label, "security_opt_unconfined", _safe(", ".join(options), 200)))
    if _hook_privileged(service):
        found.add((label, "privileged_hook", None))
    provider = service.get("provider")
    if provider:  # Compose runs a program on the host to provide the service, on `up` and on `down`
        kind = provider.get("type") if isinstance(provider, dict) else None
        found.add((label, "provider", _safe(str(kind), 100) if kind else None))
    if service.get("use_api_socket") is True:
        found.add((label, "use_api_socket", None))
    build = service.get("build")
    if build:
        context = build.get("context") if isinstance(build, dict) else build
        detail = "."
        if isinstance(context, str) and context:
            detail = context
            if os.path.isabs(context):
                try:
                    detail = os.path.relpath(context, working_dir)
                except ValueError:  # Windows: another drive, or a UNC share
                    pass
        found.add((label, "build", _safe(detail, 200)))
        if isinstance(build, dict):
            if build.get("ssh"):
                found.add((label, "build_ssh", None))
            if build.get("network") == "host":
                found.add((label, "build_network_host", None))
            entitlements = sorted(e for e in build.get("entitlements") or [] if isinstance(e, str))
            if entitlements:
                found.add((label, "build_entitlements", _safe(", ".join(entitlements), 200)))
    for entry in service.get("ports") or []:
        if isinstance(entry, dict) and entry.get("published") not in (None, "") \
                and str(entry.get("host_ip") or "") in ("", "0.0.0.0", "::"):
            found.add((label, "all_interfaces_port", _safe(str(entry["published"]), 20)))


def _outside_file_risks(config, working_dir, found):
    """Secrets and configs read from a host file outside the checkout, symlinks resolved."""
    base = os.path.normcase(os.path.realpath(working_dir)) if working_dir else None
    for key, flag in (("secrets", "secret_outside_checkout"), ("configs", "config_outside_checkout")):
        entries = (config or {}).get(key)
        for name, entry in (entries.items() if isinstance(entries, dict) else []):
            file = entry.get("file") if isinstance(entry, dict) else None
            if not isinstance(file, str) or not file:
                continue
            real = os.path.normcase(os.path.realpath(os.path.join(base, file))) if base else None
            if real is None or not real.startswith(base.rstrip(os.sep) + os.sep):
                found.add((None, flag, _safe("{}: {}".format(name, file), 200)))


def compose_risks(config, working_dir):
    """The risky settings ``config`` carries, as ``[{service, flag, detail}]`` sorted by service then flag.

    Only service names and the inputs of each flag are read: never ``environment``, ``env_file`` contents or labels.
    A service name Compose would not produce is shown sanitized rather than dropped: a risk never disappears.
    """
    found = set()
    top_volumes = (config or {}).get("volumes")
    bound = {n for n, v in (top_volumes.items() if isinstance(top_volumes, dict) else [])
             if isinstance(v, dict) and _driver_binds_host(v.get("driver_opts"))}
    for name, service in ((config or {}).get("services") or {}).items():
        if isinstance(service, dict):
            _service_risks(name if SERVICE_RE.match(str(name)) else _safe(str(name), 80), service, working_dir, bound, found)
    _outside_file_risks(config, working_dir, found)
    return [{"service": n, "flag": f, "detail": d}
            for n, f, d in sorted(found, key=lambda t: (t[0] or "", t[1], t[2] or ""))]


# ── include / extends: a text scan that executes nothing ─────────────────────
#
# `docker compose config` resolves `include` and `extends.file`, including remote ones (git, oci, http),
# so a compose file can make the CLI fetch and read what the user never listed. Before any `compose config`
# the discovery files are therefore scanned here. PyYAML is not available to the stdlib-only CLI, so this is
# a conservative TEXT scan, not a YAML parser. What it reads: JSON-formatted files (structurally), and for
# block-style YAML a top-level `include:` (scalar, flow list, or block list of strings or `path:` mappings)
# and every `extends:` with a `file:` key. What it does not do, and treats as a refusal instead of a pass:
# anchors, aliases, tags and block scalars in those positions, flow mappings, interpolation (`$`) in a
# reference, a key that appears more often than it could be read, unreadable or non-UTF-8 files, more than
# MAX_REF_FILES files or MAX_REF_DEPTH levels of nesting. Over-inclusion is accepted (an `env_file` entry of an
# include is listed and scanned like a file); under-inclusion is not. Nothing is fetched or executed here.

class _Unparseable(Exception):
    pass


def _is_remote_ref(ref):
    if "://" in ref or ("@" in ref and ":" in ref and not re.match(r"^[A-Za-z]:[\\/]", ref)):
        return True
    return re.match(r"^[A-Za-z][A-Za-z0-9+.-]*:(?![\\/])", ref) is not None and not re.match(r"^[A-Za-z]:[\\/]", ref)


def _unquote(value):
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
        return value[1:-1]
    return value


def _strip_comment(line):
    quote = None
    for i, ch in enumerate(line):
        if quote:
            if ch == quote:
                quote = None
        elif ch in "'\"":
            quote = ch
        elif ch == "#" and (i == 0 or line[i - 1] in " \t"):
            return line[:i]
    return line


def _flow_items(text):
    """Items of a single-line flow list ``[a, b]``; anything nested is unparseable."""
    text = text.strip()
    if not (text.startswith("[") and text.endswith("]")):
        raise _Unparseable("flow list")
    inner = text[1:-1]
    if any(c in inner for c in "{}[]&*!|>"):
        raise _Unparseable("nested flow value")
    return [_unquote(i) for i in inner.split(",") if i.strip()]


def _scalar_ref(value):
    value = value.strip()
    if not value or value[0] in "&*!|>{[":
        raise _Unparseable("unsupported scalar")
    return _unquote(value)


def _structure_refs(data):
    refs = []
    if not isinstance(data, dict):
        raise _Unparseable("not a mapping")
    include = data.get("include")
    for item in ([] if include is None else include if isinstance(include, list) else [include]):
        if isinstance(item, str):
            refs.append(item)
        elif isinstance(item, dict) and isinstance(item.get("path"), str):
            refs.append(item["path"])
        elif isinstance(item, dict) and isinstance(item.get("path"), list) and all(isinstance(p, str) for p in item["path"]):
            refs.extend(item["path"])
        else:
            raise _Unparseable("include entry")
    services = data.get("services")
    for service in (services.values() if isinstance(services, dict) else []):
        extends = service.get("extends") if isinstance(service, dict) else None
        if isinstance(extends, dict) and "file" in extends:
            if not isinstance(extends["file"], str):
                raise _Unparseable("extends file")
            refs.append(extends["file"])
    return refs


_KEY = re.compile(r"""^["']?([A-Za-z_][A-Za-z0-9_-]*)["']?\s*:(?:\s+(.*))?$""")


_KEY_START = r"(?:^[ \t]*(?:-[ \t]+)*|[{,][ \t]*)"
_HIDDEN_KEYS = (
    re.compile(r"(?m)" + _KEY_START + r"\"(?:[^\"\\\n]|\\.)*\\(?:[^\"\n]|\\.)*\"[ \t]*:"),  # escaped double-quoted key
    re.compile(r"(?m)" + _KEY_START + r"\*[^\s,:\[\]{}]+[ \t]*:(?:\s|$)"),  # alias used as a key
    re.compile(r"(?m)" + _KEY_START + r"\?(?:\s|$)"),  # explicit `?` key
)


def _refuse_hidden_keys(text):
    """YAML lets a key be spelled so that the text no longer says ``include``/``extends`` (escapes, aliases, ``?``)."""
    flat = "\n".join(_strip_comment(raw) for raw in text.splitlines())
    if any(pattern.search(flat) for pattern in _HIDDEN_KEYS):
        raise _Unparseable("a mapping key is an alias, an explicit `?` key or an escaped quoted key, "
                           "so the scan cannot tell what it names")


def _content_lines(text):
    """``[(indent, content)]`` of the lines of a YAML text that hold anything but a comment."""
    lines = []
    for raw in text.splitlines():
        content = _strip_comment(raw).rstrip()
        if content.strip() and content.strip() not in ("---", "..."):
            lines.append((len(content) - len(content.lstrip(" ")), content.strip()))
    return lines


def _yaml_refs(text):
    _refuse_hidden_keys(text)
    lines = _content_lines(text)
    refs, handled = [], 0
    for index, (indent, content) in enumerate(lines):
        key = _KEY.match(content)
        if key is None:
            continue
        name, value = key.group(1), (key.group(2) or "").strip()
        if name == "include" and indent == 0:
            handled += 1
            if value.startswith("["):
                refs.extend(_flow_items(value))
            elif value:
                refs.append(_scalar_ref(value))
            else:
                for _, entry in _block_after(lines, index, 0):
                    refs.extend(_include_entry_refs(entry))
        elif name == "extends":
            handled += 1
            if value.startswith("{"):
                if not value.endswith("}"):
                    raise _Unparseable("extends flow map")
                match = re.search(r"""["']?\bfile\b["']?\s*:\s*([^,}]+)""", value)
                if match:
                    refs.append(_scalar_ref(match.group(1)))
            elif value:
                _scalar_ref(value)
            else:
                for _, entry in _block_after(lines, index, indent):
                    sub = _KEY.match(entry)
                    if sub and sub.group(1) == "file":
                        refs.append(_scalar_ref(sub.group(2) or ""))
    if len(re.findall(r"""\b(?:include|extends)\b["']?\s*:""", "\n".join(c for _, c in lines))) > handled:
        raise _Unparseable("include/extends in a position the scan does not read")
    return refs


def _block_after(lines, index, indent):
    """Lines nested under ``lines[index]``: deeper than ``indent``, or ``- `` items at the same level."""
    out = []
    for ind, content in lines[index + 1:]:
        if ind > indent or (ind == indent and (content.startswith("- ") or content == "-")):
            out.append((ind, content))
        else:
            break
    return out


def _include_entry_refs(entry):
    while entry.startswith("- ") or entry == "-":
        entry = entry[1:].lstrip()
    if not entry:
        return []
    key = _KEY.match(entry)
    if key:
        if key.group(1) != "path":
            return []
        value = (key.group(2) or "").strip()
        if not value:
            return []
        return _flow_items(value) if value.startswith("[") else [_scalar_ref(value)]
    return [_scalar_ref(entry)]


def _file_references(text):
    if text.lstrip().startswith("{"):
        try:
            return _structure_refs(json.loads(text))
        except ValueError:
            raise _Unparseable("json")
    return _yaml_refs(text)


def scan_references(files):
    """``(included, flagged)``: local files the discovery ``files`` pull in (absolute), and what refuses the run."""
    included, flagged = [], []
    seen = {os.path.normpath(f) for f in files}
    queue = [(f, 0) for f in files]
    while queue and not flagged:
        path, depth = queue.pop(0)
        if depth > MAX_REF_DEPTH:
            flagged.append("{}: nested more than {} levels".format(os.path.basename(path), MAX_REF_DEPTH))
            break
        if depth and not os.path.isfile(path):
            continue
        try:
            with open(path, "rb") as fh:
                raw = fh.read(MAX_REF_BYTES + 1)
            if len(raw) > MAX_REF_BYTES:
                raise _Unparseable("too large")
            refs = _file_references(raw.decode("utf-8"))
        except (OSError, UnicodeDecodeError, _Unparseable) as exc:
            flagged.append("{}: include/extends could not be read as local paths{}".format(
                os.path.basename(path), " ({})".format(exc) if isinstance(exc, _Unparseable) and str(exc) else ""))
            break
        for ref in refs:
            if not ref or "$" in ref or ref.startswith("~") or _is_remote_ref(ref):
                flagged.append(ref or "(empty reference)")
                continue
            target = os.path.normpath(os.path.join(os.path.dirname(path), ref))
            if target in seen:
                continue
            seen.add(target)
            included.append(target)
            queue.append((target, depth + 1))
        if len(seen) > MAX_REF_FILES:
            flagged.append("more than {} referenced files".format(MAX_REF_FILES))
    return included, flagged


def _env_file_refs(text):
    """The ``env_file`` paths a compose file names, by the same text scan; raises when it cannot tell."""
    refs = []
    if text.lstrip().startswith("{"):
        found = []

        def collect(node):
            if "env_file" in node:
                found.append(node["env_file"])
            return node

        json.loads(text, object_hook=collect)
        for value in found:
            for item in value if isinstance(value, list) else [value]:
                item = item.get("path") if isinstance(item, dict) else item
                if not isinstance(item, str):
                    raise _Unparseable("env_file")
                refs.append(item)
        return refs
    _refuse_hidden_keys(text)
    lines = _content_lines(text)
    handled = 0
    for index, (indent, content) in enumerate(lines):
        key = _KEY.match(re.sub(r"^(?:-\s+)+", "", content))
        if key is None or key.group(1) != "env_file":
            continue
        handled += 1
        value = (key.group(2) or "").strip()
        if value.startswith("["):
            refs.extend(_flow_items(value))
            continue
        if value:
            refs.append(_scalar_ref(value))
            continue
        nested = _block_after(lines, index, indent)
        if not nested:
            raise _Unparseable("env_file")
        for _, entry in nested:
            item = re.sub(r"^(?:-\s+)+", "", entry)
            sub = _KEY.match(item)
            if sub is None:
                refs.append(_scalar_ref(item))
            elif sub.group(1) == "path":
                refs.append(_scalar_ref(sub.group(2) or ""))
            elif sub.group(1) not in ("required", "format"):
                raise _Unparseable("env_file")
    if len(re.findall(r"""\benv_file\b["']?\s*:""", "\n".join(c for _, c in lines))) > handled:
        raise _Unparseable("env_file")
    return refs


def _env_file_risks(root, files):
    """``env_file`` entries that leave the checkout, symlinks resolved, and those the scan cannot place.

    Compose drops the key from the resolved configuration, so the source files are read: the compose files and
    everything they include or extend.
    """
    if not files:
        return []
    checkout = os.path.normcase(os.path.realpath(str(root))).rstrip(os.sep) + os.sep
    texts, found = [], set()
    for path in list(files) + [p for p in scan_references(files)[0] if os.path.isfile(p)]:
        try:
            with open(path, "rb") as fh:
                texts.append((path, fh.read(MAX_REF_BYTES).decode("utf-8")))
        except (OSError, UnicodeDecodeError):
            found.add("{}: could not be read".format(os.path.basename(path)))
    # An include may move its project directory, and relative paths with it.
    moved = any("project_directory" in text for _, text in texts)
    for path, text in texts:
        try:
            refs = _env_file_refs(text)
        except (ValueError, RecursionError, _Unparseable):
            found.add("{}: env_file could not be read".format(os.path.basename(path)))
            continue
        # Compose resolves a top-level file against the first file's folder, a referenced one against its own.
        folder = os.path.dirname(files[0] if path in files else path)
        for ref in refs:
            if not ref or "$" in ref or ref.startswith("~") or (moved and not os.path.isabs(ref)) \
                    or not os.path.normcase(os.path.realpath(os.path.join(folder, ref))).startswith(checkout):
                found.add(ref)
    return [{"service": None, "flag": "env_file_outside_checkout", "detail": _safe(ref, 200)}
            for ref in sorted(found)]


def _guard_references(files):
    included, flagged = scan_references(files)
    if flagged:
        raise EnvError(
            "a compose file includes or extends something that is not a plain local file; nothing was read or started",
            hint="Run `docker compose config` yourself after reviewing the reference, or replace it with a local file.",
            details={"reason": "remote_include", "references": [_safe(r, 200) for r in flagged[:20]]},
        )
    return included


def _stack_refusals(stack, rows, args_path, shared=True):
    """Refuse an orphan or compose-less stack (3) and, for ``down``, a project name another working directory uses (4)."""
    if stack.orphan:
        raise EnvError("the stack's working directory is gone: it is an orphan worktree stack",
                       hint="devteam docker clean --orphans --path {}".format(_safe(args_path or "<dir>", 200)),
                       details={"reason": "orphan", "project": stack.project})
    if not stack.config_files():
        raise EnvError("no compose file found in the stack's working directory",
                       details={"reason": "no_compose", "project": stack.project})
    if shared:
        _refuse_shared(stack.project, stack.wd_norm, rows)


def _refuse_shared(project_name, wd_norm, rows):
    other = sorted({r["working_dir"] for r in rows
                    if r["project"] == project_name and (r["wd_norm"] is None or r["wd_norm"] != wd_norm)})
    if other:
        raise ConflictError(
            "another checkout's containers use the project name {}; nothing was changed".format(_safe(project_name, 80)),
            hint="Rename one of the projects, or act from the checkout the stack belongs to.",
            details={"reason": "shared_project_name", "projects": [project_name], "cause": "containers"},
        )


def _declared_name(path):
    """The top-level ``name:`` of the discovery files of ``path`` by text, or ``None``. Executes nothing."""
    name = None
    for file in discovery_files(path):
        try:
            with open(file, "rb") as fh:
                text = fh.read(MAX_REF_BYTES).decode("utf-8", "replace")
        except OSError:
            continue
        match = re.search(r"""(?m)^name:\s*["']?([A-Za-z0-9][A-Za-z0-9_.-]*)["']?\s*(?:#.*)?$""", text)
        if match:
            name = match.group(1).lower()
    return name


def _name_for_path(path, checkout):
    """The project name a checkout or worktree at ``path`` would use, derived without running Compose."""
    if not discovery_files(path):
        return None
    path_norm = norm(path)
    if path_norm != checkout.norm and os.path.isfile(os.path.join(path, WORKTREE_FILE)):
        return isolated_name(checkout, path_norm)
    folder = _default_name(os.path.basename(str(path).rstrip("/\\")))
    return _declared_name(path) or folder or hashlib.sha256((path_norm or str(path)).encode("utf-8")).hexdigest()[:8]


def _checkout_clashes(project_name, wd_norm, root_norm=None, checkouts=None):
    """Registered checkouts and git worktrees, other than ``wd_norm`` and ``root_norm``, whose project name resolves to ``project_name``."""
    found = set()
    for checkout in all_checkouts() if checkouts is None else checkouts:
        paths = {checkout.norm} if checkout.norm else set()
        paths.update(p for p, prunable in (checkout.git_worktrees() or {}).items() if not prunable)
        for path in paths:
            if path and path not in (wd_norm, root_norm) and os.path.isdir(path) and _name_for_path(path, checkout) == project_name:
                found.add(path)
    return sorted(found)


def _labelled(kind, project_name, pin):
    """Names of the ``kind`` ('network'|'volume') carrying the compose project label ``project_name``."""
    result = run([kind, "ls", "--filter", "label={}={}".format(LABEL_PROJECT, project_name), "--format",
                  NETWORK_FORMAT if kind == "network" else VOLUME_FORMAT], pin=pin)
    if not result.ok:
        raise EnvError("could not list the {}s that carry the project name".format(kind), details={"reason": "engine_unreadable"})
    names = set()
    for line in result.stdout.splitlines():
        cells = line.split("\t")
        if kind == "network" and len(cells) >= 3 and cells[2] == project_name:
            names.add(cells[1])
        elif kind == "volume" and len(cells) >= 2 and cells[1] == project_name:
            names.add(cells[0])
    return sorted(names)


def _refuse_shared_up(engine, project_name, wd_norm, rows, root_norm=None):
    """``up``'s shared-name rule: containers, or another checkout resolving to the name.

    Returns the volume and network names already carrying the project label when this working directory has no
    container under the name: ``up`` reuses them and says so as a risk, it does not refuse (they are usually this
    checkout's own, kept by ``stop``/``down``).
    """
    _refuse_shared(project_name, wd_norm, rows)
    clashes = _checkout_clashes(project_name, wd_norm, root_norm)
    if clashes:
        raise ConflictError(
            "{} is also the project name of another checkout; nothing was changed".format(_safe(project_name, 80)),
            hint="Rename one of the projects, or act from the checkout the stack belongs to.",
            details={"reason": "shared_project_name", "projects": [project_name], "cause": "checkout",
                     "checkouts": [_safe(c, 500) for c in clashes[:10]]})
    if any(r["project"] == project_name and r["wd_norm"] == wd_norm for r in rows):
        return []
    return _labelled("volume", project_name, engine.pin) + _labelled("network", project_name, engine.pin)


def _valid_projects(stacks, own_name=None):
    names = {s.project for s in stacks if not s.orphan}
    if own_name:
        names.add(own_name)
    return sorted(names)


def _unknown_project(name, valid):
    return UsageError(
        "{} is not a stack of this checkout or its worktrees".format(_safe(name, 80)),
        details={"reason": "unknown_project", "valid_projects": valid},
    )


def _named_stack(stacks, name):
    named = [s for s in stacks if s.project == name]
    if len(named) > 1:
        raise ConflictError("several working directories carry the project name {}; nothing was changed".format(_safe(name, 80)),
                            details={"reason": "shared_project_name", "projects": [name], "cause": "containers"})
    return named[0] if named else None


def _compose_ready(engine):
    if not engine.compose_version:
        raise EnvError("Docker Compose v2 is missing", hint="Install the `docker compose` plugin; the legacy `docker-compose` is not supported.",
                       details={"reason": "compose_missing"})


def _compose_args(project_name, files):
    args_ = ["compose", "-p", project_name]
    for f in files:
        args_ += ["-f", f]
    return args_


def _up_target(ctx, engine, args):
    """Resolve what ``up`` acts on from labels read now. Returns a dict; raises the contract's refusals."""
    rows = list_containers(pin=engine.pin)
    stacks = ctx.build(rows, remote=engine.remote, pin=engine.pin)
    resolution = _project_body(ctx, rows)[0]
    own_name = resolution["project"] if resolution["has_compose"] else None
    stack = None
    if args.project:
        stack = _named_stack(stacks, args.project)
        if stack is None and own_name != args.project:
            raise _unknown_project(args.project, _valid_projects(stacks, own_name))
    else:
        own = ctx.own(stacks)
        if len(own) > 1:
            raise UsageError("this checkout has several stacks; name one with --project",
                             details={"reason": "project_required", "valid_projects": _valid_projects(stacks, own_name)})
        stack = own[0] if own else None
    if stack is not None:
        _stack_refusals(stack, rows, args.path, shared=False)
        reused = _refuse_shared_up(engine, stack.project, stack.wd_norm, rows, stack.root_norm)
        return {"reused": reused, "rows": rows, "stack": stack, "project": stack.project, "new_stack": False, "name_source": "attributed",
                "working_dir": stack.wd_norm, "root": stack.root_norm, "worktree": stack.worktree, "files": stack.config_files()}
    if not resolution["has_compose"] or not resolution["config_files"]:
        raise EnvError("no compose file found in {}".format(_safe(str(ctx.root), 200)), details={"reason": "no_compose"})
    if resolution["worktree"] is not None:
        raise EnvError("this worktree has no containers; `devteam docker up` does not start a worktree stack",
                       hint=WORKTREE_DOC, details={"reason": "worktree_not_started", "hint": WORKTREE_DOC})
    root = norm(str(ctx.root)) or str(ctx.root)
    wd = norm(os.path.dirname(resolution["config_files"][0])) or root
    reused = _refuse_shared_up(engine, resolution["project"], wd, rows, root)
    return {"reused": reused, "rows": rows, "stack": None, "project": resolution["project"], "new_stack": True,
            "name_source": resolution["name_source"], "working_dir": wd, "root": root, "worktree": resolution["worktree"],
            "files": resolution["config_files"]}


def _up_services(config, rows, project_name, wd_norm):
    """``[{service, state, build}]`` of the compose configuration, with the state of each service's container."""
    states = {}
    for row in rows:
        if row["project"] == project_name and row["wd_norm"] == wd_norm and row["service"]:
            states[row["service"]] = row["state"]
    services = (config or {}).get("services") or {}
    return [{"service": name, "state": states.get(name), "build": bool(isinstance(svc, dict) and svc.get("build"))}
            for name, svc in sorted(services.items()) if SERVICE_RE.match(str(name))]


def _up_body(engine, path, applied):
    return {"engine": engine.body(), "path": path, "applied": applied, "project": None, "name_source": "default",
            "new_stack": False, "working_dir": None, "worktree": None, "config_files": [], "included_files": [],
            "services": [], "risks": [], "config_digest": None, "started": [], "failed": []}


def _prepare_up(ctx, engine, args):
    """Scan, resolve the target and read its configuration: ``(target, config, digest, included)``.

    The references of this checkout's own files are checked before ``_up_target`` (which runs ``compose config``
    to resolve the name), those of the target's files before the configuration the preview describes is read.
    """
    own_files = discovery_files(str(ctx.root), isolated=True)
    included = _guard_references(own_files)
    target = _up_target(ctx, engine, args)
    extra = [f for f in target["files"] if f not in own_files]
    if extra:
        included += [i for i in _guard_references(own_files + extra) if i not in included]
    config, digest = compose_config_digest(target["files"], target["working_dir"], target["project"], engine.pin)
    if config is None:
        raise EnvError("the compose configuration could not be read", hint="Run `docker compose config` in the working directory to see why.",
                       details={"reason": "config_unreadable"})
    return target, config, digest, included


def _root_file_risk(root):
    """The ``root_file_ignored`` risk (no service): a mapping is in use while a compose file also sits at the root."""
    found = discover(str(root))
    base = _root_file(str(root))
    if found["source"] != "mapped" or base is None:
        return []
    return [{"service": None, "flag": "root_file_ignored",
             "detail": _safe("project.json maps {}; {} at the root is not used".format(", ".join(found["mapped"]), base), 500)}]


def _reuse_risks(names):
    """The ``reuses_volumes`` risk (no service, listed first) for leftover volumes and networks of the name."""
    if not names:
        return []
    return [{"service": None, "flag": "reuses_volumes", "detail": _safe(", ".join(names[:50]), 500)}]


def preview_risks(root, target, config):
    """The ``risks`` of an ``up`` preview."""
    return (_reuse_risks(target["reused"]) + _root_file_risk(root) + compose_risks(config, target["root"])
            + _env_file_risks(target["root"], target["files"]))


def _expect_digest(args):
    expect = getattr(args, "expect", None)
    if not isinstance(expect, str) or re.fullmatch(r"[0-9a-f]{64}", expect) is None:
        raise UsageError("`up --apply` needs --expect <config_digest> from the preview",
                         hint="Run `devteam docker up --path <dir>` first and pass its config_digest.",
                         details={"reason": "expect_required"})
    return expect


def _config_changed():
    return ConflictError("the compose configuration changed since the preview; nothing was started",
                         hint="Preview again, review the risks and pass the new config_digest.",
                         details={"reason": "config_changed"})


STREAM_LINE_LIMIT = 500
STREAM_MAX_EVENTS = 5000
STREAM_ENV = {"COMPOSE_PROGRESS": "plain", "COMPOSE_ANSI": "never", "BUILDKIT_PROGRESS": "plain"}
_ANSI = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)|\x1b[@-Z\\-_]")
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]")


class _OutputSink:
    """Turns the lines compose writes into ``output`` events: cleaned, redacted, cut, blank ones skipped, at most 5000 sent."""

    def __init__(self, emitter):
        self.emitter = emitter
        self.emitted = 0
        self.dropped = 0
        self._inside = False

    def overflow(self):
        self.dropped += 1

    def add(self, raw):
        if not raw.strip():
            return
        if self.emitted >= STREAM_MAX_EVENTS:
            self.dropped += 1
            return
        text = _CONTROL.sub("", _ANSI.sub("", raw))
        line, self._inside, _ = _mask_line(text, self._inside, STREAM_LINE_LIMIT)
        if line is None:
            return
        self.emitted += 1
        self.emitter.stream({"event": "output", "line": line}, human=line)


def _streamed(args, emitter, command):
    """Run ``command(args, emitter, sink)``; with ``--stream`` its body is sent as the closing ``result`` event."""
    if not getattr(args, "stream", False):
        return command(args, emitter, None)
    sink = _OutputSink(emitter)
    body, human = command(args, emitter, sink)
    body = dict(body, event="result", output_lines=sink.emitted, output_dropped=sink.dropped, ok=not body.get("failed"))
    emitter.stream(body, human)
    return body, human


def _compose_call(sink, args_, *, pin, timeout, cwd):
    if sink is None:
        return run(args_, pin=pin, timeout=timeout, cwd=cwd)
    return run_stream(args_, pin=pin, timeout=timeout, cwd=cwd, env=STREAM_ENV, on_line=sink.add, on_overflow=sink.overflow)


def cmd_up(args, emitter):
    if getattr(args, "stream", False) and not args.apply:
        raise UsageError("--stream needs --apply: only a started stack has output to follow",
                         hint="devteam docker up --apply --stream ...", details={"reason": "stream_requires_apply"})
    return _streamed(args, emitter, _cmd_up)


def cmd_down(args, emitter):
    return _streamed(args, emitter, _cmd_down)


@contextlib.contextmanager
def _up_lock(project_name):
    """One ``up --apply`` at a time per compose project (ADR-0127): never waits for a live holder.

    A lock left by a dead process is taken over 30 s after it was taken.
    """
    name = hashlib.sha256(project_name.encode("utf-8")).hexdigest()[:24]
    held = Lock(paths.locks_dir() / "docker-up-{}.lock".format(name), timeout=0, stale_after=UP_LOCK_STALE)
    try:
        held.acquire()
    except ConflictError as exc:
        if exc.__cause__ is not None:  # the lock could not be created at all, not a second caller
            raise
        raise ConflictError(
            "another `up` of this compose project is running; nothing was started",
            hint="Wait for it, then check `devteam docker status`.",
            details={"reason": "up_in_progress", "project": project_name},
        ) from None
    try:
        yield
    finally:
        held.release()


def _cmd_up(args, emitter, sink):
    apply = bool(args.apply)
    if apply:
        _canonical_or_refuse(args, "up", True,
                             "devteam docker up --apply --path {} --project <name> --expect <digest> [--stream]".format(_safe(args.path or "<dir>", 200)))
        expect = _expect_digest(args)
    if args.project is not None and not PROJECT_RE.match(args.project):
        raise UsageError("invalid --project name {!r}".format(_safe(args.project, 60)))
    ctx = _open(args, need_bound=True)
    engine = ctx.engine
    body = _up_body(engine, str(ctx.root), apply)
    if apply:
        _require_writable_engine(engine)
    elif not engine.available:
        return body, "Docker is unavailable: {}".format(_ENGINE_REASONS.get(engine.reason, ""))
    _compose_ready(engine)
    target, config, digest, included = _prepare_up(ctx, engine, args)
    if apply and digest != expect:
        raise _config_changed()
    wd_norm = norm(target["working_dir"])
    body.update(project=target["project"], name_source=target["name_source"], new_stack=target["new_stack"],
                working_dir=_safe(target["working_dir"], 500), worktree=target["worktree"],
                config_files=[_safe(f, 500) for f in target["files"]], included_files=[_safe(f, 500) for f in included],
                services=_up_services(config, target["rows"], target["project"], wd_norm),
                risks=preview_risks(ctx.root, target, config),
                config_digest=digest)
    if not apply:
        return body, "{}: would start {} service(s) from {}".format(
            target["project"], len(body["services"]), target["working_dir"])
    with _up_lock(target["project"]):
        again, _, digest_again, _ = _prepare_up(ctx, engine, args)
        if (again["project"], again["working_dir"]) != (target["project"], target["working_dir"]):
            raise _unknown_project(target["project"], [again["project"]])
        if digest_again != expect:
            raise _config_changed()
        done = _compose_call(sink, _compose_args(target["project"], target["files"]) + ["up", "-d"], pin=engine.pin,
                             timeout=UP_TIMEOUT, cwd=target["working_dir"])
        if not done.ok:
            body["failed"].append({"project": target["project"], "kind": "stack", "name": target["project"],
                                   "reason": _safe("timeout" if done.timed_out else "compose up failed (exit {})".format(done.returncode))})
        try:
            fresh = list_containers(pin=engine.pin)
        except EnvError:
            if not body["failed"]:
                raise
            return body, "up failed; the engine could not be read afterwards"
        body["services"] = _up_services(config, fresh, target["project"], wd_norm)
        body["started"] = sorted({r["service"] for r in fresh if r["project"] == target["project"]
                                  and r["wd_norm"] == wd_norm and r["state"] == "running" and r["service"]})
        return body, "started: {}".format(", ".join(body["started"]) or "nothing")


def _cmd_down(args, emitter, sink):
    _canonical_or_refuse(args, "down", False,
                         "devteam docker down --path {} --project <name> [--volumes --expect <digest>] [--if-idle] [--stream]".format(_safe(args.path or "<dir>", 200)))
    if not PROJECT_RE.match(args.project):
        raise UsageError("invalid --project name {!r}".format(_safe(args.project, 60)))
    expect = _down_expect(args)
    ctx = _open(args, need_bound=True)
    engine = ctx.engine
    _require_writable_engine(engine)
    _compose_ready(engine)
    rows = list_containers(pin=engine.pin)
    stacks = ctx.build(rows, remote=engine.remote, details=True, pin=engine.pin)
    stack = _named_stack(stacks, args.project)
    if stack is None:
        raise _unknown_project(args.project, _valid_projects(stacks))
    files = stack.config_files()
    body = {"engine": engine.body(), "path": str(ctx.root), "project": stack.project, "working_dir": _safe(stack.wd_norm, 500),
            "worktree": stack.worktree, "config_files": [_safe(f, 500) for f in files], "stopped": [], "failed": [],
            "skipped": [], "volumes_kept": True}
    if expect:
        body["volumes_removed"] = []
    if _unmatched(stack):
        body["skipped"].append(_skipped(stack))
        return body, "skipped {}: {}".format(stack.project, NO_COMPOSE_FILES_HUMAN)
    _stack_refusals(stack, rows, args.path)
    fresh = _fresh_stack(ctx, engine, stack.project, stack.wd_norm)
    if fresh is None:
        return body, "{}: already down".format(stack.project)
    _refuse_shared(fresh.project, fresh.wd_norm, list_containers(pin=engine.pin))
    started_with = _files_changed(stack, files)
    if started_with is not None:
        raise ConflictError(
            "the compose files changed since {} started; nothing was brought down".format(_safe(stack.project, 60)),
            hint="Take it down from the files that started it, or restore the mapping in project.json.",
            details={"reason": FILES_CHANGED, "project": stack.project,
                     "started_with": [_safe(f, 500) for f in started_with], "current": [_safe(f, 500) for f in files]},
        )
    volumes = _confirmed_volumes(engine, fresh, expect) if expect else []
    if getattr(args, "if_idle", False):
        _require_idle(engine, stack.project)   # last read before the write
    done = _compose_call(sink, _compose_args(stack.project, files) + ["down"], pin=engine.pin, timeout=DOWN_TIMEOUT,
                         cwd=stack.wd_norm)
    if done.ok:
        body["stopped"] = _stopped_services(engine, stack)
        _remove_volumes(engine, stack.project, volumes, body)
    else:
        body["failed"].append({"project": stack.project, "kind": "stack", "name": stack.project,
                               "reason": _safe("timeout" if done.timed_out else "compose down failed (exit {})".format(done.returncode))})
    removed = body.get("volumes_removed")
    if removed:
        outcome = "; {} volume(s) removed".format(len(removed))
    else:
        outcome = "; volumes kept" if body["stopped"] else ""
    return body, "stopped: {}{}".format(", ".join(body["stopped"]) or "nothing", outcome)
