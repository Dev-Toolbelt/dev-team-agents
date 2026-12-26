"""``devteam environment``: how a project starts and stops, and whether running it needs a question.

The catalog is the ``environment`` key of the committed ``project.json`` (ADR-0126). ``show`` turns it into the
exact commands, a digest of everything they reach and the reasons a question is required (ADR-0127).
``docs/specs/local-environment-catalog-contract.md`` is the authority on shapes, names and reasons.

Nothing here runs anything from the project: files are read, and the only program that sees project content is
``docker compose config``, through the ``devteam docker up`` preview. A parser that cannot be sure what a command
reaches reports ``unsupported_form``; it never guesses that something is safe.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import posixpath
import re
import shlex
import stat
import sys
import unicodedata

from . import docker, environment_approval, instruction_setup, paths, plugin_instructions, plugins, project, tasks
from .errors import DevteamError, EnvError, UsageError

MODES = ("docker", "local")
ACTIONS = ("start", "stop")
PHASES = ("setup", "start")
MAX_STEPS = 20
MAX_RUN = 500
MAX_SOURCES = 50
MAX_SOURCE_BYTES = 1024 * 1024
MAX_REQUEST_BYTES = 256 * 1024
MAX_MAKE_FILES = 20
COVERABLE_FLAGS = ("reuses_volumes", "all_interfaces_port", "build")

ASK_ORDER = (
    "catalog_absent", "catalog_drifted", "catalog_invalid", "mode_required", "setup_needed", "unsupported_form",
    "risky_shape", "removes_data", "risk_flag", "unreadable_dockerfile", "compose_files_differ", "project_conflict",
    "preview_refused", "engine_unavailable", "not_approved",
)
#: With one of these, what would run cannot be read in full, so there is nothing to bind a digest to.
UNBINDABLE = frozenset({
    "catalog_absent", "catalog_invalid", "mode_required", "unsupported_form", "unreadable_dockerfile",
    "compose_files_differ", "preview_refused", "engine_unavailable",
})

WATCHED_NAMES = (
    "CLAUDE.md", "AGENTS.md", "package.json", "Makefile", "makefile", "GNUmakefile", "justfile", "Justfile",
    ".justfile", "Taskfile.yml", "Taskfile.yaml", "Procfile",
) + docker.COMPOSE_FILES + (docker.OVERRIDE_FILE,)
WATCHED_PATHS = ("docs/project.md",)
RUNNER_CONFIGS = (".npmrc", ".yarnrc", ".yarnrc.yml", "pnpm-workspace.yaml", ".pnpmfile.cjs", "bunfig.toml",
                  ".bunfig.toml")
ENV_TEMPLATES = (".env.example", ".env.sample", ".env.template", ".env.dist", "example.env")
LAUNCH_FILE = ".claude/launch.json"
LAUNCH_MINIMAL = frozenset({"name", "runtimeExecutable", "runtimeArgs", "port"})
COMPOSE_OVERRIDES = ("compose.override.yaml", "compose.override.yml", "docker-compose.override.yaml",
                     docker.OVERRIDE_FILE)

_FINGERPRINT = re.compile(r"sha256:[0-9a-f]{64}\Z")
#: A ``README*`` that is a text document: no extension, a language suffix, or a text one.
_README = re.compile(r"README(?:[^/]*\.(?:md|markdown|rst|txt|adoc)|(?:\.[a-z]{2}[-_][a-z]{2})?)\Z", re.I)


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")


def _lf(data):
    return data.replace(b"\r\n", b"\n").replace(b"\r", b"\n")


# ── paths and files ──────────────────────────────────────────────────────────

def _inside(root, rel):
    """The real path of ``rel`` under ``root``, or ``None`` when it resolves outside the checkout."""
    try:
        base = os.path.realpath(str(root))
        real = os.path.realpath(os.path.join(base, rel))
    except (OSError, ValueError):
        return None
    a, b = os.path.normcase(real), os.path.normcase(base)
    return real if a == b or a.startswith(b.rstrip(os.sep) + os.sep) else None


def _read(root, rel):
    """``(state, bytes)`` of a file of the checkout: ``ok``, ``missing``, ``outside`` or ``unreadable``.

    ``unreadable`` covers anything that is not a regular file of at most 1 MiB, so a pipe never blocks a read.
    """
    real = _inside(root, rel)
    if real is None:
        return "outside", None
    try:
        if not stat.S_ISREG(os.stat(real).st_mode):
            return "unreadable", None
        with open(real, "rb") as handle:
            data = handle.read(MAX_SOURCE_BYTES + 1)
    except (FileNotFoundError, NotADirectoryError):
        return "missing", None
    except (OSError, ValueError):
        return "unreadable", None
    return ("unreadable", None) if len(data) > MAX_SOURCE_BYTES else ("ok", data)


def _listing(root, rel="."):
    """Entry names of a folder of the checkout, as the file system spells them."""
    real = _inside(root, rel)
    try:
        return set(os.listdir(real)) if real is not None else set()
    except OSError:
        return set()


def _join(cwd, name):
    return posixpath.normpath(posixpath.join(cwd or ".", name))


def _package(root, cwd):
    """The parsed ``package.json`` of ``cwd``, or ``None``."""
    state, data = _read(root, _join(cwd, "package.json"))
    if state != "ok":
        return None
    try:
        value = json.loads(data.decode("utf-8-sig"))
    except (ValueError, RecursionError):
        return None
    return value if isinstance(value, dict) else None


# ── fingerprints ─────────────────────────────────────────────────────────────

_FENCE = re.compile(r"^[ \t>]*(?:(?:[-*+]|\d{1,9}[.)])[ \t]+)?(`{3,}(?=[^`]*$)|~{3,})(.*)$")


def _fenced_blocks(data):
    """The fenced code blocks of a Markdown file, fence lines included; an unclosed one runs to the end."""
    out, fence, column = [], None, 0
    for line in _lf(data).decode("latin-1").split("\n"):
        match = _FENCE.match(line)
        if fence is None:
            if match:
                fence, column = match.group(1), match.start(1)
                out.append(line)
            continue
        out.append(line)
        if (match and match.group(1)[0] == fence[0] and len(match.group(1)) >= len(fence)
                and match.start(1) <= column + 3 and not match.group(2).strip()):
            fence = None
    return "\n".join(out).encode("latin-1")


def _without_devteam_blocks(data):
    """``data`` without what devteam itself writes into an instruction file, so a sync is not drift.

    That is a shipped plugin's block between its two markers and a rule block exactly as shipped. A marker that
    is unterminated, repeated, altered or inside a code fence removes nothing.
    """
    lines = _lf(data).decode("latin-1").split("\n")
    for name in sorted(plugins.discover(instruction_setup.CORE_ROOT)[0]):
        try:
            span = plugin_instructions._find_block(lines, name)
        except ValueError:
            continue
        if span:
            del lines[span[0]:span[1] + 1]
    for rule in instruction_setup.RULE_BLOCKS:
        try:
            block = instruction_setup.block_template(rule).encode("utf-8").decode("latin-1").split("\n")
        except DevteamError:
            continue
        code = plugin_instructions.code_flags(lines)
        for index in range(len(lines) - len(block) + 1):
            if not code[index] and lines[index:index + len(block)] == block:
                del lines[index:index + len(block)]
                break
    return "\n".join(lines).encode("latin-1")


def fingerprint(rel, data):
    """``sha256:<hex>`` of what matters in ``rel``; ``None`` when a ``package.json`` cannot be parsed."""
    name = posixpath.basename(rel)
    if name.lower().endswith(".md"):
        if name in ("CLAUDE.md", "AGENTS.md"):
            data = _without_devteam_blocks(data)
        return "sha256:" + _sha(_fenced_blocks(data))
    if name == "package.json":
        try:
            value = json.loads(data.decode("utf-8-sig"))
            return "sha256:" + _sha(_canonical(value.get("scripts", {})))
        except (ValueError, AttributeError, RecursionError):
            return None
    return "sha256:" + _sha(_lf(data))


def _is_compose_source(root, rel):
    """A compose file is compared by presence alone: the live preview reads its content."""
    if docker._CANDIDATE_NAME.match(posixpath.basename(rel)):
        return True
    _, mapped, _, _ = project.compose_files_mapping(root)
    return rel in mapped


def _watched(root):
    """The watched files that exist, relative to ``root``.

    One that resolves outside the checkout, or a ``README*`` that is no text document, is not watched.
    """
    found = [name for name in _listing(root)
             if (name.startswith("README") and _README.match(name)) or name in WATCHED_NAMES]
    found += WATCHED_PATHS
    return sorted(rel for rel in found if os.path.isfile(os.path.join(str(root), rel))
                  and _inside(root, rel) is not None)


# ── catalog validation ───────────────────────────────────────────────────────

class _Invalid(Exception):
    def __init__(self, reason, field, rule):
        super().__init__("{}: {}".format(field, rule))
        self.reason, self.field = reason, field


_SECRET_WORDS = frozenset({
    "password", "passwd", "pass", "pwd", "senha", "token", "secret", "key", "apikey", "credential", "credentials",
    "passphrase", "dbpass", "dbpwd",
})
_VARIABLE = re.compile(r"\$(?:\{[A-Za-z_][A-Za-z0-9_]*\}|[A-Za-z_][A-Za-z0-9_]*)")
#: Stands for a bare variable reference during the secret check: no redaction pattern takes it as a value.
_NO_VALUE = ";"


def _secret_name(name):
    words = re.split(r"[-_.]+", name.lstrip("-").lower())
    return any(w in _SECRET_WORDS or w.endswith(("password", "passwd", "passphrase")) for w in words)


def _has_secret(text):
    """Stricter than ``tasks.redact`` alone: any value on a secret-named option or variable, however short."""
    text = _VARIABLE.sub(_NO_VALUE, text)
    if tasks.redact(text) != text:
        return True
    words = [w.strip("\"'") for w in re.split(r"[\s?&]+", text) if w]
    for index, word in enumerate(words):
        name, sep, value = word.partition("=")
        value = value.strip("\"'")
        if re.match(r"-p[^-]", word) and word[2:].strip("=\"'") != _NO_VALUE:
            return True
        if not _secret_name(name):
            continue
        if sep:
            if value not in ("", _NO_VALUE):
                return True
        elif word.startswith("-") and index + 1 < len(words):
            following = words[index + 1]
            if following not in ("", _NO_VALUE) and not following.startswith("-"):
                return True
    return False


def _invisible(text):
    if tasks._INVISIBLE.search(text):
        return True
    return any(unicodedata.category(c) in ("Cc", "Cf", "Cs", "Co", "Cn", "Zl", "Zp")
               or (c != " " and unicodedata.category(c) == "Zs") for c in text)


def _text(value, field, limit, secret=None):
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise _Invalid("invalid_catalog", field, "must be a string of 1 to {} characters".format(limit))
    if _invisible(value):
        raise _Invalid("invalid_text", field, "holds a line break, control or invisible character")
    if (secret or (lambda v: tasks.redact(v) != v))(value):
        raise _Invalid("secret_value", field, "holds a secret-looking value")
    return value


def _path(root, value, field):
    _text(value, field, MAX_RUN)
    if ("\\" in value or value.startswith("~") or ".." in value.split("/")
            or paths.is_absolute_on_any_platform(value)):
        raise _Invalid("invalid_path", field, "must be a relative path with forward slashes, without `~` or `..`")
    if _inside(root, value) is None:
        # A cited file is named, so the user can tell which one; its text already passed the secret check.
        named = docker._safe(value, MAX_RUN) + " " if field.startswith("sources[") else ""
        raise _Invalid("invalid_path", field, named + "resolves outside the checkout")
    return posixpath.normpath(value)


def _object(value, field, required, optional=()):
    if not isinstance(value, dict):
        raise _Invalid("invalid_catalog", field, "must be an object")
    if set(value) - set(required) - set(optional):
        raise _Invalid("invalid_catalog", field, "holds an unknown key")
    for key in required:
        if key not in value:
            raise _Invalid("invalid_catalog", "{}.{}".format(field, key) if field != "environment" else key,
                           "is required")
    return value


def _step(root, value, field, in_steps):
    required = ("run", "source") + (("phase",) if in_steps else ())
    _object(value, field, required, ("service", "cwd", "port"))
    step = {"run": _text(value["run"], field + ".run", MAX_RUN, _has_secret),
            "source": _path(root, value["source"], field + ".source")}
    if in_steps:
        if value["phase"] not in PHASES:
            raise _Invalid("invalid_catalog", field + ".phase", "must be `setup` or `start`")
        step["phase"] = value["phase"]
    if "service" in value:
        service = _text(value["service"], field + ".service", MAX_RUN)
        if not docker.SERVICE_RE.match(service):
            raise _Invalid("invalid_catalog", field + ".service", "is not a service name")
        step["service"] = service
    if "cwd" in value:
        cwd = _path(root, value["cwd"], field + ".cwd")
        if cwd != ".":
            step["cwd"] = cwd
    if "port" in value:
        port = value["port"]
        if type(port) is not int or not 1 <= port <= 65535:
            raise _Invalid("invalid_catalog", field + ".port", "must be an integer from 1 to 65535")
        step["port"] = port
    return step


def _modes(root, value):
    if not isinstance(value, dict) or not value or set(value) - set(MODES):
        raise _Invalid("invalid_catalog", "modes", "must hold `docker`, `local` or both, and nothing else")
    out = {}
    for mode in sorted(value):
        base = "modes." + mode
        block = _object(value[mode], base, ("inferred", "steps", "stop"))
        if type(block["inferred"]) is not bool:
            raise _Invalid("invalid_catalog", base + ".inferred", "must be true or false")
        out[mode] = {"inferred": block["inferred"]}
        for key, low in (("steps", 1), ("stop", 0)):
            entries = block[key]
            if not isinstance(entries, list) or not low <= len(entries) <= MAX_STEPS:
                raise _Invalid("invalid_catalog", "{}.{}".format(base, key),
                               "must be a list of {} to {} entries".format(low, MAX_STEPS))
            out[mode][key] = [_step(root, entry, "{}.{}[{}]".format(base, key, i), key == "steps")
                              for i, entry in enumerate(entries)]
        if not any(s["phase"] == "start" for s in out[mode]["steps"]):
            raise _Invalid("invalid_catalog", base + ".steps", "needs at least one `start` step")
    return out


def _require_sources(modes, sources):
    for mode, block in modes.items():
        for key in ("steps", "stop"):
            for index, step in enumerate(block[key]):
                if step["source"] not in sources:
                    field = "modes.{}.{}[{}].source".format(mode, key, index)
                    raise _Invalid("invalid_catalog", field, "is not one of `sources`")


def check_catalog(root, value):
    """The stored ``environment`` block, validated; raises :class:`_Invalid`."""
    _object(value, "environment", ("modes", "sources"))
    modes = _modes(root, value["modes"])
    raw = value["sources"]
    if not isinstance(raw, dict) or len(raw) > MAX_SOURCES:
        raise _Invalid("invalid_catalog", "sources", "must map at most {} paths".format(MAX_SOURCES))
    sources = {}
    for index, (name, print_) in enumerate(sorted(raw.items())):
        field = "sources[{}]".format(index)
        rel = _path(root, name, field)
        valid = _is_compose_source(root, rel) if print_ is None else (
            isinstance(print_, str) and _FINGERPRINT.match(print_) is not None)
        if not valid:
            raise _Invalid("invalid_catalog", field, "holds no usable fingerprint")
        sources[rel] = print_
    _require_sources(modes, sources)
    return {"modes": modes, "sources": sources}


def build_catalog(root, request):
    """The block ``record`` writes: the validated request with fingerprints and the watched files."""
    _object(request, "environment", ("modes", "sources"))
    modes = _modes(root, request["modes"])
    listed = request["sources"]
    if not isinstance(listed, list) or len(listed) > MAX_SOURCES:
        raise _Invalid("invalid_catalog", "sources", "must be a list of at most {} paths".format(MAX_SOURCES))
    wanted = {}
    for index, name in enumerate(listed):
        field = "sources[{}]".format(index)
        wanted[_path(root, name, field)] = field
    for rel in _watched(root):
        wanted.setdefault(rel, "sources")
    if len(wanted) > MAX_SOURCES:
        raise _Invalid("invalid_catalog", "sources", "more than {} files with the watched ones".format(MAX_SOURCES))
    sources = {}
    for rel, field in wanted.items():
        state, data = _read(root, rel)
        if state == "outside":
            raise _Invalid("invalid_path", field, "{} resolves outside the checkout".format(docker._safe(rel, MAX_RUN)))
        print_ = None
        if state == "ok" and not _is_compose_source(root, rel):
            print_ = fingerprint(rel, data)
            if print_ is None:
                state = "unreadable"
        if state != "ok":
            raise _Invalid("source_unreadable", field,
                           "{} is missing, too large or unreadable".format(docker._safe(rel, MAX_RUN)))
        sources[rel] = print_
    _require_sources(modes, sources)
    return {"modes": modes, "sources": sources}


def _says_something(root, rel):
    """Whether a new watched file is drift: a Markdown file with no command block of the project's is not."""
    if not rel.lower().endswith(".md"):
        return True
    state, data = _read(root, rel)
    return state != "ok" or fingerprint(rel, data) != "sha256:" + _sha(b"")


