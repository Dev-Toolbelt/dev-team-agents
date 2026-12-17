"""`devteam design slice` — a gated task's design slice, derived read-only (ADR-0117)."""

from __future__ import annotations

import json
import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import design_support  # noqa: E402
from devteam_support import StoreTestCase, make_git_project  # noqa: E402

from devteam import auth_gate, compat  # noqa: E402


class DesignSliceTest(StoreTestCase):
    def setUp(self):
        super().setUp()
        self.repo = make_git_project(self.tmp / "app")

    def write(self, rel, text):
        path = self.repo / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def build(self, **kwargs):
        design_support.build(self.write, **kwargs)

    def slice(self, task, *extra):
        code, out, err = self.run_cli("design", "slice", task, "--path", str(self.repo), "--json", *extra)
        return code, json.loads(out)

    def snapshot(self):
        found = {}
        for base, _dirs, names in os.walk(str(self.repo)):
            if ".git" in Path(base).parts:
                continue
            for name in names:
                path = os.path.join(base, name)
                found[path] = (os.path.getmtime(path), Path(path).read_bytes())
        return found

    def test_the_json_shape_of_a_slice(self):
        self.build()
        code, body = self.slice("TASK-001")
        self.assertEqual(code, 0, body)
        self.assertEqual(
            set(body), {"ok", "task", "sprint", "applicable", "reason", "spec", "flow", "pin", "screens", "gaps", "problems"})
        self.assertEqual((body["task"], body["sprint"], body["spec"], body["applicable"]),
                         ("TASK-001", "pay-sprint-1", "checkout", True))
        self.assertEqual((body["flow"], body["pin"]), ("docs/design/flows/checkout.md", "checkout/2026-11-01"))
        screen = body["screens"][0]
        self.assertEqual(set(screen), {"id", "name", "flow", "pin", "section", "states", "components"})
        self.assertEqual((screen["id"], screen["name"], screen["pin"]), ("checkout/pay", "Pay", "checkout/2026-11-01"))
        self.assertEqual(screen["components"], ["Button", "TextField"])
        flow_lines = (self.repo / "docs/design/flows/checkout.md").read_text(encoding="utf-8").splitlines()
        start, end = screen["section"]["start"], screen["section"]["end"]
        self.assertEqual(screen["section"]["heading"], "## Screen: Pay")
        self.assertEqual(flow_lines[start - 1], "## Screen: Pay")
        self.assertTrue(flow_lines[end - 1].strip())
        self.assertTrue(flow_lines[end].strip() == "" and flow_lines[end + 1].startswith("## Screen: Receipt"))
        self.assertEqual(screen["states"][0], {
            "state": "loading", "png": "docs/design/screens/checkout/pay--loading.png", "png_exists": True,
            "status": "approved",
            "prototype_url": "design-prototypes/checkout/2026-11-01/checkout.html?screen=pay&state=loading"})
        self.assertEqual([s["state"] for s in screen["states"]], ["loading", "error"])
        self.assertEqual(body["gaps"], [{"id": "G1", "gap": "no declined-card state", "status": "open",
                                         "screens": ["checkout/pay"]}])
        self.assertEqual(body["problems"], [])

    def test_a_crlf_checkout_reads_like_an_lf_one(self):
        def write_crlf(rel, text):
            path = self.repo / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            with open(str(path), "w", encoding="utf-8", newline="\r\n") as handle:
                handle.write(text)

        design_support.build(write_crlf)
        self.assertIn(b"\r\n", (self.repo / "docs/design/flows/checkout.md").read_bytes())
        code, body = self.slice("TASK-001")
        self.assertEqual(code, 0, body)
        self.assertEqual((body["pin"], body["problems"]), ("checkout/2026-11-01", []))
        self.assertEqual(body["screens"][0]["id"], "checkout/pay")

    def test_an_open_gap_is_listed_without_failing_and_a_closed_one_is_hidden(self):
        self.build()
        code, body = self.slice("TASK-002")
        self.assertEqual(code, 0, body)
        self.assertEqual(body["gaps"], [])
        self.assertEqual([s["id"] for s in body["screens"]], ["checkout/receipt"])
        self.assertIsNone(body["screens"][0]["states"][0]["prototype_url"])

    def test_the_comment_hidden_screen_is_not_a_screen(self):
        self.build()
        sprint = self.repo / "docs/backlog/sprints/pay-sprint-1.md"
        sprint.write_text(sprint.read_text(encoding="utf-8").replace("checkout/receipt", "checkout/ghost"), encoding="utf-8")
        code, body = self.slice("TASK-002")
        self.assertEqual(code, 1)
        self.assertEqual(body["screens"], [])
        self.assertIn("'checkout/ghost' is not a **Screen ID:**", body["problems"][0])

    def test_a_missing_pin_or_folder_is_a_problem_and_a_finding_exit(self):
        self.build(pin="checkout/2026-10-01")
        code, body = self.slice("TASK-001")
        self.assertEqual(code, 1)
        self.assertIn("has no folder in the design-prototypes doc", body["problems"][0])
        self.assertEqual(body["pin"], "checkout/2026-10-01")
        self.assertIsNone(body["screens"][0]["states"][0]["prototype_url"])

    def test_the_human_output_is_a_short_table(self):
        self.build()
        code, out, err = self.run_cli("design", "slice", "TASK-001", "--path", str(self.repo))
        self.assertEqual(code, 0)
        lines = out.splitlines()
        self.assertEqual(lines[0], "TASK-001  spec checkout  flow docs/design/flows/checkout.md  pin checkout/2026-11-01")
        self.assertRegex(lines[1], r"^  screen\s+lines\s+states\s+components$")
        self.assertRegex(lines[2], r"^  checkout/pay\s+\d+-\d+\s+loading approved, error approved\s+Button, TextField$")
        self.assertIn("  gap G1 (open): no declined-card state — checkout/pay", lines)
        self.assertNotIn("{", out)

    def test_an_unknown_task_is_a_usage_error(self):
        self.build()
        code, body = self.slice("TASK-099")
        self.assertEqual((code, body["ok"], body["details"]["reason"]), (2, False, "unknown_task"))
        code, body = self.slice("../etc")
        self.assertEqual((code, body["ok"]), (2, False))

    def test_a_task_without_screens_is_not_applicable_and_exits_zero(self):
        self.build()
        code, body = self.slice("TASK-003")
        self.assertEqual((code, body["applicable"], body["reason"], body["screens"]), (0, False, "screens_none", []))
        self.assertEqual(body["none_reason"], "backend only, no UI change")
        sprint = self.repo / "docs/backlog/sprints/pay-sprint-1.md"
        sprint.write_text(sprint.read_text(encoding="utf-8").replace("**Screens**: checkout/pay\n", ""), encoding="utf-8")
        code, body = self.slice("TASK-001")
        self.assertEqual((code, body["applicable"], body["reason"]), (0, False, "no_screens_field"))

    def test_the_development_layout_is_not_applicable(self):
        self.build()
        self.write(".dev-team-agents/project.json", json.dumps(dict(design_support.PROJECT, docs_layout="development")))
        code, body = self.slice("TASK-001")
        self.assertEqual((code, body["ok"], body["applicable"], body["reason"]), (0, True, False, "not_gated"))
        code, out, err = self.run_cli("design", "slice", "TASK-001", "--path", str(self.repo))
        self.assertEqual(code, 0)
        self.assertIn("gated docs layout", out)

    def test_dots_in_a_screen_id_or_a_pin_never_leave_the_repository(self):
        self.build()
        outside = self.tmp / "x"
        outside.mkdir()
        (outside / "y.md").write_text("## Screen: Y\n**Screen ID:** `x/y`\n", encoding="utf-8")
        sprint = self.repo / "docs/backlog/sprints/pay-sprint-1.md"
        sprint.write_text(sprint.read_text(encoding="utf-8").replace("checkout/pay", "../x/y, ../../app/checkout"),
                          encoding="utf-8")
        code, body = self.slice("TASK-001")
        self.assertEqual((code, body["screens"]), (1, []))
        self.assertEqual(len([p for p in body["problems"] if "is not a <feature>/<screen> ID" in p]), 2)
        flow = self.repo / "docs/design/flows/checkout.md"
        flow.write_text(flow.read_text(encoding="utf-8").replace("checkout/2026-11-01", "../../../x/2026-11-01"),
                        encoding="utf-8")
        sprint.write_text(sprint.read_text(encoding="utf-8").replace("../x/y, ../../app/checkout", "checkout/pay"),
                          encoding="utf-8")
        code, body = self.slice("TASK-001")
        self.assertEqual(code, 1)
        self.assertIsNone(body["pin"])
        self.assertIn("is not <feature>/<YYYY-MM-DD>", body["problems"][0])
        self.assertIsNone(body["screens"][0]["states"][0]["prototype_url"])

    def test_a_symlinked_flow_is_never_read(self):
        self.build()
        flow = self.repo / "docs/design/flows/checkout.md"
        elsewhere = self.tmp / "elsewhere.md"
        elsewhere.write_text(flow.read_text(encoding="utf-8"), encoding="utf-8")
        flow.unlink()
        os.symlink(str(elsewhere), str(flow))
        code, body = self.slice("TASK-001")
        self.assertEqual((code, body["screens"]), (1, []))
        self.assertIn("no screen flow", body["problems"][0])

    def test_it_writes_nothing(self):
        self.build()
        before = self.snapshot()
        store_before = sorted(str(p) for p in self.tmp.rglob("*") if ".git" not in p.parts and "app" not in p.parts)
        self.slice("TASK-001")
        self.run_cli("design", "slice", "TASK-002", "--path", str(self.repo))
        self.assertEqual(self.snapshot(), before)
        store_after = sorted(str(p) for p in self.tmp.rglob("*") if ".git" not in p.parts and "app" not in p.parts)
        self.assertEqual(store_after, store_before)

    def test_it_is_gated_like_backlog_lint_and_classified_read_only(self):
        self.assertFalse(auth_gate.is_exempt(("design", "slice")))
        self.assertEqual(auth_gate.is_exempt(("design", "slice")), auth_gate.is_exempt(("backlog", "lint")))
        self.assertEqual(compat.classify(("design", "slice")), "read-only")
        self.assertEqual(compat.classify(("design", "slice")), compat.classify(("backlog", "lint")))


if __name__ == "__main__":
    unittest.main()
