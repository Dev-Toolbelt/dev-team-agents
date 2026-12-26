"""What a plan digest is bound to, the "always ask" table and the sub-agent start preconditions (ADR-0127)."""

from __future__ import annotations

import json
import os
import unittest
from unittest import mock

import devteam_support  # noqa: F401

import environment_support as support
import test_docker_cli as base
from devteam import docker, environment, project

step, mode = support.step, support.mode

COVERABLE = ("reuses_volumes", "all_interfaces_port", "build")


def service(**extra):
    return {"name": "app", "services": {"db": dict({"image": "postgres:16"}, **extra)}}


class BindingCase(support.EnvCase):
    def assert_each_change_ends_the_approval(self, changes, action="start", args=()):
        """Each change alone stops the match; undoing it brings the approval back, so nothing else moved."""
        approved = self.show(action, *args)
        self.assertEqual((approved["approved"], approved["ask"]), (True, []), approved)
        for name, (apply, undo) in changes.items():
            with self.subTest(change=name):
                apply()
                shown = self.show(action, *args)
                self.assertFalse(shown["approved"], shown)
                self.assertNotEqual(shown["plan_digest"], approved["plan_digest"])
                self.assertIsNone(shown["approved_at"])
                undo()
                self.assertTrue(self.show(action, *args)["approved"])

    def file_change(self, rel, text):
        target = self.app / rel
        before = target.read_bytes() if target.exists() else None

        def undo():
            if before is None:
                target.unlink()
            else:
                target.write_bytes(before)
        return (lambda: self.write(rel, text)), undo

    def state_change(self, **changes):
        before = {key: self.state[key] for key in changes}
        return (lambda: self.save(**changes)), (lambda: self.save(**before))


class ComposeBindingTest(BindingCase):
    def setUp(self):
        super().setUp()
        self.config = service(ports=[{"host_ip": "127.0.0.1", "published": "5432", "target": 5432}],
                              build={"context": "."})
        self.compose_file(self.app)
        self.write("Dockerfile", "FROM postgres:16\n")
        self.save(config=self.config, volumes=[{"name": "app_data", "project": "app"}])
        self.write("README.md", "# App\n")
        self.record({"docker": mode(step("docker compose up -d"))})
        self.approve()

    def test_each_bound_item_alone_ends_the_approval(self):  # [spec:local-environment-catalog#S11] [spec:local-environment-catalog#S25]
        # Assert
        self.assert_each_change_ends_the_approval({
            "image": self.state_change(config=json.loads(json.dumps(self.config).replace("postgres:16", "postgres:17"))),
            "published port": self.state_change(config=json.loads(json.dumps(self.config).replace('"5432"', '"5433"'))),
            "another reused volume": self.state_change(volumes=[{"name": "app_data", "project": "app"},
                                                                {"name": "app_extra", "project": "app"}]),
            "renamed reused volume": self.state_change(volumes=[{"name": "app_other", "project": "app"}]),
            "no reused volume": self.state_change(volumes=[]),
            "Dockerfile contents": self.file_change("Dockerfile", "FROM postgres:16\nRUN true\n"),
        })

    def test_the_project_name_is_bound(self):  # [spec:local-environment-catalog#S11]
        approved = self.show()
        self.save(config=dict(self.config, name="renamed"), volumes=[])
        self.write("compose.yaml", "name: renamed\nservices: {}\n")
        self.assertNotEqual(self.show()["plan_digest"], approved["plan_digest"])

    def test_what_is_not_bound_keeps_the_approval(self):  # [spec:local-environment-catalog#S15]
        self.write("src/app.py", "print(1)\n")
        self.write("README.md", "# App, reworded\n")
        self.assertTrue(self.show()["approved"])

    def test_the_bound_files_and_flags_are_listed(self):
        shown = self.show()
        (command,) = shown["commands"]
        self.assertEqual(command["form"], "compose")
        self.assertEqual(sorted(command["bound_files"]), ["Dockerfile", "compose.yaml"])
        self.assertEqual(sorted(f["flag"] for f in shown["flags"]), ["build", "reuses_volumes"])


