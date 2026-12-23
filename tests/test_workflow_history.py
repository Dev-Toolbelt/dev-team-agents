"""The run history, the kept run record, labels, origin, stop cause and the outputs (ADR-0094).

Contract: ``docs/specs/app-run-center-contract.md``; scenarios S12, S13, S26, S30-S37, S56-S59 and S61 of
``docs/specs/app-run-center.md`` (tagged ``[spec:app-run-center#S<n>]``). Runs go through the real
``workflow.run`` with the shared fake seams; history queries read an index written with the module's own
line builders, so a fold case never waits on a run.
"""

from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

from devteam_support import REPO_ROOT  # noqa: E402
from test_workflow import INPUTS  # noqa: E402
from test_workflow_tools import FakeSeams, ToolFixture  # noqa: E402

from devteam import bind, cli, headless, jsonio, lock, paths, project, providers, run_history, workflow  # noqa: E402
from devteam.errors import DevteamError, UsageError  # noqa: E402

LIB = REPO_ROOT / "scripts" / "lib"

#: One case per provider in `providers.ALL_PROVIDERS`: a run on any of them is indexed with its own name.
RUN_PROVIDER_CASES = {"claude": "claude", "opencode": "opencode", "codex": "codex"}

ENTRY_KEYS = {"run_id", "workflow", "kind", "destination", "path", "project_id", "provider", "label", "origin",
              "started_at", "finished_at", "status", "failed_step", "waiting_on", "stop_cause", "written_count",
              "resumable", "folder_exists", "workspace"}


def rid(n):
    return "{:016x}".format(n)


class HistoryFixture(ToolFixture):
    """A bound project and helpers that write index lines the way ``workflow.run`` does."""

    def setUp(self):
        super().setUp()
        self.project_id = project.load(self.root)["project_id"]
        self.folder = os.path.realpath(str(self.root))

    def run_halted(self, label=None, cause=None, name="pair-tool", command="brief"):
        """A run halted while ``command`` executes, as the stdin watcher would halt it."""
        seams = FakeSeams(self.root, stop_during=command)
        flag = workflow.StopFlag()
        flag.stop_cause = cause
        seams.stop = flag
        kwargs = dict(provider="claude", repository=None, inputs={"briefing": INPUTS["briefing"]},
                      emit=self.events.append, should_stop=flag, seams=seams.namespace, label=label)
        return workflow.run(self.root, name, **kwargs)

    def start(self, n, at, label="Run", workflow_name="logo-tool", kind="tool", path=None, project_id="default",
              provider="claude", origin="app", destination="project"):
        data = {"run_id": rid(n), "workflow": workflow_name, "provider": provider, "label": label, "origin": origin}
        run_history.append(run_history.start_line(
            data, kind, destination if kind == "tool" else None, path or self.folder,
            self.project_id if project_id == "default" else project_id) | {"at": at})

    def end(self, n, at, reason="completed", failed_step=None, waiting_on=None, stop_cause=None, written=()):
        data = {"run_id": rid(n), "stop_cause": stop_cause, "written": list(written)}
        run_history.append(run_history.end_line(data, reason, failed_step, waiting_on) | {"at": at})

    def entries(self, **kwargs):
        return run_history.history(**kwargs)["runs"]

    def by_id(self, n, **kwargs):
        return next(e for e in self.entries(**kwargs) if e["run_id"] == rid(n))

    def index_text(self):
        path = run_history.index_path()
        return path.read_text(encoding="utf-8") if path and path.exists() else ""


class MachineLocalTest(HistoryFixture):
    def test_the_index_and_the_kept_directory_are_machine_local_records(self):
        self.assertTrue(paths.is_machine_local_record("run-history.jsonl"))
        self.assertTrue(paths.is_machine_local_record("workflow-runs"))
        self.assertTrue(paths.is_machine_local_record("Workflow-Runs"))
        self.assertTrue(paths.is_machine_local_record("some/where/workflow-runs"))
        self.assertIn("run-history.jsonl", paths.MACHINE_LOCAL_RECORDS)
        self.assertIn("workflow-runs", paths.MACHINE_LOCAL_RECORDS)

    def test_a_users_own_runs_folder_stays_portable(self):
        self.assertFalse(paths.is_machine_local_record("runs"))

    def test_the_index_lives_in_the_machine_subtree(self):
        self.assertEqual(run_history.index_path(create=True), paths.machine_dir() / "run-history.jsonl")


class FoldTest(HistoryFixture):
    def test_a_start_with_no_end_and_no_run_lock_is_interrupted(self):
        """[spec:app-run-center#S57]"""
        self.start(1, 100.0)
        entry = self.by_id(1)
        self.assertEqual(entry["status"], "interrupted")
        self.assertIsNone(entry["finished_at"])

    def test_a_start_with_no_end_while_the_run_lock_is_held_is_running(self):
        """[spec:app-run-center#S61]"""
        self.start(1, 100.0)
        holder = {"pid": 1, "host": "h", "path": "x"}
        with mock.patch.object(workflow, "live_run", return_value=holder) as live:
            self.assertEqual(self.by_id(1)["status"], "running")
            self.assertEqual(live.call_args[0][0], self.folder)

    def test_a_run_lock_really_held_by_another_process_reads_as_running(self):
        """[spec:app-run-center#S61]"""
        self.start(1, 100.0)
        code = ("import sys; sys.path.insert(0, sys.argv[1])\n"
                "from devteam import lock, workflow\n"
                "with lock.store_lock(workflow.run_lock_name(sys.argv[2])):\n"
                "    print('held', flush=True); sys.stdin.readline()\n")
        child = subprocess.Popen([sys.executable, "-c", code, str(LIB), self.folder], stdin=subprocess.PIPE,
                                 stdout=subprocess.PIPE, env=dict(os.environ), text=True)
        try:
            self.assertEqual(child.stdout.readline().strip(), "held")
            self.assertEqual(self.by_id(1)["status"], "running")
        finally:
            child.communicate("\n", timeout=20)
        self.assertEqual(self.by_id(1)["status"], "interrupted")

    def test_an_end_line_gives_the_status_and_the_finish(self):
        self.start(1, 100.0)
        self.end(1, 160.0, "completed", written=["a.md", "b.md"])
        self.start(2, 101.0)
        self.end(2, 170.0, "failed", failed_step="seo-guide")
        self.start(3, 102.0)
        self.end(3, 171.0, "needs-input", failed_step="approval", waiting_on="approval")
        self.assertEqual(self.by_id(1)["status"], "completed")
        self.assertEqual(self.by_id(1)["finished_at"], 160.0)
        self.assertEqual(self.by_id(1)["written_count"], 2)
        self.assertEqual((self.by_id(2)["status"], self.by_id(2)["failed_step"]), ("failed", "seo-guide"))
        self.assertEqual((self.by_id(3)["status"], self.by_id(3)["waiting_on"]), ("needs-input", "approval"))

    def test_stdin_closed_is_interrupted_and_a_cancel_cause_makes_it_cancelled(self):
        """[spec:app-run-center#S32]"""
        for n, cause, expected in ((1, None, "interrupted"), (2, "cancel", "cancelled"),
                                   (3, "app-quit", "interrupted")):
            self.start(n, 100.0 + n)
            self.end(n, 200.0 + n, "stdin-closed", stop_cause=cause)
            with self.subTest(cause=cause):
                entry = self.by_id(n)
                self.assertEqual(entry["status"], expected)
                self.assertEqual(entry["stop_cause"], cause)

    def test_a_resume_keeps_the_first_start_and_the_latest_label(self):
        self.start(1, 100.0, label="First")
        self.end(1, 150.0, "needs-input", waiting_on="decision")
        self.start(1, 300.0, label="Second")
        entry = self.by_id(1)
        self.assertEqual((entry["started_at"], entry["label"]), (100.0, "Second"))
        self.assertIsNone(entry["finished_at"], "the end no longer follows the latest start")
        self.assertEqual(entry["status"], "interrupted")
        self.end(1, 400.0)
        self.assertEqual((self.by_id(1)["status"], self.by_id(1)["finished_at"]), ("completed", 400.0))

    def test_an_end_with_no_start_is_dropped(self):
        self.end(9, 100.0)
        self.assertEqual(self.entries(), [])

    def test_lines_that_are_not_valid_are_skipped(self):
        """[spec:app-run-center#S58]"""
        self.start(1, 100.0)
        path = run_history.index_path(create=True)
        junk = ["not json", "[1, 2]", json.dumps({"e": "start", "run_id": rid(2), "at": 1}),
                json.dumps({"v": 1, "e": "start", "at": 1}),
                json.dumps({"v": 1, "e": "start", "run_id": "XYZ", "at": 1}),
                json.dumps({"v": 1, "e": "other", "run_id": rid(3), "at": 1}),
                json.dumps({"v": 1, "e": "start", "run_id": rid(4), "at": "late"})]
        with open(str(path), "ab") as handle:
            handle.write(("\n".join(junk) + "\n").encode("utf-8") + b"\xff\xfe\n")
        self.assertEqual([e["run_id"] for e in self.entries()], [rid(1)])

    def test_a_missing_index_is_an_empty_result(self):
        result = run_history.history()
        self.assertEqual(result, {"runs": [], "next_cursor": None, "total": 0,
                                  "facets": {"projects": [], "standalone": False}})

    def test_unknown_kind_origin_and_status_values_fall_back(self):
        self.start(1, 100.0, kind="tool", origin="robot")
        self.end(1, 110.0, "completed")
        run_history.append({"v": 1, "e": "end", "run_id": rid(1), "at": 120.0, "status": "weird"})
        entry = self.by_id(1)
        self.assertEqual((entry["origin"], entry["status"]), ("cli", "interrupted"))


