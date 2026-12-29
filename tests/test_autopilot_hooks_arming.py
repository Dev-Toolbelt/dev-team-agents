"""An agent cannot arm a session by launching or messaging one (ADR-0089): the PreToolUse guard refuses a
session tool or a provider CLI launch whose prompt would arm, run or no run. Per provider over
`providers.ALL_PROVIDERS`; `SESSION_CALLS` and `LAUNCHES` fail the parity test without a case."""

from __future__ import annotations

import base64
import time
import unittest
from unittest import mock

import autopilot_hooks_support as support
from autopilot_hooks_support import CASES, SESSION, _bash, _shapes, _shell, autopilot_guard
from devteam_support import requires_bash

from devteam import autopilot, providers

GUARD = "pre-tool-use/05b-autopilot-guard.sh"

#: The session tools of each provider, as ``(tool name, prompt field)``. opencode has none: it is shell only.
SESSION_CALLS = {
    "claude": [("mcp__ccd_session__start_session", "prompt"), ("mcp__ccd_session__start_session", "background"),
               ("mcp__ccd_session__hand_off_to_session", "remaining_plan"), ("SendMessage", "message"),
               ("mcp__ccd_session_mgmt__send_message", "message"),
               ("mcp__scheduled-tasks__create_scheduled_task", "prompt"),
               ("mcp__scheduled-tasks__update_scheduled_task", "prompt"), ("CronCreate", "prompt"),
               ("ScheduleWakeup", "prompt")],
    "codex": [("create_thread", "prompt"), ("codex_app.fork_thread", "prompt"),
              ("send_message_to_thread", "prompt"), ("mcp__codex_app__send_message_to_thread", "message")],
    "opencode": [],
}

#: Launch shapes of each provider's CLI; ``{p}`` is the prompt, already free of quotes and spaces-safe.
LAUNCHES = {
    "claude": [
        "claude -p '{p}'", 'claude -p "{p}"', "claude '{p}'", "claude --bg '{p}'",
        "claude --resume abc --fork-session --bg --permission-mode manual -n title '{p}'",
        "FOO=1 env BAR=2 claude -p '{p}'", "rtk claude -p '{p}'", "rtk proxy claude -p '{p}'",
        "timeout 60 /usr/local/bin/claude -p '{p}'", "cd /tmp && claude -p '{p}'", "cd /tmp\nclaude -p '{p}'",
        "bash -lc \"claude -p '{p}'\"", "x=\"$(claude -p '{p}')\"", "npx @anthropic-ai/claude-code -p '{p}'",
        "echo '{p}' | claude -p", "claude -p <<'EOF'\n{p}\nEOF", "claude -p <<<'{p}'",
        "brief='{p}'; claude -p \"$brief\"", "cl\"\"aude -p '{p}'", "claude -p \\\n  '{p}'",
    ],
    "codex": [
        "codex '{p}'", "codex exec '{p}'", "codex exec --json resume abc '{p}'", "codex fork abc '{p}'",
        "FOO=1 rtk codex exec '{p}'", "printf '%s' '{p}' | codex exec -", "codex.exe exec '{p}'",
    ],
    "opencode": [
        "opencode run '{p}'", "opencode run --session s1 --fork --format json '{p}'", "rtk opencode run '{p}'",
        "opencode --prompt='{p}'", "echo '{p}' | opencode run",
        "opencode api session.prompt --param sessionID=s1 --data '{{\"parts\":[{{\"type\":\"text\",\"text\":\"{p}\"}}]}}'",
    ],
}

#: The activation each provider's user types, and forms of it that never arm.
ARMING = {p: [autopilot.TYPED_PREFIX[p] + tail for tail in ("sprint app 1", "architect", "fullstack x",
                                                              "autopilot docs/plan.md")]
          for p in providers.ALL_PROVIDERS}
HARMLESS = {p: [autopilot.TYPED_PREFIX[p] + tail for tail in ("sprint status", "sprint status app",
                                                                "sprint app --attended", "autopilot", "autopilot status",
                                                                "autopilot review", "plan")]
            + ["Explain " + autopilot.TYPED_PREFIX[p] + "sprint", "continue the sprint"]
            for p in providers.ALL_PROVIDERS}

