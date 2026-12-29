"""``devteam store access``: what the Codex Windows sandbox needs to read in devteam's folders (ADR-0137 § 6).

The sandbox runs as separate users of a local group and reads a profile folder only through an entry for
that group. :func:`check` reads the access lists and writes nothing. :func:`repair` grants, then verifies
with sandbox reads:

* ``core``: one read-and-execute entry, inherited;
* the two working folders under the data store (``tool-clarify`` for pre-run checks, ``tool-outputs`` for
  runs with no project): the same entry, on those two only;
* their parents, from the folder that holds ``data`` down to this machine's: read-attributes on that folder
  alone, never inherited, and only where the group cannot already read its attributes. A sandbox that cannot
  read the parents of its working folder does not stay in it. No other data-store folder gets any entry.

It never removes, replaces or resets an entry, never changes inheritance and never creates the group.
Nothing is granted on a folder that has any deny entry for the group: ``icacls /grant`` drops an explicit
one, and the explicit allow it adds outranks an inherited one. On the working folders and their parents a
deny of any identity that the grant would outrank stops it too.

``icacls`` takes a path, so ``--repair`` holds a handle on each parent and on both folders from before the
first grant until the last check (none can then be renamed, removed or swapped for a link), and keeps a
file open in both folders (a folder that is not empty cannot be turned into a junction in place). No
inheritable grant is made while a file under the folders has a second name (a hard link).

Every system call is behind :class:`WindowsAcl`, so the decisions are tested without it.
"""

import contextlib
import os
import secrets
import stat
import subprocess

from . import headless, jsonio, paths, providers, versions
from .errors import DevteamError, EnvError, UsageError

#: What `(RX)` is on a file system object: FILE_GENERIC_READ | FILE_GENERIC_EXECUTE.
READ_EXECUTE = 0x1200A9
READ_ATTRIBUTES, LIST_DIRECTORY = 0x80, 0x1
#: Stands for the machine folder of a machine that has no id yet: a path that does not exist.
_NO_MACHINE = "no-machine-id-yet"
_PROJECT_ONLY = "Project runs work, but pre-run checks and runs with no project do not."
_GENERIC = ((0x80000000, 0x120089), (0x40000000, 0x120116), (0x20000000, 0x1200A0), (0x10000000, 0x1F01FF))

ALLOW, DENY = 0, 1
OBJECT_INHERIT, CONTAINER_INHERIT, NO_PROPAGATE, INHERIT_ONLY = 0x1, 0x2, 0x4, 0x8

#: The problems listed by name; the rest are only counted.
MAX_PROBLEMS = 20
#: The files and folders looked at under the working folders before an inheritable grant.
MAX_WALK = 200000
#: The problems `--repair` itself solves.
_GRANTABLE = frozenset(("no-grant", "no-attributes"))

#: The states that exit 0; every other one is a finding (exit 1).
OK_STATES = ("granted", "already-readable", "repaired", "not-applicable")

_REASONS = {
    "no-grant": "no read and execute access for the group",
    "no-attributes": "the group cannot read the attributes of this parent folder (nothing more is needed)",
    "hard-link": "has a second name elsewhere (a hard link), which a grant would reach too",
    "too-large": "holds too many files to check for hard links",
    "not-inherited": "does not inherit the access (inheritance is turned off here)",
    "deny": "an entry denies access; devteam never removes or overrides it",
    "not-listable": "devteam cannot read it or its access list",
    "link": "is a link or a junction; devteam changes no access through it",
    "network": "is on a network path; devteam changes access on a local folder only",
    "not-a-folder": "is not a folder",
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
            (self._kernel.CreateFileW, pointer,
             [wintypes.LPCWSTR, dword, dword, pointer, dword, dword, pointer]),
            (self._kernel.GetFileInformationByHandle, wintypes.BOOL, [pointer, pointer]),
            (self._kernel.GetFinalPathNameByHandleW, dword, [pointer, wintypes.LPWSTR, dword, dword]),
            (self._kernel.CloseHandle, wintypes.BOOL, [pointer]),
        )
        for function, restype, argtypes in signatures:
            function.restype, function.argtypes = restype, argtypes

    def hold(self, path):
        """An open handle on the folder ``path`` itself (a link is not followed); raises ``OSError``."""
        return _Hold(self, path)

    def _open(self, path, access, share, disposition, flags):
        handle = self._kernel.CreateFileW(str(path), access, share, None, disposition, flags, None)
        if handle == self._c.c_void_p(-1).value:
            raise self._error()
        return handle

    def _final_path(self, handle):
        buffer = self._c.create_unicode_buffer(32768)
        length = self._kernel.GetFinalPathNameByHandleW(handle, buffer, len(buffer), 0)
        if not 0 < length < len(buffer):
            raise self._error()
        return buffer.value

    def _attributes(self, handle):
        information = (self._w.DWORD * 13)()  # BY_HANDLE_FILE_INFORMATION
        if not self._kernel.GetFileInformationByHandle(handle, information):
            raise self._error()
        return information[0]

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

    def grant_argv(self, path, sid, rights="(OI)(CI)(RX)"):
        buffer = self._c.create_unicode_buffer(260)
        if not self._kernel.GetSystemDirectoryW(buffer, len(buffer)):
            raise self._error()
        # `/grant` without `:r` adds to what the group already has.
        return [buffer.value + "\\icacls.exe", str(path), "/grant", "*%s:%s" % (sid, rights), "/q"]

    def grant(self, path, sid):
        """Add the entry. The exit code of icacls, whose text is in the system's language and is not read."""
        return self._run(self.grant_argv(path, sid))

    def grant_attributes(self, path, sid):
        """Let the group read the attributes of ``path``, that folder alone; nothing below it inherits."""
        return self._run(self.grant_argv(path, sid, "(RA)"))

    def _run(self, argv):
        return subprocess.run(argv, capture_output=True, timeout=600).returncode


