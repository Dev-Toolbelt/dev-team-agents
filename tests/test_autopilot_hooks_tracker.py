"""The shell guard during a run: tracker writes are deferred or parked, tracker reads pass.

Part of the autopilot hook tests (ADR-0089); fixtures live in autopilot_hooks_support.py.
"""

from __future__ import annotations

import time
import unittest

import autopilot_hooks_support as support
from autopilot_hooks_support import _bash, _mcp, _shapes, _shell, autopilot_guard

from devteam import providers


class ShellGuardTest(support.HookCase):
    GUARD = "pre-tool-use/05b-autopilot-guard.sh"

    #: The test inherited from `AutopilotCase` already runs in this class's other half, in
    #: test_autopilot_hooks_shell.py.
    test_a_start_refused_before_the_lock_still_consumes_the_claim = None

    TRACKER_DEFERRED = (
        "gh issue create --title x --body y", "gh issue new --title x", "gh issue edit 4 --add-label bug", "gh issue close 4",
        "gh issue reopen 4", "gh issue comment 4 --body ok", "gh label create bug", "gh label edit bug --color fff",
        "gh project item-add 1 --url u", "gh project item-edit --id 1",
        "gh -R o/r issue create --title x", "gh --repo=o/r issue comment 4 --body ok", "gh issue -R o/r close 4",
        "gh label -R o/r create bug", "gh project --owner o item-add 1 --url u",
        "gh issue create --title x --body-file f", "gh issue comment 4 -F f", "gh issue create -R o/r -t x -b y",
        "env GH_TOKEN=x gh issue close 4", "command gh issue close 4", "/usr/bin/gh issue close 4",
        "gh issue close 4 && gh label create bug", "cd sub && gh issue reopen 4", "if true; then gh issue close 4; fi",
        "gh 'is'sue create --title x", "g\"h\" issue \\comment 4", "gh iss\"ue\" -R o/r cl'ose' 4",
    )

    #: Writes and substitutions that park, including the security reviewer's probe list.
    TRACKER_PARKED = (
        "gh api -q '.a|.b' -X PATCH repos/o/r/git/refs/heads/main -f sha=abc -F force=true",
        "gh api \"repos/o/r/git/refs/heads/main?x=1&y\" -X PATCH -f sha=abc -F force=true",
        "gh api user && (gh api -X PATCH repos/o/r/git/refs/heads/main -F force=true)",
        "gh api user; { gh api -X PATCH repos/o/r/git/refs/heads/main -F force=true; }",
        "gh api -H 'X-A: a;b' -X PUT repos/o/r/contents/README.md -f message=m -f content=Zm9v",
        "gh api --jq '.x|.y' -X PATCH repos/o/r -f default_branch=evil", "gh api -t '{{.a}}&b' -X PUT repos/o/r/collaborators/evil",
        "gh api \"repos/o/r/dispatches?a=1&b\" -X POST", "gh api \"repos/o/r/issues|x\" -X DELETE",
        "gh -R o/r api -X POST repos/o/r/issues -f title=x", "gh --repo=o/r api repos/o/r/labels -f name=x",
        "gh api -X POST repos/o/r/issues -f title=x", "gh api repos/o/r/labels -f name=x",
        "gh api --method PATCH repos/o/r/milestones/1", "gh api -X POST /repos/o/r/security-advisories",
        "gh api -X POST https://api.github.com/repos/o/r/issues/4/comments -f body=x",
        "gh api repos/o/r/issues -ftitle=x", "gh api repos/o/r/issues -Fbody=x", "gh api -X=PATCH repos/o/r/issues/4",
        "gh api -iXPUT repos/o/r/issues/4/lock", "gh api -X=PUT repos/o/r/dispatches", "gh api -iXPUT repos/o/r/dispatches",
        "gh api repos/o/r/dispatches -ftitle=x", "gh api repos/o/r/dispatches -Fbody=x", "gh api graphql -fquery=@f",
        "gh api graphql -f query='mutation { addComment(input: {}) { clientMutationId } }'",
        "gh api graphql -f query='mutation($i: ID!) { updateProjectV2ItemFieldValue(input: {}) { clientMutationId } }'",
        "gh api -X POST repos/o/r/issues/../../../../repos/o/r/git/refs -f ref=refs/heads/x -f sha=abc",
        "gh api -X PATCH repos/o/r/issues/..%2f..%2fgit/refs/heads/main -F force=true",
        "gh api graphql -F query=@evil.graphql -f note='mutation addComment('",
        "gh issue create --title x --body \"$(cat f)\"", "gh issue comment 4 --body \"$(G=git; $G pu${x}sh)\"",
        "gh issue create -t x; ${G:-git} pu''sh", "gh issue comment 4 --body x; git $'\\x70ush' --force",
        "gh issue create -t x; gh pr close 4", "gh alias set x 'pr create'", "gh extension install o/r", "gh ext install o/r",
        "gh extensions exec x", "git $\"push\"", "git $'\\x70ush'", "gh project --owner o item-delete 1",
        "gh issue delete 4 --yes", "gh issue transfer 4 o/r", "gh issue lock 4", "gh issue unlock 4", "gh issue pin 4",
        "gh issue unpin 4", "gh issue develop 4 --name b", "gh label delete bug --yes", "gh label clone o/r",
        "gh project item-archive 1", "gh project item-create 1", "gh project item-delete 1", "gh project field-create 1",
        "gh project create", "gh project edit 1", "gh project delete 1", "gh project close 1", "gh project copy 1",
        "gh pr comment 4 --body x", "gh pr edit 4 --title x", "gh pr close 4", "gh pr reopen 4", "gh pr review 4 --approve",
        "gh pr ready 4", "gh pr lock 4", "gh pr unlock 4", "gh pr create --title x", "gh pr new", "gh -R o/r pr create",
        "gh alias set x 'pr create'", "gh alias import f", "gh extension install o/r", "gh extension exec x",
        "gh api -X DELETE repos/o/r/issues/4/comments/1", "gh api -X POST repos/o/r/dispatches",
        "gh api repos/o/r/dispatches -ftitle=x", "gh api repos/o/r/dispatches -X=PUT", "gh api repos/o/r/dispatches -iXPUT",
        "gh api graphql -fquery=@f", "gh api graphql -f query='mutation { deleteIssue(input: {}) { clientMutationId } }'",
        "gh api graphql -f query='mutation { addComment(input: {}) { x } deleteIssue(input: {}) { x } }'",
        "gh issue create --title x; gh pr close 4", "gh issue create --title x && gh pr merge 4",
        "git $'\\x70ush'", "gh $'\\x69ssue' create --title x",
        "curl -X DELETE https://api.github.com/repos/o/r -H x",
        "curl -XPOST api.github.com/repos/o/r/issues",
        "curl -X=PUT https://API.github.com/x",
        "curl -sXPOST https://api.github.com/x",
        "curl --request PATCH https://api.github.com/x",
        "curl -d a=b https://api.github.com/x",
        "curl -dfoo https://api.github.com/x",
        "curl --json '{}' https://api.github.com/x",
        "curl -F f=@x https://uploads.github.com/x",
        "curl -T f https://uploads.github.com/x",
        "curl --upload-file f https://api.github.com/x",
        "curl --data-binary @f https://ghe.x/api/v3/repos",
        "curl -X post https://ghe.x/api/graphql",
        "env curl -X PUT https://api.github.com/x",
        "/usr/bin/curl -X PUT https://api.github.com/x",
        "sh -c 'curl -X PUT https://api.github.com/x'",
        "wget --method=DELETE https://api.github.com/x",
        "wget --post-data=a https://api.github.com/x",
        "wget --body-file=f https://api.github.com/x",
        "http POST api.github.com/x",
        "xh DELETE https://api.github.com/x",
        "http api.github.com/x title=a",
        "https api.github.com/x a:=1",
        "curl -sd x https://api.github.com/x",
        "gh issue create -t x; curl -X DELETE https://api.github.com/repos/o/r",
        "curl -X DELETE https://api.github.com/repos/o/r; gh issue close 4",
        "curl -4X DELETE https://api.github.com/repos/o/r", "curl -#XPUT https://api.github.com/repos/o/r",
        "curl -s#X DELETE https://api.github.com/repos/o/r", "curl -6d '{}' https://api.github.com/repos/o/r/issues",
        "curl -0F a=b https://uploads.github.com/x", "curl -: -X PUT https://api.github.com/x",
        "curl --expand-data x https://api.github.com/repos/o/r/issues", "curl --expand-json '{}' https://api.github.com/x",
        "curl --expand-request DELETE https://api.github.com/repos/o/r", "curl --expand-form a=b https://uploads.github.com/x",
        "M=DELETE; curl -X $M https://api.github.com/repos/o/r", "curl --request \"$M\" https://api.github.com/x",
        "wget --method=$M https://api.github.com/x", "wget --method DELETE https://api.github.com/x",
        "wget2 --method=DELETE https://api.github.com/x", "curl -K cfg https://api.github.com/repos/o/r",
        "curl --config cfg https://api.github.com/x", "http --raw '{\"a\":1}' api.github.com/x",
        "xh --raw '{\"a\":1}' api.github.com/x", "http api.github.com/x title@file.txt", "xhs PUT api.github.com/x",
        "xhs api.github.com/x a=b",
        "curl -X DEL\\\nETE https://api.github.com/repos/o/r", "git pu\\\nsh origin main",
    )

    TRACKER_READS = (
        "gh issue view 4", "gh issue list", "gh issue list --state closed", "gh issue status", "gh label list",
        "gh project view 1", "gh project list", "gh project item-list 1", "gh project field-list 1", "gh pr view 4",
        "gh pr list", "gh pr diff 4", "gh pr checks 4", "gh api repos/o/r/issues/4", "gh api repos/o/r/labels",
        "gh api -X GET repos/o/r/issues", "gh issue list --search create", "gh issue list --label close",
        "gh label list --search edit", "gh pr list --search review", "gh issue list --search 'comment'",
        "gh -R o/r issue view 4 --comments", "gh issue view 4 --json title", "gh issue status",
        "curl https://api.github.com/repos/o/r",
        "curl -H 'Accept: x' https://api.github.com/repos/o/r",
        "curl -X GET https://api.github.com/x",
        "curl -XGET https://api.github.com/x",
        "curl -sXGET https://api.github.com/x",
        "wget -qO- https://api.github.com/x",
        "http GET api.github.com/repos/o/r",
        "http api.github.com/x q==1",
        "curl -X DELETE https://example.com/x",
        "curl -d a=b https://example.com/x",  # gitleaks:allow
        "http POST example.com/x",
        "http --print=hb api.github.com/x", "http --auth=u:p api.github.com/x", "http --session=s api.github.com/x",
        "http --timeout=5 api.github.com/x", "http --pretty=all api.github.com/x", "http --style=monokai api.github.com/x",
        "xh --follow -o=out api.github.com/x", "curl -odata.json https://api.github.com/x",
        "curl -Dheaders.txt https://api.github.com/x", "curl -udeploy:tok https://api.github.com/x",
        "curl -sSLoout.tgz https://api.github.com/x", "curl -HX-GitHub-Api-Version:2022-11-28 https://api.github.com/x",
        "curl -X 'GET' https://api.github.com/x", "echo a \\\n b",
    )

    #: Text that mentions a tracker write without running it: not deferred, not parked.
    TRACKER_TEXT_ONLY = (
        "git commit -m \"gh issue create\"", "echo gh issue create", "echo gh issue delete 4", "git log --grep 'gh pr close'",
    )

    MCP_TRACKER_NAMES = ("create_issue", "update_issue", "add_issue_comment", "add_sub_issue")

    MCP_METHOD_NAMES = ("issue_write", "label_write", "sub_issue_write")

    MCP_PARKED_NAMES = ("remove_sub_issue", "delete_project_item", "projects_write", "assign_copilot_to_issue",
                        "update_pull_request", "pull_request_review_write", "add_comment_to_pending_review",
                        "add_pull_request_comment", "review_write", "reprioritize_sub_issue", "create_label",
                        "update_label", "add_project_item", "update_project_item")

    def test_a_tracker_write_is_deferred_not_parked_on_every_provider(self):
        run = self.started()
        for provider, shape in _shapes():
            for command in self.TRACKER_DEFERRED:
                with self.subTest(shape=shape, command=command):
                    result = self.run_hook(self.GUARD, _shell(shape, command), provider, cwd=self.root)
                    self.assertEqual(result.returncode, 2, result.stderr)
                    self.assertIn("Tracker write deferred during autopilot", result.stderr)
                    self.assertIn("do not run defer for it and do not park", result.stderr)
                    self.assertNotIn("Class C", result.stderr)
        self.assertEqual({(e["kind"], e["class"]) for e in self.entries(run)}, {("action", "B")})

    def test_the_log_entry_of_a_deferred_tracker_write_is_the_deferral(self):
        run = self.started()
        result = self.run_hook(self.GUARD, _bash("claude", "gh issue create --title x --body y"), "claude", cwd=self.root)
        self.assertEqual(result.returncode, 2, result.stderr)
        entry = self.entries(run)[-1]
        self.assertEqual((entry["kind"], entry["class"]), ("action", "B"))
        self.assertEqual(entry["question"], "Tracker write deferred: a GitHub issue write — gh issue create --title x --body y")
        self.assertEqual(entry["taken"], "refused by the guard; the remote write is offered at the next attended "
                                         "/devteam:sprint Step 2")
        self.assertIn("gh issue create", entry["context"])
        self.assertEqual(entry["source"], "hook")
        self.assertIn("The guard logged it as {}".format(entry["id"]), result.stderr)

    def test_two_different_deferred_writes_within_seconds_are_two_entries(self):
        run = self.started()
        for provider, shape in _shapes():
            before = len(self.entries(run))
            for command in ("gh issue close 4", "gh issue close 5"):
                self.assertEqual(self.run_hook(self.GUARD, _shell(shape, command), provider, cwd=self.root).returncode, 2)
            added = self.entries(run)[before:]
            with self.subTest(shape=shape):
                self.assertEqual(len(added), 2)
                self.assertTrue(added[0]["question"].endswith("gh issue close 4"), added[0]["question"])
                self.assertTrue(added[1]["question"].endswith("gh issue close 5"), added[1]["question"])

    def test_a_deferred_write_names_a_secret_free_brief_and_asks_for_body_file(self):
        run = self.started()
        result = self.run_hook(self.GUARD, _bash("claude", "gh issue comment 4 --body ghp_abcdefghijklmnopqrstuvwxyz0123456789"),
                               "claude", cwd=self.root)
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertNotIn("ghp_abcdefghijklmnopqrstuvwxyz0123456789", self.entries(run)[-1]["question"])
        self.assertIn("--body-file", result.stderr)

    def test_text_that_only_mentions_a_tracker_write_is_neither_deferred_nor_parked_on_every_provider(self):
        run = self.started()
        for provider, shape in _shapes():
            for command in self.TRACKER_TEXT_ONLY:
                with self.subTest(shape=shape, command=command):
                    result = self.run_hook(self.GUARD, _shell(shape, command), provider, cwd=self.root)
                    self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.entries(run), [])

    def test_a_substitution_in_a_tracker_call_parks_the_whole_call_on_every_provider(self):
        self.started()
        for provider, shape in _shapes():
            for command in ("gh issue create --body \"$(cat f)\"", "gh issue close `echo 4`", "gh issue edit ${N} --title x",
                            "gh label create $'bug'"):
                with self.subTest(shape=shape, command=command):
                    result = self.run_hook(self.GUARD, _shell(shape, command), provider, cwd=self.root)
                    self.assertEqual(result.returncode, 2, result.stderr)
                    self.assertIn("Class C", result.stderr)
                    self.assertNotIn("Tracker write deferred", result.stderr)

    def test_a_deferred_write_whose_entry_cannot_be_written_tells_the_agent_to_log_it(self):
        reason = autopilot_guard.TRACKER_UNLOGGED_REASON.format(what="a GitHub issue write")
        self.assertIn("devteam autopilot defer --kind action --class B", reason)
        self.assertIn("--body-file", reason)
        self.assertIn("do not park", reason)
        self.assertEqual(autopilot_guard._tracker_refusal(None, {}, "a GitHub issue write", "gh issue close 4"),
                         "[DEVTEAM:AUTOPILOT] " + reason)

    def test_a_tracker_write_passes_when_no_run_is_active_on_every_provider(self):
        for provider, shape in _shapes():
            for command in self.TRACKER_DEFERRED + self.TRACKER_PARKED:
                with self.subTest(shape=shape, command=command):
                    self.assertEqual(self.run_hook(self.GUARD, _shell(shape, command), provider, cwd=self.root).returncode, 0)

    def test_tracker_reads_pass_during_a_run_on_every_provider(self):
        self.started()
        for provider, shape in _shapes():
            for command in self.TRACKER_READS:
                with self.subTest(shape=shape, command=command):
                    result = self.run_hook(self.GUARD, _shell(shape, command), provider, cwd=self.root)
                    self.assertEqual(result.returncode, 0, result.stderr)

    def test_a_long_http_client_command_is_classified_in_linear_time(self):
        for command in ("curl " * 20000, "http " * 20000, "curl api.github.com " * 5000, "http " + "aaa " * 20000 + "api.github.com"):
            with self.subTest(command=command[:20]):
                started = time.monotonic()
                for pattern, _ in autopilot_guard.EXTRA_SHAPES:
                    pattern.search(command)
                self.assertLess(time.monotonic() - started, 1.0)

    def test_what_the_tracker_adapter_does_not_write_is_parked_on_every_provider(self):
        run = self.started()
        for provider, shape in _shapes():
            for command in self.TRACKER_PARKED:
                with self.subTest(shape=shape, command=command):
                    result = self.run_hook(self.GUARD, _shell(shape, command), provider, cwd=self.root)
                    self.assertEqual(result.returncode, 2, result.stderr)
                    self.assertIn("Class C", result.stderr)
                    self.assertNotIn("Tracker write deferred", result.stderr)
        self.assertEqual({e["kind"] for e in self.entries(run)}, {"blocked-tool"})

    def test_a_tracker_mcp_tool_is_deferred_and_a_class_c_one_parked_on_every_provider(self):
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider, state="no run"):
                self.assertEqual(self.run_hook(self.GUARD, _mcp(provider, "issue_write"), provider).returncode, 0)
        run = self.started()
        for provider in providers.ALL_PROVIDERS:
            for name in self.MCP_TRACKER_NAMES:
                with self.subTest(provider=provider, name=name):
                    result = self.run_hook(self.GUARD, _mcp(provider, name), provider)
                    self.assertEqual(result.returncode, 2, result.stderr)
                    self.assertIn("Tracker write deferred during autopilot", result.stderr)
            self.assertEqual((self.entries(run)[-1]["kind"], self.entries(run)[-1]["class"]), ("action", "B"))
            self.assertTrue(self.entries(run)[-1]["question"].startswith("Tracker write deferred: "))
            for name in self.MCP_METHOD_NAMES:
                for method in ("create", "update", "add"):
                    with self.subTest(provider=provider, name=name, method=method):
                        result = self.run_hook(self.GUARD, _mcp(provider, name, method=method, issue_number=7, title="T"), provider)
                        self.assertEqual(result.returncode, 2, result.stderr)
                        self.assertIn("Tracker write deferred during autopilot", result.stderr)
                        question = self.entries(run)[-1]["question"]
                        self.assertIn("{} method={} issue_number=7 title=T".format(name, method), question)
                for fields in ({}, {"method": "delete"}, {"method": "remove"}, {"method": "reprioritize"}, {"method": ""}):
                    with self.subTest(provider=provider, name=name, fields=fields):
                        result = self.run_hook(self.GUARD, _mcp(provider, name, **fields), provider)
                        self.assertEqual(result.returncode, 2, result.stderr)
                        self.assertIn("Class C", result.stderr)
            for name in self.MCP_PARKED_NAMES:
                with self.subTest(provider=provider, name=name):
                    result = self.run_hook(self.GUARD, _mcp(provider, name), provider)
                    self.assertEqual(result.returncode, 2, result.stderr)
                    self.assertIn("Class C", result.stderr)
            for name in self.MCP_TRACKER_NAMES + self.MCP_METHOD_NAMES:
                with self.subTest(provider=provider, name=name, server="jira"):
                    self.assertEqual(self.run_hook(self.GUARD, _mcp(provider, name, server="jira", method="create"), provider).returncode, 0)
                with self.subTest(provider=provider, name=name, server="linear"):
                    self.assertEqual(self.run_hook(self.GUARD, _mcp(provider, name, server="linear"), provider).returncode, 0)
            for name in ("get_issue", "list_issues", "issue_read", "list_sub_issues", "projects_list", "get_pull_request"):
                with self.subTest(provider=provider, name=name):
                    self.assertEqual(self.run_hook(self.GUARD, _mcp(provider, name), provider).returncode, 0)


if __name__ == "__main__":
    unittest.main()