#: The launches of skills/shared/sprint-orchestration/references/fork-providers.md (brief from a variable or file).
FORK_LAUNCHES = [
    'claude --resume "$CLAUDE_CODE_SESSION_ID" --fork-session --bg --permission-mode manual -n "$title" "$brief"',
    'claude --resume "$sessionId" --bg "$answer"',
    'brief="$(cat "$brief_file")"\nclaude --resume "$CLAUDE_CODE_SESSION_ID" --fork-session --bg -n "$title" "$brief"',
    'opencode run --session "$OPENCODE_SESSION_ID" --fork --format json "$brief"',
    'opencode api session.update --param sessionID=abc --data "$title_json"',
    'codex fork "$CODEX_THREAD_ID"',
    'devteam workflow run sprint --provider claude',
]

#: Commands that name an activation without launching anything.
NOT_LAUNCHES = [
    "grep -rn '/devteam:sprint' ~/.claude",
    "git commit -m 'docs: claude users type /devteam:sprint'",
    "echo '/devteam:sprint' >> notes.txt && claude --version",
    "claude --version  # never run /devteam:sprint from here",
]


P = "/devteam:sprint app 1"

#: Visible launches that must be refused.
VISIBLE = [
    "{{ claude -p '{p}'; }}", "</dev/null claude -p '{p}'", "claude -p \"$(echo '{p}')\"", "claude -n '#12' --bg '{p}'",
    "claude -p $'\\n{p}'", "bash <<'EOF'\nclaude -p '{p}'\nEOF", "f(){{ claude -p '{p}'; }}; f",
    "pnpm dlx @anthropic-ai/claude-code -p '{p}'", "opencode run /devteam:autopilot -m x docs/plan.md",
    "claude -p \"$(cat <<'EOF'\n{p}\nEOF\n)\"", "echo \"claude -p '{p}'\" | bash", "read b <<<'{p}'; claude -p \"$b\"",
    "echo '{p}' | xargs -I{{}} claude -p {{}}", "claude -p '{p}' # it's",
]

#: Ordinary work that names an activation and feeds it to no launcher.
ORDINARY = [
    "# what's here\nls .claude/commands; grep -n /devteam:sprint README.md",
    "claude --version | cat; grep -n '/devteam:sprint' README.md",
    "cat > n.md <<'EOF'\n/devteam:sprint app\nEOF\nclaude --version 2>&1 | head -1",
    "rg '/devteam:sprint' docs/ | claude -p 'explain these hits'",
    "git commit -m \"$(cat <<'EOF'\nfeat: don't let claude start runs\n\n/devteam:sprint app is refused\nEOF\n)\"",
    "git commit -m '/devteam:sprint app now forks' && claude --version",
]


#: Launches only the PowerShell reading sees (ADR-0132); ``{p}`` is the prompt.
POWERSHELL = [
    "Start-Process claude -ArgumentList '{p}'", "saps claude '{p}'", "start -FilePath claude -ArgumentList '-p','{p}'",
    "Start-Process -Fi claude.exe -Arg @('-p', '{p}') -NoNewWindow -Wait",
    "Start-Process -FilePath:claude -ArgumentList:'{p}'", "Start-Process -ArgumentList '-p \"{p}\"' -FilePath claude",
    "Start-Process claude -ArgumentList '-p {p}'", "Start-Process 'C:\\tools\\claude.cmd' -a '{p}'",
    "@'\n{p}\n'@ | claude -p", "@\"\r\n{p}\r\n\"@ | claude -p", "claude -p @'\n{p}\n'@",
    "$p = '{p}'; claude $p", "$p = @'\n{p}\n'@\n$p | claude -p",
    "$a = @('-p', '{p}'); Start-Process claude -ArgumentList $a", "$a = '-p','{p}'; & claude @a",
    "$c = 'claude'; & $c '{p}'", "cl`aude -p '{p}'", "claude `\n -p `\n '{p}'", "claude `\r\n '{p}'",
    "iex \"claude '{p}'\"", "Invoke-Expression -Command \"claude '{p}'\"", "\"claude '{p}'\" | iex",
    "claude -p ('{p}')", "Write-Output '{p}' |\n claude -p",
]

