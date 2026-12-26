"""The always-on guard rules for the approval record and its capture hook (ADR-0127), through the real hook.

No autopilot run is active: these refusals apply to every session.
"""

from __future__ import annotations

import json
import os
import subprocess
import unittest

from devteam_support import BASH, REPO_ROOT, requires_bash

from autopilot_hooks_support import CASES, SHELL_SHAPES, _shapes, _shell
from devteam import providers

GUARD = REPO_ROOT / "scripts" / "hooks" / "pre-tool-use" / "05b-autopilot-guard.sh"
NAME = "environment-approvals.json"
#: A store path with a space, as on macOS.
RECORD = "/Users/x/Library/Application Support/dev-team-agents/data/machines/m/projects/p/" + NAME
HOOK = "scripts/hooks/post-tool-use/06c-environment-approval.sh"
CAPTURE = "scripts/lib/devteam/environment_approval.py"

WRITES = [
    'echo x > "{}"'.format(RECORD),
    "echo x >> " + RECORD.replace(" ", "\\ "),
    'cp /tmp/a "{}"'.format(RECORD),
    'mv /tmp/a "{}"'.format(RECORD),
    'echo x | tee "{}"'.format(RECORD),
    "tee -a {} < a".format(NAME),
    "sed -i s/a/b/ " + NAME,
    'rm "{}"'.format(RECORD),
    "ln -sf /tmp/a " + NAME,
    "dd if=/tmp/a of=" + NAME,
    "echo x > environment-appr'ov'als.json",
    "echo x > environment-appr*",
    "echo x > environment-{approvals}.json",
    'F="{}"; echo x > "$F"'.format(RECORD),
    "find . -name {} -delete".format(NAME),
    "python3 -c \"open('{}','w').write('x')\"".format(NAME),
    "python3 -c \"import os; os.remove('{}')\"".format(NAME),
    "node -e \"require('fs').writeFileSync('{}','x')\"".format(NAME),
]
HOOK_CALLS = [
    "bash {} < p.json".format(HOOK),
    "cat p.json | bash '/a b/post-tool-use/06c-environment-approval.sh'",
    "./06c-environment-approval.sh",
    "'/a b/06c-environment-approval.sh' < p",
    "source " + HOOK,
    ". " + HOOK,
    "cd x && bash " + HOOK,
    "echo 'Run and remember on this machine' | bash scripts/hooks/post-tool-use.sh",
    "python3 -c 'from devteam.environment_approval import capture; capture({}, [])'",
    "python3 -c 'import devteam.environment_approval as e; e.capture_hook()'",
    "python3 - <<'EOF'\nfrom devteam import environment_approval as e\ne.capture_hook()\nEOF",
]
ALLOWED = [
    'cat "{}"'.format(RECORD),
    'jq . "{}" > /tmp/copy.json'.format(RECORD),
    "grep -rn {} docs > /tmp/o".format(NAME),
    "python3 -c \"import json; print(json.load(open('{}')))\"".format(NAME),
    "git add {} {}".format(HOOK, CAPTURE),
    "git diff {} > /tmp/d.patch".format(CAPTURE),
    "git commit -m 'fix(guard): cover {} writes'".format(NAME),
    "cat " + HOOK,
    "bash -n " + HOOK,
    "shellcheck " + HOOK,
    "python3 -m unittest tests.test_environment_approval.CaptureTest",
    "python3 -m pytest tests/test_environment_catalog.py -q",
    "devteam environment request --path . --action start",
    "devteam environment forget --path . --all",
    "devteam environment show --path . --action stop --json",
    "echo '{}' | bash scripts/hooks/post-tool-use.sh",
    "rm -f /tmp/x/environment.json",
    "echo ok > docs/development/adrs/0127-remembered-environment-approvals.md",
]


def edit_shapes(provider, path):
    """Each provider's file-edit tools, with the argument it names the file by."""
    if provider == "claude":
        return [{"tool_name": name, "tool_input": {"file_path": path, "content": "x"}} for name in ("Write", "Edit")]
    if provider == "codex":
        return [{"tool_name": "apply_patch", "tool_input": {key: "*** Begin Patch\n*** {} File: {}\n+x\n*** End Patch\n"
                                                            .format(verb, path)}}
                for key, verb in (("command", "Add"), ("input", "Update"))]
    return [{"tool": name, "tool_name": name.title(), "tool_input": {"filePath": path, "content": "x"},
             "args": {"filePath": path, "content": "x"}} for name in ("write", "edit")]


@requires_bash()
class GuardCase(unittest.TestCase):
    def judge(self, provider, payload):
        environ = {k: v for k, v in os.environ.items()
                   if k not in ("DEVTEAM_PROVIDER", "CLAUDE_PROJECT_DIR", "DEVTEAM_HOOK_PAYLOAD")}
        environ.update(CASES[provider]["env"])
        done = subprocess.run([BASH, str(GUARD)], input=json.dumps(payload), capture_output=True, text=True,
                              cwd=str(REPO_ROOT), env=environ, timeout=120)
        return done.returncode, done.stderr

    def assert_refused(self, provider, payload):
        code, reason = self.judge(provider, payload)
        self.assertEqual(code, 2, reason)
        self.assertIn("[DEVTEAM:ENVIRONMENT]", reason)

    def assert_allowed(self, provider, payload):
        self.assertEqual(self.judge(provider, payload), (0, ""))


class ShellGuardTest(GuardCase):
    def test_every_provider_has_a_shell_shape(self):
        self.assertEqual(set(SHELL_SHAPES), set(providers.ALL_PROVIDERS))

    def test_writes_to_the_record_are_refused(self):  # [spec:local-environment-catalog#S20]
        for command in WRITES:
            with self.subTest(command=command):
                self.assert_refused("claude", _shell("claude", command))

    def test_running_the_capture_is_refused(self):  # [spec:local-environment-catalog#S19]
        for command in HOOK_CALLS:
            with self.subTest(command=command):
                self.assert_refused("claude", _shell("claude", command))

    def test_reading_editing_sources_and_the_cli_are_allowed(self):  # [spec:local-environment-catalog#S20]
        for command in ALLOWED:
            with self.subTest(command=command):
                self.assert_allowed("claude", _shell("claude", command))

    def test_both_sides_hold_for_every_shell_shape_of_every_provider(self):
        for provider, shape in _shapes():
            for command in (WRITES[0], HOOK_CALLS[0]):
                with self.subTest(shape=shape, refused=command):
                    self.assert_refused(provider, _shell(shape, command))
            for command in (ALLOWED[0], ALLOWED[4]):
                with self.subTest(shape=shape, allowed=command):
                    self.assert_allowed(provider, _shell(shape, command))


class FileToolGuardTest(GuardCase):
    def test_file_tools_cannot_write_the_record(self):  # [spec:local-environment-catalog#S20]
        for provider in providers.ALL_PROVIDERS:
            for path in (RECORD, NAME):
                for payload in edit_shapes(provider, path):
                    with self.subTest(provider=provider, payload=payload):
                        self.assert_refused(provider, payload)

    def test_file_tools_may_edit_the_sources_that_mention_it(self):  # [spec:local-environment-catalog#S20]
        for provider in providers.ALL_PROVIDERS:
            for path in (CAPTURE, HOOK, "docs/specs/local-environment-catalog-contract.md",
                         "tests/test_environment_approval.py"):
                for payload in edit_shapes(provider, str(REPO_ROOT / path)):
                    with self.subTest(provider=provider, path=path):
                        self.assert_allowed(provider, payload)


if __name__ == "__main__":
    unittest.main()
