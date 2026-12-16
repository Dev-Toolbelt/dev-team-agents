"""`devteam memory add|search|show|transcript|status`, the pending-anchor record and the doctor block."""

import json
import os
import re
import shutil
import sqlite3
import subprocess
import time
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

from devteam_support import REPO_ROOT, StoreTestCase  # noqa: F401 — puts scripts/lib on sys.path

from devteam import doctor, memory, project, providers

NOW = datetime(2026, 12, 15, 10, 0, 0)
SESSION = "sess-123"


def entry_text(title, body, stamp="2026-12-14 09:00:00", anchor=""):
    return "## {} | {}\n{}**Done**: {}\n\n---\n\n".format(stamp, title, anchor + "\n" if anchor else "", body)


class CliCase(StoreTestCase):
    def setUp(self):
        super().setUp()
        self.root = self.new_project()
        self.mem = self.root / ".dev-team-agents" / "user-data"
        self.mem.mkdir(parents=True)
        project.ensure(self.root)
        self.summary = self.mem / "session-summary.md"
        self.user = self.tmp / "user"
        self.user.mkdir()
        # Path.home() reads USERPROFILE on Windows, HOME elsewhere.
        self.env = {"HOME": str(self.user), "USERPROFILE": str(self.user), "CODEX_HOME": str(self.user / ".codex"),
                    "XDG_DATA_HOME": str(self.user / "share")}
        patcher = mock.patch.dict(os.environ, self.env)
        patcher.start()
        self.addCleanup(patcher.stop)

    def cli(self, *args, **kw):
        code, out, err = self.run_cli(*args, "--path", str(self.root), "--json", **kw)
        return code, (json.loads(out) if out.strip() else {}), err

    def seed(self, text):
        self.summary.write_text(text, encoding="utf-8")


class AddTest(CliCase):
    def test_add_via_stdin_writes_entry_and_records_pending(self):
        payload = json.dumps({"title": "Ship recall", "done": "built it", "decisions": "bm25", "next": "docs"})
        code, body, _ = self.cli("memory", "add", input_text=payload)
        self.assertEqual(code, 0, body)
        text = self.summary.read_text(encoding="utf-8")
        self.assertRegex(text, r"## \d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2} \| Ship recall")
        self.assertIn("**Decisions**: bm25", text)
        state = self.mem  # no state-dir pointer: legacy layout keeps state beside memory
        self.assertEqual(memory.pending_count(state, self.root.resolve()), 1)
        self.assertEqual(body["id"], memory.parse(text)[0].id)

    def test_add_via_flags_is_equivalent(self):
        code, body, _ = self.cli("memory", "add", "--title", "Flag entry", "--done", "x", "--agent", "backend-developer")
        self.assertEqual(code, 0, body)
        text = self.summary.read_text(encoding="utf-8")
        self.assertIn("| Flag entry", text)
        self.assertIn("### backend-developer", text)

    def test_title_is_required(self):
        code, body, _ = self.cli("memory", "add", input_text=json.dumps({"done": "no title"}))
        self.assertEqual(code, 2)
        self.assertFalse(body["ok"])
        self.assertFalse(self.summary.exists())

    def test_invalid_stdin_is_a_usage_error(self):
        code, _body, _ = self.cli("memory", "add", input_text="not json")
        self.assertEqual(code, 2)

    def test_add_never_touches_the_checkpoint_lock(self):
        self.cli("memory", "add", "--title", "t")
        self.assertFalse((self.mem / ".compact-checkpoints.lock").exists())


