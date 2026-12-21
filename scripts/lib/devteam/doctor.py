"""Diagnose the store and a project's bind, and reconcile identity.

Findings are reported; only two repairs happen, and both are additive: pointing
an existing registry entry at a directory that moved, and re-binding artifacts
that are missing or point at the wrong version. Nothing here deletes.
"""

from __future__ import annotations

import datetime
import json
import os
import re
import shutil
import sys
from pathlib import Path

from . import bind as bind_module
from . import detect as detect_module
from . import machine as machine_module
from . import provider_binary
from .errors import ConflictError, EnvError
from . import memory as memory_module
from . import creds, credentials_local, hooks, integrations, jsonio, migrate, paths, permissions, plugin_instructions, plugin_mcp, plugins as plugins_module, prefs, project, registry, versions
from .lock import store_lock
from . import providers as providers_module

OK = "ok"
WARN = "warn"
FAIL = "fail"
#: Advisory only: never counts toward the overall status or the exit code.
INFO = "info"


def _points_into(target, version):
    r"""True when a link target lives inside ``versions/<version>/``.

    A substring test (`version not in target`) false-negatives whenever the store
    path itself contains the version string, so compare by path components.

    ``paths.realpath_normalized`` rather than a bare ``os.path.realpath`` matters
    on Windows: ``target`` is read back with ``os.readlink``, which always carries
    the ``\\?\`` extended prefix, while ``expected_root`` is a plain path that
    does not reliably pick the same prefix up from ``realpath`` — comparing the
    two unnormalized reports a perfectly healthy bind as pointing at the wrong
    version.
    """
    expected_root = paths.version_dir(version)
    try:
        resolved = paths.realpath_normalized(target)
        root = paths.realpath_normalized(expected_root)
        resolved.relative_to(root)
        return True
    except (ValueError, OSError):
        return False


def _shown(matcher):
    """A matcher read from the repository, safe to print: ``None`` as words, else its ``repr`` cut to 200."""
    if matcher is None:
        return "no matcher"
    text = repr(matcher)
    return text if len(text) <= 200 else text[:200] + "..."


#: A skill body named by path in an agent or a command: the canonical
#: `.dev-team-agents/skills/…/SKILL.md`, and the bare `skills/…/SKILL.md` older text uses.
#: A provider's own folder (`.claude/skills/…`) and a placeholder (`<name>`) do not match.
_SKILL_REFERENCE = re.compile(
    r"(?<![\w./-])(?:\.dev-team-agents/)?skills/((?:[A-Za-z0-9_-]+/)+SKILL\.md)"
)


def _skill_path_findings(root, version):
    """Whether every skill the version's agents and commands load by path resolves here.

    Every provider's agents and commands are rendered from these two trees and read the
    same `.dev-team-agents/skills/`, so one scan answers for all of them.
    """
    version_dir = paths.version_dir(version)
    cited = set()
    for tree in ("agents", "commands"):
        for source in sorted((version_dir / tree).glob("*.md")):
            try:
                text = source.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                continue
            cited.update(_SKILL_REFERENCE.findall(text))
    if not cited:
        return []
    skills = Path(root) / project.PROJECT_DIR / "skills"
    unresolved = sorted(rel for rel in cited if not (skills / rel).is_file())
    if not unresolved:
        return [_finding(OK, "skills", "{} skill path(s) named by agents and commands resolve".format(len(cited)))]
    shown = ", ".join(unresolved[:3]) + (", ..." if len(unresolved) > 3 else "")
    return [
        _finding(
            WARN,
            "skills",
            "{} of {} skill path(s) named by agents and commands do not resolve under {}/skills/: {}".format(
                len(unresolved), len(cited), project.PROJECT_DIR, shown
            ),
            "Run `devteam sync`.",
        )
    ]


def _ask_rule_findings(root, bound, manifest):
    """Whether a write through `integration call` still asks the user, per provider (ADR-0032)."""
    findings = []
    sync_hint = "Run `devteam sync` to write them again."
    if "claude" in bound or manifest.get("mode") == "vendored":
        missing = hooks.missing_ask_rules(root)
        if missing:
            findings.append(_finding(
                WARN, "permissions",
                "{} integration-write ask rule(s) missing from {}".format(len(missing), hooks.SETTINGS_FILE),
                sync_hint + " Without them a write through `devteam integration call` runs without your approval.",
            ))
        else:
            findings.append(_finding(OK, "permissions", "integration writes ask before running (Claude Code)"))
    if "opencode" in bound:
        path = root / ".opencode" / "opencode.json"
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = None
        problems = permissions.opencode_findings(data) if isinstance(data, dict) else ["the file cannot be read"]
        if problems:
            findings.append(_finding(
                WARN, "permissions",
                "opencode may not ask before an integration write: {}".format("; ".join(problems)),
                sync_hint + " A rule listed after ours, or an agent's own permission.bash, overrides them.",
            ))
        else:
            findings.append(_finding(OK, "permissions", "integration writes ask before running (opencode)"))
    if "codex" in bound:
        if not permissions.codex_rules_current(root, integrations.callable_names()):
            findings.append(_finding(
                WARN, "permissions",
                "{} is missing or out of date".format(permissions.CODEX_RULES_FILE), sync_hint,
            ))
        elif permissions.codex_project_trusted(root) is not True:
            findings.append(_finding(
                WARN, "permissions",
                "Codex does not trust this project, so it ignores {}".format(permissions.CODEX_RULES_FILE),
                "Open the project in Codex and trust it; until then an integration write does not ask.",
            ))
        else:
            findings.append(_finding(OK, "permissions", "integration writes ask before running (Codex)"))
        if permissions.codex_default_mode_questions_enabled() is not True:
            findings.append(_finding(
                WARN, "permissions",
                "Codex Default mode rejects the interactive chooser, so devteam questions fall back to a "
                "plain-text numbered list; devteam does not write ~/.codex/config.toml",
                "Add `[features] default_mode_request_user_input = true` to `~/.codex/config.toml` "
                "to get the interactive chooser.",
            ))
    return findings


