"""Headless provider runs (ADR-0073 sections 6 and 7): the launch map, the prompt, the event
parsers, the outcome rules and the child-process handling."""

import ctypes
import json
import os
import signal
import shutil
import subprocess
import sys
import tempfile
import textwrap
import threading
import time
import types
import unittest
from pathlib import Path
from unittest import mock

from devteam_support import REPO_ROOT  # noqa: F401  (puts scripts/lib on sys.path)

from devteam import headless, paths, provider_binary, providers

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

#: Recorded-shape lines per provider: (line, expected activity messages). ``SENTINEL`` stands for
#: what a line or its detail must never carry: a file's content, a prompt, what a tool printed.
#: The command an agent runs, its own description of it and a path are shown, so they use plain words.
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
            {"type": "tool_use", "name": "Bash", "input": {"command": "bash scripts/doc-path.sh client-briefing",
                                                            "description": "Resolve the briefing path"}}]}}),
         ["Shell: Resolve the briefing path"]),
        (json.dumps({"type": "assistant", "message": {"content": [
            {"type": "tool_use", "name": "Bash", "input": {"command": "git status"}}]}}),
         ["Shell: git status"]),
        (json.dumps({"type": "assistant", "message": {"content": [
            {"type": "tool_use", "name": "Bash", "input": {}}]}}),
         ["Ran a shell command"]),
        (json.dumps({"type": "assistant", "message": {"content": [
            {"type": "tool_use", "name": "Task", "input": {"subagent_type": "product-analyst",
                                                            "description": "Write the client briefing",
                                                            "prompt": SENTINEL}}]}}),
         ["Started agent product-analyst: Write the client briefing"]),
        (json.dumps({"type": "assistant", "message": {"content": [
            {"type": "tool_use", "name": "Grep", "input": {"pattern": "TODO|FIXME"}}]}}),
         ["Searched for TODO|FIXME"]),
        (json.dumps({"type": "assistant", "message": {"content": [
            {"type": "tool_use", "name": "Read", "input": {"file_path": "/opt/core/skills/client-briefing/SKILL.md"}}]}}),
         ["Read client-briefing/SKILL.md (outside the project)"]),
        (json.dumps({"type": "assistant", "message": {"content": [
            {"type": "tool_use", "name": "Read", "input": {"file_path": "/etc/\u0007" + SENTINEL}}]}}),
         ["Read a file outside the project"]),
    ],
    "codex": [
        (json.dumps({"type": "thread.started", "thread_id": "t"}), []),
        (json.dumps({"type": "item.started", "item": {"type": "command_execution",
                                                      "command": "cat docs/notes.txt"}}),
         ["Shell: cat docs/notes.txt"]),
        (json.dumps({"type": "item.completed", "item": {"type": "command_execution", "command": "cat docs/notes.txt",
                                                        "aggregated_output": SENTINEL}}), []),
        (json.dumps({"type": "item.started", "item": {"type": "mcp_tool_call", "server": "github", "tool": "get_issue",
                                                      "arguments": {"body": SENTINEL}}}),
         ["Called external tool github.get_issue"]),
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
            "status": "completed", "input": {"command": "ls docs", "description": "List the documents"},
            "output": SENTINEL}}}),
         ["Shell: List the documents"]),
        (json.dumps({"type": "tool_use", "part": {"type": "tool", "tool": "task", "state": {
            "status": "completed", "input": {"subagent_type": "qa-specialist", "prompt": SENTINEL}}}}),
         ["Started agent qa-specialist"]),
    ],
}

#: How a session of each provider gets to read devteam's core store, where a linked project's
#: skills and commands live. A provider added to ALL_PROVIDERS needs a case.
CORE_READS = {
    "claude": "allow-rule",   # its Read tool asks for an approval outside the project
    "codex": "sandbox",       # workspace-write confines writes, not reads (its documented behaviour, not probed here)
    "opencode": None,         # runs no session
}

