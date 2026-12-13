"""The `bundle` tool kind: digest-checked, contained extraction, entry linked (ADR-0075)."""

import hashlib
import io
import json
import os
import sys
import tarfile
import unittest
from unittest import mock
import zipfile
from pathlib import Path

from devteam_support import StoreTestCase

from devteam import tools

PINS = json.loads((Path(__file__).resolve().parent.parent / "scripts" / "lib" / "devteam" / "tool-pins.json")
                  .read_text())


def _tar(members):
    """``members``: (name, kind, payload) with kind file|dir|symlink."""
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as archive:
        for name, kind, payload in members:
            info = tarfile.TarInfo(name)
            if kind == "dir":
                info.type = tarfile.DIRTYPE
                info.mode = 0o755
                archive.addfile(info)
            elif kind == "symlink":
                info.type = tarfile.SYMTYPE
                info.linkname = payload
                archive.addfile(info)
            else:
                data = payload.encode()
                info.size = len(data)
                info.mode = 0o755
                archive.addfile(info, io.BytesIO(data))
    return buffer.getvalue()


def _zip(members):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, payload in members:
            archive.writestr(name, payload)
    return buffer.getvalue()


GOOD = [
    ("tool-x/", "dir", None),
    ("tool-x/bin/sample", "file", "#!/bin/sh\necho hi\n"),
    ("tool-x/lib/runtime.js", "file", "//"),
    ("tool-x/bin/runtime", "symlink", "../lib/runtime.js"),
]


class BundleTest(StoreTestCase):
    def setUp(self):
        super().setUp()
        os.environ[tools.TOOLS_HOME_ENV] = str(self.tmp / "tools-home")
        os.environ[tools.BIN_DIR_ENV] = str(self.tmp / "bin")
        self.tool = {"name": "sample", "binary": "sample", "version": "1.0.0", "purpose": "p", "kind": "bundle"}
        self.real_download = tools._download
        self.addCleanup(setattr, tools, "_download", self.real_download)

    def install(self, data, fmt="tar.gz", entry="bin/sample", sha=None):
        tools._download = lambda url: data
        asset = {"url": "https://example.invalid/x", "sha256": sha or hashlib.sha256(data).hexdigest(),
                 "format": fmt, "entry": entry}
        return tools._install_bundle(self.tool, asset)

    @unittest.skipIf(sys.platform.startswith("win"), "POSIX symlink layout")
    def test_installs_under_tools_home_and_links_entry(self):
        result = self.install(_tar(GOOD))
        self.assertEqual(result["status"], tools.INSTALLED, result)
        final = self.tmp / "tools-home" / "sample" / "1.0.0"
        self.assertTrue((final / "bin" / "sample").is_file())
        self.assertEqual(os.readlink(str(final / "bin" / "runtime")), "../lib/runtime.js")
        link = self.tmp / "bin" / "sample"
        self.assertTrue(link.is_symlink())
        self.assertEqual(Path(os.readlink(str(link))), final / "bin" / "sample")

    def test_digest_mismatch_writes_nothing(self):
        result = self.install(_tar(GOOD), sha="0" * 64)
        self.assertEqual(result["status"], tools.FAILED)
        self.assertFalse((self.tmp / "tools-home").exists())
        self.assertFalse((self.tmp / "bin").exists())

    def test_escaping_members_are_refused(self):
        cases = [
            [("tool-x/../../evil", "file", "x")],
            [("/abs/evil", "file", "x")],
            [("tool-x/bin/link", "symlink", "../../../etc/passwd")],
            [("tool-x/bin/link", "symlink", "/etc/passwd")],
            # Two links that each pass the textual check, chained to climb out (security review).
            [("tool-x/x/l", "symlink", ".."), ("tool-x/x/l/l2", "symlink", ".."),
             ("tool-x/x/l/l2/evil", "file", "x")],
            [("tool-x/x/l", "symlink", ".."), ("tool-x/x/l/l2", "symlink", ".."),
             ("tool-x/x/l/l2/sub/evil", "file", "x")],
            [("tool-x/C:/evil", "file", "x")],
            [("tool-x/bin/sample:stream", "file", "x")],
            # Passes the textual check, but lands as dest/q -> ../x through the earlier link.
            [("tool-x/p", "symlink", "."), ("tool-x/p/q", "symlink", "../x")],
            # A file member written through a link an earlier member created.
            [("tool-x/bin/sample", "symlink", "../lib/real"), ("tool-x/bin/sample", "file", "x")],
        ]
        for members in cases:
            with self.subTest(members=members[0][0]):
                result = self.install(_tar(members + [("tool-x/bin/sample", "file", "x")]))
                self.assertEqual(result["status"], tools.FAILED, result)
                self.assertFalse((self.tmp / "bin" / "sample").exists())
                self.assertFalse((self.tmp / "evil").exists())
                self.assertFalse((self.tmp / "tools-home" / "evil").exists())
                self.assertFalse((self.tmp / "tools-home" / "sub").exists())
                self.assertFalse((self.tmp / "tools-home" / "sample" / "evil").exists())
                self.assertFalse((self.tmp / "tools-home" / "sample" / "sub").exists())

    def test_missing_entry_fails(self):
        result = self.install(_tar(GOOD), entry="bin/absent")
        self.assertEqual(result["status"], tools.FAILED)
        self.assertFalse((self.tmp / "bin" / "sample").exists())

    @unittest.skipIf(sys.platform.startswith("win"), "POSIX symlink layout")
    def test_zip_bundle(self):
        result = self.install(_zip([("tool-x/bin/sample", "x"), ("tool-x/node", "y")]), fmt="zip")
        self.assertEqual(result["status"], tools.INSTALLED, result)

    @unittest.skipIf(sys.platform.startswith("win"), "POSIX symlink layout")
    def test_reinstall_moves_the_old_copy_aside(self):
        self.install(_tar(GOOD))
        (self.tmp / "bin" / "sample").unlink()
        result = self.install(_tar(GOOD))
        self.assertEqual(result["status"], tools.INSTALLED, result)
        aside = [p.name for p in (self.tmp / "tools-home" / "sample").iterdir() if ".broken-" in p.name]
        self.assertEqual(len(aside), 1)


