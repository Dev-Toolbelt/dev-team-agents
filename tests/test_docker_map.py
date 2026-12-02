"""`devteam docker map`, the compose-file mapping and subfolder attribution (ADR-0085).

Same fake engine as `test_docker_cli`: a Python `docker` first on PATH answers the read formats and logs
every argv, so a test asserts what would have been run, never what a mock was told to return.
"""

from __future__ import annotations

import json
import os
import unittest
from pathlib import Path

from devteam_support import make_git_project

import test_docker_cli as base
from devteam import compat, docker, project
from devteam.errors import EnvError

ctr, real = base.ctr, base.real


def read_project(root):
    return json.loads(project.project_file(root).read_text(encoding="utf-8"))


class MapCase(base.DockerCliCase):
    def mapped(self, *files, root=None, expect=0, apply=True, clear=False):
        argv = ["docker", "map"] + (["--apply"] if apply else [])
        argv += ["--path", str(root or self.app)]
        for f in files:
            argv += ["--file", f]
        argv += ["--clear"] if clear else []
        code, body = self.cli(*argv, "--json")
        self.assertEqual(code, expect, body)
        return body

    def infra(self, root=None, name="compose.yaml", folder="infra", text="services: {}\n"):
        target = Path(root or self.app) / folder
        target.mkdir(exist_ok=True)
        (target / name).write_text(text, encoding="utf-8")
        return "{}/{}".format(folder, name)

    def project_body(self, root=None):
        code, body = self.cli("docker", "project", "--path", str(root or self.app), "--json")
        self.assertEqual(code, 0, body)
        return body

    def refused(self, reason, *files, **kw):
        body = self.mapped(*files, expect=2, **kw)
        self.assertEqual(body["details"]["reason"], reason)
        return body


class MapWriteTest(MapCase):
    def test_apply_writes_only_the_key_and_keeps_every_other_one(self):
        # Arrange
        rel = self.infra()
        before = read_project(self.app)
        before["docker"] = {"other": 1}
        before["custom"] = {"keep": True}
        project.project_file(self.app).write_text(json.dumps(before), encoding="utf-8")
        # Act
        body = self.mapped(rel)
        # Assert
        after = read_project(self.app)
        self.assertEqual(after["docker"], {"other": 1, "compose_files": [rel]})
        self.assertEqual({k: v for k, v in after.items() if k != "docker"}, {k: v for k, v in before.items() if k != "docker"})
        self.assertEqual((body["applied"], body["cleared"], body["committed"], body["files_source"]),
                         (True, False, False, "mapped"))
        self.assertEqual(body["mapped_files"], [rel])
        self.assertEqual(body["config_files"], [str(self.app / rel)])
        self.assertEqual(self.writes(), [])

    def test_clear_removes_only_the_key(self):
        # Arrange
        rel = self.infra()
        data = read_project(self.app)
        data["docker"] = {"other": 1, "compose_files": [rel]}
        project.project_file(self.app).write_text(json.dumps(data), encoding="utf-8")
        # Act
        body = self.mapped(clear=True)
        # Assert
        self.assertEqual(read_project(self.app)["docker"], {"other": 1})
        self.assertEqual((body["cleared"], body["files_source"], body["mapped_files"]), (True, "none", []))

    def test_clearing_the_only_key_drops_the_empty_block(self):
        # Arrange
        self.mapped(self.infra())
        # Act
        self.mapped(clear=True)
        # Assert
        self.assertNotIn("docker", read_project(self.app))

    def test_several_files_keep_their_order(self):
        # Arrange
        first, second = self.infra(), self.infra(name="compose.dev.yml")
        # Act
        self.mapped(first, second)
        # Assert
        self.assertEqual(read_project(self.app)["docker"]["compose_files"], [first, second])

    def test_an_older_reader_ignores_the_key(self):
        # Arrange
        self.mapped(self.infra())
        data = read_project(self.app)
        # Act
        # Assert
        project.validate(data)
        for junk in (5, ["a"], {"compose_files": "not-a-list"}, {"compose_files": [1, None]}):
            with self.subTest(junk=junk):
                project.validate(dict(data, docker=junk))
        self.assertEqual(project.load(self.app)["docker"]["compose_files"], ["infra/compose.yaml"])


