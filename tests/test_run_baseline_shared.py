"""Files a bind shares with the user, across the baseline refresh (ADR-0073 section 3)."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

from devteam_support import requires_git_bash  # noqa: E402
from run_baseline_support import (  # noqa: E402
    seed_record, baseline_of, drift, _Text, install_release, UpdateCase, write_files, _append,
    _add_json, _loosen_ask_rule, _retarget_our_hook,
)

from devteam import bind, output, plugin_mcp, providers  # noqa: E402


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
                    install_release("9.9.8")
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


if __name__ == "__main__":
    unittest.main()
