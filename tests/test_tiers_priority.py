"""Ordered model priority in tiers.json: resolution, catalogs and fail-open.

The renderer must pin an agent to the first model in its tier's priority list
that the provider's local catalog reports as available. A string stays valid
(a one-item list), an exhausted list falls back to index 0 with a warning, and
an unverifiable catalog never blocks an install.
"""

import json
import os
import sys
import unittest

from devteam_support import REPO_ROOT

sys.path.insert(0, str(REPO_ROOT / "scripts" / "lib"))

import render_provider  # noqa: E402
from devteam import model_availability as ma  # noqa: E402
from devteam import providers  # noqa: E402

LIB = render_provider.load_lib(REPO_ROOT / "scripts" / "lib")


class NormalizePriorityTest(unittest.TestCase):
    def test_string_becomes_one_item_list(self):
        self.assertEqual(ma.normalize_priority("model/a"), ["model/a"])

    def test_list_preserves_order(self):
        self.assertEqual(ma.normalize_priority(["a", "b", "c"]), ["a", "b", "c"])

    def test_invalid_values_raise(self):
        for value in ([], "", "   ", ["a", 2], None, {"model": "a"}):
            with self.subTest(value=value), self.assertRaises(ValueError):
                ma.normalize_priority(value)


class ResolvePriorityTest(unittest.TestCase):
    def setUp(self):
        ma.reset_catalogs()
        self.warnings = []

    def tearDown(self):
        ma.reset_catalogs()

    def test_single_model_resolves_without_catalog(self):
        ma.set_catalog("opencode", set())
        self.assertEqual(ma.resolve_priority("only/one", "opencode", self.warnings.append), "only/one")
        self.assertEqual(self.warnings, [])

    def test_picks_first_available_and_preserves_priority(self):
        ma.set_catalog("opencode", {"third", "first"})
        priority = ["missing", "first", "second", "third"]
        self.assertEqual(ma.resolve_priority(priority, "opencode", self.warnings.append), "first")
        self.assertEqual(self.warnings, [])

    def test_codex_strips_openai_prefix_for_catalog_match(self):
        ma.set_catalog("codex", {"gpt-6.3-astra"})
        priority = ["openai/gpt-6.2-sol", "openai/gpt-6.3-astra"]
        self.assertEqual(ma.resolve_priority(priority, "codex", self.warnings.append), "openai/gpt-6.3-astra")

    def test_claude_validates_known_aliases(self):
        priority = ["opus", "sonnet", "haiku"]
        self.assertEqual(ma.resolve_priority(priority, "claude", self.warnings.append), "opus")
        self.assertEqual(ma.resolve_priority(["sonnet", "haiku"], "claude", self.warnings.append), "sonnet")

    def test_exhausted_list_fails_open_with_warning(self):
        ma.set_catalog("opencode", {"something-else"})
        result = ma.resolve_priority(["a", "b"], "opencode", self.warnings.append)
        self.assertEqual(result, "a")
        self.assertEqual(len(self.warnings), 1)
        self.assertIn("using index 0", self.warnings[0])

    def test_unverifiable_catalog_fails_open_with_warning(self):
        ma.set_catalog("opencode", None)
        result = ma.resolve_priority(["a", "b"], "opencode", self.warnings.append)
        self.assertEqual(result, "a")
        self.assertEqual(len(self.warnings), 1)
        self.assertIn("using index 0", self.warnings[0])

    def test_opting_out_skips_probe(self):
        ma.set_catalog("opencode", {"b"})
        previous = os.environ.get("DEVTEAM_MODEL_AVAILABILITY")
        os.environ["DEVTEAM_MODEL_AVAILABILITY"] = "off"
        try:
            result = ma.resolve_priority(["a", "b"], "opencode", self.warnings.append)
            self.assertEqual(result, "a")
            self.assertEqual(len(self.warnings), 1)
            self.assertIn("using index 0", self.warnings[0])
        finally:
            if previous is None:
                os.environ.pop("DEVTEAM_MODEL_AVAILABILITY", None)
            else:
                os.environ["DEVTEAM_MODEL_AVAILABILITY"] = previous


class TierPriorityTest(unittest.TestCase):
    def test_every_tier_has_a_nonempty_list_for_every_provider(self):
        for tier, entry in LIB["tiers"]["tiers"].items():
            for provider in providers.ALL_PROVIDERS:
                with self.subTest(tier=tier, provider=provider):
                    self.assertIn(provider, entry)
                    self.assertTrue(ma.normalize_priority(entry[provider]), (tier, provider))

    def test_resolve_model_uses_the_priority_list(self):
        ma.reset_catalogs()
        try:
            ma.set_catalog("opencode", {"opencode/big-pickle"})
            result = render_provider.resolve_model(LIB["tiers"], "opencode", "reasoning")
            self.assertEqual(result, "opencode/big-pickle")
        finally:
            ma.reset_catalogs()

    def test_resolve_model_fail_open_uses_index_zero(self):
        ma.reset_catalogs()
        try:
            ma.set_catalog("opencode", set())
            self.assertEqual(render_provider.resolve_model(LIB["tiers"], "opencode", "reasoning"),
                             LIB["tiers"]["tiers"]["reasoning"]["opencode"][0])
        finally:
            ma.reset_catalogs()

    def test_opencode_asks_only_for_efforts_its_models_offer(self):
        """opencode 2.x fails a turn whose variant the model lacks (docs/wiki/render)."""
        with (REPO_ROOT / "scripts" / "lib" / "tiers.json").open(encoding="utf-8") as fh:
            tiers = json.load(fh)
        asked = {
            entry["opencode"]
            for group in ("effort", "agent_effort")
            for entry in tiers[group].values()
            if isinstance(entry, dict) and "opencode" in entry
        }
        self.assertLessEqual(asked, {"default", "high"})

    def test_tiers_json_is_valid(self):
        with (REPO_ROOT / "scripts" / "lib" / "tiers.json").open(encoding="utf-8") as fh:
            self.assertIn("tiers", json.load(fh))


if __name__ == "__main__":
    unittest.main()