class MapStackRunningTest(MapCase):
    def running(self):
        self.compose_file(self.app)
        self.save(containers=[ctr("web", "app", self.app)])

    def test_changing_the_files_is_refused_while_this_checkouts_stack_runs_and_nothing_is_written(self):  # [spec:docker-integration#S98]
        # Arrange
        self.running()
        rel = self.infra()
        before = read_project(self.app)
        # Act
        body = self.mapped(rel, expect=4)
        # Assert
        self.assertEqual((body["details"]["reason"], body["details"]["projects"]), ("stack_running", ["app"]))
        self.assertIn("devteam docker down", body["hint"])
        self.assertEqual(read_project(self.app), before)

    def test_clearing_is_refused_the_same_way_when_it_would_change_the_files(self):  # [spec:docker-integration#S98]
        # Arrange
        self.compose_file(self.app)
        rel = self.infra()
        self.mapped(rel)
        self.save(containers=[ctr("web", "app", self.app, config_files=str(self.app / rel))])
        # Act
        body = self.mapped(clear=True, expect=4)
        # Assert
        self.assertEqual(body["details"]["reason"], "stack_running")
        self.assertEqual(read_project(self.app)["docker"]["compose_files"], [rel])

    def test_a_mapping_that_changes_nothing_is_written_even_while_the_stack_runs(self):  # [spec:docker-integration#S98]
        # Arrange
        self.compose_file(self.app)
        self.save(containers=[ctr("web", "app", self.app)])
        # Act
        body = self.mapped("compose.yaml")
        # Assert
        self.assertEqual(body["stack_check"], "checked")

    def test_a_worktree_stack_or_a_stopped_stack_does_not_block_the_write(self):  # [spec:docker-integration#S98]
        # Arrange
        self.compose_file(self.app)
        wt = self.worktree()
        rel = self.infra()
        self.save(containers=[ctr("w", "app-wt-feat", wt), ctr("web", "app", self.app, state="exited")])
        # Act
        body = self.mapped(rel)
        # Assert
        self.assertEqual((body["stack_check"], body["mapped_files"]), ("checked", [rel]))

    def test_an_engine_that_answers_but_cannot_list_containers_skips_the_check(self):  # [spec:docker-integration#S98]
        # Arrange
        self.running()
        self.save(ps_fail=True)
        rel = self.infra()
        # Act
        body = self.mapped(rel)
        # Assert
        self.assertEqual(body["stack_check"], "skipped")
        self.assertEqual(read_project(self.app)["docker"]["compose_files"], [rel])

    def test_without_an_engine_the_write_goes_ahead_and_says_the_check_was_skipped(self):  # [spec:docker-integration#S98]
        # Arrange
        self.running()
        self.save(mode="down")
        rel = self.infra()
        # Act
        body = self.mapped(rel)
        # Assert
        self.assertEqual(body["stack_check"], "skipped")
        self.assertEqual(read_project(self.app)["docker"]["compose_files"], [rel])


class RootFileIgnoredRiskTest(MapCase):
    def preview_risks(self):
        code, body = self.cli("docker", "up", "--path", str(self.app), "--json")
        self.assertEqual(code, 0, body)
        return [r for r in body["risks"] if r["flag"] == "root_file_ignored"]

    def test_the_preview_says_when_a_mapping_makes_the_root_file_unused(self):  # [spec:docker-integration#S101]
        # Arrange
        rel = self.infra()
        self.compose_file(self.app)
        self.mapped(rel)
        # Act
        (risk,) = self.preview_risks()
        # Assert
        self.assertEqual(risk, {"service": None, "flag": "root_file_ignored",
                                "detail": "project.json maps {}; compose.yaml at the root is not used".format(rel)})

    def test_no_risk_without_a_root_file_or_without_a_mapping(self):  # [spec:docker-integration#S101]
        # Arrange
        rel = self.infra()
        self.mapped(rel)
        # Act
        without_root = self.preview_risks()
        self.mapped(clear=True)
        self.compose_file(self.app)
        without_mapping = self.preview_risks()
        # Assert
        self.assertEqual((without_root, without_mapping), ([], []))


