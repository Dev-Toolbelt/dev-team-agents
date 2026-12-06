"""helpers/orphan-skill-scan.sh against throwaway fixture repos (the script derives its root from its own path)."""

import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from devteam_support import requires_bash

REPO = Path(__file__).resolve().parent.parent
SCRIPT = REPO / "helpers" / "orphan-skill-scan.sh"


UNREF_HEADER = "Reference files no skill points to"
SKILL_ORPHAN_HEADER = "Skills with no agent reference"
CLEAN = "orphan-skill-scan: clean"
SKILL = "skills/shared/alpha"
FRONT = "---\nname: alpha\ndescription: d\n---\n"


class Fixture:
    def __init__(self, root):
        self.root = root
        (root / "helpers").mkdir()
        shutil.copy(SCRIPT, root / "helpers" / "orphan-skill-scan.sh")
        for d in ("agents", "commands", "templates"):
            (root / d).mkdir()
        (root / "CLAUDE.md").write_text("# Fixture\n")
        self.write("agents/a.md", f"Load `{SKILL}/SKILL.md`.\n")
        self.write(f"{SKILL}/SKILL.md", "---\nname: alpha\ndescription: d\n---\n# Alpha\n")

    def write(self, rel, body="# doc\n"):
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(body)
        return p

    def run(self, *args):
        r = subprocess.run(
            ["bash", str(self.root / "helpers" / "orphan-skill-scan.sh"), *args],
            capture_output=True, text=True, cwd=self.root,
        )
        assert r.returncode == 0, r.stdout + r.stderr
        return r.stdout


