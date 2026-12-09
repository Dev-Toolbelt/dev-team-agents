"""jsonio.read_json retries a sharing violation on Windows only; on POSIX a denial fails at once."""

from __future__ import annotations

import io
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts" / "lib"))

from devteam import jsonio  # noqa: E402


class ReadRetryTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "data.json"
        self.path.write_text("{}", encoding="utf-8")

    def flaky_open(self, failures):
        calls = []

        def fake(_self, *args, **kwargs):
            calls.append(1)
            if len(calls) <= failures:
                raise PermissionError("sharing violation")
            return io.StringIO('{"ok": 1}')

        return calls, fake

    def test_on_windows_a_permission_error_is_retried_then_succeeds(self):
        calls, fake = self.flaky_open(2)
        with mock.patch.object(jsonio, "_is_windows", lambda: True), mock.patch.object(jsonio.time, "sleep"), \
                mock.patch.object(Path, "open", fake):
            self.assertEqual(jsonio.read_json(self.path), {"ok": 1})
        self.assertEqual(len(calls), 3)

    def test_on_posix_a_permission_error_raises_at_once(self):
        calls, fake = self.flaky_open(5)
        with mock.patch.object(jsonio, "_is_windows", lambda: False), mock.patch.object(jsonio.time, "sleep") as sleep, \
                mock.patch.object(Path, "open", fake):
            with self.assertRaises(jsonio.EnvError):
                jsonio.read_json(self.path)
        self.assertEqual(len(calls), 1)
        sleep.assert_not_called()

    def test_on_windows_a_persistent_permission_error_exhausts_the_budget(self):
        calls, fake = self.flaky_open(10 ** 6)
        with mock.patch.object(jsonio, "_is_windows", lambda: True), \
                mock.patch.object(jsonio.time, "sleep") as sleep, mock.patch.object(Path, "open", fake):
            with self.assertRaises(jsonio.EnvError):
                jsonio.read_json(self.path)
        self.assertEqual(len(calls), jsonio._READ_ATTEMPTS)
        self.assertEqual(jsonio._READ_ATTEMPTS, 40)
        self.assertEqual(sleep.call_args_list, [mock.call(0.025)] * (jsonio._READ_ATTEMPTS - 1))


class ReplaceRetryTest(unittest.TestCase):
    def run_replace(self, windows):
        replace = mock.Mock(side_effect=PermissionError("in use"))
        with mock.patch.object(jsonio, "_is_windows", lambda: windows), \
                mock.patch.object(jsonio.os, "replace", replace), \
                mock.patch.object(jsonio.time, "sleep") as sleep:
            with self.assertRaises(PermissionError):
                jsonio._replace_with_retry("src", "dst")
        return replace, sleep

    def test_on_windows_it_tries_40_times_25ms_apart_then_raises(self):
        replace, sleep = self.run_replace(True)
        self.assertEqual(replace.call_count, 40)
        self.assertEqual(sleep.call_args_list, [mock.call(0.025)] * 39)

    def test_on_posix_it_tries_5_times_20ms_apart_then_raises(self):
        replace, sleep = self.run_replace(False)
        self.assertEqual(replace.call_count, 5)
        self.assertEqual(sleep.call_args_list, [mock.call(0.02)] * 4)


if __name__ == "__main__":
    unittest.main()
