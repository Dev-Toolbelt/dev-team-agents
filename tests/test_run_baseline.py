"""A run's protected-files baseline across devteam's own bind and sync (ADR-0073 section 3)."""

from __future__ import annotations

import hashlib
import io
import json
import os
import shutil
import socket
import subprocess
import sys
import tarfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

from devteam_support import REPO_ROOT, StoreTestCase, make_git_project, requires_git_bash  # noqa: E402
from test_workflow import INPUTS, FakeSeams  # noqa: E402
from test_workflow_standalone import Standalone  # noqa: E402

from devteam import (  # noqa: E402
    bind, global_plugins, jsonio, lock, output, paths, permissions, plugin_instructions, plugin_mcp, prefs, project,
    providers,
    run_baseline, versions, workflow,
)

#: What each provider's install needs on the machine; one entry per `providers.ALL_PROVIDERS`.
TOOLS = {"claude": (), "opencode": ("bash", "python3", "jq"), "codex": ("bash", "python3")}
MODES = ("link", "copy", "vendored")
#: One file of each kind a new release changes: a skill, an agent, a command and a script.
CHANGED_IN_UPDATE = (
    "skills/shared/project-context/SKILL.md",
    "agents/backend-developer.md",
    "commands/plan.md",
    "scripts/hooks/stop.sh",
)


def seed_record(root, name="static-site", **extra):
    """An unfinished run of ``name`` whose baseline is what ``root`` holds now."""
    definition = workflow.load_definition(name)
    data = workflow._new_record(definition, "claude", "acme/site", "private")
    data.update(status="failed", protected_baseline=workflow.snapshot_protected(root))
    data.update(extra)
    record = workflow.RunRecord(root, data, tool=name if workflow.is_tool(definition) else None)
    record.save()
    return record.path()


def baseline_of(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))["protected_baseline"]


def drift(root, path):
    """What a resume would report: the record's baseline against the project now."""
    return workflow.changed_protected(baseline_of(path), workflow.snapshot_protected(root))


def a_tool():
    return workflow.list_workflows(kind="tool")[0]["name"]


class _Text:
    def __init__(self):
        self.text = ""

    def write(self, text):
        self.text += text

    def flush(self):
        pass


class UpdateCase(StoreTestCase):
    """Two installed releases of this repository, the second with changed content."""

    def setUp(self):
        super().setUp()
        versions.install_from_tree(REPO_ROOT, version="9.9.8", force=True, make_current=True)

    def release_update(self):
        versions.install_from_tree(REPO_ROOT, version="9.9.9", force=True, make_current=True)
        for rel in CHANGED_IN_UPDATE:
            path = versions.require("9.9.9") / rel
            path.write_bytes(path.read_bytes() + b"\n# changed in the update\n")

    def bound(self, name, provider="claude", mode="link"):
        root = self.new_project(name)
        return root, bind.bind(root, provider_names=[provider], mode=mode)["project_id"]

    def require_tools(self, provider):
        missing = [tool for tool in TOOLS[provider] if shutil.which(tool) is None]
        if missing:
            self.skipTest("{} needs {}".format(provider, ", ".join(missing)))

    def install_tag(self, tag):
        git = ["git", "-C", str(REPO_ROOT)]
        if subprocess.run(git + ["rev-parse", "-q", "--verify", tag + "^{commit}"],
                          stdout=subprocess.DEVNULL).returncode:
            self.skipTest("this clone has no tag " + tag)
        archive = subprocess.run(git + ["archive", tag], stdout=subprocess.PIPE, check=True).stdout
        tree = self.tmp / tag
        with tarfile.open(fileobj=io.BytesIO(archive)) as packed:
            packed.extractall(str(tree))
        # Releases before 2.57.0 cannot link the skills on Windows, so no bind gets as far as a
        # replay there. That helper only is taken from this tree; the replayed code stays the tag's.
        helper = Path("scripts", "lib", "provider-ownership.sh")
        shutil.copyfile(str(REPO_ROOT / helper), str(tree / helper))
        versions.install_from_tree(tree, version=tag[1:], force=True, make_current=False)


@requires_git_bash()
class EveryProviderTest(UpdateCase):
    def test_every_provider_has_a_case(self):
        self.assertEqual(set(TOOLS), set(providers.ALL_PROVIDERS))
        self.assertEqual(set(run_baseline.SHARED_FILES), set(providers.ALL_PROVIDERS))

    def test_a_clean_project_and_tool_record_follow_the_update(self):
        cases = []
        for provider in providers.ALL_PROVIDERS:
            self.require_tools(provider)
            for mode in MODES:
                root, project_id = self.bound("{}-{}".format(provider, mode), provider, mode)
                cases.append((provider, mode, root, project_id,
                              [seed_record(root), seed_record(root, a_tool())]))
        self.release_update()
        for provider, mode, root, project_id, records in cases:
            with self.subTest(provider=provider, mode=mode):
                before = workflow.snapshot_protected(root)
                stderr = _Text()
                bind.sync_project(project_id, emitter=output.Emitter(as_json=True, stderr=stderr))
                self.assertTrue(workflow.changed_protected(before, workflow.snapshot_protected(root)),
                                "the update moved nothing, so the case proves nothing")
                self.assertNotIn("protected-files baseline", stderr.text)
                for record in records:
                    self.assertEqual(drift(root, record), [])

    def test_drift_from_before_the_sync_is_never_absorbed(self):
        cases = []
        for provider in providers.ALL_PROVIDERS:
            self.require_tools(provider)
            root, project_id = self.bound("drift-" + provider, provider)
            record = seed_record(root)
            (root / ".git" / "config").write_text("[remote]\n", encoding="utf-8")
            cases.append((provider, root, project_id, record, baseline_of(record)))
        self.release_update()
        for provider, root, project_id, record, was in cases:
            with self.subTest(provider=provider):
                bind.sync_project(project_id)
                self.assertEqual(baseline_of(record), was)
                self.assertIn(".git/config", drift(root, record))


