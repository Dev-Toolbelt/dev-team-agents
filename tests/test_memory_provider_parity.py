"""Provider parity for memory retrieval (ADR-0109): the pre-compact shown-set reset and the archive guarantee.

Runs the real `scripts/hooks/pre-compact.sh` with each provider's PreCompact payload shape. The
guard fails when a provider in `providers.ALL_PROVIDERS` has no case.
"""

import json
import os
import subprocess
import unittest

from devteam_support import REPO_ROOT, StoreTestCase, make_git_project, requires_bash

from devteam import providers

PRE_COMPACT = REPO_ROOT / "scripts" / "hooks" / "pre-compact.sh"

#: The payload each provider sends. opencode's is the one `experimental.session.compacting` builds
#: in `opencode/plugin/dev-team-agents.ts`: `session_id` and `sessionID` side by side, plus `provider`.
PAYLOADS = {
    "claude": lambda s: {"session_id": s, "hook_event_name": "PreCompact", "trigger": "auto"},
    "codex": lambda s: {"session_id": s, "hook_event_name": "PreCompact"},
    "opencode": lambda s: {"session_id": s, "sessionID": s, "provider": "opencode", "hook_event_name": "PreCompact"},
}


@requires_bash()
class PreCompactProviderParityTest(StoreTestCase):
    def setUp(self):
        super().setUp()
        self.repo = make_git_project(self.tmp / "app")
        self.state = self.tmp / "state"
        self.state.mkdir()

    def run_hook(self, payload):
        env = {"PATH": os.environ["PATH"], "HOME": str(self.tmp), "USER_DATA_DIR": str(self.state)}
        return subprocess.run(["bash", str(PRE_COMPACT)], input=json.dumps(payload), cwd=str(self.repo),
                              env=env, capture_output=True, text=True)

    def test_every_provider_has_a_payload_case(self):
        self.assertEqual(set(PAYLOADS), set(providers.ALL_PROVIDERS))

    def test_each_providers_payload_clears_only_its_own_shown_set(self):
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                session = "sess-" + provider
                mine = self.state / ".context-shown-{}".format(session)
                other = self.state / ".context-shown-other-{}".format(provider)
                queue = self.state / ".context-hints-{}".format(session)
                mine.write_text("recall:a\n", encoding="utf-8")
                other.write_text("recall:b\n", encoding="utf-8")
                queue.write_text("pending hint\n", encoding="utf-8")
                result = self.run_hook(PAYLOADS[provider](session))
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertFalse(mine.exists())
                self.assertEqual(other.read_text(encoding="utf-8"), "recall:b\n")
                self.assertEqual(queue.read_text(encoding="utf-8"), "pending hint\n")


if __name__ == "__main__":
    unittest.main()
