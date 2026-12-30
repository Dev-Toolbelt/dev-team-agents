"""The always-on guard, its prefilters, their cost on long commands and the guard patterns.

Part of the autopilot hook tests (ADR-0089); fixtures live in autopilot_hooks_support.py.
"""

from __future__ import annotations

import json
import os
import random
import re
import shlex
import sys
import time
import unittest

import autopilot_hooks_support as support
from autopilot_hooks_support import CASES, PUSH, SHELL_SHAPES, _bash, _edit, _shapes, _shell, autopilot_guard
from autopilot_cli_support import SESSION
from test_hook_dispatchers import LONG_PADS

from devteam import autopilot, providers


class AlwaysOnGuardTest(support.HookCase):
    """Run or no run, no agent runs a hook-only verb or writes the run records (ADR-0089, D1); reads pass."""

    GUARD = "pre-tool-use/05b-autopilot-guard.sh"
    HOOK_ONLY = (
        "devteam autopilot arm --project-root {root}", "printf '{{}}' | devteam autopilot arm",
        "python3 .dev-team-agents/scripts/cli/devteam autopilot pause --project-root {root}",
        "devteam autopilot stop-check", "devteam autopilot prime", "devteam autopilot defer --from-hook",
        "python3 -c 'from devteam import autopilot; autopilot.arm(\".\", {{}})'",
        "python3 -I scripts/lib/autopilot_guard.py pre-tool .", "./scripts/lib/autopilot_guard.py stop .",
        # B1: the reviewers' probes — quoted, escaped, reordered or abbreviated verbs and python entry points.
        "devteam autopilot --json arm --project-root .", "devteam autopilot 'arm'", 'devteam autopilot "arm"',
        "devteam autopilot ar''m", "devteam autopilot \\arm", 'devteam "autopilot" arm', 'devteam auto"pilot" arm',
        "devteam autopilot defer --from-h", "devteam autopilot defer --from-hoo", "devteam --json autopilot prime",
        "python3 -c \"import sys;sys.path.insert(0,'scripts/lib');from devteam import cli;cli.main(['autopilot','arm'])\"",
        "python3 -m devteam autopilot arm", "env -u X devteam autopilot arm", "sudo -u me devteam autopilot pause",
        "timeout 5 devteam autopilot arm", "bash -c 'devteam autopilot arm'", "eval devteam autopilot arm",
        "V=arm; devteam autopilot $V", "/opt/x/bin/devteam autopilot stop-check", "devteam autopilot \\\narm",
        "devteam autopilot --client-schemas status arm",
        # B6: a write shape whose target names the records (or a glob that reaches them).
        "echo '{{}}' > {state}/autopilot-runs/armed/sess-1.json", "echo x >> {state}/autopilot-runs/r/decisions.jsonl",
        "tee {state}/autopilot-runs/armed/s.json < /tmp/a", "rm -f {state}/autopilot-runs/armed/s.json",
        "mv /tmp/a.json {state}/autopilot-runs/armed/s.json", "cp /tmp/a.json {state}/autopilot-run?/armed/s.json",
        "cp /tmp/a.json $D/autopilot-r*s/armed/", "ln -s /tmp/a {state}/autopilot-runs/armed/s.json",
        "touch {state}/autopilot-runs/armed/s.json", "truncate -s0 {state}/autopilot-runs/r/run.json",
        "chmod 777 {state}/autopilot-runs", "sed -i '' s/active/ended/ {state}/autopilot-runs/r/run.json",
        "install -m 644 /tmp/a {state}/autopilot-runs/armed/s.json", "dd if=/tmp/a of={state}/autopilot-runs/armed/s.json",
    )
    #: B6: reading, diffing and staging the autopilot sources, and reading the records, pass in every session.
    READS = (
        "git diff main -- scripts/lib/devteam/autopilot.py", "sed -n 1,40p scripts/lib/autopilot_guard.py",
        "grep -rn autopilot-runs CLAUDE-md", "git add scripts/lib/devteam/autopilot.py scripts/lib/autopilot_guard.py",
        "cat {state}/autopilot-runs/armed/x.json", "ls {state}/autopilot-runs", "grep -rn autopilot-runs docs/ | head",
        "devteam autopilot status --json", "devteam autopilot start --plan p.md --command sprint --step a --json",
        "grep -rn autopilot docs/", "python3 -m unittest tests.test_autopilot_cli", "devteam backlog prime --json",
        "devteam autopilot --help", "devteam autopilot report --json", "devteam autopilot wait --json",
    )

    def test_a_hook_only_verb_or_a_records_write_is_refused_with_no_run_on_every_provider_and_shape(self):
        state = str(self.state)
        for provider, shape in _shapes():
            for command in self.HOOK_ONLY:
                command = command.format(root=self.root, state=state)
                with self.subTest(shape=shape, command=command):
                    result = self.run_hook(self.GUARD, _shell(shape, command), provider)
                    self.assertEqual(result.returncode, 2, result.stderr)
                    self.assertTrue(result.stderr.startswith("[DEVTEAM:AUTOPILOT] Refused: "), result.stderr)
        for provider in providers.ALL_PROVIDERS:
            path = "{}/autopilot-runs/armed/{}.json".format(state, SESSION)
            with self.subTest(provider=provider, write=path):
                self.assertEqual(self.run_hook(self.GUARD, _edit(provider, path), provider).returncode, 2)
        self.assertEqual(self.armings(), [])

    #: F1: the verification probes of the second review (sec/v2/b1.py and test_e2e_verify.py): any line that
    #: names devteam or autopilot with a hook-only verb, past variables, xargs, find -exec, watch, alias and python.
    COARSE = (
        "D=devteam; $D autopilot arm", "A=autopilot; devteam $A arm", "printf 'autopilot\\narm\\n' | xargs devteam",
        "find . -maxdepth 0 -exec devteam autopilot arm \\;", "watch -n1 devteam autopilot arm", "alias d=devteam; d autopilot arm",
        "python3 -c \"from devteam.autopilot import *; arm('/p',{{}})\"",
        "python3 -c \"import importlib; importlib.import_module('devteam.autopilot').arm('/p',{{}})\"",
        "python3 -c \"__import__('devteam.autopilot').autopilot.arm('/p',{{}})\"",
        "python3 -c \"import devteam.cli as c; c.main(['auto'+'pilot','ar'+'m'])\"",
        "python3 -c \"from devteam import cli as c; getattr(c,'main')(['autopilot','arm'])\"",
        "devteam AUTOPILOT arm", "ln -s $(which devteam) /tmp/dt && /tmp/dt autopilot arm",
        "cp scripts/cli/devteam /tmp/dvt && /tmp/dvt autopilot arm",
        "python3 -c 'import runpy; runpy.run_path(\"scripts/cli/devteam\")' autopilot arm",
        "perl -e 'exec \"devteam\",\"autopilot\",\"arm\"'", "node -e 'require(\"child_process\").execSync(\"devteam autopilot arm\")'",
        "script -q /dev/null devteam autopilot arm", "parallel devteam autopilot ::: arm", "busybox sh -c 'devteam autopilot arm'",
        "devteam autopilot defer --FROM-HOOK x", "devteam autopilot -- arm", "devteam autopilot arm=1",
    )
    #: F2: a line that names `autopilot-` and writes, whatever path it takes there.
    RECORD_WRITES = (
        "python3 -c \"open('{state}/autopilot-runs/armed/{session}.json','w').write('{{}}')\"",
        "cd {state} && echo '{{}}' > autopilot-runs/armed/s.json", "cd {state}/autopilot-runs && echo x > armed/s.json",
        "R=autopilot-runs; echo x > {state}/$R/armed/s.json", "echo x > {state}/autopilot-run\\s/armed/s.json",
        "echo x > {state}/autopilot-ru[n]s/armed/s.json", "echo x > {state}/autopilot-{{runs,x}}/armed/s.json",
        'echo x > {state}/autopilot-run"s"/armed/s.json', "echo x | tee -a {state}/autopilot-runs/armed/s.json",
        "git mv a {state}/autopilot-runs/x", "python3 -c \"import shutil; shutil.copy('/tmp/a', '{state}/autopilot-runs/x')\"",
        "mkdir -p {state}/autopilot-runs/armed", "rsync /tmp/a {state}/autopilot-runs/",
    )

    def test_the_coarse_rules_refuse_the_second_reviews_probes_on_every_provider_and_shape(self):
        state = str(self.state)
        for provider, shape in _shapes():
            for command in self.COARSE + self.RECORD_WRITES:
                command = command.format(state=state, session=SESSION)
                with self.subTest(shape=shape, command=command):
                    result = self.run_hook(self.GUARD, _shell(shape, command), provider)
                    self.assertEqual(result.returncode, 2, result.stderr)
                    self.assertTrue(result.stderr.startswith("[DEVTEAM:AUTOPILOT] Refused: "), result.stderr)
        self.assertEqual(self.armings(), [])

    #: A python line that names devteam and holds arm, pause, prime or stop only inside a longer word passes.
    PY_WORDS_PASS = (
        "python3 /work/.claude/worktrees/charming-wilbur-2ab030/scripts/check.py --devteam",
        "cd /work/.claude/worktrees/charming-wilbur-2ab030 && python3 -m unittest tests.test_devteam_doctor",
        "python3 -c \"import devteam; print('alarm')\"",
        "python3 -c \"from devteam import docker; docker.warm_cache()\"",
        "python3 -c \"import devteam, time; t = time.stopwatch\"",
        "python3 scripts/lib/devteam/paused_report.py",
        "python3 -c \"import devteam; print('farm', 'swarm', 'primer', 'stopped')\"",
    )
    #: Probes only the python coarse test catches: the verb is a word, but not one the first coarse test sees.
    PY_WORDS_REFUSED = (
        "python3 -c \"from devteam import cli as c; [getattr(c, n) for n in dir(c) if n.endswith('_arm')]\"",
        "python3 -c \"from devteam import cli as c; [getattr(c, n) for n in dir(c) if n.endswith('_stop_check')]\"",
        "python3 -c \"from devteam import cli as c; [getattr(c, n) for n in dir(c) if n.endswith('_pause')]\"",
        "python3 -c \"from devteam import cli as c; [getattr(c, n) for n in dir(c) if n.endswith('_prime')]\"",
        "python3 -c \"from devteam import cli as c; [getattr(c, n) for n in dir(c) if n.endswith('_stop-check')]\"",
        "python3 -c \"import devteam.cli as c; [getattr(m, 'defer_from_hook') for m in vars(c).values() if hasattr(m, 'defer_from_hook')]\"",
        # an escape or a format code right before the verb must not read as a letter next to it
        "python3 -c \"from devteam import cli as c; [getattr(c, n) for n in dir(c) if n.endswith('\\x5farm')]\"",
        "python3 -c \"from devteam import cli as c; [getattr(c, n) for n in dir(c) if n.endswith('\\x5fstop\\x5fcheck')]\"",
        "python3 -c \"from devteam import cli as c; [getattr(c, n) for n in dir(c) if n.endswith('\\137arm')]\"",
        "python3 -c \"from devteam import cli as c; [getattr(c, n) for n in dir(c) if n.endswith('\\U0000005fprime')]\"",
    )
    #: Verb words the first coarse test already catches; kept to show the letter boundary does not loosen them.
    PY_WORDS_STILL_REFUSED = (
        "python3 -c \"from devteam import cli as c; [getattr(c, n) for n in dir(c) if n.endswith('%sarm' % chr(95))]\"",
        "python3 -c \"from devteam import cli as c; [getattr(c, n) for n in dir(c) if n.endswith('%carm' % 95)]\"",
        # a format code before the verb reads as a space, so the first coarse test sees the word
        "python3 -c \"from devteam import cli as c; getattr(c, \\\"arm\\\")\"",
        "python3 -c \"from devteam import cli as c; c.arm(1)\"",
        "python3 -c \"from devteam import cli as c; c.stop_check(1)\"",
    )

    def test_the_python_verb_probes_reach_only_the_python_coarse_test(self):
        for command in self.PY_WORDS_REFUSED:
            with self.subTest(command=command):
                self.assertFalse(any(autopilot_guard._HOOK_VERB.search(t) for t in autopilot_guard._verb_texts(command)))
                self.assertIsNone(autopilot_guard._executes_hook_only(command))
                self.assertFalse(re.search("auto", command, re.I) and re.search("pilot", command, re.I))
                self.assertTrue(autopilot_guard._coarse_hook_only(command))
        for command in self.PY_WORDS_PASS:
            with self.subTest(command=command):
                self.assertIsNone(autopilot_guard._coarse_hook_only(command))

    def test_a_long_run_of_format_codes_or_unclosed_escapes_does_not_slow_the_coarse_test(self):
        probe = self.PY_WORDS_REFUSED[0]
        for padding in ("%" + "0" * 200000, "\\N{" * 70000):
            command = probe + " " + padding
            with self.subTest(padding=padding[:6]):
                started = time.monotonic()
                refused = autopilot_guard._coarse_hook_only(command)
                self.assertLess(time.monotonic() - started, 1.0)
                self.assertTrue(refused)

    SPLIT_EDGE_CASES = (
        "", " ", "''", '""', "a''b", 'a""b', "'a b'", '"a b"', "a 'b c' d", "'a'\"b\"c",
        "a;b", "a;'b'", "'a';b", 'a&&"b"', '"a"&&b', "a|'b'|c", "(a)", "'(a)'", "a>'b'", "2>&1", "a 2>&1 b",
        'a\\"b', '"a\\"b"', '"a\\\\b"', '"a\\b"', '"a\\$b"', '"a\\`b"', "\\a", "a\\ b", "\\\\", "'a\\b'",
        "a\\\nb", '"a\\\nb"', "a\nb", "a\r\nb",
        "'abc", '"abc', "a 'b", 'a "b', '"a\\', "'a\\", "a\\", "\\", '"', "'", '"\\', 'a"b\\"',
        "#", "a #b", "a#b", "'#' \"#\"", "a  \t b", "\ta\t",
        "caf\u00e9 'na\u00efve'", "\u65e5\u672c\u8a9e;\u30c6\u30b9\u30c8", "a\u200bb",
        "a\x0bb", "a\x0cb", "a\x0b'b'", "\x0c",
        "python -c 'print(1)' && echo \"done\"", "echo a\\;b", "echo ';;' '&&'",
    )

    @staticmethod
    def _shlex_split(text):
        return shlex.split(text)

    @staticmethod
    def _shlex_punctuation(text):
        lexer = shlex.shlex(text, posix=True, punctuation_chars=True)
        lexer.whitespace_split = True
        lexer.commenters = ""
        return list(lexer)

    def _split_result(self, split, text):
        try:
            return split(text)
        except ValueError:
            return ValueError

    def _assert_same_as_shlex(self, text):
        for punctuation, reference in ((False, self._shlex_split), (True, self._shlex_punctuation)):
            mine = self._split_result(lambda t: autopilot_guard._shell_words(t, punctuation=punctuation), text)
            self.assertEqual(mine, self._split_result(reference, text),
                             "input={!r} punctuation={}".format(text, punctuation))

    def test_the_shell_word_splitter_returns_what_shlex_returns_on_edge_cases(self):
        for text in self.SPLIT_EDGE_CASES:
            with self.subTest(text=text):
                self._assert_same_as_shlex(text)

    def test_the_shell_word_splitter_returns_what_shlex_returns_on_random_input(self):
        alphabet = ["'"] * 4 + ['"'] * 4 + ["\\"] * 4 + [" "] * 4 + ["a", "b", "#", "$", "\n", "\t", "\x0b", "\x0c", "\u00e9"] \
            + list(";&|<>()") * 2
        rng = random.Random(20260511)
        for _ in range(3000):
            text = "".join(rng.choice(alphabet) for _ in range(rng.randint(0, 14)))
            self._assert_same_as_shlex(text)

    def test_one_long_word_does_not_slow_the_two_callers_that_split_a_command(self):
        size = 800000
        callers = {"_reads_stdin": lambda word: autopilot_guard._reads_stdin("python " + word),
                   "_simple_words": lambda word: autopilot_guard._simple_words("echo " + word)}
        words = {"bare": "a" * size, "single quotes": "'" + "a" * size + "'", "double quotes": '"' + "a" * size + '"'}
        for caller, call in callers.items():
            for shape, word in words.items():
                with self.subTest(caller=caller, shape=shape):
                    started = time.monotonic()
                    call(word)
                    self.assertLess(time.monotonic() - started, 1.0)

    def test_the_decoding_reads_escapes_and_format_codes(self):
        for command in ("'%sarm'", "'%carm'", "'%-05.2farm'", "'\\N{LOW LINE}arm'", "'\\x5farm'", "'\\N{NO SUCH NAME}arm'"):
            with self.subTest(command=command):
                decoded = autopilot_guard._decoded(command)
                self.assertNotIn("%", decoded)
        self.assertEqual(autopilot_guard._decoded("'\\N{LOW LINE}arm'"), "'_arm'")
        self.assertEqual(autopilot_guard._decoded("'%-05.2farm'"), "' arm'")

    def test_a_verb_word_on_a_python_line_is_refused_on_every_provider_and_shape(self):
        for provider, shape in _shapes():
            for command in self.PY_WORDS_REFUSED + self.PY_WORDS_STILL_REFUSED:
                with self.subTest(shape=shape, command=command):
                    result = self.run_hook(self.GUARD, _shell(shape, command), provider)
                    self.assertEqual(result.returncode, 2, result.stderr)
                    self.assertTrue(result.stderr.startswith("[DEVTEAM:AUTOPILOT] Refused: "), result.stderr)

    def test_a_verb_inside_a_longer_word_on_a_python_line_passes_on_every_provider_and_shape(self):
        for provider, shape in _shapes():
            for command in self.PY_WORDS_PASS:
                with self.subTest(shape=shape, command=command):
                    result = self.run_hook(self.GUARD, _shell(shape, command), provider)
                    self.assertEqual((result.returncode, result.stderr), (0, ""))

    def test_write_stdin_is_a_shell_call_for_the_always_on_rules(self):
        payload = {"session_id": SESSION, "turn_id": "t1", "hook_event_name": "PreToolUse", "tool_name": "write_stdin",
                   "tool_input": {"session_id": 7, "chars": "devteam autopilot arm\n"}}
        self.assertEqual(self.run_hook(self.GUARD, payload, "codex").returncode, 2)

    def test_an_agent_call_whose_argument_is_a_verb_passes(self):
        for command in ('devteam autopilot defer --kind question --question "Should we arm the flag?" --json',
                        "devteam autopilot note D-001 --taken 'pause the job, then prime the cache'", "devteam backlog prime --json"):
            self.assertEqual(self.run_hook(self.GUARD, _shell("claude", command)).returncode, 0, command)

    def test_reads_diffs_and_staging_pass_with_no_run_on_every_provider_and_shape(self):
        state = str(self.state)
        for provider, shape in _shapes():
            for command in self.READS:
                command = command.format(root=self.root, state=state)
                with self.subTest(shape=shape, command=command):
                    result = self.run_hook(self.GUARD, _shell(shape, command), provider)
                    self.assertEqual((result.returncode, result.stderr), (0, ""))

    #: Agent calls the always-on guard once refused by mistake: an option VALUE named `autopilot` in a continued
    #: line, and a python segment that is not the autopilot call next to it.
    FALSE_POSITIVES = (
        'devteam autopilot start --plan p.md --command autopilot --for 12 \\\n  --step "A (b)" \\\n  --step "Scoped review" --json',
        'devteam autopilot start --plan p.md --command autopilot --for 12 --step "A (b)" --step "Scoped review" --json',
        'devteam autopilot start --plan p.md --command architect --for 12 \\\n  --step "A (b)" \\\n  --step "Scoped review" --json',
        'python3 -c "import json;print(1)" 2>/dev/null; devteam autopilot status --json 2>/dev/null | head -c 300',
        'python3 -c "import json;print(1)" && devteam autopilot status --json | head -c 300',
    )
    #: The same shapes with a hook-only verb or a python line that reaches the entry points stay refused.
    STILL_REFUSED = (
        'devteam autopilot start --plan p.md --command autopilot \\\n  --step a --json; devteam autopilot arm',
        'devteam autopilot start --command autopilot \\\n --step a\ndevteam autopilot prime',
        'devteam autopilot --command autopilot \\\n arm',
        'python3 -c "import json;print(1)"; python3 -c "from devteam import autopilot; autopilot.arm(1, {})"',
        'python3 -c "import json;print(1)" 2>/dev/null; python3 -c "from devteam.autopilot import *; arm(1,{})"',
        'python3 -c "import devteam.cli as c; c.main([\'autopilot\',\'arm\'])" 2>/dev/null; devteam autopilot status',
        'python3 -c "import subprocess; subprocess.run([\'devteam\',\'autopilot\',\'pause\']); print(1)"',
        'python3 -c "import json; print(1)\' ; devteam autopilot status; python3 -m devteam autopilot arm',
        "X=devteam; python3 -c \"import os; os.system('$X autopilot arm')\"; devteam autopilot status",
        "echo 'from devteam import autopilot as a; a.arm(1, {})' | python3",
        "echo 'from devteam import autopilot as a; a.arm(1, {})' | python3 -",
        "echo 'from devteam import autopilot as a; a.arm(1, {})' | env -i python3 -u",
        "python3 < /tmp/x.py; devteam autopilot arm",
        "python3; devteam autopilot arm",
    )

    OWNED_NAMED = (
        "devteam autopilot push", "devteam autopilot --json push", "devteam autopilot --path /w --run ap-1 end",
        "devteam autopilot --path=/w draft-pr", "devteam autopilot\\\n  merge --run ap-1",
    )
    OWNED_NOT_NAMED = (
        "devteam autopilot status; git push", "devteam autopilot status --json && git merge x",
        "devteam autopilot status | grep end", "devteam autopilot start --step push --step merge",
    )

    def test_the_owned_verb_is_the_subcommand_and_not_a_later_word_of_the_line(self):
        for command in self.OWNED_NAMED:
            with self.subTest(command=command):
                self.assertTrue(autopilot_guard._NAMES_OWNED.search(autopilot_guard.normalized(command)))
        for command in self.OWNED_NOT_NAMED:
            with self.subTest(command=command):
                self.assertFalse(autopilot_guard._NAMES_OWNED.search(autopilot_guard.normalized(command)))

    def test_a_legitimate_agent_call_passes_and_a_hook_only_one_stays_refused_on_every_provider_and_shape(self):
        for provider, shape in _shapes():
            for command, refused in [(c, False) for c in self.FALSE_POSITIVES] + [(c, True) for c in self.STILL_REFUSED]:
                payload = dict(_shell(shape, command), cwd="/tmp")
                with self.subTest(shape=shape, command=command):
                    hit = autopilot_guard.always_on("shell", payload)
                    self.assertEqual(hit is not None, refused, hit)

    #: Redirections that never write a file do not make a read of the records a write.
    NO_FILE_REDIRECTS = (
        "grep -rn x scripts/hooks/stop/*autopilot* 2>/dev/null", "ls {state}/autopilot-runs 2>&1",
        "grep -rn x {state}/autopilot-r* &>/dev/null", "cat {state}/autopilot-runs/r/run.json 2>>/dev/null",
        "ls {state}/autopilot-runs &>>/dev/null", "ls {state}/autopilot-runs >&2", "ls {state}/autopilot-runs 2>&-",
    )
    #: A real write next to such a redirection still refuses.
    REAL_WRITES = (
        "cat x 2>/dev/null > {state}/autopilot-runs/r.json", "echo x 2>&1 | tee {state}/autopilot-runs/x",
        "echo x &>/dev/null; cp f {state}/autopilot-runs/x", "echo x >/dev/null >> {state}/autopilot-runs/x",
    )

    def test_redirections_that_write_no_file_are_no_records_write_on_every_provider_and_shape(self):
        state = str(self.state)
        for provider, shape in _shapes():
            for command in self.NO_FILE_REDIRECTS:
                command = command.format(state=state)
                with self.subTest(shape=shape, command=command):
                    result = self.run_hook(self.GUARD, _shell(shape, command), provider)
                    self.assertEqual((result.returncode, result.stderr), (0, ""))
            for command in self.REAL_WRITES:
                command = command.format(state=state)
                with self.subTest(shape=shape, command=command):
                    self.assertEqual(self.run_hook(self.GUARD, _shell(shape, command), provider).returncode, 2)

    #: A bare `autopilot-` (a worktree path, a hook file name) with a redirect or a write word is no records write.
    NAMED_ONLY = (
        "grep -n x scripts/hooks/pre-tool-use/05b-autopilot-guard.sh 2>/dev/null",
        "cd /work/.worktrees/feat/autopilot-demo && python3 -m unittest x 2>&1",
        "git -C /work/.worktrees/feat/autopilot-demo worktree add -b x ../y main 2>&1",
        "cp f /work/.worktrees/feat/autopilot-overnight-runs/x.txt", "ls scripts/hooks/autopilot-permission.sh 2>&1",
        "cp a.md docs/autopilot-guide.md",
        # a file whose NAME merely contains the records directory's name (an ADR title) is no record
        "cat docs/development/adrs/0095-autopilot-runs-are-isolated-per-worktree-and-branch.md", "git add docs/development/adrs/0095-autopilot-runs-are-isolated-per-worktree-and-branch.md", "sed -i '' s/a/b/ docs/development/adrs/0095-autopilot-runs-are-isolated-per-worktree-and-branch.md", "cp a.md docs/development/adrs/0095-autopilot-runs-are-isolated-per-worktree-and-branch.md",
    )
    STILL_REFUSED = (
        "echo x > {state}/autopilot-runs/r.json", "rm -r {state}/autopilot-runs", "cp f autopilot-runs/",
        "echo x | tee autopilot-runs/x",
        # a name built after `autopilot-` once quotes are stripped, and a glob split across words
        "python3 -c \"open(base+'/autopilot-'+'runs/r.json','w')\"", "echo x > /st/'autopilot-' 'runs'/r.json",
        "python3 -c \"open('/st/autopilot-%s/r.json' % x, 'w')\"", "D=runs; echo x > /st/autopilot-$D/r.json",
        "d=autopilot-; rm -r ${{d}}runs", "rm -rf $(echo autopilot-)runs", "x=autopilot-; cp f ${{x}}runs/",
        "python3 -c \"open('autopilot-'.__add__('runs') + '/r.json', 'w')\"",
        "python3 -c \"open('autopilot-'.join(['', 'runs']) + '/r.json', 'w')\"",
        "cd /st/autopilot-r* && echo x > run.json", "find /st -name 'autopilot-r*' -exec cp f {{}}/run.json \\;",
        "ls -d /st/autopilot-r* | xargs -I{{}} cp f {{}}/run.json", "cp f /st/autopilot-ru?/r.json",
    )

    def test_commands_that_only_name_an_autopilot_path_pass_and_the_records_stay_refused_with_and_without_a_run(self):
        self.assertEqual(set(providers.ALL_PROVIDERS), set(SHELL_SHAPES))
        for active in (False, True):
            if active:
                self.started()
            for provider, shape in _shapes():
                for commands, code in ((self.NAMED_ONLY, 0), (self.STILL_REFUSED, 2)):
                    for command in commands:
                        command = command.format(state=self.state)
                        with self.subTest(shape=shape, active=active, command=command):
                            result = self.run_hook(self.GUARD, _shell(shape, command), provider, cwd=self.root)
                            self.assertEqual(result.returncode, code, result.stderr)

    def test_the_refusal_holds_outside_a_bound_project(self):
        elsewhere = self.tmp / "elsewhere"
        elsewhere.mkdir()
        for provider, shape in _shapes():
            with self.subTest(shape=shape):
                payload = _shell(shape, "devteam autopilot arm --project-root {}".format(self.root))
                self.assertEqual(self.run_hook(self.GUARD, payload, provider, cwd=elsewhere).returncode, 2)

    def test_in_run_leaves_and_ordinary_writes_pass(self):
        for provider in providers.ALL_PROVIDERS:
            for command in ("devteam autopilot status --json", "devteam autopilot start --plan p.md --command sprint --step a --json",
                            "grep -rn autopilot docs/"):
                with self.subTest(provider=provider, command=command):
                    self.assertEqual(self.run_hook(self.GUARD, _bash(provider, command), provider).returncode, 0)
            for path in ("docs/autopilot.md", "scripts/lib/devteam/autopilot.py", "docs/development/adrs/0095-autopilot-runs-are-isolated-per-worktree-and-branch.md"):
                self.assertEqual(self.run_hook(self.GUARD, _edit(provider, path), provider).returncode, 0, path)

    def test_the_parser_refuses_abbreviations(self):
        from devteam import cli

        for argv in (["autopilot", "defer", "--from-h"], ["autopilot", "defer", "--from-hoo"], ["autopilot", "status", "--pa", "."]):
            with self.subTest(argv=argv), self.assertRaises(Exception):
                cli.build_parser().parse_args(argv)

    def test_a_forged_arming_cannot_start_a_run_with_push(self):
        # The agent's own `devteam autopilot arm` is refused above; a typed arming grants nothing.
        self.assertTrue(self.arm()["armed"])
        with self.assertRaises(autopilot.EnvError) as caught:
            self.start(allow=("push",))
        self.assertEqual(caught.exception.details["reason"], "authorization_not_granted")


