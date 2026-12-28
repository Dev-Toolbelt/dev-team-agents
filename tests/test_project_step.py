"""The built-in ``project`` step: preflight, sub-steps, token handling and the GitHub write (ADR-0073 § 4)."""

from __future__ import annotations

import base64
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

from devteam_support import StoreTestCase  # noqa: E402

from devteam import bind, project, project_step  # noqa: E402
from devteam.providers import ALL_PROVIDERS  # noqa: E402
from devteam.errors import ConflictError, DevteamError, EnvError  # noqa: E402
from devteam.integrations import github as github_module  # noqa: E402
from devteam.integrations import http  # noqa: E402

TOKEN = "ghp_SENTINEL-token-0123456789"
BASIC = base64.b64encode("x-access-token:{}".format(TOKEN).encode()).decode()
ACCOUNT = {"api_url": "https://api.github.com"}


class FakeAdapter:
    def __init__(self, login="ada", orgs=(), existing=None, has_commits=False, unreachable=False):
        self.login_name = login
        self.orgs = list(orgs)
        self.existing = existing
        self.has_commits = has_commits
        self.unreachable = unreachable
        self.created = []
        self.writes = 0

    def _down(self):
        if self.unreachable:
            raise http.FetchError("unreachable", "Cannot reach the server")

    def login(self, account, token):
        self._down()
        return self.login_name

    def organizations(self, account, token):
        self._down()
        return self.orgs

    def get_repository(self, account, token, owner, name):
        self._down()
        return self.existing

    def repository_has_commits(self, account, token, owner, name):
        self._down()
        return self.has_commits

    def create_repository(self, account, token, owner, name, private):
        self.writes += 1
        self.created.append((owner, name, private))
        return {"full_name": "{}/{}".format(owner, name)}


class FakeRunner:
    """Real git for everything local; the push is recorded and simulated."""

    def __init__(self, config=None, push_stderr=None, real_push=False):
        self.calls = []
        self.config = config
        self.push_stderr = push_stderr
        self.real_push = real_push

    @staticmethod
    def verb(argv):
        """The git arguments after the ``-c key=value`` hardening pairs."""
        rest = list(argv[1:])
        while rest[:1] == ["-c"]:
            rest = rest[2:]
        return rest

    def __call__(self, argv, cwd, env=None, timeout=120):
        self.calls.append((list(argv), dict(env or {})))
        rest = self.verb(argv)
        if self.config is not None and rest[:2] == ["config", "--get"]:
            value = self.config.get(rest[2], "")
            return SimpleNamespace(returncode=0 if value else 1, stdout=value + "\n", stderr="")
        if rest[0] == "push" and not self.real_push:
            if self.push_stderr:
                return SimpleNamespace(returncode=1, stdout="", stderr=self.push_stderr)
            branch = argv[-1].split("refs/heads/")[-1]
            return project_step._run_process(["git", "update-ref", "refs/remotes/origin/" + branch, "HEAD"], cwd)
        return project_step._run_process(argv, cwd, env=env, timeout=timeout)

    def pushes(self):
        return [call for call in self.calls if self.verb(call[0])[0] == "push"]


def make_ctx(root, repository="ada/site", provider="claude", visibility="private", mode="auto"):
    return SimpleNamespace(root=Path(root), provider=provider, repository=repository, visibility=visibility, mode=mode,
                           record=None, workflow=None, inputs={})


class ProjectStepCase(StoreTestCase):
    def bind_seam(self, root, provider, emitter, mode="auto"):
        self.bind_modes.append(mode)
        return bind.bind(root, provider_names=[provider], mode="link")

    def setUp(self):
        super().setUp()
        self.install_version("3.0.0", activate=True)
        self.adapter = FakeAdapter()
        self.runner = FakeRunner()
        self.bind_modes = []
        git_env = {"GIT_AUTHOR_NAME": "Ada", "GIT_AUTHOR_EMAIL": "ada@example.com",
                   "GIT_COMMITTER_NAME": "Ada", "GIT_COMMITTER_EMAIL": "ada@example.com"}
        patcher = mock.patch.dict("os.environ", git_env)
        patcher.start()
        self.addCleanup(patcher.stop)
        seams = mock.patch.multiple(
            project_step.SEAMS,
            runner=self.runner,
            github=lambda: (self.adapter, dict(ACCOUNT), TOKEN),
            bind=self.bind_seam,
            gitleaks=lambda: "/bin/gitleaks",
            scan=lambda binary, copies, workdir: set(),
        )
        seams.start()
        self.addCleanup(seams.stop)
        self.events = []

    def emit(self, event):
        self.events.append(event)

    def substeps(self):
        return [(e["id"], e["status"]) for e in self.events if e["event"] == "substep" and e["status"] != "running"]

    def run_step(self, ctx, stop=lambda: False):
        self.events = []
        return project_step.run(ctx, self.emit, stop)


class PreflightTest(ProjectStepCase):
    def checks(self, ctx):
        return {c["id"]: c for c in project_step.preflight_checks(ctx)}

    def test_everything_ready(self):
        self.runner.config = {"user.name": "Ada", "user.email": "ada@example.com"}
        checks = self.checks(make_ctx(self.tmp / "new"))
        self.assertEqual(sorted(checks), ["git", "git-identity", "github", "repository"])
        self.assertTrue(all(c["ok"] for c in checks.values()), checks)
        self.assertIn("created", checks["repository"]["message"])

    def test_missing_identity_names_the_two_commands(self):
        self.runner.config = {"user.name": "Ada"}
        check = self.checks(make_ctx(self.tmp))["git-identity"]
        self.assertFalse(check["ok"])
        self.assertIn("git config --global user.name", check["fix"])
        self.assertIn("git config --global user.email", check["fix"])

    def test_github_not_connected(self):
        def refuse():
            raise DevteamError("github has no token")

        with mock.patch.object(project_step.SEAMS, "github", refuse):
            checks = self.checks(make_ctx(self.tmp))
        self.assertFalse(checks["github"]["ok"])
        self.assertIn("devteam integration connect github", checks["github"]["fix"])
        self.assertFalse(checks["repository"]["ok"])

    def test_repository_with_commits_is_not_ok(self):
        self.adapter.existing = {"permissions": {"push": True}}
        self.adapter.has_commits = True
        check = self.checks(make_ctx(self.tmp))["repository"]
        self.assertFalse(check["ok"])
        self.assertIn("has commits", check["message"])

    def test_empty_repository_is_reused(self):
        self.adapter.existing = {"permissions": {"push": True}}
        check = self.checks(make_ctx(self.tmp))["repository"]
        self.assertTrue(check["ok"])
        self.assertIn("reused", check["message"])

    def test_empty_repository_without_push_access_is_not_ok(self):
        self.adapter.existing = {"permissions": {"push": False}}
        self.assertFalse(self.checks(make_ctx(self.tmp))["repository"]["ok"])

    def test_unreachable_api_says_so(self):
        self.adapter.unreachable = True
        checks = self.checks(make_ctx(self.tmp))
        self.assertFalse(checks["github"]["ok"])
        self.assertIn("could not be reached", checks["github"]["message"])
        self.assertFalse(checks["repository"]["ok"])
        self.assertIn("could not be reached", checks["repository"]["message"])

    def test_owner_must_be_the_login_or_an_organisation(self):
        self.assertFalse(self.checks(make_ctx(self.tmp, repository="stranger/site"))["repository"]["ok"])
        self.adapter.orgs = ["acme"]
        self.assertTrue(self.checks(make_ctx(self.tmp, repository="acme/site"))["repository"]["ok"])

    def test_bad_repository_name(self):
        self.assertFalse(self.checks(make_ctx(self.tmp, repository="nope"))["repository"]["ok"])

    def test_preflight_writes_nothing(self):
        target = self.tmp / "fresh"
        project_step.preflight_checks(make_ctx(target))
        self.assertFalse(target.exists())
        self.assertEqual(self.adapter.writes, 0)
        self.assertEqual([c for c in self.runner.calls if FakeRunner.verb(c[0])[0] in ("init", "add", "commit", "push", "remote")], [])


