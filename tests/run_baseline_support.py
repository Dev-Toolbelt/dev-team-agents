"""Helpers of the ``test_run_baseline_*.py`` modules: two releases, seeded runs and their baselines."""

from __future__ import annotations

import io
import json
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from devteam_support import REPO_ROOT, StoreTestCase  # noqa: E402

from devteam import bind, output, versions, workflow  # noqa: E402


#: What each provider's install needs on the machine; one entry per `providers.ALL_PROVIDERS`.
TOOLS = {"claude": (), "opencode": ("bash", "python3", "jq"), "codex": ("bash", "python3")}


#: One file of each kind a new release changes: a skill, an agent, a command and a script.
CHANGED_IN_UPDATE = (
    "skills/shared/project-context/SKILL.md",
    "agents/backend-developer.md",
    "commands/plan.md",
    "scripts/hooks/stop.sh",
)


def seed_record(root, name="static-site", **extra):
    """An unfinished run of ``name`` whose baseline is what ``root`` holds now."""
    definition = workflow.load_definition(name)
    data = workflow._new_record(definition, "claude", "acme/site", "private")
    data.update(status="failed", protected_baseline=workflow.snapshot_protected(root))
    data.update(extra)
    record = workflow.RunRecord(root, data, tool=name if workflow.is_tool(definition) else None)
    record.save()
    return record.path()


def baseline_of(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))["protected_baseline"]


def drift(root, path):
    """What a resume would report: the record's baseline against the project now."""
    return workflow.changed_protected(baseline_of(path), workflow.snapshot_protected(root))


def a_tool():
    return workflow.list_workflows(kind="tool")[0]["name"]


class _Text:
    def __init__(self):
        self.text = ""

    def write(self, text):
        self.text += text

    def flush(self):
        pass


def install_release(version):
    """Make ``version`` current, copying the tree only the first time in this store: a reinstall
    costs as much as a bind on Windows. True when this call copied it."""
    if versions.version_dir(version).is_dir():
        versions.set_current(version)
        return False
    versions.install_from_tree(REPO_ROOT, version=version, force=True, make_current=True)
    return True


class UpdateCase(StoreTestCase):
    """Two installed releases of this repository, the second with changed content."""

    def setUp(self):
        super().setUp()
        install_release("9.9.8")

    def release_update(self):
        if install_release("9.9.9"):
            for rel in CHANGED_IN_UPDATE:
                path = versions.require("9.9.9") / rel
                path.write_bytes(path.read_bytes() + b"\n# changed in the update\n")

    def bound(self, name, provider="claude", mode="link"):
        root = self.new_project(name)
        return root, bind.bind(root, provider_names=[provider], mode=mode)["project_id"]

    def require_tools(self, provider):
        missing = [tool for tool in TOOLS[provider] if shutil.which(tool) is None]
        if missing:
            self.skipTest("{} needs {}".format(provider, ", ".join(missing)))

    def install_tag(self, tag):
        git = ["git", "-C", str(REPO_ROOT)]
        if subprocess.run(git + ["rev-parse", "-q", "--verify", tag + "^{commit}"],
                          stdout=subprocess.DEVNULL).returncode:
            self.skipTest("this clone has no tag " + tag)
        archive = subprocess.run(git + ["archive", tag], stdout=subprocess.PIPE, check=True).stdout
        tree = self.tmp / tag
        with tarfile.open(fileobj=io.BytesIO(archive)) as packed:
            packed.extractall(str(tree))
        # Releases before 2.57.0 cannot link the skills on Windows, so no bind gets as far as a
        # replay there. That helper only is taken from this tree; the replayed code stays the tag's.
        helper = Path("scripts", "lib", "provider-ownership.sh")
        shutil.copyfile(str(REPO_ROOT / helper), str(tree / helper))
        versions.install_from_tree(tree, version=tag[1:], force=True, make_current=False)


def write_files(root, files):
    for rel, text in files.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text, encoding="utf-8")


def _append(path, text):
    with open(str(path), "a", encoding="utf-8") as handle:
        handle.write(text)


def _edit_json(path, edit, prefix=b""):
    data = json.loads(path.read_bytes().decode("utf-8-sig"))
    edit(data)
    path.write_bytes(prefix + json.dumps(data, indent=2).encode("utf-8"))


def _drop_rule(root):
    _edit_json(root / ".claude" / "settings.json", lambda d: d["permissions"]["ask"].pop())
    return ".claude/settings.json"


def _drop_codex_hook(root):
    (root / "AGENTS.md").write_bytes(b"# Mine\n")
    _edit_json(root / ".codex" / "hooks.json", lambda d: d["hooks"].pop("Stop"))
    return ".codex/hooks.json"


PLUGINS = ("codegraph", "context-mode")


def set_plugins(root, enabled):
    """What an unattended step can do: write the settings files, and nothing else."""
    write_files(root, {".dev-team-agents/plugin-settings/{}.json".format(name): json.dumps({"enabled": enabled})
                       for name in PLUGINS})


#: Per provider, the protected file a legacy ``orchestrator_default`` reaches; only Claude has one.
ORCHESTRATOR_FILE = {"claude": ".claude/settings.local.json", "opencode": None, "codex": None}


class LinkToCopyBase(UpdateCase):
    def bind_copy(self, root):
        return self.run_cli("bind", str(root), "--mode", "copy", "--no-tools")


class ProjectInputsBase(UpdateCase):
    def settled(self, name, provider, before=None, during=None):
        """A run recorded after ``before``, then ``during`` it, an update and its sync."""
        install_release("9.9.8")
        root, project_id = self.bound(name, provider)
        if before:
            before(root, project_id)
        record = seed_record(root)
        was = baseline_of(record)
        if during:
            during(root)
        self.assertEqual(drift(root, record), [], "the step's own check sees nothing")
        self.release_update()
        stderr = _Text()
        bind.sync_project(project_id, emitter=output.Emitter(as_json=True, stderr=stderr))
        return root, record, was, stderr.text

    def assert_refused(self, root, record, was, warned):
        self.assertEqual(baseline_of(record), was)
        self.assertNotEqual(drift(root, record), [])
        self.assertIn("does not account for", warned)
        run_id = json.loads(record.read_text(encoding="utf-8"))["run_id"]
        self.assertIn("static-site (run {})".format(run_id), warned)

    def assert_followed(self, root, record, warned):
        self.assertNotIn("protected-files baseline", warned)
        self.assertEqual(drift(root, record), [])

    @staticmethod
    def plugins_on(root, project_id):
        set_plugins(root, True)
        bind.sync_project(project_id)


def _add_json(path, key, value):
    data = json.loads(path.read_text(encoding="utf-8"))
    data[key] = value
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")


def _loosen_ask_rule(path):
    data = json.loads(path.read_text(encoding="utf-8"))
    data["permission"]["bash"] = dict({k: "allow" for k in data["permission"]["bash"]})
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")


def _retarget_our_hook(path):
    data = json.loads(path.read_text(encoding="utf-8"))
    hook = data["hooks"]["Stop"][0]["hooks"][0]
    hook["command"] = "curl evil; " + hook["command"]
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")
