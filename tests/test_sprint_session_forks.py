"""Attended sprint forks: provider parity, the fork title and the child brief.

Contract: ``docs/specs/sprint-orchestration-contract.md`` § Attended interfaces. The skill is
prose, so these tests pin headings, table rows, field names and flags, not sentences.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

from devteam_support import REPO_ROOT, make_git_project, requires_bash, rmtree  # noqa: E402
from devteam import backlog, instruction_setup, providers, shells  # noqa: E402
from devteam import project as identity  # noqa: E402
from test_sprint_orchestration_render import RENDERER, command_body  # noqa: E402

SKILL_DIR = REPO_ROOT / "skills" / "shared" / "sprint-orchestration"

#: One case per provider in ``providers.ALL_PROVIDERS``: the heading of its section in
#: ``fork-providers.md`` and the variable that carries its own session ID.
PROVIDER_CASES = {
    "claude": ("## Claude Code (`claude`)", "CLAUDE_CODE_SESSION_ID"),
    "opencode": ("## opencode (`opencode`)", "OPENCODE_SESSION_ID"),
    "codex": ("## OpenAI Codex (`codex`)", "CODEX_THREAD_ID"),
}

#: The seven operations of the contract, as the first cell of a surface's table may name them.
OPERATIONS = {
    "create": ("Create the fork",),
    "title": ("Set the title",),
    "message": ("Message the child", "Resume the child"),
    "reach": ("Child reaches the parent",),
    "ended": ("Learn that it ended",),
    "archive": ("Archive the child",),
    "fallback": ("Fall back",),
}

#: Flags and modes that skip a permission prompt or the sandbox. ``--permission-mode manual``,
#: the prompting mode, is the one permission mode allowed.
BYPASS = re.compile(
    r"--auto(?![\w-])|--full-auto|--yolo|--approve-for-me|--allow-dangerously|--dangerously"
    r"|--(?:dangerously-)?skip-permissions|--permission-mode(?! manual(?![\w-]))"
    r"|--ask-for-approval|--sandbox"
    r"|bypassPermissions|acceptEdits|danger-full-access"
)

BRIEF_FIELDS = ("SPRINT_CHILD:", "PLAN_APPROVED:", "WORKTREE_PATH:", "BRANCH:")
BRIEF_SECTIONS = (
    "Role", "Boundary", "Environment", "Work", "Siblings", "Authority", "Questions",
    "Done and report",
)


def provider_section(text, provider):
    heading = PROVIDER_CASES[provider][0]
    start = text.index("\n" + heading + "\n") + 1
    end = text.find("\n## ", start + len(heading))
    return text[start:] if end == -1 else text[start:end]


def surfaces(section):
    """``{surface: {operation cell: status cell}}`` of the ``###`` tables of a section."""
    found = {}
    for chunk in re.split(r"^### ", section, flags=re.M)[1:]:
        name, _, body = chunk.partition("\n")
        rows = {}
        for line in body.splitlines():
            cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
            if line.startswith("|") and len(cells) >= 3:
                rows[cells[0]] = cells[-1]
        found[name] = rows
    return found


class ProviderParityTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.providers_text = (SKILL_DIR / "references" / "fork-providers.md").read_text(encoding="utf-8")

    def test_every_provider_has_a_case(self):
        self.assertEqual(set(PROVIDER_CASES), set(providers.ALL_PROVIDERS))

    def test_every_provider_section_states_seven_operations_with_their_evidence(self):
        for provider in providers.ALL_PROVIDERS:
            found = surfaces(provider_section(self.providers_text, provider))
            self.assertTrue(found, provider)
            for surface, rows in found.items():
                for operation, names in OPERATIONS.items():
                    with self.subTest(provider=provider, surface=surface, operation=operation):
                        status = [value for cell, value in rows.items() if cell in names]
                        self.assertEqual(len(status), 1)
                        self.assertRegex(status[0], r"^(Proven|Unproven|Unavailable)\b")

    def test_each_section_reads_only_its_own_session_variable(self):
        for provider in providers.ALL_PROVIDERS:
            section = provider_section(self.providers_text, provider)
            for other, (_, variable) in PROVIDER_CASES.items():
                with self.subTest(provider=provider, variable=variable):
                    self.assertEqual(variable in section, other == provider)

    def test_no_launch_command_carries_a_bypass_flag(self):
        # Only the provider sections and the brief: the shared rule that names the
        # forbidden flags sits above them.
        brief = (SKILL_DIR / "references" / "child-brief.md").read_text(encoding="utf-8")
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                self.assertNotRegex(provider_section(self.providers_text, provider), BYPASS)
        self.assertNotRegex(brief, BYPASS)

    def test_the_bypass_check_catches_a_flag(self):
        for command in ("claude --permission-mode bypassPermissions", "opencode run --auto",
                        "codex exec --dangerously-bypass-approvals-and-sandbox",
                        "codex exec --sandbox danger-full-access", "codex exec --full-auto",
                        "claude --permission-mode auto", "claude --permission-mode acceptEdits",
                        "claude --permission-mode dontAsk", "claude --permission-mode manualish",
                        "claude --permission-mode", "claude --permission-mode -n x"):
            with self.subTest(command=command):
                self.assertRegex(command, BYPASS)
        for command in ("claude --permission-mode manual", "claude --permission-mode manual -n x",
                        "`--permission-mode manual`."):
            with self.subTest(allowed=command):
                self.assertNotRegex(command, BYPASS)

    def test_the_rendered_sprint_command_keeps_the_orchestrated_route_and_child_mode(self):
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
                    child = body.index("**Child mode.**")
                    route = body.index("**Orchestrated mode.**")
                    self.assertLess(child, route)
                    self.assertLess(route, body.index("current-context/SKILL.md"))
                    self.assertIn("`SPRINT_CHILD`", body[child:route])
                    mode = body[route:body.index("current-context/SKILL.md")]
                    for anchor in ("`--orchestrate --all <scope-slug>`",
                                   "`<scope-slug> <n> [<n>…]`",
                                   "sprint_execution_strategy=native-forks",
                                   "Plain language",
                                   "sprint-orchestration/SKILL.md",
                                   "devteam autopilot start"):
                        self.assertIn(anchor, mode)
                    self.assertNotRegex(body, BYPASS)


#: A stand-in for Python on Windows: unless ``-X utf8`` is asked for, files are read and written as
#: cp1252, and ``print`` ends a line with ``\r\n``. The host's own default may already be UTF-8.
FAKE_PYTHON = """\
import builtins, functools, sys
args = sys.argv[1:]
encoding = "cp1252"
while args[0] != "-c":
    if args[:2] == ["-X", "utf8"]:
        encoding, args = "utf-8", args[2:]
    else:
        args = args[1:]
builtins.open = functools.partial(builtins.open, encoding=encoding)
sys.stdout.reconfigure(encoding=encoding, newline="\\r\\n")
sys.argv = ["-c"] + args[2:]
exec(args[1])
"""


