"""ADR-0032: a write through `devteam integration call` asks the user, on every provider.

Two layers. The unit tests pin the rule text and the merge semantics in
``devteam.permissions``: only our entries are added or removed, a user's own rules stay,
opencode's keep ours last, a shape we cannot merge into is refused. The bind tests run the
real installers, like ``test_provider_ownership``, because the guarantee for opencode and
Codex lives in the bash installers, and a stubbed one would prove only the stub.

Every per-provider map below is keyed by ``providers.ALL_PROVIDERS``; the parity test fails
the moment a provider is added without its own case.
"""

import fnmatch
import json
import os
import shlex
import shutil
import subprocess
import unittest

from devteam_support import REPO_ROOT, StoreTestCase, requires_bash

from devteam import bind, doctor, hooks, integrations, permissions, providers, versions
from devteam.errors import EnvError

RULES_SCRIPT = REPO_ROOT / "scripts" / "lib" / "permission_rules.py"

WRITES = [
    "devteam integration call cloudflare POST /zones/{zone_id}/purge_cache --data-file - --allow-write --json",
    "devteam integration call cloudflare DELETE /zones/abc/dns_records/def --allow-write",
    "devteam integration call cloudflare PATCH /zones/abc/settings/ssl --data '{\"value\":\"full\"}' --allow-write",
    "devteam integration call cloudflare PUT /x --allow-write",
]
READS = [
    "devteam integration call cloudflare GET /zones --json",
    "devteam integration call cloudflare GET /zones/{zone_id}/dns_records --query type=A",
    "devteam integration list --json",
]


WORKFLOW_RUNS = [
    "devteam workflow run static-site",
    "devteam workflow run static-site --json --path /tmp/x",
    "devteam workflow run",
]
WORKFLOW_READ_ARGS = {
    "list": "--json",
    "preflight": "static-site",
    "status": "abc",
    "artifact": "abc brief",
    "export": "abc --to /tmp/kit.zip",
    "history": "--limit 5 --json",
    "outputs": "--json",
}
WORKFLOW_READS = [
    "devteam workflow {} {}".format(leaf, WORKFLOW_READ_ARGS.get(leaf, "abc"))
    for leaf in permissions.UNPROMPTED_WORKFLOW
]

DOCKER_WRITES = [
    "devteam docker stop",
    "devteam docker stop --json --path /tmp/x",
    "devteam docker stop web --json",
    "devteam docker clean --apply",
    "devteam docker clean --apply --json --path /tmp/x",
    "devteam docker up --apply",
    "devteam docker up --apply --path /tmp/x --project app --json",
    "devteam docker up --apply --path /tmp/x --project app --expect " + "a" * 64 + " --json",
    "devteam docker down",
    "devteam docker down --path /tmp/x --project app --json",
    "devteam docker up --apply --path /tmp/x --project app --expect " + "a" * 64 + " --stream --json",
    "devteam docker down --path /tmp/x --project app --stream --json",
    "devteam docker down --path /tmp/x --project app --volumes --expect " + "a" * 64,
    "devteam docker down --path /tmp/x --project app --if-idle --json",
]
DOCKER_READS = [
    "devteam docker status",
    "devteam docker status --volumes",
    "devteam docker status --hint --path /tmp/x",
    "devteam docker status --orphans --json",
    "devteam docker logs web --json",
    "devteam docker doctor --json",
    "devteam docker clean",
    "devteam docker clean --orphans",
    "devteam docker clean --orphans --json",
    "devteam docker up",
    "devteam docker up --path /tmp/x --json",
    "devteam docker up --path /tmp/x --project app",
    "devteam docker up --stream --path /tmp/x --project app",
    "devteam docker usage --full --json",
    "devteam docker project --json",
]
DOCKER_CODEX_PATTERNS = (
    'pattern = ["devteam", "docker", "stop"]',
    'pattern = ["devteam", "docker", "clean", "--apply"]',
    'pattern = ["devteam", "docker", "up", "--apply"]',
    'pattern = ["devteam", "docker", "down"]',
)
DOCKER_CLAUDE_RULES = {
    "Bash(devteam docker stop)", "Bash(devteam docker stop *)",
    "Bash(devteam docker clean --apply)", "Bash(devteam docker clean --apply *)",
    "Bash(devteam docker up --apply)", "Bash(devteam docker up --apply *)",
    "Bash(devteam docker down)", "Bash(devteam docker down *)",
}