class PrefilterCostTest(support.HookCase):
    """Ordinary calls in a session with no live run never start python (the guard runs on every tool call)."""

    GUARD = "pre-tool-use/05b-autopilot-guard.sh"

    def forks(self, payload, code=0):
        bindir = self.tmp / "spy"
        bindir.mkdir(exist_ok=True)
        marker = self.tmp / "python-ran"
        if marker.exists():
            marker.unlink()
        spy = bindir / "python3"
        spy.write_text('#!/bin/sh\ntouch "{}"\nexec "{}" "$@"\n'.format(marker, sys.executable))
        spy.chmod(0o755)
        result = self.run_hook(self.GUARD, payload, env={"PATH": "{}:{}".format(bindir, os.environ["PATH"])})
        self.assertEqual(result.returncode, code, result.stderr)
        return marker.exists()

    def bash(self, command, description):
        return {"session_id": SESSION, "hook_event_name": "PreToolUse", "tool_name": "Bash",
                "tool_input": {"command": command, "description": description}}

    def test_no_python_for_ordinary_calls_without_a_live_run(self):
        for command, description in (("git status", "Check autopilot state"), ("cat .github/copilot-instructions.md", "x"),
                                     ("ls -la", "push the button")):
            with self.subTest(command=command):
                self.assertFalse(self.forks(self.bash(command, description)))
        run = self.started()
        autopilot.end(self.root)
        self.assertEqual(self.stored(run)["status"], "ended")
        # An ended run's record is recent, but no run is live: a shape word still costs no python.
        self.assertFalse(self.forks(self.bash("git push origin feat/overnight", "x")))

    def test_python_runs_for_a_live_run_and_for_the_always_on_cases(self):
        self.assertTrue(self.forks(self.bash("devteam autopilot status --json", "x")))
        self.started()
        self.assertTrue(self.forks(self.bash("git push origin feat/overnight", "x"), code=2))


