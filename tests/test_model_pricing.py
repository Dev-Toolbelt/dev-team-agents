import json
import os
import tempfile
import time
import unittest

import devteam_support  # noqa: F401  (puts scripts/lib on sys.path for `devteam`)

from devteam import model_pricing, providers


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


def _part(provider, model, usd, state="known", tokens=100, priced=None, **extra):
    known = usd is not None
    part = {"provider": provider, "model": model, "tokens": tokens, "total_tokens": tokens, "cache_read_tokens": 0,
            "priced_tokens": (tokens if known else 0) if priced is None else priced, "known_usd": usd,
            "state": state if known else "unknown", "basis": "snapshot" if known else "unavailable",
            "source": "models.dev_cache" if known else None, "as_of": "2026-01-01" if known else None}
    part.update(extra)
    return part


class GroupModelCostsTests(unittest.TestCase):
    def test_repeated_segments_of_one_model_become_one_exact_entry_with_a_call_count(self):
        parts = [_part("claude", "m1", "0.1"), _part("claude", "m1", "0.2"), _part("claude", "m1", "0.3")]
        [entry] = model_pricing.group_model_costs(parts)
        self.assertEqual((entry["known_usd"], entry["state"], entry["calls"]), ("0.6", "known", 3))
        self.assertEqual((entry["tokens"], entry["total_tokens"], entry["priced_tokens"]), (300, 300, 300))

    def test_two_models_keep_first_seen_order(self):
        parts = [_part("claude", "b", "1"), _part("claude", "a", "1"), _part("claude", "b", "1")]
        grouped = model_pricing.group_model_costs(parts)
        self.assertEqual([(g["model"], g["calls"]) for g in grouped], [("b", 2), ("a", 1)])

    def test_known_and_unknown_segments_make_a_partial_entry(self):
        [entry] = model_pricing.group_model_costs([_part("claude", "m", "1"), _part("claude", "m", None)])
        self.assertEqual((entry["state"], entry["known_usd"], entry["calls"]), ("partial", "1", 2))
        self.assertEqual((entry["tokens"], entry["priced_tokens"]), (200, 100))

    def test_an_all_unknown_group_has_no_usd_and_never_zero(self):
        [entry] = model_pricing.group_model_costs([_part("claude", "m", None), _part("claude", "m", None)])
        self.assertIsNone(entry["known_usd"])
        self.assertEqual((entry["state"], entry["basis"], entry["calls"]), ("unknown", "unavailable", 2))
        self.assertIsNone(entry["source"])

    def test_extra_keys_are_preserved_and_summed(self):
        parts = [_part("claude", "m", "1", cache_read_tokens=10, cache_savings_usd="0.5"),
                 _part("claude", "m", "1", cache_read_tokens=5, cache_savings_usd="0.25"),
                 _part("claude", "m", "1", cache_read_tokens=0)]
        [entry] = model_pricing.group_model_costs(parts)
        self.assertEqual((entry["cache_read_tokens"], entry["cache_savings_usd"]), (15, "0.75"))
        [plain] = model_pricing.group_model_costs([_part("claude", "m", "1")])
        self.assertNotIn("cache_savings_usd", plain)
        self.assertEqual(set(entry) - {"cache_savings_usd", "calls"}, set(_part("claude", "m", "1")))

    def test_source_and_as_of_keep_the_first_non_null_when_segments_disagree(self):
        parts = [_part("claude", "m", None), _part("claude", "m", "1", as_of="2026-02-01"), _part("claude", "m", "1", as_of="2026-03-01")]
        [entry] = model_pricing.group_model_costs(parts)
        self.assertEqual((entry["source"], entry["as_of"]), ("models.dev_cache", "2026-02-01"))

    def test_the_same_model_name_under_different_providers_stays_separate_on_every_provider(self):
        parts = [_part(p, "shared-model", "1") for p in providers.ALL_PROVIDERS for _ in range(2)]
        grouped = model_pricing.group_model_costs(parts)
        self.assertEqual([g["provider"] for g in grouped], list(providers.ALL_PROVIDERS))
        self.assertTrue(all(g["calls"] == 2 and g["known_usd"] == "2" for g in grouped))

    def test_bad_input_is_ignored_and_the_input_is_not_mutated(self):
        self.assertEqual(model_pricing.group_model_costs(None), [])
        parts = [_part("claude", "m", "1"), "junk"]
        before = json.dumps(parts)
        self.assertEqual(len(model_pricing.group_model_costs(parts)), 1)
        self.assertEqual(json.dumps(parts), before)

    def test_a_non_string_model_or_provider_groups_as_none_without_raising(self):
        parts = [_part("claude", ["x"], "1"), _part("claude", {"a": 1}, "1"), _part({"p": 1}, None, "1")]
        grouped = model_pricing.group_model_costs(parts)
        self.assertEqual([(g["provider"], g["model"], g["calls"]) for g in grouped], [("claude", None, 2), (None, None, 1)])

    def test_segments_drop_a_non_string_model(self):
        for bad in (["x"], {"a": 1}, 7):
            [entry] = model_pricing.segments("claude", "m", {"input": 1}, [{"provider": "claude", "model": bad, "usage": {"input": 1}}])
            self.assertIsNone(entry["model"])

    def test_token_sums_past_the_cap_become_none(self):
        parts = [_part("claude", "m", "1", tokens=model_pricing.MAX_TOKENS, cache_read_tokens=model_pricing.MAX_TOKENS),
                 _part("claude", "m", "1", tokens=1, cache_read_tokens=1)]
        [entry] = model_pricing.group_model_costs(parts)
        self.assertIsNone(entry["tokens"])
        self.assertIsNone(entry["cache_read_tokens"])

    def test_unpriceable_remainder_segments_group_into_one_provider_none_entry(self):
        parts = [_part("claude", None, None), _part("claude", None, None), _part("claude", "m", "1")]
        grouped = model_pricing.group_model_costs(parts)
        self.assertEqual([(g["provider"], g["model"], g["calls"]) for g in grouped], [("claude", None, 2), ("claude", "m", 1)])

    def test_mixed_basis_and_state_follow_combine(self):
        legacy = _part("claude", "m", "1", basis="legacy_current_catalog")
        [entry] = model_pricing.group_model_costs([_part("claude", "m", "1"), legacy])
        self.assertEqual(entry["basis"], "legacy_current_catalog")
        [entry] = model_pricing.group_model_costs([_part("claude", "m", "1"), _part("claude", "m", "1", state="partial")])
        self.assertEqual(entry["state"], "partial")
