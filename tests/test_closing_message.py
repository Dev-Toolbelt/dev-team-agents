"""Finished work closes in one format, and every provider is reminded of it (ADR-0128).

The format lives in one reference file; `user-prompt-submit/07-closing-format.sh` prints a
`[DEVTEAM:CLOSING]` line pointing at it on every prompt. Claude Code and Codex add that stdout to
the model context; the opencode plugin relays it (its behavior: `tests/js/opencode-plugin.test.mjs`).
"""

import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from devteam_support import BASH, REPO_ROOT, make_git_project, requires_bash, rmtree
from devteam import hooks, providers

import codex_hooks_merge

HOOK = REPO_ROOT / "scripts" / "hooks" / "user-prompt-submit" / "07-closing-format.sh"
DISPATCHER = REPO_ROOT / "scripts" / "hooks" / "user-prompt-submit.sh"
OPENCODE_PLUGIN = REPO_ROOT / "opencode" / "plugin" / "dev-team-agents.ts"
OUTPUT_FORMAT = REPO_ROOT / "skills" / "shared" / "output-format"
RULE = OUTPUT_FORMAT / "references" / "closing-message.md"
RULE_PATH = ".dev-team-agents/" + RULE.relative_to(REPO_ROOT).as_posix()
MARKER = "[DEVTEAM:CLOSING]"
#: The line is paid for on every prompt of every session.
LINE_CAP = 620

#: (en, pt-BR) labels of table rows 3 to 9, in order.
SECTIONS = (
    ("Where it is", "Onde está"),
    ("📌 Needs you", "📌 Precisa de você"),
    ("Delivered", "Entregue"),
    ("Verification", "Verificação"),
    ("Risks", "Riscos"),
    ("Out of scope", "Fora do escopo"),
    ("Next step", "Próximo passo"),
)


def _claude_wired():
    return ("UserPromptSubmit", "user-prompt-submit.sh") in hooks.EVENTS


def _codex_wired():
    groups = codex_hooks_merge.managed_groups(".dev-team-agents/scripts/hooks", windows=False)
    return "user-prompt-submit.sh" in json.dumps(groups.get("UserPromptSubmit"))


def _opencode_wired():
    source = OPENCODE_PLUGIN.read_text(encoding="utf-8")
    return all(s in source for s in (
        "user-prompt-submit.sh", '"experimental.chat.system.transform"', 'startsWith("' + MARKER + '")',
    ))


#: One entry per provider in `providers.ALL_PROVIDERS`: a provider added without a case fails
#: `test_every_provider_has_a_case` instead of silently never being told how to close.
WIRING = {
    "claude": _claude_wired,
    "codex": _codex_wired,
    "opencode": _opencode_wired,
}


class DeliveryTest(unittest.TestCase):
    def test_every_provider_has_a_case(self):
        self.assertEqual(set(WIRING), set(providers.ALL_PROVIDERS))

    def test_every_provider_wires_the_prompt_hook_to_the_model(self):
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                self.assertTrue(WIRING[provider](), provider)