class RunTest(ProjectStepCase):
    def setUp(self):
        super().setUp()
        self.root = self.tmp / "clients" / "site"
        self.ctx = make_ctx(self.root)

    def test_the_bootstrap_commit_leaves_the_machine_path_pointers_out(self):
        pointers = [project.STATE_DIR_POINTER, project.MEMORY_DIR_POINTER, project.CORE_DIR_POINTER]

        def bind_with_unignored_pointers(root, provider, emitter, mode="auto"):
            result = self.bind_seam(root, provider, emitter, mode)
            for name in pointers:
                (Path(root) / project.PROJECT_DIR / name).write_text("/Users/someone/store\n")
            (Path(root) / ".gitignore").write_text("")
            return result

        with mock.patch.object(project_step.SEAMS, "bind", bind_with_unignored_pointers):
            self.run_step(self.ctx)
        listed = project_step._run_process(
            ["git", "ls-tree", "-r", "--name-only", "HEAD"], self.root).stdout.splitlines()
        for name in pointers:
            self.assertNotIn("{}/{}".format(project.PROJECT_DIR, name), listed)
        self.assertIn("{}/project.json".format(project.PROJECT_DIR), listed)

    def test_first_run_streams_every_substep(self):
        self.run_step(self.ctx)
        self.assertEqual(self.substeps(), [
            ("folder", "done"), ("git", "done"), ("bind", "done"), ("configure", "skipped"),
            ("health-check", "done"), ("repository", "done"), ("commit", "done"), ("push", "done"),
        ])
        starts = [e["id"] for e in self.events if e["event"] == "substep" and e["status"] == "running"]
        self.assertEqual(starts, [s for s, _ in self.substeps()])
        self.assertEqual(self.adapter.created, [("ada", "site", True)])
        log = project_step._run_process(["git", "log", "--format=%s%n%b"], self.root).stdout
        self.assertIn("chore: bootstrap project with dev-team-agents", log)
        self.assertNotIn("Claude", log)
        remote = project_step._run_process(["git", "remote", "get-url", "origin"], self.root).stdout.strip()
        self.assertEqual(remote, "https://github.com/ada/site.git")

    def test_public_visibility_is_passed_on(self):
        self.run_step(make_ctx(self.root, visibility="public"))
        self.assertEqual(self.adapter.created, [("ada", "site", False)])

    def test_rerun_skips_everything_that_is_done(self):
        self.run_step(self.ctx)
        self.adapter.created.clear()
        self.run_step(self.ctx)
        self.assertEqual(self.substeps(), [
            ("folder", "skipped"), ("git", "skipped"), ("bind", "skipped"), ("configure", "skipped"),
            ("health-check", "done"), ("repository", "skipped"), ("commit", "skipped"), ("push", "skipped"),
        ])
        self.assertEqual(self.adapter.created, [])
        self.assertEqual(len(self.runner.pushes()), 1)

    def test_an_empty_existing_repository_is_reused_not_created(self):
        self.adapter.existing = {"permissions": {"push": True}}
        self.run_step(self.ctx)
        self.assertEqual(self.adapter.created, [])
        self.assertIn(("repository", "done"), self.substeps())

    def test_origin_pointing_elsewhere_fails_the_repository_substep(self):
        self.root.mkdir(parents=True)
        project_step._run_process(["git", "init"], self.root)
        project_step._run_process(["git", "remote", "add", "origin", "https://github.com/other/thing.git"], self.root)
        with self.assertRaises(ConflictError) as raised:
            self.run_step(self.ctx)
        self.assertIn("somewhere else", raised.exception.message)
        self.assertEqual(self.substeps()[-1], ("repository", "failed"))
        self.assertEqual(self.adapter.created, [])

    def test_folder_that_is_a_file_is_refused(self):
        self.root.parent.mkdir(parents=True)
        self.root.write_text("x")
        with self.assertRaises(DevteamError):
            self.run_step(self.ctx)
        self.assertEqual(self.substeps(), [("folder", "failed")])

    def test_should_stop_ends_the_run_between_substeps(self):
        flags = iter([False, False, True])
        self.run_step(self.ctx, stop=lambda: next(flags, True))
        self.assertEqual([s for s, _ in self.substeps()], ["folder", "git"])

    def test_an_existing_repository_with_commits_fails(self):
        self.adapter.existing = {"permissions": {"push": True}}
        self.adapter.has_commits = True
        with self.assertRaises(ConflictError):
            self.run_step(self.ctx)

    def test_health_check_failures_fail_the_step_and_warnings_do_not(self):
        fail = {"level": "fail", "category": "links", "message": "broken"}
        warn = {"level": "warn", "category": "tools", "message": "slow"}
        with mock.patch.object(project_step.doctor, "check_project", return_value=([warn], [{"action": "repointed"}])), \
                mock.patch.object(project_step.doctor, "check_credentials_local", return_value=([], [], None)):
            self.run_step(self.ctx)
        findings = [(e["finding"]["category"], e["fixed"]) for e in self.events if e["event"] == "finding"]
        self.assertEqual(findings, [("repair", True), ("tools", False)])
        self.root_ = self.tmp / "other"
        with mock.patch.object(project_step.doctor, "check_project", return_value=([fail], [])), \
                mock.patch.object(project_step.doctor, "check_credentials_local", return_value=([], [], None)):
            with self.assertRaises(DevteamError) as raised:
                self.run_step(make_ctx(self.root_))
        self.assertIn("links", raised.exception.message)


SETUP = {"routing": {
    "PROJECT_TYPE": "new", "TESTS_REQUIRED": "no", "CICD_PLATFORM": "github-actions",
    "BACKLOG_LOCATION": "local", "CLOUD_PROVIDER": "none", "ISSUE_TRACKER": "none",
    "INACTIVE_AGENTS": "mobile-developer"}}


#: Per provider: the instruction file the configure sub-step writes and the blocks it holds.
#: One entry per provider in `ALL_PROVIDERS`; the guard test fails when a provider has no case.
CONFIGURE_EXPECTED = {
    "claude": ("CLAUDE.md", ("routing", "pre-compact-auto-summary", "commit-rule")),
    "opencode": ("AGENTS.md", ("routing", "pre-compact-auto-summary")),
    "codex": ("AGENTS.md", ("routing", "pre-compact-auto-summary")),
}
#: Per provider, the name its bind manifest holds: one case for each of `ALL_PROVIDERS`.
CONFIGURE_PROVIDER = {"claude": "claude", "opencode": "opencode", "codex": "codex"}
BLOCK_MARKERS = {"pre-compact-auto-summary": "dev-team-agents: pre-compact-auto-summary",
                 "commit-rule": "dev-team-agents: commit-rule"}


class ConfigureSubstepTest(ProjectStepCase):
    def setUp(self):
        super().setUp()
        self.root = self.tmp / "clients" / "site"
        self.ctx = make_ctx(self.root)
        self.ctx.workflow = {"setup": SETUP}

    def messages(self, sid):
        return [e["message"] for e in self.events
                if e["event"] == "substep" and e["id"] == sid and e["status"] != "running"]

    def test_configure_writes_the_files_and_reports_done_then_skipped(self):
        self.run_step(self.ctx)
        self.assertIn(("configure", "done"), self.substeps())
        self.assertIn("CLAUDE.md", self.messages("configure")[0])
        self.assertIn("dev-team-agents: commit-rule", (self.root / "CLAUDE.md").read_text())
        self.run_step(self.ctx)
        self.assertIn(("configure", "skipped"), self.substeps())

    def test_every_provider_has_a_configure_expectation(self):
        self.assertEqual(set(CONFIGURE_EXPECTED), set(ALL_PROVIDERS))

    def test_configure_writes_each_providers_file_with_its_blocks(self):
        # The bind manifest is the fixture: binding codex and opencode needs their installers,
        # and this test is about what configure writes for a provider list, not about the bind.
        for provider in ALL_PROVIDERS:
            with self.subTest(provider=provider):
                self.assertIn(provider, CONFIGURE_EXPECTED)
                filename, blocks = CONFIGURE_EXPECTED[provider]
                root = self.tmp / "configure-{}".format(provider)
                self.events.clear()
                ctx = make_ctx(root)
                ctx.workflow = {"setup": SETUP}
                with mock.patch.object(project_step.bind_module, "read_manifest",
                                       return_value={"providers": [provider]}):
                    self.run_step(ctx)
                text = (root / filename).read_text()
                self.assertIn("INACTIVE_AGENTS", text)
                for name, marker in BLOCK_MARKERS.items():
                    if name in blocks:
                        self.assertIn(marker, text)
                    else:
                        self.assertNotIn(marker, text)

    def test_a_workflow_without_setup_skips_configure(self):
        self.ctx.workflow = {}
        self.run_step(self.ctx)
        self.assertIn(("configure", "skipped"), self.substeps())
        self.assertFalse((self.root / "CLAUDE.md").exists())

    def test_configure_keeps_the_layout_when_site_would_lose_files(self):  # ADR-0122
        files = ("design/brand-guide.md", "design/brand-guide-v1.md", "design/og-image/og-tags.html",
                 "design/kit-logomarca/logo.svg", "design/kit-logomarca-v1/logo.svg",
                 "design/layout-proposals.md", "design/layouts/index.html", "design/layout-directions.json",
                 "design/layout-approval-v1.json")
        for provider in ALL_PROVIDERS:
            for index, name in enumerate(files):
                with self.subTest(provider=provider, file=name):
                    root = self.tmp / "kept-{}-{}".format(provider, index)
                    self.assertIsNone(self.configure_docs_layout(
                        root, CONFIGURE_PROVIDER[provider], existing="docs/" + name))
                    self.assertIn("Kept the current docs layout: docs/design/", self.status[1])
            with self.subTest(provider=provider, file="a path both layouts share"):
                root = self.tmp / "shared-{}".format(provider)
                self.assertEqual(self.configure_docs_layout(
                    root, CONFIGURE_PROVIDER[provider], existing="docs/design/design-system.md"), "site")

    def configure_docs_layout(self, root, provider, commits=False, recorded=None, existing=None):
        """Run ``configure`` alone for a workflow that declares ``site``; returns project.json's layout."""
        root.mkdir(parents=True)
        subprocess.run(["git", "init", "-q"], cwd=str(root), check=True)
        if commits:
            subprocess.run(["git", "commit", "-q", "--allow-empty", "-m", "c"], cwd=str(root), check=True)
        project.ensure(root)
        if existing:
            (root / existing).parent.mkdir(parents=True, exist_ok=True)
            (root / existing).write_text("x", encoding="utf-8")
        if recorded:
            project.set_docs_layout(root, recorded)
        before = project.load(root)
        ctx = make_ctx(root)
        ctx.workflow = {"setup": dict(SETUP, docs_layout="site")}
        with mock.patch.object(project_step.bind_module, "read_manifest", return_value={"providers": [provider]}):
            self.status = project_step._step_configure(ctx, self.emit)
        after = project.load(root)
        self.assertEqual({k: v for k, v in after.items() if k != "docs_layout"},
                         {k: v for k, v in before.items() if k != "docs_layout"})
        return after.get("docs_layout")

    def test_configure_records_the_docs_layout_of_a_new_project_only(self):  # ADR-0122
        cases = {"new": ({}, "site"),
                 "has-commits": ({"commits": True}, None),
                 "recorded": ({"recorded": "gated"}, "gated"),
                 "recorded-default": ({"recorded": "development"}, "development")}
        for provider in ALL_PROVIDERS:
            for name, (kwargs, expected) in cases.items():
                with self.subTest(provider=provider, case=name):
                    root = self.tmp / "layout-{}-{}".format(provider, name)
                    self.assertEqual(self.configure_docs_layout(root, CONFIGURE_PROVIDER[provider], **kwargs), expected)
                    self.assertEqual("site docs layout" in self.status[1], name == "new")

    def test_each_problem_is_a_warn_activity(self):
        problems = [{"path": "CLAUDE.md", "error": "is a symbolic link out of the project"},
                    {"path": "AGENTS.md", "error": "cannot be read"}]
        result = {"written": [], "skipped": [], "problems": problems}
        with mock.patch.object(project_step.instruction_setup, "configure", return_value=result):
            self.run_step(self.ctx)
        warns = [e["message"] for e in self.events if e["event"] == "activity" and e.get("level") == "warn"]
        self.assertEqual(len(warns), 2)
        self.assertIn("CLAUDE.md", warns[0])
        self.assertIn("AGENTS.md", warns[1])
        self.assertIn(("configure", "skipped"), self.substeps())
        message = self.messages("configure")[0]
        self.assertIn("2 problems", message)
        self.assertNotIn("already have", message)

    def test_the_bootstrap_commit_includes_the_instruction_files(self):
        self.run_step(self.ctx)
        listed = project_step._run_process(
            ["git", "ls-tree", "-r", "--name-only", "HEAD"], self.root).stdout.splitlines()
        self.assertIn("CLAUDE.md", listed)

    def test_the_health_check_stamps_last_health_check(self):
        with mock.patch.object(project_step.doctor, "record_health_check") as stamp:
            self.run_step(self.ctx)
        stamp.assert_called_once_with(self.root)

    def test_the_stamp_is_written_even_when_the_check_fails(self):
        fail = {"level": "fail", "category": "links", "message": "broken"}
        with mock.patch.object(project_step.doctor, "check_project", return_value=([fail], [])), \
                mock.patch.object(project_step.doctor, "check_credentials_local", return_value=([], [], None)), \
                mock.patch.object(project_step.doctor, "record_health_check") as stamp:
            with self.assertRaises(DevteamError):
                self.run_step(self.ctx)
        stamp.assert_called_once()