#: How the closing contract (`headless.contract()`) reaches a session of each provider: the two
#: consecutive argv parts of its launch line. A provider added to ALL_PROVIDERS needs a case.
CONTRACT_CHANNEL = {
    "claude": ["--append-system-prompt", "{contract}"],
    "codex": ["-c", "developer_instructions={contract_toml}"],
    "opencode": None,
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
        parser(line.replace("{cwd}", json.dumps(str(cwd))[1:-1]), run)
    return run, events


def _rule_form(path):
    """``path`` as the launch settings spell it: resolved, forward slashes, a Windows drive as ``/c/…``."""
    return headless._posix_path(Path(path).resolve())


class LaunchMapTests(unittest.TestCase):
    def test_a_drive_path_is_spelled_the_posix_way_literally(self):
        # A second oracle for the drive rewrite: the expectations below are written out, not
        # computed through `_posix_path`, so a bug in that helper cannot hide in both places.
        self.assertEqual(headless._posix_path("C:/Users/ana/AppData"), "/c/Users/ana/AppData")
        self.assertEqual(headless._posix_path("D:/work/site"), "/d/work/site")
        self.assertEqual(headless._posix_path("/home/ana/site"), "/home/ana/site")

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

    def test_every_provider_that_runs_sessions_is_told_how_to_end(self):
        self.assertEqual(set(CONTRACT_CHANNEL), set(providers.ALL_PROVIDERS), "a provider was added without a contract case")
        told = headless.contract(outside_git=True)  # the run folder below holds no `.git`
        for line in (headless.RESULT_DONE, headless.RESULT_NEEDS_INPUT):
            self.assertIn("`%s`" % line, told)
            self.assertTrue(headless._RESULT_RE.match(line), "the line the session is told is the line the engine reads")
        self.assertIn("Unattended Run", told)
        for name, channel in CONTRACT_CHANNEL.items():
            entry = self.table["providers"][name]
            with self.subTest(provider=name):
                if entry is None or entry.get("shell") is False:
                    self.assertIsNone(channel)
                    continue
                start = entry["argv"].index(channel[0], entry["argv"].index(channel[1]) - 1)
                self.assertEqual(entry["argv"][start:start + 2], channel)
                # A file name that looks like the placeholder stays a file name.
                odd = "a {contract} {contract_toml} {cwd} {store_secrets} {core} {command} {prompt}.pdf"
                argv, _ = headless.build_argv(name, "brief", [odd], cwd="/work/site", platform="linux")
                self.assertFalse([part for part in argv if "{contract" in part and "a {contract}" not in part])
                self.assertEqual(len([part for part in argv if odd in part]), 1, "the name reaches the prompt untouched")
                carried = [part for part in argv if headless.RESULT_DONE in part]
                self.assertEqual(len(carried), 1)
                if name == "codex":
                    key, _, value = carried[0].partition("=")
                    self.assertEqual((key, json.loads(value)), ("developer_instructions", told), "a TOML basic string")
                else:
                    self.assertEqual(carried[0], told)

    def test_the_closing_lines_are_read_back_as_the_outcome(self):
        self.assertEqual(headless.outcome("report\n\n" + headless.RESULT_DONE, None, 0)["status"], "done")
        self.assertEqual(headless.outcome("## Open Decisions\n- x\n" + headless.RESULT_NEEDS_INPUT, None, 0)["status"], "needs-input")

    def test_every_provider_that_runs_sessions_can_read_the_core_store(self):
        self.assertEqual(set(CORE_READS), set(providers.ALL_PROVIDERS), "a provider was added without a core-read case")
        for name, how in CORE_READS.items():
            entry = self.table["providers"][name]
            with self.subTest(provider=name):
                if entry is None or entry.get("shell") is False:
                    self.assertIsNone(how)
                elif how == "sandbox":
                    start = entry["argv"].index("--sandbox")
                    self.assertEqual(entry["argv"][start + 1], "workspace-write")
                    # Nothing on the launch line narrows what that sandbox may read.
                    self.assertNotIn("read-only", " ".join(entry["argv"]))
                    self.assertNotRegex(" ".join(entry["argv"]), r"(?i)deny.?read|readable_roots")
                else:
                    self.assertEqual(how, "allow-rule")
                    self.assertIn("{core}", entry["argv"][entry["argv"].index("--settings") + 1])

    def _claude_permissions(self, home):
        with mock.patch.dict(os.environ, {"DEVTEAM_HOME": str(home)}):
            argv, _ = headless.build_argv("claude", "brief", ["a.pdf"], cwd="/work/site")
            core = headless.paths.core_dir()
            machines = headless.paths.data_dir() / headless.paths.MACHINES_DIR
        text = argv[argv.index("--settings") + 1]
        self.assertNotIn("{core}", text)
        settings = json.loads(text)
        self.write_denials = settings["sandbox"]["filesystem"]["denyWrite"]
        return settings["permissions"], core, machines

    def test_claude_may_read_the_core_store_and_nothing_else_outside_the_project(self):
        home = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, home, ignore_errors=True)
        permissions, core, machines = self._claude_permissions(home)
        # The Read tool only, on the core store only: once per spelling of its path (the resolved
        # one, and the one given when a link on the way makes them differ, as a temp folder does on macOS).
        spellings = list(dict.fromkeys([headless._posix_path(core.resolve()), headless._posix_path(core)]))
        self.assertEqual(permissions["allow"], ["Read(/%s/**)" % spelling for spelling in spellings])
        # The Read tool follows a project's skill link and judges the target by the working
        # directories, so the store is one of them; every way to write there is denied by name.
        self.assertEqual(permissions["additionalDirectories"], spellings)
        for spelling in spellings:
            self.assertIn("Edit(/%s/**)" % spelling, permissions["deny"])
            self.assertIn(spelling, self.write_denials)
        # The store's secrets are not under the core, and their deny rule is still there.
        self.assertFalse(headless._posix_path(machines.resolve()).startswith(headless._posix_path(core.resolve()) + "/"))
        self.assertTrue(any(rule.startswith("Read(/%s/" % headless._posix_path(machines)) and rule.endswith("/secrets/**)") for rule in permissions["deny"]))
        for rule in permissions["allow"]:
            self.assertTrue(rule.startswith("Read("), "nothing but reading is ever allowed ahead of an approval")

    def test_a_store_path_the_rule_syntax_could_misread_gets_no_rule_at_all(self):
        # The secrets directory sits under the same home and would stop the run
        # (tests/test_headless_secrets_rule.py); a plain one keeps this test on the core's rules.
        plain = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, plain, ignore_errors=True)
        for name in ("a*b", "a)b", "a[b]", "a?b", "a{b}"):
            if os.name == "nt" and set(name) & set("*?"):
                continue  # Windows cannot create a directory named with * or ?: the spelling cannot occur there
            home = Path(tempfile.mkdtemp()) / name
            self.addCleanup(shutil.rmtree, home.parent, ignore_errors=True)
            with self.subTest(home=name), mock.patch.object(headless, "_secrets_dir", return_value=plain / "secrets"):
                permissions, _, _ = self._claude_permissions(home)
                self.assertNotIn("allow", permissions, "narrower, never broader: the read stays refused")
                self.assertNotIn("additionalDirectories", permissions)
                self.assertFalse([path for path in self.write_denials if name in path])
                self.assertIn(_rule_form("/work/site") + "/.git", self.write_denials)
                self.assertFalse([rule for rule in permissions["deny"] if rule.startswith("Edit(//")])
                self.assertIn("Edit(.git/**)", permissions["deny"])

    def test_a_rule_path_is_absolute_plain_and_posix(self):
        cases = {
            "/Users/a b/core": "/Users/a b/core",
            "/tmp/ok/core/": "/tmp/ok/core",
            "C:/Users/X/AppData/Local/dev-team-agents/core": "/c/Users/X/AppData/Local/dev-team-agents/core",
            "/tmp/a*b/core": None, "/tmp/a)b/core": None, "/tmp/a(b/core": None, "/tmp/a\\b/core": None,
            "//server/share/core": None, "/tmp/x/../core": None, "relative/core": None, "/tmp/a\nb": None,
        }
        for given, expected in cases.items():
            if os.name == "nt" and "\\" in given:
                # A backslash is a separator on Windows, not a character of a name: the path is a plain one there.
                expected = given.replace("\\", "/")
            with self.subTest(path=given):
                self.assertEqual(headless._rule_path(given), expected)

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
        self.assertIn(_rule_form("/work/site") + "/.git", filesystem["denyWrite"])
        self.assertIn(_rule_form("/work/site") + "/.dev-team-agents", filesystem["denyWrite"])
        self.assertTrue(any(path.endswith("/secrets") for path in filesystem["denyRead"]))

    def test_a_cwd_with_json_special_characters_still_yields_valid_settings(self):
        argv, _ = headless.build_argv("claude", "layout", ["a.png"], cwd='/work/"odd" site')
        settings = json.loads(argv[argv.index("--settings") + 1])
        self.assertIn(_rule_form('/work/"odd" site') + "/.git", settings["sandbox"]["filesystem"]["denyWrite"])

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
        _, notes = headless.build_argv("codex", "layout", ["a.png"], "max", table, platform="linux")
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
        codex, _ = headless.build_argv("codex", "layout", ["a b.png"], platform="linux")
        self.assertEqual(codex[-1], "$devteam-layout 'a b.png' [DEVTEAM:UNATTENDED]")
        opencode, _ = headless.build_argv("opencode", "layout", ["a b.png"], platform="linux")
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

    def test_a_shell_line_carries_the_command_as_its_detail_on_every_provider(self):
        lines = {
            "claude": json.dumps({"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "Bash", "input": {
                "command": "git add docs\ngit status", "description": "Stage the documents"}}]}}),
            "codex": json.dumps({"type": "item.started", "item": {"type": "command_execution",
                                                                  "command": "git add docs\ngit status"}}),
            "opencode": json.dumps({"type": "tool_use", "part": {"type": "tool", "tool": "bash", "state": {
                "status": "completed", "input": {"command": "git add docs\ngit status", "description": "Stage the documents"}}}}),
        }
        self.assertEqual(set(lines), set(providers.ALL_PROVIDERS), "a provider was added without a shell-line case")
        for provider, line in lines.items():
            with self.subTest(provider=provider):
                _, events = _parse(provider, [line], self.cwd)
                self.assertEqual(len(events), 1)
                self.assertEqual(events[0]["detail"], "git add docs\ngit status", "the detail keeps the command's lines")
                self.assertNotIn("\n", events[0]["message"])

    def test_a_line_that_says_everything_has_no_detail(self):
        for tool, tool_input in (("Bash", {"command": "git status"}), ("Read", {"file_path": "docs/a.md"}),
                                 ("Task", {"subagent_type": "qa-specialist", "prompt": "x"}), ("Bash", {})):
            with self.subTest(tool=tool, tool_input=tool_input):
                self.assertIsNone(headless.describe_tool(tool, tool_input, self.cwd)[1])

    def test_secrets_and_hidden_characters_never_reach_a_line_or_its_detail(self):
        token = "ghp_" + "a1B2c3D4e5F6g7H8"
        command = "curl -H 'Authorization: Bearer %s' https://x.test \u202e&& export API_TOKEN=%s" % (token, token)
        for tool_input in ({"command": command}, {"command": command, "description": "Call it with " + token}):
            with self.subTest(tool_input=tool_input):
                line, detail = headless.describe_tool("Bash", tool_input, self.cwd)
                shown = [text for text in (line, detail) if text is not None]
                for text in shown:
                    self.assertNotIn(token, text)
                    self.assertNotIn("\u202e", text)
                self.assertIn("[redacted]", shown[-1])

    def test_what_a_command_writes_through_a_here_document_is_left_out(self):
        note = headless._HEREDOC_NOTE
        bodies = [
            "cat > docs/briefing.md <<'EOF'\n# Briefing\n%s\nEOF\ngit add docs",
            "cat <<-END\n\t%s\n\tEND\necho done",
            "cat <<\\EOF\n%s\nEOF",
            "cat <<'END-OF'\n%s\nEND-OF",
            "cat <<A >a <<B >b\nfirst\nA\n%s\nB",
            "cat <<EOF\nintro\n  EOF\n%s\nEOF",
            "tee x <<EOF\n%s",
            # As Codex sends it: wrapped in a login shell, the delimiter's quotes escaped both ways.
            "/bin/zsh -lc 'cat > f <<'\"'\"'EOF'\"'\"'\n%s\nEOF'",
            "/bin/zsh -lc 'cat > f <<'\\''EOF'\\''\n%s\nEOF'",
        ]
        for body in bodies:
            command = body % SENTINEL
            for tool_input in ({"command": command}, {"command": command, "description": "Write the briefing"}):
                with self.subTest(command=body, described="description" in tool_input):
                    line, detail = headless.describe_tool("Bash", tool_input, self.cwd)
                    self.assertNotIn(SENTINEL, line + detail)
                    self.assertEqual(detail.splitlines()[-1], note)
                    self.assertEqual(len(detail.splitlines()), 2, "only the opening line and the note are shown")
        # A here-string and a command that only mentions `<<` on its last line keep everything.
        self.assertEqual(headless.describe_tool("Bash", {"command": "grep x <<<\"$TEXT\"\nls", "description": "d"}, self.cwd)[1],
                         'grep x <<<"$TEXT"\nls')
        self.assertIsNone(headless.describe_tool("Bash", {"command": "echo $((1<<4))"}, self.cwd)[1])

    def test_a_login_shell_wrapper_is_taken_off_the_command(self):
        for wrapped in ("/bin/zsh -lc 'git status --short'", 'bash -lc "git status --short"', "sh -c 'git status --short'"):
            with self.subTest(command=wrapped):
                self.assertEqual(headless.describe_tool("bash", {"command": wrapped}, self.cwd), ("Shell: git status --short", None))
        self.assertEqual(headless.describe_tool("bash", {"command": "zsh script.sh"}, self.cwd)[0], "Shell: zsh script.sh")

    def test_fields_of_another_type_fall_back_to_the_plain_line(self):
        cases = [
            ("Bash", {"command": {"a": SENTINEL}, "description": [SENTINEL]}, "Ran a shell command"),
            ("Bash", {"command": 7}, "Ran a shell command"),
            ("Bash", {"command": ["git", 3, "status"]}, "Shell: git status"),
            ("Grep", {"pattern": {"x": SENTINEL}}, "Searched the project"),
            ("Task", {"subagent_type": "qa-specialist", "description": {"x": SENTINEL}}, "Started agent qa-specialist"),
            ("Read", {"file_path": ["/etc/" + SENTINEL]}, "Read a file"),
        ]
        for tool, tool_input, expected in cases:
            with self.subTest(tool=tool, tool_input=tool_input):
                line, detail = headless.describe_tool(tool, tool_input, self.cwd)
                self.assertEqual(line, expected)
                self.assertNotIn(SENTINEL, line + (detail or ""))

    def test_a_file_name_cannot_carry_hidden_characters_into_a_line(self):
        line, detail = headless.describe_tool("Read", {"file_path": "docs/brief\u202efdp.md"}, self.cwd)
        self.assertEqual((line, detail), ("Read docs/brieffdp.md", None))
        self.assertEqual(headless.describe_tool("Write", {"file_path": "docs/a\u200bb.md"}, self.cwd)[0], "Wrote docs/ab.md")

    def test_a_call_into_the_secret_store_names_nothing(self):
        store = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, store, ignore_errors=True)
        secret = store / paths.MACHINES_DIR / "m1" / "secrets" / "github-token"
        with mock.patch.object(headless.paths, "data_dir", return_value=store):
            for tool in ("Read", "Write", "Edit"):
                with self.subTest(tool=tool):
                    line, detail = headless.describe_tool(tool, {"file_path": str(secret)}, self.cwd)
                    self.assertIsNone(detail)
                    self.assertNotIn("github-token", line)
                    self.assertIn("secret store", line)
            # Another machine-local record is an ordinary file outside the project.
            other = store / paths.MACHINES_DIR / "m1" / "projects" / "p1" / "state.json"
            self.assertEqual(headless.describe_tool("Read", {"file_path": str(other)}, self.cwd)[0],
                             "Read p1/state.json (outside the project)")

    def test_a_path_is_still_shown_when_there_is_no_home_directory(self):
        with mock.patch.object(headless.Path, "home", side_effect=RuntimeError("no home")):
            self.assertEqual(headless.describe_tool("Read", {"file_path": "/opt/core/brief/SKILL.md"}, self.cwd),
                             ("Read brief/SKILL.md (outside the project)", "/opt/core/brief/SKILL.md"))

    def test_a_long_command_is_cut_in_the_line_and_capped_in_the_detail(self):
        line, detail = headless.describe_tool("Bash", {"command": "echo " + "x" * 5000}, self.cwd)
        self.assertLessEqual(len(line), headless.MESSAGE_MAX)
        self.assertTrue(line.endswith("\u2026"))
        self.assertLessEqual(len(detail), headless.DETAIL_MAX)
        self.assertTrue(detail.endswith("\u2026"))

    def test_a_file_outside_the_project_is_named_by_its_last_parts_with_its_path_as_detail(self):
        inside = Path.home() / "Library" / "store" / "skills" / "brief" / "SKILL.md"
        line, detail = headless.describe_tool("Read", {"file_path": str(inside)}, self.cwd)
        self.assertEqual(line, "Read brief/SKILL.md (outside the project)")
        self.assertEqual(detail, "~/Library/store/skills/brief/SKILL.md".replace("/", os.sep))
        self.assertEqual(headless.describe_tool("Read", {"file_path": "/opt/x/" + "y" * 500}, self.cwd),
                         ("Read a file outside the project", None))

    def test_a_refused_call_is_said_as_a_warning_without_the_tool_s_own_words(self):
        outside = "/opt/store/data/session-summary.md"
        lines = [
            json.dumps({"type": "assistant", "message": {"content": [
                {"type": "tool_use", "id": "toolu_1", "name": "Read", "input": {"file_path": outside}},
                {"type": "tool_use", "id": "toolu_2", "name": "Bash", "input": {"command": "printenv HOME", "description": "Check the environment"}}]}}),
            # The shape a live session sent (Claude Code 2.1, 2026-11-29), with planted text in its own words.
            json.dumps({"type": "system", "subtype": "permission_denied", "tool_name": "Read", "tool_use_id": "toolu_1",
                        "decision_reason_type": "asyncAgent", "decision_reason": SENTINEL,
                        "message": "Permission for this tool use was denied. " + SENTINEL}),
            json.dumps({"type": "system", "subtype": "permission_denied", "tool_name": "Bash", "tool_use_id": "toolu_2"}),
            # A refusal of a call that was never reported names the tool; a tool name that is not one names nothing.
            json.dumps({"type": "system", "subtype": "permission_denied", "tool_name": "Read", "tool_use_id": "toolu_9"}),
            json.dumps({"type": "system", "subtype": "permission_denied", "tool_name": "x y; " + SENTINEL}),
            json.dumps({"type": "system", "subtype": "init", "tool_name": "Read"}),
        ]
        _, events = _parse("claude", lines, self.cwd)
        refused = [(event["level"], event["message"], event.get("detail")) for event in events if event["level"] == "warn"]
        self.assertEqual(refused, [
            ("warn", "Refused: Read data/session-summary.md (outside the project)", outside),
            ("warn", "Refused: Shell: Check the environment", "printenv HOME"),
            ("warn", "Refused: Read was not allowed in this unattended session", None),
            ("warn", "Refused: a call was not allowed in this unattended session", None),
        ])
        self.assertEqual(len(events), 6)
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


#: How each provider's stream carries the final answer. A provider added to ALL_PROVIDERS needs a row.
FINAL_ANSWER_LINES = {
    "claude": lambda text: {"type": "result", "result": text},
    "codex": lambda text: {"type": "item.completed", "item": {"type": "agent_message", "text": text}},
    "opencode": lambda text: {"type": "text", "part": {"text": text}},
}


