"""Prompt recall (ADR-0048, docs/specs/prompt-recall.md).

`scripts/lib/recall.py` matches a prompt against the ADR, wiki and reuse indexes;
`scripts/hooks/user-prompt-submit/05-recall.sh` gates it, delivers the lines and drains queued
hints. Both run for real against a throwaway git repository and scratch state directory.
"""

import json
import os
import stat
import subprocess
import sys
import time
import unittest

from devteam_support import REPO_ROOT, StoreTestCase, make_git_project, requires_bash

from devteam import providers

RECALL = REPO_ROOT / "scripts" / "lib" / "recall.py"
HOOK = REPO_ROOT / "scripts" / "hooks" / "user-prompt-submit" / "05-recall.sh"
DISPATCHER = REPO_ROOT / "scripts" / "hooks" / "user-prompt-submit.sh"
PLUGIN = REPO_ROOT / "opencode" / "plugin" / "dev-team-agents.ts"
DEFAULTS = REPO_ROOT / "scripts" / "lib" / "preferences-defaults.json"
HINTS = REPO_ROOT / "scripts" / "hooks" / "lib" / "context-hints.sh"

#: How the recall lines reach the model on each provider (spec S11-S13). Fails when a provider
#: is added without a case.
DELIVERY = {"claude": "hook-stdout", "codex": "hook-stdout", "opencode": "plugin-system-transform"}

ADR_INDEX = "# ADRs\n\n## Index\n\n| ADR | Status | Keywords | Read it when |\n|---|---|---|---|\n{rows}"
WIKI_INDEX = "# Wiki\n\n| Entry | Keywords | Read it when |\n|---|---|---|\n{rows}"
REUSE_HEADER = "| name | type | rule | detection | canonical_ref | scope | severity | added |\n|---|---|---|---|---|---|---|---|\n"
PROMPT = "please fix the webhook retries for the billing queue"


def adr_row(name, status, keywords, when):
    return "| `{}` | {} | {} | {} |\n".format(name, status, keywords, when)


class _Recall(StoreTestCase):
    def setUp(self):
        super().setUp()
        self.repo = make_git_project(self.tmp / "app")
        self.state = self.tmp / "state"
        self.state.mkdir()
        self.shown = self.tmp / "shown"

    def write(self, rel, text):
        path = self.repo / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def adrs(self, *rows):
        self.write("docs/development/adrs/README.md", ADR_INDEX.format(rows="".join(rows)))

    def wiki(self, *rows):
        self.write("docs/wiki/README.md", WIKI_INDEX.format(rows="".join(rows)))

    def reuse(self, *rows):
        self.write("docs/development/reuse-guidelines.md", REUSE_HEADER + "".join(r + "\n" for r in rows))

    def recall(self, prompt, shown=None, max_lines=5, max_chars=1200, raw=None, state=None):
        stdin = raw if raw is not None else json.dumps(prompt) + "}"
        argv = [sys.executable, "-I", str(RECALL), str(self.repo), str(shown or "-"), str(max_lines), str(max_chars)]
        if state:
            argv.append(str(state))
        result = subprocess.run(
            argv,
            input=stdin, capture_output=True, text=True,
        )
        return result.returncode, result.stdout, result.stderr


