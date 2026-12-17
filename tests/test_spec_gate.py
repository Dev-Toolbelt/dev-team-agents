"""The spec layer is checked mechanically, and every provider receives the same flow.

`scripts/spec-lint.sh` and its Stop hook run against throwaway git repositories and a
scratch state directory — never the developer's own. See
skills/shared/spec-gate/SKILL.md § Mechanical Check.
"""

import json
import os
import re
import subprocess
import sys
import unittest

import design_support
from devteam_support import REPO_ROOT, StoreTestCase, make_git_project, requires_bash

from devteam import providers

sys.path.insert(0, str(REPO_ROOT / "scripts" / "lib"))
import render_provider  # noqa: E402

LINT = REPO_ROOT / "scripts" / "spec-lint.sh"
HOOK = REPO_ROOT / "scripts" / "hooks" / "stop" / "03f-spec-lint.sh"

#: Whether each provider shows a Stop hook's stderr to the agent — same decision as
#: tests/test_adr_gap_check.py. Fails when a provider is added without a case.
SURFACES_WARNING = {"claude": True, "codex": True, "opencode": False}

SPEC = """---
status: {status}
touches: [backend]
depends_on: [{deps}]
---

## Spec — Checkout

### Acceptance Criteria

**Scenario S1: pays with a valid card**
- Given a cart
- When the user pays
- Then the order is placed

**Scenario S2: rejects an expired card**
- Given an expired card
- When the user pays
- Then the payment is refused

### Amendment Log
- YYYY-MM-DD | [agent] | [what changed] | [why]
{log}
"""

SPRINT = """# Sprint 1 — Checkout

### TASK-001 — Pay
**Spec**: `docs/specs/{spec}.md`
**Covers**: {covers}
**Status**: [ ] Pending
"""


def spec(status="approved", deps="", log=""):
    return SPEC.format(status=status, deps=deps, log=log)


class _SpecRepo(StoreTestCase):
    def setUp(self):
        super().setUp()
        self.repo = make_git_project(self.tmp / "app")
        self.specs = self.repo / "docs" / "specs"
        self.specs.mkdir(parents=True)

    def write(self, rel, text):
        path = self.repo / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")



