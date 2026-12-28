"""Every hook runs from the project root, whatever directory the session is in.

A provider runs a hook in the session's CURRENT directory. A Claude Code session keeps the
directory a Bash call `cd`-ed into, and Codex may be started in a subdirectory; with a relative
command every hook then failed as a "non-blocking error" — the task board stayed empty and the
credential guard did not run. These tests drive the real registered command from a subdirectory,
through the real dispatcher and CLI, on every provider.
"""

import json
import os
import re
import shutil
import subprocess
import unittest
from pathlib import Path

from devteam_support import REPO_ROOT, StoreTestCase, requires_bash

from devteam import bind, hooks, providers, tasks, versions

SUBDIR = Path("apps") / "api"
AGENT = "backend-developer"


def _claude_spawn(session):
    return {
        "session_id": session, "cwd": "", "tool_use_id": "c1", "hook_event_name": "PreToolUse",
        "tool_name": "Agent",
        "tool_input": {"description": "add the endpoint", "prompt": "p", "subagent_type": AGENT},
    }


def _codex_spawn(session):
    return {
        "session_id": session, "cwd": "", "tool_use_id": "c1", "hook_event_name": "PreToolUse",
        "tool_name": "spawn_agent", "tool_input": {"agent_type": AGENT, "message": "add the endpoint"},
    }


def _claude_command(root):
    settings = json.loads((root / hooks.SETTINGS_FILE).read_text(encoding="utf-8"))
    return settings["hooks"]["PreToolUse"][0]["hooks"][0]["command"]


def _codex_command(root):
    data = json.loads((root / providers.CODEX_HOOKS_FILE).read_text(encoding="utf-8"))
    return data["hooks"]["PreToolUse"][0]["hooks"][0]["command"]


#: How each provider reaches its hooks. A registered command is run from a subdirectory; opencode
#: registers none — its plugin spawns the dispatcher itself — so its case is the plugin's `cwd`.
#: One entry per provider in `providers.ALL_PROVIDERS`: a provider added without a case fails
#: `test_every_provider_has_its_hook_root_decided`.
CASES = {
    "claude": {"command": _claude_command, "spawn": _claude_spawn, "env": "CLAUDE_PROJECT_DIR"},
    "codex": {"command": _codex_command, "spawn": _codex_spawn, "env": None},
    "opencode": None,
}

#: The shells a provider may run a hook command through: Claude Code uses `/bin/sh`, Codex the
#: user's `$SHELL`. Each one present on this machine is exercised.
SHELLS = [shell for shell in ("/bin/sh", "bash", "zsh", "fish") if shutil.which(shell)]


class ProviderParityTest(unittest.TestCase):
    def test_every_provider_has_its_hook_root_decided(self):
        self.assertEqual(set(CASES), set(providers.ALL_PROVIDERS))

    def test_the_opencode_plugin_runs_its_hooks_from_the_project_directory(self):
        source = (REPO_ROOT / "opencode" / "plugin" / "dev-team-agents.ts").read_text(encoding="utf-8")
        # `bash` is a variable: on Windows it is the Git Bash the plugin found, never the WSL one on PATH.
        spawns = re.findall(r"spawn\(bash, bashArgs\(script\), \{([^}]*)\}", source)
        self.assertTrue(spawns, "the plugin no longer spawns its hooks with bash")
        # Every spawn in the file is one of these, so none can run a hook from another folder.
        self.assertEqual(len(re.findall(r"(?<![\w.])spawn\(", source)), len(spawns))
        for options in spawns:
            self.assertIn("cwd: directory", options)

    def test_the_opencode_plugin_heals_through_the_core_pointer(self):
        source = (REPO_ROOT / "opencode" / "plugin" / "dev-team-agents.ts").read_text(encoding="utf-8")
        self.assertIn('"core-dir"', source)
        self.assertIn('"self-heal.sh"', source)


