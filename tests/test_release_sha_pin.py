"""A release builds, signs and publishes one commit: the one `ci-passed` validated.

A tag can move while its release run is in flight, so no job may re-resolve the tag to
decide what it builds, and every publishing step re-checks the tag first.
"""

import re
import unittest

from devteam_support import REPO_ROOT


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


if __name__ == "__main__":
    unittest.main()