class _Hold:
    """One folder held open: with the access that makes its share mode count, and without delete sharing,
    so that nothing renames or removes it, or a folder above it, until :meth:`close`."""

    def __init__(self, calls, path):
        self._calls, self._path, self._pin = calls, str(path), None
        # FILE_LIST_DIRECTORY | FILE_READ_ATTRIBUTES; share read and write; OPEN_EXISTING;
        # FILE_FLAG_BACKUP_SEMANTICS | FILE_FLAG_OPEN_REPARSE_POINT
        self._handle = calls._open(path, 0x81, 0x3, 3, 0x02200000)

    def pin(self):
        """Keep a file open in the folder until :meth:`close`: it is removed then, or when this process ends."""
        # GENERIC_WRITE | DELETE; no sharing; CREATE_NEW; TEMPORARY | DELETE_ON_CLOSE
        name = os.path.join(self._path, ".devteam-access-" + secrets.token_hex(8))
        self._pin = self._calls._open(name, 0x40010000, 0, 1, 0x04000100)

    def problem(self):
        """What the handle shows now: ``link``, ``not-a-folder``, ``network`` or None."""
        attributes = self._calls._attributes(self._handle)
        if attributes & paths._REPARSE_POINT:
            return "link"
        if not attributes & 0x10:  # FILE_ATTRIBUTE_DIRECTORY
            return "not-a-folder"
        final = self._calls._final_path(self._handle)
        if final.upper().startswith("\\\\?\\UNC\\"):
            return "network"
        # A pin that landed elsewhere was created through a link that was here for a moment.
        if self._pin is not None and os.path.dirname(self._calls._final_path(self._pin)).casefold() != \
                final.casefold():
            return "link"
        return None

    def close(self):
        for handle in (self._pin, self._handle):
            if handle is not None:
                self._calls._kernel.CloseHandle(handle)
        self._pin = self._handle = None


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


def _would_outrank(entries, rights):
    """Whether an entry of any identity, its own, inherited or for the contents, denies part of ``rights``."""
    return any(kind == DENY and _mapped(mask) & rights for kind, _flags, mask, _who in entries or ())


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


def _passed_down(entries):
    """The access list a folder created under one with ``entries`` would get."""
    if entries is None:
        return None
    return [(kind, 0x10 if flags & NO_PROPAGATE else 0x10 | flags & (OBJECT_INHERIT | CONTAINER_INHERIT),
             mask, who) for kind, flags, mask, who in entries if flags & CONTAINER_INHERIT]


def _tool_layout(machine):
    """``(parents, folders)``: the two working folders and what leads to them, outermost first."""
    data = paths.data_dir()
    return ([data.parent, data, paths.machines_dir(), paths.machine_dir(machine)],
            [paths.tool_clarify_dir(machine), paths.tool_outputs_dir(machine)])


def _location_problem(path):
    """Why no access list is changed at or through ``path``, else None (also for one that does not exist)."""
    try:
        info = os.lstat(str(path))
    except FileNotFoundError:
        return None
    except OSError:
        return "not-listable"
    if paths.is_link(path) or _is_reparse(info):
        return "link"
    if not stat.S_ISDIR(info.st_mode):
        return "not-a-folder"
    if str(paths.realpath_normalized(path)).startswith(("\\\\", "//")):
        return "network"
    return None


