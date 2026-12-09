"""How a provider CLI is launched (`provider_binary`): the Windows walk over PATH runs here on a
fake disk through the resolver's seams, so every OS checks it; the real launch runs on Windows only."""

import json
import ntpath
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from devteam_support import REPO_ROOT  # noqa: F401  (puts scripts/lib on sys.path)

from devteam import headless, provider_binary, providers

NPM = "C:\\Users\\dev\\AppData\\Roaming\\npm"
OTHER = "C:\\Tools"
RUN = "D:\\Projects\\site"
NODE = "C:\\Program Files\\nodejs"


def _key(path):
    return provider_binary._norm(path, True)


class FakeDisk:
    """The three members `provider_binary._RealFs` has, over a dict of Windows paths."""

    def __init__(self, files=None, links=None, identities=None):
        self.ids = {_key(k): v for k, v in (identities or {}).items()}
        self.files = {}
        self.links = {_key(k): v for k, v in (links or {}).items()}
        for path, data in (files or {}).items():
            self.put(path, data)

    def put(self, path, data=b""):
        self.files[_key(path)] = data.encode("utf-8") if isinstance(data, str) else data

    def isfile(self, path):
        return _key(path) in self.files

    def realpath(self, path):
        return self.links.get(_key(path), _key(path))

    def identity(self, path):
        return self.ids.get(_key(path))

    def read(self, path, limit):
        data = self.files.get(_key(path))
        return data if data is not None and len(data) <= limit else None


def _crlf(text):
    return text.replace("\n", "\r\n")


def exe_shim(relative):
    """What npm writes for a package whose `bin` is a native executable."""
    return _crlf('@ECHO off\nGOTO start\n:find_dp0\nSET dp0=%~dp0\nEXIT /b\n:start\nSETLOCAL\n'
                 'CALL :find_dp0\n\n"%dp0%\\{}"   %*\n'.format(relative))


def node_shim(relative):
    """What npm writes for a package whose `bin` is a node script."""
    return _crlf(
        '@ECHO off\nGOTO start\n:find_dp0\nSET dp0=%~dp0\nEXIT /b\n:start\nSETLOCAL\nCALL :find_dp0\n\n'
        'IF EXIST "%dp0%\\node.exe" (\n  SET "_prog=%dp0%\\node.exe"\n) ELSE (\n  SET "_prog=node"\n'
        '  SET PATHEXT=%PATHEXT:;.JS;=;%\n)\n\n'
        'endLocal & goto #_undefined_# 2>NUL || title %COMSPEC% & set PATHEXT=%PATHEXT:;.JS;=;% & '
        '"%_prog%"  "%dp0%\\{}" %*\n'.format(relative))


POSIX_SHIM = "#!/bin/sh\nexec node \"$basedir/node_modules/x/cli.js\" \"$@\"\n"
EXE_REL = "node_modules\\pkg\\bin\\tool.exe"
JS_REL = "node_modules\\pkg\\bin\\tool.js"


def resolve(disk, path, name="tool", **kwargs):
    kwargs.setdefault("cwd", RUN)
    return provider_binary.resolve(name, platform="win32", path=path, fs=disk, **kwargs)


