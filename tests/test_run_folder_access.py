"""Run folders this user can read: the shared mkdir, its three callers and a denied artifact."""

from __future__ import annotations

import os
import re
import stat
import subprocess
import sys
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

from devteam_support import StoreTestCase, rmtree  # noqa: E402

from devteam import clarify, headless, jsonio, paths, workflow  # noqa: E402

WINDOWS = sys.platform == "win32"
#: Well-known SID of Everyone; SDDL writes it ``WD``.
EVERYONE = "*S-1-1-0"


def icacls(*args):
    subprocess.run(["icacls", *args], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)


def dacl(path):
    """The folder's access list as SDDL: ``D:``, its flags, then one ``(...)`` per entry."""
    import ctypes
    from ctypes import wintypes

    advapi = ctypes.WinDLL("advapi32", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.LocalFree.argtypes = [ctypes.c_void_p]
    advapi.GetNamedSecurityInfoW.argtypes = [wintypes.LPCWSTR, ctypes.c_int, wintypes.DWORD] + [ctypes.c_void_p] * 5
    advapi.ConvertSecurityDescriptorToStringSecurityDescriptorW.argtypes = [
        ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, ctypes.POINTER(wintypes.LPWSTR), ctypes.c_void_p]
    descriptor, text = ctypes.c_void_p(), wintypes.LPWSTR()
    error = advapi.GetNamedSecurityInfoW(str(path), 1, 4, None, None, None, None, ctypes.byref(descriptor))
    if error:
        raise ctypes.WinError(error)
    try:
        if not advapi.ConvertSecurityDescriptorToStringSecurityDescriptorW(
                descriptor, 1, 4, ctypes.byref(text), None):
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            return text.value
        finally:
            kernel.LocalFree(text)
    finally:
        kernel.LocalFree(descriptor)


class ScratchTest(unittest.TestCase):
    def setUp(self):
        # A plain mkdir, not mkdtemp: on a newer Python mkdtemp's folder is itself closed to inheritance.
        self.scratch = Path(tempfile.gettempdir()) / ("devteam-acl-" + uuid.uuid4().hex)
        os.mkdir(str(self.scratch))
        self.addCleanup(rmtree, str(self.scratch), True)


class MkdirRunFolderTest(ScratchTest):
    def test_a_second_mkdir_of_the_same_folder_fails(self):
        jsonio.mkdir_run_folder(self.scratch / "run")
        with self.assertRaises(FileExistsError):
            jsonio.mkdir_run_folder(self.scratch / "run")

    @unittest.skipIf(WINDOWS, "POSIX mode bits")
    def test_posix_makes_the_folder_for_its_owner_alone(self):
        jsonio.mkdir_run_folder(self.scratch / "run")
        self.assertEqual(stat.S_IMODE(os.stat(str(self.scratch / "run")).st_mode), 0o700)

    @unittest.skipUnless(WINDOWS, "Windows access lists")
    def test_windows_inherits_the_parents_access_list(self):
        icacls(str(self.scratch), "/grant", EVERYONE + ":(OI)(CI)(RX)")
        folder = self.scratch / "run"
        jsonio.mkdir_run_folder(folder)
        sddl = dacl(folder)
        self.assertNotIn("P", re.match(r"D:([A-Z]*)", sddl).group(1), "protected: " + sddl)
        entries = [entry.split(";") for entry in re.findall(r"\(([^)]*)\)", sddl)]
        self.assertTrue([e for e in entries if e[-1] == "WD" and "ID" in e[1]], "no inherited entry: " + sddl)


class CallSitesTest(StoreTestCase):
    """Every run folder is made by the helper, and on Windows with no mode, whatever Python runs the test."""

    def made(self, call):
        """Run ``call`` as on Windows; the folders the helper made and the modes ``os.mkdir`` got for each."""
        helper, modes = [], {}
        real_mkdir, real_helper = os.mkdir, jsonio.mkdir_run_folder

        def mkdir(path, *args, **kwargs):
            modes[Path(path).name] = args + tuple(kwargs.values())
            real_mkdir(path, *args, **kwargs)

        def owner_only(path):
            helper.append(Path(path).name)
            real_helper(path)

        with mock.patch.object(jsonio, "_is_windows", lambda: True), \
                mock.patch.object(jsonio, "mkdir_run_folder", owner_only), \
                mock.patch.object(os, "mkdir", mkdir):
            call()
        return helper, modes

    def assert_made_by_the_helper(self, helper, modes):
        self.assertEqual(len(helper), 1)
        self.assertIn(modes[helper[0]], ((), (0o777,)))

    def test_a_run_folder(self):
        self.assert_made_by_the_helper(*self.made(lambda: workflow.create_run_folder("static-site")))

    def test_a_check_folder(self):
        self.assert_made_by_the_helper(*self.made(lambda: clarify.create_folder("static-site")))

    def test_the_folder_probe(self):
        base = paths.tool_clarify_dir()
        jsonio.ensure_dir(base)
        table = {"codex": {"sandbox_check": {}}}
        with mock.patch.object(headless, "_probe_outside", return_value="readable"):
            helper, modes = self.made(
                lambda: self.assertEqual(headless.probe_folder_read("codex", base, "win32", table), "readable"))
        self.assert_made_by_the_helper(helper, modes)


STEP = {"id": "briefing", "artifacts": [{"doc": "client-briefing"}]}


class DeniedArtifactTest(ScratchTest):
    """An artifact this account may not read is not reported as never written."""

    def setUp(self):
        super().setUp()
        self.rel = workflow.doc_relative_path(self.scratch, "client-briefing")
        self.file = self.scratch / self.rel

    def write(self):
        self.file.parent.mkdir(parents=True, exist_ok=True)
        self.file.write_text("# brief\n", encoding="utf-8")

    def problems(self):
        return workflow._artifact_problems(self.scratch, STEP, 0)

    def assert_denied(self):
        message = self.problems()
        self.assertIn("Could not open {}: access is denied".format(self.rel), message)
        self.assertNotIn("without writing", message)

    def deny(self, path):
        """Take away reading ``path`` (a folder: listing it, and what it holds), and give it back afterwards."""
        if WINDOWS:
            icacls(str(path), "/deny", EVERYONE + (":(OI)(CI)(RD)" if path.is_dir() else ":(RD)"))
            self.addCleanup(icacls, str(path), "/remove:d", EVERYONE)
        else:
            if os.geteuid() == 0:
                self.skipTest("root reads everything")
            mode = stat.S_IMODE(os.stat(str(path)).st_mode)
            os.chmod(str(path), 0)
            self.addCleanup(os.chmod, str(path), mode)

    def test_an_absent_artifact_was_not_written(self):
        self.assertEqual(self.problems(), "The step finished without writing {}.".format(self.rel))
        self.file.parent.mkdir(parents=True)
        self.assertIn("without writing", self.problems())

    def test_a_readable_artifact_is_fine(self):
        self.write()
        self.assertIsNone(self.problems())

    def test_a_file_that_cannot_be_opened(self):
        self.write()
        self.deny(self.file)
        self.assert_denied()

    def test_a_folder_on_the_way_that_cannot_be_read(self):
        self.write()
        self.deny(self.file.parent)
        self.assert_denied()

    def test_a_stat_that_is_refused(self):
        self.write()
        real = os.stat

        def refused(path, *args, **kwargs):
            if str(path) == str(self.file):
                raise PermissionError(13, "Access is denied", str(path))
            return real(path, *args, **kwargs)

        with mock.patch.object(os, "stat", refused):
            self.assert_denied()

    def test_not_found_inside_a_folder_that_refuses_listing(self):
        self.file.parent.mkdir(parents=True)
        real = os.scandir

        def refused(path="."):
            if str(path) == str(self.file.parent):
                raise PermissionError(13, "Access is denied", str(path))
            return real(path)

        with mock.patch.object(os, "scandir", refused):
            self.assert_denied()

    def test_a_folder_artifact_with_an_unreadable_part(self):
        self.write()
        step = {"id": "s", "artifacts": [{"doc": "client-briefing"}]}
        with mock.patch.object(workflow, "_artifact_path", return_value=Path(self.rel).parts[0]):
            self.assertIsNone(workflow._artifact_problems(self.scratch, step, 0))
            self.deny(self.file)
            self.assertIn("access is denied", workflow._artifact_problems(self.scratch, step, 0))

    def test_a_subfolder_that_cannot_be_listed_inside_a_folder_artifact(self):
        folder = self.scratch / "out"
        (folder / "closed").mkdir(parents=True)
        (folder / "closed" / "a.txt").write_text("a", encoding="utf-8")
        with mock.patch.object(workflow, "_artifact_path", return_value="out"):
            self.assertIsNone(self.problems())
            self.deny(folder / "closed")
            self.assertIn("Could not open out:", self.problems())

    def test_the_missing_and_stale_are_named_beside_the_denied(self):
        for name in ("shut", "old"):
            (self.scratch / name).write_text(name, encoding="utf-8")
        os.utime(str(self.scratch / "old"), (1000, 1000))
        self.deny(self.scratch / "shut")
        step = {"id": "s", "artifacts": [{"doc": "shut"}, {"doc": "gone"}, {"doc": "old"}]}
        with mock.patch.object(workflow, "_artifact_path", lambda root, artifact: artifact["doc"]):
            message = workflow._artifact_problems(self.scratch, step, 2000)
        self.assertIn("Could not open shut:", message)
        self.assertIn("The step finished without writing gone.", message)
        self.assertIn("old was not written by this run.", message)


class EarlierRunFolderTest(StoreTestCase):
    """Only a no-project run folder on Windows may be one an earlier version closed for good."""

    ADVICE = "start a new run: resuming cannot repair its folder."

    def message(self, root, windows):
        def refused(path):
            raise PermissionError(13, "Access is denied", path)

        step = {"id": "s", "artifacts": [{"doc": "client-briefing"}]}
        with mock.patch.object(workflow, "_is_windows", lambda: windows), \
                mock.patch.object(workflow, "_check_readable", refused):
            message = workflow._artifact_problems(root, step, 0)
        self.assertIn("access is denied", message)
        return message

    def bound(self, root):
        """``root`` as a bind leaves it, as far as ``is_workspace`` asks."""
        (root / ".dev-team-agents").mkdir(parents=True)
        (root / ".dev-team-agents" / "project.json").write_text("{}", encoding="utf-8")
        return root

    def run_folder(self):
        jsonio.ensure_dir(paths.machine_dir())
        return self.bound(workflow.create_run_folder("static-site"))

    def test_a_run_folder_on_windows(self):
        self.assertTrue(self.message(self.run_folder(), True).endswith(self.ADVICE))

    def test_a_bound_project(self):
        self.assertNotIn(self.ADVICE, self.message(self.bound(self.tmp / "site"), True))

    def test_a_run_folder_on_posix(self):
        self.assertNotIn(self.ADVICE, self.message(self.run_folder(), False))


class HeldFileTest(ScratchTest):
    """A file another program holds is tried again, within one budget for the whole step."""

    NAMES = ("a", "b", "c")

    def setUp(self):
        super().setUp()
        for name in self.NAMES:
            (self.scratch / "out").mkdir(exist_ok=True)
            (self.scratch / "out" / name).write_text(name, encoding="utf-8")

    def check(self, failures, artifacts=("out",)):
        """The message and the waits when each file refuses its first ``failures`` opens."""
        opens, real = {}, open

        def held(path, *args, **kwargs):
            opens[path] = opens.get(path, 0) + 1
            if opens[path] <= failures:
                raise PermissionError(13, "Permission denied", path)
            return real(path, *args, **kwargs)

        step = {"id": "s", "artifacts": [{"doc": name} for name in artifacts]}
        with mock.patch.object(jsonio, "_is_windows", lambda: True), \
                mock.patch.object(jsonio.time, "sleep") as sleep, \
                mock.patch.object(workflow, "open", held, create=True), \
                mock.patch.object(workflow, "_artifact_path", lambda root, artifact: artifact["doc"]):
            message = workflow._artifact_problems(self.scratch, step, 0)
        return message, sum(call.args[0] for call in sleep.call_args_list)

    def test_a_first_open_that_fails_and_a_later_one_that_succeeds(self):
        message, waited = self.check(1)
        self.assertIsNone(message)
        self.assertGreater(waited, 0)

    def test_a_lock_that_persists_is_reported_after_one_bounded_wait(self):
        message, waited = self.check(10 ** 6, ["out/" + name for name in self.NAMES])
        self.assertIn("or another program is using it", message)
        for name in self.NAMES:
            self.assertIn("out/" + name, message)
        self.assertAlmostEqual(waited, 1.5)

    def test_many_slow_files_share_the_budget(self):
        for n in range(100):
            (self.scratch / "out" / "f{}".format(n)).write_text("x", encoding="utf-8")
        message, waited = self.check(1)
        self.assertIn("Could not open out:", message)
        self.assertAlmostEqual(waited, 1.5)


class RedirectTest(ScratchTest):
    def test_a_link_or_junction_inside_a_folder_artifact_is_not_followed(self):
        outside, folder = self.scratch / "outside", self.scratch / "out"
        outside.mkdir()
        folder.mkdir()
        (outside / "new.txt").write_text("new", encoding="utf-8")
        if WINDOWS:
            subprocess.run(["cmd", "/c", "mklink", "/J", str(folder / "way"), str(outside)], check=True,
                           stdout=subprocess.DEVNULL)
            self.addCleanup(os.rmdir, str(folder / "way"))
        else:
            os.symlink(str(outside), str(folder / "way"))
        os.utime(str(outside / "new.txt"), (4000000000, 4000000000))
        opened, real = [], workflow._check_readable

        def check(path):
            opened.append(path)
            real(path)

        with mock.patch.object(workflow, "_check_readable", check):
            self.assertLess(workflow._newest_mtime(str(folder), jsonio.SharingRetry()), 4000000000)
        self.assertEqual(opened, [])

    @unittest.skipUnless(WINDOWS, "NTFS junctions")
    def test_a_folder_artifact_that_is_itself_a_junction_is_walked(self):
        outside, folder = self.scratch / "outside", self.scratch / "out"
        outside.mkdir()
        (outside / "new.txt").write_text("new", encoding="utf-8")
        os.utime(str(outside / "new.txt"), (4000000000, 4000000000))
        subprocess.run(["cmd", "/c", "mklink", "/J", str(folder), str(outside)], check=True,
                       stdout=subprocess.DEVNULL)
        self.addCleanup(os.rmdir, str(folder))
        self.assertEqual(workflow._newest_mtime(str(folder), jsonio.SharingRetry()), 4000000000)


if __name__ == "__main__":
    unittest.main()
