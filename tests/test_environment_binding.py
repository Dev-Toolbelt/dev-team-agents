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
                              build={"context": str(self.app)})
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
        for run, expected in (("npm run dev", "package_script"), ("docker compose up -d", "compose"),
                              ("docker compose -p app down", "compose"),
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
        self.save(config=service(build={"context": str(self.app)}, ports=[{"published": "5432", "target": 5432}]),
                  volumes=[{"name": "app_data", "project": "app"}])
        offered = self.approve()
        shown = self.show()
        self.assertEqual((shown["approved"], shown["ask"]), (True, []))
        for flag in COVERABLE:
            self.assertIn(flag, offered["option_text"])
        self.save(config=service(build={"context": str(self.app)}, ports=[{"published": "5432", "target": 5432},
                                                                  {"published": "81", "target": 81}]))
        self.assertFalse(self.show()["approved"])

    def test_unreadable_dockerfile(self):  # [spec:local-environment-catalog#S14]
        for name, build in (("missing", {"context": str(self.app)}), ("remote", {"context": "https://example.com/r.git"}),
                            ("outside", {"context": str(self.tmp)})):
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


class ReviewFindingsTest(support.EnvCase):
    """Forms the final review found the approval did not cover (ADR-0126, ADR-0127)."""

    def read(self, run, cwd=None):
        return environment.read_command(str(self.app), cwd, run)

    def assert_unsupported(self, run, cwd=None):
        form, _, _, reach = self.read(run, cwd)
        self.assertIsNone(form, run)
        self.assertTrue(reach.unsupported, run)

    def make(self, makefile, run="make up"):
        self.write("Makefile", makefile)
        return self.read(run)

    def stack(self, **extra):
        self.compose_project()
        self.save(config=service(**extra))

    def test_a_package_manager_option_outside_the_harmless_list_is_unsupported(self):
        self.write("package.json", json.dumps({"scripts": {"dev": "vite"}}))
        for option in ("--ws", "--ws=true", "-ws", "--w", "--workspaces", "--include-workspace-root", "--shell=x"):
            with self.subTest(option=option):
                self.assert_unsupported("npm run dev " + option)
        for run in ("npm run dev --silent", "npm run dev --if-present", "npm run dev -- --ws"):
            with self.subTest(run=run):
                self.assertEqual(self.read(run)[0], "package_script")

    def test_a_stop_asks_again_after_any_compose_change(self):  # [spec:local-environment-catalog#S12]
        self.stack()
        for recorded in ((), [step("docker compose down", phase=None)]):
            with self.subTest(stop=bool(recorded)):
                self.write("README.md", "```\ndocker compose up -d\n```\n")
                self.save(config=service())
                self.record({"docker": mode(step("docker compose up -d"), stop=recorded)})
                self.env("forget")
                self.approve("stop")
                self.assertTrue(self.show("stop")["approved"])
                self.save(config=service(image="postgres:17"))
                self.assertFalse(self.show("stop")["approved"])
                for flag, extra in (("provider", {"provider": {"type": "x"}}),
                                    ("privileged_hook", {"pre_stop": [{"command": "x", "privileged": True}]})):
                    self.save(config=service(**extra))
                    self.assertIn({"reason": "risk_flag", "detail": flag}, self.show("stop")["ask"])

    def test_a_stop_without_a_readable_configuration_asks(self):
        self.stack()
        self.approve("stop")
        self.write("compose.yaml", "include:\n  - https://example.com/c.yml\nservices: {}\n")
        shown = self.show("stop")
        self.assertEqual((shown["approved"], shown["plan_digest"]), (False, None))
        self.assertIn("preview_refused", self.reasons(shown))

    def test_a_variable_before_a_direct_compose_command_is_unsupported(self):
        for run in ("X=1 docker compose up -d", "env X=1 docker compose up -d"):
            with self.subTest(run=run):
                self.assert_unsupported(run)

    def test_an_earlier_start_step_that_is_not_read_only_asks(self):
        self.stack()
        self.write("README.md", "```\ncp other.env .env\nnpm run prep\ndocker compose up -d\n```\n")
        self.write("package.json", json.dumps({"scripts": {"prep": "A=1 node x.js"}}))
        for first in ("cp other.env .env", "npm run prep"):
            with self.subTest(first=first):
                self.record({"docker": mode(step(first), step("docker compose up -d"))})
                self.assertIn("unsupported_form", self.reasons(self.show()))
        self.record({"docker": mode(step("echo ready"), step("docker compose up -d"))})
        self.assertEqual(self.reasons(self.show()), ["not_approved"])

    def test_a_named_service_outside_the_previewed_configuration_asks(self):
        self.stack()
        for run, config, asked in (
                ("docker compose up -d db", service(), False),
                ("docker compose up -d worker", service(), True),
                ("docker compose up -d db", service(depends_on={"worker": {"condition": "service_started"}}), True)):
            with self.subTest(run=run, config=config):
                self.save(config=config)
                self.write("README.md", "```\n{}\n```\n".format(run))
                self.record({"docker": mode(step(run))})
                self.assertEqual("unsupported_form" in self.reasons(self.show()), asked, self.show()["ask"])

    def test_the_four_added_compose_risks_always_ask(self):
        self.stack()
        (self.tmp / "outside.txt").write_text("x", encoding="utf-8")
        cases = {
            "provider": service(provider={"type": "x"}),
            "use_api_socket": service(use_api_socket=True),
            "secret_outside_checkout": dict(service(), secrets={"s": {"file": str(self.tmp / "outside.txt")}}),
            "config_outside_checkout": dict(service(), configs={"c": {"file": str(self.app / "link.txt")}}),
        }
        try:
            os.symlink(str(self.tmp / "outside.txt"), str(self.app / "link.txt"))
        except OSError:
            cases["config_outside_checkout"]["configs"]["c"]["file"] = str(self.tmp / "outside.txt")
        for flag, config in cases.items():
            with self.subTest(flag=flag):
                self.save(config=config)
                self.assertIn({"reason": "risk_flag", "detail": flag}, self.show()["ask"])
        self.write("inside.txt", "x")
        self.save(config=dict(service(), secrets={"s": {"file": str(self.app / "inside.txt")}}))
        self.assertEqual(self.reasons(self.show()), ["not_approved"])

    def test_more_commands_that_remove_data_are_detected(self):
        for run, what in (("supabase db reset", "database"), ("dotnet ef database drop -f", "database"),
                          ("git clean -fdx", "env"), ("django-admin flush", "database"),
                          ("mongosh app --eval db.dropDatabase", "database"), ("rails db:reset", "database"),
                          ("php artisan db:wipe", "database"), ("npx prisma migrate reset", "database")):
            with self.subTest(run=run):
                self.assertIn(what, self.read(run)[3].removes)

    def test_a_changed_folder_carries_across_the_lines_of_a_script(self):
        self.write("package.json", json.dumps({"scripts": {"dev": "cd sub\nnpm run other", "other": "node x.js"}}))
        self.assert_unsupported("npm run dev")
        self.assertIsNone(self.make(".ONESHELL:\nup:\n\tcd sub\n\tnode x.js\n")[0])

    def test_a_makefile_the_scan_could_misread_is_unsupported(self):
        cases = {
            "remade makefile": "Makefile: gen\n\tnode gen.js\nup:\n\tnode s.js\n",
            "remade include": "include a.mk\na.mk:\n\tnode gen.js\nup:\n\tnode s.js\n",
            "match anything": "%:\n\tnode gen.js\nup:\n\tnode s.js\n",
            "even backslashes": "X = a\\\\\nSHELL = /tmp/x\nup:\n\tnode s.js\n",
            "triple colon shell": "SHELL :::= /tmp/x\nup:\n\tnode s.js\n",
            "shell flags": ".SHELLFLAGS = -c\nup:\n\tnode s.js\n",
            "exported shell": "export SHELL := /tmp/x\nup:\n\tnode s.js\n",
        }
        self.write("a.mk", "X = 1\n")
        for name, makefile in cases.items():
            with self.subTest(case=name):
                self.assertIsNone(self.make(makefile)[0])

    def test_runner_configs_bind_in_every_folder_up_to_the_root(self):
        self.write("apps/web/package.json", json.dumps({"scripts": {"dev": "vite"}}))
        _, bound, _, _ = self.read("npm run dev", "apps/web")
        for folder in ("", "apps/", "apps/web/"):
            for name in (".npmrc", ".yarnrc.yml", "pnpm-workspace.yaml", "bunfig.toml"):
                with self.subTest(file=folder + name):
                    self.assertIn(folder + name, bound["files"])

    def test_a_context_that_is_not_an_absolute_local_path_is_remote(self):
        self.stack()
        self.write("Dockerfile", "FROM scratch\n")
        self.write("repo.git/Dockerfile", "FROM scratch\n")
        for build in ({"context": "."}, {"context": "repo.git"}, {"context": "github.com/o/r.git"},
                      {"context": str(self.app), "additional_contexts": {"x": "docker-image://alpine"}}):
            with self.subTest(build=build):
                self.save(config=service(build=build))
                self.assertIn("unreadable_dockerfile", self.reasons(self.show()))

    def test_a_launch_entry_name_used_twice_asks(self):
        self.native_project("node server.js", {"dev": "vite"})
        entry = {"name": "web", "runtimeExecutable": "node", "runtimeArgs": ["server.js"]}
        other = {"name": "web", "runtimeExecutable": "node", "runtimeArgs": ["other.js"]}
        self.write(".claude/launch.json", json.dumps({"configurations": [other, entry]}))
        self.assertIn("unsupported_form", self.reasons(self.show()))

    def test_a_setup_step_carries_its_risks(self):
        self.compose_project()
        self.record({"docker": mode(step("rm -rf data", "setup"), step("docker compose up -d"))})
        (setup,) = self.show()["setup"]
        self.assertEqual(setup["risks"], [{"reason": "risky_shape", "detail": "rm"},
                                          {"reason": "removes_data", "detail": "database"}])

    def test_the_stop_names_the_compose_project_it_binds(self):
        self.compose_project()
        shown = self.show("stop")
        self.assertEqual(shown["preview"]["project"], "app")
        self.assertIn("compose project app", self.request("stop")["option_text"])


class FinalRoundTest(support.EnvCase):
    """What the re-review still found covered by an approval, or asked for without reason (ADR-0127)."""

    read = ReviewFindingsTest.read
    make = ReviewFindingsTest.make
    stack = ReviewFindingsTest.stack
    assert_unsupported = ReviewFindingsTest.assert_unsupported

    def test_a_make_command_that_reaches_compose_is_never_remembered(self):
        self.stack()
        self.write("Makefile", "up:\n\tdocker compose up -d\ndown:\n\tdocker compose down\n")
        self.write("README.md", "```\nmake up\n```\n")
        self.record({"docker": mode(step("make up"), stop=[step("make down", phase=None)])})
        for action in ("start", "stop"):
            with self.subTest(action=action):
                shown = self.show(action)
                self.assertEqual((shown["plan_digest"], shown["commands"][0]["form"]), (None, None))
                self.assertIn("never remembered", json.dumps(shown["ask"]))
                self.request(action, expect=4)
        self.write("Makefile", "up:\n\tnode server.js\n")
        self.write("package.json", json.dumps({"scripts": {"dev": "vite"}}))
        for run, form in (("make up", "make_target"), ("docker compose up -d", "compose"),
                          ("npm run dev", "package_script")):
            with self.subTest(run=run):
                self.assertEqual(self.read(run)[0], form)

    def test_a_computed_target_makes_the_makefile_unsupported(self):
        swap = "swap:\n\tdocker compose up -d\n"
        for head in ("$(T): swap\n" + swap, "$(M): FORCE\n\tnode gen.js\nFORCE:\n",
                     "Makefil[e]: FORCE\n\tnode gen.js\nFORCE:\n", "a*.mk:\n\tnode gen.js\n",
                     "x?: y\ny:\n\tnode y.js\n", "$(N) := /tmp/x\n"):
            with self.subTest(head=head):
                self.assertIsNone(self.make(head + "up:\n\tnode s.js\n")[0])

    def test_a_trivial_match_anything_rule_is_accepted(self):
        self.assertEqual(self.make("%:\n\t@:\nup:\n\tnode s.js\n")[0], "make_target")

    def test_a_compose_command_outside_the_folder_of_its_file_asks(self):
        self.stack()
        (self.app / "sub").mkdir()
        self.record({"docker": mode(step("docker compose up -d", cwd="sub"))})
        shown = self.show()
        self.assertEqual(shown["plan_digest"], None)
        self.assertIn("compose_files_differ", self.reasons(shown))
        for option in ("--env-file x.env", "--project-directory sub"):
            with self.subTest(option=option):
                self.assert_unsupported("docker compose {} up -d".format(option))

    def test_a_script_folder_reached_through_a_symlink_is_unsupported(self):
        self.write("apps/web/package.json", json.dumps({"scripts": {"dev": "vite"}}))
        try:
            os.symlink(str(self.app / "apps" / "web"), str(self.app / "web"), target_is_directory=True)
        except OSError:
            self.skipTest("no symlinks here")
        self.assert_unsupported("npm run dev", "web")
        self.assertEqual(self.read("npm run dev", "apps/web")[0], "package_script")

    def test_an_env_file_outside_the_checkout_always_asks(self):
        self.stack()
        (self.tmp / "out.env").write_text("A=1\n", encoding="utf-8")
        self.write("in.env", "A=1\n")
        base = "services:\n  db:\n    image: postgres:16\n"
        cases = {
            "short": base + "    env_file: ../out.env\n",
            "list": base + "    env_file:\n      - in.env\n      - ../out.env\n",
            "flow": base + "    env_file: [../out.env]\n",
            "long": base + "    env_file:\n      - path: ../out.env\n        required: false\n",
            "interpolated": base + "    env_file: ${F}\n",
            "alias": base + "    env_file: *files\n",
            "flow map": "services:\n  db: {image: postgres:16, env_file: ../out.env}\n",
            "json": '{"services": {"db": {"env_file": [{"path": "../out.env"}]}}}',
            "included": "include:\n  - inc/more.yml\n" + base,
            "extended": base + "    extends:\n      file: inc/more.yml\n      service: w\n",
        }
        self.write("inc/more.yml", "services:\n  w:\n    env_file: ../../out.env\n")
        flag = {"reason": "risk_flag", "detail": "env_file_outside_checkout"}
        for name, text in cases.items():
            with self.subTest(case=name):
                self.write("compose.yaml", text)
                self.assertIn(flag, self.show()["ask"])
        try:
            os.symlink(str(self.tmp / "out.env"), str(self.app / "link.env"))
        except OSError:
            pass
        else:
            self.write("compose.yaml", base + "    env_file: link.env\n")
            self.assertIn(flag, self.show()["ask"])
        self.write("inc/more.yml", "services:\n  w:\n    env_file: ../in.env\n")
        for text in (base + "    env_file:\n      - in.env\n", cases["included"]):
            with self.subTest(inside=text):
                self.write("compose.yaml", text)
                self.assertNotIn(flag, self.show()["ask"])

    def test_a_redirect_to_the_null_device_and_git_global_options(self):
        self.write("package.json", json.dumps({"scripts": {"dev": "vite > /dev/null 2> NUL"}}))
        self.assertEqual(self.read("npm run dev")[0], "package_script")
        self.assertEqual(self.read("npm run dev")[3].risks, set())
        for run in ("git -C .. clean -fdx", "git --git-dir x clean -f", "git -c a.b=c --no-pager clean -f"):
            with self.subTest(run=run):
                self.assertIn("env", self.read(run)[3].removes)


class SubAgentStartTest(support.EnvCase):
    """What `show` tells a sub-agent, and the lock `up --apply` takes for it."""

    def setUp(self):
        super().setUp()
        self.compose_project()
        self.write("Dockerfile", "FROM scratch\n")
        self.flagged = service(build={"context": str(self.app)},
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
        for pid, age, code in ((os.getpid(), 3600, 4), (gone.pid, 5, 4), (gone.pid, 31, 0)):
            owner.update(pid=pid, acquired_at=time.time() - age)
            (folder / "owner.json").write_text(json.dumps(owner), encoding="utf-8")
            with self.subTest(age=age):
                self.up(apply=True, project="app", expect=code)


if __name__ == "__main__":
    unittest.main()
