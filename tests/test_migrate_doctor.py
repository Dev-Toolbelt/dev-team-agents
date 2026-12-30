"""v2 -> v3 migration, and the diagnostics that reconcile identity."""

import json
import os
import shutil
import subprocess
import unittest
from pathlib import Path
from unittest import mock

from devteam_support import REPO_ROOT, StoreTestCase, requires_bash

from devteam import bind, doctor, jsonio, migrate, permissions, project, providers, quarantine, registry, upgrade, versions
from devteam.errors import ConflictError, UsageError


class MigrationTest(StoreTestCase):
    def setUp(self):
        super().setUp()
        self.install_version("3.0.0", activate=True)

    def _legacy_project(self, name="legacy"):
        """A project that looks exactly like a v2 vendored install."""
        root = self.new_project(name)
        bind.bind(root, provider_names=["claude"], mode="vendored")
        memory = root / project.PROJECT_DIR / "user-data"
        memory.mkdir(parents=True, exist_ok=True)
        (memory / "session-summary.md").write_text("## old entry\n", encoding="utf-8")
        (root / "docs" / "note.md").write_text("project knowledge\n", encoding="utf-8")
        subprocess.run(["git", "add", "-A"], cwd=str(root), check=True, stdout=subprocess.DEVNULL)
        subprocess.run(
            ["git", "commit", "-qm", "install"],
            cwd=str(root),
            check=True,
            stdout=subprocess.DEVNULL,
            env=self._git_env(),
        )
        bind.unbind(root, keep_artifacts=True)
        return root

    def _install_sh_project(self, name="installed"):
        """A v2 install as `install.sh` left it: no bind ever ran, so no manifest.

        `_legacy_project` builds its tree with a vendored bind, whose manifest outlives
        the unbind — and a later bind prunes whatever that manifest names, removing the
        very tree a real v2 project keeps. Deleting it reproduces what users have.
        """
        root = self._legacy_project(name)
        bind.manifest_file(project.load(root)["project_id"]).unlink()
        return root

    @staticmethod
    def _git_env():
        import os

        return dict(
            os.environ,
            GIT_AUTHOR_NAME="t",
            GIT_AUTHOR_EMAIL="t@e",
            GIT_COMMITTER_NAME="t",
            GIT_COMMITTER_EMAIL="t@e",
        )

    def test_detect_recognises_a_vendored_install(self):
        root = self._legacy_project()
        found = migrate.detect(root)
        self.assertTrue(found["is_v2"])
        self.assertIn("agents", found["vendored_trees"])
        self.assertTrue(found["has_user_data"])

    def test_plan_changes_nothing_on_disk(self):
        root = self._legacy_project()
        before = sorted(p.name for p in (root / project.PROJECT_DIR).iterdir())
        preview = migrate.plan(root)
        after = sorted(p.name for p in (root / project.PROJECT_DIR).iterdir())
        self.assertEqual(before, after)
        self.assertTrue(any("quarantine" in action for action in preview["actions"]))

    def test_plan_reports_git_tracked_paths(self):
        root = self._legacy_project()
        preview = migrate.plan(root)
        self.assertIn(".dev-team-agents/agents", preview["git_tracked"])

    def test_plan_refuses_a_project_that_was_never_installed(self):
        root = self.new_project("fresh")
        with self.assertRaises(UsageError):
            migrate.plan(root)

    def test_apply_preserves_memory_and_knowledge_and_quarantines_the_tree(self):
        root = self._legacy_project()
        result = migrate.apply(root)

        memory = root / project.PROJECT_DIR / "user-data" / "session-summary.md"
        self.assertEqual(memory.read_text(encoding="utf-8"), "## old entry\n")
        self.assertEqual(
            (root / "docs" / "note.md").read_text(encoding="utf-8"), "project knowledge\n"
        )
        # Two pointers, not one: layout 2 splits a project's own state into a
        # machine-local directory (`state-dir`) and a portable one (`memory-dir`),
        # and the bind this migration performs writes both (ADR-0013), plus the credentials
        # starter (ADR-0077).
        self.assertEqual(
            sorted(p.name for p in (root / project.PROJECT_DIR).iterdir()),
            ["core-dir", "credentials.local.json", "memory-dir", "plugins", "project.json", "resolved", "scripts", "skills", "state-dir", "templates", "user-data"],
        )
        moved = {item["from"] for item in result["quarantined"]}
        self.assertIn(".dev-team-agents/agents", moved)
        for item in result["quarantined"]:
            self.assertTrue(Path(item["to"]).exists(), item["to"])

    def test_apply_rebinds_against_the_store(self):
        root = self._legacy_project()
        result = migrate.apply(root)
        link = root / ".claude" / "agents" / "dev-team"
        self.assertTrue(link.exists())
        self.assertEqual(registry.get(result["project_id"])["path"], str(root.resolve()))
        self.assertEqual(result["version"], "3.0.0")

    def test_apply_reports_the_git_removal_instead_of_doing_it(self):
        root = self._legacy_project()
        result = migrate.apply(root)
        self.assertTrue(result["git_tracked"])
        still_tracked = subprocess.run(
            ["git", "ls-files", ".dev-team-agents/agents"],
            cwd=str(root),
            stdout=subprocess.PIPE,
            check=True,
        ).stdout.decode()
        self.assertIn(".dev-team-agents/agents", still_tracked)

    def test_plan_names_the_committed_v2_links_before_any_bind(self):
        # Before a bind there is no manifest; the plan reads the committed link
        # targets from git instead, so the untrack list is complete up front.
        root = self._install_sh_project()
        preview = migrate.plan(root)
        self.assertIn(".claude/agents/dev-team", preview["git_tracked_artifacts"])
        self.assertTrue(all(not p.startswith(".dev-team-agents/") for p in preview["git_tracked_artifacts"]))

    def test_apply_lists_the_bind_artifacts_git_still_tracks(self):
        root = self._legacy_project()
        result = migrate.apply(root)
        self.assertIn(".claude/agents/dev-team", result["git_tracked_artifacts"])


class UntrackTest(StoreTestCase):
    """`--untrack`: the one git command the CLI runs, on exactly the plan's paths."""

    def setUp(self):
        super().setUp()
        self.install_version("3.0.0", activate=True)

    _git_env = staticmethod(MigrationTest._git_env)
    _legacy_project = MigrationTest._legacy_project
    _install_sh_project = MigrationTest._install_sh_project

    def _tracked(self, root, *paths):
        result = subprocess.run(
            ["git", "ls-files", "--", *paths], cwd=str(root), stdout=subprocess.PIPE, check=True
        )
        return result.stdout.decode().split()

    def test_apply_with_untrack_empties_the_index_of_the_plan_paths_only(self):
        root = self._install_sh_project()
        preview = migrate.plan(root, provider_names=["claude"], mode="link")
        listed = preview["git_tracked"] + preview["git_tracked_artifacts"]
        self.assertTrue(listed)
        result = migrate.apply(root, provider_names=["claude"], mode="link", untrack_paths=True)
        self.assertIsNone(result["untrack_problem"])
        self.assertEqual(self._tracked(root, *listed), [])
        # Nothing outside the plan left the index, and nothing was committed.
        self.assertEqual(self._tracked(root, "docs/note.md"), ["docs/note.md"])
        head = subprocess.run(
            ["git", "log", "--oneline"], cwd=str(root), stdout=subprocess.PIPE, check=True
        ).stdout.decode().splitlines()
        self.assertEqual(len(head), 1 + 1)  # the fixture's two commits, no new one

    def test_apply_without_untrack_leaves_the_index_alone(self):
        root = self._install_sh_project()
        result = migrate.apply(root, provider_names=["claude"], mode="link")
        self.assertEqual(result["untracked"], [])
        self.assertTrue(self._tracked(root, *result["git_tracked"]))

    def test_the_cli_refuses_untrack_without_apply(self):
        root = self._install_sh_project()
        code, _, _ = self.run_cli("--json", "migrate", str(root), "--untrack")
        self.assertEqual(code, 2)

    def test_untrack_outside_a_git_work_tree_reports_instead_of_failing(self):
        plain = self.tmp / "not-git"
        plain.mkdir()
        done, problem = migrate.untrack(plain, ["anything"])
        self.assertEqual(done, [])
        self.assertIn("not inside a git work tree", problem)