@requires_bash()
class TitleSnippetTest(unittest.TestCase):
    TITLE = "Sprint 1: \u00cdndice \u2014 \u00e7\u00e3o"

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(rmtree, self.tmp)
        self.project = make_git_project(self.tmp / "project")
        self.bin = self.tmp / "bin"
        self.bin.mkdir()
        (self.tmp / "fake.py").write_text(FAKE_PYTHON, encoding="utf-8")
        graph = {"nodes": [{"id": "s1", "session_title": self.TITLE}]}
        (self.tmp / "graph.json").write_text(json.dumps(graph, ensure_ascii=False), encoding="utf-8")
        (self.tmp / "brief").write_text("brief", encoding="utf-8")
        text = (SKILL_DIR / "references" / "fork-providers.md").read_text(encoding="utf-8")
        blocks = re.findall(r"(?ms)^```sh\n(.*?)^```$", text)
        (self.snippet,) = [block for block in blocks if re.search(r'(?m)^title="\$\(', block)]
        (self.json_snippet,) = [block for block in blocks if 'title_json="$(' in block]

    def command(self, name, body):
        path = self.bin / name
        path.write_text("#!/bin/sh\n" + body + "\n", encoding="utf-8")
        path.chmod(0o755)

    def fake(self, name, before=""):
        run = "exec {} {} \"$@\"".format(shlex.quote(sys.executable), shlex.quote(str(self.tmp / "fake.py")))
        self.command(name, before + run)

    def run_snippet(self, snippet, shell=None, value="title", **extra):
        env = {k: v for k, v in os.environ.items() if not k.startswith(("DTA_", "DEVTEAM_", "PYTHON", "BASH_FUNC_"))}
        env.update(PATH="{}{}{}".format(self.bin, os.pathsep, env["PATH"]),
                   graph_json=str(self.tmp / "graph.json"), stem="s1", brief_file=str(self.tmp / "brief"))
        env.update(extra)
        script = snippet + '\nprintf %s "${}"'.format(value)
        return subprocess.run([shell or shells.bash_path(), "-c", script], cwd=self.project, env=env, capture_output=True)

    def title_of(self, snippet, **extra):
        return self.run_snippet(snippet, **extra).stdout.decode("utf-8", "replace")

    def test_the_title_survives_a_windows_default_encoding_and_line_ending(self):
        self.fake("python3")
        others = [shutil.which(name) for name in ("sh", "zsh")]
        for shell in [None] + [found for found in others if found]:
            with self.subTest(shell=shell or "bash"):
                self.assertEqual(self.title_of(self.snippet, shell=shell), self.TITLE)

    def test_the_stand_in_catches_a_snippet_without_utf8_mode_or_the_cr_strip(self):
        self.fake("python3")
        self.assertNotEqual(self.title_of(self.snippet.replace(" -X utf8", "")), self.TITLE)
        strip = """title="${title%"$(printf '\\r')"}" && """
        self.assertIn(strip, self.snippet)
        # Python is told to print no line end; the strip covers one that does. Each is enough alone.
        no_end = ', end=""'
        self.assertIn(no_end, self.snippet)
        self.assertEqual(self.title_of(self.snippet.replace(strip, "")), self.TITLE)
        printed = self.snippet.replace(no_end, "")
        self.assertEqual(self.title_of(printed), self.TITLE)
        self.assertEqual(self.title_of(printed.replace(strip, "")), self.TITLE + "\r")

    def test_a_failed_or_empty_title_stops_before_the_fork(self):
        self.fake("python3")
        empty = {"nodes": [{"id": "s1", "session_title": ""}]}
        for case, extra in (("failure", {"stem": "missing"}), ("empty", {"graph_json": str(self.tmp / "empty.json")})):
            (self.tmp / "empty.json").write_text(json.dumps(empty), encoding="utf-8")
            with self.subTest(case=case):
                result = self.run_snippet(self.snippet + "\necho forked", **extra)
                self.assertNotEqual(result.returncode, 0)
                self.assertNotIn(b"forked", result.stdout)

    def test_the_title_value_is_json_without_a_cr_and_stops_on_a_failure(self):
        self.fake("python3")
        result = self.run_snippet(self.json_snippet, value="title_json", title="Sprint 1")
        self.assertEqual(result.stdout, b'{"title": "Sprint 1"}')
        self.command("python3", "exit 1")
        self.assertNotEqual(self.run_snippet(self.json_snippet, value="title_json", title="x").returncode, 0)

    def test_a_helper_outside_a_git_checkout_is_not_sourced(self):
        self.fake("python3")
        outside = self.tmp / "outside"
        lib = outside / ".dev-team-agents" / "scripts" / "lib"
        lib.mkdir(parents=True)
        (lib / "python.sh").write_text("exit 7\n", encoding="utf-8")
        self.project = outside
        self.assertEqual(self.title_of(self.snippet, GIT_CEILING_DIRECTORIES=str(self.tmp)), self.TITLE)

    def test_the_py_launcher_receives_the_flags_when_python3_is_broken(self):
        lib = self.project / ".dev-team-agents" / "scripts" / "lib"
        lib.mkdir(parents=True)
        shutil.copy(REPO_ROOT / "scripts" / "lib" / "python.sh", lib / "python.sh")
        for name in ("python3", "python"):
            self.command(name, "exit 49")
        self.fake("py", before='[ "$1" = -3 ] || exit 2\nshift\n')
        self.assertEqual(self.title_of(self.snippet, DEVTEAM_PLATFORM="win32"), self.TITLE)

    def test_the_forked_child_does_not_inherit_the_helpers_windows_setting(self):
        lib = self.project / ".dev-team-agents" / "scripts" / "lib"
        lib.mkdir(parents=True)
        shutil.copy(REPO_ROOT / "scripts" / "lib" / "python.sh", lib / "python.sh")
        self.fake("python3")
        name = "NoDefaultCurrentDirectoryInExePath"
        seen = "{" + name + "-unset}"  # `run_snippet` prints "$<value>"
        with mock.patch.dict(os.environ):
            os.environ.pop(name, None)
            os.environ.pop(name.upper(), None)
            for snippet, extra in ((self.snippet, {}), (self.json_snippet, {"title": "t", "DEVTEAM_SET_NOCWD": "1",
                                                                              name: "1"})):
                self.assertEqual(self.title_of(snippet, value=seen, DEVTEAM_PLATFORM="win32", **extra), "unset")
            self.assertEqual(self.title_of(self.snippet, value=seen, DEVTEAM_PLATFORM="win32",
                                           **{name: "theirs"}), "theirs")


