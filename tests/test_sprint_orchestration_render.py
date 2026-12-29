"""Native sprint orchestration routing reaches every provider command surface."""

from __future__ import annotations

import json
import re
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
                    self.assertIn("**Orchestrated mode.**", body)
                    self.assertIn("--orchestrate --all <scope-slug>", body)
                    self.assertIn("<scope-slug> --all --orchestrate", body)
                    self.assertIn("sprint_execution_strategy=worktree", body)
                    self.assertIn("sprint-orchestration/SKILL.md", body)
                    self.assertLess(body.index("**Status mode.**"), body.index("**Orchestrated mode.**"))
                    self.assertLess(body.index("**Orchestrated mode.**"), body.index("current-context/SKILL.md"))

    def test_rendered_routing_states_the_count_rule_and_the_never_fork_routes(self):
        with tempfile.TemporaryDirectory() as tmp:
            for provider in providers.ALL_PROVIDERS:
                target = Path(tmp) / provider
                target.mkdir()
                subprocess.run(
                    [sys.executable, str(RENDERER), "--provider", provider,
                     "--source-dir", str(REPO_ROOT), "--target-dir", str(target)],
                    check=True, capture_output=True, text=True,
                )
                body = command_body(target, provider)
                with self.subTest(provider=provider):
                    self.assertIn("two or more", body)
                    self.assertIn("Never forks", body)
                    self.assertIn("`devteam workflow run`", body)
                    self.assertIn("devteam autopilot status --json", body)
                    self.assertIn("§ Interim question", body)
                    self.assertIn("One sprint, or `--all` with a single unfinished sprint, without `--orchestrate`", body)

    def test_default_strategy_agrees_across_the_defaults_file_and_every_mirror(self):
        defaults = json.loads((REPO_ROOT / "scripts" / "lib" / "preferences-defaults.json")
                              .read_text(encoding="utf-8"))
        self.assertEqual(defaults["sprint_execution_strategy"], "native-forks")
        needle = '"sprint_execution_strategy": "native-forks"'
        for rel in ("scripts/install.sh", "CLAUDE-md/preferences.md",
                    "skills/shared/user-preferences/SKILL.md",
                    "docs/user-preferences.md", "docs/user-preferences.pt-BR.md"):
            with self.subTest(mirror=rel):
                self.assertIn(needle, (REPO_ROOT / rel).read_text(encoding="utf-8"))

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

    def test_every_run_verb_in_the_autopilot_fork_references_names_its_run(self):
        refs = REPO_ROOT / "skills" / "shared" / "sprint-orchestration" / "references"
        verbs = ("delegate", "step", "park", "defer", "merge", "push", "draft-pr", "end", "wait", "children",
                 "report")
        pattern = re.compile(r"devteam autopilot (" + "|".join(verbs) + r")\b([^`\n]*)")
        for name in ("forks-on-autopilot.md", "child-brief-autopilot.md"):
            text = (refs / name).read_text(encoding="utf-8")
            for match in pattern.finditer(text):
                with self.subTest(file=name, verb=match.group(1)):
                    self.assertIn("--run", match.group(2))

    def test_autopilot_fork_steps_and_refusals_match_the_cli(self):
        from devteam import autopilot

        refs = REPO_ROOT / "skills" / "shared" / "sprint-orchestration" / "references"
        parent = (refs / "forks-on-autopilot.md").read_text(encoding="utf-8")
        child = (refs / "child-brief-autopilot.md").read_text(encoding="utf-8")
        self.assertIn("`id`", parent)
        self.assertIn("accept only the step id", parent)
        self.assertNotIn('autopilot step "<sprint id>', parent)
        self.assertIn("map from task id to step id", child)
        self.assertIn("`run_id`", child)
        table = parent.split("## 8. Refusals", 1)[1].split("## 9.", 1)[0]
        codes = [code for line in table.splitlines() if line.startswith("| `")
                 for code in re.findall(r"`([a-z_]+)`", line.split("|")[1])]
        for code in ("child_live", "not_claimed", "dirty_tree", "delegation_limit", "no_such_delegation",
                     "delegation_not_live", "source_not_branch", "delegated_head_moved", "child_run"):
            with self.subTest(code=code):
                self.assertIn(code, codes)
                self.assertIn(code, autopilot.REASONS)

    def test_forks_on_autopilot_files_are_reachable_and_rendered(self):
        skill_dir = REPO_ROOT / "skills" / "shared" / "sprint-orchestration"
        skill = (skill_dir / "SKILL.md").read_text(encoding="utf-8")
        names = ("forks-on-autopilot.md", "child-brief-autopilot.md", "fork-providers-on-autopilot.md")
        for name in names:
            with self.subTest(file=name):
                self.assertTrue((skill_dir / "references" / name).is_file())
                self.assertIn("references/" + name, skill)
        autopilot_skill = (REPO_ROOT / "skills" / "shared" / "autopilot" / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("references/forks-on-autopilot.md", autopilot_skill)
        with tempfile.TemporaryDirectory() as tmp:
            for provider in providers.ALL_PROVIDERS:
                target = Path(tmp) / provider
                target.mkdir()
                subprocess.run(
                    [sys.executable, str(RENDERER), "--provider", provider,
                     "--source-dir", str(REPO_ROOT), "--target-dir", str(target)],
                    check=True, capture_output=True, text=True,
                )
                body = command_body(target, provider)
                with self.subTest(provider=provider):
                    self.assertIn("[DEVTEAM:DELEGATION", body)
                    self.assertIn("child-brief-autopilot.md", body)
                    self.assertIn("on an enabled surface", body)
                    self.assertIn("on a disabled surface", body)
                    self.assertIn("devteam autopilot surfaces --json", body)

    def test_forks_on_autopilot_documented_commands_parse_with_the_real_parser(self):
        texts = "\n".join(
            (REPO_ROOT / "skills" / "shared" / "sprint-orchestration" / "references" / name).read_text(encoding="utf-8")
            for name in ("forks-on-autopilot.md", "child-brief-autopilot.md")
        )
        parser = cli.build_parser()
        cases = [
            ("devteam autopilot surfaces --json", ["autopilot", "surfaces", "--json"], "cmd_autopilot_surfaces"),
            ("devteam autopilot status --json", ["autopilot", "status", "--json"], "cmd_autopilot_status"),
            ("devteam autopilot delegate --branch sprint/<scope>-<n> --sprint <sprint id> --surface <surface> --json --run <run id>",
             ["autopilot", "delegate", "--branch", "sprint/demo-1", "--sprint", "demo-sprint-1",
              "--surface", "claude-cli", "--json", "--run", "ap-1"], "cmd_autopilot_delegate"),
            ("devteam autopilot delegate --revoke <delegation id> --run <run id> --json",
             ["autopilot", "delegate", "--revoke", "dg-1", "--run", "ap-1", "--json"], "cmd_autopilot_delegate"),
            ("devteam autopilot children --run <run id> --wait --timeout 540 --json",
             ["autopilot", "children", "--run", "ap-1", "--wait", "--timeout", "540", "--json"],
             "cmd_autopilot_children"),
            ("devteam autopilot children --run <run id> --json",
             ["autopilot", "children", "--run", "ap-1", "--json"], "cmd_autopilot_children"),
            ("devteam autopilot wait --run <run id>", ["autopilot", "wait", "--run", "ap-1"], "cmd_autopilot_wait"),
            ("devteam autopilot merge sprint/<scope>-<predecessor>",
             ["autopilot", "merge", "sprint/demo-1", "--branch", "sprint/demo-2", "--json"], "cmd_autopilot_merge"),
            ("devteam autopilot step <step id> --status done --commit <head_end> --run <run id>",
             ["autopilot", "step", "1", "--status", "done", "--commit", "abc1234", "--run", "ap-1"],
             "cmd_autopilot_step"),
            ("devteam autopilot step <step id> --status running --run <run_id> --json",
             ["autopilot", "step", "1", "--status", "running", "--run", "ap-2", "--json"], "cmd_autopilot_step"),
            ("devteam autopilot report --run <run id>", ["autopilot", "report", "--run", "ap-1"],
             "cmd_autopilot_report"),
            ("devteam autopilot end --reason <reason> --run <run id>",
             ["autopilot", "end", "--reason", "done", "--run", "ap-1", "--json"], "cmd_autopilot_end"),
            ("devteam autopilot end --reason done --run <run_id> --json",
             ["autopilot", "end", "--reason", "done", "--run", "ap-2", "--json"], "cmd_autopilot_end"),
            ("devteam autopilot push --branch sprint/<scope>-<n>",
             ["autopilot", "push", "--branch", "sprint/demo-1", "--json"], "cmd_autopilot_push"),
            ("devteam autopilot draft-pr --branch sprint/<scope>-<n>",
             ["autopilot", "draft-pr", "--branch", "sprint/demo-1", "--json"], "cmd_autopilot_draft_pr"),
            ("devteam autopilot start --path <WORKTREE_PATH>",
             ["autopilot", "start", "--path", "/w", "--plan", "/w/sprint.md", "--command", "sprint",
              "--branch", "sprint/demo-1", "--worktree", "/w", "--step", "T-1 title", "--json"],
             "cmd_autopilot_start"),
        ]
        for snippet, argv, handler in cases:
            with self.subTest(snippet=snippet):
                self.assertIn(snippet, texts)
                parsed = parser.parse_args(argv)
                self.assertEqual(parsed.func.__name__, handler)

    def test_forks_on_autopilot_states_reasons_and_marker_match_the_module(self):
        from devteam import autopilot, autopilot_delegation

        names = ("forks-on-autopilot.md", "child-brief-autopilot.md", "fork-providers-on-autopilot.md")
        texts = {
            name: (REPO_ROOT / "skills" / "shared" / "sprint-orchestration" / "references" / name).read_text(
                encoding="utf-8")
            for name in names
        }
        joined = "\n".join(texts.values())
        source = Path(autopilot_delegation.__file__).read_text(encoding="utf-8")
        for state in ("issued", "redeemed", "started", "ended", "revoked", "expired"):
            with self.subTest(state=state):
                self.assertIn('"{}"'.format(state), source)
                self.assertIn("`{}`".format(state), joined)
        codes = ("surface_disabled", "surface_unsupported", "child_live", "child_run", "delegation_head_moved",
                 "delegated_head_moved", "delegation_mismatch", "delegation_invalid", "parent_inactive",
                 "merge_conflict")
        for code in codes:
            with self.subTest(code=code):
                self.assertIn(code, autopilot.REASONS)
                self.assertIn("`{}`".format(code), joined)
        for reason in ("done", "blocked", "stopped", "stalled"):
            with self.subTest(reason=reason):
                self.assertIn(reason, autopilot.END_REASONS)
        for status in ("running", "done", "parked"):
            with self.subTest(status=status):
                self.assertIn(status, autopilot.STEP_STATUSES)
        token = "A" * 43
        line = autopilot_delegation.marker_line(token)
        self.assertEqual(line, "[DEVTEAM:DELEGATION " + token + "]")
        self.assertIn("[DEVTEAM:DELEGATION <token>]", texts["child-brief-autopilot.md"])
        self.assertEqual(autopilot_delegation.marker_token(
            {"hook_event_name": "UserPromptSubmit", "prompt": line + "\nbrief"}), token)
        self.assertEqual(autopilot_delegation.marker_token(
            {"hook_event_name": "UserPromptSubmit", "prompt": "brief\n" + line}), "")

    def test_no_forks_on_autopilot_text_hardcodes_an_enabled_surface(self):
        for name in ("forks-on-autopilot.md", "child-brief-autopilot.md", "fork-providers-on-autopilot.md"):
            text = (REPO_ROOT / "skills" / "shared" / "sprint-orchestration" / "references" / name).read_text(
                encoding="utf-8")
            with self.subTest(file=name):
                self.assertNotRegex(
                    text, r"\b(claude-desktop|claude-cli|opencode|codex-desktop)\b[^\n]{0,40}\b(is|are) enabled\b")
                self.assertNotRegex(text, r"\b(claude-desktop|claude-cli|opencode|codex-desktop)\b[^\n]{0,20}\benabled: true\b")


if __name__ == "__main__":
    unittest.main()