#: Text PowerShell reads that feeds no launcher.
POWERSHELL_ORDINARY = [
    "git commit -m 'docs: run claude /devteam:sprint'", "git commit -m @'\nclaude '/devteam:sprint'\n'@",
    "echo \"claude '/devteam:sprint'\" > n.md", "Select-String '/devteam:sprint' docs | claude -p 'explain'",
    "Get-Content '/devteam:sprint' | claude -p x", "cat > n.md <<'EOF'\nclaude '/devteam:sprint'\nEOF",
    "$p = '/devteam:sprint'; Write-Host $p; claude --version", "claude -p (Get-Content '/devteam:sprint')",
    "$a = @(\n  'see (claude) /devteam:sprint',\n  'x'\n)\ngit commit -m $a",
    "git commit -m \"$(cat <<'EOF'\nsay \"x\"; claude /devteam:sprint\nEOF\n)\"",
]


#: ``Start-Process`` adds no quotes to its list, so only a prompt that carries its own stays whole.
SPLIT = [
    "Start-Process claude -ArgumentList '{p}'", "saps claude '{p}'", "start -FilePath claude -ArgumentList '-p','{p}'",
    "Start-Process claude -ArgumentList '-p {p}'", "$a = '-p','{p}'; Start-Process claude -ArgumentList $a",
    "$p = '{p}'; saps claude $p",
]

#: The same launches with the prompt's own quotes, and other forms that keep it one argument.
WHOLE = [
    "Start-Process claude -ArgumentList '\"{p}\"'", "Start-Process claude -ArgumentList '-p','\"{p}\"'",
    "$a = '-p','\"{p}\"'; Start-Process claude -ArgumentList $a", "cmd /c claude \"{p}\"",
    "cmd.exe /c claude -p '{p}'", "$a = '-p','{p}'; & claude @a", "$q = '{p}'; claude \"${q}\"",
    "[string]$p = '{p}'; claude $p", "[string] $p = '{p}'; claude -p $p",
]

#: More launches that must be refused.
MORE = [
    "Start-Process claude -ArgumentList @(\n'-p',\n'{p}'\n)", "Start-Process claude -ArgumentList @(\n  '-p'\n  '{p}'\n)",
    "$a = @(\n  '-p',\n  '{p}'\n)\n& claude @a", "$a = @(\n  '-p'\n  '{p}'  # (the prompt)\n)\n& claude @a",
    "$a = @(\n  '-p'\n  '{p}'\n)\nStart-Process claude -ArgumentList $a",
    "Start-Process claude -ArgumentList '-p',\n '{p}'", "$a = '-p',\n'{p}'\n& claude @a",
    "Start-Process claude @('-p', '{p}')", "Start-Process -ErrorAction Stop claude '{p}'", "Start-Process -ea SilentlyContinue -FilePath claude '{p}'",
    "& (Get-Command claude).Source '{p}'", "& (gcm claude).Path -p '{p}'", "& (gcm claude) '{p}'",
    "$c = (Get-Command claude).Source; & $c '{p}'", "$c = Get-Command claude\n& $c.Source '{p}'",
    "wt claude '{p}'", "wt -d . nt claude '{p}'", "wsl -- claude '{p}'", "wsl -d Ubuntu bash -lc \"claude '{p}'\"",
]


#: A list or an expression after ``@(`` or ``(`` is read as a whole; ``{p}`` is the bare sprint command.
GROUPED = [
    "claude @('-p', '{p}')", "& claude @('-p', '{p}')", "& claude @(\n  '-p',\n  '{p}'\n)",
    "claude @('-p','{p}')", "claude -p (Write-Output '{p}')", "claude -p (echo '{p}')", "& (Get-Command claude).Source @('-p', '{p}')",
]


def _session_call(provider, tool, field, prompt):
    payload = {"session_id": SESSION, "hook_event_name": "PreToolUse", "tool_name": tool, "tool_input": {field: prompt}}
    if provider == "codex":
        payload["turn_id"] = "t1"
    return payload


class ParityTest(unittest.TestCase):
    def test_every_provider_has_a_case(self):
        self.assertEqual(set(SESSION_CALLS), set(providers.ALL_PROVIDERS))
        self.assertEqual(set(LAUNCHES), set(providers.ALL_PROVIDERS))
        self.assertTrue(all(LAUNCHES.values()))

    def test_the_bash_gate_names_every_session_tool(self):
        script = (support.HOOKS / GUARD).read_text(encoding="utf-8")
        line = next(ln for ln in script.splitlines() if ln.startswith("SESSION_RE="))
        for name in autopilot_guard.SESSION_TOOLS:
            self.assertRegex(line, r"[(|]{}[|)]".format(name))


