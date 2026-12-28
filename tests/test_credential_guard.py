"""`scripts/hooks/pre-tool-use/03-credential-guard.sh` — which Bash commands it refuses.

The guard matches command text, so what it must get right is the split between
text that NAMES a credential file and text that READS one. A heredoc body is data:
a session-summary entry mentioning the file in a markdown table, or after a `;`,
was refused as a dump. A command on the line after a heredoc terminator is not
data, and used to pass unseen.
"""

import json
import os
import shutil
import signal
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

from devteam_support import BASH, REPO_ROOT, requires_bash, requires_git_bash

from devteam import providers

GUARD = REPO_ROOT / "scripts" / "hooks" / "pre-tool-use" / "03-credential-guard.sh"
CRED = "credentials.local.json"


def run_guard(command, tool="Bash"):
    payload = json.dumps({"tool_name": tool, "tool_input": {"command": command, "description": "x"}})
    return subprocess.run(["bash", str(GUARD)], input=payload, capture_output=True, text=True)


@requires_bash()
class CredentialGuardTest(unittest.TestCase):
    def assertAllowed(self, command):
        result = run_guard(command)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("BLOCKED", result.stderr)

    def assertRefused(self, command):
        result = run_guard(command)
        self.assertEqual(result.returncode, 2, "expected a refusal for: " + command)

    def test_a_powershell_read_is_refused_and_a_history_read_passes(self):
        path = ".\\.dev-team-agents\\user-data\\" + CRED
        self.assertEqual(run_guard("Get-Content " + path, "PowerShell").returncode, 2)
        result = run_guard("git log -- " + path, "PowerShell")
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_direct_dump_is_refused(self):
        self.assertRefused("cat " + CRED)

    def test_redirect_read_is_refused(self):
        self.assertRefused("python3 - < " + CRED)

    def test_heredoc_body_mentioning_the_file_is_allowed(self):
        self.assertAllowed("cat >> s.md <<'EOF'\n**Done**: " + CRED + " exists\nEOF")

    def test_heredoc_body_with_semicolon_and_verb_word_is_allowed(self):
        self.assertAllowed("cat >> s.md <<'EOF'\nHealth check done; did not read " + CRED + "\nEOF")

    def test_heredoc_body_with_markdown_table_is_allowed(self):
        self.assertAllowed("cat >> s.md <<EOF\n| Credentials | OK (did not open " + CRED + ") |\nEOF")

    def test_prepend_idiom_is_allowed(self):
        self.assertAllowed(
            "{ cat <<'EOF'\n## entry\nCredentials: OK & " + CRED + " not read\nEOF\ncat s.md; } > t && mv t s.md"
        )

    def test_dash_heredoc_with_indented_terminator_is_allowed(self):
        self.assertAllowed("cat <<-EOF > s.md\n\tsee; open " + CRED + "\n\tEOF")

    def test_dump_after_heredoc_terminator_is_refused(self):
        self.assertRefused("cat > s.md <<'EOF'\nhi\nEOF\ncat " + CRED)

    def test_dump_on_a_later_line_is_refused(self):
        self.assertRefused("echo start\ncat " + CRED)

    def test_unterminated_heredoc_keeps_the_text_visible(self):
        self.assertRefused("echo $((1<<2))\ncat " + CRED)

    def test_line_continuation_joins_the_command(self):
        self.assertRefused("cat \\\n  " + CRED)

    def test_escaped_newline_inside_a_string_is_not_a_separator(self):
        self.assertAllowed("printf '%s\\n' 'Credentials OK: " + CRED + " exists' >> s.md")

    def test_search_needle_is_allowed(self):
        self.assertAllowed('grep -n "' + CRED + '" docs/notes.md')

    def test_devteam_cred_is_allowed(self):
        self.assertAllowed("devteam cred import " + CRED + " | sed 's/^/  /'")

    def test_git_history_is_allowed(self):
        self.assertAllowed("git log -- " + CRED)

    def test_git_add_force_is_refused(self):
        self.assertRefused("git add -f " + CRED)

    def test_confirmed_prefix_is_allowed(self):
        self.assertAllowed("DEVTEAM_CRED_READ_CONFIRMED=1 cat " + CRED)


if __name__ == "__main__":
    unittest.main()


