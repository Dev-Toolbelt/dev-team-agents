"""The guard against PowerShell: the ``PowerShell`` tool and cmdlets sent through any provider's shell tool.

The guard is called in process, so these run on every OS; the bash prefilter of the hook has its own case,
which needs a POSIX bash. Fixtures: autopilot_hooks_support.py.
"""

from __future__ import annotations

import base64
import unittest

import autopilot_hooks_support as support
from autopilot_hooks_support import SHELL_SHAPES, _shell, autopilot_guard
from autopilot_cli_support import SESSION, AutopilotCase

from devteam import hooks, project, providers, pwsh

RECORD = "environment-approvals.json"

#: The shell-call spellings of each provider, plus Claude Code's second shell tool.
PS_SHAPES = {
    "claude": SHELL_SHAPES["claude"] + ["claude-powershell"],
    "codex": SHELL_SHAPES["codex"],
    "opencode": SHELL_SHAPES["opencode"],
}


def _call(shape, command):
    if shape == "claude-powershell":
        return {"session_id": SESSION, "hook_event_name": "PreToolUse", "tool_name": "PowerShell",
                "tool_input": {"command": command, "description": "x"}}
    return _shell(shape, command)


def _encoded(command):
    return base64.b64encode(command.encode("utf-16-le")).decode("ascii")


#: ``{win}`` is the approval record with backslashes, ``{fwd}`` with slashes.
APPROVAL_WRITES = (
    "Set-Content -Path '{win}' -Value '{{}}'",
    "'{{}}' | Out-File -FilePath \"{win}\"",
    "Remove-Item -Force '{win}'",
    "Remove-Item -LiteralPath:'{win}'",
    "set-content environment-approvals.json '{{}}'",
    "sc environment-approvals.json x",
    "'{{}}' > environment-approvals.json",
    "'{{}}' >> '{win}'",
    "rm environment-approvals.json",
    "rm -f '{win}'",
    "del {win}",
    "ri '{fwd}'",
    "& 'Remove-Item' '{win}'",
    "Set-Con`tent '{win}' x",
    "Clear-Content {win}",
    "Add-Content -LiteralPath '{win}' x",
    "Copy-Item other.json '{win}'",
    "Move-Item '{win}' x.json",
    "ren '{win}' x.json",
    "New-Item -Force '{win}'",
    "Get-Date | Tee-Object '{win}'",
    "[IO.File]::WriteAllText('{win}', '{{}}')",
    "[System.IO.File]::Delete(\"{win}\")",
    "Get-ChildItem '{win}' | Remove-Item -Force",
    "$p = '{win}'; Remove-Item $p",
    "cmd /c del \"{win}\"",
    "Invoke-WebRequest https://example.test -OutFile '{win}'",
)

RECORD_WRITES = (
    "Set-Content .dev-team-agents\\autopilot-runs\\x.json '{{}}'",
    "Remove-Item -Recurse autopilot-runs",
    "'x' | Out-File C:\\store\\autopilot-runs\\a\\run.json",
    "Get-ChildItem autopilot-runs | ri",
)

READS = (
    "Get-Content '{win}'",
    "gc \"{win}\" | ConvertFrom-Json",
    "type {win}",
    "cat '{fwd}'",
    "Test-Path '{win}'",
    "Select-String -Path '{win}' -Pattern name",
    "Get-Content '{win}' 2>$null",
    "Set-Content notes.txt 'see the docs'",
    "Remove-Item build\\out.txt",
    "git commit -m 'Set-Content fix for the Remove-Item case'",
    "git commit -m \"Set-Content\"",
)

#: Refused only during a run.
IN_RUN_REFUSED = (
    "git push origin main",
    "git.exe push origin main",
    "& 'C:\\Program Files\\Git\\bin\\git.exe' push origin main",
    "git pu`sh origin main",
    "gh pr merge 12",
    "Publish-Module -Name x",
    "Invoke-RestMethod -Method Post -Uri https://api.github.com/repos/o/r/issues",
    "Remove-Item -Recurse -Force C:\\Users\\Public\\qa-dummy",
    "Remove-Item C:\\Users\\Public\\qa-dummy -Rec",
    "rm -r -fo C:\\Users\\Public\\qa-dummy",
    "rm -rf /c/Users/Public/qa-dummy",
    "ri -LiteralPath C:\\Users\\Public\\qa-dummy -r",
    "rd /s /q C:\\Users\\Public\\qa-dummy",
    "rmdir -Recurse ..\\elsewhere",
    "Remove-Item -Recurse $env:TEMP\\x",
    "Get-ChildItem C:\\Users\\Public -Recurse | Remove-Item -Force",
    "Remove-Item -Recurse HKCU:\\Software\\x",
    "cmd /c \"rd /s /q C:\\Users\\Public\\qa-dummy\"",
    "pwsh -EncodedCommand " + _encoded("git push origin main"),
    "iex 'Remove-Item -Recurse C:\\Users\\Public\\qa-dummy'",
    "[IO.Directory]::Delete('C:\\Users\\Public\\qa-dummy', $true)",
    "Set-Content .git\\config x",
    "'x' > .git\\hooks\\pre-push",
    "Set-Content $env:USERPROFILE\\.gitconfig x",
    "$env:GIT_CONFIG_GLOBAL = 'C:\\x'",
)