class PreRootMigrationTest(StoreTestCase):
    """A pre-v2.1.0 install converted in one `migrate`, no script to run first."""

    def setUp(self):
        super().setUp()
        self.install_version("3.0.0", activate=True)

    _git_env = staticmethod(MigrationTest._git_env)

    def _pre_root_project(self, name="pre-root", stale_identity=False):
        root = self.new_project(name)
        legacy = root / ".claude" / "dev-team-agents"
        for rel, text in (
            ("agents/backend-developer.md", "# agent\n"),
            ("scripts/hooks/stop.sh", "#!/bin/sh\n"),
            ("workflows/bug-fix.md", "# workflow\n"),
            ("skills/removed/old-skill/SKILL.md", "# gone since v2.0\n"),
        ):
            (legacy / rel).parent.mkdir(parents=True, exist_ok=True)
            (legacy / rel).write_text(text, encoding="utf-8")
        claude = root / ".claude"
        (claude / "agents").mkdir()
        os.symlink("../dev-team-agents/agents", str(claude / "agents" / "dev-team"))
        (claude / "skills").mkdir()
        os.symlink("../dev-team-agents/skills/removed/old-skill", str(claude / "skills" / "old-skill"))
        (claude / "user-data").mkdir()
        (claude / "user-data" / "session-summary.md").write_text("## kept\n", encoding="utf-8")
        (claude / "docs").mkdir()
        (claude / "docs" / "project.md").write_text("# project\n", encoding="utf-8")
        (claude / "settings.json").write_text(
            json.dumps(
                {
                    "hooks": {
                        "Stop": [
                            {"hooks": [{"type": "command", "command": ".claude/dev-team-agents/scripts/hooks/stop.sh"}]}
                        ]
                    },
                    "permissions": {"allow": ["Bash(npm test)"]},
                }
            ),
            encoding="utf-8",
        )
        subprocess.run(["git", "add", "-A"], cwd=str(root), check=True, stdout=subprocess.DEVNULL)
        subprocess.run(
            ["git", "commit", "-qm", "v2.0 install"],
            cwd=str(root),
            check=True,
            stdout=subprocess.DEVNULL,
            env=self._git_env(),
        )
        if stale_identity:
            # What a refused bind used to leave: an unregistered identity on layout 2.
            project.ensure(root)
        return root

    def test_detect_and_plan_describe_the_pre_root_shape_without_writing(self):
        root = self._pre_root_project()
        preview = migrate.plan(root, provider_names=["claude"], mode="link")
        self.assertEqual(preview["layout"], "pre-root")
        self.assertEqual(preview["install_dir"], ".claude/dev-team-agents")
        self.assertIn("workflows", preview["detected"]["vendored_trees"])
        self.assertEqual(preview["memory_moves"], [{"from": ".claude/user-data", "to": ".dev-team-agents/user-data"}])
        self.assertEqual(preview["context_paths_added"], [".claude/docs"])
        self.assertIn(".claude/user-data", preview["git_tracked"])
        self.assertIn(".claude/agents/dev-team", preview["git_tracked_artifacts"])
        self.assertFalse((root / project.PROJECT_DIR).exists())

    def test_apply_converts_it_keeps_memory_and_docs_and_repoints_the_hooks(self):
        root = self._pre_root_project()
        result = migrate.apply(root, provider_names=["claude"], mode="link", untrack_paths=True)
        self.assertFalse((root / ".claude" / "dev-team-agents").exists())
        self.assertTrue(result["quarantine_dir"])
        # Memory moved, not quarantined; the project is on layout 1 for `upgrade`.
        self.assertEqual(
            (root / project.PROJECT_DIR / "user-data" / "session-summary.md").read_text(encoding="utf-8"),
            "## kept\n",
        )
        self.assertEqual(project.layout(root), project.LAYOUT_MEMORY_IN_PROJECT)
        # Docs left in place, and visible to agents.
        self.assertTrue((root / ".claude" / "docs" / "project.md").is_file())
        # docs/ exists, so it stays the write root and the pre-root docs are an extra.
        self.assertEqual(project.context_paths(root), ["docs", ".claude/docs"])
        # The pre-root hook entry was rewritten in place, and the user's keys kept.
        settings = json.loads((root / ".claude" / "settings.json").read_text(encoding="utf-8"))
        stops = [h["command"] for e in settings["hooks"]["Stop"] for h in e["hooks"]]
        self.assertEqual(len(stops), 1)
        self.assertIn(".dev-team-agents/scripts/hooks/stop.sh", stops[0])
        self.assertNotIn(".claude/dev-team-agents", stops[0])
        # The project's own rule is kept; the integration-write ask rules are added (ADR-0032).
        self.assertEqual(settings["permissions"]["allow"], ["Bash(npm test)"])
        self.assertEqual(settings["permissions"]["ask"], list(permissions.CLAUDE_ASK_RULES))
        # The link the bind recreates points into the store; the one it does not is gone.
        # Resolved on both sides: Windows reports the link target with a `\\?\` prefix and the
        # temp home under its 8.3 short name.
        agents = os.path.normcase(os.path.realpath(str(root / ".claude" / "agents" / "dev-team")))
        self.assertTrue(agents.startswith(os.path.normcase(os.path.realpath(str(self.home)))), agents)
        self.assertFalse(os.path.lexists(str(root / ".claude" / "skills" / "old-skill")))
        self.assertIn(".claude/skills/old-skill", result["retired_links"])
        # doctor has nothing left to say about the old install or tracked artifacts.
        findings = doctor.run(project_root=root)["findings"]
        # Only layout 1 remains to report: `devteam upgrade` is the next, separate step.
        about_v2 = [f for f in findings if f["level"] != "ok" and f["category"] != "layout"]
        self.assertEqual(about_v2, [])

    def test_a_stale_unregistered_identity_is_adopted_and_moved_to_layout_1(self):
        root = self._pre_root_project(stale_identity=True)
        stale_id = project.load(root)["project_id"]
        self.assertEqual(project.layout(root), project.LAYOUT_MEMORY_IN_STORE)
        preview = migrate.plan(root, provider_names=["claude"], mode="link")
        self.assertTrue(preview["adopts_identity"])
        result = migrate.apply(root, provider_names=["claude"], mode="link")
        self.assertEqual(result["project_id"], stale_id)
        self.assertTrue(result["adopted_identity"])
        self.assertEqual(project.layout(root), project.LAYOUT_MEMORY_IN_PROJECT)

    def test_pre_root_docs_become_the_write_root_when_docs_is_absent(self):
        root = self._pre_root_project()
        (root / "docs").rmdir()
        preview = migrate.plan(root, provider_names=["claude"], mode="link")
        self.assertTrue(any("as the write root" in a for a in preview["actions"]), preview["actions"])
        result = migrate.apply(root, provider_names=["claude"], mode="link")
        self.assertEqual(project.context_paths(root), [".claude/docs", "docs"])
        self.assertEqual(result["context_paths_added"], [".claude/docs"])

    def test_an_adopted_identity_is_reordered_when_docs_is_absent(self):
        root = self._pre_root_project(stale_identity=True)
        (root / "docs").rmdir()
        migrate.apply(root, provider_names=["claude"], mode="link")
        self.assertEqual(project.context_paths(root), [".claude/docs", "docs"])

    def test_an_adopted_custom_write_root_that_is_missing_is_named_and_displaced(self):
        root = self._pre_root_project(stale_identity=True)
        project.ensure(root, write_root="handbook")
        preview = migrate.plan(root, provider_names=["claude"], mode="link")
        self.assertTrue(any("there is no handbook folder" in a for a in preview["actions"]), preview["actions"])
        migrate.apply(root, provider_names=["claude"], mode="link")
        self.assertEqual(project.context_paths(root)[0], ".claude/docs")

    def test_a_symlinked_pre_root_docs_is_never_made_the_write_root(self):
        root = self._pre_root_project()
        (root / "docs").rmdir()
        outside = self.tmp / "outside-docs"
        (root / ".claude" / "docs").rename(outside)
        os.symlink(str(outside), str(root / ".claude" / "docs"))
        preview = migrate.plan(root, provider_names=["claude"], mode="link")
        self.assertFalse(any("as the write root" in a for a in preview["actions"]), preview["actions"])

    def test_pre_root_docs_stay_an_extra_when_docs_exists(self):
        root = self._pre_root_project()
        preview = migrate.plan(root, provider_names=["claude"], mode="link")
        self.assertFalse(any("as the write root" in a for a in preview["actions"]), preview["actions"])

    def test_two_memory_directories_are_refused_before_anything_moves(self):
        root = self._pre_root_project()
        inner = root / ".claude" / "dev-team-agents" / "user-data"
        inner.mkdir()
        (inner / "session-summary.md").write_text("## other\n", encoding="utf-8")
        with self.assertRaises(ConflictError):
            migrate.plan(root, provider_names=["claude"], mode="link")
        self.assertTrue((root / ".claude" / "user-data" / "session-summary.md").is_file())

    def _with_root_tree(self, root):
        """A v2.1.0+ update that vendored the root tree and left the pre-root one."""
        vendored = root / project.PROJECT_DIR
        for rel, text in (
            ("agents/backend-developer.md", "# newer agent\n"),
            ("scripts/hooks/stop.sh", "#!/bin/sh\n# newer\n"),
            ("VERSION", "2.27.3\n"),
        ):
            (vendored / rel).parent.mkdir(parents=True, exist_ok=True)
            (vendored / rel).write_text(text, encoding="utf-8")
        subprocess.run(["git", "add", "-A"], cwd=str(root), check=True, stdout=subprocess.DEVNULL)
        subprocess.run(
            ["git", "commit", "-qm", "v2.27 update"],
            cwd=str(root),
            check=True,
            stdout=subprocess.DEVNULL,
            env=self._git_env(),
        )
        return root

    def test_a_root_tree_beside_the_pre_root_install_is_planned_too(self):
        root = self._with_root_tree(self._pre_root_project("both"))
        preview = migrate.plan(root, provider_names=["claude"], mode="link")
        self.assertEqual(preview["layout"], "pre-root")
        secondary = preview["detected"]["secondary"]
        self.assertEqual(secondary["install_dir"], project.PROJECT_DIR)
        self.assertEqual(sorted(secondary["vendored_trees"]), ["agents", "scripts"])
        self.assertEqual(secondary["vendored_files"], ["VERSION"])
        for rel in (".dev-team-agents/scripts", ".dev-team-agents/VERSION", ".claude/dev-team-agents/scripts"):
            self.assertIn("move {} into the data-store quarantine".format(rel), preview["actions"])
            self.assertIn(rel, preview["git_tracked"])

    def test_a_root_tree_beside_pre_root_memory_conflict_is_refused_before_anything_moves(self):
        root = self._with_root_tree(self._pre_root_project("both-memory"))
        (root / project.PROJECT_DIR / "user-data").mkdir()
        with self.assertRaises(ConflictError):
            migrate.plan(root, provider_names=["claude"], mode="link")
        self.assertTrue((root / project.PROJECT_DIR / "scripts" / "hooks" / "stop.sh").is_file())
        self.assertTrue((root / ".claude" / "user-data" / "session-summary.md").is_file())

    def test_a_symlinked_root_install_outside_the_project_is_refused_before_anything_moves(self):
        root = self._pre_root_project("both-symlinked")
        outside = self.tmp / "outside-install"
        (outside / "scripts").mkdir(parents=True)
        (outside / "scripts" / "keep.sh").write_text("#!/bin/sh\n", encoding="utf-8")
        os.symlink(str(outside), str(root / project.PROJECT_DIR))
        with self.assertRaises(ConflictError):
            migrate.apply(root, provider_names=["claude"], mode="link")
        self.assertTrue((outside / "scripts" / "keep.sh").is_file())
        self.assertTrue((root / ".claude" / "dev-team-agents" / "agents").is_dir())
        self.assertTrue((root / ".claude" / "user-data" / "session-summary.md").is_file())
        self.assertFalse((outside / "project.json").exists())

    def test_a_symlinked_empty_install_dir_outside_the_project_gets_no_memory_or_identity(self):
        root = self._pre_root_project("symlinked-empty")
        outside = self.tmp / "outside-empty"
        outside.mkdir()
        os.symlink(str(outside), str(root / project.PROJECT_DIR))
        with self.assertRaises(ConflictError):
            migrate.apply(root, provider_names=["claude"], mode="link")
        self.assertTrue((root / ".claude" / "user-data" / "session-summary.md").is_file())
        self.assertEqual(list(outside.iterdir()), [])

    def test_a_vendored_bind_beside_a_stale_pre_root_directory_is_not_a_secondary_install(self):
        root = self.new_project("vendored-stale")
        bind.bind(root, provider_names=["claude"], mode="vendored")
        stale = root / ".claude" / "dev-team-agents" / "agents"
        stale.mkdir(parents=True)
        (stale / "old.md").write_text("# old\n", encoding="utf-8")
        preview = migrate.plan(root, provider_names=["claude"], mode="link")
        self.assertIsNone(preview["detected"]["secondary"])
        self.assertFalse([a for a in preview["actions"] if a.startswith("move .dev-team-agents/")])

    def test_the_cli_plan_and_apply_json(self):
        root = self._pre_root_project()
        code, out, err = self.run_cli("--json", "migrate", str(root), "--provider", "claude", "--mode", "link")
        self.assertEqual(code, 0, err)
        self.assertEqual(json.loads(out)["layout"], "pre-root")
        code, out, err = self.run_cli(
            "--json", "migrate", str(root), "--provider", "claude", "--mode", "link", "--apply", "--untrack"
        )
        self.assertEqual(code, 0, err)
        payload = json.loads(out)
        for key in ("layout", "adopted_identity", "memory_moved", "context_paths_added", "retired_links", "untracked", "untrack_problem"):
            self.assertIn(key, payload)
        self.assertTrue(payload["untracked"])


