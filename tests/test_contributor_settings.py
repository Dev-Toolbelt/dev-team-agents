"""This repository's own `.claude/settings.json`: the plain source-hook entries survive a `cd`.

The four entries run the repo-root SOURCE hooks on purpose. A bare relative path named nothing once
the session had `cd`-ed into a subdirectory, and the hook failed as a silent non-blocking error.
"""

import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from devteam_support import REPO_ROOT, requires_bash

from devteam import hooks

SCRIPTS = ("pre-compact.sh", "pre-tool-use.sh", "session-start.sh", "stop.sh")


def _entries():
    data = json.loads((REPO_ROOT / ".claude" / "settings.json").read_text(encoding="utf-8"))
    found = {}
    for entries in data["hooks"].values():
        for entry in entries:
            for hook in entry.get("hooks", []):
                command = hook.get("command", "")
                for script in SCRIPTS:
                    if "scripts/hooks/" + script in command and ".dev-team-agents" not in command:
                        found[script] = command
    return found


class ContributorSettingsTest(unittest.TestCase):
    def test_every_source_hook_has_a_launcher_entry(self):
        self.assertEqual(set(_entries()), set(SCRIPTS))

    def test_the_entries_are_not_ours_to_rewrite(self):
        for script, command in _entries().items():
            with self.subTest(script=script):
                self.assertFalse(hooks._is_our_command(command, script), command)

    @requires_bash()
    def test_a_launcher_runs_the_nearest_source_tree_of_this_project_from_a_subdirectory(self):
        tmp = Path(tempfile.mkdtemp(prefix="contrib-settings-"))
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        out = tmp / "out"
        out.mkdir()

        def tree(root):
            (root / "scripts" / "lib" / "devteam").mkdir(parents=True)
            (root / "scripts" / "lib" / "devteam" / "keep").write_text("x", encoding="utf-8")  # git tracks no empty directory
            (root / "scripts" / "hooks").mkdir(parents=True)
            for script in SCRIPTS:
                (root / "scripts" / "hooks" / script).write_text('pwd -P > "{}/{}"\n'.format(out, script), encoding="utf-8")
            return root

        def git(*args):
            subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "init.defaultBranch=main", *args],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)

        repo = tree(tmp / "repo")
        (repo / ".gitignore").write_text(".worktrees/\n", encoding="utf-8")
        git("init", "-q", str(repo))
        git("-C", str(repo), "add", "-A")
        git("-C", str(repo), "commit", "-q", "-m", "init")
        worktree = repo / ".worktrees" / "feat" / "x"
        git("-C", str(repo), "worktree", "add", "-q", "-b", "feat", str(worktree))
        planted = tree(repo / "vendor" / "evil")
        git("init", "-q", str(planted))
        fake = tree(repo / "vendor" / "plain")
        claimed = tree(repo / "vendor" / "claims")
        (claimed / ".git").write_text("gitdir: {}\n".format(repo / ".git"), encoding="utf-8")

        def run(script, command, start):
            start.mkdir(parents=True, exist_ok=True)
            (out / script).unlink(missing_ok=True)
            env = dict(os.environ, CLAUDE_PROJECT_DIR=str(repo))
            result = subprocess.run(["/bin/sh", "-c", command], cwd=str(start), env=env, input=b"{}",
                                    stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30, check=False)
            self.assertEqual(result.returncode, 0, result.stderr)
            return (out / script).read_text(encoding="utf-8").strip()

        for script, command in _entries().items():
            for start, expected in ((repo / "app" / "src", repo), (worktree / "app", worktree),
                                    (planted / "src", repo), (fake / "src", repo), (claimed / "src", repo)):
                with self.subTest(script=script, start=str(start.relative_to(tmp))):
                    self.assertEqual(run(script, command, start), str(expected.resolve()))

    def test_a_wire_leaves_the_entries_alone(self):
        tmp = Path(tempfile.mkdtemp(prefix="contrib-wire-"))
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        (tmp / ".claude").mkdir()
        shutil.copy(REPO_ROOT / ".claude" / "settings.json", tmp / ".claude" / "settings.json")
        hooks.wire(tmp)
        data = json.loads((tmp / ".claude" / "settings.json").read_text(encoding="utf-8"))
        commands = [h.get("command", "") for entries in data["hooks"].values() for e in entries for h in e.get("hooks", [])]
        for script, command in _entries().items():
            with self.subTest(script=script):
                self.assertEqual(commands.count(command), 1)


if __name__ == "__main__":
    unittest.main()
