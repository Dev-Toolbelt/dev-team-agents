"""``devteam store access``: the Codex Windows sandbox's read access to devteam's ``core`` (ADR-0135 § 6).

The sandbox runs as separate users of a local group and reads a profile folder only through an entry for
that group. :func:`check` reads the access lists and writes nothing. :func:`repair` adds one read-and-execute
entry, inherited, on ``core`` and nowhere else, then reads one core file from inside the sandbox. It never
removes, replaces or resets an entry, never changes inheritance and never creates the group. Nothing is
granted when ``core`` has any deny entry for the group: ``icacls /grant`` drops an explicit one, and the
explicit allow it adds outranks an inherited one.

Every system call is behind :class:`WindowsAcl`, so the decisions are tested without it.
"""

import os
import subprocess

from . import headless, paths, providers, versions
from .errors import EnvError, UsageError

#: What `(RX)` is on a file system object: FILE_GENERIC_READ | FILE_GENERIC_EXECUTE.
READ_EXECUTE = 0x1200A9
_GENERIC = ((0x80000000, 0x120089), (0x40000000, 0x120116), (0x20000000, 0x1200A0), (0x10000000, 0x1F01FF))

ALLOW, DENY = 0, 1
OBJECT_INHERIT, CONTAINER_INHERIT, NO_PROPAGATE, INHERIT_ONLY = 0x1, 0x2, 0x4, 0x8

#: The problems listed by name; the rest are only counted.
MAX_PROBLEMS = 20

#: The states that exit 0; every other one is a finding (exit 1).
OK_STATES = ("granted", "already-readable", "repaired", "not-applicable")

_REASONS = {
    "no-grant": "no read and execute access for the group",
    "not-inherited": "does not inherit the access (inheritance is turned off here)",
    "deny": "an entry denies the group; devteam never removes it",
    "not-listable": "devteam cannot read it or its access list",
}


class WindowsAcl:
    """The Windows calls. SIDs are strings, so nothing here depends on the system's language."""

    def __init__(self):
        import ctypes
        from ctypes import wintypes

        self._c, self._w = ctypes, wintypes
        self._advapi = ctypes.WinDLL("advapi32", use_last_error=True)
        self._kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        pointer = ctypes.c_void_p
        dword = wintypes.DWORD
        signatures = (
            (self._advapi.LookupAccountNameW, wintypes.BOOL,
             [wintypes.LPCWSTR, wintypes.LPCWSTR, pointer, ctypes.POINTER(dword), wintypes.LPWSTR,
              ctypes.POINTER(dword), ctypes.POINTER(ctypes.c_int)]),
            (self._advapi.ConvertSidToStringSidW, wintypes.BOOL, [pointer, ctypes.POINTER(pointer)]),
            (self._advapi.GetNamedSecurityInfoW, dword,
             [wintypes.LPCWSTR, ctypes.c_int, dword, pointer, pointer, ctypes.POINTER(pointer), pointer,
              ctypes.POINTER(pointer)]),
            (self._advapi.GetAclInformation, wintypes.BOOL, [pointer, pointer, dword, ctypes.c_int]),
            (self._advapi.GetAce, wintypes.BOOL, [pointer, dword, ctypes.POINTER(pointer)]),
            (self._kernel.LocalFree, pointer, [pointer]),
            (self._kernel.GetComputerNameW, wintypes.BOOL, [wintypes.LPWSTR, ctypes.POINTER(dword)]),
            (self._kernel.GetSystemDirectoryW, wintypes.UINT, [wintypes.LPWSTR, wintypes.UINT]),
        )
        for function, restype, argtypes in signatures:
            function.restype, function.argtypes = restype, argtypes

    def _error(self, code=None):
        return self._c.WinError(code if code is not None else self._c.get_last_error())

    def _sid_text(self, sid):
        text = self._c.c_void_p()
        if not self._advapi.ConvertSidToStringSidW(sid, self._c.byref(text)):
            raise self._error()
        try:
            return self._c.wstring_at(text)
        finally:
            self._kernel.LocalFree(text)

    def local_group_sid(self, name):
        """The SID of this computer's local group ``name``, else None (also for a domain account so named)."""
        c, w = self._c, self._w
        computer = c.create_unicode_buffer(256)
        size = w.DWORD(len(computer))
        if not self._kernel.GetComputerNameW(computer, c.byref(size)):
            raise self._error()
        sid = c.create_string_buffer(256)
        domain = c.create_unicode_buffer(256)
        sid_size, domain_size, use = w.DWORD(len(sid)), w.DWORD(len(domain)), c.c_int()
        if not self._advapi.LookupAccountNameW(None, "%s\\%s" % (computer.value, name), sid, c.byref(sid_size),
                                               domain, c.byref(domain_size), c.byref(use)):
            code = c.get_last_error()
            if code == 1332:  # ERROR_NONE_MAPPED
                return None
            raise self._error(code)
        # 4 is SidTypeAlias, a local group.
        if use.value != 4 or domain.value.casefold() != computer.value.casefold():
            return None
        return self._sid_text(sid)

    def entries(self, path):
        """``[(type, flags, mask, sid)]`` of the access list of ``path``; None when it has none (all access)."""
        c = self._c
        acl, descriptor = c.c_void_p(), c.c_void_p()
        # SE_FILE_OBJECT, DACL_SECURITY_INFORMATION
        code = self._advapi.GetNamedSecurityInfoW(str(path), 1, 4, None, None, c.byref(acl), None,
                                                  c.byref(descriptor))
        if code:
            raise self._error(code)
        try:
            if not acl:
                return None
            sizes = (self._w.DWORD * 3)()
            if not self._advapi.GetAclInformation(acl, sizes, c.sizeof(sizes), 2):  # AclSizeInformation
                raise self._error()
            found = []
            for index in range(sizes[0]):
                ace = c.c_void_p()
                if not self._advapi.GetAce(acl, index, c.byref(ace)):
                    raise self._error()
                kind, flags = (c.c_ubyte * 2).from_address(ace.value)
                if kind in (ALLOW, DENY):
                    mask = c.c_uint32.from_address(ace.value + 4).value
                    found.append((kind, flags, mask, self._sid_text(c.c_void_p(ace.value + 8))))
            return found
        finally:
            self._kernel.LocalFree(descriptor)

    def grant_argv(self, path, sid):
        buffer = self._c.create_unicode_buffer(260)
        if not self._kernel.GetSystemDirectoryW(buffer, len(buffer)):
            raise self._error()
        # `/grant` without `:r` adds to what the group already has.
        return [buffer.value + "\\icacls.exe", str(path), "/grant", "*%s:(OI)(CI)(RX)" % sid, "/q"]

    def grant(self, path, sid):
        """Add the entry. The exit code of icacls, whose text is in the system's language and is not read."""
        return subprocess.run(self.grant_argv(path, sid), capture_output=True, timeout=600).returncode


