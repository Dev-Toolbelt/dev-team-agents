"""Provider parity for ADR-0071: the v2 installer never replaces a bound project.

A session-start hook with `auto_update` on used to download the release's `install.sh` and
run it inside a v3-bound project, on every provider, because the same `session-start.sh`
serves all of them. The installer replaced `.dev-team-agents/` wholesale: `project.json`
and the pointers into the store went with it.

Two guards hold the line. `install.sh` is the one that reaches cores already in the field,
since their hooks fetch the installer of the latest release; `uc_perform_auto_update` is the
one that avoids the download. Both are run here against a real bind of each provider, with
`curl` and `wget` replaced by stubs that record a call, so a regression fails without
touching the network.
"""

import hashlib
import os
import shutil
import subprocess
import unittest
from pathlib import Path

from devteam_support import REPO_ROOT, StoreTestCase, requires_bash

from devteam import bind, providers, versions

INSTALL_SH = REPO_ROOT / "scripts" / "install.sh"
UPDATE_CHECK = REPO_ROOT / "scripts" / "hooks" / "lib" / "update-check.sh"
STRIP = REPO_ROOT / "scripts" / "lib" / "strip-tarball.sh"

#: What a bind of each provider leaves in the project, and must still be there after a
#: refused update. One entry per provider in `providers.ALL_PROVIDERS` — the parity guard
#: below fails the moment a provider is added without its own case.
BOUND_ARTIFACT = {
    "claude": ".claude/settings.json",
    "opencode": ".opencode/agents/backend-developer.md",
    "codex": ".codex/agents/backend-developer.toml",
}

TOOLS = {"claude": (), "opencode": ("bash", "python3", "jq"), "codex": ("bash", "python3")}

#: `link` leaves `.dev-team-agents/scripts` as a link into the store, `vendored` as a real
#: directory — the shape closest to a v2 install, and the one a guard is likeliest to misread.
MODES = ("link", "vendored")

#: Repo-level entries v2.50.3 shipped into user projects.
NEVER_SHIPPED = (".dev-team-agents", ".gitattributes", ".gitleaks.toml", ".gitleaksignore")


def _snapshot(root):
    """Every path under `root` outside `.git`, with enough detail to notice a swap."""
    seen = []
    for current, dirs, files in os.walk(str(root)):
        dirs[:] = sorted(d for d in dirs if d != ".git")
        for name in sorted(dirs + files):
            path = Path(current) / name
            rel = path.relative_to(root).as_posix()
            if path.is_symlink():
                seen.append((rel, "link", os.readlink(str(path))))
            elif path.is_dir():
                seen.append((rel, "dir", ""))
            else:
                seen.append((rel, "file", hashlib.sha256(path.read_bytes()).hexdigest()))
        # A link to a directory is recorded above and never descended into.
        dirs[:] = [d for d in dirs if not (Path(current) / d).is_symlink()]
    return seen