class NativeBindingTest(BindingCase):
    def setUp(self):
        super().setUp()
        self.write("package.json", json.dumps({"scripts": {"dev": "vite", "predev": "node pre.js"},
                                               "packageManager": "npm@10"}))
        self.write("apps/web/package.json", json.dumps({"scripts": {"dev": "vite"}}))
        self.write("Makefile", "include local.mk\nweb: deps\n\tnode server.js\n")
        self.write("local.mk", "deps:\n\tnode deps.js\n")
        self.write("README.md", "# App\n")

    def package(self, **scripts):
        return json.dumps({"scripts": dict({"dev": "vite", "predev": "node pre.js"}, **scripts),
                           "packageManager": "npm@10"})

    def approved_catalog(self, *steps, stop=()):
        self.record({"local": mode(*steps, stop=stop)})
        self.approve()

    def test_package_script_binds_scripts_and_runner_configs(self):  # [spec:local-environment-catalog#S11]
        self.approved_catalog(step("npm run dev"))
        self.assert_each_change_ends_the_approval({
            "the script": self.file_change("package.json", self.package(dev="vite --open")),
            "its pre hook": self.file_change("package.json", self.package(predev="node other.js")),
            "packageManager": self.file_change("package.json", self.package().replace("npm@10", "npm@11")),
            **{name: self.file_change(name, "x\n")
               for name in (".npmrc", ".yarnrc", ".yarnrc.yml", "pnpm-workspace.yaml")},
        })

    def test_the_cwd_package_and_runner_config_are_bound(self):
        self.approved_catalog(step("npm run dev", cwd="apps/web"))
        self.assert_each_change_ends_the_approval({
            "cwd script": self.file_change("apps/web/package.json", json.dumps({"scripts": {"dev": "vite -x"}})),
            "cwd .npmrc": self.file_change("apps/web/.npmrc", "x\n"),
            "root .npmrc": self.file_change(".npmrc", "x\n"),
        })

    def test_make_binds_the_makefile_and_its_includes(self):
        self.approved_catalog(step("make web"))
        self.assert_each_change_ends_the_approval({
            "recipe": self.file_change("Makefile", "include local.mk\nweb: deps\n\tnode other.js\n"),
            "included file": self.file_change("local.mk", "deps:\n\tnode other.js\n"),
        })

    def test_direct_binds_the_text_and_launch_json_when_it_adds_something(self):
        self.approved_catalog(step("node server.js", port=3000))
        entry = {"name": "web", "runtimeExecutable": "node", "runtimeArgs": ["server.js"], "port": 3000}
        self.write(".claude/launch.json", json.dumps({"configurations": [entry]}))
        self.assertTrue(self.show()["approved"], "a minimal matching entry binds nothing more")
        self.assert_each_change_ends_the_approval({
            "env in launch.json": self.file_change(".claude/launch.json", json.dumps(
                {"configurations": [dict(entry, env={"X": "1"})]})),
            "another port": self.file_change(".claude/launch.json", json.dumps(
                {"configurations": [dict(entry, port=4000)]})),
        })

    def test_checkout_command_mode_and_services_are_part_of_the_plan(self):  # [spec:local-environment-catalog#S31]
        # Arrange
        self.record({"local": mode(step("node server.js", service="web"))})
        first = self.show()
        # Act
        narrowed = self.show("start", "--service", "web")
        other = self.worktree("feat")
        for name in ("README.md", "package.json", "Makefile", "local.mk"):
            (other / name).write_bytes((self.app / name).read_bytes())
        data = self.project_data()
        project.project_file(other).parent.mkdir(exist_ok=True)
        project.project_file(other).write_text(json.dumps(data), encoding="utf-8")
        elsewhere = self.show(path=other)
        self.record({"local": mode(step("node other.js", service="web"))})
        changed = self.show()
        # Assert
        digests = [body["plan_digest"] for body in (first, narrowed, elsewhere, changed)]
        self.assertNotIn(None, digests)
        self.assertEqual(len(set(digests)), 4)

    def test_start_and_stop_are_approved_apart(self):  # [spec:local-environment-catalog#S12]
        # Arrange: the same command for both, so only the action tells them apart
        self.record({"local": mode(step("node server.js"), stop=[step("node server.js", phase=None)])})
        for action, other in (("start", "stop"), ("stop", "start")):
            with self.subTest(approved=action):
                self.env("forget")
                # Act
                self.approve(action)
                # Assert
                self.assertTrue(self.show(action)["approved"])
                self.assertFalse(self.show(other)["approved"])
                forged = self.show(action)
                self.forge_approval(dict(forged, action=other))
                self.assertFalse(self.show(action)["approved"], "a plan key with another action never matches")

    def test_the_default_local_stop_is_bound_to_the_start_commands(self):  # [spec:local-environment-catalog#S4]
        self.record({"local": mode(step("node server.js"))})
        shown = self.show("stop")
        self.approve("stop")
        self.record({"local": mode(step("node other.js"))})
        self.assertEqual((shown["commands"][0]["run"], shown["commands"][0]["form"]), (None, "session_process"))
        self.assertFalse(self.show("stop")["approved"])


