"""``devteam store access`` (ADR-0137 § 6): every state and refusal, and the grant on a real access list.

Most tests replace the Windows calls with :class:`FakeAcl` and the sandbox read with a stub. The real-ACL
tests change only throwaway folders, and are skipped off Windows or without the Codex sandbox group.
"""

import io
import json
import os
import shutil
import subprocess
import unittest
from pathlib import Path
from unittest import mock

from devteam_support import StoreTestCase

from devteam import cli, headless, paths, providers, sandbox_access
from devteam.errors import EnvError, UsageError

GROUP = "CodexSandboxUsers"
SID = "S-1-5-21-1-2-3-1009"
OI_CI, INHERITED = 0x3, 0x10
RX = sandbox_access.READ_EXECUTE
MODIFY = 0x1301BF


def allow(mask=RX, flags=OI_CI, sid=SID):
    return (sandbox_access.ALLOW, flags, mask, sid)


def deny(mask=RX, flags=OI_CI, sid=SID):
    return (sandbox_access.DENY, flags, mask, sid)


class FakeHold:
    def __init__(self, log, path):
        self.log, self.path = log, path
        self.log.append(("hold", path))

    def pin(self):
        self.log.append(("pin", self.path))

    def problem(self):
        self.log.append(("check", self.path))
        return sandbox_access._location_problem(Path(self.path))

    def close(self):
        self.log.append(("close", self.path))


class FakeAcl:
    """A path inherits from the nearest folder ``own`` names; one under none of them has ``outside``,
    which by default gives the group its access (the data store of a machine that needs no grant)."""

    def __init__(self, core, entries=(), sid=SID, code=0, sticks=True):
        self.core, self.sid, self.code, self.sticks = str(core), sid, code, sticks
        self.own = {self.core: list(entries)}
        self.outside = [allow()]
        self.grants, self.attribute_grants, self.read = [], [], []
        self.blocked, self.error = set(), None
        self.log = []

    def local_group_sid(self, name):
        assert name == GROUP
        return self.sid

    def hold(self, path):
        os.lstat(str(path))
        return FakeHold(self.log, str(path))

    def entries(self, path):
        self.read.append(str(path))
        if str(path) in self.blocked:
            raise OSError("access denied")
        if str(path) in self.own:
            return list(self.own[str(path)])
        under_core = Path(self.core) in Path(path).parents
        for parent in [Path(self.core)] if under_core else Path(path).parents:
            if str(parent) in self.own:
                return [(kind, INHERITED | flags & 0x3, mask, who)
                        for kind, flags, mask, who in self.own[str(parent)] if flags & 0x2]
        return list(self.outside)

    def _add(self, path, entry):
        self.log.append(("grant", str(path)))
        if not self.code and self.sticks:
            self.own[str(path)] = self.entries(path) + [entry]
        if self.error:
            raise self.error
        return self.code

    def grant(self, path, sid):
        self.grants.append((str(path), sid))
        return self._add(path, allow(sid=sid))

    def grant_attributes(self, path, sid):
        self.attribute_grants.append((str(path), sid))
        return self._add(path, allow(sandbox_access.READ_ATTRIBUTES, 0, sid))


class AccessCase(StoreTestCase):
    def setUp(self):
        super().setUp()
        self.core = paths.core_dir()
        self.version = self.core / "versions" / "9.9.9"
        self.target = self.version.joinpath("skills", *headless._HARNESS_FILE)
        self.target.parent.mkdir(parents=True)
        self.target.write_text("skill\n", encoding="utf-8")
        paths.current_file().write_text("9.9.9\n", encoding="utf-8")
        paths.data_dir().mkdir(parents=True)
        self.probes, self.folder_probes = [], []
        patcher = mock.patch.dict(os.environ)
        patcher.start()
        self.addCleanup(patcher.stop)
        os.environ.pop(headless.UNATTENDED_ENV, None)

    def probe(self, answer):
        def run(provider, target, platform=None, table=None):
            self.probes.append((provider, str(target)))
            return answer
        return run

    def folder_probe(self, answer):
        def run(provider, base, platform=None, table=None):
            self.folder_probes.append((provider, str(base)))
            return answer
        return run

    def repair(self, acl, answer="readable", folder_answer="readable"):
        return sandbox_access.repair(platform="win32", acl=acl, probe=self.probe(answer),
                                     folder_probe=self.folder_probe(folder_answer))

    def check(self, acl):
        return sandbox_access.check(platform="win32", acl=acl)

    def link(self, target, link):
        paths.make_dir_link(target, link)
        self.addCleanup(lambda: paths.is_link(link) and paths.remove_link(link))


