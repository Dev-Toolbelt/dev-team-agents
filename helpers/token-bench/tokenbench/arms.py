"""An arm is a commit of this repository, installed as the core of a throwaway devteam store."""

from __future__ import annotations

import os
import re
import subprocess
import sys
import tarfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
BASELINE_COMMIT = "9525f21"


def resolve(spec, repo=REPO_ROOT):
    """``(name, full sha)`` from ``name=<rev>``."""
    name, _, rev = spec.partition("=")
    if not name or not rev or not name.replace("-", "").replace("_", "").isalnum():
        raise ValueError("an arm is written name=<git rev>, got {!r}".format(spec))
    done = subprocess.run(
        ["git", "rev-parse", "--verify", "--quiet", rev + "^{commit}"], cwd=str(repo),
        stdout=subprocess.PIPE, universal_newlines=True,
    )
    if done.returncode != 0:
        raise ValueError("{!r} is not a commit in {}".format(rev, repo))
    return name, done.stdout.strip()


def extract(sha, target, repo=REPO_ROOT):
    """The tree of ``sha`` under ``target``. Uncommitted changes never reach an arm."""
    target = Path(target)
    if (target / ".complete").exists():
        return target
    target.mkdir(parents=True, exist_ok=True)
    archive = target.parent / (target.name + ".tar")
    subprocess.run(["git", "archive", "-o", str(archive), sha], cwd=str(repo), check=True)
    with tarfile.open(str(archive)) as tar:
        tar.extractall(str(target))
    archive.unlink()
    (target / ".complete").write_text(sha + "\n", encoding="utf-8")
    return target


def _devteam(tree, store, *args):
    env = dict(os.environ, DEVTEAM_HOME=str(store), DEVTEAM_PLATFORM="linux")
    env.pop("DEVTEAM_MACHINE_ID", None)
    done = subprocess.run(
        [sys.executable, str(Path(tree) / "scripts" / "cli" / "devteam")] + list(args) + ["--json"],
        env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        universal_newlines=True, timeout=180,
    )
    if done.returncode != 0:
        raise RuntimeError("devteam {} failed ({}): {}".format(
            " ".join(args), done.returncode, (done.stderr or done.stdout)[-800:]
        ))


def apply_routing_line(tree, project):
    """Append the plain-language sentence of the arm's routing template, if it has one.

    ``bind`` never writes the routing section (setup does), so without this a routing-line
    change would not reach the session. Arms without the sentence are untouched.
    """
    template = Path(tree) / "skills" / "shared" / "auto-routing" / "SKILL.md"
    if not template.is_file():
        return
    found = re.search(r"Replies use plain words:[^\n]*", template.read_text(encoding="utf-8"))
    if found:
        with open(str(Path(project) / "CLAUDE.md"), "a", encoding="utf-8") as handle:
            handle.write("\n" + found.group(0) + "\n")


def prepare(tree, store, project, provider):
    """A fresh store holding only ``tree`` as its core, with ``project`` bound to it.

    Returns ``(core directory, shim directory)``; the shim puts the arm's own ``devteam`` first
    on the session's PATH, so hooks never reach the CLI installed on the machine.
    """
    store = Path(store)
    store.mkdir(parents=True)
    _devteam(tree, store, "store", "install", "--from", str(tree), "--activate")
    # A self-update mid-benchmark would replace the pinned core.
    _devteam(tree, store, "prefs", "set", "auto_update", "false", "--scope", "global")
    _devteam(tree, store, "prefs", "set", "telemetry", "false", "--scope", "global")
    _devteam(tree, store, "bind", str(project), "--provider", provider, "--no-tools")
    apply_routing_line(tree, project)
    shim = store / "bench-bin"
    shim.mkdir()
    launcher = shim / "devteam"
    launcher.write_text(
        '#!/bin/sh\nexec "{}" "{}" "$@"\n'.format(sys.executable, Path(tree) / "scripts" / "cli" / "devteam"),
        encoding="utf-8",
    )
    launcher.chmod(0o755)
    return store / "core", shim
