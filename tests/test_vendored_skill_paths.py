"""A shipped file never relies on `.dev-team-agents/skills/` alone.

Only a vendored bind keeps skills there. Link and copy binds (the default) keep `scripts`,
`templates` and `plugins` under `.dev-team-agents/` and put each provider's skills in that
provider's own folder, so a path into `.dev-team-agents/skills/` read on its own finds nothing.
"""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from devteam_support import REPO_ROOT

sys.path.insert(0, str(REPO_ROOT / "scripts" / "lib"))

from devteam import providers, versions  # noqa: E402

CHECKS = REPO_ROOT / "skills/shared/setup-health-check/references/checks-list.md"
DOCS_TEMPLATES = REPO_ROOT / "skills/shared/docs-templates/SKILL.md"

# Where a bound project holds a skill, per provider, in link and copy binds. A provider added to
# ALL_PROVIDERS without a row fails `test_every_provider_has_a_skill_path`.
SKILL_PATHS = {
    "claude": ".claude/skills/{name}/SKILL.md",
    "codex": ".codex/skills/dev-team-agents/{category}/{name}/SKILL.md",
    "opencode": ".opencode/skills/dev-team-agents/{category}/{name}/SKILL.md",
}
VENDORED_PATH = ".dev-team-agents/skills/{category}/{name}/SKILL.md"

# Files that may name `.dev-team-agents/skills/` on its own: the deprecated v2 install and its
# migrations (always vendored), a resolver that only uses the path when it exists, and a
# protected-path list. A line elsewhere passes only when it is a fallback list naming every
# provider's own skills path too (see PROVIDER_ROOTS).
# Keyed on (file, a substring of the allowed line), so a new bad line in the same file still fails.
ALLOWED = {
    ("skills/shared/migration-v1-to-v2/SKILL.md", ""),  # the whole v1→v2 migration describes v2
    ("scripts/migrate-to-root.sh", "# New target:"),
    ("scripts/install.sh", "conventional-commits/SKILL.md"),  # v2 Commit Rule block
    ("scripts/lib/provider-ownership.sh", "vendored copy (<project>/.dev-team-agents/skills)"),
    ("scripts/lib/provider-ownership.sh", '[[ -d "$root/.dev-team-agents/skills" ]]'),
    ("scripts/lib/provider-ownership.sh", 'target="$root/.dev-team-agents/skills"'),
    ("scripts/lib/devteam/workflow.py", '".dev-team-agents/skills/",'),  # protected-path entry
    ("CLAUDE-md/cli.md", "skills link is relative (`../../.dev-team-agents/skills`)"),  # vendored mode
}
SHIPPED_ROOTS = versions.CORE_TREES + versions.OPTIONAL_TREES
NEEDLE = ".dev-team-agents/skills"
# The provider roots of SKILL_PATHS: a line naming the vendored tree is a fallback list only when it
# names all of them, so a list that forgets one provider still fails the scan.
PROVIDER_ROOTS = tuple(p.split("{")[0] for p in SKILL_PATHS.values())


def _skill_file_script():
    lines = CHECKS.read_text(encoding="utf-8").splitlines()
    keep = [l for l in lines if l.startswith("SKILL_FILE() {") or l.startswith('SKEL="$(SKILL_FILE')
            or l.startswith('[ -n "$SKEL" ] && echo')]
    return "\n".join(keep)


def _skeleton_awk():
    return next(l for l in CHECKS.read_text(encoding="utf-8").splitlines()
                if l.startswith("awk -F'|' '/^### Gated Skeleton/"))


