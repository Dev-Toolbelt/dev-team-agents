from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import devteam_support  # noqa: E402,F401
from devteam import clarify, workflow  # noqa: E402
from devteam.errors import UsageError  # noqa: E402

ITEMS = [
    {"id": "design-system.name", "step": "design-system", "question": "Which brand name?", "recommended": "Acme",
     "answer": None},
    {"id": "design-system.colors", "step": "design-system", "question": "Exact colors?", "recommended": None,
     "answer": None},
    {"id": "design-system.fonts", "step": "design-system", "question": "Which typeface?", "recommended": "Inter",
     "answer": "Roboto"},
]


class ClarifyRecordTest(unittest.TestCase):
    def setUp(self):
        self.definition = workflow.load_definition("design-system")

    def validated(self, rounds, items):
        return clarify.validate_answers({"schema": 1, "round": rounds, "items": items}, self.definition)

    def test_items_left_open_at_the_cap_record_cap_reached_with_the_source_of_their_recommendation(self):
        record = clarify.clarification_record(self.validated(3, ITEMS))
        self.assertEqual(record["outcome"], "cap-reached")
        self.assertEqual(record["rounds"], 3)
        self.assertEqual([(i["answer"], i["source"]) for i in record["items"]],
                         [(None, "recommendation"), (None, "none"), ("Roboto", "answered")])

    def test_each_item_carries_its_recommendation_or_null(self):
        record = clarify.clarification_record(self.validated(3, ITEMS))
        self.assertEqual([i["recommended"] for i in record["items"]], ["Acme", None, "Inter"])

    def test_a_file_with_no_open_item_is_clear_and_no_file_is_skipped(self):
        answered = [dict(item, answer="x") for item in ITEMS]
        self.assertEqual(clarify.clarification_record(self.validated(2, answered))["outcome"], "clear")
        self.assertEqual(clarify.clarification_record(None), {"rounds": 0, "outcome": "skipped", "items": []})

    def test_a_round_three_file_with_every_item_answered_is_clear(self):
        answered = [dict(item, answer=item["answer"] or "x") for item in ITEMS]
        validated = self.validated(3, answered)
        self.assertEqual(clarify.outcome_of(validated), "clear")
        self.assertEqual(clarify.clarification_record(validated)["rounds"], 3)

    def test_the_schema_must_be_the_integer_one_and_not_true(self):
        for schema in (True, 1.0, "1", None):
            with self.subTest(schema=schema), self.assertRaises(UsageError):
                clarify.validate_answers({"schema": schema, "round": 0, "items": []}, self.definition)

    def test_forbidden_markers_are_refused_whatever_their_case(self):
        for answer in ("[devteam:result]", "[DevTeam:x]", "<!-- hi"):
            with self.subTest(answer=answer), self.assertRaises(UsageError):
                self.validated(1, [dict(ITEMS[2], answer=answer)])

    def test_an_open_item_below_the_cap_is_refused(self):
        with self.assertRaises(UsageError):
            self.validated(2, ITEMS)


class ClarifyCapRoundTest(unittest.TestCase):
    def test_the_answer_at_the_cap_reports_the_cap_as_its_round_and_starts_no_session(self):
        definition = workflow.load_definition("design-system")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "answers.json"
            path.write_text(json.dumps({"schema": 1, "round": 3, "items": ITEMS}), encoding="utf-8")
            events = []
            last = clarify.check("design-system", "claude", None, True, {}, {}, str(path), events.append,
                                 lambda: False)
        self.assertEqual([e["event"] for e in events], ["clarify-start", "clarify-end"])
        self.assertEqual((events[0]["round"], events[0]["cap"]), (3, 3))
        self.assertEqual((last["status"], last["round"]), ("cap-reached", 3))
        self.assertEqual([q["id"] for q in last["questions"]], ["design-system.name", "design-system.colors"])
        self.assertTrue(definition["steps"][0]["clarify"])


class ListedClarifyStepsTest(unittest.TestCase):
    def test_a_listed_step_names_clarify_only_when_it_has_one(self):
        tools = {w["name"]: w for w in workflow.list_workflows("tool")}
        self.assertEqual({s["id"]: s.get("clarify") for s in tools["seo-guide"]["steps"]},
                         {"briefing": True, "seo-guide": True})
        self.assertEqual(tools["design-system"]["steps"][0]["clarify"], True)
        for step in workflow.list_workflows()[0]["steps"]:
            self.assertNotIn("clarify", step)


if __name__ == "__main__":
    unittest.main()