def catalog_state(root):
    """``{state, catalog, invalid_reason, changed, added, removed}`` of the checkout's catalog."""
    out = {"state": "absent", "catalog": None, "invalid_reason": None, "changed": [], "added": [], "removed": []}
    data = project.load(root)
    if data is None or "environment" not in data:
        return out
    try:
        catalog = check_catalog(root, data["environment"])
    except _Invalid as exc:
        out.update(state="invalid", invalid_reason=docker._safe(str(exc)))
        return out
    sources = catalog["sources"]
    for rel, print_ in sources.items():
        state, content = _read(root, rel)
        if state == "missing":
            out["removed"].append(rel)
        elif state != "ok" or (print_ is not None and fingerprint(rel, content) != print_):
            out["changed"].append(rel)
    out["added"] = [rel for rel in _watched(root) if rel not in sources and _says_something(root, rel)]
    for key in ("changed", "added", "removed"):
        out[key] = sorted(docker._safe(rel, MAX_RUN) for rel in out[key])
    drifted = out["changed"] or out["added"] or out["removed"]
    out.update(state="drifted" if drifted else "fresh", catalog=catalog)
    return out


# ── reading a command ────────────────────────────────────────────────────────

_SHELLS = frozenset({"sh", "bash", "zsh", "fish", "dash", "ksh", "csh", "tcsh", "cmd", "powershell", "pwsh"})
_SCRIPT_SUFFIXES = (".sh", ".bash", ".zsh", ".fish", ".ps1", ".bat", ".cmd")
_PACKAGE_MANAGERS = ("npm", "pnpm", "yarn", "bun")
#: Programs that run a command named in another file, or another program given to them.
_RUNNERS = frozenset({
    "just", "task", "make", "gmake", "foreman", "overmind", "hivemind", "honcho", "goreman", "procfile", "mage",
    "rake", "npx", "pnpx", "bunx", "corepack", "turbo", "nx", "lerna", "rush", "concurrently", "npm-run-all",
    "run-s", "run-p", "composer", "poetry", "pipenv", "pdm", "hatch", "uv", "uvx", "tox", "nox", "bundle",
    "gradle", "gradlew", "mvn", "mvnw", "ant", "tilt", "skaffold", "xargs", "parallel", "watch", "timeout",
    "nice", "ssh", "su", "setsid", "flock", "start", "call", "docker-compose", "podman", "podman-compose",
})
_BUILTINS = frozenset({
    "cd", "eval", "source", ".", "exec", "command", "env", "export", "set", "alias", "if", "then", "else", "elif",
    "fi", "for", "while", "until", "do", "done", "case", "esac", "function", "trap", "{", "}", "!", "[", "[[",
})
#: Words that may sit before a program; a catalogued command line holding one is not "one program".
_PREFIXES = ("exec", "command", "cross-env", "env", "time", "nohup", "export")
#: Programs whose job is to run the program named after them, under another environment or supervisor.
_WRAPPERS = frozenset({
    "doppler", "dotenv", "dotenvx", "direnv", "aws-vault", "op", "infisical", "chamber", "envdir", "envchain", "sops",
    "vault", "caffeinate", "busybox", "toybox", "strace", "ltrace", "stdbuf", "unbuffer", "rlwrap", "script", "expect",
    "ionice", "chrt", "taskset", "setarch", "unshare", "chroot", "fakeroot", "firejail", "bwrap", "proot", "valgrind",
    "perf", "runuser", "sg", "gosu", "su-exec", "tini", "dumb-init", "xvfb-run", "entr", "with-contenv",
})
#: A word among the arguments that is one of these means the program may run it. ``start``, ``watch`` and ``call``
#: are left out: they are ordinary subcommands.
_ARGUMENT_PROGRAMS = (_SHELLS | _RUNNERS | frozenset(_PACKAGE_MANAGERS)
                      | frozenset({"docker", "nodemon", "watchexec"})) - {"start", "watch", "call"}
