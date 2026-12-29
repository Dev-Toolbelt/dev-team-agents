"""``devteam store access`` (ADR-0137 § 6): every state and refusal, and the grant on a real access list.

Most tests replace the Windows calls with :class:`FakeAcl` and the sandbox read with a stub. The real-ACL
tests change only throwaway folders, and are skipped off Windows or without the Codex sandbox group.
"""

import io
import json
import os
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


class FakeAcl:
    """Every path inherits ``core``'s entry unless ``own`` says otherwise."""

    def __init__(self, core, entries=(), sid=SID, code=0, sticks=True):
        self.core, self.sid, self.code, self.sticks = str(core), sid, code, sticks
        self.own = {self.core: list(entries)}
        self.grants, self.read = [], []
        self.blocked, self.error = set(), None

    def local_group_sid(self, name):
        assert name == GROUP
        return self.sid

    def entries(self, path):
        self.read.append(str(path))
        if str(path) in self.blocked:
            raise OSError("access denied")
        if str(path) in self.own:
            return list(self.own[str(path)])
        inherited = [entry for entry in self.own[self.core] if entry[1] & 0x3]
        return [(kind, INHERITED, mask, who) for kind, _flags, mask, who in inherited]

    def grant(self, path, sid):
        self.grants.append((str(path), sid))
        if not self.code and self.sticks:
            self.own[self.core].append(allow(sid=sid))
        if self.error:
            raise self.error
        return self.code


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
        self.probes = []
        patcher = mock.patch.dict(os.environ)
        patcher.start()
        self.addCleanup(patcher.stop)
        os.environ.pop(headless.UNATTENDED_ENV, None)

    def probe(self, answer):
        def run(provider, target, platform=None, table=None):
            self.probes.append((provider, str(target)))
            return answer
        return run

    def repair(self, acl, answer="readable"):
        return sandbox_access.repair(platform="win32", acl=acl, probe=self.probe(answer))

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
                              before_probe=lambda: told.append(len(self.probes)))
        self.assertEqual(told, [0])
        sandbox_access.repair(platform="win32", acl=FakeAcl(self.core, code=5), probe=self.probe("readable"),
                              before_probe=lambda: told.append(1))
        self.assertEqual(told, [0])

    def test_success_says_it_covers_core_only(self):
        self.assertIn("covers core only", self.repair(FakeAcl(self.core))["detail"])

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


if __name__ == "__main__":
    unittest.main()