class HistoryQueryTest(HistoryFixture):
    def seed(self):
        """Five runs: two tools in the project, one project workflow, one standalone, one in another project."""
        other = str(self.tmp / "other-folder")
        os.makedirs(other)
        self.other = os.path.realpath(other)
        self.start(1, 100.0, "Logo of Acme")
        self.end(1, 110.0, "completed")
        self.start(2, 200.0, "SEO for Acme", workflow_name="pair-tool")
        self.end(2, 210.0, "failed", failed_step="seo-guide")
        self.start(3, 300.0, "Whole site", workflow_name="static-site", kind="project")
        self.end(3, 310.0, "needs-input", failed_step="approval", waiting_on="approval")
        self.start(4, 400.0, "Loose logo", project_id=None, destination="standalone", path=self.other)
        self.end(4, 410.0, "stdin-closed", stop_cause="cancel")
        self.start(5, 500.0, "Run elsewhere", project_id="p-other", path=self.other, provider="codex")
        self.end(5, 510.0, "completed")

    def ids(self, **kwargs):
        return [e["run_id"] for e in self.entries(**kwargs)]

    def test_runs_come_newest_first_with_the_whole_entry_shape(self):
        """[spec:app-run-center#S57] [spec:app-run-center#S30]"""
        self.seed()
        entries = self.entries()
        self.assertEqual([e["run_id"] for e in entries], [rid(n) for n in (5, 4, 3, 2, 1)])
        for entry in entries:
            self.assertEqual(set(entry), ENTRY_KEYS)
        self.assertEqual(run_history.history()["total"], 5)

    def test_equal_start_times_order_by_run_id_descending(self):
        for n in (1, 2, 3):
            self.start(n, 100.0)
        self.assertEqual(self.ids(), [rid(3), rid(2), rid(1)])

    def test_filter_by_workflow_and_kind(self):
        """[spec:app-run-center#S34]"""
        self.seed()
        self.assertEqual(self.ids(workflows=["pair-tool"]), [rid(2)])
        self.assertEqual(set(self.ids(workflows=["pair-tool", "static-site"])), {rid(2), rid(3)})
        self.assertEqual(self.ids(kind="project"), [rid(3)])
        self.assertEqual(len(self.ids(kind="tool")), 4)

    def test_filter_by_project_or_no_project_keeps_either_match(self):
        """[spec:app-run-center#S34]"""
        self.seed()
        self.assertEqual(set(self.ids(projects=["p-other"])), {rid(5)})
        self.assertEqual(self.ids(no_project=True), [rid(4)])
        self.assertEqual(set(self.ids(projects=["p-other"], no_project=True)), {rid(5), rid(4)})
        self.assertEqual(set(self.ids(projects=[self.project_id])), {rid(1), rid(2), rid(3)})

    def test_filter_by_status_including_needs_input_and_cancelled(self):
        """[spec:app-run-center#S34]"""
        self.seed()
        self.assertEqual(self.ids(statuses=["needs-input"]), [rid(3)])
        self.assertEqual(self.ids(statuses=["cancelled"]), [rid(4)])
        self.assertEqual(set(self.ids(statuses=["completed", "failed"])), {rid(1), rid(2), rid(5)})
        self.assertEqual(self.ids(statuses=["running"]), [])

    def test_the_running_filter_sees_a_live_run(self):
        self.start(7, 700.0)
        with mock.patch.object(workflow, "live_run", return_value={"pid": 1}):
            self.assertEqual(self.ids(statuses=["running"]), [rid(7)])

    def test_filter_by_period_is_half_open(self):
        self.seed()
        self.assertEqual(set(self.ids(since=200.0, until=400.0)), {rid(3), rid(2)})
        self.assertEqual(self.ids(since="500"), [rid(5)])
        self.assertEqual(set(self.ids(until=200.0)), {rid(1)})

    def test_a_bad_period_is_invalid_period(self):
        for kwargs in ({"since": "yesterday"}, {"until": "nan"}, {"since": "inf"}, {"since": 5, "until": 4}):
            with self.subTest(kwargs=kwargs):
                with self.assertRaises(UsageError) as caught:
                    run_history.history(**kwargs)
                self.assertEqual(caught.exception.details["reason"], "invalid_period")

    def test_label_text_matches_any_part_regardless_of_case(self):
        """[spec:app-run-center#S34]"""
        self.seed()
        self.assertEqual(set(self.ids(query="ACME")), {rid(1), rid(2)})
        self.assertEqual(self.ids(query="  loose "), [rid(4)])
        self.start(8, 800.0, "Straße")
        self.assertEqual(self.ids(query="STRASSE"), [rid(8)], "Unicode casefold, not lower()")
        self.assertEqual(self.ids(query="nothing like it"), [])

    def test_a_run_with_no_label_never_matches_a_query(self):
        self.start(1, 100.0, label=None)
        self.assertEqual(self.ids(query="x"), [])
        self.assertEqual(self.ids(), [rid(1)])

    def test_query_limit_and_kind_and_status_validation(self):
        cases = (({"query": ""}, "invalid_query"), ({"query": "   "}, "invalid_query"),
                 ({"query": "x" * 81}, "invalid_query"), ({"limit": 0}, "invalid_limit"),
                 ({"limit": 201}, "invalid_limit"), ({"limit": "many"}, "invalid_limit"),
                 ({"kind": "plugin"}, "invalid_kind"), ({"statuses": ["paused"]}, "invalid_status"))
        for kwargs, reason in cases:
            with self.subTest(kwargs=kwargs):
                with self.assertRaises(UsageError) as caught:
                    run_history.history(**kwargs)
                self.assertEqual(caught.exception.details["reason"], reason)
        self.assertEqual(run_history.history(query="x" * 80)["total"], 0)
        self.assertEqual(run_history.history(limit="200")["total"], 0)

    def test_path_limits_the_list_to_one_folder_and_a_missing_one_is_refused(self):
        """[spec:app-run-center#S57]"""
        self.seed()
        self.assertEqual(set(self.ids(path=self.other)), {rid(4), rid(5)})
        self.assertEqual(set(self.ids(path=self.root)), {rid(1), rid(2), rid(3)})
        with self.assertRaises(UsageError) as caught:
            run_history.history(path=str(self.tmp / "gone"))
        self.assertEqual(caught.exception.details["reason"], "no_such_path")

    def test_total_counts_every_match_and_paging_walks_them_without_gaps(self):
        """[spec:app-run-center#S36]"""
        for n in range(1, 6):
            self.start(n, 100.0 * n, "Acme {}".format(n))
        self.start(6, 50.0, "Other")
        seen, cursor, pages = [], None, 0
        while True:
            page = run_history.history(query="acme", limit=2, cursor=cursor)
            pages += 1
            self.assertEqual(page["total"], 5, "total ignores the page and the cursor")
            seen += [e["run_id"] for e in page["runs"]]
            cursor = page["next_cursor"]
            if cursor is None:
                break
        self.assertEqual(pages, 3)
        self.assertEqual(seen, [rid(n) for n in (5, 4, 3, 2, 1)])

    def test_a_page_that_ends_exactly_on_the_last_run_has_no_cursor(self):
        for n in (1, 2):
            self.start(n, float(n))
        self.assertIsNone(run_history.history(limit=2)["next_cursor"])
        self.assertIsNotNone(run_history.history(limit=1)["next_cursor"])

    def test_the_cursor_survives_a_run_added_meanwhile(self):
        for n in (1, 2, 3):
            self.start(n, 100.0 * n)
        first = run_history.history(limit=1)
        self.start(4, 900.0)
        second = run_history.history(limit=5, cursor=first["next_cursor"])
        self.assertEqual([e["run_id"] for e in second["runs"]], [rid(2), rid(1)])

    def test_a_cursor_that_does_not_decode_is_invalid_cursor(self):
        good = run_history._encode_cursor({"started_at": 1.0, "run_id": rid(1)})
        import base64
        bad = (base64.urlsafe_b64encode(b'{"a":1}').decode().rstrip("="),
               base64.urlsafe_b64encode(b"[1]").decode().rstrip("="),
               base64.urlsafe_b64encode(b'["x","y"]').decode().rstrip("="),
               "not base64!", "", "A" * 201, "-----")
        self.assertEqual(run_history._decode_cursor(good), (1.0, rid(1)))
        for token in bad:
            with self.subTest(token=token[:20]):
                with self.assertRaises(UsageError) as caught:
                    run_history.history(cursor=token)
                self.assertEqual(caught.exception.details["reason"], "invalid_cursor")

    def test_facets_cover_the_whole_history_whatever_the_filters(self):
        """[spec:app-run-center#S34]"""
        self.seed()
        result = run_history.history(statuses=["completed"], query="Acme", limit=1)
        facets = result["facets"]
        self.assertTrue(facets["standalone"])
        self.assertEqual({p["project_id"] for p in facets["projects"]}, {self.project_id, "p-other"})
        self.assertEqual(facets, run_history.history()["facets"])

    def test_resumable_folder_exists_and_workspace_are_read_at_call_time(self):
        self.seed()
        self.assertTrue(self.by_id(1)["folder_exists"])
        self.assertFalse(self.by_id(1)["resumable"], "no kept record to read")
        self.assertFalse(self.by_id(1)["workspace"])
        os.rmdir(self.other)
        gone = self.by_id(4)
        self.assertEqual((gone["folder_exists"], gone["workspace"], gone["resumable"]), (False, False, False))

    def test_a_kept_interrupted_site_run_is_resumable(self):
        seams, result = self.run_tool("logo-tool", inputs=INPUTS)
        entry = next(e for e in self.entries() if e["run_id"] == result["run_id"])
        self.assertIs(entry["resumable"], workflow.resumable(run_history.read_kept(self.root, result["run_id"])))

    def test_the_cli_history_command_parses_every_option_and_returns_the_payload(self):
        """[spec:app-run-center#S57]"""
        self.seed()
        args = cli.build_parser().parse_args(
            ["workflow", "history", "--workflow", "pair-tool", "--workflow", "logo-tool", "--kind", "tool",
             "--project", self.project_id, "--status", "failed", "--since", "0", "--until", "1000",
             "--query", "acme", "--limit", "5", "--path", str(self.root)])
        result, human = cli.cmd_workflow_history(args, None)
        self.assertEqual([e["run_id"] for e in result["runs"]], [rid(2)])
        self.assertIn("SEO for Acme", human)
        empty = cli.build_parser().parse_args(["workflow", "history", "--status", "completed", "--query", "zzz"])
        self.assertEqual(cli.cmd_workflow_history(empty, None)[1], "no runs recorded")

    def test_the_real_command_answers_in_json_and_an_option_error_exits_2(self):
        self.seed()
        code, out, _ = self.run_cli("workflow", "history", "--limit", "1", "--json")
        self.assertEqual(code, 0, out)
        body = json.loads(out)
        runs = (body.get("data") or body)["runs"]
        self.assertEqual([r["run_id"] for r in runs], [rid(5)])
        code, out, _ = self.run_cli("workflow", "history", "--status", "paused", "--json")
        self.assertEqual(code, 2)
        self.assertIn("invalid_status", out)