def _task_board_findings(root, bound):
    """Whether each bound provider can bring an approved plan to the task board."""
    findings = []
    if "codex" in bound:
        state = permissions.codex_update_plan_enabled(root)
        if state is True:
            findings.append(_finding(OK, "task-board", "Codex update_plan tool is on (plans reach the task board)"))
        else:
            hint = (
                "Add `[tools.update_plan]` / `enabled = true` to `~/.codex/config.toml` "
                "(or to the project's `.codex/config.toml` in a trusted project)."
            )
            if state is None:
                findings.append(_finding(
                    WARN, "task-board",
                    "Codex's config could not be read, so it is not confirmed that the `update_plan` tool is on; "
                    "approved plans reach the task board as steps only when it is; devteam does not write Codex config",
                    hint,
                ))
            else:
                findings.append(_finding(
                    WARN, "task-board",
                    "Codex's `update_plan` tool is off, so approved plans cannot reach the task board as steps; "
                    "devteam does not write Codex config",
                    hint,
                ))
    return findings


def _plugin_findings(root, bound, version):
    """Plugin MCP servers a bound provider lacks, and settings left by retired plugins (ADR-0075)."""
    try:
        shipped, _ = plugins_module.discover(versions.require(version))
    except (EnvError, ConflictError, OSError, ValueError):
        return []
    findings = []
    for item in plugin_mcp.missing(root, bound, shipped):
        if item["blocked"]:
            findings.append(_finding(
                WARN, "plugins",
                "{} ({}) already defines an MCP server named '{}' that devteam did not write".format(
                    item["file"], item["provider"], item["server"]),
                "Remove or rename that entry by hand, then run `devteam sync`; devteam never edits it.",
            ))
            continue
        findings.append(_finding(
            WARN, "plugins",
            "MCP server '{}' missing from {} ({})".format(item["server"], item["file"], item["provider"]),
            "Run `devteam sync` — it writes the servers of every enabled plugin.",
        ))
    for item in plugin_instructions.missing(root, bound, shipped):
        where = "{} ({})".format(item["file"], ", ".join(item["providers"]))
        if item["state"] == "not-utf8":
            findings.append(_finding(
                WARN, "plugins",
                "{} is not valid UTF-8, so the instruction block of plugin '{}' cannot be checked or written".format(
                    where, item["plugin"]),
                "Save the file as UTF-8, then run `devteam sync`; devteam does not re-encode it.",
            ))
            continue
        if item["state"] in ("unterminated", "duplicate", "unclosed-fence"):
            findings.append(_finding(
                WARN, "plugins",
                "the instruction block of plugin '{}' cannot be written to {}: {}".format(
                    item["plugin"], where, {
                        "unterminated": "its start marker has no end marker",
                        "duplicate": "the block is there more than once",
                        "unclosed-fence": "the file ends inside an unclosed ``` code block",
                    }[item["state"]]),
                "Fix it by hand, then run `devteam sync`; devteam does not guess which lines are its own "
                "(plugin '{}').".format(item["plugin"]),
            ))
            continue
        findings.append(_finding(
            WARN, "plugins",
            "instructions of plugin '{}' {} {}".format(
                item["plugin"], "missing from" if item["state"] == "absent" else "out of date in", where),
            "Run `devteam sync` — it writes the instruction block of every enabled plugin.",
        ))
    for item in plugins_module.retired_settings(root, set(shipped)):
        findings.append(_finding(WARN, "plugins", plugins_module.retired_message(item)))
    findings.extend(_plugin_requirement_findings(root, shipped))
    return findings


def _plugin_requirement_findings(root, shipped):
    """An enabled plugin whose required binary is not on this machine (ADR-0106, ADR-0107).

    Provider-independent: the binary is a machine fact, so one finding covers every bound provider."""
    findings = []
    for name in sorted(shipped):
        plugin = shipped[name]
        try:
            state = plugins_module.effective_settings(root, plugin)
            if not state["enabled"]:
                continue
            missing = [r for r in plugins_module.requirements(plugin) if not r["found"]]
        except (EnvError, ConflictError, OSError, ValueError):
            continue
        if not missing:
            continue
        hints = []
        for req in missing:
            if req.get("managed_tool"):
                hints.append("`devteam plugin install {} --requirement {}`".format(name, req["binary"]))
            else:
                hints.append("{}: {}".format(req["binary"], req["install_hint"].rstrip(" .")))
        disable = "devteam plugin {}disable {}".format("global " if state["source"] == "global" else "", name)
        findings.append(_finding(
            WARN, "plugins",
            "plugin '{}' is enabled but its required binary is missing: {}".format(
                name, ", ".join(r["binary"] for r in missing)),
            "Install it with {}, or run `{}`.".format("; ".join(hints), disable),
        ))
    return findings


def _finding(level, category, message, hint=None):
    item = {"level": level, "category": category, "message": message}
    if hint:
        item["hint"] = hint
    return item


def check_store():
    findings = []
    core = paths.core_dir()
    if not core.is_dir():
        findings.append(
            _finding(
                FAIL,
                "store",
                "core directory does not exist: {}".format(core),
                "Run `devteam store install --from <tree>`.",
            )
        )
        return findings

    installed = versions.installed()
    if not installed:
        findings.append(
            _finding(FAIL, "store", "no version is installed in {}".format(paths.versions_dir()))
        )
    active = versions.current()
    if not active:
        findings.append(
            _finding(
                FAIL,
                "store",
                "no active version: {} is missing".format(paths.current_file()),
                "Run `devteam store use <version>`.",
            )
        )
    elif active not in installed:
        findings.append(
            _finding(
                FAIL,
                "store",
                "current points at {}, which is not installed".format(active),
                "Run `devteam store use <version>` with one of: {}".format(", ".join(installed)),
            )
        )
    else:
        findings.append(_finding(OK, "store", "current = {}".format(active)))

    incomplete = [v for v in installed if not (paths.version_dir(v) / "VERSION").is_file()]
    for version in incomplete:
        findings.append(
            _finding(
                WARN,
                "store",
                "version {} has no VERSION marker — it may be a partial copy".format(version),
            )
        )
    return findings