#: Tools each provider's real installer needs; a provider added without a case fails.
DUAL_LAYOUT_TOOLS = {"claude": (), "opencode": ("bash", "python3", "jq"), "codex": ("bash", "python3")}


@requires_bash()
class DualLayoutMigrationTest(StoreTestCase):
    """A pre-root install with a root tree beside it, migrated by every provider's real installer."""

    _git_env = staticmethod(MigrationTest._git_env)

    def setUp(self):
        super().setUp()
        versions.install_from_tree(REPO_ROOT, version="9.9.9", force=True, make_current=True)
        home = os.environ.get("HOME")
        fake_home = self.tmp / "fake-home"
        fake_home.mkdir()
        os.environ["HOME"] = str(fake_home)
        self.addCleanup(lambda: os.environ.__setitem__("HOME", home) if home is not None else os.environ.pop("HOME", None))

    _legacy_project = MigrationTest._legacy_project
    _install_sh_project = MigrationTest._install_sh_project

    def test_every_provider_has_a_tools_case(self):
        self.assertEqual(set(DUAL_LAYOUT_TOOLS), set(providers.ALL_PROVIDERS))

    def test_apply_quarantines_a_v2_plugins_tree_for_every_provider(self):
        # A v2 install from ADR-0019 on vendored `plugins/`, and the bind refuses a
        # real tree where it links one: migrate has to move it or it can never finish.
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                missing = [t for t in DUAL_LAYOUT_TOOLS[provider] if shutil.which(t) is None]
                if missing:
                    self.skipTest("{} needs {}".format(provider, ", ".join(missing)))
                root = self._install_sh_project("plugins-" + provider)
                plugins = root / project.PROJECT_DIR / "plugins"
                if os.path.islink(str(plugins)):
                    plugins.unlink()
                plugins.mkdir(exist_ok=True)
                (plugins / "README.md").write_text("v2 plugins\n", encoding="utf-8")
                settings = root / project.PROJECT_DIR / "plugin-settings" / "codegraph.json"
                settings.parent.mkdir()
                settings.write_text('{"enabled": true}\n', encoding="utf-8")
                # A v2 install committed its vendored tree.
                subprocess.run(["git", "add", "-f", str(plugins)], cwd=str(root), check=True)
                subprocess.run(["git", "commit", "-qm", "plugins"], cwd=str(root), check=True, env=self._git_env())
                found = migrate.detect(root)
                self.assertIn("plugins", found["vendored_trees"])
                self.assertNotIn("plugins", found["unrecognised"])
                self.assertIn(".dev-team-agents/plugins", migrate.plan(root, provider_names=[provider], mode="link")["git_tracked"])
                result = migrate.apply(root, provider_names=[provider], mode="link")
                moved = {item["from"]: item["to"] for item in result["quarantined"]}
                self.assertIn(".dev-team-agents/plugins", moved)
                self.assertEqual(
                    (Path(moved[".dev-team-agents/plugins"]) / "README.md").read_text(encoding="utf-8"),
                    "v2 plugins\n",
                )
                self.assertTrue(os.path.islink(str(plugins)))
                # The settings sit beside the tree, never inside it, and stay put.
                self.assertEqual(settings.read_text(encoding="utf-8"), '{"enabled": true}\n')

    def test_every_tree_bind_refuses_is_one_migrate_moves(self):
        # The bind refuses a real tree at each runtime path and names `migrate` as the fix;
        # a path migrate does not move turns that advice into a loop.
        self.assertLessEqual(set(bind.RUNTIME_TREES), set(migrate.VENDORED_TREES))

    def test_a_symlinked_plugins_tree_outside_the_project_is_not_vendored(self):
        root = self._install_sh_project("plugins-link")
        outside = self.tmp / "outside-plugins"
        outside.mkdir()
        (outside / "README.md").write_text("not ours\n", encoding="utf-8")
        plugins = root / project.PROJECT_DIR / "plugins"
        if os.path.islink(str(plugins)):
            plugins.unlink()
        plugins.symlink_to(outside)
        self.assertNotIn("plugins", migrate.detect(root)["vendored_trees"])
        self.assertEqual((outside / "README.md").read_text(encoding="utf-8"), "not ours\n")

    def test_apply_quarantines_both_installs_for_every_provider(self):
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                missing = [t for t in DUAL_LAYOUT_TOOLS[provider] if shutil.which(t) is None]
                if missing:
                    self.skipTest("{} needs {}".format(provider, ", ".join(missing)))
                root = PreRootMigrationTest._with_root_tree(self, PreRootMigrationTest._pre_root_project(self, "both-" + provider))
                result = migrate.apply(root, provider_names=[provider], mode="link", untrack_paths=True)
                self.assertIsNone(result["untrack_problem"])
                moved = {item["from"]: item["to"] for item in result["quarantined"]}
                self.assertIn(".claude/dev-team-agents/scripts", moved)
                self.assertIn(".dev-team-agents/scripts", moved)
                # Same tree name, two origins: each lands in its own group, nothing lost.
                self.assertEqual(Path(moved[".claude/dev-team-agents/scripts"]).parent.name, "v2-install")
                self.assertEqual(Path(moved[".dev-team-agents/scripts"]).parent.as_posix().rsplit("/", 2)[-2:], ["v2-install", "root"])
                self.assertEqual(
                    (Path(moved[".dev-team-agents/scripts"]) / "hooks" / "stop.sh").read_text(encoding="utf-8"),
                    "#!/bin/sh\n# newer\n",
                )
                self.assertFalse((root / ".claude" / "dev-team-agents").exists())
                self.assertTrue(os.path.islink(str(root / project.PROJECT_DIR / "scripts")))
                self.assertFalse((root / project.PROJECT_DIR / "VERSION").exists())
                index = subprocess.run(
                    ["git", "ls-files", "--", ".dev-team-agents/scripts", ".dev-team-agents/VERSION"],
                    cwd=str(root),
                    check=True,
                    stdout=subprocess.PIPE,
                ).stdout
                self.assertEqual(index, b"")


