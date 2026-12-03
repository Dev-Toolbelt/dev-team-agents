"""The update download extracts only what an installed version holds."""

import io
import tarfile
import unittest
from pathlib import Path
from unittest import mock

from devteam_support import StoreTestCase

from devteam import cli, update, versions
from devteam.errors import EnvError

TOP = "dev-team-agents-9.9.9"


def _add(tar, name, data=b"x"):
    info = tarfile.TarInfo(name)
    info.size = len(data)
    tar.addfile(info, io.BytesIO(data))


def _tarball(extra=()):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for tree in versions.CORE_TREES:
            _add(tar, "{}/{}/f.txt".format(TOP, tree))
        for name in versions.INSTALLED_ROOT_FILES:
            _add(tar, "{}/{}".format(TOP, name))
        _add(tar, "{}/docs/development/adrs/{}.md".format(TOP, "a" * 200))
        _add(tar, "{}/README.md".format(TOP))
        _add(tar, "{}/tests/x.py".format(TOP))
        for name in extra:
            _add(tar, name)
    return buf.getvalue()


class DownloadFilterTest(StoreTestCase):
    def _download(self, payload):
        work = self.tmp / "work"
        work.mkdir()
        with mock.patch.object(update, "_get", return_value=payload):
            root, _ = update._download_tree("v9.9.9", str(work))
        return root

    def test_only_installed_entries_are_extracted(self):
        # Arrange / Act
        root = self._download(_tarball())
        # Assert
        for name in versions.INSTALLED_ENTRIES:
            if name in versions.OPTIONAL_TREES:
                continue
            self.assertTrue((root / name).exists(), name)
        for name in ("docs", "README.md", "tests"):
            self.assertFalse((root / name).exists(), name)

    def test_the_filtered_tree_installs(self):
        # Arrange
        root = self._download(_tarball())
        # Act
        target = versions.install_from_tree(root, version="9.9.9", force=True, make_current=True)
        # Assert
        self.assertIsNotNone(target)
        self.assertTrue((versions.version_dir("9.9.9") / "skills" / "f.txt").is_file())

    def test_unsafe_member_is_still_refused_after_filtering(self):
        # Arrange
        payload = _tarball(extra=["{}/skills/../../evil".format(TOP)])
        # Act / Assert
        with self.assertRaises(EnvError):
            self._download(payload)

    def test_installed_members_keeps_top_dir_and_shipped_entries(self):
        # Arrange
        names = [TOP, TOP + "/skills/a", TOP + "/docs/b", TOP + "/CLAUDE.md", TOP + "/README.md"]
        members = [tarfile.TarInfo(n) for n in names]
        # Act
        kept = [m.name for m in update.installed_members(members)]
        # Assert
        self.assertEqual(kept, [TOP, TOP + "/skills/a", TOP + "/CLAUDE.md"])

    def test_installed_members_handles_dot_prefix_prefix_collision_and_backslashes(self):
        # Arrange
        names = [
            "./" + TOP + "/skills/a",
            "./" + TOP + "/docs/b",
            TOP + "/skills2/x",
            TOP + "\\docs\\x",
            TOP + "\\skills\\y",
        ]
        members = [tarfile.TarInfo(n) for n in names]
        # Act
        kept = [m.name for m in update.installed_members(members)]
        # Assert
        self.assertEqual(kept, ["./" + TOP + "/skills/a", TOP + "\\skills\\y"])

    def test_unsafe_member_in_a_dropped_tree_is_still_refused(self):
        # Arrange
        payload = _tarball(extra=["{}/docs/../../evil".format(TOP)])
        # Act / Assert
        with self.assertRaises(EnvError):
            self._download(payload)


class OsErrorHintTest(unittest.TestCase):
    def _exc(self, filename=None, filename2=None):
        return FileNotFoundError(2, "No such file", filename, None, filename2)

    def test_long_path_on_windows_explains_max_path(self):
        hint = cli._os_error_hint(self._exc("C:\\" + "a" * 263), platform="nt")
        for text in ("266", "260", "MAX_PATH", "LongPathsEnabled", "TEMP"):
            self.assertIn(text, hint)

    def test_long_second_path_on_windows_is_detected(self):
        hint = cli._os_error_hint(self._exc("C:\\short", "C:\\" + "b" * 263), platform="nt")
        self.assertIn("266", hint)

    def test_short_path_on_windows_gets_the_default(self):
        hint = cli._os_error_hint(self._exc("C:\\short"), platform="nt")
        self.assertEqual(hint, cli._OS_ERROR_DEFAULT_HINT)

    def test_long_path_on_posix_gets_the_default(self):
        hint = cli._os_error_hint(self._exc("/" + "a" * 300), platform="posix")
        self.assertEqual(hint, cli._OS_ERROR_DEFAULT_HINT)


if __name__ == "__main__":
    unittest.main()