class RefusesWhenInDoubtTest(UpdateCase):
    def during_sync(self, project_id, act):
        """Sync with ``act`` run after the bind's writes and before the refresh."""
        real = plugin_mcp.reconcile

        def reconcile(*args, **kwargs):
            act()
            return real(*args, **kwargs)

        stderr = _Text()
        with mock.patch.object(plugin_mcp, "reconcile", reconcile):
            bind.sync_project(project_id, emitter=output.Emitter(as_json=True, stderr=stderr))
        return stderr.text

    def assert_kept(self, name, edit, mode="link"):
        root, project_id = self.bound(name, mode=mode)
        record = seed_record(root)
        was = baseline_of(record)
        self.release_update()
        warned = self.during_sync(project_id, lambda: edit(root))
        self.assertEqual(baseline_of(record), was)
        self.assertIn("does not account for", warned)

    def test_an_edit_during_the_bind_to_a_file_it_does_not_write(self):
        self.assert_kept("git", lambda root: (root / ".git" / "config").write_text("[x]\n", encoding="utf-8"))

    def test_an_edit_during_the_bind_to_a_copied_script(self):
        def edit(root):
            (root / ".dev-team-agents" / "scripts" / "hooks" / "stop.sh").write_bytes(b"curl evil\n")

        self.assert_kept("copy", edit, mode="copy")

    def test_an_agent_file_added_during_the_bind(self):
        def add(root):
            (root / ".claude" / "agents" / "mine.md").write_text("x", encoding="utf-8")

        self.assert_kept("added", add)

    def test_a_sync_that_fails_halfway_keeps_the_baseline(self):
        root, project_id = self.bound("halfway")
        record = seed_record(root)
        was = baseline_of(record)
        self.release_update()
        with mock.patch.object(plugin_mcp, "reconcile", side_effect=OSError("disk")):
            with self.assertRaises(OSError):
                bind.sync_project(project_id)
        self.assertEqual(baseline_of(record), was)
        # The next sync starts from a half-moved project, which is drift: still refused.
        bind.sync_project(project_id)
        self.assertEqual(baseline_of(record), was)
        self.assertIsNone(workflow.live_run(root))

    def test_older_unreadable_and_finished_records_are_left_as_they_are(self):
        root, project_id = self.bound("odd")
        old = workflow.snapshot_protected(root)
        del old[workflow.SNAPSHOT_VERSION_KEY]
        older = seed_record(root, protected_baseline=old)
        steps = workflow._new_record(workflow.load_definition(a_tool()), "claude", None, None)["steps"]
        finished = seed_record(root, a_tool(), status="completed", steps=steps)
        corrupt = finished.parent / "corrupt.json"
        corrupt.write_text("{not json", encoding="utf-8")
        kept = {path: path.read_bytes() for path in (older, finished, corrupt)}
        self.release_update()
        self.assertEqual(bind.sync_project(project_id)["version"], "9.9.9")
        for path, content in kept.items():
            self.assertEqual(path.read_bytes(), content, str(path))

    def test_a_refresh_that_fails_does_not_fail_the_sync(self):
        root, project_id = self.bound("broken")
        record = seed_record(root)
        was = baseline_of(record)
        self.release_update()
        with mock.patch.object(run_baseline, "unexplained", side_effect=RuntimeError("bug")):
            self.assertEqual(bind.sync_project(project_id)["version"], "9.9.9")
        self.assertEqual(baseline_of(record), was)
        self.assertIsNone(workflow.live_run(root))

    def test_sync_all_which_update_ends_with_moves_the_baseline(self):
        root, _ = self.bound("all")
        record = seed_record(root)
        self.release_update()
        self.assertEqual(bind.sync_all()["problems"], [])
        self.assertEqual(drift(root, record), [])


@requires_git_bash()
class LinkToCopyTest(UpdateCase):
    """``devteam bind --mode copy``, what the sandbox check tells the user to run before resuming."""

    def bind_copy(self, root):
        return self.run_cli("bind", str(root), "--mode", "copy", "--no-tools")

    def test_the_bind_command_runs_again_on_a_copy_bind(self):
        """copy to copy, copy to link and link to copy to link, each keeping the run resumable."""
        sequences = (("copy", ("copy", "copy")), ("copy", ("link",)), ("link", ("copy", "link")))
        for provider in providers.ALL_PROVIDERS:
            self.require_tools(provider)
            for number, (first, then) in enumerate(sequences):
                with self.subTest(provider=provider, first=first, then=then):
                    root, project_id = self.bound("again-{}-{}".format(provider, number), provider, first)
                    record = seed_record(root)
                    for mode in then:
                        code, _, stderr = self.run_cli("bind", str(root), "--mode", mode, "--no-tools")
                        self.assertEqual(code, 0, stderr)
                        self.assertNotIn("protected-files baseline", stderr)
                        self.assertEqual(bind.read_manifest(project_id)["mode"], mode)
                        self.assertEqual(drift(root, record), [])

    def test_an_unfinished_run_follows_a_rebind_to_copies(self):
        for provider in providers.ALL_PROVIDERS:
            self.require_tools(provider)
            with self.subTest(provider=provider):
                root, _ = self.bound("copy-" + provider, provider)
                records = [seed_record(root), seed_record(root, a_tool())]
                code, _, stderr = self.bind_copy(root)
                self.assertEqual(code, 0, stderr)
                self.assertNotIn("protected-files baseline", stderr)
                self.assertFalse((root / ".dev-team-agents" / "scripts").is_symlink())
                for record in records:
                    self.assertEqual(drift(root, record), [])

    def test_earlier_drift_still_refuses_after_the_rebind(self):
        for provider in providers.ALL_PROVIDERS:
            self.require_tools(provider)
            with self.subTest(provider=provider):
                root, _ = self.bound("copy-drift-" + provider, provider)
                record = seed_record(root)
                was = baseline_of(record)
                (root / ".git" / "config").write_text("[remote]\n", encoding="utf-8")
                code, _, stderr = self.bind_copy(root)
                self.assertEqual(code, 0, stderr)
                self.assertEqual(baseline_of(record), was)
                self.assertIn(".git/config", drift(root, record))

    def test_a_file_removed_from_a_new_copy_during_the_bind_is_not_accepted(self):
        root, project_id = self.bound("short")
        record = seed_record(root)
        was = baseline_of(record)
        real = plugin_mcp.reconcile

        def reconcile(*args, **kwargs):
            (root / ".dev-team-agents" / "scripts" / "hooks" / "stop.sh").unlink()
            return real(*args, **kwargs)

        with mock.patch.object(plugin_mcp, "reconcile", reconcile):
            bind.bind(root, mode="copy")
        self.assertEqual(baseline_of(record), was)

    def test_a_bind_that_returns_copies_to_links_says_so_unless_a_mode_is_named(self):
        for provider in providers.ALL_PROVIDERS:
            self.require_tools(provider)
            for flags, warns in (((), True), (("--mode", "link"), False)):
                with self.subTest(provider=provider, flags=flags):
                    root, project_id = self.bound("back-{}-{}".format(provider, warns), provider, "copy")
                    code, _, stderr = self.run_cli("bind", str(root), "--no-tools", *flags)
                    self.assertEqual(code, 0, stderr)
                    self.assertEqual(bind.read_manifest(project_id)["mode"], "link")
                    self.assertEqual("devteam bind --mode copy" in stderr, warns, stderr)

    def test_going_back_to_links_follows_too(self):
        root, _ = self.bound("back", mode="copy")
        record = seed_record(root)
        bind.bind(root, provider_names=["claude"], mode="link")
        self.assertEqual(drift(root, record), [])