class TokenHandlingTest(ProjectStepCase):
    def setUp(self):
        super().setUp()
        self.root = self.tmp / "site"
        self.ctx = make_ctx(self.root)

    def test_token_reaches_only_the_push_environment(self):
        self.run_step(self.ctx)
        for argv, _env in self.runner.calls:
            joined = " ".join(argv)
            self.assertNotIn(TOKEN, joined)
            self.assertNotIn(BASIC, joined)
        (argv, env), = self.runner.pushes()
        self.assertEqual(FakeRunner.verb(argv), ["push", "--no-verify", "-u", "origin", argv[-1]])
        self.assertIn("core.hooksPath=" + os.devnull, argv)
        self.assertIn("credential.helper=", argv)
        self.assertIn("core.fsmonitor=false", argv)
        self.assertEqual(env["GIT_CONFIG_COUNT"], "1")
        self.assertEqual(env["GIT_CONFIG_KEY_0"], "http.https://github.com/.extraheader")
        self.assertEqual(env["GIT_CONFIG_VALUE_0"], "Authorization: Basic " + BASIC)
        self.assertEqual(env["GIT_TERMINAL_PROMPT"], "0")
        others = [env for argv, env in self.runner.calls if FakeRunner.verb(argv)[0] != "push"]
        self.assertTrue(all("GIT_CONFIG_VALUE_0" not in env for env in others))
        self.assertTrue(all(TOKEN not in " ".join(env.values()) for env in others))
        self.assertNotIn(TOKEN, (self.root / ".git" / "config").read_text())
        self.assertNotIn(BASIC, (self.root / ".git" / "config").read_text())
        blob = json.dumps(self.events)
        self.assertNotIn(TOKEN, blob)
        self.assertNotIn(BASIC, blob)

    def test_a_failed_push_message_is_scrubbed(self):
        self.runner.push_stderr = (
            "fatal: unable to access 'https://x-access-token:{}@github.com/ada/site.git/': "
            "Authorization: Basic {} denied {}".format(TOKEN, BASIC, TOKEN)
        )
        with self.assertRaises(DevteamError) as raised:
            self.run_step(self.ctx)
        shown = raised.exception.message + " " + str(raised.exception.hint) + json.dumps(self.events)
        self.assertNotIn(TOKEN, shown)
        self.assertNotIn(BASIC, shown)
        self.assertEqual(self.substeps()[-1], ("push", "failed"))


