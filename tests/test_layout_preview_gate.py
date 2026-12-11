"""Layout Preview Gate parity: every provider has a preview surface, and no render touches it."""

import re
import sys
import unittest

from devteam_support import REPO_ROOT

sys.path.insert(0, str(REPO_ROOT / "scripts" / "lib"))

import render_provider  # noqa: E402
from devteam import providers  # noqa: E402

LIB = render_provider.load_lib(REPO_ROOT / "scripts" / "lib")

#: One entry per provider in `providers.ALL_PROVIDERS`; the parity guard fails on a new provider without a case.
#: Every tuple must end with the provider-neutral `local HTML` rung, so a new provider has at least that one.
PREVIEW_SURFACES = {
    "claude": ("Artifact", "local HTML"),
    "codex": ("image_gen", "local HTML"),
    "opencode": ("generate_image", "local HTML"),
}
LOCAL_RUNG = "local HTML"
#: `local HTML` is a rung name, not a tool name, so the renderer check covers tool surfaces only.
TOOL_SURFACES = {s for surfaces in PREVIEW_SURFACES.values() for s in surfaces if s != LOCAL_RUNG}

CONSUMER_COMMANDS = ("frontend", "fullstack", "mobile", "design", "plan", "sprint", "architect", "fix", "seo", "relayout")
#: How each consumer phrases its pointer; plan and sprint differ from the shared `**Layout preview.**` paragraph.
POINTER_DEFAULT = "**Layout preview.** "
POINTER_BOLD = "**Layout Preview Gate**"
POINTER_FORMS = {
    "plan": "**Layout Preview Gate** (`interaction-patterns`)",
    "sprint": "interaction-patterns \u00a7 Layout Preview Gate (sprint never asks the gate)",
}
#: Agents whose spawn can lead to a built or reshaped screen; a command naming one is a consumer or is listed below.
UI_AGENTS = ("frontend-developer", "mobile-developer", "ui-ux-designer", "software-architect")
#: Commands that name a UI agent without calling the gate, each with the reason it is exempt.
EXEMPT = {
    "adr": "writes a decision record, builds no UI",
    "audit": "read-only analysis that ends in a plan, builds no UI",
    "brand": "produces the brand guide and design system itself, the visual the gate would preview",
    "dba": "data work, builds no UI",
    "design-system": "produces the design system itself and requires a reference image (ADR-0096 Neutral)",
    "layout": "produces the layout directions itself (ADR-0096 Neutral)",
    "learn": "consolidates docs, builds no UI",
    "prototype": "produces a high-fidelity prototype from an approved layout (ADR-0096 Neutral)",
    "refactor": "keeps behavior and appearance unchanged, the gate's refactor exception",
    "review": "reviews a diff, implements nothing",
    "security": "audit and analysis, builds no UI",
    "site-plan": "plans specs and sprints from an already approved prototype, implements nothing",
    "spec": "writes a spec of an existing feature, builds no UI",
    "tester": "writes tests only, builds no UI",
}
GATE_HEADING = "## Layout Preview Gate"
REFERENCE = REPO_ROOT / "skills" / "shared" / "interaction-patterns" / "references" / "layout-preview.md"
CSP = "default-src 'none'; style-src 'unsafe-inline'; img-src data:"
PRECEDENCE = ("existing code plus a local capture", "then the `design-system` doc", "then a neutral layout")
NO_ANNOTATION = "No annotations, legends, captions, change lists"
CSS_ONLY = "CSS only (`:target`"
SKILL = REPO_ROOT / "skills" / "shared" / "interaction-patterns" / "SKILL.md"
#: Files that name the gate without owning it: each must carry the name so a rename cannot orphan them.
GATE_NAMERS = (
    "skills/architecture/orchestration/SKILL.md",
    "skills/shared/autopilot/SKILL.md",
    "agents/orchestrator.md",
    "skills/shared/auto-routing/SKILL.md",
)
CONSENT_ANCHORS = ("is viewed by the model", "so it reaches the chat model's vendor", "is deleted afterwards", "the preview file never leaves this machine")
SIGNIN_ANCHORS = ("Never read, copy or export cookies, tokens, storage or browser profiles", "captures only screens that need no sign-in", "already signed in", "\u00a7 Untrusted Content")
SECURITY_ANCHORS = ("Never capture an environment (staging, production)", "never ask for credentials", "Placeholder content only", "no internal URL, hostname, API path or environment name in a preview", "a loopback origin or a local app window")
CAPTURE_QUESTION = ("Open the app for me (Recommended)", "I opened it \u2014 capture now", "Continue without capture", "the one start this gate allows", "/devteam:down", "Not asked unattended or under autopilot", "§ Start → Caller's confirmation", "one direct command, quoted in full", "only after `Preview first` was chosen")
UNCONDITIONAL_START = ("the click approves it", "Your click approves that start")
SCREENSHOT_CONSENT = "it is viewed by the model (so it reaches the chat model's vendor) and is deleted afterwards"
CAPTURE_LIMITS = ("already running", ".devteam-tmp/layout-preview/", "never published, committed, embedded in the preview", "deleted when the gate ends")
FALLBACK_CHAIN = "screenshots of this screen the user attached; neither \u2192 code only"
RETIRED_WORDING = ("Never capture the running app", "said under the preview")


