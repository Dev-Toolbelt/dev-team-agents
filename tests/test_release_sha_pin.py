"""A release builds, signs and publishes one commit: the one `ci-passed` validated.

A tag can move while its release run is in flight, so no job may re-resolve the tag to
decide what it builds, and every publishing step re-checks the tag first.
"""

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from devteam_support import BASH, REPO_ROOT
from test_mac_release import feed_text, helper


WORKFLOWS = REPO_ROOT / ".github" / "workflows"


def jobs(name):
    content = (WORKFLOWS / name).read_text(encoding="utf-8").split("\njobs:\n", 1)[1]
    found = list(re.finditer(r"^  ([a-zA-Z0-9_-]+):\n", content, re.MULTILINE))
    ends = [m.start() for m in found[1:]] + [len(content)]
    return {m.group(1): content[m.end():end] for m, end in zip(found, ends)}


class ReleaseShaPinTest(unittest.TestCase):
    def setUp(self):
        self.release = jobs("release.yml")
        self.cli = jobs("windows-cli.yml")
        self.winget = jobs("winget-manifests.yml")

    def test_every_release_checkout_is_the_validated_commit(self):
        # ci-passed is the validator; app-prepare needs the local tag ref and asserts instead.
        for name, body in self.release.items():
            if "actions/checkout@" not in body or name in ("ci-passed", "app-prepare"):
                continue
            self.assertEqual(body.count("actions/checkout@"), body.count("ref: ${{ github.sha }}"), name)
        prepare = self.release["app-prepare"]
        self.assertIn('if [ "$HEAD_SHA" != "$GITHUB_SHA" ]', prepare)
        self.assertLess(prepare.index("$HEAD_SHA"), prepare.index("node scripts/release-guard.mjs"))

    def test_reusable_workflows_receive_the_validated_commit(self):
        for name, body in self.release.items():
            if "uses: ./.github/workflows/" in body:
                self.assertIn("sha: ${{ github.sha }}", body, name)

    def test_cli_checkouts_do_not_re_resolve_the_tag_when_a_sha_is_known(self):
        self.assertIn('CHECKOUT_REF=${INPUT_SHA:-refs/tags/$INPUT_TAG}', self.cli["windows-cli-installer"])
        self.assertIn(
            "ref: ${{ inputs.sha || format('refs/tags/{0}', inputs.tag) }}", self.cli["macos-cli-payloads"]
        )
        signer = self.cli["sign-update-manifest"]
        self.assertIn("ref: ${{ needs.windows-cli-installer.outputs.sha }}", signer)
        self.assertNotIn("refs/tags/", signer)
        self.assertIn("ref: ${{ inputs.sha || inputs.tag }}", self.winget["render"])

    def test_signer_refuses_mixed_commits_before_anything_else(self):
        signer = self.cli["sign-update-manifest"]
        guard = signer.index('[ "$INSTALLER_SHA" != "$PAYLOAD_SHA" ]')
        self.assertLess(guard, signer.index("actions/checkout@"))
        self.assertLess(guard, signer.index("secrets.CLI_UPDATE_SIGNING_PRIVATE_KEY"))

    def test_payloads_stay_parallel_to_the_windows_build(self):
        header = self.cli["macos-cli-payloads"].split("    steps:", 1)[0]
        self.assertNotRegex(header, r"(?m)^    needs:")

    def test_formula_digest_is_bound_to_the_validated_commit(self):
        bump = self.release["bump-homebrew-formula"]
        self.assertIn('if [ "$ARCHIVE_SHA" != "$GITHUB_SHA" ]', bump)
        self.assertLess(bump.index("get-tar-commit-id"), bump.index("sha256sum release.tar.gz"))

    def test_tap_is_not_written_for_a_moved_tag(self):
        tap = self.release["publish-homebrew-tap"]
        self.assertLess(tap.index('[ "$TAG_SHA" != "$GITHUB_SHA" ]'), tap.index('push --quiet origin'))

    def test_release_publishers_recheck_the_tag_before_upload_and_before_publish(self):
        cases = (
            (self.cli["publish"], "tag_is_built_commit"),
            (self.release["app-publish"], "tag_is_validated_commit"),
        )
        for body, check in cases:
            self.assertLess(body.index(check + " || exit 1"), body.index("gh release create"))
            recheck = body.index("out=$({} 2>&1) || rc=$?".format(check))
            self.assertLess(body.index("gh release upload"), recheck)
            self.assertLess(recheck, body.index("--draft=false 2>&1"))
            # Only a moved tag (2) aborts the loop; a failed lookup (1) is retried.
            self.assertIn('if [ "$rc" -eq 2 ]; then echo "$out"; exit 1; fi', body)
            self.assertIn('if [ "$rc" -eq 0 ] && out=$(gh release edit', body)

    def test_a_dispatch_cannot_choose_the_commit(self):
        content = (WORKFLOWS / "windows-cli.yml").read_text(encoding="utf-8")
        dispatch = content.split("  workflow_dispatch:\n", 1)[1].split("\npermissions:", 1)[0]
        self.assertIn("      tag:", dispatch)
        self.assertNotIn("sha:", dispatch)

    def test_the_mac_files_are_checked_against_the_validated_commit(self):
        self.assertIn('--commit "$GITHUB_SHA"', self.release["app-collect-mac"])


