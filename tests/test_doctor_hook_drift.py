"""`devteam doctor` reports a hook matcher or plugin copy that predates the installed release."""

import json
import os
import shutil
import unittest

from devteam_support import REPO_ROOT, StoreTestCase, requires_bash

from devteam import bind, doctor, hooks, paths, providers, versions

SETTINGS = ".claude/settings.json"


def _needs(provider):
    need = {"opencode": ("bash", "python3", "jq"), "codex": ("bash", "python3")}.get(provider, ())
    return [t for t in need if shutil.which(t) is None]


def _read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def _write(path, data):
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def _make_claude_stale(root):
    path = root / SETTINGS
    data = _read(path)
    previous = hooks.PREVIOUS_MATCHERS["PostToolUse"][0]
    for entry in data["hooks"]["PostToolUse"]:
        if hooks._is_devteam_entry(entry, "post-tool-use.sh"):
            entry["matcher"] = previous
    _write(path, data)


def _make_codex_stale(root):
    path = root / providers.CODEX_HOOKS_FILE
    data = _read(path)
    for group in data["hooks"]["PostToolUse"]:
        group["matcher"] = "Bash"
    _write(path, data)


def _make_opencode_stale(root):
    plugin = root / providers.OPENCODE_PLUGIN_FILE
    plugin.write_text(plugin.read_text(encoding="utf-8") + "\n// an older release\n", encoding="utf-8")


#: One case per provider; the parity guard fails when a provider is added without one.
MAKE_STALE = {"claude": _make_claude_stale, "codex": _make_codex_stale, "opencode": _make_opencode_stale}
DRIFT_FRAGMENT = {"claude": "predates this release", "codex": "9.9.9 writes", "opencode": "differs from the copy"}


class ParityTest(unittest.TestCase):
    def test_every_provider_has_a_case(self):
        self.assertEqual(set(MAKE_STALE), set(providers.ALL_PROVIDERS))
        self.assertEqual(set(DRIFT_FRAGMENT), set(providers.ALL_PROVIDERS))


def _drift(report):
    return [f for f in report["findings"]
            if f["category"] == "hooks" and f["level"] == "warn"]


