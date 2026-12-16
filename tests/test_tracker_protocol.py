"""Tracker protocol and its first adapter: delivery per provider, contract, assets, pointers."""

import json
import re
import unittest

from devteam_support import REPO_ROOT, StoreTestCase, requires_bash

from devteam import bind, project, providers, versions

PROTOCOL = REPO_ROOT / "skills" / "shared" / "tracker-protocol"
ADAPTER = REPO_ROOT / "skills" / "integrations" / "github-issues"
ASSETS = ADAPTER / "assets"
INSTALLED_PROTOCOL = ".dev-team-agents/skills/shared/tracker-protocol/SKILL.md"

# Where each provider's bound tree carries framework skills. A provider added to
# ALL_PROVIDERS without a row fails `test_every_provider_has_a_fixture`.
SKILL_ROOTS = {
    "claude": ".claude/skills",
    "opencode": ".opencode/skills/dev-team-agents",
    "codex": ".codex/skills/dev-team-agents",
}

ASSET_FILES = (
    "labels.json",
    "pull_request_template.md",
    "ISSUE_TEMPLATE/task.yml",
    "ISSUE_TEMPLATE/bug.yml",
    "ISSUE_TEMPLATE/epic.yml",
    "ISSUE_TEMPLATE/config.yml",
)

ESTIMATE = re.compile(r"\b(estimates?|story[ -]?points?|points?|t-?shirt|size[: ])", re.IGNORECASE)


def headings(path):
    return [line[3:].strip() for line in path.read_text(encoding="utf-8").splitlines() if line.startswith("## ")]


def _strings(node):
    if isinstance(node, str):
        yield node
    elif isinstance(node, dict):
        for key, value in node.items():
            yield str(key)
            yield from _strings(value)
    elif isinstance(node, list):
        for value in node:
            yield from _strings(value)


def section(path, title):
    text = path.read_text(encoding="utf-8")
    match = re.search(r"^## " + re.escape(title) + r"\n(.*?)(?=^## |\Z)", text, re.DOTALL | re.MULTILINE)
    assert match, "{} lacks ## {}".format(path, title)
    return match.group(1)


def first_cells(body):
    cells = []
    for line in body.splitlines():
        if line.startswith("|") and not line.startswith("|---"):
            cells.append(line.split("|")[1])
    return cells[1:]


def _yaml():
    try:
        import yaml
    except ImportError:
        return None
    return yaml


class ProviderParityTest(unittest.TestCase):
    def test_every_provider_has_a_fixture(self):
        self.assertEqual(set(SKILL_ROOTS), set(providers.ALL_PROVIDERS))


@requires_bash()
class BoundDeliveryTest(StoreTestCase):
    def setUp(self):
        super().setUp()
        versions.install_from_tree(REPO_ROOT, version="3.0.0", force=True, make_current=True)

    def test_both_skills_and_assets_reach_each_provider(self):
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                root = self.new_project("tracker-" + provider)
                bind.bind(root, provider_names=[provider], mode="link")
                base = root / project.PROJECT_DIR / "skills"
                self.assertTrue((base / "shared" / "tracker-protocol" / "SKILL.md").is_file())
                self.assertTrue((base / "shared" / "tracker-protocol" / "references" / "adapter-template.md").is_file())
                self.assertTrue((base / "integrations" / "github-issues" / "SKILL.md").is_file())
                for asset in ASSET_FILES:
                    self.assertTrue((base / "integrations" / "github-issues" / "assets" / asset).is_file(), asset)
                scanned = root / SKILL_ROOTS[provider]
                for name in ("tracker-protocol", "github-issues"):
                    hits = list(scanned.glob(name + "/SKILL.md")) + list(scanned.glob("*/" + name + "/SKILL.md"))
                    self.assertEqual(len(hits), 1, "{} missing under {}".format(name, scanned))


class AdapterContractTest(unittest.TestCase):
    def test_adapter_has_every_template_section_in_order(self):
        required = headings(PROTOCOL / "references" / "adapter-template.md")
        self.assertGreater(len(required), 5)
        actual = [h for h in headings(ADAPTER / "SKILL.md") if h in required]
        self.assertEqual(actual, required)