@requires_bash()
class IntegrationTokenGuardTest(unittest.TestCase):
    """ADR-0031: an integration token is the CLI's to use, never an agent's to print."""

    def test_reading_an_integration_token_is_refused(self):
        result = run_guard("devteam cred get integration.cloudflare.token")
        self.assertEqual(result.returncode, 2)
        self.assertIn("devteam integration call", result.stderr)
        self.assertNotIn("integration.cloudflare.token", result.stderr)

    def test_reading_another_credential_is_still_allowed(self):
        result = run_guard("devteam cred get deploy.staging.password")
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_the_call_proxy_itself_is_allowed(self):
        result = run_guard("devteam integration call cloudflare GET /zones --json")
        self.assertEqual(result.returncode, 0, result.stderr)


def _with_awk(shim_dir, behaviour):
    """A PATH whose first entry holds an `awk` that exits 1 (or exits 0 and prints nothing); the rest is as it was."""
    shim_dir.mkdir(exist_ok=True)
    awk = shim_dir / "awk"
    awk.write_text("#!/bin/sh\ncat >/dev/null\n" + ("exit 1\n" if behaviour == "fails" else "exit 0\n"))
    awk.chmod(0o755)
    return str(shim_dir) + os.pathsep + os.environ["PATH"]


@requires_bash()
class PrefilterTest(unittest.TestCase):
    """The segments `03` drops before it judges: a refusal survives hundreds of harmless ones.

    There is ONE judge, in bash; awk only drops segments that no rule could act on (and every duplicate but the
    first and last). So each case runs twice, with awk working and with awk failing, and must give the same exit
    code, output and message: a prefilter that changed a verdict would show as a difference between the two.
    """

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.work = self.tmp / "work"
        (self.work / "sub").mkdir(parents=True)
        (self.work / "empty").mkdir()
        (self.work / "credentials.local.json").write_text("{}")
        (self.work / "sub" / "credentials.local.json").write_text("{}")
        (self.work / "plain").mkdir()
        (self.work / "plain" / "notes.txt").write_text("x")
        self.home = self.tmp / "home"
        self.home.mkdir()
        self.env = {"PATH": os.environ["PATH"], "HOME": str(self.home), "TMPDIR": str(self.tmp)}

    def run_one(self, command, path=None, cwd=None, env=None):
        payload = json.dumps({"tool_name": "Bash", "tool_input": {"command": command, "description": "x"}})
        environ = dict(self.env, **(env or {}))
        if path:
            environ["PATH"] = path
        return subprocess.run(["bash", str(GUARD)], input=payload, capture_output=True, text=True,
                              cwd=str(cwd or self.work), env=environ, timeout=120)

    def same_with_and_without_awk(self, command, code, cwd=None, env=None):
        """The result with awk working; the same with awk failing (exit 1)."""
        working = self.run_one(command, cwd=cwd, env=env)
        self.assertEqual(working.returncode, code, working.stderr[-400:])
        path = _with_awk(self.tmp / "awk-fails", "fails")
        broken = self.run_one(command, path=path, cwd=cwd, env=env)
        with self.subTest(awk="fails", command=command[:80]):
            self.assertEqual((broken.returncode, broken.stdout, broken.stderr),
                             (working.returncode, working.stdout, working.stderr))
        return working

    def test_a_refused_segment_among_hundreds_of_harmless_ones_is_refused(self):
        for command in ("echo hi; " * 300 + "cat " + CRED + "; " + "echo bye; " * 300,
                        "echo hi\n" * 400 + "cat " + CRED,
                        "cat " + CRED + "\n" + "echo hi; " * 400,
                        "echo " + "x" * 5000 + "; cat " + CRED):
            result = self.same_with_and_without_awk(command, 2)
            self.assertIn("BLOCKED", result.stderr)

    def test_duplicates_that_mix_a_warning_and_a_refusal_keep_the_refusal_and_its_message(self):
        warn, refuse = "ls " + CRED, "cat " + CRED
        for command in ((warn + "; " + refuse + "; ") * 80,
                        (refuse + "; " + warn + "; ") * 80,
                        warn + "; " + "echo a; " * 50 + refuse,
                        (warn + "; ") * 100 + refuse + "; " + (warn + "; ") * 100):
            result = self.same_with_and_without_awk(command, 2)
            self.assertIn("reads a credential VALUE store", result.stderr)

    def test_duplicate_warnings_keep_their_notice_and_exit_zero(self):
        result = self.same_with_and_without_awk(("ls " + CRED + "; ") * 200, 0)
        self.assertIn("credential-guard: this command touches", result.stdout)

    def test_git_add_force_is_refused_in_every_shape_it_is_refused_in_alone(self):
        for command, cwd, code in (("git add -f " + CRED, None, 2),
                                   ("git add -f sub", None, 2),
                                   ("git add -f sub/", None, 2),
                                   ("git add -f -A", None, 2),
                                   ("git add --force --all", None, 2),
                                   ("git add -f empty", None, 0),
                                   ("git add -f plain", None, 0),
                                   ("git add -f -A", self.work / "empty", 0),
                                   ("git add " + CRED, None, 0)):
            with self.subTest(command=command, cwd=str(cwd)):
                self.same_with_and_without_awk(command, code, cwd=cwd)

    def test_git_add_force_among_other_segments_and_repeated_is_still_refused(self):
        result = self.same_with_and_without_awk("echo a; " * 200 + "git add -f sub; " + "echo b; " * 200, 2)
        self.assertIn("force-adds a credential file", result.stderr)
        self.same_with_and_without_awk("git add -f " + CRED + "; " * 1 + ("git add -f " + CRED + "; ") * 60, 2)
        self.same_with_and_without_awk("git add -f plain; " * 60 + "echo done", 0)

    def test_a_here_document_cut_drops_what_follows_the_marker_and_keeps_what_precedes_it(self):
        for command, code in (("echo hi <<< " + CRED, 0),
                              ("echo hi <<< " + CRED + "; ") * 1 and (("echo hi <<< " + CRED + "; ") * 200, 0),
                              ("cat " + CRED + " <<< x", 2),
                              ("echo a <<x; cat " + CRED, 2),
                              ("cat " + CRED + " <<< x; " + "echo hi <<< " + CRED + "; " * 1 + "echo z; " * 100, 2),
                              ("git add -f " + CRED + " <<< x", 2),
                              ("git add -f x <<< " + CRED, 0)):
            with self.subTest(command=command[:60]):
                self.same_with_and_without_awk(command, code)

    def test_a_custom_devteam_home_is_protected_with_and_without_the_prefilter(self):
        for name in ("custom-home", "custom[1]-home", "weird home"):
            home = self.tmp / name
            # A `[` in the home is a glob class to the guard (it matches `1` here, not itself): spelled that way the
            # path is still protected, and the prefilter is off for this store (a pattern with `[` is not judged).
            written = str(home).replace("[1]", "1")
            secret = "cat {}/data/secrets/token.json".format(written)
            ref = "cat {}/data/credentials/x.json".format(written)
            env = {"DEVTEAM_HOME": str(home)}
            with self.subTest(home=name):
                self.same_with_and_without_awk(secret, 2, env=env)
                self.same_with_and_without_awk("echo hi; " * 200 + secret, 2, env=env)
                self.same_with_and_without_awk(("ls " + written + "/data/secrets; ") * 5 + "echo hi; " * 100, 0, env=env)
                warned = self.same_with_and_without_awk(ref, 0, env=env)
                self.assertIn("credential-guard", warned.stdout)

    def test_a_command_that_names_nothing_protected_is_allowed_whatever_its_size(self):
        self.same_with_and_without_awk("echo hi; " * 500 + "git status", 0)
        self.same_with_and_without_awk("git add -f plain; " * 100, 0)

    def test_the_last_copy_of_a_repeated_refusal_decides_which_message_is_shown(self):
        # Joined with a bare `;`, so the copies are the same text (a space after it would make each copy differ).
        read, force = "cat " + CRED, "git add -f " + CRED
        for command, shown, hidden in ((read + ";" + force + ";" + read, "reads a credential VALUE store", "force-adds"),
                                       (force + ";" + read + ";" + force, "force-adds a credential file", "VALUE store"),
                                       ((read + ";" + force + ";") * 20 + read, "reads a credential VALUE store", "force-adds"),
                                       ((force + ";" + read + ";") * 20 + force, "force-adds a credential file", "VALUE store")):
            with self.subTest(command=command[:70]):
                result = self.same_with_and_without_awk(command, 2)
                self.assertIn(shown, result.stderr)
                self.assertNotIn(hidden, result.stderr)