@requires_bash()
class DecisionTest(support.HookCase):
    """The decision, called in process: every shape and prompt form."""

    def refusal(self, payload, root=None):
        return autopilot_guard.pre_tool(str(root if root is not None else self.root), payload)

    def test_every_launch_shape_with_an_activation_is_refused(self):
        for provider in providers.ALL_PROVIDERS:
            for caller, shape in _shapes():
                for launch in LAUNCHES[provider]:
                    prompt = autopilot.TYPED_PREFIX[provider] + "sprint app 1"
                    command = launch.format(p=prompt)
                    with self.subTest(provider=provider, caller=shape, command=command):
                        self.assertIn("would arm", self.refusal(_shell(shape, command)))

    def test_every_activation_is_refused_and_every_other_prompt_passes(self):
        for provider in providers.ALL_PROVIDERS:
            for launch in LAUNCHES[provider][:1]:
                for prompt in ARMING[provider]:
                    with self.subTest(provider=provider, prompt=prompt):
                        self.assertIn("--attended", self.refusal(_bash(provider, launch.format(p=prompt))))
                for prompt in HARMLESS[provider]:
                    with self.subTest(provider=provider, prompt=prompt):
                        self.assertEqual(self.refusal(_bash(provider, launch.format(p=prompt))), "")

    def test_an_unquoted_opencode_message_is_joined_and_a_command_flag_counts(self):
        for command, arms in (("opencode run /devteam:sprint status", False), ("opencode run /devteam:sprint app", True),
                              ("opencode run --command devteam:sprint app", True),
                              ("opencode run --command=devteam:sprint status", False),
                              ("claude -p /devteam:sprint", True)):
            with self.subTest(command=command):
                self.assertEqual(bool(self.refusal(_bash("opencode", command))), arms)

    def test_visible_launches_are_refused_and_ordinary_work_passes(self):
        for command in VISIBLE:
            with self.subTest(command=command):
                self.assertIn("would arm", self.refusal(_bash("claude", command.format(p=P))))
        for command in ORDINARY:
            with self.subTest(command=command):
                self.assertEqual(self.refusal(_bash("claude", command)), "")

    def test_powershell_launches_are_refused_and_other_prompts_pass_on_every_provider(self):
        for provider in providers.ALL_PROVIDERS:
            prefix = autopilot.TYPED_PREFIX[provider]
            for _caller, shape in _shapes():
                for launch in POWERSHELL:
                    command = launch.replace("{p}", prefix + "sprint app 1")
                    with self.subTest(provider=provider, shape=shape, command=command):
                        self.assertIn("would arm", self.refusal(_shell(shape, command)))
            for launch in POWERSHELL:
                if ("Start-Process" in launch or launch.startswith(("saps ", "start "))) and '"{p}"' not in launch:
                    continue  # its list is joined without quotes: see SPLIT
                for tail in ("sprint status", "sprint app --attended"):
                    command = launch.replace("{p}", prefix + tail)
                    with self.subTest(provider=provider, command=command):
                        self.assertEqual(self.refusal(_bash(provider, command)), "")
            for command in POWERSHELL_ORDINARY:
                with self.subTest(provider=provider, command=command):
                    self.assertEqual(self.refusal(_bash(provider, command)), "")

    def test_start_process_splits_an_unquoted_prompt_and_keeps_a_quoted_one(self):
        for provider in providers.ALL_PROVIDERS:
            prefix = autopilot.TYPED_PREFIX[provider]
            for tail, arms in (("sprint app 1", True), ("sprint status", False), ("sprint app --attended", False)):
                for launch in SPLIT:
                    command = launch.replace("{p}", prefix + tail)
                    with self.subTest(provider=provider, command=command):
                        self.assertIn("would arm", self.refusal(_bash(provider, command)))
                for launch in WHOLE:
                    command = launch.replace("{p}", prefix + tail)
                    with self.subTest(provider=provider, command=command):
                        self.assertEqual("would arm" in self.refusal(_bash(provider, command)), arms)
            for launch in MORE:
                command = launch.replace("{p}", prefix + "sprint app 1")
                with self.subTest(provider=provider, command=command):
                    self.assertIn("would arm", self.refusal(_bash(provider, command)))

    def test_a_grouped_argument_is_read_whole_unless_it_reads_a_file(self):
        for provider in providers.ALL_PROVIDERS:
            prompt = autopilot.TYPED_PREFIX[provider] + "sprint"
            for launch in GROUPED:
                command = launch.replace("{p}", prompt)
                with self.subTest(provider=provider, command=command):
                    self.assertIn("would arm", self.refusal(_bash(provider, command)))
            command = "claude -p (Get-Content '{}')".format(prompt)
            with self.subTest(provider=provider, command=command):
                self.assertEqual(self.refusal(_bash(provider, command)), "")

    def test_the_claude_powershell_tool_is_judged(self):
        call = _bash("claude", "Start-Process claude -ArgumentList '-p','/devteam:sprint app'")
        call["tool_name"] = "PowerShell"
        self.assertIn("would arm", self.refusal(call))
        call["tool_input"]["command"] = "& 'C:\\Tools\\claude.exe' '/devteam:sprint status'"
        self.assertEqual(self.refusal(call), "")

    def test_a_bash_quote_that_powershell_reads_as_a_launch_is_refused(self):
        command = 'git commit -m "the \\"guard (claude /devteam:sprint)\\" rule"'
        self.assertIn("would arm", self.refusal(_bash("claude", command)))

    def test_an_encoded_powershell_command_is_read(self):
        for tail, arms in (("sprint app", True), ("sprint status", False)):
            encoded = base64.b64encode("claude '/devteam:{}'".format(tail).encode("utf-16-le")).decode("ascii")
            with self.subTest(tail=tail):
                command = "powershell -NoProfile -enc " + encoded
                self.assertEqual(bool(self.refusal(_bash("opencode", command))), arms)

    def test_a_fault_of_the_powershell_reading_refuses(self):
        with mock.patch.object(autopilot_guard, "_ps_launch_arms", side_effect=RuntimeError):
            self.assertIn("could not be checked", self.refusal(_bash("claude", "ls")))

    def test_a_codex_skill_link_to_another_checkout_is_refused(self):
        link = "[$devteam-sprint](/elsewhere/.codex/skills/devteam-sprint/SKILL.md) app"
        self.assertTrue(self.refusal(_bash("codex", "codex exec '{}'".format(link))))

    def test_the_documented_fork_launches_and_non_launches_pass(self):
        for provider, shape in _shapes():
            for command in FORK_LAUNCHES + NOT_LAUNCHES:
                with self.subTest(provider=provider, shape=shape, command=command):
                    self.assertEqual(self.refusal(_shell(shape, command)), "")

    def test_every_session_tool_is_refused_only_for_an_arming_prompt(self):
        for provider in providers.ALL_PROVIDERS:
            for tool, field in SESSION_CALLS[provider]:
                for prompt in ARMING[provider]:
                    with self.subTest(provider=provider, tool=tool, prompt=prompt):
                        self.assertIn("would arm", self.refusal(_session_call(provider, tool, field, prompt)))
                for prompt in HARMLESS[provider] + [None, {"type": "shutdown_request"}]:
                    with self.subTest(provider=provider, tool=tool, prompt=prompt):
                        self.assertEqual(self.refusal(_session_call(provider, tool, field, prompt)), "")

    def test_a_chat_tool_with_the_same_name_is_not_judged(self):
        call = _session_call("claude", "mcp__slack__send_message", "message", "/devteam:sprint")
        self.assertEqual(self.refusal(call), "")

    def test_no_project_and_a_malformed_call(self):
        self.assertTrue(self.refusal(_bash("claude", "claude -p /devteam:sprint"), root=""))
        self.assertEqual(self.refusal({"tool_name": "SendMessage", "tool_input": "x"}), "")

    def test_a_refusal_is_logged_only_while_a_run_is_active(self):
        call = _session_call("claude", "SendMessage", "message", "/devteam:sprint")
        self.assertNotIn("Logged as", self.refusal(call))
        run = self.started()
        self.assertIn("Logged as D-", self.refusal(call))
        self.assertEqual(len(self.entries(run)), 1)