#: How each provider's rule decides whether a command line is a Docker write: Claude and opencode by
#: glob, Codex by word prefix. A provider added to ALL_PROVIDERS with no entry fails the test.
DOCKER_RULE_MATCHERS = {
    "claude": lambda command: any(glob_matches(p, command) for p in permissions.command_patterns()),
    "opencode": lambda command: any(glob_matches(p, command) for p in permissions.command_patterns()),
    "codex": lambda command: any(
        shlex.split(command)[:len(prefix.split())] == prefix.split() for prefix in permissions.DOCKER_WRITE_PREFIXES
    ),
}

#: How each provider's rule decides whether a command line is a workflow run: Claude and opencode
#: by glob, Codex by word prefix. A provider added to ALL_PROVIDERS with no entry fails the test.
WORKFLOW_RULE_MATCHERS = {
    "claude": lambda command: any(glob_matches(p, command) for p in permissions.command_patterns()),
    "opencode": lambda command: any(glob_matches(p, command) for p in permissions.command_patterns()),
    "codex": lambda command: shlex.split(command)[:3] == permissions.WORKFLOW_RUN_PREFIX.split(),
}


LOCAL_WRITES = [
    "devteam git cleanup --apply",
    "devteam git cleanup --apply --path /tmp/x --digest " + "a" * 64 + " --branch old --json",
    "devteam git cleanup --apply --worktree /tmp/x/.worktrees/old --remote old",
    "devteam docker map --apply",
    "devteam docker map --apply --path /tmp/x --file infra/compose.yaml --json",
    "devteam docker map --apply --path /tmp/x --clear",
    "devteam workflow answer approval --choice a",
    "devteam workflow answer approval --choice b --notes 'bigger logo' --path /tmp/x --json",
    "devteam integration prepare github repository acme/project --path /tmp/x --json",
    "devteam process stop",
    "devteam process stop --path /tmp/x --worktree /tmp/x/.worktrees/old --process 4242:" + "a" * 64 + " --json",
    "devteam temp clean --apply",
    "devteam temp clean --apply --path /tmp/x --current --folder " + "a" * 64 + ":/tmp/x/scratchpad --json",
    "devteam environment record",
    "devteam environment record --path /tmp/x --from /tmp/x/catalog.json --json",
]
LOCAL_READS = [
    "devteam environment show",
    "devteam environment show --path /tmp/x --action start --json",
    "devteam temp list",
    "devteam temp list --path /tmp/x --current --all --json",
    "devteam process list",
    "devteam process list --path /tmp/x --current --all --json",
    "devteam docker status --volumes",
    "devteam git cleanup",
    "devteam git cleanup --path /tmp/x --json",
    "devteam git branches --path /tmp/x",
    "devteam git prs --state merged",
    "devteam docker map",
    "devteam docker map --path /tmp/x --json",
    "devteam docker project --json",
    "devteam workflow status --path /tmp/x",
    "devteam workflow artifact approval",
]
LOCAL_CLAUDE_RULES = {
    "Bash(devteam git cleanup --apply)", "Bash(devteam git cleanup --apply *)",
    "Bash(devteam docker map --apply)", "Bash(devteam docker map --apply *)",
    "Bash(devteam workflow answer)", "Bash(devteam workflow answer *)",
    "Bash(devteam integration prepare)", "Bash(devteam integration prepare *)",
    "Bash(devteam process stop)", "Bash(devteam process stop *)",
    "Bash(devteam temp clean --apply)", "Bash(devteam temp clean --apply *)",
    "Bash(devteam environment record)", "Bash(devteam environment record *)",
}
LOCAL_CODEX_PATTERNS = (
    'pattern = ["devteam", "environment", "record"]',
    'pattern = ["devteam", "process", "stop"]',
    'pattern = ["devteam", "temp", "clean", "--apply"]',
    'pattern = ["devteam", "git", "cleanup", "--apply"]',
    'pattern = ["devteam", "docker", "map", "--apply"]',
    'pattern = ["devteam", "workflow", "answer"]',
    'pattern = ["devteam", "integration", "prepare"]',
)

#: How each provider's rule decides whether a command line is one of the two local writes. A provider added
#: to ALL_PROVIDERS with no entry fails the test.
LOCAL_RULE_MATCHERS = {
    "claude": lambda command: any(glob_matches(p, command) for p in permissions.command_patterns()),
    "opencode": lambda command: any(glob_matches(p, command) for p in permissions.command_patterns()),
    "codex": lambda command: any(
        shlex.split(command)[:len(prefix.split())] == prefix.split() for prefix in permissions.LOCAL_WRITE_PREFIXES
    ),
}


