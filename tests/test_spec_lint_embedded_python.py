"""spec_lint.py imports its scripts/lib siblings on a Python that leaves the script's directory off sys.path."""

import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from devteam_support import REPO_ROOT
from test_installers_embedded_python import _make_pth_python


@unittest.skipIf(os.name == "nt", "builds the interpreter with a symlink; Windows has the embedded Python itself")
class SpecLintUnderEmbeddedPythonTest(unittest.TestCase):
    def test_a_gated_project_is_linted_through_every_sibling_import(self):
        tmp = Path(tempfile.mkdtemp(prefix="spec-lint-embedded-"))
        self.addCleanup(shutil.rmtree, str(tmp), ignore_errors=True)
        python = _make_pth_python(tmp / "bin")
        repo = tmp / "app"
        files = {
            ".dev-team-agents/project.json": json.dumps(
                {"schema": 1, "project_id": "8f14e45f-ea0c-4c2b-9c1f-2b1f9a7d3e10",
                 "context_paths": ["docs"], "docs_layout": "gated"}
            ),
            "docs/specs/checkout.md": "---\nstatus: approved\ntouches: [frontend]\ndepends_on: [cart]\n---\n"
                                      "\n### Acceptance Criteria\n\n**Scenario S1: pays**\n",
            "docs/backlog/sprints/pay-sprint-1.md": "# Sprint 1\n\n### TASK-001 — Pay\n"
                                                    "**Spec**: `docs/specs/checkout.md`\n**Status**: [ ] Pending\n",
        }
        for relative, text in files.items():
            path = repo / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")

        result = subprocess.run(
            [str(python), str(REPO_ROOT / "scripts" / "lib" / "spec_lint.py"), str(repo)],
            cwd=str(tmp),
            env=dict(os.environ, DEVTEAM_HOME=str(tmp / "devteam-home"), PYTHONDONTWRITEBYTECODE="1"),
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=120,
        )

        output = (result.stdout + result.stderr).decode("utf-8", "replace")
        self.assertNotIn("Traceback", output)
        self.assertNotIn("ModuleNotFoundError", output)
        self.assertEqual(result.returncode, 1, output)
        self.assertIn("depends_on 'cart'", output)
        self.assertIn("[NOT-READY] TASK-001", output)


if __name__ == "__main__":
    unittest.main()