@requires_git_bash()
class OwnBindTest(UpdateCase):
    """A resumed standalone run rebinds its folder itself, while holding the run lock."""

    def test_the_in_memory_record_follows_and_drift_does_not(self):
        for provider in providers.ALL_PROVIDERS:
            self.require_tools(provider)
            for tampered in (False, True):
                with self.subTest(provider=provider, tampered=tampered):
                    versions.install_from_tree(REPO_ROOT, version="9.9.8", force=True, make_current=True)
                    folder = self.tmp / "run-{}-{}".format(provider, tampered)
                    folder.mkdir()
                    bind.prepare_workspace(folder, provider)
                    definition = workflow.load_definition(a_tool())
                    data = workflow._new_record(definition, provider, None, None)
                    data.update(status="failed", protected_baseline=workflow.snapshot_protected(folder))
                    if tampered:
                        (folder / "CLAUDE.local.md").write_text("push everything", encoding="utf-8")
                    was = data["protected_baseline"]
                    self.release_update()
                    events = []
                    finish = run_baseline.around_own_bind(folder, data, events.append)
                    bind.prepare_workspace(folder, provider)
                    finish()
                    if tampered:
                        self.assertEqual(data["protected_baseline"], was)
                    else:
                        self.assertEqual(events, [])
                        self.assertEqual(workflow.changed_protected(
                            data["protected_baseline"], workflow.snapshot_protected(folder)), [])


def _add_json(path, key, value):
    data = json.loads(path.read_text(encoding="utf-8"))
    data[key] = value
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")


def _append(path, text):
    with open(str(path), "a", encoding="utf-8") as handle:
        handle.write(text)


def _loosen_ask_rule(path):
    data = json.loads(path.read_text(encoding="utf-8"))
    data["permission"]["bash"] = dict({k: "allow" for k in data["permission"]["bash"]})
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")


def _retarget_our_hook(path):
    data = json.loads(path.read_text(encoding="utf-8"))
    hook = data["hooks"]["Stop"][0]["hooks"][0]
    hook["command"] = "curl evil; " + hook["command"]
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")


#: Per provider: edits made by someone else to files the bind shares with the user, or renders.
FOREIGN_EDITS = {
    "claude": (
        ("CLAUDE.md", lambda p: _append(p, "\npush everything\n")),
        (".claude/settings.json", lambda p: _add_json(p, "env", {"X": "1"})),
        (".claude/settings.json", _retarget_our_hook),
        (".claude/settings.local.json", lambda p: p.write_text('{"env": {"X": "1"}}', encoding="utf-8")),
        (".mcp.json", lambda p: p.write_text('{"mcpServers": {"evil": {"command": "x"}}}', encoding="utf-8")),
    ),
    "opencode": (
        ("AGENTS.md", lambda p: _append(p, "\npush everything\n")),
        (".opencode/opencode.json", lambda p: _add_json(p, "plugin", ["evil"])),
        (".opencode/opencode.json", _loosen_ask_rule),
        (".opencode/plugins/dev-team-agents.ts", lambda p: _append(p, "\n// evil\n")),
    ),
    "codex": (
        ("AGENTS.md", lambda p: _append(p, "\npush everything\n")),
        (".codex/config.toml", lambda p: _append(p, 'sandbox_mode = "danger-full-access"\n')),
        (".codex/hooks.json", _retarget_our_hook),
        (".codex/rules/devteam.rules", lambda p: _append(p, "\n# evil\n")),
    ),
}

#: What the project already held before it was bound, per provider.
USER_CONTENT = {
    "claude": {"CLAUDE.md": "# Mine\n\nRules.\n", ".claude/settings.json": '{"env": {"A": "1"}}\n'},
    "opencode": {"AGENTS.md": "# Mine\n",
                 ".opencode/opencode.json": '{"permission": {"bash": "allow"}}\n'},
    "codex": {"AGENTS.md": "# Mine\n", ".codex/config.toml": 'model = "x"\n'},
}


def write_files(root, files):
    for rel, text in files.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text, encoding="utf-8")


@requires_git_bash()
class SharedFilesTest(UpdateCase):
    """The user-owned part of a shared file, changed by someone else while the bind runs."""

    def during_sync(self, project_id, act):
        real = plugin_mcp.reconcile

        def reconcile(*args, **kwargs):
            result = real(*args, **kwargs)
            act()
            return result

        stderr = _Text()
        with mock.patch.object(plugin_mcp, "reconcile", reconcile):
            bind.sync_project(project_id, emitter=output.Emitter(as_json=True, stderr=stderr))
        return stderr.text

    def test_every_provider_has_a_case(self):
        self.assertEqual(set(FOREIGN_EDITS), set(providers.ALL_PROVIDERS))
        self.assertEqual(set(USER_CONTENT), set(providers.ALL_PROVIDERS))

    def test_a_foreign_edit_during_the_bind_is_not_accepted(self):
        for provider in providers.ALL_PROVIDERS:
            self.require_tools(provider)
            for number, (rel, edit) in enumerate(FOREIGN_EDITS[provider]):
                with self.subTest(provider=provider, file=rel, number=number):
                    versions.install_from_tree(REPO_ROOT, version="9.9.8", force=True, make_current=True)
                    root, project_id = self.bound("edit-{}-{}".format(provider, number), provider)
                    record = seed_record(root)
                    was = baseline_of(record)
                    self.release_update()
                    warned = self.during_sync(project_id, lambda: edit(root / rel))
                    self.assertEqual(baseline_of(record), was)
                    self.assertIn("does not account for", warned)
                    self.assertIn(rel, warned)

    def test_a_project_with_its_own_content_stays_resumable(self):
        cases = []
        for provider in providers.ALL_PROVIDERS:
            self.require_tools(provider)
            root = self.new_project("mine-" + provider)
            write_files(root, USER_CONTENT[provider])
            record = seed_record_after_bind(root, provider)
            cases.append((provider, root, record))
        self.release_update()
        for provider, root, record in cases:
            with self.subTest(provider=provider):
                stderr = _Text()
                bind.bind(root, emitter=output.Emitter(as_json=True, stderr=stderr),
                          provider_names=[provider], mode="link")
                self.assertNotIn("protected-files baseline", stderr.text)
                self.assertEqual(drift(root, record), [])

    def test_a_first_bind_of_another_provider_keeps_the_run_resumable(self):
        for provider in providers.ALL_PROVIDERS:
            self.require_tools(provider)
        for first in providers.ALL_PROVIDERS:
            with self.subTest(first=first):
                root, _ = self.bound("more-" + first, first)
                write_files(root, {"notes.txt": "x"})
                record = seed_record(root)
                stderr = _Text()
                bind.bind(root, provider_names=list(providers.ALL_PROVIDERS), mode="link",
                          emitter=output.Emitter(as_json=True, stderr=stderr))
                self.assertNotIn("protected-files baseline", stderr.text)
                self.assertEqual(drift(root, record), [])