class CommitPathsTest(ProjectStepCase):
    def setUp(self):
        super().setUp()
        self.root = self.tmp / "site"
        self.ctx = make_ctx(self.root)
        self.run_step(self.ctx)
        self.pushes_before = len(self.runner.pushes())

    def test_commits_and_pushes_exactly_the_given_paths(self):
        (self.root / "docs").mkdir()
        (self.root / "docs" / "brand.md").write_text("brand\n")
        (self.root / "other.txt").write_text("not mine\n")
        events = []
        result = project_step.commit_paths(self.ctx, ["docs/brand.md"], "docs: add the brand guide", events.append)
        self.assertEqual(result, {"committed": True, "pushed": True, "skipped": [], "error": None})
        self.assertEqual(len(self.runner.pushes()), self.pushes_before + 1)
        files = project_step._run_process(["git", "show", "--name-only", "--format=%s", "HEAD"], self.root).stdout
        self.assertIn("docs: add the brand guide", files)
        self.assertIn("docs/brand.md", files)
        self.assertNotIn("other.txt", files)
        status = project_step._run_process(["git", "status", "--porcelain"], self.root).stdout
        self.assertIn("other.txt", status)

    def test_a_path_outside_the_project_is_refused(self):
        outside = self.tmp / "elsewhere.txt"
        outside.write_text("x")
        for bad in ("../elsewhere.txt", str(outside)):
            with self.assertRaises(ConflictError):
                project_step.commit_paths(self.ctx, [bad], "docs: x", lambda e: None)

    def test_a_symlinked_directory_cannot_relocate_the_commit(self):
        outside = self.tmp / "outside"
        outside.mkdir()
        (outside / "a.txt").write_text("x")
        (self.root / "linked").symlink_to(outside, target_is_directory=True)
        with self.assertRaises(ConflictError):
            project_step.commit_paths(self.ctx, ["linked/a.txt"], "docs: x", lambda e: None)

    def test_an_ignored_path_is_skipped_with_a_warning(self):
        (self.root / ".gitignore").write_text("secret.txt\n", encoding="utf-8")
        (self.root / "secret.txt").write_text("x")
        events = []
        result = project_step.commit_paths(self.ctx, ["secret.txt"], "docs: x", events.append)
        self.assertEqual((result["committed"], result["pushed"], result["skipped"]), (False, False, ["secret.txt"]))
        self.assertEqual([(e["event"], e["level"]) for e in events], [("activity", "warn")])
        self.assertEqual(len(self.runner.pushes()), self.pushes_before)

    def test_nothing_changed_commits_nothing(self):
        result = project_step.commit_paths(self.ctx, [".gitignore"], "docs: x", lambda e: None)
        self.assertEqual((result["committed"], result["pushed"]), (False, False))

    def commit(self, paths, **filters):
        events = []
        result = project_step.commit_paths(self.ctx, paths, "docs: x", events.append, **filters)
        return result, events

    def committed_files(self):
        out = project_step._run_process(["git", "show", "--name-only", "--format=", "HEAD"], self.root).stdout
        return out.split()

    def test_only_what_the_step_wrote_is_committed_and_counted(self):
        docs = self.root / "docs"
        docs.mkdir()
        (docs / "old.md").write_text("old\n")
        self.commit(["docs"])
        (docs / "hand.md").write_text("mine\n")
        before = project_step.file_digests(self.root, ["docs"])
        (docs / "new.md").write_text("new\n")
        (docs / "later.md").write_text("step\n")
        only = {rel: digest for rel, digest in project_step.file_digests(self.root, ["docs"]).items()
                if before.get(rel) != digest}
        (docs / "later.md").write_text("edited\n")

        result, events = self.commit(["docs"], only=only, max_files=1)

        self.assertEqual(self.committed_files(), ["docs/new.md"])
        self.assertIsNone(result["error"])
        self.assertEqual(result["left_out"], ["docs/hand.md", "docs/later.md"], "old.md is unchanged, not left out")
        self.assertEqual(len([e for e in events if "not written by this step" in e["message"]]), 2)

    def test_a_directory_is_walked_and_a_symlink_inside_is_skipped(self):
        (self.root / "docs").mkdir()
        (self.root / "docs" / "a.md").write_text("a\n")
        (self.root / "docs" / "link.md").symlink_to(self.root / "docs" / "a.md")
        result, events = self.commit(["docs"])
        self.assertEqual(self.committed_files(), ["docs/a.md"])
        self.assertEqual(result["skipped"], ["docs/link.md"])
        self.assertEqual([e["level"] for e in events if "link.md" in e["message"]], ["warn"])
        self.assertNotIn(str(self.root), json.dumps(events))

    def test_allow_extensions(self):
        (self.root / "a.png").write_bytes(b"\x89PNG\r\n\x1a\npng")
        (self.root / "b.exe").write_bytes(b"exe")
        (self.root / "c").write_bytes(b"none")
        result, _ = self.commit(["a.png", "b.exe", "c"], allow_extensions=["png", "svg"])
        self.assertEqual(self.committed_files(), ["a.png"])
        self.assertEqual(sorted(result["skipped"]), ["b.exe", "c"])

    def test_max_file_bytes(self):
        (self.root / "small.md").write_text("x")
        (self.root / "big.md").write_text("x" * 50)
        result, _ = self.commit(["small.md", "big.md"], max_file_bytes=10)
        self.assertEqual(self.committed_files(), ["small.md"])
        self.assertEqual(result["skipped"], ["big.md"])

    def test_forbid_copies_of_a_directory(self):
        (self.root / "client-inputs").mkdir()
        (self.root / "client-inputs" / "brief.pdf").write_bytes(b"secret brief")
        (self.root / "copy.pdf").write_bytes(b"secret brief")
        (self.root / "fresh.md").write_text("new\n")
        result, _ = self.commit(["copy.pdf", "fresh.md"], forbid_copies_of="client-inputs")
        self.assertEqual(self.committed_files(), ["fresh.md"])
        self.assertEqual(result["skipped"], ["copy.pdf"])

    def test_forbid_copies_of_outside_the_project_is_refused(self):
        with self.assertRaises(ConflictError):
            self.commit(["x"], forbid_copies_of="../elsewhere")

    def test_gitleaks_flagged_files_are_skipped(self):
        (self.root / "ok.md").write_text("fine\n")
        (self.root / "leak.md").write_text("key\n")
        scanned = []
        with mock.patch.object(project_step.SEAMS, "scan", lambda binary, copies, workdir: scanned.extend(c.name for c in copies) or
                               {c for c in copies if c.name == "leak.md"}):
            result, _ = self.commit(["ok.md", "leak.md"])
        self.assertEqual(sorted(scanned), ["leak.md", "ok.md"])
        self.assertEqual(self.committed_files(), ["ok.md"])
        self.assertEqual(result["skipped"], ["leak.md"])

    def test_a_missing_gitleaks_commits_and_pushes_nothing(self):
        (self.root / "ok.md").write_text("fine\n")
        pushes = len(self.runner.pushes())
        with mock.patch.object(project_step.SEAMS, "gitleaks", lambda: None):
            result, events = self.commit(["ok.md"])
        self.assertEqual((result["committed"], result["pushed"]), (False, False))
        self.assertEqual(result["error"], "the secret scanner is not installed; run `devteam tools install`")
        self.assertEqual([(e["event"], e["level"]) for e in events], [("activity", "warn")])
        self.assertEqual(len(self.runner.pushes()), pushes)
        status = project_step._run_process(["git", "status", "--porcelain"], self.root).stdout
        self.assertIn("?? ok.md", status)

    def test_a_crashing_scanner_skips_the_file(self):
        with mock.patch.object(project_step.SEAMS, "scan", project_step._scan_copies), \
                mock.patch.object(project_step, "_run_scan", lambda argv, cwd, timeout: (2, "")):
            (self.root / "ok.md").write_text("fine\n")
            result, events = self.commit(["ok.md"])
        self.assertEqual((result["committed"], result["skipped"]), (False, ["ok.md"]))
        self.assertEqual(result["error"], "the secret scan could not complete, so these files were not checked for "
                                          "secrets; repair the scanner with `devteam tools install` and check them "
                                          "before committing them by hand.")
        messages = [e["message"] for e in events]
        self.assertIn("ok.md could not be secret-scanned (the scan did not complete), not committed", messages)

    def test_the_scan_runs_from_a_neutral_directory_with_fixed_flags(self):
        calls = []

        def fake(argv, cwd, timeout):
            calls.append((argv, cwd))
            return 0, "[]"

        workdir = project_step._scan_workdir(self.root)
        self.assertFalse(str(workdir).startswith(str(self.root)))
        self.assertEqual((workdir / "gitleaks.toml").read_text(), "[extend]\nuseDefault = true\n")
        with mock.patch.object(project_step.SEAMS, "scan", project_step._scan_copies), \
                mock.patch.object(project_step, "_run_scan", fake):
            _, flagged, _ = project_step._flagged_bytes(
                "/bin/gitleaks", self.batch(), [("a.md", b"a"), ("b.md", b"b"), ("a.md", b"c")], workdir)
        self.assertEqual((len(calls), flagged), (1, set()))
        (argv, cwd), = calls
        self.assertEqual(cwd, workdir)
        for flag in ("--config", "--gitleaks-ignore-path", "--ignore-gitleaks-allow"):
            self.assertIn(flag, argv)
        self.assertEqual(argv[argv.index("--config") + 1], str(workdir / "gitleaks.toml"))
        self.assertEqual(argv[argv.index("--gitleaks-ignore-path") + 1], str(workdir / "ignore"))

    @unittest.skipUnless(project_step._find_gitleaks(), "gitleaks is not installed")
    def test_a_planted_ignore_file_config_or_allow_comment_does_not_rescue_a_real_secret(self):
        secret = "AKIA" + "QYLPMN5HHHFPZAM2"
        binary = project_step._find_gitleaks()
        workdir = project_step._scan_workdir(self.root)
        (self.root / "ok.md").write_text("nothing here\n")
        (self.root / "leak.md").write_text("aws_access_key_id = {}\n".format(secret))

        def flagged(*names):
            items = [(name, (self.root / name).read_bytes()) for name in names]
            return project_step._flagged_bytes(binary, self.batch(), items, workdir)[1]

        with mock.patch.object(project_step.SEAMS, "scan", project_step._scan_copies):
            self.assertEqual(flagged("ok.md", "leak.md", "ok.md", "leak.md"), {1, 3})
        (self.root / ".gitleaksignore").write_text("leak.md:aws-access-token:1\n")
        (self.root / ".gitleaks.toml").write_text("[allowlist]\npaths = [\"leak.md\"]\n")
        (self.root / "leak.md").write_text("aws_access_key_id = {} # gitleaks:allow\n".format(secret))
        with mock.patch.object(project_step.SEAMS, "scan", project_step._scan_copies):
            self.assertEqual(flagged("leak.md", "ok.md"), {0})
        with mock.patch.object(project_step.SEAMS, "gitleaks", lambda: binary), \
                mock.patch.object(project_step.SEAMS, "scan", project_step._scan_copies):
            result, _ = self.commit(["leak.md", "ok.md"])
        self.assertEqual(result["skipped"], ["leak.md"])
        self.assertEqual(self.committed_files(), ["ok.md"])

    def batch(self):
        return Path(tempfile.mkdtemp(prefix="batch-", dir=str(self.tmp)))

    def scan_with(self, returncode, report, names=("a.md", "a.md")):
        """``_flagged_bytes`` with a gitleaks that answers ``report(folder)`` and ``returncode``."""
        def fake(argv, cwd, timeout):
            out = report(Path(argv[2]))
            return returncode, out if isinstance(out, str) else json.dumps(out)

        items = [(name, str(index).encode()) for index, name in enumerate(names)]
        with mock.patch.object(project_step, "_run_scan", fake), \
                mock.patch.object(project_step.SEAMS, "scan", project_step._scan_copies):
            return project_step._flagged_bytes("/bin/gitleaks", self.batch(), items, self.root)[1]

    def test_a_finding_flags_only_its_own_copy_whatever_the_separators(self):
        for separator in ("/", "\\"):
            with self.subTest(separator=separator):
                report = lambda folder: [{"File": separator.join(["C:", "x", folder.name, "1", "a.md"])}]  # noqa: E731
                self.assertEqual(self.scan_with(3, report), {1})

    def test_an_answer_that_cannot_be_mapped_is_an_incomplete_scan(self):
        cases = {
            "crash": (1, lambda folder: []),
            "timeout": (124, lambda folder: ""),
            "no report": (0, lambda folder: ""),
            "not json": (3, lambda folder: "leaks found"),
            "not a list": (3, lambda folder: {"File": "x"}),
            "leaks without a finding": (3, lambda folder: []),
            "findings with a clean exit": (0, lambda folder: [{"File": "{}/0/a.md".format(folder)}]),
            "no file": (3, lambda folder: [{"RuleID": "r"}]),
            "unknown copy": (3, lambda folder: [{"File": "{}/7/a.md".format(folder)}]),
            "another name": (3, lambda folder: [{"File": "{}/0/A.md".format(folder)}]),
            "another folder": (3, lambda folder: [{"File": "/elsewhere/0/a.md"}]),
        }
        for label, (code, report) in cases.items():
            with self.subTest(label):
                with self.assertRaises(project_step.ScanIncomplete):
                    self.scan_with(code, report)

    def test_a_copy_that_vanishes_or_changes_during_the_scan_is_an_incomplete_scan(self):
        for label, spoil in (("vanished", lambda copy: copy.unlink()),
                             ("changed", lambda copy: copy.write_bytes(b"other"))):
            def scan(binary, copies, workdir, spoil=spoil):
                spoil(copies[0])
                return set()

            with self.subTest(label), mock.patch.object(project_step.SEAMS, "scan", scan):
                with self.assertRaises(project_step.ScanIncomplete):
                    project_step._flagged_bytes(
                        "/bin/gitleaks", self.batch(), [("a.md", b"a"), ("b.md", b"b")], self.root)

    def test_a_name_that_is_not_unicode_holds_back_only_that_file(self):
        items = [("a.md", b"a"), ("bad\udcff.md", b"b"), ("c.md", b"c")]
        seen = []
        with mock.patch.object(project_step.SEAMS, "scan",
                               lambda binary, copies, workdir: seen.extend(c.name for c in copies) or set()):
            _, flagged, unnamed = project_step._flagged_bytes("/bin/gitleaks", self.batch(), items, self.root)
        self.assertEqual((seen, flagged, unnamed), (["a.md", "c.md"], set(), {1}))

    def test_a_scanner_past_its_deadline_is_ended_and_gives_no_verdict(self):
        started = time.monotonic()
        answer = project_step._run_scan([sys.executable, "-c", "import time; time.sleep(60)"], self.tmp, 1)
        self.assertEqual(answer, (None, ""))
        self.assertLess(time.monotonic() - started, 30)

    def test_only_stale_copy_folders_of_a_killed_run_are_swept(self):
        workdir = project_step._scan_workdir(self.root)
        old = time.time() - project_step.STALE_AFTER - 60
        stale, fresh, other = (workdir / n for n in ("snapshot-abcd1234", "snapshot-zzzz9999", "snapshot-keep"))
        for folder in (stale, fresh, other):
            (folder / "batch-x" / "0").mkdir(parents=True)
            (folder / "batch-x" / "0" / "client.md").write_text("data")
        outside = self.tmp / "outside"
        outside.mkdir()
        (outside / "keep.md").write_text("mine")
        try:
            os.symlink(str(outside), str(stale / "link"), target_is_directory=True)
            linked = True
        except (OSError, NotImplementedError):
            linked = False
        for folder in (stale, other):
            os.utime(str(folder), (old, old))
        project_step._sweep_snapshots(workdir)
        self.assertTrue(fresh.exists() and other.exists())
        self.assertFalse((stale / "batch-x").exists())
        self.assertEqual((outside / "keep.md").read_text(), "mine")
        self.assertEqual(stale.exists(), linked)  # a link is left where it is, and so is its folder

    def test_a_junction_is_not_a_plain_entry(self):
        junction = SimpleNamespace(st_mode=0o040000, st_file_attributes=0x400)
        self.assertFalse(project_step.is_plain(junction))
        self.assertTrue(project_step.is_plain(SimpleNamespace(st_mode=0o040000)))

    def test_the_commit_holds_the_bytes_that_were_scanned(self):
        (self.root / "logo.md").write_bytes(b"scanned\n")

        def swap_after_scan(binary, copies, workdir):
            (self.root / "logo.md").write_bytes(b"swapped after the scan\n")
            return set()

        with mock.patch.object(project_step.SEAMS, "scan", swap_after_scan):
            result, _ = self.commit(["logo.md"])
        self.assertTrue(result["committed"])
        shown = project_step._run_process(["git", "show", "HEAD:logo.md"], self.root).stdout
        self.assertEqual(shown, "scanned\n")

    def test_the_scan_copy_is_outside_the_project_and_removed(self):
        (self.root / "note.md").write_text("hi\n")
        seen = []
        with mock.patch.object(project_step.SEAMS, "scan",
                               lambda binary, copies, workdir: seen.extend(copies) or set()):
            self.commit(["note.md"])
        self.assertEqual(len(seen), 1)
        self.assertNotIn(self.root.resolve(), seen[0].resolve().parents)
        self.assertFalse(seen[0].exists())

    def test_a_hard_linked_file_is_skipped(self):
        outside = self.tmp / "outside.md"
        outside.write_text("from elsewhere\n")
        try:
            os.link(str(outside), str(self.root / "linked.md"))
        except OSError:
            self.skipTest("hard links are not available here")
        result, _ = self.commit(["linked.md"])
        self.assertEqual((result["committed"], result["skipped"]), (False, ["linked.md"]))

    def test_an_svg_that_is_not_a_plain_drawing_is_skipped(self):
        svg = '<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink">{}</svg>'
        hostile = {
            "script.svg": svg.format("<script>fetch('//x')</script>"),
            "handler.svg": svg.format('<rect onload="x()"/>'),
            "foreign.svg": svg.format("<foreignObject><p>x</p></foreignObject>"),
            "remote.svg": svg.format('<image href="https://example.com/a.png"/>'),
            "xlink.svg": svg.format('<use xlink:href="other.svg#a"/>'),
            "css.svg": svg.format("<style>@import url(https://example.com/a.css);</style>"),
            "fill.svg": svg.format('<rect fill="url(https://example.com/a.svg#g)"/>'),
            "doctype.svg": '<!DOCTYPE svg [<!ENTITY a "b">]>' + svg.format("<rect/>"),
            "broken.svg": "<svg><rect></svg>",
            "notsvg.svg": "<html/>",
        }
        plain = svg.format('<defs><linearGradient id="g"/></defs><path d="M0 0h1" fill="url(#g)"/><use href="#g"/>')
        for name, text in hostile.items():
            (self.root / name).write_text(text)
        (self.root / "plain.svg").write_text(plain)
        result, _ = self.commit(sorted(hostile) + ["plain.svg"], allow_extensions=["svg"])
        self.assertEqual(sorted(result["skipped"]), sorted(hostile))
        self.assertEqual(self.committed_files(), ["plain.svg"])

    def test_the_svg_check_is_an_allow_list_that_html_parsing_tricks_do_not_pass(self):
        svg = '<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink">{}</svg>'
        refused = {
            "an html element": svg.format('<div xmlns="http://www.w3.org/1999/xhtml">x</div>'),
            "a comment in a style": svg.format('<style><!--</style><img src="#" onerror="alert(1)">--></style>'),
            "a cdata section": svg.format('<style><![CDATA[</style><img src=x onerror=alert(1)>]]></style>'),
            "formaction": svg.format('<rect formaction="javascript:alert(1)"/>'),
            "srcset": svg.format('<rect srcset="https://example.com/a.png 1x"/>'),
            "a css escape": svg.format('<rect style="fill:\\75 rl(https://example.com/a.svg#g)"/>'),
            "an embedded image": svg.format('<image href="data:image/png;base64,AAAA"/>'),
            "a filter": svg.format('<filter id="f"/>'),
            "a processing instruction": svg.format('<?php echo 1 ?><rect/>'),
            "an unknown namespace attribute": svg.format('<rect xmlns:ev="http://www.w3.org/2001/xml-events" ev:event="x"/>'),
        }
        for what, text in refused.items():
            with self.subTest(what=what):
                self.assertIsNotNone(project_step.svg_problem(text.encode("utf-8")))
        utf16 = ('<?xml version="1.0" encoding="UTF-16"?><!DOCTYPE svg [<!ENTITY a "b">]>' + svg.format("<rect/>")).encode("utf-16")
        self.assertIsNotNone(project_step.svg_problem(utf16))
        plain = (
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            + svg.replace("<svg ", '<svg viewBox="0 0 10 10" xml:space="preserve" ').format(
                '<title>Acme</title><defs><linearGradient id="g" gradientUnits="userSpaceOnUse">'
                '<stop offset="0" stop-color="#fff"/></linearGradient><clipPath id="c"><rect width="1" height="1"/></clipPath></defs>'
                '<style>.a{fill:#123456}</style><g class="a" clip-path="url(#c)" data-name="mark">'
                '<path d="M0 0h1v1z" fill="url(#g)" fill-rule="evenodd"/><use xlink:href="#g" href="#g"/></g>'
            )
        )
        self.assertIsNone(project_step.svg_problem(plain.encode("utf-8")))

    def test_meta_tags_html_is_committed_only_when_it_is_plain_og_and_twitter_meta_lines(self):
        good = (
            '<meta property="og:title" content="Acme">\n'
            '<meta property="og:image" content="https://acme.test/og.png" />\n'
            '<meta name="twitter:image" content="https://acme.test/og.png">\n'
        )
        hostile = {
            "script.html": good + '<script>alert(1)</script>\n',
            "comment.html": good + '<!-- x -->\n',
            "js.html": good + '<meta property="og:url" content="javascript:alert(1)">\n',
            "data.html": good + '<meta property="og:url" content="DATA:text/html,x">\n',
            "httpurl.html": good + '<meta property="og:url" content="http://acme.test/">\n',
            "imageurl.html": '<meta property="og:image:url" content="http://acme.test/og.png">\n',
            "imagesrc.html": '<meta name="twitter:image:src" content="http://acme.test/og.png">\n',
            "http.html": '<meta property="og:image" content="http://acme.test/og.png">\n',
            "secure.html": '<meta property="og:image:secure_url" content="//acme.test/og.png">\n',
            "element.html": good + '<link rel="canonical" href="https://acme.test/">\n',
            "inline.html": '<meta property="og:title" content="a"><script>x</script>\n',
            "toolong.html": "".join('<meta property="og:title" content="a">\n' for _ in range(21)),
            "empty.html": "\n",
        }
        for name, text in hostile.items():
            (self.root / name).write_text(text)
        (self.root / "good.html").write_text(good + '<meta property="og:image:alt" content="Your data: protected, metadata: kept">\n')
        result, _ = self.commit(sorted(hostile) + ["good.html"], allow_extensions=["html"], html="meta-tags")
        self.assertEqual(sorted(result["skipped"]), sorted(hostile))
        self.assertEqual(self.committed_files(), ["good.html"])

    ICON_LINKS = (
        '<link rel="icon" href="/icones/favicon/favicon.ico" sizes="16x16 24x24 32x32 48x48 64x64 128x128 256x256">\n'
        '<link rel="icon" href="/icones/favicon/favicon.svg" type="image/svg+xml" sizes="any">\n'
        '<link rel="icon" href="/icones/favicon/favicon-32.png" type="image/png" sizes="32x32">\n'
        '<link rel="apple-touch-icon" href="/icones/web/apple-touch-icon.png" sizes="180x180">\n'
        '<link rel="manifest" href="/icones/web/site.webmanifest">\n'
        '<meta name="theme-color" content="#0C3B25">\n'
    )
    MANIFEST = (
        '{"name": "Brand", "short_name": "Brand", "theme_color": "#0C3B25", "background_color": "#0C3B25", '
        '"icons": [{"src": "icon-192.png", "sizes": "192x192", "type": "image/png", "purpose": "any"}, '
        '{"src": "icon-maskable-512.png", "sizes": "512x512", "type": "image/png", "purpose": "maskable"}]}'
    )

    def test_icon_links_accepts_the_canonical_snippet_and_refuses_anything_else(self):
        self.assertIsNone(project_step.html_problem(self.ICON_LINKS.encode(), "icon-links"))
        self.assertIsNone(project_step.html_problem(self.ICON_LINKS.rstrip("\n").encode(), "icon-links"))
        self.assertIsNone(project_step.html_problem(self.ICON_LINKS.replace("\n", "\r\n").encode(), "icon-links"))
        line = '<link rel="icon" href="/icones/a.png">\n'
        bad = [
            self.ICON_LINKS + "<!-- x -->\n",
            self.ICON_LINKS + "<script>alert(1)</script>\n",
            '<link rel="icon" href="https://acme.test/a.png">\n',
            '<link rel="icon" href="/icones/../x.png">\n',
            '<link rel="icon" href="/icones//x.png">\n',
            '<link rel="icon" href="javascript:alert(1)">\n',
            '<link rel="icon" href="/icones/a.png" onload="x()">\n',
            '<link rel="stylesheet" href="/icones/a.css">\n',
            '<meta name="theme-color" content="red">\n',
            line * 11,
            "\n",
            '<link rel="manifest" href="/icones/a.png">\n',
            '<link rel="icon" href="/icones/a.png" type="image/svg+xml">\n',
            '<link rel="icon" href="/icones/a.svg" type="image/png">\n',
            '<link rel="icon" href="/icones/a.ico" type="image/vnd.microsoft.icon">\n',
            '<link rel="apple-touch-icon" href="/icones/a.svg">\n',
            '<link rel="icon" href="/icones/a.webmanifest">\n',
            '<link rel="icon" href="/icones/a.png" sizes="1x1" data-x="..">\n',
        ]
        for text in bad:
            with self.subTest(text=text[:50]):
                self.assertIsNotNone(project_step.html_problem(text.encode(), "icon-links"))
        self.assertIsNotNone(project_step.html_problem(self.ICON_LINKS.encode("utf-16"), "icon-links"))

    def test_icon_links_and_meta_tags_are_read_as_written(self):
        link = '<link rel="icon" href="/icones/a.png">'
        meta = '<meta property="og:title" content="Acme">'
        cases = {
            "blank": link + "\n\n" + link + "\n",
            "trailing blank": link + "\n\n",
            "empty": "",
            "leading space": " " + link + "\n",
            "trailing space": link + " \n",
            "tab": "\t" + link + "\n",
            "nbsp": "\u00a0" + link + "\n",
            "vt": link + "\x0b\n",
            "ff": link + "\x0c\n",
            "fs": "\x1c" + link + "\n",
            "nel": link + "\x85\n",
            "ls": link + "\u2028" + link + "\n",
            "ps": link + "\u2029" + link + "\n",
            "lone cr": link + "\r" + link + "\n",
            "bom": "\ufeff" + link + "\n",
            "zwsp": link + "\u200b\n",
        }
        for name, text in cases.items():
            with self.subTest(name=name, mode="icon-links"):
                self.assertIsNotNone(project_step.html_problem(text.encode("utf-8"), "icon-links"))
        too_big = ('<link rel="icon" href="/icones/' + "a" * 100 + '.png" sizes="' + " ".join(["1234x1234"] * 10) + '">\n') * 10
        self.assertGreater(len(too_big), 2048)
        self.assertIsNotNone(project_step.html_problem(too_big.encode(), "icon-links"))
        meta_cases = {name: text.replace(link, meta) for name, text in cases.items() if name != "empty"}
        meta_cases["empty"] = ""
        for name, text in meta_cases.items():
            with self.subTest(name=name, mode="meta-tags"):
                self.assertIsNotNone(project_step.html_problem(text.encode("utf-8"), "meta-tags"))
        self.assertIsNotNone(project_step.html_problem(((meta + "\n") * 21).encode(), "meta-tags"))
        self.assertIsNone(project_step.html_problem((meta + "\r\n" + meta).encode(), "meta-tags"))
        self.assertIsNone(project_step.html_problem('<meta property="og:title" content="Caf\u00e9 \u2014 Acme">\n'.encode(), "meta-tags"))

    def test_meta_tags_values_may_hold_zwj_zwnj_and_soft_hyphens_only_there(self):
        def tag(value, key="og:title"):
            return '<meta property="{}" content="{}">\n'.format(key, value).encode()
        for value in ("Family \U0001F468\u200d\U0001F469\u200d\U0001F467", "\u0645\u06cc\u200c\u062e\u0648\u0627\u0647\u0645", "inter\u00adnational"):
            with self.subTest(value=value):
                self.assertIsNone(project_step.html_problem(tag(value), "meta-tags"))
        for name, data in {
            "bidi in value": tag("a\u202eb"),
            "zwj outside value": '<meta property="og:title"\u200d content="a">\n'.encode(),
            "zwj in key": tag("a", "og:ti\u200dtle"),
            "zwj after value": '<meta property="og:title" content="a">\u200d\n'.encode(),
            "zwj with bidi": tag("a\u200d\u202e"),
        }.items():
            with self.subTest(name=name):
                self.assertIsNotNone(project_step.html_problem(data, "meta-tags"))
        self.assertIsNotNone(project_step.html_problem(b'<link rel="icon" href="/icones/a.png">\n' + "\u200d".encode(), "icon-links"))
        self.assertIsNotNone(project_step.webmanifest_problem(self.MANIFEST.replace("Brand", "Br\u200dand", 1).encode()))

    def test_webmanifest_accepts_the_canonical_manifest_and_refuses_anything_else(self):
        self.assertIsNone(project_step.webmanifest_problem(self.MANIFEST.encode()))
        icon = '{"src": "icon-192.png", "sizes": "192x192", "type": "image/png", "purpose": "any"}'
        bad = [
            self.MANIFEST.replace('"name"', '"start_url": "/", "name"'),
            self.MANIFEST.replace("icon-192.png", "web/icon-192.png"),
            self.MANIFEST.replace("icon-192.png", "https://x.test/a.png"),
            self.MANIFEST.replace('"any"', '"monochrome"'),
            self.MANIFEST.replace('"#0C3B25", "background', '"green", "background'),
            self.MANIFEST.replace("Brand", "<b>", 1),
            self.MANIFEST.replace("Brand", "Br\u202eand", 1),
            self.MANIFEST.replace("Brand", "Br\u200band", 1),
            self.MANIFEST.replace(', "short_name": "Brand"', ""),
            self.MANIFEST.replace(', "background_color": "#0C3B25"', ""),
            self.MANIFEST.replace(', "purpose": "any"', "", 1),
            self.MANIFEST.replace(', "type": "image/png"', "", 1),
            '{"name": "A", "name": "B", "icons": [%s]}' % icon,
            '{"name": "A"}',
            '{"name": "A", "icons": []}',
            "[]",
            "{not json",
        ]
        for text in bad:
            with self.subTest(text=text[:60]):
                self.assertIsNotNone(project_step.webmanifest_problem(text.encode()))
        self.assertIsNotNone(project_step.webmanifest_problem(self.MANIFEST.encode("utf-16")))
        self.assertIsNotNone(project_step.webmanifest_problem(b"\xef\xbb\xbf" + self.MANIFEST.encode()))
        self.assertIsNotNone(project_step.webmanifest_problem(self.MANIFEST.replace("Brand", "B" * 9000, 1).encode()))

    def test_png_and_ico_files_must_carry_their_signature(self):
        png, ico = b"\x89PNG\r\n\x1a\nrest", b"\x00\x00\x01\x00rest"
        self.assertIsNone(project_step.image_problem("png", png))
        self.assertIsNone(project_step.image_problem("ico", ico))
        self.assertIsNone(project_step.image_problem("svg", b"anything"))
        self.assertIn("not a PNG", project_step.image_problem("png", b"\x89PNG"))
        self.assertIn("not an ICO", project_step.image_problem("ico", png))
        (self.root / "good.png").write_bytes(png)
        (self.root / "fake.png").write_bytes(b"<html>")
        (self.root / "good.ico").write_bytes(ico)
        (self.root / "fake.ico").write_bytes(png)
        result, _ = self.commit(["good.png", "fake.png", "good.ico", "fake.ico"], allow_extensions=["png", "ico"])
        self.assertEqual(sorted(result["skipped"]), ["fake.ico", "fake.png"])
        self.assertEqual(self.committed_files(), ["good.ico", "good.png"])

    def test_icon_links_commit_skips_a_bad_head_file_and_a_bad_manifest(self):
        (self.root / "kit" / "web").mkdir(parents=True)
        (self.root / "kit" / "web" / "trecho-head.html").write_text(self.ICON_LINKS)
        (self.root / "kit" / "web" / "site.webmanifest").write_text(self.MANIFEST)
        (self.root / "kit" / "bad").mkdir()
        (self.root / "kit" / "bad" / "trecho-head.html").write_text(self.ICON_LINKS + "<script>x</script>\n")
        (self.root / "kit" / "bad" / "site.webmanifest").write_text('{"name": "A", "icons": [], "x": 1}')
        result, _ = self.commit(["kit"], allow_extensions=["html", "webmanifest"], html="icon-links")
        self.assertEqual(sorted(result["skipped"]), ["kit/bad/site.webmanifest", "kit/bad/trecho-head.html"])
        self.assertEqual(self.committed_files(), ["kit/web/site.webmanifest", "kit/web/trecho-head.html"])

    def test_html_is_not_checked_without_the_option(self):
        (self.root / "page.html").write_text("<script>alert(1)</script>\n")
        result, _ = self.commit(["page.html"], allow_extensions=["html"])
        self.assertEqual(result["skipped"], [])
        self.assertEqual(self.committed_files(), ["page.html"])

    def prototype_page(self, body=""):
        csp = "; ".join(project_step.PROTOTYPE_CSP)
        return ('<!doctype html><html><head><meta http-equiv="Content-Security-Policy" content="{}">'
                '<link rel="stylesheet" href="../shared/tokens.css"><script src="../shared/scripts/menu.js" defer></script>'
                '</head><body><a href="https://instagram.com/client">Instagram</a>'
                '<img src="../assets/logo.svg" alt="Logo" width="10" height="10">{}</body></html>').format(csp, body)

    def test_a_prototype_commit_keeps_pages_and_scripts_that_stay_in_the_project(self):  # ADR-0086
        (self.root / "site" / "shared").mkdir(parents=True)
        (self.root / "site" / "index.html").write_text(self.prototype_page())
        (self.root / "site" / "menu.js").write_text("document.addEventListener('DOMContentLoaded', () => {\n  // toggle\n});\n")
        (self.root / "site" / "shared" / "fonts.css").write_text(
            '@import url("https://fonts.googleapis.com/css2?family=Sora:wght@500;700&display=swap");\n')
        result, _ = self.commit(["site"], allow_extensions=["html", "js", "css"], html="prototype")
        self.assertEqual(result["skipped"], [])
        self.assertEqual(self.committed_files(), ["site/index.html", "site/menu.js", "site/shared/fonts.css"])

    def test_a_prototype_commit_refuses_what_loads_or_sends_outside_the_project(self):  # ADR-0086
        (self.root / "site").mkdir()
        bad = {
            "no-csp.html": self.prototype_page().replace('http-equiv="Content-Security-Policy"', 'name="x"'),
            "remote-script.html": self.prototype_page('<script src="https://cdn.example/x.js"></script>'),
            "protocol-relative.html": self.prototype_page('<img src="//cdn.example/p.png" alt="" width="1" height="1">'),
            "form.html": self.prototype_page('<form action="https://collect.example"><input name="e"></form>'),
            "refresh.html": self.prototype_page('<meta http-equiv="refresh" content="0;url=https://x.example">'),
            "embed.html": self.prototype_page('<embed src="a.swf">'),
            "inline.html": self.prototype_page('<script>fetch("/x")</script>'),
            "handler.html": self.prototype_page('<button onclick="eval(atob(\'x\'))">x</button>'),
            "entity.html": self.prototype_page('<script src="&#104;ttps://evil.example/x.js"></script>'),
            "quoted-gt.html": self.prototype_page('<img alt="a>b" src="https://evil.example/p.png">'),
            "duplicate.html": self.prototype_page('<img src="https://evil.example/p.png" src="a.png">'),
            "srcdoc.html": self.prototype_page('<iframe srcdoc="&lt;b&gt;x"></iframe>'),
            "data-frame.html": self.prototype_page('<iframe src="data:text/html;base64,AAAA"></iframe>'),
            "svg-set.html": self.prototype_page('<svg><set attributeName="href" to="https://evil.example"/></svg>'),
            "weak-csp.html": self.prototype_page().replace("connect-src 'none'", "connect-src 'none' https://evil.example"),
            "csp-comment.html": self.prototype_page().replace('<meta http-equiv', '<!-- <meta http-equiv').replace("'none'\">", "'none'\"> -->", 1),
            "escaped.css": ".a { background: url(h\\74tps://evil.example/p.png); }\n",
            "image-set.css": '.a { background-image: image-set("https://evil.example/p.png" 1x); }\n',
            "js-link.html": self.prototype_page('<a href="javascript:alert(1)">x</a>'),
            "beacon.js": "navigator.sendBeacon('/x', document.cookie)\n",
            "remote.js": "location.href = 'https://evil.example'\n",
            "string-timer.js": "setTimeout(\"alert(1)\", 10)\n",
            "dynamic.js": "import('./x.js')\n",
            "base.css": '@import url("https://fonts.googleapis.com/css2?family=Sora");\n',
            "remote-image.css": ".hero { background: url(https://cdn.example/a.png); }\n",
        }
        for name, text in bad.items():
            (self.root / "site" / name).write_text(text)
        result, _ = self.commit(["site"], allow_extensions=["html", "js", "css"], html="prototype")
        self.assertEqual(sorted(result["skipped"]), sorted("site/" + name for name in bad))
        self.assertFalse(result["committed"])

    def test_the_meta_tags_mode_does_not_check_scripts_or_styles(self):
        self.assertIsNone(project_step.file_problem("a.js", b"fetch('/x')", "meta-tags"))
        self.assertIsNone(project_step.file_problem("a.css", b"@import url(https://x)", "meta-tags"))

    def test_html_problem_refuses_a_file_that_is_not_utf8(self):
        self.assertIsNotNone(project_step.html_problem('<meta property="og:title" content="a">'.encode("utf-16"), "meta-tags"))
        self.assertIsNotNone(project_step.html_problem('<meta property="og:title" content="a">'.encode("utf-16-le"), "meta-tags"))

    @unittest.skipUnless(hasattr(os, "mkfifo"), "needs a FIFO")
    def test_a_fifo_in_the_folder_does_not_hang_the_commit(self):
        (self.root / "kit").mkdir()
        os.mkfifo(str(self.root / "kit" / "pipe.md"))
        (self.root / "kit" / "ok.md").write_text("fine\n")
        result, _ = self.commit(["kit"])
        self.assertEqual(result["skipped"], ["kit/pipe.md"])
        self.assertEqual(self.committed_files(), ["kit/ok.md"])

    def test_a_folder_swapped_for_a_link_after_the_walk_is_not_read_through(self):
        outside = self.tmp / "elsewhere"
        outside.mkdir()
        (outside / "secret.md").write_text("not the project's\n")
        (self.root / "kit").mkdir()
        (self.root / "kit" / "sub").symlink_to(outside, target_is_directory=True)
        data, why = project_step._read_regular(self.root, "kit/sub/secret.md", None)
        self.assertIsNone(data)
        self.assertIn("could not be opened", why)
        for bad in ("../elsewhere/secret.md", "kit/../../elsewhere/secret.md"):
            self.assertIsNone(project_step._read_regular(self.root, bad, None)[0])

    def test_a_commit_that_fails_leaves_the_index_as_it_was(self):
        (self.root / "note.md").write_text("hi\n")
        with mock.patch.object(project_step, "_commit", side_effect=EnvError("git commit failed: boom")):
            with self.assertRaises(EnvError):
                self.commit(["note.md"])
        self.assertFalse(project_step._has_staged(self.root))
        result, _ = self.commit(["note.md"])
        self.assertTrue(result["committed"])

    def test_more_files_than_expected_commit_nothing(self):
        for index in range(3):
            (self.root / "f{}.md".format(index)).write_text("x{}\n".format(index))
        result, _ = self.commit(["f0.md", "f1.md", "f2.md"], max_files=2)
        self.assertFalse(result["committed"])
        self.assertIn("at most 2", result["error"])

    def test_a_large_text_file_is_skipped(self):
        (self.root / "big.md").write_text("x" * 50)
        (self.root / "small.md").write_text("x")
        result, _ = self.commit(["big.md", "small.md"], max_text_bytes=10)
        self.assertEqual(result["skipped"], ["big.md"])
        self.assertEqual(self.committed_files(), ["small.md"])

    def test_changes_somebody_else_staged_commit_nothing(self):
        (self.root / "other.txt").write_text("not mine\n")
        project_step._run_process(["git", "add", "other.txt"], self.root)
        (self.root / "note.md").write_text("hi\n")
        before = project_step.head(self.root)
        result, _ = self.commit(["note.md"])
        self.assertFalse(result["committed"])
        self.assertIn("staged changes", result["error"])
        self.assertEqual(project_step.head(self.root), before)

    def test_the_push_names_the_commit_that_was_made(self):
        (self.root / "note.md").write_text("hi\n")
        result, _ = self.commit(["note.md"])
        self.assertTrue(result["pushed"])
        spec = self.runner.pushes()[-1][0][-1]
        self.assertEqual(spec.split(":", 1)[0], project_step.head(self.root))
        self.assertTrue(spec.endswith(":refs/heads/" + project_step._current_branch(self.root)))

    def test_a_failed_push_is_returned_not_raised(self):
        (self.root / "note.md").write_text("hi\n")
        self.runner.push_stderr = "fatal: denied {} Authorization: Basic {}".format(TOKEN, BASIC)
        result, events = self.commit(["note.md"])
        self.assertEqual((result["committed"], result["pushed"]), (True, False))
        self.assertIn("denied", result["error"])
        self.assertNotIn(TOKEN, json.dumps(result) + json.dumps(events))
        self.assertNotIn(BASIC, json.dumps(result))