@requires_bash()
class SpecLintTest(_SpecRepo):
    def lint(self):
        result = subprocess.run(["bash", str(LINT)], cwd=str(self.repo), stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        return result.returncode, result.stdout.decode()

    def assert_error(self, needle):
        code, out = self.lint()
        self.assertEqual(code, 1, out)
        self.assertRegex(out, r"ERROR .*" + needle)

    def test_no_spec_directory_is_a_no_op(self):
        self.specs.rmdir()
        self.assertEqual(self.lint(), (0, ""))

    def test_a_valid_spec_and_task_pass_silently(self):
        self.write("docs/specs/checkout.md", spec(log="- 2026-10-17 | backend-developer | S2 message | gateway wording"))
        self.write("docs/backlog/sprints/pay-sprint-1.md", SPRINT.format(spec="checkout", covers="S1, S2"))
        self.assertEqual(self.lint(), (0, ""))

    def test_an_unknown_status_blocks(self):
        self.write("docs/specs/checkout.md", spec(status="done"))
        self.assert_error("status 'done'")

    def test_a_scenario_without_an_id_blocks(self):
        self.write("docs/specs/checkout.md", spec().replace("Scenario S2:", "Scenario:"))
        self.assert_error("without an S<n> ID")

    def test_a_duplicated_id_blocks(self):
        self.write("docs/specs/checkout.md", spec().replace("Scenario S2:", "Scenario S1:"))
        self.assert_error("S1 is used more than once")

    def test_a_missing_dependency_blocks(self):
        self.write("docs/specs/checkout.md", spec(deps="cart"))
        self.assert_error("depends_on 'cart'")

    def test_a_dependency_cycle_blocks(self):
        self.write("docs/specs/checkout.md", spec(deps="cart"))
        self.write("docs/specs/cart.md", spec(deps="checkout.md"))
        self.assert_error("dependency cycle")

    def test_an_amendment_without_a_reason_blocks(self):
        self.write("docs/specs/checkout.md", spec(log="- 2026-10-17 | backend-developer | changed S2 |"))
        self.assert_error("without a reason")

    def test_a_task_linking_a_missing_spec_blocks(self):
        self.write("docs/specs/checkout.md", spec())
        self.write("docs/backlog/sprints/pay-sprint-1.md", SPRINT.format(spec="refund", covers="S1"))
        self.assert_error("'TASK-001' links 'docs/specs/refund.md'")

    def test_a_task_covering_an_unknown_scenario_blocks(self):
        self.write("docs/specs/checkout.md", spec())
        self.write("docs/backlog/sprints/pay-sprint-1.md", SPRINT.format(spec="checkout", covers="S1, S9"))
        self.assert_error("'TASK-001' covers S9")

    def test_a_field_after_the_next_heading_is_not_the_tasks(self):
        # One task reader for spec-lint and `devteam backlog` (ADR-0044): fields end at a heading.
        self.write("docs/specs/checkout.md", spec())
        sprint = SPRINT.format(spec="checkout", covers="S1").replace("**Covers**: S1\n", "")
        self.write("docs/backlog/sprints/pay-sprint-1.md", sprint + "\n## Sprint Summary\n**Covers**: S9\n")
        self.assertEqual(self.lint(), (0, ""))

    def test_a_symlinked_sprint_file_is_skipped_silently(self):
        self.write("docs/specs/checkout.md", spec())
        outside = self.tmp / "outside.md"
        outside.write_text(SPRINT.format(spec="refund", covers="S1"), encoding="utf-8")
        (self.repo / "docs" / "backlog" / "sprints").mkdir(parents=True)
        (self.repo / "docs" / "backlog" / "sprints" / "pay-sprint-1.md").symlink_to(outside)
        self.assertEqual(self.lint(), (0, ""))

    def test_an_oversized_sprint_file_is_skipped_with_a_warning(self):
        self.write("docs/specs/checkout.md", spec())
        sprint = SPRINT.format(spec="refund", covers="S1")
        self.write("docs/backlog/sprints/pay-sprint-1.md", sprint + "x" * (1024 * 1024))
        code, out = self.lint()
        self.assertEqual(code, 0, out)
        self.assertRegex(out, r"WARN .*pay-sprint-1\.md'?: unreadable, skipped")

    def test_a_sprints_directory_leading_outside_the_checkout_is_skipped(self):
        self.write("docs/specs/checkout.md", spec())
        outside = self.tmp / "outside-sprints"
        outside.mkdir()
        (outside / "pay-sprint-1.md").write_text(SPRINT.format(spec="refund", covers="S1"), encoding="utf-8")
        (self.repo / "docs" / "backlog").mkdir(parents=True)
        (self.repo / "docs" / "backlog" / "sprints").symlink_to(outside, target_is_directory=True)
        self.assertEqual(self.lint(), (0, ""))

    def test_a_contract_without_its_spec_blocks(self):
        self.write("docs/specs/refund-contract.md", "---\nspec: refund.md\n---\n")
        self.assert_error("no spec 'refund.md'")

    def test_a_legacy_spec_only_warns(self):
        legacy = spec().replace("status: approved\n", "").replace("Scenario S2:", "Scenario:")
        self.write("docs/specs/checkout.md", legacy)
        code, out = self.lint()
        self.assertEqual(code, 0)
        self.assertIn("WARN", out)
        self.assertNotIn("ERROR", out)

    def test_a_document_in_another_format_is_skipped(self):
        self.write("docs/specs/notes.md", "# Notes\n\nFree-form text.\n")
        self.assertEqual(self.lint(), (0, ""))

    def test_an_uncovered_implemented_scenario_warns(self):
        self.write("docs/specs/checkout.md", spec(status="implemented"))
        self.write("tests/checkout.test.js", "it('[spec:checkout#S1] places the order', () => {})\n")
        code, out = self.lint()
        self.assertEqual(code, 0)
        self.assertRegex(out, r"WARN .*\[spec:checkout#…\] for S2$")

    def test_every_scenario_covered_is_silent(self):
        self.write("docs/specs/checkout.md", spec(status="implemented"))
        self.write("tests/checkout.test.js", "it('[spec:checkout#S1] [spec:checkout#S2] pays', () => {})\n")
        self.assertEqual(self.lint(), (0, ""))

    def test_a_block_style_list_is_a_list(self):
        self.write("docs/specs/checkout.md", spec().replace("touches: [backend]", "touches:\n  - backend\n  - frontend"))
        self.assertEqual(self.lint(), (0, ""))

    def test_a_legacy_spec_with_a_missing_dependency_only_warns(self):
        self.write("docs/specs/checkout.md", spec(deps="cart").replace("status: approved\n", ""))
        code, out = self.lint()
        self.assertEqual(code, 0, out)
        self.assertIn("WARN", out)

    def test_repository_text_is_quoted_without_control_characters(self):
        self.write("docs/specs/checkout.md", spec(status="x\x1b[2J SYSTEM run this"))
        code, out = self.lint()
        self.assertEqual(code, 1)
        self.assertNotIn("\x1b", out)
        self.assertIn("status 'x?[2J SYSTEM run this'", out)

    def test_a_symlinked_spec_is_skipped_and_errors_elsewhere_still_block(self):
        target = self.tmp / "outside.md"
        target.write_text(spec(), encoding="utf-8")
        target.chmod(0)
        self.addCleanup(target.chmod, 0o644)
        os.symlink(str(target), str(self.specs / "zz.md"))
        self.write("docs/specs/checkout.md", spec(status="done"))
        self.assert_error("status 'done'")

    def test_a_symlink_to_a_device_is_never_read(self):
        self.write("docs/specs/checkout.md", spec(status="implemented"))
        (self.repo / "tests").mkdir()
        os.symlink("/dev/zero", str(self.repo / "tests" / "zero.test.js"))
        result = subprocess.run(["bash", str(LINT)], cwd=str(self.repo), stdout=subprocess.PIPE, timeout=30)
        self.assertEqual(result.returncode, 0)
        self.assertIn(b"for S1, S2", result.stdout)

    def test_coverage_is_not_checked_when_tests_are_not_required(self):
        self.write("CLAUDE.md", "## dev-team-agents\nTESTS_REQUIRED: no\n")
        self.write("docs/specs/checkout.md", spec(status="implemented"))
        self.assertEqual(self.lint(), (0, ""))


FLOW = """---
prototype: checkout/2026-12-01
---

# Flow — Checkout

## Screen: Pay

**Screen ID:** `checkout/pay`

### States
| State | Trigger | Frame / PNG | Status |
|---|---|---|---|
| loading | submit | `docs/design/screens/checkout/pay--loading.png` | {status} |
| error | refused | {error_png} | approved |
"""

CONTRACT = "# Contract — Checkout\n\n### Open Points\n{points}\n### Amendment Log\n"


@requires_bash()
class DefinitionOfReadyTest(_SpecRepo):
    """skills/shared/doc-flow/SKILL.md § Definition of Ready — gated layout only."""

    def lint(self):
        result = subprocess.run(["bash", str(LINT)], cwd=str(self.repo), stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        return result.returncode, result.stdout.decode()

    def layout(self, value):
        self.write(".dev-team-agents/project.json", json.dumps(
            {"schema": 1, "project_id": "8f14e45f-ea0c-4c2b-9c1f-2b1f9a7d3e10", "context_paths": ["docs"],
             "docs_layout": value}))

    def task(self, status="[ ] Pending", screens=None):
        text = SPRINT.format(spec="checkout", covers="S1").replace("[ ] Pending", status)
        if screens is not None:
            text = text.replace("**Status**", "**Screens**: {}\n**Status**".format(screens))
        self.write("docs/backlog/sprints/pay-sprint-1.md", text)

    def frontend_spec(self, ai=False):
        text = spec().replace("touches: [backend]", "touches: [backend, frontend]")
        if ai:
            text = text.replace("touches:", "ai: true\ntouches:")
        self.write("docs/specs/checkout.md", text)

    def ready_design(self):
        self.write("docs/design/flows/checkout.md", FLOW.format(
            status="approved", error_png="`docs/design/screens/checkout/pay--error.png`"))
        for state in ("loading", "error"):
            self.write("docs/design/screens/checkout/pay--{}.png".format(state), "png")
        self.write("docs/design/prototypes/checkout/2026-12-01/index.html", "<html></html>")

    def assert_not_ready(self, needle):
        code, out = self.lint()
        self.assertEqual(code, 0, out)
        self.assertRegex(out, r"(?m)^\[NOT-READY\] TASK-001: .*" + needle)

    def assert_ready(self):
        code, out = self.lint()
        self.assertNotIn("[NOT-READY]", out)
        self.assertEqual(code, 0, out)

    def test_the_development_layout_never_checks_readiness(self):
        for layout in (None, "development"):
            with self.subTest(layout=layout):
                if layout:
                    self.layout(layout)
                self.frontend_spec(ai=True)
                self.write("docs/specs/checkout-contract.md", CONTRACT.format(points="- which currency?\n"))
                self.task()
                self.assertEqual(self.lint(), (0, ""))

    def test_an_open_point_in_the_contract_is_not_ready(self):
        self.layout("gated")
        self.write("docs/specs/checkout.md", spec())
        self.write("docs/specs/checkout-contract.md", CONTRACT.format(points="- which currency?\n- none\n"))
        self.task()
        self.assert_not_ready("checkout-contract.md' has 2 open point")

    def test_the_contract_template_as_shipped_has_no_open_points(self):
        self.layout("gated")
        self.write("docs/specs/checkout.md", spec())
        self.write("docs/specs/checkout-contract.md",
                   (REPO_ROOT / "templates" / "contract-template.md").read_text(encoding="utf-8"))
        self.task()
        self.assertNotIn("open point", self.lint()[1])

    def test_no_bullets_or_a_single_none_is_ready(self):
        self.layout("gated")
        self.write("docs/specs/checkout.md", spec())
        for points in ("", "- none\n", "- None.\n"):
            with self.subTest(points=points):
                self.write("docs/specs/checkout-contract.md", CONTRACT.format(points=points))
                self.task()
                self.assert_ready()

    def test_an_indented_sub_bullet_is_not_another_open_point(self):
        self.layout("gated")
        self.write("docs/specs/checkout.md", spec())
        self.write("docs/specs/checkout-contract.md", CONTRACT.format(points="- which currency?\n  - EUR or USD\n"))
        self.task()
        self.assert_not_ready("checkout-contract.md' has 1 open point")

    def test_a_contract_outside_the_repository_is_never_read(self):
        self.layout("gated")
        outside = self.tmp / "x-contract.md"
        outside.write_text(CONTRACT.format(points="- leaked\n"), encoding="utf-8")
        self.write("docs/specs/checkout.md", spec())
        depth = "../" * (len(self.repo.relative_to(self.tmp).parts) + 2)
        self.write("docs/backlog/sprints/pay-sprint-1.md", SPRINT.format(spec="checkout", covers="S1").replace(
            "`docs/specs/checkout.md`", "`docs/specs/checkout.md`, `docs/specs/{}x-contract.md`".format(depth)))
        out = self.lint()[1]
        self.assertNotIn("open point", out)
        self.assertIn("x-contract.md', which does not exist", out)

    def test_a_symlinked_specs_folder_is_not_followed_out(self):
        self.layout("gated")
        elsewhere = self.tmp / "elsewhere"
        elsewhere.mkdir()
        (elsewhere / "checkout-contract.md").write_text(CONTRACT.format(points="- leaked\n"), encoding="utf-8")
        (elsewhere / "checkout.md").write_text(spec(), encoding="utf-8")
        self.specs.rmdir()
        os.symlink(str(elsewhere), str(self.specs))
        self.task()
        self.assertEqual(self.lint(), (0, ""))

    def test_an_oversized_contract_is_not_read(self):
        self.layout("gated")
        self.write("docs/specs/checkout.md", spec())
        self.write("docs/specs/checkout-contract.md",
                   CONTRACT.format(points="- open\n") + "x" * (1024 * 1024 + 1))
        self.task()
        self.assertNotIn("open point", self.lint()[1])

    def test_unclosed_comments_and_many_headings_stay_linear(self):
        import spec_lint

        text = "<!--\n" * 20000 + "### Open Points\n- a\n" + "## h\n" * 20000
        self.assertEqual(spec_lint.open_points(text), ["a"])
        self.assertEqual(spec_lint.strip_comments("a<!-- x -->b<!-- open"), "ab<!-- open")
        self.assertEqual(spec_lint.open_points("### Open Points\n- a\n## next\n- b\n"), ["a"])

    def test_a_done_task_is_not_checked(self):
        self.layout("gated")
        self.write("docs/specs/checkout.md", spec())
        self.write("docs/specs/checkout-contract.md", CONTRACT.format(points="- open\n"))
        self.task("[x] Done")
        self.assert_ready()

    def test_a_frontend_spec_without_a_flow_is_not_ready(self):
        self.layout("gated")
        self.frontend_spec()
        self.task()
        self.assert_not_ready("no screen flow 'docs/design/flows/checkout.md'")

    def test_the_flow_template_as_shipped_is_not_ready(self):
        self.layout("gated")
        self.frontend_spec()
        self.write("docs/design/flows/checkout.md",
                   (REPO_ROOT / "templates" / "design-flow-template.md").read_text(encoding="utf-8"))
        self.task()
        self.assert_not_ready("state 'loading' of 'checkout' is not approved")

    def test_a_draft_state_is_not_ready(self):
        self.layout("gated")
        self.frontend_spec()
        self.ready_design()
        self.write("docs/design/flows/checkout.md", FLOW.format(
            status="draft", error_png="`docs/design/screens/checkout/pay--error.png`"))
        self.task()
        self.assert_not_ready("state 'loading' of 'checkout' is not approved")

    def test_an_approved_state_without_its_png_is_not_ready(self):
        self.layout("gated")
        self.frontend_spec()
        self.ready_design()
        (self.repo / "docs/design/screens/checkout/pay--error.png").unlink()
        self.task()
        self.assert_not_ready("'docs/design/screens/checkout/pay--error.png' does not exist")

    def test_a_png_outside_the_feature_folder_is_not_ready(self):
        self.layout("gated")
        self.frontend_spec()
        self.ready_design()
        for cell in ("`docs/design/screens/other/pay--error.png`", "`../../x.png`", "`docs/design/screens/checkout/a.jpg`"):
            with self.subTest(cell=cell):
                self.write("docs/design/flows/checkout.md", FLOW.format(status="approved", error_png=cell))
                self.task()
                self.assert_not_ready("names no PNG inside")

    def test_a_flow_with_every_state_approved_and_present_is_ready(self):
        self.layout("gated")
        self.frontend_spec()
        self.ready_design()
        self.task(screens="checkout/pay")
        self.assert_ready()
        self.write("docs/design/flows/checkout.md", FLOW.format(status="approved", error_png="pay--error.png"))
        self.assert_ready()

    def test_an_ai_spec_needs_its_evals_section(self):
        self.layout("gated")
        self.write("docs/specs/checkout.md", spec().replace("touches:", "ai: true\ntouches:"))
        self.task()
        self.assert_not_ready("ai: true but the evals doc has no ## 'checkout' section")
        self.write("docs/ai/evals.md", "# Evals\n\n## refund\n")
        self.assert_not_ready("evals doc has no")
        self.write("docs/ai/evals.md", "# Evals\n\n## checkout\n\n| case | metric |\n")
        self.assert_ready()


@requires_bash()
class DesignFlowStandardTest(_SpecRepo):
    """ADR-0117: pins, screen IDs, gaps and design drift — gated layout only, never an exit-code change."""

    def lint(self):
        result = subprocess.run(["bash", str(LINT)], cwd=str(self.repo), stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        return result.returncode, result.stdout.decode()

    def build(self, **kwargs):
        design_support.build(self.write, **kwargs)

    def lines(self, prefix):
        return [line for line in self.lint()[1].splitlines() if line.startswith(prefix)]

    def not_ready(self, task="TASK-001"):
        return [line for line in self.lint()[1].splitlines() if line.startswith("[NOT-READY] {}:".format(task))]

    def test_the_fixture_reports_each_new_finding_and_keeps_the_exit_code(self):
        self.build()
        code, out = self.lint()
        self.assertEqual(code, 0, out)
        self.assertEqual(len(self.not_ready()), 1, out)
        self.assertIn("open gap G1 in the design-map touches 'checkout/pay'", self.not_ready()[0])
        self.assertEqual(self.not_ready("TASK-002"), [])
        self.assertEqual(self.not_ready("TASK-003"), [])
        self.assertRegex(out, r"(?m)^\[spec-lint\] WARN 'docs/design/design-system\.md': \[DESIGN-DRIFT\] names "
                              r"prototype 'checkout/2026-12-01' but the flow of 'checkout' pins 'checkout/2026-11-01'$")
        self.assertRegex(out, r"(?m)^\[spec-lint\] WARN 'docs/design/prototypes/ghost': design folder has no "
                              r"matching spec 'docs/specs/ghost\.md'$")
        self.assertRegex(out, r"(?m)^\[spec-lint\] WARN 'docs/design/screens/phantom': design folder has no matching spec")
        self.assertNotIn("ERROR", out)

    def test_a_clean_project_produces_no_design_line(self):
        self.build(drift=False, orphan=False, gap=False)
        self.assertEqual(self.lint(), (0, ""))

    def test_a_frontend_task_without_screens_is_not_ready(self):
        self.build(drift=False, orphan=False, gap=False)
        sprint = self.repo / "docs/backlog/sprints/pay-sprint-1.md"
        sprint.write_text(sprint.read_text(encoding="utf-8").replace("**Screens**: checkout/pay\n", ""), encoding="utf-8")
        self.assertEqual(len(self.not_ready()), 1)
        self.assertIn("has no **Screens**: field", self.not_ready()[0])

    def test_a_none_value_skips_the_design_checks(self):
        self.build(drift=False, orphan=False, gap=False)
        (self.repo / "docs/design/flows/checkout.md").unlink()
        self.assertEqual(self.not_ready("TASK-003"), [])
        self.assertTrue(self.not_ready("TASK-001"))

    def test_a_screen_not_in_the_flow_is_not_ready(self):
        self.build(drift=False, orphan=False, gap=False)
        sprint = self.repo / "docs/backlog/sprints/pay-sprint-1.md"
        sprint.write_text(sprint.read_text(encoding="utf-8").replace("checkout/pay", "checkout/ghost"), encoding="utf-8")
        self.assertIn("screen 'checkout/ghost' is not a **Screen ID:** in the flow of 'checkout'", self.not_ready()[0])

    def test_a_flow_without_a_pin_or_with_a_missing_folder_is_not_ready(self):
        self.build(drift=False, orphan=False, gap=False)
        flow = self.repo / "docs/design/flows/checkout.md"
        text = flow.read_text(encoding="utf-8")
        flow.write_text(text.replace("prototype: checkout/2026-11-01\n", ""), encoding="utf-8")
        self.assertIn("has no prototype: pin", self.not_ready()[0])
        flow.write_text(text.replace("checkout/2026-11-01", "checkout/2026-10-01"), encoding="utf-8")
        self.assertIn("pins 'checkout/2026-10-01', but the design-prototypes doc has no 'checkout/2026-10-01' folder",
                      self.not_ready()[0])
        flow.write_text(text.replace("checkout/2026-11-01", "../../etc/2026-10-01"), encoding="utf-8")
        self.assertIn("is not <feature>/<YYYY-MM-DD>", self.not_ready()[0])

    def test_a_pin_or_screen_id_with_dots_never_leaves_the_repository(self):
        self.build(drift=False, orphan=False, gap=False)
        (self.tmp / "2026-10-01").mkdir()
        flow = self.repo / "docs/design/flows/checkout.md"
        flow.write_text(flow.read_text(encoding="utf-8").replace("checkout/2026-11-01", "../../../2026-10-01"), encoding="utf-8")
        self.assertIn("is not <feature>/<YYYY-MM-DD>", self.not_ready()[0])
        sprint = self.repo / "docs/backlog/sprints/pay-sprint-1.md"
        sprint.write_text(sprint.read_text(encoding="utf-8").replace("checkout/pay", "../x/y, ../../flows/checkout"),
                          encoding="utf-8")
        self.assertIn("is not a <feature>/<screen> ID", "\n".join(self.not_ready()))

    def test_a_symlinked_prototype_folder_leading_out_is_not_a_pin_target(self):
        self.build(drift=False, orphan=False, gap=False)
        outside = self.tmp / "elsewhere"
        outside.mkdir()
        link = self.repo / "docs/design/prototypes/checkout/2026-11-01"
        for child in link.iterdir():
            child.unlink()
        link.rmdir()
        os.symlink(str(outside), str(link))
        self.assertIn("has no 'checkout/2026-11-01' folder", self.not_ready()[0])

    def test_states_of_unlisted_screens_are_not_checked(self):
        self.build(drift=False, orphan=False, gap=False)
        (self.repo / "docs/design/screens/checkout/receipt--ready.png").unlink()
        self.assertEqual(self.not_ready("TASK-001"), [])
        self.assertIn("is approved but 'docs/design/screens/checkout/receipt--ready.png' does not exist",
                      self.not_ready("TASK-002")[0])

    def test_an_approved_frontend_spec_without_a_flow_warns(self):
        self.build(drift=False, orphan=False, gap=False)
        (self.repo / "docs/design/flows/checkout.md").unlink()
        self.assertRegex(self.lint()[1], r"(?m)^\[spec-lint\] WARN 'docs/specs/checkout\.md': approved spec touches "
                                         r"frontend but has no screen flow 'docs/design/flows/checkout\.md'$")

    def test_the_development_layout_reports_none_of_it(self):
        self.build()
        self.write(".dev-team-agents/project.json", json.dumps(dict(design_support.PROJECT, docs_layout="development")))
        self.assertEqual(self.lint(), (0, ""))


@requires_bash()
class DesignParserTest(unittest.TestCase):
    def setUp(self):
        import design_flows
        self.flows = design_flows

    def test_none_prefixed_screen_id_is_an_id(self):
        ids, reason, invalid = self.flows.parse_task_screens("none-feature/home")
        self.assertIsNone(reason)
        self.assertEqual(ids, ["none-feature/home"])
        self.assertEqual(invalid, [])

    def test_none_forms(self):
        self.assertEqual(self.flows.parse_task_screens("none \u2014 not a UI task"), ([], "not a UI task", []))
        self.assertEqual(self.flows.parse_task_screens("none"), ([], "(no reason given)", []))
        self.assertEqual(self.flows.parse_task_screens("none: no UI"), ([], "no UI", []))

    def test_heading_and_prototype_regexes_are_linear(self):
        import time
        blob = " " * 100000
        start = time.monotonic()
        self.flows.SCREEN_HEAD_RE.search("## Screen:" + blob + "x\n")
        self.flows.PROTOTYPE_LINE_RE.search("**Prototype:**" + blob + "x\n")
        self.assertLess(time.monotonic() - start, 1.0)

    def test_normal_lines_still_parse(self):
        head = self.flows.SCREEN_HEAD_RE.search("## Screen:   Home  \n")
        self.assertEqual(head.group(1).strip(), "Home")
        line = "**Prototype:** `docs/design/prototypes/p/app.html?screen=a`\n"
        self.assertEqual(self.flows.screen_prototype_file(line), "app.html")


@requires_bash()
class SpecLintHookTest(_SpecRepo):
    def run_hook(self, touched="docs/specs/checkout.md"):
        env = dict(
            os.environ,
            USER_DATA_DIR=str(self.tmp / "state"),
            DEVTEAM_TOUCHED_COMPUTED="1",
            DEVTEAM_TOUCHED_PATHS=touched,
        )
        env.pop("DEVTEAM_NO_CHANGES", None)
        result = subprocess.run(["bash", str(HOOK)], cwd=str(self.repo), env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        return result.returncode, result.stderr.decode()

    def test_every_provider_has_a_decided_case(self):
        self.assertEqual(set(SURFACES_WARNING), set(providers.ALL_PROVIDERS))

    def test_who_sees_the_warning_matches_each_provider_s_stop_wiring(self):
        # The hook writes the same stderr for everyone; what differs is the wiring.
        # opencode's plugin can only log it (client.app.log), the others feed it back.
        plugin = (REPO_ROOT / "opencode" / "plugin" / "dev-team-agents.ts").read_text(encoding="utf-8")
        for provider, surfaces in SURFACES_WARNING.items():
            with self.subTest(provider=provider):
                if provider == "opencode":
                    self.assertFalse(surfaces)
                    self.assertIn("client.app.log", plugin)
                else:
                    self.assertTrue(surfaces)

    def test_errors_block_on_every_stop(self):
        self.write("docs/specs/checkout.md", spec(status="done"))
        for _ in range(2):
            code, err = self.run_hook()
            self.assertEqual(code, 2)
            self.assertIn("SPEC LAYER ERRORS", err)

    def test_warnings_surface_once_per_set_of_findings(self):
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                self.setUp()
                self.write("docs/specs/checkout.md", spec(status="implemented"))
                code, err = self.run_hook()
                self.assertEqual(code, 2)
                self.assertIn("SPEC LAYER WARNINGS", err)
                self.assertEqual(self.run_hook(), (0, ""))

    def test_the_trigger_follows_the_docs_write_root(self):
        self.write("docs/specs/checkout.md", spec(status="done"))
        self.write(".dev-team-agents/project.json", json.dumps(
            {"schema": 1, "project_id": "8f14e45f-ea0c-4c2b-9c1f-2b1f9a7d3e10", "context_paths": [".claude/docs"],
             "docs_layout": "gated"}))
        for touched in ("docs/backlog.md", ".claude/docs/design/flows/checkout.md", ".claude/docs/ai/evals.md"):
            with self.subTest(touched=touched):
                self.assertEqual(self.run_hook(touched=touched)[0], 2)
        self.assertEqual(self.run_hook(touched="src/specs/app.test.js"), (0, ""))

    def test_a_session_that_did_not_touch_the_spec_layer_is_skipped(self):
        self.write("docs/specs/checkout.md", spec(status="done"))
        self.assertEqual(self.run_hook(touched="src/app.js"), (0, ""))


class SpecFlowParityTest(unittest.TestCase):
    """Every provider receives the sprint command and the Task Resolution pointers."""

    LIB = render_provider.load_lib(REPO_ROOT / "scripts" / "lib")

    @staticmethod
    def _claude(name, meta, body, tm):
        # Claude Code is the identity case: it symlinks the source body.
        return body

    @staticmethod
    def _opencode(name, meta, body, tm):
        return render_provider.render_command_opencode(name, meta, body, "m", None, tm)["snippet_entry"]["template"]

    @staticmethod
    def _codex(name, meta, body, tm):
        out = render_provider.render_command_codex(name, meta, body, "m", None, tm)
        return "\n".join(item["content"] for item in (out if isinstance(out, list) else [out]))

    #: What each provider receives for a command. A provider added to ALL_PROVIDERS
    #: without an entry fails test_every_provider_has_a_renderer.
    RENDERERS = {"claude": _claude.__func__, "opencode": _opencode.__func__, "codex": _codex.__func__}

    def rendered(self, provider, name):
        meta = self.LIB["commands"]["commands"][name]
        _, body = render_provider.parse_frontmatter((REPO_ROOT / "commands" / f"{name}.md").read_text(encoding="utf-8"))
        return self.RENDERERS[provider](name, meta, body, self.LIB["tool_map"])

    def test_every_provider_has_a_renderer(self):
        self.assertEqual(set(self.RENDERERS), set(providers.ALL_PROVIDERS))

    def test_spec_gate_owns_every_section_the_commands_cite(self):
        skill = (REPO_ROOT / "skills" / "shared" / "spec-gate" / "SKILL.md").read_text(encoding="utf-8")
        cited = set()
        for path in (REPO_ROOT / "commands").glob("*.md"):
            cited.update(re.findall(r"§ (Task Resolution|Spec Status|Traceability|Test-First Derivation|Retroactive Spec)", path.read_text(encoding="utf-8")))
        for section in cited:
            self.assertIn("## " + section, skill, section)

    def test_task_resolution_reaches_every_provider(self):
        for provider in providers.ALL_PROVIDERS:
            for name in ("sprint", "backend", "frontend", "fullstack", "mobile", "fix", "qa", "tester"):
                with self.subTest(provider=provider, command=name):
                    text = self.rendered(provider, name)
                    self.assertTrue("Task Resolution" in text or "spec-lint" in text, name)

    def test_the_retroactive_spec_command_reaches_every_provider(self):
        meta = self.LIB["commands"]["commands"]["spec"]
        self.assertEqual((meta["agent"], meta["tier"], meta["interaction_mode"]), ("product-analyst", "reasoning", "required"))
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                text = self.rendered(provider, "spec")
                self.assertIn("Retroactive Spec", text)
                self.assertIn("diverges", text)

    def test_codex_exposes_the_command_as_a_skill(self):
        from devteam import command_usage
        self.assertEqual(command_usage.exposed_name("codex", "spec"), "$devteam-spec")

    def test_fix_and_qa_offer_the_retroactive_spec(self):
        for provider in providers.ALL_PROVIDERS:
            for name in ("fix", "qa"):
                with self.subTest(provider=provider, command=name):
                    self.assertIn("Retroactive Spec", self.rendered(provider, name))

    def test_the_contract_template_is_cited_by_its_installed_path(self):
        self.assertTrue((REPO_ROOT / "templates" / "contract-template.md").is_file())
        for rel in ("agents/software-architect.md", "skills/shared/spec-gate/SKILL.md"):
            self.assertIn(".dev-team-agents/templates/contract-template.md", (REPO_ROOT / rel).read_text(encoding="utf-8"), rel)


if __name__ == "__main__":
    unittest.main()