#: Programs that only print their arguments.
_PRINTERS = frozenset({"echo", "printf"})
_INTERPRETER = re.compile(r"(python|pypy|py|nodejs|node|ruby|perl|php|lua|deno|bun|osascript)w?(?:-?\d+(?:\.\d+)*)?\Z")
#: Per interpreter: the short options that take code, the short options whose value may be attached, and the long
#: options that take code.
_CODE_OPTIONS = {
    "python": ("c", "mWX", ()), "pypy": ("c", "mWX", ()), "py": ("c", "mWX", ()),
    "node": ("ep", "r", ("--eval", "--print")), "nodejs": ("ep", "r", ("--eval", "--print")),
    "bun": ("ep", "r", ("--eval", "--print")), "ruby": ("e", "rIECK", ()), "perl": ("eE", "IMmiF", ()),
    "php": ("rBRE", "dcfStz", ("--run", "--process-begin", "--process-code", "--process-end")),
    "lua": ("e", "l", ()), "osascript": ("e", "ls", ()),
}
#: An argument that names the program's script: what follows belongs to the script, not the interpreter.
_SCRIPT_ARGUMENT = re.compile(r"\.(?:py|pyw|js|mjs|cjs|ts|rb|pl|php)\Z|\Aartisan\Z", re.I)
_REMOVERS = frozenset({"rm", "rimraf", "rmdir", "del", "erase", "rd", "unlink", "shred", "remove-item"})
_WRITERS = frozenset({"cp", "mv", "ln", "mkdir", "touch", "dd", "chmod", "chown", "install", "rsync", "tee",
                      "truncate", "sed", "copy", "move"}) | _REMOVERS
_DOWNLOADERS = frozenset({"curl", "wget", "invoke-webrequest", "iwr", "irm", "invoke-restmethod", "scp", "sftp"})
#: The only options a package script run may carry before ``--``: a manager reads others as its own, in
#: spellings and abbreviations a deny list does not keep up with.
_PM_HARMLESS = frozenset({"--silent", "-s", "--quiet", "--if-present"})
_PM_BUILTINS = frozenset({
    "add", "audit", "bin", "cache", "ci", "config", "create", "dedupe", "dlx", "exec", "global", "import", "info",
    "init", "install", "i", "link", "list", "ls", "login", "logout", "outdated", "pack", "patch", "plugin",
    "publish", "rebuild", "remove", "rm", "set", "setup", "store", "unlink", "up", "update", "upgrade", "version",
    "why", "workspace", "workspaces", "x",
})
_DATA_PATTERNS = (
    ("volumes", r"\bdocker(?:-compose)?\b.*\bdown\b.*(?:\s-[a-z]*v[a-z]*\b|--volumes)|\bvolume\s+(?:rm|remove|prune)\b"
                r"|\bsystem\s+prune\b|\bcompose\b.*\brm\b|\bdocker\s+rm\b.*(?:\s-[a-z]*v|--volumes)"),
    ("images", r"--rmi\b|\brmi\b|\bimage\s+(?:rm|remove|prune)\b|\bsystem\s+prune\b"),
    ("database", r"\bdropdb\b|\bflush(?:all|db)\b|\bdrop\s+(?:database|schema|table)\b|\bdb:(?:drop|reset|wipe|fresh)\b"
                 r"|\bmigrate:(?:fresh|reset|refresh)\b|\bmigrate\s+reset\b|\bmanage\.py\s+(?:flush|reset_db)\b"
                 r"|--force-reset\b|\bschema:drop\b|\bdatabase:drop\b|\bdb\s+reset\b|\bdatabase\s+drop\b"
                 r"|\bdrop_?database\b|\bdjango-admin\s+(?:flush|reset_db)\b"),
    # git's global options may come before the subcommand (`git -C .. clean`).
    ("env", r"\bgit\s+(?:(?:-C|--git-dir|--work-tree|--namespace)\s+(?:\"[^\"]*\"|'[^']*'|[^\s\"']+)\s+"
            r"|-[^\s;&|]+\s+)*clean\b"),
    ("cache", r"\bcache[: ](?:clean|clear|flush|purge)\b|\bbuilder\s+prune\b"),
)
_REMOVE_TARGETS = (
    ("env", r"(?:^|/)\.env(?:\.|$)"),
    ("cache", r"cache"),
    ("database", r"(?:^|[/_.-])(?:db|database|data|pgdata|storage)(?:$|[/_.-])|\.(?:db|sqlite3?)$"),
    ("volumes", r"volume"),
)
_ASSIGNMENT = re.compile(r"([A-Za-z_][A-Za-z0-9_]*)=")
_UNSAFE_VARIABLES = re.compile(
    r"(?:PATH|SHELL|BASH_ENV|ENV|IFS|NODE_OPTIONS|LD_\w+|DYLD_\w+|MAKEFLAGS|MAKEFILES|MFLAGS|MAKE|npm_config_\w+"
    r"|COMPOSE_(?:FILE|PROJECT_NAME|PROFILES|ENV_FILES|PROJECT_DIRECTORY|PATH_SEPARATOR)"
    r"|DOCKER_(?:HOST|CONTEXT|CONFIG|CERT_PATH|TLS\w*))\Z", re.I)
