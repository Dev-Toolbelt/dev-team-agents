"""helpers/orphan-template-scan.sh against throwaway fixture repos (the script derives its root from its own path)."""

import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from devteam_support import BASH, requires_git_bash

REPO = Path(__file__).resolve().parent.parent
SCRIPT = REPO / "helpers" / "orphan-template-scan.sh"

CLEAN = "orphan-template-scan: clean"
ORPHANS = "ACTION REQUIRED — Templates with no usable consumer reference:"
UNRESOLVED = "ACTION REQUIRED — Template references that do not resolve at runtime:"
COUNTED = ("grep", "awk", "sed", "basename", "dirname", "tr", "head", "cut", "sort", "find")


def installed(name):
    return f".dev-team-agents/templates/{name}"


class Fixture:
    def __init__(self, root):
        self.root = root
        for d in ("agents", "skills", "commands", "scripts", "helpers", "templates", "CLAUDE-md"):
            (root / d).mkdir()
        shutil.copy(SCRIPT, root / "helpers" / SCRIPT.name)

    def write(self, rel, body="x\n"):
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(body.encode("utf-8"))

    def run(self, *args, prefix=""):
        r = subprocess.run(
            [BASH, "-c", f'{prefix}exec bash helpers/{SCRIPT.name} "$@"', "_", *args],
            capture_output=True, encoding="utf-8", cwd=self.root, timeout=120,
        )
        assert r.returncode == 0 and not r.stderr, r.stdout + r.stderr
        return r.stdout

    def process_counts(self):
        """Run with a logging shim in front of each external tool; return calls per tool."""
        log = self.root / "calls.log"
        for tool in COUNTED:
            real = subprocess.run(
                [BASH, "-c", f"command -v {tool}"], capture_output=True, encoding="utf-8", check=True, timeout=60,
            ).stdout.strip()
            self.write(f"shim/{tool}", f'#!/bin/sh\necho {tool} >> "$CALL_LOG"\nexec "{real}" "$@"\n')
            (self.root / "shim" / tool).chmod(0o755)
        log.write_bytes(b"")
        self.run(prefix='export CALL_LOG="$PWD/calls.log"; PATH="$PWD/shim:$PATH" ')
        calls = log.read_text().split()
        return {tool: calls.count(tool) for tool in set(calls)}


@requires_git_bash()
class OrphanTemplateScanTest(unittest.TestCase):
    def setUp(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        self.fx = Fixture(tmp)

    def test_each_resolvable_form_is_clean(self):
        for consumer, line in (
            ("agents/a.md", f"use {installed('t.md')}"),
            ("scripts/s.sh", '"$SCRIPT_DIR/../templates/t.md"'),
            ("CLAUDE.md", "see templates/t.md"),
            ("CLAUDE-md/x.md", "see templates/t.md"),
        ):
            with self.subTest(consumer=consumer):
                self.fx.write("templates/t.md")
                self.fx.write(consumer, line + "\n")
                self.assertIn(CLEAN, self.fx.run())
                self.assertEqual(self.fx.run("--quiet"), "")
                (self.fx.root / consumer).unlink()

    def test_unreferenced_and_prose_only_templates_are_orphans(self):
        self.fx.write("templates/runbook-template.md")  # not named in the scanner itself
        self.fx.write("agents/a.md", "the runbook-template.md file\n")
        out = self.fx.run("--quiet")
        self.assertIn(ORPHANS, out)
        self.assertIn("  · templates/runbook-template.md\n", out)
        self.assertIn("Suggested consumer: skills/shared/runbook/SKILL.md", out)
        self.assertNotIn(UNRESOLVED, out)

    def test_bare_reference_in_shipped_consumer_is_unreachable(self):
        self.fx.write("templates/t.md")
        self.fx.write("agents/a.md", "intro\nsee templates/t.md\n")
        out = self.fx.run()
        self.assertIn("templates/t.md — referenced, but no reference resolves at runtime", out)
        self.assertIn(UNRESOLVED, out)
        self.assertIn("  · agents/a.md:2 — bare `templates/t.md`\n", out)

    def test_messages_are_ordered_by_template_then_consumer(self):
        for name in ("a.md", "b.md"):
            self.fx.write(f"templates/{name}")
        self.fx.write("commands/c.md", "templates/a.md\n")
        self.fx.write("agents/z.md", "templates/b.md then templates/a.md\n")
        out = self.fx.run()
        found = [line.split()[1] + " " + line.split("`")[1] for line in out.splitlines() if "— bare" in line]
        self.assertEqual(
            found,
            ["agents/z.md:1 templates/a.md", "commands/c.md:1 templates/a.md", "agents/z.md:1 templates/b.md"],
        )

    def test_one_line_naming_two_templates_counts_for_both(self):
        for name in ("a.md", "b.md"):
            self.fx.write(f"templates/{name}")
        self.fx.write("agents/z.md", f"{installed('a.md')} and {installed('b.md')}\n")
        self.assertIn(CLEAN, self.fx.run())

    def test_process_count_does_not_grow_with_templates(self):
        self.fx.write("templates/t0.md")
        self.fx.write("agents/a.md", "templates/t0.md\n")
        few = self.fx.process_counts()
        self.assertGreater(few.get("grep", 0), 0, "the shims were not used")
        names = [f"t{i}.md" for i in range(15)]
        for name in names:
            self.fx.write(f"templates/{name}")
        self.fx.write("agents/a.md", "".join(f"templates/{n}\n" for n in names))
        self.assertEqual(self.fx.process_counts(), few)


if __name__ == "__main__":
    unittest.main()