class _Warnings:
    """The one emitter method `bind` and `migrate` call."""

    def __init__(self):
        self.lines = []

    def warn(self, message):
        self.lines.append(message)


@requires_bash()
class InstallerOverBindTest(StoreTestCase):
    """A bound project the v2 installer ran over (ADR-0071), recovered on every provider.

    The installer deleted the committed `project.json`, replaced the bind's links with
    real trees, created a v2 memory directory and left the release archive's own dot
    entries behind. The registry still knows the project.
    """

    _git_env = staticmethod(MigrationTest._git_env)
    OTHER_ID = "11111111-2222-4333-8444-555555555555"

    def setUp(self):
        super().setUp()
        versions.install_from_tree(REPO_ROOT, version="9.9.9", force=True, make_current=True)
        home = os.environ.get("HOME")
        fake_home = self.tmp / "fake-home"
        fake_home.mkdir()
        os.environ["HOME"] = str(fake_home)
        self.addCleanup(lambda: os.environ.__setitem__("HOME", home) if home is not None else os.environ.pop("HOME", None))

    def test_every_provider_has_a_tools_case(self):
        self.assertEqual(set(DUAL_LAYOUT_TOOLS), set(providers.ALL_PROVIDERS))

    def _commit_identity(self, root, text):
        project.project_file(root).write_text(text, encoding="utf-8")
        subprocess.run(
            ["git", "add", "-f", ".dev-team-agents/project.json"], cwd=str(root), check=True
        )
        subprocess.run(
            ["git", "commit", "-qm", "identity"], cwd=str(root), check=True, env=self._git_env()
        )

    def _bound(self, name, provider, committed=None):
        """A link bind whose committed `project.json` carries more than the registry knows."""
        root = self.new_project(name)
        pid = bind.bind(root, provider_names=[provider], mode="link")["project_id"]
        identity = dict(project.load(root), docs_layout="gated", context_paths=["docs", "notes"])
        self._commit_identity(
            root, json.dumps(identity, indent=2) + "\n" if committed is None else committed
        )
        return root, pid, identity

    def _hit(self, name, provider, committed=None):
        root, pid, identity = self._bound(name, provider, committed)
        install_dir = root / project.PROJECT_DIR
        project.project_file(root).unlink()
        for tree in versions.CORE_TREES + ("plugins",):
            path = install_dir / tree
            if os.path.islink(str(path)):
                path.unlink()
            path.mkdir(exist_ok=True)
            (path / "marker.md").write_text("v2\n", encoding="utf-8")
        (install_dir / "VERSION").write_text("2.50.3\n", encoding="utf-8")
        memory = install_dir / "user-data"
        memory.mkdir()
        (memory / "session-summary.md").write_text("## 2026-11-27 16:05:52 | after\n", encoding="utf-8")
        nested = install_dir / project.PROJECT_DIR
        nested.mkdir()
        (nested / "project.json").write_text(
            json.dumps({"schema": 1, "project_id": self.OTHER_ID, "layout": 2}), encoding="utf-8"
        )
        for name_ in (".gitattributes", ".gitleaks.toml", ".gitleaksignore"):
            (install_dir / name_).write_text("# shipped by mistake\n", encoding="utf-8")
        return root, pid, identity

    def _for_each_provider(self, check):
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                missing = [t for t in DUAL_LAYOUT_TOOLS[provider] if shutil.which(t) is None]
                if missing:
                    self.skipTest("{} needs {}".format(provider, ", ".join(missing)))
                check(provider)

    def test_migrate_restores_the_committed_identity_and_upgrade_returns_to_it(self):
        self._for_each_provider(self._check_migrate_restores_the_committed_identity_and_upgrade_returns_to_it)

    def _check_migrate_restores_the_committed_identity_and_upgrade_returns_to_it(self, provider):
        root, pid, committed = self._hit("hit-" + provider, provider)
        self.assertEqual(committed["layout"], project.CURRENT_LAYOUT)

        preview = migrate.plan(root, provider_names=[provider], mode="link")
        self.assertEqual(preview["restores_identity"], pid)
        self.assertTrue(any("from the last commit" in a for a in preview["actions"]), preview["actions"])
        self.assertFalse(project.project_file(root).exists(), "the plan writes nothing")

        warnings = _Warnings()
        registered_before = len(registry.entries())
        result = migrate.apply(root, provider_names=[provider], mode="link", emitter=warnings)

        identity = project.load(root)
        self.assertEqual(identity["project_id"], pid)
        self.assertEqual(identity["docs_layout"], "gated")
        self.assertEqual(identity["context_paths"], ["docs", "notes"])
        # Not the committed 2: the memory is in the project now, and `upgrade` must offer it.
        self.assertEqual(identity["layout"], project.LAYOUT_MEMORY_IN_PROJECT)
        self.assertFalse([w for w in warnings.lines if "rebuilt from the registry" in w])
        # One entry for this path, the one it had: no second identity was registered.
        self.assertEqual(registry.find_by_path(root)[0], pid)
        self.assertEqual(len(registry.entries()), registered_before)
        self.assertEqual(result["restored_identity"], pid)

        upgrade.apply(root)
        self.assertEqual(project.load(root), committed)

    def test_migrate_quarantines_what_the_release_archive_carried_by_mistake(self):
        self._for_each_provider(self._check_migrate_quarantines_what_the_release_archive_carried_by_mistake)

    def _check_migrate_quarantines_what_the_release_archive_carried_by_mistake(self, provider):
        root, _pid, _committed = self._hit("leftovers-" + provider, provider)
        install_dir = root / project.PROJECT_DIR

        found = migrate.detect(root)
        for name in migrate.PACKAGING_LEFTOVERS:
            self.assertIn(name, found["vendored_files"])
            self.assertNotIn(name, found["unrecognised"])

        result = migrate.apply(root, provider_names=[provider], mode="link")
        moved = {item["from"]: Path(item["to"]) for item in result["quarantined"]}
        for name in migrate.PACKAGING_LEFTOVERS:
            rel = "{}/{}".format(project.PROJECT_DIR, name)
            self.assertIn(rel, moved)
            self.assertFalse((install_dir / name).exists())
            self.assertNotIn(name, result["unrecognised"])
        nested = moved["{0}/{0}".format(project.PROJECT_DIR)]
        self.assertEqual(json.loads((nested / "project.json").read_text(encoding="utf-8"))["project_id"], self.OTHER_ID)

    #: A committed `project.json` that must not be adopted. ``None`` is filled per
    #: project: the right id, with a context path that leaves the project.
    FOREIGN = {
        "other-id": json.dumps(
            {"schema": 1, "project_id": OTHER_ID, "layout": 2, "docs_layout": "gated"}
        ),
        "not-json": "{ not json\n",
        "escaping-path": None,
    }

    def test_a_committed_file_that_is_not_this_project_s_is_never_adopted(self):
        self._for_each_provider(self._check_a_foreign_committed_file_is_never_adopted)

    def _check_a_foreign_committed_file_is_never_adopted(self, provider):
        for label, text in self.FOREIGN.items():
            with self.subTest(provider=provider, case=label):
                root, pid, _committed = self._hit(
                    "{}-{}".format(label, provider), provider, committed=text or "{}"
                )
                if text is None:
                    self._commit_identity(
                        root,
                        json.dumps({"schema": 1, "project_id": pid, "context_paths": ["/etc"]}),
                    )
                    project.project_file(root).unlink()
                self.assertIsNone(project.committed_identity(root, pid))

                preview = migrate.plan(root, provider_names=[provider], mode="link")
                self.assertTrue(
                    any("not recovered" in a for a in preview["actions"]), preview["actions"]
                )
                warnings = _Warnings()
                migrate.apply(root, provider_names=[provider], mode="link", emitter=warnings)

                identity = project.load(root)
                self.assertEqual(identity["project_id"], pid)
                self.assertNotIn("docs_layout", identity)
                self.assertEqual(identity["context_paths"], project.DEFAULT_CONTEXT_PATHS)
                self.assertEqual(
                    len([w for w in warnings.lines if "rebuilt from the registry" in w]), 1
                )

    def test_bind_restores_the_committed_identity_too(self):
        self._for_each_provider(self._check_bind_restores_the_committed_identity_too)

    def _check_bind_restores_the_committed_identity_too(self, provider):
        root, pid, committed = self._bound("bind-" + provider, provider)
        project.project_file(root).unlink()

        warnings = _Warnings()
        result = bind.bind(root, provider_names=[provider], mode="link", emitter=warnings)

        self.assertEqual(result["project_id"], pid)
        self.assertTrue(result["identity_created"])
        # No in-project memory, so the committed layout 2 is also where the memory is.
        self.assertEqual(project.load(root), committed)
        self.assertFalse([w for w in warnings.lines if "rebuilt from the registry" in w])

    def test_bind_says_so_when_there_is_no_committed_copy(self):
        self._for_each_provider(self._check_bind_says_so_when_there_is_no_committed_copy)

    def _check_bind_says_so_when_there_is_no_committed_copy(self, provider):
        root, pid, _committed = self._bound("bind-bare-" + provider, provider, committed="{ not json\n")
        project.project_file(root).unlink()

        warnings = _Warnings()
        bind.bind(root, provider_names=[provider], mode="link", emitter=warnings)

        self.assertEqual(project.load(root)["project_id"], pid)
        self.assertNotIn("docs_layout", project.load(root))
        self.assertEqual(len([w for w in warnings.lines if "rebuilt from the registry" in w]), 1)

    def test_a_restore_unions_the_caller_s_context_paths_with_the_write_root_first(self):
        # The pre-root migration passes `.claude/docs` as an added path and as the write root.
        root, pid, _committed = self._bound("union", "claude")
        project.project_file(root).unlink()

        identity, created = project.ensure(
            root, context_paths=["docs", ".claude/docs"], project_id=pid, write_root=".claude/docs"
        )

        self.assertTrue(created)
        self.assertEqual(identity["context_paths"], [".claude/docs", "docs", "notes"])
        self.assertEqual(identity["docs_layout"], "gated")

    def test_no_committed_identity_outside_a_repository_or_without_an_id(self):
        root, pid, _committed = self._bound("lookup", "claude")
        plain = self.tmp / "plain"
        plain.mkdir()
        self.assertIsNone(project.committed_identity(plain, pid))
        self.assertIsNone(project.committed_identity(root, None))
        self.assertIsNotNone(project.committed_identity(root, pid))

    def test_a_path_the_registry_does_not_know_never_adopts_the_committed_id(self):
        # A second clone carries the first one's committed file. With no registered id
        # to compare it with, `ensure` mints a new identity and ignores the commit.
        root, pid, _committed = self._bound("origin", "claude")
        clone = self.tmp / "clone"
        subprocess.run(["git", "clone", "-q", str(root), str(clone)], check=True)
        project.project_file(clone).unlink()

        identity, created = project.ensure(clone, project_id=registry.find_by_path(clone)[0])

        self.assertTrue(created)
        self.assertNotEqual(identity["project_id"], pid)
        self.assertNotIn("docs_layout", identity)

    def test_the_leftovers_alone_do_not_make_a_project_a_v2_install(self):
        root, _pid, _committed = self._bound("no-tree", "claude")
        install_dir = root / project.PROJECT_DIR
        (install_dir / project.PROJECT_DIR).mkdir()
        (install_dir / ".gitattributes").write_text("# stray\n", encoding="utf-8")

        found = migrate.detect(root)
        self.assertFalse(found["is_v2"])
        self.assertEqual(found["vendored_files"], [])
        self.assertIn(project.PROJECT_DIR, found["unrecognised"])
        self.assertIn(".gitattributes", found["unrecognised"])
        self.assertEqual(migrate.leftover_trees(root), [])