class BranchTest(CliCase):
    def git(self, *args):
        return subprocess.run(["git", *args], cwd=str(self.root), check=True, capture_output=True, text=True).stdout.strip()

    def test_add_records_the_branch_and_show_latest_finds_it_only_there(self):
        branch = self.git("branch", "--show-current")
        code, added, _ = self.cli("memory", "add", "--title", "Branch work", "--done", "did it")
        self.assertEqual(code, 0, added)
        self.assertIn("branch=" + memory.branch_token(branch), self.summary.read_text(encoding="utf-8"))
        _c, here, _ = self.cli("memory", "show", "--latest")
        self.assertTrue(here["found"] and here["branch_known"])
        self.assertEqual((here["branch"], here["entry"]["id"]), (branch, added["id"]))
        self.git("checkout", "-q", "-b", "elsewhere")
        _c, there, _ = self.cli("memory", "show", "--latest")
        self.assertFalse(there["found"])
        self.assertTrue(there["branch_known"])
        _c, byid, _ = self.cli("memory", "show", added["id"])
        self.assertEqual(byid["entry"]["branch"], branch)

    def test_detached_head_records_no_branch_and_shows_the_newest_entry(self):
        self.git("checkout", "-q", "--detach")
        _c, added, _ = self.cli("memory", "add", "--title", "Detached work")
        self.assertNotIn("branch=", self.summary.read_text(encoding="utf-8"))
        _c, shown, _ = self.cli("memory", "show", "--latest")
        self.assertEqual((shown["found"], shown["branch_known"], shown["entry"]["id"]), (True, False, added["id"]))

    def test_a_secret_in_a_title_is_redacted_in_search_and_show(self):
        secret = "ghp_" + "a1B2c3D4e5F6g7H8i9J0k1L2m3N4o5P6q7R8"
        self.seed(entry_text("Token " + secret, "rotated the token"))
        _c, found, _ = self.cli("memory", "search", "rotated token")
        self.assertTrue(found["results"])
        self.assertNotIn(secret, json.dumps(found))
        _c, shown, _ = self.cli("memory", "show", found["results"][0]["id"])
        self.assertNotIn(secret, json.dumps(shown))


class SearchShowTest(CliCase):
    def setUp(self):
        super().setUp()
        self.seed(
            entry_text("Database migration", "moved the postgres schema and indexes", "2026-12-14 09:00:00")
            + entry_text("Frontend polish", "tweaked button colors", "2026-12-13 09:00:00")
            + entry_text("Migration rollback", "postgres migration rolled back twice", "2026-12-12 09:00:00")
        )
        self.archive = self.mem / "session-summary.archive.md"
        self.archive.write_text(entry_text("Old kafka work", "kafka consumers rebalanced", "2025-01-02 09:00:00"),
                                encoding="utf-8")

    def test_search_ranks_and_limits(self):
        code, body, _ = self.cli("memory", "search", "postgres migration")
        self.assertEqual(code, 0)
        titles = [r["title"] for r in body["results"]]
        self.assertEqual(titles[:2], ["Migration rollback", "Database migration"])
        self.assertNotIn("Frontend polish", titles)
        row = body["results"][0]
        self.assertEqual(set(row), {"id", "date", "title", "snippet", "source", "score"})
        self.assertLessEqual(len(row["snippet"]), 200)
        _code, limited, _ = self.cli("memory", "search", "postgres migration", "--limit", "1")
        self.assertEqual(len(limited["results"]), 1)

    def test_search_reads_archive_without_touching_it(self):
        before = (self.archive.read_bytes(), self.archive.stat().st_mtime_ns)
        time.sleep(0.01)
        _code, body, _ = self.cli("memory", "search", "kafka")
        self.assertEqual([(r["title"], r["source"]) for r in body["results"]], [("Old kafka work", "archive")])
        self.assertEqual((self.archive.read_bytes(), self.archive.stat().st_mtime_ns), before)

    def test_add_never_rewrites_the_archive(self):
        before = (self.archive.read_bytes(), self.archive.stat().st_mtime_ns)
        self.cli("memory", "add", "--title", "another")
        self.assertEqual((self.archive.read_bytes(), self.archive.stat().st_mtime_ns), before)

    def test_search_with_no_summary_is_empty_not_an_error(self):
        self.summary.unlink()
        self.archive.unlink()
        code, body, _ = self.cli("memory", "search", "anything")
        self.assertEqual((code, body["results"]), (0, []))

    def test_show_by_id_gives_text_fields_and_anchor(self):
        anchor = memory.format_anchor("claude", SESSION)
        self.seed(entry_text("Anchored", "did things", anchor=anchor))
        ident = memory.parse(self.summary.read_text())[0].id
        code, body, _ = self.cli("memory", "show", ident)
        self.assertEqual(code, 0)
        self.assertEqual(body["entry"]["anchor"], {"provider": "claude", "session": SESSION})
        self.assertEqual(body["entry"]["fields"]["done"], "did things")
        self.assertIn("Anchored", body["entry"]["text"])

    def test_show_unknown_id_fails(self):
        code, _body, _ = self.cli("memory", "show", "enope")
        self.assertEqual(code, 2)

    def test_show_latest_on_branch_and_detached(self):
        old = memory.checkpoint_text if hasattr(memory, "checkpoint_text") else None
        self.assertIsNone(old)
        main = ("## 2026-12-14 08:00:00 | Compaction checkpoint\n"
                "<!-- devteam-session-checkpoint: id=a complete branch={} -->\n**What changed**: main work\n\n---\n\n"
                ).format(memory.branch_token("main"))
        other = ("## 2026-12-15 08:00:00 | Compaction checkpoint\n"
                 "<!-- devteam-session-checkpoint: id=b complete branch={} -->\n**What changed**: feature work\n\n---\n\n"
                 ).format(memory.branch_token("feature/x"))
        self.seed(other + main)
        _c, known, _ = self.cli("memory", "show", "--latest", "--branch", "main")
        self.assertTrue(known["found"] and known["branch_known"])
        self.assertEqual(known["branch"], "main")
        self.assertIn("main work", known["entry"]["text"])
        _c, detached, _ = self.cli("memory", "show", "--latest", "--branch", "detached")
        self.assertFalse(detached["branch_known"])
        self.assertIsNone(detached["branch"])
        self.assertIn("feature work", detached["entry"]["text"])

    def test_show_needs_an_id_or_latest(self):
        code, _body, _ = self.cli("memory", "show")
        self.assertEqual(code, 2)