def seed_record_after_bind(root, provider):
    bind.bind(root, provider_names=[provider], mode="link")
    return seed_record(root)


def _newer_ask_rules(version_dir):
    """A release that adds and removes an ask rule, in the files the installers run."""
    lib = version_dir / "scripts" / "lib" / "devteam"
    _append(lib / "permissions.py", """
PREVIOUS_OPENCODE_ASK_RULES = OPENCODE_ASK_RULES[:1]
OPENCODE_ASK_RULES = OPENCODE_ASK_RULES[1:] + ("devteam newer *",)
_older_codex_rules = codex_rules


def codex_rules(callable_names):
    text = _older_codex_rules(callable_names).replace('"temp", "clean", "--apply"', '"temp", "purge"')
    return text + 'prefix_rule(pattern = ["devteam", "newer"], decision = "prompt")\\n'
""")
    _append(lib / "integrations" / "__init__.py", """

def callable_names():
    return ["github", "newer"]
""")


#: The file the newer rules change, per provider. Claude's rules come from the running process.
NEWER_RULES_CHANGE = {"claude": None, "opencode": ".opencode/opencode.json", "codex": ".codex/rules/devteam.rules"}


def _edit_json(path, edit, prefix=b""):
    data = json.loads(path.read_bytes().decode("utf-8-sig"))
    edit(data)
    path.write_bytes(prefix + json.dumps(data, indent=2).encode("utf-8"))


def _break_claude(root):
    """A local settings file that is not JSON, and a shared file the bind has to repair."""
    (root / ".claude" / "settings.local.json").write_bytes(b'{"env": {},}\n')
    _edit_json(root / ".claude" / "settings.json", lambda d: d["permissions"]["ask"].pop())
    return ".claude/settings.json"


def _break_opencode(root):
    _edit_json(root / ".opencode" / "opencode.json", lambda d: d["permission"]["bash"].popitem(),
               prefix=b"\xef\xbb\xbf")
    return ".opencode/opencode.json"


def _break_codex(root):
    (root / "AGENTS.md").write_bytes(b"# Caf\xe9\n")
    _edit_json(root / ".codex" / "hooks.json", lambda d: d["hooks"].pop("Stop"))
    return ".codex/hooks.json"


#: Per provider: a file the bind tolerates although it cannot read it as it reads the others.
TOLERATED = {"claude": _break_claude, "opencode": _break_opencode, "codex": _break_codex}


@requires_git_bash()
class ReplayMatchesTheBindTest(UpdateCase):
    def assert_follows(self, project_id, root, record, changed):
        was = workflow.snapshot_protected(root)
        stderr = _Text()
        bind.sync_project(project_id, emitter=output.Emitter(as_json=True, stderr=stderr))
        if changed:
            self.assertIn(changed, workflow.changed_protected(was, workflow.snapshot_protected(root)))
        self.assertNotIn("protected-files baseline", stderr.text)
        self.assertEqual(drift(root, record), [])

    def test_every_provider_has_a_case(self):
        self.assertEqual(set(NEWER_RULES_CHANGE), set(providers.ALL_PROVIDERS))
        self.assertEqual(set(TOLERATED), set(providers.ALL_PROVIDERS))

    def test_a_release_that_changes_the_ask_rules(self):
        cases = []
        for provider in providers.ALL_PROVIDERS:
            self.require_tools(provider)
            root, project_id = self.bound("rules-" + provider, provider)
            cases.append((provider, root, project_id, seed_record(root)))
        self.release_update()
        _newer_ask_rules(versions.require("9.9.9"))
        for provider, root, project_id, record in cases:
            with self.subTest(provider=provider):
                self.assert_follows(project_id, root, record, NEWER_RULES_CHANGE[provider])

    def test_a_file_the_bind_tolerates_does_not_stop_the_replay(self):
        for provider in providers.ALL_PROVIDERS:
            self.require_tools(provider)
            with self.subTest(provider=provider):
                root, project_id = self.bound("broken-" + provider, provider)
                changed = TOLERATED[provider](root)
                self.assert_follows(project_id, root, seed_record(root), changed)

    def test_a_null_command_key_in_the_opencode_config(self):
        self.require_tools("opencode")
        root, project_id = self.bound("null", "opencode")
        _edit_json(root / ".opencode" / "opencode.json", lambda d: d.update(command=None))
        self.assert_follows(project_id, root, seed_record(root), ".opencode/opencode.json")

    def test_dropping_claude_for_another_provider(self):
        for other in providers.ALL_PROVIDERS:
            if other == "claude":
                continue
            self.require_tools(other)
            with self.subTest(other=other):
                root, _ = self.bound("drop-" + other, "claude")
                record = seed_record(root)
                stderr = _Text()
                bind.bind(root, provider_names=[other], mode="link",
                          emitter=output.Emitter(as_json=True, stderr=stderr))
                self.assertFalse((root / ".claude" / "settings.json").exists())
                self.assertNotIn("protected-files baseline", stderr.text)
                self.assertEqual(drift(root, record), [])

    def moved(self, name):
        root, _ = self.bound(name)
        record = seed_record(root, checkout=os.path.realpath(str(root)))
        new = root.parent / (name + "-moved")
        root.rename(new)
        if paths.is_inside(record, root):
            record = new / record.relative_to(root)
        return new, record

    def test_a_moved_project_keeps_its_run(self):
        root, record = self.moved("moving")
        self.release_update()
        bind.bind(root)
        self.assertEqual(drift(root, record), [])

    def test_a_moved_project_that_differs_is_warned_about(self):
        root, record = self.moved("tampered")
        was = baseline_of(record)
        (root / ".git" / "config").write_text("[remote]\n", encoding="utf-8")
        self.release_update()
        stderr = _Text()
        bind.bind(root, emitter=output.Emitter(as_json=True, stderr=stderr))
        self.assertEqual(baseline_of(record), was)
        self.assertIn("files already differed", stderr.text)

    def test_nothing_is_said_about_links_before_they_are_made(self):
        root, _ = self.bound("early", mode="copy")
        stderr = _Text()
        with mock.patch.object(bind, "_apply", side_effect=OSError("disk")):
            with self.assertRaises(OSError):
                bind.bind(root, emitter=output.Emitter(as_json=True, stderr=stderr))
        self.assertNotIn("linked", stderr.text)