class VendoredSkillPathsTest(unittest.TestCase):

    def test_every_provider_has_a_skill_path(self):
        self.assertEqual(set(SKILL_PATHS), set(providers.ALL_PROVIDERS))
        script = _skill_file_script()
        for provider, path in SKILL_PATHS.items():
            with self.subTest(provider=provider):
                probe = path.format(category="$1", name="$2")
                self.assertIn(probe, script)
        self.assertIn(VENDORED_PATH.format(category="$1", name="$2"), script)

    def _run(self, tmp, planted, extra=""):
        if planted:
            target = tmp / planted
            target.parent.mkdir(parents=True)
            target.write_text(DOCS_TEMPLATES.read_text(encoding="utf-8"), encoding="utf-8")
        script = _skill_file_script()
        self.assertEqual(script.count("\n"), 2, "SKILL_FILE, SKEL and the UNKNOWN line")
        out = subprocess.run(["bash", "-eo", "pipefail", "-c", script + '\necho "SKEL=$SKEL"' + extra],
                             cwd=tmp, capture_output=True, text=True, check=False)
        self.assertEqual(out.returncode, 0, out.stderr)
        return out.stdout.splitlines()

    def test_the_gated_check_finds_docs_templates_in_every_bind_mode(self):
        layouts = {**SKILL_PATHS, "vendored": VENDORED_PATH}
        for mode, path in layouts.items():
            planted = path.format(category="shared", name="docs-templates")
            with self.subTest(layout=mode), tempfile.TemporaryDirectory() as d:
                lines = self._run(Path(d), planted, "\n" + _skeleton_awk().rstrip(" |") + " | head -1")
                self.assertIn("SKEL=" + planted, lines)
                # The report names the copy it read, so a shadowing copy is visible.
                self.assertIn("SKEL: " + planted, lines)
                self.assertNotIn("UNKNOWN: docs-templates skill", lines)
                # The skeleton rows are read from that copy, so the check judges something.
                self.assertEqual(len(lines), 3, lines)

    def test_the_gated_check_reports_a_missing_skill_instead_of_passing(self):
        with tempfile.TemporaryDirectory() as d:
            lines = self._run(Path(d), None, "\n" + _skeleton_awk().rstrip(" |") + " | head -1")
        self.assertEqual(lines, ["UNKNOWN: docs-templates skill", "SKEL="])

    def test_the_routing_check_lists_every_provider_too(self):
        # checks-list.md resolves a template in two places (the routing CUR= loop and SKILL_FILE);
        # both must name every provider's path.
        cur = next(l for l in CHECKS.read_text(encoding="utf-8").splitlines() if l.startswith("CUR=; for t in"))
        for provider, path in SKILL_PATHS.items():
            with self.subTest(provider=provider):
                self.assertIn(path.format(category="shared", name="auto-routing"), cur)
        self.assertIn(VENDORED_PATH.format(category="shared", name="auto-routing"), cur)

    def test_every_delegated_provider_loads_skills_from_its_own_tree(self):
        tool_map = json.loads((REPO_ROOT / "scripts/lib/tool-map.json").read_text(encoding="utf-8"))
        delegated = [p for p in providers.ALL_PROVIDERS if p != "claude"]  # Claude needs no idiom note
        for provider in delegated:
            with self.subTest(provider=provider):
                notes = " ".join(tool_map["providers"][provider]["idiom_notes"])
                root = SKILL_PATHS[provider].split("{")[0]
                self.assertIn(root, notes)
                self.assertNotIn(NEEDLE + "/", notes)

    def test_no_shipped_file_relies_on_the_vendored_skills_tree_alone(self):
        offenders = []
        for root in SHIPPED_ROOTS:
            for path in sorted((REPO_ROOT / root).rglob("*")):
                rel = path.relative_to(REPO_ROOT).as_posix()
                if not path.is_file() or rel.startswith("skills/third-party/"):
                    continue
                try:
                    text = path.read_text(encoding="utf-8")
                except (UnicodeDecodeError, OSError):
                    continue
                for n, line in enumerate(text.splitlines(), 1):
                    if NEEDLE not in line or all(root in line for root in PROVIDER_ROOTS):
                        continue
                    if not any(rel == f and sub in line for f, sub in ALLOWED):
                        offenders.append(f"{rel}:{n}")
        self.assertEqual(offenders, [])


if __name__ == "__main__":
    unittest.main()