def _gate_section():
    text = (REPO_ROOT / "skills" / "shared" / "interaction-patterns" / "SKILL.md").read_text(encoding="utf-8")
    start = text.index(GATE_HEADING)
    nxt = re.search(r"^## ", text[start + len(GATE_HEADING):], re.M)
    return text[start:start + len(GATE_HEADING) + nxt.start()] if nxt else text[start:]


def _render_command(provider, name):
    path = REPO_ROOT / "commands" / f"{name}.md"
    meta = LIB["commands"]["commands"][name]
    tm = LIB["tool_map"]
    _, body = render_provider.parse_frontmatter(path.read_text(encoding="utf-8"))
    if provider == "claude":
        return render_provider.render_command_claude(name, body, path)["content"]
    if provider == "opencode":
        return render_provider.render_command_opencode(name, meta, body, "m", None, tm)["snippet_entry"]["template"]
    out = render_provider.render_command_codex(name, meta, body, "m", None, tm)
    return "\n".join(item["content"] for item in (out if isinstance(out, list) else [out]))


class LayoutPreviewGateTest(unittest.TestCase):
    def test_surface_map_covers_every_provider(self):
        self.assertEqual(set(PREVIEW_SURFACES), set(providers.ALL_PROVIDERS))

    def test_gate_names_each_surface(self):
        section = _gate_section()
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                self.assertIn(LOCAL_RUNG, PREVIEW_SURFACES[provider])
                for surface in PREVIEW_SURFACES[provider]:
                    self.assertIn(f"`{surface}`", section)

    def test_gate_names_local_rung_storage_and_browser_rule(self):
        section = _gate_section()
        self.assertIn("layout-previews", section)
        self.assertIn("Browser Choice", section)

    def test_rendered_commands_keep_the_gate_pointer(self):
        for provider in providers.ALL_PROVIDERS:
            for name in CONSUMER_COMMANDS:
                with self.subTest(provider=provider, command=name):
                    rendered = _render_command(provider, name)
                    self.assertIn(POINTER_FORMS.get(name, POINTER_BOLD), rendered)
                    if name not in POINTER_FORMS:
                        self.assertIn(POINTER_DEFAULT, rendered)

    def test_another_products_image_is_not_an_approved_reference(self):
        self.assertIn("counts as an approved visual, even one the user supplied as the target structure", _gate_section())

    def test_design_asks_only_on_the_implementation_branch(self):
        text = (REPO_ROOT / "commands" / "design.md").read_text(encoding="utf-8")
        self.assertIn("When only `ui-ux-designer` runs", text)
        self.assertIn("the gate is not asked", text)

    def test_architect_asks_before_the_pre_flight(self):
        text = (REPO_ROOT / "commands" / "architect.md").read_text(encoding="utf-8")
        self.assertLess(text.index("Layout Preview Gate"), text.index("apply autopilot \u00a7 Pre-flight point 1"))

    def test_other_files_name_the_gate(self):
        for rel in GATE_NAMERS:
            with self.subTest(file=rel):
                self.assertIn("Layout Preview Gate", (REPO_ROOT / rel).read_text(encoding="utf-8"))

    def test_orchestration_points_once_and_above_the_execution_strategy_gate_body(self):
        text = (REPO_ROOT / GATE_NAMERS[0]).read_text(encoding="utf-8")
        self.assertEqual(1, text.count("Layout Preview Gate"))
        self.assertGreater(text.index("Layout Preview Gate"), text.index("## Execution Strategy Gate"))

    def test_consent_wording_is_locked(self):
        for phrase in CONSENT_ANCHORS:
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, _gate_section())
                self.assertIn(phrase, REFERENCE.read_text(encoding="utf-8").replace("\n", " "))
        self.assertNotIn("nothing leaves this machine", _gate_section())

    def test_signed_in_capture_and_untrusted_content_are_locked(self):
        for phrase in SIGNIN_ANCHORS:
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, _gate_section())

    def test_security_limits_are_locked(self):
        for phrase in SECURITY_ANCHORS:
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, _gate_section())

    def test_capture_question_rule_and_payload(self):
        section = _gate_section()
        reference = REFERENCE.read_text(encoding="utf-8")
        for phrase in CAPTURE_QUESTION:
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, section)
        for label in CAPTURE_QUESTION[:3]:
            self.assertIn(label, reference)
        self.assertNotIn("Never start the app", section)
        for phrase in UNCONDITIONAL_START:
            with self.subTest(retired=phrase):
                self.assertNotIn(phrase, section)
                self.assertNotIn(phrase, reference)

    def test_capture_options_carry_the_screenshot_consent_sentence(self):
        reference = REFERENCE.read_text(encoding="utf-8")
        block = reference[reference.index("I found no running local app"):]
        block = block[: block.index("## The Approval Question")]
        for label in CAPTURE_QUESTION[:2]:
            option = block[block.index(label):].split("}", 1)[0]
            with self.subTest(option=label):
                self.assertIn(SCREENSHOT_CONSENT, option)

    def test_skeleton_title_is_a_neutral_screen_name(self):
        reference = REFERENCE.read_text(encoding="utf-8")
        title = re.search(r"<title>(.*?)</title>", reference).group(1)
        self.assertTrue(title.strip())
        self.assertNotRegex(title.lower(), r"preview|mockup")

    def test_every_ui_spawning_command_is_consumer_or_exempt(self):
        naming = {
            path.stem
            for path in (REPO_ROOT / "commands").glob("*.md")
            if any(agent in path.read_text(encoding="utf-8") for agent in UI_AGENTS)
        }
        self.assertFalse(set(CONSUMER_COMMANDS) & set(EXEMPT), "a command is both a consumer and exempt")
        self.assertEqual(set(), naming - set(CONSUMER_COMMANDS) - set(EXEMPT), "command names a UI agent with no gate decision")
        self.assertEqual(set(), set(EXEMPT) - naming, "stale EXEMPT entry")
        self.assertEqual(set(), set(CONSUMER_COMMANDS) - naming, "consumer command no longer names a UI agent")
        for name, reason in EXEMPT.items():
            self.assertTrue(reason.strip(), name)

    def test_architect_asks_the_gate_before_the_execution_strategy_gate(self):
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                rendered = _render_command(provider, "architect")
                self.assertIn("Layout Preview Gate", rendered)
                self.assertLess(rendered.index("Layout Preview Gate"), rendered.index("Execution Strategy Gate"))

    def test_renderer_never_rewrites_a_preview_surface(self):
        surfaces = TOOL_SURFACES
        for provider in providers.ALL_PROVIDERS:
            entry = LIB["tool_map"]["providers"][provider]
            rewrites = entry.get("tool_rewrites", {}) or {}
            touched = set(rewrites) | set(rewrites.values()) | set(entry.get("tool_unavailable", {}) or {})
            with self.subTest(provider=provider):
                self.assertFalse(surfaces & touched, surfaces & touched)

    def test_build_row_keeps_baseline_precedence(self):
        section = _gate_section()
        positions = [section.index(p) for p in PRECEDENCE]
        self.assertEqual(positions, sorted(positions))

    def test_previews_carry_no_annotation_and_retired_wording_is_gone(self):
        section = _gate_section()
        self.assertIn(NO_ANNOTATION, section)
        for phrase in RETIRED_WORDING:
            self.assertNotIn(phrase, section)

    def test_css_only_interactions_sit_next_to_the_unchanged_no_script_rule(self):
        section = _gate_section()
        self.assertIn(CSS_ONLY, section)
        self.assertIn("no `<script>`", section)
        self.assertIn(CSP, section)
        self.assertIn(CSP, REFERENCE.read_text(encoding="utf-8"))

    def test_capture_limits_and_fallback_chain_ending_in_code_only(self):
        section = _gate_section()
        for phrase in CAPTURE_LIMITS:
            self.assertIn(phrase, section)
        self.assertIn(FALLBACK_CHAIN, section)

    def test_every_provider_has_a_baseline_that_needs_no_provider_tool(self):
        section = _gate_section()
        self.assertTrue(section.rstrip().count("code only") >= 1)
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                for phrase in RETIRED_WORDING:
                    for name in CONSUMER_COMMANDS:
                        self.assertNotIn(phrase, _render_command(provider, name))


if __name__ == "__main__":
    unittest.main()
