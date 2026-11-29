"""The context window the notifier divides by: ``scripts/lib/devteam/model_context.py``."""

import json
import tempfile
import unittest
from pathlib import Path

from devteam_support import REPO_ROOT  # noqa: F401  (puts scripts/lib on sys.path)

from devteam import model_context


class ResolveOrderTest(unittest.TestCase):
    def setUp(self):
        self.catalog = model_context.load_catalog()

    def test_auto_values_fall_through_to_the_model(self):
        for auto in (0, None, "", "0", False):
            self.assertEqual(
                model_context.resolve(auto, "claude-fable-5-2", catalog=self.catalog), (1000000, "catalog"), auto
            )

    def test_an_explicit_window_wins_and_200000_is_explicit_like_any_other(self):
        self.assertEqual(model_context.resolve(200000, "claude-fable-5-2", 258400), (200000, "preference"))
        self.assertEqual(model_context.resolve(750000, None), (750000, "preference"))

    def test_a_reported_window_wins_over_the_catalog(self):
        self.assertEqual(model_context.resolve(0, "claude-fable-5-2", 258400), (258400, "provider"))

    def test_an_unknown_model_gets_the_fallback(self):
        self.assertEqual(model_context.resolve(0, "gpt-6-astra", catalog=self.catalog), (200000, "fallback"))
        self.assertEqual(model_context.resolve(0, "", catalog=self.catalog), (200000, "fallback"))

    def test_only_plain_digits_count_as_a_window(self):
        for odd in ("²", "-5", -5, True, "1e6", "12x"):
            self.assertEqual(model_context.explicit_preference(odd), 0, odd)
        self.assertEqual(model_context.explicit_preference(" 750000 "), 750000)

    def test_a_model_id_that_is_not_id_shaped_is_dropped(self):
        for bad in ("m\x1fX", "m\nX", "a" * 201, 7, None):
            self.assertEqual(model_context.clean_model_id(bad), "", repr(bad))
        for good in ("claude-sonnet-4-5[1m]", "opencode-go/kimi-k2.6", "us.anthropic.claude-opus-4-8-v1:0",
                     "claude-opus-4-5@20251101"):
            self.assertEqual(model_context.clean_model_id(good), good)

    def test_an_unreadable_catalog_still_answers(self):
        broken = model_context.load_catalog("/nonexistent/model-context.json")
        self.assertEqual(model_context.resolve(0, "claude-fable-5-2", catalog=broken), (200000, "fallback"))


class CatalogTest(unittest.TestCase):
    def setUp(self):
        self.catalog = model_context.load_catalog()

    def lookup(self, model):
        return model_context.catalog_lookup(model, self.catalog)

    def test_current_claude_families_are_one_million(self):
        for model in ("claude-fable-5-2", "claude-mythos-5-2", "claude-opus-5-5", "claude-opus-4-8",
                      "claude-opus-4-6", "claude-sonnet-5-5", "claude-sonnet-4-6", "claude-haiku-5-5"):
            self.assertEqual(self.lookup(model), 1000000, model)

    def test_older_claude_models_keep_two_hundred_thousand(self):
        for model in ("claude-haiku-4-5", "claude-opus-4-5-20251101", "claude-opus-4-1", "claude-sonnet-4-5",
                      "claude-3-7-sonnet-20250219"):
            self.assertEqual(self.lookup(model), 200000, model)

    def test_platform_decorations_are_stripped(self):
        self.assertEqual(self.lookup("us.anthropic.claude-opus-4-8-v1:0"), 1000000)
        self.assertEqual(self.lookup("global.anthropic.claude-sonnet-5-5-v1:0"), 1000000)
        self.assertEqual(self.lookup("claude-opus-4-5@20251101"), 200000)
        self.assertEqual(self.lookup("anthropic/claude-sonnet-5-5"), 1000000)

    def test_the_one_million_suffix_wins_over_the_family(self):
        self.assertEqual(self.lookup("claude-sonnet-4-5[1m]"), 1000000)

    def test_the_catalog_file_is_well_formed(self):
        data = json.loads((REPO_ROOT / "scripts" / "lib" / "model-context.json").read_text(encoding="utf-8"))
        self.assertGreater(data["fallback"], 0)
        prefixes = [row["prefix"] for row in data["models"]]
        self.assertEqual(len(prefixes), len(set(prefixes)))
        for row in data["models"]:
            self.assertEqual(row["prefix"], row["prefix"].lower())
            self.assertGreater(row["tokens"], 0)


class OpencodeCacheTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.cache = self.tmp / "models.json"
        self.cache.write_text(json.dumps({
            "opencode-go": {"models": {
                "kimi-k2.6": {"limit": {"context": 262144, "output": 32768}},
                "gpt-5.6-luna": {"limit": {"context": 1050000, "input": 922000, "output": 128000}},
            }},
        }), encoding="utf-8")

    def test_input_limit_wins_over_context(self):
        self.assertEqual(model_context.opencode_lookup("opencode-go/gpt-5.6-luna", str(self.cache)), 922000)
        self.assertEqual(model_context.opencode_lookup("opencode-go/kimi-k2.6", str(self.cache)), 262144)

    def test_missing_entries_and_files_answer_zero(self):
        self.assertEqual(model_context.opencode_lookup("opencode-go/nope", str(self.cache)), 0)
        self.assertEqual(model_context.opencode_lookup("kimi-k2.6", str(self.cache)), 0)
        self.assertEqual(model_context.opencode_lookup("opencode-go/kimi-k2.6", str(self.tmp / "none.json")), 0)

    def test_a_relative_xdg_cache_home_is_ignored(self):
        import os
        from unittest import mock
        with mock.patch.dict(os.environ, {"XDG_CACHE_HOME": "relative/cache"}):
            self.assertTrue(os.path.isabs(model_context.opencode_cache_file()))
        with mock.patch.dict(os.environ, {"XDG_CACHE_HOME": str(self.tmp)}):
            self.assertEqual(model_context.opencode_cache_file(), str(self.tmp / "opencode" / "models.json"))

    def test_resolve_uses_the_cache_before_the_catalog(self):
        self.assertEqual(
            model_context.resolve(0, "opencode-go/kimi-k2.6", opencode_cache=str(self.cache)), (262144, "opencode")
        )


if __name__ == "__main__":
    unittest.main()
