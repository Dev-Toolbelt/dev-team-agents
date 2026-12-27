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
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

from devteam_support import REPO_ROOT, requires_bash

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
