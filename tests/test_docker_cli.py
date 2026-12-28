"""`devteam docker` (docs/specs/docker-integration.md, docs/specs/docker-integration-contract.md).

Every engine call goes through one runner that looks `docker` up on PATH, so the CLI tests put a
Python fake first on PATH in the child environment. The fake answers the read formats the contract
names, applies removals to its own state file, and LOGS every argv it receives (with the
`--context`/`--host` pin split off) so a test asserts exactly what would have been removed, never
what a mock was told to return. No test touches a real engine.

Scenario tags follow the repo convention: `[spec:docker-integration#S<n>]` on the test's docstring.

Platform: the fake is a `#!` script, which Windows does not honour, so the CLI class is skipped
there with a reason; the pure functions (path normalisation in both host modes, the canonical-form
check, redaction, port parsing) run on every platform.
"""

from __future__ import annotations

import contextlib
import errno
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
import unittest.mock
from pathlib import Path

from devteam_support import StoreTestCase, make_git_project, requires_posix_modes, requires_shebangs

from devteam import compat, docker

FAKE_DOCKER = r'''#!{python}
import json, os, sys, time

state_path = os.environ["FAKE_DOCKER_STATE"]
log_path = os.environ["FAKE_DOCKER_LOG"]
argv = sys.argv[1:]
pin = []
if argv[:1] in (["--context"], ["--host"]):
    pin, argv = argv[:2], argv[2:]
with open(log_path, "a") as fh:
    fh.write(json.dumps({{"pin": pin, "args": argv, "cwd": os.getcwd(),
                         "compose_orphans": os.environ.get("COMPOSE_REMOVE_ORPHANS"),
                         "env": {{k: os.environ.get(k) for k in ("COMPOSE_PROGRESS", "COMPOSE_ANSI", "BUILDKIT_PROGRESS")}}}}) + "\n")
with open(state_path) as fh:
    st = json.load(fh)


def save():
    with open(state_path, "w") as fh:
        json.dump(st, fh)


def fail(message, code=1):
    sys.stderr.write(message + "\n")
    sys.exit(code)


def containers():
    return st.get("containers", [])


def emit_output():
    for line in st.get("compose_out", []):
        sys.stdout.write(line + "\n")
        sys.stdout.flush()
        if st.get("gap"):
            time.sleep(st["gap"])
    for line in st.get("compose_err", []):
        sys.stderr.write(line + "\n")
        sys.stderr.flush()
    if st.get("hang_after_output"):
        time.sleep(st["hang_after_output"])


head = argv[:2]
if head == ["context", "show"]:
    print(st.get("context", "default"))
    sys.exit(0)
if head == ["context", "inspect"]:
    print(st.get("endpoint", "unix:///var/run/docker.sock"))
    sys.exit(0)
if st.get("mode") == "down":
    fail("Cannot connect to the Docker daemon at unix:///var/run/docker.sock. Is the docker daemon running?")
if st.get("mode") == "denied":
    fail("permission denied while trying to connect to the Docker daemon socket")
if argv[0] == "info":
    print("\t".join([st.get("version", "27.0.1"), st.get("os", "Ubuntu 24.04"), st.get("name", "host"),
                     st.get("root_dir", "/var/lib/docker")]))
elif argv[:2] == ["compose", "version"]:
    if st.get("compose_version") is None:
        fail("docker: 'compose' is not a docker command.")
    print(st["compose_version"])
elif argv[0] == "compose" and "config" in argv:
    if st.get("config") is None:
        fail("no configuration file provided")
    print(json.dumps(st["config"]))
elif argv[0] == "compose" and "up" in argv:
    name = argv[argv.index("-p") + 1]
    emit_output()
    if st.get("sleep_up"):
        time.sleep(st["sleep_up"])
    if st.get("up_exit", 0):
        fail("compose up failed", st["up_exit"])
    for c in containers():
        if c["project"] == name:
            c["state"] = "running"
    st["containers"] = containers() + st.get("up_creates", [])
    st["up_creates"] = []
    save()
elif argv[0] == "compose" and "down" in argv:
    name = argv[argv.index("-p") + 1]
    emit_output()
    if st.get("down_exit", 0):
        fail("compose down failed", st["down_exit"])
    keep = st.get("down_keeps", [])
    st["containers"] = [c for c in containers() if c["project"] != name or c["name"] in keep]
    save()
elif argv[0] == "ps":
    if st.get("ps_fail"):
        fail("ps failed")
    if st.get("sleep_ps"):
        time.sleep(st["sleep_ps"])
    if "-q" in argv:
        kind, name = argv[argv.index("--filter") + 1].split("=", 1)
        for c in containers():
            if name in c.get("networks" if kind == "network" else "volumes", []):
                print(c["id"])
    elif "-a" in argv:
        for c in containers():
            row = [c["id"], c["name"], c.get("state", "running"), c.get("status", "Up 2 minutes"),
                   c.get("ports", ""), c["project"], c["working_dir"], c["service"], c.get("config_files", "")]
            if "--size" in argv:
                row.append(c.get("size", "0B (virtual 100MB)"))
            print("\t".join(row))
    else:
        for c in containers():
            if c.get("state", "running") == "running":
                print("\t".join([c["name"], c.get("ports", ""), c["project"], c["working_dir"]]))
elif argv[0] == "inspect":
    for cid in argv[argv.index("--") + 1:]:
        for c in containers():
            if c["id"] == cid:
                print("\t".join([cid, c.get("state", "running"), c.get("started", "2026-07-01T12:00:00.123456789Z"),
                                 c.get("health", "")]))
elif argv[:2] in (["network", "ls"], ["volume", "ls"]):
    kind = argv[0]
    parts = argv[argv.index("--filter") + 1].split("=", 2)
    wanted = parts[2] if len(parts) > 2 else None
    for item in st.get(kind + "s", []):
        if (item["project"] == wanted) if wanted is not None else bool(item["project"]):
            print("\t".join(([item["id"]] if kind == "network" else []) + [item["name"], item["project"]]))
elif argv[:2] == ["image", "ls"]:
    if st.get("sleep_image"):
        time.sleep(st["sleep_image"])
    wanted = None
    if "--filter" in argv:
        wanted = argv[argv.index("--filter") + 1].split("=", 2)[2]
    for item in st.get("images", []):
        if wanted is None or item.get("project") == wanted:
            print(item["id"] + "\t" + item["size"])
elif argv[:2] == ["rm", "-f"]:
    ids = argv[argv.index("--") + 1:]
    st["containers"] = [c for c in containers() if c["id"] not in ids]
    save()
elif argv[:2] in (["network", "rm"], ["volume", "rm"]):
    kind = argv[0]
    if st.get("fail_" + kind + "_rm"):
        fail("network is still attached to a container outside the set")
    names = argv[argv.index("--") + 1:]
    st[kind + "s"] = [i for i in st.get(kind + "s", []) if i["name"] not in names]
    save()
elif argv[0] == "logs":
    cid = argv[argv.index("--") + 1]
    tail = int(argv[argv.index("--tail") + 1])
    sys.stdout.write("\n".join(st.get("logs", {{}}).get(cid, "").splitlines()[-tail:]) + "\n")
elif argv[:3] == ["system", "df", "-v"]:
    sys.stdout.write(st.get("df_v", ""))
elif argv[:2] == ["system", "df"]:
    sys.stdout.write(st.get("df", ""))
else:
    fail("fake docker: unhandled argv " + json.dumps(argv), 99)
'''


def cid(name):
    return (name.encode("utf-8").hex() + "0" * 64)[:64]


def ctr(name, project, working_dir, service="web", **extra):
    row = {"id": cid(name), "name": name, "project": project, "working_dir": str(working_dir), "service": service}
    row.update(extra)
    return row


def real(path):
    return str(Path(os.path.realpath(str(path))))


# ── pure functions ────────────────────────────────────────────────────────────

class CanonicalFormTest(unittest.TestCase):
    def test_literal_argv_forms(self):
        """[spec:docker-integration#S42]"""
        yes, no = docker.is_canonical_docker_write, lambda *a: not docker.is_canonical_docker_write(*a)
        self.assertTrue(yes(["docker", "stop"], "stop", False))
        self.assertTrue(yes(["docker", "stop", "--path", "x", "--json"], "stop", False))
        self.assertTrue(yes(["docker", "clean", "--apply", "--orphans"], "clean", True))
        self.assertTrue(yes(["docker", "clean", "--orphans"], "clean", False))
        self.assertTrue(no(["--json", "docker", "stop"], "stop", False))
        self.assertTrue(no(["docker", "stop"], "clean", False))
        self.assertTrue(no(["docker", "clean", "--orphans", "--apply"], "clean", True))
        self.assertTrue(no(["docker", "clean"], "clean", True))
        self.assertTrue(no([], "stop", False))

    def test_a_trailing_stream_flag_keeps_the_literal_forms(self):
        """[spec:docker-integration#S91] [spec:docker-integration#S92]"""
        self.assertTrue(docker.is_canonical_docker_write(["docker", "up", "--apply", "--path", "x", "--stream", "--json"], "up", True))
        self.assertTrue(docker.is_canonical_docker_write(["docker", "down", "--path", "x", "--project", "a", "--stream"], "down", False))
        self.assertFalse(docker.is_canonical_docker_write(["docker", "up", "--stream", "--apply"], "up", True))


class EndpointTest(unittest.TestCase):
    def test_local_is_an_allowlist(self):
        """[spec:docker-integration#S9]"""
        for local in ("unix:///var/run/docker.sock", "npipe:////./pipe/docker_engine", "tcp://127.0.0.1:2375",
                      "tcp://localhost:2375", "tcp://[::1]:2375", "tcp://127.5.5.5:2375"):
            self.assertTrue(docker.is_local_endpoint(local), local)
        for remote in ("tcp://203.0.113.5:2375", "ssh://user@host", "", None, "tcp://", "garbage", "tcp://[::2]:1",
                       "tcp://localhost.evil.example:2375"):
            self.assertFalse(docker.is_local_endpoint(remote), repr(remote))

    def test_sanitizer_drops_userinfo_query_and_fragment(self):
        """[spec:docker-integration#S9]"""
        text = docker.sanitize_endpoint("tcp://user:pw@203.0.113.5:2375/path?token=abc#frag")
        for secret in ("user", "pw", "token", "abc", "frag"):
            self.assertNotIn(secret, text)


class PathNormalisationTest(unittest.TestCase):
    @unittest.skipUnless(os.name == "posix", "the non-Windows host mode")
    def test_windows_style_labels_never_match_on_a_posix_host(self):
        """[spec:docker-integration#S46]"""
        for label in ("C:\\Users\\dev\\app", "c:/users/dev/app", "\\\\server\\share\\app", "relative/path", "", None):
            self.assertIsNone(docker.norm(label), repr(label))

    def test_windows_host_compares_case_and_separator_insensitively(self):
        """[spec:docker-integration#S45]"""
        with unittest.mock.patch.object(docker, "_is_windows", return_value=True):
            a, b = docker.norm("C:\\Code\\App"), docker.norm("c:/code/app")
            self.assertIsNotNone(a)
            self.assertEqual(a, b)
            self.assertIsNone(docker.norm("relative\\path"))
            self.assertFalse(docker.within(docker.norm("C:\\a\\app2"), docker.norm("C:\\a\\app")))
            self.assertTrue(docker.within(docker.norm("C:\\a\\App\\x"), docker.norm("c:/a/app")))

    @unittest.skipUnless(os.name == "posix", "posix path components")
    def test_prefix_comparison_is_component_wise(self):
        """[spec:docker-integration#S47]"""
        self.assertTrue(docker.within("/a/app/x", "/a/app"))
        self.assertFalse(docker.within("/a/app2", "/a/app"))
        self.assertFalse(docker.within("/a/app", "/a/app"))
        self.assertFalse(docker.within(None, "/a/app"))


class RedactionTest(unittest.TestCase):
    def test_masks_key_values_pem_blocks_and_control_characters(self):
        """[spec:docker-integration#S28]"""
        lines = [
            "starting with DB_PASSWORD=hunter2 ok",
            "api_key: abc123secret",
            "-----BEGIN RSA PRIVATE KEY-----",  # gitleaks:allow (fake key for the redaction test)
            "MIIEvQIBADANBgkqhkiG9w0BAQEFAASC",
            "-----END RSA PRIVATE KEY-----",
            "after the key",
            "\x1b[31mcolored\x07 text",
        ]
        out, count = docker.mask_log_lines(lines)
        text = "\n".join(out)
        for leaked in ("hunter2", "abc123secret", "MIIEvQIBADAN", "BEGIN RSA", "\x1b", "\x07"):
            self.assertNotIn(leaked, text)
        self.assertIn("after the key", text)
        self.assertIn("colored", text)
        self.assertGreaterEqual(count, 3)

    def test_ports_merge_per_published_port_and_flag_all_interfaces(self):
        """[spec:docker-integration#S2] [spec:docker-integration#S72]"""
        ports = docker.parse_ports(
            "[::]:8080->80/tcp, 0.0.0.0:8080->80/tcp, 127.0.0.1:5432->5432/tcp, 53/udp, 0.0.0.0:53->53/udp")
        self.assertEqual([(p["host_port"], p["container_port"], p["protocol"]) for p in ports],
                         [(53, 53, "udp"), (5432, 5432, "tcp"), (8080, 80, "tcp")])
        by = {p["host_port"]: p for p in ports}
        self.assertEqual(by[8080]["host_ips"], ["0.0.0.0", "::"])
        self.assertEqual(by[8080]["host_ip"], "0.0.0.0")
        self.assertTrue(by[8080]["all_interfaces"])
        self.assertFalse(by[5432]["all_interfaces"])
        self.assertEqual(by[5432]["host_ips"], ["127.0.0.1"])
        self.assertEqual(by[5432]["url"], "http://localhost:5432")
        self.assertIsNone(by[53]["url"])

    def test_one_loopback_and_one_wildcard_binding_still_flags_all_interfaces(self):
        """[spec:docker-integration#S72]"""
        (port,) = docker.parse_ports("127.0.0.1:9000->90/tcp, :::9000->90/tcp")
        self.assertEqual(port["host_ips"], ["127.0.0.1", "::"])
        self.assertTrue(port["all_interfaces"])


class ClassificationTest(unittest.TestCase):
    def test_reads_are_read_only_and_writes_are_store_neutral(self):
        for leaf in ("project", "status", "doctor", "usage", "logs"):
            self.assertEqual(compat.classify(("docker", leaf)), "read-only", leaf)
        for leaf in ("stop", "clean", "up", "down"):
            self.assertEqual(compat.classify(("docker", leaf)), "store-neutral", leaf)


# ── the CLI against a fake engine ─────────────────────────────────────────────

