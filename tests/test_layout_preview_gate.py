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

CONSUMER_COMMANDS = ("frontend", "fullstack", "mobile", "design", "plan", "sprint", "architect", "fix")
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
    "relayout": "requires visual references (ADR-0096 Neutral)",
    "review": "reviews a diff, implements nothing",
    "security": "audit and analysis, builds no UI",
    "seo": "implements metadata and markup fixes from the SEO gate's list, reshapes no layout",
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
CAPTURE_LIMITS = ("already running", ".devteam-tmp/layout-preview/", "never published, committed, embedded in the preview", "deleted when the gate ends")
FALLBACK_CHAIN = "the screenshots the user attached; neither \u2192 code only"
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
                    self.assertIn("Layout Preview Gate", _render_command(provider, name))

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
                self.assertIn(provider, PREVIEW_SURFACES)
                for phrase in RETIRED_WORDING:
                    for name in CONSUMER_COMMANDS:
                        self.assertNotIn(phrase, _render_command(provider, name))


if __name__ == "__main__":
    unittest.main()
