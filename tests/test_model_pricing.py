import json
import os
import tempfile
import time
import unittest

from devteam import model_pricing


class ModelPricingTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old_cache = os.environ.get("XDG_CACHE_HOME")
        os.environ["XDG_CACHE_HOME"] = self.tmp.name
        path = os.path.join(self.tmp.name, "opencode")
        os.makedirs(path)
        with open(os.path.join(path, "models.json"), "w", encoding="utf-8") as handle:
            json.dump({"openai": {"models": {"gpt-test": {"cost": {"input": 2, "output": 4, "cache_read": .2, "cache_write": 1}, "tiers": [{"input": 3, "output": 6, "cache_read": .3, "cache_write": 1.5, "tier": {"type": "context", "size": 100}}]}}}, "anthropic": {"models": {"claude-test": {"cost": {"input": 1, "output": 2}}}}}, handle)

    def tearDown(self):
        if self.old_cache is None:
            os.environ.pop("XDG_CACHE_HOME", None)
        else:
            os.environ["XDG_CACHE_HOME"] = self.old_cache
        self.tmp.cleanup()

    def test_snapshot_is_decimal_string_and_cache_savings_is_explicit(self):
        """[spec:project-cost-metrics#S2]"""
        value = {"model": "gpt-test", "usage": {"input": 1000000, "output": 0, "cache_read": 1000000, "cache_write": 0},
                 "usage_segments": [{"provider": "codex", "model": "gpt-test", "usage": {"input": 1000000, "output": 0, "cache_read": 1000000, "cache_write": 0}, "price_snapshot": model_pricing.snapshot("codex", "gpt-test")}]} 
        cost = model_pricing.cost(value, "codex")
        self.assertEqual(cost["state"], "known")
        self.assertIsInstance(cost["known_usd"], str)
        self.assertNotEqual(cost["model_costs"][0]["cache_savings_usd"], "0")

    def test_unknown_model_is_unknown_not_zero_or_rankable(self):
        cost = model_pricing.cost({"model": "unlisted-model", "usage": {"input": 10}}, "claude")
        self.assertEqual(cost["state"], "unknown")
        self.assertIsNone(cost["known_usd"])

    def test_legacy_uses_current_catalog_label_without_persisted_snapshot(self):
        """[spec:project-cost-metrics#S3]"""
        cost = model_pricing.cost({"model": "gpt-test", "usage": {"input": 10}}, "codex")
        self.assertEqual(cost["basis"], "legacy_current_catalog")

    def test_context_tier_uses_models_dev_rates(self):
        snap = model_pricing.snapshot("codex", "gpt-test", 100)
        self.assertEqual(snap["per_million"]["input"], "3")
        value = {"usage_segments": [{"provider": "codex", "model": "gpt-test", "usage": {"input": 1000000}, "price_snapshot": snap}]}
        self.assertEqual(model_pricing.cost(value)["known_usd"], "3")

    def test_models_dev_cache_invalidates_when_source_changes(self):
        path = os.path.join(self.tmp.name, "opencode", "models.json")
        first = model_pricing.snapshot("codex", "gpt-test")
        with open(path, "w", encoding="utf-8") as handle:
            json.dump({"openai": {"models": {"gpt-test": {"cost": {"input": 9, "output": 4}}}}}, handle)
        os.utime(path, (time.time() + 2, time.time() + 2))
        second = model_pricing.snapshot("codex", "gpt-test")
        self.assertEqual((first["per_million"]["input"], second["per_million"]["input"]), ("2", "9"))

    def test_missing_unused_rate_remains_known_but_used_rate_is_partial(self):
        price = {"per_million": {"input": "1", "output": "2"}, "source": "test", "as_of": "today"}
        known = model_pricing.cost({"usage_segments": [{"provider": "x", "model": "x", "usage": {"input": 1, "cache_write": 0}, "price_snapshot": price}]})
        partial = model_pricing.cost({"usage_segments": [{"provider": "x", "model": "x", "usage": {"input": 1, "cache_write": 1}, "price_snapshot": price}]})
        self.assertEqual(known["state"], "known")
        self.assertEqual(partial["state"], "partial")
        self.assertIsNotNone(partial["known_usd"])

    def test_combine_keeps_partial_state_with_known_subtotal(self):
        total = model_pricing.combine([{"known_usd": "1", "state": "partial", "priced_tokens": 1, "total_tokens": 2, "basis": "snapshot"}])
        self.assertEqual(total["state"], "partial")

    def test_invalid_catalog_rates_never_become_known_money(self):
        for value in ("NaN", "Infinity", "-2"):
            result = model_pricing.cost({"usage_segments": [{"provider": "x", "model": "x", "usage": {"input": 1000000}, "price_snapshot": {"per_million": {"input": value}}}]})
            self.assertEqual(result["state"], "unknown")
            self.assertIsNone(result["known_usd"])

    def test_absent_usage_is_not_a_zero_priced_legacy_activity(self):
        result = model_pricing.cost({"model": "gpt-test", "usage": None}, "codex")
        self.assertEqual((result["state"], result["known_usd"]), ("unknown", None))

    def test_malformed_catalog_shape_and_excess_segments_fail_closed(self):
        path = os.path.join(self.tmp.name, "opencode", "models.json")
        with open(path, "w", encoding="utf-8") as handle:
            json.dump({"openai": {"models": {"gpt-test": []}}}, handle)
        os.utime(path, (time.time() + 2, time.time() + 2))
        self.assertIsNone(model_pricing.snapshot("codex", "gpt-test"))
        parts = [{"provider": "codex", "model": "gpt-test", "usage": {"input": 1}}] * 20000
        parts[0] = {"provider": "codex", "model": "gpt-test", "usage": {"input": 1}, "price_snapshot": {"per_million": {"input": "1"}}}
        result = model_pricing.cost({"usage": {"input": 20000}, "usage_segments": parts}, "codex")
        self.assertEqual(result["state"], "partial")
        self.assertLessEqual(len(model_pricing.segments("codex", "gpt-test", {}, parts)), model_pricing.MAX_USAGE_SEGMENTS + 1)

    def test_catalog_item_list_and_unsafe_tokens_fail_closed(self):
        path = os.path.join(self.tmp.name, "opencode", "models.json")
        with open(path, "w", encoding="utf-8") as handle:
            json.dump({"openai": {"models": [{"gpt-test": {"cost": {"input": 1, "output": 1}}}]}}, handle)
        os.utime(path, (time.time() + 2, time.time() + 2))
        self.assertIsNone(model_pricing.snapshot("codex", "gpt-test"))
        unsafe = model_pricing.MAX_TOKENS + 1
        result = model_pricing.cost({"usage": {"input": unsafe}, "usage_segments": [{"provider": "codex", "model": "gpt-test", "usage": {"input": unsafe}, "price_snapshot": {"per_million": {"input": "1"}}}]}, "codex")
        self.assertEqual((result["state"], result["total_tokens"]), ("unknown", 0))

    def test_aggregate_remainder_stays_partial_when_segment_model_is_missing(self):
        snapshot = {"per_million": {"input": "1"}, "source": "test", "as_of": "today"}
        result = model_pricing.cost({"usage": {"input": 20}, "usage_segments": [{"provider": "codex", "model": "gpt-test", "usage": {"input": 10}, "price_snapshot": snapshot}]}, "codex")
        self.assertEqual((result["state"], result["total_tokens"], result["priced_tokens"]), ("partial", 20, 10))

    def test_safe_categories_with_unsafe_sum_are_not_priced(self):
        counts = {"input": model_pricing.MAX_TOKENS, "output": 1}
        result = model_pricing.cost({"usage": counts, "usage_segments": [{
            "provider": "codex", "model": "gpt-test", "usage": counts,
            "price_snapshot": {"per_million": {"input": "1", "output": "1"}},
        }]})
        self.assertEqual((result["state"], result["known_usd"], result["total_tokens"]), ("unknown", None, 0))
        self.assertTrue(model_pricing.segments("codex", "gpt-test", counts)[0]["incomplete"])

    def test_overflowed_combined_token_counts_are_partial_and_unavailable(self):
        part = {"known_usd": "1", "state": "known", "total_tokens": model_pricing.MAX_TOKENS,
                "priced_tokens": model_pricing.MAX_TOKENS, "basis": "snapshot"}
        result = model_pricing.combine([part, part])
        self.assertEqual((result["state"], result["known_usd"]), ("partial", "2"))
        self.assertIsNone(result["total_tokens"])
        self.assertIsNone(result["priced_tokens"])

    def test_over_limit_catalog_tiers_are_not_scanned(self):
        path = os.path.join(self.tmp.name, "opencode", "models.json")
        with open(path, "w", encoding="utf-8") as handle:
            json.dump({"openai": {"models": {"gpt-test": {"cost": {"input": 1, "output": 2},
                "tiers": [{}] * (model_pricing.MAX_PRICE_TIERS + 1)}}}}, handle)
        os.utime(path, (time.time() + 2, time.time() + 2))
        self.assertIsNone(model_pricing.snapshot("codex", "gpt-test", 1000))

