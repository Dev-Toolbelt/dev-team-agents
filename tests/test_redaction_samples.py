"""The redaction samples the CLI and the desktop app both run (``app/src/main/redact.ts`` is a port)."""

import json
import sys
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts" / "lib"))

from devteam import tasks  # noqa: E402

SAMPLES = json.loads((ROOT / "tests" / "fixtures" / "redaction-samples.json").read_text(encoding="utf-8"))


class RedactionSamples(unittest.TestCase):
    def test_every_sample(self):
        for sample in SAMPLES:
            with self.subTest(sample["name"]):
                visible = "\n".join(tasks._INVISIBLE.sub("", line) for line in sample["input"].split("\n"))
                self.assertEqual(tasks.redact(visible), sample["expected"])

    def test_redacting_twice_changes_nothing(self):
        for sample in SAMPLES:
            with self.subTest(sample["name"]):
                self.assertEqual(tasks.redact(sample["expected"]), sample["expected"])

    def test_hostile_input_takes_no_time(self):
        started = time.monotonic()
        for piece in ('://a:x/', 'password="\\', 'Authorization: ="', 'Authorization: =\\"', 'token=\\"', "-----BEGIN ", "a."):
            tasks.redact(piece * 5000)
        self.assertLess(time.monotonic() - started, 10)


if __name__ == "__main__":
    unittest.main()