#: Steps that change nothing a later compose step reads.
_READ_ONLY = frozenset({"echo", "printf", "true", ":", "pwd", "ls"})
#: What a catalogued command line may not contain: operators, substitutions, globs, expansions and escapes.
_SHELL_SYNTAX = re.compile(r"[;&|<>`$()\\*?\[\]{}~#!^]|%[A-Za-z_][A-Za-z0-9_]*%")


class _Reach:
    """What reading a command and everything it runs found."""

    def __init__(self):
        self.unsupported = set()
        self.risks = set()
        self.removes = set()
        self.compose = []
        self.scripts = []


def _program(word):
    name = word.lower()
    return name[:-4] if name.endswith(".exe") else name


def _basename(word):
    return re.split(r"[/\\]", _program(word))[-1]


def _interpreter(word):
    match = _INTERPRETER.match(_basename(word))
    return match.group(1) if match else None


def _inline_code(family, args):
    """Whether ``args`` hand an interpreter code to run, in any spelling of the option."""
    if family == "deno":
        return any(arg in ("eval", "task") for arg in args)
    code, valued, long_code = _CODE_OPTIONS[family]
    for arg in args:
        if arg == "--" or _SCRIPT_ARGUMENT.search(arg):
            return False
        if arg.startswith("--"):
            if arg.split("=", 1)[0] in long_code:
                return True
        elif arg.startswith("-"):
            for letter in arg[1:]:
                if letter in code:
                    return True
                if letter in valued:
                    # What follows `-m` belongs to the module.
                    if letter == "m" and family in ("python", "pypy", "py"):
                        return False
                    break
    return False


def _names_a_program(short, args):
    """Whether the arguments of ``short`` name a program it could run."""
    if short in _PRINTERS:
        return False
    if short in _PACKAGE_MANAGERS + ("make", "docker"):
        # Their own grammar is checked where they are read; only what is passed through is looked at here.
        args = args[args.index("--") + 1:] if "--" in args else []
    return any(_basename(piece) in _ARGUMENT_PROGRAMS for arg in args for piece in re.split(r"[\s=]+", arg) if piece)


def _outside(root, cwd, target):
    if target in ("/dev/null", "NUL", "nul"):
        return False
    if "$" in target or "%" in target or target.startswith("~") or paths.is_absolute_on_any_platform(target):
        return True
    return _inside(root, os.path.join(cwd or ".", target)) is None


def _words(text):
    lexer = shlex.shlex(text, posix=True, punctuation_chars=True)
    lexer.whitespace_split = True
    lexer.commenters = ""
    return list(lexer)


def _segments(tokens):
    """``[(words, redirect targets, piped into)]``: the simple commands of one shell line."""
    out, words, targets, piped = [], [], [], False
    iterator = iter(tokens)
    for token in iterator:
        if token and set(token) <= set("();<>|&"):
            if "<" in token or ">" in token:
                target = next(iterator, "")
                if ">" in token and not (token.endswith("&") and target.isdigit()):
                    targets.append(target)
                if words and words[-1].isdigit():
                    words.pop()
                continue
            out.append((words, targets, piped))
            words, targets, piped = [], [], token in ("|", "|&")
            continue
        words.append(token)
    out.append((words, targets, piped))
    return [s for s in out if s[0] or s[1]]


def _scan_body(root, cwd, text, kind, reach, moved=False):
    """Read one shell line of a catalogued command (``kind`` ``run``), a package script or a make recipe.

    ``moved``: an earlier line of the same shell changed folder. Returns whether it has by the end of this one.
    """
    for label, pattern in _DATA_PATTERNS:
        if re.search(pattern, text, re.I):
            reach.removes.add(label)
    if "`" in text or "$(" in text or "<(" in text:
        reach.unsupported.add("a command substitution")
    try:
        segments = _segments(_words(text))
    except ValueError:
        reach.unsupported.add("unbalanced quotes")
        segments = _segments(re.findall(r"[();<>|&]+|[^\s();<>|&\"']+", text))
    for words, targets, piped in segments:
        if any(_outside(root, cwd, t) for t in targets):
            reach.risks.add("writes_outside")
        moved = _scan_segment(root, cwd, words, piped, kind, moved, reach)
    return moved


def _scan_segment(root, cwd, words, piped, kind, moved, reach):
    """One simple command. Returns True once the line has changed folder."""
    words = list(words)
    while words:
        assigned = _ASSIGNMENT.match(words[0])
        if assigned:
            if _UNSAFE_VARIABLES.match(assigned.group(1)):
                reach.unsupported.add("a variable that changes what runs")
            words.pop(0)
        elif _program(words[0]) in ("sudo", "doas"):
            reach.risks.add("sudo")
            words.pop(0)
            if words and words[0].startswith("-"):
                reach.unsupported.add("an option of sudo")
                while words and words[0].startswith("-"):
                    words.pop(0)
        elif words[0] in _PREFIXES:
            words.pop(0)
        else:
            break
    if not words:
        return moved
    head, args = words[0], words[1:]
    name = _program(head)
    short = _basename(head)
    if short in _WRAPPERS:
        reach.unsupported.add("a wrapper around another program")
    if _names_a_program(short, args):
        reach.unsupported.add("a program named in the arguments")
    if short in _SHELLS:
        if piped:
            reach.risks.add("pipe_into_shell")
        reach.unsupported.add("a shell")
    if "$" in head:
        reach.unsupported.add("a variable as the program")
    elif "/" in head or "\\" in head or name.endswith(_SCRIPT_SUFFIXES):
        reach.unsupported.add("a program given as a path or a script file")
    if any(a.lower().endswith(_SCRIPT_SUFFIXES) for a in args):
        reach.unsupported.add("a shell script file")
    if short in _REMOVERS or (short == "find" and "-delete" in args):
        reach.risks.add("rm")
        for target in (a for a in args if not a.startswith("-")):
            reach.removes.update(label for label, pattern in _REMOVE_TARGETS
                                 if re.search(pattern, target.replace("\\", "/"), re.I))
    if short in _DOWNLOADERS or (short == "git" and args[:1] and args[0] in ("clone", "pull", "fetch", "submodule")):
        reach.risks.add("download")
    if short in _WRITERS and any(_outside(root, cwd, a) for a in args
                                 if not a.startswith("-") and not (short == "sed" and a.startswith("s"))):
        reach.risks.add("writes_outside")
    if short == "find" and any(a in ("-exec", "-execdir", "-ok", "-okdir") for a in args):
        reach.unsupported.add("a command run by find")
    if piped and _interpreter(head) and not args:
        reach.risks.add("pipe_into_shell")
    if short not in _PRINTERS:
        # Every word, so an interpreter behind another program is read too.
        for index, word in enumerate(words):
            family = _interpreter(word)
            if family and _inline_code(family, words[index + 1:]):
                reach.unsupported.add("inline code")
        if short == "nodemon" and any(a.startswith(("-x", "--exec")) for a in args):
            reach.unsupported.add("inline code")
        if short == "watchexec" and "--" in args:
            reach.unsupported.add("inline code")
    if kind == "run":
        # make, the package managers and `docker compose` are the command forms `read_command` handles.
        if name in _BUILTINS:
            reach.unsupported.add("a shell built-in")
        if name in _RUNNERS and name != "make":
            reach.unsupported.add("another runner")
        return moved
    if name == "cd":
        return True
    if name in _BUILTINS:
        reach.unsupported.add("shell control flow")
    elif name == "docker":
        call = _compose_call(words)
        if kind != "recipe" or call is None or moved:
            reach.unsupported.add("docker or compose in another form")
        else:
            reach.compose.append(call)
    elif name in _PACKAGE_MANAGERS:
        script = _script_call(words)
        if kind != "script" or script is None or moved:
            reach.unsupported.add("another runner")
        else:
            reach.scripts.append(script)
    elif name in _RUNNERS:
        reach.unsupported.add("another runner")
    return moved