class AssetsTest(unittest.TestCase):
    def test_labels_are_well_formed(self):
        labels = json.loads((ASSETS / "labels.json").read_text(encoding="utf-8"))
        self.assertIsInstance(labels, list)
        names = [label["name"] for label in labels]
        self.assertEqual(len(names), len(set(names)))
        for label in labels:
            self.assertRegex(label["color"].lstrip("#"), r"^[0-9a-fA-F]{6}$", label["name"])
            self.assertIsNone(ESTIMATE.search(label["name"]), label["name"])

    def test_issue_forms_parse_and_carry_no_estimate_field(self):
        yaml = _yaml()
        if yaml is None:
            self.skipTest("pyyaml is not installed")
        for form in ("task", "bug", "epic"):
            with self.subTest(form=form):
                data = yaml.safe_load((ASSETS / "ISSUE_TEMPLATE" / (form + ".yml")).read_text(encoding="utf-8"))
                for key in ("name", "description", "body"):
                    self.assertTrue(data.get(key), key)
                ids = [item["id"] for item in data["body"] if item.get("id")]
                self.assertEqual(len(ids), len(set(ids)))
                for text in _strings(data):
                    self.assertIsNone(ESTIMATE.search(text), text)

    def test_config_form_parses(self):
        yaml = _yaml()
        if yaml is None:
            self.skipTest("pyyaml is not installed")
        self.assertIsInstance(yaml.safe_load((ASSETS / "ISSUE_TEMPLATE" / "config.yml").read_text(encoding="utf-8")), dict)


class PointerRuleTest(unittest.TestCase):
    def test_pointers_use_the_installed_path(self):
        bare = re.compile(r"(?<![\w./-])skills/shared/tracker-protocol")
        mentioning = []
        for path in sorted(list((REPO_ROOT / "commands").glob("*.md")) + list((REPO_ROOT / "agents").glob("*.md"))):
            text = path.read_text(encoding="utf-8")
            if "tracker-protocol" not in text:
                continue
            mentioning.append(path.name)
            self.assertIn(INSTALLED_PROTOCOL, text, path.name)
            self.assertIsNone(bare.search(text), "{} uses a non-installed path".format(path.name))
        self.assertTrue(mentioning)

    def test_commands_never_name_the_adapter(self):
        for path in sorted((REPO_ROOT / "commands").glob("*.md")):
            self.assertNotIn("skills/integrations/github-issues", path.read_text(encoding="utf-8"), path.name)


class ProtocolAdapterCoverageTest(unittest.TestCase):
    def test_every_event_is_implemented_by_the_adapter(self):
        implemented = section(ADAPTER / "SKILL.md", "Event implementation")
        names = [n for cell in first_cells(section(PROTOCOL / "SKILL.md", "Events")) for n in re.findall(r"`(\w+)`", cell)]
        self.assertGreaterEqual(len(names), 8)
        for name in names:
            self.assertIn("`" + name + "`", implemented, name)

    def test_every_status_is_mapped_by_the_adapter(self):
        mapped = section(ADAPTER / "SKILL.md", "Status mapping")
        names = [n for cell in first_cells(section(PROTOCOL / "SKILL.md", "Status Set")) for n in re.findall(r"`(\w+)`", cell)]
        self.assertEqual(len(names), 6)
        for name in names:
            self.assertIn("`" + name + "`", mapped, name)


class LocalModeGateTest(unittest.TestCase):
    GATE = "`BACKLOG_LOCATION` is set, not `local`, and names a conforming adapter"

    def test_commands_mentioning_the_protocol_carry_the_gate(self):
        seen = []
        for path in sorted((REPO_ROOT / "commands").glob("*.md")):
            text = path.read_text(encoding="utf-8")
            if "tracker-protocol" in text:
                seen.append(path.name)
                self.assertIn(self.GATE, text, path.name)
        self.assertTrue(seen)


class GuideParityTest(unittest.TestCase):
    def test_translations_share_structure(self):
        counts = []
        for name in ("tracker-protocol.md", "tracker-protocol.pt-BR.md"):
            lines = (REPO_ROOT / "docs" / name).read_text(encoding="utf-8").splitlines()
            counts.append((
                sum(1 for line in lines if line.startswith("#")),
                sum(1 for line in lines if line.startswith("```")),
                sum(1 for line in lines if line.startswith("|")),
            ))
        self.assertEqual(counts[0], counts[1])


class BranchExampleTest(unittest.TestCase):
    UNDERSCORE = re.compile(r"\b(feat|fix|chore|docs|refactor|test)/[A-Za-z0-9-]*\d+_")

    def test_no_shipped_file_shows_an_underscore_branch(self):
        roots = [PROTOCOL, ADAPTER, REPO_ROOT / "commands", REPO_ROOT / "agents"]
        checked = 0
        for root in roots:
            for path in sorted(root.rglob("*")):
                if path.is_file() and path.suffix in (".md", ".yml", ".json"):
                    checked += 1
                    hit = self.UNDERSCORE.search(path.read_text(encoding="utf-8"))
                    self.assertIsNone(hit, "{}: {}".format(path, hit and hit.group(0)))
        self.assertGreater(checked, 20)


if __name__ == "__main__":
    unittest.main()
