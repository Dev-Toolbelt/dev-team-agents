"""The session-start Docker hint (docker integration F7, S30-S33).

`scripts/hooks/session-start.sh` runs `devteam docker status --hint` and queues each output line on the
context-hints channel (ADR-0048). A fake `devteam` and `docker` sit on PATH; the hook runs in a throwaway
git repository, never the developer's own.
"""

import os
import stat
import subprocess
import time
import unittest

from devteam_support import REPO_ROOT, StoreTestCase, make_git_project, requires_bash

from devteam import providers

SESSION_START = REPO_ROOT / "scripts" / "hooks" / "session-start.sh"
PLUGIN = REPO_ROOT / "opencode" / "plugin" / "dev-team-agents.ts"

#: The SessionStart stdin each provider hands the hook. Claude Code and Codex send the event and the
#: session id; the opencode plugin sends the id on `session.created`. Fails when a provider is added
#: without a case.
START_PAYLOAD = {
    "claude": {"hook_event_name": "SessionStart", "session_id": "s1", "source": "startup"},
    "codex": {"hook_event_name": "SessionStart", "session_id": "s1", "source": "startup"},
    "opencode": {"session_id": "s1", "sessionID": "s1"},
}

HINT_LINES = ["Docker: 2 stacks running (web, db)", "Docker: 1 orphan stack (old-app)"]


