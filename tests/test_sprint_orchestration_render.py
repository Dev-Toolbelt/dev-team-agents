"""Native sprint orchestration routing reaches every provider command surface."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from devteam_support import REPO_ROOT

sys.path.insert(0, str(REPO_ROOT / "scripts" / "lib"))

from devteam import cli, providers  # noqa: E402


RENDERER = REPO_ROOT / "scripts" / "lib" / "render_provider.py"


def command_body(target, provider):
    if provider == "claude":
        return (target / ".claude" / "commands" / "devteam" / "sprint.md").read_text(encoding="utf-8")
    if provider == "codex":
        return (target / ".codex" / "skills" / "devteam-sprint" / "SKILL.md").read_text(encoding="utf-8")
    raw = (target / ".opencode" / "commands.snippet.jsonc").read_text(encoding="utf-8")
    data = json.loads("\n".join(line for line in raw.splitlines() if not line.startswith("//")))
    return data["devteam:sprint"]["template"]


class SprintOrchestrationRenderTest(unittest.TestCase):
    def test_native_branch_and_fallback_contract_reach_every_provider(self):
        with tempfile.TemporaryDirectory() as tmp:
            for provider in providers.ALL_PROVIDERS:
                target = Path(tmp) / provider
                target.mkdir()
                subprocess.run(
                    [
                        sys.executable,
                        str(RENDERER),
                        "--provider",
                        provider,
                        "--source-dir",
                        str(REPO_ROOT),
                        "--target-dir",
                        str(target),
                    ],
                    check=True,
                    capture_output=True,
                    text=True,
                )
                body = command_body(target, provider)
                with self.subTest(provider=provider):
                    self.assertIn("**Native orchestration mode.**", body)
                    self.assertIn("--orchestrate --all <scope-slug>", body)
                    self.assertIn("<scope-slug> --all --orchestrate", body)
                    self.assertIn("sprint_execution_strategy=worktree", body)
                    self.assertIn("sprint-orchestration/SKILL.md", body)
                    self.assertLess(body.index("**Status mode.**"), body.index("**Native orchestration mode.**"))
                    self.assertLess(body.index("**Native orchestration mode.**"), body.index("current-context/SKILL.md"))

    def test_orchestrator_loads_the_canonical_skill(self):
        body = (REPO_ROOT / "agents" / "orchestrator.md").read_text(encoding="utf-8")
        skill = REPO_ROOT / "skills" / "shared" / "sprint-orchestration" / "SKILL.md"
        self.assertTrue(skill.is_file())
        self.assertIn("skills/shared/sprint-orchestration/SKILL.md", body)

    def test_documented_cli_protocol_commands_parse_with_the_real_parser(self):
        protocol = (
            REPO_ROOT / "skills" / "shared" / "sprint-orchestration" / "references" / "cli-protocol.md"
        ).read_text(encoding="utf-8")
        parser = cli.build_parser()
        cases = [
            ("devteam backlog graph <scope> --path <root> --json",
             ["backlog", "graph", "demo", "--path", "/repo"], "cmd_backlog_graph"),
            (
                "devteam sprint-run manifest --path <root> --scope <scope> --base <base> "
                "--max-parallel <n> --budget-hours <hours> --json",
                ["sprint-run", "manifest", "--path", "/repo", "--scope", "demo", "--base", "main",
                 "--max-parallel", "3", "--budget-hours", "8"],
                "cmd_sprint_run_manifest",
            ),
            (
                "devteam sprint-run prepare --path <root> --scope <scope> --base <base> "
                "--max-parallel <n> --integration-mode <mode> --json",
                ["sprint-run", "prepare", "--path", "/repo", "--scope", "demo", "--base", "main",
                 "--max-parallel", "3", "--integration-mode", "ask-before-each-merge", "--json"],
                "cmd_sprint_run_prepare",
            ),
            ("devteam sprint-run status --path <root> <run> --json",
             ["sprint-run", "status", "--path", "/repo", "so-run"], "cmd_sprint_run_status"),
            ("devteam sprint-run ready --path <root> <run> --json",
             ["sprint-run", "ready", "--path", "/repo", "so-run"], "cmd_sprint_run_ready"),
            ("devteam sprint-run intent --path <root> <run> <sprint> --kind fork --key <fork-key> --json",
             ["sprint-run", "intent", "--path", "/repo", "so-run", "demo-sprint-1", "--kind", "fork", "--key", "fork-1"],
             "cmd_sprint_run_intent"),
            ("devteam sprint-run attach --path <root> <run> <sprint> --key <fork-key> --json",
             ["sprint-run", "attach", "--path", "/repo", "so-run", "demo-sprint-1", "--key", "fork-1"],
             "cmd_sprint_run_attach"),
            ("devteam sprint-run admit --path <root> <run> <sprint> --json",
             ["sprint-run", "admit", "--path", "/repo", "so-run", "demo-sprint-1"], "cmd_sprint_run_admit"),
            ("devteam sprint-run intent --path <root> <run> <sprint> --kind start --key <start-key> --json",
             ["sprint-run", "intent", "--path", "/repo", "so-run", "demo-sprint-1", "--kind", "start", "--key", "start-1"],
             "cmd_sprint_run_intent"),
            ("devteam sprint-run record-run --path <root> <run> <sprint> --admission <admission> --child-run <child-run> --json",
             ["sprint-run", "record-run", "--path", "/repo", "so-run", "demo-sprint-1", "--admission", "si-1", "--child-run", "ap-1"],
             "cmd_sprint_run_record_run"),
            ("devteam sprint-run review --path <root> <run> <sprint> --head <sha> --passed --evidence <evidence> --json",
             ["sprint-run", "review", "--path", "/repo", "so-run", "demo-sprint-1", "--head", "abcdef1", "--passed", "--evidence", "tests"],
             "cmd_sprint_run_review"),
            ("devteam sprint-run intent --path <root> <run> <sprint> --kind merge --key <merge-key> --json",
             ["sprint-run", "intent", "--path", "/repo", "so-run", "demo-sprint-1", "--kind", "merge", "--key", "merge-1"],
             "cmd_sprint_run_intent"),
            ("devteam sprint-run integrate --path <root> <run> <sprint> --key <merge-key> --json",
             ["sprint-run", "integrate", "--path", "/repo", "so-run", "demo-sprint-1", "--key", "merge-1"],
             "cmd_sprint_run_integrate"),
            ("devteam sprint-run wait --path <root> <run> --json",
             ["sprint-run", "wait", "--path", "/repo", "so-run"], "cmd_sprint_run_wait"),
            ("devteam sprint-run finish --path <root> <run> --json",
             ["sprint-run", "finish", "--path", "/repo", "so-run"], "cmd_sprint_run_finish"),
            ("devteam sprint-run cancel --path <root> <run> --json",
             ["sprint-run", "cancel", "--path", "/repo", "so-run"], "cmd_sprint_run_cancel"),
            ("devteam sprint-run cancel --path <root> <run> --sprint <sprint> --json",
             ["sprint-run", "cancel", "--path", "/repo", "so-run", "--sprint", "demo-sprint-1"],
             "cmd_sprint_run_cancel"),
        ]
        for documented, argv, handler in cases:
            with self.subTest(handler=handler):
                self.assertIn(documented, protocol)
                parsed = parser.parse_args(argv + ["--json"] if "--json" not in argv else argv)
                self.assertEqual(parsed.func.__name__, handler)

    def test_protocol_documents_supported_consent_receipts(self):
        protocol = (
            REPO_ROOT / "skills" / "shared" / "sprint-orchestration" / "references" / "cli-protocol.md"
        ).read_text(encoding="utf-8")
        self.assertIn("question `title`: the returned `chooser_text`, byte-for-byte", protocol)
        self.assertIn("no option `description` field", protocol)
        self.assertIn("request_user_input_async` returns before the answer", protocol)
        self.assertIn("integrate|<realpath-root>|<run>|<sprint>|<merge-key>|<base>|<reviewed-head>", protocol)
        self.assertIn("`Integrate reviewed sprint locally`", protocol)


if __name__ == "__main__":
    unittest.main()