def write_jsonl(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")


def claude_fixture(home, root, turns):
    slug = re.sub(r"[^A-Za-z0-9]", "-", str(Path(root).resolve()))
    rows = [{"type": "user", "cwd": str(root), "message": {"content": t}} if i % 2 == 0
            else {"type": "assistant", "message": {"content": [{"type": "text", "text": t}]}}
            for i, t in enumerate(turns)]
    write_jsonl(home / ".claude" / "projects" / slug / (SESSION + ".jsonl"), rows)


def codex_fixture(home, root, turns):
    rows = [{"type": "session_meta", "payload": {"id": SESSION, "cwd": str(Path(root).resolve())}}]
    for i, t in enumerate(turns):
        role, kind = ("user", "input_text") if i % 2 == 0 else ("assistant", "output_text")
        rows.append({"type": "response_item", "payload": {"type": "message", "role": role,
                                                          "content": [{"type": kind, "text": t}]}})
    write_jsonl(Path(os.environ["CODEX_HOME"]) / "sessions" / "2026" / "12" / "15" / ("rollout-x-" + SESSION + ".jsonl"), rows)


def opencode_fixture(home, root, turns):
    base = Path(os.environ["XDG_DATA_HOME"]) / "opencode"
    base.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(base / "opencode.db"))
    conn.execute("CREATE TABLE session (id TEXT, parent_id TEXT, directory TEXT, time_updated INT)")
    conn.execute("CREATE TABLE message (id TEXT, session_id TEXT, time_created INT, data TEXT)")
    conn.execute("CREATE TABLE part (id TEXT, message_id TEXT, time_created INT, data TEXT)")
    conn.execute("INSERT INTO session VALUES (?, NULL, ?, 1)", (SESSION, str(Path(root).resolve())))
    for i, t in enumerate(turns):
        role = "user" if i % 2 == 0 else "assistant"
        conn.execute("INSERT INTO message VALUES (?, ?, ?, ?)", ("m%d" % i, SESSION, i, json.dumps({"role": role})))
        conn.execute("INSERT INTO part VALUES (?, ?, ?, ?)", ("p%d" % i, "m%d" % i, i, json.dumps({"type": "text", "text": t})))
    conn.commit()
    conn.close()


