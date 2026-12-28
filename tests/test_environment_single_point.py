"""`local-environment` is the one place that starts and stops a project; every provider gets the same commands
and the same ask rules (ADR-0127).
"""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

from devteam_support import BASH, REPO_ROOT, requires_bash

from devteam import permissions, providers

SHIPPED = ("agents", "commands", "skills", "templates")
SKILL = "skills/devops/local-environment/SKILL.md"

_OPTIONS = r"""(?:\s+-{1,2}[\w-]+(?:[ =](?:"[^"]*"|'[^']*'|(?!(?:up|down|start|stop|restart)\b)[^\s`-][^\s`]*))?)*"""
RAW_START_STOP = re.compile("|".join((
    r"\bdocker[- ]compose" + _OPTIONS + r"\s+(?:up|down|start|stop|restart)\b",
    r"\bcompose (?:up|down)\b",
    r"\bdocker (?:run|start|stop|restart)\b",
    r"\b(?:npm|pnpm|yarn|bun) (?:run )?(?:dev|start|serve)\b",
    r"\bmake (?:up|down|dev|start|stop|run|serve)\b",
    r"\b(?:supabase|pm2|brew services|foreman) (?:start|stop|restart)\b",
    r"\b(?:sail|vagrant) (?:up|down|halt)\b",
    r"\bartisan serve\b|\bmanage\.py runserver\b|\brails (?:s|server)\b|\bflask run\b|\bphp -S\b|\bng serve\b",
    r"\buvicorn \S+:\S+",
    r"\bwrangler dev\b",
)))

#: `(file, line pattern, why that line may stay)`. An entry that matches nothing fails the scan.
ALLOWLIST = (
    (SKILL, r"", "the owner of local start and stop"),
    ("skills/devops/docker-dev/SKILL.md", r"Never a raw `docker compose", "a prohibition"),
    ("skills/devops/docker-dev/SKILL.md", r"^docker compose -p <project> -f <config_file> up -d --build app$",
     "rebuild of a running service"),
    ("skills/devops/cloudflare/references/workers.md", r"^wrangler dev +# local dev server$",
     "CLI reference; the section points at local-environment"),
    ("skills/devops/cicd-github/SKILL.md", r"IMAGE_TAG=.* docker compose up -d", "deploy on a server"),
    ("skills/devops/cicd-gitlab/SKILL.md", r"IMAGE_TAG=.* docker compose up -d", "deploy on a server"),
    ("skills/devops/cicd-jenkins/SKILL.md", r"IMAGE_TAG=.* docker compose up -d", "deploy on a server"),
    ("skills/devops/cicd-bitbucket/SKILL.md", r"IMAGE_TAG=.* docker compose up -d", "deploy on a server"),
    ("skills/devops/vps-linux/SKILL.md", r"IMAGE_TAG=.* docker compose up -d --remove-orphans", "deploy on a server"),
    ("skills/devops/sentry/references/configuration.md", r"^docker compose up -d$", "self-hosted Sentry, not the project"),
    ("skills/shared/worktree/references/docker-isolation.md",
     r"^A project wrapper \(`make up`\) does not read the override below; use these commands instead\.$",
     "a warning against the wrapper"),
    ("skills/shared/worktree/references/branch-flow.md", r"Never run `docker compose down`", "a prohibition"),
    ("skills/integrations/supabase/SKILL.md", r"^supabase (?:start|stop) +# ",
     "CLI reference; the section points at local-environment"),
    ("skills/integrations/supabase/SKILL.md", r"follows `.dev-team-agents/skills/devops/local-environment/SKILL.md`",
     "the pointer line itself"),
    ("skills/shared/interaction-patterns/SKILL.md", r"resolved by `.dev-team-agents/skills/devops/local-environment/",
     "quotes example commands the skill resolves"),
    ("skills/design/site-prototype/references/astro-target.md", r"`npm run dev` runs `astro dev`",
     "describes the generated project's script"),
    ("skills/integrations/cpanel/references/modules/web-server-management.md", r"startup_command",
     "startup command of a remote cPanel application"),
    ("skills/devops/tool-installers/SKILL.md", r"docker run --rm .* semgrep", "one-off tool container"),
    ("skills/security/dependency-audit/SKILL.md", r"Prefer a runner that needs no install", "one-off tool container"),
    ("skills/devops/sonarqube/references/configuration.md", r"^docker restart sonarqube$",
     "separate tool server, not the project's stack"),
)