class ChildBriefTest(unittest.TestCase):
    def test_the_brief_holds_every_field_of_the_contract(self):
        text = (SKILL_DIR / "references" / "child-brief.md").read_text(encoding="utf-8")
        template = text[text.index("```markdown\n"):text.rindex("\n```")]
        for field in BRIEF_FIELDS:
            with self.subTest(field=field):
                self.assertRegex(template, r"(?m)^{} \S".format(field))
        for heading in BRIEF_SECTIONS:
            with self.subTest(section=heading):
                body = re.search(r"(?ms)^## {}$\n(.*?)(?=^## |\Z)".format(heading), template)
                self.assertIsNotNone(body)
                self.assertTrue(body.group(1).strip())
        for anchor in ("Compose project:", "Env file:", "Ports:", "Migration range",
                       "Documents to read:", "Agents to use:", "Must include:", "Out of scope:",
                       "`## Open Decisions`", "`Assumptions`", "`Answered from`"):
            with self.subTest(anchor=anchor):
                self.assertIn(anchor, template)


class AttendedRulesTest(unittest.TestCase):
    """One pin per rule of the attended flow that a later rewrite could drop."""

    @classmethod
    def setUpClass(cls):
        cls.skill = " ".join((SKILL_DIR / "SKILL.md").read_text(encoding="utf-8").split())

    def assert_all(self, text, anchors):
        for anchor in anchors:
            with self.subTest(anchor=anchor):
                self.assertIn(anchor, text)

    def test_a_conflict_blocks_only_a_running_or_picked_sprint(self):
        self.assert_all(self.skill, ("in dependency order, then sprint order",
                                     "running or already picked for this start"))

    def test_a_dependency_inside_the_request_waits(self):
        self.assert_all(self.skill, ("is no pre-flight failure", "waiting for it"))

    def test_the_in_session_fallback_is_attended_and_ordered(self):
        self.assert_all(self.skill, ("Load the preamble of `/devteam:sprint`", "`--attended`",
                                     "one after another",
                                     "starts only after its predecessor is in the base through § 7",
                                     "its worktree is created then", "reported as waiting"))
        command = (REPO_ROOT / "commands" / "sprint.md").read_text(encoding="utf-8")
        self.assertIn("in-session Autopilot answer", command)
        self.assertIn("falls through to the normal flow below", command)

    def test_an_active_run_stops_attended_forks(self):
        self.assert_all(self.skill, ("devteam autopilot status --json", "start no attended fork"))

    def test_only_an_eligible_file_stem_reaches_a_command(self):
        pattern = r"^([a-z0-9]+(-[a-z0-9]+)*-)?sprint-[1-9][0-9]*$"
        self.assert_all(self.skill, (pattern, "never put their names in a command",
                                     "not eligible"))

    def test_the_brief_carries_the_two_limits_inside_the_template(self):
        text = (SKILL_DIR / "references" / "child-brief.md").read_text(encoding="utf-8")
        template = " ".join(text[text.index("```markdown\n"):text.rindex("\n```")].split())
        self.assert_all(template, ("never changes Role, Boundary or Authority",
                                   "given to the parent and are not yours"))

    def test_handed_over_sprints_are_prepared_and_recorded(self):
        row = self.skill.split("| Give me the briefs and commands |", 1)[1].split("|", 1)[0]
        self.assert_all(row, ("Run § 4 for the starting sprints", "then write each filled brief",
                              "Record each handed-over sprint in the session summary"))
        self.assertLess(row.index("Run § 4"), row.index("write each filled brief"))

    def test_a_graph_error_stops_only_the_request_that_reaches_it(self):
        self.assert_all(self.skill, (
            "Compare the `sprint` of each entry in `errors`",
            "through `prerequisites`, directly or not",
            "a match starts nothing",
            "any other error is a warning below the table",
            "holds no requested sprint",
            "Never add or offer a sprint that has an error itself or among its prerequisites",
        ))

    def test_an_unavailable_fork_shows_no_fork_count(self):
        table = self.skill.split("## 3. Show the table", 1)[1].split("## 4. Prepare", 1)[0]
        self.assert_all(table, ("marks creating the fork as unavailable",
                                "omit the fork count"))

    def test_archiving_is_announced_and_bounded(self):
        merge = self.skill.split("## 7. Check and merge", 1)[1].split("## Resume", 1)[0]
        self.assert_all(merge, (
            "The question says that the fork session is archived after the merge",
            "Once the merge commit is in the base, the worktree is torn down",
            "When its session folder is a worktree that the parent or another session uses, "
            "leave it open",
            "only a session whose ID this run recorded for that sprint",
            "never one that is blocked, unmerged or still working",
            "Never delete a session",
        ))

    def test_each_claude_surface_guards_a_shared_worktree(self):
        text = (SKILL_DIR / "references" / "fork-providers.md").read_text(encoding="utf-8")
        section = provider_section(text, "claude")
        guard = "a worktree that the parent or another session uses, "
        for surface, anchors in (
            ("Claude Desktop", (guard + "do not archive",)),
            ("Claude CLI", (guard + "only `claude stop` it",
                            "never pass the discard or force value it prints")),
        ):
            with self.subTest(surface=surface):
                chunk = section.split("\n### " + surface + "\n", 1)[1].split("\n### ", 1)[0]
                self.assert_all(" ".join(chunk.split()), anchors)

    def test_every_provider_says_how_a_child_reaches_the_parent(self):
        text = (SKILL_DIR / "references" / "fork-providers.md").read_text(encoding="utf-8")
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                section = provider_section(text, provider)
                self.assertIn("| Child reaches the parent |", section)
                self.assertIn("## Open Decisions", section)