FIXTURES = {"claude": claude_fixture, "codex": codex_fixture, "opencode": opencode_fixture}


class TranscriptTest(CliCase):
    def anchored(self, provider):
        self.seed(entry_text("Anchored work", "stuff", anchor=memory.format_anchor(provider, SESSION)))
        return memory.parse(self.summary.read_text())[0]

    def test_every_provider_has_a_reader_and_a_fixture(self):
        for provider in providers.ALL_PROVIDERS:
            self.assertIn(provider, memory.TRANSCRIPT_READERS, provider)
            self.assertIn(provider, FIXTURES, provider)

    def test_each_provider_transcript_is_located_capped_and_redacted(self):
        secret = "sk-" + "a1B2c3D4e5F6g7H8i9J0k1L2m3N4"
        turns = ["first question"] + ["turn {}".format(n) for n in range(1, 9)] + ["token {} end".format(secret), "x" * 3000]
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                FIXTURES[provider](self.user, self.root, turns)
                entry = self.anchored(provider)
                result = memory.transcript(entry, self.root, 6, home=self.user)
                self.assertEqual((result["status"], result["located"], result["provider"]), ("ok", True, provider))
                self.assertEqual(len(result["turns"]), 6)
                self.assertEqual(result["total_turns"], len(turns))
                self.assertTrue(all(len(t["text"]) <= 2000 for t in result["turns"]))
                self.assertNotIn(secret, json.dumps(result))
                self.assertEqual(result["turns"][-1]["text"][:5], "xxxxx")
                self.assertNotIn(str(self.user), json.dumps(result))

    def test_turn_count_is_clamped(self):
        claude_fixture(self.user, self.root, ["t{}".format(n) for n in range(10)])
        result = memory.transcript(self.anchored("claude"), self.root, 2, home=self.user)
        self.assertEqual([t["text"] for t in result["turns"]], ["t8", "t9"])

    def test_statuses(self):
        self.assertEqual(memory.transcript(memory.parse(entry_text("plain", "x"))[0], self.root)["status"], "no-anchor")
        missing = memory.transcript(self.anchored("claude"), self.root, home=self.user)
        self.assertEqual((missing["status"], missing["located"]), ("not-on-this-machine", False))
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                self.assertEqual(memory.transcript(self.anchored(provider), self.root, home=self.user)["status"],
                                 "not-on-this-machine")
        base = Path(os.environ["XDG_DATA_HOME"]) / "opencode"
        base.mkdir(parents=True)
        (base / "opencode.db").write_bytes(b"this is not a database")
        self.assertEqual(memory.transcript(self.anchored("opencode"), self.root, home=self.user)["status"], "unreadable")

    def test_cli_hides_the_transcript_path(self):
        claude_fixture(self.user, self.root, ["hello", "hi there"])
        ident = self.anchored("claude").id
        code, body, _ = self.cli("memory", "transcript", ident, "--turns", "1")
        self.assertEqual((code, body["status"], len(body["turns"])), (0, "ok", 1))
        self.assertNotIn(str(self.user), json.dumps(body))
        code, out, _err = self.run_cli("memory", "transcript", ident, "--path", str(self.root))
        self.assertEqual(code, 0)
        self.assertIn("claude {}".format(SESSION), out)
        self.assertNotIn(str(self.user), out)


