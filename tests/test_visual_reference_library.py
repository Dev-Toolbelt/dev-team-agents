"""The visual reference library reaches every bound project, whole and self-consistent.

It ships as a skill folder, so three things can go wrong without anyone noticing: a
provider's bind does not expose it, a maintainer-only file ends up in it, or its
routing tables and links point at files that are not there. The structural checks
read what git tracks (plus new files it does not ignore), so an author's local,
ignored thumbnails never fail them.
"""

import os
import re
import shutil
import subprocess
import unittest
from pathlib import Path

from devteam_support import REPO_ROOT, StoreTestCase

from devteam import bind, providers, versions

LIBRARY = "skills/design/visual-reference-library"
SOURCES = ("behance.md", "dribbble.md", "motionsites.md", "pinterest.md")
SEGMENT_FOLDERS = 20
EFFECTS = 60
ENTRIES = 800

#: What an agent opens in a bound project, relative to the library.
RESOLVED = (
    "SKILL.md",
    "01-clinicas-de-estetica/behance.md",
    "efeitos/prova/antes-depois.html",
)

#: Host tools each provider's bind needs; Claude links are made by `bind.py` itself.
TOOLS = {"claude": (), "opencode": ("bash", "python3", "jq"), "codex": ("bash", "python3")}

#: Maintainer material that must stay out of anything installed.
DEV_ONLY = {"_ferramentas", "paginas", "catalogo.json", "miniaturas", "_coleta"}

MARKDOWN_LINK = re.compile(r"\]\(\s*<?([^)\s>]+)")
MARKDOWN_CODE = re.compile(r"^```.*?^```|`[^`\n]*`", re.MULTILINE | re.DOTALL)
HTML_LINK = re.compile(r"""\s(?:href|src)\s*=\s*["']([^"']*)["']""")
HTML_CODE = re.compile(r"(<(script|style)\b[^>]*>).*?(</\2>)", re.DOTALL | re.IGNORECASE)
SEGMENT_NAME = re.compile(r"(?<![\w-])\d{2}-[a-z][a-z-]*[a-z]")
EFFECT_PATH = re.compile(r"[\w-]+(?:/[\w-]+)*\.html")


def _read(rel):
    return (REPO_ROOT / rel).read_text(encoding="utf-8")


def _body(path):
    """The content without frontmatter, which an installer may rewrite per provider."""
    text = path.read_text(encoding="utf-8")
    return text.split("\n---\n", 1)[1] if text.startswith("---\n") else text


def _tracked(*roots):
    """Repo-relative POSIX paths under ``roots`` that git tracks or would add."""
    if shutil.which("git") is None or not (REPO_ROOT / ".git").exists():
        raise unittest.SkipTest("needs a git checkout")
    listed = subprocess.run(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard", "--"] + list(roots),
        cwd=str(REPO_ROOT), stdout=subprocess.PIPE, check=True,
    ).stdout.decode("utf-8")
    # A file deleted but not yet staged is still listed by the index.
    return sorted(rel for rel in set(listed.split("\0")) if rel and (REPO_ROOT / rel).is_file())


class LibraryContentTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.files = _tracked(LIBRARY)
        cls.inside = [rel[len(LIBRARY) + 1:] for rel in cls.files]
        cls.folders = sorted({rel.split("/")[0] for rel in cls.inside if re.match(r"\d{2}-[^/]+/", rel)})
        cls.effects = {
            rel for rel in cls.inside
            if re.match(r"efeitos/[^_/][^/]*/[^/]+\.html$", rel)
        }

    def test_shipped_trees_hold_no_maintainer_material(self):
        shipped = _tracked(*versions.INSTALLED_ENTRIES)
        self.assertEqual([rel for rel in shipped if DEV_ONLY & set(rel.split("/"))], [])

    def test_no_file_names_the_old_location(self):
        stale = [rel for rel in self.files if b"acervo-referencias/" in (REPO_ROOT / rel).read_bytes()]
        self.assertEqual(stale, [])

    def test_relative_links_resolve_to_shipped_files(self):
        shipped = set(_tracked(*versions.INSTALLED_ENTRIES))
        shipped |= {parent.as_posix() for rel in list(shipped) for parent in Path(rel).parents}
        broken, checked = [], 0
        for rel in self.files:
            if rel.endswith(".md"):
                targets = MARKDOWN_LINK.findall(MARKDOWN_CODE.sub("", _read(rel)))
            elif rel.endswith(".html"):
                targets = HTML_LINK.findall(HTML_CODE.sub(r"\1\3", _read(rel)))
            else:
                continue
            for target in targets:
                path = target.split("#")[0].split("?")[0]
                if not path or re.match(r"[a-z][a-z0-9+.-]*:|//", target) or "miniaturas/" in path:
                    continue
                checked += 1
                resolved = os.path.normpath(os.path.join(os.path.dirname(rel), path)).replace(os.sep, "/")
                if resolved not in shipped:
                    broken.append("{} -> {}".format(rel, target))
        self.assertGreater(checked, EFFECTS)
        self.assertEqual(broken, [])

    def test_the_library_holds_the_declared_inventory(self):
        self.assertEqual(len(self.folders), SEGMENT_FOLDERS)
        self.assertEqual(len(self.effects), EFFECTS)
        expected = {"{}/{}".format(folder, name) for folder in self.folders for name in SOURCES}
        self.assertEqual({rel for rel in self.inside if re.match(r"\d{2}-", rel)}, expected)
        links, entries = [], 0
        for rel in sorted(expected):
            text = _read("{}/{}".format(LIBRARY, rel))
            found = re.findall(r"^- \*\*Link:\*\*[ \t]*(\S+)", text, re.MULTILINE)
            count = len(re.findall(r"^## \d+\.", text, re.MULTILINE))
            self.assertEqual(len(found), count, "one link per entry in " + rel)
            entries += count
            links.extend(link.rstrip("/") for link in found)
        self.assertEqual(entries, ENTRIES)
        self.assertEqual(sorted({link for link in links if links.count(link) > 1}), [])

    def _table_rows(self):
        return "\n".join(
            line for line in _read(LIBRARY + "/SKILL.md").splitlines() if line.lstrip().startswith("|")
        )

    def test_the_skill_maps_every_segment_folder_exactly_once(self):
        self.assertEqual(sorted(SEGMENT_NAME.findall(self._table_rows())), self.folders)

    def test_every_effect_the_skill_names_exists(self):
        in_tables = EFFECT_PATH.findall(self._table_rows())
        self.assertTrue(in_tables, "the question table names no effect")
        missing = []
        for path in EFFECT_PATH.findall(_read(LIBRARY + "/SKILL.md")):
            relative = path[path.index("efeitos/"):] if "efeitos/" in path else "efeitos/" + path
            if relative not in self.effects:
                missing.append(path)
        self.assertEqual(missing, [])


class LibraryBindTest(StoreTestCase):
    def setUp(self):
        super().setUp()
        versions.install_from_tree(REPO_ROOT, version="9.9.9", force=True, make_current=True)
        # The Codex installer looks under ~/.codex; keep it off the real home.
        saved = os.environ.get("HOME")
        os.environ["HOME"] = str(self.tmp / "fake-home")
        (self.tmp / "fake-home").mkdir()
        self.addCleanup(
            lambda: os.environ.pop("HOME", None) if saved is None else os.environ.update(HOME=saved)
        )

    def test_every_provider_has_a_case(self):
        self.assertEqual(set(TOOLS), set(providers.ALL_PROVIDERS))

    def test_link_and_copy_binds_expose_the_library_to_every_provider(self):
        for provider in providers.ALL_PROVIDERS:
            for mode in ("link", "copy"):
                with self.subTest(provider=provider, mode=mode):
                    # The delegated installers are bash scripts, run on POSIX only.
                    if TOOLS[provider] and (os.name != "posix" or not all(map(shutil.which, TOOLS[provider]))):
                        self.skipTest("{} needs POSIX with {}".format(provider, ", ".join(TOOLS[provider])))
                    root = self.new_project("library-{}-{}".format(provider, mode))
                    bind.bind(root, provider_names=[provider], mode=mode)
                    for rel in RESOLVED:
                        installed = root / ".dev-team-agents" / LIBRARY / rel
                        self.assertTrue(installed.is_file(), rel)
                        self.assertEqual(_body(installed), _body(REPO_ROOT / LIBRARY / rel), rel)


if __name__ == "__main__":
    unittest.main()