class MapRefusalTest(MapCase):
    def test_exit_2_reasons(self):
        # Arrange
        rel = self.infra()
        project_path = str(self.app)
        cases = [
            ("apply_required", ["docker", "map", "--path", project_path, "--file", rel]),
            ("non_canonical", ["docker", "map", "--path", project_path, "--apply", "--file", rel]),
            ("non_canonical", ["--json", "docker", "map", "--apply", "--path", project_path, "--file", rel]),
            ("file_or_clear", ["docker", "map", "--apply", "--path", project_path]),
            ("file_or_clear", ["docker", "map", "--apply", "--path", project_path, "--file", rel, "--clear"]),
            ("invalid_mapping", ["docker", "map", "--apply", "--path", project_path, "--file", "infra/missing.yaml"]),
        ]
        for reason, argv in cases:
            with self.subTest(reason=reason, argv=argv):
                # Act
                code, body = self.cli(*argv, "--json")
                # Assert
                self.assertEqual((code, body["details"]["reason"]), (2, reason))
        self.assertNotIn("docker", read_project(self.app))

    def test_abbreviated_apply_is_rejected_by_the_parser(self):
        code, _out, _err = self.run_cli("docker", "map", "--app", "--path", str(self.app), "--file", self.infra(), "--json")
        self.assertEqual(code, 2)
        self.assertNotIn("docker", read_project(self.app))

    def test_paths_that_escape_or_are_not_compose_files_are_rejected_and_nothing_is_written(self):
        # Arrange
        outside = self.tmp / "outside"
        outside.mkdir()
        (outside / "evil.yml").write_text("services: {}\n", encoding="utf-8")
        (self.app / "infra").mkdir(exist_ok=True)
        escaped = self.app / "infra" / "link.yml"
        try:
            escaped.symlink_to(outside / "evil.yml")
        except (OSError, NotImplementedError):
            escaped = None
        (self.app / "infra" / "notes.txt").write_text("services: {}\n", encoding="utf-8")
        (self.app / "infra" / "dir.yml").mkdir(exist_ok=True)
        cases = [
            "/etc/compose.yml", str(outside / "evil.yml"), "C:\\work\\compose.yml", "C:/work/compose.yml",
            "\\\\server\\share\\compose.yml", "~/compose.yml", "../outside/evil.yml", "infra/../../outside/evil.yml",
            "infra/missing.yml", "infra/notes.txt", "infra/dir.yml", "infra\\compose.yml", "",
        ]
        if escaped is not None:
            cases.append("infra/link.yml")
        for rel in cases:
            with self.subTest(file=rel):
                # Act
                body = self.mapped(rel, expect=2)
                # Assert
                self.assertEqual(body["details"]["reason"], "invalid_mapping")
        self.assertNotIn("docker", read_project(self.app))

    def test_duplicates_and_too_many_files_are_rejected(self):
        # Arrange
        names = [self.infra(name="c{}.yml".format(i)) for i in range(project.MAX_COMPOSE_FILES + 1)]
        # Act
        # Assert
        self.refused("invalid_mapping", names[0], "./" + names[0])
        self.refused("invalid_mapping", *names)

    def test_a_directory_that_is_not_bound_is_refused(self):
        free = make_git_project(self.tmp / "free" / "thing", name="thing")
        body = self.mapped("compose.yaml", root=free, expect=3)
        self.assertEqual(body["details"]["reason"], "not_bound")