class IndexLineTest(HistoryFixture):
    def test_a_run_writes_one_start_and_one_end_line_with_no_input_path_or_option_value(self):
        """[spec:app-run-center#S58]"""
        seams, result = self.run_tool("pair-tool", inputs={"briefing": ["client-inputs/briefing/secret-brief.pdf"]},
                                      options={"depth": "long"}, label="Fixed label")
        lines = [json.loads(l) for l in self.index_text().splitlines()]
        self.assertEqual([l["e"] for l in lines], ["start", "end"])
        self.assertTrue(all(l["v"] == 1 and l["run_id"] == result["run_id"] for l in lines))
        text = self.index_text()
        for forbidden in ("secret-brief", "client-inputs", "depth", "long"):
            self.assertNotIn(forbidden, text)
        start, end = lines
        self.assertEqual((start["kind"], start["destination"], start["workflow"]), ("tool", "project", "pair-tool"))
        self.assertEqual(start["path"], self.folder)
        self.assertEqual(start["project_id"], self.project_id)
        self.assertEqual(end["status"], "completed")
        self.assertIsInstance(end["written_count"], int)

    def test_every_provider_is_indexed_under_its_own_name(self):
        """[spec:app-run-center#S57]"""
        self.assertEqual(set(RUN_PROVIDER_CASES), set(providers.ALL_PROVIDERS))
        self.set_bound_providers(list(providers.ALL_PROVIDERS))
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                _, result = self.run_tool("logo-tool", provider=provider)
                entry = next(e for e in self.entries() if e["run_id"] == result["run_id"])
                self.assertEqual(entry["provider"], RUN_PROVIDER_CASES[provider])
                self.assertEqual(run_history.read_kept(self.root, result["run_id"])["provider"], provider)

    def test_a_failed_index_write_warns_and_never_fails_the_run(self):
        with mock.patch.object(run_history, "append", side_effect=OSError("disk full")):
            _, result = self.run_tool("logo-tool")
        self.assertEqual(result["reason"], "completed")
        warns = [e for e in self.events if e.get("event") == "activity" and e.get("level") == "warn"]
        self.assertTrue(any("history" in e["message"] for e in warns))

    def test_end_line_maps_every_end_reason_to_a_status(self):
        data = {"run_id": rid(1), "stop_cause": "cancel", "written": ["a", "b"]}
        for reason, status in (("completed", "completed"), ("failed", "failed"), ("needs-input", "needs-input"),
                               ("stdin-closed", "interrupted")):
            with self.subTest(reason=reason):
                line = run_history.end_line(data, reason, "s", "approval")
                self.assertEqual((line["status"], line["written_count"], line["waiting_on"]), (status, 2, "approval"))


