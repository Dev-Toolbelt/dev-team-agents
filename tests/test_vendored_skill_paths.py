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
    # The stale commit-rule check and fix name the earlier line on purpose, to find and replace it.
    ("skills/shared/setup-health-check/references/checks-list.md", "STALE: commit-rule path"),
    ("skills/shared/setup-health-check/references/checks-list.md", "an earlier Commit Rule block"),
    ("skills/shared/setup-health-check/references/fix-patterns.md", "`STALE: commit-rule path` means"),
    ("skills/shared/setup-health-check/references/fix-patterns.md", "OLD='1. Load `.dev-team-agents/skills/"),
}
FIXES = REPO_ROOT / "skills/shared/setup-health-check/references/fix-patterns.md"
OLD_COMMIT_LINE = "1. Load `.dev-team-agents/skills/shared/conventional-commits/SKILL.md` before writing the commit message"
NEW_COMMIT_LINE = "1. Load the `conventional-commits` skill before writing the commit message"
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

    def _commit_rule_check(self):
        return next(l for l in CHECKS.read_text(encoding="utf-8").splitlines()
                    if l.endswith('echo "STALE: commit-rule path"'))

    def _commit_rule_fix(self):
        text = FIXES.read_text(encoding="utf-8")
        start = text.index("## Auto-fix for a stale commit-rule path in CLAUDE.md")
        body = text.index("```bash\n", start) + len("```bash\n")
        block = text[body:text.index("\n```", body)]
        self.assertIn("awk", block)
        return block

    def _project(self, tmp, first_item, vendored=False):
        (tmp / "CLAUDE.md").write_text(
            "# Project\n\n<!-- dev-team-agents: commit-rule -->\n## Commit Rule (dev-team-agents)\n\n"
            + first_item + "\n2. Defer to the project's own pattern first\n", encoding="utf-8")
        if vendored:
            (tmp / ".dev-team-agents/skills").mkdir(parents=True)

    def test_the_stale_commit_rule_path_is_found_and_replaced_in_link_and_copy_binds(self):
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            self._project(tmp, OLD_COMMIT_LINE)
            check = subprocess.run(["bash", "-eo", "pipefail", "-c", self._commit_rule_check()], cwd=tmp,
                                   capture_output=True, text=True, check=False)
            self.assertEqual(check.stdout.splitlines(), ["STALE: commit-rule path"])
            fix = self._run_fix(tmp, {"QUARANTINE": str(tmp / "quarantine")})
            self.assertEqual(fix.returncode, 0, fix.stderr)
            self.assertEqual(list((tmp / "sys-tmp").iterdir()), [])  # the temp file is removed
            lines = (tmp / "CLAUDE.md").read_text(encoding="utf-8").splitlines()
            self.assertIn(NEW_COMMIT_LINE, lines)
            self.assertNotIn(OLD_COMMIT_LINE, lines)
            self.assertIn("2. Defer to the project's own pattern first", lines)
            self.assertIn(OLD_COMMIT_LINE, (tmp / "quarantine/CLAUDE.md-commit-rule-path.md").read_text(encoding="utf-8"))

    def _run_fix(self, tmp, env_extra=None):
        env = {"PATH": "/usr/bin:/bin", "TMPDIR": str(tmp / "sys-tmp")}
        (tmp / "sys-tmp").mkdir(exist_ok=True)
        env.update(env_extra or {})
        return subprocess.run(["bash", "-c", self._commit_rule_fix()], cwd=tmp, env=env,
                              capture_output=True, text=True, check=False)

    def test_the_fix_never_writes_through_a_planted_temp_link(self):
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            self._project(tmp, OLD_COMMIT_LINE)
            victim = tmp / "victim.txt"
            victim.write_text("untouched\n", encoding="utf-8")
            (tmp / "CLAUDE.md.tmp").symlink_to(victim)
            self._run_fix(tmp)
            self.assertEqual(victim.read_text(encoding="utf-8"), "untouched\n")
            self.assertIn(NEW_COMMIT_LINE, (tmp / "CLAUDE.md").read_text(encoding="utf-8").splitlines())

    def test_the_fix_keeps_a_symlinked_claude_md_and_its_mode(self):
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            (tmp / "AGENTS.md").write_text(
                "# Project\n<!-- dev-team-agents: commit-rule -->\n" + OLD_COMMIT_LINE + "\n", encoding="utf-8")
            (tmp / "AGENTS.md").chmod(0o640)
            (tmp / "CLAUDE.md").symlink_to("AGENTS.md")
            self._run_fix(tmp)
            self.assertTrue((tmp / "CLAUDE.md").is_symlink())
            self.assertIn(NEW_COMMIT_LINE, (tmp / "AGENTS.md").read_text(encoding="utf-8").splitlines())
            self.assertEqual((tmp / "AGENTS.md").stat().st_mode & 0o777, 0o640)

    def test_the_fix_quarantines_by_default_and_never_rewrites_without_a_copy(self):
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            self._project(tmp, OLD_COMMIT_LINE)
            out = self._run_fix(tmp)  # QUARANTINE unset: the canonical default is used
            copies = list((tmp / ".dev-team-agents/user-data/legacy").glob("*/CLAUDE.md-commit-rule-path.md"))
            self.assertEqual(len(copies), 1, out.stderr)
            self.assertIn("QUARANTINED: ", out.stdout)
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            self._project(tmp, OLD_COMMIT_LINE)
            (tmp / "blocked").write_text("a file, so mkdir -p under it fails", encoding="utf-8")
            self._run_fix(tmp, {"QUARANTINE": str(tmp / "blocked" / "q")})
            self.assertIn(OLD_COMMIT_LINE, (tmp / "CLAUDE.md").read_text(encoding="utf-8").splitlines())
            self.assertEqual(list((tmp / "sys-tmp").iterdir()), [])

    def test_a_vendored_bind_or_an_edited_line_is_left_alone(self):
        for vendored, first in ((True, OLD_COMMIT_LINE), (False, OLD_COMMIT_LINE + " (and our style guide)")):
            with self.subTest(vendored=vendored), tempfile.TemporaryDirectory() as d:
                self._project(Path(d), first, vendored=vendored)
                check = subprocess.run(["bash", "-eo", "pipefail", "-c", self._commit_rule_check()], cwd=d,
                                       capture_output=True, text=True, check=False)
                self.assertEqual(check.stdout, "")

    def test_new_commit_rule_blocks_use_the_new_line(self):
        self.assertIn(NEW_COMMIT_LINE, FIXES.read_text(encoding="utf-8").splitlines())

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
        used = set()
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
                    hits = {(f, sub) for f, sub in ALLOWED if rel == f and sub in line}
                    used |= hits
                    if not hits:
                        offenders.append(f"{rel}:{n}")
        self.assertEqual(offenders, [])
        # An entry that no longer matches anything would silently widen the allowance later.
        self.assertEqual(ALLOWED - used, set())


if __name__ == "__main__":
    unittest.main()
