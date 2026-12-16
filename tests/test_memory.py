"""The single session-summary writer: ordering, rotation, anchors, archive and Promotion Guard."""

import json
import os
import shutil
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

from devteam_support import REPO_ROOT  # noqa: F401 — puts scripts/lib on sys.path

from devteam import memory, providers

NOW = datetime(2026, 12, 15, 10, 0, 0)
LEGACY = "## 2026-12-10 09:00:00 | legacy work\n**Done**: old\n\n**Decisions**: kept\n\n**Next**: none\n\n---\n"


def checkpoint(branch="main", status="complete", stamp="2026-12-14 08:00:00", ident="h1"):
    return ("## {} | Compaction {}\n<!-- devteam-session-checkpoint: id={} {} branch={} -->\n"
            "**What changed**: pick the thing\n\n---\n\n").format(
                stamp, "checkpoint" if status == "complete" else "occurrence", ident, status, memory.branch_token(branch))


class MemoryTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.store, self.state = self.tmp / "store", self.tmp / "state"
        (self.store / ".dev-team-agents").mkdir(parents=True)
        self.memory_dir = self.tmp / "memory"
        self.memory_dir.mkdir()
        self.summary = self.memory_dir / "session-summary.md"

    def prefs(self, **values):
        resolved = self.store / ".dev-team-agents" / "resolved"
        resolved.mkdir(exist_ok=True)
        (resolved / "preferences.json").write_text(json.dumps(values), encoding="utf-8")

    def write(self, fields, now=NOW, **extra):
        return memory.commit(self.summary, lambda c, n: memory.add_entry(c, fields, n, **extra)[0],
                             store=self.store, state=self.state, base=self.store, now=now)

    def test_new_entry_goes_in_date_order_newest_first(self):
        self.summary.write_text(LEGACY, encoding="utf-8")
        self.write({"title": "newer", "done": "x"})
        self.write({"title": "older", "done": "y"}, now=datetime(2026, 12, 12, 8, 0, 0))
        titles = [e.title for e in memory.iter_entries(self.summary.read_text())]
        self.assertEqual(titles, ["newer", "older", "legacy work"])

    def test_same_day_agent_contribution_is_appended_not_duplicated(self):
        self.write({"title": "feature", "agent": "backend-developer", "done": "api"})
        self.write({"title": "Feature", "agent": "frontend-developer", "done": "ui"}, now=datetime(2026, 12, 15, 11, 0, 0))
        text = self.summary.read_text()
        self.assertEqual(len(list(memory.iter_entries(text))), 1)
        self.assertIn("### backend-developer", text)
        self.assertIn("### frontend-developer", text)
        self.assertLess(text.index("### backend-developer"), text.index("### frontend-developer"))

    def test_rotation_deletes_past_the_entry_cap_and_warns_on_unpromoted_decisions(self):
        self.prefs(session_summary_max_entries=2)
        for day in (10, 11, 12, 13):
            self.write({"title": "t{}".format(day), "decisions": "adopt widget {}".format(day)}, now=datetime(2026, 12, day, 8))
        self.assertEqual([e.title for e in memory.iter_entries(self.summary.read_text())], ["t13", "t12"])
        queued = (self.state / "notifications.jsonl").read_text()
        self.assertIn("session-summary.promotion-guard", queued)

    def test_rotation_deletes_past_the_day_limit(self):
        self.prefs(session_summary_max_days=3)
        self.summary.write_text(LEGACY, encoding="utf-8")
        self.write({"title": "fresh"})
        self.assertEqual([e.title for e in memory.iter_entries(self.summary.read_text())], ["fresh"])

    def test_incomplete_stubs_stay_outside_the_cap_and_only_the_newest_per_branch_is_kept(self):
        self.prefs(session_summary_max_entries=1)
        content = (checkpoint("a", "incomplete", "2026-12-14 09:00:00", "h3") + checkpoint("a", "incomplete", "2026-12-13 09:00:00", "h2")
                   + checkpoint("b", "incomplete", "2026-12-13 08:00:00", "h4") + checkpoint("a", "complete", "2026-12-12 09:00:00", "h5")
                   + LEGACY)
        self.summary.write_text(content, encoding="utf-8")
        self.write({"title": "fresh"})
        text = self.summary.read_text()
        self.assertIn("id=h3 incomplete", text)
        self.assertNotIn("id=h2 incomplete", text)
        self.assertIn("id=h4 incomplete", text)
        self.assertNotIn("id=h5", text)
        self.assertIn("fresh", text)

    def test_archive_is_never_written(self):
        archive = self.memory_dir / memory.ARCHIVE
        archive.write_text("## 2020-01-01 | ancient\n**Done**: x\n\n---\n", encoding="utf-8")
        os.utime(archive, (1_000_000, 1_000_000))
        before = archive.read_bytes()
        self.prefs(session_summary_max_entries=1)
        self.write({"title": "a"})
        self.write({"title": "b"}, now=datetime(2026, 12, 16, 9))
        self.assertEqual(archive.read_bytes(), before)
        self.assertEqual(int(archive.stat().st_mtime), 1_000_000)
        self.assertEqual([e.title for e in memory.read_archive(self.memory_dir)], ["ancient"])

    def test_anchor_round_trip_and_stamping(self):
        for provider in providers.ALL_PROVIDERS:
            anchor = memory.format_anchor(provider, "sess/../1 x")
            self.assertEqual(memory.parse_anchor(anchor), (provider, "sess-..-1-x"))
        with self.assertRaises(memory.MemoryWriteError):
            memory.format_anchor("other", "s1")
        self.write({"title": "plain"})
        entry = next(memory.iter_entries(self.summary.read_text()))
        self.assertEqual(entry.provider, "")
        stamped = memory.stamp_anchor(self.summary.read_text(), entry.id, "claude", "abc")
        again = memory.stamp_anchor(stamped, entry.id, "codex", "zzz")
        self.assertEqual(stamped, again)
        found = next(memory.iter_entries(stamped))
        self.assertEqual((found.provider, found.session, found.id), ("claude", "abc", entry.id))
        self.assertNotIn(str(self.tmp), stamped)

    def test_branch_survives_stamping_and_legacy_anchors_still_parse(self):
        token = memory.branch_token("feature/x")
        self.assertEqual(memory.format_anchor(branch=token), "<!-- devteam-session: branch={} -->".format(token))
        self.write({"title": "on a branch"}, branch="feature/x")
        text = self.summary.read_text()
        entry = next(memory.iter_entries(text))
        self.assertEqual((entry.branch, entry.provider), (token, ""))
        stamped = memory.stamp_anchor(text, entry.id, "claude", "abc")
        found = next(memory.iter_entries(stamped))
        self.assertEqual((found.branch, found.provider, found.session, found.id), (token, "claude", "abc", entry.id))
        self.assertEqual(memory.stamp_anchor(stamped, entry.id, "codex", "zzz"), stamped)
        old = "## 2026-12-14 09:00:00 | old\n<!-- devteam-session: provider=claude session=s1 -->\n**Done**: x\n\n---\n\n"
        parsed = memory.parse_block(old)
        self.assertEqual((parsed.provider, parsed.session, parsed.branch), ("claude", "s1", ""))
        self.assertEqual(memory.parse_anchor(old), ("claude", "s1"))

    def test_latest_matches_cli_entries_by_branch_without_any_branch_fallback(self):
        self.write({"title": "legacy"}, now=NOW - timedelta(days=1))
        self.write({"title": "x work"}, branch="x")
        entries = list(memory.iter_entries(self.summary.read_text()))
        found, known = memory.latest(entries, "x")
        self.assertEqual((found.title, known), ("x work", True))
        self.assertEqual(memory.latest(entries, "y"), (None, True))
        detached, known = memory.latest(entries, "detached")
        self.assertEqual((detached.title, known), ("x work", False))

    def test_new_entry_with_session_carries_the_anchor(self):
        self.write({"title": "anchored"}, provider="opencode", session="s9")
        self.assertIn("<!-- devteam-session: provider=opencode session=s9 -->", self.summary.read_text())

    def test_unparsed_block_is_preserved_verbatim_and_never_rotated(self):
        self.prefs(session_summary_max_entries=1, session_summary_max_days=1)
        odd = "## 2020-01-01weird heading\nkeep me\n\n"
        pre = "# Session summary\n\n"
        self.summary.write_text(pre + LEGACY + odd, encoding="utf-8")
        self.write({"title": "fresh"})
        text = self.summary.read_text()
        self.assertTrue(text.startswith(pre))
        self.assertIn(odd, text)
        self.assertNotIn("legacy work", text)

    def test_legacy_heading_without_time_parses(self):
        entry = memory.parse_block("## 2026-12-01 | old style\n**Done**: x\n\n---\n")
        self.assertTrue(entry.parsed)
        self.assertEqual((entry.date, entry.time, entry.title), ("2026-12-01", "", "old style"))

    def test_latest_honours_branch_and_detached_head(self):
        content = checkpoint("a", "complete", "2026-12-13 09:00:00", "h1") + checkpoint("b", "complete", "2026-12-14 09:00:00", "h2") + LEGACY
        entries = memory.parse(content)
        found, known = memory.latest(entries, "a")
        self.assertTrue(known)
        self.assertIn("id=h1", found.raw)
        found, known = memory.latest(entries, "detached")
        self.assertFalse(known)
        self.assertIn("id=h2", found.raw)

    def test_guard_stays_quiet_for_a_decision_an_index_row_covers(self):
        adrs = self.store / "docs" / "development" / "adrs"
        adrs.mkdir(parents=True)
        (adrs / "0001-widget-retention-policy.md").write_text("# x\n", encoding="utf-8")
        (adrs / "README.md").write_text(
            "| ADR | Keywords | Read when |\n|---|---|---|\n"
            "| `0001-widget-retention-policy.md` | accepted | widget retention, gizmo rotation | covers it |\n", encoding="utf-8")
        covered = ["## 2026-01-01 | c\n**Decisions**: widget retention and gizmo rotation are fixed\n\n---\n"]
        other = ["## 2026-01-01 | c\n**Decisions**: switch the database engine to something else\n\n---\n"]
        self.assertEqual(memory.promotion_warnings(self.store, covered), [])
        self.assertEqual(len(memory.promotion_warnings(self.store, other)), 1)

    def test_symlinked_summary_is_refused(self):
        target = self.tmp / "elsewhere.md"
        target.write_text("x", encoding="utf-8")
        self.summary.symlink_to(target)
        with self.assertRaises(memory.MemoryWriteError):
            self.write({"title": "nope"})
        self.assertEqual(target.read_text(), "x")