@requires_bash()
class OrphanSkillScanTest(unittest.TestCase):
    def setUp(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        self.fx = Fixture(tmp)

    def test_wired_fixture_is_clean(self):
        self.assertIn(CLEAN, self.fx.run())
        self.assertEqual(self.fx.run("--quiet"), "")

    def test_skill_no_agent_loads_is_reported(self):
        self.fx.write("skills/shared/beta/SKILL.md", "---\nname: beta\ndescription: d\n---\n")
        for flags in ((), ("--quiet",)):
            with self.subTest(flags=flags):
                out = self.fx.run(*flags)
                self.assertIn(SKILL_ORPHAN_HEADER, out)
                self.assertIn("skills/shared/beta/SKILL.md", out)

    def test_unreferenced_file_is_reported_and_kept(self):
        for sub in ("references", "sections"):
            f = self.fx.write(f"{SKILL}/{sub}/lonely.md")
            for flags in ((), ("--quiet",)):
                with self.subTest(sub=sub, flags=flags):
                    out = self.fx.run(*flags)
                    self.assertIn(UNREF_HEADER, out)
                    self.assertIn(f"{SKILL}/{sub}/lonely.md", out)
                    self.assertTrue(f.exists())
            f.unlink()

    def test_pointer_from_skill_md_is_referenced(self):
        for sub in ("references", "sections"):
            for pointer in ("see x.md for details", f"see {sub}/x.md for details"):
                with self.subTest(sub=sub, pointer=pointer):
                    self.fx.write(f"{SKILL}/SKILL.md", FRONT + pointer + "\n")
                    f = self.fx.write(f"{SKILL}/{sub}/x.md")
                    self.assertNotIn(UNREF_HEADER, self.fx.run())
                    f.unlink()

    def test_pointer_from_sibling_reference_is_referenced(self):
        self.fx.write(f"{SKILL}/references/main.md", "see sibling.md\n")
        self.fx.write(f"{SKILL}/references/sibling.md")
        self.fx.write(f"{SKILL}/SKILL.md", FRONT + "see main.md\n")
        self.assertNotIn(UNREF_HEADER, self.fx.run())

    def test_full_repo_path_from_agent_is_referenced(self):
        self.fx.write("agents/a.md", f"Load `{SKILL}/SKILL.md` and `{SKILL}/references/output-template.md`.\n")
        self.fx.write(f"{SKILL}/references/output-template.md")
        self.assertNotIn(UNREF_HEADER, self.fx.run())

    def test_placeholder_pattern_matches_only_files_that_fit(self):
        self.fx.write(f"{SKILL}/SKILL.md", FRONT + "see legacy-routing-v<N>.md\n")
        self.fx.write(f"{SKILL}/references/legacy-routing-v3.md")
        self.fx.write(f"{SKILL}/references/other-notes.md")
        out = self.fx.run()
        self.assertIn(UNREF_HEADER, out)
        self.assertIn(f"{SKILL}/references/other-notes.md", out)
        self.assertNotIn("legacy-routing-v3.md", out)

    def test_bare_placeholder_does_not_silence_the_check(self):
        for pointer in ("docs/specs/<feature>.md", "see <x>.md", "a<b>.md"):
            with self.subTest(pointer=pointer):
                self.fx.write(f"{SKILL}/SKILL.md", FRONT + pointer + "\n")
                f = self.fx.write(f"{SKILL}/references/lonely.md")
                out = self.fx.run()
                self.assertIn(UNREF_HEADER, out)
                self.assertIn(f"{SKILL}/references/lonely.md", out)
                f.unlink()

    def test_placeholder_with_literal_stem_matches(self):
        self.fx.write(f"{SKILL}/SKILL.md", FRONT + "see legacy-routing-v<N>.md and docs/specs/<feature>.md\n")
        self.fx.write(f"{SKILL}/references/legacy-routing-v12.md")
        self.assertNotIn(UNREF_HEADER, self.fx.run())

    def test_substring_of_longer_filename_is_not_a_pointer(self):
        self.fx.write(f"{SKILL}/SKILL.md", FRONT + "see loki-config.md\n")
        self.fx.write(f"{SKILL}/references/loki-config.md")
        self.fx.write(f"{SKILL}/references/config.md")
        out = self.fx.run()
        self.assertIn(f"{SKILL}/references/config.md", out)
        self.assertNotIn("loki-config.md", out)

    def test_shared_basename_requires_the_relative_path(self):
        self.fx.write(f"{SKILL}/SKILL.md", FRONT + "see references/s1/dup.md\n")
        self.fx.write(f"{SKILL}/references/s1/dup.md")
        self.fx.write(f"{SKILL}/references/s2/dup.md")
        out = self.fx.run()
        self.assertIn(f"{SKILL}/references/s2/dup.md", out)
        self.assertNotIn(f"{SKILL}/references/s1/dup.md", out)

    def test_errors_only_still_prints_the_block(self):
        self.fx.write(f"{SKILL}/references/lonely.md")
        out = self.fx.run("--errors-only")
        self.assertIn(UNREF_HEADER, out)
        self.assertIn(f"{SKILL}/references/lonely.md", out)

    def test_full_path_mention_from_each_consumer_dir(self):
        for consumer in ("commands/c.md", "templates/t.md", "skills/shared/other/SKILL.md", "CLAUDE.md"):
            with self.subTest(consumer=consumer):
                f = self.fx.write(f"{SKILL}/references/plan.md")
                c = self.fx.write(consumer, f"read {SKILL}/references/plan.md now\n")
                self.assertNotIn(UNREF_HEADER, self.fx.run())
                f.unlink()
                if consumer == "CLAUDE.md":
                    c.write_text("# Fixture\n")
                else:
                    c.unlink()

    def test_third_party_reference_is_ignored(self):
        self.fx.write("skills/third-party/vendor/SKILL.md", "---\nname: vendor\ndescription: d\n---\n")
        self.fx.write("skills/third-party/vendor/references/lonely.md")
        self.fx.write(f"{SKILL}/SKILL.md", FRONT + "Use the `vendor` skill.\n")
        self.assertNotIn(UNREF_HEADER, self.fx.run())

    def test_file_without_owning_skill_md_is_reported_as_unowned(self):
        f = self.fx.write("skills/shared/ghost/references/x.md")
        out = self.fx.run()
        self.assertIn(UNREF_HEADER, out)
        self.assertIn("skills/shared/ghost/references/x.md (no SKILL.md in skills/shared/ghost)", out)
        self.assertTrue(f.exists())


if __name__ == "__main__":
    unittest.main()
