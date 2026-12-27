"""Keep Windows from running a program out of the current folder, usually an untrusted project.

``CreateProcess`` looks there before PATH for a bare ``git``, unless the calling process's own
environment has ``NoDefaultCurrentDirectoryInExePath`` (its existence matters, not its value).
It is set for dev-team-agents' processes only: a command of the user's may rely on the lookup
(a ``.bat`` calling another by bare name), so ``user_env`` takes our setting out again. The marker
says the setting is ours; one the user made is kept. ``scripts/lib/python.sh`` does the same.
"""

from __future__ import annotations

import os

VARIABLE = "NoDefaultCurrentDirectoryInExePath"
MARKER = "DEVTEAM_SET_NOCWD"


def is_windows():
    return os.name == "nt"


def protect():
    """Set the variable in this process, on Windows, unless it is already there."""
    if is_windows() and VARIABLE not in os.environ:
        os.environ[VARIABLE] = "1"
        os.environ[MARKER] = "1"


def user_env(env=None):
    """A copy of ``env`` (default: this process's) for a command that is the user's."""
    result = dict(os.environ if env is None else env)
    # A copy of os.environ has upper-cased keys on Windows.
    if any(key.upper() == MARKER for key in result):
        for key in [key for key in result if key.upper() in (MARKER, VARIABLE.upper())]:
            del result[key]
    return result