class KeptRecordTest(HistoryFixture):
    def test_the_end_writes_the_live_record_to_the_kept_directory(self):
        """[spec:app-run-center#S31]"""
        _, result = self.run_tool("logo-tool")
        kept = Path(project.state_dir(self.root)) / "workflow-runs" / "{}.json".format(result["run_id"])
        self.assertTrue(kept.is_file())
        self.assertEqual(json.loads(kept.read_text(encoding="utf-8")), json.loads(
            self.tool_record_path().read_text(encoding="utf-8")))
        self.assertEqual(run_history.kept_dir_of(self.root), kept.parent)
        self.assertEqual(run_history.read_kept(self.root, result["run_id"])["run_id"], result["run_id"])

    def test_every_run_keeps_its_own_record_and_none_is_removed(self):
        """[spec:app-run-center#S58]"""
        ids = [self.run_tool("logo-tool")[1]["run_id"] for _ in range(3)]
        names = sorted(p.name for p in (Path(project.state_dir(self.root)) / "workflow-runs").glob("*.json"))
        self.assertEqual(names, sorted("{}.json".format(i) for i in ids))
        self.run_tool("pair-tool")
        self.assertEqual(len(list((Path(project.state_dir(self.root)) / "workflow-runs").glob("*.json"))), 4)

    def test_a_stopped_run_is_kept_and_a_resume_overwrites_the_same_file(self):
        """[spec:app-run-center#S31]"""
        first = self.run_halted()
        self.assertEqual(first["reason"], "stdin-closed")
        kept = run_history.read_kept(self.root, first["run_id"])
        self.assertEqual(kept["status"], "interrupted")
        self.events.clear()
        _, second = self.run_tool("pair-tool", resume=True, inputs={"briefing": INPUTS["briefing"]})
        self.assertEqual(second["run_id"], first["run_id"])
        self.assertEqual(run_history.read_kept(self.root, first["run_id"])["status"], "completed")

    def test_a_failed_run_is_kept_with_its_failed_step(self):
        seams = FakeSeams(self.root, results={"brief": {"status": "failed", "message": "no"}})
        _, result = self.run_tool("pair-tool", seams=seams, inputs={"briefing": INPUTS["briefing"]})
        self.assertEqual(result["reason"], "failed")
        self.assertEqual(run_history.read_kept(self.root, result["run_id"])["status"], "failed")
        self.assertEqual(self.by_id_hex(result["run_id"])["failed_step"], result["failed_step"])

    def by_id_hex(self, run_id):
        return next(e for e in self.entries() if e["run_id"] == run_id)

    def test_the_kept_record_of_an_unknown_or_unreadable_run_is_none(self):
        self.assertIsNone(run_history.read_kept(self.root, rid(7)))
        directory = run_history.kept_dir_of(self.root)
        jsonio.ensure_dir(directory)
        (directory / "{}.json".format(rid(8))).write_text("{not json", encoding="utf-8")
        (directory / "{}.json".format(rid(9))).write_text(json.dumps({"run_id": rid(1), "steps": []}), encoding="utf-8")
        with self.assertRaises(DevteamError) as caught:
            run_history.read_kept(self.root, rid(8))
        self.assertEqual(caught.exception.exit_code, 1)
        self.assertEqual(caught.exception.details["reason"], "unreadable_run")
        self.assertIsNone(run_history.read_kept(self.root, rid(9)), "the file must carry the id it is named for")

    def test_an_unbound_folder_has_no_kept_directory(self):
        self.assertIsNone(run_history.kept_dir_of(self.tmp))

    def test_a_run_id_is_16_lowercase_hex_digits(self):
        for bad in ("abc", "G" * 16, "A" * 16, "../../etc/passwd", None, 5):
            with self.subTest(bad=bad):
                with self.assertRaises(UsageError) as caught:
                    run_history.check_run_id(bad)
                self.assertEqual(caught.exception.details["reason"], "invalid_run_id")


