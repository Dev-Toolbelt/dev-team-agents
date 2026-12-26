"""Planning routing: a plain-language planning request takes the /devteam:plan path on every provider.

The routing section is written by setup-assistant into each provider's instruction
file, and the health check detects and rewrites the v1 section that spawned three
planning agents in parallel. These are prose contracts, so the test pins the
phrases the health check and the setup step depend on.
"""

import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from devteam_support import REPO_ROOT, requires_bash

sys.path.insert(0, str(REPO_ROOT / "scripts" / "lib"))

import render_provider  # noqa: E402
from devteam import command_usage, providers  # noqa: E402

#: The instruction file each provider reads. One entry per provider in
#: `providers.ALL_PROVIDERS` — the parity guard fails when a provider is added
#: without saying where its routing section goes.
INSTRUCTION_FILES = {
    "claude": "CLAUDE.md",
    "opencode": "AGENTS.md",
    "codex": "AGENTS.md",
}

#: How `/devteam:sprint` surfaces on each provider — the bridge from an approved
#: plan to execution must exist everywhere the plan does.
SPRINT_EXPOSED = {
    "claude": "/devteam:sprint",
    "opencode": "/devteam:sprint",
    "codex": "$devteam-sprint",
}

V2_MARKER = "<!-- devteam:planning-routing v2 -->"
STALE_NEEDLE = "spawn these three agents **in parallel"

AUTO_ROUTING = REPO_ROOT / "skills/shared/auto-routing/SKILL.md"
SETUP = REPO_ROOT / "agents/setup-assistant.md"
CHECKS = REPO_ROOT / "skills/shared/setup-health-check/references/checks-list.md"
FIXES = REPO_ROOT / "skills/shared/setup-health-check/references/fix-patterns.md"
BACKLOG = REPO_ROOT / "skills/shared/backlog-template/SKILL.md"
PLAN = REPO_ROOT / "commands/plan.md"
RELAY = REPO_ROOT / "skills/shared/interaction-patterns/SKILL.md"


def _section(text, heading):
    start = text.index(heading)
    end = re.search(r"\n#{1,3} ", text[start + len(heading):])
    return text[start:start + len(heading) + end.start()] if end else text[start:]


class PlanningRoutingTest(unittest.TestCase):
    def test_every_provider_has_an_instruction_file(self):
        self.assertEqual(set(INSTRUCTION_FILES), set(providers.ALL_PROVIDERS))

    def test_setup_writes_the_section_for_every_provider(self):
        step5 = _section(SETUP.read_text(encoding="utf-8"), "### Step 5 — Generate the dev-team-agents Section")
        for provider, filename in INSTRUCTION_FILES.items():
            with self.subTest(provider=provider):
                self.assertIn(f"`{provider}`", step5)
                self.assertIn(f"`{filename}`", step5)

    def test_template_routes_planning_through_the_plan_command(self):
        planning = _section(AUTO_ROUTING.read_text(encoding="utf-8"), "### Auto-Routing: Planning")
        self.assertIn(V2_MARKER, planning)
        self.assertIn("`/devteam:plan`", planning)
        self.assertIn("`$devteam-plan`", planning)
        self.assertNotIn(STALE_NEEDLE, planning)

    def test_health_check_detects_the_v1_section_and_writes_v2(self):
        self.assertIn(STALE_NEEDLE, CHECKS.read_text(encoding="utf-8"))
        self.assertIn(V2_MARKER, FIXES.read_text(encoding="utf-8"))

    def test_single_overview_path_is_not_reintroduced(self):
        legacy = "docs/backlog/overview.md"
        for root in ("agents", "commands", "skills", "templates"):
            for path in (REPO_ROOT / root).rglob("*.md"):
                text = path.read_text(encoding="utf-8")
                if legacy in text:
                    with self.subTest(path=str(path.relative_to(REPO_ROOT))):
                        self.assertEqual(path, BACKLOG, "only backlog-template may name the legacy overview")

    def test_plan_command_relays_sub_agent_questions(self):
        self.assertIn("## Sub-agent Question Relay", RELAY.read_text(encoding="utf-8"))
        self.assertIn("§ Sub-agent Question Relay", PLAN.read_text(encoding="utf-8"))


def _template_block():
    text = AUTO_ROUTING.read_text(encoding="utf-8")
    start = text.index("```markdown\n## dev-team-agents")
    end = text.index("\n```", start + 3)
    return text[start:end + 4]