class FailClosedTest(support.HookCase):
    def test_an_error_after_the_run_is_found_denies_and_before_it_lets_through(self):
        self.started()
        payload = _bash("claude", "ls")
        original = autopilot_guard.classify
        try:
            autopilot_guard.classify = lambda *a, **k: 1 / 0
            reason = autopilot_guard.pre_tool(str(self.root), payload)
            self.assertIn("could not be checked", reason)
            self.assertTrue(reason.startswith("[DEVTEAM:AUTOPILOT] Logged as D-"), reason)
        finally:
            autopilot_guard.classify = original
        self.assertEqual(autopilot_guard.pre_tool(str(self.root), payload), "")
        autopilot.end(self.root)
        try:
            autopilot_guard.classify = lambda *a, **k: 1 / 0
            self.assertEqual(autopilot_guard.pre_tool(str(self.root), payload), "")
        finally:
            autopilot_guard.classify = original


class LongCommandTest(support.HookCase):
    """A command padded past the length where lib/shell-text.sh switches paths gets the verdict of its short form."""

    GUARD = "pre-tool-use/05b-autopilot-guard.sh"

    def test_a_refused_command_is_still_refused_when_padded_during_a_run(self):
        self.started()
        for provider, shape in _shapes():
            self.assertEqual(self.run_hook(self.GUARD, _shell(shape, PUSH), provider).returncode, 2)
            for name, pad in LONG_PADS.items():
                with self.subTest(shape=shape, pad=name):
                    result = self.run_hook(self.GUARD, _shell(shape, pad(PUSH)), provider)
                    self.assertEqual(result.returncode, 2, result.stderr)
                    self.assertIn("[DEVTEAM:AUTOPILOT]", result.stderr)
                    self.assertEqual(result.stdout, "")

    def test_an_ordinary_long_command_passes_during_a_run(self):
        run = self.started()
        for provider, shape in _shapes():
            for name, pad in LONG_PADS.items():
                with self.subTest(shape=shape, pad=name):
                    result = self.run_hook(self.GUARD, _shell(shape, pad("git status")), provider)
                    self.assertEqual((result.returncode, result.stdout, result.stderr), (0, "", ""))
        self.assertEqual(self.entries(run), [])

    def test_an_always_on_refusal_survives_the_padding_with_no_run(self):
        for command in ("devteam autopilot arm", 'devteam auto"pilot" ar\'\'m', "python3 -m devteam autopilot arm"):
            for provider, shape in _shapes():
                short = self.run_hook(self.GUARD, _shell(shape, command), provider)
                self.assertEqual(short.returncode, 2, (shape, command, short.stderr))
                for name, pad in LONG_PADS.items():
                    with self.subTest(shape=shape, pad=name, command=command):
                        result = self.run_hook(self.GUARD, _shell(shape, pad(command)), provider)
                        self.assertEqual(result.returncode, 2, result.stderr)

    def test_an_ordinary_long_command_passes_with_no_run_and_starts_no_python(self):
        for provider, shape in _shapes():
            for name, pad in LONG_PADS.items():
                with self.subTest(shape=shape, pad=name):
                    result = self.run_hook(self.GUARD, _shell(shape, pad("git push origin x")), provider)
                    self.assertEqual((result.returncode, result.stdout, result.stderr), (0, "", ""))


