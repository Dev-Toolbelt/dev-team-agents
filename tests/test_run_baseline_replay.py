"""The baseline replay writes what the bind writes (ADR-0073 section 3)."""

from __future__ import annotations

import hashlib
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

from devteam_support import requires_git_bash  # noqa: E402
from run_baseline_support import seed_record, baseline_of, drift, _Text, UpdateCase, _append, _edit_json  # noqa: E402

from devteam import bind, output, paths, permissions, plugin_mcp, providers, run_baseline, versions, workflow  # noqa: E402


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


if __name__ == "__main__":
    unittest.main()
