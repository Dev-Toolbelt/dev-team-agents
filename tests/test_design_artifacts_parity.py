"""Provider parity: every provider's bound project can reach the design-flow artifacts.

Runs the real bind (and so the real installers) per provider, in vendored mode so the
files are real content rather than links into the store.
"""

import json
import os
import shutil
import unittest

from devteam_support import REPO_ROOT, StoreTestCase, requires_bash

from devteam import bind, providers, versions

#: Where each provider's project tree carries the shipped skills. Claude is the identity
#: case: its skills come straight from the vendored framework tree.
SKILL_ROOTS = {
    "claude": ".dev-team-agents/skills",
    "opencode": ".dev-team-agents/skills",
    "codex": ".dev-team-agents/skills",
}

#: Tools each provider's installer needs; a missing one skips that provider.
TOOLS = {"claude": (), "opencode": ("bash", "python3", "jq"), "codex": ("bash", "python3")}

HEADINGS = ("## Canonical Version", "## Design Consumption")


@requires_bash()
class DesignArtifactsParityTest(StoreTestCase):
    def setUp(self):
        super().setUp()
        versions.install_from_tree(REPO_ROOT, version="9.9.9", force=True, make_current=True)
        self._home = os.environ.get("HOME")
        fake_home = self.tmp / "fake-home"
        fake_home.mkdir()
        os.environ["HOME"] = str(fake_home)
        self.addCleanup(self._restore_home)

    def _restore_home(self):
        if self._home is None:
            os.environ.pop("HOME", None)
        else:
            os.environ["HOME"] = self._home

    def test_every_provider_has_a_case(self):
        self.assertEqual(set(SKILL_ROOTS), set(providers.ALL_PROVIDERS))
        self.assertEqual(set(TOOLS), set(providers.ALL_PROVIDERS))

    def test_each_provider_receives_the_design_flow_artifacts(self):
        for provider in providers.ALL_PROVIDERS:
            missing = [t for t in TOOLS[provider] if shutil.which(t) is None]
            if missing:
                continue
            with self.subTest(provider=provider):
                root = self.new_project("design-" + provider)
                bind.bind(root, provider_names=[provider], mode="vendored")
                dta = root / ".dev-team-agents"

                templates = list(dta.rglob("screen-map-template.md"))
                self.assertTrue(templates, "no screen-map template reached " + provider)

                skill = root / SKILL_ROOTS[provider] / "shared" / "doc-flow" / "SKILL.md"
                self.assertTrue(skill.is_file(), str(skill))
                text = skill.read_text(encoding="utf-8")
                for heading in HEADINGS:
                    self.assertIn(heading, text)

                maps = list(dta.rglob("doc-layouts.json"))
                self.assertTrue(maps, "no doc-layouts map reached " + provider)
                self.assertIn("design-map", json.loads(maps[0].read_text(encoding="utf-8"))["docs"])


if __name__ == "__main__":
    unittest.main()