class StateTest(AccessCase):
    #: Per provider: whether `store access` applies to it on Windows.
    APPLIES = {"claude": False, "opencode": False, "codex": True}

    def test_only_the_codex_entry_names_a_group_and_only_on_windows(self):
        table = headless._load()
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                self.assertIn(provider, self.APPLIES, "a provider without a case")
                for platform in ("linux", "darwin", "win32"):
                    rule = headless._on_platform(table["providers"][provider].get("sandbox_check"), platform)
                    self.assertEqual(bool(rule and rule.get("group")),
                                     self.APPLIES[provider] and platform == "win32")

    def test_other_systems_are_not_applicable_and_touch_nothing(self):
        acl = mock.Mock()
        for platform in ("linux", "darwin"):
            for run in (sandbox_access.check, sandbox_access.repair):
                result = run(platform=platform, acl=acl)
                self.assertEqual(result["state"], "not-applicable")
                self.assertIn(result["state"], sandbox_access.OK_STATES)
        self.assertEqual(acl.mock_calls, [])

    def test_no_group_is_not_set_up_and_names_the_setup_command(self):
        acl = FakeAcl(self.core, sid=None)
        for result in (self.check(acl), self.repair(acl)):
            self.assertEqual(result["state"], "not-set-up")
            self.assertIn("codex sandbox setup --elevated --current-user", result["fix"])
        self.assertEqual((acl.grants, self.probes), ([], []))

    def test_check_reports_and_never_grants_or_probes(self):
        acl = FakeAcl(self.core)
        result = self.check(acl)
        self.assertEqual(result["state"], "missing")
        self.assertEqual(result["problems"], [{"path": str(self.core), "reason": "no-grant"}])
        self.assertIn("--repair", result["fix"])
        acl = FakeAcl(self.core, [allow()])
        self.assertEqual(self.check(acl)["state"], "granted")
        self.assertEqual(acl.grants, [])

    def test_repair_grants_core_once_and_the_sandbox_read_confirms_it(self):
        acl = FakeAcl(self.core)
        first = self.repair(acl)
        self.assertEqual((first["state"], first["changed"]), ("repaired", True))
        second = self.repair(acl)
        self.assertEqual((second["state"], second["changed"]), ("already-readable", False))
        self.assertEqual(acl.grants, [(str(self.core), SID)])
        self.assertEqual(self.probes, [("codex", str(self.target))] * 2)

    def test_a_wider_or_generic_grant_is_left_alone(self):
        for mask in (MODIFY, 0x1F01FF, 0x10000000, 0x80000000 | 0x20000000):
            with self.subTest(mask=hex(mask)):
                acl = FakeAcl(self.core, [allow(mask)])
                self.assertEqual(self.repair(acl)["state"], "already-readable")
                self.assertEqual(acl.grants, [])

    def test_a_grant_that_does_not_reach_the_contents_is_not_enough(self):
        for flags in (0x0, 0x1, 0x2, 0x3 | 0x4, 0x3 | 0x8):
            with self.subTest(flags=flags):
                acl = FakeAcl(self.core, [allow(flags=flags)])
                self.assertEqual(self.repair(acl)["state"], "repaired")
                self.assertEqual(len(acl.grants), 1)

    def test_a_refused_grant_is_reported_and_nothing_is_probed(self):
        result = self.repair(FakeAcl(self.core, code=5))
        self.assertEqual((result["state"], result["changed"]), ("failed", False))
        self.assertIn("denied access", result["detail"])
        result = self.repair(FakeAcl(self.core, sticks=False))
        self.assertEqual(result["state"], "failed")
        self.assertEqual(self.probes, [])

    def test_a_folder_that_does_not_inherit_is_reported_not_claimed(self):
        acl = FakeAcl(self.core)
        acl.own[str(self.version)] = []
        result = self.repair(acl)
        self.assertEqual((result["state"], result["changed"]), ("unreadable", True))
        self.assertEqual(result["problems"], [{"path": str(self.version), "reason": "not-inherited"}])
        after = self.check(acl)
        self.assertEqual(after["state"], "missing")
        self.assertNotIn("--repair", after["fix"])
        self.assertEqual(self.probes, [])

    def test_a_deny_entry_is_reported_and_left(self):
        acl = FakeAcl(self.core, [deny(), allow()])
        result = self.repair(acl)
        self.assertEqual(result["state"], "unreadable")
        self.assertIn({"path": str(self.core), "reason": "deny"}, result["problems"])
        self.assertIn(deny(), acl.own[str(self.core)])
        self.assertEqual(acl.grants, [])
        # A deny for somebody else is none of this command's business.
        other = FakeAcl(self.core, [deny(sid="S-1-1-0"), allow()])
        self.assertEqual(self.repair(other)["state"], "already-readable")

    def test_nothing_is_granted_when_core_has_any_deny_of_the_group(self):
        # Own or inherited: the explicit allow of a grant would outrank an inherited deny.
        for entry in (deny(), deny(0x2), deny(flags=OI_CI | INHERITED), deny(flags=0xB | INHERITED)):
            with self.subTest(entry=entry):
                acl = FakeAcl(self.core, [entry])
                result = self.repair(acl)
                self.assertEqual((result["state"], result["changed"]), ("failed", False))
                self.assertIn("nothing was changed", result["detail"])
                self.assertEqual((acl.grants, acl.own[str(self.core)]), ([], [entry]))
                self.assertIn({"path": str(self.core), "reason": "deny"}, result["problems"])
        self.assertEqual(self.probes, [])

    def test_check_gives_a_manual_fix_where_repair_cannot_help(self):
        for mask in (RX, 0x2):
            with self.subTest(mask=hex(mask)):
                result = self.check(FakeAcl(self.core, [deny(mask)]))
                self.assertEqual(result["state"], "missing")
                self.assertIn("Remove the entry that denies", result["fix"])
                self.assertNotIn("--repair", result["fix"])
                self.assertNotIn("inheritance", result["fix"])
        acl = FakeAcl(self.core, [allow()])
        acl.blocked.add(str(self.core))
        unreadable_root = self.check(acl)
        acl = FakeAcl(self.core, [allow()])
        acl.blocked.add(str(self.version))
        unreadable_child = self.check(acl)
        for result, path in ((unreadable_root, self.core), (unreadable_child, self.version)):
            self.assertEqual(result["state"], "missing")
            self.assertEqual(result["problems"], [{"path": str(path), "reason": "not-listable"}])
            self.assertIn("your account can open", result["fix"])
            self.assertNotIn("--repair", result["fix"])
            self.assertNotIn("inheritance", result["fix"])
        self.assertEqual(self.repair(acl)["state"], "unreadable")

    def test_a_core_that_cannot_be_listed_is_not_granted(self):
        acl = FakeAcl(self.core)
        acl.blocked.add(str(self.core))
        result = self.repair(acl)
        self.assertEqual((result["state"], result["changed"]), ("failed", False))
        self.assertEqual((acl.grants, self.probes), ([], []))

    def test_a_grant_that_stops_reports_what_is_on_core_now(self):
        for error in (OSError("gone"), subprocess.TimeoutExpired("icacls", 600)):
            for sticks in (False, True):
                with self.subTest(error=type(error).__name__, wrote=sticks):
                    acl = FakeAcl(self.core, sticks=sticks)
                    acl.error = error
                    result = self.repair(acl)
                    self.assertEqual((result["state"], result["changed"]), ("failed", sticks))
                    self.assertIn("did not finish", result["detail"])
        self.assertEqual(self.probes, [])

    def test_only_twenty_problems_are_listed_and_all_are_counted(self):
        acl = FakeAcl(self.core, [allow()])
        for index in range(25):
            folder = self.version / ("folder%02d" % index)
            folder.mkdir()
            acl.own[str(folder)] = []
        result = self.check(acl)
        self.assertEqual((len(result["problems"]), result["problem_count"]), (20, 25))
        text = sandbox_access.human(result)
        self.assertEqual(text.count("does not inherit"), 20)
        self.assertIn("and 5 more", text)

    def test_the_caller_is_told_once_before_the_sandbox_read(self):
        told = []
        sandbox_access.repair(platform="win32", acl=FakeAcl(self.core), probe=self.probe("readable"),
                              folder_probe=self.folder_probe("readable"),
                              before_probe=lambda: told.append(len(self.probes)))
        self.assertEqual(told, [0])
        sandbox_access.repair(platform="win32", acl=FakeAcl(self.core, code=5), probe=self.probe("readable"),
                              before_probe=lambda: told.append(1))
        self.assertEqual(told, [0])

    def test_links_out_of_core_are_neither_listed_nor_followed(self):
        outside = self.tmp / "outside"
        outside.mkdir()
        (outside / "file").write_text("x", encoding="utf-8")
        link = self.version / "out"
        self.link(outside, link)
        acl = FakeAcl(self.core, [allow()])
        self.assertEqual(self.check(acl)["state"], "granted")
        self.assertEqual([path for path in acl.read if "outside" in path or path.startswith(str(link))], [])

    def test_what_the_sandbox_read_says_decides_the_state(self):
        for answer, state in (("unreadable", "unreadable"), ("not-setup", "not-set-up"),
                              ("unavailable", "unverified")):
            with self.subTest(answer=answer):
                result = self.repair(FakeAcl(self.core), answer)
                self.assertEqual((result["state"], result["changed"]), (state, True))
                self.assertNotIn(state, sandbox_access.OK_STATES)