class RecallMatchingTest(_Recall):
    def test_a_relevant_accepted_adr_is_pointed_out_without_its_body(self):  # [spec:prompt-recall#S1]
        self.adrs(adr_row("0007-queue-policy.md", "Accepted", "webhook, retry", "changing delivery or retry behavior"))
        self.write("docs/development/adrs/0007-queue-policy.md", "# ADR\nSECRET BODY TEXT\n")
        code, out, err = self.recall(PROMPT)
        self.assertEqual(code, 0)
        self.assertEqual(
            out.splitlines(),
            ["[DEVTEAM:RECALL] docs/development/adrs/0007-queue-policy.md (ADR) — changing delivery or retry behavior"],
        )
        self.assertNotIn("SECRET", out)

    def test_an_entry_sharing_one_keyword_outside_its_title_is_not_delivered(self):  # [spec:prompt-recall#S2]
        self.adrs(adr_row("0001-payment-gateway.md", "Accepted", "webhook, retry", "payments"))
        self.assertEqual(self.recall("look at the webhook payload shape please")[1], "")

    def test_one_keyword_found_in_the_title_is_enough(self):  # [spec:prompt-recall#S2]
        self.adrs(adr_row("0001-webhook-signing.md", "Accepted", "webhook, hmac", "signing webhooks"))
        out = self.recall("look at the webhook payload shape please")[1]
        self.assertIn("0001-webhook-signing.md", out)

    def test_only_accepted_adrs_are_recalled(self):  # [spec:prompt-recall#S3]
        for status in ("Proposed", "Superseded", "Deprecated", "Rejected"):
            with self.subTest(status=status):
                self.adrs(adr_row("0007-queue-policy.md", status, "webhook, retry", "x"))
                self.assertEqual(self.recall(PROMPT)[1], "")

    def test_wiki_and_reuse_rows_are_recalled_strongest_first(self):  # [spec:prompt-recall#S4]
        self.wiki("| `orders/billing-queue.md` | billing, queue, webhook | Touching the billing queue |\n")
        self.reuse("| retry-helper | design-rule | Use the helper | | src/retry.ts | | | |")
        lines = self.recall(PROMPT)[1].splitlines()
        self.assertEqual(len(lines), 2)
        self.assertIn("docs/wiki/orders/billing-queue.md (wiki)", lines[0])
        self.assertIn("docs/development/reuse-guidelines.md#retry-helper (reuse rule)", lines[1])

    def test_at_most_five_lines_within_the_character_budget(self):  # [spec:prompt-recall#S5]
        rows = "".join(
            adr_row("{:04d}-queue-{}.md".format(i, i), "Accepted", "webhook, retry", "x" * 150) for i in range(1, 9)
        )
        self.adrs(rows)
        out = self.recall(PROMPT)[1]
        self.assertEqual(len(out.splitlines()), 5)
        self.assertLessEqual(len(out), 1200)

    def test_the_character_cap_can_cut_before_the_line_cap(self):  # [spec:prompt-recall#S5]
        rows = "".join(adr_row("{:04d}-queue.md".format(i), "Accepted", "webhook, retry", "y" * 150) for i in range(1, 5))
        self.adrs(rows)
        out = self.recall(PROMPT, max_chars=400)[1]
        self.assertLessEqual(len(out), 400)
        self.assertGreaterEqual(len(out.splitlines()), 1)

    def test_a_pointer_is_delivered_once_per_shown_file(self):  # [spec:prompt-recall#S6]
        self.adrs(adr_row("0007-queue-policy.md", "Accepted", "webhook, retry", "x"))
        first = self.recall(PROMPT, shown=self.shown)[1]
        self.assertNotEqual(first, "")
        self.assertEqual(self.recall(PROMPT, shown=self.shown)[1], "")
        self.assertEqual(self.recall(PROMPT, shown=self.tmp / "other-session")[1], first)

    def test_a_short_prompt_prints_nothing(self):  # [spec:prompt-recall#S7]
        self.adrs(adr_row("0007-webhook-retry.md", "Accepted", "webhook, retry", "x"))
        self.assertNotEqual(self.recall("webhook retry!")[1], "")
        self.assertEqual(self.recall("webhook")[1], "")
        self.assertEqual(self.recall("go on")[1], "")

    def test_a_project_with_no_index_prints_nothing(self):  # [spec:prompt-recall#S9]
        self.assertEqual(self.recall(PROMPT), (0, "", ""))

    def test_malformed_input_fails_open(self):  # [spec:prompt-recall#S10]
        self.adrs("| garbage \x00 |||\n| `broken | Accepted\n")
        for raw in ("", "no quote at all", '"unterminated \\', '"\\ud800 bad escape "'):
            with self.subTest(raw=raw):
                code, out, err = self.recall(None, raw=raw)
                self.assertEqual((code, err), (0, ""))

    def test_control_characters_never_reach_the_output(self):  # [spec:prompt-recall#S10]
        self.adrs(adr_row("0007-queue-policy.md", "Accepted", "webhook, retry", "do\x1b[31m this"))
        out = self.recall(PROMPT)[1]
        self.assertNotIn("\x1b", out)

    def test_invisible_format_characters_never_reach_the_output(self):  # [spec:prompt-recall#S10]
        self.adrs(adr_row("0007-queue-policy.md", "Accepted", "webhook, retry", "do\u202e this\u200b now\ufeff!"))
        out = self.recall(PROMPT)[1]
        for ch in ("\u202e", "\u200b", "\ufeff"):
            self.assertNotIn(ch, out)
        self.assertIn("do this now!", out)

    def test_the_recall_adds_little_time(self):  # [spec:prompt-recall#S15]
        import time
        self.adrs("".join(adr_row("{:04d}-queue-{}.md".format(i, i), "Accepted", "webhook, retry", "x") for i in range(1, 60)))
        start = time.monotonic()
        self.recall(PROMPT)
        self.assertLess(time.monotonic() - start, 2.0)  # generous: includes interpreter start-up on CI


