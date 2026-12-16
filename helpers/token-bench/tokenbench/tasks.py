"""Task definitions and scoring. A task is a directory under ``fixtures/``.

``task.json`` holds the command, its argument text and the scoring rules; ``base/`` is committed
on ``main``; ``change/`` (optional) is overlaid and committed on a feature branch; ``hidden/``
(optional) never enters the project and is run against a copy of it after the session.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

FIXTURES = Path(__file__).resolve().parent.parent / "fixtures"
FEATURE_BRANCH = "feature/bench-change"
CHECK_TIMEOUT_SECONDS = 120
_IGNORED = {"__pycache__", ".DS_Store"}


def load_tasks(fixtures=FIXTURES, only=None):
    tasks = []
    for path in sorted(Path(fixtures).iterdir()):
        spec_file = path / "task.json"
        if not spec_file.is_file():
            continue
        task = json.loads(spec_file.read_text(encoding="utf-8"))
        if "model-identity" in task.get("required_skills", []):
            raise ValueError("{}: model-identity is deprecated and cannot be a required skill".format(path.name))
        task["id"] = path.name
        task["dir"] = path
        tasks.append(task)
    if only:
        unknown = sorted(set(only) - {task["id"] for task in tasks})
        if unknown:
            raise ValueError("unknown task(s): {}".format(", ".join(unknown)))
        tasks = [task for task in tasks if task["id"] in only]
    return tasks


def digest(task):
    """Content hash of everything that defines a task; runs with different digests never compare."""
    sha = hashlib.sha256()
    root = Path(task["dir"])
    for path in sorted(root.rglob("*")):
        rel = path.relative_to(root)
        if path.is_file() and not _IGNORED & set(rel.parts):
            sha.update(rel.as_posix().encode() + b"\0" + path.read_bytes() + b"\0")
    return sha.hexdigest()[:16]


def _git(project, *args):
    env = dict(
        os.environ,
        GIT_AUTHOR_NAME="bench", GIT_AUTHOR_EMAIL="bench@example.invalid",
        GIT_COMMITTER_NAME="bench", GIT_COMMITTER_EMAIL="bench@example.invalid",
        GIT_AUTHOR_DATE="2026-01-01T00:00:00Z", GIT_COMMITTER_DATE="2026-01-01T00:00:00Z",
        GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_SYSTEM=os.devnull,
    )
    return subprocess.run(
        ["git"] + list(args), cwd=str(project), env=env, check=True,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True,
    ).stdout


def _copy_tree(source, target):
    shutil.copytree(
        str(source), str(target), dirs_exist_ok=True, ignore=shutil.ignore_patterns(*_IGNORED)
    )


def materialize(task, project):
    """Create the task's git project at ``project`` (which must not exist)."""
    project = Path(project)
    project.mkdir(parents=True)
    _copy_tree(Path(task["dir"]) / "base", project)
    _git(project, "init", "-q", "-b", "main", ".")
    _git(project, "add", "-A")
    _git(project, "commit", "-qm", "initial")
    change = Path(task["dir"]) / "change"
    if change.is_dir():
        _git(project, "checkout", "-qb", FEATURE_BRANCH)
        _copy_tree(change, project)
        _git(project, "add", "-A")
        _git(project, "commit", "-qm", task.get("change_message", "add change"))
    return project


def defect_recall(defects, texts):
    """``{defect id: caught}``. Caught means the file is named in the output and one paragraph
    or table row matches one of the defect's patterns."""
    whole = "\n\n".join(texts)
    chunks = []
    for block in re.split(r"\n\s*\n", whole):
        lines = block.splitlines()
        rows = [line for line in lines if line.lstrip().startswith("|")]
        chunks.extend(rows)
        rest = "\n".join(line for line in lines if not line.lstrip().startswith("|"))
        if rest.strip():
            chunks.append(rest)
    caught = {}
    for defect in defects:
        named = Path(defect["file"]).name.lower() in whole.lower()
        caught[defect["id"]] = named and any(
            re.search(pattern, chunk, re.IGNORECASE) for chunk in chunks for pattern in defect["patterns"]
        )
    return caught


def _run_check(argv, cwd, hidden):
    argv = [sys.executable if part == "{python}" else part.replace("{hidden}", str(hidden)) for part in argv]
    env = {key: os.environ[key] for key in ("PATH", "TMPDIR", "SYSTEMROOT") if key in os.environ}
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    try:
        done = subprocess.run(
            argv, cwd=str(cwd), env=env, timeout=CHECK_TIMEOUT_SECONDS,
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
    except (subprocess.TimeoutExpired, OSError):
        return False
    return done.returncode == 0


def run_hidden_checks(task, project):
    """``{check name: passed}`` against a scratch copy of ``project``.

    A check with ``overlay`` copies that ``hidden/`` subdirectory over the copy first;
    ``expect: fail`` inverts it (a mutant the agent-written tests must reject).
    """
    results = {}
    for check in task.get("hidden_checks", []):
        with tempfile.TemporaryDirectory(prefix="token-bench-check-") as tmp:
            copy = Path(tmp) / "project"
            shutil.copytree(
                str(project), str(copy), symlinks=True,
                ignore=shutil.ignore_patterns(".git", ".claude", ".dev-team-agents", *_IGNORED),
            )
            if check.get("overlay"):
                _copy_tree(Path(task["dir"]) / "hidden" / check["overlay"], copy)
            passed = _run_check(check["argv"], copy, Path(task["dir"]) / "hidden")
            results[check["name"]] = (not passed) if check.get("expect") == "fail" else passed
    gate = [c["name"] for c in task.get("hidden_checks", []) if c.get("gate")]
    if gate and not all(results[name] for name in gate):
        # A failing gate voids the other checks: tests that fail on correct code "kill" every mutant.
        results = {name: False for name in results}
    return results