def glob_matches(pattern, command):
    """Claude and opencode `*` matches any run of characters, spaces included."""
    return fnmatch.fnmatchcase(command, pattern)


def codex_prefix_matches(command, names):
    """The Codex rule we render: these exact leading tokens, the method as the fourth word."""
    tokens = shlex.split(command)
    return (
        tokens[:3] == ["devteam", "integration", "call"]
        and len(tokens) > 4
        and tokens[3] in names
        and tokens[4] in permissions.WRITE_METHODS
    )


#: Where each provider's rules land in a bound project, and how a test reads them back.
RULE_FILES = {
    "claude": hooks.SETTINGS_FILE.as_posix(),
    "opencode": ".opencode/opencode.json",
    "codex": permissions.CODEX_RULES_FILE,
}
TOOLS = {"claude": (), "opencode": ("bash", "python3", "jq"), "codex": ("bash", "python3")}


def rules_in(provider, root):
    """True when the provider's ask rules are all present in the bound project."""
    path = root / RULE_FILES[provider]
    if not path.is_file():
        return False
    if provider == "codex":
        return permissions.codex_rules_current(root, integrations.callable_names())
    data = json.loads(path.read_text(encoding="utf-8"))
    if provider == "claude":
        return not permissions.claude_rules_present(data)
    return not permissions.opencode_findings(data)


def docker_rule_in(provider, root):
    """True when the provider's rule file carries both Docker write ask rules."""
    text = (root / RULE_FILES[provider]).read_text(encoding="utf-8")
    if provider == "codex":
        return all(pattern in text for pattern in DOCKER_CODEX_PATTERNS) and text.count('decision = "prompt"') >= 2
    data = json.loads(text)
    if provider == "claude":
        return DOCKER_CLAUDE_RULES <= set(data["permissions"]["ask"])
    bash = data["permission"]["bash"]
    return all(bash.get(rule[len("Bash("):-1]) == "ask" for rule in DOCKER_CLAUDE_RULES)


def local_rule_in(provider, root):
    """True when the provider's rule file carries the `git cleanup --apply` and `docker map --apply` ask rules."""
    text = (root / RULE_FILES[provider]).read_text(encoding="utf-8")
    if provider == "codex":
        return all(pattern in text for pattern in LOCAL_CODEX_PATTERNS)
    data = json.loads(text)
    if provider == "claude":
        return LOCAL_CLAUDE_RULES <= set(data["permissions"]["ask"])
    bash = data["permission"]["bash"]
    return all(bash.get(rule[len("Bash("):-1]) == "ask" for rule in LOCAL_CLAUDE_RULES)


def workflow_rule_in(provider, root):
    """True when the provider's rule file carries the `devteam workflow run` ask rule."""
    text = (root / RULE_FILES[provider]).read_text(encoding="utf-8")
    if provider == "codex":
        return 'pattern = ["devteam", "workflow", "run"]' in text and 'decision = "prompt"' in text
    data = json.loads(text)
    if provider == "claude":
        return {"Bash(devteam workflow run *)", "Bash(devteam workflow run)"} <= set(data["permissions"]["ask"])
    bash = data["permission"]["bash"]
    return all(bash.get(k) == "ask" for k in ("devteam workflow run", "devteam workflow run *"))


#: A rule the user wrote themselves, in each provider's own file, that must survive.
USER_RULE = {
    "claude": ("{\"permissions\": {\"ask\": [\"Bash(rm *)\"], \"allow\": [\"Bash(devteam *)\"]}}\n",
               lambda d: d["permissions"]["ask"] == ["Bash(rm *)"] and d["permissions"]["allow"] == ["Bash(devteam *)"]),
    "opencode": ("{\"permission\": {\"bash\": {\"devteam *\": \"allow\"}}}\n",
                 lambda d: d["permission"]["bash"] == {"devteam *": "allow"}),
    "codex": None,  # the rules file is wholly ours; Codex reads the user's from other files
}


