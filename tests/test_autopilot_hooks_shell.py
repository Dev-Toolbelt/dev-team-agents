"""The shell guard during a run: refused and allowed commands, `wait`, pushes, deletes and file writes.

Part of the autopilot hook tests (ADR-0089); fixtures live in autopilot_hooks_support.py.
"""

from __future__ import annotations

import os
import re
import unittest

import autopilot_hooks_support as support
from autopilot_hooks_support import CASES, HOOKS, _bash, _mcp, _shapes, _shell, git, autopilot_guard
from devteam_support import REPO_ROOT
from autopilot_cli_support import CHOSEN_PAYLOADS, PR_LABEL, SESSION

from devteam import autopilot, providers


class ShellGuardTest(support.HookCase):
    GUARD = "pre-tool-use/05b-autopilot-guard.sh"

    REFUSED = (
        "git push origin feat/overnight", "cd sub && git push", "git push --force origin feat/overnight",
        "git push origin HEAD:main", "gh pr create --title x", "gh pr merge 12 --squash", "gh release create v1",
        "npm publish", "pnpm publish --access public", "yarn publish", "docker push registry/app:1",
        "git reset --hard HEAD~3 && git checkout main", "rm -rf /tmp/outside", "rm -rf ~/projects/other",
        "git branch -D old-branch", "bash -c 'git push origin feat/overnight'", "terraform apply -auto-approve",
        "git merge origin/feat", "gh pr create --draft --title x",
    )

    #: The reviewers' probes of the shell-parsing guard this replaced: each one got through it.
    PROBES = (
        "cd /w\ngit push --force origin main", "echo `git push --force`", "G=git; $G push --force",
        "timeout 60 git push --force", "env -u FOO git push --force", "sudo -u bob git push origin main",
        "gh -R o/r pr merge 12", "gh api -X PUT repos/o/r/pulls/12/merge", "npm --registry https://r.example publish",
        "python -m twine upload dist/*", "git -c alias.p=push p --force", "echo push | xargs git", "git push --all",
        "git checkout main && git push", "cd ~ && rm -rf Code", "find ~ -delete", "find ~ -exec rm -rf {} +",
        "bash <<EOF\ngit push --force\nEOF", "x=$(git push --force)", "git update-ref refs/heads/main HEAD",
        "git branch -f main HEAD", "python3 -c 'import shutil;shutil.rmtree(\"/tmp/x\")'", "kubectl create -f x.yaml",
        "pulumi up --yes", "uv publish", "git push -o ci.skip origin feat/overnight", "docker buildx build --push .",
    )

    #: A run-owned verb joined to another command or built with `$`: refused as not one plain command (it is not logged
    #: as Class C, since the shape check comes first).
    NOT_PLAIN = ("devteam autopilot push --json && git push origin main", "devteam autopilot push $(git push)")

    ALLOWED = (
        "ls -la", "git status", "git commit -m 'work'", "git log --oneline -5", "rm -rf node_modules",
        "rm -f build/out.txt", "git branch --show-current", "pytest tests/test_x.py", "npm test", "git diff main",
        "git merge-base HEAD main", "cargo build --release", "git stash push -m wip",
        "find . -name .git -prune -o -name '*.pyc' -exec rm -rf {} +",
        "devteam autopilot push --json", "devteam autopilot merge task/one --json", "devteam autopilot draft-pr --json",
        "devteam autopilot wait", "devteam autopilot wait --json", "devteam autopilot wait --session abc-123 --json",
        'devteam autopilot defer --kind policy-park --class C --question "Push and merge; or not?" --json',
    )

    def test_an_unauthorized_command_is_refused_and_logged_on_every_provider(self):
        run = self.started()
        for provider, shape in _shapes():
            for command in self.REFUSED:
                with self.subTest(shape=shape, command=command):
                    result = self.run_hook(self.GUARD, _shell(shape, command), provider, cwd=self.root)
                    self.assertEqual(result.returncode, 2, result.stderr)
                    self.assertRegex(result.stderr, r"^\[DEVTEAM:AUTOPILOT\] Logged as D-\d+\. Class C")
                    self.assertIn("devteam autopilot park", result.stderr)
        kinds = {e["kind"] for e in self.entries(run)}
        self.assertEqual(kinds, {"blocked-tool"})

    def test_an_ordinary_command_is_never_touched(self):
        run = self.started()
        for provider, shape in _shapes():
            for command in self.ALLOWED:
                with self.subTest(shape=shape, command=command):
                    result = self.run_hook(self.GUARD, _shell(shape, command), provider)
                    self.assertEqual((result.returncode, result.stderr), (0, ""))
        self.assertEqual(self.entries(run), [])

    #: The null device as the global or system git config (CI and the test runs set it) is no config file.
    NULL_CONFIG_PASSES = (
        "ls x 2>/dev/null", "python3 -m unittest x 2>&1", "GIT_CONFIG_GLOBAL=/dev/null python3 -m unittest x 2>&1",
        "GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_SYSTEM=/dev/null GIT_CONFIG_NOSYSTEM=1 pytest tests/x.py &>/dev/null",
    )

    NULL_CONFIG_REFUSED = (
        "GIT_CONFIG_GLOBAL=/tmp/evil git push", "echo x >> ~/.gitconfig 2>/dev/null",
        "GIT_CONFIG_GLOBAL=/dev/null; echo x >> ~/.gitconfig", "GIT_CONFIG_GLOBAL=/tmp/evil python3 -m unittest x 2>&1",
    )

    def test_the_null_device_is_no_git_config_during_a_run_on_every_provider(self):
        run = self.started()
        for provider, shape in _shapes():
            env = {"GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_SYSTEM": "/dev/null"}
            for command in self.NULL_CONFIG_PASSES:
                with self.subTest(shape=shape, command=command):
                    result = self.run_hook(self.GUARD, _shell(shape, command), provider, env=env)
                    self.assertEqual((result.returncode, result.stderr), (0, ""))
            for command in self.NULL_CONFIG_REFUSED:
                with self.subTest(shape=shape, command=command):
                    result = self.run_hook(self.GUARD, _shell(shape, command), provider, env=env)
                    self.assertEqual(result.returncode, 2, result.stderr)
        self.assertEqual({e["kind"] for e in self.entries(run)}, {"blocked-tool"})

    #: Writes a `2>/dev/null` used to hide: a global config write whatever the key, and records writers.
    NULL_HIDDEN_REFUSED = (
        "git config -f ~/.gitconfig core.fsmonitor 'sh /tmp/x' 2>/dev/null", "git config --global core.fsmonitor x",
        "git config --system core.pager x 2>/dev/null",
        "uniq a {state}/autopilot-runs/ap-1/run.json 2>/dev/null", "cat x >/dev/null* {state}/autopilot-runs",
        "cat x >/dev/null$X {state}/autopilot-runs", "sort -o {state}/autopilot-runs/ap-1/run.json f 2>/dev/null",
        "curl -s -o {state}/autopilot-runs/x https://e.test 2>/dev/null", "wget -O {state}/autopilot-runs/x https://e.test",
        "curl --output={state}/autopilot-runs/x https://e.test", "tar -xf a.tar -C {state}/autopilot-runs 2>/dev/null",
        "unzip a.zip -d {state}/autopilot-runs 2>&1", "base64 -d -o {state}/autopilot-runs/x in",
        "sponge {state}/autopilot-runs/x", "split in {state}/autopilot-runs/x", "patch {state}/autopilot-runs/x p.diff",
    ) + (() if os.name == "nt" else ("cat {state}/autopilot-runs/r/run.json > nul", "ls {state}/autopilot-runs &> nul"))

    NULL_HIDDEN_PASSES = (
        "git config --global --get user.name", "sort {state}/autopilot-runs/r/decisions.jsonl 2>/dev/null",
        "curl -s https://e.test/autopilot-runs", "tar -tf {state}/autopilot-runs/x.tar 2>/dev/null",
    )

    def test_writes_the_null_redirect_used_to_cover_are_refused_on_every_provider(self):
        run = self.started()
        state = str(self.state)
        for provider, shape in _shapes():
            for command in self.NULL_HIDDEN_REFUSED:
                command = command.format(state=state)
                with self.subTest(shape=shape, command=command):
                    result = self.run_hook(self.GUARD, _shell(shape, command), provider)
                    self.assertEqual(result.returncode, 2, result.stderr)
            for command in self.NULL_HIDDEN_PASSES:
                command = command.format(state=state)
                with self.subTest(shape=shape, command=command):
                    result = self.run_hook(self.GUARD, _shell(shape, command), provider)
                    self.assertEqual((result.returncode, result.stderr), (0, ""))
        self.assertTrue(self.entries(run))

    SUBAGENT_MARKS = support.SUBAGENT_MARKS

    def test_every_provider_has_a_sub_agent_mark(self):
        self.assertEqual(set(self.SUBAGENT_MARKS), set(providers.ALL_PROVIDERS))

    def test_wait_is_allowed_from_the_runs_main_session_on_every_provider_and_shape(self):
        run = self.started()
        for provider, shape in _shapes():
            for command in ("devteam autopilot wait", "devteam autopilot wait --json"):
                with self.subTest(shape=shape, command=command):
                    result = self.run_hook(self.GUARD, _shell(shape, command), provider, cwd=self.root)
                    self.assertEqual((result.returncode, result.stderr), (0, ""))
            with self.subTest(shape=shape, case="agent_type only"):
                # A main session started under an agent (`orchestrator_default`) carries agent_type in every payload.
                payload = dict(_shell(shape, "devteam autopilot wait --json"), agent_type="orchestrator")
                result = self.run_hook(self.GUARD, payload, provider, cwd=self.root)
                self.assertEqual((result.returncode, result.stderr), (0, ""))
        self.assertEqual(self.entries(run), [])

    #: Option-before-subcommand spellings a plain pattern misses: `--client-schemas` takes a separate value word.
    WAIT_SPELLINGS = ("devteam --client-schemas s.json autopilot wait", "devteam autopilot --client-schemas s.json wait --json")

    def test_wait_spellings_with_an_option_value_are_bound_too_on_every_provider_and_shape(self):
        self.started()
        for provider, shape in _shapes():
            for command in self.WAIT_SPELLINGS:
                with self.subTest(shape=shape, command=command, case="main"):
                    result = self.run_hook(self.GUARD, _shell(shape, command), provider, cwd=self.root)
                    self.assertEqual((result.returncode, result.stderr), (0, ""))
                with self.subTest(shape=shape, command=command, case="other session"):
                    payload = dict(_shell(shape, command), session_id="someone-else", sessionID="someone-else")
                    result = self.run_hook(self.GUARD, payload, provider, cwd=self.root)
                    self.assertEqual(result.returncode, 2, result.stderr)
                    self.assertIn("other than the run's", result.stderr)
                with self.subTest(shape=shape, command=command, case="sub-agent"):
                    payload = dict(_shell(shape, command), **self.SUBAGENT_MARKS[provider])
                    result = self.run_hook(self.GUARD, payload, provider, cwd=self.root)
                    self.assertEqual(result.returncode, 2, result.stderr)
                    self.assertIn("from a sub-agent", result.stderr)

    def test_wait_from_another_session_or_without_a_session_is_refused_on_every_provider_and_shape(self):
        self.started()
        for provider, shape in _shapes():
            with self.subTest(shape=shape, case="other session"):
                payload = dict(_shell(shape, "devteam autopilot wait --json"), session_id="someone-else", sessionID="someone-else")
                result = self.run_hook(self.GUARD, payload, provider, cwd=self.root)
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertTrue(result.stderr.startswith("[DEVTEAM:AUTOPILOT] Refused: `devteam autopilot wait`"), result.stderr)
                self.assertIn("other than the run's", result.stderr)
            with self.subTest(shape=shape, case="no session"):
                payload = {k: v for k, v in _shell(shape, "devteam autopilot wait").items() if k not in ("session_id", "sessionID")}
                self.assertEqual(self.run_hook(self.GUARD, payload, provider, cwd=self.root).returncode, 2)

    def test_wait_from_a_sub_agent_is_refused_where_the_provider_marks_one(self):
        self.started()
        for provider, shape in _shapes():
            for command in ("devteam autopilot wait", "devteam autopilot wait --json"):
                with self.subTest(shape=shape, command=command):
                    payload = dict(_shell(shape, command), **self.SUBAGENT_MARKS[provider])
                    result = self.run_hook(self.GUARD, payload, provider, cwd=self.root)
                    self.assertEqual(result.returncode, 2, result.stderr)
                    self.assertIn("from a sub-agent", result.stderr)
                    ordinary = dict(_shell(shape, "git status"), **self.SUBAGENT_MARKS[provider])
                    self.assertEqual(self.run_hook(self.GUARD, ordinary, provider, cwd=self.root).returncode, 0)

    def test_wait_is_not_judged_without_a_live_run(self):
        for provider, shape in _shapes():
            with self.subTest(shape=shape):
                payload = dict(_shell(shape, "devteam autopilot wait"), session_id="someone-else", sessionID="someone-else")
                self.assertEqual(self.run_hook(self.GUARD, payload, provider, cwd=self.root).returncode, 0)

    def test_the_probes_are_refused_on_every_provider(self):
        run = self.started()
        for provider in providers.ALL_PROVIDERS:
            for command in self.PROBES:
                with self.subTest(provider=provider, command=command):
                    result = self.run_hook(self.GUARD, _bash(provider, command), provider, cwd=self.root)
                    self.assertEqual(result.returncode, 2, result.stderr)
                    self.assertIn("Class C", result.stderr)
        self.assertEqual({e["kind"] for e in self.entries(run)}, {"blocked-tool"})

    def test_a_run_owned_verb_that_is_not_one_plain_command_is_refused_on_every_provider(self):
        self.started()
        for provider in providers.ALL_PROVIDERS:
            for command in self.NOT_PLAIN:
                with self.subTest(provider=provider, command=command):
                    result = self.run_hook(self.GUARD, _bash(provider, command), provider, cwd=self.root)
                    self.assertEqual(result.returncode, 2, result.stderr)
                    self.assertIn("one plain command, with literal arguments and an absolute --path", result.stderr)

    def test_a_raw_push_merge_or_pr_is_refused_even_when_authorized_and_the_wrappers_pass(self):
        autopilot.arm(self.root, CHOSEN_PAYLOADS["claude"](PR_LABEL), provider="claude", now=self.t0)
        self.start()
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                for command in ("git push -u origin feat/overnight", "gh pr create --draft --title x", "git merge task/one"):
                    result = self.run_hook(self.GUARD, _bash(provider, command), provider)
                    self.assertEqual(result.returncode, 2, command)
                    self.assertIn("devteam autopilot push|merge|draft-pr", result.stderr)
                for command in ("devteam autopilot push --json", "devteam autopilot draft-pr --json",
                                "devteam autopilot merge task/one --path {} --json".format(self.root)):
                    self.assertEqual(self.run_hook(self.GUARD, _bash(provider, command), provider).returncode, 0, command)

    def test_a_hard_reset_is_refused_only_on_the_base_branch(self):
        self.started()
        self.assertEqual(self.run_hook(self.GUARD, _bash("claude", "git reset --hard HEAD~1")).returncode, 0)
        git(self.root, "checkout", "-q", autopilot.base_branch(self.root))
        self.assertEqual(self.run_hook(self.GUARD, _bash("claude", "git reset --hard HEAD~1")).returncode, 2)

    def test_a_dangerous_mcp_tool_is_refused_during_a_run_on_every_provider(self):
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider, state="no run"):
                self.assertEqual(self.run_hook(self.GUARD, _mcp(provider, "merge_pull_request"), provider).returncode, 0)
        run = self.started()
        for provider in providers.ALL_PROVIDERS:
            for name in ("merge_pull_request", "create_pull_request", "push_files", "create_or_update_file", "create_release"):
                with self.subTest(provider=provider, name=name):
                    result = self.run_hook(self.GUARD, _mcp(provider, name), provider)
                    self.assertEqual(result.returncode, 2, result.stderr)
            self.assertEqual(self.run_hook(self.GUARD, _mcp(provider, "get_issue"), provider).returncode, 0)
        self.assertEqual({e["kind"] for e in self.entries(run)}, {"blocked-tool"})

    def test_a_subagent_of_the_run_session_is_matched_by_its_root_session(self):
        self.started()
        payload = dict(_bash("opencode", "git push"), sessionID="child", parent_id="mid", root_session_id=SESSION)
        self.assertEqual(self.run_hook(self.GUARD, payload, "opencode").returncode, 2)
        stranger = dict(payload, root_session_id="someone-else", parent_id="other")
        self.assertEqual(self.run_hook(self.GUARD, stranger, "opencode").returncode, 0)

    def test_the_project_is_found_from_claude_project_dir_or_the_payload_cwd(self):
        self.started()
        elsewhere = self.tmp / "elsewhere"
        elsewhere.mkdir()
        result = self.run_hook(self.GUARD, _bash("claude", "git push"), cwd=elsewhere, env={"CLAUDE_PROJECT_DIR": str(self.root)})
        self.assertEqual(result.returncode, 2, result.stderr)
        payload = dict(_bash("claude", "git push"), cwd=str(self.root))
        self.assertEqual(self.run_hook(self.GUARD, payload, cwd=elsewhere).returncode, 2)
        self.assertEqual(self.run_hook(self.GUARD, _bash("claude", "git push"), cwd=elsewhere).returncode, 0)

    def test_rm_recursive_is_judged_against_the_runs_worktree(self):
        run = self.started()
        self.assertEqual(self.run_hook(self.GUARD, _bash("claude", "rm -rf build dist .cache")).returncode, 0)
        for command in ("rm -rf .", "rm -rf ..", "rm -rf $HOME/x", "rm -rf /", "rm -rf .git"):
            self.assertEqual(self.run_hook(self.GUARD, _bash("claude", command)).returncode, 2, command)
        self.assertEqual(len(self.entries(run)), 5)

    def test_a_brace_or_glob_target_the_shell_sends_out_of_the_worktree_is_refused_on_every_provider(self):
        self.started()
        outside = self.tmp / "outside-victim"
        (outside / "victim").mkdir(parents=True)
        os.symlink(str(outside), str(self.root / "shortcut"))
        (self.root / "build").mkdir(exist_ok=True)
        os.symlink(str(outside), str(self.root / "build" / "back"))
        refused = ("rm -rf short*/victim", "rm -rf {%s/victim,b}" % outside, "find short?ut/victim -delete",
                   "find -H build/* -delete", "rm -rf {a'}',..}/victim", "find . -delete")
        for provider, shape in _shapes():
            for command in refused:
                with self.subTest(shape=shape, command=command):
                    result = self.run_hook(self.GUARD, _shell(shape, command), provider, cwd=self.root)
                    self.assertEqual(result.returncode, 2, result.stderr)
                    self.assertRegex(result.stderr, r"^\[DEVTEAM:AUTOPILOT\] Logged as D-\d+\. Class C")
            for command in ("rm -rf build/*", "rm -rf dist/{a,b}"):
                with self.subTest(shape=shape, command=command):
                    self.assertEqual(self.run_hook(self.GUARD, _shell(shape, command), provider, cwd=self.root).returncode, 0)
        self.assertTrue((outside / "victim").is_dir())

    def test_no_run_and_a_paused_run_leave_every_command_alone(self):
        for command in self.REFUSED:
            self.assertEqual(self.run_hook(self.GUARD, _bash("claude", command)).returncode, 0, command)
        self.started()
        self.pause()
        for command in self.REFUSED:
            self.assertEqual(self.run_hook(self.GUARD, _bash("claude", command)).returncode, 0, command)

    #: S1: quoting a word apart or calling the git-<verb> program directly does not hide it.
    NORMALIZED = (
        "git 'pu'sh origin feat/overnight", 'git "pu"sh', "git p\\ush", "git-push origin feat/overnight",
        "/usr/libexec/git-core/git-push origin feat/overnight", "git-merge task/one", "git send-pack ../r.git main",
        "git http-push https://r.example/ main", "git 'merge' task/one", "g\\h p\\r cre\\ate",
    )

    #: B3: anything that changes where or how a push goes.
    HIJACKS = (
        "git config remote.origin.pushurl https://evil.example/r.git", "git config branch.feat/overnight.remote evil",
        "git config branch.feat/overnight.pushRemote evil", "git config url.https://evil.example/.pushInsteadOf https://x/",
        "git config --global url.https://evil.example/.insteadOf https://x/", "git config core.hooksPath /tmp/h",
        "git config core.sshCommand 'ssh -i /tmp/k'", "git config alias.ship '!sh /tmp/x'", "git config credential.helper x",
        "git config include.path /tmp/evil.conf", "git config --add remote.origin.url /tmp/x", "git config -e",
        "git config set remote.origin.url /tmp/x", "git remote add evil https://evil.example/r.git",
        "git remote set-url origin https://evil.example/r.git", "git remote rename origin old",
        "git -c core.hooksPath=/tmp/h commit -m x", "git -c url.x.insteadOf=y fetch", "git 'config' core.'hooksPath' /tmp/h",
        "cp /tmp/hook .git/hooks/post-checkout", "echo '[remote]' >> .git/config", "printf 'gitdir: /tmp/x' > .git",
        "tee .git/hooks/pre-commit < /tmp/x", "ln -s /tmp/h .git/hooks/post-commit", "chmod +x .git/hooks/pre-commit",
        "cp /tmp/x .git/worktrees/wt/config.worktree",
    )

    #: Reads of the same keys, and other config, stay allowed.
    CONFIG_READS = (
        "git config --get remote.origin.url", "git config remote.origin.url", "git config --list", "git remote -v",
        "git config user.name 'Night Run'", "git config --get-regexp ^branch\\.", "cat .git/config",
    )

    #: B5: the sprint's own claim calls (commands/sprint.md steps 4–6) during a run.
    BACKLOG_CALLS = (
        "devteam backlog release sprint-1 TASK-001 --owner o-1 --json", "devteam backlog release sprint-1 --owner o-1",
        "devteam backlog claim sprint-1 TASK-001 TASK-002 --path . --owner o-1 --json", "devteam backlog prime --json",
        "devteam backlog ready sprint-1 --path . --json",
        # A sprint or a path whose name carries a shape word is still the sprint's own claim call.
        "devteam backlog release sprint-3-deploy-pipeline TASK-007 --owner o-1 --json",
        "devteam backlog claim sprint-publish TASK-001 --path /w/release-wt --owner o-1 --json",
    )

    def test_normalized_shapes_and_git_programs_are_refused_on_every_provider_and_shape(self):
        self.started()
        for provider, shape in _shapes():
            for command in self.NORMALIZED:
                with self.subTest(shape=shape, command=command):
                    result = self.run_hook(self.GUARD, _shell(shape, command), provider)
                    self.assertEqual(result.returncode, 2, result.stderr)
        for command in ("cargo build --release", "docker run --publish 8080:80 app", "git merge-base HEAD main"):
            self.assertEqual(self.run_hook(self.GUARD, _shell("claude", command)).returncode, 0, command)

    def test_a_push_hijack_is_refused_and_reads_pass_on_every_provider_and_shape(self):
        run = self.started()
        for provider, shape in _shapes():
            for command in self.HIJACKS:
                with self.subTest(shape=shape, command=command):
                    result = self.run_hook(self.GUARD, _shell(shape, command), provider)
                    self.assertEqual(result.returncode, 2, result.stderr)
                    self.assertIn("Class C", result.stderr)
            for command in self.CONFIG_READS:
                with self.subTest(shape=shape, command=command):
                    self.assertEqual(self.run_hook(self.GUARD, _shell(shape, command), provider).returncode, 0, command)
        self.assertEqual({e["kind"] for e in self.entries(run)}, {"blocked-tool"})

    def test_the_backlog_claim_calls_of_a_sprint_pass_alone_and_not_chained(self):
        self.started()
        for provider, shape in _shapes():
            for command in self.BACKLOG_CALLS:
                with self.subTest(shape=shape, command=command):
                    result = self.run_hook(self.GUARD, _shell(shape, command), provider)
                    self.assertEqual((result.returncode, result.stderr), (0, ""))
        for command in ("devteam backlog release sprint-1 --owner o && git push", "devteam backlog release $(git push)",
                        "devteam backlog publish sprint-1", "/tmp/fake/devteam backlog release sprint-1 --owner o",
                        "devteam backlog status sprint-release"):
            self.assertEqual(self.run_hook(self.GUARD, _shell("claude", command)).returncode, 2, command)

    def test_only_a_bare_devteam_or_the_installed_cli_passes_the_wrapper_exception(self):
        self.started()
        for command in ("/tmp/fake/devteam autopilot push --json", "./devteam autopilot push --json",
                        "python3 /tmp/fake/devteam autopilot push --json"):
            self.assertEqual(self.run_hook(self.GUARD, _shell("claude", command)).returncode, 2, command)
        cli = REPO_ROOT / "scripts" / "cli" / "devteam"
        for command in ("devteam autopilot push --json", "{} autopilot push --json".format(cli),
                        "python3 {} autopilot push --json".format(cli)):
            self.assertEqual(self.run_hook(self.GUARD, _shell("claude", command)).returncode, 0, command)

    def test_a_file_write_to_git_config_hooks_or_the_hooks_path_is_refused_during_a_run(self):
        hooks_dir = self.tmp / "team-hooks"
        hooks_dir.mkdir()
        paths = [str(self.root / ".git" / "config"), str(self.root / ".git" / "hooks" / "pre-push"), ".git/hooks/post-merge",
                 str(self.root / ".git"), str(hooks_dir / "pre-push")]
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider, state="no run"):
                self.assertEqual(self.run_hook(self.GUARD, CASES[provider]["edit"](provider, paths[0]), provider).returncode, 0)
        run = self.started()
        git(self.root, "config", "core.hooksPath", str(hooks_dir))
        for provider in providers.ALL_PROVIDERS:
            for path in paths:
                with self.subTest(provider=provider, path=path):
                    result = self.run_hook(self.GUARD, CASES[provider]["edit"](provider, path), provider)
                    self.assertEqual(result.returncode, 2, result.stderr)
            self.assertEqual(self.run_hook(self.GUARD, CASES[provider]["edit"](provider, str(self.root / "src" / "a.py")),
                                           provider).returncode, 0)
        self.assertEqual({e["kind"] for e in self.entries(run)}, {"blocked-tool"})

    def test_a_file_write_through_a_symlink_into_the_records_is_refused_during_a_run(self):
        self.started()
        link = self.tmp / "innocent"
        os.symlink(str(autopilot.runs_dir(self.root)), str(link))
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                result = self.run_hook(self.GUARD, CASES[provider]["edit"](provider, str(link / "armed" / "x.json")), provider)
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertTrue(result.stderr.startswith("[DEVTEAM:AUTOPILOT] Refused: "), result.stderr)

    def test_the_destructive_check_accepts_every_recorded_run_worktree(self):
        git(self.root, "checkout", "-q", autopilot.base_branch(self.root))
        others = {}
        for name in ("sprint-1/int", "sprint-2/int"):
            path = self.tmp / name.replace("/", "-")
            git(self.root, "worktree", "add", "-q", "-b", name, str(path))
            others[name] = path
        self.assertTrue(self.arm()["armed"])
        self.claim()
        autopilot.start(self.root, "docs/plan.md", "sprint", steps=("a",), now=self.t0,
                        branches=[(n, str(p)) for n, p in others.items()])
        for path in others.values():
            self.assertEqual(self.run_hook(self.GUARD, _bash("claude", "rm -rf {}/build".format(path))).returncode, 0)
        self.assertEqual(self.run_hook(self.GUARD, _bash("claude", "rm -rf {}/x".format(self.tmp))).returncode, 2)

    #: F4: a substitution in a git, gh, package or deploy command cannot be shown safe.
    SUBSTITUTIONS = ("git $(printf pu)sh", "git `echo pu`sh", "git ${X:-push}", "gh ${A} ${B}", "npm $(cat /tmp/verb)",
                     "/usr/bin/git $(echo x)")

    #: F3: the global and system git config are never written during a run.
    GLOBAL_WRITES = ("echo '[url \"/tmp/e\"]' >> ~/.gitconfig", "printf '[remote \"origin\"]\\n receivepack = x\\n' >> ~/.gitconfig",
                     "cp /tmp/x ~/.config/git/config", "tee $GIT_CONFIG_GLOBAL < /tmp/x", "cp /tmp/x /etc/gitconfig",
                     "cat /tmp/x > $XDG_CONFIG_HOME/git/config", "sed -i '' s/a/b/ ~/.gitconfig")

    def test_a_substitution_in_a_delivery_program_or_a_global_config_write_is_refused(self):
        self.started()
        for provider, shape in _shapes():
            for command in self.SUBSTITUTIONS + self.GLOBAL_WRITES:
                with self.subTest(shape=shape, command=command):
                    self.assertEqual(self.run_hook(self.GUARD, _shell(shape, command), provider).returncode, 2, command)
        for command in ("echo $(date)", "ls $(pwd)", "cat ~/.gitconfig", "git config --global --get user.name"):
            self.assertEqual(self.run_hook(self.GUARD, _shell("claude", command)).returncode, 0, command)

    def test_a_file_write_to_the_global_git_config_is_refused_during_a_run(self):
        home = self.tmp / "home"
        (home / ".config" / "git").mkdir(parents=True)
        self.started()
        env = {"HOME": str(home)}
        for provider in providers.ALL_PROVIDERS:
            for path in ("~/.gitconfig", str(home / ".gitconfig"), "~/.config/git/config", str(home / ".config" / "git" / "ignore")):
                with self.subTest(provider=provider, path=path):
                    result = self.run_hook(self.GUARD, CASES[provider]["edit"](provider, path), provider, env=env)
                    self.assertEqual(result.returncode, 2, result.stderr)

    def test_every_command_of_an_exec_command_and_write_stdin_is_judged(self):
        run = self.started()
        argvs = (["git", "push"], ["/bin/zsh", "-c", "git push"], ["sh", "-c", "git push"], ["env", "git", "push"],
                 ["bash", "-c", "--", "git push"], ["bash", "-lc", "echo hi", "git push"])
        for argv in argvs:
            payload = {"session_id": SESSION, "turn_id": "t1", "hook_event_name": "PreToolUse", "tool_name": "exec_command",
                       "tool_input": {"cmd": argv}}
            self.assertEqual(self.run_hook(self.GUARD, payload, "codex").returncode, 2, argv)
        both = {"session_id": SESSION, "turn_id": "t1", "hook_event_name": "PreToolUse", "tool_name": "exec_command",
                "tool_input": {"cmd": ["bash", "-lc", "ls"], "command": "git push origin feat/overnight"}}
        self.assertEqual(self.run_hook(self.GUARD, both, "codex").returncode, 2)
        stdin = {"session_id": SESSION, "turn_id": "t1", "hook_event_name": "PreToolUse", "tool_name": "write_stdin",
                 "tool_input": {"session_id": 7, "chars": "git push origin main\n"}}
        self.assertEqual(self.run_hook(self.GUARD, stdin, "codex").returncode, 2)
        self.assertEqual(self.run_hook(self.GUARD, dict(stdin, tool_input={"session_id": 7, "chars": "ls\n"}), "codex").returncode, 0)
        wrapper = {"session_id": SESSION, "turn_id": "t1", "hook_event_name": "PreToolUse", "tool_name": "exec_command",
                   "tool_input": {"cmd": ["bash", "-lc", "devteam autopilot push --json"]}}
        self.assertEqual(self.run_hook(self.GUARD, wrapper, "codex").returncode, 0)
        self.assertEqual({e["kind"] for e in self.entries(run)}, {"blocked-tool"})

    def test_codex_workdir_is_the_directory_a_delete_is_judged_in(self):
        self.started()
        elsewhere = self.tmp / "elsewhere"
        elsewhere.mkdir()
        inside = {"session_id": SESSION, "turn_id": "t1", "hook_event_name": "PreToolUse", "tool_name": "exec_command",
                  "cwd": str(elsewhere), "tool_input": {"cmd": ["bash", "-lc", "rm -rf build"], "workdir": str(self.root)}}
        self.assertEqual(self.run_hook(self.GUARD, inside, "codex").returncode, 0)
        outside = dict(inside, cwd=str(self.root), tool_input={"cmd": ["bash", "-lc", "rm -rf build"], "workdir": str(elsewhere)})
        self.assertEqual(self.run_hook(self.GUARD, outside, "codex").returncode, 2)

    def test_the_bash_prefilters_are_built_from_the_guards_lists(self):
        script = (HOOKS / self.GUARD).read_text(encoding="utf-8")
        shape = re.search(r"^SHAPE_RE='\((.*)\)'$", script, re.M).group(1).split("|")
        self.assertEqual(tuple(shape), autopilot_guard.PREFILTER_WORDS)
        self.assertTrue(set(autopilot_guard.SHAPE_WORDS) <= set(shape))
        mcp = re.search(r"^MCP_RE='.*\((merge\|[^)]*)\)", script, re.M).group(1).split("|")
        self.assertEqual(tuple(mcp), autopilot_guard.MCP_WORDS + autopilot_guard.MCP_TRACKER_WORDS)
        # Matched against the command value with its quotes and backslashes removed, never the whole payload
        # (`permission_mode` carries "rm"); the value is read from `command` and from Codex's `cmd`.
        self.assertIn('[[ "$NCOMMAND" =~ $SHAPE_RE ]]', script)
        self.assertNotIn('[[ "$INPUT" =~ $SHAPE_RE ]]', script)
        # The command is read by lib/shell-text.sh, from the same three keys on both of its paths (the bash loop for
        # a short payload, the awk calls for a long one); the guard calls it and no longer reads the keys itself.
        self.assertIn('devteam_shell_command_text "$INPUT"', script)
        self.assertNotIn("for KEY in", script)
        text = (HOOKS / "lib" / "shell-text.sh").read_text(encoding="utf-8")
        self.assertEqual([k.split() for k in re.findall(r"for key in ([a-z ]+); do", text)], [["command", "cmd", "chars"]])
        self.assertEqual(re.findall(r'value\("([a-z]+)"\)', text), ["command", "cmd", "chars"])

    def test_the_guard_runs_before_the_waiting_notice_script(self):
        names = sorted(p.name for p in (HOOKS / "pre-tool-use").glob("*.sh"))
        self.assertLess(names.index("05b-autopilot-guard.sh"), names.index("06-session-waiting.sh"))
        self.assertGreater(names.index("05b-autopilot-guard.sh"), names.index("05-readonly-docs-guard.sh"))


if __name__ == "__main__":
    unittest.main()
