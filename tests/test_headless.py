"""Headless provider runs (ADR-0073 sections 6 and 7): the launch map, the prompt, the event
parsers, the outcome rules and the child-process handling."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import textwrap
import time
import unittest
from pathlib import Path
from unittest import mock

from devteam_support import REPO_ROOT  # noqa: F401  (puts scripts/lib on sys.path)

from devteam import headless, providers

SENTINEL = "SENTINEL-CLIENT-SECRET-4711"

#: What each entry must keep so the user's own configuration cannot loosen an unattended session:
#: allow rules that approve an unsandboxed command, sandbox exclusions, hooks. A provider that
#: cannot run a session at all lists nothing. A provider added to ALL_PROVIDERS needs a case.
REQUIRED_FLAGS = {
    "claude": [["--setting-sources", "project"]],
    "codex": [["--ignore-user-config"], ["--ignore-rules"]],
    "opencode": [],
}

#: One row per provider in `providers.ALL_PROVIDERS`. The guard below fails the moment a provider
#: is added without its own case.
FORBIDDEN_FLAGS = {
    "claude": ("--dangerously-skip-permissions", "--allow-dangerously-skip-permissions", "bypassPermissions"),
    "codex": (
        "--dangerously-bypass-approvals-and-sandbox", "--yolo", "--full-auto", "--approve-for-me",
        "danger-full-access",
    ),
    "opencode": ("--auto",),
}

#: Recorded-shape lines per provider: (line, expected activity messages).
SAMPLES = {
    "claude": [
        (json.dumps({"type": "system", "subtype": "init", "cwd": "/x"}), []),
        (json.dumps({"type": "assistant", "message": {"content": [
            {"type": "tool_use", "name": "Read", "input": {"file_path": "{cwd}/docs/briefing.md"}}]}}),
         ["Read docs/briefing.md"]),
        (json.dumps({"type": "assistant", "message": {"content": [
            {"type": "tool_use", "name": "Write", "input": {"file_path": "design/ds.md", "content": SENTINEL}}]}}),
         ["Wrote design/ds.md"]),
        (json.dumps({"type": "assistant", "message": {"content": [
            {"type": "tool_use", "name": "Bash", "input": {"command": "echo " + SENTINEL}}]}}),
         ["Ran a shell command"]),
        (json.dumps({"type": "assistant", "message": {"content": [
            {"type": "tool_use", "name": "Task", "input": {"subagent_type": "product-analyst",
                                                            "prompt": SENTINEL}}]}}),
         ["Started agent product-analyst"]),
        (json.dumps({"type": "assistant", "message": {"content": [
            {"type": "tool_use", "name": "Read", "input": {"file_path": "/etc/" + SENTINEL}}]}}),
         ["Read a file outside the project"]),
    ],
    "codex": [
        (json.dumps({"type": "thread.started", "thread_id": "t"}), []),
        (json.dumps({"type": "item.started", "item": {"type": "command_execution",
                                                      "command": "cat " + SENTINEL}}),
         ["Ran a shell command"]),
        (json.dumps({"type": "item.completed", "item": {"type": "command_execution",
                                                        "command": "cat " + SENTINEL}}), []),
        (json.dumps({"type": "item.completed", "item": {"type": "file_change", "changes": [
            {"path": "{cwd}/design/ds.md", "kind": "add"}, {"path": "a.md", "kind": "update"}]}}),
         ["Wrote design/ds.md", "Edited a.md"]),
    ],
    "opencode": [
        (json.dumps({"type": "step_start", "part": {"type": "step-start"}}), []),
        (json.dumps({"type": "tool_use", "part": {"type": "tool", "tool": "read", "state": {
            "status": "completed", "input": {"filePath": "{cwd}/docs/briefing.md"}, "output": SENTINEL}}}),
         ["Read docs/briefing.md"]),
        (json.dumps({"type": "tool_use", "part": {"type": "tool", "tool": "bash", "state": {
            "status": "completed", "input": {"command": SENTINEL}}}}),
         ["Ran a shell command"]),
        (json.dumps({"type": "tool_use", "part": {"type": "tool", "tool": "task", "state": {
            "status": "completed", "input": {"subagent_type": "qa-specialist", "prompt": SENTINEL}}}}),
         ["Started agent qa-specialist"]),
    ],
}

#: Final-message lines per provider, for the outcome tests: line -> the text it carries.
FINAL_LINES = {
    "claude": lambda text: json.dumps({"type": "result", "subtype": "success", "is_error": False, "result": text}),
    "codex": lambda text: json.dumps({"type": "item.completed", "item": {"type": "agent_message", "text": text}}),
    "opencode": lambda text: json.dumps({"type": "text", "part": {"type": "text", "text": text}}),
}


def _parse(provider, lines, cwd):
    events = []
    run = headless._Run(cwd, events.append)
    parser = headless.PARSERS[headless._entry(provider)["events"]]
    for line in lines:
        parser(line.replace("{cwd}", str(cwd)), run)
    return run, events


class LaunchMapTests(unittest.TestCase):
    def setUp(self):
        self.table = headless._load()

    def test_every_provider_has_a_case_and_an_entry(self):
        for fixtures in (FORBIDDEN_FLAGS, REQUIRED_FLAGS, SAMPLES, FINAL_LINES):
            self.assertEqual(set(fixtures), set(providers.ALL_PROVIDERS))
        named = {key for key in self.table["providers"] if not key.startswith("_")}
        self.assertEqual(named, set(providers.ALL_PROVIDERS))

    def test_null_entries_say_why_and_others_are_bounded(self):
        for name in providers.ALL_PROVIDERS:
            entry = self.table["providers"][name]
            with self.subTest(provider=name):
                if entry is None:
                    self.assertTrue(self.table["providers"].get("_why_" + name), "null entry needs a _why")
                    continue
                argv = entry["argv"]
                self.assertIsInstance(argv, list)
                self.assertTrue(all(isinstance(part, str) for part in argv))
                self.assertRegex(argv[0], r"^[A-Za-z0-9_-]+$", "argv starts with a plain binary name")
                self.assertTrue(any("{prompt}" in part for part in argv))
                self.assertIn("{profile}", argv)
                self.assertTrue(entry["bounded_via"].strip())
                self.assertIn(entry["events"], headless.PARSERS)
                self.assertIn("max", entry["profiles"])
                self.assertIn("{args}", entry["prompt"])
                for forbidden in FORBIDDEN_FLAGS[name]:
                    self.assertNotIn(forbidden, " ".join(argv))
                    self.assertNotIn(forbidden, json.dumps(entry.get("env") or {}))

    def test_user_level_configuration_is_left_out(self):
        for name in providers.ALL_PROVIDERS:
            entry = self.table["providers"][name]
            with self.subTest(provider=name):
                if entry is None or entry.get("shell") is False:
                    self.assertEqual(REQUIRED_FLAGS[name], [], "a provider that cannot run needs no flag")
                    continue
                argv = entry["argv"]
                self.assertTrue(REQUIRED_FLAGS[name], "a provider that runs sessions names what it leaves out")
                for required in REQUIRED_FLAGS[name]:
                    start = argv.index(required[0])
                    self.assertEqual(argv[start:start + len(required)], required)
                    self.assertIn(required[0], entry["bounded_via"])

    def test_claude_is_confined_by_its_own_sandbox(self):
        argv = self.table["providers"]["claude"]["argv"]
        settings = json.loads(argv[argv.index("--settings") + 1])["sandbox"]
        self.assertIs(settings["enabled"], True)
        self.assertIs(settings["allowUnsandboxedCommands"], False)
        self.assertIs(settings["failIfUnavailable"], True)
        self.assertEqual(settings["network"]["allowedDomains"], [])
        self.assertEqual(argv[argv.index("--permission-prompts") + 1], "none")
        self.assertIn("WebFetch", argv)
        self.assertIn("WebSearch", argv)

    def test_claude_settings_bound_reads_and_writes(self):
        argv, _ = headless.build_argv("claude", "layout", ["a.png"], cwd="/work/site")
        text = argv[argv.index("--settings") + 1]
        self.assertNotIn("{cwd}", text)
        self.assertNotIn("{store_secrets}", text)
        settings = json.loads(text)
        deny = settings["permissions"]["deny"]
        for rule in ("Read(~/.ssh/**)", "Read(~/.aws/**)", "Read(~/.config/gh/**)", "Read(~/.config/hub/**)",
                     "Read(~/.config/git/credentials)", "Read(~/.terraform.d/credentials.tfrc.json)",
                     "Read(~/.pypirc)", "Read(~/.cargo/credentials)", "Read(~/.cargo/credentials.toml)", "Edit(.git/**)", "Edit(.claude/**)", "Edit(.codex/**)",
                     "Edit(.opencode/**)", "Edit(.husky/**)", "Edit(.github/**)", "Edit(.dev-team-agents/**)"):
            self.assertIn(rule, deny)
        self.assertTrue(any(rule.startswith("Read(//") and rule.endswith("/secrets/**)") for rule in deny))
        filesystem = settings["sandbox"]["filesystem"]
        self.assertIn("~/.ssh", filesystem["denyRead"])
        for path in ("~/.config/gh", "~/.pypirc", "~/.cargo/credentials", "~/.config/hub"):
            self.assertIn(path, filesystem["denyRead"])
        self.assertNotIn("~/.gitconfig", filesystem["denyRead"])
        self.assertNotIn("Read(~/.gitconfig)", deny)
        self.assertIn("/work/site/.git", filesystem["denyWrite"])
        self.assertIn("/work/site/.dev-team-agents", filesystem["denyWrite"])
        self.assertTrue(any(path.endswith("/secrets") for path in filesystem["denyRead"]))

    def test_a_cwd_with_json_special_characters_still_yields_valid_settings(self):
        argv, _ = headless.build_argv("claude", "layout", ["a.png"], cwd='/work/"odd" site')
        settings = json.loads(argv[argv.index("--settings") + 1])
        self.assertIn('/work/"odd" site/.git', settings["sandbox"]["filesystem"]["denyWrite"])

    def test_unverified_bounds_are_recorded(self):
        for name in ("claude", "codex"):
            self.assertTrue(self.table["providers"][name].get("_unverified"), name)

    def test_profiles(self):
        argv, notes = headless.build_argv("claude", "layout", ["a.png"], "max")
        self.assertEqual(argv[argv.index("--model") + 1], "fable")
        self.assertEqual(argv[argv.index("--effort") + 1], "high")
        self.assertEqual(notes, [])
        plain, _ = headless.build_argv("claude", "layout", ["a.png"])
        self.assertNotIn("--model", plain)
        self.assertNotIn("{profile}", plain)
        table = json.loads(json.dumps(self.table))
        table["providers"]["codex"]["profiles"] = {}
        _, notes = headless.build_argv("codex", "layout", ["a.png"], "max", table)
        self.assertEqual(len(notes), 1)


class PromptTests(unittest.TestCase):
    def test_paths_with_spaces_are_quoted_and_marker_is_last(self):
        argv, _ = headless.build_argv("claude", "logo-kit", ["my dir/logo file.png", "--zip", "it's.png"])
        prompt = argv[argv.index("-p") + 1]
        self.assertTrue(prompt.startswith("/devteam:logo-kit 'my dir/logo file.png' --zip "))
        self.assertIn("'it'\"'\"'s.png'", prompt)
        self.assertTrue(prompt.endswith(" " + headless.UNATTENDED_MARKER))
        self.assertEqual(prompt.count(headless.UNATTENDED_MARKER), 1)

    def test_codex_and_opencode_forms(self):
        codex, _ = headless.build_argv("codex", "layout", ["a b.png"])
        self.assertEqual(codex[-1], "$devteam-layout 'a b.png' [DEVTEAM:UNATTENDED]")
        opencode, _ = headless.build_argv("opencode", "layout", ["a b.png"])
        self.assertEqual(opencode[opencode.index("--command") + 1], "devteam:layout")
        self.assertEqual(opencode[-1], "'a b.png' [DEVTEAM:UNATTENDED]")

    def test_line_breaks_and_empty_arguments_are_refused(self):
        for bad in ("a\nb", "", "x\r"):
            with self.assertRaises(ValueError):
                headless.build_argv("claude", "layout", [bad])

    def test_run_refuses_an_argument_with_a_line_break(self):
        result = headless.run_command("claude", "layout", ["a\nb"], tempfile.gettempdir(),
                                      lambda event: None, lambda: False, spawn=mock.Mock())
        self.assertEqual(result["status"], "failed")

    def test_child_env_is_minimal(self):
        with mock.patch.dict(os.environ, {"GITHUB_TOKEN": "x", "ANTHROPIC_API_KEY": "k", "PATH": "/bin",
                                          "CLAUDECODE": "1", "CLAUDE_CODE_SESSION_ID": "s"}, clear=True):
            env = headless.child_env({"env": {"OPENCODE_CONFIG_CONTENT": "{}"}})
        self.assertNotIn("GITHUB_TOKEN", env)
        self.assertNotIn("CLAUDECODE", env)
        self.assertNotIn("CLAUDE_CODE_SESSION_ID", env)
        self.assertEqual(env["ANTHROPIC_API_KEY"], "k")
        self.assertEqual(env["OPENCODE_CONFIG_CONTENT"], "{}")


class ChildEnvCloudTests(unittest.TestCase):
    BASE = {"PATH": "/bin", "AWS_SECRET_ACCESS_KEY": "a", "AWS_REGION": "r",
            "GOOGLE_APPLICATION_CREDENTIALS": "/g.json", "GOOGLE_CLOUD_PROJECT": "p"}

    def env(self, **extra):
        with mock.patch.dict(os.environ, dict(self.BASE, **extra), clear=True):
            return headless.child_env({})

    def test_cloud_variables_are_left_out_by_default(self):
        env = self.env()
        self.assertFalse([name for name in env if name.startswith(("AWS_", "GOOGLE_"))])

    def test_aws_only_with_bedrock(self):
        env = self.env(CLAUDE_CODE_USE_BEDROCK="1")
        self.assertIn("AWS_SECRET_ACCESS_KEY", env)
        self.assertNotIn("GOOGLE_APPLICATION_CREDENTIALS", env)

    def test_google_only_with_vertex(self):
        env = self.env(CLAUDE_CODE_USE_VERTEX="1")
        self.assertIn("GOOGLE_APPLICATION_CREDENTIALS", env)
        self.assertNotIn("AWS_REGION", env)

    def test_a_zero_flag_does_not_count(self):
        self.assertNotIn("AWS_REGION", self.env(CLAUDE_CODE_USE_BEDROCK="0"))

    def test_the_store_location_reaches_the_child_and_no_other_devteam_variable_does(self):
        overrides = {"DEVTEAM_HOME": "/stores/x", "DEVTEAM_MACHINE_ID": "m1", "DEVTEAM_PLATFORM": "linux",
                     "DEVTEAM_CRED_READ_CONFIRMED": "1", "DEVTEAM_SKIP_TOOLS": "1"}
        with mock.patch.dict(os.environ, overrides):
            env = headless.child_env()
        for name in ("DEVTEAM_HOME", "DEVTEAM_MACHINE_ID", "DEVTEAM_PLATFORM"):
            self.assertEqual(env[name], overrides[name])
        self.assertNotIn("DEVTEAM_CRED_READ_CONFIRMED", env)
        self.assertNotIn("DEVTEAM_SKIP_TOOLS", env)

    def test_every_provider_gets_the_unattended_variable(self):
        table = headless._load()
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                with mock.patch.dict(os.environ, {"PATH": "/bin"}, clear=True):
                    env = headless.child_env(table["providers"][provider])
                self.assertEqual(env["DEVTEAM_UNATTENDED_RUN"], "1")


class ParserTests(unittest.TestCase):
    def setUp(self):
        self.cwd = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.cwd, ignore_errors=True)

    def test_samples(self):
        for provider, rows in SAMPLES.items():
            with self.subTest(provider=provider):
                for line, expected in rows:
                    _, events = _parse(provider, [line], self.cwd)
                    self.assertEqual([event["message"] for event in events], expected, line)
                    for event in events:
                        self.assertEqual(event["event"], "activity")
                        self.assertEqual(event["level"], "info")

    def test_events_never_carry_planted_content(self):
        for provider, rows in SAMPLES.items():
            with self.subTest(provider=provider):
                lines = [row[0] for row in rows] + [FINAL_LINES[provider](SENTINEL + "\n<!-- unattended-result: done -->")]
                _, events = _parse(provider, lines, self.cwd)
                self.assertTrue(events)
                self.assertNotIn(SENTINEL, json.dumps(events))

    def test_unknown_shapes_and_garbage_are_ignored(self):
        junk = ["", "not json", "[1, 2]", "42", json.dumps({"type": "nothing-we-know"}),
                json.dumps({"type": "assistant", "message": "text"}),
                json.dumps({"type": "item.started", "item": None}),
                json.dumps({"type": "tool_use", "part": "x"})]
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                run, events = _parse(provider, junk, self.cwd)
                self.assertEqual(events, [])
                self.assertIsNone(run.final)

    def test_long_names_and_odd_agent_names_do_not_leak(self):
        line = json.dumps({"type": "assistant", "message": {"content": [
            {"type": "tool_use", "name": "Task", "input": {"subagent_type": "x y; rm -rf /"}}]}})
        _, events = _parse("claude", [line], self.cwd)
        self.assertEqual([event["message"] for event in events], ["Started an agent"])

    def test_claude_ignores_subagent_text_as_final(self):
        top = json.dumps({"type": "assistant", "message": {"content": [{"type": "text", "text": "top"}]}})
        sub = json.dumps({"type": "assistant", "parent_tool_use_id": "t1",
                          "message": {"content": [{"type": "text", "text": "sub"}]}})
        run, _ = _parse("claude", [top, sub], self.cwd)
        self.assertEqual(run.final, "top")

    def test_messages_are_capped(self):
        run = headless._Run(self.cwd, lambda event: events.append(event))
        events = []
        run.activity("x" * 1000)
        self.assertLessEqual(len(events[0]["message"]), headless.MESSAGE_MAX)


class OutcomeTests(unittest.TestCase):
    def test_done(self):
        result = headless.outcome("Plan.\nWrote it.\n<!-- unattended-result: done -->\n", None, 0)
        self.assertEqual(result["status"], "done")

    def test_needs_input_returns_decisions_but_not_in_the_message(self):
        final = ("Stopped.\n\n## Open Decisions\n1. Which palette? " + SENTINEL
                 + "\n\n<!-- unattended-result: needs-input -->")
        result = headless.outcome(final, None, 0)
        self.assertEqual(result["status"], "needs-input")
        self.assertIn("Which palette?", result["decisions"])
        self.assertNotIn("unattended-result", result["decisions"])
        self.assertNotIn(SENTINEL, result["message"])
        self.assertLessEqual(len(result["decisions"]), headless.DECISIONS_MAX)

    def test_decisions_are_capped(self):
        final = "## Open Decisions\n" + "x" * 20000 + "\n<!-- unattended-result: needs-input -->"
        self.assertEqual(len(headless.outcome(final, None, 0)["decisions"]), headless.DECISIONS_MAX)

    def test_missing_marker_is_failed(self):
        for final in ("done, honestly", "", None, "<!-- unattended-result: done -->\ntrailing words"):
            result = headless.outcome(final, None, 0)
            self.assertEqual(result["status"], "failed")
            self.assertIn("without a result marker", result["message"])

    def test_marker_counts_only_as_the_last_line(self):
        self.assertEqual(headless.outcome("<!-- unattended-result: done -->\nbut then", None, 0)["status"], "failed")

    def test_non_zero_exit_wins_over_a_marker(self):
        result = headless.outcome("<!-- unattended-result: done -->", None, 3)
        self.assertEqual(result["status"], "failed")
        self.assertIn("code 3", result["message"])

    def test_provider_error_is_classified_not_copied(self):
        result = headless.outcome(None, "Failed to authenticate: OAuth session expired " + SENTINEL, 1)
        self.assertEqual(result["status"], "failed")
        self.assertIn("not signed in", result["message"])
        self.assertIs(result.get("signin"), True)
        self.assertNotIn(SENTINEL, result["message"])
        self.assertNotIn("signin", headless.outcome(None, "rate limit reached", 1))
        # Words that only sound like a sign-in are not one: the person is not told to sign in.
        for unrelated in ("x509: certificate has expired", "git: could not read Username: credential helper failed"):
            with self.subTest(said=unrelated):
                other = headless.outcome(None, None, 1, unrelated)
                self.assertNotIn("signin", other)
                self.assertNotIn("not signed in", other["message"])
        for said in ("Not logged in · Please run /login", "Invalid API key", "401 Unauthorized", "OAuth token has expired",
                     "Please run `codex login`", "refresh token was already used; log out and sign in again"):
            with self.subTest(said=said):
                self.assertIs(headless.outcome(None, None, 1, said).get("signin"), True)
        reported = headless.outcome("x", "boom " + SENTINEL, 0)
        self.assertEqual(reported["status"], "failed")
        self.assertNotIn(SENTINEL, reported["message"])


class SignInTests(unittest.TestCase):
    """Asking each tool whether it is signed in, and what a person is told when it is not."""

    def setUp(self):
        self.table = headless._load()
        clean = {k: v for k, v in os.environ.items() if not k.startswith(("ANTHROPIC_", "OPENAI_", "CODEX_", "CLAUDE_"))}
        patcher = mock.patch.dict(os.environ, clean, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)

    def answer(self, returncode, output):
        return lambda argv, env: (returncode, output)

    def test_every_provider_that_runs_sessions_says_how_to_ask_and_how_to_sign_in(self):
        for name in providers.ALL_PROVIDERS:
            entry = self.table["providers"][name]
            with self.subTest(provider=name):
                if entry is None or entry.get("shell") is False:
                    continue
                rule = entry["signin"]
                self.assertEqual(rule["status"][0], entry["argv"][0], "the status command is the tool's own binary")
                self.assertTrue(all(isinstance(part, str) and part for part in rule["status"]))
                self.assertTrue(rule["label"] and rule["login"].startswith(entry["argv"][0] + " "))
                self.assertTrue(set(rule["signed_in"]) & {"json", "exit"})
                self.assertIsInstance(rule.get("env"), list)

    def test_claude_is_read_from_the_json_it_prints(self):
        yes = headless.signin("claude", ask=self.answer(0, '{"loggedIn": true, "authMethod": "claude.ai"}'))
        self.assertEqual((yes["ok"], yes["command"], yes["fix"]), (True, None, None))
        no = headless.signin("claude", ask=self.answer(0, '{"loggedIn": false, "authMethod": "none"}'))
        self.assertIs(no["ok"], False)
        self.assertEqual(no["command"], "claude auth login")
        self.assertIn("Claude Code is not signed in on this computer.", no["message"])
        self.assertIn("desktop app", no["message"])
        self.assertEqual(no["fix"].splitlines()[0], "1. Open a terminal.")
        self.assertIn("`claude auth login`", no["fix"])
        self.assertIn("Check again", no["fix"])
        self.assertNotIn("Come back here", no["fix"], "the steps are read in a terminal too")

    def test_codex_is_read_from_its_exit_code_and_its_words(self):
        self.assertIs(headless.signin("codex", ask=self.answer(0, "Logged in using ChatGPT"))["ok"], True)
        no = headless.signin("codex", ask=self.answer(1, "Not logged in"))
        # Its words win over its exit code: "not logged in" with a clean exit is still a no.
        self.assertIs(headless.signin("codex", ask=self.answer(0, "Not logged in"))["ok"], False)
        self.assertEqual((no["ok"], no["command"]), (False, "codex login"))
        self.assertIn("Codex is not signed in", no["message"])

    def test_an_answer_that_cannot_be_read_is_unknown_and_never_a_no(self):
        cases = {
            "claude": [self.answer(1, "error: unknown command 'status'"), self.answer(0, "not json"), lambda argv, env: None,
                       self.answer(0, '{"error": "x"}'), self.answer(0, "[]"), self.answer(0, '{"loggedIn": "no"}')],
            "codex": [self.answer(2, "error: unrecognized subcommand"), lambda argv, env: None],
        }
        for provider, asks in cases.items():
            for ask in asks:
                with self.subTest(provider=provider):
                    result = headless.signin(provider, ask=ask)
                    self.assertIsNone(result["ok"])
                    self.assertIn("Could not confirm", result["message"])
                    self.assertIsNone(result["command"])

    def test_a_key_in_the_environment_signs_in_without_asking_the_tool(self):
        asked = []
        for provider, variable in (("claude", "ANTHROPIC_API_KEY"), ("codex", "OPENAI_API_KEY")):
            with self.subTest(provider=provider), mock.patch.dict(os.environ, {variable: "x"}):
                result = headless.signin(provider, ask=lambda argv, env: asked.append(argv))
                self.assertIs(result["ok"], True)
        self.assertEqual(asked, [])

    def test_the_tool_is_asked_in_the_environment_a_run_would_get(self):
        seen = {}

        def ask(argv, env):
            seen.update(argv=argv, env=env)
            return 0, '{"loggedIn": true}'

        with mock.patch.dict(os.environ, {"DEVTEAM_CRED_READ_CONFIRMED": "1", "HOME": "/home/x"}):
            headless.signin("claude", ask=ask)
        self.assertEqual(seen["argv"], ["claude", "auth", "status"])
        self.assertEqual(seen["env"].get("HOME"), "/home/x")
        self.assertEqual(seen["env"].get(headless.UNATTENDED_ENV), "1")
        self.assertNotIn("DEVTEAM_CRED_READ_CONFIRMED", seen["env"])

    def test_nothing_the_tool_or_the_environment_said_reaches_the_answer(self):
        outputs = {"claude": '{"loggedIn": %s, "email": "' + SENTINEL + '"}', "codex": "%s " + SENTINEL}
        for name in providers.ALL_PROVIDERS:
            rule = (self.table["providers"][name] or {}).get("signin")
            if not rule:
                continue
            answers = [(0, outputs[name] % "true"), (0, outputs[name] % "false"), (1, "Not logged in " + SENTINEL), (3, SENTINEL)]
            for answer in answers:
                with self.subTest(provider=name, answer=answer):
                    self.assertNotIn(SENTINEL, json.dumps(headless.signin(name, ask=lambda argv, env, a=answer: a)))
            with self.subTest(provider=name, source="environment"), mock.patch.dict(os.environ, {rule["env"][0]: SENTINEL}):
                self.assertNotIn(SENTINEL, json.dumps(headless.signin(name, ask=self.answer(0, ""))))
            self.assertNotIn(SENTINEL, headless.signin_failure(name))

    def test_every_variable_that_signs_a_tool_in_reaches_the_session(self):
        for name in providers.ALL_PROVIDERS:
            entry = self.table["providers"][name]
            for variable in ((entry or {}).get("signin") or {}).get("env", []):
                with self.subTest(provider=name, variable=variable), mock.patch.dict(os.environ, {variable: "1"}):
                    self.assertIn(variable, headless.child_env(entry), "the check and the run must read the same environment")

    def test_the_status_command_runs_from_home_by_its_full_path_and_gives_up_quickly(self):
        self.assertLess(headless.SIGNIN_TIMEOUT_SECONDS, 10, "a read from the app is given 20 seconds for the whole preflight")
        seen = {}

        def run(argv, **kwargs):
            seen.update(kwargs, argv=argv)
            return subprocess.CompletedProcess(argv, 0, b"ok")

        with mock.patch.object(headless.shutil, "which", return_value=os.path.abspath(os.sep + "tools" + os.sep + "claude")), \
                mock.patch.object(headless.subprocess, "run", side_effect=run):
            self.assertEqual(headless._ask_status(["claude", "auth", "status"], {"PATH": "x"}), (0, "ok"))
        self.assertTrue(os.path.isabs(seen["argv"][0]))
        self.assertEqual(seen["argv"][1:], ["auth", "status"])
        self.assertEqual(seen["cwd"], str(Path.home()))
        self.assertEqual(seen["timeout"], headless.SIGNIN_TIMEOUT_SECONDS)
        self.assertIs(seen["shell"], False)
        # A tool found only through a relative PATH entry, or not at all, is not run.
        for found in ("bin" + os.sep + "claude", None):
            with self.subTest(found=found), mock.patch.object(headless.shutil, "which", return_value=found), \
                    mock.patch.object(headless.subprocess, "run", side_effect=AssertionError("must not run")):
                self.assertIsNone(headless._ask_status(["claude", "auth", "status"], {"PATH": "bin"}))

    def test_a_switched_off_flag_in_the_environment_is_not_a_sign_in(self):
        asked = []
        with mock.patch.dict(os.environ, {"CLAUDE_CODE_USE_BEDROCK": "0", "CLAUDE_CODE_USE_VERTEX": "false"}):
            headless.signin("claude", ask=lambda argv, env: asked.append(argv))
        self.assertEqual(len(asked), 1)

    def test_a_step_that_failed_on_sign_in_says_which_tool_and_how_to_get_back(self):
        for provider, label, login in (("claude", "Claude Code", "claude auth login"), ("codex", "Codex", "codex login")):
            with self.subTest(provider=provider):
                message = headless.signin_failure(provider)
                self.assertIn("The step failed: %s is not signed in, or its session expired." % label, message)
                self.assertIn("`%s`" % login, message)
                self.assertIn("in the app: Resume", message)
                self.assertIn("`--resume`", message)
                self.assertIn("not repeated", message)
                self.assertIn("1. Open a terminal.", message.splitlines())


def _child_script(directory, body):
    path = Path(directory) / "fake_provider.py"
    path.write_text(textwrap.dedent(body), encoding="utf-8")
    return str(path)


class RunCommandTests(unittest.TestCase):
    def setUp(self):
        self.cwd = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.cwd, ignore_errors=True)
        self.events = []

    def _spawn_for(self, script):
        def spawn(argv, cwd, env):
            return headless._spawn_process([sys.executable, script], cwd, env)
        return spawn

    def _run(self, script, should_stop=lambda: False, timeout=30, provider="claude"):
        return headless.run_command(
            provider, "layout", ["docs/a b.md"], self.cwd, self.events.append, should_stop,
            spawn=self._spawn_for(script), timeout=timeout,
        )

    def test_a_session_that_fails_on_sign_in_ends_with_the_steps_to_sign_in(self):
        script = _child_script(self.cwd, """
            import json, sys
            print(json.dumps({"type": "result", "is_error": True, "result": "Failed to authenticate: OAuth session expired"}), flush=True)
            sys.exit(1)
        """)
        result = self._run(script)
        self.assertEqual(result["status"], "failed")
        self.assertNotIn("signin", result)
        self.assertIn("Claude Code is not signed in, or its session expired.", result["message"])
        self.assertIn("`claude auth login`", result["message"])
        self.assertIn("in the app: Resume", result["message"])
        self.assertNotIn("OAuth", result["message"])

    def test_done_end_to_end(self):
        script = _child_script(self.cwd, """
            import json
            print(json.dumps({"type": "assistant", "message": {"content": [
                {"type": "tool_use", "name": "Read", "input": {"file_path": "docs/a b.md"}}]}}), flush=True)
            print(json.dumps({"type": "result", "is_error": False,
                              "result": "ok\\n<!-- unattended-result: done -->"}), flush=True)
        """)
        result = self._run(script)
        self.assertEqual(result["status"], "done")
        messages = [event["message"] for event in self.events]
        self.assertIn("Read docs/a b.md", messages)
        self.assertEqual(messages[0], "Running layout on claude")

    def test_needs_input_end_to_end(self):
        script = _child_script(self.cwd, """
            import json
            print(json.dumps({"type": "result", "is_error": False,
                              "result": "## Open Decisions\\n1. Pick one\\n<!-- unattended-result: needs-input -->"}))
        """)
        result = self._run(script)
        self.assertEqual(result["status"], "needs-input")
        self.assertIn("Pick one", result["decisions"])

    def test_non_zero_exit_is_failed(self):
        script = _child_script(self.cwd, """
            import sys
            print("not json")
            sys.exit(7)
        """)
        result = self._run(script)
        self.assertEqual(result["status"], "failed")
        self.assertIn("code 7", result["message"])

    def test_stdin_is_closed_and_cwd_is_the_project(self):
        script = _child_script(self.cwd, """
            import json, os, sys
            ok = sys.stdin.read() == "" and os.path.realpath(os.getcwd()) == os.path.realpath(%r)
            marker = "done" if ok else "needs-input"
            print(json.dumps({"type": "result", "is_error": False, "result": "<!-- unattended-result: %%s -->" %% marker}))
        """ % self.cwd)
        self.assertEqual(self._run(script)["status"], "done")

    def test_stop_terminates_the_child(self):
        script = _child_script(self.cwd, """
            import time
            time.sleep(60)
        """)
        began = time.monotonic()
        result = self._run(script, should_stop=lambda: time.monotonic() - began > 0.5)
        self.assertEqual(result, {"status": "failed", "message": "stopped"})
        self.assertLess(time.monotonic() - began, 20)

    def test_a_grandchild_holding_the_pipe_does_not_hold_the_run(self):
        script = _child_script(self.cwd, """
            import json, subprocess, sys
            subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
            print(json.dumps({"type": "result", "is_error": False,
                              "result": "ok\\n<!-- unattended-result: done -->"}), flush=True)
        """)
        began = time.monotonic()
        with mock.patch.object(headless, "EXIT_GRACE_SECONDS", 0.5):
            result = self._run(script, timeout=120)
        self.assertEqual(result["status"], "done")
        self.assertLess(time.monotonic() - began, 20)

    def test_timeout_terminates_the_child(self):
        script = _child_script(self.cwd, """
            import time
            time.sleep(60)
        """)
        began = time.monotonic()
        result = self._run(script, timeout=0.6)
        self.assertEqual(result["status"], "failed")
        self.assertIn("time limit", result["message"])
        self.assertLess(time.monotonic() - began, 20)

    def test_missing_binary_is_reported_as_capability(self):
        with mock.patch.object(headless.shutil, "which", return_value=None):
            capability = headless.capability("claude")
            result = headless.run_command("claude", "layout", [], self.cwd, self.events.append, lambda: False)
        self.assertFalse(capability["headless"])
        self.assertIn("not installed", capability["why"])
        self.assertEqual(result["status"], "failed")

    def test_null_entry_has_no_capability(self):
        table = {"providers": {"claude": None}}
        capability = headless.capability("claude", table)
        self.assertFalse(capability["headless"])
        self.assertIn("non-interactive and bounded", capability["why"])

    def test_entry_without_a_shell_has_no_capability(self):
        table = {"providers": {"opencode": {"argv": ["opencode", "{prompt}"], "shell": False, "_shell_note": "no shell"}}}
        capability = headless.capability("opencode", table)
        self.assertFalse(capability["headless"])
        self.assertEqual(capability["why"], "no shell")

    def test_shipped_map_refuses_a_provider_that_cannot_run_shell_commands(self):
        for name, entry in headless._load()["providers"].items():
            if isinstance(entry, dict) and entry.get("shell") is False:
                with self.subTest(provider=name):
                    self.assertTrue(entry.get("_shell_note"))
                    self.assertFalse(headless.capability(name)["headless"])

    def test_unknown_provider_has_no_capability(self):
        self.assertFalse(headless.capability("nope")["headless"])


if __name__ == "__main__":
    unittest.main()