class RuleTextTest(unittest.TestCase):
    def test_the_methods_are_the_clis_write_methods(self):
        self.assertEqual(permissions.WRITE_METHODS, integrations.WRITE_METHODS)

    def test_glob_rules_match_every_write_and_no_read(self):
        for command in WRITES:
            with self.subTest(command=command):
                self.assertTrue(any(glob_matches(p, command) for p in permissions.command_patterns()))
        for command in READS:
            with self.subTest(command=command):
                self.assertFalse(any(glob_matches(p, command) for p in permissions.command_patterns()))

    def test_glob_rules_match_workflow_run_and_no_read_only_workflow_command(self):
        for command in WORKFLOW_RUNS:
            with self.subTest(command=command):
                self.assertTrue(any(glob_matches(p, command) for p in permissions.command_patterns()))
        for command in WORKFLOW_READS:
            with self.subTest(command=command):
                self.assertFalse(any(glob_matches(p, command) for p in permissions.command_patterns()))

    def test_every_unprompted_workflow_leaf_has_an_argument_shape(self):
        self.assertTrue(permissions.UNPROMPTED_WORKFLOW)
        self.assertEqual(set(permissions.UNPROMPTED_WORKFLOW), set(WORKFLOW_READ_ARGS))

    def test_every_provider_rule_matches_no_workflow_read(self):
        self.assertEqual(set(WORKFLOW_RULE_MATCHERS), set(providers.ALL_PROVIDERS))
        for provider in providers.ALL_PROVIDERS:
            for command in WORKFLOW_READS:
                with self.subTest(provider=provider, command=command):
                    self.assertFalse(WORKFLOW_RULE_MATCHERS[provider](command))

    def test_codex_workflow_run_rule_is_a_prefix_prompt_and_leaves_reads_out(self):
        text = permissions.codex_rules([])
        self.assertIn('pattern = ["devteam", "workflow", "run"]', text)
        self.assertEqual(text.count("prefix_rule("), 13)  # integration prepare + workflow run + workflow clarify + the four docker writes + git cleanup + docker map + workflow answer + process stop + temp clean + environment record
        self.assertEqual(text, permissions.codex_rules([]))
        for sub in permissions.UNPROMPTED_WORKFLOW:
            self.assertRegex(text, r'not_match = \[[^\]]*"devteam workflow {} static-site"'.format(sub))

    def test_every_provider_rule_matches_each_docker_write_and_no_docker_read(self):  # [spec:docker-integration#S41] [spec:docker-integration#S71]
        self.assertEqual(set(DOCKER_RULE_MATCHERS), set(providers.ALL_PROVIDERS))
        for provider in providers.ALL_PROVIDERS:
            matches = DOCKER_RULE_MATCHERS[provider]
            for command in DOCKER_WRITES:
                with self.subTest(provider=provider, command=command):
                    self.assertTrue(matches(command))
            for command in DOCKER_READS:
                with self.subTest(provider=provider, command=command):
                    self.assertFalse(matches(command))

    def test_every_provider_rule_still_matches_the_streamed_up_and_down(self):  # [spec:docker-integration#S91] [spec:docker-integration#S92]
        streamed = [
            "devteam docker up --apply --path /tmp/x --project app --expect " + "a" * 64 + " --stream",
            "devteam docker up --apply --path /tmp/x --project app --expect " + "a" * 64 + " --stream --json",
            "devteam docker down --path /tmp/x --project app --stream",
            "devteam docker down --path /tmp/x --project app --stream --json",
        ]
        self.assertEqual(set(DOCKER_RULE_MATCHERS), set(providers.ALL_PROVIDERS))
        for provider in providers.ALL_PROVIDERS:
            for command in streamed:
                with self.subTest(provider=provider, command=command):
                    self.assertTrue(DOCKER_RULE_MATCHERS[provider](command))
            with self.subTest(provider=provider, command="up --stream without --apply"):
                self.assertFalse(DOCKER_RULE_MATCHERS[provider]("devteam docker up --stream --path /tmp/x"))
        self.assertEqual(permissions.DOCKER_UP_APPLY_PREFIX, "devteam docker up --apply")
        self.assertEqual(permissions.DOCKER_DOWN_PREFIX, "devteam docker down")

    def test_every_provider_rule_matches_the_local_writes_and_no_preview_or_read(self):  # ADR-0084, ADR-0085
        self.assertEqual(set(LOCAL_RULE_MATCHERS), set(providers.ALL_PROVIDERS))
        for provider in providers.ALL_PROVIDERS:
            matches = LOCAL_RULE_MATCHERS[provider]
            for command in LOCAL_WRITES:
                with self.subTest(provider=provider, command=command):
                    self.assertTrue(matches(command))
            for command in LOCAL_READS:
                with self.subTest(provider=provider, command=command):
                    self.assertFalse(matches(command))

    def test_an_abbreviated_or_late_apply_matches_no_rule_which_is_why_the_cli_refuses_it(self):
        for command in ("devteam git cleanup --app --digest x", "devteam git cleanup --path /x --apply",
                        "devteam --json git cleanup --apply", "devteam docker map --path /x --apply --file a.yml",
                        "devteam docker map --appl --file a.yml", "devteam --json workflow answer approval --choice a"):
            for provider in providers.ALL_PROVIDERS:
                with self.subTest(provider=provider, command=command):
                    self.assertFalse(LOCAL_RULE_MATCHERS[provider](command))

    def test_the_local_write_rule_text_is_exactly_the_contract(self):
        self.assertEqual(permissions.LOCAL_WRITE_PREFIXES,
                         ("devteam git cleanup --apply", "devteam docker map --apply", "devteam workflow answer", "devteam integration prepare",
                          "devteam process stop", "devteam temp clean --apply", "devteam environment record"))
        self.assertTrue(LOCAL_CLAUDE_RULES <= set(permissions.CLAUDE_ASK_RULES))
        self.assertTrue({rule[len("Bash("):-1] for rule in LOCAL_CLAUDE_RULES} <= set(permissions.OPENCODE_ASK_RULES))
        text = permissions.codex_rules([])
        for pattern in LOCAL_CODEX_PATTERNS:
            self.assertIn(pattern, text)
        self.assertRegex(text, r'not_match = \[[^\]]*"devteam git cleanup --path /example"')
        self.assertRegex(text, r'not_match = \[[^\]]*"devteam docker map --path /example"')

    def test_opencode_keeps_the_local_write_rules_last_and_unmerge_removes_them(self):
        data = {"permission": {"bash": {"devteam *": "allow"}}}
        permissions.merge_opencode(data)
        keys = list(data["permission"]["bash"])
        for rule in ("devteam git cleanup --apply", "devteam git cleanup --apply *",
                     "devteam docker map --apply", "devteam docker map --apply *"):
            self.assertEqual(data["permission"]["bash"][rule], "ask")
            self.assertGreater(keys.index(rule), keys.index("devteam *"))
        permissions.unmerge_opencode(data)
        self.assertEqual(data, {"permission": {"bash": {"devteam *": "allow"}}})

    def test_the_docker_rule_text_is_exactly_the_contract(self):  # [spec:docker-integration#S41] [spec:docker-integration#S71]
        self.assertTrue(DOCKER_CLAUDE_RULES <= set(permissions.CLAUDE_ASK_RULES))
        self.assertTrue({rule[len("Bash("):-1] for rule in DOCKER_CLAUDE_RULES} <= set(permissions.OPENCODE_ASK_RULES))
        text = permissions.codex_rules([])
        for pattern in DOCKER_CODEX_PATTERNS:
            self.assertIn(pattern, text)
        self.assertRegex(text, r'not_match = \[[^\]]*"devteam docker clean --orphans"')
        self.assertRegex(text, r'not_match = \[[^\]]*"devteam docker up --path /example"')
        self.assertEqual(permissions.DOCKER_WRITE_PREFIXES, (
            "devteam docker stop", "devteam docker clean --apply", "devteam docker up --apply", "devteam docker down"))

    def test_opencode_keeps_the_docker_rules_last_after_a_broader_allow(self):  # [spec:docker-integration#S71]
        data = {"permission": {"bash": {"devteam *": "allow"}}}
        permissions.merge_opencode(data)
        keys = list(data["permission"]["bash"])
        self.assertEqual(keys[0], "devteam *")
        for rule in ("devteam docker stop", "devteam docker stop *", "devteam docker clean --apply", "devteam docker clean --apply *",
                     "devteam docker up --apply", "devteam docker up --apply *", "devteam docker down", "devteam docker down *"):
            self.assertEqual(data["permission"]["bash"][rule], "ask")
            self.assertGreater(keys.index(rule), keys.index("devteam *"))
        self.assertEqual(permissions.opencode_findings(data), [])

    def test_unmerge_removes_the_docker_rules_too(self):
        claude = {"permissions": {"ask": ["Bash(rm *)"]}}
        permissions.merge_claude(claude)
        permissions.unmerge_claude(claude)
        self.assertEqual(claude, {"permissions": {"ask": ["Bash(rm *)"]}})
        opencode = {"permission": {"bash": {"devteam *": "allow"}}}
        permissions.merge_opencode(opencode)
        permissions.unmerge_opencode(opencode)
        self.assertEqual(opencode, {"permission": {"bash": {"devteam *": "allow"}}})

    def test_only_the_form_the_rules_match_is_a_canonical_run(self):
        self.assertTrue(permissions.is_canonical_workflow_run(["workflow", "run", "static-site", "--json"]))
        self.assertTrue(permissions.is_canonical_workflow_run(["workflow", "run"]))
        for argv in (
            ["--json", "workflow", "run", "static-site"],
            ["--client-schemas", "x", "workflow", "run", "static-site"],
            ["workflow", "--json", "run", "static-site"],
            ["workflow", "preflight", "static-site"],
            [],
        ):
            with self.subTest(argv=argv):
                self.assertFalse(permissions.is_canonical_workflow_run(argv))

    def test_every_provider_rule_matches_the_canonical_run_and_not_the_refused_form(self):
        canonical = "devteam workflow run static-site --json"
        refused = "devteam --json workflow run static-site"
        self.assertEqual(set(WORKFLOW_RULE_MATCHERS), set(providers.ALL_PROVIDERS))
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                matches = WORKFLOW_RULE_MATCHERS[provider]
                self.assertTrue(matches(canonical))
                # No rule sees this form, which is why the CLI refuses to run it.
                self.assertFalse(matches(refused))
                self.assertFalse(permissions.is_canonical_workflow_run(shlex.split(refused)[1:]))

    def test_every_provider_asks_before_a_pre_run_check(self):
        self.assertEqual(set(WORKFLOW_RULE_MATCHERS), set(providers.ALL_PROVIDERS))
        command = "devteam workflow clarify design-system --standalone --json"
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                if provider == "codex":
                    self.assertEqual(shlex.split(command)[:3], permissions.WORKFLOW_CLARIFY_PREFIX.split())
                    self.assertIn('pattern = ["devteam", "workflow", "clarify"]', permissions.codex_rules([]))
                else:
                    self.assertTrue(WORKFLOW_RULE_MATCHERS[provider](command))
        self.assertFalse(any(glob_matches(p, "devteam workflow list --json") for p in permissions.command_patterns()))

    def test_claude_rules_wrap_the_same_patterns(self):
        self.assertEqual(
            list(permissions.CLAUDE_ASK_RULES),
            ["{}({})".format(tool, p) for tool in ("Bash", "PowerShell") for p in permissions.command_patterns()],
        )

    def test_an_install_with_only_the_bash_rules_gains_the_powershell_ones_and_loses_both(self):
        bash_only = ["Bash({})".format(p) for p in permissions.command_patterns()]
        user = ["PowerShell(Remove-Item *)", "Bash(rm *)"]
        data = {"permissions": {"ask": user + bash_only}}
        self.assertTrue(permissions.merge_claude(data))
        self.assertEqual(sorted(data["permissions"]["ask"]), sorted(user + list(permissions.CLAUDE_ASK_RULES)))
        self.assertEqual(permissions.unmerge_claude(data), len(permissions.CLAUDE_ASK_RULES))
        self.assertEqual(data["permissions"]["ask"], user)

    def test_codex_prefix_matches_every_canonical_write_and_no_read(self):
        names = integrations.callable_names()
        for command in WRITES:
            self.assertTrue(codex_prefix_matches(command, names), command)
        for command in READS:
            self.assertFalse(codex_prefix_matches(command, names), command)

    def test_codex_rules_name_every_callable_integration_and_carry_examples(self):
        text = permissions.codex_rules(["cloudflare", "zeta"])
        self.assertTrue(text.startswith(permissions.CODEX_RULES_MARKER))
        self.assertEqual(text.count("prefix_rule("), 15)  # two integrations + integration prepare + workflow run + workflow clarify + four docker writes + git cleanup + docker map + workflow answer + process stop + temp clean + environment record
        self.assertIn('decision = "prompt"', text)
        for method in permissions.WRITE_METHODS:
            self.assertIn("devteam integration call zeta {} /example --allow-write".format(method), text)
        self.assertIn('not_match = ["devteam integration call zeta GET /example"]', text)

    @unittest.skipUnless(shutil.which("codex"), "codex is not installed")
    def test_codex_itself_reads_the_rule_as_a_prompt(self):
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            rules = os.path.join(tmp, "devteam.rules")
            with open(rules, "w", encoding="utf-8") as handle:
                handle.write(permissions.codex_rules(integrations.callable_names()))
            result = subprocess.run(
                ["codex", "execpolicy", "check", "--rules", rules, "--",
                 "devteam", "integration", "call", "cloudflare", "POST", "/zones", "--allow-write"],
                capture_output=True, text=True,
            )
            if result.returncode != 0 and "ENOENT" in result.stderr:
                self.skipTest("the codex launcher is installed but its binary is not")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("prompt", result.stdout)