class FilesSourceTest(MapCase):
    def test_none(self):
        # Act
        body = self.project_body()
        # Assert
        self.assertEqual((body["files_source"], body["mapped_files"], body["mapping_error"], body["has_compose"]),
                         ("none", [], None, False))

    def test_root(self):
        # Arrange
        self.compose_file(self.app)
        # Act
        body = self.project_body()
        # Assert
        self.assertEqual((body["files_source"], body["mapped_files"], body["candidates"]), ("root", [], ["compose.yaml"]))
        self.assertEqual(body["config_files"], [str(self.app / "compose.yaml")])
        self.assertEqual((body["files_in_use"], body["root_file"]), (["compose.yaml"], "compose.yaml"))

    def test_mapped(self):
        # Arrange
        rel = self.infra()
        self.mapped(rel)
        # Act
        body = self.project_body()
        # Assert
        self.assertEqual((body["files_source"], body["mapped_files"], body["has_compose"]), ("mapped", [rel], True))
        self.assertEqual(body["config_files"], [str(self.app / rel)])
        self.assertEqual((body["files_in_use"], body["root_file"], body["candidates"]), ([rel], None, [rel]))

    def test_invalid_reports_the_error_and_never_falls_back(self):
        # Arrange
        self.infra()
        data = read_project(self.app)
        data["docker"] = {"compose_files": ["../escape.yml", "infra/compose.yaml"]}
        project.project_file(self.app).write_text(json.dumps(data), encoding="utf-8")
        # Act
        body = self.project_body()
        # Assert
        self.assertEqual((body["files_source"], body["has_compose"], body["config_files"]), ("invalid", False, None))
        self.assertIn("inside the project", body["mapping_error"])
        self.assertEqual(body["mapped_files"], ["../escape.yml", "infra/compose.yaml"])
        self.assertEqual(body["candidates"], ["infra/compose.yaml"])

    def test_an_invalid_mapping_of_the_wrong_type_is_reported_not_raised(self):
        # Arrange
        data = read_project(self.app)
        data["docker"] = {"compose_files": "infra/compose.yaml"}
        project.project_file(self.app).write_text(json.dumps(data), encoding="utf-8")
        # Act
        body = self.project_body()
        # Assert
        self.assertEqual((body["files_source"], body["mapped_files"]), ("invalid", []))

    def test_discovery_files_uses_the_mapping_then_the_root_override_and_the_worktree_file(self):
        # Arrange
        rel = self.infra()
        self.mapped(rel)
        root = str(self.app)
        (self.app / "docker-compose.override.yml").write_text("services: {}\n", encoding="utf-8")
        (self.app / "docker-compose.worktree.yml").write_text("services: {}\n", encoding="utf-8")
        # Act
        plain = docker.discovery_files(root)
        isolated = docker.discovery_files(root, isolated=True)
        # Assert
        self.assertEqual(plain, [str(self.app / rel), str(self.app / "docker-compose.override.yml")])
        self.assertEqual(isolated, plain + [str(self.app / "docker-compose.worktree.yml")])

    def test_a_mapping_wins_over_the_root_file_and_an_invalid_mapping_never_falls_back(self):  # [spec:docker-integration#S97]
        # Arrange
        rel = self.infra()
        self.mapped(rel)
        self.compose_file(self.app)
        # Act
        found = docker.discover(str(self.app))
        body = self.project_body()
        # Assert
        self.assertEqual((found["source"], found["files"]), ("mapped", [str(self.app / rel)]))
        self.assertEqual((body["files_source"], body["files_in_use"], body["root_file"]), ("mapped", [rel], "compose.yaml"))
        data = read_project(self.app)
        data["docker"] = {"compose_files": ["nope.yml"]}
        project.project_file(self.app).write_text(json.dumps(data), encoding="utf-8")
        self.assertEqual(docker.discovery_files(str(self.app)), [])
        self.assertEqual(docker.discover(str(self.app))["source"], "invalid")
        self.assertEqual(self.project_body()["files_in_use"], [])

    def test_clearing_the_mapping_returns_to_the_root_file(self):  # [spec:docker-integration#S97]
        # Arrange
        self.mapped(self.infra())
        self.compose_file(self.app)
        # Act
        self.mapped(clear=True)
        # Assert
        self.assertEqual(docker.discovery_files(str(self.app)), [str(self.app / "compose.yaml")])