def _hard_links(folders):
    """``(path, reason)`` of what under ``folders`` keeps an inheritable grant off them: a file with more
    than one name, an item that cannot be looked at, or more than ``MAX_WALK`` items. Links and junctions
    are not followed; what disappears while being looked at is skipped."""
    seen = 0
    for top in folders:
        pending = [str(top)] if not paths.is_link(top) else []
        while pending:
            folder = pending.pop()
            try:
                with os.scandir(folder) as found:
                    for item in found:
                        seen += 1
                        if seen > MAX_WALK:
                            yield str(top), "too-large"
                            return
                        try:
                            # Not `item.stat()`: on Windows it has no link count.
                            info = os.lstat(item.path)
                        except FileNotFoundError:
                            continue
                        except OSError:
                            yield item.path, "not-listable"
                            continue
                        if stat.S_ISLNK(info.st_mode) or _is_reparse(info):
                            continue
                        if stat.S_ISDIR(info.st_mode):
                            pending.append(item.path)
                        elif info.st_nlink > 1:
                            yield item.path, "hard-link"
            except FileNotFoundError:
                continue
            except OSError:
                yield folder, "not-listable"


def inspect_tool_folders(acl, sid, machine, location=_location_problem):
    """``(needs, problems)`` of the working folders of ``machine``; writes nothing.

    ``needs`` is ``[(path, tree)]``: a working folder that lacks read and execute (``tree``), or a parent
    whose attributes the group cannot read. ``problems`` lists them as ``no-grant`` and ``no-attributes``,
    plus whatever keeps devteam from granting them. ``location`` answers for every component, granted or
    not, why no access list is changed at or through it.
    """
    parents, folders = _tool_layout(machine)
    needs, problems = [], []

    def problem(path, reason):
        item = {"path": str(path), "reason": reason}
        if item not in problems:
            problems.append(item)

    def entries(path, above):
        return acl.entries(path) if os.path.lexists(str(path)) else _passed_down(above)

    try:
        above = acl.entries(parents[0].parent)
    except OSError:
        above = []
    for path in parents:
        try:
            own = entries(path, above)
        except OSError:
            problem(path, "not-listable")
            return needs, problems
        if own is not None and _denied(own, sid):
            problem(path, "deny")
        # A folder's attributes are readable through its own list or through its parent's list right.
        if not (own is None or above is None or _allowed(own, sid) & READ_ATTRIBUTES
                or _allowed(above, sid) & LIST_DIRECTORY):
            needs.append((path, False))
            if _has_deny(own, sid):
                problem(path, "deny")
        above = own
    for path in folders:
        try:
            own = entries(path, above)
        except OSError:
            problem(path, "not-listable")
            continue
        granted = core_has_grant(own, sid)
        if own is not None and (_denied(own, sid) or not granted and _has_deny(own, sid)):
            problem(path, "deny")
        if not granted:
            needs.append((path, True))
    for component in [*parents, *folders]:
        reason = location(component)
        if reason:
            problem(component, reason)
    for path, tree in needs:
        try:
            own = acl.entries(path) if os.path.lexists(str(path)) else None
        except OSError:
            own = None
        if _would_outrank(own, READ_EXECUTE if tree else READ_ATTRIBUTES):
            problem(path, "deny")
        problem(path, "no-grant" if tree else "no-attributes")
    if any(tree for _path, tree in needs):
        for path, reason in _hard_links(folders):
            problem(path, reason)
    return needs, problems


@contextlib.contextmanager
def _held(acl, parents, folders):
    """Hold every component open, outermost first, with a file open in each working folder, and yield
    ``location(path)`` answered through those handles. Nothing is opened past a component with a problem."""
    holds, found = {}, {}

    def location(path):
        key = str(path)
        if key in found:
            return found[key]
        try:
            return holds[key].problem() if key in holds else None
        except OSError:
            return "not-listable"

    try:
        for path in [*parents, *folders]:
            try:
                holds[str(path)] = acl.hold(path)
            except OSError:
                found[str(path)] = "not-listable"
                break
            reason = location(path)
            if reason:
                found[str(path)] = reason
                break
        else:
            for folder in folders:
                try:
                    holds[str(folder)].pin()
                except OSError:
                    found[str(folder)] = "not-listable"
        yield location
    finally:
        for hold in reversed(list(holds.values())):
            hold.close()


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
        raise UsageError("an unattended session cannot change access to devteam's folders; only the user can")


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