@requires_bash()
class LongCommandCostTest(unittest.TestCase):
    """A command long enough to have broken the old guard goes through the BODY of `03` in bounded time.

    The commands carry a credential word (so the guard does not stop at its first substring test) and are shaped
    like the two that made the former bash rewrites slow: segments of 990 characters (just under a stream's own
    switch) and lines of two characters, at 130,000 characters. The old code took 7.5 to 34 s on them; the new one
    takes about 1.3 s under load (1.4 s the slowest here). LIMIT_SECONDS is 5: nearly four times that, so a runner
    twice as slow still meets it, and it is under the old code's best case (7.5 s), which a slower machine only
    makes slower. A force-add flood of distinct segments is a known slow case and has no limit here.
    """

    LIMIT_SECONDS = 5.0

    def run_timed(self, command):
        payload = json.dumps({"tool_name": "Bash", "tool_input": {"command": command, "description": "x"}})
        started = time.monotonic()
        result = subprocess.run(["bash", str(GUARD)], input=payload, capture_output=True, text=True, timeout=120)
        return result, time.monotonic() - started

    SHAPES = {
        "990-character segments": lambda tail: ("echo " + "x" * 984 + "; ") * 132 + tail,
        "990-character lines": lambda tail: ("echo " + "x" * 984 + "\n") * 132 + tail,
        "two-character lines": lambda tail: "a\n" * 65000 + tail,
        "two-character segments": lambda tail: "a;" * 65000 + tail,
        "two-character pipes": lambda tail: "a|" * 65000 + tail,
    }

    def test_a_refusal_at_the_end_of_a_long_command_comes_in_time(self):
        for name, shape in self.SHAPES.items():
            with self.subTest(shape=name):
                command = shape("cat " + CRED)
                self.assertGreaterEqual(len(command), 130000 - 100)
                result, took = self.run_timed(command)
                self.assertEqual(result.returncode, 2, result.stderr[-300:])
                self.assertLess(took, self.LIMIT_SECONDS, name)

    def test_an_ordinary_long_command_with_a_credential_word_passes_in_time(self):
        for name, shape in self.SHAPES.items():
            with self.subTest(shape=name):
                result, took = self.run_timed(shape("echo credential"))
                self.assertEqual((result.returncode, result.stdout, result.stderr), (0, "", ""))
                self.assertLess(took, self.LIMIT_SECONDS, name)

    def test_a_refusal_at_the_start_of_a_long_command_comes_in_time(self):
        for name, shape in self.SHAPES.items():
            with self.subTest(shape=name):
                result, took = self.run_timed("cat " + CRED + "; " + shape("true"))
                self.assertEqual(result.returncode, 2, result.stderr[-300:])
                self.assertLess(took, self.LIMIT_SECONDS, name)