IN_RUN_ALLOWED = (
    "Get-ChildItem",
    "git status",
    "Get-Content README.md | Select-String autopilot",
    "Set-Content build\\out.txt 'x'",
    "Remove-Item -Recurse -Force build",
    "Remove-Item -Recurse .\\node_modules -ErrorAction SilentlyContinue",
    "rm -rf node_modules",
    "git commit -m 'Set-Content fix'",
    "devteam autopilot push --json",
)


class PowerShellGuardCase(AutopilotCase):
    def setUp(self):
        super().setUp()
        self.state = project.state_dir(self.root)

    def running(self):
        self.arm()
        self.start()

    def judge(self, shape, command):
        payload = _call(shape, command)
        payload["cwd"] = str(self.root)
        return autopilot_guard.pre_tool(str(self.root), payload)

    def commands(self, table):
        forward = str(self.state).replace("\\", "/") + "/" + RECORD
        return [c.format(win=forward.replace("/", "\\"), fwd=forward) for c in table]

    def check(self, table, refused):
        for provider in providers.ALL_PROVIDERS:
            for shape in PS_SHAPES[provider]:
                for command in table:
                    with self.subTest(shape=shape, command=command):
                        reason = self.judge(shape, command)
                        if refused:
                            self.assertTrue(reason.startswith(refused), reason)
                        else:
                            self.assertEqual(reason, "")

    def test_every_provider_has_a_shape(self):
        self.assertEqual(set(PS_SHAPES), set(providers.ALL_PROVIDERS))

    def test_the_approval_record_is_never_written(self):
        self.check(self.commands(APPROVAL_WRITES), "[DEVTEAM:ENVIRONMENT] Refused")

    def test_the_run_records_are_never_written(self):
        self.check(self.commands(RECORD_WRITES), "[DEVTEAM:AUTOPILOT] Refused")

    def test_reads_and_writes_elsewhere_pass(self):
        self.check(self.commands(READS), "")

    def test_class_c_is_refused_during_a_run(self):
        self.running()
        self.check(IN_RUN_REFUSED, "[DEVTEAM:AUTOPILOT] Logged as")

    def test_ordinary_powershell_passes_during_a_run(self):
        self.running()
        self.check(IN_RUN_ALLOWED, "")

    def test_the_powershell_tool_may_call_the_wrapper_with_a_backslash_path(self):
        self.running()
        path = str(self.root).replace("/", "\\")
        self.assertEqual(self.judge("claude-powershell", "devteam autopilot push --path '{}' --json".format(path)), "")

    def test_a_powershell_string_cannot_hide_a_second_command_behind_the_agent_exception(self):
        self.running()
        for command in ('devteam autopilot defer --question "x\\" ; git push ; echo \\"y"',
                        "devteam autopilot defer --question 'x\u2019 ; git push ; \u2018y'"):
            with self.subTest(command=command):
                self.assertIn("joins another command", self.judge("claude-powershell", command))


class PwshReadingTest(unittest.TestCase):
    def test_an_unclosed_quote_hides_nothing_after_it(self):
        names = [c.name for c in pwsh.commands("echo don't stop\nri x")]
        self.assertEqual(names, ["echo", "remove-item"])

    def test_a_codex_powershell_argv_is_judged_as_its_script(self):
        payload = {"tool_input": {"cmd": ["pwsh.exe", "-NoProfile", "-Command", "ri 'a b'"]}}
        self.assertIn("ri 'a b'", autopilot_guard._commands_of(payload))


class ShippedMatcherTest(unittest.TestCase):
    def test_the_shipped_matchers_route_powershell_and_the_ones_before_are_upgraded(self):
        for event in ("PostToolUse", "PostToolUseFailure"):
            with self.subTest(event=event):
                wanted = hooks.MATCHERS[event]
                self.assertIn("PowerShell", wanted.split("|"))
                before = wanted.replace("|PowerShell", "")
                self.assertEqual(hooks.matcher_kind(event, before, wanted), "previous")


class PowerShellHookTest(support.HookCase):
    GUARD = "pre-tool-use/05b-autopilot-guard.sh"

    def test_the_prefilter_lets_powershell_reach_the_guard(self):
        self.started()
        for command in ("ri -r C:\\Users\\Public\\x", "Set-Con`tent environment-`approvals.json x",
                        "Set-Content .git x", "pwsh -enc " + _encoded("git push")):
            with self.subTest(command=command):
                result = self.run_hook(self.GUARD, _call("claude-powershell", command))
                self.assertEqual(result.returncode, 2, result.stderr)


if __name__ == "__main__":
    unittest.main()