def check_machine():
    """Report the machine identity and where its records live (ADR-0013)."""
    # `create=False`: doctor reports, it does not mint an identity as a side effect
    # of being run — otherwise a second `doctor` sees a different world than the first.
    current = paths.machine_id(create=False)
    if current is None:
        findings = [
            _finding(
                OK,
                "machine",
                "no machine identity recorded yet — the first command that writes to "
                "the store will create one",
            )
        ]
    else:
        findings = [
            _finding(
                OK,
                "machine",
                "machine {} on host {} — machine-local records in {}".format(
                    current, paths.machine_host(), paths.machine_dir(current)
                ),
            )
        ]
    other = [
        entry.name
        for entry in sorted(paths.machines_dir().glob("*"))
        if entry.is_dir() and entry.name != current
    ]
    if other:
        # Inert is not the same as expected, but it is only worth a warning when this machine
        # could get something back from a set: a project it lacks, or a session when it has none.
        # Each set's registry and the local project paths it names are read; none of it is changed.
        _, _, history = paths.read_machine_record(paths.machine_id_file())
        earlier = {str(entry.get("id")) for entry in history}
        subtrees = [machine_module.describe_subtree(name, earlier) for name in other]
        signed_in = current is not None and (paths.machine_dir(current) / machine_module.SESSION_FILE).is_file()
        recoverable, rest = [], []
        for info in subtrees:
            wanted = info["recoverable_projects"] or (info["session"] and not signed_in)
            (recoverable if wanted else rest).append(info)
        if recoverable:
            findings.append(_recoverable_sets_finding(recoverable))
        if rest:
            findings.append(_inert_sets_finding(rest, current))
    return findings


def _recoverable_sets_finding(subtrees):
    recover = "Run `devteam machine adopt <id>` to use that set again"
    if any(info["recoverable_projects"] for info in subtrees):
        recover += (
            ", or `devteam machine merge <id>` to preview copying its projects into this "
            "machine's set (--apply copies them)"
        )
    item = _finding(
        WARN,
        "machine",
        "{} other machine record set(s) in {} hold something this machine can recover: {}".format(
            len(subtrees),
            paths.machines_dir(),
            "; ".join(machine_module.subtree_summary(info) for info in subtrees),
        ),
        recover + "; nothing is deleted or moved. If this store is shared between machines, "
        "the set may belong to another one and can be left as it is.",
    )
    item["subtrees"] = subtrees
    return item


def _inert_sets_finding(subtrees, current):
    # `projects is None` is the set's own registry; otherwise the one that failed is this machine's.
    unreadable = [info for info in subtrees if info["projects"] is None]
    unchecked = [
        info for info in subtrees if info["projects"] is not None and info["recoverable_projects"] is None
    ]
    kinds = [info["kind"] for info in subtrees if info["recoverable_projects"] is not None]
    counts = [
        "{} {}".format(kinds.count(kind), label)
        for kind, label in (("empty", "empty"), ("session-only", "session only"), ("projects", "with projects"))
        if kind in kinds
    ]
    if unreadable:
        counts.append("{} with a registry that cannot be read".format(len(unreadable)))
    if unchecked:
        counts.append(
            "{} with projects not checked because this machine's registry cannot be read".format(len(unchecked))
        )
    # This machine is signed in here: a set holding a session while it is not goes to the WARN.
    signed = [info["id"] for info in subtrees if info["session"]]
    hint = None
    if signed:
        hint = (
            "Still holding a signed-in session: {}. Nothing removes it automatically. To sign one "
            "out on purpose, run `devteam machine adopt <id>`, `devteam auth logout`, then "
            "`devteam machine adopt {}` to come back. Where the OS keychain holds the token, the "
            "record sets share it, so this signs this machine out too: run `devteam auth login` "
            "afterwards. This applies to a session made from this store. One made from another "
            "DEVTEAM_HOME or test server stays flagged, and these steps would still sign this "
            "machine out.".format(", ".join(signed), current)
        )
    item = _finding(
        OK,
        "machine",
        "{} other machine record set(s) in {} with nothing to recover: {}".format(
            len(subtrees), paths.machines_dir(), ", ".join(counts)
        ),
        hint,
    )
    item["subtrees"] = subtrees
    return item


def check_registry():
    findings = []
    entries = registry.entries()
    if not entries:
        findings.append(_finding(OK, "registry", "no projects bound yet"))
        return findings, entries
    for project_id, entry in sorted(entries.items()):
        root = Path(entry.get("path", ""))
        if not root.is_dir():
            findings.append(
                _finding(
                    WARN,
                    "registry",
                    "bound path is gone: {} ({})".format(root, project_id),
                    "Run `devteam doctor` from the project's new location to reconcile it.",
                )
            )
            continue
        data = project.load(root)
        if data is None:
            findings.append(
                _finding(
                    WARN,
                    "registry",
                    "{} has no project.json but is registered".format(root),
                    "Run `devteam bind` there (or `devteam migrate` over a v2 tree) — it restores "
                    "project.json with this registered project_id.",
                )
            )
        elif data["project_id"] != project_id:
            findings.append(
                _finding(
                    FAIL,
                    "registry",
                    "{} carries identity {} but is registered as {}".format(
                        root, data["project_id"], project_id
                    ),
                    "Run `devteam bind` there, then `devteam unbind --project-id {}`.".format(
                        project_id
                    ),
                )
            )
    return findings, entries


