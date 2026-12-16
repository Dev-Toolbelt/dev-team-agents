"""Only the allowlisted skills are offered to the model, and the others still load by path.

These tests bind THIS repository's tree for every provider and read what each provider
would scan. They apply each provider's listing rule to the delivered files; they do not
start the providers, so they prove the markers arrive, not that a CLI honours them.
"""

import importlib.util
import shutil
import tempfile
import unittest
from pathlib import Path

from devteam_support import REPO_ROOT, StoreTestCase, requires_bash

from devteam import bind, project, providers, versions

_spec = importlib.util.spec_from_file_location("skill_listing", str(REPO_ROOT / "helpers" / "skill-listing.py"))
listing = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(listing)


def _flagged(skill_dir):
    parsed = listing.split_frontmatter((skill_dir / "SKILL.md").read_text(encoding="utf-8"))
    return parsed is not None and any(line.rstrip("\r\n") == listing.FLAG_LINE for line in parsed[0])


def _codex_denied(skill_dir):
    sidecar = skill_dir / listing.SIDECAR
    return sidecar.is_file() and "allow_implicit_invocation: false" in sidecar.read_text(encoding="utf-8")


# Where each provider scans for framework skills, and the rule by which it leaves one out.
# A provider added to ALL_PROVIDERS without a row fails `test_every_provider_has_a_fixture`.
FIXTURES = {
    "claude": {"root": ".claude/skills", "pattern": "*/SKILL.md", "hidden": _flagged},
    "opencode": {"root": ".opencode/skills/dev-team-agents", "pattern": "**/SKILL.md", "hidden": _flagged},
    "codex": {"root": ".codex/skills/dev-team-agents", "pattern": "**/SKILL.md", "hidden": _codex_denied},
}


def scan(root):
    """SKILL.md directories under root, following the symlinks a link bind creates."""
    found = []
    for child in sorted(root.iterdir()):
        if not child.is_dir():
            continue
        if (child / "SKILL.md").is_file():
            found.append(child)
        else:
            found.extend(scan(child))
    return found


class SourceTreeTest(unittest.TestCase):
    def setUp(self):
        self.allowed, self.unreferenced = listing.load_allowlist()

    def test_every_provider_has_a_fixture(self):
        self.assertEqual(set(FIXTURES), set(providers.ALL_PROVIDERS))

    def test_the_tree_matches_the_allowlist(self):
        self.assertEqual(listing.check(REPO_ROOT, self.allowed, self.unreferenced), [])

    def test_vendored_skills_carry_no_framework_marker(self):
        for name, directory in listing.skill_dirs(REPO_ROOT).items():
            if listing.is_vendored(directory):
                self.assertFalse((directory / listing.SIDECAR).exists(), name)


class HelperTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="devteam-listing-"))
        self.addCleanup(shutil.rmtree, str(self.root), True)
        for top in ("agents", "commands", "templates"):
            (self.root / top).mkdir()
        self.shown = self._skill("shared", "shown")
        self.hidden = self._skill("devops", "hidden")
        self.vendored = self._skill("third-party", "vendored")
        self.agent = self.root / "agents" / "a.md"
        self.agent.write_text("Read `.dev-team-agents/skills/devops/hidden/SKILL.md`.\n", encoding="utf-8")
        listing.apply(self.root, {"shown"})

    def _skill(self, category, name):
        directory = self.root / "skills" / category / name
        directory.mkdir(parents=True)
        text = "---\nname: {0}\ndescription: {0}\n---\n\nBody.\n".format(name)
        (directory / "SKILL.md").write_text(text, encoding="utf-8")
        return directory

    def check(self):
        return listing.check(self.root, {"shown"}, set())

    def test_apply_marks_only_the_hidden_first_party_skill(self):
        self.assertTrue(_flagged(self.hidden) and _codex_denied(self.hidden))
        for directory in (self.shown, self.vendored):
            self.assertFalse(_flagged(directory) or _codex_denied(directory), directory)
        self.assertEqual(self.check(), [])

    def test_apply_is_idempotent(self):
        before = (self.hidden / "SKILL.md").read_bytes()
        listing.apply(self.root, {"shown"})
        self.assertEqual((self.hidden / "SKILL.md").read_bytes(), before)

    def test_allowlisting_a_skill_removes_both_markers(self):
        listing.apply(self.root, {"shown", "hidden"})
        self.assertFalse(_flagged(self.hidden))
        self.assertFalse((self.hidden / "agents").exists())

    def test_a_missing_sidecar_is_reported(self):
        (self.hidden / listing.SIDECAR).unlink()
        self.assertIn("must have agents/openai.yaml", "\n".join(self.check()))

    def test_a_name_only_reference_is_reported(self):
        for tree in ("agents", "commands"):
            path = self.root / tree / "b.md"
            path.write_text("Load the `hidden` skill.\n", encoding="utf-8")
            self.assertIn("is hidden from the skill listing", "\n".join(self.check()), tree)
            path.unlink()

    def test_every_name_sharing_a_load_clause_is_reported(self):
        self._skill("devops", "second")
        listing.apply(self.root, {"shown"})
        with self.agent.open("a", encoding="utf-8") as handle:
            handle.write("Read `.dev-team-agents/skills/devops/second/SKILL.md`.\n")
        self.assertEqual(self.check(), [])
        path = self.root / "agents" / "b.md"
        for line in (
            "Load `shown` and `hidden`.",
            "Load the `hidden`, `shown`, and `second` skills.",
            "Apply the `hidden` and `shown` skills.",
            "Use skills `shown`, `hidden` here.",
            "Load `shown` (always) + `hidden`.",
        ):
            with self.subTest(line=line):
                path.write_text(line + "\n", encoding="utf-8")
                self.assertIn("agents/b.md:1: `hidden` is hidden from the skill listing", "\n".join(self.check()))

    def test_an_already_loaded_note_exempts_only_the_name_beside_it(self):
        path = self.root / "agents" / "b.md"
        for line in (
            "Apply the `shown` skill (already loaded above), then load the `hidden` skill.",
            "From the already-loaded `shown` skill, then apply the `hidden` skill.",
            "Load the `hidden` skill and the `shown` skill, already loaded above.",
            "The interaction skill loaded above applies; load `hidden` first.",
        ):
            with self.subTest(line=line):
                path.write_text(line + "\n", encoding="utf-8")
                self.assertIn("agents/b.md:1: `hidden` is hidden from the skill listing", "\n".join(self.check()))
        for line in (
            "Run the `hidden` skill (loaded above)'s pre-flight.",
            "Audit first (`hidden` skill, already loaded above).",
            "Apply the probe from the already-loaded `hidden` skill.",
        ):
            with self.subTest(line=line):
                path.write_text(line + "\n", encoding="utf-8")
                self.assertEqual(self.check(), [])

    def test_a_name_beside_an_already_loaded_note_is_accepted(self):
        with self.agent.open("a", encoding="utf-8") as handle:
            handle.write("Apply the `hidden` skill (already loaded above).\n")
        self.assertEqual(self.check(), [])

    def test_a_hidden_skill_nothing_names_by_path_is_reported(self):
        self.agent.write_text("Nothing.\n", encoding="utf-8")
        self.assertIn("no agent, command, skill or template names its path", "\n".join(self.check()))

    def test_a_path_with_the_wrong_category_is_reported(self):
        with self.agent.open("a", encoding="utf-8") as handle:
            handle.write("Read `.dev-team-agents/skills/shared/hidden/SKILL.md`.\n")
        self.assertIn("names category `shared`", "\n".join(self.check()))


@requires_bash()
class BoundListingTest(StoreTestCase):
    def setUp(self):
        super().setUp()
        versions.install_from_tree(REPO_ROOT, version="3.0.0", force=True, make_current=True)
        self.allowed, self.unreferenced = listing.load_allowlist()
        self.skills = listing.skill_dirs(REPO_ROOT)
        self.hidden = listing.hidden_skills(REPO_ROOT, self.allowed)

    def bound(self, provider, mode):
        root = self.new_project("{}-{}".format(provider, mode))
        bind.bind(root, provider_names=[provider], mode=mode)
        return root

    def assert_listing(self, provider, root):
        fixture = FIXTURES[provider]
        delivered = {d.name: d for d in scan(root / fixture["root"]) if d.name in self.skills}
        self.assertEqual(set(delivered), set(self.skills))
        first_party = {n for n, d in self.skills.items() if not listing.is_vendored(d)}
        listed = {n for n in first_party if not fixture["hidden"](delivered[n])}
        self.assertEqual(listed, self.allowed)

    def assert_path_loads(self, root):
        base = root / project.PROJECT_DIR / "skills"
        unreadable = []
        for name in self.hidden:
            rel = (self.skills[name] / "SKILL.md").relative_to(REPO_ROOT / "skills")
            if not (base / rel).is_file() or (base / rel).read_bytes() != (REPO_ROOT / "skills" / rel).read_bytes():
                unreadable.append(rel.as_posix())
        self.assertEqual(unreadable, [])

    def test_a_link_bind_of_each_provider_lists_only_the_allowlist(self):
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                root = self.bound(provider, "link")
                self.assert_listing(provider, root)
                self.assert_path_loads(root)

    def test_a_copy_bind_of_each_provider_lists_only_the_allowlist(self):
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                root = self.bound(provider, "copy")
                self.assert_listing(provider, root)
                self.assert_path_loads(root)


if __name__ == "__main__":
    unittest.main()
