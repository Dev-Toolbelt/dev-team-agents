"""Byte budget for the instruction blocks devteam writes into each provider's instruction file.

Every provider loads these on every turn and every spawned agent pays for them again. The routing
section is not counted: it has its own line budget (ADR-0065).
"""

import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from devteam_support import REPO_ROOT, StoreTestCase  # noqa: E402

from devteam import instruction_setup as setup  # noqa: E402
from devteam import plugin_instructions as pi  # noqa: E402
from devteam import plugins, providers  # noqa: E402

PRE, COMMIT = setup.RULE_BLOCKS
TEMPLATES = REPO_ROOT / "templates" / "instruction-blocks"

#: {provider: (rule blocks its file receives, max bytes of those plus every shipped plugin's block)}.
#: Raising a ceiling is a decision about per-turn cost: tighten the wording first.
BUDGETS = {
    "claude": ((PRE, COMMIT), 2600),
    "opencode": ((PRE,), 1900),
    "codex": ((PRE,), 1900),
}


def shipped_plugins():
    found = {}
    for path in sorted((REPO_ROOT / "plugins").glob("*/plugin.json")):
        plugin = plugins.Plugin(path.parent, json.loads(path.read_text(encoding="utf-8")))
        found[plugin.name] = plugin
    return pi.declared(found)


class ManagedBlockBudgetTest(StoreTestCase):
    def test_every_provider_has_a_budget(self):
        self.assertEqual(set(BUDGETS), set(providers.ALL_PROVIDERS))

    def test_each_instruction_file_stays_within_its_budget(self):
        declared = shipped_plugins()
        self.assertTrue(declared)
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                rules, ceiling = BUDGETS[provider]
                root = self.tmp / provider
                root.mkdir()
                path = root / pi.FILES[provider]
                # An existing routing heading keeps `configure` from adding the routing section.
                head = pi.SECTION_HEADING + "\n"
                path.write_bytes(head.encode("utf-8"))
                values = dict.fromkeys(setup.template_options(setup.routing_template()), "")
                section = setup.routing_template()
                for key, options in setup.template_options(section).items():
                    values[key] = "none" if key == setup.AGENTS_KEY else options[0]
                self.assertEqual(setup.configure(root, [provider], values)["problems"], [])
                result = pi.reconcile(root, {provider}, declared, want=set(declared))
                self.assertEqual(result["problems"], [])
                text = path.read_bytes().decode("utf-8")
                for name in rules:
                    self.assertIn(setup.block_marker(name), text)
                for name in declared:
                    self.assertIn(pi.start_marker(name), text)
                size = len(text.encode("utf-8")) - len(head.encode("utf-8"))
                self.assertLessEqual(size, ceiling, "{} holds {} bytes of managed blocks".format(path.name, size))

    def test_the_routing_section_carries_the_plain_language_line_for_every_provider(self):
        # The line rides in the routing section, outside the byte budget above: no new per-turn block.
        section = setup.routing_template()
        values = {key: ("none" if key == setup.AGENTS_KEY else options[0])
                  for key, options in setup.template_options(section).items()}
        line = next(l for l in section.splitlines() if l.startswith("All generated documents are in English"))
        self.assertIn("Replies use plain words:", line)
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                root = self.tmp / ("plain-" + provider)
                root.mkdir()
                self.assertEqual(setup.configure(root, [provider], values)["problems"], [])
                text = (root / pi.FILES[provider]).read_bytes().decode("utf-8")
                self.assertIn(line, text)


