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
PREVIEW_SURFACE = {"claude": "Artifact", "codex": "image_gen", "opencode": "generate_image"}

CONSUMER_COMMANDS = ("frontend", "fullstack", "mobile", "design", "plan", "sprint")
GATE_HEADING = "## Layout Preview Gate"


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
        self.assertEqual(set(PREVIEW_SURFACE), set(providers.ALL_PROVIDERS))

    def test_gate_names_each_surface(self):
        section = _gate_section()
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                self.assertIn(f"`{PREVIEW_SURFACE[provider]}`", section)

    def test_rendered_commands_keep_the_gate_pointer(self):
        for provider in providers.ALL_PROVIDERS:
            for name in CONSUMER_COMMANDS:
                with self.subTest(provider=provider, command=name):
                    self.assertIn("Layout Preview Gate", _render_command(provider, name))

    def test_renderer_never_rewrites_a_preview_surface(self):
        surfaces = set(PREVIEW_SURFACE.values())
        for provider in providers.ALL_PROVIDERS:
            entry = LIB["tool_map"]["providers"][provider]
            rewrites = entry.get("tool_rewrites", {}) or {}
            touched = set(rewrites) | set(rewrites.values()) | set(entry.get("tool_unavailable", {}) or {})
            with self.subTest(provider=provider):
                self.assertFalse(surfaces & touched, surfaces & touched)


if __name__ == "__main__":
    unittest.main()
