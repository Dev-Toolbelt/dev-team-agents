"""No agent or command carries a run banner, in the source or in any provider's render."""

import json
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

from devteam_support import REPO_ROOT

sys.path.insert(0, str(REPO_ROOT / "scripts" / "lib"))
sys.path.insert(0, str(REPO_ROOT / "helpers" / "token-bench"))

import render_provider  # noqa: E402
from devteam import providers  # noqa: E402
from tokenbench import tasks  # noqa: E402

LIB = render_provider.load_lib(REPO_ROOT / "scripts" / "lib")
MARKERS = re.compile(r"<!-- run-banner -->|\*\*Ran on:\*\*|^## Model Identity", re.MULTILINE)


def _sources(tree):
    for path in sorted((REPO_ROOT / tree).glob("*.md")):
        text = path.read_text(encoding="utf-8")
        yield path, text, render_provider.parse_frontmatter(text)


def _render_claude():
    for path, _, (fm, body) in _sources("agents"):
        yield render_provider.render_agent_claude(path.stem, fm, body, path)["content"]
    for path, _, (_, body) in _sources("commands"):
        yield render_provider.render_command_claude(path.stem, body, path)["content"]


def _render_opencode():
    tm = LIB["tool_map"]
    for path, _, (fm, body) in _sources("agents"):
        yield render_provider.render_agent_opencode(path.stem, fm, body, "m", None, tm)["content"]
    for path, _, (_, body) in _sources("commands"):
        meta = LIB["commands"]["commands"][path.stem]
        entry = render_provider.render_command_opencode(path.stem, meta, body, "m", None, tm)
        yield entry["snippet_entry"]["template"]


def _render_codex():
    tm = LIB["tool_map"]
    for path, _, (fm, body) in _sources("agents"):
        out = render_provider.render_agent_codex(path.stem, fm, body, "m", None, tm)
        assert out["path"].startswith(".codex/agents/") and out["path"].endswith(".toml")
        yield out["content"]
    for path, _, (_, body) in _sources("commands"):
        meta = LIB["commands"]["commands"][path.stem]
        out = render_provider.render_command_codex(path.stem, meta, body, "m", None, tm)
        for item in out if isinstance(out, list) else [out]:
            yield item["content"]


RENDERERS = {"claude": _render_claude, "opencode": _render_opencode, "codex": _render_codex}


class NoRunBannerTest(unittest.TestCase):
    def test_every_provider_has_a_fixture(self):
        self.assertEqual(set(RENDERERS), set(providers.ALL_PROVIDERS))

    def test_markers_match_each_banner_form(self):
        for text in ("<!-- run-banner -->", "**Ran on:**", "intro\n## Model Identity\n"):
            self.assertRegex(text, MARKERS)

    def test_no_rendered_agent_or_command_carries_a_banner(self):
        minimum = len(list((REPO_ROOT / "agents").glob("*.md")))
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                texts = list(RENDERERS[provider]())
                self.assertGreater(len(texts), minimum)
                found = [(text[:120], m.group(0)) for text in texts for m in MARKERS.finditer(text)]
                self.assertEqual(found, [])


class BenchTasksTest(unittest.TestCase):
    def test_a_task_requiring_model_identity_is_rejected(self):
        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root)
        (root / "01-task").mkdir()
        spec = {"required_skills": ["model-identity"]}
        (root / "01-task" / "task.json").write_text(json.dumps(spec), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "model-identity"):
            tasks.load_tasks(root)

    def test_the_shipped_tasks_load(self):
        self.assertTrue(tasks.load_tasks())


if __name__ == "__main__":
    unittest.main()