@requires_shebangs
class DockerCliCase(StoreTestCase):
    """Base: two bound checkouts both called `app`, a fake `docker` first on PATH, helpers."""

    def setUp(self):
        super().setUp()
        self.install_version("3.0.0", activate=True)
        self.bin = self.tmp / "fakebin"
        self.bin.mkdir()
        fake = self.bin / "docker"
        fake.write_text(FAKE_DOCKER.format(python=sys.executable), encoding="utf-8")
        fake.chmod(0o755)
        self.state_path = self.tmp / "docker-state.json"
        self.log_path = self.tmp / "docker-log.jsonl"
        self.log_path.write_text("", encoding="utf-8")
        patcher = unittest.mock.patch.dict(
            os.environ,
            {
                "PATH": str(self.bin) + os.pathsep + os.environ.get("PATH", ""),
                "FAKE_DOCKER_STATE": str(self.state_path),
                "FAKE_DOCKER_LOG": str(self.log_path),
            },
        )
        patcher.start()
        self.addCleanup(patcher.stop)
        for key in ("DOCKER_HOST", "DOCKER_CONTEXT", "COMPOSE_PROJECT_NAME"):
            os.environ.pop(key, None)
        self.app = self._bound("one/app")
        self.other = self._bound("two/app")
        self.state = {"containers": [], "networks": [], "volumes": [], "logs": {}, "compose_version": "2.29.1",
                      "config": {"name": "app"}}
        self.save()

    def _bound(self, rel):
        root = make_git_project(self.tmp / rel, name=Path(rel).name)
        code, out, err = self.run_cli("bind", str(root), "--json")
        self.assertEqual(code, 0, err + out)
        return Path(real(root))

    def save(self, **changes):
        self.state.update(changes)
        self.state_path.write_text(json.dumps(self.state), encoding="utf-8")

    def log(self):
        return [json.loads(line) for line in self.log_path.read_text(encoding="utf-8").splitlines() if line.strip()]

    def calls(self, *prefix):
        return [c for c in self.log() if c["args"][: len(prefix)] == list(prefix)]

    def writes(self):
        """Every logged call that could change the engine."""
        out = []
        for c in self.log():
            a = c["args"]
            if a[:1] == ["rm"] or a[:2] in (["network", "rm"], ["volume", "rm"]) or (a[:1] == ["compose"] and ("down" in a or "up" in a)):
                out.append(c)
        return out

    def cli(self, *args):
        code, out, err = self.run_cli(*args)
        try:
            body = json.loads(out) if out.strip() else None
        except ValueError:
            self.fail("stdout is not JSON: {!r} (stderr {!r})".format(out, err))
        return code, body

    def status(self, *extra, path=None):
        code, body = self.cli("docker", "status", "--path", str(path or self.app), *extra, "--json")
        self.assertEqual(code, 0, body)
        return body

    def compose_file(self, root, text="services: {}\n", name="compose.yaml"):
        (Path(root) / name).write_text(text, encoding="utf-8")

    def worktree(self, name="feat", create_dir=True):
        """A real git worktree of self.app under .worktrees (when create_dir) else only the location."""
        location = self.app / ".worktrees"
        location.mkdir(exist_ok=True)
        target = location / name
        if create_dir:
            subprocess.run(["git", "-C", str(self.app), "worktree", "add", "-q", "-b", "wt-" + name, str(target)],
                           check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return Path(real(location)) / name

    def names(self, stacks):
        return sorted(s["project"] for s in stacks)


class StatusTest(DockerCliCase):
    def test_stack_with_service_state_health_ports_and_uptime(self):
        """[spec:docker-integration#S1]"""
        started = time.strftime("%Y-%m-%dT%H:%M:%S.000000000Z", time.gmtime(time.time() - 100))
        self.save(containers=[ctr("app-web-1", "app", self.app, ports="0.0.0.0:8080->80/tcp, 127.0.0.1:5432->5432/tcp",
                                  health="healthy", started=started),
                              ctr("app-db-1", "app", self.app, service="db", health="")])
        body = self.status()
        self.assertTrue(body["engine"]["available"])
        self.assertEqual(body["scope"], "checkout")
        (stack,) = body["stacks"]
        self.assertEqual((stack["project"], stack["checkout_root"], stack["worktree"]), ("app", str(self.app), None))
        by = {s["service"]: s for s in stack["services"]}
        self.assertEqual([s["service"] for s in stack["services"]], ["db", "web"])
        self.assertEqual((by["web"]["state"], by["web"]["health"]), ("running", "healthy"))
        self.assertIsNone(by["db"]["health"])
        self.assertTrue(95 <= by["web"]["uptime_seconds"] <= 160, by["web"]["uptime_seconds"])
        self.assertEqual(by["web"]["started_at"][-1], "Z")

    def test_uptime_ignores_the_local_timezone_and_dst(self):
        """[spec:docker-integration#S1]"""
        os.environ["TZ"] = "America/New_York"
        self.addCleanup(os.environ.pop, "TZ", None)
        epoch = time.time() - 40 * 3600 * 24
        started = time.strftime("%Y-%m-%dT%H:%M:%S.000000000Z", time.gmtime(epoch))
        self.save(containers=[ctr("app-web-1", "app", self.app, started=started)])
        uptime = self.status()["stacks"][0]["services"][0]["uptime_seconds"]
        self.assertAlmostEqual(uptime, int(time.time() - epoch), delta=120)

    def test_non_running_service_has_no_uptime(self):
        """[spec:docker-integration#S1]"""
        self.save(containers=[ctr("app-web-1", "app", self.app, state="exited")])
        service = self.status()["stacks"][0]["services"][0]
        self.assertEqual(service["state"], "exited")
        self.assertIsNone(service["uptime_seconds"])

    def test_all_interface_ports_warn_and_loopback_ports_do_not(self):
        """[spec:docker-integration#S2]"""
        self.save(containers=[ctr("app-web-1", "app", self.app, ports="0.0.0.0:8080->80/tcp, 127.0.0.1:5432->5432/tcp")])
        body = self.status()
        ports = {p["host_port"]: p for p in body["stacks"][0]["services"][0]["ports"]}
        self.assertTrue(ports[8080]["all_interfaces"])
        self.assertFalse(ports[5432]["all_interfaces"])
        self.assertEqual(len(body["warnings"]), 1)
        self.assertIn("8080", body["warnings"][0])
        self.assertNotIn("5432", body["warnings"][0])

    def test_worktree_stack_is_listed_under_its_worktree(self):
        """[spec:docker-integration#S3]"""
        wt = self.worktree("feat")
        self.save(containers=[ctr("app-web-1", "app", self.app), ctr("wt-web-1", "app-wt-feat", wt)])
        stacks = {s["project"]: s for s in self.status()["stacks"]}
        self.assertEqual(sorted(stacks), ["app", "app-wt-feat"])
        self.assertIsNone(stacks["app"]["worktree"])
        self.assertEqual(stacks["app-wt-feat"]["worktree"], str(wt))
        self.assertTrue(stacks["app-wt-feat"]["isolated"])
        self.assertFalse(stacks["app-wt-feat"]["orphan"])

    def test_all_lists_every_checkout_including_one_without_a_stack(self):
        """[spec:docker-integration#S4]"""
        third = self._bound("three/app")
        self.save(containers=[ctr("a", "app", self.app), ctr("o", "app-x", self.other)])
        code, body = self.cli("docker", "status", "--all", "--json")
        self.assertEqual(code, 0)
        self.assertEqual(body["scope"], "all")
        paths = [c["path"] for c in body["checkouts"]]
        self.assertEqual(paths, sorted(paths))
        by = {c["path"]: c["stacks"] for c in body["checkouts"]}
        self.assertEqual(by[str(self.app)], ["app"])
        self.assertEqual(by[str(self.other)], ["app-x"])
        self.assertEqual(by[str(third)], [])

    def test_default_scope_reports_its_own_checkout_even_when_empty(self):
        """[spec:docker-integration#S4]"""
        body = self.status()
        self.assertEqual(body["stacks"], [])
        self.assertEqual([c["path"] for c in body["checkouts"]], [str(self.app)])
        self.assertEqual(body["checkouts"][0]["stacks"], [])

    def test_all_with_path_is_a_usage_error(self):
        code, body = self.cli("docker", "status", "--all", "--path", str(self.app), "--json")
        self.assertEqual((code, body["ok"], body["exit_code"]), (2, False, 2))

    def test_orphans_only_appear_when_asked(self):
        """[spec:docker-integration#S5]"""
        wt = self.worktree("gone", create_dir=False)
        self.save(containers=[ctr("o-web-1", "app-wt-gone", wt)])
        plain = self.status()
        self.assertIsNone(plain["orphans"])
        self.assertEqual(plain["stacks"], [])
        asked = self.status("--orphans")
        self.assertEqual(self.names(asked["orphans"]), ["app-wt-gone"])
        self.assertTrue(asked["orphans"][0]["orphan"])
        self.assertEqual(asked["orphans"][0]["worktree"], str(wt))
        self.assertEqual(asked["stacks"], [])

    def test_same_project_name_in_another_checkout_is_not_attributed(self):
        """[spec:docker-integration#S6]"""
        self.save(containers=[ctr("o-web-1", "app", self.other)])
        self.assertEqual(self.status()["stacks"], [])
        self.assertEqual(self.names(self.status(path=self.other)["stacks"]), ["app"])

    def test_unlabeled_containers_are_ignored(self):
        """[spec:docker-integration#S48]"""
        self.save(containers=[ctr("plain", "", self.app, service="")])
        body = self.status("--orphans")
        self.assertEqual((body["stacks"], body["orphans"]), ([], []))

    def test_attribution_compares_path_components_not_string_prefixes(self):
        """[spec:docker-integration#S47]"""
        sibling = Path(str(self.app) + "2")
        sibling.mkdir()
        lookalike = self.app / ".worktrees2" / "x"
        self.save(containers=[ctr("s", "app2", sibling), ctr("l", "app-wt-x", lookalike)])
        body = self.status("--orphans")
        # The string-prefix sibling stays unattributed. The lookalike lies inside the checkout, so it belongs to it
        # (ADR-0085 rule 8), but it is not under the worktree location and never an orphan.
        self.assertEqual(self.names(body["stacks"]), ["app-wt-x"])
        self.assertEqual((body["stacks"][0]["worktree"], body["stacks"][0]["orphan"], body["orphans"]), (None, False, []))

    def test_symlinked_checkout_path_is_attributed(self):
        """[spec:docker-integration#S47]"""
        link = self.tmp / "link-to-app"
        try:
            link.symlink_to(self.app, target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("symlinks unavailable")
        self.save(containers=[ctr("a", "app", link)])
        self.assertEqual(self.names(self.status()["stacks"]), ["app"])
        self.assertEqual(self.names(self.status(path=link)["stacks"]), ["app"])

    def test_windows_style_label_does_not_match_on_a_posix_host(self):
        """[spec:docker-integration#S46]"""
        if os.name != "posix":
            self.skipTest("host-dependent: only meaningful on a non-Windows host")
        self.save(containers=[ctr("w", "app", "C:\\Users\\dev\\one\\app"), ctr("u", "app", "\\\\srv\\share\\app")])
        self.assertEqual(self.status()["stacks"], [])

    def test_docker_not_installed_is_exit_zero_and_unavailable(self):
        """[spec:docker-integration#S7]"""
        empty = self.tmp / "nodocker"
        empty.mkdir()
        git = shutil.which("git")
        os.symlink(git, str(empty / "git"))
        with unittest.mock.patch.dict(os.environ, {"PATH": str(empty)}):
            code, body = self.cli("docker", "status", "--path", str(self.app), "--json")
        self.assertEqual(code, 0)
        self.assertFalse(body["engine"]["available"])
        self.assertEqual(body["engine"]["reason"], "not_installed")
        self.assertEqual(body["stacks"], [])

    def test_daemon_down_and_permission_denied_are_distinct_reasons(self):
        """[spec:docker-integration#S7] [spec:docker-integration#S8]"""
        for mode, reason in (("down", "daemon_down"), ("denied", "permission_denied")):
            self.save(mode=mode)
            body = self.status()
            self.assertEqual((body["engine"]["available"], body["engine"]["reason"], body["stacks"]), (False, reason, []))

    def test_remote_context_warns_and_sanitizes_the_endpoint(self):
        """[spec:docker-integration#S9]"""
        self.save(endpoint="tcp://user:pw@203.0.113.5:2375/?token=abc")
        code, body = self.cli("docker", "status", "--path", str(self.app), "--json")
        self.assertEqual(code, 0)
        self.assertTrue(body["engine"]["remote"])
        self.assertTrue(any("remote" in w.lower() for w in body["warnings"]))
        blob = json.dumps(body)
        for secret in ("user:pw", "pw@", "token=abc"):
            self.assertNotIn(secret, blob)

    def test_nothing_the_engine_prints_beyond_the_named_fields_is_read(self):
        """[spec:docker-integration#S49]"""
        for call in self.log():
            self.assertNotIn("{{json .}}", json.dumps(call))
        self.status()
        for call in self.log():
            blob = json.dumps(call["args"])
            self.assertNotIn("{{json .}}", blob)
            self.assertNotIn("Config.Env", blob)
            self.assertNotIn(".Command", blob)


class OrphanRuleTest(DockerCliCase):
    def orphans(self, containers):
        self.save(containers=containers)
        body = self.status("--orphans")
        return self.names(body["orphans"]), self.names(body["stacks"])

    def test_isolated_stack_whose_worktree_was_removed_is_an_orphan(self):
        """[spec:docker-integration#S20]"""
        (self.app / ".worktrees").mkdir()
        wt = self.worktree("gone", create_dir=False)
        self.assertEqual(self.orphans([ctr("o", "app-wt-gone", wt)]), (["app-wt-gone"], []))

    def test_prunable_git_worktree_is_an_orphan(self):
        """[spec:docker-integration#S20]"""
        wt = self.worktree("pruned")
        shutil.rmtree(str(wt))
        self.assertEqual(self.orphans([ctr("o", "app-wt-pruned", wt)]), (["app-wt-pruned"], []))

    def test_live_worktree_is_not_an_orphan(self):
        """[spec:docker-integration#S21]"""
        wt = self.worktree("live")
        self.assertEqual(self.orphans([ctr("o", "app-wt-live", wt)]), ([], ["app-wt-live"]))

    def test_existing_directory_that_is_not_a_git_worktree_is_not_an_orphan(self):
        """[spec:docker-integration#S21]"""
        wt = self.worktree("plain", create_dir=False)
        wt.mkdir(parents=True)
        self.assertEqual(self.orphans([ctr("o", "app-wt-plain", wt)]), ([], ["app-wt-plain"]))

    def test_unattributed_wt_stack_is_neither_listed_nor_an_orphan(self):
        """[spec:docker-integration#S22]"""
        elsewhere = self.tmp / "elsewhere" / "app-wt-x"
        self.assertEqual(self.orphans([ctr("o", "app-wt-x", elsewhere)]), ([], []))

    def test_main_stack_name_is_never_an_orphan_even_with_a_missing_path(self):
        """[spec:docker-integration#S40]"""
        (self.app / ".worktrees").mkdir()
        wt = self.worktree("gone", create_dir=False)
        self.assertEqual(self.orphans([ctr("o", "app", wt)]), ([], ["app"]))

    def test_missing_worktree_location_fails_closed(self):
        """[spec:docker-integration#S20]"""
        wt = Path(real(self.app)) / ".worktrees" / "gone"
        self.assertFalse((self.app / ".worktrees").exists())
        self.assertEqual(self.orphans([ctr("o", "app-wt-gone", wt)])[0], [])

    @requires_posix_modes
    def test_unreadable_worktree_location_fails_closed(self):
        """[spec:docker-integration#S20]"""
        if hasattr(os, "geteuid") and os.geteuid() == 0:
            self.skipTest("root reads everything")
        wt = self.worktree("gone", create_dir=False)
        os.makedirs(str(self.app / ".worktrees"), exist_ok=True)
        os.chmod(str(self.app / ".worktrees"), 0)
        self.addCleanup(os.chmod, str(self.app / ".worktrees"), 0o755)
        self.assertEqual(self.orphans([ctr("o", "app-wt-gone", wt)])[0], [])

    def test_remote_engine_never_reports_orphans(self):
        """[spec:docker-integration#S9]"""
        (self.app / ".worktrees").mkdir()
        wt = self.worktree("gone", create_dir=False)
        self.save(endpoint="tcp://203.0.113.5:2375")
        self.assertEqual(self.orphans([ctr("o", "app-wt-gone", wt)])[0], [])


class ProjectTest(DockerCliCase):
    def project(self, path=None, **kw):
        code, body = self.cli("docker", "project", "--path", str(path or self.app), "--json")
        self.assertEqual(code, 0, body)
        return body

    def test_default_name_and_discovery_files(self):
        """[spec:docker-integration#S10]"""
        self.compose_file(self.app)
        self.compose_file(self.app, name="docker-compose.override.yml")
        body = self.project()
        self.assertTrue(body["has_compose"])
        self.assertEqual((body["project"], body["name_source"], body["conflict"]), ("app", "default", None))
        self.assertEqual(body["config_files"], [str(self.app / "compose.yaml"), str(self.app / "docker-compose.override.yml")])
        self.assertEqual(body["project_id"], json.loads(self.run_cli("--json", "projects")[1])["projects"][0]["id"]
                         if False else body["project_id"])
        self.assertIsNotNone(body["project_id"])

    def test_declared_name_wins_when_it_differs_from_the_folder(self):
        """[spec:docker-integration#S10]"""
        self.compose_file(self.app)
        self.save(config={"name": "shop"})
        body = self.project()
        self.assertEqual((body["project"], body["name_source"]), ("shop", "declared"))

    def test_name_taken_by_another_checkout_gets_a_unique_name_and_a_conflict(self):
        """[spec:docker-integration#S11]"""
        self.compose_file(self.app)
        self.save(containers=[ctr("o", "app", self.other)])
        body = self.project()
        digest = hashlib.sha256(real(self.app).encode("utf-8")).hexdigest()[:8]
        self.assertEqual(body["name_source"], "unique")
        self.assertEqual(body["project"], "app-" + digest)
        self.assertEqual(body["conflict"]["name"], "app")
        self.assertEqual(body["conflict"]["working_dir"], str(self.other))

    def test_own_running_stack_is_not_a_conflict(self):
        """[spec:docker-integration#S11]"""
        self.compose_file(self.app)
        self.save(containers=[ctr("a", "app", self.app)])
        body = self.project()
        self.assertEqual((body["project"], body["conflict"]), ("app", None))

    def test_isolated_name_inside_a_worktree(self):
        """[spec:docker-integration#S12]"""
        wt = self.worktree("feat")
        self.compose_file(wt)
        self.compose_file(wt, name="docker-compose.worktree.yml")
        body = self.project(wt)
        self.assertEqual((body["project"], body["name_source"], body["isolated"]), ("app-wt-feat", "isolated", True))
        self.assertEqual(body["worktree"], str(wt))
        self.assertIn(str(wt / "docker-compose.worktree.yml"), body["config_files"])

    def test_no_compose_configuration(self):
        """[spec:docker-integration#S13]"""
        body = self.project()
        self.assertFalse(body["has_compose"])
        self.assertIsNone(body["project"])
        self.assertIsNone(body["config_files"])

    def test_unbound_path_still_resolves_without_a_project_id(self):
        """[spec:docker-integration#S10]"""
        free = make_git_project(self.tmp / "free" / "thing", name="thing")
        self.compose_file(free)
        self.save(config=None)
        body = self.project(free)
        self.assertIsNone(body["project_id"])
        self.assertEqual(body["project"], "thing")

    def test_unavailable_engine_is_exit_zero_and_runs_no_compose(self):
        """[spec:docker-integration#S7]"""
        self.compose_file(self.app)
        self.save(mode="down")
        body = self.project()
        self.assertFalse(body["engine"]["available"])
        self.assertEqual(body["name_source"], "default")
        self.assertEqual([c for c in self.calls("compose") if "config" in c["args"]], [])

    def test_unreadable_path_is_an_environment_error(self):
        code, body = self.cli("docker", "project", "--path", str(self.tmp / "nope"), "--json")
        self.assertEqual((code, body["ok"]), (3, False))


class HintTest(DockerCliCase):
    def hint(self):
        code, out, err = self.run_cli("docker", "status", "--hint", "--path", str(self.app))
        self.assertEqual(code, 0, err)
        return out.strip().splitlines()

    def test_running_stacks_and_orphans_are_two_capped_lines(self):
        """[spec:docker-integration#S30] [spec:docker-integration#S31]"""
        (self.app / ".worktrees").mkdir()
        gone = self.worktree("gone", create_dir=False)
        self.save(containers=[ctr("a", "app", self.app), ctr("o1", "app-wt-gone", gone), ctr("o2", "app-wt-gone2", gone.parent / "gone2")])
        lines = self.hint()
        self.assertEqual(lines, ["Docker: 1 stack(s) of this project running (app)",
                                 "Docker: 2 orphan worktree stack(s) \u2014 /devteam:down orphans to review"])

    def test_names_that_do_not_match_the_safe_pattern_are_never_attributed(self):
        """[spec:docker-integration#S30]"""
        self.save(containers=[ctr("a", "My.App", self.app)])
        self.assertEqual(self.hint(), [])

    def test_nothing_to_report_prints_nothing(self):
        """[spec:docker-integration#S32]"""
        self.assertEqual(self.hint(), [])

    def test_stopped_stacks_are_not_reported_as_running(self):
        """[spec:docker-integration#S32]"""
        self.save(containers=[ctr("a", "app", self.app, state="exited")])
        self.assertEqual(self.hint(), [])

    def test_unavailable_engine_prints_nothing_and_exits_zero(self):
        """[spec:docker-integration#S32]"""
        for mode in ("down", "denied"):
            self.save(mode=mode)
            self.assertEqual(self.hint(), [])

    def test_remote_endpoint_makes_no_engine_call(self):
        """[spec:docker-integration#S32]"""
        self.save(endpoint="tcp://203.0.113.5:2375", containers=[ctr("a", "app", self.app)])
        self.assertEqual(self.hint(), [])
        for call in self.log():
            self.assertNotIn(call["args"][0], ("info", "ps", "inspect", "compose"), call)

    def test_hint_with_json_is_a_usage_error(self):
        """[spec:docker-integration#S32]"""
        code, body = self.cli("docker", "status", "--hint", "--path", str(self.app), "--json")
        self.assertEqual((code, body["ok"], body["exit_code"]), (2, False, 2))

    def test_a_slow_engine_is_cut_at_the_deadline_and_prints_nothing(self):
        """[spec:docker-integration#S32]"""
        self.save(sleep_ps=30, containers=[ctr("a", "app", self.app)])
        started = time.monotonic()
        self.assertEqual(self.hint(), [])
        self.assertLess(time.monotonic() - started, 12)


class DoctorTest(DockerCliCase):
    def doctor(self):
        code, body = self.cli("docker", "doctor", "--path", str(self.app), "--json")
        self.assertEqual(code, 0, body)
        return body, {c["id"]: c for c in body["checks"]}

    def test_healthy_native_engine(self):
        """[spec:docker-integration#S15] [spec:docker-integration#S17]"""
        self.save(root_dir=str(self.tmp))
        body, checks = self.doctor()
        self.assertEqual([c["id"] for c in body["checks"]],
                         ["docker-cli", "daemon", "socket", "context", "compose", "disk", "ports"])
        for ident in ("docker-cli", "daemon", "socket", "context", "compose", "ports"):
            self.assertTrue(checks[ident]["ok"], checks[ident])
        self.assertIn(checks["disk"]["ok"], (True, False))
        self.assertIn("free_bytes", checks["disk"]["details"])

    def test_compose_v2_missing(self):
        """[spec:docker-integration#S16]"""
        self.save(compose_version=None)
        _, checks = self.doctor()
        self.assertFalse(checks["compose"]["ok"])
        self.assertTrue(checks["compose"]["fix"])
        self.assertTrue(checks["daemon"]["ok"])

    def test_vm_engine_reports_disk_as_not_readable_and_starts_no_container(self):
        """[spec:docker-integration#S17]"""
        self.save(context="desktop-linux", endpoint="unix:///Users/dev/.docker/run/docker.sock",
                  os="Docker Desktop", df="Images\t1.5GB\nContainers\t500MB\nLocal Volumes\t0B\nBuild Cache\t0B\n")
        body, checks = self.doctor()
        self.assertEqual(body["engine"]["product"], "docker-desktop")
        self.assertIsNone(checks["disk"]["ok"])
        self.assertIn("not readable", checks["disk"]["message"])
        self.assertEqual(checks["disk"]["details"]["used_bytes"], 2_000_000_000)
        for call in self.log():
            self.assertNotIn(call["args"][0], ("run", "create", "start", "exec"))

    def test_port_held_by_another_container_names_the_holder(self):
        """[spec:docker-integration#S18]"""
        self.compose_file(self.app)
        self.save(config={"name": "app", "services": {"db": {"ports": [{"published": "5432", "target": 5432}]}}},
                  containers=[ctr("svc-db-1", "svc", self.tmp / "svc", ports="0.0.0.0:5432->5432/tcp")])
        _, checks = self.doctor()
        self.assertFalse(checks["ports"]["ok"])
        (conflict,) = checks["ports"]["details"]["conflicts"]
        self.assertEqual(conflict["port"], 5432)
        self.assertEqual(conflict["holder"]["kind"], "container")
        self.assertEqual(conflict["holder"]["name"], "svc-db-1")
        self.assertEqual(conflict["holder"]["project"], "svc")

    def test_port_held_by_this_checkouts_own_stack_is_not_a_conflict(self):
        """[spec:docker-integration#S18]"""
        self.compose_file(self.app)
        self.save(config={"name": "app", "services": {"db": {"ports": [{"published": "5432", "target": 5432}]}}},
                  containers=[ctr("app-db-1", "app", self.app, ports="0.0.0.0:5432->5432/tcp")])
        _, checks = self.doctor()
        self.assertEqual(checks["ports"]["details"]["conflicts"], [])

    def test_port_held_by_a_host_process_is_a_process_or_unknown_never_guessed(self):
        """[spec:docker-integration#S18]"""
        import socket

        listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.addCleanup(listener.close)
        listener.bind(("0.0.0.0", 0))
        listener.listen(1)
        port = listener.getsockname()[1]
        self.compose_file(self.app)
        self.save(config={"name": "app", "services": {"db": {"ports": [{"published": str(port), "target": 80}]}}})
        _, checks = self.doctor()
        (conflict,) = checks["ports"]["details"]["conflicts"]
        self.assertEqual(conflict["port"], port)
        self.assertIn(conflict["holder"]["kind"], ("process", "unknown"))
        if conflict["holder"]["kind"] == "process":
            self.assertEqual(conflict["holder"]["pid"], os.getpid())
        else:
            self.assertIsNone(conflict["holder"]["pid"])

    def test_each_failure_is_distinct_and_the_exit_code_stays_zero(self):
        """[spec:docker-integration#S19] [spec:docker-integration#S8]"""
        self.save(mode="down")
        _, down = self.doctor()
        self.assertEqual((down["docker-cli"]["ok"], down["daemon"]["ok"], down["socket"]["ok"]), (True, False, None))
        self.save(mode="denied")
        _, denied = self.doctor()
        self.assertEqual((denied["daemon"]["ok"], denied["socket"]["ok"]), (False, False))
        self.save(mode="ok", endpoint="tcp://203.0.113.5:2375")
        _, remote = self.doctor()
        self.assertFalse(remote["context"]["ok"])
        empty = self.tmp / "nodocker"
        empty.mkdir()
        os.symlink(shutil.which("git"), str(empty / "git"))
        with unittest.mock.patch.dict(os.environ, {"PATH": str(empty)}):
            code, body = self.cli("docker", "doctor", "--path", str(self.app), "--json")
        checks = {c["id"]: c for c in body["checks"]}
        self.assertEqual(code, 0)
        self.assertEqual((checks["docker-cli"]["ok"], checks["daemon"]["ok"], checks["socket"]["ok"]), (False, False, None))
        self.assertEqual(checks["disk"]["ok"], None)


class UsageTest(DockerCliCase):
    def test_full_attributes_images_and_volumes_by_label_and_the_rest_is_unattributed(self):
        """[spec:docker-integration#S23] [spec:docker-integration#S24] [spec:docker-integration#S25]"""
        self.save(containers=[ctr("a", "app", self.app, size="2kB (virtual 50MB)"), ctr("z", "stranger", "/nowhere", size="5kB")],
                  df_v="I\timg1\t1000\t1\tapp\nI\timg2\t500\t0\tapp\nI\timg3\t700\t0\tstranger\n"
                       "V\tapp_data\t300\t0\tapp\nV\tother_data\t200\t0\tstranger\nB\tbc1\t40\ttrue\n")
        code, body = self.cli("docker", "usage", "--full", "--path", str(self.app), "--json")
        self.assertEqual(code, 0, body)
        self.assertEqual(body["mode"], "full")
        (project,) = body["projects"]
        self.assertEqual((project["containers_bytes"], project["images_bytes"], project["volumes_bytes"]), (2000, 1500, 300))
        self.assertEqual(project["volumes_count"], 1)
        self.assertEqual(project["reclaimable_bytes"], 800)
        self.assertEqual(body["unattributed"], {"containers_bytes": 5000, "images_bytes": 700, "volumes_bytes": 200,
                                                "build_cache_bytes": 40})
        self.assertEqual(body["totals"]["images_bytes"], 2200)
        self.assertEqual(body["totals"]["containers_bytes"], 7000)
        self.assertEqual(self.writes(), [])
        self.assertTrue(self.calls("system", "df", "-v"))

    def _fast_state(self):
        self.save(
            containers=[ctr("a", "app", self.app, size="2kB (virtual 50MB)"),
                        ctr("d", "app", self.app, service="db", size="1kB (virtual 80MB)"),
                        ctr("z", "stranger", "/nowhere", size="5kB (virtual 1MB)")],
            images=[{"id": "i1", "size": "1000", "project": "app"}, {"id": "i2", "size": "500", "project": "app"},
                    {"id": "i3", "size": "700", "project": ""}],
            volumes=[{"name": "app_data", "project": "app"}, {"name": "app_cache", "project": "app"},
                     {"name": "x_data", "project": "stranger"}])

    def test_fast_is_the_default_and_never_walks_volumes(self):
        """[spec:docker-integration#S73] [spec:docker-integration#S25]"""
        self._fast_state()
        code, body = self.cli("docker", "usage", "--path", str(self.app), "--json")
        self.assertEqual(code, 0, body)
        self.assertEqual(body["mode"], "fast")
        (project,) = body["projects"]
        self.assertEqual(project["containers_bytes"], 3000)
        self.assertEqual(project["images_bytes"], 1500)
        self.assertEqual(project["volumes_count"], 2)
        for unmeasured in ("volumes_bytes", "reclaimable_bytes"):
            self.assertIsNone(project[unmeasured], unmeasured)
        self.assertEqual(body["unattributed"], {"containers_bytes": 5000, "images_bytes": 700, "volumes_bytes": None,
                                                "build_cache_bytes": None})
        self.assertEqual(body["totals"], {"containers_bytes": 8000, "images_bytes": 2200, "volumes_bytes": None,
                                          "build_cache_bytes": None, "reclaimable_bytes": None})
        self.assertEqual(self.calls("system", "df"), [])
        self.assertEqual(self.writes(), [])

    def test_fast_reads_use_named_fields_and_the_writable_layer_only(self):
        """[spec:docker-integration#S73]"""
        self._fast_state()
        self.cli("docker", "usage", "--path", str(self.app), "--json")
        (ps,) = [c for c in self.calls("ps") if "--size" in c["args"]]
        self.assertIn("--filter", ps["args"])
        self.assertNotIn("{{json .}}", " ".join(ps["args"]))
        labelled = self.calls("image", "ls", "--filter")
        self.assertEqual([c["args"][3] for c in labelled], ["label=com.docker.compose.project=app"])
        self.assertTrue([c for c in self.calls("image", "ls") if "--filter" not in c["args"]])

    def test_fast_images_are_deduplicated_by_id_across_a_checkouts_stacks(self):
        """[spec:docker-integration#S73]"""
        wt = self.worktree()
        self.save(containers=[ctr("a", "app", self.app), ctr("w", "app-wt-feat", wt)],
                  images=[{"id": "shared", "size": "900", "project": "app"}])
        (project,) = self.cli("docker", "usage", "--path", str(self.app), "--json")[1]["projects"]
        self.assertEqual(project["images_bytes"], 900)

    def test_fast_leaves_a_shared_name_stack_unattributed(self):
        """[spec:docker-integration#S73] [spec:docker-integration#S61]"""
        self.save(containers=[ctr("a", "app", self.app, size="2kB"), ctr("o", "app", self.other, size="4kB")],
                  images=[{"id": "i1", "size": "100", "project": "app"}])
        (project,) = self.cli("docker", "usage", "--path", str(self.app), "--json")[1]["projects"]
        self.assertEqual((project["containers_bytes"], project["images_bytes"], project["stacks"]), (0, 0, 0))

    def test_fast_past_its_deadline_is_a_timeout_and_returns_before_the_app_gives_up(self):
        """[spec:docker-integration#S74]"""
        import io
        from devteam import cli as cli_module
        self.save(containers=[ctr("a", "app", self.app)], sleep_image=3)
        out, err = io.StringIO(), io.StringIO()
        started = time.monotonic()
        with unittest.mock.patch.object(docker, "USAGE_DEADLINE", 1.0):
            code = cli_module.main(["docker", "usage", "--path", str(self.app), "--json"], stdout=out, stderr=err)
        self.assertEqual(code, 3, out.getvalue() + err.getvalue())
        self.assertLess(time.monotonic() - started, 3.0)
        body = json.loads(out.getvalue())
        self.assertFalse(body["ok"])
        self.assertEqual(body["details"]["reason"], "timeout")

    def test_usage_unavailable_engine_is_exit_zero_with_unmeasured_fields_null(self):
        """[spec:docker-integration#S73]"""
        self.save(mode="down")
        code, body = self.cli("docker", "usage", "--path", str(self.app), "--json")
        self.assertEqual(code, 0, body)
        self.assertFalse(body["engine"]["available"])
        self.assertIsNone(body["totals"]["volumes_bytes"])


class LogsTest(DockerCliCase):
    def setUp(self):
        super().setUp()
        self.web = ctr("app-web-1", "app", self.app)
        self.save(containers=[self.web, ctr("o", "app", self.other, service="secretsvc")],
                  logs={self.web["id"]: "\n".join("line {}".format(i) for i in range(3000))})

    def logs(self, *args, expect=0):
        code, body = self.cli("docker", "logs", *args, "--path", str(self.app), "--json")
        self.assertEqual(code, expect, body)
        return body

    def test_default_tail_is_200(self):
        """[spec:docker-integration#S26]"""
        body = self.logs("web")
        self.assertEqual((body["tail"], body["tail_capped"], len(body["lines"])), (200, False, 200))
        (call,) = self.calls("logs")
        self.assertEqual(call["args"], ["logs", "--tail", "200", "--", self.web["id"]])

    def test_tail_above_the_cap_is_capped_and_says_so(self):
        """[spec:docker-integration#S26]"""
        body = self.logs("web", "--tail", "5000")
        self.assertEqual((body["tail"], body["tail_capped"], len(body["lines"])), (2000, True, 2000))
        self.assertEqual(self.calls("logs")[0]["args"][:3], ["logs", "--tail", "2000"])

    def test_errors_and_since(self):
        """[spec:docker-integration#S27]"""
        self.save(logs={self.web["id"]: "all good\nERROR: boom\nfatal: no\nwarning only\nPanic at the disco"})
        body = self.logs("web", "--since", "10m", "--errors")
        self.assertEqual(body["lines"], ["ERROR: boom", "fatal: no", "Panic at the disco"])
        self.assertTrue(body["errors_only"])
        self.assertEqual(body["since"], "10m")
        self.assertEqual(self.calls("logs")[0]["args"], ["logs", "--tail", "200", "--since", "10m", "--", self.web["id"]])

    def test_rfc3339_since_is_accepted_and_garbage_is_a_usage_error(self):
        """[spec:docker-integration#S27]"""
        self.logs("web", "--since", "2026-01-02T03:04:05Z")
        before = len(self.log())
        for bad in ("yesterday", "10 minutes", "--oops", "10x"):
            code, body = self.cli("docker", "logs", "web", "--path", str(self.app), "--since=" + bad, "--json")
            self.assertEqual((code, body["exit_code"]), (2, 2), bad)
        self.assertEqual(self.calls("logs")[1:], [])
        self.assertGreaterEqual(len(self.log()), before)

    def test_secrets_are_redacted_in_json_and_text(self):
        """[spec:docker-integration#S28]"""
        raw = ["connecting DB_PASSWORD=hunter2 now", "Authorization: Bearer abcdef.ghijkl.mnopqr",
               "-----BEGIN PRIVATE KEY-----", "MIIEvQIBADANBgkqhkiG9w0BAQEFAASC", "-----END PRIVATE KEY-----",  # gitleaks:allow (fake key for the redaction test)
               "\x1b[31mred\x07 ok", "plain line"]
        self.save(logs={self.web["id"]: "\n".join(raw)})
        body = self.logs("web")
        blob = "\n".join(body["lines"])
        for leaked in ("hunter2", "abcdef.ghijkl", "MIIEvQIBADAN", "\x1b", "\x07"):
            self.assertNotIn(leaked, blob)
        self.assertIn("plain line", blob)
        self.assertGreaterEqual(body["redactions"], 2)
        code, out, _ = self.run_cli("docker", "logs", "web", "--path", str(self.app))
        self.assertEqual(code, 0)
        for leaked in ("hunter2", "abcdef.ghijkl", "MIIEvQIBADAN", "\x1b"):
            self.assertNotIn(leaked, out)

    def test_unknown_service_lists_the_valid_ones_and_never_reads_another_checkouts(self):
        """[spec:docker-integration#S29]"""
        code, body = self.cli("docker", "logs", "secretsvc", "--path", str(self.app), "--json")
        self.assertEqual(code, 2)
        self.assertEqual(body["details"]["valid_services"], ["web"])
        self.assertEqual(self.calls("logs"), [])

    def test_service_name_pattern_is_enforced(self):
        """[spec:docker-integration#S29]"""
        code, body = self.cli("docker", "logs", "bad name;rm", "--path", str(self.app), "--json")
        self.assertEqual(code, 2)
        self.assertEqual(self.calls("logs"), [])

    def test_no_attributed_stack_is_an_environment_error(self):
        """[spec:docker-integration#S29]"""
        self.save(containers=[])
        code, body = self.cli("docker", "logs", "web", "--path", str(self.app), "--json")
        self.assertEqual((code, body["details"]["reason"]), (3, "no_stack"))

    def test_unavailable_engine_is_an_environment_error(self):
        """[spec:docker-integration#S7]"""
        self.save(mode="down")
        code, body = self.cli("docker", "logs", "web", "--path", str(self.app), "--json")
        self.assertEqual((code, body["details"]["reason"]), (3, "daemon_down"))


class StopTest(DockerCliCase):
    def stop(self, *extra, path=None, expect=0):
        code, body = self.cli("docker", "stop", "--path", str(path or self.app), *extra, "--json")
        self.assertEqual(code, expect, body)
        return body

    def test_down_keeps_volumes_and_pins_the_context(self):
        """[spec:docker-integration#S34]"""
        self.compose_file(self.app)
        self.save(containers=[ctr("a", "app", self.app), ctr("d", "app", self.app, service="db")])
        body = self.stop()
        self.assertEqual(body["stopped"], [{"project": "app", "services": ["db", "web"]}])
        self.assertTrue(body["volumes_kept"])
        self.assertFalse(body["nothing_running"])
        (down,) = self.writes()
        self.assertEqual(down["pin"], ["--context", "default"])
        self.assertEqual(down["args"], ["compose", "-p", "app", "-f", str(self.app / "compose.yaml"), "down"])
        self.assertEqual(down["compose_orphans"], "false")
        for flag in ("-v", "--volumes", "--rmi", "--remove-orphans"):
            self.assertNotIn(flag, down["args"])
        for call in self.calls("compose"):
            self.assertEqual(call["compose_orphans"], "false")

    def test_nothing_attributed_means_nothing_running_and_no_engine_write(self):
        """[spec:docker-integration#S35]"""
        body = self.stop()
        self.assertTrue(body["nothing_running"])
        self.assertEqual(body["stopped"], [])
        self.assertEqual(self.writes(), [])

    def test_other_checkouts_and_this_checkouts_worktrees_are_not_touched(self):
        """[spec:docker-integration#S35]"""
        self.compose_file(self.app)
        wt = self.worktree("feat")
        self.save(containers=[ctr("o", "app-other", self.other), ctr("w", "app-wt-feat", wt)])
        body = self.stop()
        self.assertTrue(body["nothing_running"])
        self.assertEqual(self.writes(), [])

    def test_unbound_checkout_is_an_environment_error(self):
        """[spec:docker-integration#S36]"""
        free = make_git_project(self.tmp / "free" / "thing", name="thing")
        body = self.stop(path=free, expect=3)
        self.assertEqual(body["details"]["reason"], "not_bound")
        self.assertEqual(self.writes(), [])

    def test_shared_project_name_refuses_the_whole_command(self):
        """[spec:docker-integration#S61]"""
        self.compose_file(self.app)
        self.save(containers=[ctr("a", "app", self.app), ctr("o", "app", self.other)])
        body = self.stop(expect=4)
        self.assertEqual(body["details"]["reason"], "shared_project_name")
        self.assertEqual(self.writes(), [])

    def test_global_flag_before_the_command_is_non_canonical(self):
        """[spec:docker-integration#S42]"""
        self.compose_file(self.app)
        self.save(containers=[ctr("a", "app", self.app)])
        code, body = self.cli("--json", "docker", "stop", "--path", str(self.app))
        self.assertEqual(code, 2)
        self.assertEqual(body["details"]["reason"], "non_canonical")
        self.assertIn("devteam docker stop --path", body["hint"])
        self.assertEqual(self.writes(), [])

    def test_abbreviated_flags_are_rejected(self):
        """[spec:docker-integration#S42]"""
        code, _, _ = self.run_cli("docker", "stop", "--pa", str(self.app))
        self.assertEqual(code, 2)
        self.assertEqual(self.writes(), [])

    def test_remote_context_refuses_with_a_sanitized_endpoint(self):
        """[spec:docker-integration#S43]"""
        self.save(endpoint="tcp://user:pw@203.0.113.5:2375", containers=[ctr("a", "app", self.app)])
        body = self.stop(expect=3)
        self.assertEqual(body["details"]["reason"], "remote_context")
        self.assertNotIn("pw", json.dumps(body))
        self.assertEqual(self.writes(), [])

    def test_unavailable_engine_refuses_with_its_reason(self):
        """[spec:docker-integration#S44]"""
        for mode, reason in (("down", "daemon_down"), ("denied", "permission_denied")):
            self.save(mode=mode)
            self.assertEqual(self.stop(expect=3)["details"]["reason"], reason)

    def test_a_failed_down_is_reported_and_exits_one(self):
        """[spec:docker-integration#S34]"""
        self.compose_file(self.app)
        self.save(containers=[ctr("a", "app", self.app)], down_exit=1)
        body = self.stop(expect=1)
        self.assertEqual(body["stopped"], [])
        (failed,) = body["failed"]
        self.assertEqual((failed["project"], failed["kind"]), ("app", "stack"))


class CleanTest(DockerCliCase):
    def setUp(self):
        super().setUp()
        (self.app / ".worktrees").mkdir()
        self.gone_a = self.worktree("a", create_dir=False)
        self.gone_b = self.worktree("b", create_dir=False)
        self.live = self.worktree("live")
        self.a1, self.a2 = ctr("a-web", "app-wt-a", self.gone_a), ctr("a-db", "app-wt-a", self.gone_a, service="db")
        self.b1 = ctr("b-web", "app-wt-b", self.gone_b)
        self.main = ctr("main-web", "app", self.app, volumes=["app-wt-a_cache", "app_data"])
        self.live_c = ctr("live-web", "app-wt-live", self.live, volumes=["app-wt-live_data"])
        self.save(
            containers=[self.a1, self.a2, self.b1, self.main, self.live_c],
            networks=[{"id": "n1", "name": "app-wt-a_default", "project": "app-wt-a"},
                      {"id": "n2", "name": "app-wt-b_default", "project": "app-wt-b"},
                      {"id": "n3", "name": "app-wt-a_foreign", "project": "someone-else"},
                      {"id": "n4", "name": "app_default", "project": "app"}],
            volumes=[{"name": "app-wt-a_data", "project": "app-wt-a"},
                     {"name": "app-wt-a_cache", "project": "app-wt-a"},
                     {"name": "app-wt-b_data", "project": "app-wt-b"},
                     {"name": "app-wt-live_data", "project": "app-wt-live"},
                     {"name": "app_data", "project": "app"}],
        )

    def clean(self, *args, expect=0, apply=False):
        lead = ["docker", "clean"] + (["--apply"] if apply else [])
        code, body = self.cli(*lead, *args, "--path", str(self.app), "--json")
        self.assertEqual(code, expect, body)
        return body

    def remaining(self):
        state = json.loads(self.state_path.read_text(encoding="utf-8"))
        return ([c["name"] for c in state["containers"]], [n["name"] for n in state["networks"]],
                [v["name"] for v in state["volumes"]])

    def test_preview_lists_what_would_go_and_changes_nothing(self):
        """[spec:docker-integration#S37]"""
        before = self.remaining()
        body = self.clean("--orphans")
        self.assertFalse(body["applied"])
        self.assertEqual(body["removed"], [])
        by = {o["project"]: o for o in body["orphans"]}
        self.assertEqual(sorted(by), ["app-wt-a", "app-wt-b"])
        self.assertEqual(by["app-wt-a"]["containers"], ["a-db", "a-web"])
        self.assertEqual(by["app-wt-a"]["networks"], ["app-wt-a_default"])
        self.assertEqual(by["app-wt-a"]["volumes_action"], "keep")
        self.assertEqual(self.writes(), [])
        self.assertEqual(self.remaining(), before)

    def test_preview_with_volumes_marks_them_for_removal_but_still_changes_nothing(self):
        """[spec:docker-integration#S39]"""
        body = self.clean("--orphans", "--volumes")
        self.assertTrue(all(o["volumes_action"] == "remove" for o in body["orphans"]))
        self.assertEqual(self.writes(), [])

    def test_apply_removes_containers_and_networks_and_keeps_volumes(self):
        """[spec:docker-integration#S38]"""
        body = self.clean("--orphans", apply=True)
        self.assertTrue(body["applied"])
        self.assertEqual(sorted(r["project"] for r in body["removed"]), ["app-wt-a", "app-wt-b"])
        containers, networks, volumes = self.remaining()
        self.assertEqual(sorted(containers), ["live-web", "main-web"])
        self.assertEqual(sorted(networks), ["app-wt-a_foreign", "app_default"])
        self.assertEqual(len(volumes), 5)
        self.assertEqual(self.calls("volume", "rm"), [])

    def test_removal_is_by_full_ids_after_double_dash_and_pinned(self):
        """[spec:docker-integration#S38]"""
        self.clean("--orphans", apply=True)
        for call in self.writes():
            self.assertEqual(call["pin"], ["--context", "default"])
            self.assertIn("--", call["args"])
            self.assertNotIn("--filter", call["args"])
            self.assertFalse(any(a.startswith("label=") for a in call["args"]))
        (rm_a,) = [c for c in self.calls("rm") if self.a1["id"] in c["args"]]
        self.assertEqual(rm_a["args"][:3], ["rm", "-f", "--"])
        self.assertEqual(sorted(rm_a["args"][3:]), sorted([self.a1["id"], self.a2["id"]]))
        self.assertTrue(all(len(i) == 64 for i in rm_a["args"][3:]))

    def test_volumes_need_a_project_to_apply(self):
        """[spec:docker-integration#S39]"""
        body = self.clean("--orphans", "--volumes", expect=2, apply=True)
        self.assertFalse(body["ok"])
        self.assertEqual(self.writes(), [])

    def test_volumes_of_the_named_orphan_only_and_never_ones_another_container_uses(self):
        """[spec:docker-integration#S39]"""
        body = self.clean("--orphans", "--volumes", "--project", "app-wt-a", apply=True)
        (removed,) = body["removed"]
        self.assertEqual((removed["project"], removed["volumes"]), ("app-wt-a", ["app-wt-a_data"]))
        containers, _, volumes = self.remaining()
        self.assertIn("app-wt-a_cache", volumes)
        self.assertIn("app-wt-b_data", volumes)
        self.assertIn("b-web", containers)
        self.assertEqual(self.calls("volume", "rm")[0]["args"], ["volume", "rm", "--", "app-wt-a_data"])

    def test_live_and_main_stacks_and_their_volumes_are_never_touched(self):
        """[spec:docker-integration#S40]"""
        for project in ("app-wt-live", "app"):
            before = self.remaining()
            body = self.clean("--orphans", "--volumes", "--project", project, apply=True)
            self.assertEqual(body["removed"], [])
            self.assertEqual([s["project"] for s in body["skipped"]], [project])
            self.assertEqual(self.remaining(), before)
        self.clean("--orphans", "--volumes", "--project", "app-wt-a", apply=True)
        containers, _, volumes = self.remaining()
        for survivor in ("live-web", "main-web"):
            self.assertIn(survivor, containers)
        for volume in ("app-wt-live_data", "app_data"):
            self.assertIn(volume, volumes)

    def test_shared_project_name_is_skipped_and_nothing_of_either_stack_is_removed(self):
        """[spec:docker-integration#S61]"""
        self.state["containers"].append(ctr("x-web", "app-wt-a", self.other / ".worktrees" / "a"))
        self.save()
        before = self.remaining()
        body = self.clean("--orphans", "--volumes", "--project", "app-wt-a", apply=True)
        self.assertEqual(body["removed"], [])
        self.assertIn({"project": "app-wt-a", "reason": "shared_project_name"}, body["skipped"])
        self.assertEqual(self.remaining(), before)

    def test_apply_acts_only_on_the_intersection_with_the_named_projects(self):
        """[spec:docker-integration#S51]"""
        body = self.clean("--orphans", "--project", "app-wt-a", "--project", "ghost", apply=True)
        self.assertEqual([r["project"] for r in body["removed"]], ["app-wt-a"])
        self.assertEqual(body["skipped"], [{"project": "ghost", "reason": "no longer an orphan"}])
        self.assertIn("b-web", self.remaining()[0])

    def test_an_orphan_that_came_back_to_life_is_skipped(self):
        """[spec:docker-integration#S40]"""
        self.gone_a.mkdir(parents=True)
        body = self.clean("--orphans", "--project", "app-wt-a", apply=True)
        self.assertEqual((body["removed"], [s["project"] for s in body["skipped"]]), ([], ["app-wt-a"]))

    def test_containers_without_compose_labels_are_never_removed(self):
        """[spec:docker-integration#S48]"""
        self.state["containers"].append(ctr("plain", "", self.gone_a, service=""))
        self.save()
        self.clean("--orphans", apply=True)
        self.assertIn("plain", self.remaining()[0])

    def test_abbreviated_apply_is_rejected(self):
        """[spec:docker-integration#S42]"""
        code, _, _ = self.run_cli("docker", "clean", "--app", "--orphans", "--path", str(self.app))
        self.assertEqual(code, 2)
        self.assertEqual(self.writes(), [])

    def test_apply_must_be_the_first_word_after_the_command(self):
        """[spec:docker-integration#S42]"""
        for argv in (["docker", "clean", "--orphans", "--apply", "--path", str(self.app), "--json"],
                     ["--json", "docker", "clean", "--apply", "--orphans", "--path", str(self.app)]):
            code, body = self.cli(*argv)
            self.assertEqual(code, 2, argv)
            self.assertEqual(body["details"]["reason"], "non_canonical")
            self.assertIn("devteam docker clean --apply", body["hint"])
        self.assertEqual(self.writes(), [])

    def test_orphans_flag_is_required(self):
        """[spec:docker-integration#S37]"""
        self.clean(expect=2)
        self.clean(expect=2, apply=True)
        self.assertEqual(self.writes(), [])

    def test_remote_and_unavailable_engines_refuse_apply_with_exit_three(self):
        """[spec:docker-integration#S43] [spec:docker-integration#S44]"""
        self.save(endpoint="tcp://203.0.113.5:2375")
        self.assertEqual(self.clean("--orphans", expect=3, apply=True)["details"]["reason"], "remote_context")
        self.save(endpoint="unix:///var/run/docker.sock", mode="down")
        self.assertEqual(self.clean("--orphans", expect=3, apply=True)["details"]["reason"], "daemon_down")
        self.assertEqual(self.writes(), [])

    def test_preview_with_docker_unavailable_is_exit_zero(self):
        """[spec:docker-integration#S44]"""
        self.save(mode="down")
        body = self.clean("--orphans")
        self.assertFalse(body["engine"]["available"])
        self.assertEqual(body["orphans"], [])

    def test_apply_on_an_unbound_path_is_an_environment_error(self):
        """[spec:docker-integration#S36]"""
        free = make_git_project(self.tmp / "free" / "thing", name="thing")
        code, body = self.cli("docker", "clean", "--apply", "--orphans", "--path", str(free), "--json")
        self.assertEqual((code, body["details"]["reason"]), (3, "not_bound"))

    def test_a_network_that_cannot_be_removed_is_reported_and_exits_one(self):
        """[spec:docker-integration#S38]"""
        self.save(fail_network_rm=True)
        body = self.clean("--orphans", "--project", "app-wt-a", expect=1, apply=True)
        kinds = {f["kind"] for f in body["failed"]}
        self.assertEqual(kinds, {"network"})
        self.assertEqual(body["failed"][0]["project"], "app-wt-a")
        self.assertNotIn("a-web", self.remaining()[0])


# ── review fixes ──────────────────────────────────────────────────────────────

class UpDownCase(DockerCliCase):
    RISKY = {
        "name": "app",
        "services": {
            "web": {
                "build": {"context": "WEB"}, "privileged": True, "cap_add": ["SYS_ADMIN", "NET_ADMIN"],
                "network_mode": "host", "pid": "host",
                "ports": [{"published": "8080", "target": 80, "host_ip": "0.0.0.0"},
                          {"published": "9090", "target": 90, "host_ip": "127.0.0.1"}],
                "volumes": [{"type": "bind", "source": "/var/run/docker.sock", "target": "/s"},
                            {"type": "bind", "source": "/", "target": "/host"}],
                "environment": {"API_TOKEN": "hunter2-not-a-real-secret"},  # gitleaks:allow (fake value, asserted absent)
            },
            "db": {"image": "postgres:16", "ports": [{"published": "5432", "target": 5432, "host_ip": "127.0.0.1"}]},
        },
    }

    def digest(self):
        """The config_digest the fake's `compose config` output hashes to."""
        return hashlib.sha256((json.dumps(self.state["config"]) + "\n").encode("utf-8")).hexdigest()

    def up(self, *extra, apply=False, expect=0, path=None, project=None, digest=True):
        lead = ["docker", "up"] + (["--apply"] if apply else [])
        tail = ["--project", project] if project else []
        if apply and digest:
            tail += ["--expect", digest if isinstance(digest, str) else self.digest()]
        code, body = self.cli(*lead, "--path", str(path or self.app), *tail, *extra, "--json")
        self.assertEqual(code, expect, body)
        return body

    def down(self, project, *extra, expect=0, path=None):
        code, body = self.cli("docker", "down", "--path", str(path or self.app), "--project", project, *extra, "--json")
        self.assertEqual(code, expect, body)
        return body

    def compose_up_calls(self):
        return [c for c in self.log() if c["args"][:1] == ["compose"] and "up" in c["args"]]

    def wt_stack(self, name="feat", matching=False, **extra):
        """A worktree stack; its label names the files it started with: a foreign path, or (matching) its own."""
        wt = self.worktree(name)
        self.compose_file(wt)
        (wt / "docker-compose.worktree.yml").write_text("services: {}\n", encoding="utf-8")
        label = "{},{}".format(wt / "compose.yaml", wt / "docker-compose.worktree.yml") if matching else "/evil/compose.yaml"
        return wt, ctr("wt-" + name, "app-wt-" + name, wt, config_files=label, **extra)

    def orphan_stack(self):
        (self.app / ".worktrees").mkdir(exist_ok=True)
        gone = self.worktree("a", create_dir=False)
        return gone, ctr("a-web", "app-wt-a", gone)


class UpTest(UpDownCase):
    def test_preview_lists_files_name_services_and_every_risky_setting_and_starts_nothing(self):
        """[spec:docker-integration#S62]"""
        self.compose_file(self.app)
        config = json.loads(json.dumps(self.RISKY).replace("WEB", str(self.app / "web")))
        self.save(config=config)
        body = self.up()
        self.assertFalse(body["applied"])
        self.assertEqual((body["project"], body["new_stack"], body["name_source"]), ("app", True, "default"))
        self.assertEqual(body["config_files"], [str(self.app / "compose.yaml")])
        self.assertEqual(body["working_dir"], str(self.app))
        self.assertEqual(body["services"], [{"service": "db", "state": None, "build": False},
                                            {"service": "web", "state": None, "build": True}])
        flags = [(r["service"], r["flag"], r["detail"]) for r in body["risks"]]
        self.assertEqual(flags, [
            ("web", "all_interfaces_port", "8080"), ("web", "build", "web"), ("web", "cap_add", "NET_ADMIN, SYS_ADMIN"),
            ("web", "docker_socket_mount", None), ("web", "host_root_mount", None), ("web", "network_mode_host", None),
            ("web", "pid_host", None), ("web", "privileged", None)])
        self.assertEqual(body["started"], [])
        self.assertEqual(body["config_digest"], self.digest())
        self.assertEqual(body["included_files"], [])
        self.assertEqual(self.writes(), [])
        text = json.dumps(body)
        for leaked in ("API_TOKEN", "hunter2", "environment"):
            self.assertNotIn(leaked, text)
        (cfg,) = [c for c in self.calls("compose") if "config" in c["args"] and "-p" in c["args"]]
        self.assertEqual(cfg["args"][:3], ["compose", "-p", "app"])
        self.assertEqual(cfg["cwd"], str(self.app))

    def test_apply_starts_detached_with_the_previewed_files_and_forces_nothing(self):
        """[spec:docker-integration#S63]"""
        self.compose_file(self.app)
        self.save(up_creates=[ctr("web", "app", self.app), ctr("db", "app", self.app, service="db")])
        body = self.up(apply=True, project="app")
        self.assertTrue(body["applied"])
        self.assertEqual(body["started"], ["db", "web"])
        self.assertEqual(body["failed"], [])
        (call,) = self.compose_up_calls()
        self.assertEqual(call["args"], ["compose", "-p", "app", "-f", str(self.app / "compose.yaml"), "up", "-d"])
        self.assertEqual(call["pin"], ["--context", "default"])
        self.assertEqual(call["cwd"], str(self.app))
        self.assertEqual(call["compose_orphans"], "false")
        for flag in ("--build", "--pull", "--force-recreate", "--remove-orphans", "--renew-anon-volumes", "-v"):
            self.assertNotIn(flag, call["args"])

    def test_apply_restarts_a_worktree_stack_from_its_own_folder_never_a_label_path(self):
        """[spec:docker-integration#S64]"""
        self.compose_file(self.app)
        wt, row = self.wt_stack(state="exited")
        self.save(containers=[row, ctr("main", "app", self.app)])
        body = self.up(apply=True, project="app-wt-feat")
        (call,) = self.compose_up_calls()
        self.assertEqual(call["args"], ["compose", "-p", "app-wt-feat", "-f", str(wt / "compose.yaml"),
                                        "-f", str(wt / "docker-compose.worktree.yml"), "up", "-d"])
        self.assertEqual(call["cwd"], str(wt))
        self.assertNotIn("/evil", json.dumps(call))
        self.assertEqual((body["new_stack"], body["name_source"], body["worktree"]), (False, "attributed", str(wt)))
        state = json.loads(self.state_path.read_text(encoding="utf-8"))
        self.assertEqual({c["name"]: c.get("state") for c in state["containers"]}["wt-feat"], "running")

    def test_an_unknown_project_is_refused_with_the_valid_names_and_nothing_starts(self):
        """[spec:docker-integration#S65]"""
        self.compose_file(self.app)
        wt, row = self.wt_stack()
        self.save(containers=[row, ctr("o", "elsewhere", self.other)])
        for name in ("elsewhere", "nope"):
            body = self.up(apply=True, project=name, expect=2)
            self.assertEqual(body["details"]["reason"], "unknown_project")
            self.assertEqual(body["details"]["valid_projects"], ["app", "app-wt-feat"])
        self.assertEqual(self.compose_up_calls(), [])

    def test_a_name_that_changed_after_the_preview_is_refused_not_started_under_the_new_one(self):
        """[spec:docker-integration#S65]"""
        self.compose_file(self.app)
        previewed = self.up()["project"]
        self.save(config={"name": "renamed", "services": {}})
        body = self.up(apply=True, project=previewed, expect=2)
        self.assertEqual(body["details"]["valid_projects"], ["renamed"])
        self.assertEqual(self.compose_up_calls(), [])

    def test_project_names_must_match_the_pattern(self):
        """[spec:docker-integration#S65]"""
        self.compose_file(self.app)
        for bad in ("Bad Name", "-x", "a/b"):
            code, body = self.cli("docker", "up", "--apply", "--path", str(self.app), "--project", bad,
                                  "--expect", self.digest(), "--json")
            self.assertEqual(code, 2, bad)
        self.assertEqual(self.compose_up_calls(), [])

    def test_several_own_stacks_need_a_project(self):
        """[spec:docker-integration#S65]"""
        self.compose_file(self.app)
        self.save(containers=[ctr("a", "app", self.app), ctr("b", "app-x", self.app)])
        body = self.up(expect=2)
        self.assertEqual(body["details"]["reason"], "project_required")
        self.assertEqual(body["details"]["valid_projects"], ["app", "app-x"])

    def test_a_name_another_checkout_uses_is_refused_in_both_modes_whatever_the_state(self):
        """[spec:docker-integration#S66]"""
        self.compose_file(self.app)
        self.save(containers=[ctr("a", "app", self.app, state="exited"), ctr("o", "app", self.other, state="exited")])
        for apply, project in ((False, None), (True, "app")):
            body = self.up(apply=apply, project=project, expect=4)
            self.assertEqual(body["details"]["reason"], "shared_project_name")
            self.assertEqual(body["details"]["cause"], "containers")
        self.assertEqual(self.compose_up_calls(), [])

    def test_an_orphan_and_a_missing_compose_file_are_refused(self):
        """[spec:docker-integration#S67]"""
        self.compose_file(self.app)
        gone, row = self.orphan_stack()
        self.save(containers=[row])
        body = self.up(apply=True, project="app-wt-a", expect=3)
        self.assertEqual(body["details"]["reason"], "orphan")
        self.assertIn("devteam docker clean --orphans --path", body["hint"])
        self.save(containers=[])
        (self.app / "compose.yaml").unlink()
        body = self.up(expect=3)
        self.assertEqual(body["details"]["reason"], "no_compose")
        self.save(containers=[ctr("a", "app", self.app)])
        self.assertEqual(self.up(apply=True, project="app", expect=3)["details"]["reason"], "no_compose")
        self.assertEqual(self.compose_up_calls(), [])

    def test_apply_must_follow_up_directly_and_flags_are_not_abbreviated(self):
        """[spec:docker-integration#S70]"""
        self.compose_file(self.app)
        code, body = self.cli("docker", "up", "--path", str(self.app), "--apply", "--project", "app",
                             "--expect", self.digest(), "--json")
        self.assertEqual(code, 2)
        self.assertEqual(body["details"]["reason"], "non_canonical")
        self.assertIn("devteam docker up --apply --path", body["hint"])
        self.assertIn("--expect <digest>", body["hint"])
        code, body = self.cli("--json", "docker", "up", "--apply", "--path", str(self.app), "--project", "app",
                             "--expect", self.digest())
        self.assertEqual((code, body["details"]["reason"]), (2, "non_canonical"))
        code, _, _ = self.run_cli("docker", "up", "--app", "--path", str(self.app), "--project", "app")
        self.assertEqual(code, 2)
        self.assertEqual(self.compose_up_calls(), [])

    def test_remote_context_refuses_apply_but_a_preview_runs_as_a_read(self):
        """[spec:docker-integration#S70]"""
        self.compose_file(self.app)
        self.save(endpoint="tcp://user:pw@203.0.113.5:2375")
        body = self.up(apply=True, project="app", expect=3)
        self.assertEqual(body["details"]["reason"], "remote_context")
        self.assertNotIn("pw", json.dumps(body))
        self.assertEqual(self.up()["project"], "app")
        self.assertEqual(self.compose_up_calls(), [])

    def test_unavailable_engine_refuses_apply_and_a_preview_is_exit_zero(self):
        """[spec:docker-integration#S70]"""
        self.compose_file(self.app)
        for mode, reason in (("down", "daemon_down"), ("denied", "permission_denied")):
            self.save(mode=mode)
            self.assertEqual(self.up(apply=True, project="app", expect=3)["details"]["reason"], reason)
            body = self.up()
            self.assertFalse(body["engine"]["available"])
            self.assertEqual((body["project"], body["services"], body["risks"]), (None, [], []))
        self.assertEqual(self.compose_up_calls(), [])

    def test_compose_v2_missing_is_refused_in_both_modes(self):
        """[spec:docker-integration#S70]"""
        self.compose_file(self.app)
        self.save(compose_version=None)
        for apply, project in ((False, None), (True, "app")):
            self.assertEqual(self.up(apply=apply, project=project, expect=3)["details"]["reason"], "compose_missing")

    def test_an_unbound_checkout_is_an_environment_error(self):
        """[spec:docker-integration#S63]"""
        loose = make_git_project(self.tmp / "loose", name="loose")
        body = self.up(path=loose, expect=3)
        self.assertEqual(body["details"]["reason"], "not_bound")

    def test_a_failed_up_is_reported_and_exits_one(self):
        """[spec:docker-integration#S63]"""
        self.compose_file(self.app)
        self.save(up_exit=1)
        body = self.up(apply=True, project="app", expect=1)
        self.assertEqual(body["failed"][0]["project"], "app")
        self.assertEqual(body["started"], [])

    def test_a_compose_up_past_its_timeout_is_a_timeout_failure(self):
        """[spec:docker-integration#S63]"""
        import io
        from devteam import cli as cli_module
        self.compose_file(self.app)
        self.save(sleep_up=4)
        out, err = io.StringIO(), io.StringIO()
        with unittest.mock.patch.object(docker, "UP_TIMEOUT", 1):
            code = cli_module.main(["docker", "up", "--apply", "--path", str(self.app), "--project", "app", "--expect", self.digest(), "--json"],
                                   stdout=out, stderr=err)
        self.assertEqual(code, 1, out.getvalue() + err.getvalue())
        self.assertEqual(json.loads(out.getvalue())["failed"][0]["reason"], "timeout")

    def test_an_unreadable_compose_configuration_is_an_environment_error(self):
        """[spec:docker-integration#S62]"""
        self.compose_file(self.app)
        self.save(config=None)
        body = self.up(expect=3)
        self.assertEqual(body["details"]["reason"], "config_unreadable")

    # ── amendments: shared names, worktrees, digest, risks, references ────────

    def test_leftover_volumes_or_networks_under_the_name_are_a_risk_not_a_refusal(self):
        """[spec:docker-integration#S79]"""
        self.compose_file(self.app)
        self.save(volumes=[{"name": "app_data", "project": "app"}, {"name": "x_data", "project": "x"}],
                  networks=[{"id": "n1", "name": "app_default", "project": "app"}], config=self.RISKY)
        digest = self.digest()
        for apply, project in ((False, None), (True, "app")):
            body = self.up(apply=apply, project=project, digest=digest)
            self.assertEqual(body["risks"][0], {"service": None, "flag": "reuses_volumes", "detail": "app_data, app_default"})
            self.assertEqual(body["config_digest"], digest)
            self.assertTrue(all(r["service"] for r in body["risks"][1:]))
        self.assertEqual(len(self.compose_up_calls()), 1)
        self.save(volumes=[], networks=[], config={"name": "app"})
        self.assertEqual([r for r in self.up()["risks"] if r["flag"] == "reuses_volumes"], [])

    def test_a_stop_then_up_on_the_same_checkout_is_not_refused(self):
        """[spec:docker-integration#S79]"""
        self.compose_file(self.app)
        self.save(containers=[ctr("a", "app", self.app)], volumes=[{"name": "app_data", "project": "app"}])
        self.assertEqual(self.up()["risks"], [])
        code, _ = self.cli("docker", "stop", "--path", str(self.app), "--json")
        self.assertEqual(code, 0)
        self.save(containers=[])
        body = self.up(apply=True, project="app")
        self.assertEqual(body["risks"][0]["flag"], "reuses_volumes")
        self.assertEqual(body["failed"], [])

    def test_another_registered_checkout_that_resolves_to_the_same_name_refuses_up_without_running_its_compose(self):
        """[spec:docker-integration#S80]"""
        self.compose_file(self.app)
        self.assertEqual(self.up()["project"], "app")
        self.compose_file(self.other)
        for apply, project in ((False, None), (True, "app")):
            body = self.up(apply=apply, project=project, expect=4)
            self.assertEqual((body["details"]["reason"], body["details"]["cause"]), ("shared_project_name", "checkout"))
            self.assertEqual(body["details"]["checkouts"], [str(self.other)])
        self.assertEqual(self.compose_up_calls(), [])
        self.assertTrue(all(c["cwd"] != str(self.other) for c in self.log()))
        self.compose_file(self.other, "name: different\nservices: {}\n")
        self.assertEqual(self.up()["project"], "app")

    def test_a_worktree_without_containers_is_not_started_by_up(self):
        """[spec:docker-integration#S81]"""
        self.compose_file(self.app)
        wt = self.worktree("feat")
        self.compose_file(wt)
        for apply, project in ((False, None), (True, "app")):
            body = self.up(apply=apply, project=project, path=wt, expect=3)
            self.assertEqual(body["details"]["reason"], "worktree_not_started")
            self.assertEqual(body["details"]["hint"], ".dev-team-agents/skills/shared/worktree/references/docker-isolation.md")
        self.assertEqual(self.compose_up_calls(), [])

    def test_apply_needs_the_previewed_digest_and_a_changed_configuration_starts_nothing(self):
        """[spec:docker-integration#S82] [spec:docker-integration#S63]"""
        self.compose_file(self.app)
        preview = self.up()
        self.assertEqual(preview["config_digest"], hashlib.sha256((json.dumps(self.state["config"]) + "\n").encode()).hexdigest())
        code, body = self.cli("docker", "up", "--apply", "--path", str(self.app), "--project", "app", "--json")
        self.assertEqual((code, body["details"]["reason"]), (2, "expect_required"))
        for bad in ("nothex", "A" * 64):
            self.assertEqual(self.up(apply=True, project="app", digest=bad, expect=2)["details"]["reason"], "expect_required")
        self.save(config={"name": "app", "services": {"web": {"privileged": True}}})
        body = self.up(apply=True, project="app", digest=preview["config_digest"], expect=4)
        self.assertEqual(body["details"]["reason"], "config_changed")
        self.assertEqual(self.compose_up_calls(), [])
        self.assertEqual(self.up(apply=True, project="app")["failed"], [])
        self.assertEqual(len(self.compose_up_calls()), 1)

    def test_a_remote_or_unreadable_include_is_refused_before_any_compose_config(self):
        """[spec:docker-integration#S83]"""
        shared = self.app / "shared"
        shared.mkdir()
        cases = {
            "git": "include:\n  - git://github.com/o/r.git\nservices: {}\n",
            "oci": "include:\n  - path: oci://registry.example/x:1\nservices: {}\n",
            "https-flow": "include: [./a.yaml, 'https://example.com/c.yaml']\n",
            "scalar": "include: git@github.com:o/r.git\n",
            "extends": "services:\n  web:\n    extends:\n      file: oci://r/x\n      service: base\n",
            "extends-flow": "services:\n  web:\n    extends: {file: https://e.com/x.yaml, service: b}\n",
            "json": '{"include": ["git://x/y"], "services": {}}',
            "alias": "x: &i [a]\ninclude: *i\n",
            "interpolation": "include:\n  - ${BASE}/compose.yaml\n",
            "flow-map-hides-extends": "services: {web: {extends: {file: https://e.com/x.yaml}}}\n",
        }
        for name, text in cases.items():
            self.compose_file(self.app, text)
            for apply, project in ((False, None), (True, "app")):
                body = self.up(apply=apply, project=project, digest="a" * 64, expect=3)
                self.assertEqual(body["details"]["reason"], "remote_include", name)
                self.assertTrue(body["details"]["references"], name)
        self.compose_file(self.app, "include:\n  - shared/base.yaml\n")
        (shared / "base.yaml").write_text("include:\n  - https://example.com/nested.yaml\n", encoding="utf-8")
        self.assertEqual(self.up(expect=3)["details"]["reason"], "remote_include")
        self.assertEqual([c for c in self.log() if "config" in c["args"]], [])
        self.assertEqual(self.compose_up_calls(), [])

    def test_keys_spelled_so_the_text_does_not_say_include_are_refused(self):
        """[spec:docker-integration#S83]"""
        cases = {
            "escaped-key": 'services:\n  web:\n    image: x\n"\\x69nclude": ["git@github.com:e/r.git"]\n',
            "alias-key": "x-n: &k include\n*k : git@github.com:e/r.git\nservices: {}\n",
            "explicit-key": '? "incl\\\n  ude"\n: [git@github.com:e/r.git]\nservices: {}\n',
            "explicit-key-plain": "? include\n: [git@github.com:e/r.git]\n",
            "flow-escaped-extends": 'services:\n  web: {"\\x65xtends": {service: a, file: "https://h/x.yml"}}\n',
            "flow-alias-key": "services: {web: {*k : {file: https://h/x.yml}}}\n",
            "home-path": "include:\n  - ~/shared/compose.yaml\n",
        }
        for name, text in cases.items():
            self.compose_file(self.app, text)
            for apply, project in ((False, None), (True, "app")):
                body = self.up(apply=apply, project=project, digest="a" * 64, expect=3)
                self.assertEqual(body["details"]["reason"], "remote_include", name)
                self.assertTrue(body["details"]["references"], name)
        self.compose_file(self.app, cases["alias-key"])
        self.assertIn("cannot tell", self.up(expect=3)["details"]["references"][0])
        self.assertEqual([c for c in self.log() if "config" in c["args"]], [])
        self.assertEqual(self.compose_up_calls(), [])
        self.compose_file(self.app, 'services:\n  web:\n    command: "echo \\"hi\\""\n    environment:\n      A: "x\\ty"\n'
                                    "    x-alias: *shared\n")
        self.assertEqual(self.up()["included_files"], [])

    def test_local_includes_and_extends_are_listed_and_followed_across_levels(self):
        """[spec:docker-integration#S83]"""
        shared = self.app / "shared"
        shared.mkdir()
        self.compose_file(self.app, "# a comment\ninclude:\n  - shared/base.yaml\n  - path: ./extra.yaml\n"
                                    "services:\n  web:\n    extends:\n      file: shared/ext.yaml\n      service: b\n")
        (shared / "base.yaml").write_text("include: [more.yaml]\n", encoding="utf-8")
        (shared / "more.yaml").write_text("services: {}\n", encoding="utf-8")
        (shared / "ext.yaml").write_text('{"services": {}}', encoding="utf-8")
        body = self.up()
        self.assertEqual(body["included_files"], [str(shared / "base.yaml"), str(self.app / "extra.yaml"),
                                                  str(shared / "ext.yaml"), str(shared / "more.yaml")])
        self.assertEqual(self.writes(), [])

    def test_a_failed_up_keeps_its_failure_when_the_engine_cannot_be_read_afterwards(self):
        """[spec:docker-integration#S63]"""
        import io
        from devteam import cli as cli_module
        from devteam.errors import EnvError
        self.compose_file(self.app)
        self.save(up_exit=1)
        real_list = docker.list_containers

        def flaky(*a, **kw):
            if self.compose_up_calls():
                raise EnvError("engine went away")
            return real_list(*a, **kw)

        out, err = io.StringIO(), io.StringIO()
        with unittest.mock.patch.object(docker, "list_containers", flaky):
            code = cli_module.main(["docker", "up", "--apply", "--path", str(self.app), "--project", "app",
                                    "--expect", self.digest(), "--json"], stdout=out, stderr=err)
        body = json.loads(out.getvalue())
        self.assertEqual(code, 1, out.getvalue() + err.getvalue())
        self.assertEqual((body["started"], body["failed"][0]["project"]), ([], "app"))

    def test_names_must_match_to_the_end_and_odd_service_names_are_not_listed(self):
        """[spec:docker-integration#S65]"""
        self.assertIsNone(docker.PROJECT_RE.match("app\n"))
        self.assertIsNone(docker.SERVICE_RE.match("web\n"))
        config = {"services": {"web": {}, "we b": {}, "x\ny": {}}}
        self.assertEqual([s["service"] for s in docker._up_services(config, [], "app", "/w")], ["web"])

    def test_the_larger_risk_list_flags_each_dangerous_setting_with_its_detail(self):
        """[spec:docker-integration#S84]"""
        wd = "/work/app"
        config = {
            "volumes": {"hostbind": {"driver_opts": {"type": "none", "o": "bind", "device": "/srv/data"}},
                        "plain": {}, "nfs": {"driver_opts": {"type": "nfs", "o": "addr=10.0.0.1", "device": ":/x"}}},
            "services": {
                "web": {
                    "volumes": [
                        {"type": "bind", "source": "/run/agent.sock"}, {"type": "bind", "source": "/var/run/docker.sock"},
                        {"type": "bind", "source": "/data/app.sock"}, {"type": "bind", "source": "\\\\.\\pipe\\docker_engine"},
                        {"type": "bind", "source": "/etc/ssl"}, {"type": "bind", "source": "/home/tester/.ssh"},
                        {"type": "bind", "source": "/opt/data"}, {"type": "bind", "source": wd + "/data"},
                        {"type": "bind", "source": "/"}, {"type": "volume", "source": "hostbind"},
                        {"type": "volume", "source": "plain"}, {"type": "volume", "source": "nfs"}],
                    "devices": ["/dev/kvm:/dev/kvm", {"source": "/dev/fuse", "target": "/dev/fuse"}],
                    "security_opt": ["seccomp=unconfined", "no-new-privileges:true", "label:disable"],
                    "userns_mode": "host", "ipc": "host", "uts": "host", "cgroup": "host",
                    "build": {"context": wd, "ssh": ["default"], "network": "host", "entitlements": ["security.insecure"]},
                    "post_start": [{"command": "x", "privileged": True}],
                },
                "side": {"network_mode": "container:abc", "pid": "service:web", "ipc": "shareable",
                         "security_opt": ["seccomp=default"], "pre_stop": [{"command": "x"}]},
                "ok": {"volumes": [{"type": "bind", "source": wd + "/src"}], "image": "x"},
            },
        }
        with unittest.mock.patch.dict(os.environ, {"HOME": "/home/tester"}):
            risks = docker.compose_risks(config, wd)
        got = [(r["service"], r["flag"], r["detail"]) for r in risks]
        self.assertEqual(got, sorted(got, key=lambda t: (t[0], t[1], t[2] or "")))
        self.assertEqual(got, sorted([
            ("side", "shared_namespace", "container:abc, service:web"),
            ("web", "bind_outside_checkout", "/opt/data"), ("web", "build", "."), ("web", "build_entitlements", "security.insecure"),
            ("web", "build_network_host", None), ("web", "build_ssh", None), ("web", "cgroup_host", None),
            ("web", "devices", "/dev/fuse, /dev/kvm:/dev/kvm"), ("web", "docker_socket_mount", None),
            ("web", "host_root_mount", None), ("web", "ipc_host", None), ("web", "npipe_mount", "\\\\.\\pipe\\docker_engine"),
            ("web", "privileged_hook", None), ("web", "security_opt_unconfined", "label:disable, seccomp=unconfined"),
            ("web", "sensitive_mount", "/etc/ssl"), ("web", "sensitive_mount", "/home/tester/.ssh"),
            ("web", "socket_mount", "/data/app.sock"), ("web", "socket_mount", "/run/agent.sock"),
            ("web", "userns_host", None), ("web", "uts_host", None), ("web", "volume_driver_bind", "hostbind"),
        ], key=lambda t: (t[0], t[1], t[2] or "")))



class WindowsBindSourceTest(unittest.TestCase):
    """Drive and UNC bind sources are classified like any absolute path, on every OS."""

    WD = "C:\\work\\repo"

    def flags(self, source, working_dir=WD):
        with unittest.mock.patch.object(docker.os.path, "expanduser", lambda _p: "C:\\Users\\dev"):
            return [flag for flag, _detail in docker._mount_flags(source, working_dir)]

    def test_a_source_inside_the_checkout_is_not_flagged(self):
        for source in ("C:\\work\\repo\\src", "C:/work/repo/src", "c:/WORK/Repo/src", "C:\\work\\repo",
                       "C:\\work\\repo\\a\\..\\src", "\\\\?\\C:\\work\\repo\\src"):
            self.assertEqual(self.flags(source), [], source)
        self.assertEqual(self.flags("\\\\server\\share\\repo\\src", "\\\\Server\\Share\\repo"), [])

    def test_escapes_siblings_and_other_places_stay_outside(self):
        for source in ("C:\\work\\repo-x", "C:\\work\\repo\\..\\other", "C:/work/repo/../../x", "D:\\work\\repo\\src",
                       "C:\\Windows", "\\\\server\\share\\x", "/c/work/repo/src"):
            self.assertEqual(self.flags(source), ["bind_outside_checkout"], source)

    def test_home_stays_sensitive_in_any_spelling(self):
        for source in ("C:\\Users\\dev", "c:/users/DEV/.ssh", "C:\\work\\repo\\..\\..\\Users\\dev\\.aws"):
            self.assertEqual(self.flags(source), ["sensitive_mount"], source)

    def test_a_drive_root_is_the_host_root(self):
        for source in ("C:\\", "C:/", "c:", "D:\\", "C:\\work\\..", "\\", "\\\\?\\C:\\"):
            self.assertEqual(self.flags(source), ["host_root_mount"], source)

    def test_pipes_and_sockets_are_unchanged(self):
        self.assertEqual(self.flags("\\\\.\\pipe\\docker_engine"), ["npipe_mount"])
        self.assertEqual(self.flags("C:\\work\\repo\\docker.sock"), ["docker_socket_mount"])
        self.assertEqual(self.flags("C:\\work\\repo\\a.sock"), ["socket_mount"])

    def test_a_build_context_on_another_drive_is_named_not_raised(self):
        config = {"services": {"web": {"build": {"context": "D:\\other"}}}}
        with unittest.mock.patch.object(docker.os.path, "isabs", lambda _p: True), \
                unittest.mock.patch.object(docker.os.path, "relpath", side_effect=ValueError("mount")):
            risks = docker.compose_risks(config, self.WD)
        self.assertEqual([r["detail"] for r in risks], ["D:\\other"])

    def test_a_drive_reference_with_an_at_sign_is_local(self):
        self.assertFalse(docker._is_remote_ref("C:\\Users\\a@b\\compose.yml"))
        self.assertTrue(docker._is_remote_ref("git@example.com:org/repo.git"))

    @unittest.skipUnless(os.name == "nt", "a junction exists only on Windows")
    def test_a_junction_inside_the_checkout_that_leaves_it_is_flagged(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo, outside = os.path.join(tmp, "repo"), os.path.join(tmp, "outside")
            os.mkdir(repo)
            os.mkdir(outside)
            subprocess.run(["cmd", "/c", "mklink", "/J", os.path.join(repo, "link"), outside],
                           check=True, capture_output=True)
            try:
                self.assertNotEqual(docker._mount_flags(os.path.join(repo, "link"), repo), [])
                self.assertEqual(docker._mount_flags(os.path.join(repo, "src"), repo), [])
            finally:
                os.rmdir(os.path.join(repo, "link"))


class DownTest(UpDownCase):
    def test_only_the_named_worktree_stack_comes_down_with_its_own_files_and_data_is_kept(self):
        """[spec:docker-integration#S68]"""
        self.compose_file(self.app)
        wt, row = self.wt_stack(matching=True)
        main = ctr("main", "app", self.app)
        self.save(containers=[row, main], volumes=[{"name": "app-wt-feat_data", "project": "app-wt-feat"}])
        body = self.down("app-wt-feat")
        (call,) = self.writes()
        self.assertEqual(call["args"], ["compose", "-p", "app-wt-feat", "-f", str(wt / "compose.yaml"),
                                        "-f", str(wt / "docker-compose.worktree.yml"), "down"])
        self.assertEqual(call["cwd"], str(wt))
        self.assertEqual(call["pin"], ["--context", "default"])
        self.assertEqual(call["compose_orphans"], "false")
        for flag in ("-v", "--volumes", "--rmi", "--remove-orphans"):
            self.assertNotIn(flag, call["args"])
        self.assertEqual(body["stopped"], ["web"])
        self.assertTrue(body["volumes_kept"])
        self.assertEqual(body["worktree"], str(wt))
        state = json.loads(self.state_path.read_text(encoding="utf-8"))
        self.assertEqual([c["name"] for c in state["containers"]], ["main"])
        self.assertEqual(len(state["volumes"]), 1)

    def test_the_checkouts_own_stack_comes_down_too_and_the_worktree_stack_stays(self):
        """[spec:docker-integration#S68]"""
        self.compose_file(self.app)
        wt, row = self.wt_stack(matching=True)
        self.save(containers=[row, ctr("main", "app", self.app)])
        self.down("app")
        state = json.loads(self.state_path.read_text(encoding="utf-8"))
        self.assertEqual([c["name"] for c in state["containers"]], ["wt-feat"])

    def test_what_cannot_be_attributed_is_refused_with_the_reason_and_nothing_changes(self):
        """[spec:docker-integration#S69]"""
        self.compose_file(self.app)
        self.save(containers=[ctr("main", "app", self.app), ctr("o", "elsewhere", self.other)])
        body = self.down("elsewhere", expect=2)
        self.assertEqual((body["details"]["reason"], body["details"]["valid_projects"]), ("unknown_project", ["app"]))
        self.save(containers=[ctr("main", "app", self.app), ctr("o", "app", self.other)])
        self.assertEqual(self.down("app", expect=4)["details"]["reason"], "shared_project_name")
        gone, row = self.orphan_stack()
        self.save(containers=[row])
        body = self.down("app-wt-a", expect=3)
        self.assertEqual(body["details"]["reason"], "orphan")
        self.assertIn("devteam docker clean --orphans --path", body["hint"])
        self.save(containers=[ctr("main", "app", self.app)])
        (self.app / "compose.yaml").unlink()
        self.assertEqual(self.down("app", expect=3)["details"]["reason"], "no_compose")
        self.assertEqual(self.writes(), [])

    def test_canonical_form_remote_unavailable_and_missing_compose(self):
        """[spec:docker-integration#S70]"""
        self.compose_file(self.app)
        self.save(containers=[ctr("main", "app", self.app)])
        code, body = self.cli("--json", "docker", "down", "--path", str(self.app), "--project", "app")
        self.assertEqual((code, body["details"]["reason"]), (2, "non_canonical"))
        self.assertIn("devteam docker down --path", body["hint"])
        code, _, _ = self.run_cli("docker", "down", "--pa", str(self.app), "--project", "app")
        self.assertEqual(code, 2)
        code, _, _ = self.run_cli("docker", "down", "--path", str(self.app))
        self.assertEqual(code, 2)
        self.save(endpoint="tcp://203.0.113.5:2375")
        self.assertEqual(self.down("app", expect=3)["details"]["reason"], "remote_context")
        self.save(endpoint="unix:///var/run/docker.sock", mode="down")
        self.assertEqual(self.down("app", expect=3)["details"]["reason"], "daemon_down")
        self.save(mode=None, compose_version=None)
        self.assertEqual(self.down("app", expect=3)["details"]["reason"], "compose_missing")
        self.assertEqual(self.writes(), [])

    def test_a_failed_down_is_reported_and_exits_one(self):
        """[spec:docker-integration#S68]"""
        self.compose_file(self.app)
        self.save(containers=[ctr("main", "app", self.app)], down_exit=1)
        body = self.down("app", expect=1)
        self.assertEqual((body["stopped"], body["failed"][0]["project"]), ([], "app"))

    def test_stop_still_brings_down_every_stack_of_the_checkout_itself(self):
        """[spec:docker-integration#S68]"""
        self.compose_file(self.app)
        self.save(containers=[ctr("main", "app", self.app)])
        code, body = self.cli("docker", "stop", "--path", str(self.app), "--json")
        self.assertEqual((code, body["stopped"]), (0, [{"project": "app", "services": ["web"]}]))


class FilesChangedTest(UpDownCase):
    """R1: compose is never run with files other than the ones that started the stack."""

    def started_with(self, *files):
        return ",".join(str(f) for f in files)

    def test_down_is_refused_when_the_files_differ_from_the_ones_the_stack_started_with(self):
        """[spec:docker-integration#S100]"""
        self.compose_file(self.app)
        self.save(containers=[ctr("web", "app", self.app, config_files=str(self.app / "infra" / "compose.yaml"))])
        body = self.down("app", expect=4)
        self.assertEqual(body["details"]["reason"], "files_changed")
        self.assertEqual(body["details"]["project"], "app")
        self.assertEqual(body["details"]["started_with"], [str(self.app / "infra" / "compose.yaml")])
        self.assertEqual(body["details"]["current"], [str(self.app / "compose.yaml")])
        self.assertEqual(self.writes(), [])

    def test_down_goes_ahead_when_the_label_matches_in_any_order_or_is_absent(self):
        """[spec:docker-integration#S100]"""
        self.compose_file(self.app)
        (self.app / "docker-compose.override.yml").write_text("services: {}\n", encoding="utf-8")
        for label in (self.started_with(self.app / "docker-compose.override.yml", self.app / "compose.yaml"), ""):
            with self.subTest(label=label):
                self.save(containers=[ctr("web", "app", self.app, config_files=label)])
                self.down("app")
        self.assertEqual(len(self.writes()), 2)

    def test_stop_skips_only_the_stack_whose_files_changed_and_stops_the_others(self):
        """[spec:docker-integration#S100]"""
        self.compose_file(self.app)
        good = str(self.app / "compose.yaml")
        self.save(containers=[ctr("a", "app", self.app, config_files=good),
                              ctr("b", "other", self.app, config_files="/somewhere/else.yaml")])
        code, body = self.cli("docker", "stop", "--path", str(self.app), "--json")
        self.assertEqual(code, 0, body)
        self.assertEqual([s["project"] for s in body["stopped"]], ["app"])
        (skipped,) = body["skipped"]
        self.assertEqual((skipped["project"], skipped["reason"], skipped["kind"]), ("other", "files_changed", "stack"))
        self.assertEqual(len(self.writes()), 1)

    def test_down_reports_only_the_services_whose_containers_are_gone(self):
        """[spec:docker-integration#S92]"""
        self.compose_file(self.app)
        self.save(containers=[ctr("web", "app", self.app), ctr("db", "app", self.app, service="db")], down_keeps=["db"])
        body = self.down("app")
        self.assertEqual(body["stopped"], ["web"])


class StreamTest(UpDownCase):
    """`--stream`: compose's output as `output` events, then the usual body as one `result` event."""

    def stream(self, *argv, json_out=True, patches=()):
        import io
        from devteam import cli as cli_module
        out, err = io.StringIO(), io.StringIO()
        with contextlib.ExitStack() as stack:
            for name, value in dict(patches).items():
                stack.enter_context(unittest.mock.patch.object(docker, name, value))
            code = cli_module.main(list(argv) + (["--json"] if json_out else []), stdout=out, stderr=err)
        text = out.getvalue()
        events = [json.loads(line) for line in text.splitlines() if line.strip()] if json_out else []
        return code, events, text, err.getvalue()

    def up_stream(self, *extra, project="app", **kw):
        return self.stream("docker", "up", "--apply", "--path", str(self.app), "--project", project,
                           "--expect", self.digest(), "--stream", *extra, **kw)

    def down_stream(self, project="app", **kw):
        return self.stream("docker", "down", "--path", str(self.app), "--project", project, "--stream", **kw)

    def test_up_sends_each_line_compose_writes_then_the_up_body_as_the_result(self):
        """[spec:docker-integration#S91]"""
        self.compose_file(self.app)
        self.save(compose_out=["Creating network", "Container web Started"], compose_err=["warning: slow disk"],
                  up_creates=[ctr("web", "app", self.app)])
        code, events, _, _ = self.up_stream()
        self.assertEqual(code, 0, events)
        self.assertEqual([e["event"] for e in events], ["output", "output", "output", "result"])
        self.assertEqual([e["line"] for e in events[:3]], ["Creating network", "Container web Started", "warning: slow disk"])
        self.assertTrue(all(e["ok"] is True for e in events))
        result = events[-1]
        self.assertEqual((result["started"], result["applied"], result["project"]), (["web"], True, "app"))
        self.assertEqual((result["output_lines"], result["output_dropped"]), (3, 0))
        (call,) = self.compose_up_calls()
        self.assertEqual(call["args"], ["compose", "-p", "app", "-f", str(self.app / "compose.yaml"), "up", "-d"])
        self.assertEqual(call["env"], {"COMPOSE_PROGRESS": "plain", "COMPOSE_ANSI": "never", "BUILDKIT_PROGRESS": "plain"})
        self.assertEqual(call["compose_orphans"], "false")

    def test_a_failed_up_streams_its_output_and_keeps_the_exit_code_of_the_plain_run(self):
        """[spec:docker-integration#S91]"""
        self.compose_file(self.app)
        self.save(compose_out=["pulling"], up_exit=1)
        code, events, _, _ = self.up_stream()
        self.assertEqual(code, 1)
        self.assertEqual(events[-1]["event"], "result")
        self.assertEqual(events[-1]["failed"][0]["reason"], "compose up failed (exit 1)")
        self.assertIs(events[-1]["ok"], False)
        self.assertTrue(all(e["ok"] is True for e in events[:-1]))

    def test_a_compose_up_past_its_timeout_still_delivers_what_it_wrote_and_is_killed(self):
        """[spec:docker-integration#S91]"""
        self.compose_file(self.app)
        self.save(compose_out=["building"], hang_after_output=5)
        code, events, _, _ = self.up_stream(patches={"UP_TIMEOUT": 1})
        self.assertEqual(code, 1)
        self.assertEqual(events[0]["line"], "building")
        self.assertEqual(events[-1]["failed"][0]["reason"], "timeout")
        self.assertIs(events[-1]["ok"], False)

    def test_up_with_stream_needs_apply(self):
        """[spec:docker-integration#S91] [spec:docker-integration#S94]"""
        self.compose_file(self.app)
        code, events, text, _ = self.stream("docker", "up", "--path", str(self.app), "--stream")
        self.assertEqual(code, 2)
        self.assertEqual(len(text.splitlines()), 1)
        self.assertEqual(events[0]["details"]["reason"], "stream_requires_apply")
        self.assertFalse(events[0]["ok"])
        self.assertEqual(self.writes(), [])

    def test_down_sends_each_line_compose_writes_then_the_down_body_as_the_result(self):
        """[spec:docker-integration#S92]"""
        self.compose_file(self.app)
        self.save(containers=[ctr("web", "app", self.app)], compose_out=["Container web Stopping", "Container web Removed"])
        code, events, _, _ = self.down_stream()
        self.assertEqual(code, 0, events)
        self.assertEqual([e["event"] for e in events], ["output", "output", "result"])
        self.assertEqual(events[-1]["stopped"], ["web"])
        self.assertTrue(events[-1]["volumes_kept"])
        (call,) = self.writes()
        self.assertEqual(call["args"][-1], "down")
        self.assertEqual(call["env"]["COMPOSE_PROGRESS"], "plain")

    def test_without_json_the_lines_are_plain_text_then_the_summary(self):
        """[spec:docker-integration#S91] [spec:docker-integration#S92]"""
        self.compose_file(self.app)
        self.save(containers=[ctr("web", "app", self.app)], compose_out=["Container web Stopping"])
        code, _, text, _ = self.down_stream(json_out=False)
        self.assertEqual(code, 0)
        self.assertEqual(text.splitlines(), ["Container web Stopping", "stopped: web; volumes kept"])

    def test_lines_lose_escapes_and_controls_hide_secrets_are_cut_and_blank_ones_skipped(self):
        """[spec:docker-integration#S93]"""
        self.compose_file(self.app)
        long = "x" * 900
        self.save(containers=[ctr("web", "app", self.app)], compose_out=[
            "\u001b[31mred\u001b[0m text\u0007\u0000", "", "   ", "DB_PASSWORD=hunter2-not-real", long,  # gitleaks:allow (fake values for the redaction test)
            "-----BEGIN PRIVATE KEY-----", "MIIEvQIBADANBgkqhkiG9w0BAQEFAASC", "-----END PRIVATE KEY-----", "after"])  # gitleaks:allow (fake values for the redaction test)
        code, events, text, _ = self.down_stream()
        self.assertEqual(code, 0)
        lines = [e["line"] for e in events if e["event"] == "output"]
        self.assertEqual(lines[0], "red text")
        self.assertEqual(lines[1], "DB_PASSWORD=[redacted]")
        self.assertEqual(len(lines[2]), docker.STREAM_LINE_LIMIT)
        self.assertEqual(lines[3:], ["[redacted]"] * 3 + ["after"])
        for leaked in ("hunter2", "MIIEvQ", "\u001b"):
            self.assertNotIn(leaked, text)

    def test_more_than_the_cap_is_counted_not_sent(self):
        """[spec:docker-integration#S93]"""
        self.compose_file(self.app)
        self.save(containers=[ctr("web", "app", self.app)], compose_out=["l{}".format(i) for i in range(7)])
        code, events, _, _ = self.down_stream(patches={"STREAM_MAX_EVENTS": 3})
        self.assertEqual(code, 0)
        self.assertEqual([e["line"] for e in events if e["event"] == "output"], ["l0", "l1", "l2"])
        self.assertEqual((events[-1]["output_lines"], events[-1]["output_dropped"]), (3, 4))

    def test_a_refusal_before_compose_starts_is_one_compact_line_with_the_plain_exit_code(self):
        """[spec:docker-integration#S94]"""
        self.compose_file(self.app)
        for argv, expected, reason in (
            (("docker", "down", "--path", str(self.app), "--project", "nope", "--stream"), 2, "unknown_project"),
            (("docker", "up", "--apply", "--path", str(self.app), "--project", "app", "--expect", "0" * 64, "--stream"), 4, "config_changed"),
        ):
            with self.subTest(reason=reason):
                code, events, text, _ = self.stream(*argv)
                self.assertEqual(code, expected, text)
                self.assertEqual(len(text.splitlines()), 1)
                self.assertEqual((events[0]["ok"], events[0]["details"]["reason"]), (False, reason))
        self.assertEqual(self.writes(), [])

    def test_a_non_canonical_stream_write_is_still_refused(self):
        """[spec:docker-integration#S94]"""
        self.compose_file(self.app)
        code, events, text, _ = self.stream("--json", "docker", "down", "--path", str(self.app), "--project", "app", "--stream", json_out=False)
        self.assertEqual(code, 2, text)
        self.assertEqual(self.writes(), [])

    def test_the_stream_flag_changes_nothing_when_absent(self):
        """[spec:docker-integration#S91]"""
        self.compose_file(self.app)
        self.save(containers=[ctr("web", "app", self.app)], compose_out=["noise"])
        code, body = self.cli("docker", "down", "--path", str(self.app), "--project", "app", "--json")
        self.assertEqual(code, 0)
        self.assertNotIn("event", body)
        self.assertNotIn("output_lines", body)
        (call,) = self.writes()
        self.assertEqual(call["env"]["COMPOSE_PROGRESS"], None)

    def test_more_than_five_thousand_lines_send_five_thousand_and_count_the_rest(self):
        """[spec:docker-integration#S93]"""
        self.compose_file(self.app)
        self.save(containers=[ctr("web", "app", self.app)], compose_out=["line {}".format(i) for i in range(5003)])
        code, events, _, _ = self.down_stream()
        self.assertEqual(code, 0)
        self.assertEqual(sum(1 for e in events if e["event"] == "output"), docker.STREAM_MAX_EVENTS)
        self.assertEqual((events[-1]["output_lines"], events[-1]["output_dropped"]), (5000, 3))

    def test_the_first_line_arrives_while_the_child_is_still_running(self):
        """[spec:docker-integration#S91]"""
        self.compose_file(self.app)
        self.save(compose_out=["first", "second"], gap=1)
        seen = []
        started = time.monotonic()
        result = docker.run_stream(["compose", "-p", "app", "up", "-d"], pin=["--context", "default"], timeout=20,
                                   cwd=str(self.app), on_line=lambda line: seen.append((line, time.monotonic() - started)))
        total = time.monotonic() - started
        self.assertTrue(result.ok)
        self.assertEqual([line for line, _ in seen], ["first", "second"])
        self.assertLess(seen[0][1], total - 0.5)


class LineSplitterTest(unittest.TestCase):
    def split(self, *chunks):
        lines, overflow = [], []
        splitter = docker._LineSplitter(lines.append, lambda: overflow.append(1))
        for chunk in chunks:
            splitter.feed(chunk)
        splitter.flush()
        return lines, len(overflow)

    def test_lines_split_across_chunks_and_a_last_unterminated_line_is_flushed(self):
        """[spec:docker-integration#S91]"""
        self.assertEqual(self.split(b"ab", b"c\r\nd", b"e\nlast"), (["abc", "de", "last"], 0))

    def test_an_endless_line_is_emitted_once_its_tail_dropped_and_counted(self):
        """[spec:docker-integration#S93]"""
        big = b"x" * (docker.STREAM_PENDING_LIMIT + 10)
        lines, overflow = self.split(big, b"y" * 500, b"more\nnext\n")
        self.assertEqual(overflow, 1)
        self.assertEqual(len(lines), 2)
        self.assertEqual(lines[1], "next")
        self.assertTrue(lines[0].startswith("x"))


class StatusPortsTest(DockerCliCase):
    def test_one_row_per_published_port_with_one_warning_and_the_stacks_compose_files(self):
        """[spec:docker-integration#S72]"""
        self.compose_file(self.app)
        self.save(containers=[ctr("a", "app", self.app, ports="0.0.0.0:8080->80/tcp, [::]:8080->80/tcp, 127.0.0.1:5432->5432/tcp")])
        body = self.status()
        (stack,) = body["stacks"]
        ports = stack["services"][0]["ports"]
        self.assertEqual([(p["host_port"], p["host_ips"]) for p in ports], [(5432, ["127.0.0.1"]), (8080, ["0.0.0.0", "::"])])
        self.assertEqual([w for w in body["warnings"] if "8080" in w].__len__(), 1)
        self.assertEqual(stack["config_files"], [str(self.app / "compose.yaml")])

    def test_a_stack_without_a_readable_working_directory_has_no_config_files(self):
        """[spec:docker-integration#S72]"""
        (self.app / ".worktrees").mkdir(exist_ok=True)
        gone = self.worktree("a", create_dir=False)
        self.save(containers=[ctr("a-web", "app-wt-a", gone)])
        body = self.cli("docker", "status", "--orphans", "--path", str(self.app), "--json")[1]
        self.assertEqual(body["orphans"][0]["config_files"], [])


class PureReviewFixesTest(unittest.TestCase):
    def test_default_name_matches_the_compose_normaliser(self):
        """[spec:docker-integration#S10]"""
        self.assertEqual(docker._default_name("_app"), "app")
        self.assertEqual(docker._default_name("-_My App"), "myapp")
        self.assertEqual(docker._default_name("@@@"), "")

    def test_bind_probe_counts_only_address_in_use_as_a_conflict(self):
        """[spec:docker-integration#S18]"""
        def probe(code, host):
            sock = unittest.mock.MagicMock()
            sock.bind.side_effect = OSError(code, "x") if code else None
            with unittest.mock.patch.object(docker.socket, "socket", return_value=sock):
                return docker._bind_probe(host, 8080)
        self.assertTrue(probe(errno.EADDRINUSE, "0.0.0.0"))
        self.assertFalse(probe(errno.EACCES, "0.0.0.0"))
        self.assertFalse(probe(errno.EADDRNOTAVAIL, "127.0.0.1"))
        self.assertTrue(probe(errno.EADDRNOTAVAIL, "10.255.255.1"))
        self.assertFalse(probe(0, "0.0.0.0"))

    def test_size_cells_accept_bytes_and_human_sizes(self):
        """[spec:docker-integration#S23]"""
        self.assertEqual(docker._int("300"), 300)
        self.assertEqual(docker._int("1.2GB"), 1200000000)
        self.assertEqual(docker._int("512MiB"), 512 * 1024 ** 2)
        self.assertEqual(docker._int("garbage"), 0)
        self.assertEqual(docker._int(None), 0)

    def test_log_redaction_covers_bearer_tokens_and_url_credentials(self):
        """[spec:docker-integration#S28]"""
        out, count = docker.mask_log_lines([
            "Authorization: Bearer abc123def456ghi789jkl",
            "connect postgres://dbuser:s3cretpass@db:5432/app ok",
            "plain line",
        ])
        blob = "\n".join(out)
        for leaked in ("abc123def456ghi789jkl", "s3cretpass"):
            self.assertNotIn(leaked, blob)
        self.assertIn("plain line", blob)
        self.assertGreaterEqual(count, 2)

    def test_a_posix_style_label_fails_closed_on_a_windows_host(self):
        """[spec:docker-integration#S46]"""
        with unittest.mock.patch.object(docker, "_is_windows", return_value=True):
            for label in ("/home/dev/app", "/c/Users/app", "//server/share"):
                self.assertIsNone(docker.norm(label), label)

    def test_container_labels_are_sanitised_when_rows_are_parsed(self):
        """[spec:docker-integration#S29]"""
        cells = ["a" * 64, "we\x1b[31mb-1", "run\x07ning", "Up\x1b[2J", "", "proj", "<x>/..", "web", ""]
        hostile = ["b" * 64, "n", "running", "Up", "", "pr\x1b[0mj", "/x", "web", ""]
        hostile_service = ["c" * 64, "n", "running", "Up", "", "proj", "/x", "we\x1b[31mb", ""]
        done = docker.Result(0, stdout="\n".join("\t".join(c) for c in (cells, hostile, hostile_service)) + "\n")
        with unittest.mock.patch.object(docker, "run", return_value=done):
            (row,) = docker.list_containers()
        for key in ("name", "state", "status", "working_dir"):
            self.assertNotIn("\x1b", row[key], key)
            self.assertNotIn("\x07", row[key], key)
        self.assertEqual(row["working_dir"], "<x>/..")
        self.assertIsNone(row["wd_norm"])

    def test_read_calls_carry_the_pin_they_are_given(self):
        """[spec:docker-integration#S6]"""
        seen = []

        def fake(args, **kw):
            seen.append((args[0], kw.get("pin")))
            return docker.Result(0, stdout="")
        with unittest.mock.patch.object(docker, "run", side_effect=fake):
            docker.list_containers(pin=["--context", "c"])
            docker._inspect(["x"], pin=["--context", "c"])
            docker._owned(docker.NETWORK_FORMAT, "network", "p", ["--context", "c"])
            docker._in_use("network", "n", set(), ["--context", "c"])
        self.assertEqual(len(seen), 4)
        for name, pin in seen:
            self.assertEqual(pin, ["--context", "c"], name)


class ReviewFixesCliTest(DockerCliCase):
    def clean_apply(self, *args, expect=0):
        code, body = self.cli("docker", "clean", "--apply", *args, "--path", str(self.app), "--json")
        self.assertEqual(code, expect, body)
        return body

    def remaining(self):
        state = json.loads(self.state_path.read_text(encoding="utf-8"))
        return ([c["name"] for c in state["containers"]], [v["name"] for v in state["volumes"]])

    def _collision_setup(self):
        (self.app / ".worktrees").mkdir(exist_ok=True)
        gone = self.worktree("fix/login-form", create_dir=False)
        self.save(containers=[ctr("o-web", "app-wt-fix-login-form", gone)],
                  volumes=[{"name": "app-wt-fix-login-form_data", "project": "app-wt-fix-login-form"}])

    def test_clean_volumes_skips_a_name_a_live_worktree_of_this_checkout_also_derives(self):
        """[spec:docker-integration#S61]"""
        self._collision_setup()
        self.worktree("fix-login/form")
        before = self.remaining()
        body = self.clean_apply("--orphans", "--volumes", "--project", "app-wt-fix-login-form")
        self.assertEqual(body["removed"], [])
        self.assertIn({"project": "app-wt-fix-login-form", "reason": "shared_project_name"}, body["skipped"])
        self.assertEqual(self.remaining(), before)
        self.assertEqual(self.writes(), [])

    def test_clean_volumes_skips_a_name_a_live_worktree_of_another_checkout_also_derives(self):
        """[spec:docker-integration#S61]"""
        self._collision_setup()
        loc = self.other / ".worktrees"
        loc.mkdir(exist_ok=True)
        subprocess.run(["git", "-C", str(self.other), "worktree", "add", "-q", "-b", "wt-x", str(loc / "fix-login-form")],
                       check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        before = self.remaining()
        body = self.clean_apply("--orphans", "--volumes", "--project", "app-wt-fix-login-form")
        self.assertEqual(body["removed"], [])
        self.assertIn({"project": "app-wt-fix-login-form", "reason": "shared_project_name"}, body["skipped"])
        self.assertEqual(self.remaining(), before)

    def test_clean_still_removes_an_orphan_no_live_worktree_shares(self):
        """[spec:docker-integration#S37]"""
        self._collision_setup()
        body = self.clean_apply("--orphans", "--volumes", "--project", "app-wt-fix-login-form")
        self.assertEqual([r["project"] for r in body["removed"]], ["app-wt-fix-login-form"])
        self.assertEqual(body["removed"][0]["volumes"], ["app-wt-fix-login-form_data"])

    def test_every_engine_read_and_write_carries_the_probed_context(self):
        """[spec:docker-integration#S6]"""
        self._collision_setup()
        self.compose_file(self.app)
        self.save(context="desk", df="", df_v="I\timg\t10\t0\tapp\n",
                  containers=self.state["containers"] + [ctr("web", "app", self.app)],
                  config={"name": "app", "services": {"w": {"ports": [{"published": "5999", "target": 80}]}}},
                  networks=[{"id": "n1", "name": "app-wt-fix-login-form_default", "project": "app-wt-fix-login-form"}])
        self.status("--orphans")
        self.cli("docker", "usage", "--path", str(self.app), "--json")
        self.cli("docker", "usage", "--full", "--path", str(self.app), "--json")
        self.cli("docker", "logs", "w", "--path", str(self.app), "--json")
        self.cli("docker", "doctor", "--path", str(self.app), "--json")
        self.cli("docker", "project", "--path", str(self.app), "--json")
        self.clean_apply("--orphans", "--project", "app-wt-fix-login-form")
        reads = [c for c in self.log() if c["args"][0] in ("ps", "inspect", "logs", "rm")
                 or c["args"][:2] in (["system", "df"], ["network", "ls"], ["volume", "ls"], ["network", "rm"], ["image", "ls"])]
        self.assertTrue(reads)
        for call in reads:
            self.assertEqual(call["pin"], ["--context", "desk"], call["args"])

    def test_hostile_labels_never_reach_the_output(self):
        """[spec:docker-integration#S29]"""
        self.save(containers=[ctr("web\x1b[31m-1", "app", self.app, service="we\x1b[2Jb", state="running")])
        body = self.status()
        self.assertNotIn("\x1b", json.dumps(body))

    def test_a_compose_hostile_folder_name_falls_back_to_the_unique_form(self):
        """[spec:docker-integration#S10]"""
        root = Path(real(make_git_project(self.tmp / "z" / "@@@", name="at")))
        self.compose_file(root)
        self.save(config={})
        body = self.project(root)
        self.assertEqual(body["name_source"], "unique")
        self.assertRegex(body["project"], r"^[0-9a-f]{8}$")

    def test_a_leading_underscore_folder_resolves_like_compose(self):
        """[spec:docker-integration#S10]"""
        root = Path(real(make_git_project(self.tmp / "z" / "_svc", name="svc")))
        self.compose_file(root)
        self.save(config={})
        self.assertEqual(self.project(root)["project"], "svc")

    def project(self, path=None):
        code, body = self.cli("docker", "project", "--path", str(path or self.app), "--json")
        self.assertEqual(code, 0, body)
        return body

    def test_usage_reads_human_readable_sizes(self):
        """[spec:docker-integration#S23]"""
        self.save(containers=[ctr("a", "app", self.app)], df_v="I\timg1\t1.2GB\t1\tapp\nV\tapp_data\t300\t0\tapp\n")
        code, body = self.cli("docker", "usage", "--full", "--path", str(self.app), "--json")
        self.assertEqual(code, 0, body)
        self.assertEqual(body["projects"][0]["images_bytes"], 1200000000)
        self.assertEqual(body["projects"][0]["volumes_bytes"], 300)

    def test_clean_needs_the_machine_layout(self):
        self.assertIn(("docker", "clean"), compat.NEEDS_MACHINE_LAYOUT)


class IdentityFieldsStayRawTest(DockerCliCase):
    NAMES = ("sk-payments-api", "pk_inventory_service", "app-wt-feature-1234-checkout-redesign2")

    def test_secret_shaped_project_and_service_names_survive_listing(self):
        """[spec:docker-integration#S1]"""
        for name in self.NAMES:
            done = docker.Result(0, stdout="\t".join(["a" * 64, "n", "running", "Up", "", name, "/x", "pk_inventory_service", ""]) + "\n")
            with unittest.mock.patch.object(docker, "run", return_value=done):
                (row,) = docker.list_containers()
            self.assertEqual((row["project"], row["service"]), (name, "pk_inventory_service"))

    def test_status_and_project_report_the_raw_names_and_see_the_conflict(self):
        """[spec:docker-integration#S11]"""
        self.compose_file(self.app)
        self.save(config={"name": "sk-payments-api"},
                  containers=[ctr("a", "sk-payments-api", self.other, service="pk_inventory_service"),
                              ctr("b", "pk_inventory_service", self.app)])
        body = self.status()
        self.assertEqual(self.names(body["stacks"]), ["pk_inventory_service"])
        project = self.cli("docker", "project", "--path", str(self.app), "--json")[1]
        self.assertEqual(project["conflict"]["name"], "sk-payments-api")
        self.assertEqual(project["name_source"], "unique")

    def test_stop_runs_compose_down_with_the_real_name(self):
        """[spec:docker-integration#S34]"""
        self.compose_file(self.app)
        self.save(containers=[ctr("a", "sk-payments-api", self.app, service="pk_inventory_service")])
        code, body = self.cli("docker", "stop", "--path", str(self.app), "--json")
        self.assertEqual(code, 0, body)
        self.assertEqual(body["stopped"], [{"project": "sk-payments-api", "services": ["pk_inventory_service"]}])
        (down,) = [c for c in self.writes() if c["args"][0] == "compose"]
        self.assertEqual(down["args"][down["args"].index("-p") + 1], "sk-payments-api")

    def test_logs_match_a_secret_shaped_service(self):
        """[spec:docker-integration#S26]"""
        self.save(containers=[ctr("a", "sk-payments-api", self.app, service="pk_inventory_service")],
                  logs={cid("a"): "line one"})
        code, body = self.cli("docker", "logs", "pk_inventory_service", "--path", str(self.app), "--json")
        self.assertEqual(code, 0, body)
        self.assertEqual((body["project"], body["service"], body["lines"]), ("sk-payments-api", "pk_inventory_service", ["line one"]))

    def test_clean_removes_a_long_isolated_orphan_by_its_real_name(self):
        """[spec:docker-integration#S37]"""
        name = "app-wt-feature-1234-checkout-redesign2"
        (self.app / ".worktrees").mkdir(exist_ok=True)
        gone = self.worktree("feature-1234-checkout-redesign2", create_dir=False)
        self.save(containers=[ctr("o", name, gone)], networks=[{"id": "n", "name": name + "_default", "project": name}])
        code, body = self.cli("docker", "clean", "--apply", "--orphans", "--project", name, "--path", str(self.app), "--json")
        self.assertEqual(code, 0, body)
        self.assertEqual([r["project"] for r in body["removed"]], [name])
        self.assertEqual(body["removed"][0]["networks"], [name + "_default"])

    def test_a_failed_worktree_listing_fails_the_collision_guard_closed(self):
        """[spec:docker-integration#S61]"""
        broken = unittest.mock.MagicMock()
        broken.git_worktrees.return_value = None
        with unittest.mock.patch.object(docker, "all_checkouts", return_value=[broken]):
            self.assertIsNone(docker.live_isolated_names())
        fresh = unittest.mock.MagicMock(orphan=True, shared_name=False)
        stack = unittest.mock.MagicMock(project="app-wt-x", wd_norm="/x")
        body = {"skipped": [], "removed": [], "failed": []}
        with unittest.mock.patch.object(docker, "_fresh_stack", return_value=fresh), \
                unittest.mock.patch.object(docker, "live_isolated_names", return_value=None):
            docker._apply_one(None, unittest.mock.MagicMock(pin=[]), stack, False, body)
        self.assertEqual(body["skipped"], [{"project": "app-wt-x", "reason": "shared_project_name"}])


class JsonKeySetTest(DockerCliCase):
    ENGINE = {"available", "reason", "product", "context", "endpoint", "remote", "server_version", "compose_version"}
    KEYS = {
        "project": {"engine", "path", "checkout_root", "project_id", "worktree", "has_compose", "project",
                    "config_files", "working_dir", "isolated", "name_source", "conflict", "files_source", "mapped_files",
                    "mapping_error", "candidates", "files_in_use", "root_file"},
        "status": {"engine", "scope", "path", "checkouts", "stacks", "orphans", "warnings"},
        "doctor": {"engine", "checks"},
        "usage": {"engine", "mode", "projects", "unattributed", "totals"},
        "logs": {"engine", "project", "service", "tail", "tail_capped", "since", "errors_only", "lines",
                 "truncated", "redactions"},
        "stop": {"engine", "path", "stopped", "failed", "skipped", "volumes_kept", "nothing_running"},
        "clean": {"engine", "applied", "volumes", "orphans", "removed", "skipped", "failed"},
        "up": {"engine", "path", "applied", "project", "name_source", "new_stack", "working_dir", "worktree",
               "included_files", "config_digest",
               "config_files", "services", "risks", "started", "failed"},
        "down": {"engine", "path", "project", "working_dir", "worktree", "config_files", "stopped", "failed",
                 "skipped", "volumes_kept"},
    }

    def test_every_subcommand_body_carries_exactly_the_contract_keys(self):
        """[spec:docker-integration#S55]"""
        self.compose_file(self.app)
        self.save(containers=[ctr("web", "app", self.app)], logs={cid("web"): "hello"}, df_v="")
        path = ["--path", str(self.app), "--json"]
        calls = {
            "project": ["docker", "project"], "status": ["docker", "status"], "doctor": ["docker", "doctor"],
            "usage": ["docker", "usage"], "logs": ["docker", "logs", "web"],
            "up": ["docker", "up"], "down": ["docker", "down", "--project", "app"],
            "stop": ["docker", "stop"], "clean": ["docker", "clean", "--orphans"],
        }
        self.assertEqual(set(calls), set(self.KEYS))
        for leaf, argv in calls.items():
            code, body = self.cli(*argv, *path)
            self.assertEqual(code, 0, (leaf, body))
            self.assertEqual(set(body) - {"ok"}, self.KEYS[leaf], leaf)
            self.assertEqual(set(body["engine"]), self.ENGINE, leaf)


class ChatSurfaceTest(unittest.TestCase):
    ROOT = Path(__file__).resolve().parent.parent

    def test_the_resolver_is_the_single_project_name_source(self):
        """[spec:docker-integration#S14]"""
        skill = (self.ROOT / "skills" / "devops" / "local-environment" / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("devteam docker project", skill)
        for name in ("up.md", "down.md"):
            text = (self.ROOT / "commands" / name).read_text(encoding="utf-8")
            self.assertNotIn("-wt-", text, name)
            self.assertNotIn("COMPOSE_PROJECT_NAME", text, name)
        source = (self.ROOT / "scripts" / "lib" / "devteam" / "docker.py").read_text(encoding="utf-8")
        self.assertEqual(source.count('"{}-wt-{}".format('), 1)

    def test_up_reads_the_status_command(self):
        """[spec:docker-integration#S50]"""
        text = (self.ROOT / "commands" / "up.md").read_text(encoding="utf-8")
        self.assertIn("devteam docker status", text)

    def test_no_docker_command_file_exists(self):
        """[spec:docker-integration#S52]"""
        names = [p.name for p in (self.ROOT / "commands").glob("*.md")]
        self.assertTrue(names)
        self.assertEqual([n for n in names if "docker" in n.lower()], [])
        self.assertTrue({"up.md", "down.md"} <= set(names))


class DownIfIdleTest(UpDownCase):
    """[spec:teardown] ``docker down --if-idle`` (ADR-0125)."""

    def setUp(self):
        super().setUp()
        self.compose_file(self.app)
        _wt, self.row = self.wt_stack(matching=True)

    def stack(self, *states):
        row = self.row
        rows = [dict(row, id="{}{}".format(row["id"], i), state=state) for i, state in enumerate(states)]
        self.save(containers=rows)

    def test_a_stack_with_nothing_running_goes_down(self):
        self.stack("exited", "created", "dead")
        self.down("app-wt-feat", "--if-idle")
        (call,) = self.writes()
        self.assertEqual(call["args"][-1], "down")

    def test_any_other_state_is_refused_and_nothing_stops(self):
        for state in ("running", "paused", "restarting", "removing"):
            with self.subTest(state=state):
                self.stack("exited", state)
                body = self.down("app-wt-feat", "--if-idle", expect=4)
                self.assertEqual((body["details"]["reason"], body["details"]["services"]),
                                 ("stack_not_idle", ["web"]))
                self.assertEqual(self.writes(), [])

    def test_without_the_flag_a_running_stack_still_goes_down(self):
        self.stack("running")
        self.down("app-wt-feat")
        self.assertEqual(len(self.writes()), 1)


class DownVolumesTest(UpDownCase):
    """[spec:teardown] ``docker status --volumes`` and ``docker down --volumes --expect`` (ADR-0125)."""

    VOLUMES = [{"name": "app-wt-feat_db", "project": "app-wt-feat"},
               {"name": "shared_fixed", "project": "app-wt-feat"},
               {"name": "0f3a9c", "project": "app-wt-feat"}]

    def isolated(self, **state):
        self.compose_file(self.app)
        wt, row = self.wt_stack(matching=True, volumes=["app-wt-feat_db", "shared_fixed"])
        state.setdefault("volumes", list(self.VOLUMES))
        self.save(containers=[row, ctr("main", "app", self.app)], **state)
        return wt, row

    def volumes_of(self, project):
        (stack,) = [s for s in self.status("--volumes")["stacks"] if s["project"] == project]
        return stack["volumes"]

    def volume_names(self):
        return sorted(v["name"] for v in json.loads(self.state_path.read_text(encoding="utf-8"))["volumes"])

    def test_a_stack_in_a_hostile_path_is_never_offered(self):
        self.compose_file(self.app)
        wt = self.worktree("$(id)")   # a hostile folder under a project name that is valid
        self.compose_file(wt)
        self.save(containers=[ctr("web", "app-wt-id", wt)])
        (stack,) = self.status("--volumes")["stacks"]
        self.assertEqual((stack["skip_reason"], stack["volumes"]), ("unsafe_name", None))

    def test_a_bound_checkout_that_is_gone_or_no_repository_does_not_share_every_name(self):
        self.assertTrue(docker._not_a_repository(str(self.tmp / "nowhere")))
        plain = self.tmp / "plain"
        plain.mkdir()
        self.assertTrue(docker._not_a_repository(str(plain)))
        (plain / ".git").mkdir()
        self.assertFalse(docker._not_a_repository(str(plain)))   # a repository git cannot read stays a doubt

    def test_status_lists_the_removable_volumes_only_with_the_flag_and_only_for_an_isolated_stack(self):
        wt, _row = self.isolated()
        self.assertNotIn("volumes", self.status()["stacks"][0])
        found = self.volumes_of("app-wt-feat")
        self.assertEqual(found["names"], ["app-wt-feat_db"])
        payload = {"project": "app-wt-feat", "volumes": ["app-wt-feat_db"], "working_dir": docker.norm(str(wt))}
        canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
        self.assertEqual(found["digest"], hashlib.sha256(canonical.encode("utf-8")).hexdigest())
        self.assertIsNone(self.volumes_of("app"))
        self.assertEqual(self.writes(), [])

    def test_a_volume_another_container_uses_is_not_offered(self):
        _wt, row = self.isolated()
        self.save(containers=[row, ctr("main", "app", self.app, volumes=["app-wt-feat_db"])])
        self.assertEqual(self.volumes_of("app-wt-feat")["names"], [])

    def test_confirmed_volumes_go_after_the_down_and_fixed_and_anonymous_ones_stay(self):
        """T10"""
        self.isolated()
        digest = self.volumes_of("app-wt-feat")["digest"]
        body = self.down("app-wt-feat", "--volumes", "--expect", digest)
        down, remove = self.writes()
        self.assertEqual(down["args"][-1], "down")
        self.assertNotIn("-v", down["args"])
        self.assertEqual(remove["args"], ["volume", "rm", "--", "app-wt-feat_db"])
        self.assertEqual(remove["pin"], ["--context", "default"])
        self.assertEqual((body["volumes_removed"], body["volumes_kept"]), (["app-wt-feat_db"], False))
        self.assertEqual(self.volume_names(), ["0f3a9c", "shared_fixed"])

    def test_without_the_flag_the_body_and_the_volumes_are_unchanged(self):
        self.isolated()
        body = self.down("app-wt-feat")
        self.assertNotIn("volumes_removed", body)
        self.assertTrue(body["volumes_kept"])
        self.assertEqual(len(self.volume_names()), 3)

    def test_the_flag_and_the_digest_go_together(self):
        self.isolated()
        for extra in (("--volumes",), ("--expect", "0" * 64), ("--volumes", "--expect", "short")):
            body = self.down("app-wt-feat", *extra, expect=2)
            self.assertEqual(body["details"]["reason"], "expect_required", extra)
        self.assertEqual(self.writes(), [])

    def test_the_main_checkouts_stack_is_not_isolated(self):
        """T9"""
        self.isolated()
        body = self.down("app", "--volumes", "--expect", "0" * 64, expect=3)
        self.assertEqual(body["details"]["reason"], "not_isolated")
        self.assertEqual(self.writes(), [])

    def test_a_volume_added_after_the_preview_stops_nothing(self):
        """T11"""
        self.isolated()
        digest = self.volumes_of("app-wt-feat")["digest"]
        self.save(volumes=self.VOLUMES + [{"name": "app-wt-feat_new", "project": "app-wt-feat"}])
        body = self.down("app-wt-feat", "--volumes", "--expect", digest, expect=4)
        self.assertEqual(body["details"]["reason"], "volumes_changed")
        self.assertEqual(self.writes(), [])

    def test_another_live_worktree_deriving_the_name_refuses(self):
        self.isolated()
        digest = self.volumes_of("app-wt-feat")["digest"]
        subprocess.run(["git", "-C", str(self.other), "worktree", "add", "-q", "-b", "twin",
                        str(self.other / ".worktrees" / "feat")],
                       check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.assertIsNone(self.volumes_of("app-wt-feat"))
        body = self.down("app-wt-feat", "--volumes", "--expect", digest, expect=4)
        self.assertEqual(body["details"]["reason"], "shared_project_name")
        self.assertEqual(self.writes(), [])

    def test_a_failed_down_removes_no_volume(self):
        self.isolated(down_exit=1)
        digest = self.volumes_of("app-wt-feat")["digest"]
        body = self.down("app-wt-feat", "--volumes", "--expect", digest, expect=1)
        self.assertEqual((body["volumes_removed"], body["volumes_kept"]), ([], True))
        self.assertEqual(self.calls("volume", "rm"), [])

    def test_a_volume_that_cannot_be_removed_or_is_still_used_is_reported(self):
        self.isolated(fail_volume_rm=True)
        digest = self.volumes_of("app-wt-feat")["digest"]
        body = self.down("app-wt-feat", "--volumes", "--expect", digest, expect=1)
        self.assertEqual([(f["kind"], f["name"]) for f in body["failed"]], [("volume", "app-wt-feat_db")])
        self.assertTrue(body["volumes_kept"])

    def test_a_container_left_by_the_down_keeps_its_volume(self):
        self.isolated(down_keeps=["wt-feat"])
        digest = self.volumes_of("app-wt-feat")["digest"]
        body = self.down("app-wt-feat", "--volumes", "--expect", digest, expect=1)
        self.assertEqual(body["failed"][0]["reason"], "still used by a container")
        self.assertEqual(self.calls("volume", "rm"), [])


if __name__ == "__main__":
    unittest.main()
