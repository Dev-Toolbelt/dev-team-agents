"""Shipped paths stay short enough to extract under a Windows store prefix."""

import os
import tempfile
import unittest
from pathlib import Path

import devteam_support  # noqa: F401
from devteam import versions

REPO_ROOT = Path(__file__).resolve().parent.parent
# Windows store prefix (~95 chars) + shipped path must stay under MAX_PATH 260.
SHIPPED_PATH_BUDGET = 120


def over_budget(root, entries, budget=SHIPPED_PATH_BUDGET):
    root = Path(root)
    found = []
    for entry in entries:
        base = root / entry
        if not base.exists():
            continue
        candidates = [base]
        if base.is_dir():
            for current, dirs, files in os.walk(str(base)):
                candidates.extend(Path(current) / name for name in dirs + files)
        for path in candidates:
            rel = path.relative_to(root).as_posix()
            if len(rel) > budget:
                found.append(rel)
    return sorted(found)


class ShippedPathBudgetTest(unittest.TestCase):
    def test_no_shipped_path_exceeds_the_budget(self):
        found = over_budget(REPO_ROOT, versions.INSTALLED_ENTRIES)
        self.assertEqual(found, [], "paths over {} chars".format(SHIPPED_PATH_BUDGET))

    def test_walker_flags_an_over_budget_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            deep = Path(tmp) / "skills" / ("d" * (SHIPPED_PATH_BUDGET + 1))
            deep.mkdir(parents=True)
            (Path(tmp) / "agents").mkdir()
            (Path(tmp) / "agents" / "ok.md").write_text("x")
            found = over_budget(tmp, versions.INSTALLED_ENTRIES)
        self.assertEqual(len(found), 1)
        self.assertTrue(found[0].startswith("skills/"))


if __name__ == "__main__":
    unittest.main()
