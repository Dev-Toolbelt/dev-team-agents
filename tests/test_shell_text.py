"""`scripts/hooks/lib/shell-text.sh`: the bash path and the stream path give the same text.

Below `_DT_STREAM_MIN` characters (read from the library, never repeated here) the text rewrites use bash
expansions; from there they run in awk/tr, because one match near the end of a long text makes `${VAR//[class]/x}`
slow on bash 3.2 and a hook that outruns its provider's timeout lets the call through. A command is rewritten by
whichever path its length picks, so a rewrite that differs between the two is a hole that opens at one length only.
Every function and mode runs on fixed edge cases and a seeded random set on each distinct bash (the one in PATH
and /bin/bash), and each result is also checked against a short Python model of what the function documents, so
two paths that agree on a wrong answer still fail. When awk or tr is missing or fails, the stream pass is not
trusted and the bash form runs instead: the same text, which the PATH-shim tests pin.

The cases of the whole module go through ONE bash process per bash and locale (`setUpClass`), and each test reads
its slice of the result: the cost of this module is the processes the stream path starts, so they are started once.
"""

from __future__ import annotations

import os
import random
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from devteam_support import REPO_ROOT, requires_bash
from devteam.shells import bash_path

SHELL_TEXT = REPO_ROOT / "scripts" / "hooks" / "lib" / "shell-text.sh"
THRESHOLD = int(re.search(r"^_DT_STREAM_MIN=(\d+)", SHELL_TEXT.read_text(encoding="utf-8"), re.M).group(1))

TEXT_OPS = ("unescape full", "unescape lines", "unescape shell", "blank tok", "blank seg", "blank split")
COMMAND_OP = "command"

#: One record per case: its kind (T text ops, P the command reader only, B both), then the text.
DRIVER = r'''
. "$1"
variants="$2"
[ "$4" = nocase ] && shopt -s nocasematch
while IFS= read -r -d '' rec; do
  kind="${rec:0:1}"; c="${rec:1}"
  for v in $variants; do
    case "$v" in
      default) _DT_STREAM_MIN=__THRESHOLD__ ;;
      bash) _DT_STREAM_MIN=999999999 ;;
      stream) _DT_STREAM_MIN=0 ;;
    esac
    if [ "$kind" != P ]; then
      for m in full lines shell; do devteam_unescape_json "$m" "$c"; printf '%s\0' "$DT_TEXT"; done
      for m in tok seg split; do devteam_blank_metachars "$m" "$c"; printf '%s\0' "$DT_TEXT"; done
    fi
    if [ "$kind" != T ]; then
      devteam_shell_command_text "$c"; printf '%s\0' "$DT_TEXT"
    fi
  done
done < "$3"
'''.replace("__THRESHOLD__", str(THRESHOLD))


def _unescape(text, mode):
    if mode == "shell":
        text = text.replace("\\\\", "\x01")
    text = text.replace('\\"', '"').replace("\\n", "\n").replace("\\t", " ")
    if mode == "full":
        text = text.replace("\\\\", "\\")
    if mode == "shell":
        text = text.replace("\x01", "\\").replace("\\\n", " ").replace("\\ ", " ").replace("\t", " ").replace("\r", " ")
    return text


def _blank(text, chars, to=" "):
    return "".join(to if c in chars else c for c in text)


#: What each function documents (the head of shell-text.sh), written without the shell. `command` has no model:
#: it is pinned by `COMMAND_CASES` below and by the two paths agreeing.
MODELS = {
    "unescape full": lambda t: _unescape(t, "full"),
    "unescape lines": lambda t: _unescape(t, "lines"),
    "unescape shell": lambda t: _unescape(t, "shell"),
    "blank tok": lambda t: _blank(t, "\n\"'\\|&;()<>{}`$"),
    "blank seg": lambda t: _blank(t, "\"'\\()<>{}`$"),
    "blank split": lambda t: _blank(t, "|;&", "\n"),
}