class LabelTest(HistoryFixture):
    def test_clean_label_trims_and_enforces_length_and_control_characters(self):
        """[spec:app-run-center#S56]"""
        self.assertEqual(run_history.clean_label("  Logo of Acme  "), "Logo of Acme")
        self.assertEqual(run_history.clean_label("x" * 80), "x" * 80)
        self.assertEqual(run_history.clean_label("Logotipo da Ação ✓"), "Logotipo da Ação ✓")
        for bad in ("x" * 81, "", "   ", "a\nb", "a\tb", "a\x00b", "a\x7fb", "a\x85b", "a\x9fb", None, 3):
            with self.subTest(bad=bad):
                with self.assertRaises(UsageError) as caught:
                    run_history.clean_label(bad)
                self.assertEqual(caught.exception.details["reason"], "invalid_label")

    def test_a_given_label_is_the_runs_label_everywhere(self):
        """[spec:app-run-center#S56] [spec:app-run-center#S13]"""
        _, result = self.run_tool("logo-tool", label="  Logo of Acme ")
        run_event = next(e for e in self.events if e["event"] == "run")
        self.assertEqual(run_event["label"], "Logo of Acme")
        self.assertEqual(json.loads(self.tool_record_path().read_text(encoding="utf-8"))["label"], "Logo of Acme")
        self.assertEqual(run_history.read_kept(self.root, result["run_id"])["label"], "Logo of Acme")
        self.assertEqual(self.entries()[0]["label"], "Logo of Acme")

    def test_an_invalid_label_refuses_before_any_event_check_or_folder(self):
        """[spec:app-run-center#S56]"""
        seams = FakeSeams(self.root)
        with self.assertRaises(UsageError) as caught:
            self.run_tool("logo-tool", seams=seams, label="x" * 81)
        self.assertEqual(caught.exception.details["reason"], "invalid_label")
        self.assertEqual((self.events, seams.calls), ([], []))
        self.assertEqual(self.index_text(), "")

    def test_the_command_refuses_a_bad_label_with_exit_2_before_a_folder_is_made(self):
        """[spec:app-run-center#S56]"""
        before = list(paths.tool_outputs_dir().glob("*")) if paths.tool_outputs_dir().exists() else []
        code, out, _ = self.run_cli("workflow", "run", "logo-tool", "--standalone", "--provider", "claude",
                                    "--label", "bad\nlabel", "--json")
        self.assertEqual(code, 2, out)
        self.assertIn("invalid_label", out)
        after = list(paths.tool_outputs_dir().glob("*")) if paths.tool_outputs_dir().exists() else []
        self.assertEqual(before, after)

    def test_the_environment_label_is_used_when_no_label_is_given(self):
        _, _ = self.run_tool("logo-tool", env_label="  From the app ")
        self.assertEqual(self.entries()[0]["label"], "From the app")

    def test_the_label_option_wins_over_the_environment(self):
        self.run_tool("logo-tool", label="Typed", env_label="From the app")
        self.assertEqual(self.entries()[0]["label"], "Typed")

    def test_an_invalid_environment_label_is_ignored_with_a_warn_activity(self):
        """[spec:app-run-center#S56]"""
        self.run_tool("logo-tool", env_label="bad\x00label")
        warns = [e["message"] for e in self.events if e.get("event") == "activity" and e.get("level") == "warn"]
        self.assertTrue(any("DEVTEAM_RUN_LABEL" in m for m in warns), warns)
        self.assertTrue(self.entries()[0]["label"].startswith("Logo tool"))

    def test_the_default_label_is_the_title_and_the_first_input_basename(self):
        """[spec:app-run-center#S12]"""
        self.run_tool("logo-tool", inputs={"logo-reference": ["client-inputs/logo-reference/Acme logo.png",
                                                              "client-inputs/logo-reference/b.png"]})
        self.assertEqual(self.entries()[0]["label"], "Logo tool · Acme logo.png")

    def test_with_no_input_the_default_label_ends_with_the_folders_basename(self):
        """[spec:app-run-center#S12]"""
        self.assertEqual(run_history.default_label("Logo tool", {}, "/x/y/acme-run/"), "Logo tool · acme-run")
        self.assertEqual(run_history.default_label("Logo tool", {"k": []}, "/x/y/acme-run"), "Logo tool · acme-run")
        self.assertEqual(run_history.default_label("T", {"k": ["a\nb.png"]}, "/x"), "T · a b.png")
        long = run_history.default_label("T", {"k": ["z" * 200]}, "/x")
        self.assertLessEqual(len(long), run_history.LABEL_MAX)

    def test_a_resume_keeps_the_stored_label_and_warns_about_a_new_one(self):
        """[spec:app-run-center#S56]"""
        first = self.run_halted(label="First")
        self.assertEqual(first["reason"], "stdin-closed")
        self.events.clear()
        self.run_tool("pair-tool", resume=True, label="Second", inputs={"briefing": INPUTS["briefing"]})
        self.assertEqual(next(e for e in self.events if e["event"] == "run")["label"], "First")
        warns = [e["message"] for e in self.events if e.get("event") == "activity" and e.get("level") == "warn"]
        self.assertTrue(any("keeps its label" in m for m in warns), warns)
        self.assertEqual(run_history.read_kept(self.root, first["run_id"])["label"], "First")

    def test_a_run_record_without_the_new_keys_reads_with_their_defaults(self):
        data = self.make_project_record()
        for key in ("label", "origin", "stop_cause"):
            data.pop(key, None)
        workflow.RunRecord(self.root, data).save()
        run = workflow.status(self.root)["run"]
        self.assertIsNone(run.get("label"))


class OriginAndStopCauseTest(HistoryFixture):
    def test_the_origin_is_cli_unless_the_app_says_so(self):
        """[spec:app-run-center#S30]"""
        self.run_tool("logo-tool")
        self.assertEqual(next(e for e in self.events if e["event"] == "run")["origin"], "cli")
        self.events.clear()
        _, result = self.run_tool("logo-tool", origin="app")
        self.assertEqual(next(e for e in self.events if e["event"] == "run")["origin"], "app")
        self.assertEqual(run_history.read_kept(self.root, result["run_id"])["origin"], "app")
        self.assertEqual(self.entries()[0]["origin"], "app")
        self.assertEqual(self.entries()[1]["origin"], "cli")

    def test_the_command_maps_only_the_exact_value_app_to_the_app_origin(self):
        argv = ["workflow", "run", "logo-tool", "--provider", "claude"]
        args = cli.build_parser().parse_args(argv)
        args.raw_argv = argv
        cases = (("app", "app"), (" app ", "app"), ("App", "cli"), ("web", "cli"), ("", "cli"), (None, "cli"))
        for value, expected in cases:
            env = {k: v for k, v in os.environ.items() if k not in ("DEVTEAM_RUN_ORIGIN", "DEVTEAM_RUN_LABEL")}
            if value is not None:
                env["DEVTEAM_RUN_ORIGIN"] = value
            env["DEVTEAM_RUN_LABEL"] = "From env"
            with self.subTest(value=value), mock.patch.dict(os.environ, env, clear=True), \
                    mock.patch.object(cli.workflow, "run", return_value={"reason": "completed",
                                                                          "failed_step": None}) as run, \
                    mock.patch.object(cli, "_workflow_destination", return_value=(self.root, False)):
                cli.cmd_workflow_run(args, mock.Mock())
                self.assertEqual(run.call_args.kwargs["origin"], expected)
                self.assertEqual(run.call_args.kwargs["env_label"], "From env")
                self.assertIsNone(run.call_args.kwargs["label"])

    def test_the_providers_child_never_sees_the_label_or_the_origin(self):
        """[spec:app-run-center#S56]"""
        with mock.patch.dict(os.environ, {"DEVTEAM_RUN_LABEL": "x", "DEVTEAM_RUN_ORIGIN": "app"}):
            env = headless.child_env()
            self.assertNotIn("DEVTEAM_RUN_LABEL", env)
            self.assertNotIn("DEVTEAM_RUN_ORIGIN", env)
            forced = headless.child_env({"env": {"DEVTEAM_RUN_LABEL": "y"}})
            self.assertNotIn("DEVTEAM_RUN_LABEL", forced)
        self.assertEqual(headless.RUN_ENV, ("DEVTEAM_RUN_LABEL", "DEVTEAM_RUN_ORIGIN"))

    def stopped_run(self, cause):
        return self.run_halted(cause=cause)

    def test_a_stop_line_before_close_is_the_stop_cause_in_the_end_line_record_and_index(self):
        """[spec:app-run-center#S26] [spec:app-run-center#S32]"""
        for cause, status in (("cancel", "cancelled"), ("app-quit", "interrupted"), (None, "interrupted")):
            with self.subTest(cause=cause):
                self.events.clear()
                result = self.stopped_run(cause)
                self.assertEqual(result["reason"], "stdin-closed")
                end = next(e for e in self.events if e["event"] == "end")
                self.assertEqual(end["stop_cause"], cause)
                kept = run_history.read_kept(self.root, result["run_id"])
                self.assertEqual(kept["stop_cause"], cause)
                entry = next(e for e in self.entries() if e["run_id"] == result["run_id"])
                self.assertEqual((entry["status"], entry["stop_cause"]), (status, cause))

    def test_a_run_that_ends_for_another_reason_has_no_stop_cause(self):
        stop = workflow.StopFlag()
        stop.stop_cause = "cancel"
        _, result = self.run_tool("logo-tool", should_stop=stop)
        end = next(e for e in self.events if e["event"] == "end")
        self.assertEqual((result["reason"], end["stop_cause"]), ("completed", None))

    def watch(self, text):
        stop = workflow.StopFlag()
        with mock.patch.object(sys, "stdin", io.StringIO(text)):
            workflow._watch_stdin(stop)
        return stop

    def test_the_stdin_watcher_takes_the_last_valid_stop_line_and_stops_on_close(self):
        """[spec:app-run-center#S26]"""
        stop = self.watch("cancel\n")
        self.assertEqual((stop.stop_cause, stop.reason), ("cancel", "stdin-closed"))
        self.assertEqual(self.watch("cancel\napp-quit\n").stop_cause, "app-quit")
        self.assertEqual(self.watch("app-quit\ncancel\n").stop_cause, "cancel")
        self.assertEqual(self.watch("  cancel \r\n").stop_cause, "cancel")

    def test_other_lines_are_ignored_and_never_clear_a_valid_one(self):
        self.assertIsNone(self.watch("").stop_cause)
        self.assertEqual(self.watch("stop\nCANCEL\ncancelled\n").stop_cause, None)
        self.assertEqual(self.watch("cancel\nsomething else\n").stop_cause, "cancel")
        self.assertIsNone(self.watch("cаncel\n").stop_cause, "a non-ASCII look-alike is not a stop line")
        self.assertEqual(self.watch("").reason, "stdin-closed")

    def test_an_overlong_line_is_discarded_whole_and_the_next_line_still_counts(self):
        text = "cancel" + "x" * 5000 + "\napp-quit\n"
        stop = self.watch(text)
        self.assertEqual(stop.stop_cause, "app-quit")
        self.assertIsNone(self.watch("a" * 20000).stop_cause)
        self.assertIsNone(self.watch("x" * 70 + "cancel\n").stop_cause)

    def test_a_last_line_with_no_newline_still_counts_when_stdin_closes(self):
        self.assertEqual(self.watch("cancel").stop_cause, "cancel")