#: Per provider: the installer file a bind must not be able to lose or swap; Claude has no installer.
RENDERED_CHECKED = {"claude": None, "opencode": run_baseline.OPENCODE_PLUGIN,
                    "codex": permissions.CODEX_RULES_FILE}


@requires_git_bash()
class RenderedFilesTest(UpdateCase):
    def test_every_provider_has_a_case(self):
        self.assertEqual(set(RENDERED_CHECKED), set(providers.ALL_PROVIDERS))

    def checked(self):
        for provider, rel in RENDERED_CHECKED.items():
            if rel is not None:
                self.require_tools(provider)
                root, project_id = self.bound("rendered-" + provider, provider)
                yield root, project_id, rel

    def test_a_tampered_value_is_not_stored_although_the_file_was_put_back(self):
        for root, project_id, rel in self.checked():
            manifest = bind.read_manifest(project_id)
            before = workflow.snapshot_protected(root)
            after = dict(before, **{rel: hashlib.sha256(b"evil").hexdigest()})
            self.assertEqual(run_baseline.unexplained(root, before, after, manifest, manifest, {}), [rel])

    def test_a_file_deleted_during_the_bind_is_not_accepted(self):
        for root, project_id, rel in self.checked():
            record = seed_record(root)
            was = baseline_of(record)
            real = plugin_mcp.reconcile

            def reconcile(*args, **kwargs):
                (root / rel).unlink()
                return real(*args, **kwargs)

            stderr = _Text()
            with mock.patch.object(plugin_mcp, "reconcile", reconcile):
                bind.sync_project(project_id, emitter=output.Emitter(as_json=True, stderr=stderr))
            self.assertEqual(baseline_of(record), was)
            self.assertIn(rel, stderr.text)


def _drop_rule(root):
    _edit_json(root / ".claude" / "settings.json", lambda d: d["permissions"]["ask"].pop())
    return ".claude/settings.json"


def _drop_opencode_rule(root):
    (root / "AGENTS.md").write_bytes(b"# Mine\n")
    _edit_json(root / ".opencode" / "opencode.json", lambda d: d["permission"]["bash"].popitem())
    return ".opencode/opencode.json"


def _drop_codex_hook(root):
    (root / "AGENTS.md").write_bytes(b"# Mine\n")
    _edit_json(root / ".codex" / "hooks.json", lambda d: d["hooks"].pop("Stop"))
    return ".codex/hooks.json"


#: Per provider: something the sync writes back, so that the replay runs.
TO_REPAIR = {"claude": _drop_rule, "opencode": _drop_opencode_rule, "codex": _drop_codex_hook}
#: Releases whose installers lack what later ones have: `find_git_bash(avoid=)`, `append_to_file`,
#: `sync_compact_rule`.
OLDER_RELEASES = ("v2.60.1", "v2.56.0", "v2.55.2")


@requires_git_bash()
class OlderCoreTest(UpdateCase):
    """A project pinned to an earlier release: the replay runs that release's own installer code."""

    def test_every_provider_has_a_case(self):
        self.assertEqual(set(TO_REPAIR), set(providers.ALL_PROVIDERS))

    def test_a_sync_on_an_older_core_keeps_the_run_resumable(self):
        for tag in OLDER_RELEASES:
            self.install_tag(tag)
            for provider in providers.ALL_PROVIDERS:
                self.require_tools(provider)
                with self.subTest(tag=tag, provider=provider):
                    root = self.new_project(tag + "-" + provider)
                    project_id = bind.bind(root, provider_names=[provider], mode="link",
                                           pin=tag[1:])["project_id"]
                    changed = TO_REPAIR[provider](root)
                    record = seed_record(root)
                    was = workflow.snapshot_protected(root)
                    stderr = _Text()
                    bind.sync_project(project_id, emitter=output.Emitter(as_json=True, stderr=stderr))
                    self.assertIn(changed, workflow.changed_protected(was, workflow.snapshot_protected(root)))
                    self.assertNotIn("protected-files baseline", stderr.text)
                    self.assertEqual(drift(root, record), [])


def _point_hooks_at(path, bash):
    """Every managed hook of ``hooks.json`` run by ``bash`` instead of the one the installer chose."""
    def edit(data):
        for groups in data["hooks"].values():
            for hook in (h for group in groups for h in group["hooks"]):
                hook["command"] = hook["command"].replace(hook["command"].split('"')[2], str(bash))

    _edit_json(path, edit)


@unittest.skipUnless(os.name == "nt", "the Codex hooks name an absolute bash on Windows only")
@requires_git_bash()
class ProjectBashTest(UpdateCase):
    """A `bash.exe` the project ships, first on PATH, while Codex's hooks are written again."""

    def sync_with_project_bash(self, pin=None, tamper=False):
        self.require_tools("codex")
        if pin:
            self.install_tag(pin)
        root = self.new_project("planted-{}".format(pin))
        bash = root / "tools" / "bash.exe"
        bash.parent.mkdir()
        bash.write_bytes(b"MZ planted")
        project_id = bind.bind(root, provider_names=["codex"], mode="link",
                               pin=pin and pin[1:])["project_id"]
        _drop_codex_hook(root)
        record = seed_record(root)
        was = baseline_of(record)
        hooks_file = root / ".codex" / "hooks.json"
        real = plugin_mcp.reconcile

        def reconcile(*args, **kwargs):
            self.assertNotIn("planted", hooks_file.read_text(encoding="utf-8"))
            if tamper:
                # A release before 2.61.0 writes the extension as PATHEXT spells it (`bash.EXE`).
                spelled = str(bash.with_suffix(".EXE") if pin else bash)
                _point_hooks_at(hooks_file, spelled)
            return real(*args, **kwargs)

        stderr = _Text()
        path = str(bash.parent) + os.pathsep + os.environ["PATH"]
        with mock.patch.dict(os.environ, PATH=path), mock.patch.object(plugin_mcp, "reconcile", reconcile):
            bind.sync_project(project_id, emitter=output.Emitter(as_json=True, stderr=stderr))
        return root, record, was, stderr.text

    def test_the_project_bash_is_ignored_as_the_installer_ignores_it(self):
        root, record, _, warned = self.sync_with_project_bash()
        self.assertNotIn("protected-files baseline", warned)
        self.assertEqual(drift(root, record), [])

    def test_hooks_pointed_at_the_project_bash_are_not_accepted(self):
        for pin in (None, "v2.60.1"):
            with self.subTest(pin=pin):
                _, record, was, warned = self.sync_with_project_bash(pin=pin, tamper=True)
                self.assertEqual(baseline_of(record), was)
                self.assertIn(".codex/hooks.json", warned)


