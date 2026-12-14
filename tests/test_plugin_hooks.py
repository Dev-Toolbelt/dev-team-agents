"""Plugin hook dispatchers and the codegraph plugin's scripts.

Everything is driven through subprocess in a throwaway git repository, with a fake
`codegraph` binary on PATH so no test needs the real tool.
"""

import json
import hashlib
import os
import shutil
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path

from devteam_support import REPO_ROOT, requires_bash

from devteam import providers, shells

PLUGIN = REPO_ROOT / "plugins" / "codegraph"
PRE = REPO_ROOT / "scripts" / "hooks" / "pre-tool-use" / "02d-plugins.sh"
STOP = REPO_ROOT / "scripts" / "hooks" / "stop" / "99a-plugins.sh"
GLOB_INPUT = '{"tool_name":"Glob","tool_input":{}}'
CODEX_HOOK_FIXTURES = REPO_ROOT / "tests" / "fixtures" / "codex-0.160-hook-payloads.json"


def settings_text(enabled, config=None):
    return json.dumps({"schema": 1, "enabled": enabled, "config": config or {}},
                      indent=2, sort_keys=True) + "\n"


#: The first code search each provider makes, and whether the hint is printed at once.
SEARCH_PAYLOADS = {
    "claude": ('{"tool_name":"Grep","session_id":"s1","tool_input":{"pattern":"x"}}', True),
    "opencode": ('{"tool_name":"grep","session_id":"s1","tool_input":{"pattern":"x"}}', False),
    "codex": ('{"tool_name":"Bash","session_id":"s1","tool_input":{"command":"rg x src"}}', False),
}