FIXED = (
    "", " ", "a", "\n", "\n\n", "a\n", "a\n\n\n", "\\", "\\\\", "\\\\\\", "\\n", "\\\\n", "\\\\\\n", "n\\", "a\\nb",
    # a raw newline after a lone backslash (a line continuation), and after an escaped one
    "a\\\nb", "a\\\n", "\\\n\\\n", "a\\\\\nb", "\\ ", "a\\ b", "\\\\ ", "a\\  b",
    "\x01", "a\x01b", "\\\x01", "\x01\\", "\\\\\x01", "\x01\x01",
    "\t", "a\tb", "\r", "a\r\nb", "\r\n", "x\ty\rz", "\\t", "\\\\t", "a\\tb",
    '\\"', '\\\\"', '\\\\\\"', 'a\\"b\\"', '"', "'", "\"'\\", "'a' \"b\" \\c",
    "|&;()<>{}`$", "a|b;c&d", "a || b && c ; d", "$(x) `y` ${z}", "{a}<b>(c)",
    "café \\n é", "日本語\\n\\\\", "é\\é", "a​b\\nc", "\U0001f600\\t\U0001f600",
    "printf '%s\\n' x", "echo \\\"hi\\\"\\ntrue", "git commit -m \\\"x\\\"\\ngit push",
)

#: JSON-ish payloads for `devteam_shell_command_text`, each with the key spellings and cuts it must handle.
COMMAND_CASES = (
    ('{"tool_name":"Bash","tool_input":{"command":"git push origin x","description":"y"}}', " git push origin x"),
    ('{"tool":"bash","args":{"command":"git \'pu\'sh"}}', " git push"),
    ('{"tool_input":{"cmd":["bash","-lc","git push"],"workdir":"."}}', " [bash,-lc,git push"),
    ('{"tool_input":{"cmd":"npm publish"}}', " npm publish"),
    ('{"tool_input":{"chars":"auto\\"pilot\\""}}', " autopilot"),
    ('{"command":"echo \\"a\\" b","description":"command"}', " echo a b"),
    ('{"command" : \n "ls","description":"rm -rf /"}', " ls"),
    ('{"command":"a\\\\","description":"rm"}', " a"),
    ('{"command":"git push","cmd":"git merge","chars":"x"}', " git push git merge x"),
    ('{"command":"abc', " abc"),
    ('{"command":["a","b"', " [a,b"),
    ('{"command":42,"description":"x"}', ""),
    ('{"command"}', ""),
    ("no keys at all", ""),
    ("", ""),
    # A JSON VALUE equal to a key name is not that key: only a name followed by `:` is read.
    ('{"description":"command","command":"ls"}', " ls"),
    ('{"x":"cmd","tool_input":{"cmd":"pwd"}}', " pwd"),
    ('{"a":"chars","b":"command","command":"x","chars":"y"}', " x y"),
    ('{"command":"command","description":"d"}', " command"),
    ('{"d":"command"}', ""),
    ('{"d":"command","e":"cmd","f":"chars"}', ""),
    ('{"command"\n}', ""),
    ('{"command"  \n : "ls"}', " ls"),
    ('{"command"\x0b:"ls"}', " ls"),
    ('{"x":["command","cmd"],"cmd":"pwd"}', " pwd"),
    # A key is matched in its own case: no provider spells it otherwise, and both paths agree on that.
    ('{"COMMAND":"ls","Cmd":"pwd"}', ""),
    ('{"Chars":"x","description":"y"}', ""),
)

#: Lengths around the switch from the bash path to the stream path, each ending in what trips a rewrite.
TAILS = ("", "\n", "\\n", "\\", "\\\n", "\t", "'", "\x01")


def _at(length, tail):
    return "x" * (length - len(tail)) + tail


def _random_cases(count, seed):
    pieces = ["\\", "n", "t", '"', "'", " ", "\n", "\t", "\r", "\x01", "x", "é", "|", "&", ";", "(", ")", "<", ">",
              "{", "}", "`", "$", "\\n", "\\\\", '\\"', "command", '"command"', '"cmd":', ":", "[", "]", '"]']
    rng = random.Random(seed)
    cases = ["".join(rng.choice(pieces) for _ in range(rng.randint(0, 30))) for _ in range(count)]
    # One run that crosses the switch on its own.
    cases.append("".join(rng.choice(pieces) for _ in range(THRESHOLD + 40)))
    return cases


def _bashes():
    found = {}
    for candidate in (bash_path(), "/bin/bash"):
        if candidate and os.path.exists(candidate):
            found.setdefault(os.path.realpath(candidate), candidate)
    return sorted(found.values())


RANDOM = _random_cases(30, 20260511)
C_LOCALE = [c for c in FIXED if any(ord(ch) > 126 or ch in "\x01\t\r" for ch in c)]
AROUND = [_at(length, tail) for length in (THRESHOLD - 1, THRESHOLD, THRESHOLD + 1) for tail in TAILS]
#: Everything the module needs from bash in one go: (name, kind, text); a name groups the slice a test reads.
MAIN = ([("fixed", "T", c) for c in FIXED] + [("command", "P", c) for c, _ in COMMAND_CASES]
        + [("random", "B", c) for c in RANDOM])