class ResumeTest(ProjectStepCase):
    def test_preflight_after_a_completed_run_reports_the_project_as_connected(self):
        ctx = make_ctx(self.tmp / "site")
        self.run_step(ctx)
        self.adapter.existing = {"permissions": {"push": True}}
        self.adapter.has_commits = True
        check = {c["id"]: c for c in project_step.preflight_checks(ctx)}["repository"]
        self.assertTrue(check["ok"], check)
        self.assertIn("already connected", check["message"])

    def test_preflight_still_refuses_a_repository_with_commits_for_another_origin(self):
        ctx = make_ctx(self.tmp / "site")
        self.run_step(ctx)
        self.adapter.existing = {"permissions": {"push": True}}
        self.adapter.has_commits = True
        other = make_ctx(ctx.root, repository="ada/other")
        self.assertFalse({c["id"]: c for c in project_step.preflight_checks(other)}["repository"]["ok"])


class EngineInterfaceTest(ProjectStepCase):
    def test_run_returns_none_on_completion_and_stopped_when_interrupted(self):
        self.assertIsNone(self.run_step(make_ctx(self.tmp / "a")))
        flags = iter([False, True])
        self.assertEqual(self.run_step(make_ctx(self.tmp / "b"), stop=lambda: next(flags, True)), "stopped")

    def test_the_bind_seam_gets_the_context_mode(self):
        ctx = make_ctx(self.tmp / "site", mode="copy")
        self.events = []
        project_step.run(ctx, self.events.append, lambda: False)
        self.assertEqual(self.bind_modes, ["copy"])

    def test_the_record_is_saved_right_after_bind(self):
        order = []
        record = SimpleNamespace(save=lambda: order.append("save"))
        ctx = make_ctx(self.tmp / "site")
        ctx.record = record
        self.events = []
        project_step.run(ctx, lambda e: (self.events.append(e), order.append((e["id"], e["status"]))
                                         if e["event"] == "substep" else None), lambda: False)
        bind_done = order.index(("bind", "done"))
        self.assertEqual(order[bind_done + 1], "save")
        self.assertEqual(order.count("save"), 1)