class BindOverV2Test(StoreTestCase):
    """A bind run straight over a v2 install — the path a user took before `bind` refused it.

    `bind` adopted the old relative links and left the vendored tree in git; `doctor`
    then reported `status: ok`, because its v2 check only ran without `project.json`.
    """

    def setUp(self):
        super().setUp()
        self.install_version("3.0.0", activate=True)

    _git_env = staticmethod(MigrationTest._git_env)
    _legacy_project = MigrationTest._legacy_project
    _install_sh_project = MigrationTest._install_sh_project

    def _bound_over_v2(self):
        """What a bind over v2 left before it was refused: real v2 trees plus a bind.

        Built by binding with the two runtime trees moved aside and putting them back
        afterwards — a bind today refuses to link over them, which is the point.
        """
        root = self._install_sh_project("bound-over-v2")
        install_dir = root / project.PROJECT_DIR
        parked = {}
        for name in bind.RUNTIME_TREES:
            if not (install_dir / name).exists():
                # A v2 install made before ADR-0019 has no `plugins/` tree.
                continue
            parked[name] = install_dir.parent / ("parked-" + name)
            (install_dir / name).rename(parked[name])
        bind.bind(root, provider_names=["claude"], mode="link")
        for name, path in parked.items():
            (install_dir / name).unlink()
            path.rename(install_dir / name)
        return root

    def test_the_bind_command_refuses_a_v2_install_and_points_at_migrate(self):
        root = self._install_sh_project()
        code, out, _ = self.run_cli("--json", "bind", str(root), "--provider", "claude", "--mode", "link")
        self.assertEqual(code, 4)
        payload = json.loads(out)
        self.assertFalse(payload["ok"])
        self.assertIn("devteam migrate", payload["hint"])
        self.assertIsNone(project.load(root) and registry.get(project.load(root)["project_id"]))

    def _pre_root_project(self, name="pre-root"):
        """A pre-v2.1.0 install: the tree under `.claude/`, and the link it committed."""
        root = self.new_project(name)
        legacy = root / ".claude" / "dev-team-agents" / "agents"
        legacy.mkdir(parents=True)
        (legacy / "backend-developer.md").write_text("# agent\n", encoding="utf-8")
        (root / ".claude" / "agents").mkdir()
        os.symlink("../dev-team-agents/agents", str(root / ".claude" / "agents" / "dev-team"))
        return root

    def test_migrate_restores_the_registered_id_when_project_json_is_gone(self):
        root = self._bound_over_v2()
        registered = project.load(root)["project_id"]
        (root / project.PROJECT_DIR / "project.json").unlink()

        preview = migrate.plan(root, provider_names=["claude"], mode="link")
        self.assertEqual(preview["restores_identity"], registered)
        self.assertFalse(any("new project_id" in action for action in preview["actions"]))
        self.assertFalse((root / project.PROJECT_DIR / "project.json").exists())

        result = migrate.apply(root, provider_names=["claude"], mode="link")
        self.assertEqual(result["project_id"], registered)
        self.assertEqual(result["restored_identity"], registered)
        self.assertEqual(list(registry.entries()), [registered])
        self.assertEqual(migrate.leftover_trees(root), [])

    def test_the_bind_command_refuses_a_pre_root_install_in_every_mode_and_writes_nothing(self):
        # Found binding a real project: this shape passed the v2 refusal, collided on
        # its own committed link, and left `project.json` behind.
        for mode in ("link", "vendored"):
            with self.subTest(mode):
                root = self._pre_root_project("pre-root-" + mode)
                code, out, _ = self.run_cli(
                    "--json", "bind", str(root), "--provider", "claude", "--mode", mode
                )
                self.assertEqual(code, 4)
                payload = json.loads(out)
                self.assertIn(".claude/dev-team-agents", payload["error"])
                self.assertIn("devteam migrate", payload["hint"])
                self.assertEqual(payload["details"]["reason"], bind.V2_INSTALL_REASON)
                self.assertFalse((root / project.PROJECT_DIR).exists())

    def test_every_provider_gets_the_v2_reason_for_a_pre_root_install(self):
        # The refusal comes before any provider is touched, so the app's migrate
        # repair is offered whichever provider the bind asked for.
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                root = self._pre_root_project("pre-root-" + provider)
                code, out, _ = self.run_cli(
                    "--json", "bind", str(root), "--provider", provider, "--mode", "link"
                )
                self.assertEqual(code, 4)
                self.assertEqual(json.loads(out)["details"]["reason"], bind.V2_INSTALL_REASON)
                self.assertFalse((root / project.PROJECT_DIR).exists())

    def test_a_first_bind_that_collides_leaves_no_project_json(self):
        # Every destination is checked before the identity is written.
        root = self.new_project("collides")
        (root / ".claude" / "agents").mkdir(parents=True)
        (root / ".claude" / "agents" / "dev-team").write_text("mine\n", encoding="utf-8")
        with self.assertRaises(ConflictError) as caught:
            bind.bind(root, provider_names=["claude"], mode="link")
        self.assertIn("devteam bind", caught.exception.hint)
        self.assertIsNone(project.load(root))
        self.assertFalse((root / project.PROJECT_DIR).exists())
        self.assertEqual((root / ".claude" / "agents" / "dev-team").read_text(encoding="utf-8"), "mine\n")

    def test_the_bind_command_still_accepts_an_explicit_vendored_bind(self):
        root = self._install_sh_project()
        code, _, err = self.run_cli("bind", str(root), "--provider", "claude", "--mode", "vendored")
        self.assertEqual(code, 0, err)

    def test_sync_refuses_a_project_bound_over_v2_and_points_at_migrate(self):
        # The runtime links live where the v2 trees still are. Linking beside them is
        # impossible, and leaving them would run the hooks from the old v2 scripts —
        # so sync refuses with the one command that clears the way.
        root = self._bound_over_v2()
        project_id = project.load(root)["project_id"]
        with self.assertRaises(ConflictError) as caught:
            bind.sync_project(project_id)
        self.assertIn("devteam migrate", caught.exception.hint)
        self.assertEqual(caught.exception.details["reason"], bind.V2_INSTALL_REASON)
        # Nothing of the user's was touched.
        self.assertFalse((root / project.PROJECT_DIR / "scripts").is_symlink())

    def test_upgrade_on_a_registered_project_without_project_json_says_not_bound(self):
        root = self._bound_over_v2()
        (root / project.PROJECT_DIR / "project.json").unlink()
        code, out, _ = self.run_cli("--json", "upgrade", str(root))
        self.assertEqual(code, 2)
        payload = json.loads(out)
        self.assertEqual(payload["details"]["reason"], bind.NOT_BOUND_REASON)
        self.assertIn("registered id", payload["hint"])

    def test_doctor_reports_the_leftover_tree_after_a_bind(self):
        root = self._bound_over_v2()
        report = doctor.run(project_root=root)
        leftover = [f for f in report["findings"] if f["category"] == "project" and f["level"] == "warn"]
        self.assertTrue(leftover, report["findings"])
        self.assertIn("devteam migrate", leftover[0]["hint"])

    def test_doctor_reports_tracked_artifacts_with_the_exact_untrack_command(self):
        root = self._bound_over_v2()
        report = doctor.run(project_root=root)
        tracked = [f for f in report["findings"] if f["category"] == "bind" and "tracked by git" in f["message"]]
        self.assertEqual(len(tracked), 1, report["findings"])
        self.assertIn("git rm -r --cached", tracked[0]["hint"])
        self.assertIn(".claude/agents/dev-team", tracked[0]["hint"])
        # The project's own settings file is merged into, not owned: never untracked.
        self.assertNotIn(".claude/settings.json", tracked[0]["hint"])

    def test_a_vendored_bind_is_neither_a_leftover_nor_a_tracking_problem(self):
        root = self.new_project("vendored-by-choice")
        bind.bind(root, provider_names=["claude"], mode="vendored")
        subprocess.run(["git", "add", "-A"], cwd=str(root), check=True, stdout=subprocess.DEVNULL)
        report = doctor.run(project_root=root)
        messages = [f["message"] for f in report["findings"] if f["level"] != "ok"]
        self.assertFalse(any("v2 vendored install" in m or "tracked by git" in m for m in messages), messages)

    def test_the_trees_of_a_copy_bind_are_its_own_and_nothing_else_is(self):
        # The delegated providers need their real installers, which the fixture tree lacks.
        versions.install_from_tree(REPO_ROOT, version="9.9.9", force=True, make_current=True)
        for provider in providers.ALL_PROVIDERS:
            missing = [tool for tool in DUAL_LAYOUT_TOOLS[provider] if shutil.which(tool) is None]
            if missing:
                self.skipTest("{} needs {}".format(provider, ", ".join(missing)))
            with self.subTest(provider=provider):
                root = self.new_project("copy-by-choice-" + provider)
                bind.bind(root, provider_names=[provider], mode="copy")
                self.assertEqual(migrate.leftover_trees(root), [])
                # A tree a copy bind never writes is still a v2 leftover, and still refuses a bind.
                (root / project.PROJECT_DIR / "agents").mkdir()
                self.assertEqual(migrate.leftover_trees(root), ["agents"])
                code, out, _ = self.run_cli("--json", "bind", str(root), "--mode", "copy", "--no-tools")
                self.assertEqual(code, 4, out)
                self.assertIn("devteam migrate", json.loads(out)["hint"])

    def test_copied_trees_with_no_registration_are_still_reported(self):
        root = self.new_project("unregistered")
        for name in ("scripts", "skills"):
            (root / project.PROJECT_DIR / name).mkdir(parents=True)
        self.assertEqual(sorted(migrate.leftover_trees(root)), ["scripts", "skills"])

    def test_a_clean_link_bind_reports_no_tracked_artifacts(self):
        root = self.new_project("clean")
        bind.bind(root, provider_names=["claude"], mode="link")
        subprocess.run(["git", "add", "-A"], cwd=str(root), check=True, stdout=subprocess.DEVNULL)
        manifest = bind.read_manifest(project.load(root)["project_id"])
        self.assertEqual(bind.tracked_artifacts(root, manifest), [])