def raw_lines(root):
    """``(relative file, line number, line)`` of every raw local start or stop in the shipped trees."""
    for tree in SHIPPED:
        for path in sorted((Path(root) / tree).rglob("*")):
            if not path.is_file():
                continue
            text = path.read_bytes().decode("utf-8", "replace")
            for number, line in enumerate(text.splitlines(), 1):
                if RAW_START_STOP.search(line):
                    yield path.relative_to(root).as_posix(), number, line.strip()


def judge(hits, entries):
    """``(hits no entry covers, entries no hit uses)``."""
    used, loose = set(), []
    for name, number, line in hits:
        matching = [i for i, (file, pattern, _) in enumerate(entries) if file == name and re.search(pattern, line)]
        used.update(matching)
        if not matching:
            loose.append("{}:{}: {}".format(name, number, line))
    return loose, [entry for i, entry in enumerate(entries) if i not in used]


class SinglePointScanTest(unittest.TestCase):
    def test_no_raw_start_or_stop_outside_the_allowlist(self):  # [spec:local-environment-catalog#S47]
        loose, stale = judge(raw_lines(REPO_ROOT), ALLOWLIST)
        self.assertEqual(loose, [])
        self.assertEqual(stale, [], "allowlist entries that match nothing any more")

    def test_every_entry_names_a_reason(self):
        self.assertTrue(all(reason for _, _, reason in ALLOWLIST))

    def test_the_scan_catches_a_planted_command(self):
        planted = [
            "docker compose up -d", "docker-compose down", 'docker compose -p "$X" -f a.yml stop web', "npm run dev",
            "pnpm dev", "make up", "supabase start", "docker stop web", "python manage.py runserver",
            "uvicorn app:app --reload", "php artisan serve", "Run `compose down` first.",
        ]
        with tempfile.TemporaryDirectory() as root:
            for tree in SHIPPED:
                target = Path(root) / tree / "planted.md"
                target.parent.mkdir()
                target.write_text("\n".join(planted) + "\nmake sure the docker compose file is valid\n", encoding="utf-8")
            loose, _ = judge(raw_lines(root), ALLOWLIST)
        self.assertEqual(len(loose), len(planted) * len(SHIPPED), loose)

    def test_the_scan_reports_a_stale_entry(self):
        _, stale = judge([], (("skills/x.md", "gone", "why"),))
        self.assertEqual(len(stale), 1)


def _claude_command(out, name):
    return (out / ".claude" / "commands" / "devteam" / (name + ".md")).read_text(encoding="utf-8")


def _codex_command(out, name):
    return (out / ".codex" / "skills" / ("devteam-" + name) / "SKILL.md").read_text(encoding="utf-8")


def _opencode_command(out, name):
    text = (out / ".opencode" / "commands.snippet.jsonc").read_text(encoding="utf-8")
    body = "".join(line for line in text.splitlines(True) if not line.lstrip().startswith("//"))
    body = body.strip().rstrip(",")
    data = json.loads(body if body.startswith("{") else "{" + body + "}")
    return data.get("command", data)["devteam:" + name]["template"]


#: Where each provider's rendered command is; a provider with no reader fails the test.
RENDERED = {"claude": _claude_command, "codex": _codex_command, "opencode": _opencode_command}


@requires_bash()
class RenderedCommandTest(unittest.TestCase):
    def test_up_and_down_of_every_provider_go_through_the_skill(self):
        self.assertEqual(set(RENDERED), set(providers.ALL_PROVIDERS))
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider), tempfile.TemporaryDirectory() as out:
                subprocess.run([BASH, str(REPO_ROOT / "scripts" / "render-provider.sh"), "--provider", provider,
                                "--source-dir", str(REPO_ROOT), "--target-dir", out, "--commands-only"],
                               check=True, capture_output=True, timeout=120)
                for name in ("up", "down"):
                    text = RENDERED[provider](Path(out), name)
                    self.assertIn("skills/devops/local-environment/SKILL.md", text)
                    self.assertIn("§ Remembered Approval", text)
                    self.assertIn("word for word", text)
                    self.assertIsNone(RAW_START_STOP.search(text), name)