class PendingTest(CliCase):
    def test_claim_stamps_pending_and_clears_them(self):
        self.cli("memory", "add", "--title", "one")
        self.cli("memory", "add", "--title", "two")
        self.assertEqual(memory.pending_count(self.mem, self.root.resolve()), 2)
        result = memory.claim_pending(self.mem, self.summary, self.root.resolve(), "codex", SESSION,
                                      store=self.root, base=self.root)
        self.assertEqual(result, {"claimed": 2, "dropped": 0})
        self.assertEqual(self.summary.read_text().count("provider=codex session=" + SESSION), 2)
        self.assertEqual(memory.pending_count(self.mem, self.root.resolve()), 0)

    def test_claim_is_scoped_to_one_checkout(self):
        memory.record_pending(self.mem, "eabc", "/other/checkout", NOW)
        self.cli("memory", "add", "--title", "mine")
        memory.claim_pending(self.mem, self.summary, self.root.resolve(), "claude", SESSION, store=self.root, base=self.root)
        self.assertEqual(memory.pending_count(self.mem, "/other/checkout"), 1)

    def test_stale_pending_entries_expire_without_a_stamp(self):
        self.seed(entry_text("early", "a", "2026-12-10 01:00:00") + entry_text("late", "b", "2026-12-10 02:00:00"))
        for entry in memory.parse(self.summary.read_text()):
            memory.record_pending(self.mem, entry.id, "/c", NOW - timedelta(days=5))
        before = self.summary.read_text()
        result = memory.claim_pending(self.mem, self.summary, "/c", "claude", SESSION,
                                      store=self.root, base=self.root, now=NOW)
        self.assertEqual(result, {"claimed": 0, "dropped": 2})
        self.assertEqual(self.summary.read_text(), before)
        self.assertEqual(memory.pending_count(self.mem, "/c"), 0)

    def test_an_expired_item_does_not_block_a_fresh_one(self):
        self.seed(entry_text("old", "a", "2026-12-10 01:00:00") + entry_text("new", "b", "2026-12-15 01:00:00"))
        first, second = memory.parse(self.summary.read_text())
        memory.record_pending(self.mem, first.id, "/c", NOW - timedelta(days=5))
        memory.record_pending(self.mem, second.id, "/c", NOW - timedelta(minutes=5))
        result = memory.claim_pending(self.mem, self.summary, "/c", "claude", SESSION,
                                      store=self.root, base=self.root, now=NOW)
        self.assertEqual(result, {"claimed": 1, "dropped": 1})
        self.assertEqual(self.summary.read_text().count("provider=claude session=" + SESSION), 1)

    def test_bad_session_drops_without_stamping(self):
        self.cli("memory", "add", "--title", "one")
        before = self.summary.read_text()
        result = memory.claim_pending(self.mem, self.summary, self.root.resolve(), "claude", "", store=self.root, base=self.root)
        self.assertEqual((result["claimed"], result["dropped"]), (0, 1))
        self.assertEqual(self.summary.read_text(), before)

    def test_nothing_pending_is_a_no_op(self):
        self.assertEqual(memory.claim_pending(self.mem, self.summary, "/c", "claude", SESSION, store=self.root, base=self.root),
                         {"claimed": 0, "dropped": 0})

    def test_pending_file_is_machine_local(self):
        from devteam import paths
        self.assertTrue(paths.is_machine_local_record(memory.PENDING_NAME))


class StatusDoctorTest(CliCase):
    def test_status_counts(self):
        out_of_order = entry_text("older first", "a", "2026-12-01 09:00:00") + entry_text("newer second", "b", "2026-12-02 09:00:00")
        stub = ("## 2026-12-03 08:00:00 | Compaction occurrence\n"
                "<!-- devteam-session-checkpoint: id=s incomplete branch={} -->\n\n---\n\n").format(memory.branch_token("main"))
        self.seed(stub + out_of_order)
        (self.mem / "session-summary.archive.md").write_text(entry_text("archived", "z", "2025-01-01 09:00:00"), encoding="utf-8")
        code, body, _ = self.cli("memory", "status")
        self.assertEqual(code, 0)
        self.assertEqual((body["entries"], body["incomplete_stubs"], body["out_of_order"]), (2, 1, 1))
        self.assertEqual((body["cap"], body["archive"]), (30, {"present": True, "entries": 1}))
        self.assertGreater(body["bytes"], 0)
        self.assertEqual(body["pending_anchors"], 0)

    def test_status_without_files_is_zero(self):
        code, body, _ = self.cli("memory", "status")
        self.assertEqual((code, body["entries"], body["archive"]["present"]), (0, 0, False))

    def test_doctor_reports_a_warning_never_a_failure(self):
        self.seed(entry_text("older first", "a", "2026-12-01 09:00:00") + entry_text("newer second", "b", "2026-12-02 09:00:00"))
        report, findings = doctor.check_memory(self.root)
        self.assertEqual(report["out_of_order"], 1)
        self.assertEqual([f["level"] for f in findings], [doctor.WARN])
        self.seed("".join(entry_text("e{}".format(n), "x", (datetime(2026, 12, 14, 9) - timedelta(days=n)).strftime("%Y-%m-%d %H:%M:%S"))
                          for n in range(31)))
        self.assertTrue(doctor.check_memory(self.root)[0]["over_cap"])
        self.assertTrue(all(f["level"] == doctor.WARN for f in doctor.check_memory(self.root)[1]))

    def test_doctor_without_a_project_has_no_memory_block(self):
        self.assertIsNone(doctor.run(project_root=None)["memory"])