class ClaudeMergeTest(unittest.TestCase):
    def test_merge_is_idempotent_and_keeps_the_users_rules(self):
        data = {"permissions": {"ask": ["Bash(rm *)"], "allow": ["Bash(devteam *)"]}}
        self.assertTrue(permissions.merge_claude(data))
        self.assertFalse(permissions.merge_claude(data))
        self.assertEqual(data["permissions"]["ask"][0], "Bash(rm *)")
        self.assertEqual(data["permissions"]["allow"], ["Bash(devteam *)"])
        self.assertEqual(permissions.claude_rules_present(data), [])

    def test_unmerge_removes_only_ours_and_drops_what_it_emptied(self):
        data = {}
        permissions.merge_claude(data)
        self.assertEqual(permissions.unmerge_claude(data), len(permissions.CLAUDE_ASK_RULES))
        self.assertEqual(data, {})
        data = {"permissions": {"ask": ["Bash(rm *)"]}}
        permissions.merge_claude(data)
        permissions.unmerge_claude(data)
        self.assertEqual(data, {"permissions": {"ask": ["Bash(rm *)"]}})

    def test_shapes_it_cannot_merge_into_are_refused(self):
        for data in ({"permissions": []}, {"permissions": {"ask": "Bash(x)"}}):
            with self.subTest(data=data), self.assertRaises(EnvError):
                permissions.merge_claude(data)