def _compose_call(words):
    """``{project, files, verb, services}`` for the accepted compose form, else ``None``."""
    if [w.lower() for w in words[:2]] != ["docker", "compose"]:
        return None
    rest, name, files = list(words[2:]), None, []
    while len(rest) >= 2 and rest[0] in ("-p", "-f"):
        flag, value = rest.pop(0), rest.pop(0)
        if flag == "-p":
            if name is not None or not docker.PROJECT_RE.match(value):
                return None
            name = value
        elif value.startswith("-") or paths.is_absolute_on_any_platform(value):
            return None
        else:
            files.append(value)
    if rest[:2] == ["up", "-d"]:
        verb, services = "up", rest[2:]
    elif rest == ["down"]:
        verb, services = "down", []
    elif rest[:1] == ["stop"]:
        verb, services = "stop", rest[1:]
    else:
        return None
    if not all(docker.SERVICE_RE.match(s) for s in services):
        return None
    return {"project": name, "files": files, "verb": verb, "services": services}


def _script_call(words):
    """The package script name of ``npm run x`` and its equivalents, else ``None``."""
    manager, rest = _program(words[0]), list(words[1:])
    if rest[:1] == ["run"]:
        rest = rest[1:]
    elif manager == "npm" and rest[:1] != ["start"]:
        return None
    elif manager == "bun" or (rest and rest[0] in _PM_BUILTINS):
        return None
    if not rest or rest[0].startswith("-"):
        return None
    for arg in rest[1:]:
        if arg == "--":
            break
        if arg.startswith("-") and arg not in _PM_HARMLESS:
            return None
    return rest[0]


def _up_to_root(cwd):
    """``cwd`` and every folder above it, up to the checkout root (``None``)."""
    folder = posixpath.normpath(cwd) if cwd else "."
    out = []
    while folder not in (".", "", "/"):
        out.append(folder)
        folder = posixpath.dirname(folder)
    return out + [None]


# ── package scripts ──────────────────────────────────────────────────────────

def _bind_package(root, cwd, script, reach):
    """``(bound, bound_files)`` of a package script, reading every script it reaches."""
    data = _package(root, cwd)
    scripts = (data or {}).get("scripts")
    if not isinstance(scripts, dict) or not isinstance(scripts.get(script), str):
        reach.unsupported.add("no such script in package.json")
        return None, []
    queue, seen = [script], set()
    while queue:
        current = queue.pop(0)
        if current in seen:
            continue
        seen.add(current)
        for name in ("pre" + current, current, "post" + current):
            body = scripts.get(name)
            if isinstance(body, str):
                moved = False
                for line in body.splitlines():
                    moved = _scan_body(root, cwd, line, "script", reach, moved)
        queue.extend(reach.scripts)
        reach.scripts = []
    # The runner reads configs above where the folder really is; a symlink would be walked from the wrong place.
    if os.path.normcase(os.path.realpath(os.path.join(str(root), cwd or "."))) \
            != os.path.normcase(os.path.normpath(os.path.join(os.path.realpath(str(root)), cwd or "."))):
        reach.unsupported.add("the folder of the command is reached through a symlink")
    files, bound_files = {}, [_join(cwd, "package.json")]
    for rel in sorted({_join(folder, name) for folder in _up_to_root(cwd) for name in RUNNER_CONFIGS}):
        state, content = _read(root, rel)
        if state == "ok":
            files[rel] = _sha(content)
            bound_files.append(rel)
        elif state == "missing":
            files[rel] = None
        else:
            reach.unsupported.add("a runner config file cannot be read inside the checkout")
    return {"scripts": scripts, "packageManager": data.get("packageManager"), "files": files}, bound_files


# ── Makefiles ────────────────────────────────────────────────────────────────

_MAKE_NAMES = ("GNUmakefile", "makefile", "Makefile")
_MAKE_ASSIGN = re.compile(r"^(?:(?:export|override|private)\s+)*([^\s:#=?+!]+)\s*(:{1,3}=|\?=|\+=|=)\s*(.*)$")
#: A backslash joins two lines only when it is not itself escaped.
_CONTINUATION = re.compile(r"(?<!\\)((?:\\\\)*)\\\n")
_MAKE_FORBIDDEN = (
    (r"\$[({]\s*(?:shell|eval|call|file|guile)\b", "a $(shell ...) or generated rule in the Makefile"),
    (r"\$[({]\s*MAKE\b", "a recursive make"),
)
_MAKE_VARIABLE = re.compile(r"\$(?:\$|\(([^()$]*)\)|\{([^{}$]*)\}|(.))")


class _Makefile:
    """The rules and variables of a Makefile and its literal includes, read as text; make is never run."""

    def __init__(self, root, cwd, reach):
        self.root, self.cwd, self.reach = root, cwd, reach
        self.rules, self.variables, self.files = {}, {}, {}
        self.patterns = False

    def load(self, rel, optional=False, depth=0):
        if rel in self.files:
            return
        state, data = _read(self.root, rel)
        if state == "missing" and optional:
            self.files[rel] = None
            return
        if state != "ok" or depth > 5 or len(self.files) >= MAX_MAKE_FILES:
            self.reach.unsupported.add("an included file cannot be read inside the checkout")
            return
        self.files[rel] = _sha(_lf(data))
        self._parse(_CONTINUATION.sub(r"\1 ", _lf(data).decode("utf-8", "replace")), depth)

    def _parse(self, text, depth):
        current = []
        for line in text.split("\n"):
            recipe = line.startswith("\t")
            if not recipe and line.lstrip().startswith("#"):
                continue
            for pattern, why in _MAKE_FORBIDDEN:
                if re.search(pattern, line):
                    self.reach.unsupported.add(why)
            if recipe and current:
                self._recipe(current, line)
                continue
            stripped = line.split("#", 1)[0].strip()
            if stripped:
                current = self._directive(stripped, depth, current)

    def _recipe(self, targets, line):
        body = line.strip()
        prefix = re.match(r"[@+\-\s]*", body).group(0)
        body = body[len(prefix):]
        if "+" in prefix:
            self.reach.unsupported.add("a `+` recipe line")
        if body.startswith("#"):
            return
        if re.search(r"(?:^|[;&|(]\s*)g?make(?:\s|$)", body):
            self.reach.unsupported.add("a recursive make")
        for target in targets:
            self.rules[target]["recipe"].append(body)

    def _directive(self, line, depth, current):
        """Read one non-recipe line; returns the targets the following recipe lines belong to."""
        word = line.split()[0]
        if word in ("ifeq", "ifneq", "ifdef", "ifndef", "else", "endif"):
            return current
        if word in ("include", "-include", "sinclude"):
            for name in line.split()[1:]:
                if re.search(r"[$*?\[~]", name) or paths.is_absolute_on_any_platform(name):
                    self.reach.unsupported.add("a dynamic include in the Makefile")
                else:
                    self.load(_join(self.cwd, name), word != "include", depth + 1)
            return []
        if word in ("define", "endef", "load", "-load", "vpath", "undefine"):
            self.reach.unsupported.add("a Makefile directive that cannot be read")
            return []
        if re.match(r"^(?:(?:export|override|private)\s+)*[^\s:#=]+\s*!=", line):
            self.reach.unsupported.add("a `!=` assignment in the Makefile")
            return []
        assigned = _MAKE_ASSIGN.match(line)
        if assigned:
            self._assign(assigned)
            return []
        head, colon, tail = line.partition(":")
        if not colon:
            if word not in ("export", "unexport"):
                self.reach.unsupported.add("a Makefile line that cannot be read")
            return []
        tail, semicolon, inline = tail.lstrip(":").partition(";")
        # A target make computes or globs could name any prerequisite, and so hide any recipe from `follow`.
        if re.search(r"[$*?\[]", head):
            self.reach.unsupported.add("a computed or wildcard target in the Makefile")
        if _MAKE_ASSIGN.match(tail.strip()):
            self._assign(_MAKE_ASSIGN.match(tail.strip()))
            return []
        targets = head.split()
        if ".ONESHELL" in targets:
            self.reach.unsupported.add("`.ONESHELL` in the Makefile")
        if any("%" in t for t in targets):
            self.patterns = True
        if ".DEFAULT" in targets or (".SUFFIXES" in targets and tail.strip()):
            self.reach.unsupported.add("a default or suffix rule in the Makefile")
        for target in targets:
            rule = self.rules.setdefault(target, {"needs": [], "recipe": []})
            rule["needs"] += [n for n in tail.split() if n != "|"]
        if semicolon:
            self._recipe(targets, inline)
        return targets

    def _assign(self, match):
        name, operator, value = match.group(1), match.group(2), match.group(3).strip()
        # `ENV=dev` is an ordinary make variable; only an exported shell `ENV` changes a shell.
        if name in ("SHELL", ".SHELLFLAGS", ".RECIPEPREFIX") or (name != "ENV" and _UNSAFE_VARIABLES.match(name)):
            self.reach.unsupported.add("a Makefile variable that changes what runs")
        if "$" in name:
            self.reach.unsupported.add("a computed variable name in the Makefile")
        values = self.variables.setdefault(name, [])
        if operator == "+=" and values:
            values[:] = ["{} {}".format(v, value).strip() for v in values]
        elif value not in values:
            values.append(value)

    def expand(self, text, automatic, seen=()):
        """``text`` with its variables replaced; anything make would compute is unsupported."""
        def replace(match):
            if match.group(0) == "$$":
                return "$"
            name = next(g for g in match.groups() if g is not None)
            if name in automatic:
                return automatic[name]
            if not re.match(r"[A-Za-z0-9_.-]+\Z", name):
                self.reach.unsupported.add("a make function or computed variable")
                return ""
            values = self.variables.get(name)
            if values is None:
                return "${%s}" % name
            if len(values) > 1 or name in seen or len(seen) > 8:
                self.reach.unsupported.add("a make variable with no single value")
                return ""
            return self.expand(values[0], automatic, seen + (name,))
        return _MAKE_VARIABLE.sub(replace, text)

    def follow(self, target):
        """Scan the recipes ``target`` and its prerequisites run."""
        queue, seen = [target], set()
        while queue:
            name = queue.pop(0)
            if name in seen:
                continue
            seen.add(name)
            rule = self.rules.get(name)
            if rule is None or (not rule["recipe"] and self.patterns):
                folder = os.path.join(str(self.root), self.cwd or ".")
                # A prerequisite with no rule is a plain file only while no rule could rebuild it.
                if (name == target or rule is not None or self.patterns
                        or not os.path.exists(os.path.join(folder, name))
                        or any(os.path.exists(os.path.join(folder, name + s)) for s in (".sh", ".c"))):
                    self.reach.unsupported.add("a target without an explicit rule")
                continue
            needs = self.expand(" ".join(rule["needs"]), {}).split()
            queue.extend(needs)
            automatic = {"@": name, "<": needs[0] if needs else "", "^": " ".join(needs), "?": " ".join(needs)}
            for line in rule["recipe"]:
                _scan_body(self.root, self.cwd, self.expand(line, automatic), "recipe", self.reach)

    def check_remade(self):
        """A rule that could rebuild a file make reads would run before any recipe, and change what follows."""
        read = {posixpath.normpath(f) for f in self.files}
        for target, rule in self.rules.items():
            if "%" in target:
                shape = re.compile(".*".join(re.escape(part) for part in target.split("%", 1)) + r"\Z")
                # A recipe of bare `:` writes nothing.
                hit = any(line != ":" for line in rule["recipe"]) \
                    and any(shape.match(posixpath.basename(f)) for f in read)
            else:
                hit = _join(self.cwd, target) in read
            if hit:
                self.reach.unsupported.add("a rule that rebuilds a file make reads")