def _run(bash, items, variants, env=None, nocase=False, path=None):
    """``{variant: [[text per op] per item]}``; every item in the same bash process. ``items``: (kind, text)."""
    work = Path(tempfile.mkdtemp())
    try:
        driver = work / "driver.sh"
        driver.write_text(DRIVER, encoding="utf-8")
        blob = work / "cases.bin"
        blob.write_bytes(b"".join(kind.encode() + text.encode("utf-8") + b"\0" for kind, text in items))
        environ = dict(os.environ, **(env or {}))
        if path is not None:
            environ["PATH"] = path
        done = subprocess.run([bash, str(driver), str(SHELL_TEXT), " ".join(variants), str(blob), "nocase" if nocase else ""],
                              capture_output=True, env=environ, timeout=600)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    assert done.returncode == 0, done.stderr.decode("utf-8", "replace")
    records = [r.decode("utf-8", "replace") for r in done.stdout.split(b"\0")[:-1]]
    out = {variant: [] for variant in variants}
    at = 0
    for kind, _text in items:
        width = {"T": len(TEXT_OPS), "P": 1, "B": len(TEXT_OPS) + 1}[kind]
        for variant in variants:
            out[variant].append(records[at:at + width])
            at += width
    assert at == len(records), (at, len(records))
    return out


def _ops(kind):
    return {"T": TEXT_OPS, "P": (COMMAND_OP,), "B": TEXT_OPS + (COMMAND_OP,)}[kind]


@requires_bash()
class ShellTextPathsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.results = {}
        for bash in _bashes():
            items = [(kind, text) for _name, kind, text in MAIN]
            cls.results[bash] = {
                "main": _run(bash, items, ("bash", "stream")),
                "c": _run(bash, [("T", c) for c in C_LOCALE], ("bash", "stream"), env={"LC_ALL": "C"}),
                "around": _run(bash, [("T", c) for c in AROUND], ("default", "bash", "stream")),
            }

    def slice(self, bash, name):
        """The (kind, text, {variant: [texts]}) of every main case named ``name``."""
        main = self.results[bash]["main"]
        return [(kind, text, {v: main[v][i] for v in main}) for i, (n, kind, text) in enumerate(MAIN) if n == name]

    def assert_agree(self, bash, rows):
        for kind, text, answers in rows:
            for op_index, op in enumerate(_ops(kind)):
                got = {variant: texts[op_index] for variant, texts in answers.items()}
                with self.subTest(bash=bash, op=op, text=text[:80], length=len(text)):
                    self.assertEqual(len(set(got.values())), 1, got)
                    if op in MODELS:
                        self.assertEqual(next(iter(got.values())), MODELS[op](text), got)

    def test_the_two_paths_agree_on_fixed_edge_cases(self):
        for bash in _bashes():
            self.assert_agree(bash, self.slice(bash, "fixed"))

    def test_the_two_paths_agree_on_a_seeded_random_set(self):
        for bash in _bashes():
            self.assert_agree(bash, self.slice(bash, "random"))

    def test_the_two_paths_agree_in_the_c_locale(self):
        self.assertGreater(len(C_LOCALE), 10)
        for bash in _bashes():
            result = self.results[bash]["c"]
            rows = [("T", text, {v: result[v][i] for v in result}) for i, text in enumerate(C_LOCALE)]
            self.assert_agree(bash, rows)

    def test_the_two_paths_agree_around_the_switch_length(self):
        self.assertEqual({len(c) for c in AROUND}, {THRESHOLD - 1, THRESHOLD, THRESHOLD + 1})
        for bash in _bashes():
            result = self.results[bash]["around"]
            # The function's own choice is the third path here: it must be one of the two, so it equals both.
            rows = [("T", text, {v: result[v][i] for v in result}) for i, text in enumerate(AROUND)]
            self.assert_agree(bash, rows)

    def test_the_command_text_is_what_the_payload_carries(self):
        for bash in _bashes():
            for (kind, text, answers), (case, wanted) in zip(self.slice(bash, "command"), COMMAND_CASES):
                for variant, texts in answers.items():
                    with self.subTest(bash=bash, variant=variant, payload=case):
                        self.assertEqual(texts[0], wanted)

    def test_a_long_payload_is_read_like_a_short_one(self):
        # The same payload, padded in the part the command reader never looks at, picks the other path.
        command = '"command":"git \'pu\'sh origin \\"x\\"","description":"%s"' % ("d" * 2 * THRESHOLD)
        short = '{"command":"git \'pu\'sh origin \\"x\\"","description":"d"}'
        cases = [("P", "{" + command + "}"), ("P", short)]
        self.assertGreater(len(cases[0][1]), THRESHOLD)
        self.assertLess(len(cases[1][1]), THRESHOLD)
        for bash in _bashes():
            result = _run(bash, cases, ("default",))["default"]
            self.assertEqual(result[0], result[1])
            self.assertEqual(result[0][0], " git push origin x")

    def test_a_value_equal_to_a_key_before_the_real_key_is_not_the_key_on_either_path(self):
        cases = [("P", '{"description":"command","tool_input":{"command":"git push"}}'),
                 ("P", '{"description":"command","tool_input":{"command":"git push"},"pad":"%s"}' % ("p" * 2 * THRESHOLD))]
        for bash in _bashes():
            result = _run(bash, cases, ("bash", "stream", "default"))
            for variant, rows in result.items():
                for row in rows:
                    with self.subTest(bash=bash, variant=variant):
                        self.assertEqual(row, [" git push"])

    def test_the_command_reader_is_the_same_with_nocasematch_on(self):
        # 05b runs it under `shopt -s nocasematch`, which must not change which keys are read.
        items = [("P", case) for case, _ in COMMAND_CASES]
        for bash in _bashes():
            result = _run(bash, items, ("bash", "stream"), nocase=True)
            for variant, rows in result.items():
                for row, (case, wanted) in zip(rows, COMMAND_CASES):
                    with self.subTest(bash=bash, variant=variant, payload=case):
                        self.assertEqual(row, [wanted])