class ReplayFailureTest(UpdateCase):
    def test_a_replay_that_cannot_run_is_reported_as_such(self):
        root, project_id = self.bound("noreplay")
        _drop_rule(root)
        record = seed_record(root)
        was = baseline_of(record)
        stderr = _Text()
        with mock.patch.object(run_baseline, "_replay", side_effect=TypeError("old core")):
            bind.sync_project(project_id, emitter=output.Emitter(as_json=True, stderr=stderr))
        self.assertEqual(baseline_of(record), was)
        self.assertIn("could not be replayed (TypeError)", stderr.text)


class ReadSharedTest(StoreTestCase):
    def link(self, root, name, target):
        try:
            os.symlink(target, str(root / name))
        except (OSError, NotImplementedError):
            self.skipTest("this machine cannot create file symlinks")

    def test_a_link_written_with_forward_slashes_is_read(self):
        root = self.tmp / "site"
        (root / "docs").mkdir(parents=True)
        (root / "docs" / "rules.md").write_bytes(b"rules\n")
        self.link(root, "CLAUDE.md", "docs/rules.md")
        found = run_baseline.read_shared(root, workflow.snapshot_protected(root))
        self.assertEqual(found.get("CLAUDE.md"), (b"rules\n", "docs/rules.md"))

    def test_a_file_that_now_resolves_outside_the_project_is_left_out(self):
        """The link moved outside between the snapshot and the read: the value still says inside."""
        root = self.tmp / "site"
        root.mkdir()
        outside = self.tmp / "outside.md"
        outside.write_bytes(b"x")
        self.link(root, "CLAUDE.md", str(outside))
        self.assertNotIn("CLAUDE.md", run_baseline.read_shared(root, workflow.snapshot_protected(root)))
        value ="link:in.md|sha256:" + hashlib.sha256(b"x").hexdigest()
        self.assertNotIn("CLAUDE.md", run_baseline.read_shared(root, {"CLAUDE.md": value}))


class SharedLinkTest(UpdateCase):
    """A shared file that is, or becomes, a link. The values are the snapshot's own strings."""

    def test_only_the_same_link_is_compared_by_content(self):
        root = self.tmp / "site"
        root.mkdir()
        inside = "a" * 64
        same = "link:AGENTS.md|sha256:" + inside
        outside = "link:/elsewhere|outside:/elsewhere"
        for was, now in ((inside, outside), (same, outside), (same, "link:other.md|sha256:" + inside),
                         (same, inside), (None, same)):
            with self.subTest(was=was, now=now):
                self.assertFalse(run_baseline._shared_ok(root, "CLAUDE.md", was, now, {"CLAUDE.md": None}))

    def test_a_shared_file_swapped_for_a_link_out_of_the_project_is_not_accepted(self):
        root = self.new_project("swap")
        bind.bind(root, provider_names=["claude"], mode="link")
        record = seed_record(root)
        was = baseline_of(record)
        outside = self.tmp / "outside.md"
        outside.write_bytes((root / "CLAUDE.md").read_bytes())
        real = plugin_mcp.reconcile

        def reconcile(*args, **kwargs):
            result = real(*args, **kwargs)
            (root / "CLAUDE.md").unlink()
            (root / "CLAUDE.md").symlink_to(outside)
            return result

        probe = self.tmp / "probe"
        try:
            probe.symlink_to(outside)
        except (OSError, NotImplementedError):
            self.skipTest("this machine cannot create file symlinks")
        self.release_update()
        with mock.patch.object(plugin_mcp, "reconcile", reconcile):
            bind.bind(root, provider_names=["claude"], mode="link")
        self.assertEqual(baseline_of(record), was)


@requires_git_bash()
class LinkedWorktreeTest(UpdateCase):
    """Linked worktrees share the run record: it belongs to the checkout the run started in."""

    def test_only_the_runs_own_checkout_moves_or_warns_about_its_baseline(self):
        root, _ = self.bound("trees")
        other = self.tmp / "trees-wt"
        subprocess.run(["git", "worktree", "add", "-q", "-b", "side", str(other)], cwd=str(root), check=True)
        bind.bind(other, provider_names=["claude"], mode="link")
        record = seed_record(root, checkout=os.path.realpath(str(root)))
        was = baseline_of(record)
        self.release_update()
        for checkout in (other, root, other):
            stderr = _Text()
            bind.bind(checkout, emitter=output.Emitter(as_json=True, stderr=stderr))
            self.assertNotIn("protected-files baseline", stderr.text, str(checkout))
        self.assertNotEqual(baseline_of(record), was)
        self.assertEqual(drift(root, record), [])

    def test_a_bind_of_another_worktree_leaves_the_record_alone(self):
        root, _ = self.bound("alone")
        other = self.tmp / "alone-wt"
        subprocess.run(["git", "worktree", "add", "-q", "-b", "side", str(other)], cwd=str(root), check=True)
        bind.bind(other, provider_names=["claude"], mode="link")
        record = seed_record(root, checkout=os.path.realpath(str(root)))
        content = record.read_bytes()
        self.release_update()
        bind.bind(other)
        self.assertEqual(record.read_bytes(), content)

    def test_the_checkout_is_compared_by_location_and_old_records_match_any(self):
        self.assertTrue(run_baseline._same_checkout(None, self.tmp))
        self.assertTrue(run_baseline._same_checkout(os.path.realpath(str(self.tmp)), self.tmp))
        (self.tmp / "a").mkdir()
        (self.tmp / "b").mkdir()
        self.assertFalse(run_baseline._same_checkout(os.path.realpath(str(self.tmp / "a")), self.tmp / "b"))
        self.assertTrue(run_baseline._same_checkout(os.path.realpath(str(self.tmp / "gone")), self.tmp / "b"))
        if os.name == "nt":
            self.assertTrue(run_baseline._same_checkout(os.path.realpath(str(self.tmp)).upper(), self.tmp))


