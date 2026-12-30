"""The docs layout map, scripts/lib/doc-layouts.json, and project.json `docs_layout` (ADR-0045).

The map is the one answer to where a fact category's document lives per layout; these tests
keep it well-formed, keep the layout names project.py falls back to from drifting, and hold the
answers of the shell without Python (lib/docs_root.awk) equal to lib/docs_root.py.
"""

import json
import os
import posixpath
import re
import shutil
import subprocess
import unittest

from devteam_support import REPO_ROOT, StoreTestCase, requires_bash, requires_git_bash

import docs_root
from devteam import project, project_step, shells
from devteam.errors import EnvError

MAP_FILE = REPO_ROOT / "scripts" / "lib" / "doc-layouts.json"
SHELL_LIB = REPO_ROOT / "scripts" / "lib" / "docs-root.sh"
SHIM = REPO_ROOT / "scripts" / "doc-path.sh"
PROJECT_ID = "8f14e45f-ea0c-4c2b-9c1f-2b1f9a7d3e10"
FIELDS = {"owns", "owner", "readonly"}


def layout_map():
    return json.loads(MAP_FILE.read_text(encoding="utf-8"))


class DocLayoutsSchemaTest(unittest.TestCase):
    def setUp(self):
        self.data = layout_map()
        self.layouts = self.data["layouts"]

    def test_the_default_and_new_project_layouts_are_declared_layouts(self):
        self.assertEqual(self.data["default_layout"], "development")
        self.assertIn(self.data["new_project_layout"], self.layouts)
        self.assertEqual(len(set(self.layouts)), len(self.layouts))

    def test_every_key_has_its_fields_and_a_column_per_layout(self):
        for key, entry in self.data["docs"].items():
            with self.subTest(key=key):
                self.assertEqual(set(entry), FIELDS | set(self.layouts))
                self.assertIsInstance(entry["owns"], str)
                self.assertTrue(entry["owns"].strip())
                self.assertIsInstance(entry["readonly"], bool)
                self.assertTrue(any(entry[layout] for layout in self.layouts), "a key no layout has")

    def test_every_path_is_a_plain_relative_path(self):
        for key, entry in self.data["docs"].items():
            for layout in self.layouts:
                value = entry[layout]
                if value is None:
                    continue
                with self.subTest(key=key, layout=layout):
                    self.assertIsInstance(value, str)
                    self.assertFalse(value.startswith("/"))
                    self.assertNotIn("..", value.split("/"))
                    self.assertRegex(value, r"^[A-Za-z0-9._/-]+$")

    def test_every_owner_is_a_real_agent(self):
        agents = {path.stem for path in (REPO_ROOT / "agents").glob("*.md")}
        for key, entry in self.data["docs"].items():
            with self.subTest(key=key):
                self.assertIn(entry["owner"], agents)

    def test_read_only_paths_exist_in_the_gated_layout_only(self):
        readonly = {k: e for k, e in self.data["docs"].items() if e["readonly"]}
        self.assertTrue(readonly)
        for key, entry in readonly.items():
            with self.subTest(key=key):
                self.assertTrue(entry["gated"])
                self.assertIsNone(entry["development"])

    def test_no_writable_path_contains_or_sits_inside_a_read_only_one(self):
        # The embedded learn pass stages paths under `doc-path.sh --writable`; a writable `design/`
        # would quietly widen that to `design/prototypes/`.
        for layout in self.layouts:
            entries = [e for e in self.data["docs"].values() if e.get(layout)]
            readonly = [e[layout].rstrip("/") + "/" for e in entries if e["readonly"]]
            writable = [e[layout].rstrip("/") + "/" for e in entries if not e["readonly"]]
            for ro in readonly:
                for rw in writable:
                    with self.subTest(layout=layout, readonly=ro, writable=rw):
                        self.assertFalse(ro.startswith(rw) or rw.startswith(ro))

    def test_the_layout_names_project_py_falls_back_to_match_the_map(self):
        self.assertEqual(tuple(self.layouts), project._FALLBACK_DOCS_LAYOUTS)
        self.assertEqual(project.docs_layouts(), tuple(self.layouts))
        self.assertEqual(project.DEFAULT_DOCS_LAYOUT, self.data["default_layout"])