class OpencodeMergeTest(unittest.TestCase):
    def test_ours_are_appended_last_after_a_broader_allow(self):
        data = {"permission": {"bash": {"devteam *": "allow"}}}
        self.assertTrue(permissions.merge_opencode(data))
        keys = list(data["permission"]["bash"])
        self.assertEqual(keys[0], "devteam *")
        self.assertEqual(keys[1:], list(permissions.OPENCODE_ASK_RULES))
        self.assertFalse(permissions.merge_opencode(data))
        self.assertEqual(permissions.opencode_findings(data), [])

    def test_a_rule_added_after_ours_is_reported_and_the_next_merge_moves_ours_last(self):
        data = {}
        permissions.merge_opencode(data)
        data["permission"]["bash"]["devteam *"] = "allow"
        self.assertIn("listed after ours", permissions.opencode_findings(data)[0])
        self.assertTrue(permissions.merge_opencode(data))
        self.assertEqual(list(data["permission"]["bash"])[-1], permissions.OPENCODE_ASK_RULES[-1])

    def test_a_string_action_becomes_its_object_form(self):
        data = {"permission": {"bash": "allow"}}
        permissions.merge_opencode(data)
        self.assertEqual(data["permission"]["bash"]["*"], "allow")

    def test_an_agent_level_bash_permission_is_reported(self):
        data = {"agent": {"build": {"permission": {"bash": {"*": "allow"}}}}}
        permissions.merge_opencode(data)
        self.assertTrue(any("build" in p for p in permissions.opencode_findings(data)))

    def test_unmerge_removes_only_ours(self):
        data = {"permission": {"bash": {"devteam *": "allow"}, "edit": "ask"}}
        permissions.merge_opencode(data)
        self.assertEqual(permissions.unmerge_opencode(data), len(permissions.OPENCODE_ASK_RULES))
        self.assertEqual(data, {"permission": {"bash": {"devteam *": "allow"}, "edit": "ask"}})