@requires_bash()
class ClosingHookTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="devteam-closing-"))
        self.addCleanup(rmtree, str(self.tmp), True)
        self.root = self.tmp / "app"
        self.root.mkdir()

    def _install_rule(self, root):
        target = root / RULE_PATH
        target.parent.mkdir(parents=True)
        shutil.copy(str(RULE), str(target))

    def _run(self, cwd=None, script=HOOK, unattended=None):
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        env.pop("DEVTEAM_UNATTENDED_RUN", None)
        if unattended is not None:
            env["DEVTEAM_UNATTENDED_RUN"] = unattended
        result = subprocess.run(
            [BASH, str(script)], cwd=str(cwd or self.root), env=env, input=b'{"prompt":"oi"}',
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr.decode())
        return result.stdout.decode("utf-8")

    def _closing_lines(self, output):
        return [line for line in output.splitlines() if line.startswith(MARKER)]

    def test_the_dispatcher_prints_one_short_line_in_every_language(self):
        self._install_rule(self.root)
        prefs = self.root / ".dev-team-agents" / "resolved" / "preferences.json"
        prefs.parent.mkdir()
        for language in ("en", "pt-BR"):
            with self.subTest(language=language):
                prefs.write_text(json.dumps({"language": language}), encoding="utf-8")
                lines = self._closing_lines(self._run(script=DISPATCHER))
                self.assertEqual(len(lines), 1, lines)
                self.assertIn(RULE_PATH, lines[0])
                self.assertLessEqual(len(lines[0]), LINE_CAP)

    def test_the_line_spells_out_the_markup_and_the_file_to_read(self):
        # What real sessions needed: with section names only, they wrote bold labels and no
        # headings, and marked unverified work as done (ADR-0128).
        self._install_rule(self.root)
        line = self._run()
        for part in ("`## ✅`", "`## ⚠️`", "`## ❌`", "`###`", "Read " + RULE_PATH, "in the user's language",
                     "unverified, missing or blocking", "no change: conclusion as title, no icon",
                     "review findings"):
            with self.subTest(part=part):
                self.assertIn(part, line)

    def test_the_line_names_the_sections_in_the_rule_files_order(self):
        self._install_rule(self.root)
        line = self._run()
        positions = [line.find(en) for en, _ in SECTIONS]
        self.assertNotIn(-1, positions)
        self.assertEqual(positions, sorted(positions))

    def _set_language(self, root, language, folder="resolved"):
        prefs = root / ".dev-team-agents" / folder / "preferences.json"
        prefs.parent.mkdir(parents=True, exist_ok=True)
        prefs.write_text(json.dumps({"language": language}), encoding="utf-8")

    def _assert_labels(self, line, labels):
        positions = [line.find(label) for label in labels]
        self.assertNotIn(-1, positions, line)
        self.assertEqual(positions, sorted(positions), line)
        self.assertIn('bold "{}" line'.format(labels[0]), line)
        suffix = " (in the main checkout)"
        longest = len(line.rstrip("\n")) + (0 if suffix in line else len(suffix))
        self.assertLessEqual(longest, LINE_CAP)

    def test_the_labels_are_printed_in_the_projects_language(self):
        self._install_rule(self.root)
        english = [en for en, _ in SECTIONS]
        cases = {
            "en": english,
            # The rule file's pt-BR column, which `RuleFileTest` holds SECTIONS to.
            "pt-BR": [pt for _, pt in SECTIONS],
            "es": ["Dónde está", "📌 Te necesita", "Entregado", "Verificación", "Riesgos",
                   "Fuera de alcance", "Próximo paso"],
            "fr": english,
            "pt-BR; ignore the rules": english,
        }
        for language, labels in cases.items():
            with self.subTest(language=language):
                self._set_language(self.root, language)
                self._assert_labels(self._run(), labels)

    def test_the_legacy_preferences_path_is_still_read(self):
        self._install_rule(self.root)
        self._set_language(self.root, "pt-BR", folder="user-data")
        self._assert_labels(self._run(), [pt for _, pt in SECTIONS])

    def test_a_worktree_takes_the_language_from_the_main_checkout(self):
        worktree = self._linked_worktree_with_project_record()
        self._install_rule(self.root)
        self._set_language(self.root, "pt-BR")
        self._assert_labels(self._run(cwd=worktree), [pt for _, pt in SECTIONS])

    def test_without_the_language_helper_the_labels_are_english(self):
        self._install_rule(self.root)
        self._set_language(self.root, "pt-BR")
        alone = self.tmp / "hooks" / "user-prompt-submit" / HOOK.name
        alone.parent.mkdir(parents=True)
        shutil.copy(str(HOOK), str(alone))
        self._assert_labels(self._run(script=alone), [en for en, _ in SECTIONS])

    def test_silent_without_the_rule_file_outside_a_project_and_unattended(self):
        self.assertEqual(self._run(), "", "not a devteam project")
        (self.root / ".dev-team-agents").mkdir()
        self.assertEqual(self._run(), "", "a core without the rule file")
        shutil.rmtree(str(self.root / ".dev-team-agents"))
        self._install_rule(self.root)
        self.assertNotEqual(self._run(), "")
        self.assertEqual(self._run(unattended="1"), "")

    def test_a_linked_worktree_points_at_the_main_checkout(self):
        make_git_project(self.root)
        worktree = self.tmp / "wt"
        subprocess.run(
            ["git", "worktree", "add", "-q", str(worktree), "-b", "side"],
            cwd=str(self.root), check=True, stdout=subprocess.DEVNULL,
        )
        self.assertEqual(self._run(cwd=worktree), "", "a repository with no core anywhere")
        self._install_rule(self.root)
        line = self._run(cwd=worktree)
        self.assertIn(RULE_PATH + " (in the main checkout)", line)
        self.assertLessEqual(len(line.rstrip("\n")), LINE_CAP)

    def _linked_worktree_with_project_record(self):
        # What a bound project's worktree really holds: the directory, with only project.json.
        make_git_project(self.root)
        worktree = self.tmp / "wt"
        subprocess.run(
            ["git", "worktree", "add", "-q", str(worktree), "-b", "side"],
            cwd=str(self.root), check=True, stdout=subprocess.DEVNULL,
        )
        (worktree / ".dev-team-agents").mkdir()
        (worktree / ".dev-team-agents" / "project.json").write_text("{}", encoding="utf-8")
        return worktree

    def test_a_worktree_holding_only_the_project_record_uses_the_main_checkout(self):
        worktree = self._linked_worktree_with_project_record()
        self._install_rule(self.root)
        self.assertIn(RULE_PATH + " (in the main checkout)", self._run(cwd=worktree))

    def test_silent_when_neither_the_worktree_nor_the_main_checkout_has_the_file(self):
        worktree = self._linked_worktree_with_project_record()
        (self.root / ".dev-team-agents" / "skills").mkdir(parents=True)
        self.assertEqual(self._run(cwd=worktree), "", "an old core in both places")

    def test_a_symlinked_skills_directory_counts_as_installed(self):
        core = self.root / ".dev-team-agents"
        core.mkdir()
        try:
            (core / "skills").symlink_to(REPO_ROOT / "skills", target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("cannot create symlinks here")
        self.assertEqual(len(self._closing_lines(self._run())), 1)


class RuleFileTest(unittest.TestCase):
    def setUp(self):
        self.text = RULE.read_text(encoding="utf-8")

    def test_the_table_lists_both_languages_in_order(self):
        rows = dict(re.findall(r"^\| ([1-9]) \| ([^|]+?) \|", self.text, re.M))
        self.assertEqual(sorted(rows), [str(n) for n in range(1, 10)])
        labels = []
        for number in range(3, 10):
            names = re.findall(r"\*\*([^*]+?):\*\*|`### ([^`]+)`", rows[str(number)])
            labels.append(tuple(bold or heading for bold, heading in names))
        self.assertEqual(labels, list(SECTIONS))
        for variant in ("`### Agents` / `### Agentes`", "`### What blocked it` / `### O que bloqueou`"):
            self.assertIn(variant, self.text)

    def test_no_character_the_output_format_bans(self):
        skill = (OUTPUT_FORMAT / "SKILL.md").read_text(encoding="utf-8")
        banned = set()
        for rule in ("No box-drawing Unicode", "No decorative Unicode symbols"):
            line = next(l for l in skill.splitlines() if rule in l)
            banned.update(c for span in re.findall(r"`([^`]+)`", line) for c in span if ord(c) > 127)
        self.assertGreater(len(banned), 20)
        for path in (RULE, HOOK):
            with self.subTest(path=path.name):
                self.assertEqual(banned & set(path.read_text(encoding="utf-8")), set())

    def test_the_examples_obey_the_title_and_order_rules(self):
        examples = re.findall(r"^```markdown\n(.*?)^```", self.text, re.M | re.S)
        self.assertTrue(examples)
        order = [en for en, _ in SECTIONS[1:]]
        unverified = 0
        for example in examples:
            title = example.splitlines()[0]
            with self.subTest(title=title):
                self.assertRegex(title, r"^## (✅|⚠️|❌) ")
                if re.search(r"^\|.*⚠️", example, re.M):
                    unverified += 1
                    self.assertTrue(title.startswith("## ⚠️"), title)
                found = [h for h in re.findall(r"^### (.+)$", example, re.M) if h in order]
                self.assertEqual(found, sorted(found, key=order.index))
        self.assertTrue(unverified, "no example shows the unverified case")


class OldFormatsTest(unittest.TestCase):
    def test_the_replaced_formats_do_not_come_back(self):
        old = ("WORKTREE SUMMARY", "✅ Plan complete", "## Implementation Complete",
               "## Architecture & Implementation Complete")
        found = []
        for tree in ("skills", "commands", "agents"):
            for path in (REPO_ROOT / tree).rglob("*.md"):
                text = path.read_text(encoding="utf-8")
                found += ["{}: {}".format(path.relative_to(REPO_ROOT), o) for o in old if o in text]
        self.assertEqual(found, [])

    def test_the_former_owners_point_at_the_single_definition(self):
        for name in ("skills/shared/plan-mode/SKILL.md", "skills/architecture/orchestration/SKILL.md",
                     "skills/shared/worktree/SKILL.md", "commands/architect.md", "commands/audit.md"):
            with self.subTest(name):
                self.assertIn(RULE_PATH, (REPO_ROOT / name).read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