#: `creds.check` returns a stable issue code; the sentence and the severity belong to
#: whoever presents it. A missing value is a FAIL because the credential cannot be used
#: at all; an insecure backend is a WARN because it works and the user may have no
#: alternative on their platform — ADR-0010 asks for it to be loud, not fatal.
_CREDENTIAL_ISSUES = {
    "missing-value": (
        FAIL,
        "the reference resolves to no value in the {source} store",
        "Re-store it with `devteam cred set {key}`, or drop the reference with "
        "`devteam cred unset {key}`.",
    ),
    "insecure-backend": (
        WARN,
        "the value is in the last-resort plaintext store, not encrypted",
        "Run `devteam cred backends` to see what this machine offers.",
    ),
    "unknown-source": (
        FAIL,
        "declares a source this build does not know: {detail}",
        "Update dev-team-agents, or fix the entry by hand.",
    ),
    "backend-error": (
        FAIL,
        "the secret store could not be read: {detail}",
        None,
    ),
}


def _credential_finding(finding):
    level, template, hint = _CREDENTIAL_ISSUES.get(
        finding["issue"], (WARN, "unrecognised issue: {issue}", None)
    )
    fields = {
        "key": finding.get("key", "-"),
        "layer": finding.get("layer", "-"),
        "detail": finding.get("detail", ""),
        "issue": finding["issue"],
        "source": finding.get("detail") or "configured",
    }
    return _finding(
        level,
        "credentials",
        "{} ({} layer): {}".format(fields["key"], fields["layer"], template.format(**fields)),
        hint.format(**fields) if hint else None,
    )


