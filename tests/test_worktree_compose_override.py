"""The Compose protocol of ``worktree/references/docker-isolation.md``.

Compose appends an override's ``ports`` to the base list, so only a ``!override`` tag removes them. The static
checks run everywhere; the others run the documented snippets under the resolved bash (``devteam.shells``).
"""

import os
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

import devteam_support  # noqa: F401  (puts scripts/lib on sys.path)
from devteam import docker, shells

REPO = Path(__file__).resolve().parent.parent
DOC = (REPO / "skills/shared/worktree/references/docker-isolation.md").read_text(encoding="utf-8")
BASH = shells.bash_path()
SLUG = "auth/add_OAuth"


def snippet(name):
    found = re.search(r"<!-- snippet:%s -->\n```bash\n(.*?)\n```" % name, DOC, re.S)
    assert found, "docker-isolation.md lost its %r snippet" % name
    return found.group(1)


def env_block(worktree, files="docker-compose.yml"):
    block = snippet("env").replace("'<context>/<brief-title>'", "'%s'" % SLUG)
    block = re.sub(r"(?m)^WT=.*$", lambda _: "WT='%s'" % worktree, block)
    return re.sub(r"(?m)^set -- .*$", lambda _: "set -- -f '%s'" % files, block)


def can_run(probe):
    if not BASH:
        return False
    try:
        return subprocess.run([BASH, "-c", probe], capture_output=True, timeout=30).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


HAS_TOOLS = can_run("git --version && python3 -c 1")
HAS_COMPOSE = HAS_TOOLS and can_run(
    "v=$(docker compose version --short) && "
    "[ \"$(printf '2.24.4\\n%s\\n' \"${v#v}\" | sort -V | head -n 1)\" = 2.24.4 ]")