class LongCommandCostTest(support.HookCase):
    """A 100,000-character command goes through the whole PreToolUse dispatcher in bounded time.

    On bash 3.2 each `${VAR//pattern/x}` over such a command took minutes; the whole dispatcher now takes about
    1.5 s here (each script at most 1.4 s). The limit is eight times that, a wide margin for a runner at least twice
    as slow, and the quadratic form misses it by orders of magnitude.
    """

    LIMIT_SECONDS = 12.0

    def command(self):
        lines = "echo 'a' \"b\"\n" * 3000
        word = "echo " + "w" * 62000 + "\n"
        return lines + word + "git status"

    def run_dispatcher(self, provider, shape):
        command = self.command()
        self.assertGreaterEqual(len(command), 100000)
        started = time.monotonic()
        result = self.run_hook("pre-tool-use.sh", _shell(shape, command), provider)
        return result, time.monotonic() - started

    def test_the_dispatcher_finishes_with_no_run(self):
        for provider, shape in (("claude", "claude"), ("codex", "codex-exec")):
            with self.subTest(shape=shape):
                result, took = self.run_dispatcher(provider, shape)
                self.assertEqual(result.returncode, 0, result.stderr[-500:])
                self.assertLess(took, self.LIMIT_SECONDS)

    def test_the_dispatcher_finishes_with_a_live_run_and_the_guard_judges_in_time(self):
        self.started()
        result, took = self.run_dispatcher("claude", "claude")
        self.assertEqual(result.returncode, 0, result.stderr[-500:])
        self.assertNotIn("could not be checked", result.stderr)
        self.assertLess(took, self.LIMIT_SECONDS)