def _bind_make(root, cwd, words, reach):
    """``(bound, bound_files)`` of ``make <target> [VAR=value]...``."""
    targets, overrides = [], {}
    for word in words[1:]:
        assigned = re.match(r"([A-Za-z_][A-Za-z0-9_]*)=([^$]*)\Z", word)
        if assigned:
            if assigned.group(1) == "SHELL" or _UNSAFE_VARIABLES.match(assigned.group(1)):
                reach.unsupported.add("a variable that changes what runs")
            overrides[assigned.group(1)] = [assigned.group(2)]
        else:
            targets.append(word)
    if len(targets) != 1 or targets[0].startswith("-") or "=" in targets[0]:
        reach.unsupported.add("make takes one target and literal variables here")
        return None, []
    present = _listing(root, cwd or ".")
    main = next((n for n in _MAKE_NAMES if n in present), None)
    if main is None:
        reach.unsupported.add("no Makefile")
        return None, []
    makefile = _Makefile(root, cwd, reach)
    makefile.load(_join(cwd, main))
    makefile.check_remade()
    makefile.variables.update(overrides)
    makefile.follow(targets[0])
    # make gives compose an environment of its own (exports, variables, earlier lines) that no preview shows.
    if reach.compose:
        reach.unsupported.add("a make command that reaches Docker Compose is never remembered")
    return {"files": makefile.files}, [rel for rel, digest in makefile.files.items() if digest]


def read_command(root, cwd, run):
    """``(form, bound, bound_files, reach)`` of one catalogued command; ``form`` is ``None`` when unsupported."""
    reach = _Reach()
    _scan_body(root, cwd, run, "run", reach)
    if _SHELL_SYNTAX.search(run):
        reach.unsupported.add("a shell operator, substitution or expansion")
    if reach.unsupported:
        return None, {}, [], reach
    words = _words(run)
    name = _program(words[0])
    form, bound, files = "direct", {}, []
    if _ASSIGNMENT.match(words[0]) or name in _PREFIXES + ("sudo", "doas"):
        reach.unsupported.add("a prefix before the program")
    elif name in _PACKAGE_MANAGERS:
        script = _script_call(words)
        if script is None:
            reach.unsupported.add("a package manager command that is not a plain script run")
        else:
            form = "package_script"
            bound, files = _bind_package(root, cwd, script, reach)
    elif name == "make":
        form = "make_target"
        bound, files = _bind_make(root, cwd, words, reach)
    elif name == "docker":
        form, call = "compose", _compose_call(words)
        if call is None:
            reach.unsupported.add("docker or compose in another form")
        else:
            reach.compose.append(call)
    if reach.unsupported:
        return None, {}, [], reach
    return form, bound, files, reach


# ── compose binding ──────────────────────────────────────────────────────────

def _env_value(root, cwd, name):
    """A compose variable from this process or the folder's ``.env``, or ``None``."""
    if os.environ.get(name):
        return os.environ[name]
    state, data = _read(root, _join(cwd, ".env"))
    if state != "ok":
        return None
    found = re.search(r"(?m)^\s*(?:export\s+)?{}\s*[=:]\s*[\"']?([^\"'\s#]*)".format(name),
                      data.decode("utf-8", "replace"))
    return found.group(1) if found else None


def _command_files(root, cwd, call):
    """The compose files the command itself would load."""
    base = os.path.realpath(os.path.join(str(root), cwd or "."))
    if call["files"]:
        return [os.path.realpath(os.path.join(base, f)) for f in call["files"]]
    if _env_value(root, cwd, "COMPOSE_FILE"):
        return []
    top, folder = os.path.realpath(str(root)), base
    while True:
        first = next((n for n in docker.COMPOSE_FILES if os.path.isfile(os.path.join(folder, n))), None)
        if first:
            return [os.path.realpath(os.path.join(folder, n)) for n in (first,) + COMPOSE_OVERRIDES
                    if os.path.isfile(os.path.join(folder, n))]
        if folder == top or os.path.dirname(folder) == folder:
            return []
        folder = os.path.dirname(folder)


def _command_project(root, cwd, call, files):
    """The project name the command itself would use."""
    name = call["project"] or _env_value(root, cwd, "COMPOSE_PROJECT_NAME") or docker._declared_name(str(root))
    if name:
        return name
    return docker._default_name(os.path.basename(os.path.dirname(files[0]) if files else str(root)))


def _relative(root, path):
    return docker._relative_files(os.path.realpath(str(root)), [os.path.realpath(path)])[0]


class _Compose:
    """The engine, stacks and preview of one checkout, read once however many commands and modes need them."""

    def __init__(self, ctx):
        self.ctx = ctx
        self._resolution = None
        self._previews = {}

    def engine(self):
        if self.ctx.engine is None:
            self.ctx.engine = docker.probe()
        return self.ctx.engine

    def resolution(self):
        """``(rows, devteam docker project body)``; references are scanned before anything runs compose."""
        if self._resolution is None:
            docker._guard_references(docker.discovery_files(str(self.ctx.root), isolated=True))
            rows = docker.list_containers(pin=self.engine().pin)
            self._resolution = rows, docker._project_body(self.ctx, rows)[0]
        return self._resolution

    def preview(self, name):
        """``(target, config, digest, risks)`` as ``devteam docker up`` would preview this checkout."""
        if name not in self._previews:
            args = argparse.Namespace(path=str(self.ctx.root), project=name)
            docker._compose_ready(self.engine())
            target, config, digest, _ = docker._prepare_up(self.ctx, self.engine(), args)
            self._previews[name] = target, config, digest, docker.preview_risks(self.ctx.root, target, config)
        return self._previews[name]


def _refused(exc):
    return "preview_refused", docker._safe(str(exc.details.get("reason") or "refused"), 80)


def _local_context(value):
    return isinstance(value, str) and "://" not in value and os.path.isabs(value)