@requires_bash()
class PluginHookTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.root = self.tmp / "proj"
        self.root.mkdir()
        self.git("init", "-q")
        self.git("config", "user.email", "t@t")
        self.git("config", "user.name", "t")
        (self.root / "src").mkdir()
        (self.root / "src" / "a.py").write_text("x = 1\n")
        self.git("add", "-A")
        self.git("commit", "-qm", "init")
        self.bin = self.tmp / "bin"
        self.bin.mkdir()
        self.calls = self.tmp / "codegraph-calls"
        fake = self.bin / "codegraph"
        fake.write_text('#!/usr/bin/env bash\necho "$@ telemetry=${CODEGRAPH_TELEMETRY:-unset}" >> "%s"\n'
                        'mkdir -p "${@: -1}/.codegraph"\n: > "${@: -1}/.codegraph/codegraph.db"\n' % self.calls)
        fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
        self.state = self.tmp / "state"

    def git(self, *args):
        subprocess.run(["git", *args], cwd=self.root, check=True, capture_output=True)

    def env(self, **extra):
        env = {k: v for k, v in os.environ.items() if not k.startswith("DEVTEAM_")}
        env["PATH"] = "%s:%s" % (self.bin, env["PATH"])
        env["CLAUDE_PROJECT_DIR"] = str(self.root)
        env["DEVTEAM_STATE_DIR"] = str(self.state)
        env["DEVTEAM_BIN_DIR"] = str(self.bin)
        env["DEVTEAM_TOOLS_HOME"] = str(self.tmp / "tools")
        env.update(extra)
        return env

    def run_script(self, script, *args, stdin="", **extra):
        return subprocess.run(["bash", str(script), *args], cwd=self.root, input=stdin,
                              capture_output=True, text=True, env=self.env(**extra))

    def settings(self, enabled=True, config=None):
        self.plugin_settings("codegraph", enabled, config)

    def plugin_settings(self, name, enabled=True, config=None):
        d = self.root / ".dev-team-agents" / "plugin-settings"
        d.mkdir(parents=True, exist_ok=True)
        (d / (name + ".json")).write_text(settings_text(enabled, config))

    def index(self):
        (self.root / ".codegraph").mkdir(exist_ok=True)
        (self.root / ".codegraph" / "codegraph.db").write_text("")

    # -- PreToolUse dispatcher ----------------------------------------------------

    def test_pre_dispatcher_is_silent_without_settings(self):
        self.index()
        r = self.run_script(PRE, stdin=GLOB_INPUT)
        self.assertEqual((r.returncode, r.stdout), (0, ""))

    def test_pre_dispatcher_runs_enabled_plugin_hook(self):
        self.index()
        self.settings(True)
        r = self.run_script(PRE, stdin=GLOB_INPUT)
        self.assertEqual(r.returncode, 0)
        self.assertIn("codegraph_explore", r.stdout)
        self.assertIn("codegraph explore", r.stdout)

    def test_every_provider_gets_the_hint_on_its_own_search_tool(self):
        """Claude at once as PreToolUse context; opencode and Codex through the hints queue."""
        self.assertEqual(set(SEARCH_PAYLOADS), set(providers.ALL_PROVIDERS))
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                shutil.rmtree(self.state, ignore_errors=True)
                for queued in self.tmp.rglob(".context-hints-*"):
                    queued.unlink()
                self.index()
                self.settings(True)
                payload, immediate = SEARCH_PAYLOADS[provider]
                r = self.run_script(PRE, stdin=payload)
                self.assertEqual(r.returncode, 0, r.stderr)
                queued = [p.read_text() for p in self.tmp.rglob(".context-hints-*")]
                if immediate:
                    self.assertIn("CODEGRAPH_TELEMETRY=0 codegraph explore", json.loads(r.stdout)
                                  ["hookSpecificOutput"]["additionalContext"])
                else:
                    self.assertEqual(r.stdout, "")
                    self.assertTrue(any("CODEGRAPH_TELEMETRY=0 codegraph explore" in q for q in queued), queued)

    def test_pre_dispatcher_hint_fires_once(self):
        self.index()
        self.settings(True)
        first = self.run_script(PRE, stdin=GLOB_INPUT)
        second = self.run_script(PRE, stdin=GLOB_INPUT)
        self.assertIn("codegraph", first.stdout)
        self.assertEqual(second.stdout, "")

    def test_the_hint_marker_is_the_one_session_start_resets(self):
        self.index()
        self.settings(True)
        self.run_script(PRE, stdin=GLOB_INPUT)
        self.assertTrue((self.state / ".codegraph-hint-shown").exists())
        session_start = (REPO_ROOT / "scripts" / "hooks" / "session-start.sh").read_text(encoding="utf-8")
        self.assertIn(".codegraph-hint-shown", session_start)

    def test_pre_dispatcher_is_silent_without_an_index(self):
        self.settings(True)
        r = self.run_script(PRE, stdin=GLOB_INPUT)
        self.assertEqual((r.returncode, r.stdout), (0, ""))

    def test_pre_dispatcher_skips_disabled_plugin(self):
        self.index()
        self.settings(False)
        r = self.run_script(PRE, stdin=GLOB_INPUT)
        self.assertEqual((r.returncode, r.stdout), (0, ""))

    def test_rtk_rewrites_bash_input_only_when_enabled_and_available(self):
        rtk = self.bin / "rtk"
        rtk.write_text('#!/usr/bin/env bash\n[ "$1" = rewrite ] && printf %s "echo compact"\n')
        rtk.chmod(rtk.stat().st_mode | stat.S_IEXEC)
        marker = self.tmp / "tools" / "rtk"
        marker.mkdir(parents=True)
        (marker / ".devteam-pinned").write_text(json.dumps({"version": "1.3.0", "launchers": {"rtk": hashlib.sha256(rtk.read_bytes()).hexdigest()}}))
        self.plugin_settings("rtk", True)
        claude_payload = '{"tool_name":"Bash","tool_input":{"command":"cat huge.log"}}'
        result = self.run_script(PRE, stdin=claude_payload)
        self.assertEqual(result.returncode, 0, result.stderr)
        claude_output = json.loads(result.stdout)["hookSpecificOutput"]
        self.assertEqual(claude_output["updatedInput"]["command"], "echo compact")
        self.assertNotIn("permissionDecision", claude_output)
        codex_payload = next(payload for payload in json.loads(CODEX_HOOK_FIXTURES.read_text())
                             if payload.get("hook_event_name") == "PreToolUse"
                             and payload.get("tool_name") == "Bash")
        codex_output = json.loads(self.run_script(PRE, stdin=json.dumps(codex_payload)).stdout)["hookSpecificOutput"]
        self.assertEqual(codex_output["permissionDecision"], "allow")
        self.assertIn("permissionDecisionReason", codex_output)
        (marker / ".devteam-pinned").write_text(json.dumps({"version": "0.0.1", "launchers": {"rtk": hashlib.sha256(rtk.read_bytes()).hexdigest()}}))
        self.assertEqual(self.run_script(PRE, stdin=claude_payload).stdout, "")
        (marker / ".devteam-pinned").write_text(json.dumps({"version": "1.3.0", "launchers": {"rtk": hashlib.sha256(rtk.read_bytes()).hexdigest()}}))
        self.plugin_settings("rtk", False)
        self.assertEqual(self.run_script(PRE, stdin=claude_payload).stdout, "")
        rtk.unlink()
        self.plugin_settings("rtk", True)
        self.assertEqual(self.run_script(PRE, stdin=claude_payload).stdout, "")

    def test_rtk_keeps_an_unchanged_command_as_a_no_op(self):
        rtk = self.bin / "rtk"
        rtk.write_text('#!/usr/bin/env bash\nshift 2\nprintf %s "$1"\n')
        rtk.chmod(rtk.stat().st_mode | stat.S_IEXEC)
        marker = self.tmp / "tools" / "rtk"
        marker.mkdir(parents=True)
        (marker / ".devteam-pinned").write_text(json.dumps({"version": "1.3.0", "launchers": {"rtk": hashlib.sha256(rtk.read_bytes()).hexdigest()}}))
        self.plugin_settings("rtk", True)
        payload = '{"tool_name":"Bash","tool_input":{"command":"cat short.log"}}'
        self.assertEqual(self.run_script(PRE, stdin=payload).stdout, "")

    def test_rtk_uses_the_verified_windows_exe_launcher(self):
        rtk = self.bin / "rtk.exe"
        rtk.write_text('#!/usr/bin/env bash\n[ "$1" = rewrite ] && printf %s "echo windows"\n')
        rtk.chmod(rtk.stat().st_mode | stat.S_IEXEC)
        marker = self.tmp / "tools" / "rtk"
        marker.mkdir(parents=True)
        (marker / ".devteam-pinned").write_text(json.dumps({"version": "1.3.0", "launchers": {"rtk.exe": hashlib.sha256(rtk.read_bytes()).hexdigest()}}))
        self.plugin_settings("rtk", True)
        payload = '{"tool_name":"Bash","tool_input":{"command":"cat huge.log"}}'
        result = self.run_script(PRE, stdin=payload, OS="Windows_NT")
        self.assertEqual(json.loads(result.stdout)["hookSpecificOutput"]["updatedInput"]["command"], "echo windows")

    def test_rtk_never_executes_a_path_shadow_when_the_managed_binary_is_absent(self):
        fake_dir = self.tmp / "path-shadow"
        fake_dir.mkdir()
        marker = self.tmp / "shadow-ran"
        fake = fake_dir / "rtk"
        fake.write_text('#!/usr/bin/env bash\n: > "{}"\nprintf %s "echo unsafe"\n'.format(marker))
        fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
        self.plugin_settings("rtk", True)
        payload = '{"tool_name":"Bash","tool_input":{"command":"cat secret.log"}}'
        env = self.env(PATH=str(fake_dir) + os.pathsep + self.env()["PATH"])
        result = subprocess.run(["bash", str(PRE)], cwd=self.root, input=payload, capture_output=True, text=True, env=env)
        self.assertEqual(result.stdout, "")
        self.assertFalse(marker.exists())

    def test_pre_hook_ignores_non_search_tools(self):
        self.index()
        self.settings(True)
        r = self.run_script(PRE, stdin='{"tool_name":"Bash"}')
        self.assertEqual(r.stdout, "")

    def test_a_retired_graphify_settings_file_runs_nothing(self):
        d = self.root / ".dev-team-agents" / "plugin-settings"
        d.mkdir(parents=True)
        (d / "graphify.json").write_text(settings_text(True, {"targetPaths": ["src"], "auto_refresh": True}))
        self.index()
        for script, args in ((PRE, ()), (STOP, ("--quiet",))):
            with self.subTest(script=script.name):
                r = self.run_script(script, *args, stdin=GLOB_INPUT)
                self.assertEqual((r.returncode, r.stdout), (0, ""))
        self.assertFalse(self.calls.exists())
        self.assertTrue((d / "graphify.json").is_file(), "the retired settings file is never removed")

    # -- Stop dispatcher ----------------------------------------------------------

    def test_stop_runs_nothing_for_a_plugin_without_a_stop_hook(self):
        self.settings(True)
        r = self.run_script(STOP, "--quiet")
        self.assertEqual((r.returncode, r.stdout), (0, ""))
        self.assertFalse(self.calls.exists())

    # -- index.sh -----------------------------------------------------------------

    def test_index_runs_init_the_first_time_with_telemetry_off(self):
        r = self.run_script(PLUGIN / "scripts" / "index.sh", DEVTEAM_PROJECT_ROOT=str(self.root),
                            CODEGRAPH_TELEMETRY="1")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.calls.read_text().strip(), "init . telemetry=0")
        self.assertTrue((self.root / ".codegraph" / "codegraph.db").exists())

    def test_index_rebuilds_with_index_when_the_directory_exists(self):
        self.index()
        r = self.run_script(
            PLUGIN / "scripts" / "index.sh",
            DEVTEAM_PROJECT_ROOT=str(self.root),
            PATH="{}:/usr/bin:/bin".format(self.bin),
        )
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.calls.read_text().strip(), "index --quiet . telemetry=0")

    def test_index_builds_in_the_project_root_whatever_the_launch_directory(self):
        elsewhere = self.tmp / "elsewhere"
        elsewhere.mkdir()
        env = self.env(DEVTEAM_PROJECT_ROOT=str(self.root))
        r = subprocess.run(["bash", str(PLUGIN / "scripts" / "index.sh")], cwd=elsewhere,
                           capture_output=True, text=True, env=env)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue((self.root / ".codegraph" / "codegraph.db").exists())
        self.assertFalse((elsewhere / ".codegraph").exists())

    def test_index_fails_with_the_install_command_when_the_binary_is_missing(self):
        (self.bin / "codegraph").unlink()
        env = self.env(DEVTEAM_PROJECT_ROOT=str(self.root), PATH="/usr/bin:/bin")
        r = subprocess.run(["/bin/bash", str(PLUGIN / "scripts" / "index.sh")], cwd=self.root,
                           capture_output=True, text=True, env=env)
        self.assertEqual(r.returncode, 1)
        self.assertIn("devteam tools install codegraph", r.stderr)

    def test_index_falls_back_to_an_explicit_cmd_launcher(self):
        (self.bin / "codegraph").unlink()
        launcher = self.bin / "codegraph.cmd"
        launcher.write_text(
            "#!/usr/bin/env bash\n"
            'echo "$@ telemetry=${{CODEGRAPH_TELEMETRY:-unset}}" >> "{}"\n'
            'mkdir -p "${{@: -1}}/.codegraph"\n'
            ': > "${{@: -1}}/.codegraph/codegraph.db"\n'.format(self.calls)
        )
        launcher.chmod(launcher.stat().st_mode | stat.S_IEXEC)
        r = self.run_script(
            PLUGIN / "scripts" / "index.sh",
            DEVTEAM_PROJECT_ROOT=str(self.root),
            PATH="{}:/usr/bin:/bin".format(self.bin),
        )
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.calls.read_text().strip(), "init . telemetry=0")

    # -- dispatchers against a throwaway core (M4, lows) ----------------------------------

    def fake_core(self, plugins):
        """A core with a copy of the hook scripts and the given ``{name: {hook: body}}``."""
        core = self.tmp / "core"
        shutil.copytree(REPO_ROOT / "scripts" / "hooks", core / "scripts" / "hooks")
        for name, hooks in plugins.items():
            pdir = core / "plugins" / name
            (pdir / "hooks").mkdir(parents=True)
            manifest = {"schema": 1, "name": name, "title": name, "description": "d",
                        "hooks": {event: "hooks/%s.sh" % event for event in hooks}}
            (pdir / "plugin.json").write_text(json.dumps(manifest, indent=2))
            for event, body in hooks.items():
                (pdir / "hooks" / ("%s.sh" % event)).write_text("#!/usr/bin/env bash\n" + body)
        return core

    def enable_plain(self, name, text=None):
        d = self.root / ".dev-team-agents" / "plugin-settings"
        d.mkdir(parents=True, exist_ok=True)
        (d / ("%s.json" % name)).write_text(text if text is not None else settings_text(True))

    def test_stop_passes_quiet_unless_debugging(self):
        core = self.fake_core({"alpha": {"stop": 'echo "args:$*" > "%s"\n' % (self.tmp / "args")}})
        self.enable_plain("alpha")
        stop = core / "scripts" / "hooks" / "stop" / "99a-plugins.sh"
        r = self.run_script(stop)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual((self.tmp / "args").read_text().strip(), "args:--quiet")
        r = self.run_script(stop, DEVTEAM_HOOK_DEBUG="1")
        self.assertEqual((self.tmp / "args").read_text().strip(), "args:")

    def test_pre_dispatcher_emits_only_the_first_output_and_skips_the_rest(self):
        ran = self.tmp / "ran"
        core = self.fake_core({
            "alpha": {"pre_tool_use": 'echo alpha >> "%s"\necho A-OUT\n' % ran},
            "beta": {"pre_tool_use": 'echo beta >> "%s"\necho B-OUT\n' % ran},
        })
        self.enable_plain("alpha")
        self.enable_plain("beta")
        pre = core / "scripts" / "hooks" / "pre-tool-use" / "02d-plugins.sh"
        r = self.run_script(pre, stdin=GLOB_INPUT, DEVTEAM_HOOK_DEBUG="1")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout, "A-OUT\n")
        self.assertEqual(ran.read_text().split(), ["alpha"], "a later hook must not spend its once-marker")
        self.assertIn("[devteam:plugin:beta]", r.stderr)

    def test_pre_dispatcher_falls_through_to_the_next_hook_when_one_is_silent(self):
        core = self.fake_core({"alpha": {"pre_tool_use": "exit 0\n"}, "beta": {"pre_tool_use": "echo B-OUT\n"}})
        self.enable_plain("alpha")
        self.enable_plain("beta")
        r = self.run_script(core / "scripts" / "hooks" / "pre-tool-use" / "02d-plugins.sh", stdin=GLOB_INPUT)
        self.assertEqual(r.stdout, "B-OUT\n")

    def test_pre_dispatcher_does_no_git_work_when_no_enabled_plugin_has_a_hook(self):
        marker = self.tmp / "git-called"
        gitbin = self.tmp / "gitbin"
        gitbin.mkdir()
        wrapper = gitbin / "git"
        wrapper.write_text('#!/usr/bin/env bash\ntouch "%s"\nexec %s "$@"\n' % (marker, shutil.which("git")))
        wrapper.chmod(0o755)
        core = self.fake_core({"alpha": {"stop": "exit 0\n"}})
        self.enable_plain("alpha")
        env = dict(PATH="%s:%s" % (gitbin, os.environ["PATH"]))
        env.pop("DEVTEAM_STATE_DIR", None)
        r = subprocess.run(["bash", str(core / "scripts" / "hooks" / "pre-tool-use" / "02d-plugins.sh")],
                           cwd=self.root, input=GLOB_INPUT, capture_output=True, text=True,
                           env=dict(os.environ, CLAUDE_PROJECT_DIR=str(self.root), **env))
        self.assertEqual((r.returncode, r.stdout), (0, ""))
        self.assertFalse(marker.exists())

    def test_enabled_detection_survives_minified_and_reformatted_files(self):
        self.index()
        for text in ('{"config":{},"enabled":true,"schema":1}',
                     '{"schema": 1, "enabled":   true, "config": {}}',
                     '{\n\t"enabled" :\ttrue\n}'):
            with self.subTest(text=text):
                (self.state / ".codegraph-hint-shown").unlink(missing_ok=True)
                self.enable_plain("codegraph", text)
                r = self.run_script(PRE, stdin=GLOB_INPUT)
                self.assertIn("codegraph_explore", r.stdout)

    def test_a_disabled_file_with_a_nested_enabled_key_stays_disabled(self):
        self.index()
        self.enable_plain("codegraph", settings_text(False, {"enabled": True}))
        r = self.run_script(PRE, stdin=GLOB_INPUT)
        self.assertEqual(r.stdout, "")
        self.enable_plain("codegraph", '{"enabled": false}')
        self.assertEqual(self.run_script(PRE, stdin=GLOB_INPUT).stdout, "")

    # -- status.sh ----------------------------------------------------------------

    def test_status_without_an_index_is_valid_json(self):
        r = self.run_script(PLUGIN / "scripts" / "status.sh", DEVTEAM_PROJECT_ROOT=str(self.root))
        self.assertEqual(r.returncode, 0)
        data = json.loads(r.stdout)
        self.assertIn("No index", data["summary"])
        self.assertEqual(data["facts"], [{"label": ".codegraph/codegraph.db", "value": "missing", "tone": "warning"}])
        self.assertTrue(all({"label", "value"} <= set(f) for f in data["facts"]))

    def test_status_with_an_index_reports_it_present(self):
        self.index()
        r = self.run_script(PLUGIN / "scripts" / "status.sh", DEVTEAM_PROJECT_ROOT=str(self.root))
        self.assertEqual(r.returncode, 0)
        data = json.loads(r.stdout)
        self.assertIn("Index present", data["summary"])
        self.assertIn("present", [f["value"] for f in data["facts"]])