def _mapped(mask):
    for generic, specific in _GENERIC:
        if mask & generic:
            mask = (mask & ~generic) | specific
    return mask


def _allowed(entries, sid, flag=0):
    """The rights ``sid`` is allowed on the object itself, or (``flag``) passes down to every new child."""
    total = 0
    for kind, flags, mask, who in entries:
        if kind != ALLOW or who != sid:
            continue
        applies = flags & flag and not flags & NO_PROPAGATE if flag else not flags & INHERIT_ONLY
        if applies:
            total |= _mapped(mask)
    return total


def _denied(entries, sid):
    return any(kind == DENY and who == sid and not flags & INHERIT_ONLY and _mapped(mask) & READ_EXECUTE
               for kind, flags, mask, who in entries)


def _has_deny(entries, sid):
    """Any deny of the group, its own or inherited, of any right: a grant would remove or outrank it."""
    return any(kind == DENY and who == sid for kind, _flags, _mask, who in entries or ())


def core_has_grant(entries, sid):
    """Whether ``core``'s access list already gives the group read and execute, on itself and on what is in it."""
    return entries is None or all(_allowed(entries, sid, flag) & READ_EXECUTE == READ_EXECUTE
                                  for flag in (0, OBJECT_INHERIT, CONTAINER_INHERIT))


def _is_reparse(info):
    return bool(getattr(info, "st_file_attributes", 0) & paths._REPARSE_POINT)


def _children(core):
    """``(path, listed)`` of every file and folder under ``core``; links and junctions are neither listed
    nor followed."""
    pending = [str(core)]
    while pending:
        folder = pending.pop()
        try:
            with os.scandir(folder) as found:
                items = sorted(found, key=lambda item: item.name)
        except OSError:
            yield folder, False
            continue
        for item in items:
            try:
                info = item.stat(follow_symlinks=False)
            except OSError:
                yield item.path, False
                continue
            if item.is_symlink() or _is_reparse(info):
                continue
            if item.is_dir(follow_symlinks=False):
                pending.append(item.path)
            yield item.path, True