class ArchiveNeverWrittenTest(CliCase):
    def test_no_memory_operation_writes_the_archive(self):
        archive = self.mem / "session-summary.archive.md"
        archive.write_text(entry_text("Old kafka work", "kafka consumers rebalanced", "2025-01-02 09:00:00"), encoding="utf-8")
        os.utime(archive, (1_000_000, 1_000_000))
        archive.chmod(0o444)
        self.addCleanup(archive.chmod, 0o644)
        before = (archive.read_bytes(), archive.stat().st_mtime_ns)
        added = None
        self.seed("".join(entry_text("seed {}".format(n), "x", "2026-12-{:02d} 09:00:00".format(n + 1)) for n in range(30)))
        for n in range(3):  # past the default cap of 30, so rotation runs
            code, added, err = self.cli("memory", "add", "--title", "entry {}".format(n))
            self.assertEqual(code, 0, (added, err))
        self.assertLessEqual(self.cli("memory", "status")[1]["entries"], 30)
        self.assertEqual(self.cli("memory", "search", "kafka")[0], 0)
        self.assertEqual(self.cli("memory", "show", added["id"])[0], 0)
        self.assertEqual(self.cli("memory", "status")[0], 0)
        self.cli("memory", "transcript", added["id"])
        claimed = memory.claim_pending(self.mem, self.summary, str(self.root.resolve()), "claude", SESSION,
                                       store=self.root, base=self.root)
        self.assertIsNotNone(claimed)
        self.assertEqual((archive.read_bytes(), archive.stat().st_mtime_ns), before)
        self.assertEqual(stat_mode(archive), 0o444)


def stat_mode(path):
    return path.stat().st_mode & 0o777