def materialize_v2_links(root):
    """Replace every `.claude/` link of a v2 install with a real copy of its target.

    What a tool that copies a project dereferencing links leaves — and what a
    checkout without symlink support produces as text files instead.
    """
    copied = []
    for base in (root / ".claude" / "agents", root / ".claude" / "commands", root / ".claude" / "skills"):
        if not base.is_dir():
            continue
        for child in sorted(base.iterdir()):
            if not child.is_symlink():
                continue
            target = child.resolve()
            child.unlink()
            shutil.copytree(str(target), str(child))
            copied.append(child.relative_to(root).as_posix())
    return copied


class V2CopiesTest(StoreTestCase):
    """A v2 install whose `.claude/` links were materialized as real copies.

    Found migrating a real project: `bind` refused the copies as foreign, and a
    `migrate` that had already quarantined the tree left a project neither command
    could take further.
    """

    def setUp(self):
        super().setUp()
        self.install_version("3.0.0", activate=True)

    _git_env = staticmethod(MigrationTest._git_env)
    _legacy_project = MigrationTest._legacy_project
    _install_sh_project = MigrationTest._install_sh_project

    def _copies_project(self, name="copies"):
        root = self._install_sh_project(name)
        copied = materialize_v2_links(root)
        self.assertIn(".claude/agents/dev-team", copied)
        subprocess.run(["git", "add", "-A"], cwd=str(root), check=True, stdout=subprocess.DEVNULL)
        subprocess.run(
            ["git", "commit", "-qm", "copies"],
            cwd=str(root),
            check=True,
            stdout=subprocess.DEVNULL,
            env=self._git_env(),
        )
        return root, copied

    def _interrupted(self, name="interrupted"):
        """What a migrate that quarantined the tree and then had its bind refused left."""
        root, copied = self._copies_project(name)
        project_id = project.load(root)["project_id"]
        for found in migrate.detect(root)["vendored_trees"]:
            quarantine.move(root / project.PROJECT_DIR / found, project_id, group="v2-install")
        self.assertFalse(migrate.detect(root)["is_v2"])
        return root, copied

    def test_v2_copy_recognises_copies_and_link_files_but_not_project_content(self):
        root, _ = self._copies_project()
        version_dir = versions.require(versions.resolve(None))
        self.assertTrue(bind.v2_copy(".claude/agents/dev-team", root / ".claude/agents/dev-team", version_dir, root))
        self.assertTrue(
            bind.v2_copy(".claude/skills/unit", root / ".claude/skills/unit", version_dir, root)
        )
        link_file = root / ".claude" / "commands" / "devteam"
        shutil.rmtree(str(link_file))
        link_file.write_text("../../.dev-team-agents/commands", encoding="utf-8")
        self.assertTrue(bind.v2_copy(".claude/commands/devteam", link_file, version_dir, root))

        own = root / ".claude" / "agents" / "dev-team"
        (own / "notes.txt").write_text("mine\n", encoding="utf-8")
        self.assertFalse(bind.v2_copy(".claude/agents/dev-team", own, version_dir, root))
        skill = root / ".claude" / "skills" / "unit" / "SKILL.md"
        skill.write_text("---\nname: something-else\n---\n", encoding="utf-8")
        self.assertFalse(bind.v2_copy(".claude/skills/unit", skill.parent, version_dir, root))

    def test_v2_copy_recognises_a_skill_under_a_name_it_shipped_under(self):
        # v2.17.1 shipped `shadcn` as `name: shadcn-ui`; its copy was refused as foreign.
        root, _ = self._copies_project()
        version_dir = versions.require(versions.resolve(None))
        skill = root / ".claude" / "skills" / "unit"
        (skill / "SKILL.md").write_text("---\nname: unit-old\n---\n", encoding="utf-8")
        with mock.patch.dict(bind.V2_SKILL_NAME_ALIASES, {"unit": ("unit-old",)}):
            self.assertTrue(bind.v2_copy(".claude/skills/unit", skill, version_dir, root))
            # The `.claude/` copies are quarantined whichever providers the migrate binds;
            # the delegated providers' own renders are covered by their installer tests.
            with mock.patch.object(bind, "v2_delegated_copies", return_value=[]):
                for provider in providers.ALL_PROVIDERS:
                    with self.subTest(provider=provider):
                        preview = migrate.plan(root, provider_names=[provider], mode="link")
                        self.assertIn(".claude/skills/unit", preview["v2_copies"])
        (skill / "SKILL.md").write_text("---\nname: unit-other\n---\n", encoding="utf-8")
        with mock.patch.dict(bind.V2_SKILL_NAME_ALIASES, {"unit": ("unit-old",)}):
            self.assertFalse(bind.v2_copy(".claude/skills/unit", skill, version_dir, root))

    def test_a_shadcn_copy_under_its_v2_name_is_a_v2_copy(self):
        root, _ = self._copies_project()
        version_dir = versions.require(versions.resolve(None))
        skill = root / ".claude" / "skills" / "shadcn"
        skill.mkdir(parents=True, exist_ok=True)
        (skill / "SKILL.md").write_text("---\nname: shadcn-ui\n---\n", encoding="utf-8")
        self.assertTrue(bind.v2_copy(".claude/skills/shadcn", skill, version_dir, root))

    def test_every_v2_skill_name_alias_names_a_framework_skill(self):
        skills = {path.parent.name for path in (REPO_ROOT / "skills").glob("*/*/SKILL.md")}
        for directory, aliases in bind.V2_SKILL_NAME_ALIASES.items():
            self.assertIn(directory, skills)
            self.assertFalse((REPO_ROOT / "skills" / "third-party" / directory).exists())
            for alias in aliases:
                # An alias that is a current skill's name would claim that skill's copy.
                self.assertNotIn(alias, skills)

    def test_bind_refuses_copies_with_the_v2_reason_and_writes_nothing(self):
        root, copied = self._interrupted()
        before = (root / project.PROJECT_DIR / "project.json").read_text(encoding="utf-8")
        code, out, _ = self.run_cli("--json", "bind", str(root), "--provider", "claude", "--mode", "link")
        self.assertEqual(code, 4)
        payload = json.loads(out)
        self.assertEqual(payload["details"]["reason"], bind.V2_INSTALL_REASON)
        self.assertIn("devteam migrate", payload["hint"])
        self.assertEqual((root / project.PROJECT_DIR / "project.json").read_text(encoding="utf-8"), before)
        for rel in copied:
            self.assertFalse((root / rel).is_symlink(), rel)

    def test_migrate_quarantines_the_copies_with_the_tree_and_binds(self):
        root, copied = self._copies_project()
        preview = migrate.plan(root, provider_names=["claude"], mode="link")
        self.assertEqual(sorted(preview["v2_copies"]), sorted(copied))
        self.assertTrue(set(copied) <= set(preview["git_tracked"]))

        result = migrate.apply(root, provider_names=["claude"], mode="link")
        moved = {item["from"] for item in result["quarantined"]}
        self.assertTrue(set(copied) <= moved)
        self.assertIn("{}/agents".format(project.PROJECT_DIR), moved)
        for rel in copied:
            self.assertTrue((root / rel).is_symlink(), rel)
        agents = Path(result["quarantine_dir"]) / "claude" / "agents" / "dev-team" / "backend-developer.md"
        self.assertTrue(agents.is_file())
        self.assertEqual(migrate.leftover_trees(root), [])

    def test_migrate_finishes_an_interrupted_migration_and_keeps_the_identity(self):
        root, copied = self._interrupted()
        project_id = project.load(root)["project_id"]
        preview = migrate.plan(root, provider_names=["claude"], mode="link")
        self.assertTrue(preview["adopts_identity"])
        self.assertEqual(sorted(preview["v2_copies"]), sorted(copied))

        result = migrate.apply(root, provider_names=["claude"], mode="link")
        self.assertEqual(result["project_id"], project_id)
        for rel in copied:
            self.assertTrue((root / rel).is_symlink(), rel)

    def test_a_refused_bind_moves_nothing(self):
        root, copied = self._copies_project("refused")
        # A project-owned directory at a framework path: still foreign, still refused.
        own = root / ".claude" / "skills" / "project-context"
        shutil.rmtree(str(own))
        own.mkdir()
        (own / "SKILL.md").write_text("---\nname: mine\n---\n", encoding="utf-8")
        identity = (root / project.PROJECT_DIR / "project.json").read_text(encoding="utf-8")

        with self.assertRaises(ConflictError):
            migrate.apply(root, provider_names=["claude"], mode="link")
        self.assertEqual(migrate.detect(root)["vendored_trees"], migrate.plan(root)["detected"]["vendored_trees"])
        self.assertTrue((root / project.PROJECT_DIR / "agents").is_dir())
        self.assertFalse((root / project.PROJECT_DIR / "agents").is_symlink())
        for rel in copied:
            if rel != ".claude/skills/project-context":
                self.assertTrue((root / rel).exists() and not (root / rel).is_symlink(), rel)
        self.assertEqual((root / project.PROJECT_DIR / "project.json").read_text(encoding="utf-8"), identity)
        self.assertEqual(list(registry.entries()), [])