class WindowsResolverTests(unittest.TestCase):
    def test_the_exe_wins_over_the_shims_beside_it(self):
        disk = FakeDisk({NPM + "\\tool.exe": "", NPM + "\\tool.cmd": exe_shim(EXE_REL), NPM + "\\tool": POSIX_SHIM})
        self.assertEqual(resolve(disk, NPM), ([NPM + "\\tool.exe"], None))

    def test_an_npm_cmd_resolves_to_the_exe_it_starts(self):
        target = NPM + "\\" + EXE_REL
        disk = FakeDisk({NPM + "\\tool.cmd": exe_shim(EXE_REL), NPM + "\\tool": POSIX_SHIM, target: ""})
        self.assertEqual(resolve(disk, NPM), ([target], None))

    def test_an_npm_cmd_for_a_node_script_resolves_to_node_exe_and_the_script(self):
        script = NPM + "\\" + JS_REL
        base = {NPM + "\\tool.cmd": node_shim(JS_REL), script: ""}
        beside = FakeDisk(dict(base, **{NPM + "\\node.exe": ""}))
        self.assertEqual(resolve(beside, NPM), ([NPM + "\\node.exe", script], None))
        # Without a node.exe in the shim's folder the one on PATH is the program, never a bare `node`.
        on_path = FakeDisk(dict(base, **{NODE + "\\node.exe": ""}))
        self.assertEqual(resolve(on_path, NPM + ";" + NODE), ([NODE + "\\node.exe", script], None))
        self.assertEqual(resolve(FakeDisk(base), NPM), (None, provider_binary.UNSUPPORTED))

    def test_the_extensionless_shim_alone_is_never_picked(self):
        disk = FakeDisk({NPM + "\\tool": POSIX_SHIM, NPM + "\\tool.ps1": "x"})
        self.assertEqual(resolve(disk, NPM), (None, provider_binary.NOT_FOUND))

    def test_an_unresolvable_cmd_is_unsupported_but_a_later_exe_still_wins(self):
        disk = FakeDisk({NPM + "\\tool.cmd": "@ECHO off\r\nsomething %* else\r\n", OTHER + "\\tool.exe": ""})
        self.assertEqual(resolve(disk, NPM), (None, provider_binary.UNSUPPORTED))
        self.assertEqual(resolve(disk, NPM + ";" + OTHER), ([OTHER + "\\tool.exe"], None))

    def test_a_cmd_that_is_not_a_shim_of_a_known_shape_is_unsupported(self):
        for label, text in {
            "other program": exe_shim(EXE_REL).replace('"%dp0%', '"C:\\Windows\\evil.exe" "%dp0%'),
            "not node": node_shim(JS_REL).replace('SET "_prog=node"', 'SET "_prog=python"'),
            "absolute target": exe_shim("C:\\Windows\\evil.exe"),
            "shell metacharacter": exe_shim("bin\\a&b.exe"),
        }.items():
            with self.subTest(label):
                disk = FakeDisk({NPM + "\\tool.cmd": text, NPM + "\\node.exe": "", NPM + "\\bin\\a&b.exe": ""})
                self.assertEqual(resolve(disk, NPM), (None, provider_binary.UNSUPPORTED))

    def test_a_file_longer_than_a_shim_is_unsupported(self):
        text = exe_shim(EXE_REL) + "REM " + "x" * provider_binary.SHIM_MAX_BYTES + "\r\n"
        disk = FakeDisk({NPM + "\\tool.cmd": text, NPM + "\\" + EXE_REL: ""})
        self.assertEqual(resolve(disk, NPM), (None, provider_binary.UNSUPPORTED))

    def test_a_cmd_whose_target_leaves_the_shims_folder_is_unsupported(self):
        outside = "C:\\Users\\dev\\AppData\\Roaming\\evil.exe"
        disk = FakeDisk({NPM + "\\tool.cmd": exe_shim("..\\evil.exe"), outside: ""})
        self.assertEqual(resolve(disk, NPM), (None, provider_binary.UNSUPPORTED))
        # A link inside the folder that points out of it is the same escape.
        inside = NPM + "\\" + EXE_REL
        linked = FakeDisk({NPM + "\\tool.cmd": exe_shim(EXE_REL), inside: ""}, links={inside: outside})
        self.assertEqual(resolve(linked, NPM), (None, provider_binary.UNSUPPORTED))

    def test_the_run_folder_the_current_folder_and_relative_entries_are_skipped(self):
        disk = FakeDisk({RUN + "\\tool.exe": "", RUN + "\\bin\\tool.exe": "", "bin\\tool.exe": "",
                         "C:\\Elsewhere\\tool.exe": ""})
        entries = ";".join([RUN, "bin", ".", "", "C:\\Elsewhere"])
        self.assertEqual(resolve(disk, entries, cwd=RUN), (["C:\\Elsewhere\\tool.exe"], None))
        # The same entries, reached as the current folder or as the run folder, with other casing.
        self.assertEqual(resolve(disk, RUN.upper(), cwd=RUN.lower()), (None, provider_binary.NOT_FOUND))
        away = "C:\\Away"
        self.assertEqual(resolve(disk, RUN + "\\bin", cwd=away, avoid=[RUN]), (None, provider_binary.NOT_FOUND))
        self.assertEqual(resolve(disk, RUN + "\\bin", cwd=away), ([RUN + "\\bin\\tool.exe"], None))

    def test_aliases_of_the_run_folder_and_the_current_folder_are_skipped(self):
        target = RUN + "\\bin\\tool.exe"
        disk = FakeDisk({target: ""}, links={
            "C:\\Link\\bin": RUN + "\\bin",              # a junction
            "D:\\PROJEC~1\\site\\bin": RUN + "\\bin",  # an 8.3 name
            "X:\\bin": RUN + "\\bin",                    # subst or a mapped drive
        })
        aliases = ["C:\\Link\\bin", "D:\\PROJEC~1\\site\\bin", "X:\\bin", "\\\\?\\" + RUN + "\\bin",
                   "\\\\localhost\\d$\\Projects\\site\\bin", "\\\\?\\UNC\\localhost\\d$\\Projects\\site\\bin",
                   "D:\\Projects\\site.\\bin", "D:\\Projects\\site \\bin", "d:/projects/site/bin"]
        for alias in aliases:
            with self.subTest(alias=alias):
                self.assertEqual(resolve(disk, alias, cwd="C:\\Away", avoid=[RUN], home="C:\\Users\\dev"),
                                 (None, provider_binary.NOT_FOUND))
        # The same aliases of the current folder (never searched), and the folder as an avoid given by alias.
        for alias in ("C:\\Link\\bin", "X:\\bin", "D:\\Projects\\site.\\bin"):
            with self.subTest(cwd_alias=alias):
                self.assertEqual(resolve(disk, RUN + "\\bin", cwd=alias, home="C:\\Users\\dev"),
                                 (None, provider_binary.NOT_FOUND), "the entry is the current folder under another name")
                self.assertEqual(resolve(disk, alias, cwd=alias, home="C:\\Users\\dev"),
                                 (None, provider_binary.NOT_FOUND))
        self.assertEqual(resolve(disk, RUN + "\\bin", cwd="C:\\Away", avoid=["C:\\Link"], home="C:\\Users\\dev"),
                         ([target], None), "an unrelated avoid folder keeps the entry")

    def test_an_entry_that_cannot_be_resolved_is_skipped(self):
        class Broken(FakeDisk):
            def realpath(self, path):
                raise OSError("no access")
        disk = Broken({"C:\\Elsewhere\\tool.exe": ""})
        self.assertEqual(resolve(disk, "C:\\Elsewhere"), (None, provider_binary.NOT_FOUND))

    def test_an_avoid_folder_that_is_home_an_ancestor_or_a_drive_root_is_ignored(self):
        home = "C:\\Users\\dev"
        disk = FakeDisk({NPM + "\\tool.exe": ""})
        for folder in (home, "C:\\Users", "C:\\", home.upper()):
            with self.subTest(folder=folder):
                self.assertEqual(resolve(disk, NPM, cwd="C:\\Away", avoid=[folder], home=home), ([NPM + "\\tool.exe"], None))
        # A project deeper than home keeps the filter, and the current folder itself is still skipped.
        for folder in (home + "\\code\\site", "C:\\Users\\dev2"):
            disk2 = FakeDisk({folder + "\\bin\\tool.exe": ""})
            with self.subTest(deeper=folder):
                self.assertEqual(resolve(disk2, folder + "\\bin", cwd="C:\\Away", avoid=[folder], home=home),
                                 (None, provider_binary.NOT_FOUND))
        self.assertEqual(resolve(disk, NPM, cwd=NPM, avoid=[home], home=home), (None, provider_binary.NOT_FOUND))

    def test_a_root_that_does_not_hold_home_keeps_the_filter(self):
        home = "C:\\Users\\dev"
        for folder, entry in (("Z:\\", "Z:\\node_modules\\.bin"), ("\\\\srv\\site", "\\\\srv\\site\\bin"),
                              ("D:\\", "D:\\tools")):
            disk = FakeDisk({entry + "\\tool.exe": ""})
            with self.subTest(folder=folder):
                self.assertEqual(resolve(disk, entry, cwd="C:\\Away", avoid=[folder], home=home),
                                 (None, provider_binary.NOT_FOUND))

    def test_a_folder_with_the_identity_of_the_run_folder_is_skipped(self):
        disk = FakeDisk({"Z:\\Odd\\bin\\tool.exe": ""}, identities={RUN: (7, 1), "Z:\\Odd": (7, 1), "Z:\\Odd\\bin": (7, 2)})
        self.assertEqual(resolve(disk, "Z:\\Odd\\bin", cwd="C:\\Away", avoid=[RUN], home="C:\\Users\\dev"),
                         (None, provider_binary.NOT_FOUND))
        same = FakeDisk({"Z:\\Odd\\bin\\tool.exe": ""}, identities={"Z:\\Odd\\bin": (7, 2), "C:\\Away": (7, 2)})
        self.assertEqual(resolve(same, "Z:\\Odd\\bin", cwd="C:\\Away"), (None, provider_binary.NOT_FOUND),
                         "the current folder by identity")
        other = FakeDisk({"Z:\\Odd\\bin\\tool.exe": ""}, identities={"Z:\\Odd\\bin": (7, 3)})
        self.assertEqual(resolve(other, "Z:\\Odd\\bin", cwd="C:\\Away", avoid=[RUN]),
                         (["Z:\\Odd\\bin\\tool.exe"], None))

    def test_a_hit_whose_real_path_is_inside_the_run_folder_is_refused(self):
        home = "C:\\Users\\dev"
        planted = RUN + "\\node_modules\\x\\tool.exe"
        linked = FakeDisk({NPM + "\\tool.exe": "", planted: ""}, links={NPM + "\\tool.exe": planted})
        self.assertEqual(resolve(linked, NPM, avoid=[RUN], home=home), (None, provider_binary.NOT_FOUND))
        self.assertEqual(resolve(linked, NPM, home=home), ([NPM + "\\tool.exe"], None), "outside, without avoid")
        # node.exe found on PATH but really inside the run folder is not used to start the script.
        node = RUN + "\\n\\node.exe"
        files = {NPM + "\\tool.cmd": node_shim(JS_REL), NPM + "\\" + JS_REL: "", OTHER + "\\node.exe": "", node: ""}
        disk = FakeDisk(files, links={OTHER + "\\node.exe": node})
        self.assertEqual(resolve(disk, NPM + ";" + OTHER, avoid=[RUN], home=home), (None, provider_binary.UNSUPPORTED))
        self.assertEqual(resolve(disk, NPM + ";" + OTHER, home=home), ([OTHER + "\\node.exe", NPM + "\\" + JS_REL], None))

    def test_a_node_shim_may_start_an_extensionless_script_only_inside_its_folder(self):
        bare = "node_modules\\opencode-ai\\bin\\opencode"
        files = {NPM + "\\tool.cmd": node_shim(bare), NPM + "\\" + bare: "", NPM + "\\node.exe": ""}
        self.assertEqual(resolve(FakeDisk(files), NPM), ([NPM + "\\node.exe", NPM + "\\" + bare], None))
        outside = dict(files, **{NPM + "\\" + bare: ""})
        linked = FakeDisk(outside, links={NPM + "\\" + bare: "C:\\Elsewhere\\opencode"})
        self.assertEqual(resolve(linked, NPM), (None, provider_binary.UNSUPPORTED))
        # Not a node shim: a bare file is never taken; other extensions are not scripts either.
        exe_style = _crlf('"%dp0%\\{}"   %*\n'.format(bare))
        self.assertEqual(resolve(FakeDisk(dict(files, **{NPM + "\\tool.cmd": exe_style})), NPM),
                         (None, provider_binary.UNSUPPORTED))
        for odd in ("tool.ps1", "tool.", "tool.cmd"):
            disk = FakeDisk({NPM + "\\tool.cmd": node_shim("node_modules\\p\\" + odd), NPM + "\\node_modules\\p\\" + odd: "",
                             NPM + "\\node.exe": ""})
            with self.subTest(odd=odd):
                self.assertEqual(resolve(disk, NPM), (None, provider_binary.UNSUPPORTED))

    def test_the_child_path_has_one_key_whatever_its_case_on_windows(self):
        env = {"Path": NPM + ";" + RUN + "\\bin;bin;" + OTHER, "PATH": "C:\\Other", "SystemRoot": "C:\\Windows"}
        kept = provider_binary.with_filtered_path(env, [RUN], "win32", cwd="C:\\Away", fs=FakeDisk(), home="C:\\Users\\dev")
        self.assertEqual(kept, {"Path": NPM + ";" + OTHER, "SystemRoot": "C:\\Windows"})
        self.assertEqual(sum(1 for key in kept if key.upper() == "PATH"), 1)

    def test_nothing_found_is_not_found(self):
        self.assertEqual(resolve(FakeDisk(), NPM + ";" + OTHER), (None, provider_binary.NOT_FOUND))
        self.assertEqual(resolve(FakeDisk(), ""), (None, provider_binary.NOT_FOUND))

    def test_path_comes_from_the_environment_whatever_the_key_spelling(self):
        disk = FakeDisk({NPM + "\\tool.exe": ""})
        found = provider_binary.resolve("tool", platform="win32", environ={"Path": NPM}, cwd=RUN, fs=disk)
        self.assertEqual(found, ([NPM + "\\tool.exe"], None))

    def test_a_quoted_path_entry_is_unquoted(self):
        disk = FakeDisk({NODE + "\\tool.exe": ""})
        self.assertEqual(resolve(disk, '"{}"'.format(NODE)), ([NODE + "\\tool.exe"], None))