class RunReferenceTest(HistoryFixture):
    def test_status_run_returns_a_finished_run_after_the_live_record_moved_on(self):
        """[spec:app-run-center#S38]"""
        _, first = self.run_tool("logo-tool", label="Old", origin="app", inputs=INPUTS)
        _, second = self.run_tool("logo-tool", label="New")
        self.assertEqual(workflow.status(self.root, "logo-tool")["run"]["run_id"], second["run_id"])
        old = workflow.status(self.root, "logo-tool", first["run_id"])["run"]
        self.assertEqual((old["run_id"], old["label"], old["origin"]), (first["run_id"], "Old", "app"))
        for key in ("inputs", "options", "provider", "stop_cause", "written", "steps"):
            self.assertIn(key, old)
        self.assertEqual(workflow.status(self.root, None, first["run_id"])["run"]["run_id"], first["run_id"])

    def test_an_unknown_run_is_no_such_run_with_exit_1_and_a_malformed_one_is_usage(self):
        """[spec:app-run-center#S38]"""
        with self.assertRaises(DevteamError) as caught:
            workflow.status(self.root, "logo-tool", rid(0xdead))
        self.assertEqual(caught.exception.details["reason"], "no_such_run")
        self.assertEqual(caught.exception.exit_code, 1)
        with self.assertRaises(UsageError) as caught:
            workflow.status(self.root, "logo-tool", "../escape")
        self.assertEqual(caught.exception.exit_code, 2)
        code, out, _ = self.run_cli("workflow", "status", "--path", str(self.root), "--run", rid(0xdead), "--json")
        self.assertEqual(code, 1)
        self.assertIn("no_such_run", out)
        code, out, _ = self.run_cli("workflow", "status", "--path", str(self.root), "--run", "zz", "--json")
        self.assertEqual(code, 2)
        self.assertIn("invalid_run_id", out)

    def test_a_run_of_another_workflow_is_not_found_under_this_workflow_name(self):
        _, result = self.run_tool("logo-tool")
        with self.assertRaises(DevteamError) as caught:
            workflow.status(self.root, "pair-tool", result["run_id"])
        self.assertEqual(caught.exception.details["reason"], "no_such_run")

    def test_artifact_run_reads_the_step_of_that_run(self):
        """[spec:app-run-center#S42]"""
        _, first = self.run_tool("logo-tool")
        self.run_tool("logo-tool")
        step = workflow.load_definition("logo-tool")["steps"][0]["id"]
        found = workflow.artifact(self.root, step, "logo-tool", first["run_id"])
        self.assertIn("artifacts", found)
        with self.assertRaises(DevteamError):
            workflow.artifact(self.root, step, "logo-tool", rid(0xbeef))

    def test_the_parser_takes_run_on_status_and_artifact(self):
        parser = cli.build_parser()
        self.assertEqual(parser.parse_args(["workflow", "status", "--run", rid(1)]).run, rid(1))
        self.assertEqual(parser.parse_args(["workflow", "artifact", "s", "--run", rid(1)]).run, rid(1))
        self.assertIsNone(parser.parse_args(["workflow", "status"]).run)

    def test_the_new_leaves_are_read_only_and_unprompted(self):
        from devteam import permissions
        for leaf in ("history", "outputs"):
            self.assertIn(leaf, permissions.UNPROMPTED_WORKFLOW)


class FeaturesTest(HistoryFixture):
    def test_workflow_list_reports_the_features_for_every_kind(self):
        """[spec:app-run-center#S59]"""
        parser = cli.build_parser()
        for argv in (["workflow", "list"], ["workflow", "list", "--kind", "tool"]):
            with self.subTest(argv=argv):
                result, _ = cli.cmd_workflow_list(parser.parse_args(argv), None)
                self.assertEqual(result["features"], list(run_history.FEATURES))
                self.assertEqual(set(result["features"]),
                                 {"history", "outputs", "run-ref", "label", "origin", "stop-cause", "clarify"})
                self.assertIn("workflows", result)

    def test_the_real_command_carries_the_features_key(self):
        code, out, _ = self.run_cli("workflow", "list", "--json")
        self.assertEqual(code, 0, out)
        body = json.loads(out)
        self.assertIn("history", (body.get("data") or body)["features"])