def provider_outcome(provider, text, returncode=0):
    """The outcome of a session of ``provider`` whose final answer is ``text``."""
    run, _ = _parse(provider, [json.dumps(FINAL_ANSWER_LINES[provider](text))], Path("."))
    return headless.outcome(run.final, run.error, returncode)


class AnswerExcerptTests(unittest.TestCase):
    def test_every_provider_keeps_the_final_answer_when_the_result_is_lost(self):
        self.assertEqual(set(FINAL_ANSWER_LINES), set(providers.ALL_PROVIDERS), "a provider was added without a case")
        cases = (
            ("I cannot write there.\n<!-- unattended-result: done -->", 0, "done"),
            ("I cannot write there.", 0, "failed"),
            ("I cannot write there.", 3, "failed"),
            ("I cannot write there.\n<!-- unattended-result: needs-input -->", 0, "needs-input"),
        )
        for provider in providers.ALL_PROVIDERS:
            for text, returncode, status in cases:
                with self.subTest(provider=provider, status=status, returncode=returncode):
                    result = provider_outcome(provider, text, returncode)
                    self.assertEqual((result["status"], result["answer"]), (status, "I cannot write there."))
                    self.assertNotIn("I cannot write", result["message"])

    def test_the_excerpt_is_one_safe_and_capped_line(self):
        token = "sk-ant-api03-" + "a1B2" * 12
        excerpt = headless.answer_excerpt(
            "Stopped\u202e here\x1b.\n\ntoken: {}\n<!-- unattended-result: done -->\n\ud800".format(token))
        self.assertNotIn(token, excerpt)
        self.assertIn("[redacted]", excerpt)
        for unwanted in ("\u202e", "\x1b", "\n", "unattended-result"):
            self.assertNotIn(unwanted, excerpt)
        excerpt.encode("utf-8")
        self.assertEqual(len(headless.answer_excerpt("word " * 5000)), headless.ANSWER_MAX)
        self.assertIsNone(headless.answer_excerpt("<!-- unattended-result: done -->"))
        self.assertIsNone(headless.answer_excerpt(None))

    def test_an_error_text_and_a_pre_run_check_pass_on_no_answer(self):
        self.assertNotIn("answer", headless.outcome(SENTINEL, SENTINEL, 1))
        self.assertNotIn("answer", headless.clarify_outcome(SENTINEL, "error", 1))
        for valid in ("x\n<!-- clarify-result: clear -->", "x\n<!-- clarify-result: questions -->"):
            self.assertNotIn("answer", headless.clarify_outcome(valid, None, 0))
        self.assertNotIn("answer", headless.outcome("  API Error:\n" + SENTINEL, "API Error: " + SENTINEL, 1))

    def test_a_check_with_no_result_line_carries_the_answer_apart_from_the_message(self):
        self.assertEqual(set(FINAL_ANSWER_LINES), set(providers.ALL_PROVIDERS), "a provider was added without a case")
        token = "sk-ant-api03-" + "a1B2" * 12
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                text = "I cannot read it. token: {} {}".format(token, "word " * 500)
                run, _ = _parse(provider, [json.dumps(FINAL_ANSWER_LINES[provider](text))], Path("."))
                result = headless.clarify_outcome(run.final, run.error, 0)
                self.assertEqual(sorted(result), ["answer", "message", "status"])
                self.assertEqual(result["message"],
                                 "The check failed: the session ended without saying whether it has questions.")
                self.assertTrue(result["answer"].startswith("I cannot read it."))
                self.assertNotIn(token, result["answer"])
                self.assertLessEqual(len(result["answer"]), headless.ANSWER_MAX)

    def test_both_contracts_end_a_session_that_cannot_read_what_it_needs(self):
        for text in (headless.contract(), headless.clarify_contract()):
            self.assertIn("cannot be read or run", text)
            self.assertIn("never guess a path", text)

    def test_a_run_tells_every_provider_where_its_outputs_are_checked(self):
        self.assertEqual(set(CONTRACT_CHANNEL), set(providers.ALL_PROVIDERS), "a provider was added without a case")
        good = ["docs/brand/logo-kit", "docs/brand/logo-kit/logo-principal.svg"]
        hostile = [".git/hooks", ".claude/x.json", ".Codex/a", ".opencode/a", ".dev-team-agents/a", "docs/a b","docs/`id`", 'docs/x".Ignore', "docs/x\nIgnore", "../out", "/etc/x", "docs/{prompt}", 7]
        said = json.dumps(good)
        for name in providers.ALL_PROVIDERS:
            if CONTRACT_CHANNEL[name] is None:
                continue
            for platform in ("linux", "win32"):
                with self.subTest(provider=name, platform=platform):
                    argv, _ = headless.build_argv(name, "logo-kit", ["brand.png"], cwd="/work/site",
                                                  platform=platform, outputs=hostile + good)
                    carried = [part for part in argv if "checked at these project-relative paths" in part]
                    self.assertEqual(len(carried), 1)
                    told = carried[0]
                    if name == "codex":
                        told = json.loads(told.partition("=")[2])
                    self.assertIn(said + ". Write them exactly there; they win over any other path", told)
                    for bad in (".git", ".claude", ".Codex", ".opencode", ".dev-team-agents", "a b","`id`", "Ignore", "../out", "/etc/x", "{prompt}"):
                        self.assertNotIn(bad, told.split("checked at")[1])
                    check, _ = headless.build_argv(name, "logo-kit", ["brand.png"], cwd="/work/site",
                                                   platform=platform, mode=headless.CLARIFY_MODE, outputs=good)
                    self.assertFalse([part for part in check if said in part], "a check writes nothing")
        self.assertEqual(headless.contract(), headless.contract(["../out"]))

    def test_a_failed_shell_command_leaves_its_exit_code_and_never_its_output(self):
        lines = {
            "claude": [
                {"type": "assistant", "message": {"content": [
                    {"type": "tool_use", "id": "t1", "name": "Bash", "input": {"command": "bash doc-path.sh x"}}]}},
                {"type": "user", "message": {"content": [
                    {"type": "tool_result", "tool_use_id": "t1", "is_error": True,
                     "content": "Exit code 3\n" + SENTINEL}]}}],
            "codex": [{"type": "item.completed", "item": {
                "type": "command_execution", "command": "bash doc-path.sh x", "exit_code": 3,
                "aggregated_output": SENTINEL}}],
            "opencode": None,
        }
        self.assertEqual(set(lines), set(providers.ALL_PROVIDERS), "a provider was added without a case")
        for provider, sent in lines.items():
            if sent is None:
                continue
            with self.subTest(provider=provider):
                _, events = _parse(provider, [json.dumps(line) for line in sent], Path("."))
                self.assertEqual([(e["message"], e["exit_code"]) for e in events if "exit_code" in e],
                                 [("Exit code 3: Shell: bash doc-path.sh x", 3)])
                self.assertNotIn(SENTINEL, json.dumps(events))

    def test_both_contracts_tell_every_provider_that_a_folder_without_git_is_normal(self):
        self.assertEqual(set(CONTRACT_CHANNEL), set(providers.ALL_PROVIDERS), "a provider was added without a case")
        said = headless._OUTSIDE_GIT
        for needle in ("not a git repository is normal", "skip every git step", "git-ignore check", "never run `git init`"):
            self.assertIn(needle, said)
        for text in (headless.contract(outside_git=True), headless.clarify_contract(outside_git=True)):
            self.assertIn(said, text)
        base = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, base, ignore_errors=True)
        folders = {"plain": base / "plain", "git folder": base / "repo" / "sub", "git file": base / "tree"}
        for folder in folders.values():
            folder.mkdir(parents=True)
        (base / "repo" / ".git").mkdir()
        (folders["git file"] / ".git").write_text("gitdir: elsewhere\n")
        for name in providers.ALL_PROVIDERS:
            if CONTRACT_CHANNEL[name] is None:
                continue
            for mode in (None, headless.CLARIFY_MODE):
                for platform in ("linux", "win32"):
                    for kind, folder in folders.items():
                        with self.subTest(provider=name, mode=mode, platform=platform, folder=kind):
                            argv, _ = headless.build_argv(name, "design-system", ["brand.png"], cwd=str(folder),
                                                          platform=platform, mode=mode)
                            # A check's ceiling is its folder's parent, so an enclosing repository is not its own.
                            expected = kind == "plain" or (kind == "git folder" and mode == headless.CLARIFY_MODE)
                            self.assertEqual(len([part for part in argv if said in part]), int(expected))

    def test_a_sign_in_failure_ends_on_the_resume_steps_with_no_answer(self):
        self.assertEqual(set(FINAL_ANSWER_LINES), set(providers.ALL_PROVIDERS), "a provider was added without a case")
        cwd = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, cwd, ignore_errors=True)
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                line = json.dumps(FINAL_ANSWER_LINES[provider](SENTINEL))
                script = _child_script(cwd, """
                    import sys
                    print({!r}, flush=True)
                    sys.stderr.write("401 unauthorized\\n")
                    sys.exit(1)
                """.format(line))

                def spawn(argv, cwd, env, script=script):
                    return headless._spawn_process([sys.executable, script], cwd, env)

                resolved = mock.patch.object(headless.provider_binary, "resolve",
                                             return_value=([sys.executable], None))
                with resolved, mock.patch.object(headless, "_sandbox_ready", return_value=None):
                    result = headless.run_command(provider, "layout", [], cwd, lambda event: None,
                                                  lambda: False, spawn=spawn, timeout=30)
                self.assertEqual(result["message"], headless.signin_failure(provider))
                self.assertNotIn("answer", result)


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
            self.assertIn("without saying whether it finished", result["message"])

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