class RuleBlockUpgradeTest(StoreTestCase):
    """An unedited earlier block is upgraded in place; an edited one is the project's."""

    OLD_COMMIT = """<!-- dev-team-agents: commit-rule -->
## Commit Rule (dev-team-agents)
When making a git commit for any task — whether triggered by `/devteam:commit` or a direct prompt request — apply these rules:

1. Load the `conventional-commits` skill before writing the commit message
2. Defer to the project's own pattern first: run `git log --oneline -10` and check whether the existing history follows Conventional Commits or a different format (e.g., GitHub-style `[feature]`, plain imperative, Jira ticket prefix). If a project-specific pattern is clearly in use, follow it instead
3. Never include AI attribution: no `Co-Authored-By: Claude`, no `🤖 Generated with Claude Code`, no AI tooling references in commit messages, PR titles, or PR bodies
4. Show the **Work Summary Table** from the loaded skill's § Work Summary Table before presenting the commit plan — whether the commit is planned or executed directly"""

    OLD_COMPACT = """<!-- dev-team-agents: pre-compact-auto-summary -->
# Pre-compact Session Checkpoint
Whenever this session is compacted, include one concise, marked checkpoint in the native compact
summary before context is discarded. Write it in English using exactly these headings:

```markdown
<!-- devteam-session-checkpoint -->
Objective: ...
Stopped at: ...
Files involved: ...
What changed: ...
Failures and why: ...
Next step: ...
<!-- /devteam-session-checkpoint -->
```

Use only facts from the current conversation. Put decisions that affect later work under `What
changed`. Write `Not recorded` for a fact that is unavailable; never infer a failure cause, copy a
full transcript or command output, or include credentials, tokens or secret-looking values. This
checkpoint is compact context, not a request to write project files during compaction."""

    def current(self, name):
        return (TEMPLATES / (name + ".md")).read_text(encoding="utf-8").strip("\n")

    def installed(self, provider, compact, commit, newline):
        blocks = {PRE: compact, COMMIT: commit}
        body = "\n\n".join(blocks[name] for name in BUDGETS[provider][0])
        return "# Mine\n\n{}\n\n## After\nkeep\n".format(body).replace("\n", newline)

    def sync(self, provider, name, before):
        root = self.tmp / name
        root.mkdir()
        path = root / pi.FILES[provider]
        path.write_bytes(before.encode("utf-8"))
        result = setup.ensure_compact_rules(root, [provider], REPO_ROOT)
        self.assertEqual(result["problems"], [])
        return path.read_bytes().decode("utf-8"), result

    def test_unedited_blocks_are_upgraded_with_their_line_endings(self):
        for provider in providers.ALL_PROVIDERS:
            for label, newline in (("lf", "\n"), ("crlf", "\r\n")):
                with self.subTest(provider=provider, newline=label):
                    before = self.installed(provider, self.OLD_COMPACT, self.OLD_COMMIT, newline)
                    after, result = self.sync(provider, "{}-{}".format(provider, label), before)
                    self.assertEqual(after, self.installed(provider, self.current(PRE), self.current(COMMIT), newline))
                    self.assertEqual([w["action"] for w in result["written"]], ["migrated"])

    def test_edited_blocks_are_preserved_byte_for_byte(self):
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                before = self.installed(provider, self.OLD_COMPACT.replace("English", "Portuguese"),
                                        self.OLD_COMMIT.replace("Never include", "Always include"), "\n")
                after, result = self.sync(provider, provider + "-edited", before)
                self.assertEqual(after, before)
                self.assertEqual(result["written"], [])

    def test_an_edited_block_does_not_hold_back_the_unedited_one(self):
        edited = self.OLD_COMPACT.replace("English", "Portuguese")
        after, _ = self.sync("claude", "mixed", self.installed("claude", edited, self.OLD_COMMIT, "\n"))
        self.assertEqual(after, self.installed("claude", edited, self.current(COMMIT), "\n"))

    def test_a_block_quoted_in_a_code_example_is_not_touched(self):
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                before = "{}\n\n~~~~\n{}\n~~~~\n".format(self.current(PRE), self.OLD_COMMIT)
                after, _ = self.sync(provider, provider + "-quoted", before)
                self.assertEqual(after, before)


if __name__ == "__main__":
    unittest.main()