#: The PreToolUse payload each provider's install hands the guard for one shell command
#: (docs/providers.md, opencode/plugin/dev-team-agents.ts). One entry per provider in
#: `providers.ALL_PROVIDERS`: the parity test fails when a provider has no case.
PROVIDER_PAYLOADS = {
    "claude": lambda command, cwd: {
        "session_id": "s", "cwd": cwd, "hook_event_name": "PreToolUse", "tool_name": "Bash",
        "tool_input": {"command": command, "description": "x"},
    },
    "opencode": lambda command, cwd: {
        "sessionID": "s", "tool": "bash", "tool_name": "Bash", "tool_input": {"command": command},
        "tool_use_id": "c", "cwd": cwd, "args": {"command": command},
    },
    "codex": lambda command, cwd: {
        "session_id": "s", "turn_id": "t", "cwd": cwd, "hook_event_name": "PreToolUse",
        "tool_name": "Bash", "tool_input": {"command": command}, "tool_use_id": "c",
    },
}

requires_drive_paths = unittest.skipUnless(os.name == "nt", "a drive-style (C:/) PWD exists on Windows only")


def _run_bounded(args, payload, cwd, env, timeout=30):
    """Like `subprocess.run`, but a timeout kills the bash it started, which ends a loop inside bash itself.

    On Windows `taskkill /T` reaches only the tree Windows knows about: a command the script forked can escape
    (docs/wiki/windows/git-bash-children-escape-taskkill.md).
    """
    process = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                               text=True, cwd=str(cwd), env=env, start_new_session=os.name == "posix")
    try:
        out, err = process.communicate(payload, timeout=timeout)
    except subprocess.TimeoutExpired:
        if os.name == "nt":
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(process.pid)], capture_output=True)
        else:
            os.killpg(process.pid, signal.SIGKILL)
        process.communicate(timeout=30)
        raise AssertionError("the guard did not finish within {}s".format(timeout))
    return subprocess.CompletedProcess(args, process.returncode, out, err)


