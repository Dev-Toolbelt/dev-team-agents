"""The release guard never permits a manifest key different from the App trust key."""

import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from devteam_support import REPO_ROOT


SCRIPT = REPO_ROOT / ".github" / "scripts" / "release" / "verify-cli-update-key-pair.cjs"


NODE = shutil.which("node")
COMMITTED_CHECK = REPO_ROOT / ".github" / "scripts" / "release" / "check-cli-update-key.cjs"
COMMITTED_KEY = REPO_ROOT / "packaging" / "cli-update-public-key.pem"

# Throwaway public keys, made by node at run time so that no openssl is needed.
GENERATE = """
const { generateKeyPairSync } = require('node:crypto');
const pair = (type, options) => generateKeyPairSync(type, options).publicKey.export({ type: 'spki', format: 'pem' });
console.log(JSON.stringify([pair('ed25519'), pair('ed25519'), pair('rsa', { modulusLength: 2048 })]));
"""


@unittest.skipUnless(NODE, "node is not installed")
class CommittedKeyCheckTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        done = subprocess.run([NODE, "-e", GENERATE], check=True, capture_output=True, text=True, timeout=60)
        cls.key, cls.other, cls.rsa = json.loads(done.stdout)

    def check(self, committed, secret):
        env = {k: v for k, v in os.environ.items() if k != "CLI_UPDATE_PUBLIC_KEY"}
        if secret is not None:
            env["CLI_UPDATE_PUBLIC_KEY"] = secret
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "key.pem"
            path.write_bytes(committed.encode("ascii"))
            return subprocess.run([NODE, str(COMMITTED_CHECK), str(path)], env=env, capture_output=True,
                                  text=True, timeout=60)

    def test_the_same_key_passes_whatever_its_line_endings(self):
        for secret in (self.key, self.key.strip(), self.key.replace("\n", "\r\n")):
            done = self.check(self.key, secret)
            self.assertEqual(done.returncode, 0, done.stderr)

    def test_a_different_key_is_refused(self):
        done = self.check(self.key, self.other)
        self.assertEqual(done.returncode, 1)
        self.assertIn("differs from the CLI_UPDATE_PUBLIC_KEY secret", done.stderr)

    def test_a_missing_secret_is_refused(self):
        for secret in (None, ""):
            done = self.check(self.key, secret)
            self.assertNotEqual(done.returncode, 0)
            self.assertIn("are required", done.stderr)

    def test_a_key_that_is_not_ed25519_is_refused_on_either_side(self):
        for committed, secret in ((self.rsa, self.rsa), (self.key, self.rsa), (self.rsa, self.key)):
            done = self.check(committed, secret)
            self.assertNotEqual(done.returncode, 0)
            self.assertIn("must be an Ed25519 public key", done.stderr)

    def test_the_committed_key_is_one_ed25519_public_key(self):
        text = COMMITTED_KEY.read_text(encoding="ascii")
        self.assertNotIn("PRIVATE", text)
        self.assertEqual(text.count("-----BEGIN PUBLIC KEY-----"), 1)
        done = self.check(text, text)
        self.assertEqual(done.returncode, 0, done.stderr)


STAMP = REPO_ROOT / ".github" / "scripts" / "release" / "stamp-cli-update-key.cjs"

# One pair, in every shape the two scripts may be handed.
SHAPES = """
const { generateKeyPairSync } = require('node:crypto');
const { publicKey, privateKey } = generateKeyPairSync('ed25519');
const pem = publicKey.export({ type: 'spki', format: 'pem' });
const der = publicKey.export({ type: 'spki', format: 'der' });
const secret = privateKey.export({ type: 'pkcs8', format: 'pem' });
const wrap = (bytes) => `-----BEGIN PUBLIC KEY-----\\n${bytes.toString('base64')}\\n-----END PUBLIC KEY-----\\n`;
console.log(JSON.stringify({ pem, refused: {
  private: secret,
  encrypted: privateKey.export({ type: 'pkcs8', format: 'pem', cipher: 'aes-256-cbc', passphrase: 'run-time' }),
  'public then private': pem + secret,
  'private then public': secret + pem,
  'two public blocks': pem + pem,
  'text before': 'key:\\n' + pem,
  'text after': pem + 'trailing',
  'private bytes in a public block': wrap(privateKey.export({ type: 'pkcs8', format: 'der' })),
  'bytes after the key': wrap(Buffer.concat([der, Buffer.from('extra')])),
  'not base64': '-----BEGIN PUBLIC KEY-----\\n!!!!\\n-----END PUBLIC KEY-----\\n',
} }));
"""


