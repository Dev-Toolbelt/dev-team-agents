"""The three texts of the compact rule a release ever wrote, marker line included.

``scripts/install.sh``, the health check and the shipped template wrote them before the checkpoint rule
replaced them. ``instruction_setup.LEGACY_COMPACT_BLOCKS`` holds their digests; a test checks that each
digest has a fixture here, so a typo in a fixture cannot hide a gap in the list.
"""

MARKER = "<!-- dev-team-agents: pre-compact-auto-summary -->"

_STEP_ONE = {
    "install-dev-team-agents-path": (
        "1. Write the session summary entry at the top of `.dev-team-agents/user-data/session-summary.md` "
        "using the format:"
    ),
    "install-claude-path": (
        "1. Write the session summary entry at the top of `.claude/user-data/session-summary.md` "
        "using the format:"
    ),
    "template-memory-dir": (
        "1. Read `.dev-team-agents/memory-dir` to find the session summary path (resolves to "
        "`.dev-team-agents/user-data/session-summary.md` on layout 1, "
        "`data/projects/<project_id>/session-summary.md` on layout 2). "
        "Write a new entry at the top using this format:"
    ),
}


def _lines(step_one):
    return [
        MARKER,
        "# Pre-compact Hook — Auto Session Summary",
        'When `/compact` is blocked by the `pre-compact.sh` hook with the message "SESSION SUMMARY REQUIRED '
        '(pre-compact)", do the following **automatically, without asking the user**:',
        "",
        step_one,
        "   ```",
        "   ## YYYY-MM-DD HH:MM:SS | [brief task title]",
        "   **Done**: what was implemented or changed",
        "",
        "   **Decisions**: key choices made and why",
        "",
        "   **Next**: what remains or is recommended next",
        "",
        "   ---",
        "   ```",
        "   - Use today's date and current time",
        "   - Base the content on the current conversation context",
        "   - Always write in English",
        '2. After writing, tell the user: "Session summary written. Run `/compact` again to proceed."',
        "",
        "Do not ask for confirmation. Do not wait for user input. Write and notify immediately.",
    ]


#: ``{label: [marker line, ..., end line]}``, 21 lines each.
VARIANTS = {label: _lines(step) for label, step in _STEP_ONE.items()}