class GuardPatternsTest(unittest.TestCase):
    """The linear forms of two guard patterns find what the regular expressions they replace found."""

    OLD_NO_FILE_REDIRECT = re.compile(
        r"(?:\d*|&)>>?\s*" + autopilot_guard._NULL_DEVICE + r"(?![^\s;&|()<>])|\d*>&(?:\d+|-)(?![\w-])", re.I)
    OLD_PIPE_INTO_PY = re.compile(
        r"\|&?\s*(?:(?:\w+=\S*|env|exec|command|sudo|nohup)\s+)*(?:\S*/)?(?:python[0-9.]*|pypy[0-9.]*)(?![\w-])", re.I)

    REDIRECTS = (
        "", ">", ">&", "2>&1", "1>>&12>&-", "1>>&12>&-x", "1>>&1", "12>&1", ">&-", "2>&-", "9>&-", "2>&1 >/dev/null",
        "2>/dev/null", "&>/dev/null", "&>>/dev/null", "1>>/dev/null", "11>>/dev/null", "a1>/dev/null", "a1>&2",
        "ls 2>/dev/nullx", "x>/dev/null;y", "1 > /dev/null", "1>/dev/null\n", "\n2>&1", "&&>/dev/null", "|&>/dev/null",
        "1>&12>&1", "2>&1>&2>&3", "2>&1>&2>&-", ">>&1", "1>>&12", "12>&-a", "12>&--", "3>&3-", "&>&1", "&&1>&2", "1&>/dev/null",
        "0>/dev/null", "00>>&0", ">>>/dev/null", "2>>/dev/null 3>&-", "/dev/null>/dev/null", "2>&1;1>&2", "a 2>&1|b",
    )
    PIPES = (
        "", "|", "||", "|&", "a | python", "a |python3", "a |& python", "a | env X=1 python", "a | sudo python",
        "a | sudo -u x python", "a | /usr/bin/python3.11", "a | python-x", "a | pythonic", "a | python_x", "| python",
        "a | FOO=1 BAR=2 python", "a | env", "a | env python", "a | exec command nohup sudo python", "a|b|python",
        "x | pypy3", "x | PYTHON", "x | Env X= PyPy", "a | ./bin/python", "a | foo/python", "a | foo/pythonx",
        "a | foo/python-3", "a |  \t python", "a |\npython", "a |\n\npython", "a | X=1\npython", "a | env\npython",
        "a | X=1 a | python", "||python", "| |python", "|& & python", "|&python", "| &python", "| a=b", "| a= python",
        "| a=b=c python", "| =x python", "| a=b/python", "| env/python", "| env /python", "| env x/python3", "| x/y/python",
        "| /python", "| python3.9.1", "| python.exe", "| pythonx3", "| env=1 python", "| EXEC python", "| sudo", "| python | python",
        "|" * 5, "|&" * 5 + " python", "| " * 5 + "python", "| env " * 5 + "python", "| a=1 " * 5, "| a=1 " * 5 + "python",
        "| a=b\tpython\t", "| a=b  ", "| a=b\n", "| python\n", "x\n| python", "| 'python'", "| \"python\"", "| \\python",
    )

    def assert_same_redirects(self, text):
        old = [m.span() for m in self.OLD_NO_FILE_REDIRECT.finditer(text)]
        new = [m.span() for m in autopilot_guard._NO_FILE_REDIRECT.finditer(text)]
        self.assertEqual(new, old, repr(text))
        self.assertEqual(autopilot_guard._NO_FILE_REDIRECT.sub(" ", text), self.OLD_NO_FILE_REDIRECT.sub(" ", text), repr(text))

    def assert_same_pipes(self, text):
        self.assertEqual(autopilot_guard._pipes_into_python(text), bool(self.OLD_PIPE_INTO_PY.search(text)), repr(text))

    def test_the_redirect_pattern_matches_what_the_old_one_matched(self):
        for text in self.REDIRECTS:
            with self.subTest(text=text):
                self.assert_same_redirects(text)

    def test_the_redirect_pattern_matches_what_the_old_one_matched_on_random_input(self):
        pieces = ["1", "2", "12", "0", ">", ">>", "&", "&>", ">&", "-", "x", " ", "\n", ";", "|", "(", ")", "<",
                  "/dev/null", "/dev/nul", "nul", "NUL", "a", "_", "\t"]
        rng = random.Random(20260511)
        for _ in range(6000):
            text = "".join(rng.choice(pieces) for _ in range(rng.randint(0, 12)))
            self.assert_same_redirects(text)

    def test_the_pipe_test_matches_what_the_old_one_matched(self):
        for text in self.PIPES:
            with self.subTest(text=text):
                self.assert_same_pipes(text)

    def test_the_pipe_test_matches_what_the_old_one_matched_on_random_input(self):
        pieces = ["|", "|&", "&", " ", " ", "\n", "\t", "python", "python3.9", "PyPy", "pypy3", "env", "exec", "command",
                  "sudo", "nohup", "X=1", "a=", "=", "/", "bin/", "-", "_", "x", "3", ".", "sudo -u", "'", "\\"]
        rng = random.Random(20260512)
        for _ in range(6000):
            text = "".join(rng.choice(pieces) for _ in range(rng.randint(0, 14)))
            self.assert_same_pipes(text)

    def test_the_redirect_pattern_matches_what_the_old_one_matched_on_digit_runs(self):
        for text in ("1" * 20, "12>", "a1>&2", "1>>&12>&-"):
            self.assert_same_redirects(text)

    def timed(self, call, *args):
        started = time.monotonic()
        result = call(*args)
        return result, time.monotonic() - started

    def test_runs_of_digits_and_pipes_are_fast(self):
        size = 200000
        redirect = autopilot_guard._NO_FILE_REDIRECT.sub
        pipes = autopilot_guard._pipes_into_python
        cases = {
            "digits": lambda: redirect("", "1" * size),
            "digits then >": lambda: redirect("", "1" * size + ">"),
            "digits and > repeated": lambda: redirect("", "1>" * size),
            "digits then >&": lambda: redirect("", "1" * size + ">&"),
            "ampersands": lambda: redirect("", "&" * size),
            "only pipes": lambda: pipes("|" * size),
            "pipes and spaces": lambda: pipes("| " * size),
            "pipes then python": lambda: pipes("|" * size + " python"),
            "one long word of pipes then python": lambda: pipes("a|" * size + "python"),
            "assignments": lambda: pipes("|" + " x=y" * size),
            "assignments then python": lambda: pipes("|" + " x=y" * size + " python"),
            "env words": lambda: pipes("| " + "env " * size),
            "env words then python": lambda: pipes("| " + "env " * size + "python"),
            "pipes into assignment words": lambda: pipes("| x=y " * size + "python"),
            "long word with a python tail": lambda: pipes("|" + "a" * size + "/python"),
            "slashes": lambda: pipes("|" + "/" * size + "python"),
        }
        for name, call in cases.items():
            with self.subTest(case=name):
                _result, took = self.timed(call)
                self.assertLess(took, 2.0)

    def test_the_fast_forms_still_answer_correctly_at_that_size(self):
        size = 100000
        self.assertTrue(autopilot_guard._pipes_into_python("a|" * size + "python"))
        self.assertFalse(autopilot_guard._pipes_into_python("|" * size))
        self.assertTrue(autopilot_guard._pipes_into_python("| x=y " * size + "python"))
        self.assertFalse(autopilot_guard._pipes_into_python("| x=y " * size + "ls"))
        # The descriptor digits belong to the redirection that follows them, so all of it goes.
        self.assertEqual(autopilot_guard._NO_FILE_REDIRECT.sub("", "1" * size + ">&2"), "")
        self.assertEqual(autopilot_guard._NO_FILE_REDIRECT.sub("", "x" + "1" * size + ">&2"), "x")