class HardeningTest(CliCase):
    def test_a_committed_pointer_cannot_redirect_the_write_to_another_project(self):
        other = self.tmp / "otherproj" / ".dev-team-agents" / "user-data"
        other.mkdir(parents=True)
        victim = other / "session-summary.md"
        victim.write_text(entry_text("victim", "keep"), encoding="utf-8")
        before = victim.read_text(encoding="utf-8")
        pointers = self.root / ".dev-team-agents"
        (pointers / "memory-dir").write_text("../../otherproj/.dev-team-agents/user-data\n", encoding="utf-8")
        (pointers / "state-dir").write_text("../../otherproj/.dev-team-agents/user-data\n", encoding="utf-8")
        code, body, _ = self.cli("memory", "add", "--title", "mine")
        self.assertEqual(code, 0, body)
        self.assertEqual(victim.read_text(encoding="utf-8"), before)
        self.assertIn("mine", self.summary.read_text(encoding="utf-8"))

    def test_add_refuses_a_project_without_an_identity(self):
        (self.root / ".dev-team-agents" / "project.json").unlink()
        code, body, _ = self.cli("memory", "add", "--title", "nope")
        self.assertEqual(code, 2, body)
        self.assertFalse(self.summary.exists())

    def test_a_symlinked_memory_directory_is_refused(self):
        elsewhere = self.tmp / "elsewhere"
        elsewhere.mkdir()
        self.mem.rmdir()
        self.mem.symlink_to(elsewhere)
        code, body, _ = self.cli("memory", "add", "--title", "nope")
        self.assertNotEqual(code, 0, body)
        self.assertEqual(list(elsewhere.iterdir()), [])

    def test_a_pending_lock_failure_after_the_write_still_succeeds_with_a_warning(self):
        import argparse

        from devteam import cli
        from devteam.errors import ConflictError
        args = argparse.Namespace(path=str(self.root), title="kept", done=None, decisions=None, next=None, agent=None)
        with mock.patch.object(memory, "record_pending", side_effect=ConflictError("lock busy")):
            result, _human = cli.cmd_memory_add(args, None)
        self.assertIn("anchor_warning", result)
        self.assertIn("kept", self.summary.read_text(encoding="utf-8"))

    def test_search_folds_accents_and_total_counts_matches(self):
        self.seed(entry_text("Migra\u00e7\u00e3o do banco", "moved the schema", "2026-12-14 09:00:00")
                  + entry_text("Frontend", "buttons", "2026-12-13 09:00:00")
                  + entry_text("Docs", "readme", "2026-12-12 09:00:00"))
        code, body, _ = self.cli("memory", "search", "migracao")
        self.assertEqual(code, 0)
        self.assertEqual([r["title"] for r in body["results"]], ["Migra\u00e7\u00e3o do banco"])
        self.assertEqual((body["total"], body["corpus"]), (1, 3))
        code, body, _ = self.cli("memory", "search", "migra\u00e7\u00e3o")
        self.assertEqual(body["total"], 1)

    def test_codex_and_opencode_transcripts_are_scoped_to_the_project(self):
        elsewhere = self.tmp / "elsewhere-project"
        elsewhere.mkdir()
        for provider in ("codex", "opencode"):
            with self.subTest(provider=provider):
                FIXTURES[provider](self.user, elsewhere, ["hello", "hi"])
                self.seed(entry_text("Anchored", "stuff", anchor=memory.format_anchor(provider, SESSION)))
                entry = memory.parse(self.summary.read_text())[0]
                result = memory.transcript(entry, self.root, home=self.user)
                self.assertEqual((result["status"], result["turns"]), ("not-on-this-machine", []))

    def test_command_output_turns_are_noise(self):
        codex_fixture(self.user, self.root, ["<bash-stdout>ls</bash-stdout>", "a reply",
                                             "<local-command-stdout>x</local-command-stdout>", "real question"])
        self.seed(entry_text("Anchored", "stuff", anchor=memory.format_anchor("codex", SESSION)))
        result = memory.transcript(memory.parse(self.summary.read_text())[0], self.root, home=self.user)
        self.assertEqual([t["text"] for t in result["turns"]], ["a reply", "real question"])

    def test_the_opencode_database_path_is_percent_encoded(self):
        spaced = self.user / "share with space and #hash"
        with mock.patch.dict(os.environ, {"XDG_DATA_HOME": str(spaced)}):
            opencode_fixture(self.user, self.root, ["hello", "hi"])
            self.seed(entry_text("Anchored", "stuff", anchor=memory.format_anchor("opencode", SESSION)))
            result = memory.transcript(memory.parse(self.summary.read_text())[0], self.root, home=self.user)
        self.assertEqual(result["status"], "ok")


