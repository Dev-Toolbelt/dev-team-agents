"""Golden set for prompt recall (ADR-0109): which prompts must point at which ADRs, and which must not.

Runs `scripts/lib/recall.py` for real over a fixture ADR index and wiki index built in a throwaway
repository, so the expectations never depend on this repository's own ADRs. One table row is one case.
"""

import re
import unittest

from test_recall import _Recall, adr_row

from devteam_support import requires_bash  # noqa: F401 — keeps the support import path identical to test_recall

ADRS = (
    ("0007-queue-policy.md", "Accepted", "webhook, retry", "changing delivery or retry behavior", None),
    ("0010-bind-rules.md", "Accepted", "persistence, layout", "changing how a project is bound",
     "`scripts/lib/devteam/bind.py`, `scripts/install-*.sh`"),
    ("0048-hints.md", "Accepted", "hints, recall", "changing prompt-time pointers", None),
    ("0052-store-locking.md", "Accepted", "lock, atomic", "writing to the global store",
     "`scripts/lib/devteam/lock.py`"),
    ("0099-draft-idea.md", "Proposed", "webhook, retry", "not decided yet", None),
)
WIKI = (("`wiki/windows/path-limits.md`", "windows, path", "when a path nears the Windows limit"),)

#: (case, prompt, ADR file names that must be pointed at and no others)
GOLDEN = (
    ("english keywords", "please fix the webhook retries for the billing queue", {"0007-queue-policy.md"}),
    ("english second adr", "the recall hints need a better ranking for the prompt", {"0048-hints.md"}),
    ("proposed adr is never recalled", "please fix the webhook retries for the billing queue", {"0007-queue-policy.md"}),
    ("backticked path", "por favor ajuste o comportamento de `scripts/lib/devteam/bind.py` quando o projeto mudar",
     {"0010-bind-rules.md"}),
    ("path under a glob", "mexa em scripts/install-codex.sh agora mesmo", {"0010-bind-rules.md"}),
    ("literal basename", "arrume o arquivo lock.py por favor agora", {"0052-store-locking.md"}),
    ("adr-number reference", "o que diz a ADR-0048 sobre isso?", {"0048-hints.md"}),
    ("bare number reference", "veja o 0052 antes de continuar", {"0052-store-locking.md"}),
    ("identifier only", "ajuste o `webhook` por favor agora mesmo", {"0007-queue-policy.md"}),
    ("a bare common word", "o recall precisa melhorar bastante hoje", set()),
    ("a year", "o relatorio de 2048 precisa melhorar bastante", set()),
    ("a basename that only matches a wildcard segment", "arrume o arquivo install-codex.sh por favor agora", set()),
    ("an unrelated prompt", "write a haiku about the spring rain falling", set()),
)

POINTER = re.compile(r"docs/development/adrs/(\d{4}-[\w.-]+\.md)")


@requires_bash()
class RecallGoldenTest(_Recall):
    def setUp(self):
        super().setUp()
        self.adrs(*(adr_row(name, status, kw, when) for name, status, kw, when, _ in ADRS))
        for name, _status, _kw, _when, applies in ADRS:
            body = "# ADR\n\n**Status:** Accepted\n"
            if applies:
                body += "**Applies to:** {}\n".format(applies)
            self.write("docs/development/adrs/" + name, body + "\nBody\n")
        self.wiki(*("| {} | {} | {} |\n".format(*row) for row in WIKI))

    def pointed(self, prompt):
        out = self.recall(prompt, state=self.state)[1]
        return set(POINTER.findall(out)), out

    def test_the_golden_set_has_both_precision_and_recall(self):
        for case, prompt, expected in GOLDEN:
            with self.subTest(case=case):
                found, _out = self.pointed(prompt)
                self.assertEqual(found, expected, "missing: {} extra: {}".format(expected - found, found - expected))

    def test_every_golden_prompt_stays_within_the_line_and_character_caps(self):
        for case, prompt, _expected in GOLDEN:
            with self.subTest(case=case):
                out = self.pointed(prompt)[1]
                self.assertLessEqual(len(out.splitlines()), 5)
                self.assertLessEqual(len(out), 1200)

    def test_a_flood_of_matches_keeps_the_caps_and_says_what_was_left_out(self):
        rows = "".join(adr_row("{:04d}-queue-{}.md".format(i, i), "Accepted", "webhook, retry", "x" * 200) for i in range(100, 112))
        self.adrs(rows)
        out = self.pointed("please fix the webhook retries for the billing queue")[1]
        self.assertLessEqual(len(out.splitlines()), 5)
        self.assertLessEqual(len(out), 1200)
        self.assertIn("more matched, not shown", out.splitlines()[-1])


if __name__ == "__main__":
    unittest.main()