class OutputsTest(HistoryFixture):
    def save_tool_record(self, written, name="logo-tool", run_id=None):
        data = workflow._new_record(workflow.load_definition(name), "claude", None, None, None, {})
        data.update(status="completed", written=written, finished_at=1234.0)
        if run_id:
            data["run_id"] = run_id
        for entry in data["steps"]:
            entry["status"] = "done"
        workflow.RunRecord(self.root, data, tool=name).save()
        return data

    def test_a_project_with_no_record_has_no_outputs(self):
        """[spec:app-run-center#S47]"""
        self.assertEqual(run_history.outputs(self.root), {"groups": [], "count": 0})

    def test_a_tool_lists_one_item_per_written_path_with_existence_and_null_step(self):
        """[spec:app-run-center#S48]"""
        (self.root / "docs").mkdir(exist_ok=True)
        (self.root / "docs" / "brand.md").write_text("x", encoding="utf-8")
        (self.root / "logo.svg").write_text("<svg/>", encoding="utf-8")
        (self.root / "kit").mkdir()
        data = self.save_tool_record(["docs/brand.md", "logo.svg", "kit", "docs/missing.png"])
        result = run_history.outputs(self.root)
        self.assertEqual(result["count"], 4)
        (group,) = result["groups"]
        self.assertEqual((group["workflow"], group["kind"], group["title"]), ("logo-tool", "tool", "Logo tool"))
        self.assertEqual((group["run_id"], group["finished_at"]), (data["run_id"], 1234.0))
        items = {i["path"]: i for i in group["items"]}
        self.assertEqual(items["docs/brand.md"]["kind"], "text")
        self.assertEqual(items["logo.svg"]["kind"], "image")
        self.assertEqual((items["kit"]["type"], items["kit"]["kind"], items["kit"]["exists"]), ("folder", "other", True))
        missing = items["docs/missing.png"]
        self.assertEqual((missing["exists"], missing["kind"], missing["type"]), (False, "image", "file"))
        for item in items.values():
            self.assertEqual(set(item), {"step", "key", "title", "path", "type", "kind", "exists"})
        self.assertTrue(all(i["step"] is None or isinstance(i["step"], str) for i in items.values()))
        self.assertTrue(any(i["step"] is None for i in items.values()),
                        "a path no step declares carries step null")

    def test_an_unsafe_written_path_is_never_listed(self):
        self.save_tool_record(["../outside.md", "/etc/passwd", "a\\b.md", "./x.md", "a//b.md", "ok.md"])
        paths_listed = [i["path"] for g in run_history.outputs(self.root)["groups"] for i in g["items"]]
        self.assertEqual(paths_listed, ["ok.md"])

    def test_a_symbolic_link_is_listed_as_missing(self):
        outside = self.tmp / "outside.md"
        outside.write_text("secret", encoding="utf-8")
        try:
            os.symlink(str(outside), str(self.root / "link.md"))
        except (OSError, NotImplementedError):
            self.skipTest("no symbolic links here")
        self.save_tool_record(["link.md"])
        (item,) = run_history.outputs(self.root)["groups"][0]["items"]
        self.assertFalse(item["exists"])

    def test_a_project_workflow_lists_its_shown_artifacts_for_done_steps(self):
        """[spec:app-run-center#S47]"""
        self.make_project_record()
        result = run_history.outputs(self.root)
        (group,) = result["groups"]
        self.assertEqual((group["workflow"], group["kind"]), ("static-site", "project"))
        definition = workflow.load_definition("static-site")
        self.assertGreater(len(group["items"]), 0)
        self.assertEqual(result["count"], len(group["items"]))
        listed = {i["path"] for i in group["items"]}
        self.assertNotIn("tokens.css", listed, "an artifact with show false is not listed")
        self.assertFalse([p for p in listed if p.endswith("logo-principal.svg")])
        self.assertTrue(all(i["step"] for i in group["items"]))
        self.assertFalse(any(i["exists"] for i in group["items"]), "nothing was written to disk")

    def test_the_plan_folders_are_listed_without_a_trailing_slash(self):
        self.make_project_record()
        (group,) = run_history.outputs(self.root)["groups"]
        items = {i["key"]: i for i in group["items"] if i["step"] == "site-plan"}
        self.assertEqual(set(items), {"specs", "overview"})
        for key, item in items.items():
            self.assertEqual(item["path"], workflow.doc_relative_path(self.root, key).rstrip("/"))
            self.assertFalse(item["path"].endswith("/"))

    def test_a_step_that_is_not_done_lists_nothing(self):
        data = self.make_project_record()
        for entry in data["steps"]:
            entry["status"] = "pending"
        workflow.RunRecord(self.root, data).save()
        self.assertEqual(run_history.outputs(self.root)["count"], 0)

    def test_groups_hold_the_site_first_then_each_tool_by_name(self):
        self.make_project_record()
        self.save_tool_record(["b.md"], "pair-tool")
        self.save_tool_record(["a.md"], "logo-tool")
        self.assertEqual([g["workflow"] for g in run_history.outputs(self.root)["groups"]],
                         ["static-site", "logo-tool", "pair-tool"])

    def test_a_record_of_a_workflow_that_no_longer_exists_is_skipped(self):
        data = self.save_tool_record(["a.md"])
        data["workflow"] = "gone-tool"
        workflow.RunRecord(self.root, data, tool="logo-tool").save()
        self.assertEqual(run_history.outputs(self.root)["groups"], [])

    def test_a_folder_that_is_not_a_bound_project_is_refused(self):
        """[spec:app-run-center#S47]"""
        with self.assertRaises(UsageError) as caught:
            run_history.outputs(self.tmp)
        self.assertEqual(caught.exception.details["reason"], "not_a_project")
        code, out, _ = self.run_cli("workflow", "outputs", "--path", str(self.tmp), "--json")
        self.assertEqual(code, 2)
        self.assertIn("not_a_project", out)

    def test_a_run_folder_is_not_a_project(self):
        folder = workflow.create_run_folder("logo-tool")
        project.ensure(folder)
        with self.assertRaises(UsageError) as caught:
            run_history.outputs(folder)
        self.assertEqual(caught.exception.details["reason"], "not_a_project")

    def test_the_real_command_lists_outputs_in_json(self):
        self.save_tool_record(["a.md"])
        args = cli.build_parser().parse_args(["workflow", "outputs", "--path", str(self.root)])
        result, human = cli.cmd_workflow_outputs(args, None)
        self.assertEqual(result["count"], 1)
        self.assertIn("logo-tool: a.md", human)
        code, out, _ = self.run_cli("workflow", "outputs", "--path", str(self.root), "--json")
        self.assertEqual(code, 0, out)

    def test_output_kind_maps_by_extension(self):
        cases = {"a.PNG": "image", "a.jpg": "image", "a.svg": "image", "a.html": "html", "a.htm": "html",
                 "a.md": "text", "a.json": "text", "a.css": "text", "a.csv": "text", "a.txt": "text",
                 "a.pdf": "pdf", "a.zip": "other", "noext": "other"}
        for name, kind in cases.items():
            with self.subTest(name=name):
                self.assertEqual(run_history.output_kind(name), kind)