SHA = "c" * 40
VERSION = "1.2.3"
INSTALLERS = ["dev-team-agents-Setup-%s%s.exe" % (VERSION, suffix) for suffix in ("", "-x64", "-arm64")]
MAC_FILES = ["dev-team-agents-%s.dmg" % VERSION, "dev-team-agents-%s-mac.zip" % VERSION, "latest-mac.yml"]

# Holds the one release in release.json; a `fail-publish` file makes publishing fail.
GH = """#!{python}
import hashlib, json, os, shutil, sys
t = {t!r}
args = sys.argv[1:]
with open(t + "/gh.log", "a") as f:
    f.write(" ".join(args[:2]) + "\\n")
with open(t + "/gh.full", "a") as f:
    f.write(" ".join(args) + "\\n")
def load():
    with open(t + "/release.json") as f:
        return json.load(f)
def save(value):
    with open(t + "/release.json", "w") as f:
        json.dump(value, f)
if args[0] == "api" and "/commits/" in args[1]:
    print({sha!r})
elif args[0] == "api":
    if os.path.exists(t + "/release.json"):
        print(json.dumps(load(), separators=(",", ":")))
elif args[1] == "create":
    save({{"tag_name": args[2], "draft": True, "assets": []}})
elif args[1] == "view":
    print("true" if load()["draft"] else "false")
elif args[1] == "download":
    # As gh does: the assets that match a pattern arrive, a pattern without one is skipped.
    target = args[args.index("--dir") + 1]
    wanted = [args[i + 1] for i, a in enumerate(args) if a == "--pattern"]
    with open(t + "/patterns", "w") as f:
        f.write("\\n".join(wanted))
    os.makedirs(target)
    for asset in load()["assets"]:
        if asset["name"] in wanted:
            shutil.copy(os.path.join(t, "assets", asset["name"]), target)
else:
    current = load()
    if args[1] == "upload":
        for name in [a for a in args[3:] if a != "--clobber"]:
            with open(name, "rb") as f:
                data = f.read()
            current["assets"] = [a for a in current["assets"] if a["name"] != name]
            found = "sha256:" + hashlib.sha256(data).hexdigest()
            if os.path.exists(t + "/corrupt-upload"):
                found = "sha256:" + "0" * 64
            current["assets"].append({{"name": name, "size": len(data), "digest": found}})
    elif args[1] == "delete-asset":
        current["assets"] = [a for a in current["assets"] if a["name"] != args[3]]
    elif "--draft=false" in args:
        if os.path.exists(t + "/fail-publish"):
            sys.exit("gh: forced failure")
        current["draft"] = False
    save(current)
"""