class CandidateTest(MapCase):
    def test_root_files_come_first_and_are_listed_even_when_a_file_is_in_use(self):  # [spec:docker-integration#S99]
        # Arrange
        self.compose_file(self.app, name="docker-compose.yml")
        self.compose_file(self.app)
        rel = self.infra()
        # Act
        found = docker.scan_candidates(str(self.app))
        body = self.project_body()
        # Assert
        self.assertEqual(found, ["compose.yaml", "docker-compose.yml", rel])
        self.assertEqual(body["candidates"], found)
        self.assertEqual(body["files_source"], "root")

    def test_candidates_are_found_one_level_deep_and_never_used(self):
        # Arrange
        a = self.infra(folder="infra")
        b = self.infra(folder="docker", name="docker-compose.dev.yml")
        c = self.infra(folder=".docker", name="compose.yml")
        d = self.infra(folder="deploy", name="compose.prod.yaml")
        e = self.infra(folder="ops", name="docker-compose.yaml")
        self.infra(folder="infra", name="Dockerfile", text="FROM scratch\n")
        self.infra(folder="infra", name="other.yml")
        nested = self.app / "infra" / "sub"
        nested.mkdir()
        (nested / "compose.yaml").write_text("services: {}\n", encoding="utf-8")
        # Act
        found = docker.scan_candidates(str(self.app))
        body = self.project_body()
        # Assert
        self.assertEqual(sorted(found), sorted([a, b, c, d, e]))
        self.assertEqual(sorted(body["candidates"]), sorted(found))
        self.assertEqual((body["files_source"], body["has_compose"], body["config_files"]), ("none", False, None))
        self.assertEqual(docker.discovery_files(str(self.app)), [])

    def test_symlinks_are_not_followed(self):
        # Arrange
        outside = self.tmp / "elsewhere"
        outside.mkdir()
        (outside / "compose.yaml").write_text("services: {}\n", encoding="utf-8")
        (self.app / "infra").mkdir()
        (self.app / "infra" / "real.yml").write_text("services: {}\n", encoding="utf-8")
        try:
            (self.app / "ops").symlink_to(outside, target_is_directory=True)
            (self.app / "infra" / "compose.yaml").symlink_to(outside / "compose.yaml")
        except (OSError, NotImplementedError):
            self.skipTest("symlinks unavailable")
        # Act
        found = docker.scan_candidates(str(self.app))
        # Assert
        self.assertEqual(found, [])

    def test_the_list_is_capped(self):
        # Arrange
        folder = self.app / "infra"
        folder.mkdir()
        for i in range(docker.MAX_CANDIDATES + 10):
            (folder / "compose{:03}.yml".format(i)).write_text("services: {}\n", encoding="utf-8")
        # Act
        found = docker.scan_candidates(str(self.app))
        # Assert
        self.assertEqual(len(found), docker.MAX_CANDIDATES)


class AttributionTest(MapCase):
    def test_a_stack_in_a_subfolder_of_the_main_checkout_belongs_to_it(self):
        # Arrange
        self.save(containers=[ctr("app-web-1", "app", self.app / "infra")])
        # Act
        body = self.status()
        # Assert
        (stack,) = body["stacks"]
        self.assertEqual((stack["project"], stack["worktree"], stack["checkout_root"]), ("app", None, str(self.app)))

    def test_a_stack_under_a_worktree_folder_belongs_to_that_worktree(self):
        # Arrange
        wt = self.worktree("feat")
        self.save(containers=[ctr("wt-web-1", "app-wt-feat", wt / "infra")])
        # Act
        body = self.status()
        # Assert
        (stack,) = body["stacks"]
        self.assertEqual((stack["project"], stack["worktree"], stack["isolated"], stack["orphan"]),
                         ("app-wt-feat", str(wt), True, False))

    def nested(self):
        inner = make_git_project(self.app / "packages" / "inner", name="inner")
        project.ensure(str(inner))  # its own identity, or `bind` would resolve to the enclosing project
        code, out, err = self.run_cli("bind", str(inner), "--json")
        self.assertEqual(code, 0, err + out)
        inner = Path(real(inner))
        self.save(containers=[ctr("inner-web-1", "inner", inner / "infra"), ctr("app-web-1", "app", self.app / "infra")])
        return inner

    def test_a_nested_bound_checkout_takes_its_own_stack_across_every_checkout(self):
        # Arrange
        inner = self.nested()
        # Act
        code, body = self.cli("docker", "status", "--all", "--json")
        # Assert
        self.assertEqual(code, 0, body)
        roots = {s["project"]: s["checkout_root"] for s in body["stacks"]}
        self.assertEqual(roots, {"inner": str(inner), "app": str(self.app)})

    def test_the_outer_checkout_does_not_claim_the_nested_checkouts_stack(self):
        """ADR-0085 rule 8: the deepest bound root wins, also when only the outer checkout is asked about."""
        # Arrange
        self.nested()
        # Act
        outer = self.status()
        # Assert
        self.assertEqual(self.names(outer["stacks"]), ["app"])