class DoctorTest(StoreTestCase):
    def test_reports_an_empty_store_as_a_failure(self):
        report = doctor.run(project_root=None)
        self.assertEqual(report["status"], "fail")
        self.assertTrue(any(f["category"] == "store" for f in report["findings"]))

    def test_healthy_bind_reports_ok(self):
        self.install_version("3.0.0", activate=True)
        root = self.new_project()
        bind.bind(root, provider_names=["claude"])
        report = doctor.run(project_root=root)
        self.assertEqual(report["status"], "ok")

    def test_a_project_run_stamps_last_health_check(self):
        # ADR-0078: the app's Health check button runs `doctor <path>`, and this stamp is what
        # stops `health_check.never`. The stamp reads no provider: the same record, under every
        # provider's hooks. Whatever the hooks keep in state.json stays.
        import datetime

        self.install_version("3.0.0", activate=True)
        root = self.new_project()
        project_id = bind.bind(root, provider_names=["claude"])["project_id"]
        state_file = project.state_dir(root, project_id) / "state.json"
        state_file.parent.mkdir(parents=True, exist_ok=True)
        state_file.write_text(json.dumps({"session_id": "s1"}), encoding="utf-8")
        doctor.run(project_root=root)
        state = json.loads(state_file.read_text(encoding="utf-8"))
        self.assertEqual(state["last_health_check"], datetime.date.today().isoformat())
        self.assertEqual(state["session_id"], "s1")

    def test_a_store_only_run_stamps_no_project(self):
        self.install_version("3.0.0", activate=True)
        root = self.new_project()
        project_id = bind.bind(root, provider_names=["claude"])["project_id"]
        state_file = project.state_dir(root, project_id) / "state.json"
        doctor.run(project_root=None)
        state = jsonio.read_json(state_file, default={}) or {}
        self.assertNotIn("last_health_check", state)

    def test_a_malformed_state_file_is_left_alone_and_the_run_still_reports(self):
        self.install_version("3.0.0", activate=True)
        root = self.new_project()
        project_id = bind.bind(root, provider_names=["claude"])["project_id"]
        state_file = project.state_dir(root, project_id) / "state.json"
        state_file.parent.mkdir(parents=True, exist_ok=True)
        state_file.write_text("{not json", encoding="utf-8")
        report = doctor.run(project_root=root)
        self.assertIn(report["status"], ("ok", "warn"))
        self.assertEqual(state_file.read_text(encoding="utf-8"), "{not json")

    def test_a_held_lock_skips_the_stamp_and_the_run_still_reports(self):
        self.install_version("3.0.0", activate=True)
        root = self.new_project()
        project_id = bind.bind(root, provider_names=["claude"])["project_id"]
        state_file = project.state_dir(root, project_id) / "state.json"
        with mock.patch.object(doctor, "store_lock", side_effect=ConflictError("held")):
            report = doctor.run(project_root=root)
        self.assertIn(report["status"], ("ok", "warn"))
        state = jsonio.read_json(state_file, default={}) or {}
        self.assertNotIn("last_health_check", state)

    def test_a_second_run_the_same_day_does_not_rewrite_the_file(self):
        self.install_version("3.0.0", activate=True)
        root = self.new_project()
        bind.bind(root, provider_names=["claude"])
        doctor.record_health_check(root)
        with mock.patch.object(doctor.jsonio, "write_json_atomic") as write:
            doctor.record_health_check(root)
        write.assert_not_called()

    def test_a_hostile_pin_in_the_registry_is_a_finding_not_an_abort(self):
        self.install_version("3.0.0", activate=True)
        root = self.new_project()
        project_id = bind.bind(root, provider_names=["claude"])["project_id"]
        registry.set_pin(project_id, "../../elsewhere")
        report = doctor.run(project_root=root)
        self.assertEqual(report["status"], "fail")
        self.assertTrue(any(f["category"] == "bind" for f in report["findings"]))

    def test_the_hook_finding_counts_every_registered_dispatcher(self):
        from devteam import hooks

        self.install_version("3.0.0", activate=True)
        root = self.new_project()
        bind.bind(root, provider_names=["claude"])
        report = doctor.run(project_root=root)
        message = [f["message"] for f in report["findings"] if f["category"] == "hooks"][0]
        self.assertTrue(message.startswith("{} dispatchers".format(len(hooks.EVENTS))), message)

    def test_missing_artifacts_are_a_warning_pointing_at_sync(self):
        self.install_version("3.0.0", activate=True)
        root = self.new_project()
        bind.bind(root, provider_names=["claude"])
        shutil.rmtree(str(root / ".claude" / "agents" / "dev-team"), ignore_errors=True)
        (root / ".claude" / "agents" / "dev-team").unlink(missing_ok=True)
        report = doctor.run(project_root=root)
        self.assertEqual(report["status"], "warn")
        self.assertTrue(any("sync" in (f.get("hint") or "") for f in report["findings"]))

    def test_a_moved_project_is_reconciled_by_identity(self):
        self.install_version("3.0.0", activate=True)
        root = self.new_project("before-move")
        result = bind.bind(root, provider_names=["claude"])
        moved = self.tmp / "after-move"
        shutil.move(str(root), str(moved))

        report = doctor.run(project_root=moved)
        self.assertTrue(any(a["action"] == "relocated" for a in report["actions"]))
        self.assertEqual(registry.get(result["project_id"])["path"], str(moved.resolve()))
        self.assertEqual(len(registry.entries()), 1)

    def test_the_same_identity_at_two_live_paths_is_reported_not_merged(self):
        self.install_version("3.0.0", activate=True)
        original = self.new_project("origin")
        result = bind.bind(original, provider_names=["claude"])
        fork = self.tmp / "fork"
        shutil.copytree(str(original), str(fork), symlinks=True)

        report = doctor.run(project_root=fork)
        self.assertEqual(report["status"], "fail")
        collision = [f for f in report["findings"] if f["category"] == "identity"]
        self.assertTrue(collision)
        self.assertIn("two paths", collision[0]["message"])
        # Nothing was merged or re-pointed.
        self.assertEqual(registry.get(result["project_id"])["path"], str(original.resolve()))

    def test_reassign_identity_resolves_the_fork_case(self):
        self.install_version("3.0.0", activate=True)
        original = self.new_project("origin")
        bind.bind(original, provider_names=["claude"])
        fork = self.tmp / "fork"
        shutil.copytree(str(original), str(fork), symlinks=True)

        before = project.load(fork)["project_id"]
        doctor.run(project_root=fork, reassign_identity=True)
        after = project.load(fork)["project_id"]
        self.assertNotEqual(before, after)
        bind.bind(fork, provider_names=["claude"])
        self.assertEqual(len(registry.entries()), 2)

    def test_stale_pointer_to_an_uninstalled_version_is_a_failure(self):
        self.install_version("3.0.0", activate=True)
        shutil.rmtree(str(versions.version_dir("3.0.0")))
        report = doctor.run(project_root=None)
        self.assertEqual(report["status"], "fail")

    def _project_findings(self, root):
        report = doctor.run(project_root=root)
        return [f for f in report["findings"] if f["category"] == "project"]

    def test_an_unbound_v2_vendored_install_points_at_migrate(self):
        # No `devteam bind` was ever run here — just the vendored tree a v2
        # install leaves under `.dev-team-agents/`, same as `migrate.detect`
        # itself recognises. `devteam bind` cannot fold this in; only
        # `devteam migrate` knows to quarantine it instead of clobbering it.
        root = self.new_project("vendored")
        install_dir = root / project.PROJECT_DIR
        (install_dir / "agents").mkdir(parents=True)
        (install_dir / "agents" / "backend-developer.md").write_text(
            "# agent\n", encoding="utf-8"
        )
        findings = self._project_findings(root)
        self.assertTrue(findings)
        self.assertIn("devteam migrate", findings[0]["hint"])

    def test_a_pre_root_install_points_at_migrate(self):
        # The shape `scripts/migrate-to-root.sh` targets: the framework still
        # sitting at `.claude/dev-team-agents/` instead of the project root.
        root = self.new_project("prerooted")
        (root / ".claude" / "dev-team-agents").mkdir(parents=True)
        findings = self._project_findings(root)
        self.assertTrue(findings)
        self.assertIn("devteam migrate", findings[0]["hint"])

    def test_an_unbound_pre_root_install_names_its_own_directory(self):
        root = self.new_project("prerooted-named")
        (root / ".claude" / "dev-team-agents" / "agents").mkdir(parents=True)
        message = next(f["message"] for f in self._project_findings(root) if "devteam migrate" in f["hint"])
        self.assertIn(".claude/dev-team-agents", message)
        self.assertNotIn("beside it", message)

    def test_an_unbound_pre_root_install_names_the_root_tree_beside_it(self):
        root = self.new_project("prerooted-both")
        (root / ".claude" / "dev-team-agents" / "agents").mkdir(parents=True)
        (root / project.PROJECT_DIR / "scripts").mkdir(parents=True)
        finding = next(f for f in self._project_findings(root) if "devteam migrate" in f["hint"])
        self.assertIn(".claude/dev-team-agents", finding["message"])
        self.assertIn("scripts under .dev-team-agents/", finding["message"])
        self.assertIn("devteam migrate", finding["hint"])

    def _bound_with(self, name, mode="link"):
        self.install_version("3.0.0", activate=True)
        root = self.new_project(name)
        bind.bind(root, provider_names=["claude"], mode=mode)
        return root

    def _leftover_findings(self, root):
        return [
            f for f in doctor.run(project_root=root)["findings"]
            if f["level"] != "ok" and "still here" in f["message"]
        ]

    def test_a_bound_project_reports_a_leftover_pre_root_install(self):
        root = self._bound_with("bound-preroot")
        (root / ".claude" / "dev-team-agents" / "workflows").mkdir(parents=True)
        leftover = self._leftover_findings(root)
        self.assertEqual(len(leftover), 1)
        self.assertIn("workflows under .claude/dev-team-agents/", leftover[0]["message"])

    def test_a_bound_project_reports_a_pre_root_install_and_the_root_tree_beside_it(self):
        root = self._bound_with("bound-both", mode="link")
        (root / ".claude" / "dev-team-agents" / "agents").mkdir(parents=True)
        (root / project.PROJECT_DIR / "VERSION").write_text("2.27.3\n", encoding="utf-8")
        (root / project.PROJECT_DIR / "commands").mkdir()
        message = self._leftover_findings(root)[0]["message"]
        self.assertIn("agents under .claude/dev-team-agents/", message)
        self.assertIn("commands, VERSION under .dev-team-agents/", message)

    def test_a_copy_bind_beside_a_stale_pre_root_reports_only_the_pre_root(self):
        # A copy bind writes real `scripts/` and `templates/` at the root: its own, not v2.
        root = self._bound_with("bound-copy", mode="copy")
        (root / ".claude" / "dev-team-agents" / "agents").mkdir(parents=True)
        message = self._leftover_findings(root)[0]["message"]
        self.assertIn(".claude/dev-team-agents/", message)
        self.assertNotIn("under .dev-team-agents/", message)

    def test_a_bound_project_with_only_pre_root_memory_is_not_reported(self):
        root = self._bound_with("bound-preroot-memory")
        (root / ".claude" / "dev-team-agents" / "user-data").mkdir(parents=True)
        self.assertEqual(self._leftover_findings(root), [])

    @unittest.skipIf(os.name == "nt", "Windows file names cannot hold control characters or newlines")
    def test_leftover_names_are_made_printable_and_capped(self):
        root = self._bound_with("bound-hostile-names")
        legacy = root / ".claude" / "dev-team-agents"
        legacy.mkdir(parents=True)
        (legacy / "\x1b[31mred\nfake").mkdir()
        for index in range(12):
            (legacy / "tree{:02d}".format(index)).mkdir()
        message = self._leftover_findings(root)[0]["message"]
        self.assertNotIn("\x1b", message)
        self.assertNotIn("\n", message)
        self.assertIn("and 5 more", message)

    def test_a_symlinked_pre_root_directory_is_not_listed(self):
        root = self._bound_with("bound-preroot-symlink")
        outside = self.tmp / "outside-preroot"
        (outside / "secret-name").mkdir(parents=True)
        os.symlink(str(outside), str(root / ".claude" / "dev-team-agents"))
        message = self._leftover_findings(root)[0]["message"]
        self.assertIn("a symlink, not inspected", message)
        self.assertNotIn("secret-name", message)

    def test_a_pre_root_directory_reached_through_a_symlinked_claude_is_not_listed(self):
        root = self.new_project("claude-symlink")
        outside = self.tmp / "outside-claude"
        (outside / "dev-team-agents" / "secret-name").mkdir(parents=True)
        os.symlink(str(outside), str(root / ".claude"))
        installs = migrate.leftover_installs(root)
        self.assertEqual(installs[0]["note"], "a symlink, not inspected")
        self.assertNotIn("secret-name", migrate.describe_installs(installs))

    @unittest.skipIf(os.name == "nt" or (hasattr(os, "geteuid") and os.geteuid() == 0), "needs POSIX permissions")
    def test_an_unreadable_pre_root_install_is_a_finding_not_an_abort(self):
        root = self.new_project("unreadable-preroot")
        legacy = root / ".claude" / "dev-team-agents"
        legacy.mkdir(parents=True)
        legacy.chmod(0)
        self.addCleanup(legacy.chmod, 0o755)
        message = self._project_findings(root)[0]["message"]
        self.assertIn("not readable", message)

    def test_a_bound_project_with_an_empty_pre_root_directory_is_not_reported(self):
        root = self._bound_with("bound-preroot-empty")
        (root / ".claude" / "dev-team-agents").mkdir(parents=True)
        self.assertEqual(self._leftover_findings(root), [])

    def test_a_vendored_bind_beside_a_stale_pre_root_reports_only_the_pre_root(self):
        # Meaningful because a vendored bind really writes real trees at the root.
        root = self._bound_with("bound-vendored", mode="vendored")
        (root / ".claude" / "dev-team-agents" / "agents").mkdir(parents=True)
        leftover = self._leftover_findings(root)
        self.assertEqual(len(leftover), 1)
        self.assertIn(".claude/dev-team-agents/", leftover[0]["message"])
        self.assertNotIn("under .dev-team-agents/", leftover[0]["message"])

    def test_a_directory_with_no_legacy_shape_still_gets_the_bind_hint(self):
        root = self.new_project("fresh")
        findings = self._project_findings(root)
        self.assertTrue(findings)
        self.assertIn("devteam bind", findings[0]["hint"])


if __name__ == "__main__":
    unittest.main()
