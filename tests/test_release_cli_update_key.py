"""The release guard never permits a manifest key different from the App trust key."""

import os
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

from devteam_support import REPO_ROOT


SCRIPT = REPO_ROOT / ".github" / "scripts" / "release" / "verify-cli-update-key-pair.cjs"


class CliUpdateKeyPairTest(unittest.TestCase):
    def keys(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            private = root / "private.pem"
            other = root / "other.pem"
            for path in (private, other):
                subprocess.run(["openssl", "genpkey", "-algorithm", "ED25519", "-out", str(path)], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            public = subprocess.run(["openssl", "pkey", "-in", str(private), "-pubout"], check=True, capture_output=True, text=True).stdout
            wrong = subprocess.run(["openssl", "pkey", "-in", str(other), "-pubout"], check=True, capture_output=True, text=True).stdout
            yield private.read_text(), public, wrong

    def run_guard(self, private=None, public=None):
        env = dict(os.environ)
        if private is not None:
            env["CLI_UPDATE_SIGNING_PRIVATE_KEY"] = private
        if public is not None:
            env["CLI_UPDATE_PUBLIC_KEY"] = public
        return subprocess.run(["node", str(SCRIPT)], env=env, capture_output=True, text=True)

    def test_private_key_is_confined_to_the_protected_manifest_signer(self):
        workflows = REPO_ROOT / ".github" / "workflows"
        for name in ("release.yml", "windows-cli.yml"):
            content = (workflows / name).read_text().split("\njobs:\n", 1)[1]
            jobs = list(re.finditer(r"^  ([a-zA-Z0-9_-]+):\n", content, re.MULTILINE))
            for index, match in enumerate(jobs):
                body = content[match.end():jobs[index + 1].start() if index + 1 < len(jobs) else len(content)]
                if "CLI_UPDATE_SIGNING_PRIVATE_KEY" not in body:
                    continue
                if "uses: ./.github/workflows/windows-cli.yml" in body:
                    self.assertNotIn("steps:", body)
                    continue
                self.assertEqual((name, match.group(1)), ("windows-cli.yml", "sign-update-manifest"))
                self.assertIn("environment: esigner-production", body)
                self.assertIn("contents: read", body)
                self.assertNotIn("contents: write", body)
                before_steps = body.split("    steps:", 1)[0]
                self.assertNotIn("CLI_UPDATE_SIGNING_PRIVATE_KEY", before_steps)
        publisher = (workflows / "windows-cli.yml").read_text().split("\n  publish:", 1)[1]
        self.assertNotIn("secrets.", publisher)
        self.assertNotIn("actions/checkout", publisher)

    def test_accepts_matching_ed25519_pair(self):
        private, public, _ = next(self.keys())
        self.assertEqual(self.run_guard(private, public).returncode, 0)

    def test_rejects_mismatch_and_missing_key(self):
        private, _, wrong = next(self.keys())
        self.assertNotEqual(self.run_guard(private, wrong).returncode, 0)
        self.assertNotEqual(self.run_guard(private, None).returncode, 0)


if __name__ == "__main__":
    unittest.main()