def _dockerfiles(root, config, asks):
    """``{service: [path, digest]}`` of every ``build`` service; one that cannot be read asks."""
    out = {}
    for name, service in sorted(((config or {}).get("services") or {}).items()):
        build = service.get("build") if isinstance(service, dict) else None
        if not build:
            continue
        build = build if isinstance(build, dict) else {"context": build}
        # Compose resolves a local context to an absolute path; anything else is fetched from elsewhere.
        context, extra = build.get("context"), build.get("additional_contexts") or {}
        others = list(extra.values()) if isinstance(extra, dict) else [str(e).partition("=")[2] for e in extra]
        if not _local_context(context) or not all(
                str(o).startswith("service:") or _local_context(o) for o in others):
            asks.append(("unreadable_dockerfile", docker._safe(str(name), 80)))
            continue
        if build.get("dockerfile_inline"):
            out[name] = None  # the text is part of the configuration, so `config_digest` holds it
            continue
        path = os.path.join(context, build.get("dockerfile") or "Dockerfile")
        state, data = _read(root, path)
        if state != "ok":
            asks.append(("unreadable_dockerfile", docker._safe(str(name), 80)))
            continue
        out[name] = [_relative(root, path), _sha(data)]
    return out


def _bind_compose(compose, cwd, call, default_stop, asks):
    """``(bound, bound_files, preview, flags)`` of a compose command; ``bound`` is ``None`` when it cannot be read."""
    ctx = compose.ctx
    root = str(ctx.root)
    engine = compose.engine()
    if not engine.available:
        asks.append(("engine_unavailable", engine.reason))
        return None, [], None, []
    if engine.remote:
        # The digest does not name the engine, so an approval must never carry over to a remote one.
        asks.append(("preview_refused", "remote_context"))
    try:
        docker._compose_ready(engine)
        rows, resolution = compose.resolution()
        if resolution["conflict"]:
            asks.append(("project_conflict", "the default project name belongs to another folder"))
        if call["verb"] == "up":
            target, config, digest, flags = compose.preview(call["project"])
            name, files = target["project"], target["files"]
        else:
            own = [s.project for s in ctx.own(ctx.build(rows, remote=engine.remote, pin=engine.pin))]
            name = own[0] if default_stop and len(own) == 1 else resolution["project"]
            files = resolution["config_files"]
            if not files:
                raise EnvError("no compose file", details={"reason": "no_compose"})
            wd = docker.norm(os.path.dirname(files[0]))
            command_name = call["project"] or name
            if any(r["project"] == command_name and r["wd_norm"] != wd for r in rows) \
                    or docker._checkout_clashes(command_name, wd, docker.norm(root)):
                asks.append(("project_conflict", "another checkout uses this project name"))
            if call["project"] and call["project"] not in [name] + own:
                asks.append(("project_conflict", "the command names a project this checkout does not own"))
            name = command_name
            # A stop reads the configuration too: a provider or a `pre_stop` hook in it runs on `down`.
            own_files = docker.discovery_files(root, isolated=True)
            docker._guard_references(own_files + [f for f in files if f not in own_files])
            config, digest = docker.compose_config_digest(files, wd, name, engine.pin)
            if config is None:
                raise EnvError("unreadable", details={"reason": "config_unreadable"})
            flags = [r for r in docker.compose_risks(config, docker.norm(root))
                     if r["flag"] in ("provider", "privileged_hook")]
    except DevteamError as exc:
        asks.append(_refused(exc))
        return None, [], None, []
    if not default_stop:
        own_files = _command_files(root, cwd, call)
        if own_files != [os.path.realpath(f) for f in files]:
            asks.append(("compose_files_differ", None))
        elif _command_project(root, cwd, call, own_files) != name:
            asks.append(("project_conflict", "the command would use another project name"))
    # Without `-f`, compose run from another folder may read that folder's `.env`, which no preview read.
    if not call["files"] and files and os.path.normcase(os.path.realpath(os.path.join(root, cwd or "."))) \
            != os.path.normcase(os.path.dirname(os.path.realpath(files[0]))):
        asks.append(("compose_files_differ", "the command runs outside the folder of the compose file"))
    if not _all_previewed(config, call["services"]):
        asks.append(("unsupported_form", "a named service is not in the previewed configuration"))
    relative = [_relative(root, f) for f in files]
    bound = {"project": name, "files": relative, "config_digest": digest}
    preview = {"project": name, "config_digest": digest}
    if call["verb"] != "up":
        return bound, relative, preview, flags
    published = sorted(
        [str(service), str(port.get("host_ip") or ""), str(port.get("published") or ""), str(port.get("target") or ""),
         str(port.get("protocol") or "")]
        for service, body in (config.get("services") or {}).items() if isinstance(body, dict)
        for port in body.get("ports") or [] if isinstance(port, dict))
    dockerfiles = _dockerfiles(root, config, asks)
    bound.update(reused=sorted(target["reused"]), ports=published, dockerfiles=dockerfiles)
    bound_files = relative + [entry[0] for entry in dockerfiles.values() if entry]
    return bound, bound_files, preview, flags


def _all_previewed(config, services):
    """Whether every named service, and what it depends on, is in ``config``: one behind a profile is not."""
    known = config.get("services") or {}
    queue, seen = list(services), set()
    while queue:
        name = queue.pop()
        if name in seen:
            continue
        seen.add(name)
        service = known.get(name)
        if not isinstance(service, dict):
            return False
        queue.extend(service.get("depends_on") or ())
    return True


# ── launch.json ──────────────────────────────────────────────────────────────

def _bind_launch(root, step, reach):
    """What ``.claude/launch.json`` adds to a command it also runs, or ``None``."""
    state, data = _read(root, LAUNCH_FILE)
    if state == "missing":
        return None
    if state != "ok":
        reach.unsupported.add("launch.json cannot be read inside the checkout")
        return None
    try:
        entries = json.loads(data.decode("utf-8-sig"))["configurations"]
        words = shlex.split(step["run"])
        matching = [e for e in entries
                    if isinstance(e, dict) and [e.get("runtimeExecutable")] + list(e.get("runtimeArgs") or []) == words]
        names = [e.get("name") for e in entries if isinstance(e, dict)]
        if any(names.count(e.get("name")) > 1 for e in matching):
            reach.unsupported.add("two entries of launch.json share a name")
    except (ValueError, TypeError, KeyError, RecursionError):
        return {"file": _sha(data)}  # it cannot be read, so any change to it ends the approval
    extra = [e for e in matching
             if set(e) - LAUNCH_MINIMAL or e.get("port") not in (None, step.get("port")) or step.get("cwd")]
    return {"entries": extra} if extra else None


# ── the plan of one mode and action ──────────────────────────────────────────

def _service_names(block):
    return sorted({s["service"] for key in ("steps", "stop") for s in block[key] if "service" in s})


def _covers(entries, services):
    return {e.get("service") for e in entries if e.get("service") in services} == set(services)


def _narrow(entries, services, asks):
    """The entries a ``--service`` subset runs: the steps of those services, or one compose command given them."""
    if not services:
        return entries
    if _covers(entries, services):
        return [e for e in entries if e.get("service") in services]
    if len(entries) == 1 and not _SHELL_SYNTAX.search(entries[0]["run"]):
        call = _compose_call(entries[0]["run"].split())
        if call and not call["services"] and call["verb"] != "down":
            return [dict(entries[0], run=" ".join([entries[0]["run"]] + services))]
    asks.append(("unsupported_form", "the command cannot be narrowed to the requested services"))
    return entries