class UnsupportedFormTest(support.EnvCase):
    """One command table in one fixture, read by `environment show`'s own reader."""

    def setUp(self):
        super().setUp()
        self.write("package.json", json.dumps({"scripts": {
            "dev": "vite --port 3000 && node s.js", "other": "npm --prefix ../x run dev",
            "code": "python3.11 -c 'x'", "shell": "./run.sh"}}))
        self.write("Makefile", "up:\n\tdocker compose up -d\n")
        # One Makefile each: a forbidden line makes the whole file unreadable.
        for folder, recipe in (("sh", "./run.sh"), ("plus", "+node x.js"), ("sub", "$(MAKE) x"), ("code", "node -e 1")):
            self.write(folder + "/Makefile", "go:\n\t{}\n".format(recipe))

    def test_forms_outside_the_closed_list_are_unsupported(self):  # [spec:local-environment-catalog#S13]
        commands = [
            "npm run other", "npm run code", "npm run shell", "npm run missing", "npm install", "npm run dev --prefix ../x",
            "npm run dev --prefi ../x", "npm --prefix x run dev", "make -C .. up", "make", "docker compose up -d --build", "docker run x", "docker-compose up -d",
            "poetry run x", "composer dev", "npx vite", "uv run app", "just dev", "task dev", "foreman start",
            "sh -c ls", "bash run", "./run", "scripts/run.sh", "python3 -c x", "python3 -cx", "python -Bc x",
            "node --eval=x", "node -pe x", "perl -ne x", "busybox sh", "strace ls", "dotenv npm run dev",
            "doppler run npm start", "stdbuf -oL ls", "vite && node s.js", "vite | tee x", "vite $(x)", "vite `x`",
            "env X=1 vite", "nodemon --exec x", "foo bash",
        ]
        for run in commands:
            with self.subTest(run=run):
                form, _, _, reach = environment.read_command(str(self.app), None, run)
                self.assertIsNone(form, run)
                self.assertTrue(reach.unsupported, run)
        for folder in ("sh", "plus", "sub", "code"):
            with self.subTest(makefile=folder):
                self.assertIsNone(environment.read_command(str(self.app), folder, "make go")[0])

    def test_the_accepted_forms(self):
        for run, expected in (("npm run dev", "package_script"), ("make up", "make_target"),
                              ("docker compose up -d", "compose"), ("docker compose -p app down", "compose"),
                              ("python manage.py runserver", "direct"), ("uvicorn app:app --reload", "direct"),
                              ("php artisan serve", "direct"), ("node server.js", "direct")):
            with self.subTest(run=run):
                self.assertEqual(environment.read_command(str(self.app), None, run)[0], expected)


