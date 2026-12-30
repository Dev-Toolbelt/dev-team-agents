"""Plugin settings of the project never decide what a sync accepts (ADR-0073 section 3)."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from devteam_support import requires_git_bash  # noqa: E402
from run_baseline_support import write_files, set_plugins, ProjectInputsBase  # noqa: E402

from devteam import plugin_instructions, plugin_mcp, plugins, providers, run_baseline, versions, workflow  # noqa: E402


@requires_git_bash()
class ProjectInputsTest(ProjectInputsBase):
    """Project files a step can write and no protected path covers must not decide what is accepted."""

    def test_a_plugin_turned_on_during_the_run_is_not_accepted(self):
        for provider in providers.ALL_PROVIDERS:
            self.require_tools(provider)
            with self.subTest(provider=provider):
                root, record, was, warned = self.settled(
                    "on-" + provider, provider, during=lambda r: set_plugins(r, True))
                self.assert_refused(root, record, was, warned)
                self.assertIn("settings of codegraph, context-mode", warned)

    def test_a_plugin_turned_off_during_the_run_is_not_accepted(self):
        for provider in providers.ALL_PROVIDERS:
            self.require_tools(provider)
            with self.subTest(provider=provider):
                self.assert_refused(*self.settled(
                    "off-" + provider, provider, before=self.plugins_on, during=lambda r: set_plugins(r, False)))

    def test_a_leftover_entry_of_a_provider_not_bound_here_vouches_for_nothing(self):
        """A teammate's committed config holds the plugin; the step then turns it on here."""
        for provider in providers.ALL_PROVIDERS:
            self.require_tools(provider)
        donors = {}
        for provider in providers.ALL_PROVIDERS:
            donor, project_id = self.bound("donor-" + provider, provider)
            self.plugins_on(donor, project_id)
            donors[provider] = donor
        shipped, _ = plugins.discover(versions.require("9.9.8"))
        for provider in providers.ALL_PROVIDERS:
            leftovers = {}
            for other in providers.ALL_PROVIDERS:
                if other == provider:
                    continue
                for rel in (plugin_mcp.FILES[other], plugin_instructions.FILES[other]):
                    if rel == plugin_instructions.FILES[provider]:
                        continue  # the bound provider's own file
                    with self.subTest(bound=provider, unbound=other, file=rel):
                        text = (donors[other] / rel).read_text(encoding="utf-8")
                        folder = self.tmp / "only-{}-{}-{}".format(provider, other, Path(rel).name)
                        write_files(folder, {rel: text})
                        held = run_baseline.read_shared(folder, workflow.snapshot_protected(folder))
                        self.assertIn("codegraph", run_baseline._wired(held, shipped, (other,)))
                        self.assertEqual(run_baseline._wired(held, shipped, (provider,)), set())
                        leftovers[rel] = text
            # The sync passes the bound providers: every other one's leftovers at once.
            with self.subTest(bound=provider):
                self.assert_refused(*self.settled(
                    "left-" + provider, provider,
                    before=lambda root, _: write_files(root, leftovers),
                    during=lambda root: set_plugins(root, True)))

    def test_plugins_on_before_the_run_keep_it_resumable(self):
        for provider in providers.ALL_PROVIDERS:
            self.require_tools(provider)
            with self.subTest(provider=provider):
                root, record, _, warned = self.settled("kept-" + provider, provider, before=self.plugins_on)
                self.assert_followed(root, record, warned)


if __name__ == "__main__":
    unittest.main()
