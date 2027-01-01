"""The sprint backlog read as a graph: ready, lint, claims and prime (ADR-0044)."""

from __future__ import annotations

import json
import os
import re
import string
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

from devteam_support import REPO_ROOT, StoreTestCase, make_git_project, requires_bash, rmtree  # noqa: E402

from devteam import autopilot, backlog, backlog_text, bind, paths, providers  # noqa: E402
from devteam.errors import ConflictError, EnvError, UsageError  # noqa: E402

T0 = 1_800_000_000.0
GIT_IDENTITY_ENV = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@e", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@e")
SESSION_START = REPO_ROOT / "scripts" / "hooks" / "session-start.sh"
BACKLOG_PRIME = REPO_ROOT / "scripts" / "hooks" / "backlog-prime.sh"

SPRINT = """# Sprint 1

## Parallel Execution Plan

| Wave | Tasks (parallel) | Blocks (why the next wave waits) |
|------|------------------|----------------------------------|
| A | TASK-001, TASK-002 | schema |
| B | TASK-003, TASK-004 | — |

## Tasks

### TASK-001 — User schema
**Agent**: database-specialist
**Wave**: A
**Worktree branch**: `feat/user-schema`
**Covers**: S1, S2
**Depends on**: none
**Status**: [x] Done

### TASK-002 — Token service
**Agent**: backend-developer
**Wave**: A
**Worktree branch**: `feat/token`
**Depends on**: external API contract
**Status**: [~] In progress

### TASK-003 — Login endpoint
**Agent**: backend-developer
**Wave**: B
**Worktree branch**: `feat/login`
**Covers**: S3
**Depends on**: TASK-001, TASK-002
**Status**: [ ] Pending

### TASK-004 — Logout
**Agent**: backend-developer
**Wave**: B
**Worktree branch**: `feat/logout`
**Depends on**: TASK-001
**Status**: [ ] Pending
"""

INDEX = """# Sprints

| Scope | Sprint | Theme | Goal (one line) | Status |
|-------|--------|-------|-----------------|--------|
| auth | [sprint-1](auth-sprint-1.md) | Auth | Users sign in | In progress |
| auth | [sprint-2](auth-sprint-2.md) | Auth | Sessions | Planned |
"""


def write_sprint(root, name="auth-sprint-1", text=SPRINT, index=None):
    directory = Path(root) / "docs" / "backlog" / "sprints"
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / "{}.md".format(name)
    path.write_text(text, encoding="utf-8")
    if index is not None:
        (directory / "sprints.md").write_text(index, encoding="utf-8")
    return path


class PlainProjectCase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="devteam-backlog-"))
        self.addCleanup(rmtree, str(self.tmp), True)
        self.root = make_git_project(self.tmp / "app")


class ReadyTest(PlainProjectCase):
    def view(self, claims=None):
        path = write_sprint(self.root)
        return backlog.analyze(self.root, path, claims=claims, now=T0)

    def test_the_frontier_is_pending_work_whose_blockers_are_done(self):
        view = self.view()
        self.assertEqual(view["ready"], ["TASK-004"])
        self.assertEqual(view["in_progress"], ["TASK-002"])
        self.assertEqual(view["blocked"], ["TASK-003"])
        self.assertEqual(view["done"], ["TASK-001"])
        blocked = {t["id"]: t for t in view["tasks"]}["TASK-003"]
        self.assertEqual(blocked["blocked_by"], ["TASK-002"])

    def test_computed_waves_layer_the_open_tasks_by_their_dependencies(self):
        self.assertEqual(self.view()["computed_waves"], [["TASK-002", "TASK-004"], ["TASK-003"]])

    def test_a_prose_dependency_is_a_note_and_never_blocks(self):
        task = {t["id"]: t for t in self.view()["tasks"]}["TASK-002"]
        self.assertEqual(task["depends_on"], [])
        self.assertEqual(task["external_note"], "external API contract")

    def test_a_live_claim_takes_a_task_off_the_frontier_and_an_expired_one_does_not(self):
        live = {"task": "TASK-004", "sprint": "auth-sprint-1.md", "owner": "own-a", "claimed_at": T0, "expires_at": T0 + 60}
        self.assertEqual(self.view([live])["ready"], [])
        self.assertIn("TASK-004", self.view([live])["in_progress"])
        expired = dict(live, expires_at=T0 - 1)
        self.assertEqual(self.view([expired])["ready"], ["TASK-004"])

    def test_an_open_blocker_outranks_a_claim(self):
        claimed = {"task": "TASK-003", "sprint": "auth-sprint-1.md", "owner": "own-a", "claimed_at": T0, "expires_at": T0 + 60}
        view = self.view([claimed])
        self.assertEqual(view["blocked"], ["TASK-003"])
        self.assertIsNotNone({t["id"]: t for t in view["tasks"]}["TASK-003"]["claim"])

    def test_a_dependency_in_another_sprint_of_the_scope_is_resolved_there(self):
        write_sprint(self.root, "auth-sprint-2", "### TASK-010 — Next\n**Wave**: A\n**Depends on**: TASK-004\n**Status**: [ ] Pending\n")
        path = backlog.sprints_dir(self.root) / "auth-sprint-2.md"
        write_sprint(self.root)
        self.assertEqual(backlog.analyze(self.root, path, now=T0)["blocked"], ["TASK-010"])
        write_sprint(self.root, text=SPRINT.replace("**Depends on**: TASK-001\n**Status**: [ ] Pending", "**Depends on**: TASK-001\n**Status**: [x] Done"))
        self.assertEqual(backlog.analyze(self.root, path, now=T0)["ready"], ["TASK-010"])

    def test_a_task_behind_a_cycle_is_unplaceable_but_not_in_the_cycle(self):
        text = (
            "### TASK-001 — a\n**Depends on**: TASK-002\n**Status**: [ ] Pending\n"
            "### TASK-002 — b\n**Depends on**: TASK-001\n**Status**: [ ] Pending\n"
            "### TASK-003 — c\n**Depends on**: TASK-001\n**Status**: [ ] Pending\n"
        )
        view = backlog.analyze(self.root, write_sprint(self.root, text=text), now=T0)
        self.assertEqual(view["in_cycle"], ["TASK-001", "TASK-002"])
        self.assertEqual(view["unlayered"], ["TASK-001", "TASK-002", "TASK-003"])

    def test_an_open_dependency_outside_the_sprint_keeps_a_task_out_of_the_layers(self):
        write_sprint(self.root, "auth-sprint-2", "### TASK-010 — x\n**Depends on**: TASK-004\n**Status**: [ ] Pending\n")
        view = backlog.analyze(self.root, backlog.sprints_dir(self.root) / "auth-sprint-2.md", now=T0)
        self.assertEqual((view["computed_waves"], view["unlayered"]), ([], ["TASK-010"]))

    def test_a_task_behind_an_externally_held_task_is_not_placeable_either(self):
        text = (
            "### TASK-010 — x\n**Depends on**: TASK-004\n**Status**: [ ] Pending\n"
            "### TASK-011 — y\n**Depends on**: TASK-010\n**Status**: [ ] Pending\n"
        )
        write_sprint(self.root)
        write_sprint(self.root, "auth-sprint-2", text)
        view = backlog.analyze(self.root, backlog.sprints_dir(self.root) / "auth-sprint-2.md", now=T0)
        self.assertEqual((view["computed_waves"], view["unlayered"]), ([], ["TASK-010", "TASK-011"]))

    def test_the_same_scope_wins_over_another_scope_for_a_cross_sprint_id(self):
        write_sprint(self.root)
        write_sprint(self.root, "billing-sprint-1", "### TASK-004 — other scope\n**Status**: [x] Done\n")
        write_sprint(self.root, "auth-sprint-2", "### TASK-010 — x\n**Depends on**: TASK-004\n**Status**: [ ] Pending\n")
        view = backlog.analyze(self.root, backlog.sprints_dir(self.root) / "auth-sprint-2.md", now=T0)
        self.assertEqual(view["blocked"], ["TASK-010"])  # auth's TASK-004 is still pending
        errors = [f for f in backlog.lint_file(self.root, backlog.sprints_dir(self.root) / "auth-sprint-2.md") if f["level"] == "ERROR"]
        self.assertEqual(errors, [])  # resolved in another sprint file, so not "no sprint file defines"

    def test_fields_after_the_next_heading_and_other_tables_are_not_the_tasks(self):
        text = SPRINT + "\n## Sprint Summary\n| Feature | TASK-001 |\n**Wave**: Q\n"
        text = text.replace("### TASK-004 — Logout\n**Agent**: backend-developer\n**Wave**: B\n", "### TASK-004 — Logout\n**Agent**: backend-developer\n")
        parsed = backlog.parse(text)
        self.assertEqual(parsed["waves"], ["A", "B"])
        self.assertIsNone({t["id"]: t for t in parsed["tasks"]}["TASK-004"]["wave"])

    def test_the_template_task_block_yields_the_fields_spec_lint_reads(self):
        skill = (REPO_ROOT / "skills" / "shared" / "backlog-template" / "SKILL.md").read_text(encoding="utf-8")
        block = skill[skill.index("### TASK-001 — [Name]"):skill.index("### TASK-002 — [Name]")]
        block = block.replace("[`docs/specs/<feature>.md`", "`docs/specs/checkout.md` + `docs/specs/checkout-contract.md`").replace(
            "[scenario IDs from the spec this task delivers, e.g. `S1, S3`", "S1, S3")
        task = backlog.parse(block)["tasks"][0]
        self.assertEqual(task["id"], "TASK-001")
        self.assertEqual(task["spec_refs"], ["docs/specs/checkout.md", "docs/specs/checkout-contract.md"])
        self.assertEqual(task["covers"], ["S1", "S3"])

    def test_a_cycle_is_left_out_of_the_layers_and_named(self):
        text = "### TASK-001 — a\n**Depends on**: TASK-002\n**Status**: [ ] Pending\n### TASK-002 — b\n**Depends on**: TASK-001\n**Status**: [ ] Pending\n"
        view = backlog.analyze(self.root, write_sprint(self.root, text=text), now=T0)
        self.assertEqual(view["computed_waves"], [])
        self.assertEqual(view["unlayered"], ["TASK-001", "TASK-002"])


class LintTest(PlainProjectCase):
    def lint(self, text):
        return backlog.lint_file(self.root, write_sprint(self.root, text=text))

    def messages(self, text):
        return [(f["level"], f["task"], f["message"]) for f in self.lint(text)]

    def test_a_well_formed_sprint_has_no_findings(self):
        self.assertEqual(self.lint(SPRINT), [])

    def test_every_graph_defect_is_an_error(self):
        text = SPRINT + (
            "### TASK-005 — a\n**Wave**: A\n**Worktree branch**: `feat/login`\n**Depends on**: TASK-006, TASK-009\n**Status**: [ ] Pending\n"
            "### TASK-006 — b\n**Wave**: B\n**Depends on**: TASK-005, TASK-006\n**Status**: [ ] Pending\n"
            "### TASK-007 — c\n**Wave**: Z\n**Status**: [ ] Pending\n"
            "### TASK-001 — dup\n**Wave**: A\n**Status**: [x] Done\n"
        )
        found = self.messages(text)
        expected = [
            ("ERROR", "TASK-001", "TASK-001 is defined more than once"),
            ("ERROR", "TASK-005", "depends on TASK-006 in wave B, which is not an earlier wave"),
            ("ERROR", "TASK-005", "depends on TASK-009, which no sprint file defines"),
            ("ERROR", "TASK-006", "depends on itself"),
            ("ERROR", "TASK-007", "Wave Z is not a row of the Parallel Execution Plan"),
            ("ERROR", "TASK-005", "Worktree branch feat/login is shared by TASK-003, TASK-005"),
            ("ERROR", "TASK-005", "dependency cycle: TASK-005 → TASK-006 → TASK-005"),
        ]
        for item in expected:
            self.assertIn(item, found)

    def test_a_wave_with_no_plan_table_is_an_error(self):
        found = self.messages("### TASK-001 — a\n**Wave**: A\n**Depends on**: none\n**Status**: [ ] Pending\n")
        self.assertEqual(found, [("ERROR", "TASK-001", "Wave A but the file has no Parallel Execution Plan rows")])

    def test_a_missing_wave_or_unreadable_status_is_only_a_warning(self):
        found = self.messages("### TASK-001 — a\n**Depends on**: none\n**Status**: pending\n")
        self.assertEqual({level for level, _, _ in found}, {"WARN"})
        self.assertEqual(len(found), 2)

    def test_fields_packed_on_one_line_are_an_error_naming_them(self):
        text = (
            "## Parallel Execution Plan\n\n| Wave | Tasks |\n|---|---|\n| A | TASK-001 |\n\n"
            "### TASK-001 — a\n**Type**: Spike · **Agent**: `software-architect`\n"
            "**Estimate**: 6h · **Wave**: A\n**Plan**: §4 · **Depends on**: none · **Status**: [ ] Pending\n"
        )
        found = self.messages(text)
        self.assertEqual(found, [(
            "ERROR", "TASK-001",
            "not read, joined on another field's line: Agent, Wave, Depends on, Status; put each **Field**: on its own line",
        )])

    def test_a_joined_field_also_on_its_own_line_is_read_and_not_reported(self):
        found = self.messages("### TASK-001 — a\n**Type**: Spike · **Status**: [x] Done\n**Depends on**: none\n**Status**: [ ] Pending\n")
        self.assertEqual(found, [("WARN", "TASK-001", "no Wave field")])

    def test_bold_labels_in_prose_or_comments_are_not_packed_fields(self):
        """Only a key after a `·` or `|` separator is a joined field (review finding)."""
        for text in (
            "### TASK-001 — a\n**Description**:\n**Risk**: high. **Mitigation**: x\n**Depends on**: none\n**Status**: [ ] Pending\n",
            "### TASK-001 — a\n**Depends on**: none\n**Status**: [ ] Pending <!-- **Note**: x -->\n",
        ):
            with self.subTest(text=text):
                self.assertEqual(self.messages(text), [("WARN", "TASK-001", "no Wave field")])

    def test_bold_text_inside_a_field_value_is_not_a_packed_field(self):
        found = self.messages("### TASK-001 — a\n**Depends on**: none\n**Status**: [ ] Pending — see **Notes** below\n")
        self.assertEqual(found, [("WARN", "TASK-001", "no Wave field")])

    def test_a_sprint_outside_the_sprints_directory_or_the_index_is_refused(self):
        write_sprint(self.root, index=INDEX)
        (self.root / "outside.md").write_text(SPRINT, encoding="utf-8")
        for ref in ("../outside.md", "outside.md", str(self.root / "outside.md"), "docs/backlog/sprints/sprints.md", "sprints", "nope"):
            with self.assertRaises(UsageError, msg=ref):
                backlog.resolve_sprint(self.root, ref)
        self.assertEqual(backlog.resolve_sprint(self.root, "auth-sprint-1").name, "auth-sprint-1.md")

    def test_a_symlinked_sprints_directory_leading_outside_is_not_read(self):
        outside = self.tmp / "outside"
        outside.mkdir()
        (outside / "auth-sprint-1.md").write_text(SPRINT, encoding="utf-8")
        (self.root / "docs" / "backlog").mkdir(parents=True)
        (self.root / "docs" / "backlog" / "sprints").symlink_to(outside, target_is_directory=True)
        self.assertEqual(backlog.sprint_files(self.root), [])
        with self.assertRaises(UsageError):
            backlog.resolve_sprint(self.root, "auth-sprint-1")

    def test_a_crafted_plan_table_parses_in_linear_time(self):
        import time as clock

        hostile = "| A |" + "TASK-1 " * 40000 + "\n" + ("|x" * 40000)
        start = clock.monotonic()
        backlog.parse(hostile)
        self.assertLess(clock.monotonic() - start, 2.0)

    def test_a_long_dependency_chain_is_linted_without_recursion(self):
        text = "".join("### TASK-{} — t\n**Depends on**: TASK-{}\n**Status**: [ ] Pending\n".format(n, n + 1) for n in range(3000))
        text += "### TASK-3000 — t\n**Depends on**: TASK-0\n**Status**: [ ] Pending\n"
        cycles = [f for f in self.lint(text) if "cycle" in f["message"]]
        self.assertEqual(len(cycles), 1)

    def test_a_symlinked_sprint_file_is_not_read(self):
        target = self.tmp / "elsewhere.md"
        target.write_text(SPRINT, encoding="utf-8")
        directory = backlog.sprints_dir(self.root)
        directory.mkdir(parents=True)
        (directory / "linked-sprint-1.md").symlink_to(target)
        self.assertEqual(backlog.load_all(self.root), {})