class AlwaysAskTest(support.EnvCase):
    """One case per row of the contract's `ask` table (`not_approved` is the only one an approval answers)."""

    def setUp(self):
        super().setUp()
        self.compose_project()

    def assert_not_rememberable(self, shown, reason):
        self.assertIn(reason, self.reasons(shown), shown)
        refused = self.request("start", expect=4)
        self.assertIn(refused["details"]["reason"], ("not_rememberable", "catalog_not_fresh"))
        self.assertEqual(self.stored()["pending"], [])

    def assert_asks_even_when_approved(self, reason):
        """An approval that somehow matches the digest still leaves the reason; with no digest, none can."""
        shown = self.show()
        if shown["plan_digest"]:
            self.forge_approval(shown)
            shown = self.show()
            self.assertTrue(shown["approved"], shown)
        else:
            self.assertFalse(shown["approved"])
        self.assert_not_rememberable(shown, reason)
        self.record_file().unlink(missing_ok=True)
        return shown

    def catalog(self, run, **kw):
        self.record({"docker": mode(step(run), **kw)})

    def test_not_approved_is_the_only_reason_that_can_be_remembered(self):
        self.assertEqual(self.reasons(self.show()), ["not_approved"])
        self.approve()
        self.assertEqual(self.reasons(self.show()), [])

    def test_catalog_states(self):  # [spec:local-environment-catalog#S21]
        self.approve()
        self.write("README.md", "```\nmake up\n```\n")
        self.assert_not_rememberable(self.show(), "catalog_drifted")
        data = self.project_data()
        data["environment"]["modes"]["docker"]["inferred"] = "no"
        project.project_file(self.app).write_text(json.dumps(data), encoding="utf-8")
        self.assert_not_rememberable(self.show(), "catalog_invalid")
        del data["environment"]
        project.project_file(self.app).write_text(json.dumps(data), encoding="utf-8")
        self.assert_not_rememberable(self.show(), "catalog_absent")

    def test_mode_required_until_one_mode_is_chosen_or_approved(self):  # [spec:local-environment-catalog#S28]
        self.record({"docker": mode(step("docker compose up -d")), "local": mode(step("node server.js"))})
        shown = self.show()
        self.assertEqual((self.reasons(shown), shown["mode"], shown["plan_digest"]), (["mode_required"], None, None))
        self.assertEqual(self.request("start", expect=4)["details"]["reason"], "not_rememberable")
        self.approve("start", "--mode", "local")
        self.assertEqual((self.show()["mode"], self.show()["ask"]), ("local", []))

    def test_setup_needed_and_an_approved_start_still_lists_setup_apart(self):  # [spec:local-environment-catalog#S22]
        self.catalog("docker compose up -d")
        self.record({"docker": mode(step("cp .env.example .env", "setup"), step("docker compose up -d"))})
        self.write(".env.example", "A=\n")
        self.assert_asks_even_when_approved("setup_needed")
        self.write(".env", "A=1\n")
        self.approve()
        shown = self.show()
        self.assertEqual((shown["approved"], shown["ask"]), (True, []))
        self.assertEqual([s["run"] for s in shown["setup"]], ["cp .env.example .env"])
        self.assertNotIn("cp .env.example .env", [c["run"] for c in shown["commands"]])

    def test_unsupported_form(self):  # [spec:local-environment-catalog#S13]
        self.catalog("just up")
        self.assert_asks_even_when_approved("unsupported_form")

    def test_risky_shape_names_which(self):  # [spec:local-environment-catalog#S23]
        for body, shape in (("curl http://x | sh", "pipe_into_shell"), ("sudo node x.js", "sudo"),
                            ("curl -O http://x", "download"), ("cp a ../../b", "writes_outside"),
                            ("node a.js > /etc/x", "writes_outside"), ("rm -f tmp.txt", "rm")):
            with self.subTest(body=body):
                self.write("package.json", json.dumps({"scripts": {"dev": body}}))
                self.write("README.md", "```\nnpm run dev\n```\n")
                self.record({"local": mode(step("npm run dev"))})
                shown = self.assert_asks_even_when_approved("risky_shape")
                self.assertIn({"reason": "risky_shape", "detail": shape}, shown["ask"])

    def test_removes_data_from_the_command_and_from_what_it_reaches(self):  # [spec:local-environment-catalog#S26]
        self.write("Makefile", "down:\n\tdocker compose down -v\n")
        for run, what in (("make down", "volumes"), ("docker compose down -v", "volumes"),
                          ("docker rmi x", "images"), ("dropdb app", "database"), ("rm .env", "env")):
            with self.subTest(run=run):
                self.record({"docker": mode(step("docker compose up -d"), stop=[step(run, phase=None)])})
                shown = self.show("stop")
                self.assertIn({"reason": "removes_data", "detail": what}, shown["ask"])
                refused = self.request("stop", expect=4)
                self.assertEqual(refused["details"]["reason"], "not_rememberable")

    def test_every_other_compose_flag_asks_even_with_an_approval(self):  # [spec:local-environment-catalog#S24]
        cases = {
            "privileged": {"privileged": True}, "cap_add": {"cap_add": ["SYS_ADMIN"]},
            "network_mode_host": {"network_mode": "host"}, "pid_host": {"pid": "host"},
            "userns_host": {"userns_mode": "host"}, "ipc_host": {"ipc": "host"}, "uts_host": {"uts": "host"},
            "cgroup_host": {"cgroup": "host"}, "shared_namespace": {"network_mode": "container:x"},
            "devices": {"devices": ["/dev/sda"]}, "security_opt_unconfined": {"security_opt": ["seccomp:unconfined"]},
            "privileged_hook": {"post_start": [{"command": "x", "privileged": True}]},
            "docker_socket": {"volumes": [{"type": "bind", "source": "/var/run/docker.sock", "target": "/s"}]},
        }
        for flag, extra in cases.items():
            with self.subTest(flag=flag):
                self.save(config=service(**extra))
                shown = self.show()
                flags = {f["flag"] for f in shown["flags"]}
                self.assertTrue(flags and not flags & set(COVERABLE), shown["flags"])
                if flag != "docker_socket":
                    self.assertIn(flag, flags)
                self.assert_asks_even_when_approved("risk_flag")
                self.assertEqual({a["detail"] for a in shown["ask"] if a["reason"] == "risk_flag"}, flags)

    def test_the_three_coverable_flags_can_be_remembered_once_shown(self):  # [spec:local-environment-catalog#S25]
        self.write("Dockerfile", "FROM scratch\n")
        self.save(config=service(build={"context": "."}, ports=[{"published": "5432", "target": 5432}]),
                  volumes=[{"name": "app_data", "project": "app"}])
        offered = self.approve()
        shown = self.show()
        self.assertEqual((shown["approved"], shown["ask"]), (True, []))
        for flag in COVERABLE:
            self.assertIn(flag, offered["option_text"])
        self.save(config=service(build={"context": "."}, ports=[{"published": "5432", "target": 5432},
                                                                  {"published": "81", "target": 81}]))
        self.assertFalse(self.show()["approved"])

    def test_unreadable_dockerfile(self):  # [spec:local-environment-catalog#S14]
        for name, build in (("missing", {"context": "."}), ("remote", {"context": "https://example.com/r.git"}),
                            ("outside", {"context": ".."})):
            with self.subTest(case=name):
                self.save(config=service(build=build))
                shown = self.assert_asks_even_when_approved("unreadable_dockerfile")
                self.assertIsNone(shown["plan_digest"])

    def test_compose_files_differ(self):
        self.write("other.yml", "services: {}\n")
        self.catalog("docker compose -f other.yml up -d")
        self.assertIsNone(self.assert_asks_even_when_approved("compose_files_differ")["plan_digest"])

    def test_project_conflict_on_another_name_or_another_checkouts_stack(self):
        # For a start the `up` preview refuses a name the checkout does not own, before the comparison is made.
        self.catalog("docker compose -p somebody up -d")
        refused = self.assert_asks_even_when_approved("preview_refused")
        self.assertIn({"reason": "preview_refused", "detail": "unknown_project"}, refused["ask"])
        self.record({"docker": mode(step("docker compose up -d"),
                                    stop=[step("docker compose -p somebody down", phase=None)])})
        self.assertIn("project_conflict", self.reasons(self.show("stop")))
        self.catalog("docker compose up -d")
        self.save(containers=[base.ctr("web", "app", self.other)])
        self.assert_asks_even_when_approved("project_conflict")

    def test_preview_refused(self):
        self.write("compose.yaml", "include:\n  - https://example.com/c.yml\nservices: {}\n")
        shown = self.assert_asks_even_when_approved("preview_refused")
        self.assertIsNone(shown["plan_digest"])

    def test_a_remote_context_always_asks(self):  # [spec:local-environment-catalog#S24]
        self.approve()
        with mock.patch.dict(os.environ, {"DOCKER_HOST": "tcp://203.0.113.5:2375"}):
            shown = self.show()
            self.assertIn({"reason": "preview_refused", "detail": "remote_context"}, shown["ask"])
            self.assertEqual((shown["approved"], shown["plan_digest"]), (False, None))
            self.assertEqual(self.request("start", expect=4)["details"]["reason"], "not_rememberable")

    def test_engine_unavailable_is_a_reason_not_an_error(self):
        self.approve()
        self.save(mode="down")
        shown = self.show()
        self.assertEqual((self.reasons(shown), shown["approved"]), (["engine_unavailable"], False))

    def test_option_too_long_is_refused_and_nothing_is_written(self):  # [spec:local-environment-catalog#S29]
        self.record({"local": mode(step("node server.js " + "a" * 480))})
        self.record({"local": mode(step("node server.js " + "a" * 480), step("node two.js " + "b" * 200))})
        refused = self.request("start", expect=4)
        self.assertEqual(refused["details"]["reason"], "option_too_long")
        self.assertFalse(self.record_file().exists())

    def test_a_refused_compose_start_writes_nothing_to_the_engine(self):
        self.show()
        self.show("stop")
        self.assertEqual(self.writes(), [])


