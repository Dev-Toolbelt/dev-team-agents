"""The session-touched recorder (PostToolUse 05) and its Stop-side consumer.

The hook runs for real against a throwaway git repository and a scratch state directory, fed
each provider's edit payload and Stop payload. The ADR-scope Stop check (03h) is the consumer
under test: a path only another session edited must not be blamed on this one.
"""

import json
import os
import subprocess
import tempfile
import time
import unittest

import copy

from devteam_support import BASH, REPO_ROOT, StoreTestCase, make_git_project, requires_git_bash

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


def _can_symlink():
    with tempfile.TemporaryDirectory() as folder:
        try:
            os.symlink(folder, os.path.join(folder, "link"))
        except (OSError, NotImplementedError):
            return False
    return True


requires_symlinks = unittest.skipUnless(_can_symlink(), "this user may not create symbolic links")


@requires_git_bash()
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
        return subprocess.run([BASH, str(RECORDER)], cwd=str(cwd or self.repo), env=self.env,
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
        result = subprocess.run([BASH, "-c", 'DEVTEAM_TOUCHED_PATHS="$(cat "$1")"; . "$2"',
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

    @requires_symlinks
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

    @requires_symlinks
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


def _claude_tool(tool, key):
    return lambda paths, session: {"session_id": session, "tool_name": tool, "tool_input": {key: paths[0]}}


#: Per provider: every payload shape as ``build(paths, session)``, with the path strings used as
#: given, and whether that shape carries all of them at once. Fails when a provider has no case.
RAW_PAYLOADS = {
    "claude": [("Write", False, _claude_tool("Write", "file_path")), ("Edit", False, _claude_tool("Edit", "file_path")),
               ("NotebookEdit", False, _claude_tool("NotebookEdit", "notebook_path"))],
    "codex": [("apply_patch", True, lambda paths, session: {
        "session_id": session, "tool_name": "apply_patch", "tool_input": {"command": _patch(paths)}})],
    "opencode": [
        ("edit", False, lambda paths, session: {"sessionID": session, "tool": "edit", "args": {"filePath": paths[0]}}),
        ("patch", True, lambda paths, session: {"sessionID": session, "tool": "patch",
                                                "args": {"patchText": _patch(paths)}})],
}


def _windows_spellings(root, rel):
    """The ways a Windows session can name ``<root>/<rel>``; ``root`` is a resolved drive path."""
    drive, tail = str(root)[0], str(root)[2:].replace("\\", "/")
    back = rel.replace("/", "\\")
    return [
        "%s:%s\\%s" % (drive.upper(), tail.replace("/", "\\"), back),
        "%s:%s/%s" % (drive.upper(), tail, rel),
        "%s:%s/%s" % (drive.lower(), tail, rel),
        "%s:%s\\%s" % (drive.lower(), tail.replace("/", "\\"), back),
        "/%s%s/%s" % (drive.lower(), tail, rel),
        "/%s%s/%s" % (drive.upper(), tail, rel),
        back,
        ".\\" + back,
    ]


def requires_windows_bash():
    return unittest.skipUnless(os.name == "nt" and BASH is not None, "Windows path spellings need Git Bash on Windows")


class RecorderCase(StoreTestCase):
    def setUp(self):
        super().setUp()
        self.repo = make_git_project(self.tmp / "app").resolve()
        (self.repo / "src").mkdir()
        self.state = self.tmp / "state"
        self.env = dict(os.environ, USER_DATA_DIR=str(self.state))

    def record(self, payload, cwd=None):
        result = subprocess.run([BASH, str(RECORDER)], cwd=str(cwd or self.repo), env=self.env,
                                input=json.dumps(payload, separators=(",", ":")).encode(),
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30)
        self.assertEqual((result.returncode, result.stdout, result.stderr), (0, b"", b""))

    def recorded(self, session):
        path = self.state / ".session-touched" / session
        return path.read_text(encoding="utf-8").split("\n")[:-1] if path.exists() else []

    def everything_recorded(self):
        directory = self.state / ".session-touched"
        return {f.name: f.read_text(encoding="utf-8").split() for f in directory.glob("*")} if directory.exists() else {}


@requires_windows_bash()
class WindowsPathTest(RecorderCase):
    def one(self, path, session, cwd=None):
        self.record(_claude_tool("Write", "file_path")([path], session), cwd=cwd)

    def test_every_spelling_is_recorded_as_the_same_path_for_every_provider(self):
        self.assertEqual(set(RAW_PAYLOADS), set(providers.ALL_PROVIDERS))
        count = len(_windows_spellings(self.repo, "src/a.py"))
        expected = ["src/f%d.py" % n for n in range(count)]
        paths = [_windows_spellings(self.repo, rel)[n] for n, rel in enumerate(expected)]
        for provider in providers.ALL_PROVIDERS:
            for name, all_at_once, build in RAW_PAYLOADS[provider]:
                with self.subTest(provider=provider, tool=name):
                    session = "s-%s-%s" % (provider, name)
                    for batch in ([paths] if all_at_once else [[p] for p in paths]):
                        self.record(build(batch, session))
                        if not all_at_once:
                            # The same file name in every run would hide a dropped spelling.
                            self.assertEqual(self.recorded(session)[-1:], [expected[paths.index(batch[0])]], batch)
                    self.assertEqual(self.recorded(session), expected)

    def test_mixed_separators_and_folders_not_created_yet(self):
        root = str(self.repo)
        self.one(root.replace("\\", "/") + "\\src/new\\deep/a.py", "s1")
        self.one("src\\new/b.py", "s1")
        self.record(RAW_PAYLOADS["codex"][0][2]([root + "\\src\\new.py", "src\\other\\new.py"], "s1"))
        self.assertEqual(self.recorded("s1"), ["src/new/deep/a.py", "src/new/b.py", "src/new.py", "src/other/new.py"])

    def test_a_linked_worktree_is_recorded_under_its_own_tree_both_ways(self):
        tree = (self.tmp / "app-wt").resolve()
        subprocess.run(["git", "worktree", "add", "-q", "-b", "wt", str(tree)], cwd=str(self.repo),
                       check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for n, path in enumerate(_windows_spellings(tree, "new/in_tree.py")[:6]):
            with self.subTest(path=path):
                self.one(path, "w%d" % n)
                name, = [k for k in self.everything_recorded() if k.startswith("w%d@" % n)]
                self.assertEqual(self.recorded(name), ["new/in_tree.py"])
        self.one(str(self.repo / "src" / "in_main.py"), "back", cwd=tree)
        self.assertEqual(self.everything_recorded()["back"], ["src/in_main.py"])

    def test_another_repository_or_none_is_not_recorded(self):
        other = make_git_project(self.tmp / "other").resolve()
        plain = self.tmp / "plain"
        plain.mkdir()
        for folder in (other, plain.resolve()):
            for path in _windows_spellings(folder, "x.py")[:6]:
                self.one(path, "s1")
        self.assertEqual(self.everything_recorded(), {})

    def test_unc_missing_drives_and_drive_relative_paths_end_and_record_nothing(self):
        drive = next(c for c in "QZYXWVUT" if not os.path.exists(c + ":\\"))
        for path in ("\\\\server\\share\\x.py", "//server/share/x.py", drive + ":\\no\\such\\x.py", drive + ":\\x.py",
                     drive + ":/x.py", "C:", "C:x.py", "c:", "/" + drive.lower() + "/x.py", "x" * 900000):
            with self.subTest(path=path[:40]):
                self.one(path, "s1")
        self.assertEqual(self.everything_recorded(), {})

    def test_the_record_accepts_no_drive_path(self):
        lib = REPO_ROOT / "scripts" / "hooks" / "lib" / "session-touched.sh"
        subprocess.run([BASH, "-c", '. "$1"; devteam_session_touched_record s1 "$2" C: c: C:x C:/x/y.py src/ok.py',
                        "t", lib.as_posix(), self.repo.as_posix()], env=self.env, check=True, timeout=30)
        self.assertEqual(self.recorded("s1"), ["src/ok.py"])


@unittest.skipUnless(os.name == "posix" and BASH is not None, "a backslash is a filename character only on POSIX")
class PosixPathTest(RecorderCase):
    def test_a_backslash_still_ends_the_match(self):
        self.record(_claude_tool("Write", "file_path")(["src\\a.py"], "s1"))
        self.assertEqual(self.recorded("s1"), ["src"])

    def test_a_drive_looking_path_is_an_ordinary_relative_path(self):
        self.record(_claude_tool("Write", "file_path")(["c:/x.py"], "s1"))
        self.assertEqual(self.recorded("s1"), ["c:/x.py"])


@requires_git_bash()
class ProcessCountTest(RecorderCase):
    """Each process an edit starts costs tens of milliseconds on Git Bash. Counted, not timed, through
    shims put first on PATH."""

    PROGRAMS = ("cat", "cygpath", "dirname", "find", "git", "grep", "head", "mkdir", "sed", "tr", "wc")

    def setUp(self):
        super().setUp()
        self.shims = self.tmp / "shims"
        self.shims.mkdir()
        self.log = self.tmp / "processes.log"
        for name in self.PROGRAMS:
            shim = self.shims / name
            shim.write_bytes(('#!/bin/sh\nprintf \'%%s\\n\' %s >>"$SHIM_LOG"\nPATH="$SHIM_REAL_PATH" exec %s "$@"\n'
                              % (name, name)).encode())
            shim.chmod(0o755)
        self.env["SHIM_LOG"] = self.log.as_posix()

    def started(self, *args, data=b""):
        """The programs ``bash <args>`` starts, with the shims on PATH for it alone."""
        self.log.write_bytes(b"")
        wrapper = 'cd "$1" && s="$PWD" && cd "$2" && export SHIM_REAL_PATH="$PATH" PATH="$s:$PATH" && ' \
                  'shift 2 && exec "$BASH" "$@"'
        subprocess.run([BASH, "-c", wrapper, "count", self.shims.as_posix(), self.repo.as_posix()] + list(args),
                       env=self.env, input=data, check=True, timeout=30,
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        return sorted(self.log.read_text().split())

    def test_the_parser_starts_the_same_processes_as_before(self):
        lib = (REPO_ROOT / "scripts" / "hooks" / "lib" / "edit-payload.sh").as_posix()
        call = '. "$1"; devteam_edit_payload_paths "$(cat)" "$PWD" 64 1'
        for tool, expected in (("Write", ["cat", "grep", "head", "sed"]),
                               ("apply_patch", ["cat", "grep", "grep", "head", "sed", "sed"])):
            with self.subTest(tool=tool):
                payload = {"tool_name": tool, "tool_input": {"file_path": str(self.repo / "src" / "a.py")}}
                self.assertEqual(self.started("-c", call, "parser", lib, data=json.dumps(payload).encode()), expected)

    def test_no_spelling_costs_more_processes_than_a_relative_path(self):
        def count(path, session):
            payload = _claude_tool("Write", "file_path")([path], session)
            return len(self.started(RECORDER.as_posix(), data=json.dumps(payload).encode()))

        baseline = count("src/a.py", "base")
        # Four git calls, however deep the file sits: the search for a nested tree starts no process.
        self.assertEqual(self.log.read_text().split().count("git"), 4)
        self.assertEqual(count("src/b/c/d/e/f.py", "deep"), baseline)
        paths = _windows_spellings(self.repo, "src/a.py") if os.name == "nt" else [str(self.repo / "src" / "a.py")]
        for n, path in enumerate(paths):
            with self.subTest(path=path):
                self.assertLessEqual(count(path, "s%d" % n), baseline)


def _write(path, session):
    return _claude_tool("Write", "file_path")([path], session)


@requires_git_bash()
class RecorderBoundsTest(RecorderCase):
    def worktree(self):
        tree = (self.tmp / "app-wt").resolve()
        subprocess.run(["git", "worktree", "add", "-q", "-b", "wt", str(tree)], cwd=str(self.repo),
                       check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        (tree / "src").mkdir(exist_ok=True)
        return tree

    def bare_looking(self, worktree):
        """A plain folder git reads as a repository whose work tree is ``worktree``."""
        folder = (self.tmp / "evil").resolve()
        for name in ("objects", "refs"):
            (folder / name).mkdir(parents=True, exist_ok=True)
        (folder / "HEAD").write_text("ref: refs/heads/main\n", encoding="utf-8")
        (folder / "config").write_text(
            "[core]\n\trepositoryformatversion = 0\n\tbare = false\n\tworktree = %s\n" % worktree, encoding="utf-8")
        return folder

    def test_a_folder_that_names_another_tree_records_nothing(self):
        folder = self.bare_looking(self.repo.as_posix())
        (folder / "sub").mkdir()
        probe = subprocess.run(["git", "-C", str(folder), "rev-parse", "--show-toplevel"],
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        if probe.returncode != 0 or not os.path.samefile(probe.stdout.strip(), str(self.repo)):
            self.skipTest("this git does not follow core.worktree from a bare-looking folder")
        for path in (folder / "x.py", folder / "sub" / "x.py", folder / "new" / "x.py"):
            self.record(_write(path.as_posix(), "s1"))
        self.assertEqual(self.everything_recorded(), {})

    def test_repeated_slashes_are_one_separator(self):
        for session, root in (("main", self.repo), ("tree", self.worktree())):
            with self.subTest(tree=session):
                base = root.as_posix()
                for path in (base + "//a.py", base + "/src//a.py", base + "/new//a.py", base + "///new///b.py"):
                    self.record(_write(path, session))
                name, = [k for k in self.everything_recorded() if k.split("@")[0] == session]
                self.assertEqual(self.recorded(name), ["a.py", "src/a.py", "new/a.py", "new/b.py"])
        self.record(_write("src//rel.py", "rel"))
        self.assertEqual(self.recorded("rel"), ["src/rel.py"])

    def test_the_walk_up_and_the_path_length_are_bounded(self):
        tree = self.worktree().as_posix()
        self.record(_write(tree + "/d" * 40 + "/near.py", "near"))
        self.record(_write(tree + "/d" * 70 + "/far.py", "far"))
        longest = "src/" + "a" * 250 + "/" + "b" * 250 + ".py"
        self.record(_write(longest, "long"))
        self.record(_write(self.repo.as_posix() + "//" * 600 + "over.py", "over"))
        records = self.everything_recorded()
        self.assertEqual(sorted(k.split("@")[0] for k in records), ["long", "near"])
        self.assertEqual(records["long"], [longest])


@requires_windows_bash()
class UncNeverReachesGitTest(RecorderCase):
    """Only ``//localhost`` is named, and a ``git`` shim records every argument it is given."""

    def setUp(self):
        super().setUp()
        shims = self.tmp / "shims"
        shims.mkdir()
        self.log = self.tmp / "git-args.log"
        shim = shims / "git"
        shim.write_bytes(b'#!/bin/sh\nprintf \'%s\\n\' "$@" >>"$SHIM_LOG"\n'
                         b'case "$*" in *--show-prefix*) if [ "$1" = -C ] && [ -n "$FAKE_TREE" ]; then\n'
                         b'  echo "$FAKE_TREE"; exit 0; fi ;; esac\n'
                         b'PATH="$SHIM_REAL_PATH" exec git "$@"\n')
        shim.chmod(0o755)
        self.shims = shims
        self.env["SHIM_LOG"] = self.log.as_posix()

    def record(self, payload, cwd=None):
        wrapper = 'cd "$1" && s="$PWD" && cd "$2" && export SHIM_REAL_PATH="$PATH" PATH="$s:$PATH" && ' \
                  'exec "$BASH" "$3"'
        subprocess.run([BASH, "-c", wrapper, "unc", self.shims.as_posix(), (cwd or self.repo).as_posix(),
                        RECORDER.as_posix()], env=self.env, input=json.dumps(payload).encode(), check=True, timeout=30)

    def git_arguments(self):
        return self.log.read_text(encoding="utf-8").split("\n")

    def test_a_share_spelled_behind_a_prefix_never_reaches_git(self):
        root = str(self.repo)
        for n, path in enumerate((".///localhost/share/x.py", ".\\\\\\localhost\\share\\x.py",
                                  root + "\\\\\\localhost\\share\\x.py",
                                  root.replace("\\", "/") + "///localhost/share/x.py",
                                  "\\\\localhost\\share\\x.py")):
            with self.subTest(path=path):
                self.record(_write(path, "s%d" % n))
                for name, lines in self.everything_recorded().items():
                    self.assertFalse([line for line in lines if line.startswith("/")], name)
        self.assertEqual([a for a in self.git_arguments() if a.startswith("//")], [])

    def test_a_tree_on_a_share_is_dropped_before_git_is_asked_about_it(self):
        other = (self.tmp / "elsewhere").resolve()
        other.mkdir()
        self.env["FAKE_TREE"] = "//localhost/share"
        self.record(_write((other / "x.py").as_posix(), "s1"))
        self.assertIn("--show-prefix", self.git_arguments())
        self.assertEqual([a for a in self.git_arguments() if a.startswith("//")], [])
        self.assertEqual(self.everything_recorded(), {})


@requires_git_bash()
class TreePlacementTest(RecorderCase):
    """Which tree's record an edit lands in, and relative to what."""

    stop = SessionTouchedTest.stop

    def add_worktree(self, path, branch):
        subprocess.run(["git", "worktree", "add", "-q", "-b", branch, str(path)], cwd=str(self.repo),
                       check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        (path / "src").mkdir(exist_ok=True)
        return path.resolve()

    def suffix_of(self, tree):
        """The ``@<hash>`` of ``tree``'s records, learnt from an edit made inside it."""
        session = "probe%d" % len(self.everything_recorded())
        self.record(_write("src/probe.py", session), cwd=tree)
        name, = [k for k in self.everything_recorded() if k.startswith(session + "@")]
        return name[len(session):]

    def every_shape(self):
        self.assertEqual(set(RAW_PAYLOADS), set(providers.ALL_PROVIDERS))
        for provider in providers.ALL_PROVIDERS:
            for tool, _, build in RAW_PAYLOADS[provider]:
                yield provider, tool, build

    def absolute(self, path):
        """The absolute spellings of ``path`` a session can use on this system."""
        if os.name != "nt":
            return [str(path)]
        posix = path.as_posix()
        return [str(path), posix, "/" + posix[0].lower() + posix[2:]]

    def relative(self, rel):
        return [rel, rel.replace("/", "\\")] if os.name == "nt" else [rel]

    def test_only_a_relative_path_gets_the_subfolder_prefix(self):
        sub = self.repo / "sub"
        sub.mkdir()
        cases = [(p, "src/a.py") for p in self.absolute(self.repo / "src" / "a.py")] + [("x.py", "sub/x.py")]
        for provider, tool, build in self.every_shape():
            for n, (path, expected) in enumerate(cases):
                with self.subTest(provider=provider, tool=tool, path=path):
                    session = "a-%s-%s-%d" % (provider, tool, n)
                    self.record(build([path], session), cwd=sub)
                    self.assertEqual(self.recorded(session), [expected])

    def test_a_worktree_under_the_root_gets_its_own_record(self):
        tree = self.add_worktree(self.repo / ".worktrees" / "fix" / "x", "x")
        suffix = self.suffix_of(tree)
        paths = self.absolute(tree / "src" / "a.py") + self.relative(".worktrees/fix/x/src/a.py")
        for provider, tool, build in self.every_shape():
            for n, path in enumerate(paths):
                with self.subTest(provider=provider, tool=tool, path=path):
                    session = "b-%s-%s-%d" % (provider, tool, n)
                    self.record(build([path], session))
                    self.assertEqual(self.recorded(session + suffix), ["src/a.py"])
                    self.assertEqual(self.recorded(session), [])
        self.record(_write(".worktrees/fix/x/new/deeper/b.py", "new"))
        self.assertEqual(self.recorded("new" + suffix), ["new/deeper/b.py"])

    def test_a_worktree_under_a_linked_worktree_gets_its_own_record(self):
        outer = self.add_worktree(self.tmp / "outer", "outer")
        inner = self.add_worktree(outer / ".worktrees" / "y", "inner")
        suffix = self.suffix_of(inner)
        for n, path in enumerate(self.absolute(inner / "src" / "a.py") + [".worktrees/y/src/a.py"]):
            with self.subTest(path=path):
                self.record(_write(path, "n%d" % n), cwd=outer)
                self.assertEqual(self.recorded("n%d%s" % (n, suffix)), ["src/a.py"])
                self.assertEqual([k for k in self.everything_recorded() if k.split("@")[0] == "n%d" % n],
                                 ["n%d%s" % (n, suffix)])

    def test_a_parent_relative_path_into_a_nested_worktree_is_still_not_recorded(self):
        self.add_worktree(self.repo / ".worktrees" / "x", "x")
        sub = self.repo / "sub"
        sub.mkdir()
        self.record(_write("../.worktrees/x/src/a.py", "s1"), cwd=sub)
        self.assertEqual(self.everything_recorded(), {})

    def test_another_repository_under_the_root_keeps_the_outer_record_only(self):
        plain = make_git_project(self.repo / "vendor" / "plain")
        separate = self.repo / "vendor" / "gitfile"
        subprocess.run(["git", "init", "-q", "--separate-git-dir", str(self.tmp / "gitdir"), str(separate)],
                       check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.assertTrue((separate / ".git").is_file())
        for folder in (plain, separate):
            before = sorted(str(p) for p in folder.rglob("*"))
            rel = "vendor/%s/f.py" % folder.name
            for n, path in enumerate(self.absolute(self.repo / rel) + [rel]):
                with self.subTest(path=path):
                    session = "%s%d" % (folder.name, n)
                    self.record(_write(path, session))
                    self.assertEqual({k: v for k, v in self.everything_recorded().items()
                                      if k.split("@")[0] == session}, {session: [rel]})
            self.assertEqual(sorted(str(p) for p in folder.rglob("*")), before)

    def test_the_stop_check_in_a_nested_worktree_owns_an_edit_made_from_the_main_checkout(self):
        tree = self.add_worktree(self.repo / ".worktrees" / "x", "x")
        (tree / ADR_DIR).mkdir(parents=True)
        (tree / ADR_DIR / "0001-bind.md").write_text(ADR, encoding="utf-8")
        for rel in ("src/shared.py", "src/theirs.py"):
            self.record(_write(rel, "other"), cwd=tree)
        self.record(_write(".worktrees/x/src/shared.py", "me"))
        code, err = self.stop("me", "src/shared.py", "src/theirs.py", cwd=tree)
        self.assertEqual(code, 2, err)
        self.assertIn("- src/shared.py", err)
        self.assertNotIn("theirs.py", err)


@requires_git_bash()
class NestedPointerTest(RecorderCase):
    """git is never started in a nested folder whose ``.git`` is not a linked worktree's pointer file."""

    add_worktree = TreePlacementTest.add_worktree

    def setUp(self):
        super().setUp()
        shims = self.tmp / "shims"
        shims.mkdir()
        self.log = self.tmp / "git-args.log"
        shim = shims / "git"
        shim.write_bytes(b'#!/bin/sh\nprintf \'%s\\n\' "$*" >>"$SHIM_LOG"\nPATH="$SHIM_REAL_PATH" exec git "$@"\n')
        shim.chmod(0o755)
        self.shims = shims
        self.env["SHIM_LOG"] = self.log.as_posix()

    def record(self, payload, cwd=None):
        self.log.write_bytes(b"")
        wrapper = 'cd "$1" && s="$PWD" && cd "$2" && export SHIM_REAL_PATH="$PATH" PATH="$s:$PATH" && ' \
                  'exec "$BASH" "$3"'
        subprocess.run([BASH, "-c", wrapper, "nested", self.shims.as_posix(), (cwd or self.repo).as_posix(),
                        RECORDER.as_posix()], env=self.env, input=json.dumps(payload).encode(), check=True, timeout=30)

    def git_calls(self):
        return self.log.read_text(encoding="utf-8").splitlines()

    def test_other_dot_git_entries_keep_the_outer_entry_without_a_git_call(self):
        tree = self.add_worktree(self.repo / ".worktrees" / "x", "x")
        config = "[core]\n\trepositoryformatversion = 0\n[include]\n\tpath = //localhost/share/config\n"
        cases = {
            "share": "gitdir: //localhost/share/.git\n",
            "backslashes": "gitdir: \\\\localhost\\share\\.git\n",
            "foreign": "gitdir: %s\n" % (self.tmp / "nowhere").as_posix(),
            "submodule": "gitdir: ../../.git/modules/submodule\n",
            "broken": "not a pointer\n",
            "empty": "",
            "folder": None,
        }
        places = [("vendor/" + name, content) for name, content in cases.items()]
        places.append((".worktrees/x/vendor/inner", cases["share"]))
        for n, (place, content) in enumerate(places):
            with self.subTest(place=place):
                folder = self.repo / place
                folder.mkdir(parents=True)
                if content is None:
                    (folder / ".git").mkdir()
                    (folder / ".git" / "config").write_text(config, encoding="utf-8")
                else:
                    (folder / ".git").write_text(content, encoding="utf-8")
                self.record(_write(place + "/f.py", "s%d" % n))
                self.assertEqual(self.recorded("s%d" % n), [place + "/f.py"])
                self.assertEqual([c for c in self.git_calls() if place in c], [])
        self.assertTrue(tree.is_dir())

    def test_a_relative_pointer_of_a_real_worktree_is_followed(self):
        tree = self.add_worktree(self.repo / ".worktrees" / "x", "x")
        (tree / ".git").unlink()  # git hides it, and Windows refuses to overwrite a hidden file
        (tree / ".git").write_bytes(b"gitdir: ../../.git/worktrees/x\r\n")
        self.record(_write(".worktrees/x/src/a.py", "s1"))
        self.assertTrue([c for c in self.git_calls() if c.startswith("-C ") and ".worktrees/x/src " in c])
        name, = self.everything_recorded()
        self.assertTrue(name.startswith("s1@"), name)
        self.assertEqual(self.recorded(name), ["src/a.py"])


@requires_git_bash()
class PatchPlacementTest(RecorderCase):
    add_worktree = TreePlacementTest.add_worktree

    def multi_file_shapes(self):
        """Per provider, the shapes that carry several files at once."""
        return [(p, tool, build) for p in providers.ALL_PROVIDERS for tool, together, build in RAW_PAYLOADS[p]
                if together]

    def test_one_patch_across_trees_records_each_file_in_its_own(self):
        nested = self.add_worktree(self.repo / ".worktrees" / "x", "x")
        outside = self.add_worktree(self.tmp / "outside", "outside")
        shapes = self.multi_file_shapes()
        self.assertEqual({p for p, _, _ in shapes}, {"codex", "opencode"})
        for provider, tool, build in shapes:
            with self.subTest(provider=provider, tool=tool):
                self.record(build([".worktrees/x/src/n.py", "src/m.py", (outside / "src" / "o.py").as_posix(),
                                   "src/m2.py"], provider))
                records = self.everything_recorded()
                mine = sorted(v for k, v in records.items() if k.split("@")[0] == provider)
                self.assertEqual(mine, [["src/m.py", "src/m2.py"], ["src/n.py"], ["src/o.py"]])
                self.assertEqual(self.recorded(provider), ["src/m.py", "src/m2.py"])
        self.assertTrue(nested.is_dir())

    def test_missing_folders_are_searched_a_bounded_number_of_times(self):
        tree = self.add_worktree(self.repo / ".worktrees" / "x", "x").as_posix()
        missing = [self.repo.as_posix()[:3] + "gone%d/" % n + "a/" * 400 + "f.py" for n in range(32)]
        build = self.multi_file_shapes()[0][2]
        self.record(build(missing + [tree + "/src/kept.py"], "s1"))
        name, = self.everything_recorded()
        self.assertEqual(self.recorded(name), ["src/kept.py"])

    def test_a_large_real_patch_loses_no_entry(self):
        tree = self.add_worktree(self.repo / ".worktrees" / "x", "x")
        folder = "/".join("d%d" % n for n in range(10))
        (tree / folder).mkdir(parents=True)
        names = ["%s/f%02d.py" % (folder, n) for n in range(32)]
        new = ["new%d/a/b/c/f.py" % n for n in range(32)]
        build = self.multi_file_shapes()[0][2]
        self.record(build([".worktrees/x/" + n for n in names + new], "s1"))
        name, = self.everything_recorded()
        self.assertEqual(self.recorded(name), names + new)

    def test_a_drive_or_filesystem_root_is_stripped(self):
        lib = (REPO_ROOT / "scripts" / "hooks" / "lib" / "edit-payload.sh").as_posix()
        root, path, shown = ("C:/", "C:\\a\\b.py", "a/b.py") if os.name == "nt" else ("/", "/a/b.py", "a/b.py")
        payload = json.dumps(_write(path, "s1"), separators=(",", ":"))
        script = '. "$1"; devteam_edit_payload_paths "$(cat)" "$2" 8 1; ' \
                 'echo "${DEVTEAM_EDIT_PATHS[0]} ${DEVTEAM_EDIT_ABSOLUTE[0]}"'
        out = subprocess.run([BASH, "-c", script, "root", lib, root], input=payload.encode(), check=True,
                             stdout=subprocess.PIPE, env=self.env, timeout=30)
        self.assertEqual(out.stdout.decode().strip(), shown + " 1")