@requires_bash()
class BoundProjectUpdateGuardTest(StoreTestCase):
    def setUp(self):
        super().setUp()
        versions.install_from_tree(REPO_ROOT, version="9.9.9", force=True, make_current=True)
        # The Codex installer looks at ~/.codex/prompts; keep it off the real home.
        self._home = os.environ.get("HOME")
        self.fake_home = self.tmp / "fake-home"
        self.fake_home.mkdir()
        os.environ["HOME"] = str(self.fake_home)
        self.addCleanup(self._restore_home)

        # Stand-ins for the only two HTTP clients either script knows. A call is a
        # regression: it means a guard let the flow reach the download.
        self.marker = self.tmp / "http-called"
        fake_bin = self.tmp / "fake-bin"
        fake_bin.mkdir()
        for tool in ("curl", "wget"):
            stub = fake_bin / tool
            stub.write_text(
                '#!/usr/bin/env bash\necho "{} $*" >> "$HTTP_MARKER"\nexit 22\n'.format(tool),
                encoding="utf-8",
            )
            stub.chmod(0o755)
        self.env = dict(
            os.environ,
            PATH=str(fake_bin) + os.pathsep + os.environ.get("PATH", ""),
            HTTP_MARKER=str(self.marker),
        )

    def _restore_home(self):
        if self._home is None:
            os.environ.pop("HOME", None)
        else:
            os.environ["HOME"] = self._home

    def _cases(self):
        for provider in providers.ALL_PROVIDERS:
            for mode in MODES:
                yield provider, mode

    def _require_tools(self, provider):
        # Called inside the subTest: a missing tool skips that provider's case and is
        # reported as such, instead of ending the loop and hiding the providers after it.
        missing = [tool for tool in TOOLS[provider] if shutil.which(tool) is None]
        if missing:
            self.skipTest("{} needs {}".format(provider, ", ".join(missing)))

    def _bound(self, provider, mode, label):
        root = self.new_project("{}-{}-{}".format(label, provider, mode))
        bind.bind(root, provider_names=[provider], mode=mode)
        self.assertTrue((root / ".dev-team-agents" / "project.json").is_file())
        self.assertTrue((root / BOUND_ARTIFACT[provider]).exists(), BOUND_ARTIFACT[provider])
        return root

    def _auto_update(self, install_dir, cwd):
        # `install_dir=None` leaves the argument out, as a caller relying on the fallback does.
        call = 'uc_perform_auto_update 2.49.1 v2.50.3 "$@"'
        args = [] if install_dir is None else [str(install_dir)]
        return subprocess.run(
            ["bash", "-c", '. "$0"; ' + call, str(UPDATE_CHECK)] + args,
            cwd=str(cwd), env=self.env, capture_output=True, text=True, check=False, timeout=120,
        )

    def _install(self, cwd, piped=False, script=INSTALL_SH):
        if not piped and script is not INSTALL_SH:
            return subprocess.run(
                ["bash", str(script)], cwd=str(cwd), env=self.env,
                capture_output=True, check=False, timeout=120,
            )
        if piped:
            # `curl … | bash`: the installer arrives on stdin, with no file to locate.
            with open(str(INSTALL_SH), "rb") as script:
                return subprocess.run(
                    ["bash", "-s"], stdin=script, cwd=str(cwd), env=self.env,
                    capture_output=True, check=False, timeout=120,
                )
        return subprocess.run(
            ["bash", str(INSTALL_SH)], cwd=str(cwd), env=self.env,
            capture_output=True, check=False, timeout=120,
        )

    def test_every_provider_has_a_case(self):
        self.assertEqual(set(BOUND_ARTIFACT), set(providers.ALL_PROVIDERS))
        self.assertEqual(set(TOOLS), set(providers.ALL_PROVIDERS))

    def test_hook_auto_update_leaves_a_bound_project_alone_on_every_provider(self):
        for provider, mode in self._cases():
            with self.subTest(provider=provider, mode=mode):
                self._require_tools(provider)
                root = self._bound(provider, mode, "hook")
                before = _snapshot(root)

                result = self._auto_update(root / ".dev-team-agents", root)

                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertNotIn("Auto-updating", result.stdout)
                self.assertFalse(self.marker.exists(), "the hook reached the download")
                self.assertEqual(_snapshot(root), before)

    def test_the_installer_refuses_a_bound_project_on_every_provider(self):
        for provider, mode in self._cases():
            for piped in (False, True):
                with self.subTest(provider=provider, mode=mode, piped=piped):
                    self._require_tools(provider)
                    root = self._bound(provider, mode, "inst-{}".format(int(piped)))
                    before = _snapshot(root)

                    result = self._install(root, piped=piped)

                    self.assertEqual(result.returncode, 2, result.stderr)
                    self.assertIn(b"devteam update", result.stderr)
                    self.assertFalse(self.marker.exists(), "the installer reached the download")
                    self.assertEqual(_snapshot(root), before)

    def test_a_clone_never_bound_on_this_machine_is_refused_too(self):
        # `project.json` is the committed half of a bind: a fresh clone has it and nothing else.
        root = self.new_project("fresh-clone")
        (root / ".dev-team-agents").mkdir()
        (root / ".dev-team-agents" / "project.json").write_text("{}\n", encoding="utf-8")
        before = _snapshot(root)

        self.assertEqual(self._install(root).returncode, 2)
        self.assertEqual(self._auto_update(root / ".dev-team-agents", root).returncode, 1)
        self.assertFalse(self.marker.exists())
        self.assertEqual(_snapshot(root), before)

    def test_a_v2_project_still_reaches_the_installer(self):
        # The control: without `project.json` both paths go on to the download, so the
        # assertions above are passing because of the guard and not because of the stubs.
        root = self.new_project("v2")
        lib = root / ".dev-team-agents" / "scripts" / "lib"
        lib.mkdir(parents=True)
        shutil.copy(str(REPO_ROOT / "scripts" / "lib" / "installer-fetch.sh"), str(lib))

        hook = self._auto_update(root / ".dev-team-agents", root)
        self.assertIn("Auto-updating", hook.stdout)
        self.assertTrue(self.marker.exists(), "the hook never tried to download")

        for piped in (False, True):
            with self.subTest(piped=piped):
                if self.marker.exists():
                    self.marker.unlink()
                installer = self._install(root, piped=piped)
                self.assertNotEqual(installer.returncode, 2, installer.stderr)
                self.assertTrue(self.marker.exists(), "the installer never tried to download")

    def test_a_piped_install_gets_past_its_own_setup_without_reading_the_project(self):
        # Piped, BASH_SOURCE is empty. The python.sh lookup used it bare, which under
        # `set -u` aborted every `curl … | bash` install on its first line of setup; the
        # obvious repair, falling back to `.`, would source the project's own lib/.
        root = self.new_project("piped")
        (root / "lib").mkdir()
        trap = root / "SOURCED"
        for name in ("python.sh", "state.sh"):
            (root / "lib" / name).write_text("touch '{}'\n".format(trap), encoding="utf-8")

        result = self._install(root, piped=True)

        self.assertNotIn(b"unbound variable", result.stderr)
        self.assertTrue(self.marker.exists(), "the piped installer never reached the download")
        self.assertFalse(trap.exists(), "install.sh sourced a file from the project's lib/")

    def test_a_damaged_bind_is_still_a_bind(self):
        # A dangling link (the store moved) and a directory both sit where `project.json`
        # belongs. `[ -f ]` is false for each, which read the project as v2.
        for shape in ("dangling-link", "directory"):
            with self.subTest(shape=shape):
                root = self.new_project("damaged-{}".format(shape))
                (root / ".dev-team-agents").mkdir()
                marker = root / ".dev-team-agents" / "project.json"
                if shape == "directory":
                    marker.mkdir()
                else:
                    try:
                        os.symlink(str(self.tmp / "gone" / "project.json"), str(marker))
                    except (OSError, NotImplementedError):
                        self.skipTest("no symlink support")
                before = _snapshot(root)

                self.assertEqual(self._install(root).returncode, 2)
                self.assertEqual(self._auto_update(root / ".dev-team-agents", root).returncode, 1)
                guard = subprocess.run(
                    ["bash", "-c", '. "$0"; refuse_if_bound "$1" "devteam update"',
                     str(REPO_ROOT / "scripts" / "lib" / "bound-project-guard.sh"),
                     str(root / ".dev-team-agents")],
                    capture_output=True, check=False,
                )
                self.assertEqual(guard.returncode, 2, guard.stderr)
                self.assertFalse(self.marker.exists())
                self.assertEqual(_snapshot(root), before)

    def test_a_subfolder_of_a_bound_project_is_refused(self):
        root = self.new_project("subfolder")
        (root / ".dev-team-agents").mkdir()
        (root / ".dev-team-agents" / "project.json").write_text("{}\n", encoding="utf-8")
        sub = root / "packages" / "web"
        sub.mkdir(parents=True)
        before = _snapshot(root)

        self.assertEqual(self._install(sub).returncode, 2)
        self.assertFalse(self.marker.exists())
        self.assertEqual(_snapshot(root), before)

    def test_the_hook_guard_does_not_depend_on_being_handed_the_install_dir(self):
        # With no argument the function falls back to the directory this library lives in:
        # the core store in a link-mode bind, this repository here. Neither is the project.
        root = self.new_project("fallback")
        (root / ".dev-team-agents").mkdir()
        (root / ".dev-team-agents" / "project.json").write_text("{}\n", encoding="utf-8")

        result = self._auto_update(None, root)

        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertNotIn("Auto-updating", result.stdout)
        self.assertFalse(self.marker.exists(), "the hook reached the download")

    def _downloaded_copy(self, name, private):
        """`install.sh` as update.sh runs it: a lone file, with a `lib/` someone put beside it."""
        where = self.tmp / name
        (where / "lib").mkdir(parents=True)
        script = where / "tmp.installer"
        shutil.copy(str(INSTALL_SH), str(script))
        sourced = self.tmp / "{}-sourced".format(name)
        for lib in ("python.sh", "state.sh"):
            (where / "lib" / lib).write_text(
                "echo {} >> '{}'\n".format(lib, sourced), encoding="utf-8"
            )
            (where / "lib" / lib).chmod(0o644)
        where.chmod(0o755)
        (where / "lib").chmod(0o755 if private else 0o777)
        return script, sourced

    def test_a_downloaded_installer_sources_nothing_from_a_directory_others_can_write(self):
        if os.name == "nt":
            self.skipTest("POSIX permission bits")
        root = self.new_project("planted")
        script, sourced = self._downloaded_copy("shared-tmp", private=False)

        self._install(root, script=script)

        self.assertTrue(self.marker.exists(), "the installer never got as far as the download")
        self.assertFalse(sourced.exists(), "install.sh sourced a library from a world-writable lib/")

    def test_an_installer_in_a_private_directory_still_sources_its_siblings(self):
        # The control for the test above, and the path a checkout takes.
        if os.name == "nt":
            self.skipTest("POSIX permission bits")
        root = self.new_project("private")
        script, sourced = self._downloaded_copy("own-dir", private=True)

        self._install(root, script=script)

        self.assertEqual(sourced.read_text(encoding="utf-8").split(), ["python.sh", "state.sh"])