class UnattendedSupportTests(unittest.TestCase):
    """Whether the installed core can run a workflow's commands without anyone answering."""

    def setUp(self):
        self.core = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.core, ignore_errors=True)
        (self.core / "commands").mkdir()

    def command(self, name, text):
        (self.core / "commands" / (name + ".md")).write_text(text, encoding="utf-8")

    def test_every_command_present_with_its_unattended_section_passes(self):
        self.command("brief", "# Brief\n\n## Unattended run\n\n| Question | Default |\n")
        self.command("layout", "intro\n## Unattended run   \nrest")
        result = headless.unattended_support(["brief", "layout", "brief"], core=self.core)
        self.assertEqual((result["ok"], result["fix"], result["command"]), (True, None, None))

    def test_a_missing_command_and_one_that_still_asks_are_both_named(self):
        self.command("brief", "# Brief\n\nSee the Unattended run rules somewhere else.\n### Unattended run\n")
        result = headless.unattended_support(["brief", "logo-kit", "layout"], core=self.core)
        self.assertIs(result["ok"], False)
        self.assertIn("it has no `layout`, `logo-kit`", result["message"])
        self.assertIn("its `brief` cannot run without someone answering", result["message"])
        self.assertEqual(result["command"], "devteam update")
        self.assertIn("devteam update", result["fix"])

    def test_no_installed_version_is_a_failed_check_that_says_why(self):
        result = headless.unattended_support(["brief"], core=self.core / "nowhere")
        self.assertIs(result["ok"], False)
        from devteam.errors import EnvError

        with mock.patch.object(headless.versions, "resolve", side_effect=EnvError("no active version: current is missing")):
            unreadable = headless.unattended_support(["brief"])
        self.assertIs(unreadable["ok"], False)
        self.assertIn("no active version", unreadable["message"])

    def test_the_active_version_is_read_and_named_when_no_core_is_given(self):
        self.command("brief", "nothing here")
        with mock.patch.object(headless.versions, "resolve", return_value="9.9.9") as resolve, \
                mock.patch.object(headless.versions, "version_dir", return_value=self.core):
            result = headless.unattended_support(["brief"])
        resolve.assert_called_once_with(None)
        self.assertIn("devteam 9.9.9 is older", result["message"])

    def test_a_project_that_is_already_bound_and_pinned_is_judged_by_its_pin(self):
        project_root = self.core / "site"
        project_root.mkdir()
        self.command("brief", "## Unattended run\n")
        with mock.patch.object(headless.project, "load", return_value={"project_id": "p1"}), \
                mock.patch.object(headless.registry, "registered_id", return_value="p1"), \
                mock.patch.object(headless.registry, "get", return_value={"pin": "2.48.0"}), \
                mock.patch.object(headless.versions, "resolve", return_value="2.48.0") as resolve, \
                mock.patch.object(headless.versions, "version_dir", return_value=self.core):
            self.assertTrue(headless.unattended_support(["brief"], root=project_root)["ok"])
        resolve.assert_called_once_with("2.48.0")
        # A folder that is not bound yet has no pin: the active version is the one bind will use.
        with mock.patch.object(headless.project, "load", return_value=None), \
                mock.patch.object(headless.registry, "registered_id", return_value=None), \
                mock.patch.object(headless.versions, "resolve", return_value="9.9.9") as resolve, \
                mock.patch.object(headless.versions, "version_dir", return_value=self.core):
            headless.unattended_support(["brief"], root=project_root)
        resolve.assert_called_once_with(None)

    def test_a_name_that_is_not_a_command_name_is_missing_and_never_read(self):
        (self.core / "secret.md").write_text("## Unattended run\n", encoding="utf-8")
        self.command("brief", "## Unattended run\n")
        result = headless.unattended_support(["brief", "../secret", "a/b", "", 7, None, "UPPER"], core=self.core)
        self.assertIs(result["ok"], False)
        self.assertIn("`../secret`", result["message"])
        self.assertNotIn("`brief`", result["message"])

    def test_the_repository_s_own_commands_support_the_shipped_workflows(self):
        from devteam import workflow

        for name in sorted(path.stem for path in (Path(workflow.__file__).parent / "workflows").glob("*.json")):
            commands = [step["command"] for step in workflow.load_definition(name)["steps"] if step["kind"] == "command"]
            with self.subTest(workflow=name):
                self.assertTrue(headless.unattended_support(commands, core=REPO_ROOT)["ok"])

    def test_every_checked_step_names_a_command_with_a_pre_run_check(self):  # [spec:app-tools-contract#S22]
        from devteam import workflow

        checked = {}
        for name in sorted(path.stem for path in (Path(workflow.__file__).parent / "workflows").glob("*.json")):
            definition = workflow.load_definition(name)
            checked[name] = [step["command"] for step in definition["steps"] if step.get("clarify") is True]
            with self.subTest(workflow=name):
                self.assertTrue(headless.pre_run_check_support(checked[name], core=REPO_ROOT)["ok"])
        self.assertEqual({name: commands for name, commands in checked.items() if commands},
                         {"design-system": ["design-system"], "logo-kit": ["logo-kit"],
                          "seo-guide": ["brief", "seo-guide"]})
        self.assertFalse(headless.pre_run_check_support(["status"], core=REPO_ROOT)["ok"])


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

        def run(argv, cwd, env, timeout, stderr=None):
            seen.update(argv=argv, cwd=cwd, timeout=timeout, stderr=stderr)
            return 0, b"ok"

        found_at = "C:\\tools\\claude.exe" if provider_binary.is_windows() else "/tools/claude"
        with mock.patch.object(headless.provider_binary, "resolve", return_value=([found_at], None)) as resolver, \
                mock.patch.object(headless, "run_bounded", side_effect=run):
            self.assertEqual(headless._ask_status(["claude", "auth", "status"], {"PATH": "x"}, ["/proj"]), (0, "ok"))
        self.assertEqual(resolver.call_args.kwargs["avoid"], ["/proj"])
        self.assertTrue(provider_binary.is_absolute(seen["argv"][0]))
        self.assertEqual(seen["argv"][1:], ["auth", "status"])
        self.assertEqual(seen["cwd"], str(Path.home()))
        self.assertEqual(seen["timeout"], headless.SIGNIN_TIMEOUT_SECONDS)
        self.assertEqual(seen["stderr"], subprocess.STDOUT)
        # A tool found only through a relative PATH entry, or not at all, is not run.
        for found in ("bin" + os.sep + "claude", None):
            resolved = ([found], None) if found else (None, "not-found")
            with self.subTest(found=found), mock.patch.object(headless.provider_binary, "resolve", return_value=resolved), \
                    mock.patch.object(headless, "run_bounded", side_effect=AssertionError("must not run")):
                self.assertIsNone(headless._ask_status(["claude", "auth", "status"], {"PATH": "bin"}))

    def test_a_slow_status_command_with_a_grandchild_holding_the_pipe_is_bounded(self):
        code = ("import subprocess,sys,time;"
                "subprocess.Popen([sys.executable,'-c','import time;time.sleep(30)']);time.sleep(30)")
        started = time.monotonic()
        with mock.patch.object(headless.provider_binary, "resolve", return_value=([sys.executable], None)), \
                mock.patch.object(headless, "SIGNIN_TIMEOUT_SECONDS", 1):
            self.assertIsNone(headless._ask_status(["x", "-c", code], dict(os.environ)))
        self.assertLess(time.monotonic() - started, 15)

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

    def _run(self, script, should_stop=lambda: False, timeout=30, provider="claude", spawn=None):
        return headless.run_command(
            provider, "layout", ["docs/a b.md"], self.cwd, self.events.append, should_stop,
            spawn=spawn or self._spawn_for(script), timeout=timeout,
        )

    def _terminate_process(self, pid):
        if os.name == "nt":
            import ctypes
            from ctypes import wintypes

            kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
            kernel32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
            kernel32.OpenProcess.restype = wintypes.HANDLE
            kernel32.TerminateProcess.argtypes = (wintypes.HANDLE, wintypes.UINT)
            kernel32.TerminateProcess.restype = wintypes.BOOL
            kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
            kernel32.CloseHandle.restype = wintypes.BOOL
            handle = kernel32.OpenProcess(0x0001, False, pid)
            if handle:
                try:
                    kernel32.TerminateProcess(handle, 1)
                finally:
                    kernel32.CloseHandle(handle)
            return
        try:
            os.kill(pid, signal.SIGKILL)
        except ProcessLookupError:
            pass

    def _assert_process_stopped(self, pid, timeout=5):
        """Assert that a descendant no longer runs without using os.kill on Windows."""
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if os.name == "nt":
                import ctypes
                from ctypes import wintypes

                kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
                kernel32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
                kernel32.OpenProcess.restype = wintypes.HANDLE
                kernel32.GetExitCodeProcess.argtypes = (wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD))
                kernel32.GetExitCodeProcess.restype = wintypes.BOOL
                kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
                kernel32.CloseHandle.restype = wintypes.BOOL
                handle = kernel32.OpenProcess(0x1000, False, pid)
                if not handle:
                    if ctypes.get_last_error() == 87:  # ERROR_INVALID_PARAMETER: PID no longer exists.
                        return
                    self.fail("could not query descendant process %s" % pid)
                try:
                    code = wintypes.DWORD()
                    if kernel32.GetExitCodeProcess(handle, ctypes.byref(code)) and code.value != 259:
                        return
                finally:
                    kernel32.CloseHandle(handle)
            else:
                try:
                    os.kill(pid, 0)
                except ProcessLookupError:
                    return
                proc_state = Path("/proc/%s/stat" % pid)
                try:
                    if proc_state.exists() and proc_state.read_text().split()[2] == "Z":
                        return
                except OSError:
                    return
            time.sleep(0.05)
        self.fail("descendant process %s is still running" % pid)

    def _run_with_descendant(self, body, stop_when_ready=False, **kwargs):
        pid_file = Path(self.cwd) / "descendant.pid"
        script = _child_script(self.cwd, body % repr(str(pid_file)))
        cleanup = {"pid": None}

        def cleanup_descendant():
            if cleanup["pid"] is not None:
                self._terminate_process(cleanup["pid"])

        def spawn(argv, cwd, env):
            proc = headless._spawn_process([sys.executable, script], cwd, env)
            deadline = time.monotonic() + 5
            try:
                while time.monotonic() < deadline:
                    try:
                        pid = int(pid_file.read_text())
                    except (OSError, ValueError):
                        time.sleep(0.01)
                        continue
                    cleanup["pid"] = pid
                    self.addCleanup(cleanup_descendant)
                    return proc
            except Exception:
                headless._terminate(proc)
                raise
            headless._terminate(proc)
            self.fail("provider process did not publish its descendant PID")

        if stop_when_ready:
            kwargs["should_stop"] = lambda: cleanup["pid"] is not None
        result = self._run(script, spawn=spawn, **kwargs)
        pid = cleanup["pid"]
        self.assertIsNotNone(pid, "provider process did not record its descendant")
        self._assert_process_stopped(pid)
        cleanup["pid"] = None
        return result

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

    def test_normal_completion_terminates_a_pipe_holding_descendant(self):
        result = self._run_with_descendant("""
            import json, os, subprocess, sys
            child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
            pid_path = %s
            with open(pid_path + ".tmp", "w") as handle:
                handle.write(str(child.pid))
            os.replace(pid_path + ".tmp", pid_path)
            print(json.dumps({"type": "result", "is_error": False,
                              "result": "<!-- unattended-result: done -->"}), flush=True)
        """)
        self.assertEqual(result["status"], "done")

    @unittest.skipUnless(os.name == "nt", "Job Object cleanup after normal completion is Windows-specific")
    def test_normal_completion_terminates_a_pipe_releasing_descendant_on_windows(self):
        result = self._run_with_descendant("""
            import json, os, subprocess, sys
            child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"],
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            pid_path = %s
            with open(pid_path + ".tmp", "w") as handle:
                handle.write(str(child.pid))
            os.replace(pid_path + ".tmp", pid_path)
            print(json.dumps({"type": "result", "is_error": False,
                              "result": "<!-- unattended-result: done -->"}), flush=True)
        """)
        self.assertEqual(result["status"], "done")

    def test_timeout_terminates_a_descendant(self):
        result = self._run_with_descendant("""
            import os, subprocess, sys, time
            child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
            pid_path = %s
            with open(pid_path + ".tmp", "w") as handle:
                handle.write(str(child.pid))
            os.replace(pid_path + ".tmp", pid_path)
            time.sleep(60)
        """, timeout=5)
        self.assertEqual(result["status"], "failed")
        self.assertIn("time limit", result["message"])

    def test_cancellation_terminates_a_descendant(self):
        result = self._run_with_descendant("""
            import os, subprocess, sys, time
            child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
            pid_path = %s
            with open(pid_path + ".tmp", "w") as handle:
                handle.write(str(child.pid))
            os.replace(pid_path + ".tmp", pid_path)
            time.sleep(60)
        """, stop_when_ready=True)
        self.assertEqual(result, {"status": "failed", "message": "stopped"})

    def test_descendant_check_rejects_a_running_process(self):
        process = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
        try:
            with self.assertRaises(AssertionError):
                self._assert_process_stopped(process.pid, timeout=0.1)
        finally:
            self._terminate_process(process.pid)
            process.wait(timeout=5)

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
        with mock.patch.object(headless.provider_binary, "resolve", return_value=(None, "not-found")):
            capability = headless.capability("claude", platform="linux")
            result = headless.run_command("claude", "layout", [], self.cwd, self.events.append, lambda: False,
                                          platform="linux")
        self.assertFalse(capability["headless"])
        self.assertIn("not installed", capability["why"])
        self.assertEqual(result["status"], "failed")

    def test_null_entry_has_no_capability(self):
        table = {"providers": {"claude": None}}
        capability = headless.capability("claude", table, platform="linux")
        self.assertFalse(capability["headless"])
        self.assertIn("non-interactive and bounded", capability["why"])

    def test_entry_without_a_shell_has_no_capability(self):
        table = {"providers": {"opencode": {"argv": ["opencode", "{prompt}"], "shell": False, "_shell_note": "no shell"}}}
        capability = headless.capability("opencode", table, platform="linux")
        self.assertFalse(capability["headless"])
        self.assertEqual(capability["why"], "no shell")

    def test_shipped_map_refuses_a_provider_that_cannot_run_shell_commands(self):
        for name, entry in headless._load()["providers"].items():
            if isinstance(entry, dict) and entry.get("shell") is False:
                with self.subTest(provider=name):
                    self.assertTrue(entry.get("_shell_note"))
                    self.assertFalse(headless.capability(name, platform="linux")["headless"])

    def test_unknown_provider_has_no_capability(self):
        self.assertFalse(headless.capability("nope", platform="linux")["headless"])


