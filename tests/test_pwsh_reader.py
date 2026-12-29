"""How ``devteam/pwsh.py`` finds the commands one shell hands to another. Runs on every OS."""

from __future__ import annotations

import base64
import unittest

import devteam_support  # noqa: F401 - puts scripts/lib on sys.path
from devteam import pwsh


def names(command):
    return [c.name for c in pwsh.commands(command)]


class ShellScriptTest(unittest.TestCase):
    def test_a_value_flag_does_not_become_the_script(self):
        for command in ('powershell -w hidden -c "Remove-Item x"', "powershell -w hidden Remove-Item x",
                        "pwsh -WindowStyle Hidden -NoProfile -Command Remove-Item x",
                        "powershell -ExecutionPolicy Bypass -c 'ri x'"):
            with self.subTest(command=command):
                self.assertEqual(names(command)[-1], "remove-item")

    def test_an_encoded_command_is_read_after_other_parameters(self):
        script = base64.b64encode("ri x".encode("utf-16-le")).decode("ascii")
        for flags in ("-e", "-enc", "-w hidden -ec"):
            with self.subTest(flags=flags):
                self.assertEqual(names("powershell {} {}".format(flags, script))[-1], "remove-item")

    def test_a_script_file_is_not_read_as_a_script(self):
        self.assertEqual(names("pwsh -File build.ps1"), ["pwsh"])


class StartProcessTest(unittest.TestCase):
    def test_a_listed_argument_is_split_whatever_it_starts_with(self):
        command = "Start-Process rm -ArgumentList '/devteam-data/x','-r','/srv/y'"
        nested = pwsh.commands(command)[-1]
        self.assertEqual((nested.name, nested.args), ("remove-item", ["/devteam-data/x", "-r", "/srv/y"]))
        self.assertTrue(nested.recursive())
        nested = pwsh.commands("Start-Process rm @('-r', '/srv/y')")[1]
        self.assertEqual(nested.args, ["-r", "/srv/y"])
        nested = pwsh.commands("Start-Process rm -ArgumentList '$devteam-x -r /srv/y'")[-1]
        self.assertEqual(nested.args, ["$devteam-x", "-r", "/srv/y"])

    def test_a_positional_argument_after_a_named_value_still_counts(self):
        for command in ("Start-Process -FilePath cmd '/c rd /s /q x'", "Start-Process -Verb RunAs cmd '/c rd /s /q x'",
                        "saps -WorkingDirectory C:\\tmp cmd '/c rd /s /q x'"):
            with self.subTest(command=command):
                self.assertEqual(names(command)[-1], "remove-item")

    def test_an_argument_list_goes_on_after_a_comma(self):
        for command in ("Start-Process pwsh -ArgumentList '-NoProfile', '-c', 'ri x'",
                        "Start-Process -ArgumentList '-c','ri x' -FilePath pwsh"):
            with self.subTest(command=command):
                self.assertEqual(names(command)[-1], "remove-item")

    def test_an_argument_list_ends_without_a_comma(self):
        found = pwsh.commands("Start-Process -ArgumentList status git")
        self.assertEqual((found[-1].name, found[-1].args), ("git", ["status"]))


if __name__ == "__main__":
    unittest.main()