class ReaderTest(unittest.TestCase):
    """The arming reader on its own: cost, arithmetic, `coproc` and a broken later line."""

    def test_a_large_variable_reused_often_is_judged_once(self):
        value = "see /devteam:sprint " * 2600
        for use in ("$p | claude -p\n", "claude $p\n", "Start-Process claude $p\n", "$p | iex\n", "& $p x\n"):
            command = "$p = 'x {}'\n".format(value) + use * 3000
            with self.subTest(use=use):
                started = time.monotonic()
                autopilot_guard._ps_launch_arms(command)
                self.assertLess(time.monotonic() - started, 2.0)

    def test_many_assignments_from_substitutions_stay_linear(self):
        command = "A=$A$(echo x) " * 3000 + "claude -p 'devteam'"
        started = time.monotonic()
        self.assertFalse(autopilot_guard._launch_arms(command))
        self.assertLess(time.monotonic() - started, 2.0)
        armed = "A=1 " + "B=$(echo x) " * 60 + "C=$(echo '{}')\nclaude -p \"$C\"".format(P)
        self.assertTrue(autopilot_guard._launch_arms(armed))

    def test_a_shift_in_arithmetic_is_not_a_heredoc(self):
        for first in ("(( n = 1 << 4 ))", "echo $(( 1 << 4 ))", "for ((i = 0; i < 1 << 2; i++)); do :; done"):
            with self.subTest(first=first):
                self.assertTrue(autopilot_guard._launch_arms("{}\nclaude -p '{}'".format(first, P)))
                self.assertFalse(autopilot_guard._launch_arms("{}\ngrep -n '{}' README.md".format(first, P)))

    def test_coproc_is_a_launch(self):
        for command in ("coproc claude -p '{}'", "coproc C {{ claude -p '{}'; }}"):
            with self.subTest(command=command):
                self.assertTrue(autopilot_guard._launch_arms(command.format(P)))

    def test_an_unclosed_quote_on_a_later_line_does_not_hide_a_launch(self):
        for tail in ("echo 'x", 'echo "x', "echo `x", "echo $(x '"):
            with self.subTest(tail=tail):
                self.assertTrue(autopilot_guard._launch_arms("claude -p '{}'\n{}".format(P, tail)))
                self.assertFalse(autopilot_guard._launch_arms("grep '{}' x\n{}".format(P, tail)))


