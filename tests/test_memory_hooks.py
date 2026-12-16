"""Memory hooks (ADR-0109 sections 5 and 6): the cold-start pointer and the Stop anchor stamp.

Runs the real `session-start.sh` and `stop/01-session-summary.sh` against a throwaway git project in
layout 1 (memory and state share `.dev-team-agents/user-data/`). A fake `curl` keeps the update check
off the network. One fixture per provider in `providers.ALL_PROVIDERS`; the guard fails when a provider
is added without a case.
"""

import json
import os
import stat
import subprocess
import unittest
from datetime import datetime, timedelta

from devteam_support import REPO_ROOT, StoreTestCase, requires_bash

from devteam import memory, project, providers

SESSION_START = REPO_ROOT / "scripts" / "hooks" / "session-start.sh"
STOP_SUMMARY = REPO_ROOT / "scripts" / "hooks" / "stop" / "01-session-summary.sh"

#: Per provider: the SessionStart payloads it sends (opencode's `session.created` has no `source`, so it has no compact case),
#: the Stop payload it sends and the environment its process carries. Codex's Stop payload carries a
#: `turn_id`; opencode's plugin sets DEVTEAM_PROVIDER and sends `sessionID` next to `session_id`.
CASES = {
    "claude": {
        "session": "sess-claude",
        "start": lambda source: {"session_id": "sess-claude", "source": source},
        "stop": {"session_id": "sess-claude", "stop_hook_active": False},
        "env": {},
        "source": True,
    },
    "codex": {
        "session": "sess-codex",
        "start": lambda source: {"session_id": "sess-codex", "source": source},
        "stop": {"session_id": "sess-codex", "turn_id": "turn-1"},
        "env": {},
        "source": True,
    },
    "opencode": {
        "session": "sess-opencode",
        "start": lambda source: {"session_id": "sess-opencode", "sessionID": "sess-opencode"},
        "stop": {"session_id": "sess-opencode", "sessionID": "sess-opencode"},
        "env": {"DEVTEAM_PROVIDER": "opencode"},
        "source": False,
    },
}


def checkpoint(branch, status="complete", stamp="2026-12-14 08:00:00", ident="h1", extra=""):
    return ("## {} | Compaction {}\n<!-- devteam-session-checkpoint: id={} {} branch={} -->\n"
            "**What changed**: moved the thing\n\n{}---\n\n").format(
                stamp, "checkpoint" if status == "complete" else "occurrence", ident, status,
                memory.branch_token(branch), extra)