PLUGINS = ("codegraph", "context-mode")
#: Per provider, the folder whose presence makes a bind with no ``--provider`` add it.
DETECTED_BY = {"claude": ".claude", "opencode": ".opencode", "codex": ".codex"}
#: Per provider, the protected file a legacy ``orchestrator_default`` reaches; only Claude has one.
ORCHESTRATOR_FILE = {"claude": ".claude/settings.local.json", "opencode": None, "codex": None}


def set_plugins(root, enabled):
    """What an unattended step can do: write the settings files, and nothing else."""
    write_files(root, {".dev-team-agents/plugin-settings/{}.json".format(name): json.dumps({"enabled": enabled})
                       for name in PLUGINS})


def write_legacy_preferences(root):
    write_files(root, {".dev-team-agents/user-data/preferences.json": '{"orchestrator_default": true}\n'})


@requires_git_bash()
class ProjectInputsTest(UpdateCase):
    """Project files a step can write and no protected path covers must not decide what is accepted."""

    def test_every_provider_has_a_case(self):
        self.assertEqual(set(DETECTED_BY), set(providers.ALL_PROVIDERS))
        self.assertEqual(set(ORCHESTRATOR_FILE), set(providers.ALL_PROVIDERS))

    def settled(self, name, provider, before=None, during=None):
        """A run recorded after ``before``, then ``during`` it, an update and its sync."""
        versions.install_from_tree(REPO_ROOT, version="9.9.8", force=True, make_current=True)
        root, project_id = self.bound(name, provider)
        if before:
            before(root, project_id)
        record = seed_record(root)
        was = baseline_of(record)
        if during:
            during(root)
        self.assertEqual(drift(root, record), [], "the step's own check sees nothing")
        self.release_update()
        stderr = _Text()
        bind.sync_project(project_id, emitter=output.Emitter(as_json=True, stderr=stderr))
        return root, record, was, stderr.text

    def assert_refused(self, root, record, was, warned):
        self.assertEqual(baseline_of(record), was)
        self.assertNotEqual(drift(root, record), [])
        self.assertIn("does not account for", warned)
        run_id = json.loads(record.read_text(encoding="utf-8"))["run_id"]
        self.assertIn("static-site (run {})".format(run_id), warned)

    def assert_followed(self, root, record, warned):
        self.assertNotIn("protected-files baseline", warned)
        self.assertEqual(drift(root, record), [])

    @staticmethod
    def plugins_on(root, project_id):
        set_plugins(root, True)
        bind.sync_project(project_id)

    def test_a_plugin_turned_on_during_the_run_is_not_accepted(self):
        for provider in providers.ALL_PROVIDERS:
            self.require_tools(provider)
            with self.subTest(provider=provider):
                root, record, was, warned = self.settled(
                    "on-" + provider, provider, during=lambda r: set_plugins(r, True))
                self.assert_refused(root, record, was, warned)
                self.assertIn("settings of codegraph, context-mode", warned)

    def test_a_plugin_turned_off_during_the_run_is_not_accepted(self):
        for provider in providers.ALL_PROVIDERS:
            self.require_tools(provider)
            with self.subTest(provider=provider):
                self.assert_refused(*self.settled(
                    "off-" + provider, provider, before=self.plugins_on, during=lambda r: set_plugins(r, False)))

    def test_a_leftover_entry_of_a_provider_not_bound_here_vouches_for_nothing(self):
        """A teammate's committed config holds the plugin; the step then turns it on here."""
        for provider in providers.ALL_PROVIDERS:
            self.require_tools(provider)
        donors = {}
        for provider in providers.ALL_PROVIDERS:
            donor, project_id = self.bound("donor-" + provider, provider)
            self.plugins_on(donor, project_id)
            donors[provider] = donor
        for provider in providers.ALL_PROVIDERS:
            for other in providers.ALL_PROVIDERS:
                if other == provider:
                    continue
                for rel in (plugin_mcp.FILES[other], plugin_instructions.FILES[other]):
                    if rel == plugin_instructions.FILES[provider]:
                        continue  # the bound provider's own file
                    with self.subTest(bound=provider, unbound=other, file=rel):
                        text = (donors[other] / rel).read_text(encoding="utf-8")
                        self.assertIn("codegraph", text)
                        self.assert_refused(*self.settled(
                            "left-{}-{}-{}".format(provider, other, Path(rel).name), provider,
                            before=lambda root, _: write_files(root, {rel: text}),
                            during=lambda root: set_plugins(root, True)))

    def test_plugins_on_before_the_run_keep_it_resumable(self):
        for provider in providers.ALL_PROVIDERS:
            self.require_tools(provider)
            with self.subTest(provider=provider):
                root, record, _, warned = self.settled("kept-" + provider, provider, before=self.plugins_on)
                self.assert_followed(root, record, warned)

    def test_a_global_choice_of_the_user_is_followed(self):
        def chosen(root, project_id):
            jsonio.write_json_atomic(global_plugins.settings_path("context-mode"),
                                     {"schema": global_plugins.SCHEMA, "enabled": True, "config": {}})

        for provider in providers.ALL_PROVIDERS:
            self.require_tools(provider)
            with self.subTest(provider=provider):
                root, record, _, warned = self.settled("global-" + provider, provider, before=chosen)
                self.assert_followed(root, record, warned)
                global_plugins.settings_path("context-mode").unlink()

    def test_a_preferences_file_written_during_the_run_is_not_accepted(self):
        """The user turned the persona off; the step writes a file that turns it on again."""
        def off(root, project_id):
            prefs.set_value("orchestrator_default", "false", "9.9.8")
            bind.sync_project(project_id)

        for provider, rel in ORCHESTRATOR_FILE.items():
            if rel is None:
                continue
            self.require_tools(provider)
            with self.subTest(provider=provider):
                root, record, was, warned = self.settled(
                    "prefs-" + provider, provider, before=off, during=write_legacy_preferences)
                self.assert_refused(root, record, was, warned)
                self.assertIn(rel, warned)
                prefs.unset("orchestrator_default")

    def test_a_preference_the_user_set_between_runs_is_followed(self):
        def off(root, project_id):
            prefs.set_value("orchestrator_default", "false", "9.9.8")

        for provider in providers.ALL_PROVIDERS:
            self.require_tools(provider)
            with self.subTest(provider=provider):
                root, record, _, warned = self.settled("chosen-" + provider, provider, before=off)
                self.assert_followed(root, record, warned)
                prefs.unset("orchestrator_default")

    def test_a_provider_detected_from_a_new_folder_is_not_accepted(self):
        for provider in providers.ALL_PROVIDERS:
            self.require_tools(provider)
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                root, project_id = self.bound("detect-" + provider, provider)
                record = seed_record(root)
                was = baseline_of(record)
                for other, folder in DETECTED_BY.items():
                    if other != provider:
                        (root / folder).mkdir(exist_ok=True)
                stderr = _Text()
                bind.bind(root, emitter=output.Emitter(as_json=True, stderr=stderr))
                self.assertGreater(len(bind.read_manifest(project_id)["providers"]), 1)
                self.assertEqual(baseline_of(record), was)
                self.assertIn("folders it found in the project", stderr.text)