@requires_bash()
class HookGateTest(support.HookCase):
    """Through the real bash script: the prefilter routes these calls to the decision, with no run active."""

    def test_the_hook_passes_ordinary_work_and_refuses_visible_launches(self):
        for command, code in [(c, 0) for c in ORDINARY] + [(c.format(p=P), 2) for c in VISIBLE]:
            with self.subTest(command=command):
                done = self.run_hook(GUARD, _bash("claude", command))
                self.assertEqual(done.returncode, code, done.stderr)

    def test_the_hook_refuses_powershell_launches_and_passes_their_ordinary_work(self):
        cases = [(c, 0) for c in POWERSHELL_ORDINARY] + [(c.replace("{p}", P), 2) for c in POWERSHELL]
        for command, code in cases:
            with self.subTest(command=command):
                done = self.run_hook(GUARD, _bash("claude", command))
                self.assertEqual(done.returncode, code, done.stderr)

    def test_the_hook_routes_every_spelling_of_an_encoded_command(self):
        for tail, code in (("sprint app", 2), ("sprint status", 0)):
            encoded = base64.b64encode("claude '/devteam:{}'".format(tail).encode("utf-16-le")).decode("ascii")
            for command in ("Start-Process pwsh -ArgumentList '-enc','{}'", "pwsh -EncodedCommand:{}",
                            "saps powershell @('-NoProfile', '-e', '{}')", "pwsh -enc {}"):
                with self.subTest(tail=tail, command=command):
                    done = self.run_hook(GUARD, _bash("claude", command.format(encoded)))
                    self.assertEqual(done.returncode, code, done.stderr)

    def test_the_hook_refuses_per_provider_and_passes_the_attended_form(self):
        for provider in providers.ALL_PROVIDERS:
            prefix = autopilot.TYPED_PREFIX[provider]
            calls = [CASES[provider]["bash"](provider, LAUNCHES[provider][0].format(p=prefix + "sprint a"))]
            calls += [_session_call(provider, tool, field, prefix + "sprint a") for tool, field in SESSION_CALLS[provider]]
            for payload in calls:
                with self.subTest(provider=provider, payload=payload):
                    done = self.run_hook(GUARD, payload, provider=provider)
                    self.assertEqual(done.returncode, 2, done.stderr)
                    self.assertIn("would arm", done.stderr)
            with self.subTest(provider=provider, allowed=True):
                command = LAUNCHES[provider][0].format(p=prefix + "sprint a --attended")
                done = self.run_hook(GUARD, CASES[provider]["bash"](provider, command), provider=provider)
                self.assertEqual((done.returncode, done.stderr), (0, ""))


if __name__ == "__main__":
    unittest.main()