@requires_git_bash()
class WorkingDirectoryWalkTest(unittest.TestCase):
    """The upward walk for `.dev-team-agents/state-dir` ends for every spelling of `$PWD`.

    Git Bash keeps an inherited `C:/...` PWD, and stripping a component from `C:` changes nothing.
    """

    def setUp(self):
        self.tmp = Path(os.path.realpath(tempfile.mkdtemp()))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.work = self.tmp / "project" / "a" / "b"
        self.work.mkdir(parents=True)
        for folder in (self.work, *self.work.parents):
            if (folder / ".dev-team-agents" / "state-dir").exists():
                self.skipTest("a state-dir pointer already sits above the temp directory")

    def environ(self):
        env = {"PATH": os.environ["PATH"], "HOME": str(self.tmp / "home"), "TMPDIR": str(self.tmp)}
        if os.name == "nt":
            env["SYSTEMROOT"] = os.environ["SYSTEMROOT"]
            env["PWD"] = self.work.as_posix()
            kept = _run_bounded([BASH, "-c", 'printf %s "$PWD"'], "", self.work, env).stdout
            self.assertRegex(kept, r"^[A-Za-z]:/", "precondition: bash must keep the drive-style PWD")
        return env

    def run_in_work(self, command, provider="claude"):
        payload = json.dumps(PROVIDER_PAYLOADS[provider](command, str(self.work)), separators=(",", ":"))
        return _run_bounded([BASH, str(GUARD)], payload, self.work, self.environ())

    def point_at_relocated_store(self):
        # The native form, as `devteam bind` writes it (`str(resolved)`): backslashes on Windows.
        store = self.tmp / "relocated" / "data"
        pointer = self.tmp / "project" / ".dev-team-agents" / "state-dir"
        pointer.parent.mkdir()
        pointer.write_text(str(store / "machines" / "m" / "projects" / "p") + "\n", encoding="utf-8")
        return "cat " + (store / "secrets" / "token.json").as_posix()

    @requires_drive_paths
    def test_the_walk_ends_with_a_drive_style_pwd_and_no_pointer(self):
        result = self.run_in_work("echo credential")
        self.assertEqual((result.returncode, result.stderr), (0, ""))

    @requires_drive_paths
    def test_a_drive_style_pwd_finds_the_pointer_bind_writes_and_protects_the_store_it_names(self):
        command = "cat " + (self.tmp / "relocated" / "data" / "secrets" / "token.json").as_posix()
        self.assertEqual(self.run_in_work(command).returncode, 0, "without the pointer the store is unknown")
        result = self.run_in_work(self.point_at_relocated_store())
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("reads a credential VALUE store", result.stderr)

    def test_every_provider_has_a_payload_case(self):
        self.assertEqual(set(PROVIDER_PAYLOADS), set(providers.ALL_PROVIDERS))

    def test_each_provider_payload_ends_and_is_judged(self):
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                allowed = self.run_in_work("echo credential", provider)
                self.assertEqual((allowed.returncode, allowed.stderr), (0, ""))
                refused = self.run_in_work("cat " + CRED, provider)
                self.assertEqual(refused.returncode, 2, refused.stderr)


def _spellings(path):
    """The three ways one Windows path is written: with backslashes, with `/` and as Git Bash's `/c/...`."""
    forward = path.as_posix()
    return {"C:\\": str(path), "C:/": forward, "/c/": "/" + forward[0].lower() + forward[2:]}