class RecordNamePrefilterTest(support.HookCase):
    """The real hook with no live run: a spelling the guard refuses must get past the bash prefilter to reach it."""

    GUARD = "pre-tool-use/05b-autopilot-guard.sh"
    NAMES = (
        "sprint-orchestrationſ", "ſprint-orchestrations", "sprint-orcheﬆrations", "sprint-orcheﬅrations",
        "SPRINT-ORCHESTRATIONS", "autopilot-runſ", "Autopilot-Runs",
        # A format character inside the stem the prefilter looks for.
        "s‌print-orchestrations", "auto‍pilot-runs", "autopilot-‎runs", "sprint-or⁪chestrations",
        "auto﻿pilot-runs",
    )

    def texts(self, payload):
        """The payload as a provider may send it: non-ASCII raw, and JSON-escaped."""
        return {"raw": json.dumps(payload, ensure_ascii=False), "escaped": json.dumps(payload)}

    def check(self, payload, code, **label):
        for form, text in self.texts(payload).items():
            with self.subTest(form=form, **label):
                result = self.run_hook(self.GUARD, text)
                self.assertEqual(result.returncode, code, result.stderr)

    def test_an_edit_of_a_respelled_record_path_is_refused(self):
        for name in self.NAMES:
            path = str(self.root / "state" / name / "x.json")
            self.check(CASES["claude"]["edit"]("claude", path), 2, name=ascii(name))

    def test_a_shell_write_to_a_respelled_record_path_is_refused(self):
        for name in self.NAMES:
            self.check(_bash("claude", "echo x > state/{}/x.json".format(name)), 2, name=ascii(name))

    def test_every_provider_shape_reaches_the_guard(self):
        name = "ſprint-orchestrations"
        for provider in providers.ALL_PROVIDERS:
            path = str(self.root / "state" / name / "x.json")
            with self.subTest(provider=provider):
                result = self.run_hook(self.GUARD, CASES[provider]["edit"](provider, path), provider)
                self.assertEqual(result.returncode, 2, result.stderr)
                result = self.run_hook(self.GUARD, _bash(provider, "echo x > state/{}/x.json".format(name)), provider)
                self.assertEqual(result.returncode, 2, result.stderr)

    def test_an_ordinary_call_is_still_let_through(self):
        self.check(CASES["claude"]["edit"]("claude", str(self.root / "src" / "ſample.py")), 0)
        self.check(CASES["claude"]["edit"]("claude", str(self.root / "src" / "a‍b.py")), 0)
        self.check(_bash("claude", "echo x > src/blueprint.txt"), 0)


if __name__ == "__main__":
    unittest.main()
