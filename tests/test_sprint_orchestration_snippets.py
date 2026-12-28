"""The shell one-liners shipped with the sprint and worktree skills read and print UTF-8 on every OS."""

from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FORKS = ROOT / "skills" / "shared" / "sprint-orchestration" / "references" / "fork-providers.md"

#: A shipped `python3 -c` that decodes a file or a pipe must not use the locale encoding.
_READS = re.compile(r"json\.load\(|open\(")


class ForkTitleSnippetTest(unittest.TestCase):
    def test_the_session_title_is_read_and_printed_as_utf8_with_no_line_end(self):
        line = next(l for l in FORKS.read_text(encoding="utf-8").splitlines() if l.startswith('title="$(python3 '))
        match = re.match(r"""title="\$\(python3 (.*?) -c '(.*)' "\$graph_json" "\$stem"\)"$""", line)
        flags, code = match.group(1).split(), match.group(2)
        titles = {"a": "Sprint Í — ação ç", "b": "Sprint 2: login"}
        with tempfile.TemporaryDirectory() as tmp:
            graph = Path(tmp) / "graph.json"
            nodes = [{"id": k, "session_title": v} for k, v in titles.items()]
            graph.write_bytes(json.dumps({"nodes": nodes}, ensure_ascii=False).encode("utf-8"))
            for stem, title in titles.items():
                with self.subTest(stem):
                    result = subprocess.run([sys.executable, *flags, "-c", code, str(graph), stem], capture_output=True)
                    self.assertEqual((result.returncode, result.stdout), (0, title.encode("utf-8")), result.stderr)


class ShippedSnippetEncodingTest(unittest.TestCase):
    def test_every_inline_python_that_reads_names_utf8(self):
        """Covers `python3 -c` one-liners and `python3 -` heredocs read from stdin."""
        offenders = []
        for folder in ("agents", "commands", "skills", "templates"):
            for path in sorted((ROOT / folder).rglob("*.md")):
                if "third-party" in path.parts:
                    continue
                lines = path.read_text(encoding="utf-8").splitlines()
                for number, line in enumerate(lines):
                    call = re.search(r"""python3(?P<flags>(?: -[A-Za-z]+(?: utf8)?)*) (?P<c>-c|-)(?=\s|$)""", line)
                    if call is None or "-X utf8" in call.group("flags"):
                        continue
                    # The program starts on this line or, after a backslash or an open quote, on the next ones.
                    program = "\n".join(lines[number:number + 4])
                    if _READS.search(program) and 'encoding="utf-8"' not in program:
                        offenders.append("{}:{}".format(path.relative_to(ROOT).as_posix(), number + 1))
        self.assertEqual(offenders, [])


if __name__ == "__main__":
    unittest.main()
