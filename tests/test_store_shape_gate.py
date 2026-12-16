"""helpers/store-shape-gate.py, offline: a throwaway git repo stands in for the tags."""

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

GATE = Path(__file__).resolve().parents[1] / "helpers" / "store-shape-gate.py"

COMPAT = 'def store_schemas():\n    return {"project": 1, "registry": 2}\n'


def declaration(body):
    return (
        "/** `APP_STORE_SCHEMAS` is this app's own constant. */\n"
        "export const APP_STORE_SCHEMAS: Readonly<Record<string, number>> = Object.freeze({\n"
        + body + "\n});\n"
    )


class StoreShapeGate(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "repo"
        package = self.root / "scripts" / "lib" / "devteam"
        package.mkdir(parents=True)
        (package / "__init__.py").write_text("")
        (package / "compat.py").write_text(COMPAT)
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        self.env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
        self.env.pop("PYTHONPATH", None)
        self.git("init", "-q")

    def git(self, *args):
        subprocess.run(
            ["git", "-c", "user.name=t", "-c", "user.email=t@example.test", *args],
            cwd=self.root, env=self.env, check=True, capture_output=True,
        )

    def app(self, tag, body):
        path = self.root / "app" / "src" / "cli" / "declaration.ts"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(declaration(body))
        self.git("add", "-A")
        self.git("commit", "-q", "--allow-empty", "-m", tag)
        self.git("tag", tag)

    def gate(self, *published):
        listing = self.root.parent / "published.txt"
        listing.write_text("".join(t + "\n" for t in published))
        return subprocess.run(
            [sys.executable, str(GATE), "--root", str(self.root), "--published-tags", str(listing)],
            env=self.env, capture_output=True, text=True,
        )

    def test_app_declares_all(self):
        self.app("app-v0.1.0", "  project: 1,\n  registry: 2,")
        result = self.gate("app-v0.1.0")
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_app_ahead_or_with_extra_keys(self):
        self.app("app-v0.1.0", "  project: 3, // newer\n  registry: 2,\n  extra: 1,")
        self.assertEqual(self.gate("app-v0.1.0").returncode, 0)

    def test_missing_key(self):
        self.app("app-v0.1.0", "  project: 1,")
        result = self.gate("app-v0.1.0")
        self.assertEqual(result.returncode, 1)
        self.assertIn("registry: CLI is at 2, the app does not declare it", result.stderr)

    def test_lower_version(self):
        self.app("app-v0.1.0", "  project: 1,\n  registry: 1,")
        result = self.gate("app-v0.1.0")
        self.assertEqual(result.returncode, 1)
        self.assertIn("registry: CLI is at 2, the app declares 1", result.stderr)

    def test_reads_the_tag_and_not_the_working_tree(self):
        self.app("app-v0.1.0", "  project: 1,")
        path = self.root / "app" / "src" / "cli" / "declaration.ts"
        path.write_text(declaration("  project: 1,\n  registry: 2,"))
        self.assertEqual(self.gate("app-v0.1.0").returncode, 1)

    def test_tag_without_a_published_entry_is_ignored(self):
        self.app("app-v0.1.0", "  project: 1,")
        self.app("app-v0.2.0", "  project: 1,\n  registry: 2,")
        self.assertEqual(self.gate("app-v0.1.0", "v9.9.9").returncode, 1)

    def test_highest_version_wins_numerically(self):
        self.app("app-v0.10.0", "  project: 1,\n  registry: 2,")
        self.app("app-v0.9.0", "  project: 1,")
        self.assertEqual(self.gate("app-v0.9.0", "app-v0.10.0").returncode, 0)

    def test_no_app_tag_fails_closed(self):
        result = self.gate("v2.57.0")
        self.assertEqual(result.returncode, 2)
        self.assertIn("no published app-v", result.stderr)

    def test_published_tag_missing_from_git(self):
        self.app("app-v0.1.0", "  project: 1,\n  registry: 2,")
        self.assertEqual(self.gate("app-v0.5.0").returncode, 2)

    def test_unreadable_entry(self):
        self.app("app-v0.1.0", "  project: 1,\n  ...OTHER,\n  registry: 2,")
        result = self.gate("app-v0.1.0")
        self.assertEqual(result.returncode, 2)
        self.assertIn("cannot read the entry", result.stderr)


if __name__ == "__main__":
    unittest.main()