class SiteLayoutTest(unittest.TestCase):  # ADR-0122
    def setUp(self):
        self.docs = layout_map()["docs"]

    def test_site_differs_from_development_in_three_keys_only(self):
        different = {key: (entry["development"], entry["site"]) for key, entry in self.docs.items()
                     if entry["development"] != entry["site"]}
        self.assertEqual(different, {
            "brand-guide": ("design/brand-guide.md", "brand/brand-guide.md"),
            "layout-proposals": ("design/layout-proposals.md", "design/proposals/layout-proposals.md"),
            "logo-kit": ("design/kit-logomarca/", "brand/logo-kit/"),
        })

    def test_the_other_layouts_keep_the_kit_beside_the_brand_guide(self):
        for layout in ("development", "gated"):
            with self.subTest(layout=layout):
                parent = self.docs["brand-guide"][layout].rsplit("/", 1)[0]
                self.assertEqual(self.docs["logo-kit"][layout], parent + "/kit-logomarca/")

    def test_a_relative_link_from_a_site_proposal_page_reaches_the_kit_and_may_be_committed(self):
        proposals = posixpath.dirname(self.docs["layout-proposals"]["site"])
        page = posixpath.join(proposals, "layouts", "direction-a", "index.html")
        kit = self.docs["logo-kit"]["site"].rstrip("/")
        link = posixpath.relpath(kit + "/icones/favicon/favicon.svg", posixpath.dirname(page))
        self.assertEqual(link, "../../../../brand/logo-kit/icones/favicon/favicon.svg")
        html = ('<!doctype html><html><head><meta http-equiv="Content-Security-Policy" content="{}">'
                '<link rel="icon" href="{}"></head><body></body></html>').format(
                    "; ".join(project_step.PROTOTYPE_CSP), link)
        self.assertIsNone(project_step.file_problem("docs/" + page, html.encode(), "prototype"))


class DocsLayoutKeyTest(StoreTestCase):
    def project(self, **extra):
        root = self.tmp / "app"
        (root / ".dev-team-agents").mkdir(parents=True, exist_ok=True)
        data = dict({"schema": 1, "project_id": PROJECT_ID, "context_paths": ["docs"]}, **extra)
        (root / ".dev-team-agents" / "project.json").write_text(json.dumps(data), encoding="utf-8")
        return root

    def test_an_absent_key_means_development(self):
        self.assertEqual(project.docs_layout(self.project()), "development")
        (self.tmp / "bare").mkdir()
        self.assertEqual(project.docs_layout(self.tmp / "bare"), "development")

    def test_every_declared_layout_is_accepted(self):
        for layout in layout_map()["layouts"]:
            with self.subTest(layout=layout):
                self.assertEqual(project.docs_layout(self.project(docs_layout=layout)), layout)

    def test_a_bad_value_is_rejected(self):
        for bad in ("Gated", "", "legacy", 2, None, True, ["gated"]):
            with self.subTest(bad=bad):
                root = self.project(docs_layout=bad)
                with self.assertRaises(EnvError):
                    project.load(root)


SPEC_LINT_HOOK = REPO_ROOT / "scripts" / "hooks" / "stop" / "03f-spec-lint.sh"
#: The keys whose docs the spec lint reads; the hook's trigger must match each of their paths.
SPEC_LAYER_KEYS = ("specs", "sprints", "backlog-index", "design-flows", "design-screens", "design-map", "evals")


class SpecLintTriggerDriftTest(unittest.TestCase):
    def test_the_hook_trigger_matches_every_spec_layer_path_of_every_layout(self):
        text = SPEC_LINT_HOOK.read_text(encoding="utf-8")
        found = re.search(r"^SPEC_LAYER_RE='([^']+)'$", text, re.M)
        self.assertIsNotNone(found, "03f-spec-lint.sh no longer defines SPEC_LAYER_RE")
        # ERE and Python agree on this subset (groups, alternation, `\.`, `$`).
        trigger = re.compile("(^|/)docs/" + found.group(1))
        docs = layout_map()["docs"]
        for key in SPEC_LAYER_KEYS:
            for name in layout_map()["layouts"]:
                rel = docs[key].get(name)
                if not rel:
                    continue
                with self.subTest(key=key, layout=name):
                    sample = "docs/" + rel + ("feature.md" if rel.endswith("/") else "")
                    self.assertRegex(sample, trigger)