class ChildEnvironmentTest(unittest.TestCase):
    def test_the_environment_is_an_allow_list_not_a_copy(self):
        dirty = {"PATH": "/bin", "HOME": "/home/x", "LC_CTYPE": "C", "HTTPS_PROXY": "http://p", "GH_TOKEN": TOKEN,
                 "GITHUB_TOKEN": TOKEN, "SSH_AUTH_SOCK": "/s", "GIT_TRACE": "1", "GIT_TRACE_CURL": "1",
                 "GIT_CURL_VERBOSE": "1", "AWS_SECRET_ACCESS_KEY": "x"}
        with mock.patch.dict("os.environ", dirty, clear=True):
            env = project_step._child_env({"GIT_CONFIG_COUNT": "1"})
        self.assertEqual(sorted(env), sorted(["PATH", "HOME", "LC_CTYPE", "HTTPS_PROXY", "LC_ALL",
                                              "GIT_TERMINAL_PROMPT", "GIT_CONFIG_COUNT"]))
        self.assertNotIn(TOKEN, " ".join(env.values()))


@unittest.skipUnless(sys.platform != "win32", "shell hooks")
class HooksStayOffTest(ProjectStepCase):
    def setUp(self):
        super().setUp()
        self.root = self.tmp / "site"
        self.root.mkdir()
        self.hooks = self.tmp / "hooks"
        self.hooks.mkdir()
        self.marker = self.tmp / "marker"
        for name in ("pre-commit", "pre-push", "post-commit", "commit-msg", "reference-transaction", "post-checkout"):
            hook = self.hooks / name
            hook.write_text('#!/bin/sh\nenv > "{}"\n'.format(self.marker))
            hook.chmod(0o755)
        raw = project_step._run_process
        raw(["git", "init"], self.root)
        raw(["git", "config", "core.hooksPath", str(self.hooks)], self.root)
        self.bare = self.tmp / "remote.git"
        raw(["git", "init", "--bare", str(self.bare)], self.tmp)
        raw(["git", "config", "url.{}.insteadOf".format(self.bare), "https://github.com/ada/site.git"], self.root)
        self.runner.real_push = True

    def test_nothing_is_created_under_the_temp_directory(self):
        scratch = self.tmp / "scratch-tmp"
        scratch.mkdir()
        ctx = make_ctx(self.root)
        with mock.patch.object(tempfile, "tempdir", str(scratch)), mock.patch.dict("os.environ", {"TMPDIR": str(scratch)}):
            self.run_step(ctx)
            (self.root / "n.md").write_text("n\n")
            project_step.commit_paths(ctx, ["n.md"], "docs: n", lambda e: None)
        self.assertEqual(list(scratch.iterdir()), [])

    def test_the_control_hook_does_fire_without_the_hardening(self):
        project_step._run_process(["git", "commit", "--allow-empty", "-m", "x"], self.root)
        self.assertTrue(self.marker.exists())
        self.marker.unlink()

    def test_no_hook_runs_during_run_or_commit_paths(self):
        ctx = make_ctx(self.root)
        self.run_step(ctx)
        self.assertFalse(self.marker.exists())
        self.assertTrue(project_step._run_process(["git", "rev-parse", "origin/HEAD"], self.bare).returncode in (0, 128))
        branch = project_step._run_process(["git", "symbolic-ref", "--short", "HEAD"], self.root).stdout.strip()
        self.assertEqual(project_step._run_process(["git", "rev-parse", branch], self.bare).returncode, 0)
        (self.root / "note.md").write_text("hi\n")
        result = project_step.commit_paths(ctx, ["note.md"], "docs: note", lambda e: None)
        self.assertEqual((result["committed"], result["pushed"]), (True, True))
        self.assertFalse(self.marker.exists())
        for argv, env in self.runner.calls:
            self.assertNotIn(TOKEN, " ".join(argv))
        for argv, env in self.runner.calls:
            if FakeRunner.verb(argv)[0] != "push":
                self.assertNotIn(TOKEN, " ".join(env.values()))
            self.assertIn("--no-verify", argv) if FakeRunner.verb(argv)[0] in ("commit", "push") else None