def inspect(acl, core, sid):
    """``(granted on core, problems)``; a problem is ``{"path", "reason"}``."""
    try:
        root = acl.entries(core)
    except OSError:
        return False, [{"path": str(core), "reason": "not-listable"}]
    problems = []
    granted = core_has_grant(root, sid)
    # Without the grant, any deny matters: it is what keeps `--repair` from adding it.
    if root is not None and (_denied(root, sid) or not granted and _has_deny(root, sid)):
        problems.append({"path": str(core), "reason": "deny"})
    if not granted:
        # What is below inherits from here: listing each of them would repeat this one finding.
        return False, problems + [{"path": str(core), "reason": "no-grant"}]
    for path, listed in _children(core):
        entries = None
        if listed:
            try:
                entries = acl.entries(path)
            except OSError:
                listed = False
        if not listed:
            problems.append({"path": path, "reason": "not-listable"})
        elif entries is None:
            continue
        elif _denied(entries, sid):
            problems.append({"path": path, "reason": "deny"})
        elif _allowed(entries, sid) & READ_EXECUTE != READ_EXECUTE:
            problems.append({"path": path, "reason": "not-inherited"})
    return True, problems


def validated_core():
    """The active store's ``core``, or the refusal that keeps a grant inside it."""
    core = paths.core_dir()
    try:
        info = os.lstat(str(core))
    except OSError:
        raise EnvError("devteam's core folder does not exist: {}".format(core),
                       hint="Install devteam's core first; `devteam path` shows the store.")
    if paths.is_link(core) or _is_reparse(info):
        raise EnvError("{} is a link or a junction; devteam will not change access through it".format(core))
    if not core.is_dir():
        raise EnvError("{} is not a folder".format(core))
    real_core = os.path.normcase(str(paths.realpath_normalized(core)))
    if real_core.startswith(("\\\\", "//")):
        raise EnvError("{} is on a network path; devteam changes access on a local folder only".format(core))
    # The default data folder too: $DEVTEAM_HOME moves the active one, not what the user keeps there.
    for data in (paths.data_dir(), paths.default_data_dir()):
        real_data = os.path.normcase(str(paths.realpath_normalized(data)))
        try:
            common = os.path.commonpath([real_core, real_data])
        except ValueError:  # different drives
            continue
        if common in (real_core, real_data):
            raise EnvError("devteam's core ({}) and data store ({}) overlap; no access was changed".format(
                core, data))
    return core


def refuse_unattended():
    """``--repair`` changes an access list: a person asks for it, never a run nobody is watching."""
    if os.environ.get(headless.UNATTENDED_ENV) == "1":
        raise UsageError("an unattended session cannot change access to devteam's core; only the user can")


def _rule(platform, table):
    """``(provider, sandbox check)`` of the tool whose sandbox reads through a local group, else Nones."""
    table = table if table is not None else headless._load()
    for name in providers.ALL_PROVIDERS:
        rule = headless._on_platform((table["providers"].get(name) or {}).get("sandbox_check"), platform)
        if rule and rule.get("group"):
            return name, rule
    return None, None


def _harness_file():
    version = versions.current()
    if not version:
        return None
    target = paths.version_dir(version).joinpath(headless._HARNESS_LINK[1], *headless._HARNESS_FILE)
    return target if target.is_file() else None


def _result(state, core=None, group=None, changed=False, problems=(), detail=None, fix=None):
    return {"state": state, "core": str(core) if core else None, "group": group, "changed": changed,
            "problems": list(problems)[:MAX_PROBLEMS], "problem_count": len(problems), "detail": detail,
            "fix": fix}


def _not_applicable():
    return _result("not-applicable", detail="Only the Codex sandbox on Windows needs this access.")


def _not_set_up(core, group, rule, detail, changed=False):
    return _result("not-set-up", core, group, changed, detail=detail,
                   fix="Open PowerShell as administrator and run `%s`." % rule["setup"])


def _no_group(core, rule):
    return _not_set_up(core, rule["group"], rule, "This computer has no local group %s." % rule["group"])


#: What a person does about each problem that `--repair` leaves as it is.
_MANUAL_FIXES = (
    ("not-inherited", "Turn inheritance back on for the folders listed."),
    ("deny", "Remove the entry that denies the group, if it is not wanted."),
    ("not-listable", "Make sure your account can open the items listed and read their permissions."),
)


def _manual_fix(problems):
    reasons = {item["reason"] for item in problems}
    steps = [text for reason, text in _MANUAL_FIXES if reason in reasons]
    return " ".join(steps + ["(Properties, Security, Advanced.) Then run `devteam store access` again."])