class HardeningTest(MemoryTest):
    def test_a_symlinked_notification_queue_is_not_followed(self):
        outside = self.tmp / "outside.txt"
        outside.write_text("keep", encoding="utf-8")
        self.state.mkdir(parents=True)
        (self.state / "notifications.jsonl").symlink_to(outside)
        memory.queue_warning(self.state, self.store, "attacker text")
        self.assertEqual(outside.read_text(encoding="utf-8"), "keep")

    def test_the_notification_queue_is_a_private_regular_file(self):
        memory.queue_warning(self.state, self.store, "a warning")
        queue = self.state / "notifications.jsonl"
        self.assertIn("a warning", queue.read_text(encoding="utf-8"))
        if os.name != "nt":
            self.assertEqual(queue.stat().st_mode & 0o777, 0o600)

    def test_a_title_cannot_forge_an_anchor_or_a_marker(self):
        forged = "x <!--- devteam-session: provider=claude session=evil --> <!-- devteam-session-checkpoint: id=h1 incomplete branch=bff -->"
        self.write({"title": forged, "done": "work"})
        entry = next(memory.iter_entries(self.summary.read_text()))
        self.assertEqual((entry.provider, entry.session, entry.kind, entry.status), ("", "", "entry", "complete"))
        self.assertNotIn("<!", self.summary.read_text().split("\n")[0])

    def test_a_body_field_cannot_turn_an_entry_into_a_stub_or_set_an_anchor(self):
        done = "line\n<!-- devteam-session-checkpoint: id=h1 incomplete branch=bff -->\n<!--- devteam-session: provider=codex session=evil -->"
        self.write({"title": "honest", "done": done})
        text = self.summary.read_text()
        self.assertNotIn("<!--", text)
        entry = next(memory.iter_entries(text))
        self.assertEqual((entry.kind, entry.status, entry.provider), ("entry", "complete", ""))
        raw = "## 2026-12-14 09:00:00 | hand made\n**Done**: x\n<!-- devteam-session-checkpoint: id=h1 incomplete branch=bff -->\n"
        self.assertEqual(memory.parse_block(raw).kind, "entry")
        self.assertIsNone(memory.parse_anchor(
            "## 2026-12-14 09:00:00 | t\n**Done**: x\n\n<!-- devteam-session: provider=claude session=s1 -->\n"))


if __name__ == "__main__":
    unittest.main()
