"""The three shipped tool definitions (ADR-0092): logo-kit, seo-guide and design-system.

Read from the real workflows directory, not fixtures. The step blocks are copies of
``static-site.json``'s, and these tests keep the two from drifting.
"""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import devteam_support  # noqa: E402,F401
from devteam import headless, providers, workflow  # noqa: E402

SHIPPED = Path(workflow.WORKFLOWS_DIR)
CORE = SHIPPED.parents[3]
TOOL_COMMANDS = {"logo-kit": ["logo-kit"], "seo-guide": ["brief", "seo-guide"], "design-system": ["design-system"]}
COPIED_STEPS = {"logo-kit": ["logo-kit"], "seo-guide": ["briefing", "seo-guide"], "design-system": ["design-system"]}
COPIED_INPUTS = {"logo-kit": "logo-reference", "seo-guide": "briefing"}


def _static():
    return json.loads((SHIPPED / "static-site.json").read_text(encoding="utf-8"))


class ShippedToolDefinitionsTest(unittest.TestCase):
    def test_each_loads_through_the_real_loader_as_a_tool(self):
        for name in TOOL_COMMANDS:
            with self.subTest(name=name):
                definition = workflow.load_definition(name)
                self.assertTrue(workflow.is_tool(definition))
                self.assertEqual(definition["name"], name)

    def test_list_kind_tool_is_exactly_the_three_and_plain_list_is_the_site(self):
        self.assertEqual(sorted(w["name"] for w in workflow.list_workflows("tool")), sorted(TOOL_COMMANDS))
        self.assertEqual([w["name"] for w in workflow.list_workflows()], ["static-site"])

    def test_the_copied_step_blocks_equal_static_sites(self):
        site = {s["id"]: s for s in _static()["steps"]}
        for name, ids in COPIED_STEPS.items():
            steps = {s["id"]: s for s in workflow.load_definition(name)["steps"]}
            for step_id in ids:
                with self.subTest(name=name, step=step_id):
                    keys = ("command", "profile", "artifacts")
                    for key in keys:
                        self.assertEqual(steps[step_id].get(key), site[step_id].get(key))
                    if name != "design-system":
                        # A tool's step differs from the site's by the pre-run answers only (ADR-0120).
                        self.assertEqual([a for a in steps[step_id]["args"] if a != "{answers}"], site[step_id]["args"])
                        self.assertEqual(steps[step_id]["args"][-1], "{answers}")
                        self.assertIs(steps[step_id].get("clarify"), True)

    def test_the_copied_inputs_equal_static_sites(self):
        site = {i["key"]: i for i in _static()["inputs"]}
        for name, key in COPIED_INPUTS.items():
            with self.subTest(name=name):
                self.assertEqual(workflow.load_definition(name)["inputs"], [site[key]])

    def test_the_design_system_always_reads_a_brand_image(self):
        definition = workflow.load_definition("design-system")
        self.assertEqual(definition["steps"][0]["args"], ["{inputs:brand-image:first-image}", "{answers}"])
        self.assertEqual(definition["inputs"], [{"key": "brand-image", "label": "Brand image", "min": 1,
                                                 "extensions": ["png", "jpg", "jpeg", "webp", "svg"]}])

    def test_none_commits(self):
        for name in TOOL_COMMANDS:
            for step in workflow.load_definition(name)["steps"]:
                with self.subTest(name=name, step=step["id"]):
                    self.assertNotIn("commit", step)

    def test_the_seo_guide_offers_both_outputs(self):
        """[spec:app-tools#S11]"""
        steps = workflow.load_definition("seo-guide")["steps"]
        self.assertEqual([[a.get("doc") for a in s["artifacts"]] for s in steps],
                         [["client-briefing"], ["seo-guide"]])
        for step in steps:
            for artifact in step["artifacts"]:
                self.assertNotEqual(artifact.get("show"), False)

    def test_the_core_check_finds_every_command_with_its_unattended_section(self):
        for name, commands in TOOL_COMMANDS.items():
            with self.subTest(name=name):
                declared = [s["command"] for s in workflow.load_definition(name)["steps"]]
                self.assertEqual(declared, commands)
                result = headless.unattended_support(declared, core=str(CORE))
                self.assertTrue(result["ok"], result["message"])

    def test_the_commands_exist_for_every_provider_source(self):
        # The commands are canonical and provider-agnostic: the render engine emits them per provider.
        for provider in providers.ALL_PROVIDERS:
            for commands in TOOL_COMMANDS.values():
                for command in commands:
                    with self.subTest(provider=provider, command=command):
                        self.assertTrue((CORE / "commands" / (command + ".md")).is_file())


if __name__ == "__main__":
    unittest.main()