def _folders(state, folders=(), changed=False, problems=()):
    """The ``tool_folders`` object of a result."""
    return {"state": state, "paths": [str(path) for path in folders], "changed": changed,
            "problems": list(problems)[:MAX_PROBLEMS], "problem_count": len(problems)}


def _result(state, core=None, group=None, changed=False, problems=(), detail=None, fix=None, tool_folders=None):
    if tool_folders is None:
        tool_folders = _folders(state if state in ("not-applicable", "not-set-up") else "skipped")
    return {"state": state, "core": str(core) if core else None, "group": group, "changed": changed,
            "problems": list(problems)[:MAX_PROBLEMS], "problem_count": len(problems), "detail": detail,
            "fix": fix, "tool_folders": tool_folders}


def _not_applicable():
    return _result("not-applicable", detail="Only the Codex sandbox on Windows needs this access.")


def _setup_fix(rule):
    return "Open PowerShell as administrator and run `%s`." % rule["setup"]


def _not_set_up(core, group, rule, detail, changed=False):
    return _result("not-set-up", core, group, changed, detail=detail, fix=_setup_fix(rule))


def _no_group(core, rule):
    return _not_set_up(core, rule["group"], rule, "This computer has no local group %s." % rule["group"])


#: What a person does about each problem that `--repair` leaves as it is.
_MANUAL_FIXES = (
    ("not-inherited", "Turn inheritance back on for the folders listed."),
    ("deny", "Remove the entry that denies access, if it is not wanted."),
    ("hard-link", "Delete the files listed (only that name of each goes)."),
    ("too-large", "Delete old run folders that are no longer needed."),
    ("not-listable", "Make sure your account can open the items listed and read their permissions."),
    ("link", "Make each folder listed as a link a real folder (`DEVTEAM_HOME` sets where devteam keeps them)."),
    ("network", "Keep devteam's folders on a local drive (`DEVTEAM_HOME` sets where)."),
    ("not-a-folder", "Move aside what is in the place of each folder listed."),
)
_REPAIR_FIX = "Run `devteam store access --repair`."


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
    machine = paths.machine_id(create=False)
    needs, tool_problems = inspect_tool_folders(acl, sid, machine or _NO_MACHINE)
    tools_ok = not needs and not tool_problems
    tools_repairable = all(item["reason"] in _GRANTABLE for item in tool_problems)
    if not machine:
        tool_problems = [item for item in tool_problems if _NO_MACHINE not in item["path"]]
    tools = _folders("granted" if tools_ok else "missing", _tool_layout(machine)[1] if machine else (),
                     problems=tool_problems)
    core_ok = granted and not problems
    if core_ok and tools_ok:
        return _result("granted", core, rule["group"], tool_folders=tools,
                       detail="The group has read access to the core and to the folders of pre-run checks and of "
                              "runs with no project.")
    fixes = []
    if not core_ok:
        # `no-grant` alone is what `--repair` fixes; a deny or an unreadable list stops it.
        repairable = not granted and {item["reason"] for item in problems} == {"no-grant"}
        fixes.append(_REPAIR_FIX if repairable else _manual_fix(problems))
    if not tools_ok:
        fixes.append(_REPAIR_FIX if tools_repairable else _manual_fix(tool_problems))
    return _result("missing", core, rule["group"], problems=problems, tool_folders=tools,
                   detail=_PROJECT_ONLY if core_ok else "The sandbox cannot read all of devteam's core.",
                   fix=" ".join(dict.fromkeys(fixes)))