class Sandbox:
    """A repository with a linked worktree, and optionally a stub ``docker`` that logs its calls."""

    def __init__(self, case, stub_version=None, folder="My_App"):
        tmp = tempfile.TemporaryDirectory()
        case.addCleanup(tmp.cleanup)
        base = Path(tmp.name).resolve()
        self.main = base / folder
        self.wt = self.main / ".worktrees" / SLUG
        self.calls = base / "calls"
        self.env = {k: v for k, v in os.environ.items() if k not in ("COMPOSE_PROJECT_NAME", "COMPOSE_FILE")}
        self.main.mkdir()
        git = ["git", "-C", str(self.main), "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false"]
        for args in (["init", "-q"], ["commit", "-q", "--allow-empty", "-m", "i"],
                     ["worktree", "add", "-q", str(self.wt)]):
            subprocess.run(git + args, check=True, capture_output=True)
        if stub_version:
            stubs = base / "bin"
            stubs.mkdir()
            stub = stubs / "docker"
            stub.write_bytes(("#!/bin/sh\necho \"$*\" >> '%s'\n[ \"$2\" = version ] && echo %s\nexit 0\n"
                              % (self.calls.as_posix(), stub_version)).encode("utf-8"))
            stub.chmod(0o755)
            self.env["PATH"] = str(stubs) + os.pathsep + self.env["PATH"]

    def compose(self, text, name="docker-compose.yml"):
        path = self.wt / name
        path.parent.mkdir(exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def run(self, *blocks):
        return subprocess.run([BASH, "-c", "\n".join(blocks)], cwd=str(self.main), env=self.env,
                              capture_output=True, text=True, timeout=60)


class TextTest(unittest.TestCase):
    blocks = "\n".join(re.findall(r"```(?:bash|yaml)\n(.*?)\n```", DOC, re.S))

    def test_every_ports_entry_replaces_the_base_list(self):
        entries = re.findall(r"ports: *([^\\\n']*)", self.blocks)
        self.assertTrue(entries)
        for value in entries:
            self.assertTrue(value.startswith("!override"), "untagged ports entry: %r" % value)

    def test_every_compose_command_guards_the_project_name(self):
        commands = [m for m in re.findall(r"docker compose [^\n]*", self.blocks) if " version " not in m]
        self.assertGreaterEqual(len(commands), 5)
        for command in commands:
            self.assertIn('-p "${COMPOSE_PROJECT_NAME:?}"', command)

    def test_raw_teardown_keeps_volumes(self):
        self.assertNotRegex(snippet("down"), r"(\s-v\b|--volumes)")


@unittest.skipUnless(HAS_TOOLS, "needs bash, git and python3")
class GuardTest(unittest.TestCase):
    def test_an_empty_worktree_variable_stops(self):
        box = Sandbox(self, stub_version="5.0.0")
        done = box.run(env_block(""), snippet("down"))
        self.assertNotEqual(done.returncode, 0)
        self.assertFalse(box.calls.exists())

    def test_an_empty_project_name_stops_before_docker(self):
        for name in ("up", "down", "check"):
            box = Sandbox(self, stub_version="5.0.0")
            done = box.run("set -- -f x.yml", snippet(name))
            self.assertNotEqual(done.returncode, 0, name)
            self.assertFalse(box.calls.exists(), name)

    def test_compose_older_than_the_minimum_writes_no_override(self):
        box = Sandbox(self, stub_version="2.24.3")
        done = box.run(env_block(box.wt.as_posix()), snippet("override"))
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("older than 2.24.4", done.stderr)
        self.assertFalse((box.wt / "docker-compose.worktree.yml").exists())

    def test_the_name_matches_devteam_for_any_folder_name(self):
        for folder in ("plain", "Automa\u00e7\u00e3o", "UPPER.App", "with_under_score", "with space"):
            box = Sandbox(self, folder=folder)
            done = box.run(env_block(box.wt.as_posix()), 'printf %s "$COMPOSE_PROJECT_NAME"')
            checkout = docker.Checkout(None, str(box.main))
            self.assertEqual(done.stdout, docker.isolated_name(checkout, docker.norm(str(box.wt))),
                             folder + done.stderr)

    def test_a_name_compose_rejects_stops_with_no_stack(self):
        box = Sandbox(self, folder=".hidden")
        done = box.run(env_block(box.wt.as_posix()), "echo reached")
        self.assertNotEqual(done.returncode, 0)
        self.assertNotIn("reached", done.stdout)
        self.assertIn("Compose rejects", done.stderr)

    def test_the_name_is_the_one_devteam_derives(self):
        box = Sandbox(self)
        done = box.run(env_block(box.wt.as_posix()), 'printf %s "$COMPOSE_PROJECT_NAME"')
        checkout = docker.Checkout(None, str(box.main))
        self.assertEqual(done.stdout, docker.isolated_name(checkout, docker.norm(str(box.wt))), done.stderr)
        self.assertEqual(done.stdout, "my-app-wt-auth-add-oauth")


@unittest.skipUnless(HAS_COMPOSE, "needs Docker Compose >= 2.24.4 (no daemon)")
class ComposeTest(unittest.TestCase):
    BASE = (
        "services:\n"
        "  api:\n    image: a\n    ports: ['8020:80']\n"
        "  db:\n    image: a\n    ports: ['5434:5432']\n    volumes: ['data:/d']\n"
        "  debug:\n    image: a\n    profiles: [debug]\n    ports: ['9003:9003']\n"
        "volumes:\n  data: {}\n"
    )

    def stack(self, compose=BASE, name="docker-compose.yml"):
        box = Sandbox(self)
        box.compose(compose, name)
        return box, env_block(box.wt.as_posix(), name)

    def test_generated_override_publishes_nothing_and_stays_untracked(self):
        for name in ("docker-compose.yml", "infra/compose.yml"):
            box, env = self.stack(name=name)
            done = box.run(env, snippet("override"), snippet("check"), "git status --porcelain")
            self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
            self.assertNotIn("published:", done.stdout)
            self.assertNotIn("worktree.yml", done.stdout)
            written = (box.wt / "docker-compose.worktree.yml").read_text(encoding="utf-8")
            self.assertEqual(written.count("!override []"), 3)

    def test_the_check_reports_a_port_an_untagged_override_leaves(self):
        box, env = self.stack()
        box.compose("services:\n  api:\n    ports: []\n", "docker-compose.worktree.yml")
        done = box.run(env, snippet("check"))
        self.assertEqual(done.returncode, 2, done.stderr)
        self.assertIn("blocked: port api 0.0.0.0:8020", done.stdout)

    def test_the_check_blocks_what_reaches_outside_the_project(self):
        for compose, found in (
            ("services: {x: {image: a, volumes: ['store:/d']}}\nvolumes: {store: {name: main_data}}\n", "volume main_data"),
            ("services: {x: {image: a, networks: [n]}}\nnetworks: {n: {external: true, name: main_net}}\n",
             "network main_net"),
            ("services: {x: {image: a, network_mode: host}}\n", "network_mode host"),
        ):
            box, env = self.stack(compose)
            done = box.run(env, snippet("override"), snippet("check"))
            self.assertEqual(done.returncode, 2, done.stdout + done.stderr)
            self.assertIn(found, done.stdout)

    def test_the_check_blocks_writable_mounts_from_outside_the_worktree(self):
        box, env = self.stack("services: {x: {image: a}}\n")
        outside = box.main.parent / "outside"
        outside.mkdir()
        link = box.wt / "link"
        link.symlink_to(outside, target_is_directory=True)
        service = "services: {x: {image: a, volumes: ['%s']}}\n"
        local = ("services: {x: {image: a, volumes: ['store:/d']}}\n"
                 "volumes: {store: {driver_opts: {type: none, o: %s, device: '%s'}}}\n")
        for compose, blocked in (
            (service % (outside.as_posix() + ":/d"), True),
            (service % "../../..:/d", True),
            (service % "./link:/d", True),
            (service % "/var/run/docker.sock:/var/run/docker.sock:ro", True),
            (local % ("bind", outside.as_posix()), True),
            (service % (outside.as_posix() + ":/d:ro"), False),
            (service % "./src:/d", False),
            (local % ("'bind,ro'", outside.as_posix()), False),
            (local % ("bind", box.wt.as_posix()), False),
        ):
            box.compose(compose)
            done = box.run(env, snippet("override"), snippet("check"))
            self.assertEqual(done.returncode, 2 if blocked else 0, compose + done.stdout + done.stderr)

    def test_a_failing_config_fails_the_check(self):
        box, env = self.stack("services: [broken\n")
        done = box.run(env, snippet("check"))
        self.assertNotEqual(done.returncode, 0)


if __name__ == "__main__":
    unittest.main()