class CodegraphPinTest(unittest.TestCase):
    def test_codegraph_is_pinned_as_a_bundle_for_every_platform(self):
        tool = next(t for t in PINS["tools"] if t["name"] == "codegraph")
        self.assertEqual(tool["kind"], "bundle")
        self.assertEqual(
            set(tool["assets"]),
            {"darwin-arm64", "darwin-x64", "linux-arm64", "linux-x64", "windows-arm64", "windows-x64"})
        for platform, asset in tool["assets"].items():
            with self.subTest(platform=platform):
                self.assertTrue(asset["url"].startswith("https://github.com/colbymchenry/codegraph/releases/"))
                self.assertIn("v{}".format(tool["version"]), asset["url"])
                self.assertRegex(asset["sha256"], r"^[0-9a-f]{64}$")
                self.assertEqual(asset["entry"], "bin/codegraph.cmd" if platform.startswith("windows")
                                 else "bin/codegraph")

    def test_graphify_is_no_longer_pinned(self):
        self.assertNotIn("graphify", [t["name"] for t in PINS["tools"]])


class NodeBundleTest(StoreTestCase):
    def setUp(self):
        super().setUp()
        os.environ[tools.TOOLS_HOME_ENV] = str(self.tmp / "tools-home")
        os.environ[tools.BIN_DIR_ENV] = str(self.tmp / "bin")
        self.tool = {"name": "context-mode", "binary": "context-mode", "version": "2.2.17", "purpose": "p", "kind": "node-bundle"}
        self.real_download = tools._download
        self.addCleanup(setattr, tools, "_download", self.real_download)

    def archive(self, cli="cli", sums=None):
        files = {"package/package.json": '{"name":"context-mode","version":"2.2.17"}', "package/cli.mjs": cli, "package/server.mjs": "server"}
        if sums is None:
            sums = "\n".join("{}  {}".format(hashlib.sha256(body.encode()).hexdigest(), name[8:]) for name, body in files.items())
        files["package/SHA256SUMS"] = sums
        return _tar([(name, "file", body) for name, body in files.items()])

    def install(self, data):
        tools._download = lambda url: data
        asset = {"url": "https://example.invalid/context.tgz", "sha256": hashlib.sha256(data).hexdigest(), "format": "tar.gz", "entry": "cli.mjs", "launchers": {"context-mode-mcp": "server.mjs"}}
        return tools._install_node_bundle(self.tool, asset, "/absolute/node")

    def test_integrity_and_absolute_node_launchers(self):
        self.assertEqual(self.install(self.archive())["status"], tools.INSTALLED)
        self.assertIn("/absolute/node", (self.tmp / "bin" / "context-mode").read_text())
        self.assertTrue((self.tmp / "bin" / "context-mode-mcp").is_file())
        bad = self.install(self.archive(sums="0" * 64 + "  cli.mjs"))
        self.assertEqual(bad["status"], tools.FAILED)

    def test_failed_launcher_publish_restores_previous_payload(self):
        self.assertEqual(self.install(self.archive("old"))["status"], tools.INSTALLED)
        original = tools.os.replace
        def fail(source, target):
            if Path(source).name.startswith(".context-mode-mcp.new-") and Path(target).name == "context-mode-mcp":
                raise OSError("publish failed")
            return original(source, target)
        with mock.patch.object(tools.os, "replace", side_effect=fail):
            with self.assertRaises(OSError):
                self.install(self.archive("new"))
        self.assertEqual((self.tmp / "tools-home" / "context-mode" / "2.2.17" / "cli.mjs").read_text(), "old")
        self.assertTrue((self.tmp / "bin" / "context-mode").is_file())
        self.assertTrue((self.tmp / "bin" / "context-mode-mcp").is_file())


if __name__ == "__main__":
    unittest.main()