@requires_bash()
class DockerSessionHintTest(StoreTestCase):
    def setUp(self):
        super().setUp()
        self.repo = make_git_project(self.tmp / "app")
        self.bin = self.tmp / "bin"
        self.bin.mkdir()

    def fake(self, name, body):
        path = self.bin / name
        path.write_text("#!/usr/bin/env bash\n" + body + "\n", encoding="utf-8")
        path.chmod(path.stat().st_mode | stat.S_IXUSR)

    def fake_devteam(self, lines=HINT_LINES, body=None):
        self.fake("devteam", body or "".join("echo '{}'\n".format(line) for line in lines))

    def run_hook(self, payload, path=None):
        import json

        env = dict(os.environ, HOME=str(self.tmp), PATH=path if path is not None else "{}:{}".format(self.bin, os.environ["PATH"]))
        # The hook reads its stdin with a 1 s timeout and, on a late or missing payload, has no session id and
        # queues nothing. A pipe fed by this process after the spawn makes that a race against the scheduler
        # (the first run under load lost it); a file that already holds the whole payload cannot.
        stdin_file = self.tmp / "session-start-payload.json"
        stdin_file.write_text(json.dumps(payload), encoding="utf-8")
        start = time.monotonic()
        with open(str(stdin_file), "rb") as stdin:
            result = subprocess.run(["bash", str(SESSION_START)], cwd=str(self.repo), env=env, stdin=stdin,
                                    capture_output=True, text=True, timeout=60)
        return result, time.monotonic() - start

    def queued(self, session="s1"):
        found = list(self.repo.rglob(".context-hints-{}".format(session)))
        return found[0].read_text(encoding="utf-8").splitlines() if found else []

    def add_compose(self, name="compose.yaml"):
        (self.repo / name).write_text("services: {}\n", encoding="utf-8")

    def test_every_provider_has_a_payload_case(self):
        self.assertEqual(set(START_PAYLOAD), set(providers.ALL_PROVIDERS))

    def test_the_opencode_plugin_sends_the_session_id_on_session_created(self):
        source = PLUGIN.read_text(encoding="utf-8")
        self.assertIn("session_id: startId", source)
        self.assertIn("session-start.sh`, startPayload", source)

    def test_hint_lines_are_queued_for_every_provider(self):  # [spec:docker-integration#S33]
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                for old in self.repo.rglob(".context-hints-s1"):
                    old.unlink()
                for old in self.repo.rglob(".context-shown-s1"):
                    old.unlink()
                self.add_compose()
                self.fake_devteam()
                self.fake("docker", "exit 0")
                result, _ = self.run_hook(START_PAYLOAD[provider])
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(self.queued(), HINT_LINES)

    def test_each_compose_file_name_enables_the_hint(self):  # [spec:docker-integration#S30]
        self.fake_devteam()
        self.fake("docker", "exit 0")
        for name in ("compose.yaml", "compose.yml", "docker-compose.yml", "docker-compose.yaml"):
            with self.subTest(file=name):
                for old in self.repo.rglob(".context-*-s1"):
                    old.unlink()
                self.add_compose(name)
                self.run_hook(START_PAYLOAD["claude"])
                self.assertEqual(self.queued(), HINT_LINES)
                (self.repo / name).unlink()

    def test_the_hint_is_passed_the_project_root(self):
        self.add_compose()
        self.fake_devteam(body='echo "$@" > "{}/argv"'.format(self.tmp))
        self.fake("docker", "exit 0")
        self.run_hook(START_PAYLOAD["claude"])
        self.assertTrue((self.tmp / "argv").read_text(encoding="utf-8").startswith("docker status --hint --path "))

    def test_nothing_is_queued_without_a_compose_file(self):  # [spec:docker-integration#S31]
        self.fake_devteam()
        self.fake("docker", "exit 0")
        result, _ = self.run_hook(START_PAYLOAD["claude"])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.queued(), [])

    def test_nothing_is_queued_when_docker_is_missing(self):
        self.add_compose()
        self.fake_devteam()
        result, _ = self.run_hook(START_PAYLOAD["claude"], path=self._path_without("docker"))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.queued(), [])

    def test_nothing_is_queued_when_devteam_is_missing(self):
        self.add_compose()
        self.fake("docker", "exit 0")
        result, _ = self.run_hook(START_PAYLOAD["claude"], path=self._path_without("devteam"))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.queued(), [])

    def test_a_failing_command_never_fails_the_session(self):
        self.add_compose()
        self.fake_devteam(body="echo boom >&2; exit 7")
        self.fake("docker", "exit 0")
        result, _ = self.run_hook(START_PAYLOAD["claude"])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.queued(), [])

    def test_a_hanging_command_is_cut_off_at_a_bound(self):  # [spec:docker-integration#S32]
        self.add_compose()
        self.fake_devteam(body="echo late; sleep 30")
        self.fake("docker", "exit 0")
        result, elapsed = self.run_hook(START_PAYLOAD["claude"])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertLess(elapsed, 20)
        self.assertEqual(self.queued(), [])

    def test_at_most_two_lines_are_queued(self):
        self.add_compose()
        self.fake_devteam(lines=["one", "two", "three"])
        self.fake("docker", "exit 0")
        self.run_hook(START_PAYLOAD["claude"])
        self.assertEqual(self.queued(), ["one", "two"])

    def test_no_session_id_means_nothing_is_queued(self):
        self.add_compose()
        self.fake_devteam()
        self.fake("docker", "exit 0")
        result, _ = self.run_hook({"hook_event_name": "SessionStart"})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(list(self.repo.rglob(".context-hints-*")), [])

    def _path_without(self, tool):
        """A PATH of symlinks to every standard tool the hook needs, minus ``tool``."""
        shim = self.tmp / "shim"
        shim.mkdir(exist_ok=True)
        for directory in os.environ["PATH"].split(os.pathsep):
            if not os.path.isdir(directory) or os.path.realpath(directory) == os.path.realpath(str(self.bin)):
                continue
            for entry in os.listdir(directory):
                if entry in ("docker", "devteam") or (shim / entry).exists():
                    continue
                try:
                    os.symlink(os.path.join(directory, entry), str(shim / entry))
                except OSError:
                    pass
        for kept in ("docker", "devteam"):
            if kept != tool and (self.bin / kept).exists():
                os.symlink(str(self.bin / kept), str(shim / kept))
        return str(shim)


if __name__ == "__main__":
    unittest.main()