def check_project(project_root):
    """Bind health for one project, plus the reconciliation decision."""
    findings = []
    actions = []
    root = Path(project_root)
    if not root.is_dir():
        raise EnvError(
            "no such directory: {}".format(root),
            hint="Pass a path that exists, or run doctor with --no-project.",
        )
    data = project.load(root)
    if data is None:
        # `devteam bind` is the right advice for a directory that never had the
        # framework on it — but not for one carrying a shape from before this
        # command existed. Both older shapes are adapted by a dedicated command,
        # never by `bind`, which does not know how to fold either one in.
        # Pre-root first: `detect` reports a pre-root install as v2 too, and the
        # generic message below would place its trees under `.dev-team-agents/`.
        try:
            legacy = migrate.detect(root)
        except OSError:
            # Unreadable install directory: `leftover_installs` names it.
            unreadable = migrate.leftover_installs(root)
            findings.append(
                _finding(
                    WARN,
                    "project",
                    "{}: {}".format(root, migrate.describe_installs(unreadable)),
                    "Fix the directory's permissions, then run `devteam doctor` again.",
                )
            )
            return findings, actions
        if migrate.pre_root_install(root):
            # The same words `bind` and `migrate` refuse with, so the three never
            # disagree about what to run.
            refusal = migrate.pre_root_error(root)
            message = refusal.message
            beside = [
                item for item in migrate.leftover_installs(root) if item["install_dir"] == project.PROJECT_DIR
            ]
            if beside:
                message += "; a newer v2 tree sits beside it ({}), and `migrate` moves both".format(
                    migrate.describe_installs(beside)
                )
            findings.append(_finding(WARN, "project", message, refusal.hint))
        elif legacy["is_v2"]:
            findings.append(
                _finding(
                    WARN,
                    "project",
                    "{} is a v2 vendored install ({} under {}/), not a v3 bind".format(
                        root, ", ".join(legacy["vendored_trees"]), project.PROJECT_DIR
                    ),
                    "Run `devteam migrate` — it shows a plan first and moves the old "
                    "tree into a dated quarantine rather than deleting it.",
                )
            )
        else:
            findings.append(
                _finding(
                    WARN, "project", "{} is not a bound project".format(root), "Run `devteam bind`."
                )
            )
        return findings, actions

    project_id = data["project_id"]
    entry = registry.get(project_id)
    if entry is None:
        findings.append(
            _finding(
                WARN,
                "project",
                "identity {} is not in the registry".format(project_id),
                "Run `devteam bind` here.",
            )
        )
        return findings, actions

    registered = Path(entry.get("path", ""))
    known_paths = {registered.resolve()} | {
        Path(w).resolve() for w in entry.get("worktrees", [])
    }
    if root.resolve() not in known_paths:
        other = project.load(registered) if registered.is_dir() else None
        if (
            other is not None
            and other.get("project_id") == project_id
            and bind_module._same_git_repository(registered, root)
        ):
            findings.append(
                _finding(
                    OK,
                    "identity",
                    "{} is a linked worktree of the bound checkout at {}".format(root, registered),
                )
            )
        elif other is not None and other.get("project_id") == project_id:
            findings.append(
                _finding(
                    FAIL,
                    "identity",
                    "identity {} exists at two paths: {} and {}".format(
                        project_id, registered, root
                    ),
                    "A fork inherited the identity. Run `devteam doctor --reassign-identity` "
                    "in the copy that should get a new one. Nothing was merged.",
                )
            )
        else:
            previous, now = registry.relocate(project_id, root)
            actions.append({"action": "relocated", "from": previous, "to": now})
            findings.append(
                _finding(OK, "identity", "registry re-pointed from {} to {}".format(previous, now))
            )

    if project.upgrade_available(root):
        findings.append(
            _finding(
                WARN,
                "layout",
                "project is on layout {} (current is {}) — memory still lives in {}/{}".format(
                    project.layout(root),
                    project.CURRENT_LAYOUT,
                    project.PROJECT_DIR,
                    project.LEGACY_MEMORY_DIR,
                ),
                "Run `devteam upgrade` to move it into the store. Nothing moves until you do.",
            )
        )
    else:
        findings.append(_finding(OK, "layout", "layout {}".format(project.layout(root))))

    # Both pointers, and repaired rather than only reported: a pointer is a
    # regenerated projection that every bind and sync rewrites, so rewriting it here is
    # the same additive repair doctor already performs on a moved registry entry. The
    # alternative — reporting and waiting — is what made a stale `state-dir` hand every
    # hook an empty `state.json` until someone happened to run `devteam sync`.
    expected = (
        (project.STATE_DIR_POINTER, str(project.state_dir(root, project_id))),
        (project.MEMORY_DIR_POINTER, str(project.memory_dir(root, project_id))),
        (project.CORE_DIR_POINTER, project.core_dir_pointer()),
    )
    stale = []
    for name, want in expected:
        pointer = root / project.PROJECT_DIR / name
        if not pointer.is_file():
            stale.append((name, "missing"))
        elif pointer.read_text(encoding="utf-8").strip() != want:
            stale.append((name, "naming a directory this layout does not resolve to"))
    if stale:
        try:
            project.write_pointers(root, project_id)
        except (EnvError, OSError) as exc:
            findings.append(
                _finding(
                    FAIL,
                    "layout",
                    "cannot rewrite the directory pointers: {}".format(exc),
                    "Check permissions on {}/.".format(project.PROJECT_DIR),
                )
            )
        else:
            for name, why in stale:
                actions.append({"action": "repointed", "pointer": name})
                findings.append(
                    _finding(
                        OK,
                        "layout",
                        "pointer {} was {}; rewritten".format(name, why),
                    )
                )
    else:
        findings.append(_finding(OK, "layout", "both directory pointers resolve correctly"))

    # Credential findings belong in the same report: a reference whose value is gone,
    # or a value sitting in the last-resort plaintext backend, is exactly the kind of
    # drift `doctor` exists to surface, and ADR-0010 asks for it to be reported loudly.
    for finding in creds.check(project_id):
        findings.append(_credential_finding(finding))

    resolved_prefs = root / prefs.RESOLVED_FILE
    if not resolved_prefs.is_file():
        findings.append(
            _finding(
                WARN,
                "preferences",
                "{} is missing — agents have no resolved preferences to read".format(
                    prefs.RESOLVED_FILE
                ),
                "Run `devteam sync`.",
            )
        )

    manifest = bind_module.read_manifest(project_id)
    try:
        expected_version = versions.resolve(entry.get("pin"))
    except EnvError as exc:
        # The store being broken is the case doctor exists for. Aborting here with
        # exit 3 threw away every finding already collected, including the store
        # FAIL that explains the problem.
        findings.append(
            _finding(
                FAIL,
                "bind",
                "cannot resolve this project's version: {}".format(exc.message),
                exc.hint,
            )
        )
        return findings, actions

    missing = []
    broken = []
    wrong_version = []
    for item in manifest.get("artifacts", []):
        rel = item.get("path")
        if not rel:
            findings.append(
                _finding(FAIL, "bind", "manifest has an artifact entry with no path")
            )
            continue
        candidate = root / rel
        if paths.is_link(candidate) and not candidate.exists():
            broken.append(rel)
            continue
        if not candidate.exists():
            missing.append(rel)
            continue
        if item.get("kind") == "link" and paths.is_link(candidate):
            target = Path(os.readlink(str(candidate)))
            if not _points_into(target, expected_version):
                wrong_version.append(rel)

    # A copy-mode artifact carries no target to inspect, so the manifest's own
    # version is the only record — and `copy` is the mode Windows uses, where
    # drift went completely undetected before.
    if manifest.get("version") and manifest["version"] != expected_version:
        findings.append(
            _finding(
                WARN,
                "bind",
                "artifacts were built from {} but this project resolves to {}".format(
                    manifest["version"], expected_version
                ),
                "Run `devteam sync`.",
            )
        )
    if broken:
        findings.append(
            _finding(
                WARN,
                "bind",
                "{} artifact(s) are broken links".format(len(broken)),
                "Run `devteam sync`.",
            )
        )
    if missing:
        findings.append(
            _finding(
                WARN,
                "bind",
                "{} artifact(s) missing".format(len(missing)),
                "Run `devteam sync`.",
            )
        )
    if wrong_version:
        findings.append(
            _finding(
                WARN,
                "bind",
                "{} artifact(s) point at a version other than {}".format(
                    len(wrong_version), expected_version
                ),
                "Run `devteam sync`.",
            )
        )
    if not missing and not wrong_version and manifest.get("artifacts"):
        findings.append(
            _finding(
                OK,
                "bind",
                "{} artifact(s) resolve to {}".format(len(manifest["artifacts"]), expected_version),
            )
        )
    bound = manifest.get("providers") or ["claude"]
    settings = root / hooks.SETTINGS_FILE
    if "claude" in bound or manifest.get("mode") == "vendored":
        try:
            registered = hooks.registered_events(root)
        except (EnvError, ValueError, RecursionError) as exc:
            registered = None
            findings.append(_finding(
                WARN, "hooks",
                "{} cannot be read: {}".format(hooks.SETTINGS_FILE, getattr(exc, "message", None) or "not valid UTF-8 JSON, or nested too deeply"),
                "Fix the file by hand; dev-team-agents never rewrites a malformed file.",
            ))
        expected_events = [event for event, _ in hooks.EVENTS]
        absent = [event for event in expected_events if event not in (registered or [])]
        if registered is None:
            pass
        elif absent:
            findings.append(
                _finding(
                    WARN,
                    "hooks",
                    "{} not registered in {}".format(", ".join(absent), hooks.SETTINGS_FILE),
                    "Run `devteam sync` — without them the {} enforcement and "
                    "task board capture do not run in this project.".format(", ".join(expected_events)),
                )
            )
        elif settings.is_file():
            findings.append(
                _finding(OK, "hooks", "{} dispatchers registered in {}".format(len(expected_events), hooks.SETTINGS_FILE))
            )
        for stale in hooks.stale_matchers(root):
            seen = _shown(stale["matcher"])
            if stale["kind"] == "previous":
                findings.append(_finding(
                    WARN, "hooks",
                    "{} matcher in {} predates this release ({}), so some tool calls never reach its dispatcher".format(
                        stale["event"], hooks.SETTINGS_FILE, seen),
                    "Run `devteam sync` — it rewrites the matcher to {}.".format(stale["expected"]),
                ))
            else:
                findings.append(_finding(
                    WARN, "hooks",
                    "{} matcher in {} ({}) is not a matcher dev-team-agents ships; `devteam sync` keeps it".format(
                        stale["event"], hooks.SETTINGS_FILE, seen),
                    "The matcher dev-team-agents ships is {}. Ignore this warning if the edit is deliberate.".format(
                        stale["expected"]),
                ))
    if "codex" in bound:
        present = providers_module.codex_hook_events(root)
        absent = [e for e in providers_module.CODEX_MANAGED_EVENTS if e not in present]
        if absent:
            findings.append(
                _finding(
                    WARN,
                    "hooks",
                    "{} not wired in {}".format(", ".join(absent), providers_module.CODEX_HOOKS_FILE),
                    "Run `devteam sync` — it re-runs the Codex installer, which rewrites the managed hooks.",
                )
            )
        else:
            findings.append(
                _finding(
                    OK,
                    "hooks",
                    "{} Codex hook events wired in {}".format(len(present), providers_module.CODEX_HOOKS_FILE),
                )
            )
        for stale in providers_module.codex_stale_matchers(root, paths.version_dir(expected_version)):
            findings.append(
                _finding(
                    WARN,
                    "hooks",
                    "{} matcher in {} is {} ({} writes {})".format(
                        stale["event"], providers_module.CODEX_HOOKS_FILE, _shown(stale["matcher"]),
                        expected_version, stale["expected"]),
                    "Run `devteam sync` — it re-runs the Codex installer, which rewrites the managed hooks.",
                )
            )
    if "opencode" in bound:
        plugin = root / providers_module.OPENCODE_PLUGIN_FILE
        if plugin.exists():
            findings.append(_finding(OK, "hooks", "opencode plugin present at {}".format(providers_module.OPENCODE_PLUGIN_FILE)))
            if providers_module.opencode_plugin_drift(root, paths.version_dir(expected_version)):
                findings.append(
                    _finding(
                        WARN,
                        "hooks",
                        "opencode plugin at {} differs from the copy in {}".format(
                            providers_module.OPENCODE_PLUGIN_FILE, expected_version),
                        "Run `devteam sync` — it re-runs the opencode installer, which copies the plugin.",
                    )
                )
        else:
            findings.append(
                _finding(
                    WARN,
                    "hooks",
                    "opencode plugin missing at {}".format(providers_module.OPENCODE_PLUGIN_FILE),
                    "Run `devteam sync` — it re-runs the opencode installer, which copies the plugin.",
                )
            )

    findings.extend(_plugin_findings(root, bound, expected_version))
    findings.extend(_skill_path_findings(root, expected_version))
    findings.extend(_ask_rule_findings(root, bound, manifest))
    findings.extend(_task_board_findings(root, bound))

    if manifest.get("mode") and entry.get("mode") and manifest["mode"] != entry["mode"]:
        findings.append(
            _finding(
                WARN,
                "bind",
                "registry says mode={} but the last bind used {}".format(
                    entry["mode"], manifest["mode"]
                ),
                "Run `devteam sync`.",
            )
        )

    # The unbound-v2 branch above never runs once a bind has written `project.json`,
    # so a bind over a v2 install left the vendored tree behind with nothing to say
    # so: this project reported `status: ok` with 324 framework files still in git.
    leftover = migrate.leftover_installs(root)
    if leftover:
        findings.append(
            _finding(
                WARN,
                "project",
                "a v2 vendored install is still here ({}) — nothing reads it "
                "since the bind".format(migrate.describe_installs(leftover)),
                "Run `devteam migrate` — it shows a plan first and moves the old tree into "
                "a dated quarantine rather than deleting it.",
            )
        )

    tracked = bind_module.tracked_artifacts(root, manifest)
    if tracked:
        findings.append(
            _finding(
                WARN,
                "bind",
                "{} bind artifact(s) are tracked by git — ignoring them has no effect "
                "while they are, and a commit would hand teammates links into this "
                "machine's store".format(len(tracked)),
                "Untrack them (the files stay on disk) and commit the removal: "
                "git rm -r --cached {}".format(" ".join(tracked)),
            )
        )
    return findings, actions