class StopDownSkipTest(MapCase):
    def stop(self, expect=0):
        code, body = self.cli("docker", "stop", "--path", str(self.app), "--json")
        self.assertEqual(code, expect, body)
        return body

    def test_stop_skips_a_stack_started_from_files_it_cannot_match(self):
        # Arrange
        self.save(containers=[ctr("app-web-1", "app", self.app / "infra")])
        # Act
        body = self.stop()
        # Assert
        self.assertEqual(body["failed"], [])
        self.assertEqual(body["stopped"], [])
        self.assertEqual([(s["project"], s["reason"]) for s in body["skipped"]], [("app", "no_compose_files")])
        self.assertIn("devteam cannot match", body["skipped"][0]["message"])
        self.assertEqual(self.writes(), [])

    def test_stop_with_the_mapping_uses_the_mapped_file(self):
        # Arrange
        rel = self.infra()
        self.mapped(rel)
        self.save(containers=[ctr("app-web-1", "app", self.app / "infra")])
        # Act
        body = self.stop()
        # Assert
        self.assertEqual(body["skipped"], [])
        self.assertEqual([s["project"] for s in body["stopped"]], ["app"])
        (down,) = self.writes()
        self.assertEqual(down["args"], ["compose", "-p", "app", "-f", str(self.app / rel), "down"])

    def test_a_stack_in_a_different_subfolder_than_the_mapped_one_is_skipped(self):
        # Arrange
        self.mapped(self.infra())
        self.save(containers=[ctr("app-web-1", "app", self.app / "elsewhere")])
        # Act
        body = self.stop()
        # Assert
        self.assertEqual([s["reason"] for s in body["skipped"]], ["no_compose_files"])
        self.assertEqual(self.writes(), [])

    def test_down_skips_the_same_way_and_exits_zero(self):
        # Arrange
        self.save(containers=[ctr("app-web-1", "app", self.app / "infra")])
        # Act
        code, body = self.cli("docker", "down", "--path", str(self.app), "--project", "app", "--json")
        # Assert
        self.assertEqual(code, 0, body)
        self.assertEqual([(s["project"], s["reason"]) for s in body["skipped"]], [("app", "no_compose_files")])
        self.assertEqual((body["stopped"], body["failed"]), ([], []))
        self.assertEqual(self.writes(), [])

    def test_a_stack_in_the_root_without_files_is_still_a_failure_not_a_skip(self):
        # Arrange
        self.save(containers=[ctr("app-web-1", "app", self.app)])
        # Act
        body = self.stop(expect=1)
        # Assert
        self.assertEqual(body["skipped"], [])
        self.assertEqual([f["project"] for f in body["failed"]], ["app"])


class ClassificationTest(unittest.TestCase):
    def test_git_cleanup_is_a_store_neutral_write_and_docker_map_a_mutating_one(self):
        self.assertEqual(compat.classify(("git", "cleanup")), "store-neutral")
        self.assertIn(("git", "cleanup"), compat.STORE_NEUTRAL)
        self.assertEqual(compat.classify(("docker", "map")), "mutating")
        self.assertIn(("docker", "map"), compat.MUTATING)
        self.assertNotIn(("docker", "map"), compat.STORE_NEUTRAL)
        self.assertEqual(compat.classify(("docker", "up")), "store-neutral")


class CheckComposeFilesTest(unittest.TestCase):
    def test_a_non_list_value_names_the_rule(self):
        for value in (None, "x.yml", [], {"a": 1}, 3):
            with self.subTest(value=value):
                relative, absolute, reason = project.check_compose_files("/nonexistent-root", value)
                self.assertEqual((relative, absolute), ([], []))
                self.assertIn("non-empty list", reason)

    def test_set_compose_files_outside_a_bound_project_raises(self):
        with self.assertRaises((EnvError, Exception)):
            project.set_compose_files("/nonexistent-root", ["x.yml"])


if __name__ == "__main__":
    unittest.main()