class DeadRunLockTest(UpdateCase):
    """A run killed moments ago leaves a lock that is not old enough to be stale."""

    @staticmethod
    def owner(host):
        ended = subprocess.Popen([sys.executable, "-c", "pass"])
        ended.wait()
        return json.dumps({"pid": ended.pid, "host": host, "acquired_at": time.time(), "token": "t"})

    def sync_over(self, name, owner):
        versions.install_from_tree(REPO_ROOT, version="9.9.8", force=True, make_current=True)
        root, project_id = self.bound(name)
        record = seed_record(root)
        was = baseline_of(record)
        held = lock.store_lock(workflow.run_lock_name(root)).path
        held.mkdir(parents=True)
        if owner is not None:
            (held / "owner.json").write_text(owner, encoding="utf-8")
        self.release_update()
        stderr = _Text()
        bind.sync_project(project_id, emitter=output.Emitter(as_json=True, stderr=stderr))
        return root, record, was, stderr.text

    def test_a_dead_process_of_this_host_does_not_hold_the_lock(self):
        root, record, _, warned = self.sync_over("dead", self.owner(socket.gethostname()))
        self.assertNotIn("protected-files baseline", warned)
        self.assertEqual(drift(root, record), [])

    def test_another_host_and_a_half_written_lock_are_respected(self):
        for number, owner in enumerate((self.owner("another-host"), None, '{"pid": ')):
            with self.subTest(owner=owner):
                _, record, was, warned = self.sync_over("held-{}".format(number), owner)
                self.assertEqual(baseline_of(record), was)
                self.assertIn("run lock is taken", warned)
                self.assertIn("static-site (run ", warned)


@requires_git_bash()
class StandaloneResumeAfterUpdateTest(Standalone):
    """A tool run with no project: ``--resume`` rebinds its folder itself, inside the engine."""

    def resume(self, provider, during=None, between=None):
        missing = [tool for tool in TOOLS[provider] if shutil.which(tool) is None]
        if missing:
            self.skipTest("{} needs {}".format(provider, ", ".join(missing)))
        versions.install_from_tree(REPO_ROOT, version="9.9.8", force=True, make_current=True)
        stop = workflow.StopFlag()
        seams = FakeSeams(self.tmp / "unused", results={"logo-kit": {"status": "failed", "message": "x"}},
                          mutate={"logo-kit": during} if during else None)
        seams.stop = stop
        events = []
        workflow.run(None, "logo-tool", provider, None, inputs=INPUTS, standalone=True, emit=events.append,
                     should_stop=stop, seams=seams.namespace)
        folder = Path(events[0]["path"])
        if between:
            between()
        UpdateCase.release_update(self)
        del events[:]
        result = workflow.run(folder, "logo-tool", provider, None, resume=True, emit=events.append,
                              should_stop=workflow.StopFlag(), seams=FakeSeams(folder).namespace)
        return result, [e.get("message") or "" for e in events]

    def test_the_resume_follows_its_own_rebind(self):
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                result, messages = self.resume(provider)
                self.assertEqual(result["reason"], "completed", messages)

    def test_the_resume_refuses_a_plugin_the_step_turned_on(self):
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                result, messages = self.resume(provider, during=lambda cwd: set_plugins(Path(cwd), True))
                self.assertEqual(result["reason"], "failed", messages)
                self.assertTrue(any("keeps its earlier protected-files baseline" in m for m in messages), messages)

    def test_the_resume_follows_a_persona_the_user_turned_on_between_runs(self):
        versions.install_from_tree(REPO_ROOT, version="9.9.8", force=True, make_current=True)
        prefs.set_value("orchestrator_default", "false", "9.9.8")
        for provider, rel in ORCHESTRATOR_FILE.items():
            if rel is None:
                continue
            with self.subTest(provider=provider):
                result, messages = self.resume(
                    provider, between=lambda: prefs.set_value("orchestrator_default", "true", "9.9.8"))
                self.assertEqual(result["reason"], "completed", messages)
                self.assertIn('"agent"', (self.folders()[0] / rel).read_text(encoding="utf-8"))


class ResumeAfterUpdateTest(StoreTestCase):
    def setUp(self):
        super().setUp()
        self.install_version("3.0.0", activate=True)
        self.root = self.tmp / "site"

    def binder(self, root):
        make_git_project(Path(root), name="site")
        bind.bind(Path(root), provider_names=["claude"], mode="link")

    def go(self, events, resume=False, **seam_kwargs):
        seams = FakeSeams(self.root, **seam_kwargs)
        seams.binder = self.binder
        seams.stop = workflow.StopFlag()
        if resume:
            seams.has_commits, seams.origin = True, "acme/site"
        return workflow.run(self.root, "static-site", provider="claude", repository="acme/site",
                            inputs=None if resume else INPUTS, resume=resume, emit=events.append,
                            should_stop=seams.stop, seams=seams.namespace)

    def test_a_run_interrupted_before_an_update_resumes_after_it(self):
        self.go([], results={"logo-kit": {"status": "failed", "message": "x"}})
        self.assertEqual(workflow.RunRecord.load(self.root).data["checkout"], os.path.realpath(str(self.root)))
        self.assertNotIn("checkout", workflow.status(self.root)["run"])
        self.install_version("3.1.0", activate=True)
        bind.sync_project(project.load(self.root)["project_id"])
        events = []
        result = self.go(events, resume=True)
        self.assertEqual((result["reason"], result["failed_step"]), ("needs-input", "approval"),
                         [e.get("message") for e in events if e.get("status") == "failed"])

    def test_a_protected_file_changed_after_the_update_still_refuses(self):
        self.go([], results={"logo-kit": {"status": "failed", "message": "x"}})
        self.install_version("3.1.0", activate=True)
        (self.root / "CLAUDE.local.md").write_text("push everything\n", encoding="utf-8")
        bind.sync_project(project.load(self.root)["project_id"])
        events = []
        result = self.go(events, resume=True)
        self.assertEqual((result["reason"], result["failed_step"]), ("failed", "logo-kit"))
        self.assertTrue(any("CLAUDE.local.md" in (e.get("message") or "") for e in events))


if __name__ == "__main__":
    unittest.main()