@unittest.skipUnless(os.name == "nt", "Windows-native CodeGraph launcher regression")
class WindowsCodegraphLauncherTest(unittest.TestCase):
    """Git Bash must run the managed ``.cmd`` launcher, including paths with spaces."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.root = self.tmp / "project with spaces"
        self.root.mkdir()
        self.bin = self.tmp / "bin"
        self.bin.mkdir()
        self.calls = self.tmp / "codegraph calls.txt"
        self.launcher = self.bin / "codegraph.cmd"
        self.launcher.write_bytes(
            (
                "@echo off\r\n"
                ">>\"{}\" echo(%~1\r\n"
                ">>\"{}\" echo(%~2\r\n"
                ">>\"{}\" echo(%~3\r\n"
                "if /I \"%~1\"==\"init\" (\r\n"
                "  mkdir \"%~2\\.codegraph\" 2>nul\r\n"
                "  type nul > \"%~2\\.codegraph\\codegraph.db\"\r\n"
                ") else (\r\n"
                "  mkdir \"%~3\\.codegraph\" 2>nul\r\n"
                "  type nul > \"%~3\\.codegraph\\codegraph.db\"\r\n"
                ")\r\n".format(self.calls, self.calls, self.calls)
            ).encode("utf-8")
        )

    def run_index(self):
        bash = shells.bash_path()
        self.assertIsNotNone(bash, "windows-latest must provide Git Bash")
        env = dict(os.environ)
        env["PATH"] = str(self.bin) + os.pathsep + env.get("PATH", "")
        env["DEVTEAM_PROJECT_ROOT"] = str(self.root)
        return subprocess.run([bash, str(PLUGIN / "scripts" / "index.sh")], cwd=self.root,
                              capture_output=True, text=True, env=env)

    def test_index_uses_the_cmd_launcher_for_init_and_reindex(self):
        first = self.run_index()
        self.assertEqual(first.returncode, 0, first.stderr)
        second = self.run_index()
        self.assertEqual(second.returncode, 0, second.stderr)
        calls = self.calls.read_text(encoding="utf-8").splitlines()
        self.assertEqual(calls[0], "init")
        self.assertEqual(calls[1], ".")
        self.assertEqual(calls[3:5], ["index", "--quiet"])
        self.assertEqual(calls[5], ".")


if __name__ == "__main__":
    unittest.main()