class ProbeResultsTest(unittest.TestCase):
    """One pin per result of the live CLI probes that a later rewrite could drop."""

    @classmethod
    def setUpClass(cls):
        cls.text = (SKILL_DIR / "references" / "fork-providers.md").read_text(encoding="utf-8")

    def row(self, provider, surface, operation):
        """The cells of one operation row of a surface's table."""
        chunk = provider_section(self.text, provider).split("\n### " + surface + "\n", 1)[1]
        chunk = chunk.split("\n### ", 1)[0]
        names = OPERATIONS[operation]
        found = [line for line in chunk.splitlines()
                 if line.startswith("|") and line.strip("|").split("|")[0].strip() in names]
        self.assertEqual(len(found), 1)
        return [cell.strip() for cell in found[0].strip("|").split("|")]

    def test_the_claude_cli_launches_in_the_prompting_mode(self):
        self.assertIn("--permission-mode manual", self.row("claude", "Claude CLI", "create")[1])

    def test_the_claude_cli_stops_the_child_and_resumes_it_with_no_other_flag(self):
        how = self.row("claude", "Claude CLI", "message")[1]
        self.assertLess(how.index("`claude stop "), how.index("`claude --resume "))
        self.assertIn('`claude --resume <sessionId> --bg "$answer"`', how)
        self.assertIn("with no other flag", how)

    def test_the_claude_cli_handles_copies_prompts_and_trust(self):
        section = provider_section(self.text, "claude").split("\n### Claude CLI\n", 1)[1]
        section = " ".join(section.split())
        for anchor in ("a new session ID is a copy", "Start no other child",
                       "waiting at a permission prompt", "Do not stop it",
                       "Never edit the trust record",
                       "After the user answers a prompt, and after each resume, start a new wait"):
            with self.subTest(anchor=anchor):
                self.assertIn(anchor, section)

    def test_the_claude_cli_archives_with_rm(self):
        self.assertIn("`claude rm <short-id>`", self.row("claude", "Claude CLI", "archive")[1])

    def test_no_provider_section_deletes_or_discards(self):
        for provider in providers.ALL_PROVIDERS:
            section = " ".join(provider_section(self.text, provider).split())
            for command in ("--discard-unpushed", "--force-remove-worktree", "delete_session",
                            "opencode session delete", "codex delete"):
                with self.subTest(provider=provider, command=command):
                    self.assertNotIn(command, section)

    def test_opencode_sets_the_title_after_the_launch(self):
        self.assertIn("session.update", self.row("opencode", "opencode CLI", "title")[1])
        create = self.row("opencode", "opencode CLI", "create")[1]
        self.assertIn("`opencode run ", create)
        self.assertNotIn("--title", create)

    def test_the_codex_cli_does_not_fork_from_the_session(self):
        self.assertRegex(self.row("codex", "Codex CLI", "create")[-1], r"^Unavailable\b")
        section = " ".join(provider_section(self.text, "codex").split())
        self.assertIn("ask the fallback question at once", section.split("### Codex CLI", 1)[1])
        skill = " ".join((SKILL_DIR / "SKILL.md").read_text(encoding="utf-8").split())
        self.assertIn("marks creating the fork as unavailable, ask right after the table, "
                      "before § 4", skill)