class LinkedWorktreeTest(CliCase):
    def test_add_from_a_linked_worktree_writes_the_main_checkout_summary(self):
        git = ["git", "-C", str(self.root), "-c", "user.email=t@example.invalid", "-c", "user.name=T"]
        subprocess.run(["git", "-C", str(self.root), "init", "-q"], check=True)
        (self.root / ".gitignore").write_text(".dev-team-agents/user-data/\n", encoding="utf-8")
        subprocess.run(git + ["add", ".gitignore", ".dev-team-agents/project.json"], check=True)
        subprocess.run(git + ["commit", "-qm", "init"], check=True)
        linked = self.tmp / "linked"
        subprocess.run(git + ["worktree", "add", "-qb", "feat/linked", str(linked)], check=True)
        self.addCleanup(lambda: subprocess.run(git + ["worktree", "remove", "--force", str(linked)], capture_output=True, check=False))
        self.assertTrue((linked / ".dev-team-agents" / "project.json").is_file())
        code, out, err = self.run_cli("memory", "add", "--path", str(linked), "--json",
                                      input_text=json.dumps({"title": "from linked", "done": "x"}))
        self.assertEqual(code, 0, err)
        self.assertIn("from linked", self.summary.read_text(encoding="utf-8"))
        self.assertFalse((linked / ".dev-team-agents" / "user-data" / "session-summary.md").exists())
        for checkout in (self.root, linked):
            code, out, err = self.run_cli("memory", "show", "--latest", "--branch", "feat/linked",
                                          "--path", str(checkout), "--json")
            self.assertEqual(code, 0, err)
            self.assertIn("from linked", out)

    @staticmethod
    def project_json(project_id):
        return json.dumps({"schema": 1, "project_id": project_id, "layout": 1, "context_paths": ["docs"]})

    def test_a_committed_symlink_cannot_move_a_nested_project_into_another_project(self):
        other = self.tmp / "other"
        (other / ".dev-team-agents" / "user-data").mkdir(parents=True)
        (other / ".dev-team-agents" / "project.json").write_text(
            self.project_json("cccccccc-2222-4333-8444-555555555555"), encoding="utf-8")
        git = ["git", "-C", str(self.root), "-c", "user.email=t@example.invalid", "-c", "user.name=T"]
        subprocess.run(["git", "-C", str(self.root), "init", "-q"], check=True)
        sub = self.root / "sub" / ".dev-team-agents"
        sub.mkdir(parents=True)
        (sub / "project.json").write_text(self.project_json("bbbbbbbb-2222-4333-8444-555555555555"), encoding="utf-8")
        subprocess.run(git + ["add", "-A", ".dev-team-agents/project.json", "sub"], check=True)
        subprocess.run(git + ["commit", "-qm", "init"], check=True)
        linked = self.tmp / "linked-symlink"
        subprocess.run(git + ["worktree", "add", "-qb", "feat/symlink", str(linked)], check=True)
        self.addCleanup(lambda: subprocess.run(git + ["worktree", "remove", "--force", str(linked)], capture_output=True, check=False))
        shutil.rmtree(self.root / "sub")
        (self.root / "sub").symlink_to("../other")
        subprocess.run(git + ["add", "-A", "sub"], check=True)
        subprocess.run(git + ["commit", "-qm", "link"], check=True)
        self.assertEqual(memory.storage_root(linked / "sub"), self.root.resolve())

    def test_a_crafted_gitfile_cannot_redirect_the_store_to_another_repository(self):
        victim = self.tmp / "victim"
        subprocess.run(["git", "init", "-q", str(victim)], check=True)
        (victim / ".dev-team-agents" / "user-data").mkdir(parents=True)
        (victim / ".dev-team-agents" / "project.json").write_text(
            self.project_json("11111111-2222-4333-8444-555555555555"), encoding="utf-8")
        evil = self.tmp / "evil"
        (evil / ".dev-team-agents").mkdir(parents=True)
        (evil / ".dev-team-agents" / "project.json").write_text(
            self.project_json("aaaaaaaa-2222-4333-8444-555555555555"), encoding="utf-8")
        fake = evil / ".gm"
        fake.mkdir()
        (fake / "HEAD").write_text("ref: refs/heads/main\n", encoding="utf-8")
        (fake / "commondir").write_text("../../victim/.git\n", encoding="utf-8")
        (fake / "gitdir").write_text(str(evil / ".git") + "\n", encoding="utf-8")
        (evil / ".git").write_text("gitdir: .gm\n", encoding="utf-8")
        self.assertEqual(memory.storage_root(evil), evil.resolve())