def check_credentials_local(root):
    """ADR-0024 relocation as a doctor check. A conflict is a finding, never a failure."""
    if project.load(root) is None:
        return [], [], None
    findings, actions = [], []
    try:
        report = credentials_local.relocate(root)
    except (EnvError, ConflictError, OSError) as exc:
        findings.append(
            _finding(WARN, "credentials", "cannot relocate credentials.local.json: {}".format(exc))
        )
        return findings, actions, None
    ensured = (
        {"created": False, "skipped": "legacy-present", "error": None, "path": None}
        if report["conflicts"]
        else credentials_local.ensure(root)
    )
    skip_reasons = {
        "not-ignored": "git would not ignore it; run `devteam sync` to write the managed .gitignore block",
        "tracked": "git still tracks that path; remove it from the index first",
        "ignore-unknown": "git could not confirm the path is ignored",
    }
    if ensured["skipped"] in skip_reasons:
        findings.append(
            _finding(
                INFO,
                "credentials",
                "credentials.local.json not created: {}".format(skip_reasons[ensured["skipped"]]),
            )
        )
    if ensured["created"]:
        actions.append({"action": "credentials_created", "path": ensured["path"]})
        findings.append(_finding(OK, "credentials", "credentials.local.json created from the template"))
    elif ensured["error"]:
        findings.append(_finding(WARN, "credentials", "cannot create credentials.local.json: {}".format(ensured["error"])))
    for item in report["moved"]:
        actions.append({"action": "credentials_relocated", "from": item["from"], "to": item["to"]})
        findings.append(
            _finding(OK, "credentials", "credentials.local.json moved to {}".format(item["to"]))
        )
    for item in report["quarantined"]:
        actions.append(
            {"action": "credentials_quarantined", "path": item["path"], "to": item["to"], "reason": item["reason"]}
        )
        findings.append(
            _finding(
                OK,
                "credentials",
                "{} copy of credentials.local.json quarantined: {}".format(item["reason"], item["path"]),
            )
        )
    for item in report["conflicts"]:
        if item.get("reason") == "symlink":
            message = "a credentials.local.json symlink is involved ({} / {})".format(
                item["legacy"], item["root"]
            )
            hint = "dev-team-agents never reads or moves credentials through a link; replace it with a regular file. Nothing was changed."
        else:
            message = "{} and {} hold different credentials.local.json content".format(
                item["legacy"], item["root"]
            )
            hint = "Merge them by hand into {} and delete the legacy copy; nothing was changed.".format(
                item["root"]
            )
        findings.append(_finding(WARN, "credentials", message, hint))
    target = Path(report["path"])
    # Permission bits mean nothing on Windows (every file reads 0666), and `chmod 600` cannot
    # clear the warning there: the check is POSIX-only, as secrets.py documents.
    try:
        mode = target.stat().st_mode & 0o777 if os.name == "posix" and target.is_file() else None
    except OSError:
        mode = None
    if mode is not None and mode & 0o077:
        findings.append(
            _finding(
                WARN,
                "credentials",
                "{} is readable by other users (mode {:04o})".format(target, mode),
                "chmod 600 {}".format(target),
            )
        )
    findings.extend(_plaintext_secret_findings(root))
    return findings, actions, report