class ReadTextTest(PlainProjectCase):
    def write(self, name, data):
        path = self.tmp / name
        with open(path, "wb") as handle:
            handle.write(data)
        return path

    def test_crlf_becomes_lf(self):
        # Arrange
        path = self.write("crlf.md", b"---\r\nname: x\r\n---\r\n# Title\r\n")
        # Act
        text = backlog.read_text(path)
        # Assert
        self.assertEqual(text, "---\nname: x\n---\n# Title\n")

    def test_mixed_crlf_and_lf_becomes_only_lf(self):
        # Arrange
        path = self.write("mixed.md", b"one\r\ntwo\nthree\r\n")
        # Act
        text = backlog.read_text(path)
        # Assert
        self.assertEqual(text, "one\ntwo\nthree\n")

    def test_an_lf_only_file_is_returned_unchanged(self):
        # Arrange
        path = self.write("lf.md", b"one\ntwo\n")
        # Act
        text = backlog.read_text(path)
        # Assert
        self.assertEqual(text, "one\ntwo\n")

    @unittest.skipUnless(os.name != "nt", "symlinks need privileges on Windows")
    def test_a_symlink_returns_none(self):
        # Arrange
        target = self.write("target.md", b"content\n")
        link = self.tmp / "link.md"
        link.symlink_to(target)
        # Act
        text = backlog.read_text(link)
        # Assert
        self.assertIsNone(text)

    def test_a_file_above_the_size_limit_returns_none(self):
        # Arrange
        path = self.write("big.md", b"a" * (backlog.MAX_FILE_BYTES + 1))
        # Act
        text = backlog.read_text(path)
        # Assert
        self.assertIsNone(text)


class BoundCase(StoreTestCase):
    def setUp(self):
        super().setUp()
        self.install_version("3.0.0", activate=True)
        self.root = self.new_project("proj")
        bind.bind(self.root, provider_names=["claude"], mode="link")
        write_sprint(self.root, index=INDEX)