@requires_bash()
class HookDriftTest(StoreTestCase):
    def setUp(self):
        super().setUp()
        versions.install_from_tree(REPO_ROOT, version="9.9.9", force=True, make_current=True)
        self._home = os.environ.get("HOME")
        self.fake_home = self.tmp / "fake-home"
        self.fake_home.mkdir()
        os.environ["HOME"] = str(self.fake_home)
        self.addCleanup(self._restore_home)

    def _restore_home(self):
        if self._home is None:
            os.environ.pop("HOME", None)
        else:
            os.environ["HOME"] = self._home

    def test_a_fresh_bind_has_no_drift_and_a_stale_one_points_at_sync(self):
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                if _needs(provider):
                    self.skipTest("{} needs {}".format(provider, ", ".join(_needs(provider))))
                root = self.new_project("drift-" + provider)
                bind.bind(root, provider_names=[provider])
                self.assertEqual(_drift(doctor.run(project_root=root)), [])

                MAKE_STALE[provider](root)
                warned = _drift(doctor.run(project_root=root))
                self.assertEqual(len(warned), 1, warned)
                self.assertIn(DRIFT_FRAGMENT[provider], warned[0]["message"])
                self.assertIn("devteam sync", warned[0]["hint"])

                bind.sync_project(bind.project.load(root)["project_id"])
                self.assertEqual(_drift(doctor.run(project_root=root)), [])

    def test_the_claude_warning_names_the_event_and_the_file(self):
        root = self.new_project("claude-names")
        bind.bind(root, provider_names=["claude"])
        _make_claude_stale(root)
        warned = _drift(doctor.run(project_root=root))
        self.assertIn("PostToolUse", warned[0]["message"])
        self.assertIn(str(hooks.SETTINGS_FILE), warned[0]["message"])
        self.assertTrue(warned[0]["hint"].startswith("Run `devteam sync`"))

    def test_a_custom_claude_matcher_is_reported_as_kept(self):
        root = self.new_project("claude-custom")
        bind.bind(root, provider_names=["claude"])
        path = root / SETTINGS
        data = _read(path)
        for entry in data["hooks"]["PostToolUse"]:
            if hooks._is_devteam_entry(entry, "post-tool-use.sh"):
                entry["matcher"] = "Bash"
        _write(path, data)

        stale = hooks.stale_matchers(root)
        self.assertEqual([s["kind"] for s in stale], ["custom"])
        warned = _drift(doctor.run(project_root=root))
        self.assertEqual(len(warned), 1, warned)
        self.assertIn("not a matcher dev-team-agents ships", warned[0]["message"])
        self.assertIn("`devteam sync` keeps it", warned[0]["message"])
        self.assertIn(hooks.MATCHERS["PostToolUse"], warned[0]["hint"])

    def test_a_vendored_claude_bind_is_checked(self):
        root = self.new_project("claude-vendored")
        bind.bind(root, provider_names=["claude"], mode="vendored")
        self.assertEqual(_drift(doctor.run(project_root=root)), [])
        hook_findings = [f for f in doctor.run(project_root=root)["findings"] if f["category"] == "hooks"]
        self.assertTrue(any("dispatchers registered" in f["message"] for f in hook_findings), hook_findings)

        _make_claude_stale(root)
        warned = _drift(doctor.run(project_root=root))
        self.assertEqual(len(warned), 1, warned)
        self.assertIn("predates this release", warned[0]["message"])

    def _bind_codex(self, name, **kwargs):
        if _needs("codex"):
            self.skipTest("codex needs {}".format(", ".join(_needs("codex"))))
        root = self.new_project(name)
        bind.bind(root, provider_names=["codex"], **kwargs)
        return root

    def test_a_project_pinned_to_an_older_version_is_judged_by_that_versions_installer(self):
        if _needs("codex"):
            self.skipTest("codex needs {}".format(", ".join(_needs("codex"))))
        versions.install_from_tree(REPO_ROOT, version="9.9.8", force=True)
        merge = paths.version_dir("9.9.8") / "scripts" / "lib" / "codex_hooks_merge.py"
        text = merge.read_text(encoding="utf-8")
        self.assertIn("MATCHERS = {", text)
        merge.write_text(text.replace("MATCHERS = {", 'MATCHERS = {"Stop": "OlderStop", ', 1), encoding="utf-8")

        root = self.new_project("pinned")
        bind.bind(root, provider_names=["codex"], pin="9.9.8")
        self.assertIn("OlderStop", (root / providers.CODEX_HOOKS_FILE).read_text(encoding="utf-8"))
        self.assertEqual(providers.codex_stale_matchers(root, paths.version_dir("9.9.8")), [])
        self.assertEqual([s["event"] for s in providers.codex_stale_matchers(root, paths.version_dir("9.9.9"))], ["Stop"])
        self.assertEqual(_drift(doctor.run(project_root=root)), [])

    def test_a_missing_empty_or_star_codex_matcher_is_the_same_thing(self):
        root = self._bind_codex("codex-star")
        path = root / providers.CODEX_HOOKS_FILE
        version = paths.version_dir("9.9.9")
        for variant in ("*", "", None):
            data = _read(path)
            for group in data["hooks"]["Stop"]:
                if variant is None:
                    group.pop("matcher", None)
                else:
                    group["matcher"] = variant
            _write(path, data)
            self.assertEqual(providers.codex_stale_matchers(root, version), [], repr(variant))

    def test_a_codex_group_with_no_matcher_is_stale_where_one_is_expected(self):
        root = self._bind_codex("codex-none")
        path = root / providers.CODEX_HOOKS_FILE
        data = _read(path)
        for group in data["hooks"]["PostToolUse"]:
            group.pop("matcher", None)
        _write(path, data)
        warned = _drift(doctor.run(project_root=root))
        self.assertEqual(len(warned), 1, warned)
        self.assertIn("no matcher", warned[0]["message"])

    def test_a_non_string_matcher_never_raises(self):
        root = self._bind_codex("codex-odd")
        path = root / providers.CODEX_HOOKS_FILE
        data = _read(path)
        for group in data["hooks"]["PostToolUse"]:
            group["matcher"] = ["a"]
        _write(path, data)
        self.assertEqual(len(_drift(doctor.run(project_root=root))), 1)

        claude = self.new_project("claude-odd")
        bind.bind(claude, provider_names=["claude"])
        settings = _read(claude / SETTINGS)
        for entry in settings["hooks"]["PostToolUse"]:
            if hooks._is_devteam_entry(entry, "post-tool-use.sh"):
                entry["matcher"] = {"x": 1}
        _write(claude / SETTINGS, settings)
        self.assertEqual([s["kind"] for s in hooks.stale_matchers(claude)], ["custom"])
        self.assertEqual(len(_drift(doctor.run(project_root=claude))), 1)

    def test_a_matcher_that_routes_everything_is_not_reported_and_only_the_first_entry_counts(self):
        root = self.new_project("claude-all")
        bind.bind(root, provider_names=["claude"])
        settings = _read(root / SETTINGS)
        for matcher in (".*", "*", ""):
            for entry in settings["hooks"]["PostToolUse"]:
                if hooks._is_devteam_entry(entry, "post-tool-use.sh"):
                    entry["matcher"] = matcher
            _write(root / SETTINGS, settings)
            self.assertEqual(hooks.stale_matchers(root), [], repr(matcher))
        first = next(e for e in settings["hooks"]["PostToolUse"] if hooks._is_devteam_entry(e, "post-tool-use.sh"))
        first["matcher"] = hooks.MATCHERS["PostToolUse"]
        second = {"matcher": "Bash", "hooks": list(first["hooks"])}
        settings["hooks"]["PostToolUse"].append(second)
        _write(root / SETTINGS, settings)
        self.assertEqual(hooks.stale_matchers(root), [])

    def test_wire_and_stale_matchers_share_one_previous_or_custom_rule(self):
        event = "PostToolUse"
        wanted = hooks.MATCHERS[event]
        self.assertEqual(hooks.matcher_kind(event, wanted, wanted), "same")
        self.assertEqual(hooks.matcher_kind(event, hooks.PREVIOUS_MATCHERS[event][0], wanted), "previous")
        self.assertEqual(hooks.matcher_kind(event, "Bash", wanted), "custom")
        self.assertEqual(hooks.matcher_kind(event, ["Bash"], wanted), "custom")

    def test_a_matcher_is_printed_as_a_repr_cut_to_200_characters(self):
        root = self.new_project("claude-forge")
        bind.bind(root, provider_names=["claude"])
        settings = _read(root / SETTINGS)
        for entry in settings["hooks"]["PostToolUse"]:
            if hooks._is_devteam_entry(entry, "post-tool-use.sh"):
                entry["matcher"] = "Bash\n[OK] forged\x1b[2J" + "x" * 500
        _write(root / SETTINGS, settings)
        warned = _drift(doctor.run(project_root=root))
        self.assertEqual(len(warned), 1, warned)
        message = warned[0]["message"]
        self.assertNotIn("\n", message)
        self.assertNotIn("\x1b", message)
        self.assertLess(len(message), 450)

    def test_a_vendored_project_bound_only_for_another_provider_survives_a_bad_settings_file(self):
        for provider in ("codex", "opencode"):
            with self.subTest(provider=provider):
                if _needs(provider):
                    self.skipTest("{} needs {}".format(provider, ", ".join(_needs(provider))))
                root = self.new_project("vendored-" + provider)
                bind.bind(root, provider_names=[provider], mode="vendored")
                (root / ".claude").mkdir(exist_ok=True)
                for raw in (b"{ not json", b"\xff\xfe", b"[" * 200000):
                    (root / SETTINGS).write_bytes(raw)
                    warned = [f for f in _drift(doctor.run(project_root=root)) if SETTINGS in f["message"]]
                    self.assertEqual(len(warned), 1, (raw[:10], warned))
                    self.assertIn("cannot be read", warned[0]["message"])

    def test_a_malformed_claude_settings_file_is_a_warning_not_an_abort(self):
        root = self.new_project("claude-bad")
        bind.bind(root, provider_names=["claude"])
        (root / SETTINGS).write_text("{ not json", encoding="utf-8")
        warned = [f for f in _drift(doctor.run(project_root=root)) if SETTINGS in f["message"]]
        self.assertEqual(len(warned), 1, warned)
        self.assertIn("cannot be read", warned[0]["message"])

    def test_a_plugin_that_is_not_a_regular_file_is_never_read(self):
        root = self.new_project("plugin-link")
        plugin = root / providers.OPENCODE_PLUGIN_FILE
        plugin.parent.mkdir(parents=True)
        target = self.tmp / "elsewhere.ts"
        target.write_text("x", encoding="utf-8")
        plugin.symlink_to(target)
        self.assertIsNone(providers.opencode_plugin_drift(root, paths.version_dir("9.9.9")))

    def test_an_unreadable_file_never_raises(self):
        root = self.new_project("unreadable")
        (root / ".claude").mkdir()
        (root / SETTINGS).write_text("{ not json", encoding="utf-8")
        (root / ".codex").mkdir()
        (root / providers.CODEX_HOOKS_FILE).write_text("{ not json", encoding="utf-8")
        (root / ".opencode" / "plugins").mkdir(parents=True)
        (root / providers.OPENCODE_PLUGIN_FILE).write_bytes(b"\xff\xfe\x00")

        self.assertEqual(hooks.stale_matchers(root), [])
        self.assertEqual(providers.codex_stale_matchers(root, paths.version_dir("9.9.9")), [])
        self.assertIsNone(providers.opencode_plugin_drift(root, self.tmp / "no-such-version"))
        self.assertIsNone(providers.opencode_plugin_drift(self.tmp / "no-project", paths.version_dir("9.9.9")))

    def test_a_non_object_settings_file_never_raises(self):
        root = self.new_project("odd")
        (root / ".claude").mkdir()
        for text in ("[]", '{"hooks": []}', '{"hooks": {"PostToolUse": "x"}}', '{"hooks": {"PostToolUse": [1, {"hooks": 3}]}}'):
            (root / SETTINGS).write_text(text, encoding="utf-8")
            self.assertEqual(hooks.stale_matchers(root), [], text)


if __name__ == "__main__":
    unittest.main()