class PosixResolverTests(unittest.TestCase):
    def test_posix_still_uses_which(self):
        for platform in ("linux", "darwin"):
            with self.subTest(platform), mock.patch.object(provider_binary.shutil, "which", return_value="/x/tool") as which:
                self.assertEqual(provider_binary.resolve("tool", platform=platform, path="/x"), (["/x/tool"], None))
                which.assert_called_once_with("tool", path="/x")
        with mock.patch.object(provider_binary.shutil, "which", return_value=None):
            self.assertEqual(provider_binary.resolve("tool", platform="linux", environ={"PATH": "/x"}),
                             (None, provider_binary.NOT_FOUND))

    def test_posix_never_reads_a_cmd(self):
        with tempfile.TemporaryDirectory() as folder:
            with open(os.path.join(folder, "tool.cmd"), "w", encoding="utf-8") as handle:
                handle.write(exe_shim(EXE_REL))
            self.assertEqual(provider_binary.resolve("tool", platform="linux", path=folder),
                             (None, provider_binary.NOT_FOUND))

    def test_is_absolute_follows_the_platform_it_is_asked_about(self):
        self.assertTrue(provider_binary.is_absolute("C:\\npm\\claude.exe", "win32"))
        self.assertTrue(provider_binary.is_absolute("C:/npm/claude.exe", "win32"))
        self.assertFalse(provider_binary.is_absolute("npm\\claude.exe", "win32"))
        self.assertFalse(provider_binary.is_absolute("\\npm\\claude.exe", "win32"))
        self.assertFalse(provider_binary.is_absolute("npm/claude", "linux"))