class ToolFolderTest(AccessCase):
    """The two working folders, on a store whose parents the group cannot read."""

    def setUp(self):
        super().setUp()
        self.machine = paths.machine_id()
        self.data = paths.data_dir()
        self.parents = [self.data.parent, self.data, paths.machines_dir(), paths.machine_dir()]
        self.folders = [paths.tool_clarify_dir(), paths.tool_outputs_dir()]
        self.other = [paths.machine_dir() / "secrets", paths.machine_projects_dir()]
        for folder in self.other:
            folder.mkdir(parents=True)

    def blocked(self, **kwargs):
        """The group lists the folder above the store and nothing from ``data`` down."""
        acl = FakeAcl(self.core, [allow()], **kwargs)
        acl.own[str(self.data.parent)] = []
        return acl

    def test_check_reports_project_runs_as_the_only_ones_that_work_and_writes_nothing(self):
        acl = self.blocked()
        result = self.check(acl)
        tools = result["tool_folders"]
        self.assertEqual((result["state"], tools["state"], result["problems"]), ("missing", "missing", []))
        self.assertIn("Project runs work", result["detail"])
        self.assertEqual(result["fix"], "Run `devteam store access --repair`.")
        self.assertEqual(tools["paths"], [str(folder) for folder in self.folders])
        self.assertEqual({item["reason"] for item in tools["problems"]}, {"no-grant", "no-attributes"})
        self.assertEqual((acl.grants, acl.attribute_grants), ([], []))
        self.assertFalse(any(folder.exists() for folder in self.folders))
        text = sandbox_access.human(result)
        self.assertIn("folders of pre-run checks and runs with no project: missing", text)

    def test_repair_grants_the_two_folders_and_only_read_attributes_on_their_parents(self):
        acl = self.blocked()
        result = self.repair(acl)
        self.assertEqual((result["state"], result["changed"]), ("repaired", False))
        self.assertEqual((result["tool_folders"]["state"], result["tool_folders"]["changed"]), ("repaired", True))
        self.assertEqual([path for path, _ in acl.grants], [str(folder) for folder in self.folders])
        # The folder above data is listed by nobody here either; it is read through its parent's list right.
        self.assertEqual([path for path, _ in acl.attribute_grants], [str(path) for path in self.parents[1:]])
        self.assertTrue(all(folder.is_dir() for folder in self.folders))
        self.assertEqual(self.folder_probes, [("codex", str(self.folders[0]))])
        for folder in self.other:
            self.assertEqual(acl.entries(folder), [], folder.name)
        self.assertEqual([entry[2] for entry in acl.entries(self.data)], [sandbox_access.READ_ATTRIBUTES])
        again = self.repair(acl)
        self.assertEqual((again["state"], again["tool_folders"]["state"]), ("already-readable",) * 2)
        self.assertEqual((len(acl.grants), len(acl.attribute_grants)), (2, 3))
        self.assertEqual(self.check(acl)["state"], "granted")

    def test_the_devteam_folder_gets_read_attributes_only_when_its_parent_does_not_list_it(self):
        acl = self.blocked()
        acl.own[str(self.data.parent.parent)] = []
        acl.own[str(self.data.parent)] = []
        acl.own[str(self.core)] = [allow()]
        self.assertEqual(self.repair(acl)["state"], "repaired")
        self.assertEqual([path for path, _ in acl.attribute_grants], [str(path) for path in self.parents])
        self.assertNotIn(str(self.data.parent.parent), [path for path, _ in acl.attribute_grants + acl.grants])

    def test_a_machine_with_access_already_needs_nothing(self):
        acl = FakeAcl(self.core, [allow()])
        self.assertEqual(self.check(acl)["state"], "granted")
        self.assertEqual(self.repair(acl)["state"], "already-readable")
        self.assertEqual((acl.grants, acl.attribute_grants), ([], []))

    def test_a_deny_on_any_component_stops_every_grant_on_the_working_folders(self):
        for component in self.parents + self.folders:
            with self.subTest(component=component.name):
                for folder in self.folders:
                    folder.mkdir(exist_ok=True)
                acl = self.blocked()
                acl.own[str(component)] = [deny(0x2)] if component in self.folders else [deny(flags=0)]
                if component is self.parents[0]:
                    acl.own[str(self.core)] = [allow()]
                result = self.repair(acl)
                self.assertEqual((result["state"], result["tool_folders"]["state"]), ("failed", "failed"))
                self.assertIn({"path": str(component), "reason": "deny"}, result["tool_folders"]["problems"])
                self.assertEqual((acl.grants, acl.attribute_grants), ([], []))
                self.assertIn("Remove the entry that denies", result["fix"])
        self.assertEqual(self.folder_probes, [])

    def test_no_access_is_changed_at_or_through_a_link(self):
        outside = self.tmp / "outside"
        outside.mkdir()
        for component in (self.folders[0], self.folders[1], paths.machine_dir()):
            with self.subTest(component=component.name):
                if component.exists():
                    os.rename(str(component), str(self.tmp / "kept"))
                self.link(outside, component)
                acl = self.blocked()
                result = self.repair(acl)
                self.assertEqual(result["tool_folders"]["state"], "failed")
                self.assertIn({"path": str(component), "reason": "link"}, result["tool_folders"]["problems"])
                self.assertEqual((acl.grants, acl.attribute_grants), ([], []))
                paths.remove_link(component)
                if (self.tmp / "kept").exists():
                    os.rename(str(self.tmp / "kept"), str(component))

    def test_a_working_folder_on_a_network_path_is_not_changed(self):
        real = paths.realpath_normalized

        def resolved(path):
            return Path("\\\\server\\share\\x") if str(path) == str(self.data) else real(path)
        acl = self.blocked()
        with mock.patch.object(paths, "realpath_normalized", resolved), \
                mock.patch.object(sandbox_access, "validated_core", return_value=self.core):
            result = self.repair(acl)
        self.assertIn({"path": str(self.data), "reason": "network"}, result["tool_folders"]["problems"])
        self.assertEqual((acl.grants, acl.attribute_grants), ([], []))

    def test_every_component_is_held_from_before_the_first_grant_until_after_the_last_check(self):
        acl = self.blocked()
        self.assertEqual(self.repair(acl)["state"], "repaired")
        components = [str(path) for path in self.parents + self.folders]
        grants = [index for index, (event, path) in enumerate(acl.log) if event == "grant" and path in components]
        before, after = acl.log[:grants[0]], acl.log[grants[-1] + 1:]
        self.assertEqual([path for event, path in before if event == "hold"], components)
        self.assertEqual([path for event, path in before if event == "pin"], components[-2:])
        self.assertEqual([event for event, _ in acl.log[grants[0]:grants[-1]] if event in ("hold", "close")], [])
        # The last check comes first, then the handles go.
        closed = [index for index, (event, _) in enumerate(after) if event == "close"]
        checked = {path for event, path in after[:closed[0]] if event == "check"}
        self.assertEqual(checked, set(components))
        self.assertEqual(sorted(after[index][1] for index in closed), sorted(components))

    def test_a_link_is_refused_on_a_component_that_needs_no_grant(self):
        outside = self.tmp / "outside"
        outside.mkdir()
        self.folders[1].mkdir(exist_ok=True)
        os.rmdir(str(self.folders[1]))
        self.link(outside, self.folders[1])
        acl = FakeAcl(self.core, [allow()])
        result = self.check(acl)
        self.assertEqual((result["state"], result["tool_folders"]["state"]), ("missing", "missing"))
        self.assertIn({"path": str(self.folders[1]), "reason": "link"}, result["tool_folders"]["problems"])
        self.assertNotIn("--repair", result["fix"])
        result = self.repair(acl)
        self.assertEqual(result["tool_folders"]["state"], "failed")
        self.assertEqual((acl.grants, acl.attribute_grants, self.folder_probes), ([], [], []))

    def test_nothing_is_created_when_a_component_is_already_a_link(self):
        shutil.rmtree(str(paths.machine_dir()))
        outside = self.tmp / "outside"
        outside.mkdir()
        self.link(outside, paths.machine_dir())
        result = self.repair(self.blocked())
        self.assertEqual(result["tool_folders"]["state"], "failed")
        self.assertEqual(os.listdir(str(outside)), [])

    def test_a_second_name_of_a_file_stops_the_grant(self):
        secret = self.other[0] / "token"
        secret.write_text("x", encoding="utf-8")
        deep = self.folders[1] / "logo-kit" / "run"
        deep.mkdir(parents=True)
        os.link(str(secret), str(deep / "copy"))
        acl = self.blocked()
        for result in (self.check(acl), self.repair(acl)):
            tools = result["tool_folders"]
            self.assertIn({"path": str(deep / "copy"), "reason": "hard-link"}, tools["problems"])
            self.assertNotIn("--repair", result["fix"])
        self.assertEqual(tools["state"], "failed")
        self.assertEqual((acl.grants, acl.attribute_grants), ([], []))
        # A grant that is already there hands nothing new out: nothing is walked.
        self.assertEqual(self.check(FakeAcl(self.core, [allow()]))["state"], "granted")

    def test_the_walk_is_bounded_and_skips_what_disappears(self):
        folder = self.folders[0]
        folder.mkdir(exist_ok=True)
        (folder / "gone").write_text("x", encoding="utf-8")
        real = os.lstat

        def lstat(path, *args, **kwargs):
            if str(path).endswith("gone"):
                raise FileNotFoundError(path)
            return real(path, *args, **kwargs)
        with mock.patch.object(sandbox_access.os, "lstat", lstat):
            self.assertEqual(list(sandbox_access._hard_links(self.folders)), [])
        with mock.patch.object(sandbox_access, "MAX_WALK", 0):
            self.assertEqual(list(sandbox_access._hard_links(self.folders)), [(str(folder), "too-large")])

    def test_a_deny_of_anyone_that_the_grant_would_outrank_stops_it(self):
        other = "S-1-5-32-546"
        for folder in self.folders:
            folder.mkdir(exist_ok=True)
        for flags in (OI_CI, INHERITED | OI_CI):
            with self.subTest(flags=flags):
                acl = self.blocked()
                acl.own[str(self.folders[0])] = [deny(0x1, flags, other)]
                result = self.repair(acl)
                self.assertIn({"path": str(self.folders[0]), "reason": "deny"}, result["tool_folders"]["problems"])
                self.assertEqual((acl.grants, acl.attribute_grants), ([], []))
        # Delete is not among the rights granted, and what a run folder holds is below the grant.
        acl = self.blocked()
        acl.own[str(self.folders[0])] = [deny(0x10000, OI_CI, other)]
        acl.own[str(self.folders[0] / "tool" / "run" / ".git")] = [deny(RX, OI_CI, other)]
        self.assertEqual(self.repair(acl)["state"], "repaired")

    def test_parents_have_their_own_reason_and_no_folder_is_named_twice(self):
        self.folders[0].mkdir(exist_ok=True)
        result = self.check(self.blocked())
        reasons = {item["path"]: item["reason"] for item in result["tool_folders"]["problems"]}
        self.assertEqual({reasons[str(path)] for path in self.parents[1:]}, {"no-attributes"})
        self.assertEqual({reasons[str(path)] for path in self.folders}, {"no-grant"})
        text = sandbox_access.human(result)
        for path in self.folders:
            self.assertEqual(sum(line.strip().startswith(str(path) + ":") or line.strip() == str(path)
                                 for line in text.splitlines()), 1)

    def test_a_sandbox_that_is_not_set_up_at_the_folder_read_names_the_command(self):
        result = self.repair(self.blocked(), folder_answer="not-setup")
        self.assertIn("codex sandbox setup --elevated --current-user", result["fix"])

    def test_a_folder_path_powershell_cannot_work_in_is_not_granted(self):
        with mock.patch.object(headless, "unworkable_folder", return_value=True):
            acl = self.blocked()
            result = self.repair(acl)
        self.assertEqual(result["tool_folders"]["state"], "failed")
        self.assertIn("[ or ]", result["detail"])
        self.assertEqual((acl.grants, acl.attribute_grants, self.folder_probes), ([], [], []))

    def test_a_refused_or_interrupted_grant_is_reported_with_what_changed(self):
        for error, sticks, changed in ((None, True, False), (OSError("gone"), True, True)):
            with self.subTest(error=error):
                acl = self.blocked(code=0 if error else 5, sticks=sticks)
                acl.error = error
                result = self.repair(acl)
                self.assertEqual((result["state"], result["tool_folders"]["changed"]), ("failed", changed))
                self.assertIn("could not be set", result["detail"])
        self.assertEqual(self.folder_probes, [])

    def test_what_the_read_inside_a_folder_says_decides_the_state(self):
        for answer, state in (("unreadable", "unreadable"), ("not-setup", "not-set-up"),
                              ("unavailable", "unverified")):
            with self.subTest(answer=answer):
                result = self.repair(self.blocked(), folder_answer=answer)
                self.assertEqual((result["state"], result["tool_folders"]["state"]), (state, state))
                self.assertIn("Project runs work", result["detail"])

    def test_nothing_is_touched_when_core_is_not_readable(self):
        acl = self.blocked()
        result = self.repair(acl, answer="unreadable")
        self.assertEqual(result["tool_folders"]["state"], "skipped")
        self.assertEqual((acl.grants, acl.attribute_grants, self.folder_probes), ([], [], []))

    def test_a_machine_with_no_id_gets_one_from_repair_and_never_from_check(self):
        os.remove(str(paths.machine_id_file()))
        paths._MACHINE_ID_CACHE.clear()
        shutil.rmtree(str(paths.machines_dir()))
        acl = self.blocked()
        result = self.check(acl)
        self.assertEqual((result["state"], result["tool_folders"]["state"]), ("missing", "missing"))
        self.assertEqual(result["tool_folders"]["paths"], [])
        self.assertNotIn("no-machine-id", json.dumps(result))
        self.assertFalse(paths.machine_id_file().exists())
        self.assertFalse(paths.machines_dir().exists())
        self.assertEqual(self.check(FakeAcl(self.core, [allow()]))["state"], "granted")
        self.assertFalse(paths.machine_id_file().exists())
        self.assertEqual(self.repair(acl)["state"], "repaired")
        self.assertTrue(paths.tool_clarify_dir().is_dir())