@requires_bash()
class StreamToolFailureTest(unittest.TestCase):
    """awk or tr missing, failing, or exiting 0 with no output: the text must still be the bash form."""

    # A few cases that reach every rewrite (escapes, a continuation, tabs, every blanked character, non-ASCII), the
    # long ones that trip a tail, and the payloads: each scenario below runs them all, so the list is kept short.
    PICKED = ("", "a\\nb", "a\\\nb", "a\\\\nb", "a\tb\r", "a\\ b", 'a\\"b', "|&;()<>{}`$ 'a' \"b\" \\c", "caf\u00e9\\n\n",
              "git commit -m \\\"x\\\"\\ngit push")
    CASES = ([("T", c) for c in PICKED] + [("T", _at(THRESHOLD + 5, t)) for t in ("", "\\n", "\\\n", "\t")]
             + [("P", c) for c, _ in COMMAND_CASES[:6] + COMMAND_CASES[15:19] + COMMAND_CASES[-2:]])

    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp())
        cls.tools = {name: shutil.which(name) for name in ("awk", "tr")}

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def shim_dir(self, name, broken):
        """A PATH holding the real other tool and, for ``name``, a shim that exits 1, exits 0 silently, or is absent."""
        folder = self.tmp / "{}-{}".format(name, broken)
        folder.mkdir(exist_ok=True)
        for tool, real in self.tools.items():
            target = folder / tool
            if tool != name:
                if not target.exists():
                    target.symlink_to(real)
            elif broken == "exits 1":
                target.write_text("#!/bin/sh\ncat >/dev/null\nexit 1\n")
            elif broken == "exits 0 silently":
                target.write_text("#!/bin/sh\ncat >/dev/null\nexit 0\n")
            elif broken == "not found":
                target.write_text("#!/bin/sh\nexit 127\n")
            if tool == name and broken != "absent":
                target.chmod(0o755)
        return str(folder)

    def assert_equal_to_the_models(self, path, label):
        for bash in _bashes():
            rows = _run(bash, self.CASES, ("stream",), path=path)["stream"]
            for (kind, text), row in zip(self.CASES, rows):
                expected = {c: w for c, w in COMMAND_CASES}.get(text) if kind == "P" else None
                for op, got in zip(_ops(kind), row):
                    with self.subTest(tools=label, bash=bash, op=op, text=text[:60]):
                        self.assertEqual(got, expected if kind == "P" else MODELS[op](text))

    def test_with_no_awk_and_no_tr_the_text_is_the_bash_form(self):
        empty = self.tmp / "none"
        empty.mkdir(exist_ok=True)
        self.assert_equal_to_the_models(str(empty), "neither tool")

    def test_with_a_broken_awk_or_tr_the_text_is_the_bash_form(self):
        for name in ("awk", "tr"):
            for broken in ("exits 1", "exits 0 silently"):
                self.assert_equal_to_the_models(self.shim_dir(name, broken), "{} {}".format(name, broken))


if __name__ == "__main__":
    unittest.main()