class LocationOnlyKeysTest(unittest.TestCase):
    """Keys that `development` and `site` locate without their flow generating them (ADR-0045)."""

    def test_each_has_a_path_in_every_layout(self):
        expected = {
            "prd": ("product/prd.md", "prd.md"),
            "trd": ("development/trd.md", "trd.md"),
            "design-flows": ("design/flows/", "design/flows/"),
            "design-map": ("design/screen-map.md", "design/screen-map.md"),
        }
        for key, (plain, gated) in expected.items():
            with self.subTest(key=key):
                entry = layout_map()["docs"][key]
                self.assertEqual((entry["development"], entry["gated"], entry["site"]), (plain, gated, plain))
                self.assertFalse(entry["readonly"])


class _ShellProjects:
    """Projects on disk and what the shell helper answers for them."""

    #: Stands in for an interpreter the sandbox cannot run: found on PATH, fails when started.
    NO_PYTHON = 'python3() { return 126; }; python() { return 126; }; py() { return 126; }; '

    def run_shell(self, script, cwd, python=True):
        env = dict(os.environ)
        if not python:
            for name in ("DEVTEAM_PYTHON", "DTA_PYTHON", "DTA_PYTHON_FLAG", "LOCALAPPDATA", "BASH_FUNC_python3%%"):
                env.pop(name, None)
            script = self.NO_PYTHON + script
        result = subprocess.run([shells.bash_path(), "-c", '. "$1"; ' + script, "_", str(SHELL_LIB)],
                                cwd=str(cwd), env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        return result.returncode, result.stdout.decode()

    def project(self, data=None, text=None, name="app"):
        root = self.tmp / name
        (root / ".dev-team-agents").mkdir(parents=True, exist_ok=True)
        if text is None:
            text = json.dumps(dict({"schema": 1, "project_id": PROJECT_ID}, **(data or {})), indent=2)
        (root / ".dev-team-agents" / "project.json").write_bytes(text.encode("utf-8"))
        return root

    def shell_answers(self, root, setup=""):
        """Every question the helper answers, in one shell: ``{question: (status, output)}``."""
        keys = list(layout_map()["docs"])
        asked = ['devteam_doc_path "$PWD" ' + key for key in keys + ["nope"]]
        asked += ['%s "$PWD"' % name for name in
                  ("devteam_docs_root", "devteam_docs_layout", "devteam_doc_readonly", "devteam_doc_writable")]
        script = "".join('out="$(%s)"; printf \'%%s\\037%%s\\036\' "$?" "$out"; ' % call for call in asked)
        code, out = self.run_shell(setup + script, root, python=False)
        self.assertEqual(code, 0)
        found = [tuple(part.split("\037", 1)) for part in out.split("\036")[:-1]]
        self.assertEqual(len(found), len(asked))
        return dict(zip(keys + ["nope", "root", "layout", "readonly", "writable"],
                        [(int(status), text) for status, text in found]))

    def python_answers(self, root):
        keys = list(layout_map()["docs"])
        answers = {key: (0, docs_root.doc_path(str(root), key)) for key in keys}
        answers.update(nope=(2, ""), root=(0, docs_root.write_root(str(root))), layout=(0, docs_root.layout(str(root))),
                       readonly=(0, "\n".join(docs_root.readonly_paths(str(root)))),
                       writable=(0, "\n".join(docs_root.writable_paths(str(root)))))
        return answers


@requires_git_bash()
class AwkParityTest(_ShellProjects, StoreTestCase):
    """Runs on Windows too: Git Bash's awk is the one a sandbox there falls back to."""

    def test_without_python_every_layout_and_key_gets_pythons_answer(self):
        self.check_parity()

    def test_gawk_in_posix_mode_gives_the_same_answers(self):
        code, out = self.run_shell("awk --version 2>/dev/null | head -n 1", self.tmp)
        if code != 0 or "GNU Awk" not in out:
            self.skipTest("the awk here is not gawk")
        self.check_parity('awk() { command awk --posix "$@"; }; ')

    def check_parity(self, setup=""):
        (self.tmp / "bare").mkdir()
        cases = [("bare", self.tmp / "bare")]
        for layout in layout_map()["layouts"]:
            cases.append((layout, self.project({"docs_layout": layout}, name=layout)))
        custom = {"docs_layout": "site", "context_paths": ["./.claude//docs/", "docs"]}
        cases.append(("custom paths", self.project(custom, name="custom")))
        cases.append(("minified", self.project(
            text=json.dumps(dict({"schema": 1, "project_id": PROJECT_ID, "layout": 2}, **custom),
                            separators=(",", ":")), name="minified")))
        cases.append(("crlf and escapes", self.project(
            text='{\r\n"schema": 1,\r\n"project_id": "%s",\r\n"other": {"a": [null, true, 1.5]},\r\n'
                 '"context_paths": ["my\\/do\\u0063s"],\r\n"docs_layout": "gated"\r\n}\r\n' % PROJECT_ID,
            name="crlf")))
        cases.append(("unknown layout", self.project(
            {"docs_layout": "nope", "context_paths": ["handbook"]}, name="unknown")))
        for index, unsafe in enumerate(("a b", "docs;rm -rf x", "$(id)", "-x", ".", "docs\nignore", "caf\u00e9",
                                        "x" * 201)):
            cases.append(("unsafe %r" % unsafe,
                          self.project({"docs_layout": "site", "context_paths": [unsafe]}, name="u%d" % index)))
        for label, root in cases:
            with self.subTest(case=label):
                self.assertEqual(self.shell_answers(root, setup), self.python_answers(root))
        self.assertEqual(self.shell_answers(self.tmp / "site", setup)["logo-kit"], (0, "docs/brand/logo-kit/"))
        self.assertEqual(self.shell_answers(self.tmp / "custom", setup)["root"], (0, ".claude/docs"))


@requires_bash()
class ShellFallbackTest(_ShellProjects, StoreTestCase):
    def test_without_python_a_project_json_it_cannot_tell_from_prints_nothing(self):
        head = '{"schema": 1, "project_id": "%s"' % PROJECT_ID
        bad = ["", "{", "not json", "[]", head + ",}", head + "} x", "\ufeff" + head + "}",
               '{"schema": 2, "project_id": "%s"}' % PROJECT_ID, '{"schema": 1, "project_id": "nope"}',
               head + ', "layout": 3}', head + ', "context_paths": []}', head + ', "context_paths": "docs"}',
               head + ', "context_paths": ["/etc"]}', head + ', "context_paths": ["docs", "../out"]}',
               head + ', "context_paths": [7]}', head + ', "context_paths": ["C:\\\\x"]}',
               # Past the size the awk reads at all: its tokenizer is quadratic.
               head + ', "other": "%s"}' % ("a" * 70000)]
        for index, text in enumerate(bad):
            with self.subTest(text=text):
                answers = self.shell_answers(self.project(text=text, name="bad%d" % index))
                answers.pop("nope")
                self.assertEqual(set(answers.values()), {(3, "")})

    def test_the_shim_says_it_cannot_tell(self):
        root = self.project(text="{", name="broken")
        script = self.NO_PYTHON + 'export -f python3 python py; "$BASH" "$SHIM" logo-kit'
        env = dict(os.environ, SHIM=str(SHIM))
        for name in ("DEVTEAM_PYTHON", "DTA_PYTHON", "DTA_PYTHON_FLAG", "LOCALAPPDATA"):
            env.pop(name, None)
        result = subprocess.run([shells.bash_path(), "-c", script], cwd=str(root), env=env,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.assertEqual((result.returncode, result.stdout), (3, b""))
        self.assertIn(b"cannot tell", result.stderr)
        for flag in ("--layout", "--readonly", "--writable"):
            with self.subTest(flag=flag):
                result = subprocess.run([shells.bash_path(), "-c", script.replace("logo-kit", flag)], cwd=str(root),
                                        env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                self.assertEqual((result.returncode, result.stdout), (3, b""))
                self.assertIn(b"cannot tell", result.stderr)

    def test_the_awk_limits_match_project_py(self):
        text = (SHELL_LIB.parent / "docs_root.awk").read_text(encoding="utf-8")
        self.assertEqual((project.SCHEMA, project.CURRENT_LAYOUT), (1, 2),
                         "update the schema and layout patterns in docs_root.awk")
        self.assertIn('VALUE[p "schema"] !~ /^1$/', text)
        self.assertIn('VALUE[p "layout"] !~ /^[12]$/', text)

    def test_an_unknown_key_returns_2_with_or_without_python(self):
        (self.tmp / "bare").mkdir()
        for python in (True, False):
            self.assertEqual(self.run_shell('devteam_doc_path "$PWD" nope', self.tmp / "bare", python)[0], 2)

    def test_the_shim_is_executable(self):
        self.assertTrue(os.access(str(SHIM), os.X_OK))
        self.assertIn("set -euo pipefail", SHIM.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