def check(platform=None, table=None, acl=None):
    """Read the access lists and report; writes nothing and starts no program."""
    _provider, rule = _rule(platform, table)
    if not rule:
        return _not_applicable()
    core = validated_core()
    acl = acl or WindowsAcl()
    sid = acl.local_group_sid(rule["group"])
    if not sid:
        return _no_group(core, rule)
    granted, problems = inspect(acl, core, sid)
    if granted and not problems:
        return _result("granted", core, rule["group"], detail="The group has read access to the core.")
    # `no-grant` alone is what `--repair` fixes; a deny or an unreadable list stops it.
    repairable = not granted and {item["reason"] for item in problems} == {"no-grant"}
    return _result("missing", core, rule["group"], problems=problems,
                   detail="The sandbox cannot read all of devteam's core.",
                   fix="Run `devteam store access --repair`." if repairable else _manual_fix(problems))


def repair(platform=None, table=None, acl=None, probe=None, before_probe=None):
    """Grant the access when ``core`` lacks it, then verify it; success is only what a sandbox read showed.

    ``before_probe`` is called once, before the sandbox read, which can take minutes.
    """
    provider, rule = _rule(platform, table)
    if not rule:
        return _not_applicable()
    core = validated_core()
    target = _harness_file()
    if target is None:
        raise EnvError("devteam's core has no current version with a harness file to read; no access was changed",
                       hint="Install a version first; `devteam store list` shows what is there.")
    group = rule["group"]
    acl = acl or WindowsAcl()
    sid = acl.local_group_sid(group)
    if not sid:
        return _no_group(core, rule)
    try:
        entries = acl.entries(core)
    except OSError as error:
        return _result("failed", core, group, detail="The access list of the core cannot be read: %s." % error)
    changed = False
    if not core_has_grant(entries, sid):
        if _has_deny(entries, sid):
            problems = [{"path": str(core), "reason": "deny"}]
            return _result("failed", core, group, problems=problems,
                           detail="An entry on the core, its own or inherited, denies the group. A grant would "
                                  "override it, so nothing was changed.",
                           fix=_manual_fix(problems))
        try:
            code = acl.grant(core, sid)
        except (OSError, subprocess.TimeoutExpired) as error:
            return _grant_failed(acl, core, group, entries, "icacls did not finish: %s." % error)
        if code:
            why = "Windows denied access" if code == 5 else "icacls failed"
            return _grant_failed(acl, core, group, entries,
                                 "%s (icacls exit code %d). Your account may not be allowed to change the access "
                                 "of this folder." % (why, code))
        changed = True
    granted, problems = inspect(acl, core, sid)
    if not granted:
        return _result("failed", core, group, changed, problems, detail="The access did not appear on the core.")
    if problems:
        return _result("unreadable", core, group, changed, problems,
                       detail="The core has the access, but part of it still cannot be read.",
                       fix=_manual_fix(problems))
    if before_probe:
        before_probe()
    answer = (probe or headless.probe_core_read)(provider, target, platform=platform, table=table)
    if answer == "readable":
        return _result("repaired" if changed else "already-readable", core, group, changed,
                       detail="The sandbox read the devteam harness in core. This covers core only, not the "
                              "folder of a pre-run check or of a tool run with no project.")
    if answer == "not-setup":
        return _not_set_up(core, group, rule, "Codex's sandbox did not run a command.", changed)
    if answer == "unreadable":
        return _result("unreadable", core, group, changed,
                       detail="The group has the access, but the sandbox still cannot read the harness.",
                       fix="Run `devteam bind --mode copy` in the project folder.")
    return _result("unverified", core, group, changed,
                   detail="The group has the access, but no sandbox read could confirm it: the tool was not found "
                          "on PATH.", fix="Run this again where the `%s` command works." % provider)


def _grant_failed(acl, core, group, before, detail):
    """``failed``, with ``changed`` read back from ``core``: icacls may have written before it stopped."""
    try:
        changed = acl.entries(core) != before
    except OSError:
        changed = False
        detail += " The access list could not be read back, so what changed is unknown."
    return _result("failed", core, group, changed, detail=detail)


def human(result):
    lines = ["state: {}".format(result["state"])]
    if result["core"]:
        lines.append("core:  {}".format(result["core"]))
    if result["changed"]:
        lines.append("changed: the access list of the core (read and execute for {})".format(result["group"]))
    if result["detail"]:
        lines.append(result["detail"])
    for item in result["problems"]:
        lines.append("  {}: {}".format(item["path"], _REASONS[item["reason"]]))
    if result["problem_count"] > len(result["problems"]):
        lines.append("  and {} more".format(result["problem_count"] - len(result["problems"])))
    if result["fix"]:
        lines.append("fix:   {}".format(result["fix"]))
    return "\n".join(lines)
