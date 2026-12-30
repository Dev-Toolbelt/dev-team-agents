"""The baseline across ``devteam bind --mode copy`` and run again (ADR-0073 section 3)."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

from devteam_support import requires_git_bash  # noqa: E402
from run_baseline_support import seed_record, baseline_of, drift, LinkToCopyBase  # noqa: E402

from devteam import bind, plugin_mcp, providers  # noqa: E402


@requires_git_bash()
class LinkToCopyTest(LinkToCopyBase):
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

    def test_going_back_to_links_follows_too(self):
        root, _ = self.bound("back", mode="copy")
        record = seed_record(root)
        bind.bind(root, provider_names=["claude"], mode="link")
        self.assertEqual(drift(root, record), [])


if __name__ == "__main__":
    unittest.main()