@requires_bash()
class UpdateNoticeTest(StoreTestCase):
    def _message(self, cwd, lang):
        return subprocess.run(
            ["bash", "-c", '. "$0"; uc_message available "$1" 2.49.1 v2.50.3', str(UPDATE_CHECK), lang],
            cwd=str(cwd), capture_output=True, text=True, check=True,
        ).stdout

    def test_a_bound_project_is_sent_to_the_cli_and_not_offered_auto_update(self):
        root = self.new_project("bound-notice")
        (root / ".dev-team-agents").mkdir()
        (root / ".dev-team-agents" / "project.json").write_text("{}\n", encoding="utf-8")
        for lang in ("en", "pt-BR", "es"):
            with self.subTest(lang=lang):
                out = self._message(root, lang)
                self.assertIn("2.49.1 → 2.50.3", out)
                self.assertIn(": devteam update", out)
                self.assertNotIn("Auto-update", out)
                self.assertNotIn("update.sh", out)

    def test_a_v2_project_keeps_both_lines(self):
        root = self.new_project("v2-notice")
        for lang in ("en", "pt-BR", "es"):
            with self.subTest(lang=lang):
                out = self._message(root, lang)
                self.assertIn(": bash .dev-team-agents/scripts/update.sh", out)
                self.assertIn(" Auto-update: update.sh --enable-auto", out)
                self.assertEqual(len(out.splitlines()), 3)