@requires_git_bash()
class StorePathSpellingTest(unittest.TestCase):
    """A store path is one place, however it is spelled; on POSIX a backslash stays part of a filename."""

    def setUp(self):
        self.tmp = Path(os.path.realpath(tempfile.mkdtemp()))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.work = self.tmp / "work"
        self.work.mkdir()
        self.home = self.tmp / "home"
        self.home.mkdir()

    def run_one(self, command, provider="claude", cwd=None, **extra):
        cwd = cwd or self.work
        env = {"PATH": os.path.dirname(BASH) + os.pathsep + os.environ["PATH"], "HOME": str(self.home),
               "TMPDIR": str(self.tmp)}
        if os.name == "nt":
            env["SYSTEMROOT"] = os.environ["SYSTEMROOT"]
            # As Git Bash sets it for a real user. A native HOME under %TEMP% would be rewritten to `/tmp/...`.
            env["HOME"] = _spellings(self.home)["/c/"]
        env.update(extra)
        payload = json.dumps(PROVIDER_PAYLOADS[provider](command, str(cwd)), separators=(",", ":"))
        return _run_bounded([BASH, str(GUARD)], payload, cwd, env)

    def assertRefused(self, command, **kwargs):
        with self.subTest(command=command, **kwargs):
            result = self.run_one(command, **kwargs)
            self.assertEqual(result.returncode, 2, result.stderr)
            self.assertIn("reads a credential VALUE store", result.stderr)

    def assertSilent(self, command, **kwargs):
        with self.subTest(command=command, **kwargs):
            result = self.run_one(command, **kwargs)
            self.assertEqual((result.returncode, result.stdout, result.stderr), (0, "", ""))

    def secret(self, store):
        return _spellings(store / "secrets" / "token.json")

    @requires_drive_paths
    def test_every_spelling_of_devteam_home_protects_every_spelling_of_a_command(self):
        for configured in _spellings(self.tmp / "custom").values():
            for written in self.secret(self.tmp / "custom" / "data").values():
                self.assertRefused("cat '{}'".format(written), DEVTEAM_HOME=configured)

    @requires_drive_paths
    def test_every_spelling_of_a_pointer_protects_every_spelling_of_a_command(self):
        store = self.tmp / "relocated" / "data"
        values = _spellings(store / "machines" / "m" / "projects" / "p")
        values["mixed"] = values["C:/"].replace("/machines/", "\\machines/")
        for index, value in enumerate(values.values()):
            project = self.tmp / "project-{}".format(index)
            (project / ".dev-team-agents").mkdir(parents=True)
            (project / ".dev-team-agents" / "state-dir").write_text(value + "\n", encoding="utf-8")
            for written in self.secret(store).values():
                self.assertRefused("cat '{}'".format(written), cwd=project)

    @requires_drive_paths
    def test_the_default_appdata_store_is_protected_however_the_command_names_it(self):
        appdata = self.home / "AppData" / "Roaming"
        store = appdata / "dev-team-agents" / "data"
        tail = "dev-team-agents/data/secrets/token.json"
        native = self.secret(store)["C:\\"]
        commands = ["cat '{}'".format(v) for v in self.secret(store).values()]
        commands += [
            "cat ~/AppData/Roaming/" + tail,
            "cat \"$APPDATA/" + tail + "\"",
            "cat \"${APPDATA}\\" + tail.replace("/", "\\") + "\"",
            "cat \"" + native.replace("\\", "\\\\") + "\"",
            "grep -i token '{}'".format(native),
            "cat \"$APPDATA\"/" + tail,
            "cat \"${APPDATA}\"/" + tail,
            "cat \"$HOME\"/AppData/Roaming/" + tail,
        ]
        for command in commands:
            self.assertRefused(command, APPDATA=str(appdata))

    @requires_drive_paths
    def test_a_trailing_slash_on_home_keeps_the_home_spellings(self):
        appdata = self.home / "AppData" / "Roaming"
        tail = "/AppData/Roaming/dev-team-agents/data/secrets/token.json"
        for extra in ({}, {"APPDATA": str(appdata)}):
            for command in ("cat ~" + tail, "cat $HOME" + tail):
                self.assertRefused(command, HOME=_spellings(self.home)["/c/"] + "/", **extra)

    @requires_drive_paths
    def test_a_doubled_slash_in_a_root_without_a_drive_keeps_matching(self):
        for configured, written in (("/opt//st", "/opt//st"), ("/opt//st", "/opt/st"), ("/opt/st//", "/opt/st//")):
            self.assertRefused("cat {}/data/secrets/token.json".format(written), DEVTEAM_HOME=configured)

    @requires_drive_paths
    def test_an_inherited_ostype_does_not_turn_the_folding_off(self):
        command = "cat '{}'".format(self.secret(self.tmp / "custom" / "data")["C:\\"])
        self.assertRefused(command, OSTYPE="linux-gnu", DEVTEAM_HOME=(self.tmp / "custom").as_posix())

    @requires_drive_paths
    def test_a_unc_store_and_a_long_segment_are_matched(self):
        for written in ("\\\\srv\\share\\st\\data\\secrets\\t", "//srv/share/st/data/secrets/t"):
            self.assertRefused("cat '{}'".format(written), DEVTEAM_HOME="\\\\srv\\share\\st")
        native = self.secret(self.tmp / "custom" / "data")["C:\\"]
        self.assertRefused("cat '{}' '{}'".format(native, "z" * 400), DEVTEAM_HOME=str(self.tmp / "custom"))

    @requires_drive_paths
    def test_a_backslash_pwd_finds_an_ancestor_pointer(self):
        store = self.tmp / "relocated" / "data"
        deep = self.tmp / "project" / "a" / "b"
        deep.mkdir(parents=True)
        (self.tmp / "project" / ".dev-team-agents").mkdir()
        (self.tmp / "project" / ".dev-team-agents" / "state-dir").write_text(
            str(store / "machines" / "m" / "projects" / "p") + "\n", encoding="utf-8")
        env = {"SYSTEMROOT": os.environ["SYSTEMROOT"], "PWD": str(deep)}
        kept = _run_bounded([BASH, "-c", 'printf %s "$PWD"'], "", deep, env).stdout
        self.assertEqual(kept, str(deep), "precondition: bash must keep the backslash PWD")
        self.assertRefused("cat '{}'".format(self.secret(store)["C:/"]), cwd=deep, PWD=str(deep))

    @requires_drive_paths
    def test_every_provider_is_refused_a_native_spelling(self):
        command = "cat '{}'".format(self.secret(self.tmp / "custom" / "data")["C:\\"])
        for provider in providers.ALL_PROVIDERS:
            self.assertRefused(command, provider=provider, DEVTEAM_HOME=(self.tmp / "custom").as_posix())

    @requires_drive_paths
    def test_the_reference_layer_warns_and_does_not_refuse(self):
        reference = str(self.tmp / "custom" / "data" / "credentials" / "x.json")
        result = self.run_one("cat '{}'".format(reference), DEVTEAM_HOME=(self.tmp / "custom").as_posix())
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("credential-guard", result.stdout)

    @requires_drive_paths
    def test_what_does_not_read_a_store_stays_silent(self):
        store = self.tmp / "custom" / "data"
        native = self.secret(store)["C:\\"]
        outside = str(self.tmp / "custom-other" / "data" / "secrets" / "token.json")
        for command in ("cat '{}'".format(outside),
                        "grep -n 'secrets\\\\.d\\+\\\\\\w' notes.txt",
                        "cat '{}'".format(store / "preferences.json"),
                        "cat >> notes.md <<'EOF'\nsee " + native + "\nEOF",
                        "git log -- '{}'".format(native)):
            self.assertSilent(command, DEVTEAM_HOME=str(self.tmp / "custom"))

    @unittest.skipUnless(os.name == "posix", "a backslash cannot be part of a filename on this host")
    def test_on_posix_a_backslash_is_not_a_separator(self):
        store = str(self.tmp / "custom" / "data")
        self.assertRefused("cat '{}/secrets/token.json'".format(store), DEVTEAM_HOME=str(self.tmp / "custom"))
        self.assertSilent("cat '{}\\secrets/token.json'".format(store), DEVTEAM_HOME=str(self.tmp / "custom"))

    @unittest.skipUnless(os.name == "posix", "a backslash cannot be part of a filename on this host")
    def test_on_posix_a_store_root_closed_by_an_escape_still_warns(self):
        for ending in (r"\"", r"\"\"", r"\\/"):
            command = r'bash -c "find \"$HOME/.local/share/dev-team-agents/data' + ending + ' -name credentials"'
            with self.subTest(command=command):
                result = self.run_one(command)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn("credential store's location", result.stdout)