@unittest.skipUnless(NODE, "node is not installed")
class PublicKeyOnlyTest(unittest.TestCase):
    UNTOUCHED = b"export const CLI_UPDATE_PUBLIC_KEY = undefined;\n"

    @classmethod
    def setUpClass(cls):
        done = subprocess.run([NODE, "-e", SHAPES], check=True, capture_output=True, text=True, timeout=60)
        shapes = json.loads(done.stdout)
        cls.pem, cls.refused = shapes["pem"], shapes["refused"]

    def run_script(self, script, target_bytes, secret):
        env = dict(os.environ, CLI_UPDATE_PUBLIC_KEY=secret)
        env.pop("WIN_SIGNER_PUBLISHER", None)
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "target"
            target.write_bytes(target_bytes)
            done = subprocess.run([NODE, str(script), str(target)], env=env, capture_output=True,
                                  text=True, timeout=60)
            return done, target.read_bytes()

    def assert_refused(self, done, *values):
        # assertTrue, not assertEqual or assertNotIn: a failure must not print key material.
        self.assertTrue(done.returncode != 0, "the script accepted the value")
        output = done.stdout + done.stderr
        self.assertTrue("must be an Ed25519 public key" in output, "no refusal message")
        for value in values:
            for line in value.splitlines():
                if len(line) >= 16 and not line.startswith("-----"):
                    self.assertFalse(line[:16] in output, "the output quotes the value")

    def test_stamp_refuses_anything_but_one_public_block(self):
        for name, value in self.refused.items():
            with self.subTest(name):
                done, target = self.run_script(STAMP, self.UNTOUCHED, value)
                self.assert_refused(done, value)
                self.assertTrue(target == self.UNTOUCHED, "the target file was changed")

    def test_check_refuses_anything_but_one_public_block_on_either_side(self):
        for name, value in self.refused.items():
            for side, committed, secret in (("secret", self.pem, value), ("committed", value, self.pem)):
                with self.subTest(name, side=side):
                    done, _ = self.run_script(COMMITTED_CHECK, committed.encode("ascii"), secret)
                    self.assert_refused(done, value)

    def test_both_accept_the_key_with_crlf_and_surrounding_whitespace(self):
        written = "CLI_UPDATE_PUBLIC_KEY: string | undefined = {};".format(json.dumps(self.pem))
        for secret in (self.pem, self.pem.strip(), self.pem.replace("\n", "\r\n"), "\n  " + self.pem + "\r\n\r\n"):
            done, target = self.run_script(STAMP, self.UNTOUCHED, secret)
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertIn(written, target.decode("utf-8"))
            done, _ = self.run_script(COMMITTED_CHECK, self.pem.replace("\n", "\r\n").encode("ascii"), secret)
            self.assertEqual(done.returncode, 0, done.stderr)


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

    def test_rejects_the_private_key_in_place_of_the_public_one_without_printing_it(self):
        private, public, _ = next(self.keys())
        for value in (private, public + private):
            done = self.run_guard(private, value)
            self.assertTrue(done.returncode != 0, "the private key was accepted")
            body = private.splitlines()[1][:16]
            self.assertFalse(body in done.stdout + done.stderr, "the output quotes the key")

    def test_rejects_mismatch_and_missing_key(self):
        private, _, wrong = next(self.keys())
        self.assertNotEqual(self.run_guard(private, wrong).returncode, 0)
        self.assertNotEqual(self.run_guard(private, None).returncode, 0)


if __name__ == "__main__":
    unittest.main()