@unittest.skipUnless(os.name == "posix" and BASH, "runs the job's bash against a #! fake gh")
class AppPublishScriptTest(unittest.TestCase):
    """The publishing step of app-publish, run as written against a fake `gh`."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.t = Path(temp.name).resolve()
        (self.t / "shim").mkdir()
        (self.t / "release").mkdir()
        for name, text in (("gh", GH.format(python=sys.executable, t=str(self.t), sha=SHA)),
                           ("sleep", "#!/bin/sh\nexit 0\n")):
            path = self.t / "shim" / name
            path.write_text(text, encoding="utf-8")
            path.chmod(0o755)
        blockmaps = [name + ".blockmap" for name in INSTALLERS]
        for name in MAC_FILES + INSTALLERS + blockmaps + ["SHA256SUMS.txt", "latest.yml"]:
            (self.t / "release" / name).write_text(name, encoding="utf-8")
        step = jobs("release.yml")["app-publish"].split("- name: Publish the release", 1)[1]
        body = step.split("        run: |\n", 1)[1]
        self.script = re.sub(r"(?m)^ {10}", "", body.split("\n  # Only for a Mac build", 1)[0])
        self.draft([{"name": "mac-build.json"}] + [{"name": name} for name in MAC_FILES])

    def draft(self, assets, draft=True):
        (self.t / "release.json").write_text(
            json.dumps({"tag_name": "app-v" + VERSION, "draft": draft, "assets": assets}), encoding="utf-8")

    def release(self):
        return json.loads((self.t / "release.json").read_text(encoding="utf-8"))

    def publish(self, signed="true"):
        env = {"PATH": str(self.t / "shim") + os.pathsep + os.environ["PATH"], "HOME": str(self.t),
               "GH_REPO": "acme/thing", "TAG": "app-v" + VERSION, "VERSION": VERSION, "MAC_NOTARISED": "true",
               "WIN_SIGNED": signed, "GITHUB_SHA": SHA, "GITHUB_WORKSPACE": str(REPO_ROOT)}
        return subprocess.run([BASH, "-c", self.script], cwd=str(self.t / "release"), env=env,
                              capture_output=True, text=True, timeout=120)

    def assert_published(self, signed=True):
        current = self.release()
        self.assertIs(current["draft"], False)
        expected = MAC_FILES + INSTALLERS + ["SHA256SUMS.txt"]
        if signed:
            expected += ["latest.yml"] + [name + ".blockmap" for name in INSTALLERS]
        self.assertEqual(sorted(a["name"] for a in current["assets"]), sorted(expected))

    def test_the_draft_is_completed_and_published_without_the_manifest(self):
        for signed in ("true", "false"):
            with self.subTest(signed=signed):
                self.draft([{"name": "mac-build.json"}])
                done = self.publish(signed)
                self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
                self.assert_published(signed == "true")

    def test_an_app_release_is_never_latest_and_the_prerelease_flag_follows_the_signing(self):
        for signed, prerelease in (("true", "false"), ("false", "true")):
            with self.subTest(signed=signed):
                self.draft([{"name": "mac-build.json"}])
                (self.t / "gh.full").write_text("", encoding="utf-8")
                done = self.publish(signed)
                self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
                edits = [line for line in (self.t / "gh.full").read_text(encoding="utf-8").splitlines()
                         if line.startswith("release edit")]
                self.assertEqual(len(edits), 2)
                self.assertTrue(edits[0].endswith("--prerelease=" + prerelease), edits[0])
                self.assertEqual(edits[1], "release edit app-v%s --latest=false --draft=false" % VERSION)

    def test_a_draft_that_does_not_hold_the_verified_files_is_not_published(self):
        (self.t / "corrupt-upload").write_text("x", encoding="utf-8")
        done = self.publish()
        self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
        self.assertIn("(digest)", done.stderr)
        self.assertIs(self.release()["draft"], True)

    def test_a_re_run_succeeds_after_the_manifest_is_already_gone(self):
        (self.t / "fail-publish").write_text("x", encoding="utf-8")
        done = self.publish()
        self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
        self.assertNotIn("mac-build.json", [a["name"] for a in self.release()["assets"]])
        self.assertIs(self.release()["draft"], True)
        (self.t / "fail-publish").unlink()
        done = self.publish()
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assert_published()

    def test_a_published_release_or_an_unexpected_asset_stops_before_any_write(self):
        for assets, draft in (([], False), ([{"name": "evil.sh"}], True)):
            with self.subTest(draft=draft):
                self.draft(assets, draft)
                done = self.publish()
                self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
                log = (self.t / "gh.log").read_text(encoding="utf-8").splitlines()
                self.assertEqual([line for line in log if line.startswith("release ")], [])


@unittest.skipUnless(os.name == "posix" and BASH, "runs the job's bash against a #! fake gh")
class CollectMacScriptTest(unittest.TestCase):
    """The download and verify steps of app-collect-mac, run as written."""

    NAMES = MAC_FILES + ["mac-build.json"]

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.t = Path(temp.name).resolve()
        assets = self.t / "assets"
        scripts = self.t / "checkout" / ".github" / "scripts" / "release"
        for directory in (self.t / "shim", assets, scripts):
            directory.mkdir(parents=True)
        shutil.copy(str(REPO_ROOT / ".github" / "scripts" / "release" / "mac_release.py"), str(scripts))
        gh = self.t / "shim" / "gh"
        gh.write_text(GH.format(python=sys.executable, t=str(self.t), sha=SHA), encoding="utf-8")
        gh.chmod(0o755)
        for name in MAC_FILES[:2]:
            (assets / name).write_bytes(name.encode("ascii"))
        (assets / "latest-mac.yml").write_bytes(feed_text(assets).encode("utf-8"))
        done = helper("write", "--dir", assets, "--version", VERSION, "--commit", SHA)
        self.assertEqual(done.returncode, 0, done.stderr)

    def draft(self, names, draft=True):
        (self.t / "release.json").write_text(json.dumps(
            {"tag_name": "app-v" + VERSION, "draft": draft, "assets": [{"name": n} for n in names]}),
            encoding="utf-8")

    def step(self, name):
        block = jobs("release.yml")["app-collect-mac"].split("- name: " + name, 1)[1]
        body = block.split("\n      - name:", 1)[0].split("        run: |\n", 1)[1]
        env = {"PATH": str(self.t / "shim") + os.pathsep + os.environ["PATH"], "HOME": str(self.t),
               "TAG": "app-v" + VERSION, "VERSION": VERSION, "GITHUB_REPOSITORY": "acme/thing",
               "GITHUB_SHA": SHA, "GITHUB_OUTPUT": str(self.t / "output")}
        return subprocess.run([BASH, "-c", re.sub(r"(?m)^ {10}", "", body)], cwd=str(self.t / "checkout"),
                              env=env, capture_output=True, text=True, timeout=120)

    def test_no_draft_release_stops_before_the_download(self):
        for published, message in ((False, "No draft release"), (True, "already published")):
            with self.subTest(published=published):
                if published:
                    self.draft(self.NAMES, draft=False)
                done = self.step("Download the Mac files")
                self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
                self.assertIn(message, done.stdout + done.stderr)
                self.assertNotIn("release download", (self.t / "gh.log").read_text(encoding="utf-8"))

    def test_a_draft_gives_exactly_the_four_files_and_they_verify(self):
        self.draft(self.NAMES + ["other.bin"])
        done = self.step("Download the Mac files")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        patterns = (self.t / "patterns").read_text(encoding="utf-8").splitlines()
        self.assertEqual(sorted(patterns), sorted(self.NAMES))
        self.assertEqual(sorted(os.listdir(self.t / "checkout" / "mac")), sorted(self.NAMES))
        done = self.step("Check the commit")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertEqual((self.t / "output").read_text(encoding="utf-8"), "notarised=true\n")

    def test_a_draft_without_the_manifest_is_refused_by_the_verify_step(self):
        self.draft(MAC_FILES)
        done = self.step("Download the Mac files")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        done = self.step("Check the commit")
        self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
        self.assertIn("not uploaded completely", done.stderr)
        self.assertFalse((self.t / "output").exists(), "nothing is reported as notarised")


if __name__ == "__main__":
    unittest.main()