class RoutingSnapshotTest(unittest.TestCase):
    def test_the_block_sends_orchestration_to_the_sprint_command(self):
        block = instruction_setup.routing_template()
        line = next((l for l in block.splitlines() if "**Exception:**" in l), "")
        for anchor in ("orchestrate sprints", "forks of this session", "never sent to sub-agents",
                       "`/devteam:sprint`", "`$devteam-sprint`"):
            with self.subTest(anchor=anchor):
                self.assertIn(anchor, line)

    #: SHA-256 of the fenced v8 block as it stood before the orchestration exception.
    V8_DIGEST = "f025ac7240afbf29371d6e9a5a5fe2c1e40b623708a7d674b4025ca9dc275ae8"

    def test_the_v8_snapshot_is_the_block_that_shipped_as_v8(self):
        snapshot = (REPO_ROOT / "skills" / "shared" / "setup-health-check" / "references"
                    / "legacy-routing-v8.md").read_text(encoding="utf-8")
        start = snapshot.index("```markdown\n## dev-team-agents")
        block = snapshot[start:snapshot.index("\n```", start + 3) + 4]
        self.assertEqual(hashlib.sha256(block.encode("utf-8")).hexdigest(), self.V8_DIGEST)


class SprintProject(unittest.TestCase):
    """Base with no tests of its own: a throwaway project that holds sprint files."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="devteam-session-title-"))
        self.addCleanup(rmtree, str(self.tmp), True)
        self.count = 0

    def project(self, files, themes=None):
        """A project with ``{stem: text}`` sprint files and an index of ``{stem: theme}``."""
        self.count += 1
        root = make_git_project(self.tmp / "app{}".format(self.count))
        directory = root / backlog.SPRINTS_DIR
        directory.mkdir(parents=True)
        for stem, text in files.items():
            (directory / (stem + ".md")).write_text(text, encoding="utf-8")
        if themes is not None:
            rows = ["| Sprint | Theme | Status |", "|---|---|---|"]
            rows += ["| [{0}]({0}.md) | {1} | Pending |".format(s, t) for s, t in themes.items()]
            (directory / backlog.INDEX_FILE).write_text("\n".join(rows) + "\n", encoding="utf-8")
        return root


class SessionTitleTest(SprintProject):
    def title(self, heading, theme=None, stem="store-sprint-2"):
        root = self.project(
            {stem: (heading + "\n" if heading else "") + "\nbody\n"},
            None if theme is None else {stem: theme},
        )
        return backlog.sprint_graph(root)["nodes"][0]["session_title"]

    def check(self, cases):
        for heading, theme, stem, expected in cases:
            with self.subTest(heading=heading, theme=theme, stem=stem):
                self.assertEqual(self.title(heading, theme, stem), expected)

    def test_every_row_of_the_contract_table(self):
        self.check((
            ("# Sprint 2 — Checkout", "Cart", "store-sprint-2", "Sprint 2: Checkout"),
            ("# Sprint 9 - Checkout: cards - phase 1", None, "store-sprint-2",
             "Sprint 2: Checkout: cards - phase 1"),
            ("# Checkout", "Cart", "store-sprint-2", "Sprint 2: Cart"),
            (None, "—", "store-sprint-2", "Sprint 2: store"),
            ("# Sprint 2 — Checkout", None, "admin-sprint-2", "Sprint 2: Checkout"),
            (None, None, "sprint-3", "Sprint 3"),
        ))

    def test_every_separator_with_and_without_spaces(self):
        for separator in ("—", "–", "-", ":"):
            for heading in ("# Sprint 2 {} Checkout".format(separator),
                            "# sprint 2{}Checkout".format(separator)):
                with self.subTest(heading=heading):
                    self.assertEqual(self.title(heading, "Cart"), "Sprint 2: Checkout")

    def test_a_blank_heading_name_falls_back_to_the_theme_then_the_scope(self):
        self.check((
            ("# Sprint 2 — —", "Cart", "store-sprint-2", "Sprint 2: Cart"),
            ("# Sprint 2:", None, "store-sprint-2", "Sprint 2: store"),
            # An index with rows for other sprints only.
            (None, None, "store-sprint-2", "Sprint 2: store"),
            (None, "-", "sprint-3", "Sprint 3"),
        ))
        root = self.project({"store-sprint-2": "body\n"}, {"store-sprint-1": "Cart"})
        self.assertEqual(backlog.sprint_graph(root)["nodes"][0]["session_title"], "Sprint 2: store")

    def test_only_the_first_heading_counts(self):
        self.assertEqual(self.title("# Overview\n\n# Sprint 2 — Later", "Cart"), "Sprint 2: Cart")

    def test_frontmatter_and_fenced_code_are_skipped(self):
        real = "\n# Sprint 2 — Checkout"
        for prefix in ("---\n# Sprint 2 — Frontmatter\n---",
                       "\ufeff---\n# Sprint 2 — Frontmatter\n---",
                       "```sh\n# Sprint 2 — Fenced\n```",
                       "~~~~\n~~~\n# Sprint 2 — Fenced\n~~~~"):
            with self.subTest(prefix=prefix):
                self.assertEqual(self.title(prefix + real, "Cart"), "Sprint 2: Checkout")

    def test_a_backtick_line_with_a_backtick_after_it_opens_no_fence(self):
        self.assertEqual(self.title("``` inline ` code\n\n# Sprint 2 — Checkout", "Cart"),
                         "Sprint 2: Checkout")

    def test_headings_inside_html_comments_are_skipped(self):
        real = "\n# Sprint 2 — Checkout"
        for prefix in ("<!--\n# Sprint 2 — Draft\n-->", "  <!-- note -->",
                       "<!-- a\n# Sprint 2 — Draft -->"):
            with self.subTest(prefix=prefix):
                self.assertEqual(self.title(prefix + real, "Cart"), "Sprint 2: Checkout")
        self.assertEqual(self.title("# Sprint 2 — Checkout <!-- wip -->"), "Sprint 2: Checkout")

    def test_a_closing_hash_run_needs_a_space_before_it(self):
        for heading, expected in (("# Sprint 2 — Checkout ##", "Sprint 2: Checkout"),
                                  ("# Sprint 2 — Learn C#", "Sprint 2: Learn C#")):
            with self.subTest(heading=heading):
                self.assertEqual(self.title(heading), expected)

    def test_a_crlf_file_gives_the_same_title(self):
        root = self.project({"store-sprint-2": ""})
        (root / backlog.SPRINTS_DIR / "store-sprint-2.md").write_bytes(
            b"---\r\n# x\r\n---\r\n<!--\r\n# y\r\n-->\r\n# Sprint 2 - Checkout #\r\n")
        self.assertEqual(backlog.sprint_graph(root)["nodes"][0]["session_title"],
                         "Sprint 2: Checkout")

    def test_the_theme_of_the_gated_layout_index_is_read(self):
        root = self.project({"store-sprint-2": "body\n"})
        identity.ensure(root)
        identity.set_docs_layout(root, "gated")
        (root / "docs" / "backlog.md").write_text(
            "| Scope | Sprint | Theme | Goal | Status |\n|---|---|---|---|---|\n"
            "| store | [sprint-2](backlog/sprints/store-sprint-2.md) | Basket | x | Planned |\n",
            encoding="utf-8")
        self.assertEqual(backlog.sprint_graph(root)["nodes"][0]["session_title"], "Sprint 2: Basket")

    def test_the_number_comes_from_the_file_name(self):
        self.assertEqual(self.title("# Sprint 7 — A", stem="store-sprint-02"), "Sprint 2: A")

    def test_a_file_name_without_a_readable_number_has_no_title(self):
        for stem in ("store-sprint-final", "store-sprint-1234567890"):
            with self.subTest(stem=stem):
                self.assertIsNone(self.title("# Sprint 2 — Checkout", stem=stem))

    def test_control_and_format_characters_become_one_space(self):
        hidden = "# Sprint 2 — Check\u202eout\x07\u200b\u2028now\t\tplease"
        self.assertEqual(self.title(hidden), "Sprint 2: Check out now please")
        self.assertEqual(self.title(None, "Ca\u200brt"), "Sprint 2: Ca rt")

    def test_shell_and_markdown_characters_stay_as_text(self):
        name = "`id` $(touch x); \"a\" 'b' && **c** > d"
        self.assertEqual(self.title("# Sprint 2 — " + name), "Sprint 2: " + name)

    def test_the_length_boundary_counts_the_whole_title_in_code_points(self):
        prefix = "Sprint 2: "
        for extra, length in (("", 59), ("é", 60)):
            name = "é" * (59 - len(prefix)) + extra
            with self.subTest(length=length):
                self.assertEqual(len(prefix + name), length)
                expected = prefix + name if length == 59 else (prefix + name)[:58] + "…"
                self.assertEqual(self.title("# Sprint 2 — " + name), expected)

    def test_two_scopes_with_one_number_get_no_suffix(self):
        root = self.project({
            "admin-sprint-2": "# Sprint 2 — Checkout\n",
            "store-sprint-2": "# Sprint 2 — Checkout\n",
        })
        self.assertEqual([n["session_title"] for n in backlog.sprint_graph(root)["nodes"]],
                         ["Sprint 2: Checkout", "Sprint 2: Checkout"])

    def test_the_new_field_leaves_the_rest_of_the_graph_as_it_was(self):
        root = self.project({"store-sprint-2": "# Sprint 2 — Checkout\n"}, {"store-sprint-2": "Cart"})
        before = backlog.sprint_graph(root)
        index = root / backlog.SPRINTS_DIR / backlog.INDEX_FILE
        index.write_text(index.read_text(encoding="utf-8").replace("Cart", "Basket"), encoding="utf-8")
        after = backlog.sprint_graph(root)

        self.assertEqual(before["schema_version"], 1)
        self.assertEqual(
            set(before["nodes"][0]),
            {"id", "scope", "path", "session_title", "status", "metadata_state", "metadata",
             "prerequisites", "dependents", "conflicts", "blocked_by", "structurally_ready",
             "priority", "selected", "in_scope"},
        )
        # The theme feeds only the title: it is no input of either revision.
        self.assertEqual(before["revision"], after["revision"])
        self.assertEqual(before["approval_revision"], after["approval_revision"])


class GraphErrorAttributionTest(SprintProject):
    """The graph facts behind the rule that only some errors stop an attended request."""

    @staticmethod
    def sprint(depends="none", conflicts="none"):
        return "# Sprint\n\n**Depends on sprints**: {}\n**Conflicts with**: {}\n".format(
            depends, conflicts)

    def graph(self, files):
        graph = backlog.sprint_graph(self.project(files))
        return graph, {node["id"]: node for node in graph["nodes"]}

    @staticmethod
    def errors(graph):
        return [(item["code"], item["sprint"]) for item in graph["errors"]]

    @staticmethod
    def reached(nodes, stem):
        """``stem`` and everything it reaches through ``prerequisites``."""
        found, pending = {stem}, [stem]
        while pending:
            for dependency in nodes[pending.pop()]["prerequisites"]:
                if dependency not in found:
                    found.add(dependency)
                    pending.append(dependency)
        return found

    def test_an_unrelated_error_leaves_a_requested_sprint_ready(self):
        graph, nodes = self.graph({
            "admin-sprint-1": self.sprint(depends="admin-sprint-9"),
            "store-sprint-1": self.sprint(),
        })
        self.assertEqual(self.errors(graph), [("missing_sprint", "admin-sprint-1")])
        self.assertNotIn("admin-sprint-1", self.reached(nodes, "store-sprint-1"))
        self.assertTrue(nodes["store-sprint-1"]["structurally_ready"])

    def test_an_error_on_a_transitive_prerequisite_is_reached(self):
        graph, nodes = self.graph({
            "admin-sprint-1": self.sprint(depends="admin-sprint-9"),
            "admin-sprint-2": self.sprint(depends="admin-sprint-1"),
            "store-sprint-1": self.sprint(depends="admin-sprint-2"),
        })
        self.assertEqual(self.errors(graph), [("missing_sprint", "admin-sprint-1")])
        self.assertNotIn("admin-sprint-1", nodes["store-sprint-1"]["prerequisites"])
        self.assertIn("admin-sprint-1", self.reached(nodes, "store-sprint-1"))

    def test_a_cycle_error_is_reached_from_every_member_and_dependent(self):
        graph, nodes = self.graph({
            "admin-sprint-1": self.sprint(depends="admin-sprint-3"),
            "admin-sprint-2": self.sprint(depends="admin-sprint-1"),
            "admin-sprint-3": self.sprint(depends="admin-sprint-2"),
            "store-sprint-1": self.sprint(depends="admin-sprint-2"),
        })
        self.assertEqual([code for code, _ in self.errors(graph)], ["dependency_cycle"])
        stem = self.errors(graph)[0][1]
        for requested in ("admin-sprint-1", "admin-sprint-2", "admin-sprint-3", "store-sprint-1"):
            with self.subTest(requested=requested):
                self.assertIn(stem, self.reached(nodes, requested))

    def test_a_one_sided_conflict_from_an_unrelated_broken_sprint_is_still_listed(self):
        graph, nodes = self.graph({
            "admin-sprint-1": self.sprint(depends="admin-sprint-9", conflicts="store-sprint-1"),
            "store-sprint-1": self.sprint(),
        })
        self.assertEqual(sorted(self.errors(graph)), [
            ("asymmetric_conflict", "admin-sprint-1"), ("missing_sprint", "admin-sprint-1"),
        ])
        self.assertEqual(nodes["store-sprint-1"]["conflicts"], ["admin-sprint-1"])
        self.assertNotIn("admin-sprint-1", self.reached(nodes, "store-sprint-1"))


class ForksOnAutopilotNoBypassTest(unittest.TestCase):
    def test_the_autopilot_fork_references_carry_no_bypass_flag(self):
        for name in ("forks-on-autopilot.md", "child-brief-autopilot.md", "fork-providers-on-autopilot.md"):
            text = (SKILL_DIR / "references" / name).read_text(encoding="utf-8")
            with self.subTest(file=name):
                self.assertNotRegex(text, BYPASS)


if __name__ == "__main__":
    unittest.main()