class CodexTrustTest(unittest.TestCase):
    def test_trust_is_read_from_the_codex_config(self):
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as tmp:
            home, project = Path(tmp) / "home", Path(tmp) / "proj"
            project.mkdir()
            self.assertIsNone(permissions.codex_project_trusted(project, home=home))
            (home / ".codex").mkdir(parents=True)
            config = home / ".codex" / "config.toml"
            config.write_text('[projects."/elsewhere"]\ntrust_level = "trusted"\n', encoding="utf-8")
            self.assertFalse(permissions.codex_project_trusted(project, home=home))
            config.write_text(
                'model = "x"\n[projects."{}"]\ntrust_level = "trusted"\n[other]\n'.format(project.resolve()),
                encoding="utf-8",
            )
            self.assertTrue(permissions.codex_project_trusted(project, home=home))


class RulesScriptTest(unittest.TestCase):
    """The entry point the installers call."""

    def run_script(self, *args):
        return subprocess.run(["python3", str(RULES_SCRIPT), *args], capture_output=True, text=True)

    def test_a_file_that_is_not_strict_json_is_refused_with_4_and_left_untouched(self):
        import tempfile

        for provider in ("claude", "opencode"):
            with self.subTest(provider=provider), tempfile.TemporaryDirectory() as tmp:
                path = os.path.join(tmp, "cfg.json")
                original = '{\n  // a comment\n  "a": 1,\n}\n'
                with open(path, "w", encoding="utf-8") as handle:
                    handle.write(original)
                result = self.run_script(provider, path)
                self.assertEqual(result.returncode, 4, result.stderr)
                with open(path, encoding="utf-8") as handle:
                    self.assertEqual(handle.read(), original)