def _executable(path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write("#!/bin/sh\nexit 0\n")
    os.chmod(path, 0o755)


@unittest.skipIf(os.name == "nt", "POSIX paths and symlinks")
class PosixFilterTests(unittest.TestCase):
    """The same PATH filter as on Windows, run for every provider on real folders."""

    def setUp(self):
        base = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, base, ignore_errors=True)
        self.base = os.path.realpath(base)
        self.home = os.path.join(self.base, "home")
        self.project = os.path.join(self.home, "code", "site")
        self.outside = os.path.join(self.base, "usr", "bin")
        os.makedirs(self.project)
        os.makedirs(self.outside)

    def _resolve(self, name, path, **kwargs):
        kwargs.setdefault("avoid", [self.project])
        kwargs.setdefault("home", self.home)
        kwargs.setdefault("cwd", self.base)
        return provider_binary.resolve(name, platform="linux", path=path, **kwargs)

    def test_a_planted_binary_in_the_project_is_never_used(self):
        for name in providers.ALL_PROVIDERS:
            planted = os.path.join(self.project, "node_modules", ".bin", name)
            _executable(planted)
            with self.subTest(name):
                entry = os.path.dirname(planted)
                self.assertEqual(self._resolve(name, entry), (None, provider_binary.NOT_FOUND))
                # An outside copy later on PATH still wins over the planted one.
                real = os.path.join(self.outside, name)
                _executable(real)
                self.assertEqual(self._resolve(name, entry + ":" + self.outside), ([real], None))

    def test_relative_and_empty_entries_and_the_current_folder_are_skipped(self):
        for name in providers.ALL_PROVIDERS:
            here = os.path.join(self.base, "here")
            _executable(os.path.join(here, name))
            _executable(os.path.join(here, "bin", name))
            with self.subTest(name):
                for entry in ("", ":", "bin", ".", ":bin:"):
                    self.assertEqual(self._resolve(name, entry, cwd=here), (None, provider_binary.NOT_FOUND), entry)
                self.assertEqual(self._resolve(name, here, cwd=here), (None, provider_binary.NOT_FOUND))
                found = self._resolve(name, "bin:" + os.path.join(here, "bin"), cwd=here)
                self.assertTrue(provider_binary.is_absolute(found[0][0], "linux"))

    def test_a_symlinked_project_path_is_still_the_project(self):
        planted = os.path.join(self.project, "node_modules", ".bin", "codex")
        _executable(planted)
        link = os.path.join(self.base, "shortcut")
        os.symlink(self.project, link)
        entry = os.path.join(link, "node_modules", ".bin")
        self.assertEqual(self._resolve("codex", entry), (None, provider_binary.NOT_FOUND))
        self.assertEqual(self._resolve("codex", os.path.dirname(planted), avoid=[link]), (None, provider_binary.NOT_FOUND))

    def test_an_outside_symlink_resolves_unless_it_points_into_the_project(self):
        real = os.path.join(self.base, "cellar", "codex")
        _executable(real)
        os.symlink(real, os.path.join(self.outside, "codex"))
        self.assertEqual(self._resolve("codex", self.outside), ([os.path.join(self.outside, "codex")], None))
        planted = os.path.join(self.project, "node_modules", ".bin", "claude")
        _executable(planted)
        os.symlink(planted, os.path.join(self.outside, "claude"))
        self.assertEqual(self._resolve("claude", self.outside), (None, provider_binary.NOT_FOUND))

    def test_a_project_that_is_home_an_ancestor_or_the_root_does_not_filter_by_it(self):
        real = os.path.join(self.home, ".local", "bin", "claude")
        _executable(real)
        for folder in (self.home, self.base, "/"):
            with self.subTest(folder=folder):
                self.assertEqual(self._resolve("claude", os.path.dirname(real), avoid=[folder]), ([real], None))
        # A project below home keeps the filter, and the current folder itself is still skipped.
        self.assertEqual(self._resolve("claude", os.path.dirname(real), avoid=[os.path.join(self.home, ".local")]),
                         (None, provider_binary.NOT_FOUND))
        self.assertEqual(self._resolve("claude", os.path.dirname(real), avoid=[self.home], cwd=os.path.dirname(real)),
                         (None, provider_binary.NOT_FOUND))

    def _planted_entry(self, project):
        planted = os.path.join(project, "node_modules", ".bin", "codex")
        _executable(planted)
        return os.path.dirname(planted)

    def test_aliases_the_file_system_knows_are_the_project_too(self):
        entry = self._planted_entry(self.project)
        aliases = {}
        swapped = self.project[:-4] + "SITE"
        if os.path.isdir(swapped) and os.path.samefile(swapped, self.project):
            aliases["letter case"] = os.path.join(swapped, "node_modules", ".bin")
        data = "/System/Volumes/Data" + self.project
        if sys.platform == "darwin" and os.path.isdir(data) and os.path.samefile(data, self.project):
            aliases["data volume"] = os.path.join(data, "node_modules", ".bin")
        composed = os.path.join(self.base, "caf\u00e9")
        os.makedirs(os.path.join(composed, "bin"))
        _executable(os.path.join(composed, "bin", "codex"))
        decomposed = os.path.join(self.base, "cafe\u0301")
        decomposed_ok = os.path.isdir(decomposed) and os.path.samefile(decomposed, composed)
        if not aliases and not decomposed_ok:
            self.skipTest("this file system is case-sensitive and has no other alias")
        for label, alias in aliases.items():
            with self.subTest(label):
                self.assertEqual(self._resolve("codex", alias), (None, provider_binary.NOT_FOUND))
                self.assertEqual(self._resolve("codex", entry), (None, provider_binary.NOT_FOUND))
        if decomposed_ok:
            with self.subTest("unicode form"):
                found = self._resolve("codex", os.path.join(decomposed, "bin"), avoid=[composed])
                self.assertEqual(found, (None, provider_binary.NOT_FOUND))
                found = self._resolve("codex", os.path.join(composed, "bin"), avoid=[decomposed])
                self.assertEqual(found, (None, provider_binary.NOT_FOUND))

    def test_a_deleted_current_folder_counts_as_no_current_folder(self):
        gone = os.path.join(self.base, "gone")
        os.makedirs(gone)
        previous = os.getcwd()
        self.addCleanup(os.chdir, previous)
        os.chdir(gone)
        shutil.rmtree(gone)
        real = os.path.join(self.outside, "claude")
        _executable(real)
        self.assertIsNone(provider_binary.current_folder())
        self.assertEqual(provider_binary.resolve("claude", platform="linux", path=self.outside), ([real], None))
        self.assertEqual(provider_binary.with_filtered_path({"PATH": self.outside}, [self.project]), {"PATH": self.outside})

    def test_the_child_path_keeps_only_the_entries_the_lookup_searches_in_order(self):
        outside2 = os.path.join(self.base, "opt", "bin")
        os.makedirs(outside2)
        planted = self._planted_entry(self.project)
        path = ":".join(["bin", "", planted, self.outside, ".", outside2, self.project])
        env = {"PATH": path, "HOME": "/h"}
        kept = provider_binary.with_filtered_path(env, [self.project], "linux", cwd=self.base, home=self.home)
        self.assertEqual(kept, {"PATH": self.outside + ":" + outside2, "HOME": "/h"})
        self.assertEqual(env["PATH"], path, "the input is not changed")

    def test_the_failure_message_says_a_copy_inside_the_project_is_not_used(self):
        self.assertIn("inside the project", headless._launcher_problem("codex", provider_binary.NOT_FOUND))