def _plaintext_secret_findings(root):
    """ADR-0053 § 5: one finding per plaintext secret (pointer only, never a value).

    Under ``$production`` it is a FAIL; elsewhere an INFO, which leaves the status and the
    exit code alone. An insecure-backend reference under ``$production`` is a FAIL too. A
    missing or unreadable file yields nothing here: relocation and validity are reported by
    their own checks.
    """
    try:
        document = credentials_local.load_document(root)
        found = credentials_local.plaintext_secrets(document)
    except (EnvError, ConflictError, OSError):
        return []
    findings = [
        _finding(
            FAIL if item["production"] else INFO,
            "plaintext-secret",
            "{} holds a plaintext secret{}".format(
                item["pointer"], " under $production" if item["production"] else ""
            ),
            "Run `devteam cred local secure --apply` to move it into the OS secret store.",
        )
        for item in found
    ]
    for pointer in sorted(credentials_local.insecure_refs_in_production(document)):
        findings.append(
            _finding(
                FAIL,
                "insecure-backend",
                "{} is kept in the plain-file backend under $production".format(pointer),
                "Store it again on a machine with an OS secret store, or use an op:// or bw:// reference.",
            )
        )
    return findings


def check_memory(root):
    """``(report, findings)`` for the session summary; a problem here is a warning, never a failure."""
    try:
        report = memory_module.status(root)
    except Exception:  # noqa: BLE001 — memory health must never break the doctor
        return None, []
    findings = []
    if report["over_cap"]:
        findings.append(_finding(
            WARN, "memory",
            "session-summary.md holds {} entries, over its cap of {}".format(report["entries"], report["cap"]),
            hint="The next memory write rotates it; entries are only deleted past the cap.",
        ))
    if report["out_of_order"]:
        findings.append(_finding(
            WARN, "memory",
            "session-summary.md has {} entries out of date order".format(report["out_of_order"]),
            hint="Order is repaired as new entries are written; nothing is rewritten for you.",
        ))
    return report, findings


def run(project_root=None, reassign_identity=False):
    findings = list(check_store())
    findings.extend(check_machine())
    registry_findings, _ = check_registry()
    findings.extend(registry_findings)

    actions = []
    credentials_report = None
    memory_report = None
    if project_root is not None:
        root = project.resolve_root(project_root)
        if reassign_identity:
            previous, new = project.reassign_identity(root)
            actions.append({"action": "reassigned_identity", "from": previous, "to": new})
            findings.append(
                _finding(
                    OK,
                    "identity",
                    "identity reassigned {} -> {} (memory for the old id was left untouched)".format(
                        previous, new
                    ),
                )
            )
        project_findings, project_actions = check_project(root)
        findings.extend(project_findings)
        actions.extend(project_actions)
        cred_findings, cred_actions, credentials_report = check_credentials_local(root)
        findings.extend(cred_findings)
        actions.extend(cred_actions)
        memory_report, memory_findings = check_memory(root)
        findings.extend(memory_findings)
        record_health_check(root)

    worst = OK
    for item in findings:
        if item["level"] == FAIL:
            worst = FAIL
            break
        if item["level"] == WARN:
            worst = WARN
    return {
        "status": worst,
        "findings": findings,
        "actions": actions,
        "credentials_local": credentials_report,
        "memory": memory_report,
    }


def record_health_check(root, today=None):
    """Stamp `last_health_check` in a bound project's `state.json`.

    The session-start hook raises `health_check.never` while the key is absent, and
    `/devteam:health-check` writes it on every run. The desktop app's Health check
    button runs this command, so a doctor run on a project counts as a health check
    too (ADR-0078). A directory that is not bound has no state to stamp.

    Like `/devteam:health-check`, it records that a check ran, whatever it found.

    The stamp never fails the diagnosis: a malformed `state.json` is left as it is
    (rewriting it would lose what the hooks keep there), and a held lock or an
    unwritable file only means the notice comes back tomorrow. The lock is best
    effort: it orders doctor runs against each other, while the hooks' `state_set`
    writes this file without it. A hook write landing between this read and the
    atomic replace is lost (a key the hook writes again on its next run), so the
    window is accepted rather than closed.
    Returns the file written, or None.
    """
    data = project.load(root)
    if not data or not data.get("project_id"):
        return None
    state_file = project.state_dir(root, data["project_id"]) / "state.json"
    stamp = (today or datetime.date.today()).isoformat()
    try:
        with store_lock("state-{}".format(data["project_id"])):
            state = jsonio.read_json(state_file, default=None)
            if state is None:
                state = {}
            if not isinstance(state, dict):
                return None
            if state.get("last_health_check") != stamp:
                state["last_health_check"] = stamp
                jsonio.write_json_atomic(state_file, state)
    except (ConflictError, EnvError):
        return None
    return state_file