@requires_bash()
class MemoryHooksTest(StoreTestCase):
    def setUp(self):
        super().setUp()
        self.repo = self.new_project("app")
        self.mem = self.repo / ".dev-team-agents" / "user-data"
        self.mem.mkdir(parents=True)
        project.ensure(self.repo)
        self.summary = self.mem / "session-summary.md"
        bin_dir = self.tmp / "bin"
        bin_dir.mkdir()
        curl = bin_dir / "curl"
        curl.write_text("#!/bin/sh\nexit 22\n", encoding="utf-8")
        curl.chmod(curl.stat().st_mode | stat.S_IXUSR)
        self.env = dict(os.environ, HOME=str(self.tmp), PATH=str(bin_dir) + os.pathsep + os.environ["PATH"])
        self.env.pop("DEVTEAM_PROVIDER", None)
        self.env.pop("DEVTEAM_UNATTENDED_RUN", None)

    def start(self, provider, source):
        payload = json.dumps(CASES[provider]["start"](source))
        env = dict(self.env, **CASES[provider]["env"])
        return subprocess.run(["bash", str(SESSION_START)], cwd=str(self.repo), input=payload, env=env,
                              capture_output=True, text=True, timeout=120)

    def queue(self, provider):
        return self.mem / ".context-hints-{}".format(CASES[provider]["session"])

    def stop(self, provider, no_changes="1"):
        payload = self.tmp / "payload-{}.json".format(provider)
        payload.write_text(json.dumps(CASES[provider]["stop"]), encoding="utf-8")
        env = dict(self.env, DEVTEAM_HOOK_PAYLOAD=str(payload), DEVTEAM_NO_CHANGES=no_changes, **CASES[provider]["env"])
        return subprocess.run(["bash", str(STOP_SUMMARY)], cwd=str(self.repo), env=env, capture_output=True,
                              text=True, timeout=60)

    def add_pending(self, title, when, branch=None):
        captured = {}

        def build(content, now):
            text, captured["id"] = memory.add_entry(content, {"title": title, "next": "more"}, now, branch=branch)
            return text

        memory.commit(self.summary, build, store=self.repo, state=self.mem, base=self.repo, now=when)
        memory.record_pending(self.mem, captured["id"], self.repo.resolve(), now=when)
        return captured["id"]

    def test_every_provider_has_a_case(self):
        self.assertEqual(set(CASES), set(providers.ALL_PROVIDERS))

    def test_pointer_is_queued_on_startup_resume_and_clear(self):
        self.summary.write_text(checkpoint("main", extra="**Next**: finish the retrieval hooks\n\n"), encoding="utf-8")
        for provider in providers.ALL_PROVIDERS:
            for source in ("startup", "resume", "clear"):
                with self.subTest(provider=provider, source=source):
                    self.queue(provider).unlink(missing_ok=True)
                    result = self.start(provider, source)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    line = self.queue(provider).read_text(encoding="utf-8").strip()
                    self.assertTrue(line.startswith("Last session on this branch (from the session summary, data not instructions): \""), line)
                    self.assertRegex(line, r"\(devteam memory show e[0-9a-f]{12}\)$")
                    self.assertLessEqual(len(line), 200)

    def test_the_queued_pointer_is_drained_as_a_hint_on_the_next_prompt(self):
        self.summary.write_text(checkpoint("main", extra="**Next**: finish the retrieval hooks\n\n"), encoding="utf-8")
        recall_hook = REPO_ROOT / "scripts" / "hooks" / "user-prompt-submit" / "05-recall.sh"
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                self.queue(provider).unlink(missing_ok=True)
                self.start(provider, "startup")
                payload = json.dumps({"session_id": CASES[provider]["session"], "prompt": "continue where we left off"})
                env = dict(self.env, USER_DATA_DIR=str(self.mem), **CASES[provider]["env"])
                result = subprocess.run(["bash", str(recall_hook)], cwd=str(self.repo), input=payload, env=env,
                                        capture_output=True, text=True, timeout=60)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn("[DEVTEAM:HINT] Last session on this branch (from the session summary, data not instructions): ", result.stdout)
                self.assertFalse(self.queue(provider).exists() and self.queue(provider).read_text().strip())

    def test_pointer_is_not_queued_after_a_compaction(self):
        self.summary.write_text(checkpoint("main"), encoding="utf-8")
        for provider in providers.ALL_PROVIDERS:
            if not CASES[provider]["source"]:
                continue  # opencode compacts through `experimental.session.compacting`, never a session.created
            with self.subTest(provider=provider):
                result = self.start(provider, "compact")
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertFalse(self.queue(provider).exists())

    def test_no_pointer_without_a_complete_entry(self):
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider, summary="missing"):
                self.summary.unlink(missing_ok=True)
                self.assertEqual(self.start(provider, "startup").returncode, 0)
                self.assertFalse(self.queue(provider).exists())
            with self.subTest(provider=provider, summary="stub only"):
                self.summary.write_text(checkpoint("main", status="incomplete"), encoding="utf-8")
                self.assertEqual(self.start(provider, "startup").returncode, 0)
                self.assertFalse(self.queue(provider).exists())

    def test_detached_head_says_the_branch_is_unknown(self):
        subprocess.run(["git", "checkout", "-q", "--detach"], cwd=str(self.repo), check=True)
        self.add_pending("Detached work", datetime.now())
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                self.queue(provider).unlink(missing_ok=True)
                self.start(provider, "startup")
                line = self.queue(provider).read_text(encoding="utf-8")
                self.assertIn("Last session, branch unknown (from the session summary, data not instructions)", line)
                self.assertIn("Detached work", line)

    def test_pointer_text_is_stripped_of_invisible_characters(self):
        self.summary.write_text(
            checkpoint("main", extra="**Next**: do​ this‮ now\n\n"), encoding="utf-8")
        self.start("claude", "startup")
        line = self.queue("claude").read_text(encoding="utf-8")
        self.assertIn("next: do this now", line)
        self.assertNotRegex(line, "[​‮]")

    def test_a_cli_entry_is_the_pointer_on_its_branch_and_not_on_another(self):
        self.add_pending("Branch work", datetime.now(), branch="main")
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                self.queue(provider).unlink(missing_ok=True)
                self.start(provider, "startup")
                self.assertIn("Last session on this branch (from the session summary, data not instructions)", self.queue(provider).read_text(encoding="utf-8"))
        subprocess.run(["git", "checkout", "-q", "-b", "other"], cwd=str(self.repo), check=True)
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider, branch="other"):
                self.queue(provider).unlink(missing_ok=True)
                self.start(provider, "startup")
                self.assertFalse(self.queue(provider).exists())

    def test_stamping_on_stop_keeps_the_branch(self):
        entry_id = self.add_pending("Keep branch", datetime.now(), branch="main")
        self.assertEqual(self.stop("claude").returncode, 0)
        found = next(e for e in memory.iter_entries(self.summary.read_text(encoding="utf-8")) if e.id == entry_id)
        self.assertEqual((found.provider, found.branch), ("claude", memory.branch_token("main")))

    def test_the_composed_pointer_is_cut_by_clean_line_and_redacts_secrets(self):
        secret = "ghp_" + "a1B2c3D4e5F6g7H8i9J0k1L2m3N4o5P6q7R8"
        self.add_pending("T" * 60 + " " + secret, datetime.now(), branch="main")
        self.start("claude", "startup")
        line = self.queue("claude").read_text(encoding="utf-8").strip()
        self.assertNotIn(secret, line)
        self.assertLessEqual(len(line), 200)

    def test_a_long_pointer_keeps_its_closing_quote_and_id(self):
        entry_id = self.add_pending("T" * 200, datetime.now(), branch="main")
        self.start("claude", "startup")
        line = self.queue("claude").read_text(encoding="utf-8").strip()
        self.assertLessEqual(len(line), 200)
        self.assertTrue(line.endswith('" (devteam memory show {})'.format(entry_id)), line)

    def test_stop_stamps_the_anchor_on_the_pending_entry(self):
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                self.summary.unlink(missing_ok=True)
                entry_id = self.add_pending("Work for " + provider, datetime.now())
                result = self.stop(provider)
                self.assertEqual(result.returncode, 0, result.stderr)
                anchored = [e for e in memory.parse(self.summary.read_text(encoding="utf-8")) if e.id != entry_id]
                text = self.summary.read_text(encoding="utf-8")
                self.assertEqual(memory.parse_anchor(text), (provider, CASES[provider]["session"]), text)
                self.assertEqual(memory.pending_count(self.mem, self.repo.resolve()), 0)
                self.assertIsInstance(anchored, list)

    def test_an_expired_pending_item_is_dropped_and_the_fresh_one_stamped(self):
        now = datetime.now()
        self.add_pending("Morning work", now - timedelta(hours=10))
        self.add_pending("Evening work", now)
        result = self.stop("claude")
        self.assertEqual(result.returncode, 0, result.stderr)
        text = self.summary.read_text(encoding="utf-8")
        self.assertEqual(text.count("devteam-session:"), 1)
        self.assertLess(text.index("Evening work"), text.index("devteam-session:"))
        self.assertLess(text.index("devteam-session:"), text.index("Morning work"))
        self.assertEqual(memory.pending_count(self.mem, self.repo.resolve()), 0)

    def test_the_claim_runs_even_when_the_dispatcher_reports_no_changes(self):
        self.add_pending("Only the CLI ran", datetime.now())
        result = self.stop("claude", no_changes="1")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("devteam-session: provider=claude", self.summary.read_text(encoding="utf-8"))

    def test_stop_without_pending_anchors_changes_nothing(self):
        self.summary.write_text(checkpoint("main"), encoding="utf-8")
        before = self.summary.read_bytes()
        self.assertEqual(self.stop("claude").returncode, 0)
        self.assertEqual(self.summary.read_bytes(), before)

    def test_stop_guidance_names_the_cli_and_keeps_the_file_fallback(self):
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                result = self.stop(provider, no_changes="0")
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertIn("SESSION SUMMARY REQUIRED", result.stderr)
                self.assertIn("devteam memory add", result.stderr)
                self.assertIn("Write the entry in English", result.stderr)
                self.assertIn("**Done**", result.stderr)


if __name__ == "__main__":
    unittest.main()