class SubAgentSkillTextTest(unittest.TestCase):
    def test_the_sub_agent_section_states_its_limits(self):  # [spec:local-environment-catalog#S36] [spec:local-environment-catalog#S37]
        text = (REPO_ROOT / SKILL).read_text(encoding="utf-8")
        section = text.split("## Sub-agent Start", 1)[1].split("\n## ", 1)[0]
        for rule in (
            "start nothing and report back",
            "`ask` holds no reason other than `not_approved`.",
            "`flags` is empty, or `approved` is `true`.",
            "`docker compose up -d` with no service",
            "A denied or unanswered provider prompt is a \"no\"",
            "never stops, restarts or cleans a stack",
            "never records, requests or forgets an approval",
        ):
            with self.subTest(rule=rule):
                self.assertIn(rule, section)


#: The Docker ask rules as they were before the catalog (merge base with main).
DOCKER_PATTERNS = tuple(
    pattern
    for prefix in ("devteam docker stop", "devteam docker clean --apply", "devteam docker up --apply",
                   "devteam docker down", "devteam docker map --apply")
    for pattern in (prefix, prefix + " *"))
CODEX_DOCKER_SHA256 = "5537d3e5aad1227c95d06ee1642ecd3f74837fda4fcab145c9f84117813a54dc"


def _claude_rules():
    data = {}
    permissions.merge_claude(data)
    return [rule[len("Bash("):-1] for rule in data["permissions"]["ask"]]


def _opencode_rules():
    data = {}
    permissions.merge_opencode(data)
    return [pattern for pattern, action in data["permission"]["bash"].items() if action == "ask"]


def _codex_rule_blocks():
    return re.findall(r"prefix_rule\(\n.*?\n\)", permissions.codex_rules([]), re.S)


def _glob_asks(rules):
    import fnmatch
    return lambda command: any(fnmatch.fnmatchcase(command, rule) for rule in rules())


def _codex_asks(command):
    words = command.split()
    for block in _codex_rule_blocks():
        pattern = json.loads(re.search(r"pattern = (\[.*\]),\n", block).group(1))
        if all(isinstance(p, str) for p in pattern) and words[:len(pattern)] == pattern:
            return True
    return False


ASKS = {"claude": _glob_asks(_claude_rules), "opencode": _glob_asks(_opencode_rules), "codex": _codex_asks}
#: Each provider's Docker rules, and the value pinned for them.
DOCKER_RULES = {
    "claude": (lambda: [r for r in _claude_rules() if r.startswith("devteam docker")], list(DOCKER_PATTERNS)),
    "opencode": (lambda: [r for r in _opencode_rules() if r.startswith("devteam docker")], list(DOCKER_PATTERNS)),
    "codex": (lambda: hashlib.sha256("\n".join(
        b for b in _codex_rule_blocks() if '["devteam", "docker"' in b).encode("utf-8")).hexdigest(),
        CODEX_DOCKER_SHA256),
}


class EnvironmentAskRuleTest(unittest.TestCase):
    def test_record_asks_and_the_other_leaves_do_not_on_every_provider(self):  # [spec:local-environment-catalog#S49]
        self.assertEqual(set(ASKS), set(providers.ALL_PROVIDERS))
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                self.assertTrue(ASKS[provider]("devteam environment record --path /x --from /x.json"))
                for command in ("devteam environment show --path /x --action start",
                                "devteam environment request --path /x --action start",
                                "devteam environment forget --path /x --all"):
                    self.assertFalse(ASKS[provider](command), command)

    def test_the_docker_rules_are_byte_identical_to_the_previous_ones(self):  # [spec:local-environment-catalog#S49]
        self.assertEqual(set(DOCKER_RULES), set(providers.ALL_PROVIDERS))
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                actual, pinned = DOCKER_RULES[provider]
                self.assertEqual(actual(), pinned)


if __name__ == "__main__":
    unittest.main()