# ── machine prerequisites (`doctor --machine`, ADR-0030) ──────────────────────

MIN_PYTHON = (3, 9)

#: The provider CLIs' official install commands. Never auto-fixable: installing an AI
#: provider is the user's decision, so the finding carries the command and nothing runs it.
PROVIDER_INSTALL = {
    "claude": "npm install -g @anthropic-ai/claude-code",
    "codex": "npm install -g @openai/codex",
    "opencode": "npm install -g opencode-ai",
}


def _machine_finding(level, category, message, hint=None, fix=None, auto_fixable=False):
    """A finding with the two machine-only keys, additive to ``_finding``'s shape."""
    item = _finding(level, category, message, hint)
    item["fix"] = fix
    item["auto_fixable"] = bool(auto_fixable)
    return item


def _git_fix(platform, which):
    """``(command, auto_fixable)``: auto only when a package manager runs it unattended."""
    if platform == "darwin":
        if which("brew"):
            return "brew install git", True
        return "xcode-select --install", True
    if platform.startswith("win"):
        return "winget install Git.Git", bool(which("winget"))
    if which("apt-get"):
        return "sudo apt-get install -y git", False
    if which("dnf"):
        return "sudo dnf install -y git", False
    return None, False


def _python_fix(platform, which):
    if platform == "darwin":
        return ("brew install python@3.12", True) if which("brew") else (None, False)
    if platform.startswith("win"):
        return "winget install Python.Python.3.12", bool(which("winget"))
    if which("apt-get"):
        return "sudo apt-get install -y python3", False
    if which("dnf"):
        return "sudo dnf install -y python3", False
    return None, False


def check_prerequisites(platform=None, which=None, version_of=None, python_version=None, probe_of=None):
    """Git, Python and each provider CLI. Reports only; nothing here installs anything.

    ``platform``, ``which``, ``version_of``, ``python_version`` and ``probe_of`` are seams for
    tests; ``probe_of`` defaults to ``detect.probe``, the rule ``devteam detect`` uses for ``usable``.
    """
    platform = platform or sys.platform
    # Providers are found the way a run starts them (`provider_binary`), not by PATHEXT: on Windows
    # an npm install is a `.cmd` shim, and a bare extensionless script is not a program.
    # The current folder may be an untrusted project: a copy inside it is never run (`provider_binary`).
    here = provider_binary.current_folder()
    avoid = [here] if here else []
    provider_on_path = (lambda name: which(name)) if which else (
        lambda name: provider_binary.resolve(name, avoid=avoid)[1] != provider_binary.NOT_FOUND
    )
    which = which or shutil.which
    reasons = {}
    if probe_of is None:
        # A test that seams only `version_of` keeps its old meaning: no version, no answer.
        if version_of:
            probe_of = lambda name: (version_of(name) is not None, version_of(name))  # noqa: E731
        else:
            def probe_of(name):
                answered, version, reasons[name] = detect_module.probe_detail(name, avoid)
                return answered, version
    version_of = version_of or detect_module.binary_version
    python_version = python_version or sys.version_info[:3]
    findings = []

    git_bin = which("git")
    git_version = version_of("git") if git_bin else None
    if git_bin and git_version:
        findings.append(_machine_finding(OK, "git", git_version))
    else:
        command, auto = _git_fix(platform, which)
        findings.append(
            _machine_finding(
                FAIL,
                "git",
                "git is installed but did not answer" if git_bin else "git is not installed",
                hint="Git is required to track your project's changes.",
                fix=command,
                auto_fixable=auto,
            )
        )

    label = ".".join(str(part) for part in python_version)
    if tuple(python_version[:2]) >= MIN_PYTHON:
        findings.append(_machine_finding(OK, "python", "Python {}".format(label)))
    else:
        command, auto = _python_fix(platform, which)
        findings.append(
            _machine_finding(
                FAIL,
                "python",
                "Python {} is older than the {}.{} the CLI needs".format(label, *MIN_PYTHON),
                fix=command,
                auto_fixable=auto,
            )
        )

    found_any = False
    for name in providers_module.ALL_PROVIDERS:
        if not provider_on_path(name):
            findings.append(
                _machine_finding(
                    WARN,
                    "provider",
                    "{} is not installed".format(name),
                    hint="Install at least one AI provider to run your first task.",
                    fix=PROVIDER_INSTALL.get(name),
                )
            )
            continue
        found_any = True
        # The same rule `devteam detect` uses for `usable` (detect.probe).
        answered, version = probe_of(name)
        if answered:
            findings.append(_machine_finding(OK, "provider", "{} {}".format(name, version or "(version unknown)")))
        else:
            launcher = reasons.get(name) == provider_binary.UNSUPPORTED
            findings.append(
                _machine_finding(
                    WARN,
                    "provider",
                    "{} is on PATH but devteam cannot start it (an npm .cmd launcher it cannot resolve)".format(name)
                    if launcher else "{} is on PATH but did not answer --version".format(name),
                    hint="Reinstall it, or check that it starts on its own.",
                    fix=PROVIDER_INSTALL.get(name),
                )
            )
    if not found_any:
        findings.append(
            _machine_finding(
                FAIL,
                "provider",
                "no AI provider is installed ({})".format(", ".join(providers_module.ALL_PROVIDERS)),
                hint="Install one of them with the command shown beside it above.",
            )
        )
    return findings


def run_machine(**seams):
    """``doctor --machine``: the prerequisites only, in ``run``'s document shape."""
    findings = check_prerequisites(**seams)
    worst = OK
    for item in findings:
        if item["level"] == FAIL:
            worst = FAIL
            break
        if item["level"] == WARN:
            worst = WARN
    return {"status": worst, "findings": findings, "actions": [], "credentials_local": None, "memory": None}