class ParallelAppendTest(HistoryFixture):
    def test_concurrent_appends_from_several_processes_never_interleave(self):
        """[spec:app-run-center#S58]"""
        code = ("import sys; sys.path.insert(0, sys.argv[1])\n"
                "from devteam import run_history\n"
                "w = int(sys.argv[2])\n"
                "for i in range(40):\n"
                "    run_history.append({'v': 1, 'e': 'start', 'run_id': '%016x' % (w * 1000 + i), "
                "'at': float(i), 'label': 'é' * 300})\n")
        workers = [subprocess.Popen([sys.executable, "-c", code, str(LIB), str(w)], env=dict(os.environ),
                                    stderr=subprocess.PIPE) for w in range(1, 5)]
        for worker in workers:
            _, err = worker.communicate(timeout=120)
            self.assertEqual(worker.returncode, 0, err.decode("utf-8", "replace"))
        raw = run_history.index_path().read_bytes().splitlines()
        self.assertEqual(len(raw), 160)
        ids = {json.loads(line.decode("utf-8"))["run_id"] for line in raw}
        self.assertEqual(len(ids), 160, "every line is whole JSON and none was lost")
        self.assertEqual(len(list(run_history.read_lines())), 160)

    def test_appending_from_threads_under_the_lock_keeps_every_line(self):
        import threading

        def work(offset):
            for i in range(25):
                run_history.append({"v": 1, "e": "start", "run_id": rid(offset + i), "at": float(i)})

        threads = [threading.Thread(target=work, args=(k * 100,)) for k in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(len(self.index_text().splitlines()), 100)


class ScopedReviewFixesTest(HistoryFixture):
    def test_a_torn_last_line_never_swallows_the_next_one(self):
        self.start(1, 100.0)
        path = run_history.index_path(create=True)
        with open(str(path), "ab") as handle:
            handle.write(b'{"v": 1, "e": "start", "run_id": "')
        self.start(2, 200.0)
        self.assertEqual({e["run_id"] for e in self.entries()}, {rid(1), rid(2)})
        self.assertTrue(self.index_text().endswith("\n"))
        self.end(2, 300.0)
        self.assertEqual(self.by_id(2)["status"], "completed")

    def test_a_clean_index_gets_no_blank_line(self):
        self.start(1, 100.0)
        self.start(2, 200.0)
        self.assertEqual(len(self.index_text().splitlines()), 2)
        self.assertNotIn("\n\n", self.index_text())

    def test_a_failed_kept_write_still_records_the_end_line(self):
        with mock.patch.object(run_history, "write_kept", side_effect=OSError("disk")):
            _, result = self.run_tool("pair-tool", inputs={"briefing": INPUTS["briefing"]})
        self.assertEqual(self.by_id_hex(result["run_id"])["status"], "completed")
        warnings = [e["message"] for e in self.events if e["event"] == "activity" and e.get("level") == "warn"]
        self.assertTrue(any("could not be kept" in m for m in warnings))

    def by_id_hex(self, run_id):
        return next(e for e in self.entries() if e["run_id"] == run_id)

    def test_a_malformed_run_id_is_invalid_before_any_folder_lookup(self):
        with self.assertRaises(UsageError) as caught:
            run_history.read_kept(self.tmp, "nope")
        self.assertEqual(caught.exception.details["reason"], "invalid_run_id")
        self.assertIsNone(run_history.read_kept(self.tmp, rid(1)))

    def test_a_kept_file_of_another_schema_is_not_a_record(self):
        directory = run_history.kept_dir_of(self.root)
        jsonio.ensure_dir(directory)
        data = {"schema": 99, "run_id": rid(5), "steps": []}
        (directory / "{}.json".format(rid(5))).write_text(json.dumps(data), encoding="utf-8")
        self.assertIsNone(run_history.read_kept(self.root, rid(5)))
        data["schema"] = workflow.SCHEMA
        (directory / "{}.json".format(rid(5))).write_text(json.dumps(data), encoding="utf-8")
        self.assertEqual(run_history.read_kept(self.root, rid(5))["run_id"], rid(5))

    def test_a_kept_directory_that_escapes_a_project_is_refused(self):
        outside = self.tmp / "outside"
        outside.mkdir()
        with mock.patch.object(project, "state_dir", return_value=self.root / "linked"):
            (self.root / "linked").symlink_to(outside, target_is_directory=True)
            with self.assertRaises(DevteamError):
                run_history.kept_dir_of(self.root)

    def test_one_mapping_gives_the_status_of_every_way_a_run_ends(self):
        for reason, status in (("completed", "completed"), ("failed", "failed"), ("needs-input", "needs-input"),
                               ("stdin-closed", "interrupted")):
            with self.subTest(reason=reason):
                self.assertEqual(run_history.END_STATUS[reason], status)
                self.assertEqual(run_history.end_line({"run_id": rid(1)}, reason, None, None)["status"], status)

    def test_labels_reject_surrogates_and_bidi_and_format_controls(self):
        for bad in ("a\ud800b", "a\u202eb", "a\u2066b", "a\u200eb", "a\u200fb", "a\u2028b", "a\u2029b", "a\u061cb"):
            with self.subTest(bad=bad):
                with self.assertRaises(UsageError) as caught:
                    run_history.clean_label(bad)
                self.assertEqual(caught.exception.details["reason"], "invalid_label")
        self.assertEqual(run_history.clean_label("Logo \u00e9\u4e2d"), "Logo \u00e9\u4e2d")

    def test_a_default_label_replaces_unsafe_characters_of_the_basename(self):
        label = run_history.default_label("Logo", {"logo": ["/in/bad\ud800\u202ename.png"]}, "/x")
        run_history.clean_label(label)
        self.assertNotIn("\u202e", label)
        self.assertNotIn("\ud800", label)

    def test_an_invalid_env_label_is_ignored_with_a_warning(self):
        self.run_tool("pair-tool", inputs={"briefing": INPUTS["briefing"]}, env_label="bad\u202elabel")
        warnings = [e["message"] for e in self.events if e["event"] == "activity" and e.get("level") == "warn"]
        self.assertTrue(any("DEVTEAM_RUN_LABEL" in m for m in warnings))

    def test_a_bad_label_value_never_crashes_the_index(self):
        data = {"run_id": rid(1), "workflow": "logo-tool", "provider": "claude", "label": "x\ud800", "origin": "cli"}
        events = []
        workflow._index_start(data, True, False, self.root, events.append)
        self.assertEqual([e["level"] for e in events], ["warn"])
        self.assertEqual(self.index_text(), "")

    def test_status_run_carries_the_inputs_directory_relative_to_the_folder(self):
        _, result = self.run_tool("logo-tool", inputs=INPUTS)
        run = workflow.status(self.root, "logo-tool", result["run_id"])["run"]
        self.assertTrue(run["inputs_dir"].endswith("client-inputs"), run["inputs_dir"])
        self.assertFalse(os.path.isabs(run["inputs_dir"]))
        self.assertNotIn("inputs_dir", workflow.status(self.root, "logo-tool")["run"])

    def test_a_resume_keeps_the_stored_origin(self):
        first = self.run_halted(label="Mine")
        self.run_tool("pair-tool", resume=True, origin="app", inputs={"briefing": INPUTS["briefing"]})
        self.assertEqual(run_history.read_kept(self.root, first["run_id"])["origin"], "cli")
        self.assertEqual(self.by_id_hex(first["run_id"])["origin"], "cli")
        self.assertEqual(workflow.status(self.root, "pair-tool", first["run_id"])["run"]["origin"], "cli")


if __name__ == "__main__":
    unittest.main()