class CreateRepositoryTest(unittest.TestCase):
    def create(self, owner):
        posts = []

        def post_json(base, path, headers, body, **kwargs):
            posts.append((base, path, body, headers))
            return {"full_name": "{}/{}".format(owner, body["name"])}, {}

        adapter = github_module.GitHub()
        with mock.patch.object(github_module.http, "get_json", return_value=({"login": "Ada"}, {})), \
                mock.patch.object(github_module.http, "post_json", side_effect=post_json):
            adapter.create_repository(ACCOUNT, TOKEN, owner, "site", True)
        return posts

    def test_the_user_endpoint_for_the_signed_in_login(self):
        (base, path, body, _headers), = self.create("ada")
        self.assertEqual((base, path), ("https://api.github.com", "/user/repos"))
        self.assertEqual(body, {"name": "site", "private": True, "auto_init": False})

    def test_the_organisation_endpoint_for_any_other_owner(self):
        (_base, path, _body, _headers), = self.create("acme")
        self.assertEqual(path, "/orgs/acme/repos")

    def test_a_malformed_name_is_refused_before_any_request(self):
        adapter = github_module.GitHub()
        with mock.patch.object(github_module.http, "get_json") as get, mock.patch.object(github_module.http, "post_json") as post:
            with self.assertRaises(DevteamError):
                adapter.create_repository(ACCOUNT, TOKEN, "..", "site", True)
        get.assert_not_called()
        post.assert_not_called()


if __name__ == "__main__":
    unittest.main()