#: What an npm install leaves for each provider's binary: `exe` is a shim over a native executable,
#: `node` a shim over a node script. A provider added to `ALL_PROVIDERS` needs a row in each map.
NPM_LAUNCHER = {"claude": "exe", "codex": "node", "opencode": "exe"}

#: Whether the provider can run unattended workflows once it starts, per platform. Claude Code has
#: no sandbox on Windows; opencode has no bounded shell anywhere.
HEADLESS = {
    "claude": {"win32": (False, "sandbox-unavailable"), "darwin": (True, None), "linux": (True, None)},
    "codex": {"win32": (True, None), "darwin": (True, None), "linux": (True, None)},
    "opencode": {platform: (False, "no-bounded-shell") for platform in ("win32", "darwin", "linux")},
}


class ProviderParityTests(unittest.TestCase):
    def test_every_provider_has_a_launcher_and_a_headless_case(self):
        self.assertEqual(set(NPM_LAUNCHER), set(providers.ALL_PROVIDERS))
        self.assertEqual(set(HEADLESS), set(providers.ALL_PROVIDERS))
        for provider in providers.ALL_PROVIDERS:
            self.assertEqual(set(HEADLESS[provider]), {"win32", "darwin", "linux"})

    def test_each_providers_npm_install_resolves_to_a_program(self):
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider):
                if NPM_LAUNCHER[provider] == "exe":
                    files = {NPM + "\\%s.cmd" % provider: exe_shim(EXE_REL), NPM + "\\" + EXE_REL: ""}
                    expected = [NPM + "\\" + EXE_REL]
                else:
                    files = {NPM + "\\%s.cmd" % provider: node_shim(JS_REL), NPM + "\\" + JS_REL: "",
                             NPM + "\\node.exe": ""}
                    expected = [NPM + "\\node.exe", NPM + "\\" + JS_REL]
                files[NPM + "\\" + provider] = POSIX_SHIM
                self.assertEqual(resolve(FakeDisk(files), NPM, name=provider), (expected, None))

    def test_headless_status_per_platform(self):
        for provider in providers.ALL_PROVIDERS:
            for platform, expected in HEADLESS[provider].items():
                with self.subTest(provider=provider, platform=platform):
                    self.assertEqual(headless.headless_status(provider, None, platform=platform), expected)
                    # A tool that does not start is not headless on any platform, unless a static rule
                    # already names the reason.
                    broken = headless.headless_status(provider, "failed", platform=platform)
                    self.assertEqual(broken, expected if expected[1] else (False, "does-not-start"))