class RefusalTest(AccessCase):
    def test_nothing_is_changed_when_there_is_no_version_to_verify_with(self):
        for gone in (self.target, paths.current_file()):
            with self.subTest(gone=gone.name):
                gone.unlink()
                acl = FakeAcl(self.core)
                with self.assertRaises(EnvError) as caught:
                    self.repair(acl)
                self.assertIn("no access was changed", caught.exception.message)
                self.assertEqual((acl.grants, self.probes), ([], []))
                # Reading stays possible.
                self.assertEqual(self.check(acl)["state"], "missing")

    def test_a_core_on_a_network_path(self):
        real = paths.realpath_normalized

        def resolved(path):
            return Path("\\\\server\\share\\core") if str(path) == str(self.core) else real(path)
        with mock.patch.object(paths, "realpath_normalized", resolved):
            self.refused("network path")

    def test_a_core_that_overlaps_the_default_data_folder(self):
        with mock.patch.object(paths, "default_data_dir", return_value=self.version):
            self.refused("overlap")

    def test_the_default_data_folder_ignores_the_store_override(self):
        self.assertNotIn(str(self.home), str(paths.default_data_dir()))
        self.assertEqual(paths.data_dir(), self.home / "data")

    def refused(self, fragment):
        acl = FakeAcl(self.core)
        for run in (self.check, self.repair):
            with self.assertRaises(EnvError) as caught:
                run(acl)
            self.assertIn(fragment, caught.exception.message)
        self.assertEqual(acl.grants, [])

    def test_a_missing_core(self):
        os.rename(str(self.core), str(self.tmp / "gone"))
        self.refused("does not exist")

    def test_a_core_that_is_a_link(self):
        os.rename(str(self.core), str(self.tmp / "real"))
        self.link(self.tmp / "real", self.core)
        self.refused("is a link or a junction")

    def test_a_core_that_overlaps_the_data_store(self):
        data = paths.data_dir()
        data.rmdir()
        for target in (self.core, self.version, self.home):
            with self.subTest(target=target.name):
                self.link(target, data)
                self.refused("overlap")
                paths.remove_link(data)

    def test_repair_is_refused_in_an_unattended_run(self):
        sandbox_access.refuse_unattended()
        os.environ[headless.UNATTENDED_ENV] = "1"
        with self.assertRaises(UsageError):
            sandbox_access.refuse_unattended()