WIN_NPM = "C:\\npm"
WIN_NODE = WIN_NPM + "\\node.exe"
WIN_SCRIPT = WIN_NPM + "\\node_modules\\@openai\\codex\\bin\\codex.js"
SETUP_COMMAND = "codex sandbox setup --elevated --current-user"
ELEVATED = 'windows.sandbox="elevated"'


def _argv_pairs(argv, flag, value):
    return any(argv[i] == flag and argv[i + 1] == value for i in range(len(argv) - 1))


def _sandbox_rule(table):
    return table["providers"]["codex"]["sandbox_check"]["win"]


class _FakeStream:
    """A pipe whose reader blocks until ``release`` is set, like a pipe a descendant still holds."""

    def __init__(self, hold):
        self.release = threading.Event()
        if not hold:
            self.release.set()
        self.close = mock.Mock()

    def readline(self):
        self.release.wait(30)
        return b""


class _FakeProc:
    pid = 2 ** 22 + 1
    returncode = 0

    def __init__(self, stdout):
        self.stdout = stdout
        self.stderr = None

    def poll(self):
        return 0

    def wait(self, timeout=None):
        return 0

    def kill(self):
        pass


class ResumeProcessTests(unittest.TestCase):
    """`plugins._resume_process` against a fake ntdll (no Windows needed)."""

    def _resume(self, status=None, error=None):
        resume = mock.Mock(side_effect=error, return_value=status)
        ntdll = types.SimpleNamespace(NtResumeProcess=resume)
        with mock.patch.object(ctypes, "WinDLL", create=True, return_value=ntdll):
            return headless.plugins._resume_process(types.SimpleNamespace(_handle=123))

    def test_a_non_negative_status_is_success(self):
        self.assertTrue(self._resume(status=0))

    def test_a_negative_status_is_failure(self):
        self.assertFalse(self._resume(status=-1073741790))

    def test_a_raising_call_is_failure(self):
        self.assertFalse(self._resume(error=ctypes.ArgumentError("bad handle")))
        self.assertFalse(self._resume(error=OSError("no ntdll")))


class SpawnOrderTests(unittest.TestCase):
    """On Windows the tool is created suspended, put in its job, then resumed (no Windows needed)."""

    def _spawn(self, job=7, resumed=True):
        calls = []
        proc = mock.Mock(stdout=mock.Mock(), stderr=mock.Mock())
        proc.kill.side_effect = lambda: calls.append("kill")
        popen = mock.Mock(side_effect=lambda *a, **k: calls.append(("popen", k["creationflags"])) or proc)
        with mock.patch.object(headless, "_is_windows", return_value=True), mock.patch.object(headless.subprocess, "Popen", popen), \
                mock.patch.object(headless.plugins, "_windows_job",
                                  side_effect=lambda p: calls.append("job") or job), \
                mock.patch.object(headless.plugins, "_resume_process",
                                  side_effect=lambda p: calls.append("resume") or resumed), \
                mock.patch.object(headless.plugins, "_kill_group", side_effect=lambda *a: calls.append("kill_job")), \
                mock.patch.object(headless.plugins, "_close_job", side_effect=lambda j: calls.append("close_job")):
            try:
                result = headless._spawn_process(["tool"], None, {})
            except OSError as err:
                result = err
        return calls, proc, result

    def test_created_suspended_assigned_to_the_job_then_resumed(self):
        calls, proc, result = self._spawn()
        self.assertIs(result, proc)
        self.assertEqual(proc.devteam_job, 7)
        self.assertTrue(calls[0][1] & headless._CREATE_SUSPENDED)
        self.assertEqual(calls[1:], ["job", "resume"])

    def test_a_job_that_cannot_be_made_still_resumes_the_tool(self):
        calls, proc, result = self._spawn(job=None)
        self.assertIs(result, proc)
        self.assertEqual(calls[1:], ["job", "resume"])

    def test_a_tool_that_cannot_be_resumed_is_ended_and_reported(self):
        calls, proc, result = self._spawn(resumed=False)
        self.assertIsInstance(result, OSError)
        self.assertIn("kill", calls)
        self.assertIn("close_job", calls)
        proc.stdout.close.assert_called_once()

    def test_a_failed_resume_without_a_job_kills_the_tool(self):
        calls, proc, result = self._spawn(job=None, resumed=False)
        self.assertIsInstance(result, OSError)
        self.assertIn("kill", calls)
        self.assertNotIn("close_job", calls)

    def test_an_interrupt_during_resume_cleans_up_and_propagates(self):
        calls = []
        proc = mock.Mock(stdout=mock.Mock(), stderr=mock.Mock())
        proc.kill.side_effect = lambda: calls.append("kill")
        with mock.patch.object(headless, "_is_windows", return_value=True), \
                mock.patch.object(headless.subprocess, "Popen", return_value=proc), \
                mock.patch.object(headless.plugins, "_windows_job", return_value=7), \
                mock.patch.object(headless.plugins, "_resume_process", side_effect=KeyboardInterrupt), \
                mock.patch.object(headless.plugins, "_kill_group"), \
                mock.patch.object(headless.plugins, "_close_job", side_effect=lambda j: calls.append("close_job")):
            with self.assertRaises(KeyboardInterrupt):
                headless._spawn_process(["tool"], None, {})
        self.assertEqual(calls, ["close_job", "kill"])
        proc.stdout.close.assert_called_once()
        proc.stderr.close.assert_called_once()

    def test_posix_does_not_create_suspended(self):
        with mock.patch.object(headless, "_is_windows", return_value=False), \
                mock.patch.object(headless.subprocess, "Popen") as popen:
            headless._spawn_process(["tool"], None, {})
        self.assertNotIn("creationflags", popen.call_args.kwargs)
        self.assertTrue(popen.call_args.kwargs["start_new_session"])


@unittest.skipIf(os.name == "nt", "the fake child has no real process group")
class PipeCloseTests(unittest.TestCase):
    def _run(self, stream):
        proc = _FakeProc(stream)
        try:
            with mock.patch.object(headless, "EXIT_GRACE_SECONDS", 0.1), \
                    mock.patch.object(headless, "_signal_tree"):
                headless.run_command("claude", "layout", [], tempfile.gettempdir(), lambda e: None,
                                     lambda: False, spawn=lambda *a: proc, timeout=30)
        finally:
            stream.release.set()

    def test_a_pipe_whose_reader_is_still_blocked_is_not_closed(self):
        stream = _FakeStream(hold=True)
        self._run(stream)
        stream.close.assert_not_called()

    def test_a_pipe_whose_reader_finished_is_closed(self):
        stream = _FakeStream(hold=False)
        self._run(stream)
        stream.close.assert_called_once()


@unittest.skipIf(os.name == "nt", "shell scripts and process groups")
class FilteredPathTests(unittest.TestCase):
    """The probe, the sign-in check and the run start the tool with a PATH that lacks the project's own entries."""

    def setUp(self):
        self.project = os.path.realpath(tempfile.mkdtemp())
        self.outside = os.path.realpath(tempfile.mkdtemp())
        for folder in (self.project, self.outside):
            self.addCleanup(shutil.rmtree, folder, ignore_errors=True)
        self.marker = os.path.join(self.project, "ran")
        self.bin = os.path.join(self.project, "node_modules", ".bin")
        os.makedirs(self.bin)
        with open(os.path.join(self.bin, "node"), "w", encoding="utf-8") as handle:
            handle.write("#!/bin/sh\n: > '%s'\n" % self.marker)
        os.chmod(os.path.join(self.bin, "node"), 0o755)
        launcher = os.path.join(self.outside, "tool")
        with open(launcher, "w", encoding="utf-8") as handle:
            handle.write("#!/usr/bin/env node\n")
        os.chmod(launcher, 0o755)
        patcher = mock.patch.dict(os.environ, {"PATH": self.bin + ":" + self.outside})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.table = {"providers": {"codex": {
            "argv": ["tool", "exec"], "env": {},
            "signin": {"label": "Tool", "status": ["tool", "status"], "signed_in": {"exit": 0}, "login": "tool login"},
        }}}

    def test_capability_and_signin_never_run_a_node_planted_in_the_project(self):
        headless.capability("codex", self.table, root=self.project)
        self.assertFalse(os.path.exists(self.marker), "capability ran the planted node")
        headless.signin("codex", self.table, root=self.project)
        self.assertFalse(os.path.exists(self.marker), "the sign-in check ran the planted node")

    def test_the_run_and_its_sandbox_check_get_the_filtered_path(self):
        seen = []

        def spawn(argv, cwd, env):
            seen.append(env)
            return headless._spawn_process([sys.executable, "-c", "pass"], cwd, env)
        headless.run_command("codex", "layout", [], self.project, lambda event: None, lambda: False,
                             table=headless._load(), spawn=spawn, timeout=20, platform="linux")
        self.assertEqual(seen[0]["PATH"], self.outside)
        env = {"Path": self.bin + ";C:\\Tools", "PATH": "x"}
        self.assertEqual(sum(1 for key in provider_binary.with_filtered_path(env, [self.project], "win32", cwd="C:\\A",
                                                                              home="C:\\Users\\u") if key.upper() == "PATH"), 1)

    def test_a_short_answer_survives_a_descendant_holding_the_pipe_and_the_descendant_is_ended(self):
        pid_file = os.path.join(self.project, "child.pid")
        code = ("import subprocess, sys\n"
                "p = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])\n"
                "open(%r, 'w').write(str(p.pid))\n"
                "print('short answer', flush=True)\n" % pid_file)
        began = time.monotonic()
        returncode, output = headless.run_bounded([sys.executable, "-c", code], None, None, 20)
        self.assertEqual((returncode, output), (0, b"short answer\n"))
        self.assertLess(time.monotonic() - began, 10)
        child = int(Path(pid_file).read_text())
        for _ in range(50):
            try:
                os.kill(child, 0)
            except ProcessLookupError:
                break
            time.sleep(0.1)
        else:
            os.kill(child, signal.SIGKILL)
            self.fail("the descendant was left running")

    def test_headless_note_names_the_one_time_setup_only_where_a_rule_needs_it(self):
        table = headless._load()
        self.assertEqual(headless.headless_note("codex", True, table, "win32"), ("sandbox-setup", "codex sandbox setup --elevated --current-user"))
        self.assertEqual(headless.headless_note("codex", False, table, "win32"), (None, None))
        for platform in ("linux", "darwin"):
            self.assertEqual(headless.headless_note("codex", True, table, platform), (None, None))
        for provider in ("claude", "opencode"):
            self.assertEqual(headless.headless_note(provider, True, table, "win32"), (None, None))
        self.assertEqual(headless.headless_note("codex", True, table, "win32")[1], _sandbox_rule(table)["setup"])