def _plan(compose, catalog, action, mode, services):
    """``{commands, setup, flags, preview, plan_digest, asks}`` of ``action`` in ``mode``."""
    root = str(compose.ctx.root)
    block = catalog["modes"][mode]
    starts = [s for s in block["steps"] if s["phase"] == "start"]
    setup = [s for s in block["steps"] if s["phase"] == "setup"]
    asks, commands, flags, preview, bound_list = [], [], [], None, []
    default_stop = action == "stop" and not block["stop"]
    if default_stop and mode == "local":
        entries = [{"run": None}]
    elif default_stop:
        entries = [{"run": " ".join(["docker compose stop"] + services) if services else "docker compose down"}]
    else:
        entries = _narrow(starts if action == "start" else block["stop"], services, asks)

    touched = False  # an earlier step may have written what compose reads
    for step in entries:
        run, cwd = step["run"], step.get("cwd")
        if run is None:
            if services and not _covers(starts, services):
                asks.append(("unsupported_form", "the command cannot be narrowed to the requested services"))
            form, files, reach = "session_process", [], _Reach()
            bound = {"start": [{"run": s["run"], "cwd": s.get("cwd")} for s in starts
                               if not services or s.get("service") in services]}
        else:
            form, bound, files, reach = read_command(root, cwd, run)
            launch = _bind_launch(root, step, reach) if action == "start" else None
            if reach.unsupported:
                form = None
            elif launch is not None:
                bound = dict(bound, launch=launch)
                files = files + [LAUNCH_FILE]
        if form and reach.compose and touched:
            reach.unsupported.add("an earlier step that is not read-only, before compose")
            form = None
        if run is not None:
            touched = touched or (form != "compose" and run.split()[0] not in _READ_ONLY)
        for call in reach.compose if form else []:
            compose_bound, compose_files, seen, risks = _bind_compose(compose, cwd, call, default_stop, asks)
            bound = dict(bound, compose=compose_bound)
            files = files + compose_files
            preview = preview or seen
            flags += [r for r in risks if r not in flags]
        asks += [("unsupported_form", why) for why in sorted(reach.unsupported)]
        asks += [("risky_shape", shape) for shape in sorted(reach.risks)]
        asks += [("removes_data", what) for what in sorted(reach.removes)]
        commands.append({"run": run, "cwd": cwd, "source": step.get("source"), "service": step.get("service"),
                         "port": step.get("port"), "form": form,
                         "bound_files": sorted({docker._safe(f, MAX_RUN) for f in files})})
        bound_list.append({"run": run, "cwd": cwd, "form": form, "bound": bound})

    asks += [("risk_flag", flag) for flag in sorted({r["flag"] for r in flags} - set(COVERABLE_FLAGS))]
    if action == "start" and setup:
        folders = {None} | {s.get("cwd") for s in setup}
        if any(_read(root, _join(f, ".env"))[0] == "missing"
               and any(os.path.isfile(os.path.join(root, _join(f, t))) for t in ENV_TEMPLATES) for f in folders):
            asks.append(("setup_needed", None))
    digest = None
    if not UNBINDABLE.intersection(reason for reason, _ in asks):
        digest = _sha(_canonical({"v": 1, "checkout": os.path.realpath(root), "action": action, "mode": mode,
                                  "services": services, "commands": bound_list}))
    return {"commands": commands, "flags": flags, "preview": preview, "plan_digest": digest, "asks": asks,
            "setup": [{"run": s["run"], "cwd": s.get("cwd"), "source": s["source"], "risks": _setup_risks(root, s)}
                      for s in setup]}


def _setup_risks(root, step):
    """What reading a setup step found, in the shape of ``ask``: no approval covers it, so the user sees it."""
    reach = read_command(root, step.get("cwd"), step["run"])[3]
    return ([{"reason": "risky_shape", "detail": shape} for shape in sorted(reach.risks)]
            + [{"reason": "removes_data", "detail": what} for what in sorted(reach.removes)])


def _unknown(reason, message, valid):
    return UsageError(message, details={"reason": reason, "valid": valid})


def _check_services(compose, catalog, mode, services):
    """Refuse a service that neither the catalog nor the compose configuration names.

    Returns the reasons to ask when the configuration could not be read, so a name stays unverified.
    """
    modes = [mode] if mode else sorted(catalog["modes"])
    valid = sorted({name for m in modes for name in _service_names(catalog["modes"][m])})
    unknown = [s for s in services if s not in valid]
    if unknown and "docker" in modes:
        engine = compose.engine()
        if not engine.available:
            return [("engine_unavailable", engine.reason)]
        try:
            config = compose.preview(None)[1]
        except DevteamError as exc:
            return [_refused(exc)]
        valid = sorted(set(valid) | {str(n) for n in (config.get("services") or {}) if docker.SERVICE_RE.match(str(n))})
        unknown = [s for s in services if s not in valid]
    if unknown:
        raise _unknown("unknown_service", "{} is not a service of this project".format(docker._safe(unknown[0], 80)),
                       valid)
    return []


def show_body(ctx, action, mode, services):
    """The ``environment show`` response for a bound checkout."""
    root = str(ctx.root)
    found = catalog_state(root)
    catalog = found.pop("catalog")
    state = found["state"]
    if mode is not None and (mode not in MODES or (catalog and mode not in catalog["modes"])):
        raise _unknown("unknown_mode", "unknown mode", sorted(catalog["modes"]) if catalog else list(MODES))
    services = sorted(set(services))
    if any(not docker.SERVICE_RE.match(s) for s in services):
        known = {n for b in (catalog or {}).get("modes", {}).values() for n in _service_names(b)}
        raise _unknown("unknown_service", "not a service name", sorted(known))
    body = dict(path=root, modes=[], action=action, mode=mode if action else None,
                services=services if action else [], commands=[], setup=[], flags=[], preview=None,
                plan_digest=None, approved=False, approved_at=None, ask=[], **found)
    asks = []
    if state == "absent":
        asks.append(("catalog_absent", None))
    elif state == "invalid":
        asks.append(("catalog_invalid", found["invalid_reason"]))
    elif state == "drifted":
        asks.append(("catalog_drifted", ", ".join(found["changed"] + found["added"] + found["removed"])[:500]))

    if catalog:
        plans, approvals = {}, {}
        if action:
            compose = _Compose(ctx)
            if services:
                asks += _check_services(compose, catalog, mode, services)
            for name in sorted(catalog["modes"]):
                plans[name] = _plan(compose, catalog, action, name, services)
                digest = plans[name]["plan_digest"]
                approvals[name] = environment_approval.approved_at(root, action, name, services, digest)
        body["modes"] = [{"mode": name, "inferred": block["inferred"], "services": _service_names(block),
                          "approved": bool(approvals[name]) if action else None}
                         for name, block in sorted(catalog["modes"].items())]
        if action:
            approved = [name for name in plans if approvals[name]]
            chosen = mode or (next(iter(plans)) if len(plans) == 1 else
                              approved[0] if len(approved) == 1 else None)
            if chosen is None:
                asks.append(("mode_required", None))
            else:
                plan = plans[chosen]
                asks += plan.pop("asks")
                if UNBINDABLE.intersection(reason for reason, _ in asks):
                    plan["plan_digest"] = None
                when = approvals[chosen] if plan["plan_digest"] else None
                body.update(plan, mode=chosen, approved_at=when, approved=bool(when))
                if plan["plan_digest"] and not when:
                    asks.append(("not_approved", None))

    unique = sorted(set(asks), key=lambda a: (ASK_ORDER.index(a[0]), str(a[1])))
    body["ask"] = [{"reason": reason, "detail": detail} for reason, detail in unique]
    return body


# ── commands ─────────────────────────────────────────────────────────────────

def _open(args):
    return docker._open(args, need_bound=True, probe_engine=False)


def cmd_show(args, emitter):
    ctx = _open(args)
    body = show_body(ctx, args.action, args.mode, args.service or [])
    reasons = ", ".join(sorted({a["reason"] for a in body["ask"]}))
    lines = ["{}: catalog {}".format(body["path"], body["state"])]
    lines += ["  {}".format(c["run"] or "(the process this session started)") for c in body["commands"]]
    if reasons:
        lines.append("  asks: {}".format(reasons))
    elif body["approved"]:
        lines.append("  approved on this machine on {}".format(body["approved_at"]))
    return body, "\n".join(lines)


def _read_request(source):
    try:
        if source == "-":
            data = getattr(sys.stdin, "buffer", sys.stdin).read(MAX_REQUEST_BYTES + 1)
            data = data.encode("utf-8") if isinstance(data, str) else data
        else:
            if not os.path.isfile(source):
                raise OSError("not a file")
            with open(source, "rb") as handle:
                data = handle.read(MAX_REQUEST_BYTES + 1)
        if len(data) > MAX_REQUEST_BYTES:
            raise ValueError("too large")
        value = json.loads(data.decode("utf-8-sig"))
    except (OSError, ValueError, RecursionError):
        value = None
    if not isinstance(value, dict):
        raise UsageError("--from must give a JSON object of at most 256 KiB", details={"reason": "invalid_json"})
    return value


def cmd_record(args, emitter):
    """Write the ``environment`` key of ``project.json``. Never commits the file."""
    if list(getattr(args, "raw_argv", None) or [])[:2] != ["environment", "record"]:
        raise UsageError(
            "a catalog write must be written as `devteam environment record ...`",
            hint="devteam environment record --path <dir> --from <file>", details={"reason": "non_canonical"},
        )
    ctx = _open(args)
    root = str(ctx.root)
    request = _read_request(args.source_file)
    try:
        block = build_catalog(root, request)
    except _Invalid as exc:
        raise UsageError(str(exc), details={"reason": exc.reason, "field": exc.field})
    changed = project.set_environment(root, block)
    body = {
        "path": root, "project_file": project.PROJECT_DIR + "/" + project.PROJECT_FILE, "state": "fresh",
        "modes": sorted(block["modes"]), "sources": sorted(block["sources"]), "changed": changed, "committed": False,
    }
    if not changed:
        return body, "the catalog in {} is already up to date".format(body["project_file"])
    return body, "recorded the environment catalog in {} (not committed)".format(body["project_file"])