def repair(platform=None, table=None, acl=None, probe=None, before_probe=None, folder_probe=None):
    """Grant the access ``core`` and the working folders lack, then verify it; success is only what a
    sandbox read showed. The working folders are reached only once ``core`` is readable.

    ``before_probe`` is called once, before the first sandbox read, which can take minutes.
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
        tools, why, fix = _repair_tool_folders(acl, sid, rule, provider, folder_probe, platform, table)
        if tools["state"] not in OK_STATES:
            return _result(tools["state"], core, group, changed, detail="%s %s" % (_PROJECT_ONLY, why), fix=fix,
                           tool_folders=tools)
        state = "repaired" if changed or tools["changed"] else "already-readable"
        return _result(state, core, group, changed, tool_folders=tools,
                       detail="The sandbox read the devteam harness in core and a file from inside a working "
                              "folder, so project runs, pre-run checks and runs with no project have their access.")
    if answer == "not-setup":
        return _not_set_up(core, group, rule, "Codex's sandbox did not run a command.", changed)
    if answer == "unreadable":
        return _result("unreadable", core, group, changed,
                       detail="The group has the access, but the sandbox still cannot read the harness.",
                       fix="Run `devteam bind --mode copy` in the project folder.")
    return _result("unverified", core, group, changed,
                   detail="The group has the access, but no sandbox read could confirm it: the tool was not found "
                          "on PATH.", fix="Run this again where the `%s` command works." % provider)


def _repair_tool_folders(acl, sid, rule, provider, folder_probe, platform, table):
    """``(tool_folders, why, fix)``: create the two working folders when missing, grant what they and
    their parents lack, then verify with a sandbox read from inside one; ``why`` is None on success.

    A machine with no id yet gets one here, as its first run would: without it the folders cannot be
    named, and the access has to be there before that run.
    """
    changed, folders = False, []

    def failed(state, why, problems=(), fix=None):
        return _folders(state, folders, changed, problems), why, fix

    def blocked(found):
        return failed("failed", "No access was changed on them.", found, _manual_fix(found))

    try:
        # Before anything is created (the id is a file in `data`): nothing is made through a link.
        parents, leaves = _tool_layout(paths.machine_id(create=False) or _NO_MACHINE)
        found = [{"path": str(path), "reason": reason} for path in [*parents, *leaves]
                 for reason in [_location_problem(path)] if reason]
        if found:
            return blocked(found)
        machine = paths.machine_id()
        parents, folders = _tool_layout(machine)
        if headless.unworkable_folder(folders[0]):
            return failed("failed", "Their path holds [ or ], which Windows PowerShell in the sandbox cannot work "
                                    "in; no access was changed on them.",
                          fix="Set `DEVTEAM_HOME` to a folder whose path has neither character.")
        for folder in folders:
            jsonio.ensure_dir(folder)
    except (DevteamError, OSError) as error:
        return failed("failed", "Their folders could not be created: %s." % getattr(error, "message", error))
    # Held from here to the last check: what is checked is what icacls is then given.
    with _held(acl, parents, folders) as location:
        needs, problems = inspect_tool_folders(acl, sid, machine, location)
        if any(item["reason"] not in _GRANTABLE for item in problems):
            return blocked(problems)
        for path, tree in needs:
            before = None
            try:
                before = acl.entries(path)
                code = (acl.grant if tree else acl.grant_attributes)(path, sid)
                why = "icacls exit code %d on %s" % (code, path) if code else None
            except (OSError, subprocess.TimeoutExpired) as error:
                why = "icacls did not finish on %s: %s" % (path, error)
            if why:
                try:
                    changed = changed or acl.entries(path) != before
                except OSError:
                    why += "; its access list could not be read back, so what changed is unknown"
                return failed("failed", "The access could not be set (%s)." % why, problems)
            changed = True
        needs, problems = inspect_tool_folders(acl, sid, machine, location)
        if needs or problems:
            return failed("failed", "The access did not appear on them.", problems, _manual_fix(problems))
    answer =(folder_probe or headless.probe_folder_read)(provider, folders[0], platform=platform, table=table)
    if answer == "readable":
        return _folders("repaired" if changed else "already-readable", folders, changed), None, None
    if answer == "not-setup":
        return failed("not-set-up", "Codex's sandbox did not run a command.", fix=_setup_fix(rule))
    if answer == "unreadable":
        return failed("unreadable", "The access is set, but the sandbox still cannot work in the folder.",
                      fix="Run the tool in a project whose folder the sandbox can read, without the pre-run check.")
    return failed("unverified", "The access is set, but no sandbox read could confirm it.",
                  fix="Run this again where the `%s` command works." % provider)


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
    tools = result["tool_folders"]
    if tools["state"] not in ("not-applicable", "not-set-up", "skipped"):
        lines.append("folders of pre-run checks and runs with no project: {}".format(tools["state"]))
        # A folder with a problem is named once, on its problem's line.
        listed = {item["path"] for item in tools["problems"]}
        lines += ["  {}".format(path) for path in tools["paths"] if path not in listed]
        if tools["changed"]:
            lines.append("changed: their access lists (read for {}, and read-attributes on their parents)".format(
                result["group"]))
        for item in tools["problems"]:
            lines.append("  {}: {}".format(item["path"], _REASONS[item["reason"]]))
        if tools["problem_count"] > len(tools["problems"]):
            lines.append("  and {} more".format(tools["problem_count"] - len(tools["problems"])))
    if result["fix"]:
        lines.append("fix:   {}".format(result["fix"]))
    return "\n".join(lines)
