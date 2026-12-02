"""The session-touched recorder (PostToolUse 05) and its Stop-side consumer.

The hook runs for real against a throwaway git repository and a scratch state directory, fed
each provider's edit payload and Stop payload. The ADR-scope Stop check (03h) is the consumer
under test: a path only another session edited must not be blamed on this one.
"""

import json
import os
import subprocess
import time

import copy

from devteam_support import REPO_ROOT, StoreTestCase, make_git_project, requires_bash

from devteam import providers

RECORDER = REPO_ROOT / "scripts" / "hooks" / "post-tool-use" / "05-session-touched.sh"
SCOPE = REPO_ROOT / "scripts" / "hooks" / "stop" / "03h-adr-scope-check.sh"
ADR_DIR = "docs/development/adrs"
ADR = "# ADR: bind\n\n**Status:** Accepted\n**Applies to:** `src/*.py`\n"


def _patch(rels):
    return "*** Begin Patch\n" + "".join("*** Update File: {}\n@@\n-x\n+y\n".format(r) for r in rels) + "*** End Patch\n"


def _claude(root, rels, session):
    return {"hook_event_name": "PostToolUse", "session_id": session, "tool_name": "Write",
            "tool_input": {"file_path": str(root / rels[0])}}


def _codex(root, rels, session):
    return {"hook_event_name": "PostToolUse", "session_id": session, "tool_name": "apply_patch",
            "tool_input": {"command": _patch(rels)}}


def _opencode(root, rels, session):
    return {"sessionID": session, "tool": "edit", "args": {"filePath": str(root / rels[0])}}


def _opencode_patch(root, rels, session):
    return {"sessionID": session, "tool": "patch", "args": {"patchText": _patch(rels)}}


#: Every edit payload shape each provider sends, with the paths it names for the input
#: ["src/a.py", "src/b.py"]. The parity guard fails when a provider is added without a case.
EDIT_PAYLOADS = {
    "claude": [(_claude, ["src/a.py"])],
    "codex": [(_codex, ["src/a.py", "src/b.py"])],
    "opencode": [(_opencode, ["src/a.py"]), (_opencode_patch, ["src/a.py", "src/b.py"])],
}

#: The session key of each provider's Stop payload.
STOP_PAYLOADS = {
    "claude": [lambda s: {"session_id": s, "hook_event_name": "Stop", "stop_hook_active": False}],
    "codex": [lambda s: {"session_id": s, "hook_event_name": "Stop", "turn_id": "t1"}],
    "opencode": [lambda s: {"session_id": s, "session_title": "x"}, lambda s: {"sessionID": s},
                 lambda s: {"sessionId": s}],
}


CODEX_FIXTURE = REPO_ROOT / "tests" / "fixtures" / "codex-0.160-hook-payloads.json"


def _codex_child_edit(root, rels, parent, child):
    """A Codex subagent's apply_patch: the parent's session_id plus the child's own agent_id,
    in the shape tests/fixtures/codex-0.160-hook-payloads.json pins for a child tool call."""
    pinned = [p for p in json.loads(CODEX_FIXTURE.read_text(encoding="utf-8"))
              if p.get("hook_event_name") == "PostToolUse" and p.get("agent_id")][0]
    payload = copy.deepcopy(pinned)
    payload.update({"session_id": parent, "agent_id": child, "tool_name": "apply_patch",
                    "tool_input": {"command": _patch(rels)}})
    return payload


#: A subagent's edit payload per provider, and the session it must be recorded under. Claude Code
#: shares the parent's session_id; Codex sends the parent's plus its own agent_id; opencode's child
#: session has its own id, so the plugin adds root_session_id. Fails when a provider has no case.
SUBAGENT_PAYLOADS = {
    "claude": lambda root, rels, parent, child: {
        "hook_event_name": "PostToolUse", "session_id": parent, "agent_id": child, "tool_name": "Edit",
        "tool_input": {"file_path": str(root / rels[0])}},
    "codex": _codex_child_edit,
    "opencode": lambda root, rels, parent, child: {
        "sessionID": child, "root_session_id": parent, "tool": "edit", "args": {"filePath": str(root / rels[0])}},
}