class WindowsLaunchTests(unittest.TestCase):
    """The Windows rules of the launch map and of `run_command`, run on every OS through `platform=`."""

    def setUp(self):
        self.cwd = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.cwd, ignore_errors=True)
        self.table = headless._load()
        self.real_spawn = headless._spawn_process
        headless._SANDBOX_PASSED.clear()
        self.addCleanup(headless._SANDBOX_PASSED.clear)

    def _script(self, body, name="fake_provider.py"):
        path = Path(self.cwd) / name
        path.write_text(textwrap.dedent(body), encoding="utf-8")
        return str(path)

    # -- the launch map

    def test_claude_is_refused_on_windows_before_anything_starts(self):
        with mock.patch.object(headless, "_spawn_process", side_effect=AssertionError("must not start")), \
                mock.patch.object(headless.detect, "probe_detail", side_effect=AssertionError("must not probe")):
            result = headless.run_command("claude", "layout", [], self.cwd, lambda event: None,
                                          lambda: False, platform="win32")
        self.assertEqual(result["status"], "failed")
        self.assertIn("no sandbox", result["message"])

    def test_codex_gets_the_elevated_sandbox_on_windows_and_nothing_else_changes(self):
        plain = json.loads(json.dumps(self.table))
        del plain["providers"]["codex"]["extra_argv"]
        for profile in (None, "max"):
            with self.subTest(profile=profile):
                win, _ = headless.build_argv("codex", "layout", ["a b"], profile, self.table, self.cwd, "win32")
                self.assertTrue(_argv_pairs(win, "-c", ELEVATED))
                self.assertEqual(win.count(ELEVATED), 1)
                self.assertLess(win.index(ELEVATED), len(win) - 1, "the prompt stays last")
                for never in ("unelevated", "danger-full-access", "--dangerously-bypass", "--yolo", "--full-auto"):
                    self.assertNotIn(never, " ".join(win))
                unchanged = headless.build_argv("codex", "layout", ["a b"], profile, plain, self.cwd, "linux")[0]
                for platform in ("darwin", "linux"):
                    other, _ = headless.build_argv("codex", "layout", ["a b"], profile, self.table, self.cwd, platform)
                    self.assertNotIn(ELEVATED, other)
                    self.assertEqual(other, unchanged)

    def test_the_run_and_the_check_carry_the_same_sandbox_settings(self):
        session, _ = headless.build_argv("codex", "layout", ["a"], None, self.table, self.cwd, "win32")
        check = _sandbox_rule(self.table)["argv"]
        for setting in (ELEVATED, "features.prefer_mxc=false"):
            self.assertTrue(_argv_pairs(session, "-c", setting), setting)
            self.assertTrue(_argv_pairs(check, "-c", setting), setting)

    def test_preflight_note_for_codex_on_windows_does_not_claim_the_setup_was_checked(self):
        with mock.patch.object(headless.detect, "probe_detail", return_value=(True, "v", None)):
            note = headless.capability("codex", self.table, platform="win32")["note"]
            self.assertIn(SETUP_COMMAND, note)
            self.assertIn("not checked here", note)
            self.assertNotIn("note", headless.capability("codex", self.table, platform="linux"))

    def test_preflight_and_the_run_resolve_with_the_same_avoid(self):
        seen = []

        def resolver(name, **kwargs):
            seen.append((name, tuple(kwargs.get("avoid", ()))))
            return ([os.path.abspath(os.sep + "t" + os.sep + name)], None)
        status = {"ok": None}
        with mock.patch.object(headless.provider_binary, "resolve", side_effect=resolver), \
                mock.patch.object(headless, "run_bounded", return_value=(0, b"{}")):
            headless.capability("codex", self.table, root=self.cwd, platform="linux")
            headless.signin("codex", self.table, root=self.cwd)
            headless._launch_prefix("codex", {"PATH": "x"}, self.cwd)
        self.assertGreaterEqual(len(seen), 3)
        self.assertEqual({avoid for _, avoid in seen}, {(str(self.cwd),)}, status)

    def test_claude_and_opencode_argv_has_no_windows_extras(self):
        for provider in ("claude", "opencode"):
            with self.subTest(provider):
                win = headless.build_argv(provider, "layout", ["a"], None, self.table, self.cwd, "win32")[0]
                lin = headless.build_argv(provider, "layout", ["a"], None, self.table, self.cwd, "linux")[0]
                self.assertEqual(win, lin)

    def test_the_sandbox_check_pins_the_bounded_mode_whatever_the_users_config_says(self):
        rule = _sandbox_rule(self.table)
        argv = rule["argv"]
        self.assertTrue(_argv_pairs(argv, "-c", 'sandbox_mode="workspace-write"'))
        self.assertTrue(_argv_pairs(argv, "-c", "sandbox_workspace_write.network_access=false"))
        self.assertTrue(_argv_pairs(argv, "-c", ELEVATED))
        self.assertLess(max(argv.index('sandbox_mode="workspace-write"'),
                            argv.index("sandbox_workspace_write.network_access=false")), argv.index("sandbox"))
        for never in ("unelevated", "danger-full-access", "--dangerously-bypass"):
            self.assertNotIn(never, " ".join(argv))
        self.assertEqual(rule["setup"], SETUP_COMMAND)

    def test_a_prompt_with_shell_characters_is_one_argument_that_reaches_the_child_intact(self):
        args = ["docs/a b.md", '100% & "quoted" | ^ <x>']
        argv, _ = headless.build_argv("codex", "layout", args, None, self.table, self.cwd, "win32")
        prompt = argv[-1]
        for arg in args:
            self.assertIn(headless._quote(arg), prompt)
        dump = "import json,sys; sys.stdout.write(json.dumps(sys.argv[1:]))"
        done = subprocess.run([sys.executable, "-c", dump, prompt, "x y"], capture_output=True, check=True)
        self.assertEqual(json.loads(done.stdout.decode("utf-8")), [prompt, "x y"])

    # -- the sandbox check

    def _check(self, body, timeout=20, should_stop=lambda: False, spawn_error=None, platform="win32"):
        rule = dict(_sandbox_rule(self.table), timeout_seconds=timeout)
        entry = {"sandbox_check": {"win": rule}}
        script = self._script(body)
        seen = []
        self.check_cwds = []
        self.activity = []

        def spawn(argv, cwd, env):
            seen.append(argv)
            self.check_cwds.append(cwd)
            self.check_cwd_existed = os.path.isdir(cwd) and not os.listdir(cwd)
            if spawn_error:
                raise spawn_error
            return self.real_spawn([sys.executable, script], cwd, env)
        began = time.monotonic()
        outcome = headless._sandbox_ready(entry, [WIN_NODE, WIN_SCRIPT], {"SystemRoot": "D:\\Win"},
                                          should_stop, platform, spawn=spawn, activity=self.activity.append)
        return outcome, seen, time.monotonic() - began

    def test_a_sandbox_that_answers_zero_is_ready_and_the_check_is_the_pinned_no_op(self):
        outcome, seen, _ = self._check("import sys; sys.exit(0)")
        self.assertIsNone(outcome)
        rule = _sandbox_rule(self.table)
        self.assertEqual(seen[0][:2], [WIN_NODE, WIN_SCRIPT])
        self.assertEqual(seen[0][2:], [part.replace("{system_root}", "D:\\Win") for part in rule["argv"][1:]])

    def test_a_platform_without_a_rule_checks_nothing(self):
        outcome, seen, _ = self._check("raise SystemExit(9)", platform="linux")
        self.assertIsNone(outcome)
        self.assertEqual(seen, [])

    def test_a_failing_sandbox_check_ends_the_step_with_the_setup_command(self):
        outcome, _, _ = self._check("import sys; sys.stderr.write('sandbox setup needed\\n'); sys.exit(3)")
        self.assertEqual(outcome["status"], "failed")
        self.assertIn(SETUP_COMMAND, outcome["message"])
        self.assertIn("not set up", outcome["message"])
        self.assertIn("exited with code 3", outcome["message"])
        self.assertNotIn("sandbox setup needed", outcome["message"], "the tool's own text is never copied")

    def test_the_check_runs_in_an_empty_private_temporary_folder_that_is_removed(self):
        self._check("import sys; sys.exit(0)")
        folder = self.check_cwds[0]
        self.assertTrue(self.check_cwd_existed, "empty when the tool started")
        self.assertNotEqual(os.path.realpath(folder), os.path.realpath(self.cwd))
        self.assertNotEqual(os.path.realpath(folder), os.path.realpath(str(Path.home())))
        self.assertFalse(os.path.exists(folder))
        headless._SANDBOX_PASSED.clear()
        self._check("import sys; sys.exit(3)")
        self.assertFalse(os.path.exists(self.check_cwds[-1]), "removed after a failure too")
        self.assertIn("administrator", self.activity[0])

    def test_a_pass_is_kept_per_launcher_and_a_failure_never(self):
        _, seen, _ = self._check("import sys; sys.exit(0)")
        self.assertEqual(len(seen), 1)
        _, seen, _ = self._check("raise SystemExit(9)")
        self.assertEqual(seen, [], "the second check for the same launcher and rule is not run")
        headless._SANDBOX_PASSED.clear()
        for _ in range(2):
            outcome, seen, _ = self._check("import sys; sys.exit(3)")
            self.assertEqual(len(seen), 1)
            self.assertEqual(outcome["status"], "failed")
        entry = {"sandbox_check": {"win": _sandbox_rule(self.table)}}
        ok = self._script("import sys; sys.exit(0)", "ok.py")
        other = []
        headless._sandbox_ready(entry, [WIN_NODE, WIN_SCRIPT], {}, lambda: False, "win32",
                                spawn=lambda a, c, e: (other.append(a), self.real_spawn([sys.executable, ok], c, e))[1])
        headless._sandbox_ready(entry, ["D:\\other\\codex.exe"], {}, lambda: False, "win32",
                                spawn=lambda a, c, e: (other.append(a), self.real_spawn([sys.executable, ok], c, e))[1])
        self.assertEqual(len(other), 2, "another launcher is checked on its own")

    def test_a_check_that_does_not_answer_in_time_ends_the_step_and_is_killed(self):
        outcome, _, took = self._check("import time; time.sleep(60)", timeout=0.5)
        self.assertEqual(outcome["status"], "failed")
        self.assertIn("did not answer", outcome["message"])
        self.assertIn(SETUP_COMMAND, outcome["message"])
        self.assertLess(took, 15)

    def test_a_check_that_cannot_start_ends_the_step_with_the_setup_command(self):
        outcome, _, _ = self._check("pass", spawn_error=OSError("no such file"))
        self.assertEqual(outcome["status"], "failed")
        self.assertIn("could not be started", outcome["message"])
        self.assertIn(SETUP_COMMAND, outcome["message"])

    def test_stop_ends_the_check(self):
        outcome, _, took = self._check("import time; time.sleep(60)", should_stop=lambda: True)
        self.assertEqual(outcome, {"status": "failed", "message": "stopped"})
        self.assertLess(took, 15)

    def test_a_descendant_holding_stderr_open_does_not_hang_the_check(self):
        pid_file = Path(self.cwd) / "holder.pid"
        self.addCleanup(self._kill_holder, pid_file)
        holder = ("import subprocess, sys, time\n"
                  "p = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(25)'])\n"
                  "open(%r, 'w').write(str(p.pid))\n" % str(pid_file))
        # The tool exits by itself while its descendant keeps the pipes open.
        outcome, _, took = self._check(holder + "sys.exit(0)")
        self.assertIsNone(outcome)
        self.assertLess(took, 12)
        # The tool is killed on the deadline while its descendant keeps the pipes open.
        headless._SANDBOX_PASSED.clear()
        outcome, _, took = self._check(holder + "time.sleep(60)", timeout=0.5)
        self.assertEqual(outcome["status"], "failed")
        self.assertLess(took, 12)

    def _kill_holder(self, pid_file):
        try:
            os.kill(int(pid_file.read_text()), signal.SIGTERM)
        except (OSError, ValueError):
            pass

    # -- run_command

    def _run(self, platform, scripts, prefix=(WIN_NODE, WIN_SCRIPT)):
        seen = []

        def spawn(argv, cwd, env):
            seen.append(list(argv))
            return self.real_spawn([sys.executable, scripts[len(seen) - 1]], cwd, env)
        resolved = mock.patch.object(headless.provider_binary, "resolve", return_value=(list(prefix), None))
        probed = mock.patch.object(headless.detect, "probe_detail", return_value=(True, "v", None))
        with resolved as resolver, probed, mock.patch.object(headless, "_spawn_process", spawn):
            result = headless.run_command("codex", "layout", ["a b"], self.cwd, lambda event: None,
                                          lambda: False, platform=platform, timeout=30)
        return result, seen, resolver

    def test_a_run_starts_the_resolved_prefix_after_the_sandbox_check(self):
        ok = self._script("import sys; sys.exit(0)")
        _, seen, resolver = self._run("win32", [ok, ok])
        self.assertEqual(len(seen), 2, "the check, then the session")
        for argv in seen:
            self.assertEqual(argv[:2], [WIN_NODE, WIN_SCRIPT])
        self.assertIn("sandbox", seen[0])
        session = headless.build_argv("codex", "layout", ["a b"], None, self.table, self.cwd, "win32")[0]
        self.assertEqual(seen[1][2:], session[1:])
        launch = resolver.call_args_list[0]  # later lookups are the session's PATH, not the launch
        self.assertEqual(launch.args[0], "codex")
        self.assertEqual(launch.kwargs["avoid"], [str(self.cwd)])

    def test_a_failed_sandbox_check_starts_no_session(self):
        bad = self._script("import sys; sys.exit(1)")
        result, seen, _ = self._run("win32", [bad, bad])
        self.assertEqual(len(seen), 1)
        self.assertEqual(result["status"], "failed")
        self.assertIn(SETUP_COMMAND, result["message"])

    def test_another_platform_starts_the_session_without_a_check(self):
        ok = self._script("import sys; sys.exit(0)")
        native = "/tools/codex"
        _, seen, _ = self._run("linux", [ok], prefix=(native,))
        self.assertEqual(len(seen), 1)
        self.assertEqual(seen[0][0], native)
        self.assertNotIn("sandbox", seen[0][:3])

    def test_a_launcher_devteam_cannot_resolve_is_reported_and_nothing_starts(self):
        with mock.patch.object(headless.provider_binary, "resolve", return_value=(None, "unsupported-launcher")), \
                mock.patch.object(headless, "_spawn_process", side_effect=AssertionError("must not start")):
            result = headless.run_command("codex", "layout", [], self.cwd, lambda event: None, lambda: False,
                                          platform="linux")
        self.assertEqual(result["status"], "failed")
        self.assertIn(".cmd", result["message"])
        self.assertEqual(headless.headless_status("codex", "unsupported-launcher", platform="linux"),
                         (False, "does-not-start"))