def _missing_tools(provider):
    return [tool for tool in TOOLS[provider] if shutil.which(tool) is None]


@requires_bash()
class ProviderAskRulesTest(StoreTestCase):
    """The real bind, per provider: rules written, user rules kept, unbind removes only ours."""

    def setUp(self):
        super().setUp()
        versions.install_from_tree(REPO_ROOT, version="9.9.9", force=True, make_current=True)
        self._home = os.environ.get("HOME")
        self.fake_home = self.tmp / "fake-home"
        self.fake_home.mkdir()
        os.environ["HOME"] = str(self.fake_home)
        self.addCleanup(self._restore_home)

    def _restore_home(self):
        if self._home is None:
            os.environ.pop("HOME", None)
        else:
            os.environ["HOME"] = self._home

    def _providers(self):
        for provider in providers.ALL_PROVIDERS:
            missing = _missing_tools(provider)
            if missing:
                self.skipTest("{} needs {}".format(provider, ", ".join(missing)))
            yield provider

    def test_every_provider_has_a_case(self):
        for table in (RULE_FILES, TOOLS, USER_RULE, LOCAL_RULE_MATCHERS):
            self.assertEqual(set(table), set(providers.ALL_PROVIDERS))

    def test_bind_writes_the_rules_sync_is_idempotent_and_unbind_removes_only_ours(self):
        for provider in self._providers():
            with self.subTest(provider=provider):
                root = self.new_project("ask-{}".format(provider))
                rule_file = root / RULE_FILES[provider]
                user = USER_RULE[provider]
                if user is not None:
                    rule_file.parent.mkdir(parents=True, exist_ok=True)
                    rule_file.write_text(user[0], encoding="utf-8")

                result = bind.bind(root, provider_names=[provider])
                self.assertTrue(rules_in(provider, root), provider)
                self.assertTrue(workflow_rule_in(provider, root), "no workflow run rule for {}".format(provider))
                self.assertTrue(docker_rule_in(provider, root), "no docker write rules for {}".format(provider))
                self.assertTrue(local_rule_in(provider, root), "no git cleanup / docker map rules for {}".format(provider))
                first = rule_file.read_text(encoding="utf-8")

                bind.bind(root, provider_names=[provider])
                self.assertEqual(rule_file.read_text(encoding="utf-8"), first, "a second bind changed the rules")

                bind.unbind(root)
                if user is None:
                    self.assertFalse(rule_file.exists(), "unbind left {}".format(rule_file))
                else:
                    data = json.loads(rule_file.read_text(encoding="utf-8"))
                    self.assertTrue(user[1](data), "unbind did not leave exactly the user's rules: {}".format(data))
                self.assertTrue(result["project_id"])

    def test_doctor_reports_missing_rules(self):
        for provider in self._providers():
            with self.subTest(provider=provider):
                root = self.new_project("doc-{}".format(provider))
                bind.bind(root, provider_names=[provider])
                rule_file = root / RULE_FILES[provider]
                if provider == "codex":
                    rule_file.unlink()
                else:
                    data = json.loads(rule_file.read_text(encoding="utf-8"))
                    if provider == "claude":
                        permissions.unmerge_claude(data)
                    else:
                        permissions.unmerge_opencode(data)
                    rule_file.write_text(json.dumps(data), encoding="utf-8")
                findings, _actions = doctor.check_project(root)
                warned = [f for f in findings if f["category"] == "permissions" and f["level"] == "warn"]
                self.assertTrue(warned, "doctor said nothing for {}".format(provider))

    def test_doctor_reports_the_update_plan_tool_for_a_codex_binding_only(self):
        os.environ.pop("CODEX_HOME", None)
        for provider in self._providers():
            with self.subTest(provider=provider):
                root = self.new_project("plan-{}".format(provider))
                bind.bind(root, provider_names=[provider])
                found = [f for f in doctor.run(root)["findings"] if f["category"] == "task-board"]
                if provider == "codex":
                    self.assertEqual([f["level"] for f in found], ["warn"])
                    self.assertIn("not confirmed", found[0]["message"])  # no Codex config on this machine
                    self.assertIn("update_plan", found[0]["hint"])
                else:
                    self.assertEqual(found, [])


if __name__ == "__main__":
    unittest.main()