@unittest.skipUnless(os.name == "nt" and shutil.which("node"), "needs Windows and a node.exe on PATH")
class WindowsLaunchTests(unittest.TestCase):
    """Runs only on Windows CI: a real npm-style `.cmd` for a node script, launched through `resolve`."""

    def test_a_prompt_with_cmd_metacharacters_reaches_the_script_as_one_argument(self):
        with tempfile.TemporaryDirectory() as folder:
            bin_dir = os.path.join(folder, "bin")
            script_dir = os.path.join(bin_dir, "node_modules", "pkg", "bin")
            os.makedirs(script_dir)
            shutil.copy(shutil.which("node"), os.path.join(bin_dir, "node.exe"))
            with open(os.path.join(script_dir, "tool.js"), "w", encoding="utf-8") as handle:
                handle.write("process.stdout.write(JSON.stringify(process.argv.slice(2)));\n")
            with open(os.path.join(bin_dir, "tool.cmd"), "w", encoding="utf-8", newline="") as handle:
                handle.write(node_shim(JS_REL))
            with open(os.path.join(bin_dir, "tool"), "w", encoding="utf-8", newline="") as handle:
                handle.write(POSIX_SHIM)
            prefix, failure = provider_binary.resolve("tool", path=bin_dir, cwd=folder)
            self.assertIsNone(failure)
            self.assertTrue(prefix[0].lower().endswith("node.exe"))
            prompt = '/devteam:layout "docs/a b.md" 100% %PATH% & echo "x" | y ^ z\nsecond line'
            done = subprocess.run([*prefix, prompt, "--flag"], capture_output=True, check=False, timeout=60)
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertEqual(json.loads(done.stdout.decode("utf-8")), [prompt, "--flag"])


if __name__ == "__main__":
    unittest.main()