class HarnessReadCheckTests(unittest.TestCase):
    """The second stage of the sandbox check: one core file read from inside the sandbox, with fakes."""

    #: A folder name with what cmd.exe and argument quoting would trip over.
    AWKWARD = "st ore & ^ %TEMP% (x), a=b;c !d!"
    #: On which platform each provider's sandbox check reads the harness.
    READS_ON = {"claude": None, "codex": "win32", "opencode": None}

    def setUp(self):
        self.base = os.path.realpath(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.base, ignore_errors=True)
        headless._SANDBOX_PASSED.clear()
        self.addCleanup(headless._SANDBOX_PASSED.clear)
        self.real_spawn = headless._spawn_process
        rule = _sandbox_rule(headless._load())
        self.rule = dict(rule, read=dict(rule["read"], wait_seconds=20, retry_seconds=0.05),
                         folder_read=dict(rule["folder_read"], wait_seconds=20, retry_seconds=0.05))
        self.seen, self.cwds, self.procs, self.activity, self.events = [], [], [], [], []

    def _core(self, version="9.9.9", project="pro ject", store=AWKWARD):
        core = Path(self.base) / store / "versions" / version
        skill = core.joinpath("skills", *headless._HARNESS_FILE)
        skill.parent.mkdir(parents=True, exist_ok=True)
        skill.write_text("---\nname: project-context\n---\n", encoding="utf-8")
        root = Path(self.base) / project
        (root / ".dev-team-agents").mkdir(parents=True, exist_ok=True)
        link = root / ".dev-team-agents" / "skills"
        headless.paths.make_dir_link(core / "skills", link)
        # Removed before the tree is, so no cleanup walks through a junction.
        self.addCleanup(self._unlink, link)
        return root, core, skill

    def _unlink(self, link):
        if headless.paths.is_link(link):
            headless.paths.remove_link(link)

    def _check(self, root, codes=(0, 0), should_stop=lambda: False, platform="win32", checking=False, keep=None, **read):
        """Run the check; each fake probe exits with the next of ``codes``, the last one repeating."""
        rule = dict(self.rule, read=dict(self.rule["read"], **read))
        codes = list(codes)

        def spawn(argv, cwd, env):
            self.events.append("spawn")
            self.seen.append(argv)
            self.cwds.append(cwd)
            code = codes.pop(0) if len(codes) > 1 else codes[0]
            proc = self.real_spawn([sys.executable, "-c", "raise SystemExit(%d)" % code], cwd, env)
            self.procs.append(proc)
            return proc
        release = headless._release_job

        def released(proc):
            self.events.append("release")
            release(proc)
        with mock.patch.object(headless, "_release_job", released):
            return headless._sandbox_ready({"sandbox_check": {"win": rule}}, [WIN_NODE, WIN_SCRIPT], dict(os.environ),
                                           should_stop, platform, spawn=spawn, activity=self.activity.append,
                                           project_root=str(root), checking=checking, keep=keep)

    def test_a_readable_core_passes_and_the_read_is_sandboxed_from_the_temporary_folder(self):
        root, _, skill = self._core()
        self.assertIsNone(self._check(root))
        self.assertEqual(len(self.seen), 2)
        check, read = self.seen
        end = check.index("--") + 1
        self.assertEqual(read[:end], check[:end], "the same sandbox settings")
        program, *arguments = read[end:]
        self.assertTrue(program.endswith("\\System32\\fc.exe"), program)
        self.assertEqual(arguments, ["/b", str(skill), str(skill)])
        self.assertEqual(self.cwds[0], self.cwds[1])
        self.assertNotIn(os.path.realpath(str(root)), os.path.realpath(self.cwds[1]))
        self.assertFalse(os.path.exists(self.cwds[1]))

    def test_an_unreadable_core_is_retried_until_the_bound_and_names_the_folder(self):
        root, core, _ = self._core()
        began = time.monotonic()
        outcome = self._check(root, codes=(0, 2), wait_seconds=1.5)
        self.assertLess(time.monotonic() - began, 12)
        self.assertGreater(len(self.seen), 2)
        self.assertEqual(sorted(outcome), ["message", "repair", "status"])
        self.assertEqual((outcome["status"], outcome["repair"]), ("failed", "store-access"))
        self.assertIn("cannot read the devteam harness", outcome["message"])
        self.assertIn("Folder: %s\n" % core, outcome["message"])
        message = outcome["message"]
        self.assertIn("1. Run `devteam store access --repair`", message)
        self.assertLess(message.index("store access --repair"), message.index("devteam bind --mode copy"))
        self.assertNotIn("not set up", outcome["message"])
        self.assertNotIn(SETUP_COMMAND, outcome["message"])
        self.assertTrue(all(proc.poll() is not None for proc in self.procs))
        self.assertEqual(headless._SANDBOX_PASSED, set(), "a failure is never kept")

    def test_a_pre_run_check_is_not_told_to_rebind_the_project(self):
        root, _, _ = self._core()
        message = self._check(root, codes=(0, 2), checking=True, wait_seconds=0.2)["message"]
        self.assertIn("The check cannot run", message)
        self.assertIn("1. Run `devteam store access --repair`", message)
        self.assertIn("2. Start the run again.", message)
        self.assertNotIn("does not cover", message)
        self.assertNotIn("--mode copy", message)

    def _session_root(self, name="run folder"):
        root = Path(self.base) / name
        (root / ".dev-team-agents").mkdir(parents=True)
        (root / ".dev-team-agents" / "project.json").write_text("{}\n", encoding="utf-8")
        return root

    def test_only_the_codex_entry_reads_from_inside_a_folder_and_only_on_windows(self):
        table = headless._load()
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                self.assertIn(provider, self.READS_ON, "a provider without a case")
                for platform in ("linux", "darwin", "win32"):
                    rule = headless._on_platform(table["providers"][provider].get("sandbox_check"), platform)
                    self.assertEqual(bool(rule and rule.get("folder_read")), self.READS_ON[provider] == platform)

    def test_a_check_folder_is_read_from_inside_by_powershell_and_the_command_holds_no_path(self):
        root = self._session_root()
        self.assertIsNone(self._check(root, checking=True))
        self.assertEqual(len(self.seen), 2)
        self.assertEqual(self.cwds[-1], str(root))
        program, *arguments = self.seen[-1][self.seen[-1].index("--") + 1:]
        self.assertTrue(program.endswith("\\System32\\WindowsPowerShell\\v1.0\\powershell.exe"), program)
        self.assertEqual(arguments[:3], ["-NoProfile", "-NonInteractive", "-Command"])
        self.assertIn(os.path.join(".dev-team-agents", "project.json"), arguments[3])
        self.assertNotIn(self.base, arguments[3])

    def test_a_run_with_no_project_is_read_from_inside_and_a_project_run_is_not(self):
        root = self._session_root()
        for workspace, probes in ((False, 1), (True, 2)):
            headless._SANDBOX_PASSED.clear()
            del self.seen[:]
            with self.subTest(workspace=workspace), \
                    mock.patch("devteam.workflow.is_workspace", return_value=workspace):
                self.assertIsNone(self._check(root))
                self.assertEqual(len(self.seen), probes)

    def test_a_folder_the_sandbox_cannot_work_in_ends_the_session_and_names_the_repair(self):
        root = self._session_root()
        for checking in (True, False):
            with self.subTest(checking=checking), \
                    mock.patch("devteam.workflow.is_workspace", return_value=True):
                rule = dict(self.rule, folder_read=dict(self.rule["folder_read"], wait_seconds=0.3))
                self.rule, before = rule, self.rule
                outcome = self._check(root, codes=(0, 1), checking=checking)
                self.rule = before
                self.assertEqual((outcome["status"], outcome["repair"]), ("failed", "store-access"))
                self.assertIn("The %s cannot run" % ("check" if checking else "step"), outcome["message"])
                self.assertIn("Folder: %s\n" % root, outcome["message"])
                self.assertIn("1. Run `devteam store access --repair`", outcome["message"])
                self.assertEqual(headless._SANDBOX_PASSED, set())

    def test_a_folder_powershell_cannot_work_in_is_refused_at_once_with_no_repair(self):
        for name, checking in (("run [1]", True), ("run ]", False)):
            with self.subTest(name=name), mock.patch("devteam.workflow.is_workspace", return_value=True):
                root = self._session_root(name)
                outcome = self._check(root, checking=checking)
                self.assertEqual((sorted(outcome), outcome["status"]), (["message", "status"], "failed"))
                self.assertIn("[ or ]", outcome["message"])
                self.assertIn("Folder: %s\n" % root, outcome["message"])
                self.assertEqual(self.seen, [])

    def test_a_folder_read_that_succeeds_on_a_retry_passes_and_is_kept_for_that_folder_only(self):
        root = self._session_root()
        self.assertIsNone(self._check(root, codes=(0, 1, 0), checking=True))
        self.assertEqual(len(self.seen), 3)
        self.assertIsNone(self._check(root, checking=True))
        self.assertEqual(len(self.seen), 3)
        self.assertIsNone(self._check(self._session_root("another"), checking=True))
        self.assertEqual(len(self.seen), 5)

    def test_the_folder_probe_outside_a_session_works_in_a_leaf_it_removes(self):
        base = Path(self.base) / "tool-clarify"
        base.mkdir()
        codex = headless._load()["providers"]["codex"]
        rule = dict(self.rule, folder_read=dict(self.rule["folder_read"], wait_seconds=0.2, retry_seconds=1))
        table = {"providers": {"codex": dict(codex, sandbox_check={"win": rule})}}
        for codes, answer in (((0, 0), "readable"), ((0, 1), "unreadable"), ((1, 0), "not-setup")):
            left, inside = list(codes), []

            def spawn(argv, cwd, env):
                if any(part.endswith("powershell.exe") for part in argv):
                    inside.append((Path(cwd), (Path(cwd) / ".dev-team-agents" / "project.json").is_file()))
                code = left.pop(0) if len(left) > 1 else left[0]
                return self.real_spawn([sys.executable, "-c", "raise SystemExit(%d)" % code], cwd, env)
            with self.subTest(answer=answer):
                self.assertEqual(headless.probe_folder_read("codex", base, "win32", table, spawn), answer)
                self.assertEqual(os.listdir(str(base)), [])
                if answer == "readable":
                    self.assertEqual(inside[0][0].parent.parent, base)
                    self.assertTrue(inside[0][1])
        self.assertEqual(headless.probe_folder_read("codex", base / "missing", "win32", table), "unavailable")

    def test_a_read_that_succeeds_on_a_retry_passes_and_no_job_ends_before_that(self):
        root, _, _ = self._core()
        self.assertIsNone(self._check(root, codes=(0, 2, 2, 0)))
        self.assertEqual(self.events, ["spawn"] * 4 + ["release"] * 4)
        self.assertEqual(len([line for line in self.activity if "Waiting" in line]), 1)

    def test_a_pass_keeps_the_probes_for_a_caller_that_asks_and_a_failure_never(self):
        root, _, _ = self._core()
        kept = []
        self.assertIsNone(self._check(root, keep=kept))
        self.assertEqual(self.events, ["spawn", "spawn"])
        self.assertEqual(len(kept), 1)
        self.assertTrue(os.path.isdir(self.cwds[0]), "the folder stays while the probes are held")
        with mock.patch.object(headless, "_release_job", wraps=headless._release_job) as release:
            kept[0]()
        self.assertEqual(release.call_args_list, [mock.call(proc) for proc in self.procs])
        self.assertFalse(os.path.exists(self.cwds[0]))
        headless._SANDBOX_PASSED.clear()
        kept = []
        self.assertEqual(self._check(root, codes=(0, 2), keep=kept, wait_seconds=0.2)["status"], "failed")
        self.assertEqual(kept, [])
        self.assertFalse(os.path.exists(self.cwds[-1]))

    def test_the_probes_end_with_the_session_on_every_way_out(self):
        root, _, _ = self._core()
        table = headless._load()
        release = headless._release_job
        for way in ("ends", "stop", "no-start", "interrupted-start", "interrupted-session"):
            headless._SANDBOX_PASSED.clear()
            events, folders = [], []

            def spawn(argv, cwd, env):
                if "sandbox" in argv:
                    folders.append(cwd)
                    events.append("probe")
                    return self.real_spawn([sys.executable, "-c", "pass"], cwd, env)
                events.append("session" if os.path.isdir(folders[0]) else "session-without-folder")
                if way == "no-start":
                    raise OSError("no")
                if way == "interrupted-start":
                    raise KeyboardInterrupt
                body = "import time; time.sleep(60)" if way == "stop" else "pass"
                return self.real_spawn([sys.executable, "-c", body], cwd, env)

            def released(proc):
                events.append("release")
                release(proc)

            def should_stop():
                if way == "interrupted-session" and "session" in events:
                    raise KeyboardInterrupt
                return way == "stop" and "session" in events

            def run():
                return headless.run_command("codex", "layout", [], str(root), lambda event: None, should_stop,
                                            table=table, platform="win32", timeout=30)
            with self.subTest(way=way), \
                    mock.patch.object(headless.provider_binary, "resolve",
                                      return_value=([WIN_NODE, WIN_SCRIPT], None)), \
                    mock.patch.object(headless.detect, "probe_detail", return_value=(True, "v", None)), \
                    mock.patch.object(headless, "_release_job", released), \
                    mock.patch.object(headless, "_spawn_process", spawn):
                if way.startswith("interrupted"):
                    self.assertRaises(KeyboardInterrupt, run)
                else:
                    self.assertEqual(run()["status"], "failed")
                self.assertEqual(events[:3], ["probe", "probe", "session"])
                # Two probes, and the session's own job when it started.
                self.assertEqual(events[3:], ["release"] * (2 if way in ("no-start", "interrupted-start") else 3))
                self.assertFalse(os.path.exists(folders[0]))

    def test_stop_ends_the_wait_promptly(self):
        root, _, _ = self._core()
        began = time.monotonic()
        outcome = self._check(root, codes=(0, 2), should_stop=lambda: len(self.seen) >= 2, retry_seconds=15,
                              wait_seconds=60)
        self.assertEqual(outcome, {"status": "failed", "message": "stopped"})
        self.assertLess(time.monotonic() - began, 10)
        self.assertEqual(len(self.seen), 2)

    def test_real_copies_skip_the_read(self):
        root = Path(self.base) / "copied"
        (root / ".dev-team-agents" / "skills").mkdir(parents=True)
        self.assertIsNone(self._check(root))
        self.assertEqual(len(self.seen), 1)
        self.assertNotIn("skipped", " ".join(self.activity))

    def test_a_folder_with_no_core_skips_the_read_and_says_so(self):
        root = Path(self.base) / "unbound"
        root.mkdir()
        self.assertIsNone(self._check(root))
        self.assertEqual(len(self.seen), 1)
        self.assertIn("skipped", self.activity[-1])

    def test_a_link_that_leads_to_no_harness_ends_the_step(self):
        root, _, skill = self._core()
        skill.unlink()
        outcome = self._check(root)
        self.assertEqual(len(self.seen), 1)
        self.assertIn("devteam sync", outcome["message"])

    def test_a_broken_link_in_a_pre_run_check_names_no_step_and_no_resume(self):
        root, _, skill = self._core()
        skill.unlink()
        message = self._check(root, checking=True)["message"]
        self.assertIn("The check cannot run", message)
        self.assertNotIn("The step cannot run", message)
        self.assertNotIn(headless._AFTER_SIGNIN["resume"], message)
        self.assertNotIn("devteam sync", message)

    def test_a_pass_is_checked_again_for_another_core_version_or_location(self):
        root, _, _ = self._core()
        self._check(root)
        self._check(root)
        self.assertEqual(len(self.seen), 2, "kept for the same core")
        for version, project, store in (("9.9.10", "newer", self.AWKWARD), ("9.9.9", "moved", "elsewhere")):
            other, _, skill = self._core(version, project, store)
            before = len(self.seen)
            self._check(other)
            self.assertEqual(len(self.seen), before + 2)
            self.assertEqual(self.seen[-1][-1], str(skill))

    def test_the_probe_outside_a_session_tells_the_three_answers_apart(self):
        _, _, skill = self._core()
        codex = headless._load()["providers"]["codex"]
        rule = dict(self.rule, read=dict(self.rule["read"], wait_seconds=0.2, retry_seconds=1))
        table = {"providers": {"codex": dict(codex, sandbox_check={"win": rule})}}
        for codes, answer in (((0, 0), "readable"), ((0, 2), "unreadable"), ((1, 0), "not-setup")):
            left, folders = list(codes), []

            def spawn(argv, cwd, env):
                folders.append(cwd)
                code = left.pop(0) if len(left) > 1 else left[0]
                return self.real_spawn([sys.executable, "-c", "raise SystemExit(%d)" % code], cwd, env)
            with self.subTest(answer=answer):
                self.assertEqual(headless.probe_core_read("codex", skill, "win32", table, spawn), answer)
                self.assertFalse(os.path.exists(folders[0]))
        with mock.patch.object(headless, "_launch_prefix", return_value=(None, "not found")):
            self.assertEqual(headless.probe_core_read("codex", skill, "win32", table), "unavailable")
        for fails_at in (1, 2):
            calls = []

            def cannot_start(argv, cwd, env):
                calls.append(argv)
                if len(calls) == fails_at:
                    raise OSError("no")
                return self.real_spawn([sys.executable, "-c", "pass"], cwd, env)
            with self.subTest(cannot_start=fails_at):
                self.assertEqual(headless.probe_core_read("codex", skill, "win32", table, cannot_start),
                                 "unavailable")

    def test_the_jobs_of_a_readable_probe_are_waited_for_within_the_bound(self):
        held = [(mock.Mock(devteam_job=11), []), (mock.Mock(devteam_job=None), [])]
        for counts, calls in (([2, 1, 0], 3), ([None], 1), ([0], 1)):
            with self.subTest(counts=counts), \
                    mock.patch.object(headless.plugins, "_job_active", side_effect=counts) as active:
                headless._wait_for_jobs(held, 30)
                self.assertEqual(active.call_count, calls)
        began = time.monotonic()
        with mock.patch.object(headless.plugins, "_job_active", return_value=1):
            headless._wait_for_jobs(held, 0.3)
        self.assertLess(time.monotonic() - began, 5)
        two = [(mock.Mock(devteam_job=11), []), (mock.Mock(devteam_job=12), [])]
        with mock.patch.object(headless.plugins, "_job_active", side_effect=[None, 1, None, 0]) as active:
            headless._wait_for_jobs(two, 30)
            self.assertEqual(active.call_count, 4)

    @unittest.skipUnless(os.name == "nt", "Job Objects")
    def test_the_job_of_a_running_process_is_counted(self):
        proc = headless._spawn_process([sys.executable, "-c", "import time; time.sleep(60)"], None, dict(os.environ))
        self.addCleanup(headless._release_job, proc)
        self.addCleanup(proc.stdout.close)
        self.addCleanup(proc.stderr.close)
        self.assertGreaterEqual(headless.plugins._job_active(proc.devteam_job), 1)
        headless._terminate(proc)
        headless._wait_for_jobs([(proc, [])], 10)
        self.assertEqual(headless.plugins._job_active(proc.devteam_job), 0)

    def test_the_probe_looks_for_the_tool_outside_every_enclosing_project(self):
        project = Path(self.base) / "outer"
        inner = project / "a" / "b"
        inner.mkdir(parents=True)
        (project / ".dev-team-agents").mkdir()
        (project / ".dev-team-agents" / "project.json").write_text("{}", encoding="utf-8")
        (project / "a" / ".git").mkdir()
        around = headless._around(str(inner))
        for folder in (project, project / "a", inner):
            self.assertIn(str(folder), around)

    def test_other_platforms_and_providers_read_nothing(self):
        root, _, _ = self._core()
        for platform in ("linux", "darwin"):
            self.assertIsNone(self._check(root, platform=platform))
        self.assertEqual(self.seen, [])
        table = headless._load()
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                self.assertIn(provider, self.READS_ON, "a provider without a case")
                for platform in ("linux", "darwin", "win32"):
                    rule = headless._on_platform(table["providers"][provider].get("sandbox_check"), platform)
                    self.assertEqual(bool(rule and rule.get("read")), self.READS_ON[provider] == platform)

    def test_an_unreadable_core_starts_no_session_in_a_step_or_a_check(self):
        root, _, _ = self._core()
        table = headless._load()
        table["providers"]["codex"]["sandbox_check"]["win"] = dict(
            self.rule, read=dict(self.rule["read"], wait_seconds=0.2, retry_seconds=1))
        for mode in (None, headless.CLARIFY_MODE):
            started = []

            def spawn(argv, cwd, env):
                started.append(argv)
                code = 2 if any(part.endswith("fc.exe") for part in argv) else 0
                return self.real_spawn([sys.executable, "-c", "raise SystemExit(%d)" % code], cwd, env)
            with self.subTest(mode=mode), \
                    mock.patch.object(headless.provider_binary, "resolve",
                                      return_value=([WIN_NODE, WIN_SCRIPT], None)), \
                    mock.patch.object(headless.detect, "probe_detail", return_value=(True, "v", None)), \
                    mock.patch.object(headless, "_spawn_process", spawn):
                result = headless.run_command("codex", "layout", [], str(root), lambda event: None,
                                              lambda: False, table=table, platform="win32", timeout=30, mode=mode)
                self.assertIn("cannot read the devteam harness", result["message"])
                self.assertEqual(len(started), 2)
                self.assertTrue(all("sandbox" in argv for argv in started))

    @unittest.skipUnless(os.name == "nt", "fc.exe")
    def test_the_read_program_takes_an_awkward_path_as_it_is(self):
        root, _, _ = self._core()
        self.assertIsNone(self._check(root))
        read = self.seen[1][self.seen[1].index("--") + 1:]
        self.assertEqual(subprocess.run(read, capture_output=True).returncode, 0)
        missing = [part + ".missing" if part.endswith("SKILL.md") else part for part in read]
        self.assertNotEqual(subprocess.run(missing, capture_output=True).returncode, 0)


if __name__ == "__main__":
    unittest.main()