class SubAgentStartTest(support.EnvCase):
    """What `show` tells a sub-agent, and the lock `up --apply` takes for it."""

    def setUp(self):
        super().setUp()
        self.compose_project()
        self.write("Dockerfile", "FROM scratch\n")
        self.flagged = service(build={"context": "."},
                               ports=[{"host_ip": "127.0.0.1", "published": "5432", "target": 5432}])
        self.save(config=self.flagged, volumes=[{"name": "app_data", "project": "app"}])

    def test_a_flagged_start_is_approved_only_for_that_exact_start(self):  # [spec:local-environment-catalog#S35]
        unapproved = self.show()
        self.approve()
        approved = self.show()
        self.assertEqual((unapproved["approved"], bool(unapproved["flags"])), (False, True))
        self.assertTrue(approved["approved"])
        preview = self.up()
        self.assertEqual((preview["config_digest"], preview["risks"]),
                         (approved["preview"]["config_digest"], approved["flags"]))
        changes = {
            "Dockerfile": lambda: self.write("Dockerfile", "FROM alpine\n"),
            "port": lambda: self.save(config=json.loads(json.dumps(self.flagged).replace('"5432"', '"6000"'))),
            "volume set": lambda: self.save(volumes=[{"name": "app_data", "project": "app"},
                                                     {"name": "app_two", "project": "app"}]),
            "another flag": lambda: self.save(config=service(privileged=True)),
        }
        for name, change in changes.items():
            with self.subTest(change=name):
                self.write("Dockerfile", "FROM scratch\n")
                self.save(config=self.flagged, volumes=[{"name": "app_data", "project": "app"}])
                change()
                self.assertFalse(self.show()["approved"])

    def test_a_second_apply_of_the_same_project_is_refused_while_the_first_runs(self):  # [spec:local-environment-catalog#S38]
        self.save(config=support.CONFIG, volumes=[],
                  up_creates=[base.ctr("db", "app", self.app, service="db")])
        with docker._up_lock("app"):
            refused = self.up(apply=True, project="app", expect=4)
            self.assertEqual(refused["details"], {"reason": "up_in_progress", "project": "app"})
            self.assertEqual(self.compose_up_calls(), [])
            self.up()  # a preview takes no lock
            with docker._up_lock("unrelated"):
                pass
        self.up(apply=True, project="app")
        self.assertEqual(len(self.compose_up_calls()), 1)

    def test_a_dead_holders_lock_blocks_for_at_most_thirty_seconds(self):  # [spec:local-environment-catalog#S38]
        import subprocess
        import sys
        import time
        from devteam import paths

        self.save(config=support.CONFIG, volumes=[])
        held = docker._up_lock("app")
        held.__enter__()
        (folder,) = list(paths.locks_dir().glob("docker-up-*.lock"))
        owner = json.loads((folder / "owner.json").read_text(encoding="utf-8"))
        gone = subprocess.Popen([sys.executable, "-c", ""])
        gone.wait()
        for age, code in ((5, 4), (31, 0)):
            owner.update(pid=gone.pid, acquired_at=time.time() - age)
            (folder / "owner.json").write_text(json.dumps(owner), encoding="utf-8")
            with self.subTest(age=age):
                self.up(apply=True, project="app", expect=code)


if __name__ == "__main__":
    unittest.main()
