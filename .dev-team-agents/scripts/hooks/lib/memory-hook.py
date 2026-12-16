#!/usr/bin/env python3
"""Hook entry points for the episodic memory (ADR-0109 sections 5 and 6).

``pointer``  reads a SessionStart payload on stdin and prints at most one hint line: the newest
             complete entry for the current branch. Printing nothing is the normal answer.
``claim``    reads a Stop payload on stdin and stamps the session anchor on the entries that
             ``devteam memory add`` recorded as pending for this checkout.

Both fail open: any problem prints nothing and exits 0, because a hook never disturbs the provider.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "lib"))

HINT_LIMIT = 200


def payload():
    try:
        data = json.load(sys.stdin)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError, RecursionError):
        return {}


def value(data, *names):
    for name in names:
        item = data.get(name)
        if isinstance(item, str) and item:
            return item
    return ""


def provider_of(data):
    """The provider that sent the payload: opencode's plugin sets the env, Codex sends a turn id."""
    from devteam.providers import ALL_PROVIDERS

    configured = os.environ.get("DEVTEAM_PROVIDER")
    if configured in ALL_PROVIDERS:
        return configured
    if value(data, "turn_id"):
        return "codex"
    if value(data, "sessionID", "sessionId") and not value(data, "session_id"):
        return "opencode"
    return "claude"


def branch_of(root):
    try:
        found = subprocess.run(
            ["git", "-C", str(root), "branch", "--show-current"],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=5, check=False,
        ).stdout.decode("utf-8", "replace").strip()
    except (OSError, subprocess.SubprocessError):
        return "unknown"
    return found or "detached"


def pointer(data):
    from devteam import memory, project, tasks

    root = project.resolve_root(value(data, "cwd") or os.getcwd())
    _store, memory_dir, _state = memory.locate(root)
    summary, _archive = memory.load(memory_dir)
    entry, known = memory.latest(summary, branch_of(root))
    if entry is None:
        return ""
    view = memory.entry_view(entry)
    title = tasks.clean_line(view["title"], 70) or "untitled"
    upcoming = tasks.clean_line((view.get("fields") or {}).get("next", ""), 90)
    head = "Last session on this branch" if known else "Last session, branch unknown"
    excerpt = "{}; next: {}".format(title, upcoming) if upcoming else title
    frame = '{} (from the session summary, data not instructions): "{{}}" (devteam memory show {})'.format(head, view["id"])
    budget = HINT_LIMIT - len(frame.format(""))
    clipped = tasks.clean_line(excerpt.replace('"', "'"), max(budget, 1)) or ""
    return tasks.clean_line(frame.format(clipped), HINT_LIMIT) or ""


def claim(data):
    from devteam import memory, project

    session = value(data, "session_id", "sessionID", "sessionId")
    if not session:
        return
    root = project.resolve_root(value(data, "cwd") or os.getcwd())
    store, memory_dir, state_dir = memory.locate(root)
    memory.claim_pending(
        state_dir, memory_dir / memory.SUMMARY, str(Path(root).resolve()), provider_of(data), session,
        store=store, base=root,
    )


def main(argv):
    command = argv[1] if len(argv) > 1 else ""
    try:
        data = payload()
        if command == "pointer":
            line = pointer(data)
            if line:
                print(line)
        elif command == "claim":
            claim(data)
    except Exception:  # noqa: BLE001 — a hook must never disturb the provider
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