@requires_bash()
class CompactRoutingTest(unittest.TestCase):
    """The section is loaded on every turn, by every provider: it stays small and neutral."""

    ROUTING_MARKER = "<!-- devteam:routing v10 -->"
    PLAIN_LANGUAGE = "Replies use plain words:"
    VERBOSE_NEEDLE = "#### `backend-developer`"

    ROUTED = {
        "backend-developer", "frontend-developer", "ui-ux-designer", "database-specialist",
        "devops-specialist", "backend-test-specialist", "frontend-test-specialist",
        "code-reviewer", "security-specialist", "qa-specialist", "technical-writer",
        "mobile-developer", "seo-specialist",
    }
    KEYS = (
        "PROJECT_TYPE", "TESTS_REQUIRED", "CICD_PLATFORM", "BACKLOG_LOCATION",
        "CLOUD_PROVIDER", "ISSUE_TRACKER", "ISSUE_TRACKER_ACCESS", "INACTIVE_AGENTS",
    )

    def test_block_stays_within_its_line_budget(self):
        # Fences included, as the skill states.
        self.assertLessEqual(len(_template_block().splitlines()), 50)

    def test_the_cli_extracts_the_same_fence_and_every_option_key(self):
        from devteam import instruction_setup

        template = instruction_setup.routing_template()
        self.assertEqual(template.split("\n"), _template_block().split("\n")[1:-1])
        options = instruction_setup.template_options(template)
        self.assertTrue(set(options) <= set(self.KEYS))
        for key in ("PROJECT_TYPE", "TESTS_REQUIRED", "CICD_PLATFORM", "BACKLOG_LOCATION",
                    "CLOUD_PROVIDER", "ISSUE_TRACKER", "INACTIVE_AGENTS"):
            self.assertIn(key, options)
        self.assertLessEqual(len(template.splitlines()) + 2, 50)

    def test_block_names_no_provider_path(self):
        # One text for CLAUDE.md and AGENTS.md: no provider path may appear in it.
        block = _template_block()
        for needle in (".claude/", ".codex/", ".opencode/"):
            self.assertNotIn(needle, block)

    def test_block_keeps_what_commands_and_checks_read(self):
        block = _template_block()
        for needle in (self.ROUTING_MARKER, V2_MARKER, "AUTO_ROUTING: disabled") + tuple(k + ":" for k in self.KEYS):
            self.assertIn(needle, block)

    def test_every_routed_agent_exists(self):
        names = set()
        for line in _template_block().splitlines():
            if line.startswith("| `"):
                names.update(re.findall(r"`([a-z-]+)`", line.split("|")[1]))
        self.assertEqual(names, self.ROUTED)
        for name in names:
            with self.subTest(agent=name):
                self.assertTrue((REPO_ROOT / "agents" / (name + ".md")).is_file())

    def test_a_full_audit_routes_to_the_security_command(self):
        # The vendored security-audit skill would otherwise start its own workflow (ADR-0047).
        row = next((l for l in _template_block().splitlines() if l.startswith("| `security-specialist`")), "")
        for needle in ("end-to-end audit", "pen test", "/devteam:security", "$devteam-security"):
            self.assertIn(needle, row)

    def test_health_check_migrates_the_verbose_section(self):
        self.assertIn(self.VERBOSE_NEEDLE, CHECKS.read_text(encoding="utf-8"))
        self.assertNotIn(self.VERBOSE_NEEDLE, _template_block())
        self.assertIn("devteam:routing vN", FIXES.read_text(encoding="utf-8"))

    def test_block_points_at_the_delivery_confirmation_heading(self):
        block = _template_block()
        skill_text = (REPO_ROOT / "skills/shared/output-format/SKILL.md").read_text(encoding="utf-8")
        for mark in ("## ✅", "## ⚠️", "## ❌"):
            with self.subTest(mark=mark):
                self.assertIn(mark, block)
                self.assertIn(mark, skill_text)
        self.assertIn("§ Delivery Confirmation Heading", block)
        skill = (REPO_ROOT / "skills/shared/output-format/SKILL.md").read_text(encoding="utf-8")
        self.assertIn("## Delivery Confirmation Heading", skill)
        devops = (REPO_ROOT / "agents/devops-specialist.md").read_text(encoding="utf-8")
        self.assertIn("§ Delivery Confirmation Heading", devops)

    def test_block_points_at_the_findings_presentation(self):
        block = _template_block()
        skill = (REPO_ROOT / "skills/shared/review-result/SKILL.md").read_text(encoding="utf-8")
        self.assertIn("§ Findings Presentation", block)
        self.assertIn("## Findings Presentation", skill)
        for fixed in ("# 🔍 Review result", "| # | | Finding | Where |", "### Level Labels",
                      "bloqueante, bloqueantes", "sugestão, sugestões", "leve, leves", "pergunta, perguntas",
                      "blocking, blocking", "suggestion, suggestions", "nitpick, nitpicks", "question, questions",
                      '"Resultado do review"', '"Onde"', "`Detalhes`, `Ajuste`, `Evidência`"):
            with self.subTest(fixed=fixed):
                self.assertIn(fixed, skill)
        for icon in ("🔴", "🟠", "🟡", "🔵"):
            with self.subTest(icon=icon):
                self.assertIn(icon, block)
                self.assertIn(icon, skill)
        for command in ("review", "backend", "frontend", "fullstack", "mobile", "relayout"):
            with self.subTest(command=command):
                text = (REPO_ROOT / f"commands/{command}.md").read_text(encoding="utf-8")
                self.assertIn("§ Findings Presentation", text)
                self.assertNotIn("### Code review (critical only)", text)
                self.assertNotIn("### Frontend review findings", text)
        output_format = (REPO_ROOT / "skills/shared/output-format/SKILL.md").read_text(encoding="utf-8")
        self.assertIn("§ Findings Presentation", output_format)

    AUTONOMOUS_LINE_START = "A request to work autonomously"
    FIRST_MARKED_VERSION = 3  # v2 and earlier had no marker: the verbose path handles them

    # Lines each marker bump added or reworded in the block. A bump adds its entry here and ships
    # legacy-routing-v<previous>.md; the tests below fail until both exist.
    ADDED_IN = {
        4: lambda line: line.startswith("The final reply reporting"),
        5: lambda line: line.startswith(CompactRoutingTest.AUTONOMOUS_LINE_START),
        6: lambda line: "spawn the agent whose scope matches" in line,
        7: lambda line: CompactRoutingTest.PLAIN_LANGUAGE in line,
        8: lambda line: line.startswith(CompactRoutingTest.AUTONOMOUS_LINE_START) and "question 6" in line,
        9: lambda line: "**Exception:** a request to orchestrate sprints" in line,
        10: lambda line: "/devteam:up" in line,
    }

    def test_block_carries_the_plain_language_core(self):
        line = next((l for l in _template_block().splitlines() if self.PLAIN_LANGUAGE in l), "")
        for needle in ("answer or result first", "one idea per sentence", "no closing recap",
                       "required formats stay exact"):
            with self.subTest(needle=needle):
                self.assertIn(needle, line)
        core = _section((REPO_ROOT / "skills/shared/project-context/SKILL.md").read_text(encoding="utf-8"),
                        "### Prose a Person Reads")
        self.assertIn(".dev-team-agents/skills/shared/plain-language/SKILL.md", core)
        self.assertTrue((REPO_ROOT / "skills/shared/plain-language/SKILL.md").is_file())

    def test_every_spawn_tail_asks_for_a_plain_report(self):
        # The orchestration skill's closing line is copied verbatim into each spawning command.
        for path in sorted((REPO_ROOT / "commands").glob("*.md")):
            text = path.read_text(encoding="utf-8")
            with self.subTest(command=path.name):
                self.assertNotIn("Close with a concise report only", text)
        orchestration = (REPO_ROOT / "skills/architecture/orchestration/SKILL.md").read_text(encoding="utf-8")
        self.assertIn("> Close with a plain, concise report only:", orchestration)

    def _template_version(self):
        return int(re.search(r"^<!-- devteam:routing v(\d+) -->$", _template_block(), re.M).group(1))

    def _added_since(self, version, line):
        if re.fullmatch(r"<!-- devteam:routing v\d+ -->", line):
            return True
        return any(added(line) for v, added in self.ADDED_IN.items() if v > version)

    def test_every_bump_declares_its_lines(self):
        current = self._template_version()
        self.assertEqual(sorted(self.ADDED_IN), list(range(self.FIRST_MARKED_VERSION + 1, current + 1)))
        # Only the latest bump is checked against the template: a later bump may reword or drop
        # a line an earlier one added (its predicate then names the new wording, too).
        # Each predicate names its own lines and nothing more: a catch-all would exempt every
        # line from the snapshot checks.
        for version, added in self.ADDED_IN.items():
            with self.subTest(version=version):
                matched = [l for l in _template_block().splitlines() if added(l)]
                self.assertLessEqual(len(matched), 1)
        self.assertEqual(sum(self.ADDED_IN[current](l) for l in _template_block().splitlines()), 1)

    def test_every_older_marker_ships_a_snapshot_of_its_unchanged_lines(self):
        # Every line the current block kept from v<N> must appear as a whole line in
        # legacy-routing-v<N>.md, or no unedited v<N> section ever upgrades.
        block = _template_block().splitlines()
        for version in range(self.FIRST_MARKED_VERSION, self._template_version()):
            with self.subTest(version=version):
                snapshot = FIXES.parent / f"legacy-routing-v{version}.md"
                self.assertTrue(snapshot.is_file(), snapshot.name)
                legacy_lines = set(snapshot.read_text(encoding="utf-8").splitlines())
                self.assertIn(f"<!-- devteam:routing v{version} -->", legacy_lines)
                for line in block:
                    if line.strip() and not self._added_since(version, line):
                        self.assertIn(line, legacy_lines, f"v{version}: {line[:60]}")

    def test_v4_snapshot_keeps_lines_changed_without_a_bump(self):
        legacy_lines = set((FIXES.parent / "legacy-routing-v4.md").read_text(encoding="utf-8").splitlines())
        self.assertIn("GRAPHIFY: [enabled|disabled]", legacy_lines)
        self.assertTrue(any(l.startswith("The final reply reporting")
                            and l.endswith("`output-format` skill § Delivery Confirmation Heading.")
                            for l in legacy_lines))

    def test_one_fix_section_serves_every_older_marker(self):
        fixes = FIXES.read_text(encoding="utf-8")
        self.assertIn("## Auto-fix for a stale routing section", fixes)
        self.assertIn("legacy-routing-v<N>.md", fixes)
        self.assertIn("$QUARANTINE/<file>-routing-v<N>.md", fixes)
        self.assertNotRegex(fixes, r"## Auto-fix for a v\d+ routing section")
        checks = CHECKS.read_text(encoding="utf-8")
        self.assertIn("fix-patterns.md § stale routing", checks)
        self.assertNotRegex(checks, r"devteam:routing v\d+ -->' ")

    # Where a bound project holds the installed template, per provider (link and copy binds),
    # plus the vendored tree. A provider added to ALL_PROVIDERS without a row fails the test.
    TEMPLATE_PATHS = {
        "claude": ".claude/skills/auto-routing/SKILL.md",
        "codex": ".codex/skills/dev-team-agents/shared/auto-routing/SKILL.md",
        "opencode": ".opencode/skills/dev-team-agents/shared/auto-routing/SKILL.md",
    }
    VENDORED_TEMPLATE = ".dev-team-agents/skills/shared/auto-routing/SKILL.md"

    def test_every_provider_has_a_template_path(self):
        self.assertEqual(set(self.TEMPLATE_PATHS), set(providers.ALL_PROVIDERS))
        script = CHECKS.read_text(encoding="utf-8")
        for path in list(self.TEMPLATE_PATHS.values()) + [self.VENDORED_TEMPLATE]:
            with self.subTest(path=path):
                self.assertIn(path.replace("shared/auto-routing", "$1/$2").replace("skills/auto-routing", "skills/$2"),
                              script)

    def test_the_routing_check_lists_every_provider_too(self):
        lines = CHECKS.read_text(encoding="utf-8").splitlines()
        cur = next(l for l in lines if l.startswith("CUR=; for t in"))
        self.assertIn("SKILL_CANDIDATES shared auto-routing", cur)
        fns = [l for l in lines if l.startswith("SKILL_CANDIDATES() {")]
        self.assertEqual(len(fns), 2, "one copy per block, since blocks may run in separate shells")
        self.assertEqual(fns[0].split("}")[0], fns[1].split("}")[0])
        for provider, path in self.TEMPLATE_PATHS.items():
            with self.subTest(provider=provider):
                self.assertIn(path.replace("shared/auto-routing", "$1/$2").replace("skills/auto-routing", "skills/$2"),
                              fns[0])
        self.assertIn(self.VENDORED_TEMPLATE.replace("shared/auto-routing", "$1/$2"), fns[0])

    def _routing_script(self):
        script = "\n".join(l for l in CHECKS.read_text(encoding="utf-8").splitlines()
                            if l.startswith("SKILL_CANDIDATES() {") or l.startswith("CUR=") or ("routing template version" in l and l.startswith("[ "))
                            or ("STALE: routing v$v" in l and l.startswith("for f in")))
        script = "\n".join(l for i, l in enumerate(script.splitlines())
                            if not (l.startswith("SKILL_CANDIDATES() {") and i))
        self.assertEqual(script.count("\n"), 3, "the routing check is the candidate list plus three shell lines")
        return script

    def _run_routing_check(self, tmp, template_version, sections, template_path=None, newline="\n"):
        script = self._routing_script()
        if template_version is not None:
            tpl = tmp / (template_path or self.VENDORED_TEMPLATE)
            tpl.parent.mkdir(parents=True)
            tpl.write_text(f"```markdown\n## dev-team-agents\n<!-- devteam:routing v{template_version} -->\n```\n",
                           encoding="utf-8")
        for name, version in sections.items():
            text = f"# Project\n\n## dev-team-agents\n<!-- devteam:routing v{version} -->\n"
            (tmp / name).write_bytes(text.replace("\n", newline).encode("utf-8"))
        out = subprocess.run(["bash", "-c", script], cwd=tmp, capture_output=True, text=True, check=False)
        return out.stdout.splitlines()

    def test_the_check_flags_every_older_marker_in_both_instruction_files(self):
        with tempfile.TemporaryDirectory() as d:
            lines = self._run_routing_check(Path(d), 5, {"CLAUDE.md": 3, "AGENTS.md": 4})
        self.assertEqual(lines, ["STALE: routing v3 in CLAUDE.md", "STALE: routing v4 in AGENTS.md"])
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(self._run_routing_check(Path(d), 5, {"CLAUDE.md": 5, "AGENTS.md": 5}), [])
        with tempfile.TemporaryDirectory() as d:
            # A bump beyond two digits still compares as a number, not as text.
            self.assertEqual(self._run_routing_check(Path(d), 12, {"CLAUDE.md": 9}), ["STALE: routing v9 in CLAUDE.md"])

    def test_the_check_reads_the_template_in_every_bind_mode_and_provider(self):
        for provider, path in self.TEMPLATE_PATHS.items():
            with self.subTest(provider=provider), tempfile.TemporaryDirectory() as d:
                self.assertEqual(self._run_routing_check(Path(d), 5, {"CLAUDE.md": 4}, template_path=path),
                                 ["STALE: routing v4 in CLAUDE.md"])

    def test_the_check_reads_a_crlf_indented_template(self):
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            tpl = tmp / self.TEMPLATE_PATHS["claude"]
            tpl.parent.mkdir(parents=True)
            tpl.write_bytes(b"```markdown\r\n## dev-team-agents\r\n  <!-- devteam:routing v5 --> \r\n```\r\n")
            (tmp / "CLAUDE.md").write_text("## dev-team-agents\n<!-- devteam:routing v4 -->\n", encoding="utf-8")
            out = subprocess.run(["bash", "-c", self._routing_script()], cwd=tmp,
                                 capture_output=True, text=True, check=False)
        self.assertEqual(out.stdout.splitlines(), ["STALE: routing v4 in CLAUDE.md"])

    def test_the_check_matches_a_crlf_section(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(self._run_routing_check(Path(d), 5, {"AGENTS.md": 4}, newline="\r\n"),
                             ["STALE: routing v4 in AGENTS.md"])

    def test_the_check_matches_an_indented_marker_and_survives_set_e(self):
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            self._run_routing_check(tmp, 5, {})
            (tmp / "CLAUDE.md").write_text("# Project, no routing section\n", encoding="utf-8")
            (tmp / "AGENTS.md").write_text("## dev-team-agents\n  <!-- devteam:routing v3 --> \n", encoding="utf-8")
            script = self._routing_script()
            out = subprocess.run(["bash", "-eo", "pipefail", "-c", script], cwd=tmp,
                                 capture_output=True, text=True, check=False)
        self.assertEqual(out.stdout.splitlines(), ["STALE: routing v3 in AGENTS.md"])
        with tempfile.TemporaryDirectory() as d:
            out = subprocess.run(["bash", "-eo", "pipefail", "-c", self._routing_script()], cwd=d,
                                 capture_output=True, text=True, check=False)
        self.assertEqual(out.stdout.splitlines(), ["UNKNOWN: routing template version"])

    def test_the_check_reports_an_unreadable_template_instead_of_guessing(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(self._run_routing_check(Path(d), None, {"CLAUDE.md": 3}),
                             ["UNKNOWN: routing template version"])

    def test_block_asks_a_question_for_autonomous_requests(self):
        line = next((l for l in _template_block().splitlines() if l.startswith(self.AUTONOMOUS_LINE_START)), "")
        for needle in ("starts nothing by itself", "without being asked",
                       "question 6", ".dev-team-agents/skills/shared/autopilot/SKILL.md", "§ Next-step Questions",
                       "typed command or a chosen `Autopilot…` option", "§ When It Applies"):
            with self.subTest(needle=needle):
                self.assertIn(needle, line)
        for command in ("/devteam:", "$devteam-"):
            self.assertNotIn(command, line)
        skill = (REPO_ROOT / "skills/shared/autopilot/SKILL.md").read_text(encoding="utf-8")
        self.assertIn("**6. Natural-language request to work alone.**", skill)
        self.assertTrue((REPO_ROOT / "commands/autopilot.md").is_file())

    def test_unedited_is_judged_against_the_shipped_legacy_block(self):
        legacy = FIXES.parent / "legacy-routing-v2.md"
        self.assertIn("legacy-routing-v2.md", FIXES.read_text(encoding="utf-8"))
        text = legacy.read_text(encoding="utf-8")
        self.assertIn(self.VERBOSE_NEEDLE, text)
        self.assertIn("### Language", text)


TEST_GATE_COMMANDS = ("fix", "backend", "frontend", "fullstack", "mobile", "refactor", "relayout", "audit", "sprint")


class TestGateTest(unittest.TestCase):
    """A Codex- or opencode-only project keeps TESTS_REQUIRED in AGENTS.md only."""

    def setUp(self):
        self.lib = render_provider.load_lib(REPO_ROOT / "scripts" / "lib")
        self.meta = self.lib["commands"]["commands"]

    def _rendered(self, name):
        tm = self.lib["tool_map"]
        _, body = render_provider.parse_frontmatter((REPO_ROOT / "commands" / (name + ".md")).read_text(encoding="utf-8"))
        codex = render_provider.render_command_codex(name, self.meta[name], body, "m", None, tm)
        return {
            "claude": body,
            "opencode": render_provider.render_command_opencode(name, self.meta[name], body, "m", None, tm)["snippet_entry"]["template"],
            "codex": "".join(item["content"] for item in (codex if isinstance(codex, list) else [codex])),
        }

    def test_the_rule_reads_both_instruction_files(self):
        gate = _section(AUTO_ROUTING.read_text(encoding="utf-8"), "## Test Gate")
        for filename in set(INSTRUCTION_FILES.values()):
            self.assertIn("`%s`" % filename, gate)
        self.assertIn("Contradiction Guard", gate)
        self.assertIn("No section, or no key | `yes`", gate)
        self.assertIn("exactly one of", gate)

    def test_every_gated_command_resolves_through_the_rule_on_every_provider(self):
        for name in TEST_GATE_COMMANDS:
            rendered = self._rendered(name)
            self.assertEqual(set(rendered), set(providers.ALL_PROVIDERS))
            for provider, text in rendered.items():
                with self.subTest(command=name, provider=provider):
                    self.assertIn("`.dev-team-agents/skills/shared/auto-routing/SKILL.md` § Test Gate", text)
                    self.assertNotIn("`CLAUDE.md` → `## dev-team-agents`", text)

    def test_no_command_or_agent_reads_the_gate_from_claude_md_alone(self):
        for root in ("commands", "agents"):
            for path in (REPO_ROOT / root).glob("*.md"):
                with self.subTest(path=path.name):
                    self.assertNotIn("`CLAUDE.md` → `## dev-team-agents` section → `TESTS_REQUIRED`", path.read_text(encoding="utf-8"))

    def test_test_culture_agents_use_the_rule(self):
        for name in ("backend-test-specialist", "frontend-test-specialist", "backend-developer"):
            with self.subTest(agent=name):
                self.assertIn("§ Test Gate", (REPO_ROOT / "agents" / (name + ".md")).read_text(encoding="utf-8"))


class SprintCommandTest(unittest.TestCase):
    def setUp(self):
        self.lib = render_provider.load_lib(REPO_ROOT / "scripts" / "lib")
        self.meta = self.lib["commands"]["commands"]

    def test_every_provider_has_a_sprint_case(self):
        self.assertEqual(set(SPRINT_EXPOSED), set(providers.ALL_PROVIDERS))

    def test_sprint_is_registered_and_exposed(self):
        self.assertIn("sprint", self.meta)
        self.assertIn("sprint", self.meta["plan"]["related"])
        for provider, name in SPRINT_EXPOSED.items():
            with self.subTest(provider=provider):
                self.assertEqual(command_usage.exposed_name(provider, "sprint"), name)

    def test_sprint_renders_the_wave_loop_on_every_provider(self):
        tm = self.lib["tool_map"]
        _, body = render_provider.parse_frontmatter((REPO_ROOT / "commands/sprint.md").read_text(encoding="utf-8"))
        rendered = {
            "claude": body,
            "opencode": render_provider.render_command_opencode("sprint", self.meta["sprint"], body, "m", None, tm)["snippet_entry"]["template"],
            "codex": "".join(
                item["content"]
                for item in (lambda out: out if isinstance(out, list) else [out])(
                    render_provider.render_command_codex("sprint", self.meta["sprint"], body, "m", None, tm)
                )
            ),
        }
        self.assertEqual(set(rendered), set(providers.ALL_PROVIDERS))
        for provider, text in rendered.items():
            with self.subTest(provider=provider):
                self.assertIn("Step 4 — Run the tasks", text)
                self.assertIn("sprint/<scope-slug>-<n>", text)

    def test_plan_offers_the_sprint_command_without_starting_it(self):
        close = _section(PLAN.read_text(encoding="utf-8"), "## Sequence")
        self.assertIn("/devteam:sprint --orchestrate --all <scope-slug>", close)
        self.assertIn("never start it unasked", close)

    def test_sprint_gates_are_pinned(self):
        self.assertEqual(self.meta["sprint"]["plan_gate"], "required")
        self.assertEqual(self.meta["sprint"]["interaction_mode"], "optional")
        self.assertEqual(self.meta["sprint"]["tier"], self.meta["architect"]["tier"])

    def test_architect_relays_on_every_provider(self):
        tm = self.lib["tool_map"]
        _, body = render_provider.parse_frontmatter((REPO_ROOT / "commands/architect.md").read_text(encoding="utf-8"))
        rendered = {
            "claude": body,
            "opencode": render_provider.render_command_opencode("architect", self.meta["architect"], body, "m", None, tm)["snippet_entry"]["template"],
            "codex": "".join(
                item["content"]
                for item in (lambda out: out if isinstance(out, list) else [out])(
                    render_provider.render_command_codex("architect", self.meta["architect"], body, "m", None, tm)
                )
            ),
        }
        self.assertEqual(set(rendered), set(providers.ALL_PROVIDERS))
        for provider, text in rendered.items():
            with self.subTest(provider=provider):
                self.assertIn("Sub-agent Question Relay", text)
                self.assertIn("WORKTREE_PATH", text)

    def test_spawn_prompt_paths_win_the_worktree_cascade(self):
        for rel in ("skills/shared/worktree/SKILL.md", "skills/shared/worktree/references/session-protocol.md"):
            with self.subTest(path=rel):
                self.assertIn("| 0 | Spawn prompt carries `WORKTREE_PATH` and `BRANCH` |", (REPO_ROOT / rel).read_text(encoding="utf-8"))
        for path in sorted((REPO_ROOT / "agents").glob("*.md")):
            text = path.read_text(encoding="utf-8")
            if "## Worktree Isolation" in text:
                with self.subTest(agent=path.stem):
                    self.assertIn("spawn-prompt `WORKTREE_PATH`/`BRANCH` → session file", text)


if __name__ == "__main__":
    unittest.main()
