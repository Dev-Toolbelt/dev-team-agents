"""helpers/store-shape-gate.py, offline: a throwaway git repo stands in for the tags."""

import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
GATE = REPO / "helpers" / "store-shape-gate.py"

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

    def gate(self, *published, lib=None):
        listing = self.root.parent / "published.txt"
        listing.write_text("".join(t + "\n" for t in published))
        extra = ["--lib", str(lib)] if lib else []
        return subprocess.run(
            [sys.executable, str(GATE), "--root", str(self.root), "--published-tags", str(listing), *extra],
            env=self.env, capture_output=True, text=True,
        )

    def attached(self, compat):
        lib = self.root.parent / "attached" / "scripts" / "lib"
        (lib / "devteam").mkdir(parents=True)
        (lib / "devteam" / "__init__.py").write_text("")
        if compat is not None:
            (lib / "devteam" / "compat.py").write_text(compat)
        return lib

    def test_lib_of_the_attached_commit_wins_over_the_root(self):
        self.app("app-v0.1.0", "  project: 1,\n  registry: 2,")
        lib = self.attached(COMPAT.replace('"registry": 2', '"registry": 3'))
        result = self.gate("app-v0.1.0", lib=lib)
        self.assertEqual(result.returncode, 1)
        self.assertIn("registry: CLI is at 3, the app declares 2", result.stderr)

    def test_attached_commit_without_compat_fails_closed(self):
        self.app("app-v0.1.0", "  project: 1,\n  registry: 2,")
        result = self.gate("app-v0.1.0", lib=self.attached(None))
        self.assertEqual(result.returncode, 2, result.stderr)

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


class WindowsCliAttachIsGated(unittest.TestCase):
    """A dispatch with `attach` publishes without passing through release.yml."""

    def setUp(self):
        text = (REPO / ".github" / "workflows" / "windows-cli.yml").read_text(encoding="utf-8")
        content = text.split("\njobs:\n", 1)[1]
        found = list(re.finditer(r"^  ([a-zA-Z0-9_-]+):\n", content, re.MULTILINE))
        ends = [m.start() for m in found[1:]] + [len(content)]
        self.jobs = {m.group(1): content[m.end():end] for m, end in zip(found, ends)}
        self.job = self.jobs["store-shape"]

    def needs(self, name):
        listed = re.search(r"(?m)^    needs: \[(.+)\]$", self.jobs[name]).group(1)
        return [n.strip() for n in listed.split(",")]

    def test_signing_and_publishing_wait_for_the_gate(self):
        self.assertIn("store-shape", self.needs("sign-update-manifest"))
        self.assertIn("sign-update-manifest", self.needs("publish"))
        for name in ("sign-update-manifest", "publish"):
            header = self.jobs[name].split("    steps:", 1)[0]
            self.assertNotRegex(header, r"always\(\)|failure\(\)|cancelled\(\)|continue-on-error")
        self.assertNotIn("continue-on-error", self.job)

    def test_only_publish_can_write(self):
        writers = [n for n, body in self.jobs.items() if "contents: write" in body]
        self.assertEqual(writers, ["publish"])
        self.assertIn("permissions:\n      contents: read\n", self.job)

    def test_runs_whenever_the_signer_does(self):
        condition = r"(?m)^    if: .+$"
        self.assertEqual(
            re.search(condition, self.job).group(0),
            re.search(condition, self.jobs["sign-update-manifest"]).group(0),
        )

    def test_reads_the_shapes_of_the_built_commit(self):
        self.assertIn(
            "ref: ${{ needs.windows-cli-installer.outputs.sha }}\n          path: attached", self.job
        )
        self.assertIn(
            'run: python3 helpers/store-shape-gate.py --lib "$GITHUB_WORKSPACE/attached/scripts/lib"', self.job
        )
        self.assertIn("fetch-depth: 0", self.job)
        self.assertNotIn("inputs.tag", self.job)

    def test_an_empty_commit_is_refused_before_any_checkout(self):
        guard = self.job.index("grep -Eq '^[0-9a-f]{40}$'")
        self.assertLess(guard, self.job.index("actions/checkout@"))

    def test_actions_are_pinned_and_scripts_interpolate_nothing(self):
        for ref in re.findall(r"uses: \S+@(\S+)", self.job):
            self.assertRegex(ref, r"^[0-9a-f]{40}$")
        for script in re.findall(r"(?m)^        run: (\|\n(?:          .*\n)+|.+)", self.job):
            self.assertNotIn("${{", script)


if __name__ == "__main__":

    unittest.main()