@requires_bash()
class ReleaseArchiveTest(unittest.TestCase):
    def test_the_strip_removes_this_repositorys_bind_and_dotfiles(self):
        import tempfile

        with tempfile.TemporaryDirectory(prefix="devteam-strip-") as tmp:
            stage = Path(tmp)
            (stage / ".dev-team-agents" / "scripts").mkdir(parents=True)
            (stage / ".dev-team-agents" / "project.json").write_text("{}\n", encoding="utf-8")
            (stage / ".dev-team-agents" / "core-dir").write_text("/somewhere\n", encoding="utf-8")
            for name in NEVER_SHIPPED[1:]:
                (stage / name).write_text("x\n", encoding="utf-8")
            (stage / "agents").mkdir()
            (stage / "agents" / "backend-developer.md").write_text("# agent\n", encoding="utf-8")

            subprocess.run(
                ["bash", "-c", '. "$0"; apply_strip "$1"', str(STRIP), str(stage)], check=True
            )

            for name in NEVER_SHIPPED:
                self.assertFalse((stage / name).exists(), name)
            self.assertTrue((stage / "agents" / "backend-developer.md").is_file())

    def test_the_root_allowlist_reaches_dot_entries(self):
        # The loop is run as install.sh has it. `"$root"/*` skips dot entries, so the
        # allowlist never applied to them and they shipped unless a strip rule named them.
        import tempfile

        text = INSTALL_SH.read_text(encoding="utf-8")
        start = text.index("KEEP_ROOT=(")
        loop = text[start:text.index("\ndone\n", start) + len("\ndone\n")]
        self.assertIn('"$EXTRACTED_ROOT"/.[!.]*', loop)

        with tempfile.TemporaryDirectory(prefix="devteam-allow-") as tmp:
            stage = Path(tmp)
            for name in ("agents", "scripts", "docs", ".dev-team-agents", ".future-tool"):
                (stage / name).mkdir()
            for name in (".env.example", "..odd", "README.md"):
                (stage / name).write_text("x\n", encoding="utf-8")

            subprocess.run(
                ["bash", "-c", 'set -euo pipefail; EXTRACTED_ROOT="$1"; ' + loop, "bash", str(stage)],
                check=True,
            )

            self.assertEqual(sorted(p.name for p in stage.iterdir()), ["agents", "scripts"])

    def test_the_bind_is_left_out_of_the_archive(self):
        if shutil.which("git") is None or not (REPO_ROOT / ".git").exists():
            self.skipTest("needs a git checkout")
        # `git check-attr` reports a directory pattern only for the directory itself, with
        # the trailing slash; `git archive` then skips everything below it.
        out = subprocess.run(
            ["git", "check-attr", "export-ignore", "--", ".dev-team-agents/", "scripts/"],
            cwd=str(REPO_ROOT), capture_output=True, text=True, check=True,
        ).stdout
        self.assertIn(".dev-team-agents/: export-ignore: set", out)
        self.assertIn("scripts/: export-ignore: unspecified", out)


if __name__ == "__main__":
    unittest.main()