@requires_bash()
class RecallHookTest(_Recall):
    def prefs(self, **values):
        self.write(".dev-team-agents/resolved/preferences.json", json.dumps(values))

    def hook(self, prompt, session="sess-1", stub_python=None):
        payload = json.dumps({"session_id": session, "prompt": prompt})
        env = {"PATH": os.environ["PATH"], "HOME": str(self.tmp), "USER_DATA_DIR": str(self.state)}
        if stub_python:
            env["PATH"] = str(stub_python) + os.pathsep + env["PATH"]
        result = subprocess.run(["bash", str(HOOK)], input=payload, cwd=str(self.repo), env=env, capture_output=True, text=True)
        return result.returncode, result.stdout, result.stderr

    def enqueue(self, session, *lines):
        script = '. "{}"; devteam_hints_init; {}'.format(
            HINTS, "; ".join("devteam_hints_enqueue {} '{}'".format(session, l) for l in lines))
        env = {"PATH": os.environ["PATH"], "HOME": str(self.tmp), "USER_DATA_DIR": str(self.state)}
        subprocess.run(["bash", "-c", script], cwd=str(self.repo), env=env, check=True)

    def indexed(self):
        self.adrs(adr_row("0007-queue-policy.md", "Accepted", "webhook, retry", "changing delivery or retry behavior"))

    def test_every_provider_has_a_delivery_case(self):
        self.assertEqual(set(DELIVERY), set(providers.ALL_PROVIDERS))

    def test_delivery_on_every_provider(self):  # [spec:prompt-recall#S11] [spec:prompt-recall#S12] [spec:prompt-recall#S13]
        self.indexed()
        source = PLUGIN.read_text(encoding="utf-8")
        code, out, _ = self.hook(PROMPT)
        self.assertEqual(code, 0)
        self.assertTrue(out.startswith("[DEVTEAM:RECALL] docs/development/adrs/0007-queue-policy.md"))
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                if DELIVERY[provider] == "hook-stdout":
                    self.assertIn("[DEVTEAM:RECALL]", out)
                else:
                    self.assertEqual(DELIVERY[provider], "plugin-system-transform")
                    self.assertIn('l.startsWith("[DEVTEAM:RECALL]") || l.startsWith("[DEVTEAM:HINT]")', source)
                    self.assertIn('"experimental.chat.system.transform"', source)
                    self.assertIn("output.system.push(CONTEXT_FRAMING, ...lines)", source)

    def test_the_dispatcher_runs_the_recall_script(self):  # [spec:prompt-recall#S11]
        self.indexed()
        env = {"PATH": os.environ["PATH"], "HOME": str(self.tmp), "USER_DATA_DIR": str(self.state)}
        payload = json.dumps({"session_id": "d1", "prompt": PROMPT})
        result = subprocess.run(["bash", str(DISPATCHER)], input=payload, cwd=str(self.repo), env=env, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("[DEVTEAM:RECALL]", result.stdout)

    def test_each_pointer_is_delivered_once_per_session(self):  # [spec:prompt-recall#S6]
        self.indexed()
        self.assertIn("RECALL", self.hook(PROMPT, session="a")[1])
        self.assertEqual(self.hook(PROMPT, session="a")[1], "")
        self.assertIn("RECALL", self.hook(PROMPT, session="b")[1])

    def test_a_short_prompt_never_starts_an_interpreter(self):  # [spec:prompt-recall#S7]
        self.indexed()
        stub = self.tmp / "bin"
        stub.mkdir()
        marker = self.tmp / "python-started"
        fake = stub / "python3"
        fake.write_text('#!/bin/sh\ntouch "{}"\nexit 0\n'.format(marker))
        fake.chmod(fake.stat().st_mode | stat.S_IXUSR)
        for prompt in ("yes", "go on", "ok thanks"):
            with self.subTest(prompt=prompt):
                self.assertEqual(self.hook(prompt, stub_python=stub)[:2], (0, ""))
                self.assertFalse(marker.exists())
        self.hook(PROMPT, stub_python=stub)
        self.assertTrue(marker.exists(), "the stub must be what a long prompt reaches, or this test proves nothing")

    def test_recall_active_false_no_longer_disables_recall(self):  # [spec:prompt-recall#S8] [spec:prompt-recall#S14]
        self.indexed()
        self.prefs(recall_active=False)
        self.enqueue("sess-1", "queued by another hook")
        code, out, _ = self.hook(PROMPT)
        self.assertEqual(code, 0)
        self.assertIn("[DEVTEAM:RECALL] docs/development/adrs/0007-queue-policy.md", out)
        self.assertIn("[DEVTEAM:HINT] queued by another hook", out)
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                if DELIVERY[provider] == "hook-stdout":
                    self.assertIn("[DEVTEAM:RECALL]", self.hook(PROMPT, session="s-" + provider)[1])
                else:
                    self.assertEqual(DELIVERY[provider], "plugin-system-transform")

    def test_recall_active_true_or_absent_delivers(self):  # [spec:prompt-recall#S8]
        self.indexed()
        self.assertIn("RECALL", self.hook(PROMPT)[1])
        self.prefs(recall_active=True)
        self.assertIn("RECALL", self.hook(PROMPT, session="other")[1])

    def test_no_index_no_interpreter(self):  # [spec:prompt-recall#S9]
        stub = self.tmp / "bin"
        stub.mkdir()
        marker = self.tmp / "python-started"
        fake = stub / "python3"
        fake.write_text('#!/bin/sh\ntouch "{}"\n'.format(marker))
        fake.chmod(fake.stat().st_mode | stat.S_IXUSR)
        self.assertEqual(self.hook(PROMPT, stub_python=stub)[:2], (0, ""))
        self.assertFalse(marker.exists())

    def test_fail_open_on_a_broken_state_dir_and_a_malformed_index(self):  # [spec:prompt-recall#S10]
        self.write("docs/development/adrs/README.md", "\x00\x01 not a table | | |\n| `x | Accepted\n")
        blocker = self.tmp / "state-is-a-file"
        blocker.write_text("x")
        self.state = blocker
        code, out, err = self.hook(PROMPT)
        self.assertEqual(code, 0)
        self.assertNotIn("Traceback", out + err)
        self.assertNotIn("Error", out)

    def test_queued_hints_drain_after_recall_within_the_shared_cap(self):  # [spec:prompt-recall#S14] [spec:prompt-recall#S5]
        self.indexed()
        self.enqueue("sess-1", "h1", "h2", "h3", "h4", "h5")
        lines = self.hook(PROMPT)[1].splitlines()
        self.assertEqual(len(lines), 5)
        self.assertTrue(lines[0].startswith("[DEVTEAM:RECALL]"))
        self.assertEqual(lines[1:], ["[DEVTEAM:HINT] h1", "[DEVTEAM:HINT] h2", "[DEVTEAM:HINT] h3", "[DEVTEAM:HINT] h4"])
        rest = self.hook("another long enough prompt here", session="sess-1")[1].splitlines()
        self.assertEqual(rest, ["[DEVTEAM:HINT] h5"])
        self.assertEqual(self.hook("yet another long enough prompt", session="sess-1")[1], "")

    def test_hint_drain_ignores_the_short_prompt_gate(self):  # [spec:prompt-recall#S14]
        self.enqueue("sess-1", "pending")
        self.assertEqual(self.hook("ok")[1], "[DEVTEAM:HINT] pending\n")


class PreferenceDefaultsTest(unittest.TestCase):
    def test_the_four_context_delivery_keys_default_to_true(self):
        defaults = json.loads(DEFAULTS.read_text(encoding="utf-8"))
        for key in ("recall_active", "check_active", "repair_hints_active", "branch_overlap_active"):
            with self.subTest(key=key):
                self.assertIs(defaults[key], True)


PRE_COMPACT = REPO_ROOT / "scripts" / "hooks" / "pre-compact.sh"
APPLIES_ADR = "# ADR\n\n**Status:** Accepted\n**Applies to:** `scripts/lib/devteam/bind.py`, `scripts/install-*.sh`\n\nBody\n"
PT_PROMPT = "por favor ajuste o comportamento de `scripts/lib/devteam/bind.py` quando o projeto mudar"


class RecallLanguageNeutralTest(_Recall):
    """ADR-0109: exact paths, file names, identifiers and ADR numbers work in any language."""

    def applies_index(self):
        self.adrs(adr_row("0010-bind-rules.md", "Accepted", "persistence, layout", "changing how a project is bound"))
        self.write("docs/development/adrs/0010-bind-rules.md", APPLIES_ADR)

    def test_a_portuguese_prompt_hits_an_adr_through_a_backticked_path(self):
        self.applies_index()
        out = self.recall(PT_PROMPT, state=self.state)[1]
        self.assertIn("docs/development/adrs/0010-bind-rules.md (ADR)", out)

    def test_an_applies_to_glob_matches_a_path_and_a_literal_basename(self):
        self.applies_index()
        self.assertIn("0010-bind-rules.md", self.recall("mexa em scripts/install-codex.sh agora mesmo", state=self.state)[1])
        self.assertIn("0010-bind-rules.md", self.recall("arrume o arquivo bind.py por favor agora", state=self.state)[1])

    def test_a_wildcard_glob_never_matches_a_bare_basename(self):
        self.applies_index()
        self.assertEqual(self.recall("arrume o arquivo install-codex.sh por favor agora", state=self.state)[1], "")

    def test_an_adr_number_selects_that_adr(self):
        self.adrs(adr_row("0048-hints.md", "Accepted", "hints, recall", "x"), adr_row("0049-other.md", "Accepted", "other, thing", "y"))
        for prompt in ("o que diz a ADR-0048 sobre isso?", "veja o 0048 antes de continuar"):
            with self.subTest(prompt=prompt):
                out = self.recall(prompt)[1]
                self.assertIn("0048-hints.md", out)
                self.assertNotIn("0049", out)

    def test_a_bare_common_word_or_year_does_not_match(self):
        self.adrs(adr_row("0048-hints.md", "Accepted", "hints, recall", "x"))
        self.assertEqual(self.recall("o recall precisa melhorar em 2048 hoje")[1], "")

    def test_an_identifier_must_equal_a_keyword_exactly(self):
        self.adrs(adr_row("0007-queue.md", "Accepted", "webhook_retry, other", "x"))
        self.assertIn("0007-queue.md", self.recall("ajuste o `webhook_retry` por favor")[1])
        self.assertEqual(self.recall("ajuste o `webhook_retries` por favor")[1], "")

    def test_the_applies_to_map_is_cached_and_dropped_when_the_index_changes(self):
        self.applies_index()
        self.recall(PT_PROMPT, state=self.state)
        cache = self.state / ".recall-applies-to.json"
        self.assertTrue(cache.is_file())
        first = json.loads(cache.read_text(encoding="utf-8"))
        self.assertEqual(list(first["map"]), ["0010-bind-rules.md"])
        cache.write_text(json.dumps({**first, "map": {"0010-bind-rules.md": ["nothing/here"]}}), encoding="utf-8")
        self.assertEqual(self.recall(PT_PROMPT, state=self.state)[1], "")
        index = self.repo / "docs/development/adrs/README.md"
        later = first["key"][0] + 5_000_000_000
        os.utime(index, ns=(later, later))
        self.assertIn("0010-bind-rules.md", self.recall(PT_PROMPT, state=self.state)[1])
        self.assertEqual(json.loads(cache.read_text(encoding="utf-8"))["map"], first["map"])
        self.assertEqual([p.name for p in self.state.iterdir()], [".recall-applies-to.json"])

    def test_the_cache_is_machine_local(self):
        from devteam import paths
        self.assertTrue(paths.is_machine_local_record(".recall-applies-to.json"))


class RecallOverflowTest(_Recall):
    def many(self, count=8):
        self.adrs("".join(adr_row("{:04d}-queue-{}.md".format(i, i), "Accepted", "webhook, retry", "x" * 150) for i in range(1, count + 1)))

    def test_overflow_replaces_the_lowest_ranked_pointer_within_the_caps(self):
        self.many()
        lines = self.recall(PROMPT)[1].splitlines()
        self.assertEqual(len(lines), 5)
        self.assertEqual(sum(1 for line in lines if "(ADR)" in line), 4)
        self.assertIn("+4 more matched, not shown", lines[-1])
        self.assertIn('grep -i -e "', lines[-1])
        self.assertIn("docs/development/adrs/README.md", lines[-1])

    def test_overflow_respects_the_character_cap(self):
        self.many()
        out = self.recall(PROMPT, max_chars=500)[1]
        self.assertLessEqual(len(out), 500)
        self.assertIn("more matched, not shown", out.splitlines()[-1])

    def test_no_overflow_line_when_everything_fits(self):
        self.many(3)
        self.assertNotIn("not shown", self.recall(PROMPT)[1])

    def test_the_overflow_line_carries_no_invisible_characters(self):
        rows = "".join(adr_row("{:04d}-queue.md".format(i), "Accepted", "webhook‮, retry​", "x") for i in range(1, 8))
        self.adrs(rows)
        out = self.recall(PROMPT)[1]
        self.assertIn("not shown", out)
        self.assertNotRegex(out, "[​-‏‪-‮]")


@requires_bash()
class PreCompactShownSetTest(_Recall):
    def run_hook(self, payload):
        env = {"PATH": os.environ["PATH"], "HOME": str(self.tmp), "USER_DATA_DIR": str(self.state)}
        return subprocess.run(["bash", str(PRE_COMPACT)], input=json.dumps(payload), cwd=str(self.repo), env=env, capture_output=True, text=True)

    def test_compaction_clears_only_that_sessions_shown_set(self):
        mine, other, queue = (self.state / ".context-shown-s1"), (self.state / ".context-shown-s2"), (self.state / ".context-hints-s1")
        other.write_text("recall:b\n", encoding="utf-8")
        queue.write_text("pending hint\n", encoding="utf-8")
        opencode = {"sessionID": "s1", "session_id": "s1", "provider": "opencode", "hook_event_name": "PreCompact"}
        for payload in ({"session_id": "s1"}, opencode):
            mine.write_text("recall:a\n", encoding="utf-8")
            result = self.run_hook(payload)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertFalse(mine.exists())
            self.assertTrue(other.exists())
            self.assertTrue(queue.exists())

    def test_a_payload_without_a_session_changes_nothing_and_exits_cleanly(self):
        shown = self.state / ".context-shown-s1"
        shown.write_text("recall:a\n", encoding="utf-8")
        self.assertEqual(self.run_hook({"hook_event_name": "PreCompact"}).returncode, 0)
        self.assertTrue(shown.exists())

    def test_a_pointer_is_delivered_again_after_the_compaction(self):
        self.adrs(adr_row("0007-queue-policy.md", "Accepted", "webhook, retry", "x"))
        shown = self.state / ".context-shown-s1"
        self.assertNotEqual(self.recall(PROMPT, shown=shown)[1], "")
        self.assertEqual(self.recall(PROMPT, shown=shown)[1], "")
        self.run_hook({"session_id": "s1"})
        self.assertNotEqual(self.recall(PROMPT, shown=shown)[1], "")


class RecallHardeningTest(unittest.TestCase):
    """Hostile index text: invisible characters, glob work and option-like terms stay bounded."""

    @classmethod
    def setUpClass(cls):
        sys.path.insert(0, str(RECALL.parent))
        import recall

        cls.recall = recall

    def test_the_source_holds_no_raw_invisible_or_non_ascii_control_characters(self):
        text = RECALL.read_bytes().decode("utf-8")
        raw = [hex(ord(c)) for c in text if self.recall.INVISIBLE.match(c) and c not in "\n"]
        self.assertEqual(raw, [])

    def test_tag_characters_variation_selectors_and_bidi_are_stripped(self):
        dirty = "a\u202eb\U000e0041c\ufe0fd\u2028e\x00f"
        self.assertEqual(self.recall.INVISIBLE.sub("", dirty), "abcdef")

    def test_the_glob_step_budget_caps_a_hostile_index(self):
        hostile = "*a" * 50 + "b"
        paths = {"a" * 190 + str(i) for i in range(200)}
        meta = {"globs": [hostile] * 500}
        budget = [self.recall.GLOB_STEP_BUDGET]
        started = time.monotonic()
        self.recall.signal_rank(meta, [], (set(), paths, set(), set()), budget)
        self.assertLess(time.monotonic() - started, 1.0)
        self.assertLessEqual(self.recall.GLOB_STEP_BUDGET - budget[0], self.recall.GLOB_STEP_BUDGET + 1)
        self.assertLess(budget[0], 1)

    def test_a_spent_budget_fails_closed(self):
        self.assertFalse(self.recall.glob_match("*x", "aaaa", [0]))
        self.assertTrue(self.recall.glob_match("*a", "aaaa", [100]))

    def test_an_overflow_term_cannot_parse_as_a_grep_option(self):
        line = self.recall.overflow_line([("ADR", "docs/a/README.md", ["-rf"])])
        self.assertIn('grep -i -e "', line)


if __name__ == "__main__":
    unittest.main()