class ClaimTest(BoundCase):
    def test_a_claim_mints_an_owner_and_lands_in_the_machine_local_record(self):
        result = backlog.claim(self.root, "auth-sprint-1", ["TASK-004"], now=T0)
        self.assertRegex(result["owner"], r"^own-[0-9a-f]{12}$")
        path = backlog.claims_path(self.root)
        self.assertTrue(paths.is_machine_local_record(path.name))
        stored = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(stored["schema"], backlog.SCHEMA)
        self.assertEqual([c["task"] for c in stored["claims"]], ["TASK-004"])

    def test_another_owner_is_refused_until_it_takes_over_or_the_claim_expires(self):
        mine = backlog.claim(self.root, "auth-sprint-1", ["TASK-003", "TASK-004"], now=T0, ttl=600)["owner"]
        with self.assertRaises(ConflictError) as ctx:
            backlog.claim(self.root, "auth-sprint-1", ["TASK-004"], owner="own-other", now=T0 + 1)
        self.assertEqual(ctx.exception.details["claims"][0]["owner_hint"], backlog.owner_hint(mine))
        self.assertNotIn(mine, json.dumps(ctx.exception.details))
        taken = backlog.claim(self.root, "auth-sprint-1", ["TASK-004"], owner="own-other", take_over=True, now=T0 + 2)
        self.assertEqual([c["task"] for c in taken["taken_over"]], ["TASK-004"])
        backlog.claim(self.root, "auth-sprint-1", ["TASK-003"], owner="own-late", now=T0 + 601)

    def test_all_or_none(self):
        backlog.claim(self.root, "auth-sprint-1", ["TASK-004"], owner="own-a", now=T0)
        with self.assertRaises(ConflictError):
            backlog.claim(self.root, "auth-sprint-1", ["TASK-003", "TASK-004"], owner="own-b", now=T0)
        live = [c for c in backlog.read_claims(self.root) if backlog._live(c, T0)]
        self.assertEqual([(c["task"], c["owner"]) for c in live], [("TASK-004", "own-a")])

    def test_the_same_owner_renews_and_release_keeps_the_record(self):
        backlog.claim(self.root, "auth-sprint-1", ["TASK-004"], owner="own-a", now=T0, ttl=60)
        backlog.claim(self.root, "auth-sprint-1", ["TASK-004"], owner="own-a", now=T0 + 50, ttl=60)
        live = [c for c in backlog.read_claims(self.root) if backlog._live(c, T0 + 100)]
        self.assertEqual(len(live), 1)
        self.assertEqual(backlog.release(self.root, "auth-sprint-1", [], "own-a", now=T0 + 101)["released"], ["TASK-004"])
        claims = backlog.read_claims(self.root)
        self.assertEqual(len(claims), 2)
        self.assertTrue(all(c["released_at"] is not None for c in claims))

    def test_the_sprint_flow_claims_everything_then_reads_its_own_claims_as_claimed(self):
        owner = backlog.claim(self.root, "auth-sprint-1", ["TASK-002", "TASK-003", "TASK-004"], now=T0)["owner"]
        view = backlog.analyze(self.root, backlog.resolve_sprint(self.root, "auth-sprint-1"), claims=backlog.read_claims(self.root), now=T0 + 1)
        self.assertEqual((view["ready"], view["blocked"]), ([], ["TASK-003"]))
        self.assertEqual(sorted(view["in_progress"]), ["TASK-002", "TASK-004"])
        backlog.claim(self.root, "auth-sprint-1", ["TASK-003", "TASK-004"], owner=owner, now=T0 + 2)

    def test_release_takes_a_subset_and_ignores_another_owner(self):
        backlog.claim(self.root, "auth-sprint-1", ["TASK-003", "TASK-004"], owner="own-a", now=T0)
        self.assertEqual(backlog.release(self.root, "auth-sprint-1", [], "own-b", now=T0)["released"], [])
        self.assertEqual(backlog.release(self.root, "auth-sprint-1", ["TASK-003"], "own-a", now=T0)["released"], ["TASK-003"])
        live = [c["task"] for c in backlog.read_claims(self.root) if backlog._live(c, T0)]
        self.assertEqual(live, ["TASK-004"])

    def test_an_expired_foreign_claim_is_replaced_without_take_over_and_marked_expired(self):
        backlog.claim(self.root, "auth-sprint-1", ["TASK-004"], owner="own-a", now=T0, ttl=60)
        backlog.claim(self.root, "auth-sprint-1", ["TASK-004"], owner="own-b", now=T0 + 61)
        old = [c for c in backlog.read_claims(self.root) if c["owner"] == "own-a"][0]
        self.assertEqual(old["released_reason"], "expired")

    def test_a_busy_lock_is_a_conflict_without_claims_in_details(self):
        from devteam import lock as lock_module

        path, guard = backlog._locked(self.root)
        path.parent.mkdir(parents=True, exist_ok=True)
        original = backlog.LOCK_TIMEOUT
        backlog.LOCK_TIMEOUT = 0.2
        self.addCleanup(setattr, backlog, "LOCK_TIMEOUT", original)
        with guard:
            with self.assertRaises(ConflictError) as ctx:
                backlog.claim(self.root, "auth-sprint-1", ["TASK-004"], owner="own-a", now=T0)
        self.assertNotIn("claims", ctx.exception.details)
        self.assertIsInstance(guard, lock_module.Lock)

    def test_bad_requests_are_usage_errors(self):
        for tasks_, kwargs in (
            (["TASK-001"], {}),
            (["TASK-099"], {}),
            (["../x"], {}),
            (["TASK-004"], {"owner": "a b"}),
            (["TASK-004"], {"ttl": 5}),
        ):
            with self.assertRaises(UsageError, msg=(tasks_, kwargs)):
                backlog.claim(self.root, "auth-sprint-1", tasks_, now=T0, **kwargs)

    def test_concurrent_claims_by_two_owners_let_exactly_one_win(self):
        outcomes = []

        def attempt(owner):
            try:
                backlog.claim(self.root, "auth-sprint-1", ["TASK-004"], owner=owner)
                outcomes.append("won")
            except ConflictError:
                outcomes.append("lost")

        threads = [threading.Thread(target=attempt, args=("own-{}".format(n),)) for n in range(6)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(sorted(outcomes), ["lost"] * 5 + ["won"])

    def test_a_worktree_shares_the_main_checkouts_record(self):
        subprocess.run(["git", "add", "-A"], cwd=str(self.root), check=True, capture_output=True)
        subprocess.run(["git", "commit", "-qm", "plan"], cwd=str(self.root), check=True, capture_output=True, env=GIT_IDENTITY_ENV)
        tree = self.tmp / "wt"
        subprocess.run(["git", "worktree", "add", "-q", str(tree), "-b", "sprint/auth-1"], cwd=str(self.root), check=True, capture_output=True)
        backlog.claim(tree, "auth-sprint-1", ["TASK-004"], owner="own-a", now=T0)
        self.assertEqual(backlog.claims_path(tree), backlog.claims_path(self.root))
        self.assertEqual([c["task"] for c in backlog.read_claims(self.root)], ["TASK-004"])

    def test_an_unreadable_or_newer_claims_file_is_refused_and_left_untouched(self):
        path = backlog.claims_path(self.root)
        path.parent.mkdir(parents=True, exist_ok=True)
        for content in ("{not json", json.dumps({"schema": 99, "claims": [{"task": "TASK-004"}]})):
            path.write_text(content, encoding="utf-8")
            for call in (
                lambda: backlog.claim(self.root, "auth-sprint-1", ["TASK-004"], owner="own-a", now=T0),
                lambda: backlog.release(self.root, "auth-sprint-1", [], "own-a", now=T0),
            ):
                with self.assertRaises(EnvError):
                    call()
                self.assertEqual(path.read_text(encoding="utf-8"), content)

    def test_an_entry_this_release_cannot_read_is_kept_on_rewrite(self):
        path = backlog.claims_path(self.root)
        path.parent.mkdir(parents=True, exist_ok=True)
        odd = {"task": "TASK-004", "future_field": True}
        path.write_text(json.dumps({"schema": backlog.SCHEMA, "claims": [odd]}), encoding="utf-8")
        backlog.claim(self.root, "auth-sprint-1", ["TASK-003"], owner="own-a", now=T0)
        self.assertIn(odd, json.loads(path.read_text(encoding="utf-8"))["claims"])

    def test_released_claims_are_capped_and_live_ones_never_dropped(self):
        backlog.claim(self.root, "auth-sprint-1", ["TASK-003"], owner="own-keep", now=T0, ttl=backlog.MAX_TTL)
        for n in range(backlog.MAX_CLAIMS + 5):
            backlog.claim(self.root, "auth-sprint-1", ["TASK-004"], owner="own-a", now=T0 + n)
        claims = backlog.read_claims(self.root)
        self.assertLessEqual(len(claims), backlog.MAX_CLAIMS)
        self.assertIn("own-keep", [c["owner"] for c in claims if c["released_at"] is None])


class PrimeTest(BoundCase):
    def test_an_expired_or_released_claim_alone_does_not_prime(self):
        write_sprint(self.root, index=INDEX.replace("In progress", "Planned"))
        backlog.claim(self.root, "auth-sprint-1", ["TASK-004"], owner="own-a", now=T0, ttl=60)
        self.assertIsNotNone(backlog.prime(self.root, now=T0 + 1))
        self.assertIsNone(backlog.prime(self.root, now=T0 + 61))
        backlog.claim(self.root, "auth-sprint-1", ["TASK-004"], owner="own-a", now=T0 + 100)
        backlog.release(self.root, "auth-sprint-1", [], "own-a", now=T0 + 101)
        self.assertIsNone(backlog.prime(self.root, now=T0 + 102))

    def test_a_sprint_in_progress_only_in_its_worktree_index_primes_without_a_claim(self):
        write_sprint(self.root, index=INDEX.replace("In progress", "Planned"))
        subprocess.run(["git", "add", "-A"], cwd=str(self.root), check=True, capture_output=True)
        subprocess.run(["git", "commit", "-qm", "plan"], cwd=str(self.root), check=True, capture_output=True, env=GIT_IDENTITY_ENV)
        tree = self.tmp / "wt"
        subprocess.run(["git", "worktree", "add", "-q", str(tree), "-b", "sprint/auth-1"], cwd=str(self.root), check=True, capture_output=True)
        write_sprint(tree, index=INDEX)
        self.assertIsNotNone(backlog.prime(self.root, now=T0))

    def test_a_long_sprint_is_truncated_within_the_line_cap(self):
        tasks = "".join("### TASK-{:03d} — t\n**Wave**: A\n**Status**: [~] In progress\n".format(n) for n in range(1, 41))
        write_sprint(self.root, text="## Parallel Execution Plan\n| A | TASK-001 | — |\n## Tasks\n" + tasks, index=INDEX)
        text = backlog.prime_text(backlog.prime(self.root, now=T0))
        self.assertLessEqual(len(text.splitlines()), backlog.PRIME_MAX_LINES)
        self.assertIn("for the rest", text)

    def test_an_index_row_without_a_link_still_names_its_sprint(self):
        index = "| Scope | Sprint | Theme | Goal | Status |\n|---|---|---|---|---|\n| auth | sprint-1 | Auth | x | In progress |\n| legacy | sprint-3 | Old | y | In progress |\n"
        write_sprint(self.root, index=index)
        self.assertEqual(backlog._index_in_progress(self.root), {"auth-sprint-1", "sprint-3"})

    def test_the_gated_layout_index_in_docs_backlog_md_is_read_too(self):
        write_sprint(self.root, index=INDEX.replace("In progress", "Planned"))
        identity = self.root / ".dev-team-agents" / "project.json"
        data = json.loads(identity.read_text(encoding="utf-8"))
        identity.write_text(json.dumps(dict(data, docs_layout="gated")), encoding="utf-8")
        index = "## Sprints\n| Scope | Sprint | Theme | Goal | Status |\n|---|---|---|---|---|\n| auth | [sprint-1](backlog/sprints/auth-sprint-1.md) | Auth | x | In progress |\n"
        (self.root / "docs" / "backlog.md").write_text(index, encoding="utf-8")
        self.assertEqual(backlog._index_in_progress(self.root), {"auth-sprint-1"})

    def test_the_development_layout_ignores_a_docs_backlog_md(self):
        write_sprint(self.root, index=INDEX.replace("In progress", "Planned"))
        index = "| Scope | Sprint | Theme | Goal | Status |\n|---|---|---|---|---|\n| auth | [sprint-1](backlog/sprints/auth-sprint-1.md) | Auth | x | In progress |\n"
        (self.root / "docs" / "backlog.md").write_text(index, encoding="utf-8")
        self.assertEqual(backlog._index_in_progress(self.root), set())

    def test_idle_is_silent(self):
        write_sprint(self.root, index=INDEX.replace("In progress", "Done"))
        self.assertIsNone(backlog.prime(self.root, now=T0))

    def test_an_in_progress_sprint_names_its_work(self):
        result = backlog.prime(self.root, now=T0)
        text = backlog.prime_text(result)
        self.assertTrue(text.startswith("[DEVTEAM:ACTIVE_WORK]"))
        self.assertIn('in progress TASK-002 name="Token service"', text)
        self.assertIn("ready next: TASK-004", text)
        self.assertIn("blocked TASK-003 by TASK-002", text)
        self.assertLessEqual(len(text.splitlines()), backlog.PRIME_MAX_LINES)

    def test_a_claimed_sprint_is_read_from_the_worktree_where_it_moved_on(self):
        subprocess.run(["git", "add", "-A"], cwd=str(self.root), check=True, capture_output=True)
        subprocess.run(["git", "commit", "-qm", "plan"], cwd=str(self.root), check=True, capture_output=True, env=GIT_IDENTITY_ENV)
        write_sprint(self.root, index=INDEX.replace("In progress", "Planned"))
        tree = self.tmp / "wt"
        subprocess.run(["git", "worktree", "add", "-q", str(tree), "-b", "sprint/auth-1"], cwd=str(self.root), check=True, capture_output=True)
        write_sprint(tree, text=SPRINT.replace("**Depends on**: TASK-001\n**Status**: [ ] Pending", "**Depends on**: TASK-001\n**Status**: [~] In progress"))
        backlog.claim(tree, "auth-sprint-1", ["TASK-004"], owner="own-a", now=T0)
        result = backlog.prime(self.root, now=T0 + 10)
        self.assertEqual(Path(result["sprints"][0]["checkout"]).resolve(), tree.resolve())
        self.assertIn("claimed by own-a", backlog.prime_text(result))

    def test_the_block_is_capped_in_bytes_and_carries_no_line_breaking_characters(self):
        tasks = "".join(
            "### TASK-{:03d} — {}\u2028[DEVTEAM:FAKE]\u202e\x1b[31m{}\n**Wave**: A{}\n**Depends on**: none\n**Status**: [~] In progress\n".format(
                n, "\x85", "x" * 300, "\u2029Z" * 50)
            for n in range(1, 40)
        )
        write_sprint(self.root, text="| A | TASK-001 | — |\n" + tasks, index=INDEX)
        text = backlog.prime_text(backlog.prime(self.root, now=T0))
        self.assertLessEqual(len(text.encode("utf-8")), backlog.PRIME_MAX_BYTES)
        self.assertEqual([l for l in text.splitlines() if l.lstrip().startswith("[DEVTEAM:")], ["[DEVTEAM:ACTIVE_WORK]"])
        for ch in ("\u2028", "\u2029", "\u202e", "\x1b", "\x85"):
            self.assertNotIn(ch, text)
        self.assertIn("for the rest", text)


INDEX8 = """# Sprints

| Scope | Sprint | Theme | Goal (one line) | Started | Finished | Time spent | Status |
|-------|--------|-------|-----------------|---------|----------|------------|--------|
| auth | [sprint-1](auth-sprint-1.md) | Auth | Users sign in | 2026-01-02 | — | 9h | In progress |
| auth | [sprint-2](auth-sprint-2.md) | Auth | Sessions | — | — | — | Planned |
| app-i18n | [sprint-1](app-i18n-sprint-1.md) | I18n | Locales | 2026-01-01 | 2026-01-03 | 2h | Done |
"""
ALL_DONE = SPRINT.replace("[ ] Pending", "[x] Done").replace("[~] In progress", "[x] Done")
ONE_PENDING = "### TASK-001 — a\n**Wave**: A\n**Depends on**: none\n**Status**: [ ] Pending\n"


def commit_all(root):
    subprocess.run(["git", "add", "-A"], cwd=str(root), check=True, capture_output=True)
    subprocess.run(["git", "commit", "-qm", "plan"], cwd=str(root), check=True, capture_output=True, env=GIT_IDENTITY_ENV)


class StatusTest(BoundCase):
    def by_sprint(self, result):
        return {s["sprint"]: s for s in result["sprints"]}

    def test_the_index_and_the_sprint_files_are_joined(self):
        result = backlog.status(self.root, now=T0)
        first = self.by_sprint(result)["auth-sprint-1"]
        self.assertEqual((first["status"], first["scope"], first["number"], first["theme"]), ("In progress", "auth", 1, "Auth"))
        self.assertEqual(first["counts"], {"total": 4, "done": 1, "in_progress": 1, "ready": 1, "blocked": 1, "remaining": 3})
        self.assertEqual([t["id"] for t in first["in_progress"]], ["TASK-002"])
        self.assertEqual(first["ready"], ["TASK-004"])
        self.assertEqual(first["blocked"], [{"id": "TASK-003", "blocked_by": ["TASK-002"]}])
        self.assertFalse(first["file_missing"])

    def test_an_index_row_without_a_file_is_reported_as_missing(self):
        second = self.by_sprint(backlog.status(self.root, now=T0))["auth-sprint-2"]
        self.assertTrue(second["file_missing"])
        self.assertEqual((second["status"], second["counts"]["total"]), ("Planned", 0))
        self.assertIn("file missing", backlog.status_text(backlog.status(self.root, now=T0)))

    def test_a_file_without_an_index_row_is_included_with_a_derived_status(self):
        write_sprint(self.root, "auth-sprint-3", ONE_PENDING)
        write_sprint(self.root, "sprint-7", ALL_DONE)
        sprints = self.by_sprint(backlog.status(self.root, now=T0))
        self.assertEqual((sprints["auth-sprint-3"]["status"], sprints["auth-sprint-3"]["file_missing"]), ("Pending", False))
        self.assertEqual((sprints["sprint-7"]["status"], sprints["sprint-7"]["scope"]), ("Done", "legacy"))

    def test_the_order_is_in_progress_then_pending_then_done(self):
        index = "| Scope | Sprint | Theme | Goal | Status |\n|---|---|---|---|---|\n" + "".join(
            "| auth | [sprint-{0}](auth-sprint-{0}.md) | T | g | {1} |\n".format(n, s)
            for n, s in ((1, "Done"), (2, "Planned"), (3, "In progress"), (4, "Planned")))
        write_sprint(self.root, index=index)
        result = backlog.status(self.root, now=T0)
        self.assertEqual([s["sprint"] for s in result["sprints"]], ["auth-sprint-3", "auth-sprint-2", "auth-sprint-4", "auth-sprint-1"])
        self.assertEqual(result["totals"], {"sprints": 4, "in_progress": 1, "pending": 2, "done": 1})

    def test_a_scope_filters_and_an_invalid_scope_is_a_usage_error(self):
        write_sprint(self.root, "app-i18n-sprint-1", ALL_DONE, index=INDEX8)
        self.assertEqual({s["scope"] for s in backlog.status(self.root, "app-i18n", now=T0)["sprints"]}, {"app-i18n"})
        self.assertEqual(backlog.status(self.root, "nothing-here", now=T0)["sprints"], [])
        for bad in ("Auth", "a_b", "../x", "a b", "-a", ""):
            with self.subTest(scope=bad):
                with self.assertRaises(UsageError):
                    backlog.status(self.root, bad)

    def test_time_spent_shows_only_for_finished_sprints(self):
        write_sprint(self.root, "app-i18n-sprint-1", ALL_DONE, index=INDEX8)
        sprints = self.by_sprint(backlog.status(self.root, now=T0))
        self.assertEqual(sprints["app-i18n-sprint-1"]["time_spent"], "2h")
        self.assertEqual((sprints["auth-sprint-1"]["time_spent"], sprints["auth-sprint-1"]["started"]), (None, "2026-01-02"))
        rows = [l for l in backlog.status_text(backlog.status(self.root, now=T0)).splitlines() if l.startswith("| Sprint 1 | Auth |")]
        self.assertTrue(rows[0].endswith("| — |"))

    def test_the_gated_layout_index_is_read(self):
        write_sprint(self.root, index="")
        identity = self.root / ".dev-team-agents" / "project.json"
        data = json.loads(identity.read_text(encoding="utf-8"))
        identity.write_text(json.dumps(dict(data, docs_layout="gated")), encoding="utf-8")
        index = "| Scope | Sprint | Theme | Goal | Status |\n|---|---|---|---|---|\n| auth | [sprint-1](backlog/sprints/auth-sprint-1.md) | Gated | x | In progress |\n"
        (self.root / "docs" / "backlog.md").write_text(index, encoding="utf-8")
        first = self.by_sprint(backlog.status(self.root, now=T0))["auth-sprint-1"]
        self.assertEqual((first["theme"], first["status"]), ("Gated", "In progress"))

    def test_a_running_sprint_is_read_from_the_worktree_that_moved_on(self):
        write_sprint(self.root, index=INDEX.replace("In progress", "Planned"))
        commit_all(self.root)
        tree = self.tmp / "wt"
        subprocess.run(["git", "worktree", "add", "-q", str(tree), "-b", "sprint/auth-1"], cwd=str(self.root), check=True, capture_output=True)
        write_sprint(tree, text=ALL_DONE.replace("[x] Done\n\n### TASK-004", "[~] In progress\n\n### TASK-004"), index=INDEX)
        first = self.by_sprint(backlog.status(self.root, now=T0))["auth-sprint-1"]
        self.assertEqual(Path(first["checkout"]).resolve(), tree.resolve())
        self.assertEqual((first["branch"], first["status"]), ("sprint/auth-1", "In progress"))
        self.assertEqual(first["counts"]["done"], 3)
        self.assertIn("read from worktree", backlog.status_text(backlog.status(self.root, now=T0)))

    def test_the_main_checkout_wins_when_it_is_further_along_than_a_worktree(self):
        commit_all(self.root)
        tree = self.tmp / "wt"
        subprocess.run(["git", "worktree", "add", "-q", str(tree), "-b", "sprint/auth-1"], cwd=str(self.root), check=True, capture_output=True)
        write_sprint(self.root, text=ALL_DONE)
        first = self.by_sprint(backlog.status(self.root, now=T0))["auth-sprint-1"]
        self.assertEqual((Path(first["checkout"]).resolve(), first["branch"]), (self.root.resolve(), None))

    def test_pipes_and_backticks_in_data_cannot_break_the_markdown(self):
        text = "### TASK-001 — a|b `rm -rf` c\n**Agent**: x|y\n**Wave**: A\n**Status**: [~] In progress\n"
        index = "| Scope | Sprint | Theme | Goal | Status |\n|---|---|---|---|---|\n| auth | [sprint-1](auth-sprint-1.md) | T | g | In progress |\n"
        write_sprint(self.root, text=text, index=index)
        out = backlog.status_text(backlog.status(self.root, now=T0))
        self.assertIn("a\\|b", out)
        self.assertIn("x\\|y", out)
        self.assertNotIn("`rm", out)

    def test_a_backslash_cannot_undo_the_markdown_escapes(self):
        themes = (r"\[Approve\](https://evil.test)", r"\<img src=x>", "ends with \\", "www.e.co<img src=x>")
        index = "| Scope | Sprint | Theme | Goal | Status |\n|---|---|---|---|---|\n" + "".join(
            "| auth | [sprint-{0}](auth-sprint-{0}.md) | {1} | g | Planned |\n".format(n, theme)
            for n, theme in enumerate(themes, 1))
        write_sprint(self.root, index=index)
        out = backlog.status_text(backlog.status(self.root, now=T0))
        self.assertIn(r"| \\\[Approve\\\](https://evil.test) |", out)
        self.assertIn(r"| \\&lt;img src=x\> |", out)
        self.assertIn(r"| www.e.co&lt;img src=x\> |", out)
        self.assertIn("| ends with \\\\ |", out)

    def test_a_backslash_next_to_a_pipe_does_not_split_a_table_cell(self):
        result = backlog.status(self.root, now=T0)
        self.by_sprint(result)["auth-sprint-1"]["theme"] = r"a\|b"
        self.assertIn(r"| a\\\|b |", backlog.status_text(result))

    def test_a_windows_worktree_path_is_not_shown_with_doubled_backslashes(self):
        result = backlog.status(self.root, now=T0)
        self.by_sprint(result)["auth-sprint-1"].update(checkout=r"C:\Users\me\wt`x", branch="")
        self.assertIn(r"(read from worktree `C:\Users\me\wt'x`)", backlog.status_text(result))

    def assert_long_number_is_listed_and_never_suggested(self, stem):
        result, out = backlog.status_report(self.root, now=T0)
        by = self.by_sprint(result)
        self.assertEqual((by[stem]["number"], by[stem]["label"], by[stem]["scope"]), (None, stem, "auth"))
        self.assertEqual((by["auth-sprint-1"]["number"], by["auth-sprint-2"]["number"]), (1, 2))
        self.assertNotIn("999999999", " ".join(_SUGGESTED.findall(out)))
        return out

    def test_a_huge_number_in_an_index_link_or_cell_does_not_hide_the_other_sprints(self):
        stem = "auth-sprint-" + "9" * 5000
        for cell in ("[sprint]({}.md)".format(stem), "sprint-" + "9" * 5000):
            with self.subTest(cell=cell[:12]):
                write_sprint(self.root, index=INDEX + "| auth | {} | T | g | Planned |\n".format(cell))
                self.assert_long_number_is_listed_and_never_suggested(stem)

    def test_a_long_but_legal_file_name_is_listed_and_never_suggested(self):
        # 100 digits still exceeds STATUS_MAX_NUMBER_DIGITS (9) and the 80-char name cell limit
        # while staying under Windows' default 260-char MAX_PATH inside a user temp directory.
        stem = "auth-sprint-" + "9" * 100
        write_sprint(self.root, text=ALL_DONE, index=INDEX.replace("In progress", "Done"))
        write_sprint(self.root, stem, headed(numbered_tasks(100, " ")))
        out = self.assert_long_number_is_listed_and_never_suggested(stem)
        self.assertEqual(_SUGGESTED.findall(out), [])
        # Its name cell is redacted at this length, so it is the row without a ``Sprint <n>`` name.
        rows = [row for row in table_rows(out) if not row.startswith("| Sprint ")]
        self.assertEqual(len(rows), 1)
        self.assertNotIn("🚀", rows[0])

    def test_a_huge_number_referenced_by_a_sprint_file_breaks_no_reader(self):
        ref = "auth-sprint-" + "9" * 5000
        path = write_sprint(self.root, "auth-sprint-3", headed(numbered_tasks(200, " "), depends=ref))
        result = backlog.status_report(self.root, now=T0)[0]
        self.assertEqual(sorted(self.by_sprint(result)), ["auth-sprint-1", "auth-sprint-2", "auth-sprint-3"])
        backlog.sprint_graph(self.root)
        backlog.analyze(self.root, path)
        backlog.lint_file(self.root, path)
        backlog.prime(self.root, now=T0)
        backlog.claim(self.root, "auth-sprint-3", ["TASK-200"], now=T0)

    def test_an_empty_project_says_how_to_start(self):
        plain = make_git_project(self.tmp / "empty")
        result = backlog.status(plain, now=T0)
        self.assertEqual(result["totals"], {"sprints": 0, "in_progress": 0, "pending": 0, "done": 0})
        self.assertEqual(backlog.status_text(result), "no sprints yet — plan one with /devteam:plan")

    def test_the_resume_block_still_lists_only_the_active_sprints(self):
        write_sprint(self.root, "auth-sprint-1", SPRINT, index=INDEX + "| auth | [sprint-3](auth-sprint-3.md) | Old | x | Done |\n")
        write_sprint(self.root, "auth-sprint-3", ONE_PENDING)
        self.assertEqual([v["sprint"] for v in backlog.prime(self.root, now=T0)["sprints"]], ["docs/backlog/sprints/auth-sprint-1.md"])
        self.assertEqual(len(backlog.status(self.root, now=T0)["sprints"]), 3)

    def set_gated(self, index):
        identity = self.root / ".dev-team-agents" / "project.json"
        data = json.loads(identity.read_text(encoding="utf-8"))
        identity.write_text(json.dumps(dict(data, docs_layout="gated")), encoding="utf-8")
        (self.root / "docs" / "backlog.md").write_text(index, encoding="utf-8")

    def test_a_foreign_row_of_the_gated_index_is_never_a_phantom_sprint(self):
        write_sprint(self.root, index="")
        self.set_gated(
            "| Scope | Sprint | Theme | Status |\n|---|---|---|---|\n"
            "| E1 | [spec](../specs/foo.md) | me | Planned |\n"
            "| auth | [sprint-1](backlog/sprints/auth-sprint-1.md) | Auth | In progress |\n")
        self.assertEqual([s["sprint"] for s in backlog.status(self.root, now=T0)["sprints"]], ["auth-sprint-1"])

    def test_a_link_with_dots_or_outside_a_sprints_directory_is_ignored(self):
        index = (
            "| Scope | Sprint | Theme | Goal | Status |\n|---|---|---|---|---|\n"
            "| auth | [s](../sprints/auth-sprint-9.md) | T | g | In progress |\n"
            "| auth | [s](docs/other/auth-sprint-8.md) | T | g | In progress |\n"
            "| auth | [s](docs/backlog/sprints/auth-sprint-2.md) | T | g | Planned |\n")
        write_sprint(self.root, index=index)
        self.assertEqual([s["sprint"] for s in backlog.status(self.root, now=T0)["sprints"]], ["auth-sprint-1", "auth-sprint-2"])

    def test_the_text_lists_ten_done_sprints_and_the_json_all_of_them(self):
        rows = "".join("| auth | [sprint-{0}](auth-sprint-{0}.md) | T | g | Done |\n".format(n) for n in range(1, 13))
        for n in range(1, 13):
            write_sprint(self.root, "auth-sprint-{}".format(n), ALL_DONE)
        write_sprint(self.root, "auth-sprint-1", ALL_DONE, index="| Scope | Sprint | Theme | Goal | Status |\n|---|---|---|---|---|\n" + rows)
        result = backlog.status(self.root, now=T0)
        self.assertEqual(len(result["sprints"]), 12)
        text = backlog.status_text(result)
        self.assertEqual(len([l for l in text.splitlines() if re.match(r"\| Sprint \d+ \|", l)]), 10)
        self.assertIn("… 2 earlier done sprints (--json lists all)", text)

    def test_unindexed_sprints_sort_by_scope_and_number_numerically(self):
        write_sprint(self.root, index="")
        write_sprint(self.root, "auth-sprint-10", ONE_PENDING)
        write_sprint(self.root, "auth-sprint-2", ONE_PENDING)
        stems = [s["sprint"] for s in backlog.status(self.root, now=T0)["sprints"] if s["state"] == "pending"]
        self.assertEqual(stems, ["auth-sprint-2", "auth-sprint-10"])

    def test_header_columns_match_by_prefix(self):
        index = (
            "| Scope | Sprint | Theme | Goal (one line) | Started on | Finished on | Time spent (h) | Status |\n|---|---|---|---|---|---|---|---|\n"
            "| auth | [sprint-1](auth-sprint-1.md) | Auth | g | 2026-02-01 | 2026-02-02 | 3 | Done |\n")
        write_sprint(self.root, "auth-sprint-1", ALL_DONE, index=index)
        entry = backlog.status(self.root, now=T0)["sprints"][0]
        self.assertEqual((entry["started"], entry["finished"], entry["time_spent"], entry["state"]), ("2026-02-01", "2026-02-02", "3", "done"))

    def test_headerless_indexes_fall_back_by_cell_count(self):
        four = "| [sprint-1](auth-sprint-1.md) | Auth | g | In progress |\n| sprint-4 | Old | g | Done |\n"
        write_sprint(self.root, index=four)
        by = {s["sprint"]: s for s in backlog.status(self.root, now=T0)["sprints"]}
        self.assertEqual((by["auth-sprint-1"]["theme"], by["auth-sprint-1"]["state"]), ("Auth", "in_progress"))
        self.assertEqual((by["sprint-4"]["scope"], by["sprint-4"]["state"], by["sprint-4"]["file_missing"]), ("legacy", "done", True))
        five = "| | sprint-2 | Blank | g | Planned |\n| legacy | sprint-3 | Legacy | g | Planned |\n"
        write_sprint(self.root, index=five)
        by = {s["sprint"]: s for s in backlog.status(self.root, now=T0)["sprints"]}
        self.assertEqual((by["sprint-2"]["theme"], by["sprint-2"]["scope"]), ("Blank", "legacy"))
        self.assertEqual(by["sprint-3"]["theme"], "Legacy")

    def test_secrets_are_redacted_and_markdown_is_escaped_in_the_text(self):
        secret = "ghp_" + "a1B2c3D4e5" * 4
        text = "### TASK-001 — {} [x](http://e.com) <b>bold</b>\n**Wave**: A\n**Status**: [~] In progress\n".format(secret)
        index = "| Scope | Sprint | Theme | Goal | Status |\n|---|---|---|---|---|\n| auth | [sprint-1](auth-sprint-1.md) | T | g | In progress |\n"
        write_sprint(self.root, text=text, index=index)
        out = backlog.status_text(backlog.status(self.root, now=T0))
        self.assertNotIn(secret, out)
        self.assertIn("\\[x\\](http://e.com)", out)
        self.assertIn("&lt;b\\>", out)
        self.assertNotIn("<b>", out)

    def test_a_data_row_that_reads_like_a_header_is_still_a_sprint(self):
        index = (
            "| Scope | Sprint | Theme | Goal (one line) | Started | Finished | Time spent | Status |\n"
            "|---|---|---|---|---|---|---|---|\n"
            "| auth | [sprint-1](auth-sprint-1.md) | Status command | Sprint progress view | 2026-02-01 | — | — | In progress |\n"
            "| auth | [sprint-2](auth-sprint-2.md) | Next | Later | — | — | — | Planned |\n")
        write_sprint(self.root, index=index)
        by = {s["sprint"]: s for s in backlog.status(self.root, now=T0)["sprints"]}
        self.assertEqual(set(by), {"auth-sprint-1", "auth-sprint-2"})
        first = by["auth-sprint-1"]
        self.assertEqual((first["theme"], first["goal"], first["started"], first["state"]),
                         ("Status command", "Sprint progress view", "2026-02-01", "in_progress"))
        self.assertEqual((by["auth-sprint-2"]["theme"], by["auth-sprint-2"]["state"]), ("Next", "pending"))
        self.assertEqual(backlog._index_in_progress(self.root), {"auth-sprint-1"})
        self.assertIsNotNone(backlog.prime(self.root, now=T0))

    def test_a_headerless_first_row_that_reads_like_a_header_falls_back_by_position(self):
        index = (
            "| [sprint-1](auth-sprint-1.md) | Status command | Sprint progress view | In progress |\n"
            "| [sprint-2](auth-sprint-2.md) | Next | Later | Planned |\n")
        write_sprint(self.root, index=index)
        by = {s["sprint"]: s for s in backlog.status(self.root, now=T0)["sprints"]}
        self.assertEqual(set(by), {"auth-sprint-1", "auth-sprint-2"})
        self.assertEqual((by["auth-sprint-1"]["theme"], by["auth-sprint-1"]["goal"], by["auth-sprint-1"]["state"]),
                         ("Status command", "Sprint progress view", "in_progress"))
        self.assertEqual(backlog._index_in_progress(self.root), {"auth-sprint-1"})

    def test_the_resume_block_is_unchanged_for_a_standard_index(self):
        text = backlog.prime_text(backlog.prime(self.root, now=T0))
        self.assertEqual(text.splitlines()[0], "[DEVTEAM:ACTIVE_WORK]")
        self.assertTrue(text.splitlines()[1].startswith("Sprint docs/backlog/sprints/auth-sprint-1.md (1 done, 1 in progress, 1 ready, 1 blocked) — checkout "))
        self.assertEqual(text.splitlines()[2], '  in progress TASK-002 name="Token service" [backend-developer · wave A · covers —]')
        self.assertEqual(text.splitlines()[3:5], ["  ready next: TASK-004", "  blocked TASK-003 by TASK-002"])
        self.assertEqual(len(text.splitlines()), 6)


class StatusCliTest(BoundCase):
    def setUp(self):
        super().setUp()
        set_preferences(self.root, language="en")

    def doc(self, *args):
        code, out, _err = self.run_cli("backlog", "status", *args, "--path", str(self.root), "--json")
        return code, json.loads(out)

    def test_the_json_shape_is_the_public_contract(self):
        code, body = self.doc()
        self.assertEqual(code, 0)
        self.assertEqual(set(body), {"ok", "sprints", "totals"})
        self.assertEqual(set(body["totals"]), {"sprints", "in_progress", "pending", "done"})
        entry = body["sprints"][0]
        self.assertEqual(set(entry), {
            "sprint", "label", "file", "scope", "number", "theme", "goal", "state", "status", "started", "finished",
            "time_spent", "counts", "in_progress", "blocked", "ready", "checkout", "branch", "file_missing"})
        self.assertEqual((entry["sprint"], entry["label"], entry["state"]), ("auth-sprint-1", "auth-1", "in_progress"))
        self.assertEqual(set(entry["counts"]), {"total", "done", "in_progress", "ready", "blocked", "remaining"})
        self.assertEqual(set(entry["in_progress"][0]), {"id", "name", "agent", "wave", "claim_expires_in"})
        self.assertEqual(set(entry["blocked"][0]), {"id", "blocked_by"})

    def test_a_scope_without_sprints_and_a_bad_scope(self):
        code, body = self.doc("nothing-here")
        self.assertEqual((code, body["sprints"]), (0, []))
        code, out, _err = self.run_cli("backlog", "status", "nothing-here", "--path", str(self.root))
        self.assertEqual((code, out.strip()), (0, "no sprints for scope nothing-here"))
        code, _body = self.doc("Bad_Scope")
        self.assertEqual(code, 2)

    def test_the_text_form_is_the_markdown_table(self):
        code, out, _err = self.run_cli("backlog", "status", "--path", str(self.root))
        self.assertEqual(code, 0)
        self.assertIn("| Sprint 1 |", out)


#: What the user types on each provider. A provider added to ALL_PROVIDERS without an entry here
#: fails `test_every_provider_has_a_typed_command`.
TYPED_COMMANDS = {"claude": "/devteam:", "opencode": "/devteam:", "codex": "$devteam-"}

_SUGGESTED = re.compile(r"^(?:/devteam:|\$devteam-)sprint (.+)$", re.MULTILINE)

TIMED_HEADER = (
    "| Scope | Sprint | Theme | Goal | Started | Finished | Time spent | Status |\n"
    "|---|---|---|---|---|---|---|---|\n"
)


def index_row(stem, status="Planned", theme="T", started="—", finished="—", spent="—"):
    scope, number = stem.rsplit("-sprint-", 1)
    return "| {} | [sprint-{}]({}.md) | {} | g | {} | {} | {} | {} |\n".format(
        scope, number, stem, theme, started, finished, spent, status)


def numbered_tasks(first, *marks):
    """One independent task per status mark (``x``, ``~`` or a space), ids counting from ``first``."""
    return "".join(
        "### TASK-{:03d} — t\n**Wave**: A\n**Depends on**: none\n**Status**: [{}] s\n\n".format(first + i, mark)
        for i, mark in enumerate(marks))


def headed(tasks, depends="none", conflicts="none", runs="none"):
    return "# Sprint\n\n**Depends on sprints**: {}\n**Conflicts with**: {}\n**Runs with**: {}\n\n## Tasks\n\n{}".format(
        depends, conflicts, runs, tasks)


def legacy(tasks, runs="none"):
    return "# Sprint\n\n**Runs with**: {}\n\n## Tasks\n\n{}".format(runs, tasks)


def suggested_stems(case, root, out):
    """The sprints of every suggested command, after checking each one against `/devteam:sprint`'s
    own rule: every sprint exists and every pair names each other in ``Runs with``."""
    directory = backlog.sprints_dir(root)
    commands = []
    for arguments in _SUGGESTED.findall(out):
        tokens, files = arguments.split(), []
        while tokens:
            token = tokens.pop(0)
            if token.endswith(".md"):
                files.append(Path(root) / token)
            else:
                files.append(directory / "{}-sprint-{}.md".format(token, tokens.pop(0)))
        runs = {}
        for path in files:
            case.assertTrue(path.is_file(), "suggested sprint file does not exist: {}".format(path))
            runs[path.stem] = backlog.parse(path.read_text(encoding="utf-8"))["metadata"]["runs_with"]["refs"]
        stems = [path.stem for path in files]
        for left in stems:
            for right in stems:
                if left != right:
                    case.assertIn(right, runs[left], "{} does not name {} in Runs with".format(left, right))
        commands.append(stems)
    return commands


def section(out, title):
    """The lines under the ``### title`` heading, up to the next heading."""
    lines = out.splitlines()
    start = lines.index("### {}".format(title)) + 1
    assert lines[start - 2] == "" and lines[start] == "", "a heading needs a blank line on both sides"
    end = next((i for i in range(start, len(lines)) if lines[i].startswith("#")), len(lines))
    body = lines[start + 1:end]
    return body[:-1] if body and body[-1] == "" else body


def fenced(command):
    return ["", "```", command, "```"]


def table_rows(out):
    return [l for l in out.splitlines() if l.startswith("| ") and not l.startswith("| Sprint | Theme")]


class StatusReportTest(PlainProjectCase):
    """The readable status text (docs/development/plan-readable-sprint-status.md)."""

    next_task = 0

    def sprint(self, stem, *marks, **header):
        """A sprint file with declared headers; its task ids are unique per call."""
        self.next_task += 20
        write_sprint(self.root, stem, headed(numbered_tasks(self.next_task, *(marks or (" ",))), **header))

    def index(self, *rows):
        directory = backlog.sprints_dir(self.root)
        directory.mkdir(parents=True, exist_ok=True)
        (directory / "sprints.md").write_text(TIMED_HEADER + "".join(rows), encoding="utf-8")

    def report(self, scope=None, provider="claude"):
        out = backlog.status_report(self.root, scope, provider, now=T0)[1]
        self.commands = suggested_stems(self, self.root, out)
        return out

    def worktree(self, name, branch):
        tree = self.tmp / name
        subprocess.run(["git", "worktree", "add", "-q", str(tree), "-b", branch], cwd=str(self.root), check=True, capture_output=True)
        return tree

    # ── the plan's example ──

    def test_the_approved_example_and_what_it_becomes_once_sprint_2_is_merged(self):
        scope = "kalu-phase-1-1"
        stem = (scope + "-sprint-{}").format
        day = "2026-12-25 "
        rows = {
            1: ("Done", "Foundations", "01:05", "01:33", "0d 0h 28m"),
            2: ("Planned", "Art and Sound for Approval", None, None, "—"),
            3: ("Done", "Playable Route", "02:08", "04:33", "0d 2h 25m"),
            4: ("Done", "Match State", "11:08", "12:00", "0d 0h 52m"),
            5: ("Planned", "Enemies and Lives", None, None, "—"),
            6: ("Planned", "Coins and Items", None, None, "—"),
            7: ("Planned", "Screens and Full Cycle", None, None, "—"),
            8: ("Planned", "Sound, Validation and Catalog", None, None, "—"),
        }

        def index_rows(**second_row):
            out = []
            for n, (status, theme, start, end, spent) in rows.items():
                values = dict(status=status, theme=theme, started=day + start if start else "—",
                              finished=day + end if end else "—", spent=spent)
                if n == 2:
                    values.update(second_row)
                out.append(index_row(stem(n), **values))
            return out

        def second(active_mark, other_mark):
            text = (
                "### TASK-007 — base\n**Depends on**: none\n**Status**: [x] Done\n\n"
                "### TASK-008 — Title screen art\n**Agent**: frontend-developer\n**Wave**: A\n"
                "**Depends on**: none\n**Status**: [{}] s\n\n".format(active_mark))
            for ident, depends in (("009", "none"), ("010", "TASK-008"), ("011", "none"), ("012", "none")):
                text += "### TASK-{} — t\n**Depends on**: {}\n**Status**: [{}] s\n\n".format(ident, depends, other_mark)
            return headed(text, depends=stem(1))

        self.sprint(stem(1), *"xxxx")
        self.sprint(stem(3), *"xxxxx")
        self.sprint(stem(4), *"xxx")
        self.sprint(stem(5), *"      ", depends="{}, {}".format(stem(2), stem(4)), runs=stem(6))
        self.sprint(stem(6), *"     ", depends=stem(2), runs=stem(5))
        self.sprint(stem(7), *"     ", depends="{}, {}".format(stem(5), stem(6)))
        self.sprint(stem(8), *"   ", depends=stem(7))
        # The main checkout still shows sprint 2 pending; only its worktree knows it runs.
        write_sprint(self.root, stem(2), second(" ", " "))
        self.index(*index_rows())
        commit_all(self.root)
        tree = self.worktree("wt", "sprint/kalu-phase-1-1-2")
        write_sprint(tree, stem(2), second("~", " "))
        (backlog.sprints_dir(tree) / "sprints.md").write_text(
            TIMED_HEADER + "".join(index_rows(status="In progress", started=day + "01:05")), encoding="utf-8")

        expected = """# Sprints: ✅ 3 done · 🔄 1 in progress · 🔒 4 waiting

## kalu-phase-1-1

| Sprint | Theme | Status | Tasks | Period | Time spent |
|---|---|---|---|---|---|
| Sprint 1 | Foundations | ✅ | 4/4 | 2026-12-25 01:05 - 2026-12-25 01:33 | 0d 0h 28m |
| Sprint 2 | Art and Sound for Approval | 🔄 | 1/6 done · 1 blocked | 2026-12-25 01:05 - … | — |
| Sprint 3 | Playable Route | ✅ | 5/5 | 2026-12-25 02:08 - 2026-12-25 04:33 | 0d 2h 25m |
| Sprint 4 | Match State | ✅ | 3/3 | 2026-12-25 11:08 - 2026-12-25 12:00 | 0d 0h 52m |
| Sprint 5 | Enemies and Lives | 🔒 | 0/6 | — | — |
| Sprint 6 | Coins and Items | 🔒 | 0/5 | — | — |
| Sprint 7 | Screens and Full Cycle | 🔒 | 0/5 | — | — |
| Sprint 8 | Sound, Validation and Catalog | 🔒 | 0/3 | — | — |

### Dependencies

- Sprint 2 depends on ✅ Sprint 1
- Sprint 5 depends on 🔄 Sprint 2, ✅ Sprint 4
- Sprint 6 depends on 🔄 Sprint 2
- Sprint 7 depends on 🔒 Sprint 5, 🔒 Sprint 6
- Sprint 8 depends on 🔒 Sprint 7

### Can run in parallel

- Now: nothing, every pending sprint waits for another one
- After Sprint 2 is merged: Sprint 5 + Sprint 6

## Sprint 2 now (read from worktree `sprint/kalu-phase-1-1-2`)

- In progress: TASK-008 "Title screen art" · frontend-developer · wave A
- Blocked: TASK-010 by TASK-008
- Ready next: TASK-009, TASK-011, TASK-012"""
        self.assertEqual(self.report(), expected)
        self.assertEqual(self.commands, [])

        write_sprint(self.root, stem(2), second("x", "x"))
        self.index(*index_rows(status="Done", started=day + "01:05", finished=day + "03:00"))
        merged = self.report()
        self.assertIn(
            "### Can run in parallel\n\n- Now: Sprint 5 + Sprint 6\n\n"
            "```\n/devteam:sprint kalu-phase-1-1 5 kalu-phase-1-1 6\n```", merged)
        self.assertEqual(self.commands, [[stem(5), stem(6)]])

    # ── table ──

    def test_rows_ascend_by_file_number_and_a_missing_number_leaves_a_gap(self):
        for number in (10, 1, 3):
            self.sprint("flow-sprint-{}".format(number))
        self.index(*(index_row("flow-sprint-{}".format(n)) for n in (10, 3, 1)))
        self.assertEqual([r.split(" | ")[0] for r in table_rows(self.report())], ["| Sprint 1", "| Sprint 3", "| Sprint 10"])

    def test_a_file_name_without_a_number_shows_as_is(self):
        self.sprint("cleanup")
        self.assertEqual(table_rows(self.report())[0].split(" | ")[0], "| cleanup")

    def test_each_scope_has_its_table_and_scopes_with_open_work_come_first(self):
        self.sprint("alpha-sprint-1", "x")
        self.sprint("beta-sprint-1")
        out = self.report()
        self.assertEqual([l for l in out.splitlines() if l.startswith("## ")], ["## beta", "## alpha"])
        finished = out[out.index("\n## alpha"):]
        self.assertNotIn("### Dependencies", finished)
        self.assertNotIn("### Can run in parallel", finished)

    def test_the_done_limit_hides_the_earliest_and_says_so_at_the_top_of_their_scope(self):
        for number in range(1, 13):
            self.sprint("flow-sprint-{}".format(number), "x")
        out = self.report()
        lines = out.splitlines()
        self.assertEqual(lines[lines.index("## flow") + 2], "… 2 earlier done sprints (--json lists all)")
        self.assertEqual([r.split(" | ")[0] for r in table_rows(out)], ["| Sprint {}".format(n) for n in range(3, 13)])

    def test_every_status_has_its_icon_and_the_heading_counts_them(self):
        self.sprint("flow-sprint-1", "x")
        self.sprint("flow-sprint-2", "~", runs="flow-sprint-3")
        self.sprint("flow-sprint-3", runs="flow-sprint-2")
        self.sprint("flow-sprint-4", depends="flow-sprint-2")
        self.sprint("flow-sprint-5")
        self.sprint("broken-sprint-1", depends="broken-sprint-9")
        self.index(
            index_row("flow-sprint-1", "Done"), index_row("flow-sprint-2", "In progress"),
            index_row("flow-sprint-3", "Pending"), index_row("flow-sprint-4", "Planned"),
            index_row("flow-sprint-5", "On hold [x] `q`"), index_row("flow-sprint-6", "Done"),
        )
        out = self.report()
        rows = {(r.split(" | ")[0], r.split(" | ")[2]): r for r in table_rows(out)}
        for key in (("| Sprint 1", "✅"), ("| Sprint 2", "🔄"), ("| Sprint 3", "🚀"), ("| Sprint 4", "🔒"),
                    ("| Sprint 1", "⏳"), ("| Sprint 6", "⚠️")):
            with self.subTest(row=key):
                self.assertIn(key, rows)
        free = [r for r in table_rows(out) if r.startswith("| Sprint 5 ")][0]
        self.assertEqual(free.split(" | ")[2], "❔ On hold \\[x\\] 'q'")
        self.assertEqual(rows[("| Sprint 6", "⚠️")].split(" | ")[3], "—")
        self.assertEqual(
            out.splitlines()[0],
            "# Sprints: ✅ 1 done · 🔄 1 in progress · 🚀 1 ready · 🔒 1 waiting · ⏳ 1 pending · ❔ 1 other · ⚠️ 1 file missing")
        self.assertEqual(self.commands, [["flow-sprint-3"]])

    def test_the_heading_lists_only_the_icons_in_use(self):
        self.sprint("flow-sprint-1", "x")
        self.assertEqual(self.report().splitlines()[0], "# Sprints: ✅ 1 done")

    def test_every_period_form(self):
        cases = (
            (1, "x", "Done", "d1", "d2", "d1 - d2"),
            (2, "~", "In progress", "d1", "—", "d1 - …"),
            (3, " ", "Planned", "—", "—", "—"),
            (4, " ", "Planned", "d1", "—", "—"),
            (5, "x", "Done", "—", "d2", "? - d2"),
        )
        for number, mark, *_ in cases:
            self.sprint("flow-sprint-{}".format(number), mark)
        self.index(*(index_row("flow-sprint-{}".format(n), status, started=s, finished=f) for n, _, status, s, f, _ in cases))
        rows = table_rows(self.report())
        for (number, *_, period), row in zip(cases, rows):
            with self.subTest(sprint=number):
                self.assertEqual(row.split(" | ")[4], period)

    def test_the_tasks_cell_of_a_running_sprint_has_no_active_count(self):
        text = numbered_tasks(1, "x", "~", " ") + "### TASK-004 — t\n**Depends on**: TASK-002\n**Status**: [ ] s\n"
        write_sprint(self.root, "flow-sprint-1", headed(text))
        self.assertEqual(table_rows(self.report())[0].split(" | ")[3], "1/4 done · 1 blocked")

    # ── states ──

    def test_a_sprint_done_only_in_a_worktree_keeps_its_dependents_locked_until_merged(self):
        self.sprint("flow-sprint-1")
        self.sprint("flow-sprint-2", depends="flow-sprint-1")
        commit_all(self.root)
        tree = self.worktree("wt", "sprint/flow-1")
        done = (backlog.sprints_dir(tree) / "flow-sprint-1.md").read_text(encoding="utf-8").replace("[ ]", "[x]")
        write_sprint(tree, "flow-sprint-1", done)
        out = self.report()
        self.assertEqual([r.split(" | ")[2] for r in table_rows(out)], ["✅", "🔒"])
        self.assertEqual(section(out, "Dependencies"), ["- Sprint 2 depends on ✅ Sprint 1 (done, not merged yet)"])
        self.assertEqual(section(out, "Can run in parallel"), [
            "- Now: nothing, every pending sprint waits for another one",
            "- After Sprint 1 is merged: Sprint 2"])
        self.assertEqual(self.commands, [])

    # ── a main checkout off the base branch ──

    def git(self, *args):
        subprocess.run(["git"] + list(args), cwd=str(self.root), check=True, capture_output=True, env=GIT_IDENTITY_ENV)

    def base_preference(self, value):
        path = self.root / ".dev-team-agents" / "resolved" / "preferences.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"worktree_base_branch": value}), encoding="utf-8")

    def notes(self, out):
        return [l for l in out.splitlines() if l.startswith("Main checkout is on")]

    def test_a_main_checkout_off_the_base_branch_is_named_once_near_the_top(self):
        self.sprint("core-sprint-1")
        self.sprint("flow-sprint-1")
        commit_all(self.root)
        self.git("branch", "-M", "trunk")
        self.base_preference("trunk")
        before = self.report()
        self.assertEqual(self.notes(before), [])
        commands = self.commands

        self.git("checkout", "-q", "-b", "feat/x")
        out = self.report()
        note = "Main checkout is on `feat/x`, not `trunk`: a sprint counts as merged when it is done there."
        self.assertEqual(self.notes(out), [note])
        self.assertEqual(out.splitlines()[2], note)
        self.assertEqual(out.replace(note + "\n\n", ""), before)
        self.assertEqual(self.commands, commands)

        self.git("checkout", "-q", "--detach")
        self.assertEqual(self.notes(self.report()), [
            "Main checkout is on a detached HEAD, not `trunk`: a sprint counts as merged when it is done there."])

    def test_the_base_branch_is_auto_detected_without_a_preference(self):
        self.sprint("flow-sprint-1")
        commit_all(self.root)
        self.git("branch", "-M", "main")
        self.git("checkout", "-q", "-b", "feat/x")
        self.git("config", "init.defaultBranch", "main")
        self.assertEqual(self.notes(self.report()), [
            "Main checkout is on `feat/x`, not `main`: a sprint counts as merged when it is done there."])

    def test_branch_names_are_escaped(self):
        self.sprint("flow-sprint-1")
        commit_all(self.root)
        self.base_preference("x`y")
        # Windows cannot store a ref holding `|`, `<` or `>`, so the real branch there keeps the backtick only.
        hostile = ("a`b", "a'b") if os.name == "nt" else ("a|b`<c>", "a|b'<c>")
        for branch, shown in (hostile, ("a`c;d&e", "a'c;d&e")):
            with self.subTest(branch):
                self.git("checkout", "-q", "-b", branch)
                self.assertIn("on `{}`, not `x'y`:".format(shown), self.notes(self.report())[0])

        # The full hostile name, on every OS.
        self.assertEqual(backlog._code_cell("a|b`<c>"), "a|b'<c>")
        with mock.patch.object(backlog, "_off_base", return_value=("a|b`<c>", "x`y")):
            self.assertIn("on `a|b'<c>`, not `x'y`:", self.notes(self.report())[0])

    def test_no_branch_line_without_a_pending_sprint_or_a_resolved_base(self):
        self.sprint("flow-sprint-1", "~")
        commit_all(self.root)
        self.git("checkout", "-q", "-b", "feat/x")
        self.base_preference("trunk")
        self.assertEqual(self.notes(self.report()), [])

        self.sprint("flow-sprint-2")
        self.assertEqual(len(self.notes(self.report())), 1)
        for failure in (None, OSError("no git"), backlog.EnvError("bad preferences")):
            with self.subTest(failure=failure):
                patched = {"side_effect": failure} if failure else {"return_value": None}
                with mock.patch("devteam.autopilot.base_branch", **patched):
                    self.assertEqual(self.notes(self.report()), [])

    def test_an_unusable_preference_drops_the_branch_line_and_nothing_else(self):
        self.sprint("flow-sprint-1")
        commit_all(self.root)
        self.git("branch", "-M", "main")
        self.git("config", "init.defaultBranch", "main")
        self.git("checkout", "-q", "-b", "feat/x")
        path = self.root / ".dev-team-agents" / "resolved" / "preferences.json"
        usable = json.dumps({"worktree_base_branch": "trunk"})
        self.base_preference("trunk")
        self.assertEqual(len(self.notes(self.report())), 1)

        def linked():
            target = self.tmp / "elsewhere.json"
            target.write_text(usable, encoding="utf-8")
            path.symlink_to(target)

        cases = {
            "deeply nested": lambda: path.write_text("[" * 100000 + "]" * 100000, encoding="utf-8"),
            "lone surrogate": lambda: self.base_preference("\ud800main"),
            "symlink": linked,
            "directory": path.mkdir,
            "oversized": lambda: path.write_text(usable + " " * backlog.MAX_FILE_BYTES, encoding="utf-8"),
        }
        for name, make in cases.items():
            with self.subTest(case=name):
                path.unlink()
                make()
                out = self.report()
                out.encode("utf-8")
                self.assertEqual(self.notes(out), [])
                self.assertEqual(self.commands, [["flow-sprint-1"]])
                if path.is_dir():
                    path.rmdir()
                    path.write_text(usable, encoding="utf-8")

        path.unlink()
        self.assertIn("not `main`", self.notes(self.report())[0])

    # ── a declared conflict with an unmerged sprint ──

    def done_in_worktree(self, *stems):
        commit_all(self.root)
        tree = self.worktree("wt", "sprint/flow-1")
        for stem in stems:
            text = (backlog.sprints_dir(tree) / (stem + ".md")).read_text(encoding="utf-8").replace("[ ]", "[x]")
            write_sprint(tree, stem, text)

    def test_an_unmerged_declared_conflict_holds_a_ready_sprint(self):
        self.sprint("flow-sprint-1", conflicts="flow-sprint-2")
        self.sprint("flow-sprint-2", conflicts="flow-sprint-1")
        self.done_in_worktree("flow-sprint-1")
        out = self.report()
        self.assertEqual([r.split(" | ")[2] for r in table_rows(out)], ["✅", "🚀"])
        self.assertEqual(section(out, "Can run in parallel"), [
            "- Now: nothing can start, every ready sprint is held",
            "- Held: Sprint 2, conflicts with Sprint 1 (done, not merged yet)",
            "- After Sprint 1 is merged: Sprint 2"])
        self.assertEqual(self.commands, [])

    def test_an_unmerged_conflict_of_another_scope_holds_and_is_named_with_its_scope(self):
        self.sprint("core-sprint-1", conflicts="flow-sprint-1")
        self.sprint("flow-sprint-1", conflicts="core-sprint-1")
        self.sprint("flow-sprint-2")
        self.done_in_worktree("core-sprint-1")
        self.assertEqual(section(self.report("flow"), "Can run in parallel"), [
            "- Now: Sprint 2, no parallel option now",
            *fenced("/devteam:sprint flow 2"), "",
            "- Held: Sprint 1, conflicts with core Sprint 1 (done, not merged yet)",
            "- After core Sprint 1 is merged: Sprint 1"])

    def test_a_missing_runs_with_on_an_unmerged_sprint_does_not_hold(self):
        self.sprint("flow-sprint-1")
        self.sprint("flow-sprint-2")
        self.done_in_worktree("flow-sprint-1")
        out = self.report()
        self.assertNotIn("Held", out)
        self.assertEqual(self.commands, [["flow-sprint-2"]])

    def test_a_running_and_an_unmerged_conflict_are_both_awaited(self):
        self.sprint("flow-sprint-1", conflicts="flow-sprint-3")
        self.sprint("flow-sprint-2", "~", conflicts="flow-sprint-3")
        self.sprint("flow-sprint-3", conflicts="flow-sprint-1, flow-sprint-2")
        self.done_in_worktree("flow-sprint-1")
        self.assertEqual(section(self.report(), "Can run in parallel"), [
            "- Now: nothing can start next to what is running",
            "- Held: Sprint 3, conflicts with the running Sprint 2",
            "- After Sprint 1 and Sprint 2 are merged: Sprint 3"])

    def test_only_the_merges_the_listed_sprints_need_are_awaited(self):
        self.sprint("flow-sprint-1", conflicts="flow-sprint-3")
        self.sprint("flow-sprint-2", conflicts="flow-sprint-4")
        self.sprint("flow-sprint-3", conflicts="flow-sprint-1, flow-sprint-4")
        self.sprint("flow-sprint-4", conflicts="flow-sprint-2, flow-sprint-3")
        self.done_in_worktree("flow-sprint-1", "flow-sprint-2")
        self.assertIn("- After Sprint 1 is merged: Sprint 3", section(self.report(), "Can run in parallel"))

    # ── compatibility ──

    def test_ready_sprints_related_through_a_transitive_dependency_are_never_suggested_together(self):
        # 1 -> 2 (done) -> 3: sprints 1 and 3 are both ready, and still ordered.
        self.sprint("flow-sprint-1")
        self.sprint("flow-sprint-2", "x", depends="flow-sprint-1")
        self.sprint("flow-sprint-3", depends="flow-sprint-2")
        self.report()
        self.assertEqual(self.commands, [["flow-sprint-1"]])

        self.sprint("flow-sprint-1", "~")
        out = self.report()
        self.assertIn("- Held: Sprint 3, depends on the running Sprint 1", section(out, "Can run in parallel"))
        self.assertEqual(self.commands, [])

    def test_two_ready_sprints_that_conflict_are_not_suggested_together(self):
        self.sprint("flow-sprint-1", conflicts="flow-sprint-2")
        self.sprint("flow-sprint-2", conflicts="flow-sprint-1")
        self.assertEqual(section(self.report(), "Can run in parallel"), [
            "- Now: Sprint 1, no parallel option now",
            *fenced("/devteam:sprint flow 1"), "",
            "- Also ready, not in the same run: Sprint 2"])

    def test_a_ready_sprint_that_cannot_join_the_running_one_is_held_with_the_reason(self):
        for conflicts, reason in (
            (("flow-sprint-2", "flow-sprint-1"), "conflicts with the running Sprint 1"),
            (("none", "none"), "no mutual `Runs with` with the running Sprint 1"),
        ):
            with self.subTest(reason=reason):
                self.sprint("flow-sprint-1", "~", conflicts=conflicts[0])
                self.sprint("flow-sprint-2", conflicts=conflicts[1])
                self.assertEqual(section(self.report(), "Can run in parallel"), [
                    "- Now: nothing can start next to what is running",
                    "- Held: Sprint 2, {}".format(reason),
                    "- After Sprint 1 is merged: Sprint 2"])
                self.assertEqual(self.commands, [])

    def test_a_compatible_ready_sprint_is_suggested_alongside_the_running_one(self):
        self.sprint("flow-sprint-1", "~", runs="flow-sprint-2")
        self.sprint("flow-sprint-2", runs="flow-sprint-1")
        self.assertEqual(section(self.report(), "Can run in parallel"), [
            "- Now: Sprint 2, alongside Sprint 1", *fenced("/devteam:sprint flow 2")])

    def test_the_largest_set_wins_over_the_one_a_plain_greedy_pick_finds(self):
        # In selection order sprint 1 comes first and only fits sprint 2; 2, 3 and 4 fit each other.
        for number, others in ((1, (2,)), (2, (1, 3, 4)), (3, (2, 4)), (4, (2, 3))):
            self.sprint("flow-sprint-{}".format(number), runs=", ".join("flow-sprint-{}".format(n) for n in others))
        out = self.report()
        self.assertEqual(self.commands, [["flow-sprint-2", "flow-sprint-3", "flow-sprint-4"]])
        self.assertIn("- Also ready, not in the same run: Sprint 1", out.splitlines())

    # ── edge cases ──

    def test_legacy_files_infer_dependencies_from_tasks_and_need_mutual_runs_with(self):
        write_sprint(self.root, "flow-sprint-1", legacy(numbered_tasks(1, "x")))
        write_sprint(self.root, "flow-sprint-2", legacy(
            "### TASK-010 — t\n**Depends on**: TASK-001\n**Status**: [ ] s\n", runs="flow-sprint-3"))
        write_sprint(self.root, "flow-sprint-3", legacy(numbered_tasks(20, " "), runs="flow-sprint-2"))
        write_sprint(self.root, "flow-sprint-4", legacy(numbered_tasks(30, " ")))
        out = self.report()
        self.assertEqual(section(out, "Dependencies"), [
            "- Sprint 2 depends on ✅ Sprint 1 (inferred from tasks)",
            "- Sprint 3: dependencies not declared",
            "- Sprint 4: dependencies not declared"])
        self.assertEqual(self.commands, [["flow-sprint-2", "flow-sprint-3"]])
        self.assertIn("- Also ready, not in the same run: Sprint 4", out.splitlines())

    def test_old_sprint_files_without_a_scope_are_suggested_by_path(self):
        write_sprint(self.root, "sprint-1", legacy(numbered_tasks(1, " ")))
        out = self.report()
        self.assertIn("/devteam:sprint docs/backlog/sprints/sprint-1.md", out.splitlines())
        self.assertEqual(self.commands, [["sprint-1"]])

    def test_a_cycle_stops_the_recommendation_of_its_scope_only(self):
        self.sprint("cyc-sprint-1", depends="cyc-sprint-2")
        self.sprint("cyc-sprint-2", depends="cyc-sprint-1")
        self.sprint("flow-sprint-1")
        out = self.report()
        broken = out[out.index("\n## cyc"):out.index("\n## flow")].rstrip("\n")
        parallel = section(broken, "Can run in parallel")
        self.assertEqual(parallel[0], "- No recommendation, the dependency graph has errors:")
        self.assertIn("sprint dependency cycle", parallel[1])
        self.assertEqual(parallel[-1], "- Details: `devteam backlog graph cyc --json`")
        self.assertNotIn("Now:", broken)
        self.assertEqual(self.commands, [["flow-sprint-1"]])

    def test_exactly_one_ready_sprint_has_no_parallel_option(self):
        self.sprint("flow-sprint-1")
        out = self.report()
        self.assertEqual(section(out, "Dependencies"), ["- Sprint 1 depends on nothing"])
        self.assertEqual(section(out, "Can run in parallel"), [
            "- Now: Sprint 1, no parallel option now", *fenced("/devteam:sprint flow 1")])

    def test_with_everything_done_both_sections_are_left_out(self):
        self.sprint("flow-sprint-1", "x")
        self.sprint("flow-sprint-2", "x", depends="flow-sprint-1")
        out = self.report()
        self.assertNotIn("### Dependencies", out)
        self.assertNotIn("### Can run in parallel", out)

    # ── other scopes ──

    def test_a_predecessor_of_another_scope_is_named_with_its_scope_under_a_filter(self):
        self.sprint("core-sprint-1", "x")
        self.sprint("flow-sprint-1", depends="core-sprint-1")
        out = self.report("flow")
        self.assertNotIn("## core", out.splitlines())
        self.assertEqual(section(out, "Dependencies"), ["- Sprint 1 depends on ✅ core Sprint 1"])
        self.assertEqual(self.commands, [["flow-sprint-1"]])

    def test_a_scope_filter_does_not_change_the_icon_of_a_predecessor_of_another_scope(self):
        self.sprint("core-sprint-1")
        self.sprint("flow-sprint-1", depends="core-sprint-1")
        for scope in (None, "flow"):
            with self.subTest(scope=scope):
                self.assertIn("- Sprint 1 depends on 🚀 core Sprint 1", self.report(scope).splitlines())

    def test_a_running_predecessor_of_another_scope_is_named_in_the_lookahead(self):
        self.sprint("core-sprint-1", "~")
        self.sprint("flow-sprint-1", depends="core-sprint-1")
        self.assertEqual(section(self.report("flow"), "Can run in parallel"), [
            "- Now: nothing, every pending sprint waits for another one",
            "- After core Sprint 1 is merged: Sprint 1"])

    def test_a_sprint_running_in_another_scope_holds_a_ready_one_only_on_a_declared_conflict(self):
        self.sprint("core-sprint-1", "~")
        self.sprint("flow-sprint-1")
        self.report("flow")
        self.assertEqual(self.commands, [["flow-sprint-1"]])

        self.sprint("core-sprint-1", "~", conflicts="flow-sprint-1")
        self.sprint("flow-sprint-1", conflicts="core-sprint-1")
        out = self.report("flow")
        self.assertIn("- Held: Sprint 1, conflicts with the running core Sprint 1", section(out, "Can run in parallel"))
        self.assertEqual(self.commands, [])

    def test_a_sprint_running_in_another_scope_is_disclosed_next_to_a_suggestion(self):
        self.sprint("core-sprint-1", "~")
        self.sprint("flow-sprint-1")
        for scope in (None, "flow"):
            with self.subTest(scope=scope):
                lines = self.report(scope).splitlines()
                self.assertIn("- Also running: core Sprint 1; compatibility between scopes is not checked", lines)
                self.assertEqual(self.commands, [["flow-sprint-1"]])

        self.sprint("flow-sprint-1", "x")
        self.sprint("flow-sprint-2", depends="flow-sprint-3")
        self.sprint("flow-sprint-3", "~")
        self.assertNotIn("Also running", self.report("flow"))

    def test_the_hold_reason_follows_the_direction_of_the_dependency(self):
        # The running sprint was started before the one it depends on.
        self.sprint("flow-sprint-1")
        self.sprint("flow-sprint-2", "~", depends="flow-sprint-1")
        self.assertIn("- Held: Sprint 1, the running Sprint 2 depends on it",
                      section(self.report(), "Can run in parallel"))
        self.assertEqual(self.commands, [])

    def test_a_dependency_path_across_scopes_holds_a_ready_sprint(self):
        for running, ready, reason in (
            (("core-sprint-1", "flow-sprint-2"), ("flow-sprint-1", "none"), "the running core Sprint 1 depends on it"),
            (("core-sprint-1", "none"), ("flow-sprint-1", "flow-sprint-2"), "depends on the running core Sprint 1"),
        ):
            with self.subTest(reason=reason):
                # A done sprint sits between the two, so the ready one stays ready.
                middle = "core-sprint-1" if running[1] == "none" else ready[0]
                self.sprint("core-sprint-1", "~", depends=running[1])
                self.sprint("flow-sprint-2", "x", depends=middle)
                self.sprint("flow-sprint-1", depends=ready[1])
                self.assertIn("- Held: Sprint 1, {}".format(reason),
                              section(self.report("flow"), "Can run in parallel"))
                self.assertEqual(self.commands, [])

    # ── merged, invalid and empty ──

    def test_a_done_sprint_the_main_checkout_also_has_done_is_merged_despite_a_claim(self):
        for indexed in (False, True):
            with self.subTest(indexed=indexed):
                self.setUp()
                self.sprint("flow-sprint-1", " " if indexed else "x")
                self.sprint("flow-sprint-2", depends="flow-sprint-1")
                if indexed:
                    self.index(index_row("flow-sprint-1", "Done"), index_row("flow-sprint-2"))
                commit_all(self.root)
                self.worktree("wt", "sprint/flow-1")
                claim = {"sprint": "flow-sprint-1.md", "task": "TASK-001", "owner": "o",
                         "claimed_at": T0, "expires_at": T0 + 600}
                with mock.patch.object(backlog, "read_claims", return_value=[claim]):
                    entries = backlog.status(self.root, now=T0)["sprints"]
                    out = self.report()
                done = [e for e in entries if e["sprint"] == "flow-sprint-1"][0]
                self.assertEqual(Path(done["checkout"]).name, "wt")
                self.assertNotIn("not merged yet", out)
                self.assertEqual(self.commands, [["flow-sprint-2"]])

    def test_a_broken_declared_dependency_is_not_reported_as_none(self):
        for depends in ("flow-sprint-9", "Sprint 1", "flow-sprint-1"):
            with self.subTest(depends=depends):
                self.sprint("flow-sprint-1", depends=depends)
                self.assertEqual(section(self.report(), "Dependencies"), ["- Sprint 1: dependencies invalid"])

    def test_a_sprint_with_no_work_left_is_never_suggested(self):
        for marks in (("x",), ()):
            with self.subTest(tasks=len(marks)):
                self.next_task += 20
                write_sprint(self.root, "flow-sprint-1", headed(numbered_tasks(self.next_task, *marks)))
                self.index(index_row("flow-sprint-1"))
                out = self.report()
                self.assertEqual(table_rows(out)[0].split(" | ")[2], "⏳")
                self.assertEqual(self.commands, [])

    def test_a_sprint_with_no_work_left_is_not_in_the_lookahead(self):
        self.sprint("flow-sprint-1", "~")
        self.sprint("flow-sprint-2", "x", depends="flow-sprint-1")
        self.index(index_row("flow-sprint-1", "In progress"), index_row("flow-sprint-2"))
        out = self.report()
        self.assertNotIn("After", "\n".join(section(out, "Can run in parallel")))

    def test_a_file_name_ending_in_a_newline_is_listed_but_never_suggested(self):
        # The suggestion rule itself, on every OS, including those that cannot create such a file.
        entry = {"number": 1, "counts": {"remaining": 1}}
        self.assertTrue(backlog._startable(dict(entry, sprint="flow-sprint-1")))
        self.assertFalse(backlog._startable(dict(entry, sprint="flow-sprint-1\n")))
        try:
            self.sprint("flow-sprint-1\n")
            result, out = backlog.status_report(self.root, now=T0)
        except OSError:
            self.skipTest("the file system refuses a newline in a name")
        self.assertEqual([e["sprint"] for e in result["sprints"]], ["flow-sprint-1\n"])
        self.assertNotIn("/devteam:sprint", out)

    # ── cost ──

    def test_the_graph_is_built_once_and_cut_to_what_each_scope_would_return(self):
        self.sprint("core-sprint-1", "x")
        self.sprint("core-sprint-2", depends="core-sprint-9")
        self.sprint("flow-sprint-1", depends="core-sprint-1")
        self.sprint("flow-sprint-2", depends="flow-sprint-1")
        self.sprint("ui-sprint-1")
        with mock.patch.object(backlog, "sprint_graph", wraps=backlog.sprint_graph) as built:
            backlog.status_report(self.root, now=T0)
        self.assertEqual(built.call_count, 1)

        entries = backlog.status(self.root, now=T0)["sprints"]
        full = backlog._index_graph(backlog.sprint_graph(self.root))

        def shape(graph):
            return dict(graph, nodes={
                stem: {k: v for k, v in node.items() if k not in ("in_scope", "priority", "selected")}
                for stem, node in graph["nodes"].items()
            }, scopes=None)

        for scope in ("core", "flow", "ui"):
            with self.subTest(scope=scope):
                own = backlog._index_graph(backlog.sprint_graph(self.root, scope))
                self.assertEqual(shape(dict(backlog._scope_graph(full, scope, entries), scopes=None)), shape(own))

    def test_the_parallel_set_compares_each_pair_once(self):
        stems = ["flow-sprint-{}".format(n) for n in range(1, 7)]
        for stem in stems:
            self.sprint(stem, runs=", ".join(s for s in stems if s != stem))
        with mock.patch.object(backlog, "_clash", wraps=backlog._clash) as clash:
            self.report()
        self.assertEqual(clash.call_count, 15)
        self.assertEqual(self.commands, [stems])

    # ── contracts ──

    def test_the_report_returns_the_unchanged_status_result(self):
        self.sprint("flow-sprint-1", "x")
        self.sprint("flow-sprint-2", depends="flow-sprint-1")
        for scope in (None, "flow"):
            for provider in providers.ALL_PROVIDERS:
                with self.subTest(scope=scope, provider=provider):
                    self.assertEqual(backlog.status_report(self.root, scope, provider, now=T0)[0],
                                     backlog.status(self.root, scope, now=T0))

    def test_the_text_of_a_bare_result_leaves_the_dependency_sections_out(self):
        self.sprint("flow-sprint-1")
        out = backlog.status_text(backlog.status(self.root, now=T0))
        self.assertIn("| Sprint 1 |", out)
        self.assertNotIn("### Dependencies", out)
        self.assertNotIn("### Can run in parallel", out)

    def test_graph_error_text_is_redacted_and_escaped(self):
        secret = "ghp_" + "a1B2c3D4e5" * 4
        self.sprint("flow-sprint-1")
        real = backlog.sprint_graph

        def hostile(root, scope=None):
            message = "{} [x](u) <b>a|b</b> `rm`\nsecond".format(secret)
            return dict(real(root, scope), errors=[{"code": "c", "sprint": "flow-sprint-1", "message": message}])

        with mock.patch.object(backlog, "sprint_graph", hostile):
            out = self.report()
        self.assertNotIn(secret, out)
        line = section(out, "Can run in parallel")[1]
        for escaped in ("\\[x\\]", "&lt;b\\>", "a\\|b", "'rm'", "second"):
            with self.subTest(escaped=escaped):
                self.assertIn(escaped, line)


def set_preferences(root, **values):
    """Replace the resolved preferences; a bound project's default language is pt-BR."""
    path = Path(root) / ".dev-team-agents" / "resolved" / "preferences.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    if os.path.lexists(str(path)):
        path.unlink()
    path.write_text(json.dumps(values), encoding="utf-8")


#: The whole report of `StatusLanguageTest.rich_fixture`, per language. A catalog added without an
#: entry here fails `test_every_catalog_has_a_full_report`.
FULL_REPORTS = {
    "en": """# Sprints: ✅ 1 done · 🔄 1 in progress · 🚀 5 ready · 🔒 1 waiting · ⏳ 1 pending

Main checkout is on `feat/x`, not `trunk`: a sprint counts as merged when it is done there.

## app

| Sprint | Theme | Status | Tasks | Period | Time spent |
|---|---|---|---|---|---|
| Sprint 1 | — | 🔄 | 1/4 done · 1 blocked | — | — |
| Sprint 2 | — | ✅ | 1/1 | — | — |
| Sprint 3 | — | 🚀 | 0/1 | — | — |
| Sprint 4 | — | 🚀 | 0/1 | — | — |
| Sprint 5 | — | 🔒 | 0/1 | — | — |
| Sprint 6 | — | 🚀 | 0/1 | — | — |
| Sprint 7 | — | 🚀 | 0/1 | — | — |

### Dependencies

- Sprint 1 depends on nothing
- Sprint 3 depends on nothing
- Sprint 4 depends on nothing
- Sprint 5 depends on ✅ Sprint 2 (done, not merged yet)
- Sprint 6 depends on nothing
- Sprint 7 depends on nothing

### Can run in parallel

- Now: Sprint 6, alongside Sprint 1

```
/devteam:sprint app 6
```

- Also ready, not in the same run: Sprint 7
- Held: Sprint 3, conflicts with Sprint 2 (done, not merged yet)
- Held: Sprint 4, no mutual `Runs with` with the running Sprint 1
- After Sprint 1 and Sprint 2 are merged: Sprint 3 + Sprint 5

## bad

| Sprint | Theme | Status | Tasks | Period | Time spent |
|---|---|---|---|---|---|
| Sprint 1 | — | ⏳ | 0/1 | — | — |

### Dependencies

- Sprint 1: dependencies invalid

### Can run in parallel

- No recommendation, the dependency graph has errors:
  - {error}
- Details: `devteam backlog graph bad --json`

## zed

| Sprint | Theme | Status | Tasks | Period | Time spent |
|---|---|---|---|---|---|
| Sprint 1 | — | 🚀 | 0/1 | — | — |

### Dependencies

- Sprint 1 depends on nothing

### Can run in parallel

- Now: Sprint 1, no parallel option now

```
/devteam:sprint zed 1
```

- Also running: app Sprint 1; compatibility between scopes is not checked

## app Sprint 1 now (read from worktree `sprint/app-2`)

- In progress: TASK-002 "Token" · backend-developer · wave A · claimed (10m left)
- Blocked: TASK-003 by TASK-002
- Ready next: TASK-004""",
    "pt": """# Sprints: ✅ 1 concluída · 🔄 1 em andamento · 🚀 5 prontas · 🔒 1 aguardando · ⏳ 1 pendente

O checkout principal está em `feat/x`, não em `trunk`: uma sprint só conta como mesclada quando está concluída nele.

## app

| Sprint | Tema | Status | Tarefas | Período | Tempo gasto |
|---|---|---|---|---|---|
| Sprint 1 | — | 🔄 | 1/4 concluída · 1 bloqueada | — | — |
| Sprint 2 | — | ✅ | 1/1 | — | — |
| Sprint 3 | — | 🚀 | 0/1 | — | — |
| Sprint 4 | — | 🚀 | 0/1 | — | — |
| Sprint 5 | — | 🔒 | 0/1 | — | — |
| Sprint 6 | — | 🚀 | 0/1 | — | — |
| Sprint 7 | — | 🚀 | 0/1 | — | — |

### Dependências

- Sprint 1 não depende de nenhuma outra
- Sprint 3 não depende de nenhuma outra
- Sprint 4 não depende de nenhuma outra
- Sprint 5 depende de ✅ Sprint 2 (concluída, ainda sem merge)
- Sprint 6 não depende de nenhuma outra
- Sprint 7 não depende de nenhuma outra

### Podem rodar em paralelo

- Agora: Sprint 6, em paralelo com Sprint 1

```
/devteam:sprint app 6
```

- Também pronta, fora desta execução: Sprint 7
- Retida: Sprint 3, conflita com a Sprint 2 (concluída, ainda sem merge)
- Retida: Sprint 4, sem `Runs with` mútuo com a Sprint 1, em andamento
- Depois do merge de Sprint 1 e Sprint 2: Sprint 3 + Sprint 5

## bad

| Sprint | Tema | Status | Tarefas | Período | Tempo gasto |
|---|---|---|---|---|---|
| Sprint 1 | — | ⏳ | 0/1 | — | — |

### Dependências

- Sprint 1: dependências inválidas

### Podem rodar em paralelo

- Sem recomendação, o grafo de dependências tem erros:
  - {error}
- Detalhes: `devteam backlog graph bad --json`

## zed

| Sprint | Tema | Status | Tarefas | Período | Tempo gasto |
|---|---|---|---|---|---|
| Sprint 1 | — | 🚀 | 0/1 | — | — |

### Dependências

- Sprint 1 não depende de nenhuma outra

### Podem rodar em paralelo

- Agora: Sprint 1, sem opção de paralelismo no momento

```
/devteam:sprint zed 1
```

- Também em andamento: app Sprint 1; a compatibilidade entre escopos não é verificada

## app Sprint 1 agora (lida da worktree `sprint/app-2`)

- Em andamento: TASK-002 "Token" · backend-developer · onda A · reservada (faltam 10 min)
- Bloqueada: TASK-003 por TASK-002
- Próxima pronta: TASK-004""",
    "es": """# Sprints: ✅ 1 completado · 🔄 1 en curso · 🚀 5 listos · 🔒 1 en espera · ⏳ 1 pendiente

El checkout principal está en `feat/x`, no en `trunk`: un sprint cuenta como fusionado cuando está completado allí.

## app

| Sprint | Tema | Estado | Tareas | Periodo | Tiempo empleado |
|---|---|---|---|---|---|
| Sprint 1 | — | 🔄 | 1/4 completada · 1 bloqueada | — | — |
| Sprint 2 | — | ✅ | 1/1 | — | — |
| Sprint 3 | — | 🚀 | 0/1 | — | — |
| Sprint 4 | — | 🚀 | 0/1 | — | — |
| Sprint 5 | — | 🔒 | 0/1 | — | — |
| Sprint 6 | — | 🚀 | 0/1 | — | — |
| Sprint 7 | — | 🚀 | 0/1 | — | — |

### Dependencias

- Sprint 1 no depende de ningún otro
- Sprint 3 no depende de ningún otro
- Sprint 4 no depende de ningún otro
- Sprint 5 depende de ✅ Sprint 2 (completado, aún sin merge)
- Sprint 6 no depende de ningún otro
- Sprint 7 no depende de ningún otro

### Pueden ejecutarse en paralelo

- Ahora: Sprint 6, en paralelo con Sprint 1

```
/devteam:sprint app 6
```

- También listo, fuera de esta ejecución: Sprint 7
- Retenido: Sprint 3, tiene un conflicto con el Sprint 2 (completado, aún sin merge)
- Retenido: Sprint 4, sin `Runs with` mutuo con el Sprint 1, en curso
- Después del merge de Sprint 1 y Sprint 2: Sprint 3 + Sprint 5

## bad

| Sprint | Tema | Estado | Tareas | Periodo | Tiempo empleado |
|---|---|---|---|---|---|
| Sprint 1 | — | ⏳ | 0/1 | — | — |

### Dependencias

- Sprint 1: dependencias no válidas

### Pueden ejecutarse en paralelo

- Sin recomendación, el grafo de dependencias tiene errores:
  - {error}
- Detalles: `devteam backlog graph bad --json`

## zed

| Sprint | Tema | Estado | Tareas | Periodo | Tiempo empleado |
|---|---|---|---|---|---|
| Sprint 1 | — | 🚀 | 0/1 | — | — |

### Dependencias

- Sprint 1 no depende de ningún otro

### Pueden ejecutarse en paralelo

- Ahora: Sprint 1, sin opción de paralelismo por el momento

```
/devteam:sprint zed 1
```

- También en curso: app Sprint 1; no se comprueba la compatibilidad entre alcances

## app Sprint 1 ahora (leído del worktree `sprint/app-2`)

- En curso: TASK-002 "Token" · backend-developer · ola A · reservada (quedan 10 min)
- Bloqueada: TASK-003 por TASK-002
- Siguiente lista: TASK-004""",
}


class StatusLanguageTest(PlainProjectCase):
    """The status text in the project's ``language``."""

    next_task = 0
    sprint = StatusReportTest.sprint
    report = StatusReportTest.report
    worktree = StatusReportTest.worktree
    git = StatusReportTest.git

    def rich_fixture(self):
        running = (
            "### TASK-001 — a\n**Depends on**: none\n**Status**: [x] s\n\n"
            "### TASK-002 — Token\n**Agent**: backend-developer\n**Wave**: A\n**Depends on**: none\n**Status**: [~] s\n\n"
            "### TASK-003 — c\n**Depends on**: TASK-002\n**Status**: [ ] s\n\n"
            "### TASK-004 — d\n**Depends on**: none\n**Status**: [ ] s\n\n")
        write_sprint(self.root, "app-sprint-1", headed(running, runs="app-sprint-3, app-sprint-6, app-sprint-7"))
        self.next_task = 100
        self.sprint("app-sprint-2", conflicts="app-sprint-3")
        self.sprint("app-sprint-3", conflicts="app-sprint-2", runs="app-sprint-1, app-sprint-5, app-sprint-6")
        self.sprint("app-sprint-4")
        self.sprint("app-sprint-5", depends="app-sprint-2", runs="app-sprint-3")
        self.sprint("app-sprint-6", runs="app-sprint-1, app-sprint-3")
        self.sprint("app-sprint-7", runs="app-sprint-1")
        self.sprint("bad-sprint-1", depends="bad-sprint-9")
        self.sprint("zed-sprint-1")
        commit_all(self.root)
        tree = self.worktree("wt", "sprint/app-2")
        done = (backlog.sprints_dir(tree) / "app-sprint-2.md").read_text(encoding="utf-8").replace("[ ]", "[x]")
        write_sprint(tree, "app-sprint-2", done)
        self.git("branch", "-M", "trunk")
        self.git("checkout", "-q", "-b", "feat/x")
        claim = {"sprint": "app-sprint-1.md", "task": "TASK-002", "owner": "o", "claimed_at": T0, "expires_at": T0 + 600}
        patcher = mock.patch.object(backlog, "read_claims", return_value=[claim])
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_every_catalog_has_a_full_report(self):
        self.assertEqual(set(FULL_REPORTS), set(backlog_text.CATALOGS))

    def test_each_language_in_full(self):
        self.rich_fixture()
        error = backlog._cell(backlog.sprint_graph(self.root)["errors"][0]["message"], 200)
        for language, expected in FULL_REPORTS.items():
            with self.subTest(language=language):
                set_preferences(self.root, language=language, worktree_base_branch="trunk")
                self.assertEqual(self.report(), expected.replace("{error}", error))

    def test_every_heading_has_a_blank_line_on_both_sides(self):
        self.rich_fixture()
        for language in backlog_text.CATALOGS:
            with self.subTest(language=language):
                set_preferences(self.root, language=language)
                lines = self.report().splitlines()
                for i, line in enumerate(lines):
                    if line.startswith("#"):
                        self.assertEqual((lines[i - 1] if i else "", lines[i + 1]), ("", ""), line)

    def test_a_region_tag_picks_its_language(self):
        for value, expected in (("pt", "pt"), ("PT-br", "pt"), ("pt_PT", "pt"), ("es-AR", "es"), ("en-US", "en"),
                                ("fr", "en"), ("", "en"), (None, "en"), (5, "en"), (["pt"], "en"), ({"pt": 1}, "en")):
            with self.subTest(value=value):
                self.assertEqual(backlog_text.language_of(value), expected)

    def test_an_unusable_or_unknown_language_falls_back_to_english(self):
        self.sprint("flow-sprint-1", "x")
        path = self.root / ".dev-team-agents" / "resolved" / "preferences.json"
        english = "# Sprints: ✅ 1 done"
        self.assertEqual(self.report().splitlines()[0], english)
        set_preferences(self.root, language="pt-BR")
        self.assertEqual(self.report().splitlines()[0], "# Sprints: ✅ 1 concluída")

        def linked():
            target = self.tmp / "elsewhere.json"
            target.write_text(json.dumps({"language": "pt-BR"}), encoding="utf-8")
            path.symlink_to(target)

        cases = {
            "unknown": lambda: set_preferences(self.root, language="fr"),
            "no key": lambda: set_preferences(self.root),
            "not a string": lambda: set_preferences(self.root, language=["pt"]),
            "number": lambda: set_preferences(self.root, language=7),
            "malformed": lambda: path.write_text('{"language": "pt-BR"', encoding="utf-8"),
            "not an object": lambda: path.write_text('["pt-BR"]', encoding="utf-8"),
            "deeply nested": lambda: path.write_text("[" * 100000 + "]" * 100000, encoding="utf-8"),
            "symlink": linked,
            "directory": path.mkdir,
            "oversized": lambda: path.write_text('{"language": "pt-BR"}' + " " * backlog.MAX_FILE_BYTES, encoding="utf-8"),
        }
        for name, make in cases.items():
            with self.subTest(case=name):
                if path.is_dir():
                    path.rmdir()
                elif os.path.lexists(str(path)):
                    path.unlink()
                make()
                self.assertEqual(self.report().splitlines()[0], english)

    def test_singular_and_plural(self):
        for number in range(1, 12):
            self.sprint("flow-sprint-{}".format(number), "x")
        self.sprint("flow-sprint-12")
        self.sprint("flow-sprint-13")
        for language, title, earlier in (
            ("en", "✅ 11 done · 🚀 2 ready", "… 1 earlier done sprint (--json lists all)"),
            ("pt", "✅ 11 concluídas · 🚀 2 prontas", "… 1 sprint concluída anterior (--json lista todas)"),
            ("es", "✅ 11 completados · 🚀 2 listos", "… 1 sprint completado anterior (--json los lista todos)"),
        ):
            with self.subTest(language=language):
                set_preferences(self.root, language=language)
                lines = self.report().splitlines()
                self.assertEqual(lines[0], "# Sprints: " + title)
                self.assertIn(earlier, lines)
        for key, values in (("ready_next", {"ids": "x"}), ("task_claim", {"minutes": 1}), ("tasks_blocked", {"count": 2})):
            for language in backlog_text.CATALOGS:
                with self.subTest(key=key, language=language):
                    for number, suffix in ((1, "_one"), (0, "_many"), (2, "_many")):
                        self.assertEqual(backlog_text.plural(language, key, number, **values),
                                         backlog_text.render(language, key + suffix, **values))
        self.assertEqual(backlog_text.plural("pt", "task_claim", 1, minutes=1), " · reservada (falta 1 min)")

    def test_the_scope_and_empty_messages_follow_the_language(self):
        for language, empty, scoped in (
            ("en", "no sprints yet — plan one with /devteam:plan", "no sprints for scope nope"),
            ("pt", "nenhuma sprint ainda — planeje uma com /devteam:plan", "nenhuma sprint no escopo nope"),
            ("es", "todavía no hay sprints — planifica uno con /devteam:plan", "no hay sprints en el alcance nope"),
        ):
            with self.subTest(language=language):
                set_preferences(self.root, language=language)
                self.assertEqual(self.report(), empty)
                self.assertEqual(self.report("nope"), scoped)

    def test_every_catalog_has_the_same_keys_and_placeholders(self):
        def placeholders(template):
            return sorted(field for _, field, _, _ in string.Formatter().parse(template) if field)

        english = backlog_text.CATALOGS["en"]
        for language, catalog in backlog_text.CATALOGS.items():
            with self.subTest(language=language):
                self.assertEqual(set(catalog), set(english))
                for key, template in catalog.items():
                    self.assertEqual(placeholders(template), placeholders(english[key]), key)

    def test_a_hostile_file_name_cannot_reach_the_fenced_command(self):
        self.sprint("flow-sprint-1")
        for name in ("```-sprint-1", "a b`x-sprint-1"):
            self.assertFalse(backlog._startable({"sprint": name, "number": 1, "counts": {"remaining": 1}}), name)
            self.sprint(name)
        out = self.report()
        lines = out.splitlines()
        fences = [i for i, line in enumerate(lines) if line.startswith("```")]
        self.assertEqual([lines[i] for i in fences], ["```", "```"])
        self.assertEqual(lines[fences[0] + 1:fences[1]], ["/devteam:sprint flow 1"])


class StatusProviderCliTest(BoundCase):
    def setUp(self):
        super().setUp()
        set_preferences(self.root, language="en")
        directory = backlog.sprints_dir(self.root)
        (directory / "auth-sprint-1.md").unlink()
        (directory / "sprints.md").unlink()
        for number, other in ((1, 2), (2, 1)):
            write_sprint(self.root, "auth-sprint-{}".format(number),
                         headed(numbered_tasks(number, " "), runs="auth-sprint-{}".format(other)))

    def text(self, *args):
        code, out, err = self.run_cli("backlog", "status", *args, "--path", str(self.root))
        self.assertEqual(code, 0, err)
        return out.replace("\r\n", "\n")  # Windows text mode

    def test_every_provider_has_a_typed_command(self):
        self.assertEqual(set(TYPED_COMMANDS), set(providers.ALL_PROVIDERS))
        self.assertEqual(TYPED_COMMANDS, autopilot.TYPED_PREFIX)

    def test_the_suggested_command_is_typed_the_way_each_provider_expects(self):
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                out = self.text("--provider", provider)
                self.assertIn("\n```\n{}sprint auth 1 auth 2\n```".format(TYPED_COMMANDS[provider]), out)
                self.assertEqual(suggested_stems(self, self.root, out), [["auth-sprint-1", "auth-sprint-2"]])

    def test_without_the_flag_the_command_is_typed_for_claude(self):
        self.assertEqual(self.text(), self.text("--provider", "claude"))

    def test_the_provider_flag_leaves_the_json_unchanged(self):
        plain = json.loads(self.text("--json"))
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                self.assertEqual(json.loads(self.text("--provider", provider, "--json")), plain)

    def test_the_json_is_identical_across_languages(self):
        documents = {}
        for language in backlog_text.CATALOGS:
            set_preferences(self.root, language=language)
            for provider in providers.ALL_PROVIDERS:
                for scope in ((), ("auth",), ("nope",)):
                    with self.subTest(language=language, provider=provider, scope=scope):
                        out = self.text(*scope, "--provider", provider, "--json")
                        self.assertEqual(out, documents.setdefault(scope, out))

    def test_each_language_types_the_command_the_way_each_provider_expects(self):
        for language in backlog_text.CATALOGS:
            set_preferences(self.root, language=language)
            for provider in providers.ALL_PROVIDERS:
                with self.subTest(language=language, provider=provider):
                    out = self.text("--provider", provider)
                    self.assertIn("\n```\n{}sprint auth 1 auth 2\n```".format(TYPED_COMMANDS[provider]), out)

    def test_an_empty_project_names_the_plan_command_of_each_provider(self):
        for path in backlog.sprint_files(self.root):
            path.unlink()
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                self.assertIn("plan one with {}plan".format(TYPED_COMMANDS[provider]), self.text("--provider", provider))


class CliTest(BoundCase):
    def doc(self, *args):
        code, out, err = self.run_cli(*args, "--path", str(self.root), "--json")
        return code, json.loads(out)

    def test_lint_findings_exit_one_and_ready_answers_the_frontier(self):
        code, body = self.doc("backlog", "lint")
        self.assertEqual((code, body["ok"], body["problems"]), (0, True, []))
        write_sprint(self.root, "auth-sprint-2", "### TASK-010 — x\n**Depends on**: TASK-999\n**Status**: [ ] Pending\n")
        code, body = self.doc("backlog", "lint")
        self.assertEqual((code, body["ok"]), (1, False))
        code, body = self.doc("backlog", "ready", "auth-sprint-1")
        self.assertEqual(code, 0)
        self.assertEqual(body["sprints"][0]["ready"], ["TASK-004"])

    def test_a_foreign_live_claim_is_a_conflict_with_the_claims_in_details(self):
        code, first = self.doc("backlog", "claim", "auth-sprint-1", "TASK-004")
        self.assertEqual(code, 0)
        code, body = self.doc("backlog", "claim", "auth-sprint-1", "TASK-004", "--owner", "own-other")
        self.assertEqual(code, 4)
        self.assertEqual(body["details"]["claims"][0]["owner_hint"], backlog.owner_hint(first["owner"]))

    def test_release_through_the_cli(self):
        code, first = self.doc("backlog", "claim", "auth-sprint-1", "TASK-004")
        code, body = self.doc("backlog", "release", "auth-sprint-1", "--owner", first["owner"])
        self.assertEqual((code, body["released"]), (0, ["TASK-004"]))

    def test_prime_reports_inactive_as_an_empty_success(self):
        write_sprint(self.root, index=INDEX.replace("In progress", "Done"))
        code, body = self.doc("backlog", "prime")
        self.assertEqual((code, body["active"], body["sprints"]), (0, False, []))


#: How each provider's post-compaction path reaches backlog-prime.sh. A provider added to
#: ALL_PROVIDERS without an entry here fails `test_every_provider_has_a_case`.
PROVIDER_PATHS = {
    # SessionStart fires again with source=compact; session-start.sh prints the block.
    "claude": ("session-start", {"source": "compact", "hook_event_name": "SessionStart"}),
    # Same event, same source value (Codex hooks docs: SessionStart sources include `compact`).
    "codex": ("session-start", {"source": "compact", "hook_event_name": "SessionStart"}),
    # No SessionStart after a compaction: the plugin runs backlog-prime.sh from
    # `experimental.session.compacting` (tests/js/opencode-plugin.test.mjs pins the wiring).
    "opencode": ("backlog-prime", None),
}


@requires_bash()
class HookTest(BoundCase):
    def run_hook(self, script, payload):
        return subprocess.run(
            ["bash", str(script)], cwd=str(self.root), capture_output=True, text=True,
            input=json.dumps(payload) if payload is not None else "", env=dict(os.environ), timeout=120,
        )

    def test_every_provider_has_a_case(self):
        self.assertEqual(set(PROVIDER_PATHS), set(providers.ALL_PROVIDERS))

    def test_each_provider_gets_the_active_work_after_a_compaction(self):
        for provider in providers.ALL_PROVIDERS:
            kind, payload = PROVIDER_PATHS[provider]
            script = SESSION_START if kind == "session-start" else BACKLOG_PRIME
            with self.subTest(provider=provider):
                result = self.run_hook(script, payload)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn("[DEVTEAM:ACTIVE_WORK]", result.stdout)
                self.assertIn("TASK-002", result.stdout)

    def test_a_resume_primes_too(self):
        result = self.run_hook(SESSION_START, {"source": "resume", "hook_event_name": "SessionStart"})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("[DEVTEAM:ACTIVE_WORK]", result.stdout)

    def test_a_fresh_start_does_not_prime(self):
        result = self.run_hook(SESSION_START, {"source": "startup", "hook_event_name": "SessionStart"})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("[DEVTEAM:ACTIVE_WORK]", result.stdout)

    def test_an_unbound_checkout_is_silent(self):
        plain = make_git_project(self.tmp / "plain")
        write_sprint(plain, index=INDEX)
        result = subprocess.run(["bash", str(BACKLOG_PRIME)], cwd=str(plain), capture_output=True, text=True, timeout=60)
        self.assertEqual((result.returncode, result.stdout), (0, ""))


if __name__ == "__main__":
    unittest.main()