#: A payload whose nested tool arguments carry a `root_session_id` key, per provider, and the
#: session it must be recorded under anyway: a nested key is data, not the plugin's field.
NESTED_ROOT_PAYLOADS = {
    "claude": lambda root, session: {"session_id": session, "tool_name": "Write",
                                     "tool_input": {"file_path": str(root / "src/a.py"), "root_session_id": "evil"}},
    "codex": lambda root, session: {"session_id": session, "tool_name": "apply_patch",
                                    "tool_input": {"command": _patch(["src/a.py"]), "root_session_id": "evil"}},
    "opencode": lambda root, session: {"sessionID": session, "tool": "edit",
                                       "args": {"filePath": str(root / "src/a.py"), "root_session_id": "evil"}},
}


@requires_bash()
class SessionTouchedTest(StoreTestCase):
    def setUp(self):
        super().setUp()
        self.raw_repo = make_git_project(self.tmp / "app")
        self.repo = self.raw_repo.resolve()
        (self.repo / ADR_DIR).mkdir(parents=True)
        (self.repo / ADR_DIR / "0001-bind.md").write_text(ADR, encoding="utf-8")
        (self.repo / "src").mkdir()
        self.state = self.tmp / "state"
        self.env = dict(os.environ, USER_DATA_DIR=str(self.state))
        self.env.pop("DEVTEAM_NO_CHANGES", None)

    def worktree(self, name="app-wt"):
        tree = (self.tmp / name).resolve()
        subprocess.run(["git", "worktree", "add", "-q", "-b", name, str(tree)], cwd=str(self.repo),
                       check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        (tree / "src").mkdir(exist_ok=True)
        return tree

    def record(self, payload, cwd=None, raw=None):
        data = raw if raw is not None else json.dumps(payload, separators=(",", ":")).encode()
        return subprocess.run(["bash", str(RECORDER)], cwd=str(cwd or self.repo), env=self.env,
                              input=data, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=20)

    def records(self):
        directory = self.state / ".session-touched"
        return sorted(directory.glob("*")) if directory.exists() else []

    def stop(self, session, *touched, cwd=None, payload=None):
        path = self.tmp / "stop-payload.json"
        body = payload if payload is not None else ({"session_id": session} if session else {"hook_event_name": "Stop"})
        path.write_text(json.dumps(body), encoding="utf-8")
        touched_file = self.tmp / "stop-touched.txt"
        touched_file.write_text("\n".join(touched), encoding="utf-8")
        env = dict(self.env, DEVTEAM_TOUCHED_COMPUTED="1", DEVTEAM_HOOK_PAYLOAD=str(path))
        env.pop("DEVTEAM_TOUCHED_PATHS", None)
        # Keep the 15,000-path stress input out of exec's per-environment-variable size limit.
        result = subprocess.run(["bash", "-c", 'DEVTEAM_TOUCHED_PATHS="$(cat "$1")"; . "$2"',
                                 "adr-scope-test", str(touched_file), str(SCOPE)], cwd=str(cwd or self.repo), env=env,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=20)
        return result.returncode, result.stderr.decode()

    def test_every_provider_has_a_payload_case(self):
        self.assertEqual(set(EDIT_PAYLOADS), set(providers.ALL_PROVIDERS))
        self.assertEqual(set(STOP_PAYLOADS), set(providers.ALL_PROVIDERS))

    def test_the_recorder_parses_each_providers_payload(self):
        for provider in providers.ALL_PROVIDERS:
            for build, expected in EDIT_PAYLOADS[provider]:
                with self.subTest(provider=provider, payload=build.__name__):
                    session = "s-%s-%s" % (provider, build.__name__.strip("_"))
                    result = self.record(build(self.repo, ["src/a.py", "src/b.py"], session))
                    self.assertEqual((result.returncode, result.stdout, result.stderr), (0, b"", b""))
                    record = self.state / ".session-touched" / session
                    self.assertEqual(record.read_text(encoding="utf-8").split(), expected)

    def test_each_providers_stop_payload_names_the_session(self):
        for provider in providers.ALL_PROVIDERS:
            for number, build in enumerate(STOP_PAYLOADS[provider]):
                with self.subTest(provider=provider, shape=number):
                    self.setUp()
                    self.record(_claude(self.repo, ["src/theirs.py"], "other"))
                    self.assertEqual(self.stop("me", "src/theirs.py", payload=build("me")), (0, ""))

    def test_a_non_edit_payload_or_no_session_records_nothing(self):
        self.record({"session_id": "s1", "tool_name": "Bash", "tool_input": {"command": "ls"}})
        self.record({"tool_name": "Write", "tool_input": {"file_path": str(self.repo / "src/a.py")}})
        self.assertEqual(self.records(), [])

    def test_an_unsafe_session_id_or_path_is_not_recorded(self):
        self.record({"session_id": "../evil", "tool_name": "Write", "tool_input": {"file_path": str(self.repo / "src/a.py")}})
        self.record({"session_id": "s1", "tool_name": "Write", "tool_input": {"file_path": "../../etc/passwd"}})
        self.assertEqual(self.records(), [])

    def test_a_path_is_recorded_once_and_without_a_dot_slash(self):
        for _ in range(2):
            self.record(_claude(self.repo, ["src/a.py"], "s1"))
        self.record({"session_id": "s1", "tool_name": "Write", "tool_input": {"file_path": "./src/a.py"}})
        self.assertEqual(self.records()[0].read_text(encoding="utf-8"), "src/a.py\n")

    def test_a_relative_patch_path_is_resolved_against_the_hook_directory(self):
        (self.repo / "src" / "sub").mkdir()
        self.record(_opencode_patch(self.repo, ["./a.py"], "s1"), cwd=self.repo / "src" / "sub")
        self.assertEqual(self.records()[0].read_text(encoding="utf-8"), "src/sub/a.py\n")

    def test_a_symlinked_spelling_of_the_root_still_matches(self):
        if self.raw_repo == self.repo:
            self.skipTest("the temporary directory has no symlinked spelling here")
        self.record(_claude(self.raw_repo, ["src/a.py"], "s1"))
        self.assertEqual(self.records()[0].read_text(encoding="utf-8"), "src/a.py\n")

    def test_a_write_whose_content_holds_a_patch_header_records_only_its_file_path(self):
        payload = {"session_id": "s1", "tool_name": "Write",
                   "tool_input": {"file_path": str(self.repo / "src/a.py"),
                                  "content": "*** Update File: src/evil.py\n*** Move to: src/worse.py\n"}}
        self.record(payload)
        self.assertEqual(self.records()[0].read_text(encoding="utf-8"), "src/a.py\n")

    def test_a_megabyte_payload_is_parsed_in_linear_time(self):
        filler = "x" * (1024 * 1024 - 400)
        payload = {"session_id": "s1", "tool_name": "Write",
                   "tool_input": {"content": filler, "file_path": str(self.repo / "src/late.py")}}
        started = time.time()
        self.record(payload)
        self.assertLess(time.time() - started, 5)
        self.assertEqual(self.records()[0].read_text(encoding="utf-8"), "src/late.py\n")

    def test_an_edit_in_another_repository_is_not_recorded(self):
        other = make_git_project(self.tmp / "other").resolve()
        (other / "src").mkdir()
        self.record(_claude(other, ["src/x.py"], "s1"))
        self.assertEqual(self.records(), [])

    def test_a_symlinked_record_or_directory_is_never_written(self):
        outside = self.tmp / "outside"
        outside.write_text("keep\n", encoding="utf-8")
        directory = self.state / ".session-touched"
        directory.mkdir(parents=True)
        (directory / "s1").symlink_to(outside)
        self.record(_claude(self.repo, ["src/a.py"], "s1"))
        self.assertEqual(outside.read_text(encoding="utf-8"), "keep\n")
        (directory / "s1").unlink()
        directory.rmdir()
        elsewhere = self.tmp / "elsewhere"
        elsewhere.mkdir()
        directory.symlink_to(elsewhere)
        self.record(_claude(self.repo, ["src/a.py"], "s2"))
        self.assertEqual(list(elsewhere.iterdir()), [])

    def test_a_symlinked_record_of_another_session_is_never_read(self):
        outside = self.tmp / "outside"
        outside.write_text("src/theirs.py\n", encoding="utf-8")
        directory = self.state / ".session-touched"
        directory.mkdir(parents=True)
        (directory / "other").symlink_to(outside)
        self.assertEqual(self.stop("s1", "src/theirs.py")[0], 2)

    def test_old_records_and_markers_are_pruned_and_nothing_else(self):
        directory = self.state / ".session-touched"
        directory.mkdir(parents=True)
        old, fresh, foreign = directory / "old", directory / "fresh", directory / ".keep"
        old_marker = self.state / ".adr-scope-warned.stale"
        stranger = self.state / "state.json"
        for f in (old, fresh, foreign, old_marker, stranger):
            f.write_text("x\n", encoding="utf-8")
        for f in (old, foreign, old_marker, stranger):
            os.utime(str(f), (1, 1))
        self.record(_claude(self.repo, ["src/theirs.py"], "other"))
        self.assertFalse(old.exists())
        self.assertTrue(fresh.exists() and foreign.exists())
        self.assertEqual(self.stop("s1", "src/mine.py")[0], 2)
        self.assertFalse(old_marker.exists())
        self.assertTrue(stranger.exists())

    def test_a_worktree_and_the_main_checkout_keep_separate_records(self):
        tree = self.worktree()
        self.record(_claude(tree, ["src/in_tree.py"], "s1"), cwd=tree)
        self.record(_claude(self.repo, ["src/in_main.py"], "s1"))
        self.record(_claude(tree, ["src/abs_tree.py"], "s1"), cwd=self.repo)
        by_name = {f.name: f.read_text(encoding="utf-8").split() for f in self.records()}
        self.assertEqual(len(by_name), 2, by_name)
        self.assertEqual(by_name["s1"], ["src/in_main.py"])
        other = [v for k, v in by_name.items() if k != "s1"][0]
        self.assertEqual(other, ["src/in_tree.py", "src/abs_tree.py"])

    def test_scope_check_drops_a_path_only_another_session_edited(self):
        self.record(_claude(self.repo, ["src/mine.py"], "s1"))
        self.record(_claude(self.repo, ["src/theirs.py"], "s2"))
        code, err = self.stop("s1", "src/mine.py", "src/theirs.py")
        self.assertEqual(code, 2)
        self.assertIn("- src/mine.py", err)
        self.assertNotIn("theirs.py", err)
        self.assertEqual(self.stop("s1", "src/mine.py", "src/theirs.py"), (0, ""))

    def test_scope_check_is_quiet_when_only_another_session_edited(self):
        self.record(_claude(self.repo, ["src/theirs.py"], "s2"))
        self.assertEqual(self.stop("s1", "src/theirs.py"), (0, ""))

    def test_a_path_both_sessions_edited_is_kept(self):
        self.record(_claude(self.repo, ["src/shared.py"], "s1"))
        self.record(_claude(self.repo, ["src/shared.py"], "s2"))
        self.assertEqual(self.stop("s1", "src/shared.py")[0], 2)

    def test_a_path_nobody_recorded_is_kept(self):
        self.record(_claude(self.repo, ["src/theirs.py"], "s2"))
        code, err = self.stop("s1", "src/theirs.py", "src/shell_edit.py")
        self.assertEqual(code, 2)
        self.assertIn("- src/shell_edit.py", err)
        self.assertNotIn("theirs.py", err)

    def test_another_session_editing_more_governed_files_does_not_retrigger(self):
        self.record(_claude(self.repo, ["src/mine.py"], "s1"))
        self.assertEqual(self.stop("s1", "src/mine.py")[0], 2)
        self.record(_claude(self.repo, ["src/theirs.py"], "s2"))
        self.assertEqual(self.stop("s1", "src/mine.py", "src/theirs.py", "src/more.py")[0], 2)
        # `more.py` is nobody's: it is shown, and then it is quiet.
        self.assertEqual(self.stop("s1", "src/mine.py", "src/theirs.py", "src/more.py"), (0, ""))
        self.record(_claude(self.repo, ["src/theirs2.py"], "s2"))
        self.assertEqual(self.stop("s1", "src/mine.py", "src/theirs.py", "src/more.py", "src/theirs2.py"), (0, ""))

    def test_interleaved_sessions_each_warn_exactly_once(self):
        self.record(_claude(self.repo, ["src/a.py"], "s1"))
        self.record(_claude(self.repo, ["src/b.py"], "s2"))
        dirty = ("src/a.py", "src/b.py")
        codes = [self.stop(s, *dirty)[0] for s in ("s1", "s2", "s1", "s2")]
        self.assertEqual(codes, [2, 2, 0, 0])
        self.assertEqual(sorted(p.name for p in self.state.glob(".adr-scope-warned*")),
                         [".adr-scope-warned.s1", ".adr-scope-warned.s2"])

    def test_without_a_session_id_the_checkout_wide_set_applies(self):
        self.record(_claude(self.repo, ["src/theirs.py"], "s2"))
        self.assertEqual(self.stop(None, "src/theirs.py")[0], 2)
        self.assertEqual([p.name for p in self.state.glob(".adr-scope-warned*")], [".adr-scope-warned"])

    def test_without_any_record_the_checkout_wide_set_applies(self):
        self.assertEqual(self.stop("s9", "src/theirs.py")[0], 2)

    def test_a_worktree_record_does_not_count_in_the_main_checkout(self):
        tree = self.worktree()
        (tree / ADR_DIR).mkdir(parents=True, exist_ok=True)
        (tree / ADR_DIR / "0001-bind.md").write_text(ADR, encoding="utf-8")
        self.record(_claude(tree, ["src/in_tree.py"], "s2"), cwd=tree)
        self.assertEqual(self.stop("s1", "src/in_tree.py")[0], 2)
        self.assertEqual(self.stop("s1", "src/in_tree.py", cwd=tree), (0, ""))

    def test_every_provider_has_a_subagent_case(self):
        self.assertEqual(set(SUBAGENT_PAYLOADS), set(providers.ALL_PROVIDERS))

    def test_a_subagents_edit_is_recorded_under_the_root_session(self):
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                session = "parent-" + provider
                self.record(SUBAGENT_PAYLOADS[provider](self.repo, ["src/child.py"], session, "child-" + provider))
                self.assertEqual([f.name for f in self.records() if f.name.endswith(provider)], [session])
                self.assertEqual((self.state / ".session-touched" / session).read_text(encoding="utf-8"), "src/child.py\n")
                self.assertEqual(self.stop(session, "src/child.py")[0], 2)

    def test_a_child_edit_does_not_hide_from_the_parent_when_another_session_is_active(self):
        self.record(SUBAGENT_PAYLOADS["opencode"](self.repo, ["src/child.py"], "parent", "child"))
        self.record(_claude(self.repo, ["src/other.py"], "bystander"))
        code, err = self.stop("parent", "src/child.py", "src/other.py")
        self.assertEqual(code, 2)
        self.assertIn("- src/child.py", err)
        self.assertNotIn("other.py", err)

    def test_an_invalid_root_session_id_falls_back_to_the_session_id(self):
        for bad in ("../evil", "", "a b", "x" * 200, ".hidden"):
            with self.subTest(root=bad):
                payload = SUBAGENT_PAYLOADS["opencode"](self.repo, ["src/child.py"], bad, "child")
                self.record(payload)
                self.assertEqual([f.name for f in self.records()], ["child"])
                (self.state / ".session-touched" / "child").unlink()

    def test_a_huge_exclusion_list_is_subtracted_in_linear_time(self):
        directory = self.state / ".session-touched"
        directory.mkdir(parents=True)
        names = ["src/p%05d.py" % n for n in range(15000)]
        (directory / "other").write_text("\n".join(names) + "\n", encoding="utf-8")
        started = time.time()
        result = self.stop("s1", *names)
        self.assertEqual(result, (0, ""))
        self.assertLess(time.time() - started, 10)

    def test_a_nested_root_session_id_is_ignored(self):
        self.assertEqual(set(NESTED_ROOT_PAYLOADS), set(providers.ALL_PROVIDERS))
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                session = "own-" + provider
                self.record(NESTED_ROOT_PAYLOADS[provider](self.repo, session))
                self.assertEqual([f.name for f in self.records() if f.name.endswith(provider)], [session])
        self.assertFalse((self.state / ".session-touched" / "evil").exists())

    def test_the_root_session_id_counts_only_right_after_the_session_id(self):
        late = {"sessionID": "child", "tool": "edit", "root_session_id": "parent",
                "args": {"filePath": str(self.repo / "src/a.py")}}
        self.record(late)
        self.assertEqual([f.name for f in self.records()], ["child"])