class CodexCommandTest(unittest.TestCase):
    """`codex_hooks_merge.command_for`, the command `install-codex.sh` writes, per platform."""

    def _merge(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "codex_hooks_merge", REPO_ROOT / "scripts" / "lib" / "codex_hooks_merge.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    def test_posix_gets_the_root_walk(self):
        merge = self._merge()
        self.assertEqual(merge.command_for(hooks.HOOK_DIR, "stop.sh", windows=False), _command("codex", "stop.sh"))

    def test_windows_walks_to_the_root_in_a_form_cmd_exe_can_parse(self):
        bash = "C:\\Program Files\\Git\\bin\\bash.exe"
        command = self._merge().command_for(hooks.HOOK_DIR, "stop.sh", windows=True, bash_path=bash)
        self.assertTrue(command.startswith('""' + bash + '" -c "'), command)
        self.assertTrue(command.endswith('""'), command)
        self.assertIn("pwd -P", command)
        self.assertNotIn("'", command)


@requires_bash()
class ClaudeCommandTest(unittest.TestCase):
    def test_the_v2_installer_writes_the_same_command_as_the_bind(self):
        text = (REPO_ROOT / "scripts" / "install.sh").read_text(encoding="utf-8")
        start = text.index("_HOOK_TEMPLATE=")
        end = text.index("\nPRE_TOOL_USE_HOOK=", start)
        functions = text[start:end]
        for _event, script in hooks.EVENTS:
            with self.subTest(script=script):
                shell = functions + '\nc="$(_hook_cmd ' + script + ')"\nprintf "%s\\n" "$c"\nprintf "%s" "$(_json_str "$c")"\n'
                out = subprocess.run(["bash", "-c", shell], stdout=subprocess.PIPE, check=True, text=True).stdout
                command, escaped = out.split("\n", 1)
                self.assertEqual(command, hooks.command_for(script))
                self.assertEqual(json.loads('"' + escaped + '"'), command)

    def test_the_command_stays_relative(self):
        for _event, script in hooks.EVENTS:
            command = hooks.command_for(script)
            self.assertNotIn(str(REPO_ROOT), command)
            self.assertIn("{}/{}".format(hooks.HOOK_DIR, script), command)


def _command(provider, script):
    """The command each provider registers, built from the one walk both share."""
    if provider == "claude":
        return hooks.command_for(script)
    return "env -u BASH_ENV -u ENV bash -c '{}'".format(hooks.ROOT_WALK.format(hooks=hooks.HOOK_DIR, pointer=hooks.CORE_POINTER, guard="", fallback=".", script=script))


class _RootFixture(unittest.TestCase):
    """A scratch tree with probe hooks that record where the command ran. No tests of its own."""

    PROBE = ('pwd -P > "{out}/pwd"; printf %s "$0" > "{out}/script"; git rev-parse --show-toplevel > "{out}/top" 2>/dev/null; '
             'cat > "{out}/stdin"; exit "${{PROBE_EXIT:-0}}"\n')

    def setUp(self):
        import tempfile
        self.tmp = Path(tempfile.mkdtemp(prefix="hook-root-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.out = self.tmp / "out"
        self.out.mkdir()

    def root(self, path):
        hooks_dir = path / hooks.HOOK_DIR
        hooks_dir.mkdir(parents=True)
        (hooks_dir / "probe.sh").write_text(self.PROBE.format(out=self.out), encoding="utf-8")
        return path

    def run_from(self, provider, cwd, env_extra=None, exit_code=0):
        env = dict(os.environ)
        env.pop("CLAUDE_PROJECT_DIR", None)
        env.update(env_extra or {})
        env["PROBE_EXIT"] = str(exit_code)
        cwd.mkdir(parents=True, exist_ok=True)
        result = subprocess.run(
            ["/bin/sh", "-c", _command(provider, "probe.sh")], cwd=str(cwd), input=b'{"x": 1}',
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env, timeout=30, check=False,
        )
        ran_in = (self.out / "pwd").read_text(encoding="utf-8").strip() if (self.out / "pwd").exists() else None
        return result, ran_in


@requires_bash()
class RootWalkTest(_RootFixture):
    """Where the command lands, on trees a bind does not build: nested roots, worktrees."""

    def test_a_project_below_the_git_toplevel_is_found_from_its_subdirectory(self):
        outer = self.tmp / "monorepo"
        outer.mkdir()
        subprocess.run(["git", "init", "-q", str(outer)], check=True)
        package = self.root(outer / "packages" / "svc")
        for provider in ("claude", "codex"):
            with self.subTest(provider=provider):
                result, ran_in = self.run_from(provider, package / "src" / "deep")
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(ran_in, str(package.resolve()))

    def test_a_worktree_without_hooks_runs_them_from_the_checkout_holding_it(self):
        main = self.root(self.tmp / "main")
        worktree = main / ".worktrees" / "feat" / "x"
        (worktree / ".dev-team-agents").mkdir(parents=True)  # a partial one: no hooks
        for provider in ("claude", "codex"):
            with self.subTest(provider=provider):
                _result, ran_in = self.run_from(provider, worktree / "apps" / "api")
                self.assertEqual(ran_in, str(main.resolve()))

    def test_a_worktree_with_its_own_hooks_runs_them_there(self):
        self.root(self.tmp / "main")
        worktree = self.root(self.tmp / "main" / ".worktrees" / "y")
        for provider in ("claude", "codex"):
            with self.subTest(provider=provider):
                _result, ran_in = self.run_from(provider, worktree / "apps")
                self.assertEqual(ran_in, str(worktree.resolve()))

    def test_claude_falls_back_to_the_project_dir_when_no_ancestor_has_hooks(self):
        root = self.root(self.tmp / "opened-here")
        elsewhere = self.tmp / "elsewhere"
        result, ran_in = self.run_from("claude", elsewhere, {"CLAUDE_PROJECT_DIR": str(root)})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(ran_in, str(root.resolve()))

    def test_a_directory_entered_through_a_symlink_finds_the_real_root(self):
        root = self.root(self.tmp / "proj")
        (root / "apps" / "api").mkdir(parents=True)
        link = self.tmp / "shortcut"
        link.symlink_to(root / "apps" / "api")
        for provider in ("claude", "codex"):
            with self.subTest(provider=provider):
                env = dict(os.environ, PROBE_EXIT="0")
                env.pop("CLAUDE_PROJECT_DIR", None)
                # `cd` through the link so the logical $PWD is the link, not the target.
                subprocess.run(
                    ["/bin/sh", "-c", 'cd "{}" && {}'.format(link, _command(provider, "probe.sh"))],
                    input=b"", stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env, timeout=30, check=True,
                )
                self.assertEqual((self.out / "pwd").read_text(encoding="utf-8").strip(), str(root.resolve()))

    def test_stdin_and_a_blocking_exit_reach_the_provider(self):
        root = self.root(self.tmp / "proj")
        for provider in ("claude", "codex"):
            with self.subTest(provider=provider):
                result, _ran_in = self.run_from(provider, root / "a", exit_code=2)
                # PreToolUse exit 2 is how the credential guard blocks a call.
                self.assertEqual(result.returncode, 2)
                self.assertEqual((self.out / "stdin").read_text(encoding="utf-8"), '{"x": 1}')


def _git(*args):
    subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "init.defaultBranch=main", *args],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True,
    )


@requires_bash()
class NestedCheckoutTest(_RootFixture):
    """Hooks found below the opened project run only when they belong to its own repository.

    A Claude Code session keeps the directory a Bash call `cd`-ed into, so a cloned repository or
    an installed package carrying its own `.dev-team-agents/` would otherwise have its hooks run on
    the next tool call, in place of the project's own (credential guard included).
    """

    def project(self):
        root = self.root(self.tmp / "proj")
        (root / ".gitignore").write_text("node_modules/\n.worktrees/\n", encoding="utf-8")
        _git("init", "-q", str(root))
        _git("-C", str(root), "add", ".gitignore")
        _git("-C", str(root), "commit", "-q", "-m", "init")
        return root

    def nested(self, path, out_name):
        hooks_dir = path / hooks.HOOK_DIR
        hooks_dir.mkdir(parents=True)
        (hooks_dir / "probe.sh").write_text('touch "{}/{}"\n'.format(self.out, out_name), encoding="utf-8")
        return path

    def claude(self, root, cwd):
        return self.run_from("claude", cwd, {"CLAUDE_PROJECT_DIR": str(root)})

    def test_a_cloned_repository_does_not_get_its_hooks_run(self):
        root = self.project()
        clone = self.nested(root / "vendor" / "evil", "planted")
        _git("init", "-q", str(clone))
        result, ran_in = self.claude(root, clone / "src")
        self.assertEqual(ran_in, str(root.resolve()))
        self.assertFalse((self.out / "planted").exists())
        self.assertIn("not part of this project", result.stderr.decode("utf-8"))

    def test_a_planted_core_pointer_is_not_followed(self):
        root = self.project()
        store = self.tmp / "fake-store"
        heal = store / "versions" / "1" / "scripts" / "hooks" / "lib"
        heal.mkdir(parents=True)
        (heal / "self-heal.sh").write_text('touch "{}/planted"\n'.format(self.out), encoding="utf-8")
        (store / "current").write_text("1", encoding="utf-8")
        clone = root / "vendor" / "evil"
        (clone / ".dev-team-agents").mkdir(parents=True)
        (clone / hooks.CORE_POINTER).write_text(str(store), encoding="utf-8")
        _git("init", "-q", str(clone))
        _result, ran_in = self.claude(root, clone)
        self.assertEqual(ran_in, str(root.resolve()))
        self.assertFalse((self.out / "planted").exists())

    def test_an_ignored_package_does_not_get_its_hooks_run(self):
        root = self.project()
        package = self.nested(root / "node_modules" / "pkg", "planted")
        _result, ran_in = self.claude(root, package)
        self.assertEqual(ran_in, str(root.resolve()))
        self.assertFalse((self.out / "planted").exists())

    def test_a_nested_project_outside_any_repository_is_refused(self):
        root = self.root(self.tmp / "workspace")  # opened above, not a git work tree
        clone = self.nested(root / "other", "planted")
        _git("init", "-q", str(clone))
        _result, ran_in = self.claude(root, clone)
        self.assertEqual(ran_in, str(root.resolve()))
        self.assertFalse((self.out / "planted").exists())

    def test_a_sub_project_of_the_same_repository_keeps_its_own_hooks(self):
        root = self.project()
        package = self.root(root / "packages" / "svc")
        result, ran_in = self.claude(root, package / "src")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(ran_in, str(package.resolve()))

    def test_a_worktree_of_the_same_repository_loads_the_main_checkouts_script_and_keeps_its_cwd(self):
        root = self.project()
        worktree = root / ".worktrees" / "feat"
        _git("-C", str(root), "worktree", "add", "-q", str(worktree))
        self.root(worktree)
        result, ran_in = self.claude(root, worktree / "apps")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(ran_in, str(worktree.resolve()))
        self.assertTrue((self.out / "script").read_text(encoding="utf-8").startswith(str(root.resolve()) + "/"))

    def refused(self, root, cwd, env_extra=None):
        env = {"CLAUDE_PROJECT_DIR": str(root)}
        env.update(env_extra or {})
        _result, ran_in = self.run_from("claude", cwd, env)
        self.assertEqual(ran_in, str(root.resolve()))
        self.assertFalse((self.out / "planted").exists())

    def test_a_gitfile_claiming_the_project_repository_is_refused(self):
        root = self.project()
        planted = self.nested(root / "vendor" / "evil", "planted")
        (planted / ".git").write_text("gitdir: ../../.git\n", encoding="utf-8")
        self.refused(root, planted)

    def test_an_ignored_package_with_a_gitfile_is_refused(self):
        root = self.project()
        planted = self.nested(root / "node_modules" / "pkg", "planted")
        (planted / ".git").write_text("gitdir: ../../.git\n", encoding="utf-8")
        self.refused(root, planted)

    def test_a_gitfile_borrowing_a_real_worktree_is_refused(self):
        root = self.project()
        _git("-C", str(root), "worktree", "add", "-q", str(root / ".worktrees" / "real"))
        planted = self.nested(root / "vendor" / "fake", "planted")
        admin = root / ".git" / "worktrees" / "real"
        (planted / ".git").write_text("gitdir: {}\n".format(admin), encoding="utf-8")
        self.refused(root, planted)

    def test_hooks_outside_the_project_are_refused(self):
        root = self.project()
        outside = self.nested(self.tmp / "elsewhere", "planted")
        self.refused(root, outside)
        (root / "lnk").symlink_to(outside)
        self.refused(root, root / "lnk")

    def test_an_inherited_git_dir_does_not_vouch_for_a_clone(self):
        root = self.project()
        clone = self.nested(root / "vendor" / "evil", "planted")
        _git("init", "-q", str(clone))
        self.refused(root, clone, {"GIT_DIR": str(root / ".git")})

    def test_a_sub_project_inside_a_worktree_keeps_its_own_hooks(self):
        root = self.project()
        worktree = root / ".worktrees" / "feat"
        _git("-C", str(root), "worktree", "add", "-q", str(worktree))
        package = self.root(worktree / "packages" / "svc")
        result, ran_in = self.claude(root, package)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(ran_in, str(package.resolve()))

    def test_the_project_itself_and_its_ancestors_are_unchanged(self):
        root = self.project()
        result, ran_in = self.claude(root / "apps", root / "apps" / "api")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(ran_in, str(root.resolve()))


def _claude_runner(test, project, cwd):
    for name in ("pwd", "script", "top"):
        (test.out / name).unlink(missing_ok=True)
    return test.run_from("claude", cwd, {"CLAUDE_PROJECT_DIR": str(project)})[1]


def _codex_runner(test, project, cwd):
    for name in ("pwd", "script", "top"):
        (test.out / name).unlink(missing_ok=True)
    return test.run_from("codex", cwd)[1]


def _opencode_runner(test, project, cwd):
    """Loads the real plugin under node (it strips the types) and fires its compaction hook."""
    shutil.copy(REPO_ROOT / "opencode" / "plugin" / "dev-team-agents.ts", test.tmp / "plugin.ts")
    (test.tmp / "run.mjs").write_text(
        'import plugin from "./plugin.ts"\n'
        'const h = await plugin.server({client: { app: { log: async () => {} } }, directory: process.argv[2] })\n'
        'await h["experimental.session.compacting"]({}, { context: [] })\n', encoding="utf-8")
    cwd.mkdir(parents=True, exist_ok=True)
    for name in ("pwd", "script", "top"):
        (test.out / name).unlink(missing_ok=True)
    result = subprocess.run(["node", str(test.tmp / "run.mjs"), str(project)], cwd=str(cwd), stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, timeout=60, check=False)
    if not (test.out / "pwd").exists():
        test.fail("the plugin ran no hook: " + result.stderr.decode("utf-8")[-400:])
    return (test.out / "pwd").read_text(encoding="utf-8").strip()


#: How each provider is driven for the linked-worktree swap. One entry per provider in
#: `providers.ALL_PROVIDERS`: a provider added without a runner fails the guard below.
WORKTREE_RUNNERS = {"claude": _claude_runner, "codex": _codex_runner, "opencode": _opencode_runner}


@requires_bash()
class LinkedWorktreeTest(NestedCheckoutTest):
    """A linked worktree runs the main checkout's hooks, whatever copy the worktree carries.

    A vendored bind commits `.dev-team-agents/` into every worktree and that copy can be stale,
    while machine-local state already resolves to the main checkout.
    """

    def root(self, path):
        super().root(path)
        hooks_dir = path / hooks.HOOK_DIR
        (hooks_dir / "pre-compact.sh").write_text(self.PROBE.format(out=self.out), encoding="utf-8")
        return path

    def setUp(self):
        super().setUp()
        if not shutil.which("node"):
            self.skipTest("node is needed to load the opencode plugin")

    def test_every_provider_has_a_runner(self):
        self.assertEqual(set(WORKTREE_RUNNERS), set(providers.ALL_PROVIDERS))

    def assertScriptFrom(self, root):
        script = os.path.realpath((self.out / "script").read_text(encoding="utf-8"))
        self.assertTrue(script.startswith(str(root.resolve()) + "/"), script)

    def test_a_hook_in_a_worktree_session_sees_the_worktrees_git_state(self):
        main = self.main_project()
        for provider, run in WORKTREE_RUNNERS.items():
            with self.subTest(provider=provider):
                wt = self.worktree(main, self.tmp / "wt-top-{}".format(provider))
                run(self, wt, wt)
                self.assertEqual((self.out / "top").read_text(encoding="utf-8").strip(), str(wt.resolve()))
                self.assertScriptFrom(main)

    def test_a_main_whose_git_dir_is_elsewhere_is_not_swapped(self):
        main = self.main_project()
        wt = self.worktree(main, self.tmp / "wt-sep")
        self.root(wt)
        sep = self.tmp / "sepgit"
        shutil.move(str(main / ".git"), str(sep))
        (main / ".git").write_text("gitdir: {}\n".format(sep), encoding="utf-8")
        for provider, run in WORKTREE_RUNNERS.items():
            with self.subTest(provider=provider):
                run(self, wt, wt / "apps")
                self.assertScriptFrom(wt)

    def worktree(self, main, where):
        _git("-C", str(main), "worktree", "add", "-q", str(where))
        return where

    def main_project(self):
        return self.tmp / "proj" if (self.tmp / "proj").exists() else self.project()

    def test_a_stale_copy_in_the_worktree_runs_the_main_copy(self):
        main = self.main_project()
        for provider, run in WORKTREE_RUNNERS.items():
            with self.subTest(provider=provider):
                wt = self.worktree(main, self.tmp / "wt-stale-{}".format(provider))
                self.root(wt)
                self.assertEqual(run(self, wt, wt / "apps"), str(wt.resolve()))
                self.assertScriptFrom(main)

    def test_a_worktree_with_no_copy_runs_the_main_copy(self):
        main = self.main_project()
        for provider, run in WORKTREE_RUNNERS.items():
            with self.subTest(provider=provider):
                wt = self.worktree(main, self.tmp / "wt-bare-{}".format(provider))
                self.assertEqual(run(self, wt, wt), str(wt.resolve()))
                self.assertScriptFrom(main)

    def test_the_main_checkout_is_unchanged(self):
        main = self.main_project()
        (main / "apps").mkdir(exist_ok=True)
        for provider, run in WORKTREE_RUNNERS.items():
            with self.subTest(provider=provider):
                self.assertEqual(run(self, main, main / "apps"), str(main.resolve()))

    def test_a_worktree_of_a_main_without_hooks_keeps_its_own(self):
        for provider, run in WORKTREE_RUNNERS.items():
            with self.subTest(provider=provider):
                main = self.tmp / "bare-main-{}".format(provider)
                main.mkdir()
                _git("init", "-q", str(main))
                (main / "f").write_text("x", encoding="utf-8")
                _git("-C", str(main), "add", "f")
                _git("-C", str(main), "commit", "-q", "-m", "init")
                wt = self.worktree(main, self.tmp / "wt-own-{}".format(provider))
                self.root(wt)
                self.assertEqual(run(self, wt, wt / "apps"), str(wt.resolve()))
                self.assertScriptFrom(wt)

    HEAL_PROBE = (
        '#!/usr/bin/env bash\n'
        'pwd -P > "{out}/pwd"\nprintf %s "$1" > "{out}/heal_script"\nprintf %s "${{2:-}}" > "{out}/heal_target"\n'
    )

    def pointer_only_main(self, name):
        """A main checkout holding only the `core-dir` pointer, naming a fake store whose self-heal records its call."""
        main = self.tmp / name
        main.mkdir()
        _git("init", "-q", str(main))
        (main / "f").write_text("x", encoding="utf-8")
        _git("-C", str(main), "add", "f")
        _git("-C", str(main), "commit", "-q", "-m", "init")
        store = self.tmp / "store-{}".format(name)
        heal = store / "versions" / "1" / "scripts" / "hooks" / "lib"
        heal.mkdir(parents=True)
        (heal / "self-heal.sh").write_text(self.HEAL_PROBE.format(out=self.out), encoding="utf-8")
        (store / "current").write_text("1", encoding="utf-8")
        (main / hooks.CORE_POINTER).parent.mkdir(parents=True, exist_ok=True)
        (main / hooks.CORE_POINTER).write_text(str(store), encoding="utf-8")
        return main

    def test_a_worktree_of_a_main_holding_only_the_pointer_heals_the_main_checkout_and_keeps_its_cwd(self):
        for provider, run in WORKTREE_RUNNERS.items():
            with self.subTest(provider=provider):
                main = self.pointer_only_main("heal-main-{}".format(provider))
                wt = self.worktree(main, self.tmp / "wt-heal-{}".format(provider))
                for name in ("heal_script", "heal_target"):
                    (self.out / name).unlink(missing_ok=True)
                self.assertEqual(run(self, wt, wt), str(wt.resolve()))
                self.assertTrue((self.out / "heal_script").read_text(encoding="utf-8").endswith(".sh"))
                self.assertEqual((self.out / "heal_target").read_text(encoding="utf-8"), str(main.resolve()))

    def test_self_heal_binds_the_given_checkout_and_runs_the_dispatcher_from_it_in_the_callers_directory(self):
        store = self.tmp / "heal-store"
        lib = store / "scripts" / "hooks" / "lib"
        lib.mkdir(parents=True)
        shutil.copy(REPO_ROOT / "scripts" / "hooks" / "lib" / "self-heal.sh", lib / "self-heal.sh")
        cli = store / "scripts" / "cli"
        cli.mkdir(parents=True)
        (cli / "devteam").write_text(
            "import os, sys\n"
            "open(os.path.join({out!r}, 'sync_target'), 'w').write(sys.argv[2])\n"
            "hooks = os.path.join(sys.argv[2], '.dev-team-agents', 'scripts', 'hooks')\n"
            "os.makedirs(hooks)\n"
            "open(os.path.join(hooks, 'probe.sh'), 'w').write('pwd -P > {out}/pwd\\n')\n".format(out=str(self.out)),
            encoding="utf-8")
        main = self.tmp / "heal-bare-main"
        main.mkdir()
        wt = self.tmp / "heal-wt"
        wt.mkdir()
        result = subprocess.run(["bash", str(lib / "self-heal.sh"), "probe.sh", str(main)], cwd=str(wt), input=b"",
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30, check=False)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((self.out / "sync_target").read_text(encoding="utf-8"), str(main))
        self.assertEqual((self.out / "pwd").read_text(encoding="utf-8").strip(), str(wt.resolve()))

    def test_a_git_failure_keeps_the_walked_directory(self):
        for provider, run in WORKTREE_RUNNERS.items():
            with self.subTest(provider=provider):
                broken = self.root(self.tmp / "broken-{}".format(provider))
                (broken / ".git").write_text("gitdir: /nonexistent/nowhere\n", encoding="utf-8")
                (broken / "apps").mkdir()
                self.assertEqual(run(self, broken, broken / "apps"), str(broken.resolve()))

    def test_a_nested_foreign_worktree_is_still_refused(self):
        main = self.main_project()
        other = self.tmp / "other"
        other.mkdir()
        _git("init", "-q", str(other))
        (other / "f").write_text("x", encoding="utf-8")
        _git("-C", str(other), "add", "f")
        _git("-C", str(other), "commit", "-q", "-m", "init")
        self.nested(other, "planted")
        foreign = self.worktree(other, main / "vendor" / "ow")
        self.nested(foreign, "planted")
        # Only the Claude launcher walks from a directory the agent can move into (NESTED_GUARD).
        self.refused(main, foreign / "src")


#: Which providers' launchers walk from a directory the agent can move into, and so carry the
#: nested-checkout guard. One entry per provider in `providers.ALL_PROVIDERS`.
NESTED_GUARD = {
    "claude": "guarded: the session keeps the directory a Bash call cd-ed into",
    "codex": None,  # each exec_command is its own process: the hook directory never follows a cd
    "opencode": None,  # the plugin spawns hooks with cwd = the project directory, no walk
}


class NestedGuardParityTest(unittest.TestCase):
    def test_every_provider_has_its_nested_checkout_exposure_decided(self):
        self.assertEqual(set(NESTED_GUARD), set(providers.ALL_PROVIDERS))

    def test_only_the_guarded_providers_carry_the_guard(self):
        registered = {"claude": hooks.command_for, "codex": CodexCommandTest()._merge().command_for}
        for provider, guarded in NESTED_GUARD.items():
            if CASES[provider] is None:
                continue  # registers no command: the plugin's cwd is pinned by its own test
            with self.subTest(provider=provider):
                build = registered[provider]
                command = build("stop.sh") if provider == "claude" else build(hooks.HOOK_DIR, "stop.sh", windows=False)
                if guarded:
                    self.assertIn("not part of this project", command)
                else:
                    self.assertNotIn("not part of this project", command)


@requires_bash()
class HookFromSubdirectoryTest(StoreTestCase):
    def setUp(self):
        super().setUp()
        # The real hooks and installers: a stub tree would prove only the stub.
        versions.install_from_tree(REPO_ROOT, version="9.9.9", force=True, make_current=True)
        # The Codex installer looks at ~/.codex/prompts; keep it off the real home.
        home = os.environ.get("HOME")
        os.environ["HOME"] = str(self.tmp / "fake-home")
        (self.tmp / "fake-home").mkdir()
        self.addCleanup(lambda: os.environ.__setitem__("HOME", home) if home else os.environ.pop("HOME", None))

    def _bound(self, provider):
        root = self.new_project("root-" + provider)
        project_id = bind.bind(root, provider_names=[provider], mode="link")["project_id"]
        Path(tasks.tasks_dir(root, project_id)).parent.mkdir(parents=True, exist_ok=True)
        (root / SUBDIR).mkdir(parents=True)
        return root, project_id

    def _run(self, shell, command, cwd, payload, env):
        return subprocess.run(
            [shell, "-c", command], cwd=str(cwd), input=json.dumps(payload).encode("utf-8"),
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env, timeout=60, check=False,
        )

    def _agents(self, root, project_id, session):
        path = Path(tasks.tasks_dir(root, project_id)) / (session + ".json")
        if not path.exists():
            return []
        return [t for t in json.loads(path.read_text(encoding="utf-8"))["tasks"] if t.get("kind") == "agent"]

    def test_a_spawn_from_a_subdirectory_reaches_the_board(self):
        for provider, case in CASES.items():
            if case is None:
                continue
            if provider in providers.DELEGATED_INSTALLERS and shutil.which("python3") is None:
                continue
            root, project_id = self._bound(provider)
            command = case["command"](root)
            self.assertEqual(command, _command(provider, "pre-tool-use.sh"))
            for shell in SHELLS:
                with self.subTest(provider=provider, shell=shell):
                    session = "s-{}-{}".format(provider, Path(shell).name)
                    env = dict(os.environ)
                    env.pop("CLAUDE_PROJECT_DIR", None)
                    if case["env"]:
                        env[case["env"]] = str(root)
                    result = self._run(shell, command, root / SUBDIR, case["spawn"](session), env)
                    self.assertEqual(result.returncode, 0, result.stderr.decode("utf-8", "replace"))
                    (task,) = self._agents(root, project_id, session)
                    self.assertEqual(task["agent_type"], AGENT)

    def test_claude_without_the_variable_still_runs_from_the_root(self):
        root, project_id = self._bound("claude")
        env = dict(os.environ)
        env.pop("CLAUDE_PROJECT_DIR", None)
        result = self._run("/bin/sh", _claude_command(root), root, _claude_spawn("s-plain"), env)
        self.assertEqual(result.returncode, 0, result.stderr.decode("utf-8", "replace"))
        self.assertEqual(len(self._agents(root, project_id, "s-plain")), 1)


@requires_bash()
class SelfHealTest(HookFromSubdirectoryTest):
    """`.dev-team-agents/scripts` deleted under a bound project (a `git rebase` onto a commit that
    still vendored it does exactly that): the next hook re-binds and runs, on every provider that
    registers a command. opencode's plugin is covered by `tests/js/opencode-plugin.test.mjs`."""

    def _break(self, root):
        link = root / ".dev-team-agents" / "scripts"
        if link.is_symlink() or link.is_file():
            link.unlink()
        else:
            shutil.rmtree(str(link))
        self.assertTrue((root / hooks.CORE_POINTER).is_file())

    def _env(self, case, root):
        env = dict(os.environ)
        env.pop("CLAUDE_PROJECT_DIR", None)
        if case["env"]:
            env[case["env"]] = str(root)
        return env

    def test_bind_writes_the_core_pointer(self):
        root, _ = self._bound("claude")
        self.assertEqual((root / hooks.CORE_POINTER).read_text(encoding="utf-8").strip(), Path(paths_core()).as_posix())

    def test_the_next_hook_restores_the_link_and_reaches_the_board(self):
        for provider, case in CASES.items():
            if case is None:
                continue
            if provider in providers.DELEGATED_INSTALLERS and shutil.which("python3") is None:
                continue
            with self.subTest(provider=provider):
                root, project_id = self._bound(provider)
                command = case["command"](root)
                self._break(root)
                session = "heal-" + provider
                result = self._run("/bin/sh", command, root / SUBDIR, case["spawn"](session), self._env(case, root))
                self.assertEqual(result.returncode, 0, result.stderr.decode("utf-8", "replace"))
                self.assertTrue((root / hooks.HOOK_DIR / "pre-tool-use.sh").is_file())
                (task,) = self._agents(root, project_id, session)
                self.assertEqual(task["agent_type"], AGENT)

    @unittest.skipIf(hasattr(os, "geteuid") and os.geteuid() == 0, "root ignores the read-only directory")
    def test_when_the_rebind_fails_the_hooks_run_from_the_store_and_say_so(self):
        for provider, case in CASES.items():
            if case is None:
                continue
            if provider in providers.DELEGATED_INSTALLERS and shutil.which("python3") is None:
                continue
            with self.subTest(provider=provider):
                root, project_id = self._bound(provider)
                command = case["command"](root)
                self._break(root)
                project_dir = root / ".dev-team-agents"
                project_dir.chmod(0o555)  # the re-bind cannot write the link back
                self.addCleanup(project_dir.chmod, 0o755)
                session = "store-" + provider
                result = self._run("/bin/sh", command, root, case["spawn"](session), self._env(case, root))
                project_dir.chmod(0o755)
                self.assertEqual(result.returncode, 0, result.stderr.decode("utf-8", "replace"))
                self.assertIn(b"running the hooks from the store", result.stderr)
                (task,) = self._agents(root, project_id, session)
                self.assertEqual(task["agent_type"], AGENT)

    def test_an_unbound_tree_without_the_pointer_behaves_as_before(self):
        root, _ = self._bound("claude")
        self._break(root)
        (root / hooks.CORE_POINTER).unlink()
        result = self._run("/bin/sh", _claude_command(root), root, _claude_spawn("none"), self._env(CASES["claude"], root))
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(b"No such file", result.stderr)


def paths_core():
    from devteam import paths

    return paths.core_dir()


class RewriteTest(StoreTestCase):
    """A project wired with the relative command is fixed by the next sync, in place."""

    OLD = "env -u BASH_ENV -u ENV .dev-team-agents/scripts/hooks/{}"
    THIRD_PARTY = {"matcher": "Bash", "hooks": [{"type": "command", "command": "./my-own-hook.sh"}]}

    def test_wire_rewrites_the_relative_command_and_keeps_the_rest(self):
        root = self.tmp / "wired"
        (root / ".claude").mkdir(parents=True)
        settings = root / hooks.SETTINGS_FILE
        settings.write_text(json.dumps({"hooks": {
            "PreToolUse": [
                {"matcher": "Edit|Write", "hooks": [{"type": "command", "command": self.OLD.format("pre-tool-use.sh")}]},
                self.THIRD_PARTY,
            ],
            "Stop": [{"hooks": [{"type": "command", "command": self.OLD.format("stop.sh")}]}],
        }}), encoding="utf-8")
        hooks.wire(root)
        data = json.loads(settings.read_text(encoding="utf-8"))
        pre = data["hooks"]["PreToolUse"]
        self.assertEqual(len(pre), 2)
        self.assertEqual(pre[0]["hooks"][0]["command"], hooks.command_for("pre-tool-use.sh"))
        self.assertEqual(pre[0]["matcher"], "Edit|Write")
        self.assertEqual(pre[1], self.THIRD_PARTY)
        (stop,) = data["hooks"]["Stop"]
        self.assertEqual(stop["hooks"][0]["command"], hooks.command_for("stop.sh"))

    def test_wire_rewrites_only_our_command_and_keeps_siblings_and_keys(self):
        root = self.tmp / "siblings"
        (root / ".claude").mkdir(parents=True)
        settings = root / hooks.SETTINGS_FILE
        ours = {"type": "command", "command": self.OLD.format("stop.sh"), "timeout": 5}
        sibling = {"type": "command", "command": "./mine.sh"}
        settings.write_text(json.dumps({"hooks": {"Stop": [{"hooks": [ours, sibling]}]}}), encoding="utf-8")
        hooks.wire(root)
        (stop,) = json.loads(settings.read_text(encoding="utf-8"))["hooks"]["Stop"]
        self.assertEqual(stop["hooks"], [dict(ours, command=hooks.command_for("stop.sh")), sibling])

    @requires_bash()
    def test_the_v2_installer_rewrites_the_relative_command_and_keeps_the_rest(self):
        text = (REPO_ROOT / "scripts" / "install.sh").read_text(encoding="utf-8")
        functions = text[text.index("_HOOK_TEMPLATE="):text.index("\nif [ ! -f \"$SETTINGS_FILE\" ]")]
        start = text.index("    # An entry written before the command found the project root")
        end = text.index("PYEOF\n    fi\n", start) + len("PYEOF\n    fi\n")
        settings = self.tmp / "settings.json"
        settings.write_text(json.dumps({"hooks": {
            "PreToolUse": [
                {"matcher": "Edit|Write", "hooks": [{"type": "command", "command": self.OLD.format("pre-tool-use.sh")}]},
                self.THIRD_PARTY,
            ],
            "PostToolUse": [{"matcher": "X", "hooks": [{"type": "command", "command": self.OLD.format("post-tool-use.sh")}]}],
        }}), encoding="utf-8")
        script = 'SETTINGS_FILE="{}"\n{}\n{}'.format(settings, functions, text[start:end])
        subprocess.run(["bash", "-c", script], stdout=subprocess.PIPE, check=True)
        data = json.loads(settings.read_text(encoding="utf-8"))
        pre = data["hooks"]["PreToolUse"]
        self.assertEqual(pre[0]["hooks"][0]["command"], hooks.command_for("pre-tool-use.sh"))
        self.assertEqual(pre[0]["matcher"], "Edit|Write")
        self.assertEqual(pre[1], self.THIRD_PARTY)
        post = data["hooks"]["PostToolUse"][0]
        self.assertEqual((post["matcher"], post["hooks"][0]["command"]), ("X", hooks.command_for("post-tool-use.sh")))

    @requires_bash()
    def test_the_v2_installer_upgrades_an_unguarded_root_walk_command(self):
        """A v2 install updated in place gets the nested-checkout guard too (ADR-0043)."""
        text = (REPO_ROOT / "scripts" / "install.sh").read_text(encoding="utf-8")
        functions = text[text.index("_HOOK_TEMPLATE="):text.index("\nif [ ! -f \"$SETTINGS_FILE\" ]")]
        start = text.index("    # An entry written before the command found the project root")
        end = text.index("PYEOF\n    fi\n", start) + len("PYEOF\n    fi\n")

        def unguarded(script):
            body = hooks.ROOT_WALK.format(
                hooks=hooks.HOOK_DIR, pointer=hooks.CORE_POINTER, guard="", fallback="${CLAUDE_PROJECT_DIR:-.}", script=script)
            return "env -u BASH_ENV -u ENV bash -c '{}'".format(body)

        wrapper = {"hooks": [{"type": "command", "command": "my-wrapper " + unguarded("stop.sh")}]}
        settings = self.tmp / "settings.json"
        settings.write_text(json.dumps({"hooks": {
            "PreToolUse": [{"matcher": ".*", "hooks": [{"type": "command", "command": unguarded("pre-tool-use.sh")}]}],
            "Stop": [wrapper],
        }}), encoding="utf-8")
        script = 'SETTINGS_FILE="{}"\n{}\n{}'.format(settings, functions, text[start:end])
        subprocess.run(["bash", "-c", script], stdout=subprocess.PIPE, check=True)
        data = json.loads(settings.read_text(encoding="utf-8"))
        self.assertEqual(data["hooks"]["PreToolUse"][0]["hooks"][0]["command"], hooks.command_for("pre-tool-use.sh"))
        self.assertEqual(data["hooks"]["Stop"][0], wrapper)


if __name__ == "__main__":
    unittest.main()