class CliTest(AccessCase):
    def run_main(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        code = cli.main(list(argv), stdout=out, stderr=err)
        return code, out.getvalue()

    def test_the_exit_code_and_ok_follow_the_state(self):
        for state in ("granted", "already-readable", "repaired", "not-applicable", "missing", "unreadable",
                      "unverified", "not-set-up", "failed"):
            result = sandbox_access._result(state)
            with self.subTest(state=state), mock.patch.object(sandbox_access, "check", return_value=result):
                code, out = self.run_main("store", "access", "--json")
                self.assertEqual(code, 0 if state in sandbox_access.OK_STATES else 1)
                self.assertEqual(json.loads(out)["ok"], code == 0)

    def test_only_the_flag_repairs_and_an_unattended_run_cannot(self):
        result = sandbox_access._result("repaired")
        with mock.patch.object(sandbox_access, "repair", return_value=result) as repair, \
                mock.patch.object(sandbox_access, "check", return_value=result):
            self.run_main("store", "access", "--json")
            repair.assert_not_called()
            self.assertEqual(self.run_main("store", "access", "--repair", "--json")[0], 0)
            repair.assert_called_once_with(before_probe=None)
            os.environ[headless.UNATTENDED_ENV] = "1"
            self.assertEqual(self.run_main("store", "access", "--repair", "--json")[0], 2)
            repair.assert_called_once_with(before_probe=None)

    def test_a_person_is_told_the_check_may_take_long(self):
        def repair(before_probe):
            before_probe()
            return sandbox_access._result("repaired")
        with mock.patch.object(sandbox_access, "repair", repair):
            out, err = io.StringIO(), io.StringIO()
            self.assertEqual(cli.main(["store", "access", "--repair"], stdout=out, stderr=err), 0)
        self.assertIn("can take minutes", err.getvalue())
        self.assertNotIn("can take minutes", out.getvalue())

    def test_it_takes_no_path(self):
        self.assertEqual(self.run_main("store", "access", str(self.tmp), "--json")[0], 2)


def _real_group():
    if os.name != "nt":
        return None
    try:
        return sandbox_access.WindowsAcl().local_group_sid(GROUP)
    except OSError:
        return None


REAL_SID = _real_group()


def _icacls(*arguments):
    program = os.path.join(os.environ.get("SystemRoot", "C:\\Windows"), "System32", "icacls.exe")
    subprocess.run([program, *[str(argument) for argument in arguments], "/q"], check=True, capture_output=True)


def _junction_in_place(folder, target):
    """Turn the existing ``folder`` into a junction to ``target`` (FSCTL_SET_REPARSE_POINT); raises ``OSError``
    when it cannot be opened for writing or is not empty."""
    import ctypes
    import struct
    from ctypes import wintypes

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateFileW.restype = ctypes.c_void_p
    kernel.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
                                   wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p]
    kernel.DeviceIoControl.argtypes = [ctypes.c_void_p, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD,
                                       ctypes.c_void_p, wintypes.DWORD, ctypes.c_void_p, ctypes.c_void_p]
    kernel.CloseHandle.argtypes = [ctypes.c_void_p]
    substitute, shown = ("\\??\\" + str(target)).encode("utf-16-le"), str(target).encode("utf-16-le")
    names = substitute + b"\0\0" + shown + b"\0\0"
    data = struct.pack("<LHHHHHH", 0xA0000003, 8 + len(names), 0, 0, len(substitute), len(substitute) + 2,
                       len(shown)) + names
    handle = kernel.CreateFileW(str(folder), 0x40000000, 0x7, None, 3, 0x02200000, None)
    if handle == ctypes.c_void_p(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        returned = wintypes.DWORD()
        if not kernel.DeviceIoControl(handle, 0x900A4, data, len(data), None, 0, ctypes.byref(returned), None):
            raise ctypes.WinError(ctypes.get_last_error())
    finally:
        kernel.CloseHandle(handle)


@unittest.skipUnless(os.name == "nt", "Windows access lists")
class WindowsCallTest(unittest.TestCase):
    def test_a_name_that_is_no_local_group_resolves_to_nothing(self):
        acl = sandbox_access.WindowsAcl()
        self.assertIsNone(acl.local_group_sid("devteam-no-such-group"))
        self.assertIsNone(acl.local_group_sid(os.environ["USERNAME"]))

    def test_the_grant_is_icacls_by_full_path_and_by_sid(self):
        argv = sandbox_access.WindowsAcl().grant_argv("C:\\a & b\\core", SID)
        self.assertTrue(os.path.isabs(argv[0]) and argv[0].lower().endswith("\\system32\\icacls.exe"), argv[0])
        self.assertEqual(argv[1:], ["C:\\a & b\\core", "/grant", "*%s:(OI)(CI)(RX)" % SID, "/q"])


@unittest.skipUnless(REAL_SID, "needs Windows with the Codex sandbox group")
class RealAccessListTest(AccessCase):
    """On the throwaway store only: its access lists are changed, the machine's own never."""

    def setUp(self):
        super().setUp()
        # A folder name with what a shell would read as syntax, and an accent.
        # Python 3.12.4+ makes the temporary folder owner-only, older ones leave it inheriting %TEMP%: say
        # what the store sits under, so the result depends on neither.
        _icacls(self.tmp, "/grant", "*%s:(OI)(CI)(RX)" % REAL_SID)
        os.environ[paths.HOME_ENV] = str(self.tmp / "a & é store")
        self.core = paths.core_dir()
        self.version = self.core / "versions" / "9.9.9"
        self.target = self.version.joinpath("skills", *headless._HARNESS_FILE)
        self.target.parent.mkdir(parents=True)
        self.target.write_text("skill\n", encoding="utf-8")
        paths.current_file().write_text("9.9.9\n", encoding="utf-8")
        paths.data_dir().mkdir(parents=True)
        self.acl = sandbox_access.WindowsAcl()
        # A temporary folder may inherit the group's access from the profile: cut it, here only.
        _icacls(self.core, "/inheritance:d")
        _icacls(self.core, "/remove", "*" + REAL_SID, "/t")

    def group_entries(self, path):
        return [entry for entry in self.acl.entries(path) if entry[3] == REAL_SID]

    def others(self, path):
        return sorted(entry for entry in self.acl.entries(path) if entry[3] != REAL_SID)

    def test_the_grant_is_added_inherited_and_changes_nothing_else(self):
        data = paths.data_dir()
        before = (self.others(self.core), self.acl.entries(data))
        self.assertEqual(self.check(self.acl)["state"], "missing")
        self.assertEqual(self.repair(self.acl)["state"], "repaired")
        self.assertEqual([entry[:3] for entry in self.group_entries(self.core)], [(0, OI_CI, RX)])
        self.assertEqual([entry[:3] for entry in self.group_entries(self.target)], [(0, INHERITED, RX)])
        self.assertEqual((self.others(self.core), self.acl.entries(data)), before)
        with mock.patch.object(self.acl, "grant") as grant:
            self.assertEqual(self.repair(self.acl)["state"], "already-readable")
        grant.assert_not_called()

    def test_a_narrower_entry_gains_no_write_access_for_the_contents(self):
        _icacls(self.core, "/grant", "*%s:(W)" % REAL_SID)
        self.assertEqual(self.repair(self.acl)["state"], "repaired")
        self.assertEqual([entry[:3] for entry in self.group_entries(self.target)], [(0, INHERITED, RX)])
        # What was there is still there: the write right stays on the folder, and only on it.
        written = [flags for _kind, flags, mask, _who in self.group_entries(self.core) if mask & 0x2]
        self.assertEqual(written, [0])

    def test_a_folder_with_inheritance_off_is_found(self):
        _icacls(self.version, "/inheritance:d")
        result = self.repair(self.acl)
        self.assertEqual(result["state"], "unreadable")
        self.assertIn({"path": str(self.version), "reason": "not-inherited"}, result["problems"])
        self.assertEqual(self.group_entries(self.version), [])

    def test_a_deny_entry_is_found_and_nothing_is_granted_over_it(self):
        _icacls(self.core, "/deny", "*%s:(OI)(CI)(RX)" % REAL_SID)
        self.addCleanup(_icacls, self.core, "/remove:d", "*" + REAL_SID)
        before = self.acl.entries(self.core)
        result = self.repair(self.acl)
        self.assertEqual(result["state"], "failed")
        self.assertIn("deny", {item["reason"] for item in result["problems"]})
        self.assertEqual(self.acl.entries(self.core), before)

    def test_a_deny_on_the_parent_is_not_outranked_by_a_grant(self):
        parent = self.core.parent
        _icacls(parent, "/inheritance:d")
        _icacls(parent, "/remove", "*" + REAL_SID)
        _icacls(parent, "/deny", "*%s:(OI)(CI)(RX)" % REAL_SID)
        self.addCleanup(_icacls, parent, "/remove:d", "*" + REAL_SID)
        _icacls(self.core, "/inheritance:e")
        before = self.acl.entries(self.core)
        inherited = [entry for entry in self.group_entries(self.core) if entry[0] == sandbox_access.DENY]
        self.assertTrue(inherited and all(entry[1] & INHERITED for entry in inherited), before)
        result = self.repair(self.acl)
        self.assertEqual((result["state"], result["changed"]), ("failed", False))
        self.assertEqual(self.acl.entries(self.core), before)

    def blocked_store(self):
        """devteam's folder does not inherit and the group is not on it; the two working folders exist."""
        machine = paths.machine_id()
        _icacls(paths.data_dir().parent, "/inheritance:d")
        _icacls(paths.data_dir().parent, "/remove", "*" + REAL_SID, "/t")
        for folder in (paths.tool_clarify_dir(machine), paths.tool_outputs_dir(machine)):
            folder.mkdir(parents=True)
        secrets_dir = paths.machine_dir(machine) / "secrets"
        secrets_dir.mkdir()
        (secrets_dir / "token").write_text("x", encoding="utf-8")
        return machine, secrets_dir

    def test_nothing_can_be_swapped_for_a_link_between_the_checks_and_the_grants(self):
        # Without a handle held, the in-place swap works: the control for the refusals below.
        control = self.tmp / "control"
        control.mkdir()
        _junction_in_place(control, self.tmp)
        self.assertTrue(paths.is_link(control))
        paths.remove_link(control)

        machine, secrets_dir = self.blocked_store()
        components = [paths.data_dir().parent, paths.data_dir(), paths.machines_dir(), paths.machine_dir(machine),
                      paths.tool_clarify_dir(machine), paths.tool_outputs_dir(machine)]
        attempts, succeeded = [], []

        def attack():
            for component in components:
                for name, swap in (("rename", lambda: os.rename(str(component), str(component) + "-moved")),
                                   ("junction", lambda: _junction_in_place(component, secrets_dir))):
                    attempts.append(name)
                    try:
                        swap()
                        succeeded.append((name, component.name))
                    except OSError:
                        pass

        def attacked(real):
            def grant(path, sid):
                # The grant on `core` comes first and holds nothing: this is about the working folders.
                if Path(path) != self.core:
                    attack()
                return real(path, sid)
            return grant
        with mock.patch.object(self.acl, "grant", attacked(self.acl.grant)), \
                mock.patch.object(self.acl, "grant_attributes", attacked(self.acl.grant_attributes)):
            result = self.repair(self.acl)
        self.assertTrue(attempts)
        self.assertEqual(succeeded, [])
        # icacls still works with every handle held.
        self.assertEqual(result["tool_folders"]["state"], "repaired", result)
        for folder in components[-2:]:
            self.assertEqual(os.listdir(str(folder)), [], "the file held open in it is gone")
        for path in (secrets_dir, secrets_dir / "token"):
            self.assertEqual(self.group_entries(path), [])
        # And every handle is released.
        os.rename(str(components[-1]), str(components[-1]) + "-moved")

    def test_a_hard_link_into_a_working_folder_gets_the_secret_nothing(self):
        machine, secrets_dir = self.blocked_store()
        os.link(str(secrets_dir / "token"), str(paths.tool_outputs_dir(machine) / "copy"))
        result = self.repair(self.acl)
        self.assertEqual(result["tool_folders"]["state"], "failed")
        self.assertIn("hard-link", {item["reason"] for item in result["tool_folders"]["problems"]})
        self.assertEqual(self.group_entries(secrets_dir / "token"), [])

    def test_a_junction_left_inside_a_working_folder_gets_its_target_nothing(self):
        machine, secrets_dir = self.blocked_store()
        inside = paths.tool_outputs_dir(machine) / "run"
        inside.mkdir()
        _junction_in_place(inside, secrets_dir)
        self.addCleanup(paths.remove_link, inside)
        self.assertEqual(self.repair(self.acl)["tool_folders"]["state"], "repaired")
        for path in (secrets_dir, secrets_dir / "token"):
            self.assertEqual(self.group_entries(path), [])

    def test_an_inherited_deny_of_another_identity_is_not_outranked(self):
        machine, _secrets = self.blocked_store()
        # Guests: nobody running this is one, so the deny keeps nothing from the test itself.
        _icacls(paths.machine_dir(machine), "/deny", "*S-1-5-32-546:(OI)(CI)(RX)")
        self.addCleanup(_icacls, paths.machine_dir(machine), "/remove:d", "*S-1-5-32-546")
        result = self.repair(self.acl)
        self.assertEqual(result["tool_folders"]["state"], "failed")
        self.assertIn("deny", {item["reason"] for item in result["tool_folders"]["problems"]})
        self.assertEqual(self.group_entries(paths.tool_outputs_dir(machine)), [])

    def test_the_working_folders_and_their_parents_get_the_least_and_nothing_else_does(self):
        machine = paths.machine_id()
        data, home = paths.data_dir(), paths.data_dir().parent
        other = [paths.machine_dir(machine) / "secrets", paths.machine_dir(machine) / "projects"]
        for folder in other:
            folder.mkdir(parents=True)
        # The reported machine: devteam's folder does not inherit, and the group is not on it.
        _icacls(home, "/inheritance:d")
        _icacls(home, "/remove", "*" + REAL_SID, "/t")
        before = [self.others(path) for path in (data, paths.machine_dir(machine), *other)]

        self.assertEqual(self.check(self.acl)["tool_folders"]["state"], "missing")
        self.assertEqual(self.repair(self.acl)["tool_folders"]["state"], "repaired")

        for folder in (data, paths.machines_dir(), paths.machine_dir(machine)):
            entries = self.group_entries(folder)
            self.assertEqual([entry[:2] for entry in entries], [(0, 0)], folder.name)
            mask = entries[0][2]
            self.assertTrue(mask & sandbox_access.READ_ATTRIBUTES)
            # Read attributes, and at most the right to wait on the handle: no list, read or write.
            self.assertEqual(mask & ~(sandbox_access.READ_ATTRIBUTES | 0x100000), 0, hex(mask))
        for folder in (paths.tool_clarify_dir(), paths.tool_outputs_dir()):
            self.assertEqual([entry[:3] for entry in self.group_entries(folder)], [(0, OI_CI, RX)], folder.name)
        for folder in (home, *other):
            self.assertEqual(self.group_entries(folder), [], folder.name)
        self.assertEqual([self.others(path) for path in (data, paths.machine_dir(machine), *other)], before)
        state = [self.acl.entries(path) for path in (data, paths.machine_dir(machine), paths.tool_clarify_dir())]
        self.assertEqual(self.repair(self.acl)["state"], "already-readable")
        self.assertEqual([self.acl.entries(path) for path in
                          (data, paths.machine_dir(machine), paths.tool_clarify_dir())], state)


if __name__ == "__main__":
    unittest.main()
