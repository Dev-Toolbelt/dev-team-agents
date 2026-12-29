"""Argument parsing and the subcommand table.

Every handler returns ``(payload, human)``: the JSON body and a terminal
rendering of the same facts. Nothing prints directly, so the ``--json`` contract
cannot be broken by a stray ``print``.
"""

from __future__ import annotations

import argparse
import datetime
import json
import math
import os
import shlex
import sys
import time
from pathlib import Path

from . import auth, bind as bind_module
from . import auth_gate as gate
from . import detect
from . import machine as machine_module
from . import qa_auth, backlog, design as design_module, graph, catalog, check as check_module, compat, creds, credentials_local, doctor, docker as docker_module, git_read as git_module, git_cleanup as git_cleanup_module, global_plugins, global_skills, integrations, local_process, migrate, notifications, paths, plugin_instructions, plugin_mcp, permissions, plugins, prefs, project, providers, registry, repairs, run_history, store, tasks, temp_files, tools, trace, insights, mining, update, upgrade, versions, workflow, autopilot
from . import clarify, environment, environment_approval, sandbox_access
from . import memory as memory_module
from . import secrets as secrets_module
from . import sprint_orchestration, sprint_consent
from . import autopilot_delegation
from .errors import ConflictError, DevteamError, EnvError, UsageError
from . import nocwd
from .console import stdin_is_console as _stdin_is_console
from .output import ClosedPipe, Emitter

PROGRAM = "devteam"


class _Parser(argparse.ArgumentParser):
    """An ``ArgumentParser`` that routes its own errors through the CLI contract.

    argparse calls ``sys.exit(2)`` itself, so a bad flag printed usage text on
    stderr and **nothing** on stdout — breaking the documented promise that
    ``--json`` always emits exactly one document, on the paths a client is most
    likely to hit (`--mode bogus`, `--provider bogus`, a missing `--from`).
    """

    def error(self, message):
        raise UsageError(message, hint="Run `devteam --help` or `devteam <command> --help`.")

    def exit(self, status=0, message=None):
        if status:
            raise UsageError((message or "").strip() or "invalid arguments")
        raise _HelpRequested()


class _HelpRequested(Exception):
    """``--help`` printed its text; exit cleanly without an error payload."""


_WINDOWS_MAX_PATH = 260
_OS_ERROR_DEFAULT_HINT = "Check permissions and that every path involved is reachable."


def _os_error_hint(exc, platform=os.name):
    if platform == "nt":
        for name in (exc.filename, exc.filename2):
            if name is not None and len(str(name)) >= _WINDOWS_MAX_PATH:
                return (
                    "A path is {} characters long, over Windows' {}-character path limit "
                    "(MAX_PATH). Enable long paths (set "
                    "HKLM\\SYSTEM\\CurrentControlSet\\Control\\FileSystem\\LongPathsEnabled=1, "
                    "which needs admin and a long-path-aware python build). If the path is "
                    "under the temp directory, point TMPDIR, TEMP and TMP at a short "
                    "directory such as C:\\t and retry."
                ).format(len(str(name)), _WINDOWS_MAX_PATH)
    return _OS_ERROR_DEFAULT_HINT


def _short(project_id):
    return project_id.split("-")[0]


def _table(rows, headers):
    widths = [len(h) for h in headers]
    for row in rows:
        for index, cell in enumerate(row):
            widths[index] = max(widths[index], len(str(cell)))
    out = ["  ".join(h.ljust(widths[i]) for i, h in enumerate(headers)).rstrip()]
    out.append("  ".join("-" * widths[i] for i in range(len(headers))))
    for row in rows:
        out.append("  ".join(str(cell).ljust(widths[i]) for i, cell in enumerate(row)).rstrip())
    return "\n".join(out)


def cmd_path(args, emitter):
    payload = paths.describe()
    human = "\n".join(
        "{:<20} {}".format(key, value) for key, value in payload.items() if value is not None
    )
    return payload, human


def cmd_version(args, emitter):
    # The `compat` block is what ADR-0011's "compatibility is declared, not assumed"
    # costs: a client — the desktop app is the first — reads the shape numbers before
    # it writes, and degrades to read-only when the store carries one it does not
    # understand. It lives on `version` because that is the call a client makes first.
    payload = {
        # The executable release identity deliberately differs from `current`, which is
        # the mutable core-store selection. Old and development installs report null.
        "cli_version": _cli_version(),
        "current": versions.current(),
        "installed": versions.installed(),
        "core": str(paths.core_dir()),
        "compat": compat.describe(),
    }
    schemas = payload["compat"]["store_schemas"]
    lines = [
        "cli: {}".format(payload["cli_version"] or "(unknown)"),
        "current: {}".format(payload["current"] or "(none)"),
        "installed: {}".format(", ".join(payload["installed"]) or "(none)"),
        "json contract: {}".format(payload["compat"]["json_contract"]),
        "store shapes: {}".format(
            ", ".join("{}={}".format(k, schemas[k]) for k in sorted(schemas))
        ),
    ]
    newest = payload["installed"][-1] if payload["installed"] else None
    active = payload["current"]
    if newest and (not active or versions.sort_key(newest) > versions.sort_key(active)):
        lines.append(
            "hint: {0} is installed but not active. Run `devteam store use {0}`, "
            "then `devteam sync --all`.".format(newest)
        )
    return payload, "\n".join(lines)


def _cli_version():
    """The installer stamps this file beside the Python package; source trees do not."""
    stamp = Path(__file__).resolve().parent.parent / "cli-version.json"
    try:
        value = json.loads(stamp.read_text(encoding="utf-8")).get("version")
    except (OSError, ValueError, AttributeError):
        return None
    return value if isinstance(value, str) and versions.parse_semver(value) is not None else None


def cmd_compat(args, emitter):
    # ADR-0011 named this the missing enforcement point: `compat.unsupported_by()`
    # implemented the comparison but had no caller outside its tests, so "the app
    # degrades to read-only" had nothing that actually asked the question. This is
    # that caller — a client states what it understands and gets back a boolean it
    # can branch on, computed by the framework rather than re-derived per client.
    description = compat.describe()
    payload = {
        "json_contract": description["json_contract"],
        "min_app_version": description["min_app_version"],
        "store_schemas": description["store_schemas"],
        "client_schemas": None,
        "may_write": None,
        "unsupported": {},
    }

    unsupported = {}
    parsed = None
    if args.client is not None:
        parsed = compat.parse_client_schemas(args.client, "--client")
    elif args.client_file is not None:
        # The label names the flag, not just the path: `--client-file /nope/x.json could
        # not be read`. That attribution was lost when this call site stopped carrying its
        # own reader, and it is the exact property `compat`'s docstring argues for.
        parsed = compat.load_client_schemas(
            args.client_file, source="--client-file {}".format(args.client_file)
        )
    else:
        # Neither flag: fall back to the global declaration seam, so a client that
        # exported `DEVTEAM_CLIENT_SCHEMAS` once gets `may_write` from a bare
        # `devteam compat` instead of having to restate the same file in a second flag
        # form. An explicit `--client`/`--client-file` outranks it — more specific wins,
        # the same precedence the seam itself uses between flag and variable.
        declaration = compat.client_declaration(
            getattr(args, "client_schemas", None), os.environ
        )
        if declaration is not None:
            parsed = declaration.schemas

    if parsed is not None:
        unsupported = compat.unsupported_by(parsed)
        payload["client_schemas"] = parsed
        payload["unsupported"] = unsupported
        # A boolean the client can branch on directly, rather than inferring the
        # verdict from whether `unsupported` happens to be empty — inference is how
        # a client gets exactly this backwards.
        payload["may_write"] = not unsupported

    lines = [
        "json contract: {}".format(payload["json_contract"]),
        "min app version: {}".format(payload["min_app_version"] or "(none asserted)"),
        "store shapes: {}".format(
            ", ".join(
                "{}={}".format(k, payload["store_schemas"][k])
                for k in sorted(payload["store_schemas"])
            )
        ),
    ]
    if payload["client_schemas"] is not None:
        if payload["may_write"]:
            lines.append("may_write: yes — this client understands every shape the store uses")
        else:
            lines.append("may_write: no — upgrade the client before it writes to this store")
            for name in sorted(unsupported):
                info = unsupported[name]
                lines.append(
                    "  {:<16} store={} client={}".format(name, info["store"], info["client"])
                )
    return payload, "\n".join(lines)


def cmd_machine_adopt(args, emitter):
    payload = machine_module.adopt(args.machine_id)
    return payload, machine_module.human(payload)


def cmd_machine_merge(args, emitter):
    payload = machine_module.merge(args.machine_id, apply=args.apply)
    return payload, machine_module.merge_human(payload)


def cmd_store_list(args, emitter):
    installed = versions.installed()
    active = versions.current()
    pinned = versions.pinned_versions()
    rows = [
        (v, "current" if v == active else "", "pinned" if v in pinned else "") for v in installed
    ]
    payload = {"installed": installed, "current": active, "pinned": sorted(pinned)}
    human = _table(rows, ["VERSION", "ACTIVE", "PINNED"]) if rows else "no version installed"
    return payload, human


def cmd_store_install(args, emitter):
    result = versions.install(
        args.source,
        version=args.version,
        force=args.force,
        make_current=args.activate,
        activate_if_newer=args.activate_if_newer,
    )
    payload = dict(result, current=versions.current(), source=str(Path(args.source).resolve()))
    template = (
        "installed {} into the core (current: {})"
        if result["installed_now"]
        else "already installed: {} (current: {})"
    )
    return payload, template.format(result["version"], payload["current"])


def cmd_store_use(args, emitter):
    versions.set_current(args.version)
    return {"current": args.version}, "current = {}".format(args.version)


def cmd_store_gc(args, emitter):
    result = versions.gc(dry_run=not args.apply)
    if args.apply:
        human = "removed: {}".format(", ".join(result["removed"]) or "(nothing)")
    else:
        human = "would remove: {}\nkept: {}\n(pass --apply to remove)".format(
            ", ".join(result["would_remove"]) or "(nothing)", ", ".join(result["kept"])
        )
    return result, human


def cmd_store_access(args, emitter):
    if not args.repair:
        result = sandbox_access.check()
    else:
        sandbox_access.refuse_unattended()
        note = "checking with Codex's sandbox; this can take minutes and Windows may ask for approval"
        result = sandbox_access.repair(before_probe=None if emitter.as_json else lambda: emitter.warn(note))
    return result, sandbox_access.human(result)


def cmd_bind(args, emitter):
    # Here, not in `bind_module.bind()`: `sync`, `sync --all` and `migrate` all call
    # that function, and a refusal there would stop a project that was already bound
    # over a v2 install from ever syncing again. Only a bind the user asked for is
    # refused. Binding over a v2 install used to succeed — it adopted the old relative
    # links and left the vendored tree tracked in git, where `doctor` could no longer
    # see it. `--mode vendored` is let through: that path already quarantines any
    # existing tree before re-vendoring.
    #
    # The pre-v2.1.0 shape, `.claude/dev-team-agents/`, is refused in every mode: no
    # mode moves it, and its committed links collide with the ones any bind writes.
    root = project.resolve_root(args.path)
    if root.is_dir() and migrate.pre_root_install(root):
        raise migrate.pre_root_error(root)
    if args.mode != "vendored":
        leftover = migrate.leftover_trees(root) if root.is_dir() else []
        if leftover:
            raise ConflictError(
                "{} is a v2 vendored install ({} under {}/) — bind would leave that tree "
                "behind".format(root, ", ".join(leftover), project.PROJECT_DIR),
                hint="Run `devteam migrate` — it shows a plan first, binds, and moves the "
                "old tree into a dated quarantine rather than deleting it.",
                details={"reason": bind_module.V2_INSTALL_REASON},
            )
    if args.pin is not None:
        paths.validate_version(args.pin)
    result = bind_module.bind(
        args.path,
        provider_names=args.provider,
        mode=args.mode,
        pin=args.pin,
        emitter=emitter,
    )
    # Here and not in `bind_module.bind()`, for the same reason as the refusal above: `sync`,
    # `sync --all` and `migrate` call that function, and none of them should download
    # anything. A project bound for the first time gets the tools its agents expect (ADR-0060).
    result["tools"] = _bind_tools(emitter, skip=getattr(args, "no_tools", False))
    human = "\n".join(
        [
            "bound {}".format(result["path"]),
            "  identity  {}{}".format(
                result["project_id"], " (created)" if result["identity_created"] else ""
            ),
            "  version   {}".format(result["version"]),
            "  mode      {}".format(result["mode"]),
            "  providers {}".format(", ".join(result["providers"])),
            "  artifacts {}".format(result["artifacts"]),
        ]
        + (
            ["  pin       {}".format(result["pin"])] if result.get("pin") else []
        )
        + (
            [
                "  retired   {} path(s) moved to quarantine".format(len(result["retired"])),
            ]
            if result.get("retired")
            else []
        )
        + (
            [
                "  merged    {} — project config, commit these yourself".format(
                    ", ".join(result["merged_project_files"])
                ),
            ]
            if result.get("merged_project_files")
            else []
        )
        + _preferences_import_lines(result.get("preferences_import"))
        + _bind_tools_lines(result["tools"])
    )
    return result, human


def _bind_tools(emitter, skip=False):
    """`tools.install` for a bind: progress on stderr, and a failure never fails the bind.

    ``skip`` is `--no-tools`: the desktop app binds with it and runs `tools install` as a step of
    its own, with a deadline sized for a first download (ADR-0060).
    """
    if skip:
        return {"skipped_all": "--no-tools", "tools": [], "bin_dir": None, "platform": None, "on_path": None}
    if not tools.skip_requested():
        emitter.stderr.write(tools.header() + "\n")
    try:
        return tools.install(progress=lambda entry: emitter.stderr.write(tools.format_entry(entry) + "\n"))
    except Exception as exc:  # noqa: BLE001 - the project is bound; the tools are a bonus
        emitter.warn("tools not installed: {}".format(exc))
        return {"skipped_all": str(exc), "tools": [], "bin_dir": None, "platform": None, "on_path": None}


def _bind_tools_lines(report):
    """The bind summary's tools line: counts only — each tool already went out as progress."""
    if report.get("skipped_all"):
        return ["  tools     not installed ({})".format(report["skipped_all"])]
    counts = {}
    for entry in report["tools"]:
        counts[entry["status"]] = counts.get(entry["status"], 0) + 1
    order = (tools.INSTALLED, tools.PRESENT, tools.SKIPPED, tools.FAILED)
    lines = ["  tools     " + ", ".join("{} {}".format(counts[s], s) for s in order if counts.get(s))]
    lines += ["  " + line for line in tools.summary_lines(report)[1 + len(report["tools"]):]]
    return lines


def _preferences_import_lines(report):
    """The human summary of `prefs.import_legacy`, or nothing when there was no file."""
    if not report:
        return []
    if report.get("problem"):
        return ["  prefs     {} not imported: {}".format(report["source"], report["problem"])]
    return [
        "  prefs     {} imported from {}, file moved to quarantine".format(
            len(report["imported"]), report["source"]
        )
    ]


def cmd_unbind(args, emitter):
    result = bind_module.unbind(
        args.path, project_id=args.project_id, keep_artifacts=args.keep_artifacts
    )
    lines = [
        "unbound {}".format(result["path"]),
        "  unlinked    {}".format(len(result["unlinked"])),
        "  quarantined {}".format(len(result["quarantined"])),
        "  kept        {}".format(", ".join(result["kept"])),
    ]
    if result["removed_dirs"]:
        lines.append("  removed     {} empty dir(s)".format(len(result["removed_dirs"])))
    if result["quarantined"]:
        lines.append("  quarantine  {}".format(result["quarantined"][0]["to"]))
    if result["problems"]:
        lines.append("  problems    {}".format(len(result["problems"])))
    return result, "\n".join(lines)


def _list_preferences(project_id, version):
    """The three preferences the app's Projects table shows, or all-null.

    Best-effort by design: one project with no resolvable version or an unreadable
    layer must not fail the whole listing, and a value of an unexpected type is
    reported as `null` (silence) rather than coerced into a claim.
    """
    empty = {"auto_update": None, "worktree_active": None, "suppress_notifications": None}
    if not version:
        return empty
    try:
        values = prefs.resolve(project_id, version)["values"]
    except DevteamError:
        return empty
    out = {}
    for key in empty:
        value = values.get(key)
        if key == "suppress_notifications":
            ok = isinstance(value, (bool, list))
        else:
            ok = isinstance(value, bool)
        out[key] = value if ok else None
    return out


def _list_layout(path, exists):
    """``layout`` and ``upgrade_available`` for one row — ``null`` when unreadable.

    The app offers Upgrade from this: a project already on the current layout has
    nothing to move, and asking `upgrade` anyway only earns a refusal.
    """
    current = None
    if exists:
        try:
            if project.load(path) is not None:
                current = project.layout(path)
        except Exception:  # a malformed project.json is doctor's finding, not list's
            current = None
    return {
        "layout": current,
        "upgrade_available": None if current is None else current < project.CURRENT_LAYOUT,
    }


def cmd_list(args, emitter):
    entries = registry.entries()
    active = versions.current()
    rows = []
    payload_projects = []
    for project_id, entry in sorted(entries.items(), key=lambda kv: kv[1].get("path", "")):
        pin = entry.get("pin")
        resolved = pin or active
        drift = "pinned" if pin and pin != active else ""
        exists = Path(entry.get("path", "")).is_dir()
        if not exists:
            drift = "MISSING"
        rows.append(
            (
                _short(project_id),
                entry.get("path", ""),
                ",".join(entry.get("providers", [])),
                entry.get("mode", ""),
                resolved or "?",
                drift,
            )
        )
        payload_projects.append(
            {
                "project_id": project_id,
                "path": entry.get("path"),
                "providers": entry.get("providers", []),
                "mode": entry.get("mode"),
                "pin": pin,
                "resolves_to": resolved,
                "path_exists": exists,
                "preferences": _list_preferences(project_id, resolved),
                **_list_layout(entry.get("path", ""), exists),
            }
        )
    payload = {"current": active, "projects": payload_projects}
    human = (
        _table(rows, ["ID", "PATH", "PROVIDERS", "MODE", "VERSION", "NOTE"])
        if rows
        else "no project bound yet — run `devteam bind` inside one"
    )
    return payload, human


def _problem_lines(problems):
    lines = []
    for problem in problems:
        lines.append("    {}: {}".format(problem["project_id"], problem["error"]))
        if problem.get("hint"):
            lines.append("      hint: {}".format(problem["hint"]))
    return lines


def cmd_sync(args, emitter):
    if args.all:
        result = bind_module.sync_all(emitter=emitter)
        summary = "synced {} project(s){}".format(
            len(result["synced"]),
            "" if not result["problems"] else "; {} problem(s)".format(len(result["problems"])),
        )
        return result, "\n".join([summary] + _problem_lines(result["problems"]))
    if args.project_id:
        result = bind_module.sync_project(args.project_id, emitter=emitter)
    else:
        root = project.resolve_root(args.path)
        data = project.load(root)
        if data is None:
            raise UsageError(
                "{} is not a bound project".format(root),
                hint="Run `devteam bind` first.",
                details={"reason": bind_module.NOT_BOUND_REASON},
            )
        result = bind_module.sync_project(data["project_id"], emitter=emitter)
    return result, "synced {} to {}".format(result["path"], result["version"])


def cmd_pin(args, emitter):
    root = project.resolve_root(args.path)
    data = project.load(root)
    if data is None:
        raise UsageError("{} is not a bound project".format(root))
    if args.release:
        entry = registry.set_pin(data["project_id"], None)
        human = "pin released — {} now follows current".format(root)
    else:
        if not args.version:
            raise UsageError("pass a version to pin, or --release to clear the pin")
        paths.validate_version(args.version)
        versions.require(args.version)
        entry = registry.set_pin(data["project_id"], args.version)
        human = "pinned {} to {}".format(root, args.version)
    return {"project_id": data["project_id"], "pin": entry.get("pin"), "path": str(root)}, human


def cmd_update(args, emitter):
    if args.check:
        result = update.check()
        human = "latest {} | installed: {} | current: {}".format(
            result["latest_ref"], ", ".join(result["installed"]) or "(none)", result["current"] or "(none)"
        )
        return result, human
    result = update.run(
        ref=args.ref,
        activate=not args.no_activate,
        sync=not args.no_sync and getattr(args, "account_gate", gate.ALLOWED) != gate.CORE_ONLY,
        force=args.force,
        sha256=args.sha256,
        emitter=emitter,
        collect=not args.no_gc,
    )
    lines = [
        "{} {} | current: {} | synced {} project(s)".format(
            "installed" if result["installed_now"] else "already present:",
            result["version"],
            result["activated"] or versions.current(),
            result["synced"],
        )
    ]
    integrity = result.get("integrity")
    if integrity and not integrity.get("verified"):
        lines.append(
            "  integrity NOT verified (no digest pinned) — sha256 {}".format(integrity["sha256"])
        )
    if result["problems"]:
        lines.append("  {} project(s) failed to sync:".format(len(result["problems"])))
        lines.extend(_problem_lines(result["problems"]))
    collected = result["gc"]
    if collected and collected["error"]:
        lines.append("  old versions not removed: {}".format(collected["error"]))
    elif collected and collected["removed"]:
        lines.append("  removed {} old version(s): {}".format(
            len(collected["removed"]), ", ".join(collected["removed"])
        ))
    return result, "\n".join(lines)


def cmd_migrate(args, emitter):
    if getattr(args, "pin", None) is not None:
        paths.validate_version(args.pin)
    if args.untrack and not args.apply:
        # A preview writes nothing — least of all git's index.
        raise UsageError("--untrack only acts with --apply", hint="Run `devteam migrate --apply --untrack`.")
    if args.apply:
        result = migrate.apply(
            args.path,
            provider_names=args.provider,
            mode=args.mode,
            pin=args.pin,
            emitter=emitter,
            untrack_paths=args.untrack,
        )
        lines = [
            "migrated {} ({} layout)".format(result["path"], result["layout"]),
            "  identity   {}{}".format(
                result["project_id"], " (adopted)" if result["adopted_identity"] else ""
            ),
            "  version    {}".format(result["version"]),
            "  quarantine {}".format(result["quarantine_dir"] or "(nothing moved)"),
            "  preserved  {}".format(", ".join(result["preserved"])),
        ]
        for move in result["memory_moved"]:
            lines.append("  memory     {} -> {}".format(move["from"], move["to"]))
        if result["context_paths_added"]:
            lines.append("  context    added {}".format(", ".join(result["context_paths_added"])))
        if result["untracked"]:
            lines.append(
                "  git        {} path(s) removed from the index (files kept) — review and "
                "commit".format(len(result["untracked"]))
            )
        if result["untrack_problem"]:
            lines.append("  git        not untracked: {}".format(result["untrack_problem"]))
        untrack = [
            path
            for path in result["git_tracked"] + result["git_tracked_artifacts"] + result["retired_links"]
            if path not in set(result["untracked"])
        ]
        if untrack and not result["untracked"]:
            lines.append(
                "  git        {} path(s) still tracked — commit their removal:".format(len(untrack))
            )
            lines.append("               git rm -r --cached {}".format(" ".join(untrack)))
        if result["unrecognised"]:
            lines.append("  left alone {}".format(", ".join(result["unrecognised"])))
        return result, "\n".join(lines)

    result = migrate.plan(args.path, provider_names=args.provider, mode=args.mode, pin=args.pin)
    lines = ["migration plan for {} (nothing changed)".format(result["path"])]
    lines.extend("  - {}".format(action) for action in result["actions"])
    untrack = result["git_tracked"] + result["git_tracked_artifacts"]
    if untrack:
        lines.append("  after --apply, untrack them (the files stay on disk) — or pass --untrack:")
        lines.append("    git rm -r --cached {}".format(" ".join(untrack)))
    lines.append("  run again with --apply to execute")
    return result, "\n".join(lines)


def cmd_doctor(args, emitter):
    if getattr(args, "machine", False):
        result = doctor.run_machine()
    else:
        target = None if args.no_project else (args.path or ".")
        result = doctor.run(project_root=target, reassign_identity=args.reassign_identity)
    lines = []
    for item in result["findings"]:
        marker = {"ok": "ok  ", "info": "info", "warn": "WARN", "fail": "FAIL"}[item["level"]]
        lines.append("{} [{}] {}".format(marker, item["category"], item["message"]))
        if item.get("hint"):
            lines.append("        hint: {}".format(item["hint"]))
        if item.get("fix"):
            lines.append("        fix:  {}".format(item["fix"]))
    lines.append("status: {}".format(result["status"]))
    return result, "\n".join(lines)


def cmd_detect(args, emitter):
    result = detect.run(args.path)
    stack = result["stack"]["primary"] or "no known stack"
    kind = result["project_type"]
    lines = [
        "folder     {}".format(result["path"]),
        "stack      {}".format(stack),
        "looks like {} ({} confidence)".format(kind["suggested"], kind["confidence"]),
        "providers  installed: {}; suggested: {}".format(
            ", ".join(p["name"] for p in result["providers"]["installed"]) or "none",
            result["providers"]["suggested"] or "none",
        ),
    ]
    task = result["first_task"]
    if task:
        lines.append("first task {} (read-only)".format(task["label"]))
    return result, "\n".join(lines)


#: Used only when commands.json carries no `featured` key at all (ADR-0030 section 5).
_FALLBACK_FEATURED = ("plan", "fix", "review", "commit", "pr")


def _featured_commands():
    try:
        with (Path(__file__).resolve().parent.parent / "commands.json").open("r", encoding="utf-8") as stream:
            entries = json.load(stream).get("commands", {})
    except (OSError, ValueError):
        return list(_FALLBACK_FEATURED)
    if not any("featured" in meta for meta in entries.values() if isinstance(meta, dict)):
        return list(_FALLBACK_FEATURED)
    return [name for name, meta in entries.items() if isinstance(meta, dict) and meta.get("featured")]


def cmd_check(args, emitter):
    result = check_module.run(args.path, args.base)
    return result, check_module.render(result)


def cmd_mine_sessions(args, emitter):
    result = mining.sessions(project.resolve_root(args.path))
    return result, mining.render_sessions(result)


def cmd_mine_reviews(args, emitter):
    result = mining.reviews(project.resolve_root(args.path))
    return result, mining.render_reviews(result)


MEMORY_STDIN_TIMEOUT = 2.0


def _memory_context(args):
    root = project.resolve_root(args.path)
    store, memory_dir, state_dir = memory_module.locate(root)
    return root, store, memory_dir, state_dir


def _memory_payload(args):
    fields = {k: getattr(args, k) for k in ("title", "done", "decisions", "next", "agent") if getattr(args, k, None)}
    if fields:
        return fields
    try:
        raw = "" if sys.stdin is None or sys.stdin.isatty() else _read_hook_stdin(MEMORY_STDIN_TIMEOUT)
        data = json.loads(raw) if raw.strip() else {}
    except (OSError, ValueError, RecursionError):
        raise UsageError("stdin is not valid JSON", hint='Pipe {"title": ..., "done": ..., "decisions": ..., "next": ...}.')
    if not isinstance(data, dict):
        raise UsageError("stdin must be a JSON object")
    return data


def cmd_memory_add(args, emitter):
    root, store, memory_dir, state_dir = _memory_context(args)
    fields = _memory_payload(args)
    if not isinstance(fields.get("title"), str) or not fields["title"].strip():
        raise UsageError("a title is required", hint="Pass --title, or a JSON object with a title on stdin.")
    if not (store / project.PROJECT_DIR).is_dir() or project.load(store) is None:
        raise UsageError("{} is not a bound project".format(store), hint="Run `devteam bind` first.")
    captured = {}
    current = _current_branch(root)
    named = None if current in ("detached", "unknown") else current

    def build(content, now):
        text, captured["id"] = memory_module.add_entry(content, fields, now, branch=named)
        return text

    try:
        written = memory_module.commit(memory_dir / memory_module.SUMMARY, build, store=store, state=state_dir, base=root)
    except (memory_module.MemoryWriteError, OSError) as error:
        raise EnvError("could not write the session summary: {}".format(error))
    result = {"id": captured["id"], "written": written["written"], "rotated": written["dropped"],
              "warnings": list(written["warnings"])}
    try:
        memory_module.record_pending(state_dir, captured["id"], Path(root).resolve())
    except (ConflictError, OSError) as error:
        result["anchor_warning"] = "the session anchor was not recorded: {}".format(error)
    return result, "added entry {}".format(captured["id"])


def cmd_memory_search(args, emitter):
    _root, _store, memory_dir, _state = _memory_context(args)
    result = memory_module.search(memory_dir, args.query, max(1, args.limit))

    def human():
        rows = ["{}  {}  {}  [{}]  {}".format(r["id"], r["date"], r["title"], r["source"], r["snippet"])
                for r in result["results"]]
        return "\n".join(rows) or "no matching entry"

    return result, human


def _current_branch(root):
    lines = project.git_lines(root, "branch", "--show-current")
    return (lines[0] if lines else "") or "detached"


def cmd_memory_show(args, emitter):
    root, _store, memory_dir, _state = _memory_context(args)
    if args.id:
        entry, source = memory_module.find(memory_dir, args.id)
        if entry is None:
            raise UsageError("no memory entry {}".format(args.id), hint="List ids with `devteam memory search`.")
        result = {"found": True, "branch_known": True, "entry": memory_module.entry_view(entry, source)}
    elif args.latest:
        wanted = args.branch or _current_branch(root)
        summary, _archive = memory_module.load(memory_dir)
        entry, known = memory_module.latest(summary, wanted)
        result = {"found": entry is not None, "branch": wanted if known else None, "branch_known": known,
                  "entry": memory_module.entry_view(entry) if entry else None}
    else:
        raise UsageError("pass an entry id or --latest")
    return result, (result["entry"] or {}).get("text") or "no entry"


def cmd_memory_transcript(args, emitter):
    root, _store, memory_dir, _state = _memory_context(args)
    entry, _source = memory_module.find(memory_dir, args.id)
    if entry is None:
        raise UsageError("no memory entry {}".format(args.id), hint="List ids with `devteam memory search`.")
    result = memory_module.transcript(entry, root, args.turns)

    def human():
        head = "transcript {}: {}".format(result["id"], result["status"])
        if result["provider"]:
            head += " ({} {})".format(result["provider"], result["session"])
        return "\n\n".join([head] + ["[{}] {}".format(t["role"], t["text"]) for t in result["turns"]])

    return result, human


def cmd_memory_status(args, emitter):
    root = project.resolve_root(args.path)
    result = memory_module.status(root)
    human = "{} entries (cap {}), {} bytes, {} incomplete, {} out of order, archive {}, {} pending anchor(s)".format(
        result["entries"], result["cap"], result["bytes"], result["incomplete_stubs"], result["out_of_order"],
        result["archive"]["entries"] if result["archive"]["present"] else "absent", result["pending_anchors"])
    return result, human


def cmd_start(args, emitter):
    """Detect, then set the project up with the defaults. The user never sees how."""
    root = project.resolve_root(args.path)
    found = detect.run(str(root), provider=args.provider, project_type=args.type)
    # Without `--provider`: every provider the project already uses that starts (a project set
    # up for several keeps all of them), else detect's `suggested` (only ever a tool that
    # starts), else nothing — and the bind falls back to the project's own providers or the
    # default. The app preselects the first of the same order.
    info = found["providers"]
    usable = {entry["name"] for entry in info["installed"] if entry["usable"]}
    chosen = [args.provider] if args.provider else (
        [name for name in info["in_project"] if name in usable]
        or ([info["suggested"]] if info["suggested"] else None)
    )
    bound, _human = cmd_bind(
        argparse.Namespace(
            path=str(root), provider=chosen, mode="auto", pin=None, no_tools=args.no_tools
        ),
        emitter,
    )
    featured = _featured_commands()
    task = found["first_task"]
    lines = [
        "Project ready. Start with one of these: {}".format(
            ", ".join("/devteam:{}".format(name) for name in featured)
        )
    ]
    if not any(entry["usable"] for entry in found["providers"]["installed"]):
        lines.append("")
        lines.append(
            "No AI coding tool on this computer starts. Run `devteam doctor --machine` to see how to fix it."
        )
    if task:
        lines.append("")
        lines.append("Suggested first task, read-only: {}".format(task["label"]))
        if task["launch"]:
            lines.append("  {}".format(" ".join(shlex.quote(part) for part in task["launch"]["argv"])))
    payload = {
        "bound": True,
        "project_id": bound["project_id"],
        "detect": found,
        "featured_commands": featured,
        "first_task": task,
    }
    return payload, "\n".join(lines)



def _bound_project(path=None, required=True):
    """``(root, project_id)`` for a path, or ``(root, None)`` when unbound."""
    root = project.resolve_root(path)
    data = project.load(root)
    if data is None:
        if required:
            raise UsageError(
                "{} is not a bound project".format(root),
                hint="Run `devteam bind` first.",
                details={"reason": bind_module.NOT_BOUND_REASON},
            )
        return root, None
    return root, data["project_id"]


def _catalog_version(args):
    """This project's pin, else the active version — same resolution as ``prefs``."""
    _root, project_id = _bound_project(getattr(args, "path", None), required=False)
    pin = (registry.get(project_id) or {}).get("pin") if project_id else None
    return versions.resolve(pin), project_id


def _catalog_row(kind, entry):
    if entry.get("malformed"):
        note = "MALFORMED: {}".format(entry["error"])
        if kind == "agents":
            return (entry["name"], "-", "-", entry["path"], note)
        if kind == "skills":
            return (entry["name"], entry.get("category") or "-", entry["path"], note)
        return (entry["name"], entry["path"], note)
    if kind == "agents":
        return (
            entry["name"],
            entry.get("tier") or "-",
            entry.get("model") or "-",
            entry["path"],
            entry.get("description") or "-",
        )
    if kind == "skills":
        return (entry["name"], entry.get("category") or "-", entry["path"], entry.get("description") or "-")
    return (entry["name"], entry["path"], entry.get("description") or "-")


_CATALOG_HEADERS = {
    "agents": ["NAME", "TIER", "MODEL", "PATH", "DESCRIPTION"],
    "skills": ["NAME", "CATEGORY", "PATH", "DESCRIPTION"],
    "commands": ["NAME", "PATH", "DESCRIPTION"],
}


def cmd_catalog(args, emitter):
    version, project_id = _catalog_version(args)
    result = catalog.summary(version)
    payload = {
        "version": version,
        "project_id": project_id,
        "counts": result["counts"],
        "malformed": result["malformed"],
    }
    lines = ["version: {}".format(version)]
    if project_id:
        lines.append("project: {}".format(_short(project_id)))
    for kind in catalog.KINDS:
        note = (
            "  ({} malformed)".format(result["malformed"][kind]) if result["malformed"][kind] else ""
        )
        lines.append("{:<10} {}{}".format(kind, result["counts"][kind], note))
    return payload, "\n".join(lines)


def _cmd_catalog_kind(kind):
    def handler(args, emitter):
        version, project_id = _catalog_version(args)
        featured_only = bool(getattr(args, "featured", False))
        entries = catalog.list_kind(kind, version, featured_only=featured_only)
        rows = [_catalog_row(kind, entry) for entry in entries]
        payload = {
            "version": version,
            "project_id": project_id,
            kind: entries,
            "count": len(entries),
        }
        human = (
            _table(rows, _CATALOG_HEADERS[kind])
            if rows
            else "no {} found in version {}".format(kind, version)
        )
        return payload, human

    return handler


cmd_catalog_agents = _cmd_catalog_kind("agents")
cmd_catalog_skills = _cmd_catalog_kind("skills")
cmd_catalog_commands = _cmd_catalog_kind("commands")


def cmd_catalog_show(args, emitter):
    version, project_id = _catalog_version(args)
    result = catalog.show(args.name, version)
    payload = dict(result)
    payload["project_id"] = project_id
    lines = ["{} ({})".format(result["name"], result["kind"])]
    lines.append("  path      {}".format(result["path"]))
    lines.append("  version   {}".format(result["version"]))
    if result.get("tier"):
        lines.append("  tier      {}".format(result["tier"]))
    if result.get("model"):
        lines.append("  model     {}".format(result["model"]))
    if result.get("category"):
        lines.append("  category  {}".format(result["category"]))
    if result.get("description"):
        lines.append("  {}".format(result["description"]))
    lines.append("")
    lines.append(result["body"])
    return payload, "\n".join(lines)


def _notification_line(record):
    return "{:<8} {}  {}".format(record["level"], _short(record["project_id"]), record["message"])


def cmd_notifications_list(args, emitter):
    records = notifications.collect(args.project or None, unseen_only=args.unseen)
    payload = {"notifications": records, "count": len(records)}
    human = "\n".join(_notification_line(r) for r in records) or "no notifications"
    return payload, human


def cmd_notifications_ack(args, emitter):
    marked = notifications.ack(args.ids, all_=args.all, project_ids=args.project or None)
    return {"acknowledged": marked, "count": len(marked)}, "acknowledged {}".format(len(marked))


def _watch_interval(text):
    # Zero or a negative value would make `watch` a busy loop of `stat` calls.
    try:
        value = float(text)
    except ValueError:
        raise argparse.ArgumentTypeError("not a number: {!r}".format(text))
    if not value >= 0.01:
        raise argparse.ArgumentTypeError("must be at least 0.01 seconds")
    return value


def _since_epoch(text):
    # `float()` takes "nan" and "inf": a nan compares false to everything and would keep every session.
    try:
        value = float(text)
    except ValueError:
        raise argparse.ArgumentTypeError("not a number: {!r}".format(text))
    if not math.isfinite(value) or value < 0:
        raise argparse.ArgumentTypeError("must be a finite epoch, 0 or more: {!r}".format(text))
    return value


def _iso_date(text):
    try:
        parsed = datetime.date.fromisoformat(text)
    except (TypeError, ValueError):
        raise argparse.ArgumentTypeError("expected a real YYYY-MM-DD date: {!r}".format(text))
    if parsed.isoformat() != text:
        raise argparse.ArgumentTypeError("expected YYYY-MM-DD: {!r}".format(text))
    return text


def cmd_notifications_watch(args, emitter):
    def emit(event):
        human = None
        if event["event"] == "notification":
            human = _notification_line(event["notification"])
        emitter.stream(event, human)

    reason = notifications.watch(emit, interval=args.interval)
    return {"reason": reason}, None


#: How long a hook-only command waits for its payload. A hook pipes the JSON and closes
#: stdin at once; anything slower is not a hook, and waiting on it is what hung every
#: caller that inherited an open stdin it never wrote to (the contract sweep, a shell).
HOOK_STDIN_TIMEOUT = 5.0


def _read_hook_stdin(timeout=HOOK_STDIN_TIMEOUT):
    """Everything on stdin up to EOF, or what arrived before ``timeout``; never blocks longer."""
    fd = sys.stdin.fileno()
    deadline = time.monotonic() + timeout
    chunks = []
    if os.name == "nt":
        # select() does not take pipes on Windows: read on a daemon thread and stop waiting at
        # the deadline, keeping what arrived, so an open and silent stdin cannot hang the hook.
        import threading

        def pump():
            try:
                while True:
                    chunk = os.read(fd, 65536)
                    if not chunk:
                        break
                    chunks.append(chunk)
            except OSError:
                pass

        reader = threading.Thread(target=pump, daemon=True)
        reader.start()
        reader.join(timeout)
        return b"".join(list(chunks)).decode("utf-8", "replace")
    import select

    while True:
        left = deadline - time.monotonic()
        if left <= 0:
            break
        ready, _, _ = select.select([fd], [], [], left)
        if not ready:
            break
        chunk = os.read(fd, 65536)
        if not chunk:
            break
        chunks.append(chunk)
    return b"".join(chunks).decode("utf-8", "replace")


def _hook_payload():
    """The hook JSON on stdin, or ``{}`` — a hook must never fail on what it was fed."""
    try:
        if sys.stdin is None or sys.stdin.isatty():
            return {}
        data = json.loads(_read_hook_stdin() or "null")
    except (OSError, ValueError, RecursionError):
        return {}
    return data if isinstance(data, dict) else {}


def _hook_root(args):
    try:
        return project.resolve_root(args.project_root)
    except DevteamError:
        return Path(args.project_root) if args.project_root else Path.cwd()


def cmd_tasks_record(args, emitter):
    result = tasks.record(_hook_root(args), _hook_payload(), provider=args.provider)
    return result, "recorded" if result["recorded"] else "nothing recorded"


def cmd_tasks_mark(args, emitter):
    result = tasks.mark(_hook_root(args), _hook_payload(), args.state)
    return result, "marked ({} open)".format(result["open"]) if result["marked"] else "nothing marked"


def cmd_tasks_retitle(args, emitter):
    result = tasks.retitle(_hook_root(args), _hook_payload())
    return result, "retitled" if result["retitled"] else "nothing retitled"


def cmd_tasks_waiting(args, emitter):
    result = tasks.waiting(_hook_root(args), _hook_payload())
    # The human line is what `session-waiting.sh` reads: fields joined by the unit separator,
    # none of which can hold one (the CLI drops control characters from every text field).
    fields = (result["kind"] or "", result["label"], result["tool"], result["text"], str(result["more"]), result["key"])
    return result, "\x1f".join(fields)


def cmd_tasks_review_open(args, emitter):
    result = tasks.review_open(_hook_root(args), _hook_payload())
    return result, "review window {}".format(result["window"]) if result["recorded"] else "no review window"


def cmd_tasks_review_result(args, emitter):
    result = tasks.review_result(_hook_root(args), _hook_payload())
    return result, "review result recorded" if result["recorded"] else "nothing recorded"


def cmd_tasks_trace_record(args, emitter):
    root = _hook_root(args)
    if args.stop:
        result = trace.settle(root, _hook_payload())
        return result, "trace settled" if result["settled"] else "nothing settled"
    result = trace.capture(root, _hook_payload())
    return result, "span recorded" if result["recorded"] else "nothing recorded"


def _trace_lines(node, depth, lines):
    if node["usage_complete"]:
        tokens = "{} tok".format(node["subtree_tokens"])
    elif node["subtree_tokens"]:
        tokens = "{}+ tok (partial)".format(node["subtree_tokens"])
    else:
        tokens = "tokens n/a"
    lines.append("{}{} [{}] {}  {}s  {}{}".format(
        "  " * depth, node["agent"], node["kind"], node["status"], node["duration_s"], tokens,
        "  ({})".format(node["model"]) if node["model"] else "",
    ))
    for child in node["children"]:
        _trace_lines(child, depth + 1, lines)


def cmd_tasks_trace(args, emitter):
    root = project.resolve_root(args.path)
    result = trace.show(root, args.session)
    if result is None:
        raise EnvError(
            "no execution trace for session {}".format(args.session),
            hint="A trace starts with the session's first agent spawn in a bound project.",
        )
    lines = ["{} {}  {} span(s) · {} tokens · {}s".format(
        result["provider"], result["session_id"], result["totals"]["spans"],
        result["totals"]["tokens"], result["totals"]["duration_s"],
    )]
    for turn in result["turns"]:
        label = "/devteam:{}".format(turn["command"]) if turn["command"] else "turn"
        lines.append("{} @ {}  {} tokens".format(label, turn["turn_at"] if turn["turn_at"] is not None else "?", turn["tokens"]))
        for node in turn["spans"]:
            _trace_lines(node, 1, lines)
    return result, "\n".join(lines)


def cmd_tasks_graph(args, emitter):
    root = graph.project_root(args.project)
    if root is None:
        raise EnvError(
            "no bound project {}".format(args.project),
            hint="`devteam list` shows the bound projects and their ids.",
        )
    result = graph.build(root, args.project, since=args.since)
    spans = sum(1 for n in result["nodes"] if n["kind"] != "main")
    sessions = sum(1 for g in result["groups"] if g["kind"] == "session")
    lines = ["{}  {} session(s) · {} agent span(s){}".format(
        _short(args.project), sessions, spans, " · truncated" if result["truncated"] else "",
    )]
    lines.extend("  notice: {}".format(n) for n in result["notices"])
    return result, "\n".join(lines)


def _insights_lines(result):
    lines = ["{} span(s) in {} session(s) across {} project(s)".format(
        result["sample"]["spans"], result["sample"]["sessions"], result["sample"]["projects"])]
    if result["agents"]:
        lines.append("agents:")
        for row in result["agents"]:
            lines.append("  {} [{}] {} · {} span(s) · {} tok mean · p50 {}s · failed {:.0%} · interrupted {:.0%}".format(
                row["agent"], row["kind"], row["provider"], row["spans"],
                row["tokens_mean"] if row["tokens_mean"] is not None else "n/a",
                row["duration_p50"] if row["duration_p50"] is not None else "?",
                row["failed_rate"], row["interrupted_rate"],
            ))
    if result["commands"]:
        lines.append("commands:")
        for row in result["commands"]:
            lines.append("  {} {} · {} run(s) · {} tok/run".format(
                "/devteam:{}".format(row["command"]) if row["command"] else "(no command)", row["provider"],
                row["runs"], row["tokens_per_run"] if row["tokens_per_run"] is not None else "n/a",
            ))
    if result["suggestions"]:
        lines.append("suggestions:")
        for item in result["suggestions"]:
            lines.append("  [{}]{} {}".format(item["id"], " (dismissed)" if item["dismissed"] else "", item["title"]))
            lines.append("      → {}".format(item["action"]))
    else:
        lines.append("no suggestions ({} subject(s) below a rule's minimum sample)".format(len(result["insufficient"])))
    return lines


def _backlog_root(args):
    return project.resolve_root(args.path)


def _backlog_files(root, sprint):
    return [backlog.resolve_sprint(root, sprint)] if sprint else backlog.sprint_files(root)


def cmd_backlog_ready(args, emitter):
    root = _backlog_root(args)
    claims = backlog.read_claims(root)
    everything = backlog.load_all(root)
    sprints = []
    for path in _backlog_files(root, args.sprint):
        view = backlog.analyze(root, path, everything, claims)
        if args.sprint or view["ready"] or view["in_progress"] or view["blocked"]:
            sprints.append(view)
    lines = []
    for view in sprints:
        lines.append("{}  ready {} · in progress {} · blocked {} · done {}".format(
            view["sprint"], len(view["ready"]), len(view["in_progress"]), len(view["blocked"]), len(view["done"])))
        if view["ready"]:
            lines.append("  ready: {}".format(", ".join(view["ready"])))
        for n, layer in enumerate(view["computed_waves"], 1):
            lines.append("  wave {}: {}".format(n, ", ".join(layer)))
        if view["in_cycle"]:
            lines.append("  in a dependency cycle: {}".format(", ".join(view["in_cycle"])))
        held = [i for i in view["unlayered"] if i not in view["in_cycle"]]
        if held:
            lines.append("  not placeable (behind a cycle or an open dependency outside the sprint): {}".format(", ".join(held)))
    return {"sprints": sprints}, "\n".join(lines) or "no sprint with work left"


def cmd_backlog_status(args, emitter):
    return backlog.status_report(_backlog_root(args), args.scope, args.provider)


def cmd_backlog_lint(args, emitter):
    root = _backlog_root(args)
    everything = backlog.load_all(root)
    findings = []
    for path in _backlog_files(root, args.sprint):
        findings.extend(backlog.lint_file(root, path, everything))
    problems = [f for f in findings if f["level"] == "ERROR"]
    lines = ["{} {} {}: {}".format(f["level"], f["sprint"], f["task"], f["message"]) for f in findings]
    return {"findings": findings, "problems": problems}, "\n".join(lines) or "backlog: no findings"


def cmd_design_slice(args, emitter):
    result = design_module.slice_task(project.resolve_root(args.path), args.task)
    return result, design_module.slice_text(result)


def cmd_backlog_claim(args, emitter):
    result = backlog.claim(
        _backlog_root(args), args.sprint, args.tasks, owner=args.owner, ttl=args.ttl, take_over=args.take_over
    )
    human = "claimed {} for {}".format(", ".join(c["task"] for c in result["claimed"]), result["owner"])
    if result["taken_over"]:
        human += " (taken over: {})".format(", ".join(c["task"] for c in result["taken_over"]))
    return result, human


def cmd_backlog_release(args, emitter):
    result = backlog.release(_backlog_root(args), args.sprint, args.tasks, args.owner)
    return result, "released {}".format(", ".join(result["released"]) or "nothing")


def cmd_backlog_prime(args, emitter):
    result = backlog.prime(_backlog_root(args))
    if result is None:
        return {"active": False, "sprints": [], "claims": []}, ""
    return dict(result, active=True), backlog.prime_text(result)


def cmd_backlog_graph(args, emitter):
    result = backlog.sprint_graph(_backlog_root(args), args.scope)
    return result, "{} sprint(s), {} error(s)".format(len(result.get("nodes", ())), len(result.get("errors", ())))


def _sprint_run_root(args):
    return project.resolve_root(args.path)


def cmd_sprint_run_manifest(args, emitter):
    root = _sprint_run_root(args)
    graph_data = backlog.sprint_graph(root, args.scope)
    if graph_data.get("errors"):
        raise ConflictError("the sprint graph has errors and cannot be authorized", details={"graph": graph_data})
    manifest = sprint_consent.prepare_parent_manifest(
        root, scope=args.scope or "all",
        graph_revision=graph_data.get("approval_revision", graph_data.get("revision")),
        base_branch=args.base, base_head=sprint_orchestration._base_head(root, args.base),
        max_parallel=args.max_parallel, budget_hours=args.budget_hours,
    )
    if manifest is None:
        raise UsageError("invalid sprint orchestration manifest")
    return manifest, manifest["chooser_text"]


def _sprint_claim(root, action, run, *fields):
    fingerprint = sprint_orchestration.parent_fingerprint(action, root, run_id=run, fields=fields)
    if sprint_consent.consume_parent_claim(root, action, fingerprint) is None:
        raise ConflictError("no fresh trusted parent claim matches this command")


def cmd_sprint_run_prepare(args, emitter):
    root = _sprint_run_root(args)
    graph_data = backlog.sprint_graph(root, args.scope)
    fingerprint = sprint_orchestration.parent_fingerprint("prepare", root, args.scope, args.base, args.max_parallel, args.integration_mode)
    grant = sprint_consent.consume_parent_claim(root, "prepare", fingerprint)
    if grant is None:
        raise ConflictError("no fresh trusted parent orchestration claim matches this command")
    result = None
    try:
        manifest = grant.get("manifest") if isinstance(grant, dict) else None
        if (not isinstance(manifest, dict) or manifest.get("scope") != (args.scope or "all")
                or manifest.get("graph_revision") != graph_data.get("approval_revision", graph_data.get("revision"))
                or manifest.get("base_branch") != args.base
                or manifest.get("base_head") != sprint_orchestration._base_head(root, args.base)
                or manifest.get("max_parallel") != args.max_parallel):
            raise ConflictError("the approved orchestration manifest does not match the current graph or command")
        result = sprint_orchestration.find_by_grant(root, grant["grant_id"])
        if result is None:
            result = sprint_orchestration.create(
                root, parent_session=grant["parent_session_id"], base_branch=manifest["base_branch"], graph=graph_data,
                grant_id=grant["grant_id"], integration_mode=("merge-locally-after-quality-gate" if grant["integration_mode"] == "merge-after-gates" else "ask-before-each-merge"), max_parallel=manifest["max_parallel"],
            )
    except (DevteamError, OSError, ValueError, TypeError, KeyError):
        if result is None:
            sprint_consent.release_parent_reservation(root, grant["grant_id"])
        raise
    if not sprint_consent.bind_orchestration(root, grant["grant_id"], result["id"]):
        raise ConflictError("the consumed orchestration grant could not be bound to its record")
    return result, sprint_orchestration.status_text(result)


def cmd_sprint_run_status(args, emitter):
    result = sprint_orchestration.get(_sprint_run_root(args), args.run)
    return result, sprint_orchestration.status_text(result)


def cmd_sprint_run_ready(args, emitter):
    result = sprint_orchestration.ready(_sprint_run_root(args), args.run)
    return result, "ready: {}".format(", ".join(result["ready"]) or "none")


def cmd_sprint_run_intent(args, emitter):
    root = _sprint_run_root(args); _sprint_claim(root, "intent", args.run, args.sprint, args.kind, args.key)
    result = sprint_orchestration.intent(root, args.run, args.sprint, args.kind, args.key)
    return result, "{} intent recorded for {}".format(args.kind, args.sprint)


def cmd_sprint_run_attach(args, emitter):
    root = _sprint_run_root(args); _sprint_claim(root, "attach", args.run, args.sprint, args.key)
    result = sprint_orchestration.attach_captured_fork(root, args.run, args.sprint, args.key)
    return result, "attached captured native fork for {}".format(args.sprint)


def cmd_sprint_run_admit(args, emitter):
    root = _sprint_run_root(args); _sprint_claim(root, "admit", args.run, args.sprint)
    result = sprint_orchestration.authorize_captured_child(root, args.run, args.sprint)
    return result, "authorized captured child for {}".format(args.sprint)


def cmd_sprint_run_record_run(args, emitter):
    root = _sprint_run_root(args); _sprint_claim(root, "record-run", args.run, args.sprint, args.admission, args.child_run)
    result = sprint_orchestration.record_run(root, args.run, args.sprint, args.admission, args.child_run)
    return result, "recorded {}".format(args.child_run)


def cmd_sprint_run_review(args, emitter):
    root = _sprint_run_root(args)
    _sprint_claim(root, "review", args.run, args.sprint, args.head, "passed" if args.passed else "failed", *args.evidence)
    result = sprint_orchestration.quality(
        root, args.run, args.sprint, args.head, args.passed, evidence=args.evidence,
    )
    return result, "quality {} for {}".format("passed" if args.passed else "failed", args.sprint)


def cmd_sprint_run_integrate(args, emitter):
    root = _sprint_run_root(args)
    record = sprint_orchestration.get(root, args.run)
    state = record.get("sprints", {}).get(args.sprint)
    if state is None:
        raise UsageError("unknown sprint {}".format(args.sprint))
    fingerprint = sprint_orchestration.parent_fingerprint(
        "integrate", root, None, record["base"]["branch"], None, None,
        run_id=args.run, sprint=args.sprint, operation_key=args.key, reviewed_head=state.get("reviewed_head"),
    )
    if sprint_consent.consume_parent_claim(root, "integrate", fingerprint) is None:
        raise ConflictError("no fresh trusted parent integration claim matches this command")
    result = sprint_orchestration.integrate(root, args.run, args.sprint, args.key, integration_authorized=True)
    return result, "integrated {}".format(args.sprint)


def cmd_sprint_run_cancel(args, emitter):
    root = _sprint_run_root(args); _sprint_claim(root, "cancel", args.run, args.sprint or "all")
    result = sprint_orchestration.cancel(root, args.run, args.sprint)
    return result, "cancelled {}{}".format(args.run, " / " + args.sprint if args.sprint else "")


def cmd_sprint_run_wait(args, emitter):
    result = sprint_orchestration.wait(_sprint_run_root(args), args.run)
    return result, "ready: {}; active: {}".format(
        ", ".join(result["ready"]) or "none", ", ".join(result["active"]) or "none")


def cmd_sprint_run_finish(args, emitter):
    root = _sprint_run_root(args); _sprint_claim(root, "finish", args.run, "finish")
    result = sprint_orchestration.finish(root, args.run)
    return result, "finished {}".format(args.run)


def cmd_insights_report(args, emitter):
    if (args.trend_from is None) != (args.trend_to is None):
        raise UsageError("--trend-from and --trend-to must be used together")
    if args.trend_from is not None and args.trend_from > args.trend_to:
        raise UsageError("--trend-from must not be after --trend-to")
    result = insights.report(args.project or None, since=args.since, include_dismissed=args.all,
                             trend_from=args.trend_from, trend_to=args.trend_to)
    return result, "\n".join(_insights_lines(result))


def cmd_insights_dismiss(args, emitter):
    result = insights.dismiss(args.suggestion)
    return result, "dismissed {} until its sample reaches {} span(s)".format(result["dismissed"], 2 * result["sample_spans"])


def _tasks_filters(args):
    return dict(
        project_ids=args.project or None,
        since=args.since,
        stale_after=args.stale_after,
        ended_after=args.ended_after,
    )


def _duration(seconds):
    minutes = int(seconds) // 60
    return "{}h{:02d}m".format(minutes // 60, minutes % 60) if minutes >= 60 else "{}m".format(minutes)


def cmd_tasks_list(args, emitter):
    board = tasks.collect(**_tasks_filters(args))
    lines = []
    for item in board["projects"]:
        counts = item["counts"]
        lines.append(
            "{}  todo {} · in progress {} · in review {} · pr/mr created {} · done {}  ({} session(s), {} stale, {} abandoned)".format(
                _short(item["project_id"]),
                counts["todo"],
                counts["in_progress"],
                counts["in_review"],
                counts["pr_created"],
                counts["done"],
                item["sessions_total"],
                item["stale"],
                item["abandoned"],
            )
        )
        for session in item["sessions"]:
            lines.append("  {} {} [{}] {}".format(session["provider"], session["session_id"], session["status"], session["branch"] or ""))
            for task in session["tasks"]:
                review = task.get("review")
                note = ""
                if review:
                    note = {
                        "findings": "  [{} findings]".format(review["findings"]),
                        "unread": "  [result not read]",
                    }.get(review["state"], "  [in review]")
                spent = task["durations"]["in_review"] if review else task["durations"].get(task["status"], 0)
                lines.append("    {:<11} {}  ({}){}".format(task["column"], task["content"], _duration(spent), note))
    return board, "\n".join(lines) or "no tasks"


def cmd_tasks_watch(args, emitter):
    def emit(event):
        human = None
        if event["event"] == "snapshot" and not event["project"].get("removed"):
            human = "{} {}".format(_short(event["project"]["project_id"]), event["project"]["counts"])
        emitter.stream(event, human)

    kwargs = _tasks_filters(args)
    reason = tasks.watch(emit, interval=args.interval, **kwargs)
    return {"reason": reason}, None


def _workflow_inputs(pairs):
    inputs = {}
    for key, value in pairs or []:
        inputs.setdefault(key, []).append(value)
    return inputs


def _input_pair(text):
    key, sep, value = text.partition("=")
    if not sep or not key or not value:
        raise argparse.ArgumentTypeError("expected key=path, got {!r}".format(text))
    return key, value


def _option_pair(text):
    key, sep, value = text.partition("=")
    if not sep or not key or not value:
        raise argparse.ArgumentTypeError("expected key=value, got {!r}".format(text))
    return key, value


def _workflow_options(pairs):
    return dict(pairs or []) or None


# ── autopilot (ADR-0089) ────────────────────────────────────────────────────


def _autopilot_root(args):
    return project.resolve_root(getattr(args, "path", None))


def _autopilot_scope(args):
    """``run_id`` (``--run``) and ``where`` (``--path``, else the current directory) of an agent verb: what the
    resolver picks the run from."""
    return {"run_id": getattr(args, "run", None), "where": getattr(args, "path", None) or os.getcwd()}


def _autopilot_hook_root(args):
    given = getattr(args, "project_root", None) or getattr(args, "path", None)
    try:
        return project.resolve_root(given)
    except DevteamError:
        return Path(given) if given else Path.cwd()


def _autopilot_fields(args):
    return {
        "klass": args.klass, "question": args.question, "options": args.option, "taken": args.taken,
        "confidence": args.confidence, "reversibility": args.reversibility, "files": args.file,
        "commits": args.commit, "revert": args.revert, "blocks": args.blocks, "step": args.step,
        "agent": args.agent, "searched": args.searched, "context": args.context,
    }


def _run_line(run):
    if run is None:
        return "no autopilot run"
    settled = sum(1 for s in run["steps"] if s["status"] in autopilot.SETTLED)
    return "{} {} ({}/{} steps settled, {} decision(s))".format(
        run["run_id"], run["status"], settled, len(run["steps"]), run["counters"].get("decisions", 0))


def _entry_line(entry):
    return "{} {} {}".format(entry["id"], entry.get("class") or "-", entry["question"])


def cmd_autopilot_arm(args, emitter):
    try:
        result = autopilot.arm(_autopilot_hook_root(args), _hook_payload(), provider=args.provider)
    except Exception:  # noqa: BLE001 - a hook never fails loudly
        result = {"armed": False, "source": None}
    return result, None


def cmd_autopilot_pause(args, emitter):
    try:
        result = autopilot.pause(_autopilot_hook_root(args), _hook_payload(), provider=args.provider)
    except Exception:  # noqa: BLE001
        result = {"paused": False}
    return result, "paused the run" if result.get("paused") else "nothing to pause"


def cmd_autopilot_start(args, emitter):
    branches, worktrees = args.branches or [], args.worktrees or []
    if len(branches) != len(worktrees):
        raise UsageError("--branch and --worktree come in pairs, one --worktree per --branch",
                         hint="Pass `--branch <b> --worktree <path>` once per integration branch, the primary first.")
    result = autopilot.start(
        _autopilot_root(args), args.plan, args.run_command, until=args.until, hours=args.hours,
        allow=args.allow or (), steps=args.step or (), branches=list(zip(branches, worktrees)))
    return result, "started {}".format(_run_line(result["run"]))


def cmd_autopilot_resume(args, emitter):
    result = autopilot.resume(_autopilot_root(args), until=args.until, hours=args.hours, **_autopilot_scope(args))
    return result, "resumed {}".format(_run_line(result["run"]))


def cmd_autopilot_status(args, emitter):
    result = autopilot.status(_autopilot_root(args), **_autopilot_scope(args))
    lines = [_run_line(r) for r in result["runs"]]
    return result, "\n".join(lines) if len(lines) > 1 else _run_line(result["run"])


def cmd_autopilot_defer(args, emitter):
    if args.from_hook:
        try:
            result = autopilot.defer_from_hook(_autopilot_hook_root(args), _hook_payload())
        except Exception:  # noqa: BLE001
            result = {"id": None}
        return result, "logged as {}".format(result["id"]) if result.get("id") else "nothing logged"
    if not args.kind:
        raise UsageError("--kind is required", hint="One of: {}.".format(", ".join(autopilot.KINDS)))
    result = autopilot.defer(_autopilot_root(args), args.kind, _autopilot_fields(args), **_autopilot_scope(args))
    return result, _entry_line(result["entry"])


def cmd_autopilot_note(args, emitter):
    result = autopilot.note(_autopilot_root(args), args.entry, _autopilot_fields(args), **_autopilot_scope(args))
    return result, _entry_line(result["entry"])


def cmd_autopilot_step(args, emitter):
    result = autopilot.set_step(_autopilot_root(args), args.step_id, args.status, commits=args.commit or (),
                                **_autopilot_scope(args))
    return result, _run_line(result["run"])


def cmd_autopilot_park(args, emitter):
    result = autopilot.park(_autopilot_root(args), args.step_id, args.entry, blocks=args.blocks or (),
                            **_autopilot_scope(args))
    return result, _run_line(result["run"])


def cmd_autopilot_end(args, emitter):
    result = autopilot.end(_autopilot_root(args), reason=args.reason, **_autopilot_scope(args))
    return result, "ended {}: {}".format(_run_line(result["run"]), result["run"]["end_reason"])


def cmd_autopilot_wait(args, emitter):
    result = autopilot.request_wait(_autopilot_root(args), session=args.session, **_autopilot_scope(args))
    return result, "waiting signal recorded for {}".format(result["run"]["run_id"])


def cmd_autopilot_stop_check(args, emitter):
    try:
        result = autopilot.stop_check(_autopilot_hook_root(args), _hook_payload())
    except Exception:  # noqa: BLE001
        result = {"block": False, "reason": ""}
    return result, result["reason"] if result.get("block") else "no active run to continue"


def cmd_autopilot_prime(args, emitter):
    try:
        result = autopilot.prime(_autopilot_hook_root(args), _hook_payload())
    except Exception:  # noqa: BLE001
        result = {"active": False, "lines": [], "run_id": None}
    return result, "\n".join(result.get("lines") or []) or "no active run"


def cmd_autopilot_push(args, emitter):
    result = autopilot.push(_autopilot_root(args), branch=args.branch, **_autopilot_scope(args))
    return result, "pushed {} to {}".format(result["pushed"]["refspec"], result["pushed"]["remote"])


def cmd_autopilot_merge(args, emitter):
    result = autopilot.merge(_autopilot_root(args), args.source, branch=args.branch, **_autopilot_scope(args))
    return result, "merged {} into {}".format(result["merged"]["source"], result["merged"]["into"])


def cmd_autopilot_draft_pr(args, emitter):
    result = autopilot.draft_pr(_autopilot_root(args), title=args.title, body=args.body, branch=args.branch,
                                **_autopilot_scope(args))
    return result, "opened a draft PR {}".format(result["pr"]["url"]).rstrip()


def cmd_autopilot_surfaces(args, emitter):
    result = autopilot_delegation.surfaces()
    return result, "\n".join("{}  {}  {}".format(
        s["surface"], "enabled" if s["enabled"] else "disabled" if s["supported"] else "unsupported", s["reason"])
        for s in result["surfaces"])


def cmd_autopilot_delegate(args, emitter):
    given = [args.branch, args.sprint, args.surface]
    if args.revoke:
        if any(given):
            raise UsageError("--revoke takes no --branch, --sprint or --surface")
        result = autopilot_delegation.revoke(_autopilot_root(args), args.revoke, **_autopilot_scope(args))
        return result, "delegation {} is {}".format(result["delegation_id"], result["state"])
    if not all(given):
        raise UsageError("delegate takes --branch, --sprint and --surface, or --revoke <delegation-id>")
    result = autopilot_delegation.delegate(_autopilot_root(args), args.branch, args.sprint, args.surface,
                                           **_autopilot_scope(args))
    return result, "delegated {} to sprint {}; the first line of its brief:\n{}".format(
        result["branch"], result["sprint"], result["marker"])


def cmd_autopilot_children(args, emitter):
    result = autopilot_delegation.children(_autopilot_root(args), wait=args.wait, timeout=args.timeout,
                                           **_autopilot_scope(args))
    lines = ["{}  {}  {}  {}".format(c["sprint"], c["branch"], c["state"], c["result"] or "")
             for c in result["children"]]
    return result, "\n".join(lines) or "no forked sprints"


def cmd_autopilot_report(args, emitter):
    scope = _autopilot_scope(args)
    result = autopilot.report(_autopilot_root(args), args.run_id or scope["run_id"], where=scope["where"])
    body = {"run": result["run"], "summary": result["summary"]}
    if result.get("children"):
        body["children"] = result["children"]
    return body, lambda: autopilot.render_report(result)


def cmd_autopilot_list(args, emitter):
    result = autopilot.list_runs(_autopilot_root(args))
    human = "\n".join("{} {} {}".format(r["run_id"], r["command"], r["status"]) for r in result["runs"])
    return result, human or "no autopilot runs"


def cmd_autopilot_show(args, emitter):
    result = autopilot.show(_autopilot_root(args), args.run_id)
    return result, "\n".join([_run_line(result["run"])] + ["  " + _entry_line(e) for e in result["decisions"]])


def cmd_autopilot_resolve(args, emitter):
    result = autopilot.resolve(_autopilot_root(args), args.run_id, args.entry, args.status, args.resolution)
    return result, "{} {}".format(result["entry"]["id"], result["entry"]["status"])


def cmd_workflow_list(args, emitter):
    items, problems = workflow.list_workflows_report(args.kind)
    human = "\n".join(
        "{:<14} {}  ({})".format(w["name"], w["title"], ", ".join(s["id"] for s in w["steps"])) for w in items
    )
    result = {"workflows": items, "features": list(run_history.FEATURES)}
    if problems:
        result["problems"] = problems
        for item in problems:
            emitter.warn("workflow {!r} was left out: {}".format(
                tasks.clean_line(item["name"], 80) or "?", tasks.clean_line(item["message"], 300) or "?"))
    return result, human or "no workflows"


def _workflow_destination(args):
    """``(root, standalone)`` of a preflight or run: exactly one of ``--path`` and ``--standalone``."""
    standalone = bool(getattr(args, "standalone", False))
    if standalone == bool(args.path):
        raise UsageError(
            "give --standalone or --path, not both" if standalone else "give --path <project> or --standalone",
            hint="--standalone runs a tool with no project; --path runs it in a project.",
        )
    return (None if standalone else Path(args.path).resolve()), standalone


def cmd_workflow_preflight(args, emitter):
    root, standalone = _workflow_destination(args)
    report = workflow.preflight(
        root, args.name, args.provider, args.repo, args.visibility,
        _workflow_inputs(args.input), mode=args.mode, options=_workflow_options(args.option),
        standalone=standalone,
    )
    human = "\n".join(
        "{} {}{}".format("ok  " if c["ok"] else "FAIL", c["message"], "" if c["ok"] or not c["fix"] else " -> " + c["fix"])
        for c in report["checks"]
    )
    return report, human


def _workflow_line(event):
    kind = event["event"]
    if kind == "step":
        return "{} {}{}".format(event["step"], event["status"], ": " + event["message"] if event.get("message") else "")
    if kind == "substep":
        return "  {} {}".format(event["id"], event["status"])
    if kind == "activity":
        return "  {}".format(event["message"])
    if kind == "approval":
        return "\n".join("  [{}] {}: {}".format(c["id"], c["label"], c["thesis"]) for c in event["choices"])
    if kind == "end":
        return "workflow {}".format(event["reason"])
    return None


def cmd_workflow_run(args, emitter):
    # The provider ask rules match `devteam workflow run` as a prefix (ADR-0032, ADR-0073 § 4).
    if not permissions.is_canonical_workflow_run(getattr(args, "raw_argv", None) or []):
        raise UsageError(
            "a run must be written as `devteam workflow run <name> ...`",
            hint="Every option goes after `workflow run`: that is the form the provider's approval "
            "prompt recognises (ADR-0032).",
        )

    def emit(event):
        emitter.stream(event, _workflow_line(event))

    if args.label is not None:
        run_history.clean_label(args.label)  # before any check runs or any folder is made
    root, standalone = _workflow_destination(args)
    result = workflow.run(
        root, args.name, args.provider, args.repo, args.visibility,
        _workflow_inputs(args.input), resume=args.resume, emit=emit, mode=args.mode,
        options=_workflow_options(args.option), standalone=standalone, label=args.label,
        env_label=os.environ.get("DEVTEAM_RUN_LABEL"),
        origin="app" if os.environ.get("DEVTEAM_RUN_ORIGIN", "").strip() == "app" else "cli",
        answers_file=args.answers_file,
    )
    return {"reason": result["reason"], "failed_step": result["failed_step"]}, None


def _clarify_line(event):
    kind = event["event"]
    if kind == "activity":
        return "  {}".format(event["message"])
    if kind == "clarify-start":
        return "checking {} (round {} of {})".format(event["tool"], event["round"], event["cap"])
    if kind == "clarify-end":
        lines = ["check {}: {}".format(event["status"], event["message"])]
        lines += ["  {}. [{}] {}{}".format(q["n"], q["id"], q["text"],
                                          " (recommended: {})".format(q["recommended"]) if q.get("recommended") else "")
                  for q in event["questions"]]
        return "\n".join(lines)
    return None


def cmd_workflow_clarify(args, emitter):
    # The provider ask rules match `devteam workflow clarify` as a prefix (ADR-0120, ADR-0032): the check
    # sends the client's files to a provider and spends tokens.
    if not permissions.is_canonical_workflow(getattr(args, "raw_argv", None) or [], "clarify"):
        raise UsageError(
            "a check must be written as `devteam workflow clarify <name> ...`",
            hint="Every option goes after `workflow clarify`: that is the form the provider's approval "
            "prompt recognises (ADR-0032).",
        )

    def emit(event):
        emitter.stream(event, _clarify_line(event))

    root, standalone = _workflow_destination(args)
    last = clarify.check(
        args.name, args.provider, root, standalone, _workflow_inputs(args.input), _workflow_options(args.option),
        args.answers_file, emit, clarify.watch_stdin())
    return {"status": last["status"]}, None


def cmd_workflow_answer(args, emitter):
    # An ask rule matches `devteam workflow answer` as a prefix (ADR-0086 § 1): the user approves, never an agent.
    if not permissions.is_canonical_workflow(getattr(args, "raw_argv", None) or [], "answer"):
        raise UsageError(
            "an answer must be written as `devteam workflow answer <step> ...`",
            hint="Every option goes after `workflow answer`: that is the form the provider's approval "
            "prompt recognises (ADR-0032).",
        )
    result = workflow.answer(project.resolve_root(args.path), args.step, args.choice, args.notes)
    return result, "{} answered: {} — resume with `devteam workflow run <name> --path <project> --resume`".format(
        result["step"], result["label"] or result["choice"])


def cmd_workflow_status(args, emitter):
    if args.all:
        if args.path:
            raise UsageError("--all and --path cannot be combined", hint="devteam workflow status --all")
        if args.workflow:
            raise UsageError("--all and --workflow cannot be combined", hint="devteam workflow status --all")
        result = workflow.status_all(registry.entries())
        if not result["runs"]:
            return result, "no workflow run recorded in a registered project"
        return result, "\n".join(
            "{:<40} {:<12} {:<12} {}/{}{}".format(row["path"], row["workflow"] or "?", row["status"] or "?",
                                                 row["steps_done"], row["steps_total"],
                                                 "  resumable" if row["resumable"] else "")
            for row in result["runs"]
        )
    result = workflow.status(project.resolve_root(args.path), args.workflow, args.run)
    run = result["run"]
    if run is None:
        return result, "no workflow run recorded"
    return result, "\n".join(
        ["{} {}".format(run["workflow"], run["status"])]
        + ["  {:<14} {}".format(s["id"], s["status"]) for s in run["steps"]]
    )


def cmd_workflow_artifact(args, emitter):
    result = workflow.artifact(project.resolve_root(args.path), args.step, args.workflow, args.run)
    return result, "\n".join("{} ({})".format(a["path"], a["kind"]) for a in result["artifacts"]) or "no documents yet"


def cmd_workflow_history(args, emitter):
    result = run_history.history(
        path=args.path, workflows=args.workflow, kind=args.kind, projects=args.project,
        no_project=args.no_project, statuses=args.status, since=args.since, until=args.until,
        query=args.query, limit=args.limit, cursor=args.cursor)
    rows = ["{:<12} {:<14} {}".format(r["status"], r["workflow"] or "?", r["label"] or r["run_id"])
            for r in result["runs"]]
    return result, "\n".join(rows) or "no runs recorded"


def cmd_workflow_outputs(args, emitter):
    result = run_history.outputs(project.resolve_root(args.path))
    return result, "\n".join("{}: {}".format(g["workflow"], i["path"]) for g in result["groups"]
                             for i in g["items"]) or "no outputs yet"


def cmd_workflow_export(args, emitter):
    if args.written:
        if args.step or args.key or args.file:
            raise UsageError("--written exports the whole run; it takes no step, --key or --file")
        if args.to_dir and args.overwrite:
            raise UsageError("--overwrite does not apply to --to-dir",
                             hint="A folder is created new and never replaced.")
        result = workflow.export_written(project.resolve_root(args.path), to=args.to, to_dir=args.to_dir,
                                         overwrite=args.overwrite, workflow_name=args.workflow)
        return result, "wrote {} file(s) to {}".format(result["files"], result["to"])
    if args.to_dir:
        raise UsageError("--to-dir belongs to --written")
    if not args.step or not args.to:
        raise UsageError("give a step and --to, or --written with --to or --to-dir")
    result = workflow.export(project.resolve_root(args.path), args.step, args.to, key=args.key,
                             file=args.file, overwrite=args.overwrite, workflow_name=args.workflow)
    return result, "wrote {} ({} file{})".format(result["to"], result["files"], "" if result["files"] == 1 else "s")


def _skill_row(entry):
    flags = []
    if entry["is_symlink"]:
        flags.append("link")
    if entry["managed"]:
        flags.append("managed")
    if entry["status"] != "ok":
        flags.append("MALFORMED: {}".format(entry["error"]))
    return (
        entry["name"],
        entry["root"],
        ",".join(entry["providers"]),
        " ".join(flags) or "-",
        entry["description"] or "-",
    )


def cmd_skills_list(args, emitter):
    payload = global_skills.list_skills(args.provider)
    rows = [_skill_row(entry) for entry in payload["skills"]]
    lines = [
        "{:<9} {}{}".format(root["id"], root["path"], "" if root["exists"] else "  (absent)")
        for root in payload["roots"]
    ]
    lines.append("")
    lines.append(
        _table(rows, ["NAME", "ROOT", "PROVIDERS", "FLAGS", "DESCRIPTION"])
        if rows
        else "no global skills installed"
    )
    return payload, "\n".join(lines)


def cmd_skills_show(args, emitter):
    payload = global_skills.show(args.name, args.root)
    lines = ["{} ({})".format(payload["name"], payload["root"])]
    lines.append("  path       {}".format(payload["path"]))
    lines.append("  providers  {}".format(", ".join(payload["providers"])))
    if payload["is_symlink"]:
        lines.append("  link to    {}".format(payload["link_target"]))
    if payload["status"] != "ok":
        lines.append("  MALFORMED  {}".format(payload["error"]))
    if payload["description"]:
        lines.append("  {}".format(payload["description"]))
    lines.append("  files      {}{}".format(len(payload["files"]), "+" if payload["files_truncated"] else ""))
    if payload["body"]:
        lines.append("")
        lines.append(payload["body"])
    return payload, "\n".join(lines)


def cmd_skills_install(args, emitter):
    payload = global_skills.install(
        args.source,
        providers=args.provider,
        root_ids=args.root,
        replace=args.replace,
        link=args.link,
    )
    lines = []
    if payload["source_kind"] == "file":
        lines.append("installed as a single-file skill: only {} was copied".format(payload["source"]))
    for item in payload["installed"]:
        note = ""
        if item["quarantined_to"]:
            note = "  (previous copy quarantined to {})".format(item["quarantined_to"])
        elif item["replaced"]:
            note = "  (previous link replaced)"
        lines.append("installed {} -> {}{}".format(payload["name"], item["path"], note))
    for other in payload["also_present"]:
        lines.append(
            "note: {} also exists in the {} root ({}); a provider reading both sees two copies".format(
                payload["name"], other["root"], other["path"]
            )
        )
    return payload, "\n".join(lines)


def cmd_skills_remove(args, emitter):
    payload = global_skills.remove(args.name, args.root)
    if payload["action"] == "unlinked":
        human = "unlinked {} (it pointed at {})".format(payload["path"], payload["link_target"])
    else:
        human = "moved {} to quarantine: {}".format(payload["path"], payload["quarantined_to"])
    return payload, human


def cmd_tools_list(args, emitter):
    payload = tools.list_tools()
    lines = ["bin dir  {}".format(payload["bin_dir"])]
    lines += [tools.format_entry(entry) for entry in payload["tools"]]
    return payload, "\n".join(lines)


def cmd_tools_install(args, emitter):
    # Progress goes to stderr as each tool finishes, so a multi-minute install is never a
    # silent one and `--json` stdout still carries only the final document.
    if not tools.skip_requested():
        emitter.stderr.write(tools.header() + "\n")
    payload = tools.install(
        args.name or None,
        progress=lambda entry: emitter.stderr.write(tools.format_entry(entry) + "\n"),
    )
    lines = tools.summary_lines(payload)
    if not payload["skipped_all"]:
        # The header and one line per tool already went out as progress; only the tail is new.
        lines = lines[1 + len(payload["tools"]):]
    return payload, "\n".join(lines)


def cmd_prefs_list(args, emitter):
    root, project_id = _bound_project(args.path, required=False)
    version = versions.resolve((registry.get(project_id) or {}).get("pin") if project_id else None)
    resolved = prefs.resolve(project_id, version)
    rows = [
        (key, str(resolved["values"][key]), resolved["origin"].get(key, "?"))
        for key in sorted(resolved["values"])
    ]
    payload = {
        "project_id": project_id,
        "version": version,
        "values": resolved["values"],
        "origin": resolved["origin"],
        "unknown": resolved["unknown"],
    }
    human = _table(rows, ["KEY", "VALUE", "FROM"])
    if resolved["unknown"]:
        human += "\n\nunknown key(s) carried through: {}".format(", ".join(resolved["unknown"]))
    return payload, human


def cmd_prefs_get(args, emitter):
    root, project_id = _bound_project(args.path, required=False)
    version = versions.resolve((registry.get(project_id) or {}).get("pin") if project_id else None)
    result = prefs.get(project_id, version, key=args.key)
    return result, "{} = {}  (from {})".format(result["key"], result["value"], result["origin"])


def cmd_prefs_set(args, emitter):
    root, project_id = _bound_project(args.path, required=args.scope == "project")
    version = versions.resolve((registry.get(project_id) or {}).get("pin") if project_id else None)
    result = prefs.set_value(
        args.key, args.value, version, scope=args.scope, project_id=project_id
    )
    if project_id:
        prefs.materialize(root, project_id, version)
    return result, "{} = {} in the {} layer".format(result["key"], result["value"], result["scope"])


def cmd_prefs_unset(args, emitter):
    root, project_id = _bound_project(args.path, required=args.scope == "project")
    result = prefs.unset(args.key, scope=args.scope, project_id=project_id)
    if project_id:
        version = versions.resolve((registry.get(project_id) or {}).get("pin"))
        prefs.materialize(root, project_id, version)
    human = "{} {} from the {} layer".format(
        "removed" if result["removed"] else "was not set in", result["key"], result["scope"]
    )
    return result, human


def _plugin_context(args):
    root, project_id = _bound_project(args.path)
    return plugins.Context(root, project_id)


def _plugin_line(view):
    state = "enabled" if view["enabled"] else "disabled"
    notes = []
    if not view["ready"]:
        notes.append("missing: " + ", ".join(r["binary"] for r in view["requirements"] if not r["found"]))
    if view["enabled"] and not view["configured"]:
        notes.append("not configured")
    if view["status"]:
        notes.append(view["status"]["summary"])
    return (view["name"], state, "; ".join(notes))


def _plugin_human(view):
    lines = [
        "{} ({})".format(view["title"], view["name"]),
        "  {}".format(view["description"]),
        "  state     {}{}".format(
            "enabled" if view["enabled"] else "disabled",
            "  [legacy settings file]" if view["source"] == "legacy" else "",
        ),
        "  settings  {}".format(view["settings_file"]),
    ]
    for req in view["requirements"]:
        lines.append(
            "  requires  {} {}".format(
                req["binary"], "found" if req["found"] else "MISSING ({})".format(req["install_hint"])
            )
        )
    for key in sorted(view["config"]):
        lines.append("  config    {} = {}".format(key, json.dumps(view["config"][key])))
    for action in view["actions"]:
        lines.append("  action    {}: {}".format(action["id"], action["label"]))
    if view["unknown_config"]:
        lines.append("  unknown   {}".format(", ".join(view["unknown_config"])))
    if view["status"]:
        lines.append("  status    {}".format(view["status"]["summary"]))
        for fact in view["status"]["facts"]:
            lines.append("            {}: {}".format(fact["label"], fact["value"]))
    return "\n".join(lines)


def cmd_plugin_list(args, emitter):
    ctx = _plugin_context(args)
    views = plugins.list_views(ctx)
    invalid = [
        {"name_or_dir": item["name"], "problem": "; ".join(item["problems"])} for item in ctx.invalid
    ]
    payload = {"project_id": ctx.project_id, "plugins": views, "invalid": invalid}
    human = _table([_plugin_line(v) for v in views], ["PLUGIN", "STATE", "NOTES"]) if views else "no plugins"
    for item in invalid:
        human += "\nwarning: invalid plugin manifest '{}': {}".format(item["name_or_dir"], item["problem"])
    return payload, human


def _global_plugin_context():
    return global_plugins.Context()


def cmd_global_plugin_list(args, emitter):
    ctx = _global_plugin_context()
    views = global_plugins.list_views(ctx)
    invalid = [{"name_or_dir": item["name"], "problem": "; ".join(item["problems"])} for item in ctx.invalid]
    return {"scope": "global", "plugins": views, "invalid": invalid, "legacy_project_settings": global_plugins.legacy_count(ctx)}, _table([_plugin_line(v) for v in views], ["PLUGIN", "STATE", "NOTES"])


def cmd_global_plugin_show(args, emitter):
    ctx = _global_plugin_context()
    view = global_plugins.build_view(ctx, ctx.plugin(args.name))
    return view, _plugin_human(view)


def cmd_global_plugin_install(args, emitter):
    result = global_plugins.install(_global_plugin_context(), args.name)
    return result, "{}: {}".format(args.name, "installation verified" if result["plugin"]["ready"] else "installation finished; requirements still missing")


def cmd_global_plugin_enable(args, emitter):
    result = global_plugins.enable(_global_plugin_context(), args.name, force=args.force)
    return result, "{} {} globally".format("enabled" if result["changed"] else "already enabled", args.name)


def cmd_global_plugin_disable(args, emitter):
    result = global_plugins.disable(_global_plugin_context(), args.name)
    return result, "{} {} globally".format("disabled" if result["changed"] else "already disabled", args.name)


def cmd_global_plugin_config_get(args, emitter):
    result = global_plugins.config_get(_global_plugin_context(), args.name, args.key)
    return result, json.dumps(result.get("value", result.get("config")), sort_keys=True)


def cmd_global_plugin_config_set(args, emitter):
    result = global_plugins.config_set(_global_plugin_context(), args.name, args.key, args.value)
    return result, "{}.{} = {}".format(args.name, args.key, json.dumps(result["value"]))


def cmd_global_plugin_config_unset(args, emitter):
    result = global_plugins.config_unset(_global_plugin_context(), args.name, args.key)
    return result, "{} {}.{}".format("removed" if result["removed"] else "was not set:", args.name, args.key)


def cmd_plugin_show(args, emitter):
    ctx = _plugin_context(args)
    view = plugins.build_view(ctx, ctx.plugin(args.name))
    return view, _plugin_human(view)


def cmd_plugin_install(args, emitter):
    ctx = _plugin_context(args)
    result = plugins.install(ctx, args.name, requirement=args.requirement)
    entries = result["installation"]["tools"]
    entry = entries[0] if entries else {}
    human = "{}: {}".format(args.name, entry.get("status", "not installed"))
    # Installing never enables. A plugin already enabled (e.g. pulled, never synced) gets its
    # config whatever the tool result: it follows enablement, as on bind and sync (ADR-0075).
    if args.name in plugin_instructions.enabled_names(ctx.root, ctx.plugins):
        for line in _reconcile_plugin_mcp(ctx, result, emitter, keep_going=True):
            human += "\n  " + line
    else:
        result["mcp"] = {"changes": [], "problems": []}
        result["instructions"] = {"changes": [], "problems": [], "retired": []}
    return result, human


def _reconcile_plugin_mcp(ctx, result, emitter, keep_going=False):
    """Write or remove the plugin's MCP server and instruction block in every bound provider (ADR-0075, ADR-0083).

    ``keep_going`` is for install, whose tool report must reach the caller: a step that cannot
    run (a held lock) is listed in ``problems`` instead of failing the command.
    """
    selected = plugin_mcp.bound_providers(ctx.project_id)
    unfinished = "{}; run `devteam sync` to finish the configuration"
    try:
        outcome = plugin_mcp.reconcile(ctx.root, selected, ctx.plugins)
    except DevteamError as exc:
        if not keep_going:
            raise
        outcome = {"changes": [], "problems": [
            {"file": plugin_mcp.FILES[provider], "provider": provider, "error": unfinished.format(exc.message)}
            for provider in selected
        ]}
    for item in outcome["problems"]:
        emitter.warn(plugin_mcp.describe(item))
    result["mcp"] = outcome
    lines = [plugin_mcp.describe(item) for item in outcome["changes"]]
    # The plugin's instruction block in CLAUDE.md / AGENTS.md follows the same switch (ADR-0083).
    try:
        written = plugin_instructions.reconcile(ctx.root, selected, ctx.plugins, project_id=ctx.project_id)
    except DevteamError as exc:
        if not keep_going:
            raise
        files = {}
        for provider in selected:
            files.setdefault(plugin_instructions.FILES[provider], []).append(provider)
        written = {"changes": [], "retired": [], "problems": [
            {"file": rel, "providers": names, "error": unfinished.format(exc.message)}
            for rel, names in files.items()
        ]}
    for item in written["problems"]:
        emitter.warn(plugin_instructions.describe(item))
    result["instructions"] = written
    lines += [plugin_instructions.describe(item) for item in written["changes"] + written["retired"]]
    return lines


def cmd_plugin_enable(args, emitter):
    ctx = _plugin_context(args)
    result = plugins.enable(ctx, args.name, force=args.force)
    mcp_lines = _reconcile_plugin_mcp(ctx, result, emitter)
    verb = "enabled" if result["changed"] else "already enabled"
    human = "{} {}{}".format(verb, args.name, " (config seeded)" if result["seeded"] else "")
    if result["changed"]:
        human += "\n  {} is committed: the team gets this on the next pull".format(
            result["plugin"]["settings_file"]
        )
    for line in mcp_lines:
        human += "\n  " + line
    return result, human


def cmd_plugin_disable(args, emitter):
    ctx = _plugin_context(args)
    result = plugins.disable(ctx, args.name)
    human = "{} {}".format("disabled" if result["changed"] else "already disabled", args.name)
    for line in _reconcile_plugin_mcp(ctx, result, emitter):
        human += "\n  " + line
    return result, human


def cmd_plugin_config_get(args, emitter):
    result = plugins.config_get(_plugin_context(args), args.name, args.key)
    if args.key:
        return result, "{} = {}".format(args.key, json.dumps(result["value"]))
    return result, "\n".join("{} = {}".format(k, json.dumps(v)) for k, v in sorted(result["config"].items()))


def cmd_plugin_config_set(args, emitter):
    result = plugins.config_set(_plugin_context(args), args.name, args.key, args.value)
    return result, "{}.{} = {}".format(args.name, args.key, json.dumps(result["value"]))


def cmd_plugin_config_unset(args, emitter):
    result = plugins.config_unset(_plugin_context(args), args.name, args.key)
    human = "{} {}.{}".format("removed" if result["removed"] else "was not set:", args.name, args.key)
    return result, human


def cmd_plugin_run(args, emitter):
    result = plugins.run(_plugin_context(args), args.name, args.action)
    lines = ["{} {}: {} in {} ms".format(
        args.name, args.action, "ok" if result["ok"] else "FAILED (exit {})".format(result["exit_code"]),
        result["duration_ms"],
    )]
    if result["output"] is not None:
        lines.append(json.dumps(result["output"], indent=2, sort_keys=True))
    if result["log_tail"]:
        lines.append(result["log_tail"].rstrip("\n"))
    return result, "\n".join(lines)


def _integration_project(args):
    """``(root, project_id)``; ``project_id`` is ``None`` when the path is not bound."""
    return _bound_project(getattr(args, "path", None), required=False)


def _integration_view(name, args):
    root, project_id = _integration_project(args)
    return integrations.build_view(integrations.get_adapter(name), root, project_id)


def _integration_line(view):
    notes = view["status"]["summary"]
    if view["project"] is not None and view["project_configured"]:
        notes += "; project: " + ", ".join("{}={}".format(k, v) for k, v in sorted(view["project"].items()))
    return (view["name"], view["status"]["state"], notes)


def _integration_human(view):
    lines = [
        "{} ({})".format(view["title"], view["name"]),
        "  {}".format(view["description"]),
        "  status    {} - {}".format(view["status"]["state"], view["status"]["summary"]),
        "  token     {}".format(
            "stored in {}".format(view["auth"]["backend"]) if view["auth"]["has_token"] else "none"
        ),
    ]
    for key in sorted(view["account"]):
        lines.append("  account   {} = {}".format(key, json.dumps(view["account"][key])))
    if view["project"] is None:
        lines.append("  project   (not a bound project)")
    for key in sorted(view["project"] or {}):
        lines.append("  project   {} = {}".format(key, json.dumps(view["project"][key])))
    for key in sorted(view["detected"]):
        lines.append("  detected  {} = {}".format(key, json.dumps(view["detected"][key])))
    for fact in view["status"]["facts"]:
        lines.append("            {}: {}".format(fact["label"], fact["value"]))
    return "\n".join(lines)


def _integration_test_human(view, result):
    return "{}\n  test      {} - {}".format(
        _integration_human(view), "ok" if result["ok"] else "FAILED", result["summary"]
    )


def cmd_integration_list(args, emitter):
    root, project_id = _integration_project(args)
    views = integrations.list_views(root, project_id)
    payload = {"project_id": project_id, "integrations": views}
    return payload, _table([_integration_line(v) for v in views], ["INTEGRATION", "STATE", "NOTES"])


def cmd_integration_show(args, emitter):
    view = _integration_view(args.name, args)
    return {"integration": view}, _integration_human(view)


def _read_token_from_stdin():
    """The token, or ``None`` for an empty stdin. Never from argv."""
    import getpass
    import sys as _sys

    if _stdin_is_console():
        value = getpass.getpass("token (not echoed; empty keeps the stored one): ")
    elif _sys.stdin is None:
        value = ""
    else:
        value = _sys.stdin.read()
    value = value.rstrip("\r\n")
    return value or None


def cmd_integration_connect(args, emitter):
    adapter = integrations.get_adapter(args.name)
    fields = integrations.parse_field_args(adapter, args.field)
    integrations.check_connect_fields(args.name, fields)
    token = _read_token_from_stdin()
    result, backend = integrations.connect(args.name, fields, token)
    view = _integration_view(args.name, args)
    payload = {"integration": view, "test": result}
    # Derived from where the new token actually went, like `cred set`.
    if backend == "insecure":
        payload["warning"] = (
            "this machine has no secret store, so the token is in a mode-600 file: {}. "
            "It is not encrypted - treat the machine as the boundary.".format(paths.secrets_dir())
        )
        emitter.warn(payload["warning"])
    return payload, _integration_test_human(view, result)


def cmd_integration_test(args, emitter):
    result = integrations.test(args.name)
    view = _integration_view(args.name, args)
    return {"integration": view, "test": result}, _integration_test_human(view, result)


def cmd_integration_disconnect(args, emitter):
    _adapter, changed = integrations.disconnect(args.name, keep_token=args.keep_token)
    view = _integration_view(args.name, args)
    human = "{} {}".format("disconnected" if changed else "was not connected:", args.name)
    return {"integration": view, "changed": changed}, human


def cmd_integration_config_get(args, emitter):
    root, project_id = _integration_project(args)
    result = integrations.config_get(args.name, args.key, root, project_id)
    if args.key:
        return result, "{} = {}".format(args.key, json.dumps(result["value"]))
    lines = ["{} = {}".format(k, json.dumps(v)) for k, v in sorted(result["account"].items())]
    lines += ["project.{} = {}".format(k, json.dumps(v)) for k, v in sorted((result["project"] or {}).items())]
    return result, "\n".join(lines)


def cmd_integration_config_set(args, emitter):
    root, project_id = _integration_project(args)
    integrations.config_set(args.name, args.key, args.value, root, project_id)
    view = _integration_view(args.name, args)
    return {"integration": view, "key": args.key}, "set {}.{}".format(args.name, args.key)


def cmd_integration_prepare(args, emitter):
    if not integrations.is_canonical_prepare(getattr(args, "raw_argv", None) or [], args.name, args.key):
        raise UsageError("integration prepare must start with `integration prepare <name> <key>`")
    root, project_id = _integration_project(args)
    if root is None or project_id is None:
        raise UsageError("integration prepare needs a bound project")
    adapter, preparation = integrations.prepare(args.name, args.key, args.value, root, project_id)
    view = _integration_view(args.name, args)
    return {"integration": view, "preparation": preparation}, "prepared {}".format(adapter.name)


def cmd_integration_config_unset(args, emitter):
    root, project_id = _integration_project(args)
    _adapter, removed = integrations.config_unset(args.name, args.key, root, project_id)
    view = _integration_view(args.name, args)
    human = "{} {}.{}".format("removed" if removed else "was not set:", args.name, args.key)
    return {"integration": view, "key": args.key, "removed": removed}, human


def cmd_integration_resources(args, emitter):
    result = integrations.resources(args.name, args.kind)
    human = "\n".join("{}\t{}".format(i["value"], i["label"]) for i in result["items"]) or "no items"
    if result["truncated"]:
        human += "\n(more exist than were listed)"
    return result, human


#: The largest request body `integration call` sends. Far above any JSON a management API
#: takes, and small enough that a mistaken --data-file cannot ship a large local file.
CALL_BODY_MAX_BYTES = 1024 * 1024


def _reject_constant(name):
    raise ValueError(name)


def _call_body(args):
    """The JSON request body from ``--data`` or ``--data-file`` (``-`` is stdin), else ``None``."""
    if args.data is not None and args.data_file is not None:
        raise UsageError("pass --data or --data-file, not both")
    if args.data_file is not None:
        if args.data_file == "-":
            text = sys.stdin.read(CALL_BODY_MAX_BYTES + 1) if sys.stdin is not None else ""
        else:
            try:
                with open(args.data_file, "r", encoding="utf-8") as handle:
                    text = handle.read(CALL_BODY_MAX_BYTES + 1)
            except (OSError, UnicodeDecodeError) as exc:
                raise UsageError("cannot read --data-file {}: {}".format(args.data_file, exc)) from None
    elif args.data is not None:
        text = args.data
    else:
        return None
    if len(text.encode("utf-8")) > CALL_BODY_MAX_BYTES:
        raise UsageError("the request body is larger than {} bytes".format(CALL_BODY_MAX_BYTES))
    try:
        # NaN and Infinity are not JSON: json.dumps would send them as invalid tokens.
        body = json.loads(text, parse_constant=_reject_constant)
    except ValueError:
        raise UsageError("the request body is not valid JSON") from None
    if not isinstance(body, (dict, list)):
        raise UsageError("the request body must be a JSON object or array")
    return body


def cmd_integration_call(args, emitter):
    root, project_id = _integration_project(args)
    raw = getattr(args, "raw_argv", None) or []
    result = integrations.call(
        args.name,
        args.method,
        args.endpoint,
        query=integrations.parse_query_args(args.query),
        body=_call_body(args),
        allow_write=args.allow_write,
        project_root=root,
        project_id=project_id,
        canonical=integrations.is_canonical_call(raw, args.name, args.method),
    )
    return result, json.dumps(result["response"], indent=2, sort_keys=True)


def _cred_project_id(args):
    """``None`` for the global layer, this project's id otherwise."""
    if getattr(args, "global_layer", False):
        return None
    _, project_id = _bound_project(getattr(args, "path", None))
    return project_id


def cmd_cred_list(args, emitter):
    project_id = _cred_project_id(args)
    entries = creds.list_entries(project_id)
    rows = [
        (e["key"], e["layer"], e["source"], ",".join(e["scope"]) or "-", e["purpose"])
        for e in entries
    ]
    payload = {"project_id": project_id, "credentials": entries, "count": len(entries)}
    human = (
        _table(rows, ["KEY", "LAYER", "SOURCE", "SCOPE", "PURPOSE"])
        if rows
        else "no credentials declared — add one with `devteam cred set`"
    )
    return payload, human


def cmd_cred_get(args, emitter):
    # The one command whose stdout IS the payload. ADR-0010: it "prints the value on
    # stdout and nothing else". Wrapping a secret in a `--json` document would put it
    # into a structure a client is likely to log, so `--json` is refused here rather
    # than silently honoured — a documented exception to the --json contract, because
    # the alternative is a contract that leaks.
    if emitter.as_json:
        raise UsageError(
            "`devteam cred get` does not support --json",
            hint=(
                "It writes the value to stdout and nothing else, so it cannot be wrapped "
                "in a document without putting a secret somewhere a client would log. Use "
                "`devteam cred list --json` for the references."
            ),
        )
    project_id = _cred_project_id(args)
    value = creds.get_value(args.key, project_id, agent=args.agent)
    emitter.raw(value)
    return {"key": args.key, "delivered": True}, None


def cmd_cred_set(args, emitter):
    project_id = _cred_project_id(args)
    # Never from argv: a value in a command line is in the process table for every
    # other user on the machine, and in the shell history of this one.
    value = _read_secret_from_stdin(args.key)
    scope = [s.strip() for s in (args.scope or "").split(",") if s.strip()]
    result = creds.set_entry(
        args.key,
        args.purpose,
        ref_scope=scope,
        project_id=project_id,
        value=value,
        backend=args.backend,
    )
    lines = [
        "stored {}".format(result["key"]),
        "  layer    {}".format(result["layer"]),
        "  source   {}".format(result["source"]),
        "  ref      {}".format(result["ref"]),
        "  scope    {}".format(", ".join(result["scope"]) or "(any agent)"),
    ]
    # Derived from `source`, not read from the result: `creds._public_view` builds its
    # dicts by naming non-secret fields explicitly so a future field cannot leak by
    # default, and that is worth more than saving this line.
    if result.get("source") == "insecure":
        emitter.warn(
            "this machine has no secret store, so the value is in a mode-600 file: {}. "
            "It is not encrypted — treat the machine as the boundary.".format(
                paths.secrets_dir()
            )
        )
    return result, "\n".join(lines)


def _read_secret_from_stdin(key):
    import getpass
    import sys as _sys

    if _stdin_is_console():
        value = getpass.getpass("value for {} (not echoed): ".format(key))
    else:
        value = _sys.stdin.read()
    # A trailing newline from a pipe or a heredoc is the shell's, not the secret's.
    value = value.rstrip("\r\n")
    if not value:
        raise UsageError(
            "no value was given for {}".format(key),
            hint="Pipe it in (`printf %s \"$TOKEN\" | devteam cred set ...`) or run interactively.",
        )
    return value


def cmd_cred_unset(args, emitter):
    project_id = _cred_project_id(args)
    result = creds.unset(args.key, project_id=project_id, forget_value=args.forget_value)
    if not result["removed"]:
        return result, "no reference named {} in this layer".format(result["key"])
    lines = ["removed the reference {}".format(result["key"])]
    if result["value_removed"]:
        lines.append("  value    deleted from the secret store")
    else:
        lines.append("  value    kept — pass --forget-value to delete it too")
    return result, "\n".join(lines)


def _cred_local_root(args):
    root, _project_id = _bound_project(getattr(args, "path", None))
    return root


def _cred_local_human(state):
    lines = ["{}".format(state["path"])]
    if not state["exists"]:
        lines.append("  file     not created yet - `devteam cred local init` creates it")
        return "\n".join(lines)
    lines.append("  valid    {}".format("yes" if state["valid"] else "no"))
    if state["error"]:
        err = state["error"]
        lines.append(
            "  error    line {}, column {}: {}".format(err["line"], err["column"], err["message"])
        )
    lines.append("  hash     {}".format(state["hash"][:12]))
    if state["valid"]:
        hidden = []

        def walk(node):
            if isinstance(node, dict):
                if node.get("secret") is True and "set" in node:
                    hidden.append(node)
                    return
                for item in node.values():
                    walk(item)
            elif isinstance(node, list):
                for item in node:
                    walk(item)

        walk(state["data"])
        lines.append("  secrets  {} hidden ({} marked in $secrets)".format(
            len(hidden), sum(1 for item in hidden if item.get("marked"))
        ))
    return "\n".join(lines)


def cmd_cred_local_show(args, emitter):
    state = credentials_local.show(_cred_local_root(args))
    return state, _cred_local_human(state)


def cmd_cred_local_init(args, emitter):
    state = credentials_local.init(_cred_local_root(args))
    return state, "created " + _cred_local_human(state)


def cmd_cred_local_patch(args, emitter):
    import sys as _sys

    if _sys.stdin is None or _sys.stdin.isatty():
        raise UsageError(
            "the operations are read from stdin",
            hint='Pipe a JSON array: [{"op":"set","pointer":"/app/staging/appUrl","value":"..."}]',
        )
    text = _sys.stdin.read()
    if not text.strip():
        raise UsageError("no operations were given on stdin")
    try:
        ops = json.loads(text)
    except ValueError as exc:
        raise UsageError("the operations on stdin are not valid JSON: {}".format(exc)) from exc
    except RecursionError as exc:
        raise UsageError("the operations on stdin are nested too deeply") from exc
    state = credentials_local.apply_patch(_cred_local_root(args), ops, args.expect_hash)
    return state, "patched " + _cred_local_human(state)


def cmd_cred_local_copy_value(args, emitter):
    # ADR-0046: the desktop app's main process writes this straight to the clipboard and
    # never logs it or hands it to its renderer. Audited like `cred get`, never the value.
    root, project_id = _bound_project(getattr(args, "path", None))
    try:
        result = credentials_local.copy_value(root, args.pointer, args.expect_hash)
    except DevteamError:
        creds.audit(project_id, "local-copy", args.pointer, outcome="refused")
        raise
    creds.audit(project_id, "local-copy", args.pointer)
    if not emitter.as_json:
        emitter.raw(result["value"])
    return result, None


def cmd_cred_local_secure(args, emitter):
    root, _project_id = _bound_project(getattr(args, "path", None))
    result = credentials_local.secure(root, apply=args.apply, pointers=args.pointer)
    lines = [result["path"]]
    if args.apply:
        backend = secrets_module.default_backend()
        where = (
            "the INSECURE plain-file backend (mode 600, not encrypted; this machine has no OS secret store)"
            if backend == "insecure" else "the {} secret store".format(backend)
        )
        lines.append("  values were stored in {}; {} plaintext secret(s) remain".format(where, len(result["secrets"])))
    elif result["secrets"]:
        lines.append("  {} plaintext secret(s); `--apply` moves them into the secret store:".format(len(result["secrets"])))
    else:
        lines.append("  no plaintext secrets")
    if not args.apply or result["secrets"]:
        for item in result["secrets"]:
            lines.append("    {}{}".format(item["pointer"], "  (production)" if item["production"] else ""))
    return result, "\n".join(lines)


def cmd_cred_local_exec(args, emitter):
    # Like `cred get`: the child owns stdio, so a JSON document would put the child's
    # environment (secrets) beside a client's log. Refused rather than honoured.
    if emitter.as_json:
        raise UsageError(
            "`devteam cred local exec` does not support --json",
            hint="The child command owns stdout and stderr and its exit code is returned as is.",
        )
    argv = list(args.command_argv or [])
    if argv and argv[0] == "--":
        argv = argv[1:]
    if not argv:
        raise UsageError(
            "no command was given",
            hint="devteam cred local exec [--path <dir>] <pointer> -- <command> [args...]",
        )
    root, project_id = _bound_project(getattr(args, "path", None))
    values = credentials_local.group_environment(
        root, args.pointer, project_id, allow_production=args.production
    )
    child_env = nocwd.user_env()
    child_env.update(values)
    import subprocess as _subprocess

    try:
        code = _subprocess.call(argv, env=child_env)
    except FileNotFoundError as exc:
        raise EnvError("command not found: {}".format(argv[0]), details={"reason": "command-not-found"}) from exc
    except PermissionError as exc:
        raise EnvError("cannot run {}".format(argv[0]), details={"reason": "command-not-executable"}) from exc
    if code < 0:
        code = 128 - code
    return {"exec_exit_code": code}, None


def cmd_qa_auth(args, emitter):
    root, project_id = _bound_project(getattr(args, "path", None))
    if args.pointer == "clean":
        result = qa_auth.clean(project_id)
        return result, "removed {} QA session file(s)".format(result["removed"])
    result = qa_auth.authenticate(root, project_id, args.pointer, interactive=args.interactive)
    return result, "session {} (from {}, until {})".format(result["path"], result["source"], result["expires_at"])


def cmd_cred_import(args, emitter):
    project_id = _cred_project_id(args)
    result = creds.import_file(args.file, project_id)
    lines = [
        "imported {}".format(args.file),
        "  stored     {} value(s): {}".format(
            len(result["imported"]), ", ".join(result["imported"]) or "(none)"
        ),
        "  references {}".format(paths.credentials_file(project_id)),
        "  quarantine {}".format(result["quarantined_to"] or "(nothing to move)"),
    ]
    if result["non_secret"]:
        lines.append(
            "  kept as plain values (not secrets): {}".format(", ".join(result["non_secret"]))
        )
    if result["insecure"]:
        emitter.warn(
            "{} value(s) went to the last-resort plaintext backend at {} — it is not "
            "encrypted. `devteam cred backends` says what this machine offers.".format(
                len(result["insecure"]), paths.secrets_dir()
            )
        )
    return result, "\n".join(lines)


def cmd_cred_backends(args, emitter):
    payload = secrets_module.describe()
    rows = [
        (name, "yes" if name in payload["available"] else "no", payload["probed"].get(name) or "")
        for name in secrets_module.BACKENDS
    ]
    human = "\n".join(
        [_table(rows, ["BACKEND", "AVAILABLE", "WHY NOT"]), "", "default: {}".format(payload["default"])]
    )
    return payload, human


def cmd_cred_check(args, emitter):
    project_id = _cred_project_id(args)
    findings = creds.check(project_id)
    # `problems` is always present, empty list included. It used to appear only on the
    # findings branch — it exists to trigger `main()`'s exit-1 path, and that check is
    # truthiness-based so `[]` still means success — but a key that comes and goes with
    # the data makes the payload's shape depend on state, and ADR-0011 makes this shape
    # public API. A client doing `payload.problems.length` would have worked until the
    # day everything was fine. Found by the app-facing key-set tests.
    payload = {"project_id": project_id, "findings": findings, "problems": findings}
    if not findings:
        return payload, "every declared credential resolves"
    rows = [
        (f["issue"], f["key"], f["layer"], str(f.get("detail") or ""))
        for f in findings
    ]
    return payload, _table(rows, ["ISSUE", "KEY", "LAYER", "DETAIL"])


def cmd_upgrade(args, emitter):
    if args.apply:
        result = upgrade.apply(args.path, emitter=emitter)
        lines = [
            "upgraded {}".format(result["path"]),
            "  layout      {} -> {}".format(result["from_layout"], result["to_layout"]),
            "  copied      {} file(s) to {}".format(result["copied"], result["destination"]),
        ]
        if result["merged"]:
            lines.append(
                "  merged      {} — the store's previous copies are in {}".format(
                    ", ".join(result["merged"]), result["merged_backup"]
                )
            )
        lines += [
            "  quarantine  {}".format(result["quarantined"] or "(nothing to move)"),
            "  pointers    {}, {}".format(result["state_pointer"], result["memory_pointer"]),
            "  exclude     {}".format(result["git_exclude"]),
        ]
        if result["retained"]:
            lines.append(
                "  kept        {} (project-owned, stays committed)".format(
                    ", ".join(result["retained"])
                )
            )
        # `layout` lives in the committed project.json, so an uncommitted upgrade is
        # invisible to a fresh clone — it comes back on layout 1 and asks to upgrade
        # again. Observed in an end-to-end run; nothing else says this.
        lines.append(
            "  commit      {}/project.json — the new layout is committed state; a clone "
            "without it returns to layout {}".format(
                project.PROJECT_DIR, result["from_layout"]
            )
        )
        if result["git_tracked"]:
            lines.append(
                "  git         commit the removal: git rm -r --cached {}".format(
                    " ".join(result["git_tracked"])
                )
            )
        return result, "\n".join(lines)

    result = upgrade.plan(args.path)
    lines = [
        "upgrade plan for {} (nothing changed)".format(result["path"]),
        "  layout {} -> {}".format(result["from_layout"], result["to_layout"]),
    ]
    lines.extend("  - {}".format(action) for action in result["actions"])
    lines.append("  run again with --apply to execute")
    return result, "\n".join(lines)



def cmd_export(args, emitter):
    result = store.export(args.to, include_machine=args.all)
    lines = [
        "exported {} file(s) to {} ({:.1f} MB)".format(
            result["files"], result["archive"], result["bytes"] / (1024 * 1024)
        )
    ]
    if result["portable_only"]:
        lines.append("  portable only — left behind: {}".format(", ".join(result["excluded"])))
        lines.append("  on the other machine: run `devteam bind` in each project")
    else:
        lines.append("  includes this machine's registry and manifests (absolute paths)")
    return result, "\n".join(lines)


def cmd_import(args, emitter):
    result = store.import_archive(args.archive, force=args.force)
    lines = ["imported {} into {}".format(result["archive"], result["data_dir"])]
    if result["previous_kept_at"]:
        lines.append("  previous store kept at {}".format(result["previous_kept_at"]))
    if result["machine_records_kept"]:
        lines.append(
            "  kept this machine's own records: {}".format(
                ", ".join(result["machine_records_kept"])
            )
        )
    lines.append("  next: {}".format(result["next"]))
    return result, "\n".join(lines)


def cmd_uninstall(args, emitter):
    if args.purge and not args.yes:
        raise UsageError(
            "--purge deletes your data store: every project's memory, preferences and "
            "credential references",
            hint="Run `devteam export` first, then repeat with --purge --yes.",
        )
    result = store.uninstall(purge=args.purge)
    lines = ["removed {} path(s)".format(len(result["removed"]))]
    for path in result["removed"]:
        lines.append("  {}".format(path))
    if result["data_kept"]:
        lines.append("  kept your data store at {} (pass --purge to remove it too)".format(result["data_kept"]))
    elif result["purged"]:
        lines.append("  data store purged")
    return result, "\n".join(lines)


def build_parser():
    # `--json` is declared on a parent parser and attached to every subcommand as
    # well as the root, so both `devteam --json path` and `devteam path --json`
    # work. SUPPRESS is what makes that safe: without it the subparser's own
    # default would overwrite a flag passed before the subcommand.
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument(
        "--json",
        action="store_true",
        default=argparse.SUPPRESS,
        help="emit a single JSON document on stdout",
    )
    # The declaration seam, on every command for the same reason `--json` is: a client
    # should not have to know whether this particular command takes it. SUPPRESS keeps a
    # value passed before the subcommand from being overwritten by the subparser's
    # default, exactly as for `--json`.
    common.add_argument(
        "--client-schemas",
        dest="client_schemas",
        metavar="PATH",
        default=argparse.SUPPRESS,
        help=(
            "path to a JSON file naming the store shapes this caller understands; a "
            "mutating command is refused when any shape is missing or behind "
            "(env: {})".format(compat.CLIENT_SCHEMAS_ENV)
        ),
    )

    parser = _Parser(
        prog=PROGRAM,
        parents=[common],
        description="dev-team-agents — one install, many bound projects",
    )
    sub = parser.add_subparsers(dest="command")

    def leaf(action, name, **kwargs):
        # `add_subparsers` sets parser_class from the parser it is called on, so
        # every subcommand is a _Parser and its errors honour the contract too.
        kwargs.setdefault("parents", [common])
        return action.add_parser(name, **kwargs)

    leaf(sub, "path", help="show resolved store locations").set_defaults(func=cmd_path)
    leaf(sub, "version", help="show core versions").set_defaults(func=cmd_version)

    # No `--path`/`--global`: this describes the *store*, not a project — same
    # discipline as `path`/`catalog`. Creates nothing, including no machine identity.
    compat_parser = leaf(
        sub, "compat", help="what this store requires, or whether a client's shapes can write to it"
    )
    compat_group = compat_parser.add_mutually_exclusive_group()
    compat_group.add_argument("--client", help="JSON object: shape name -> integer schema version")
    compat_group.add_argument("--client-file", help="path to a file containing the same JSON object")
    compat_parser.set_defaults(func=cmd_compat)

    machine_group = leaf(sub, "machine", help="this machine's identity in the store").add_subparsers(
        dest="machine_cmd"
    )
    adopt_parser = leaf(
        machine_group, "adopt", help="use an earlier machine record set again (nothing is moved or deleted)"
    )
    adopt_parser.add_argument("machine_id", metavar="id", help="a folder name under data/machines/")
    adopt_parser.set_defaults(func=cmd_machine_adopt)
    merge_parser = leaf(
        machine_group,
        "merge",
        help="copy the projects another machine record set has and this one lacks (dry run without --apply)",
    )
    merge_parser.add_argument("machine_id", metavar="id", help="a folder name under data/machines/")
    merge_parser.add_argument("--apply", action="store_true", help="copy; without it only the plan is printed")
    merge_parser.set_defaults(func=cmd_machine_merge)

    store = leaf(sub, "store", help="manage the versioned core").add_subparsers(dest="store_cmd")
    leaf(store, "list", help="list installed versions").set_defaults(func=cmd_store_list)
    install = leaf(store, "install", help="install a version from a local tree")
    install.add_argument("--from", dest="source", required=True, help="path to a dev-team-agents tree")
    install.add_argument("--version", help="X.Y.Z (default: newest entry in the tree's CHANGELOG)")
    install.add_argument("--force", action="store_true", help="replace the version if present")
    activation = install.add_mutually_exclusive_group()
    activation.add_argument(
        "--activate", action="store_true", default=None, help="make it current after installing"
    )
    activation.add_argument(
        "--activate-if-newer",
        action="store_true",
        help="make it current only if newer than the current one; an installed version is not an error",
    )
    install.set_defaults(func=cmd_store_install)
    use = leaf(store, "use", help="set the current version")
    use.add_argument("version")
    use.set_defaults(func=cmd_store_use)
    gc = leaf(store, "gc", help="remove versions nothing references")
    gc.add_argument("--apply", action="store_true", help="actually remove (default: preview)")
    gc.set_defaults(func=cmd_store_gc)
    access = leaf(store, "access", help="Codex Windows sandbox: read access to devteam's core and working folders")
    access.add_argument("--repair", action="store_true", help="grant it (default: check only)")
    access.set_defaults(func=cmd_store_access)

    bind_parser = leaf(sub, "bind", help="bind a project to the store")
    bind_parser.add_argument("path", nargs="?", help="project root (default: current directory)")
    bind_parser.add_argument(
        "--provider",
        action="append",
        choices=providers.ALL_PROVIDERS,
        help="repeatable; default: detect from the project",
    )
    bind_parser.add_argument("--mode", default="auto", choices=bind_module.MODES)
    bind_parser.add_argument("--pin", help="pin this project to a version")
    bind_parser.add_argument(
        "--no-tools", action="store_true", help="do not install the helper tools (run `devteam tools install` yourself)"
    )
    bind_parser.set_defaults(func=cmd_bind)

    unbind = leaf(sub, "unbind", help="remove bind artifacts, keeping identity and memory")
    unbind.add_argument("path", nargs="?")
    unbind.add_argument("--project-id")
    unbind.add_argument("--keep-artifacts", action="store_true")
    unbind.set_defaults(func=cmd_unbind)

    leaf(sub, "list", help="list bound projects").set_defaults(func=cmd_list)

    sync = leaf(sub, "sync", help="rebuild bind artifacts from the store")
    sync.add_argument("path", nargs="?")
    sync.add_argument("--all", action="store_true", help="every bound project")
    sync.add_argument("--project-id")
    sync.set_defaults(func=cmd_sync)

    pin = leaf(sub, "pin", help="pin this project to a version, or release the pin")
    pin.add_argument("version", nargs="?")
    pin.add_argument("--path")
    pin.add_argument("--release", action="store_true")
    pin.set_defaults(func=cmd_pin)

    update_parser = leaf(sub, "update", help="fetch a release, activate it and sync")
    update_parser.add_argument("--ref", help="tag to install (default: latest release)")
    update_parser.add_argument("--check", action="store_true", help="report only")
    update_parser.add_argument("--no-activate", action="store_true")
    update_parser.add_argument("--no-sync", action="store_true")
    update_parser.add_argument("--force", action="store_true")
    update_parser.add_argument(
        "--no-gc", action="store_true", help="keep the versions nothing uses any more (ADR-0076)"
    )
    update_parser.add_argument(
        "--sha256", help="expected sha256 of the release archive (out-of-band pinning)"
    )
    update_parser.set_defaults(func=cmd_update)

    migrate_parser = leaf(sub, "migrate", help="convert a v2 vendored install into a bind")
    migrate_parser.add_argument("path", nargs="?")
    migrate_parser.add_argument("--apply", action="store_true", help="execute (default: preview)")
    migrate_parser.add_argument(
        "--untrack",
        action="store_true",
        help="with --apply: `git rm -r --cached` the paths the plan lists (files stay on disk; nothing is committed)",
    )
    migrate_parser.add_argument(
        "--provider", action="append", choices=providers.ALL_PROVIDERS
    )
    migrate_parser.add_argument("--mode", default="auto", choices=bind_module.MODES)
    migrate_parser.add_argument("--pin")
    migrate_parser.set_defaults(func=cmd_migrate)

    notif_parser = leaf(
        sub, "notifications", help="the notification queue the hooks write and the app shows"
    ).add_subparsers(dest="notifications_cmd")
    notif_list = leaf(notif_parser, "list", help="live notifications across bound projects")
    notif_list.add_argument("--project", action="append", metavar="PROJECT_ID")
    notif_list.add_argument("--unseen", action="store_true", help="only those not yet acknowledged")
    notif_list.set_defaults(func=cmd_notifications_list)
    notif_ack = leaf(notif_parser, "ack", help="mark notifications seen")
    notif_ack.add_argument("ids", nargs="*", metavar="ID")
    notif_ack.add_argument("--all", action="store_true", help="every live notification")
    notif_ack.add_argument("--project", action="append", metavar="PROJECT_ID")
    notif_ack.set_defaults(func=cmd_notifications_ack)
    notif_watch = leaf(
        notif_parser,
        "watch",
        help="stream new notifications until stdin closes or SIGTERM (JSON Lines with --json)",
    )
    notif_watch.add_argument(
        "--interval", type=_watch_interval, default=1.0, help="seconds between checks (>= 0.01)"
    )
    notif_watch.set_defaults(func=cmd_notifications_watch)

    workflow_parser = leaf(
        sub, "workflow", help="project workflows: list, preflight, run unattended with a JSON Lines stream, answer an approval, status, artifact, export"
    ).add_subparsers(dest="workflow_cmd")
    workflow_list = leaf(workflow_parser, "list", help="every workflow with its steps and inputs")
    workflow_list.add_argument("--kind", choices=workflow.KINDS,
                               help="project (default) or tool: a standalone activity run in a bound project")
    workflow_list.set_defaults(func=cmd_workflow_list)

    def workflow_selector(parser):
        parser.add_argument("--workflow", metavar="NAME",
                            help="read the record of this workflow or tool (default: the project's own run)")

    def workflow_run_args(parser):
        parser.add_argument("name", help="the workflow name (see `workflow list`)")
        parser.add_argument("--path", required=False, help="the project folder (created when absent); with "
                            "--resume, the run folder of a run with no project")
        parser.add_argument("--standalone", action="store_true",
                            help="a tool, with no project: a new run folder devteam creates on this machine")
        parser.add_argument("--provider", help="the provider that runs the commands")
        parser.add_argument("--repo", metavar="OWNER/NAME", help="the GitHub repository")
        parser.add_argument("--visibility", choices=("private", "public"), help="private unless given; not for a tool")
        parser.add_argument("--mode", choices=bind_module.MODES,
                            help="how the project is bound (default: auto; a resumed run keeps its own)")
        parser.add_argument("--input", action="append", type=_input_pair, metavar="KEY=PATH",
                            help="a client file for the input KEY (repeatable)")
        parser.add_argument("--option", action="append", type=_option_pair, metavar="KEY=VALUE",
                            help="an intake option of the workflow (repeatable; a resumed run keeps its own)")

    workflow_pre = leaf(workflow_parser, "preflight", help="whether a run can start; writes nothing")
    workflow_run_args(workflow_pre)
    workflow_pre.set_defaults(func=cmd_workflow_preflight)
    workflow_run_cmd = leaf(
        workflow_parser, "run", help="run a workflow; JSON Lines with --json, stops when stdin closes"
    )
    workflow_run_args(workflow_run_cmd)
    workflow_run_cmd.add_argument("--resume", action="store_true", help="continue at the first step that is not done")
    workflow_run_cmd.add_argument("--answers-file", metavar="JSON",
                                  help="the answers to the tool's pre-run questions (see `workflow clarify`)")
    workflow_run_cmd.add_argument("--label", metavar="TEXT",
                                  help="the run's name in a list (1-80 characters; DEVTEAM_RUN_LABEL when absent)")
    workflow_run_cmd.set_defaults(func=cmd_workflow_run)
    workflow_clarify = leaf(
        workflow_parser, "clarify",
        help="the questions a tool has before its run, from a read-only session; JSON Lines with --json, stops when stdin closes")
    workflow_clarify.add_argument("name", help="the tool name (see `workflow list --kind tool`)")
    workflow_clarify.add_argument("--path", required=False, help="the project the run would use; never written")
    workflow_clarify.add_argument("--standalone", action="store_true", help="a tool with no project")
    workflow_clarify.add_argument("--provider", help="the provider that runs the read-only session")
    workflow_clarify.add_argument("--input", action="append", type=_input_pair, metavar="KEY=PATH",
                                  help="a client file for the input KEY (repeatable)")
    workflow_clarify.add_argument("--option", action="append", type=_option_pair, metavar="KEY=VALUE",
                                  help="an intake option of the tool (repeatable)")
    workflow_clarify.add_argument("--answers-file", metavar="JSON", help="the questions asked so far and their answers")
    workflow_clarify.set_defaults(func=cmd_workflow_clarify)
    workflow_answer = leaf(workflow_parser, "answer",
                           help="answer an approval step a run stopped at; resume the run afterwards")
    workflow_answer.add_argument("step", help="the approval step id")
    workflow_answer.add_argument("--choice", required=True, help="the id of the chosen option")
    workflow_answer.add_argument("--notes", help="what the client asked to change, kept with the answer")
    workflow_answer.add_argument("--path", help="the project (default: the current directory)")
    workflow_answer.set_defaults(func=cmd_workflow_answer)
    workflow_status = leaf(workflow_parser, "status", help="the stored run record of a project")
    workflow_status.add_argument("--path", help="the project (default: the current directory)")
    workflow_status.add_argument("--all", action="store_true",
                                 help="one row per registered project that holds a run record")
    workflow_selector(workflow_status)
    workflow_status.add_argument("--run", metavar="RUN_ID", help="the kept record of this finished run")
    workflow_status.set_defaults(func=cmd_workflow_status)
    workflow_artifact = leaf(workflow_parser, "artifact", help="the documents a finished step produced")
    workflow_artifact.add_argument("step", help="a step id")
    workflow_artifact.add_argument("--path", help="the project (default: the current directory)")
    workflow_selector(workflow_artifact)
    workflow_artifact.add_argument("--run", metavar="RUN_ID", help="the documents of this finished run")
    workflow_artifact.set_defaults(func=cmd_workflow_artifact)
    workflow_history = leaf(workflow_parser, "history",
                            help="every workflow or tool run on this machine, newest first, filtered and paged")
    workflow_history.add_argument("--path", metavar="DIR", help="only the runs in this folder")
    workflow_history.add_argument("--workflow", action="append", metavar="NAME",
                                  help="only this workflow or tool (repeatable)")
    workflow_history.add_argument("--kind", choices=workflow.KINDS, help="only project workflows or only tools")
    workflow_history.add_argument("--project", action="append", metavar="ID",
                                  help="only runs of this project id (repeatable)")
    workflow_history.add_argument("--no-project", action="store_true", help="also (or only) runs with no project")
    workflow_history.add_argument("--status", action="append", metavar="STATUS",
                                  help="only this status: {} (repeatable)".format(", ".join(run_history.STATUSES)))
    workflow_history.add_argument("--since", metavar="EPOCH", help="started at or after this epoch time")
    workflow_history.add_argument("--until", metavar="EPOCH", help="started before this epoch time")
    workflow_history.add_argument("--query", metavar="TEXT", help="the label contains this text")
    workflow_history.add_argument("--limit", metavar="N", help="1-200 (default 50)")
    workflow_history.add_argument("--cursor", metavar="TOKEN", help="the next_cursor of the previous page")
    workflow_history.set_defaults(func=cmd_workflow_history)
    workflow_outputs = leaf(workflow_parser, "outputs", help="what the runs of a project left in it")
    workflow_outputs.add_argument("--path", help="the project (default: the current directory)")
    workflow_outputs.set_defaults(func=cmd_workflow_outputs)
    workflow_export = leaf(workflow_parser, "export", help="write a step's folder as a zip, or one file of it, to --to")
    workflow_export.add_argument("step", nargs="?", help="a step id")
    workflow_export.add_argument("--to", help="the absolute path of the file to write")
    workflow_export.add_argument("--written", action="store_true",
                                 help="export the files a tool run wrote (the record's list) instead of a step")
    workflow_export.add_argument("--to-dir", metavar="DIR",
                                 help="with --written: an existing folder; a new <tool>-<run> folder is made inside it")
    workflow_export.add_argument("--key", help="the folder artifact (needed when the step has more than one)")
    workflow_export.add_argument("--file", help="export only this file of the folder, not a zip")
    workflow_export.add_argument("--overwrite", action="store_true", help="replace an existing --to")
    workflow_export.add_argument("--path", help="the project (default: the current directory)")
    workflow_selector(workflow_export)
    workflow_export.set_defaults(func=cmd_workflow_export)
    tasks_parser = leaf(
        sub, "tasks", help="the cross-project task board the hooks feed and the app shows"
    ).add_subparsers(dest="tasks_cmd")

    def tasks_filters(action):
        action.add_argument("--project", action="append", metavar="PROJECT_ID")
        action.add_argument("--since", type=float, metavar="EPOCH", help="drop sessions idle since before this")
        action.add_argument(
            "--stale-after", type=int, default=tasks.DEFAULT_STALE_AFTER, metavar="SECONDS",
            help="an in-progress task older than this is stale (default 3600)",
        )
        action.add_argument(
            "--ended-after", type=int, default=None, metavar="SECONDS",
            help="a session unseen for this long counts as ended (default {}, or {} when idle with "
            "nothing running)".format(tasks.DEFAULT_ENDED_AFTER, tasks.IDLE_ENDED_AFTER),
        )

    tasks_record = leaf(tasks_parser, "record", help="hook-only: fold a todo-tool payload from stdin into its session")
    tasks_record.add_argument("--project-root", metavar="DIR")
    tasks_record.add_argument("--provider", default="auto", choices=("auto",) + tasks.PROVIDERS)
    tasks_record.set_defaults(func=cmd_tasks_record)
    tasks_mark = leaf(tasks_parser, "mark", help="hook-only: mark the payload's session idle or ended")
    tasks_mark.add_argument("--project-root", metavar="DIR")
    tasks_mark.add_argument("--state", required=True, choices=("idle", "ended"))
    tasks_mark.set_defaults(func=cmd_tasks_mark)
    tasks_retitle = leaf(tasks_parser, "retitle", help="hook-only: write the payload's renamed session title into its record")
    tasks_retitle.add_argument("--project-root", metavar="DIR")
    tasks_retitle.set_defaults(func=cmd_tasks_retitle)
    tasks_waiting = leaf(tasks_parser, "waiting", help="hook-only: what a session stopped for its user is waiting on")
    tasks_waiting.add_argument("--project-root", metavar="DIR")
    tasks_waiting.set_defaults(func=cmd_tasks_waiting)
    tasks_open = leaf(
        tasks_parser, "review-open", help="hook-only: open or join a review window from a review trigger on stdin"
    )
    tasks_open.add_argument("--project-root", metavar="DIR")
    tasks_open.set_defaults(func=cmd_tasks_review_open)
    tasks_result = leaf(
        tasks_parser, "review-result", help="hook-only: fold a finished review agent's output from stdin into its window"
    )
    tasks_result.add_argument("--project-root", metavar="DIR")
    tasks_result.set_defaults(func=cmd_tasks_review_result)
    tasks_trace_record = leaf(
        tasks_parser, "trace-record", help="hook-only: fold an agent spawn or result from stdin into the session's trace"
    )
    tasks_trace_record.add_argument("--project-root", metavar="DIR")
    tasks_trace_record.add_argument("--stop", action="store_true", help="settle the trace at the end of a turn")
    tasks_trace_record.set_defaults(func=cmd_tasks_trace_record)
    tasks_trace = leaf(tasks_parser, "trace", help="one session's agent tree with duration and tokens per node")
    tasks_trace.add_argument("session", help="the session id")
    tasks_trace.add_argument("--path", help="the bound project (default: the current directory)")
    tasks_trace.set_defaults(func=cmd_tasks_trace)
    tasks_graph = leaf(
        tasks_parser, "graph", help="one project's sessions, turns and agent spans joined for the canvas view"
    )
    tasks_graph.add_argument("--project", required=True, metavar="PROJECT_ID")
    tasks_graph.add_argument(
        "--since", type=_since_epoch, metavar="EPOCH", help="drop ended sessions idle since before this")
    tasks_graph.set_defaults(func=cmd_tasks_graph)
    tasks_list = leaf(tasks_parser, "list", help="every bound project with tasks, with derived state")
    tasks_filters(tasks_list)
    tasks_list.set_defaults(func=cmd_tasks_list)
    tasks_watch = leaf(
        tasks_parser,
        "watch",
        help="stream project snapshots until stdin closes or SIGTERM (JSON Lines with --json)",
    )
    tasks_filters(tasks_watch)
    tasks_watch.add_argument(
        "--interval", type=_watch_interval, default=1.0, help="seconds between checks (>= 0.01)"
    )
    tasks_watch.set_defaults(func=cmd_tasks_watch)
    # allow_abbrev=False on the group and every leaf: `--from-h` must not parse as `--from-hook`, and the
    # always-on guard matches the literal flag and subcommand text (ADR-0089).
    autopilot_parser = leaf(
        sub, "autopilot", allow_abbrev=False, help="unattended in-session runs with a decisions log (ADR-0089)"
    ).add_subparsers(dest="autopilot_cmd")

    def ap_leaf(name, **kwargs):
        return leaf(autopilot_parser, name, allow_abbrev=False, **kwargs)

    def autopilot_path(parser, hook=False):
        parser.add_argument("--path", help="the project (default: the current directory)")
        if hook:
            parser.add_argument("--project-root", metavar="DIR", help="the project, as the hooks pass it")

    def autopilot_run(parser):
        parser.add_argument("--run", metavar="RUN", help="the run to act on (default: the run of the worktree at "
                                                         "--path, else the only live run; several live: refused)")

    def autopilot_fields(parser):
        parser.add_argument("--class", dest="klass", choices=autopilot.CLASSES, help="decision class A, B or C")
        parser.add_argument("--option", action="append", help="an option the question offered (repeatable)")
        parser.add_argument("--taken", help="what the agent did instead of asking")
        parser.add_argument("--confidence", choices=autopilot.CONFIDENCES)
        parser.add_argument("--reversibility", choices=autopilot.REVERSIBILITIES)
        parser.add_argument("--file", action="append", help="a file the choice touched (repeatable)")
        parser.add_argument("--commit", action="append", help="a commit that carries the choice (repeatable)")
        parser.add_argument("--revert", help="how to undo the choice")
        parser.add_argument("--blocks", action="append", metavar="STEP", help="a step this entry blocks (repeatable)")
        parser.add_argument("--step", help="the step the entry came up in")
        parser.add_argument("--agent", help="the agent that raised it")
        parser.add_argument("--searched", help="the documents searched first (Documented Answer First)")
        parser.add_argument("--context", help="the situation, in a few sentences")

    ap_arm = ap_leaf("arm", help="hook-only: arm the session from the user's typed command or chosen option")
    autopilot_path(ap_arm, hook=True)
    ap_arm.add_argument("--provider", default="auto", choices=("auto",) + autopilot.PROVIDERS)
    ap_arm.set_defaults(func=cmd_autopilot_arm)
    ap_pause = ap_leaf("pause", help="hook-only: the user typed, so the session's run pauses")
    autopilot_path(ap_pause, hook=True)
    ap_pause.add_argument("--provider", default="auto", choices=("auto",) + autopilot.PROVIDERS)
    ap_pause.set_defaults(func=cmd_autopilot_pause)
    ap_start = ap_leaf("start", help="start the run for the armed session (after the attended pre-flight)")
    autopilot_path(ap_start)
    ap_start.add_argument("--plan", required=True, metavar="FILE", help="the approved plan or sprint file")
    # Its own dest: `command` is the root subparsers' dest, and overwriting it hides the command path from the gates.
    ap_start.add_argument("--command", dest="run_command", metavar="{%s}" % ",".join(autopilot.COMMANDS),
                          required=True, choices=autopilot.COMMANDS)
    ap_start.add_argument("--until", metavar="HH:MM", help="stop at this local time (default: 12 h from now)")
    ap_start.add_argument("--for", dest="hours", type=float, metavar="HOURS", help="budget in hours (default 12, at most 24)")
    ap_start.add_argument("--allow", action="append", choices=autopilot.ALLOWED,
                          help="confirm an authorization the user's chosen option granted (repeatable); one it did not grant is refused")
    ap_start.add_argument("--step", action="append", metavar="TITLE", help="a plan step, in order (repeatable)")
    ap_start.add_argument("--branch", dest="branches", action="append", metavar="BRANCH",
                          help="a run (integration) branch, paired in order with --worktree; the first is the primary "
                               "(repeatable; default: the branch checked out at --path)")
    ap_start.add_argument("--worktree", dest="worktrees", action="append", metavar="PATH",
                          help="the worktree that has the --branch of the same position checked out (repeatable)")
    ap_start.set_defaults(func=cmd_autopilot_start)
    ap_resume = ap_leaf("resume", help="resume the run the user paused (needs a fresh arming from the user)")
    autopilot_path(ap_resume)
    autopilot_run(ap_resume)
    ap_resume.add_argument("--until", metavar="HH:MM", help="stop at this local time (default: keep the run's deadline)")
    ap_resume.add_argument("--for", dest="hours", type=float, metavar="HOURS", help="a new budget in hours from now (within the 24 h hard maximum of the run)")
    ap_resume.set_defaults(func=cmd_autopilot_resume)
    ap_status = ap_leaf("status", help="the active or paused run, else null")
    autopilot_path(ap_status)
    autopilot_run(ap_status)
    ap_status.set_defaults(func=cmd_autopilot_status)
    ap_defer = ap_leaf("defer", help="log a would-be interruption (agent form, or hook-only with --from-hook)")
    autopilot_path(ap_defer, hook=True)
    autopilot_run(ap_defer)
    ap_defer.add_argument("--from-hook", action="store_true", help="hook-only: read a question or permission payload from stdin")
    ap_defer.add_argument("--kind", choices=autopilot.KINDS)
    ap_defer.add_argument("--question", help="what would have been asked")
    autopilot_fields(ap_defer)
    ap_defer.set_defaults(func=cmd_autopilot_defer)
    ap_note = ap_leaf("note", help="enrich an entry of the current run")
    autopilot_path(ap_note)
    autopilot_run(ap_note)
    ap_note.add_argument("entry", metavar="D-ID")
    ap_note.add_argument("--question", help="replace the entry's question text")
    autopilot_fields(ap_note)
    ap_note.set_defaults(func=cmd_autopilot_note)
    ap_step = ap_leaf("step", help="set a step's status and record its commits")
    autopilot_path(ap_step)
    autopilot_run(ap_step)
    ap_step.add_argument("step_id", metavar="STEP")
    ap_step.add_argument("--status", required=True, choices=autopilot.STEP_STATUSES)
    ap_step.add_argument("--commit", action="append", help="a commit of the step (repeatable)")
    ap_step.set_defaults(func=cmd_autopilot_step)
    ap_park = ap_leaf("park", help="park a step and its dependents on a logged entry")
    autopilot_path(ap_park)
    autopilot_run(ap_park)
    ap_park.add_argument("step_id", metavar="STEP")
    ap_park.add_argument("--entry", required=True, metavar="D-ID")
    ap_park.add_argument("--blocks", action="append", metavar="STEP", help="a dependent step to park too (repeatable)")
    ap_park.set_defaults(func=cmd_autopilot_park)
    ap_end = ap_leaf("end", help="end the run and queue the finished notification")
    autopilot_path(ap_end)
    autopilot_run(ap_end)
    ap_end.add_argument("--reason", default="done", choices=autopilot.END_REASONS)
    ap_end.set_defaults(func=cmd_autopilot_end)
    ap_wait = ap_leaf("wait", help="signal that this turn ends because it waits on a background agent or a wakeup")
    autopilot_path(ap_wait)
    autopilot_run(ap_wait)
    ap_wait.add_argument("--session", metavar="ID", help="refuse unless this is the run's session id")
    ap_wait.set_defaults(func=cmd_autopilot_wait)
    ap_stop = ap_leaf("stop-check", help="hook-only: whether a Stop becomes continue")
    autopilot_path(ap_stop, hook=True)
    ap_stop.set_defaults(func=cmd_autopilot_stop_check)
    ap_prime = ap_leaf("prime", help="hook-facing: lines that re-prime a session after compaction or resume")
    autopilot_path(ap_prime, hook=True)
    ap_prime.set_defaults(func=cmd_autopilot_prime)
    ap_push = ap_leaf("push", help="push the run branch, and only it, to its remote (needs the push authorization)")
    autopilot_path(ap_push)
    autopilot_run(ap_push)
    ap_push.add_argument("--branch", metavar="BRANCH", help="the run branch to push (default: the primary one)")
    ap_push.set_defaults(func=cmd_autopilot_push)
    ap_merge = ap_leaf("merge", help="merge a branch into the run branch checked out at --path; never the base")
    autopilot_path(ap_merge)
    autopilot_run(ap_merge)
    ap_merge.add_argument("source", metavar="BRANCH", help="the branch to merge into the run branch")
    ap_merge.add_argument("--branch", metavar="BRANCH",
                          help="the run branch to merge into (default: the one checked out at --path, else the primary one)")
    ap_merge.set_defaults(func=cmd_autopilot_merge)
    ap_surfaces = ap_leaf("surfaces", help="where forked sprint runs are enabled (read-only; ADR-0135)")
    ap_surfaces.set_defaults(func=cmd_autopilot_surfaces)
    ap_delegate = ap_leaf("delegate", help="issue a one-use grant for one forked sprint session")
    autopilot_path(ap_delegate)
    autopilot_run(ap_delegate)
    ap_delegate.add_argument("--branch", metavar="BRANCH", help="the run branch the fork works on")
    ap_delegate.add_argument("--sprint", metavar="ID", help="the sprint the fork owns")
    ap_delegate.add_argument("--surface", metavar="NAME", help="see `devteam autopilot surfaces`")
    ap_delegate.add_argument("--revoke", metavar="DELEGATION", help="end that one child, or revoke that unused grant")
    ap_delegate.set_defaults(func=cmd_autopilot_delegate)
    ap_children = ap_leaf("children", help="the forked sprint runs of a run, optionally waiting for a change")
    autopilot_path(ap_children)
    autopilot_run(ap_children)
    ap_children.add_argument("--wait", action="store_true", help="block until a child changes or the timeout passes")
    ap_children.add_argument("--timeout", type=int, metavar="SECONDS", help="with --wait (default 540, at most 3600)")
    ap_children.set_defaults(func=cmd_autopilot_children)
    ap_draft = ap_leaf("draft-pr", help="open a draft PR of the run branch against its base (needs the draft-pr authorization)")
    autopilot_path(ap_draft)
    autopilot_run(ap_draft)
    ap_draft.add_argument("--title", help="the PR title (default: gh --fill from the commits)")
    ap_draft.add_argument("--body", help="the PR body, with --title")
    ap_draft.add_argument("--branch", metavar="BRANCH", help="the run branch to open the PR of (default: the primary one)")
    ap_draft.set_defaults(func=cmd_autopilot_draft_pr)
    ap_report = ap_leaf("report", help="the morning report of a run (Markdown, or the JSON summary)")
    autopilot_path(ap_report)
    autopilot_run(ap_report)
    ap_report.add_argument("run_id", nargs="?", metavar="RUN")
    ap_report.set_defaults(func=cmd_autopilot_report)
    ap_list = ap_leaf("list", help="the project's runs, newest first")
    autopilot_path(ap_list)
    ap_list.set_defaults(func=cmd_autopilot_list)
    ap_show = ap_leaf("show", help="one run and its decisions")
    autopilot_path(ap_show)
    ap_show.add_argument("run_id", metavar="RUN")
    ap_show.set_defaults(func=cmd_autopilot_show)
    ap_resolve = ap_leaf("resolve", help="record the review verdict on one decision")
    autopilot_path(ap_resolve)
    ap_resolve.add_argument("run_id", metavar="RUN")
    ap_resolve.add_argument("entry", metavar="D-ID")
    ap_resolve.add_argument("--status", required=True, choices=autopilot.RESOLUTIONS)
    ap_resolve.add_argument("--resolution", help="what the reviewer decided or did")
    ap_resolve.set_defaults(func=cmd_autopilot_resolve)
    backlog_parser = leaf(
        sub, "backlog", help="the sprint backlog as a graph: ready work, computed waves, lint, claims"
    ).add_subparsers(dest="backlog_cmd")
    backlog_ready = leaf(backlog_parser, "ready", help="ready, in-progress and blocked tasks plus the waves the dependencies imply")
    backlog_ready.add_argument("sprint", nargs="?", help="a sprint file stem or path (default: every sprint with work left)")
    backlog_ready.add_argument("--path", help="the project or worktree (default: the current directory)")
    backlog_ready.set_defaults(func=cmd_backlog_ready)
    backlog_status = leaf(backlog_parser, "status", help="every sprint at a glance: progress, dependencies and what can run in parallel, by scope")
    backlog_status.add_argument("scope", nargs="?", help="a scope slug to list only that scope's sprints (default: every sprint)")
    backlog_status.add_argument("--path", help="the project or worktree (default: the current directory)")
    backlog_status.add_argument(
        "--provider", choices=providers.ALL_PROVIDERS, default="claude",
        help="whose command syntax the text suggests (default: claude)",
    )
    backlog_status.set_defaults(func=cmd_backlog_status)
    backlog_lint = leaf(backlog_parser, "lint", help="cycles, unknown dependencies, dependencies in a non-earlier wave")
    backlog_lint.add_argument("sprint", nargs="?", help="a sprint file stem or path (default: every sprint file)")
    backlog_lint.add_argument("--path", help="the project or worktree (default: the current directory)")
    backlog_lint.set_defaults(func=cmd_backlog_lint)
    backlog_claim = leaf(backlog_parser, "claim", help="claim tasks for one orchestrator, all or none (machine-local, expires)")
    backlog_claim.add_argument("sprint", help="a sprint file stem or path")
    backlog_claim.add_argument("tasks", nargs="+", metavar="TASK", help="task ids, e.g. TASK-003")
    backlog_claim.add_argument("--owner", help="the owner token a previous claim returned (default: a new one)")
    backlog_claim.add_argument("--ttl", type=int, default=backlog.DEFAULT_TTL, help="seconds until the claim expires (default 14400)")
    backlog_claim.add_argument("--take-over", action="store_true", help="replace another owner's live claim (only after the user chose to)")
    backlog_claim.add_argument("--path", help="the project or worktree (default: the current directory)")
    backlog_claim.set_defaults(func=cmd_backlog_claim)
    backlog_release = leaf(backlog_parser, "release", help="release an owner's claims (every task of the sprint when none is named)")
    backlog_release.add_argument("sprint", help="a sprint file stem or path")
    backlog_release.add_argument("tasks", nargs="*", metavar="TASK", help="task ids (default: all of the owner's)")
    backlog_release.add_argument("--owner", required=True, help="the owner token the claim returned")
    backlog_release.add_argument("--path", help="the project or worktree (default: the current directory)")
    backlog_release.set_defaults(func=cmd_backlog_release)
    backlog_prime = leaf(backlog_parser, "prime", help="hook-facing: a short block of the active sprint work, empty when idle")
    backlog_prime.add_argument("--path", help="the project (default: the current directory)")
    backlog_prime.set_defaults(func=cmd_backlog_prime)
    backlog_graph = leaf(backlog_parser, "graph", help="emit the validated sprint dependency graph and approval revision")
    backlog_graph.add_argument("scope", nargs="?", help="a scope slug (default: every sprint)")
    backlog_graph.add_argument("--path", help="the project or worktree (default: the current directory)")
    backlog_graph.set_defaults(func=cmd_backlog_graph)
    sprint_run = leaf(
        sub, "sprint-run", allow_abbrev=False,
        help="machine-local scheduler record for an approved dependency-driven sprint run",
    ).add_subparsers(dest="sprint_run_cmd")

    def sprint_leaf(name, **kwargs):
        return leaf(sprint_run, name, allow_abbrev=False, **kwargs)

    def sprint_path(parser):
        parser.add_argument("--path", help="the project or worktree (default: the current directory)")

    sr_manifest = sprint_leaf("manifest", help="prepare the immutable execution summary shown in the consent chooser")
    sprint_path(sr_manifest)
    sr_manifest.add_argument("--scope", help="the backlog scope (default: every sprint)")
    sr_manifest.add_argument("--base", required=True, help="the selected local base branch")
    sr_manifest.add_argument("--max-parallel", type=int, default=3)
    sr_manifest.add_argument("--budget-hours", type=float, default=8)
    sr_manifest.set_defaults(func=cmd_sprint_run_manifest)
    sr_prepare = sprint_leaf("prepare", help="create one bounded orchestration record from a validated sprint graph")
    sprint_path(sr_prepare)
    sr_prepare.add_argument("--scope", help="the backlog scope (default: every sprint)")
    sr_prepare.add_argument("--base", required=True, help="the selected local base branch")
    sr_prepare.add_argument("--max-parallel", type=int, default=3)
    sr_prepare.add_argument("--integration-mode", choices=("ask-before-each-merge", "merge-locally-after-quality-gate"), default="ask-before-each-merge")
    sr_prepare.set_defaults(func=cmd_sprint_run_prepare)
    sr_status = sprint_leaf("status", help="show one orchestration record")
    sprint_path(sr_status); sr_status.add_argument("run"); sr_status.set_defaults(func=cmd_sprint_run_status)
    sr_ready = sprint_leaf("ready", help="compute the current dependency and conflict frontier")
    sprint_path(sr_ready); sr_ready.add_argument("run"); sr_ready.set_defaults(func=cmd_sprint_run_ready)
    sr_intent = sprint_leaf("intent", help="record an idempotent native fork, run or merge intent")
    sprint_path(sr_intent); sr_intent.add_argument("run"); sr_intent.add_argument("sprint")
    sr_intent.add_argument("--kind", required=True, choices=("fork", "start", "merge")); sr_intent.add_argument("--key", required=True)
    sr_intent.set_defaults(func=cmd_sprint_run_intent)
    sr_attach = sprint_leaf("attach", help="attach only a hook-verified native fork result")
    sprint_path(sr_attach); sr_attach.add_argument("run"); sr_attach.add_argument("sprint")
    sr_attach.add_argument("--key", required=True)
    sr_attach.set_defaults(func=cmd_sprint_run_attach)
    sr_admit = sprint_leaf("admit", help="derive child checkout identity from trusted native capture")
    sprint_path(sr_admit); sr_admit.add_argument("run"); sr_admit.add_argument("sprint")
    sr_admit.set_defaults(func=cmd_sprint_run_admit)
    sr_record = sprint_leaf("record-run", help="record the child autopilot run for an admitted sprint")
    sprint_path(sr_record); sr_record.add_argument("run"); sr_record.add_argument("sprint")
    sr_record.add_argument("--admission", required=True); sr_record.add_argument("--child-run", required=True)
    sr_record.set_defaults(func=cmd_sprint_run_record_run)
    sr_review = sprint_leaf("review", help="record exact reviewed head and quality evidence")
    sprint_path(sr_review); sr_review.add_argument("run"); sr_review.add_argument("sprint")
    sr_review.add_argument("--head", required=True); sr_review.add_argument("--passed", action="store_true")
    sr_review.add_argument("--evidence", action="append", default=[])
    sr_review.set_defaults(func=cmd_sprint_run_review)
    sr_integrate = sprint_leaf("integrate", help="acknowledge a verified local integration result")
    sprint_path(sr_integrate); sr_integrate.add_argument("run"); sr_integrate.add_argument("sprint")
    sr_integrate.add_argument("--key", required=True)
    sr_integrate.set_defaults(func=cmd_sprint_run_integrate)
    sr_cancel = sprint_leaf("cancel", help="revoke unused orchestration work and preserve existing changes")
    sprint_path(sr_cancel); sr_cancel.add_argument("run"); sr_cancel.add_argument("--sprint")
    sr_cancel.set_defaults(func=cmd_sprint_run_cancel)
    sr_wait = sprint_leaf("wait", help="return one bounded continuation signal without polling")
    sprint_path(sr_wait); sr_wait.add_argument("run"); sr_wait.set_defaults(func=cmd_sprint_run_wait)
    sr_finish = sprint_leaf("finish", help="mark a settled orchestration finished")
    sprint_path(sr_finish); sr_finish.add_argument("run"); sr_finish.set_defaults(func=cmd_sprint_run_finish)
    design_parser = leaf(
        sub, "design", help="gated design artifacts: a task's screens, states, prototype URLs and gaps"
    ).add_subparsers(dest="design_cmd")
    design_slice = leaf(design_parser, "slice", help="the design slice of one sprint task, derived on demand (read-only)")
    design_slice.add_argument("task", metavar="TASK-NNN", help="the task id, as the sprint file names it")
    design_slice.add_argument("--path", help="the project or worktree (default: the current directory)")
    design_slice.set_defaults(func=cmd_design_slice)
    insights_parser = leaf(
        sub, "insights", help="optimization loop: metrics and suggestions from execution traces (never applied)"
    ).add_subparsers(dest="insights_cmd")
    insights_report = leaf(insights_parser, "report", help="metrics and evidence-backed suggestions for bound projects")
    insights_report.add_argument("--project", action="append", metavar="PROJECT_ID")
    insights_report.add_argument("--since", type=int, metavar="EPOCH", help="only traces updated since this")
    insights_report.add_argument("--trend-from", type=_iso_date, metavar="YYYY-MM-DD", help="UTC start date for the project-metrics trend")
    insights_report.add_argument("--trend-to", type=_iso_date, metavar="YYYY-MM-DD", help="UTC end date for the project-metrics trend")
    insights_report.add_argument("--all", action="store_true", help="include dismissed suggestions, flagged")
    insights_report.set_defaults(func=cmd_insights_report)
    insights_dismiss = leaf(insights_parser, "dismiss", help="hide a suggestion until its sample doubles")
    insights_dismiss.add_argument("suggestion", help="the suggestion id, as `insights report` prints it")
    insights_dismiss.set_defaults(func=cmd_insights_dismiss)
    plugin_parser = leaf(sub, "plugin", help="per-project integrations declared by the core")
    plugin_sub = plugin_parser.add_subparsers(dest="plugin_cmd")
    plugin_global = leaf(plugin_sub, "global", help="machine-wide plugins").add_subparsers(dest="global_plugin_cmd")
    global_list = leaf(plugin_global, "list", help="every global plugin")
    global_list.set_defaults(func=cmd_global_plugin_list)
    global_show = leaf(plugin_global, "show", help="one global plugin")
    global_show.add_argument("name")
    global_show.set_defaults(func=cmd_global_plugin_show)
    global_install = leaf(plugin_global, "install", help="install a global plugin's pinned managed tool")
    global_install.add_argument("name")
    global_install.set_defaults(func=cmd_global_plugin_install)
    global_enable = leaf(plugin_global, "enable", help="turn a global plugin on for every bound project")
    global_enable.add_argument("name")
    global_enable.add_argument("--force", action="store_true")
    global_enable.set_defaults(func=cmd_global_plugin_enable)
    global_disable = leaf(plugin_global, "disable", help="turn a global plugin off for every bound project")
    global_disable.add_argument("name")
    global_disable.set_defaults(func=cmd_global_plugin_disable)
    global_config = leaf(plugin_global, "config", help="read and write global plugin config").add_subparsers(dest="global_plugin_config_cmd")
    global_config_get = leaf(global_config, "get", help="the effective config, or one key")
    global_config_get.add_argument("name"); global_config_get.add_argument("key", nargs="?"); global_config_get.set_defaults(func=cmd_global_plugin_config_get)
    global_config_set = leaf(global_config, "set", help="write one global config key")
    global_config_set.add_argument("name"); global_config_set.add_argument("key"); global_config_set.add_argument("value"); global_config_set.set_defaults(func=cmd_global_plugin_config_set)
    global_config_unset = leaf(global_config, "unset", help="drop one global config key")
    global_config_unset.add_argument("name"); global_config_unset.add_argument("key"); global_config_unset.set_defaults(func=cmd_global_plugin_config_unset)
    plugin_list = leaf(plugin_sub, "list", help="every plugin, its state and status")
    plugin_list.add_argument("--path")
    plugin_list.set_defaults(func=cmd_plugin_list)
    plugin_show = leaf(plugin_sub, "show", help="one plugin")
    plugin_show.add_argument("name")
    plugin_show.add_argument("--path")
    plugin_show.set_defaults(func=cmd_plugin_show)
    plugin_install = leaf(plugin_sub, "install", help="install a plugin's pinned managed tool")
    plugin_install.add_argument("name")
    plugin_install.add_argument("--requirement")
    plugin_install.add_argument("--path")
    plugin_install.set_defaults(func=cmd_plugin_install)
    plugin_enable = leaf(plugin_sub, "enable", help="turn a plugin on for this project")
    plugin_enable.add_argument("name")
    plugin_enable.add_argument("--force", action="store_true", help="enable although a requirement is missing")
    plugin_enable.add_argument("--path")
    plugin_enable.set_defaults(func=cmd_plugin_enable)
    plugin_disable = leaf(plugin_sub, "disable", help="turn a plugin off, keeping its config")
    plugin_disable.add_argument("name")
    plugin_disable.add_argument("--path")
    plugin_disable.set_defaults(func=cmd_plugin_disable)
    plugin_config = leaf(plugin_sub, "config", help="read and write a plugin's config").add_subparsers(
        dest="plugin_config_cmd"
    )
    plugin_config_get = leaf(plugin_config, "get", help="the effective config, or one key")
    plugin_config_get.add_argument("name")
    plugin_config_get.add_argument("key", nargs="?")
    plugin_config_get.add_argument("--path")
    plugin_config_get.set_defaults(func=cmd_plugin_config_get)
    plugin_config_set = leaf(plugin_config, "set", help="write one key, parsed by its declared type")
    plugin_config_set.add_argument("name")
    plugin_config_set.add_argument("key")
    plugin_config_set.add_argument("value")
    plugin_config_set.add_argument("--path")
    plugin_config_set.set_defaults(func=cmd_plugin_config_set)
    plugin_config_unset = leaf(plugin_config, "unset", help="drop a key so its default applies")
    plugin_config_unset.add_argument("name")
    plugin_config_unset.add_argument("key")
    plugin_config_unset.add_argument("--path")
    plugin_config_unset.set_defaults(func=cmd_plugin_config_unset)
    plugin_run = leaf(plugin_sub, "run", help="run an action the plugin's manifest declares")
    plugin_run.add_argument("name")
    plugin_run.add_argument("action")
    plugin_run.add_argument("--path")
    plugin_run.set_defaults(func=cmd_plugin_run)

    prefs_parser = leaf(sub, "prefs", help="read and write the preference layers").add_subparsers(
        dest="prefs_cmd"
    )
    prefs_list = leaf(prefs_parser, "list", help="every key, its value and which layer set it")
    prefs_list.add_argument("--path")
    prefs_list.set_defaults(func=cmd_prefs_list)
    prefs_get = leaf(prefs_parser, "get", help="one key")
    prefs_get.add_argument("key")
    prefs_get.add_argument("--path")
    prefs_get.set_defaults(func=cmd_prefs_get)
    prefs_set = leaf(prefs_parser, "set", help="write a key into a layer")
    prefs_set.add_argument("key")
    prefs_set.add_argument("value")
    prefs_set.add_argument("--scope", default="global", choices=prefs.SCOPES)
    prefs_set.add_argument("--path")
    prefs_set.set_defaults(func=cmd_prefs_set)
    prefs_unset = leaf(prefs_parser, "unset", help="drop a key so the layer below applies")
    prefs_unset.add_argument("key")
    prefs_unset.add_argument("--scope", default="global", choices=prefs.SCOPES)
    prefs_unset.add_argument("--path")
    prefs_unset.set_defaults(func=cmd_prefs_unset)

    integration_parser = leaf(
        sub, "integration", help="account-level connections to GitHub, Jira and Cloudflare (token in the secret store)"
    ).add_subparsers(dest="integration_cmd")

    def integration_leaf(name, **kwargs):
        leafp = leaf(integration_parser, name, **kwargs)
        leafp.add_argument("--path", help="project directory (default: the current one)")
        return leafp

    integration_list = integration_leaf("list", help="every integration, its state and this project's binding")
    integration_list.set_defaults(func=cmd_integration_list)
    integration_show = integration_leaf("show", help="one integration")
    integration_show.add_argument("name")
    integration_show.set_defaults(func=cmd_integration_show)
    integration_connect = integration_leaf(
        "connect", help="store the token (read from stdin) and account fields, then test"
    )
    integration_connect.add_argument("name")
    integration_connect.add_argument(
        "--field", action="append", default=[], metavar="KEY=VALUE", help="an account-scope field; repeatable"
    )
    integration_connect.set_defaults(func=cmd_integration_connect)
    integration_test = integration_leaf("test", help="check the stored token against the API")
    integration_test.add_argument("name")
    integration_test.set_defaults(func=cmd_integration_test)
    integration_disconnect = integration_leaf("disconnect", help="forget the token, keep the account config")
    integration_disconnect.add_argument("name")
    integration_disconnect.add_argument(
        "--keep-token", action="store_true", help="keep the stored token, only clear the test result"
    )
    integration_disconnect.set_defaults(func=cmd_integration_disconnect)
    integration_prepare = integration_leaf("prepare", help="prepare a project repository before recording its binding")
    integration_prepare.add_argument("name")
    integration_prepare.add_argument("key")
    integration_prepare.add_argument("value")
    integration_prepare.set_defaults(func=cmd_integration_prepare)
    integration_config = leaf(
        integration_parser, "config", help="read and write an integration's fields"
    ).add_subparsers(dest="integration_config_cmd")

    def integration_config_leaf(name, **kwargs):
        leafp = leaf(integration_config, name, **kwargs)
        leafp.add_argument("--path", help="project directory (default: the current one)")
        leafp.add_argument("name")
        return leafp

    integration_config_get = integration_config_leaf("get", help="every field, or one key")
    integration_config_get.add_argument("key", nargs="?")
    integration_config_get.set_defaults(func=cmd_integration_config_get)
    integration_config_set = integration_config_leaf("set", help="write one field to the scope it declares")
    integration_config_set.add_argument("key")
    integration_config_set.add_argument("value")
    integration_config_set.set_defaults(func=cmd_integration_config_set)
    integration_config_unset = integration_config_leaf("unset", help="drop one field")
    integration_config_unset.add_argument("key")
    integration_config_unset.set_defaults(func=cmd_integration_config_unset)
    integration_resources = integration_leaf("resources", help="list what a field picker can offer")
    integration_resources.add_argument("name")
    integration_resources.add_argument("kind", help="github: repos, owners; jira: projects; cloudflare: zones, accounts")
    integration_resources.set_defaults(func=cmd_integration_resources)
    # allow_abbrev=False: `--allow` must not parse as `--allow-write`, so a permission rule
    # that matches the literal flag cannot be walked around with a prefix.
    integration_call = integration_leaf(
        "call", help="run one API request through the stored token (integrations that opt in)",
        allow_abbrev=False,
    )
    integration_call.add_argument("name")
    integration_call.add_argument("method", help="GET, POST, PUT, PATCH or DELETE")
    integration_call.add_argument(
        "endpoint", help="absolute API path; {field} placeholders take the configured values, e.g. /zones/{zone_id}"
    )
    integration_call.add_argument(
        "--query", action="append", default=[], metavar="KEY=VALUE", help="a query parameter; repeatable"
    )
    integration_call.add_argument("--data", help="the JSON request body")
    integration_call.add_argument("--data-file", metavar="FILE", help="read the JSON body from FILE (- for stdin)")
    integration_call.add_argument(
        "--allow-write", action="store_true",
        help="required for POST, PUT, PATCH and DELETE; pass it only after the user confirmed the change",
    )
    integration_call.set_defaults(func=cmd_integration_call)

    docker_parser = leaf(
        sub, "docker", help="compose stacks of the bound checkouts: status, health, disk, logs, orphans"
    ).add_subparsers(dest="docker_cmd")

    # allow_abbrev=False on every leaf: a permission rule that matches the literal flag text
    # (`--apply`) must not be walked around with a prefix such as `--app` (ADR-0032, ADR-0081).
    def docker_leaf(name, **kwargs):
        leafp = leaf(docker_parser, name, allow_abbrev=False, **kwargs)
        leafp.add_argument("--path", help="project directory (default: the current one)")
        return leafp

    docker_project = docker_leaf("project", help="the compose project name and config files for this checkout")
    docker_project.set_defaults(func=docker_module.cmd_project)
    docker_map = docker_leaf("map", help="map compose files kept outside the root in the committed project.json; the CLI does not commit it")
    docker_map.add_argument("--apply", action="store_true", help="write; written as `docker map --apply ...`")
    docker_map.add_argument("--file", action="append", default=[], metavar="PATH", help="compose file relative to the checkout; repeatable")
    docker_map.add_argument("--clear", action="store_true", help="remove the mapping")
    docker_map.set_defaults(func=docker_module.cmd_map)
    docker_status = docker_leaf("status", help="stacks attributed to this checkout (or every bound one)")
    docker_status.add_argument("--all", action="store_true", help="every bound checkout")
    docker_status.add_argument("--orphans", action="store_true", help="also list orphan worktree stacks")
    docker_status.add_argument("--hint", action="store_true", help="session-start hint lines (text only, 2 s deadline)")
    docker_status.add_argument("--volumes", action="store_true", help="also list the volumes `down --volumes` would remove")
    docker_status.set_defaults(func=docker_module.cmd_status)
    docker_doctor = docker_leaf("doctor", help="engine, Compose, disk and port checks")
    docker_doctor.set_defaults(func=docker_module.cmd_doctor)
    docker_usage = docker_leaf("usage", help="disk used by images, volumes and build cache, by bound project")
    docker_usage.add_argument("--all", action="store_true", help="every bound checkout")
    docker_usage.add_argument("--full", action="store_true", help="also size volumes, build cache and reclaimable space (slow)")
    docker_usage.set_defaults(func=docker_module.cmd_usage)
    docker_logs = docker_leaf("logs", help="bounded, redacted logs of one service of this checkout's stack")
    docker_logs.add_argument("service")
    docker_logs.add_argument("--tail", type=int, help="lines to read (default 200, at most 2000)")
    docker_logs.add_argument("--since", help="a duration such as 10m or 2h, or an RFC 3339 time")
    docker_logs.add_argument("--errors", action="store_true", help="only error-level lines")
    docker_logs.set_defaults(func=docker_module.cmd_logs)
    docker_stop = docker_leaf("stop", help="bring this checkout's stack down; volumes are kept")
    docker_stop.set_defaults(func=docker_module.cmd_stop)
    docker_up = docker_leaf("up", help="start this checkout's compose stack (preview unless --apply)")
    docker_up.add_argument("--apply", action="store_true", help="start; written as `docker up --apply ...`")
    docker_up.add_argument("--project", metavar="NAME", help="the stack to start (a worktree stack, or the previewed name)")
    docker_up.add_argument("--expect", metavar="DIGEST", help="with --apply: the config_digest of the preview just reviewed")
    docker_up.add_argument("--stream", action="store_true", help="with --apply: send compose's output as it is written")
    docker_up.set_defaults(func=docker_module.cmd_up)
    docker_down = docker_leaf("down", help="bring one attributed stack down; images are kept, and volumes unless --volumes")
    docker_down.add_argument("--project", required=True, metavar="NAME", help="the stack to bring down")
    docker_down.add_argument("--stream", action="store_true", help="send compose's output as it is written")
    docker_down.add_argument("--volumes", action="store_true", help="also remove an isolated worktree stack's volumes (needs --expect)")
    docker_down.add_argument("--expect", metavar="DIGEST", help="with --volumes: the volumes digest of `docker status --volumes`")
    docker_down.add_argument("--if-idle", action="store_true", help="refuse when a container of the stack is running, paused or restarting")
    docker_down.set_defaults(func=docker_module.cmd_down)
    environment_parser = leaf(
        sub, "environment", help="how this project starts and stops: the catalog in project.json"
    ).add_subparsers(dest="environment_cmd")

    def environment_leaf(name, **kwargs):
        leafp = leaf(environment_parser, name, allow_abbrev=False, **kwargs)
        leafp.add_argument("--path", help="project directory (default: the current one)")
        return leafp

    environment_show = environment_leaf("show", help="catalog state, the commands it would run and why it would ask")
    environment_show.add_argument("--action", choices=environment.ACTIONS, help="plan a start or a stop")
    environment_show.add_argument("--mode", metavar="docker|local", help="the catalogued mode")
    environment_show.add_argument("--service", action="append", default=[], metavar="NAME", help="only this service; repeatable")
    environment_show.set_defaults(func=environment.cmd_show)
    environment_record = environment_leaf(
        "record", help="write the catalog to project.json; written as `environment record ...`, and not committed")
    environment_record.add_argument("--from", dest="source_file", required=True, metavar="FILE",
                                    help="JSON file with modes and sources, or - for stdin")
    environment_record.set_defaults(func=environment.cmd_record)
    environment_request = environment_leaf(
        "request", help="write the question the user may answer to remember a start or stop; stores no approval")
    environment_request.add_argument("--action", required=True, choices=environment.ACTIONS)
    environment_request.add_argument("--mode", metavar="docker|local", help="the catalogued mode")
    environment_request.add_argument("--service", action="append", default=[], metavar="NAME", help="only this service; repeatable")
    environment_request.set_defaults(func=environment_approval.cmd_request)
    environment_forget = environment_leaf("forget", help="remove this checkout's remembered approvals")
    environment_forget.add_argument("--all", action="store_true", help="every checkout and worktree of the project")
    environment_forget.set_defaults(func=environment_approval.cmd_forget)

    docker_clean = docker_leaf("clean", help="remove orphan worktree stacks (preview unless --apply)")
    docker_clean.add_argument("--apply", action="store_true", help="remove; written as `docker clean --apply ...`")
    docker_clean.add_argument("--orphans", action="store_true", help="orphan worktree stacks (the only mode)")
    docker_clean.add_argument("--volumes", action="store_true", help="also remove the orphans' volumes (needs --project)")
    docker_clean.add_argument("--project", action="append", default=[], metavar="NAME", help="act only on this stack; repeatable")
    docker_clean.add_argument("--all", action="store_true", help="every bound checkout")
    docker_clean.set_defaults(func=docker_module.cmd_clean)

    process_parser = leaf(
        sub, "process", help="local processes left in worktrees: list them and stop the chosen ones"
    ).add_subparsers(dest="process_cmd")

    def process_leaf(name, **kwargs):
        leafp = leaf(process_parser, name, allow_abbrev=False, **kwargs)
        leafp.add_argument("--path", help="project directory (default: the current one)")
        leafp.add_argument("--worktree", action="append", default=[], metavar="PATH",
                           help="processes working in this linked worktree; repeatable")
        leafp.add_argument("--current", action="store_true", help="processes working in the checkout itself")
        leafp.add_argument("--all", action="store_true", help="orphan processes of every bound project")
        return leafp

    process_leaf("list", help="processes whose folder is gone, plus what the flags add").set_defaults(
        func=local_process.cmd_list)
    process_stop = process_leaf("stop", help="send SIGTERM to listed processes; written as `process stop ...`")
    process_stop.add_argument("--process", action="append", default=[], metavar="PID:ID",
                              help="a process from `process list`; repeatable")
    process_stop.set_defaults(func=local_process.cmd_stop)

    temp_parser = leaf(
        sub, "temp", help="temporary folders sessions left behind: list them and clean the chosen ones"
    ).add_subparsers(dest="temp_cmd")

    def temp_leaf(name, **kwargs):
        leafp = leaf(temp_parser, name, allow_abbrev=False, **kwargs)
        leafp.add_argument("--path", help="project directory (default: the current one)")
        leafp.add_argument("--all", action="store_true", help="folders of every bound project")
        leafp.add_argument("--current", action="store_true", help="also this session's own folder, which is emptied")
        return leafp

    temp_leaf("list", help="folders that can be cleaned, with their size").set_defaults(func=temp_files.cmd_list)
    temp_clean = temp_leaf("clean", help="delete listed folders; written as `temp clean --apply ...`")
    temp_clean.add_argument("--apply", action="store_true", help="required: delete what --folder names")
    temp_clean.add_argument("--folder", action="append", default=[], metavar="ID:PATH",
                            help="a folder from `temp list`; repeatable")
    temp_clean.set_defaults(func=temp_files.cmd_clean)

    git_parser = leaf(
        sub, "git", help="git views of a project (worktrees, status, branches, log, commits, diffs, pull requests) and `cleanup`"
    ).add_subparsers(dest="git_cmd")

    def git_leaf(name, worktree=True, **kwargs):
        leafp = leaf(git_parser, name, allow_abbrev=False, **kwargs)
        leafp.add_argument("--path", help="project directory (default: the current one)")
        if worktree:
            leafp.add_argument("--worktree", help="a worktree of this project, as listed by `git worktrees`")
        return leafp

    git_leaf("worktrees", worktree=False, help="worktrees of this project with their state").set_defaults(func=git_module.cmd_worktrees)
    git_leaf("status", help="staged, unstaged, untracked and conflicted files of a worktree").set_defaults(func=git_module.cmd_status)
    git_leaf("branches", help="local and remote branches").set_defaults(func=git_module.cmd_branches)
    git_log = git_leaf("log", help="a page of commits, optionally filtered by a literal search")
    git_log.add_argument("--ref", help="a local or remote branch name (default: HEAD)")
    git_log.add_argument("--tip", help="the full commit id a paged listing is anchored to")
    git_log.add_argument("--skip", type=int, help="commits to skip from the tip")
    git_log.add_argument("--limit", type=int, help="commits per page (default 50, at most 200)")
    git_log.add_argument("--query", help="literal, case-insensitive text matched against subject, body, author or a hash prefix")
    git_log.set_defaults(func=git_module.cmd_log)
    git_commit = git_leaf("commit", help="one commit with its changed files")
    git_commit.add_argument("--sha", required=True, help="the full commit id")
    git_commit.set_defaults(func=git_module.cmd_commit)
    git_diff = git_leaf("diff", help="the diff of one file of a commit, the index or the working tree")
    git_diff.add_argument("--sha", help="a commit")
    git_diff.add_argument("--staged", action="store_true", help="the staged change")
    git_diff.add_argument("--unstaged", action="store_true", help="the unstaged change")
    git_diff.add_argument("--file", help="a path from that change's file list")
    git_diff.set_defaults(func=git_module.cmd_diff)
    git_prs = git_leaf("prs", worktree=False, help="pull requests of the origin remote")
    git_prs.add_argument("--state", help="open (default), merged, closed or all")
    git_prs.add_argument("--limit", type=int, help="most pull requests to return (default 50, at most 100)")
    git_prs.set_defaults(func=git_module.cmd_prs)
    git_cleanup = git_leaf("cleanup", worktree=False, help="remove stale branches and worktrees (preview unless --apply)")
    git_cleanup.add_argument("--apply", action="store_true", help="remove; written as `git cleanup --apply ...`")
    git_cleanup.add_argument("--digest", metavar="DIGEST", help="with --apply: the digest of the preview just reviewed")
    git_cleanup.add_argument("--branch", action="append", default=[], metavar="NAME", help="a local branch from the preview; repeatable")
    git_cleanup.add_argument("--worktree", action="append", default=[], metavar="PATH", help="a worktree from the preview; repeatable")
    git_cleanup.add_argument("--remote", action="append", default=[], metavar="NAME", help="a remote branch from the preview; repeatable")
    git_cleanup.set_defaults(func=git_cleanup_module.cmd_cleanup)

    cred_parser = leaf(
        sub, "cred", help="declare credentials as references; values go to the OS secret store"
    ).add_subparsers(dest="cred_cmd")

    def cred_leaf(name, **kwargs):
        leafp = leaf(cred_parser, name, **kwargs)
        leafp.add_argument("--path", help="project directory (default: the current one)")
        leafp.add_argument(
            "--global",
            dest="global_layer",
            action="store_true",
            help="act on the global layer instead of this project's",
        )
        return leafp

    cred_list = cred_leaf("list", help="every declared credential — references only, never a value")
    cred_list.set_defaults(func=cmd_cred_list)

    cred_get = cred_leaf("get", help="print one value on stdout and nothing else")
    cred_get.add_argument("key")
    cred_get.add_argument("--agent", help="the agent asking, checked against the entry's scope")
    cred_get.set_defaults(func=cmd_cred_get)

    cred_set = cred_leaf("set", help="declare a credential; the value is read from stdin")
    cred_set.add_argument("key")
    cred_set.add_argument("--purpose", required=True, help="why this project needs it")
    cred_set.add_argument("--scope", help="comma-separated agent names allowed to read it")
    cred_set.add_argument(
        "--backend", choices=secrets_module.BACKENDS, help="override the probed default"
    )
    cred_set.set_defaults(func=cmd_cred_set)

    cred_unset = cred_leaf("unset", help="remove a reference; the value stays unless told otherwise")
    cred_unset.add_argument("key")
    cred_unset.add_argument(
        "--forget-value",
        dest="forget_value",
        action="store_true",
        help="also delete the value from the secret store",
    )
    cred_unset.set_defaults(func=cmd_cred_unset)

    cred_import = cred_leaf("import", help="migrate a v2 credentials.local.json into references")
    cred_import.add_argument("file", help="the file to import — never scanned for, always named")
    cred_import.set_defaults(func=cmd_cred_import)

    cred_check = cred_leaf("check", help="report references with no value, or an insecure backend")
    cred_check.set_defaults(func=cmd_cred_check)

    cred_local = leaf(
        cred_parser, "local", help="the plaintext credentials.local.json - the desktop app's editor"
    ).add_subparsers(dest="cred_local_cmd")

    def cred_local_leaf(name, **kwargs):
        leafp = leaf(cred_local, name, **kwargs)
        leafp.add_argument("--path", help="project directory (default: the current one)")
        return leafp

    cred_local_leaf(
        "show", help="read the file with every secret value replaced by a marker"
    ).set_defaults(func=cmd_cred_local_show)
    cred_local_leaf(
        "init", help="create the file from the canonical template; refuses if it exists"
    ).set_defaults(func=cmd_cred_local_init)
    cred_local_patch = cred_local_leaf(
        "patch", help="apply set/unset/move/set-secret/copy/reorder operations read from stdin, atomically"
    )
    cred_local_patch.add_argument(
        "--expect-hash", dest="expect_hash", required=True,
        help="the hash `show` returned; the patch is refused if the file changed since",
    )
    cred_local_patch.set_defaults(func=cmd_cred_local_patch)
    cred_local_copy = cred_local_leaf(
        "copy-value", help="print the raw value of one hidden field, for the desktop app's copy button"
    )
    cred_local_copy.add_argument("--pointer", required=True, help="JSON pointer of the field, e.g. /app/staging/password")
    cred_local_copy.add_argument(
        "--expect-hash", dest="expect_hash", required=True,
        help="the hash `show` returned; refused if the file changed since",
    )
    cred_local_copy.set_defaults(func=cmd_cred_local_copy_value)

    cred_local_secure = cred_local_leaf(
        "secure", help="list plaintext secrets; --apply moves them into the OS secret store"
    )
    cred_local_secure.add_argument("--apply", action="store_true", help="move them (default: list only)")
    cred_local_secure.add_argument(
        "--pointer", action="append", help="only this value (repeatable); needs --apply"
    )
    cred_local_secure.set_defaults(func=cmd_cred_local_secure)
    cred_local_exec = cred_local_leaf(
        "exec", help="run a command with a group's values as DEVTEAM_<KEY> variables"
    )
    cred_local_exec.add_argument(
        "--production", action="store_true", help="required when the group is under $production"
    )
    cred_local_exec.add_argument("pointer", help="JSON pointer of the group, e.g. /app/staging")
    cred_local_exec.add_argument("command_argv", nargs=argparse.REMAINDER, help="-- <command> [args...]")
    cred_local_exec.set_defaults(func=cmd_cred_local_exec)

    cred_backends = leaf(cred_parser, "backends", help="which secret stores this machine has")
    cred_backends.set_defaults(func=cmd_cred_backends)

    qa_parser = leaf(
        sub, "qa", help="release QA helpers"
    ).add_subparsers(dest="qa_cmd")
    qa_auth_parser = leaf(
        qa_parser, "auth",
        help="a browser session file for a credentials group; `auth clean` removes the cached ones",
    )
    qa_auth_parser.add_argument("pointer", help="JSON pointer of the group (or `clean`)")
    qa_auth_parser.add_argument("--path", help="project directory (default: the current one)")
    qa_auth_parser.add_argument(
        "--interactive", action="store_true", help="open a browser for a person to sign in once"
    )
    qa_auth_parser.set_defaults(func=cmd_qa_auth)

    upgrade_parser = leaf(
        sub, "upgrade", help="move this project's memory into the store (asks first)"
    )
    upgrade_parser.add_argument("path", nargs="?")
    upgrade_parser.add_argument("--apply", action="store_true", help="execute (default: preview)")
    upgrade_parser.set_defaults(func=cmd_upgrade)

    export_parser = leaf(sub, "export", help="archive the data store for another machine")
    export_parser.add_argument("--to", help="destination file or directory")
    export_parser.add_argument(
        "--all",
        action="store_true",
        help="also archive this machine's registry and bind manifests (absolute paths)",
    )
    export_parser.set_defaults(func=cmd_export)

    import_parser = leaf(sub, "import", help="restore a data store from an archive")
    import_parser.add_argument("archive")
    import_parser.add_argument("--force", action="store_true", help="replace a populated store")
    import_parser.set_defaults(func=cmd_import)

    uninstall_parser = leaf(sub, "uninstall", help="remove the core; keeps your data store")
    uninstall_parser.add_argument(
        "--purge", action="store_true", help="ALSO delete the data store — memory included"
    )
    uninstall_parser.add_argument(
        "--yes", action="store_true", help="required alongside --purge; there is no undo"
    )
    uninstall_parser.set_defaults(func=cmd_uninstall)

    doctor_parser = leaf(sub, "doctor", help="diagnose the store and this project's bind")
    doctor_parser.add_argument("path", nargs="?")
    doctor_parser.add_argument(
        "--no-project", action="store_true", help="check the store only, ignoring the cwd"
    )
    doctor_parser.add_argument(
        "--reassign-identity",
        action="store_true",
        help="give this project a new project_id (fork case)",
    )
    doctor_parser.add_argument(
        "--machine",
        action="store_true",
        help="check this machine's prerequisites (git, Python, provider CLIs) instead of a project",
    )
    doctor_parser.set_defaults(func=cmd_doctor)

    detect_parser = leaf(sub, "detect", help="read a folder: providers, stack, project type, first task")
    detect_parser.add_argument("--path", help="project directory (default: the current one)")
    detect_parser.set_defaults(func=cmd_detect)

    check_parser = leaf(sub, "check", help="compare the branch diff with the base branch's ADRs and reuse rules")
    check_parser.add_argument("--base", help="base ref (default: origin's default branch)")
    check_parser.add_argument("--path", help="project directory (default: the current one)")
    check_parser.set_defaults(func=cmd_check)

    mine_parser = leaf(
        sub, "mine", help="candidate rules from local session transcripts and merged-PR review threads"
    ).add_subparsers(dest="mine_cmd")
    mine_sessions = leaf(mine_parser, "sessions", help="corrections and preferences typed on 2+ distinct days")
    mine_sessions.add_argument("--path", help="project directory (default: the current one)")
    mine_sessions.set_defaults(func=cmd_mine_sessions)
    mine_reviews = leaf(mine_parser, "reviews", help="resolved or outdated review threads of the last 50 merged PRs")
    mine_reviews.add_argument("--path", help="project directory (default: the current one)")
    mine_reviews.set_defaults(func=cmd_mine_reviews)

    memory_parser = leaf(
        sub, "memory", help="write and search this project's episodic memory (session-summary.md)"
    ).add_subparsers(dest="memory_cmd")
    memory_add = leaf(memory_parser, "add", help="add a session-summary entry (JSON on stdin, or flags)")
    for flag in ("title", "done", "decisions", "next", "agent"):
        memory_add.add_argument("--" + flag, help="entry {}".format(flag))
    memory_add.add_argument("--path", help="project directory (default: the current one)")
    memory_add.set_defaults(func=cmd_memory_add)
    memory_search = leaf(memory_parser, "search", help="rank entries and the archive against a query")
    memory_search.add_argument("query", help="words to look for")
    memory_search.add_argument("--limit", type=int, default=5, help="rows to return (default: 5)")
    memory_search.add_argument("--path", help="project directory (default: the current one)")
    memory_search.set_defaults(func=cmd_memory_search)
    memory_show = leaf(memory_parser, "show", help="one entry in full, by id or the latest")
    memory_show.add_argument("id", nargs="?", help="entry id from `memory search`")
    memory_show.add_argument("--latest", action="store_true", help="the newest complete entry")
    memory_show.add_argument("--branch", help="with --latest: the branch (default: the current one)")
    memory_show.add_argument("--path", help="project directory (default: the current one)")
    memory_show.set_defaults(func=cmd_memory_show)
    memory_transcript = leaf(memory_parser, "transcript", help="the last turns of the session an entry is anchored to")
    memory_transcript.add_argument("id", help="entry id")
    memory_transcript.add_argument("--turns", type=int, default=memory_module.TRANSCRIPT_TURNS, help="turns to return")
    memory_transcript.add_argument("--path", help="project directory (default: the current one)")
    memory_transcript.set_defaults(func=cmd_memory_transcript)
    memory_status = leaf(memory_parser, "status", help="entry count, cap, size and pending anchors")
    memory_status.add_argument("--path", help="project directory (default: the current one)")
    memory_status.set_defaults(func=cmd_memory_status)

    start_parser = leaf(sub, "start", help="set a folder up and suggest a first, read-only task")
    start_parser.add_argument("--path", help="project directory (default: the current one)")
    start_parser.add_argument("--provider", choices=providers.ALL_PROVIDERS, help="override the detected provider")
    start_parser.add_argument(
        "--type", choices=("new", "unfinished", "maintenance"), help="override the detected project type"
    )
    start_parser.add_argument(
        "--no-tools", action="store_true", help="do not install the helper tools (run `devteam tools install` yourself)"
    )
    start_parser.set_defaults(func=cmd_start)

    # Unlike `store`/`prefs`/`cred`, `catalog` alone is a valid, meaningful call
    # (the summary) — so `func` is set on the parent parser itself, not only on
    # its subcommands. A subparsers action only overwrites `func` on the shared
    # namespace when a subcommand is actually chosen, so this default survives a
    # bare `devteam catalog`.
    catalog_parser = leaf(
        sub, "catalog", help="browse the resolved version's agents, skills and commands (read-only)"
    )
    catalog_parser.add_argument("--path", help="project directory (default: the current one)")
    catalog_parser.set_defaults(func=cmd_catalog)
    catalog_sub = catalog_parser.add_subparsers(dest="catalog_cmd")

    catalog_agents = leaf(catalog_sub, "agents", help="every agent in the resolved version")
    catalog_agents.add_argument("--path", help="project directory (default: the current one)")
    catalog_agents.set_defaults(func=cmd_catalog_agents)

    catalog_skills = leaf(catalog_sub, "skills", help="every skill in the resolved version")
    catalog_skills.add_argument("--path", help="project directory (default: the current one)")
    catalog_skills.set_defaults(func=cmd_catalog_skills)

    catalog_commands = leaf(catalog_sub, "commands", help="every command in the resolved version")
    catalog_commands.add_argument("--path", help="project directory (default: the current one)")
    catalog_commands.add_argument("--featured", action="store_true", help="only the five featured commands")
    catalog_commands.set_defaults(func=cmd_catalog_commands)

    catalog_show = leaf(catalog_sub, "show", help="one entry's metadata and its body")
    catalog_show.add_argument("name", help="a bare agent, skill or command name")
    catalog_show.add_argument("--path", help="project directory (default: the current one)")
    catalog_show.set_defaults(func=cmd_catalog_show)

    # The user-level skill directories each provider reads (ADR-0020) — outside every
    # project and outside the store. No `--path`: nothing here depends on a project.
    skills_parser = leaf(
        sub, "skills", help="list, show, install and remove the providers' global skills"
    ).add_subparsers(dest="skills_cmd")
    provider_choices = global_skills.PROVIDERS + ("all",)

    skills_list = leaf(skills_parser, "list", help="every skill in the global skill directories")
    skills_list.add_argument("--provider", default="all", choices=provider_choices)
    skills_list.set_defaults(func=cmd_skills_list)

    skills_show = leaf(skills_parser, "show", help="one global skill's metadata, body and files")
    skills_show.add_argument("name")
    skills_show.add_argument("--root", help="the root id, when the name exists in more than one")
    skills_show.set_defaults(func=cmd_skills_show)

    skills_install = leaf(skills_parser, "install", help="install a skill from a directory or a .zip")
    skills_install.add_argument(
        "--source", required=True, help="a directory holding SKILL.md, or a .zip/.skill archive"
    )
    skills_install.add_argument(
        "--provider",
        action="append",
        choices=provider_choices,
        help="repeatable; each provider installs into its own target root (default: all)",
    )
    skills_install.add_argument("--root", action="append", help="repeatable; install into this root id")
    skills_install.add_argument(
        "--replace", action="store_true", help="move an existing skill of the same name to quarantine"
    )
    skills_install.add_argument(
        "--link", action="store_true", help="symlink a directory source instead of copying it"
    )
    skills_install.set_defaults(func=cmd_skills_install)

    skills_remove = leaf(
        skills_parser, "remove", help="remove a global skill (a directory goes to quarantine)"
    )
    skills_remove.add_argument("name")
    skills_remove.add_argument("--root", help="the root id, when the name exists in more than one")
    skills_remove.set_defaults(func=cmd_skills_remove)

    # The helper tools agents lean on (ADR-0060) — machine-wide, outside every project and
    # outside the store. `bind` calls the same `tools.install`.
    tools_parser = leaf(
        sub, "tools", help="list and install the pinned helper tools (rg, gitleaks, semgrep, …)"
    ).add_subparsers(dest="tools_cmd")
    leaf(tools_parser, "list", help="each pinned tool and whether it is installed").set_defaults(
        func=cmd_tools_list
    )
    tools_install = leaf(tools_parser, "install", help="install every missing pinned tool")
    tools_install.add_argument("name", nargs="*", help="only these tools (default: all)")
    tools_install.set_defaults(func=cmd_tools_install)

    # The account commands (ADR-0029): the CLI owns the session, the app and the installers
    # call these. Their handlers and parser live in `auth.py`.
    auth.register(sub, leaf)

    return parser


#: Commands whose `--json` stdout is JSON Lines rather than one document. Every line,
#: a failure included, is then one compact object (`Emitter.lines`).
STREAMING_COMMANDS = frozenset({("notifications", "watch"), ("tasks", "watch"), ("workflow", "run"),
                                ("workflow", "clarify")})

#: Streaming only with `--stream`: `docker up --apply` and `docker down` send compose's output as JSON Lines.
STREAM_FLAG_COMMANDS = frozenset({("docker", "up"), ("docker", "down")})


def _looks_streaming(raw):
    """Whether argv names a streaming command, for failures raised before parsing ends."""
    words = [word for word in raw if not word.startswith("-")]
    pairs = [tuple(words[i : i + 2]) for i in range(len(words))]
    return any(pair in STREAMING_COMMANDS for pair in pairs) or (
        "--stream" in raw and any(pair in STREAM_FLAG_COMMANDS for pair in pairs))


def resolved_command_path(parser, args):
    """The leaf path the parse resolved to, e.g. ``("cred", "get")``.

    Walked from the real parser rather than read off a hardcoded set of dest names
    (`command`, `store_cmd`, `cred_cmd`, …): a new command group would otherwise resolve
    to its parent path and be gated as the wrong thing, silently. Same discipline as
    `tests/test_json_contract.py`'s discovery walk, and the same path tuples, so the
    classification in `compat.py` is keyed by what both produce.

    Returns a group path (``("store",)``) when no subcommand was chosen; `main` only
    gates a path that actually resolved to a handler.
    """
    path = []
    node = parser
    while True:
        action = next(
            (a for a in node._actions if isinstance(a, argparse._SubParsersAction)), None
        )
        if action is None:
            break
        chosen = getattr(args, action.dest, None)
        if not chosen or chosen not in action.choices:
            break
        path.append(chosen)
        node = action.choices[chosen]
    return tuple(path)


def _ensure_utf8_stdio():
    """Force ``sys.stdin``/``sys.stdout``/``sys.stderr`` to UTF-8, if the interpreter allows it.

    Every human-facing message in this package is an ordinary Python string that
    may contain non-ASCII punctuation — an em dash, mainly (`grep -rn "—"` finds
    dozens, in hints and human output, not just comments). On Linux and macOS
    that is never a problem: the stream is UTF-8 by default. On Windows it is
    only UTF-8 when talking to a real console; the moment stdout/stderr are
    redirected to a pipe or a file — exactly what every subprocess-driven test,
    and every caller piping this CLI's output, does — Python falls back to
    ``locale.getpreferredencoding()``, commonly ``cp1252``, and a bare em dash
    raises ``UnicodeEncodeError`` or round-trips as a different byte than a
    UTF-8-decoding caller expects. ``reconfigure`` exists on every stream this
    matters for (Python 3.7+'s ``TextIOWrapper``) and is a no-op cost-wise; a
    stream that lacks it (already replaced by a test double) is left alone.

    stdin has the same problem in the other direction: a piped password or request
    body (the desktop app sends both as UTF-8) was decoded as ``cp1252`` on Windows,
    so a non-ASCII password reached the account service altered, or the read raised.
    A console read goes through ``getpass`` and is unaffected.
    """
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            try:
                reconfigure(encoding="utf-8")
            except (OSError, ValueError):
                pass


def main(argv=None, stdout=None, stderr=None):
    try:
        code = _main(argv, stdout, stderr)
        if stdout is None and sys.stdout is not None:
            Emitter().flush()  # here, not at interpreter exit, where a closed pipe prints a traceback
        return code
    except ClosedPipe:
        if stdout is None:
            _discard_stdout()
        return 1


def _discard_stdout():
    """Point stdout at the null device, so the interpreter's last flush has somewhere to go."""
    try:
        null = os.open(os.devnull, os.O_WRONLY)
        try:
            os.dup2(null, sys.stdout.fileno())
        finally:
            os.close(null)
    except (OSError, ValueError, AttributeError):
        pass


def _main(argv, stdout, stderr):
    # The emitter is built before parsing so a parse error can still honour
    # `--json`; argv is scanned directly because argparse has not run yet.
    if stdout is None and stderr is None:
        # Only when both are about to default to the real `sys.stdout`/`sys.stderr`
        # — a caller that supplied its own streams (every in-process test) gets
        # exactly what it passed in, untouched.
        _ensure_utf8_stdio()
    argv_list = list(argv) if argv is not None else None
    raw = argv_list if argv_list is not None else sys.argv[1:]
    emitter = Emitter(as_json="--json" in raw, stdout=stdout, stderr=stderr)
    # Before parsing, too: a bad `--interval` is a failure of the streaming command.
    emitter.lines = _looks_streaming(raw)

    try:
        parser = build_parser()
        args = parser.parse_args(argv_list)
    except _HelpRequested:
        return 0
    except DevteamError as exc:
        return emitter.fail(exc)

    emitter.as_json = getattr(args, "json", emitter.as_json)
    # `integration call` checks the literal command line a write arrived in (ADR-0032).
    args.raw_argv = list(raw)

    # The write gate, and it runs HERE — before `adopt_machine_layout()`, which is
    # itself a store mutation, and before any handler. A refusal must leave the store
    # byte-identical, so nothing that writes may run ahead of it.
    #
    # The declaration is resolved (and therefore validated) whenever one is present,
    # even for a read-only command: a client whose declaration file is corrupt has a
    # broken installation, and reporting that on its first call rather than on its first
    # *write* removes the window where the gate silently is not there. The refusal
    # itself applies only to a command that writes.
    command_path = resolved_command_path(parser, args)
    emitter.lines = command_path in STREAMING_COMMANDS or (
        command_path in STREAM_FLAG_COMMANDS and bool(getattr(args, "stream", False)))
    try:
        declaration = compat.client_declaration(
            getattr(args, "client_schemas", None), os.environ
        )
        # Computed here as well as inside `compat.gate` because the relocation decision
        # below needs the comparison for a *read-only* command, where the gate
        # deliberately does not raise. Both call `compat.unsupported_by` — the rule still
        # has one definition; only the pure function runs twice.
        unsupported = compat.unsupported_by(declaration.schemas) if declaration else {}
        # `hasattr(args, "func")` keeps a group invoked with no subcommand — `devteam
        # store`, `prefs`, `cred` — out of the gate. Its path resolves to the group, which
        # is in neither classification table, so `is_mutating` would fail closed and turn
        # a "needs a subcommand" usage error (exit 2) into a conflict (exit 4) about a
        # command the caller never asked for.
        if declaration is not None and hasattr(args, "func"):
            compat.gate(command_path, declaration)
    except DevteamError as exc:
        return emitter.fail(exc)
    except Exception as exc:  # noqa: BLE001 - the contract outranks a clean traceback
        # The same net the handler call below carries, for the same reason and because
        # this block parses caller-supplied text: `Path.read_text` raises
        # `UnicodeDecodeError` and `json.loads` raises `RecursionError`, neither of which
        # is an `OSError` or a `JSONDecodeError`. Both are converted to `UsageError` in
        # `compat` now; this is what keeps the *next* one from reaching the shell as a
        # traceback with an empty stdout under `--json`.
        return emitter.fail(
            EnvError(
                "unexpected {} while reading the client declaration: {}".format(
                    type(exc).__name__, exc
                ),
                hint="This is a bug in dev-team-agents; please report it.",
            )
        )

    # The store's own shape is brought up to date before any command reads it: a
    # command that found registry.json at the pre-split path would report every
    # bound project as unbound. Idempotent, and a no-op for an already-split store.
    #
    # **Not on behalf of an incompatible client.** The relocation writes `registry` and
    # `bind_manifest`; a client that declared it cannot read those shapes must not have
    # them rewritten because it asked a read-only question. A read-only command then
    # answers against the layout actually on disk — which every one of them does
    # correctly except those in `compat.NEEDS_MACHINE_LAYOUT`, which are refused rather
    # than allowed to answer wrong.
    adopted = None
    if unsupported and store.machine_layout_pending():
        if command_path in compat.NEEDS_MACHINE_LAYOUT:
            return emitter.fail(
                compat.migration_required(command_path, declaration, unsupported)
            )
    else:
        try:
            adopted = store.adopt_machine_layout()
        except (OSError, DevteamError) as exc:
            return emitter.fail(
                EnvError(
                    "cannot bring the data store up to the current layout: {}".format(exc),
                    hint="Check permissions on the data store, then retry.",
                )
            )
    if adopted and (adopted["moved"] or adopted["quarantined"]):
        emitter.warn(
            "moved {} machine-local record(s) into {}; repointed {} project(s)".format(
                len(adopted["moved"]), paths.machine_dir(), len(adopted["repointed"])
            )
        )

    if not getattr(args, "command", None) or not hasattr(args, "func"):
        if getattr(args, "command", None) == "store":
            return emitter.fail(UsageError("store needs a subcommand: list, install, use, gc, access"))
        if getattr(args, "command", None) == "prefs":
            return emitter.fail(UsageError("prefs needs a subcommand: list, get, set, unset"))
        if getattr(args, "command", None) == "plugin":
            return emitter.fail(
                UsageError("plugin needs a subcommand: list, show, install, enable, disable, config, run, global")
            )
        if getattr(args, "command", None) == "integration":
            return emitter.fail(
                UsageError(
                    "integration needs a subcommand: list, show, connect, test, disconnect, config, resources, call"
                )
            )
        if getattr(args, "command", None) == "docker":
            return emitter.fail(UsageError("docker needs a subcommand: project, status, doctor, usage, logs, up, down, stop, clean, map"))
        if getattr(args, "command", None) == "environment":
            return emitter.fail(UsageError("environment needs a subcommand: show, record, request, forget"))
        if getattr(args, "command", None) == "process":
            return emitter.fail(UsageError("process needs a subcommand: list, stop"))
        if getattr(args, "command", None) == "temp":
            return emitter.fail(UsageError("temp needs a subcommand: list, clean"))
        if getattr(args, "command", None) == "cred":
            return emitter.fail(
                UsageError("cred needs a subcommand: list, get, set, unset, import, check, backends, local")
            )
        if getattr(args, "command", None) == "qa":
            return emitter.fail(UsageError("qa needs a subcommand: auth"))
        if getattr(args, "command", None) == "notifications":
            return emitter.fail(UsageError("notifications needs a subcommand: list, ack, watch"))
        if getattr(args, "command", None) == "tasks":
            return emitter.fail(UsageError("tasks needs a subcommand: record, mark, retitle, waiting, review-open, review-result, trace-record, trace, list, watch"))
        if getattr(args, "command", None) == "autopilot":
            return emitter.fail(UsageError("autopilot needs a subcommand: arm, pause, start, status, defer, note, step, park, end, stop-check, prime, report, list, show, resolve"))
        if getattr(args, "command", None) == "skills":
            return emitter.fail(UsageError("skills needs a subcommand: list, show, install, remove"))
        if getattr(args, "command", None) == "tools":
            return emitter.fail(UsageError("tools needs a subcommand: list, install"))
        if getattr(args, "command", None) == "auth":
            return emitter.fail(
                UsageError(
                    "auth needs a subcommand: login, logout, status, check, otp, password, profile, delete"
                )
            )
        return emitter.fail(UsageError("no command given — run `devteam --help`"))

    try:
        args.account_gate = gate.apply(command_path, args, emitter)
    except DevteamError as exc:
        return emitter.fail(exc)

    try:
        payload, human = args.func(args, emitter)
    except DevteamError as exc:
        return emitter.fail(exc)
    except KeyboardInterrupt:
        emitter.warn("interrupted")
        return 130
    except ClosedPipe:
        raise
    except OSError as exc:
        return emitter.fail(
            EnvError(
                "{}: {}".format(type(exc).__name__, exc),
                hint=_os_error_hint(exc),
            )
        )
    except Exception as exc:  # noqa: BLE001 - the contract outranks a clean traceback
        # An unexpected exception used to reach the shell as a traceback with an
        # empty stdout under --json, which a client cannot tell from a findings
        # result. One document always goes out.
        return emitter.fail(
            EnvError(
                "unexpected {}: {}".format(type(exc).__name__, exc),
                hint="This is a bug in dev-team-agents; please report it.",
            )
        )

    ok = True
    exit_code = 0
    if args.command == "doctor":
        # `1` is "ran and reported a problem it did not fix" — a WARN finding is
        # exactly that, and returning 0 made every recoverable problem look like
        # success to a client reading only the exit code.
        if payload.get("status") in ("warn", "fail"):
            ok = False
            exit_code = 1
    elif args.command == "compat":
        # `1`, not `2` and not `3`: an incompatible client is a real, well-formed
        # answer to a well-formed question — the store and the client both parsed
        # fine, there is just a shape neither side can paper over. That is exactly
        # what exit 1 means elsewhere in this CLI ("ran and reported a problem it
        # did not fix"), so a caller already branching on `$?` for `cred check` or
        # `sync` gets the same signal here instead of a third meaning to learn. `2`
        # is reserved for a malformed question (bad JSON, wrong type) — those raise
        # `UsageError` above and never reach this branch. A bare `devteam compat`
        # with no `--client` has `may_write is None` and stays a clean `0`: nothing
        # was asked, so nothing can be incompatible.
        if payload.get("may_write") is False:
            ok = False
            exit_code = 1
    elif args.command == "store" and getattr(args, "store_cmd", None) == "access":
        if payload.get("state") not in sandbox_access.OK_STATES:
            ok = False
            exit_code = 1
    elif args.command == "workflow" and payload.get("reason") in ("failed", "needs-input"):
        ok = False
        exit_code = 1
    elif args.command == "workflow" and getattr(args, "workflow_cmd", None) == "clarify" \
            and payload.get("status") == "failed":
        # A check that failed is an answer the caller reads from `clarify-end`, not a usage error.
        ok = False
        exit_code = 1
    elif args.command == "docker" and payload.get("failed"):
        ok = False
        exit_code = 1
    elif payload.get("exec_exit_code") is not None:
        # `cred local exec`: the child's exit code is the command's own.
        exit_code = payload["exec_exit_code"]
        ok = exit_code == 0
    elif payload.get("problems"):
        # Applies to sync AND update: an update that activates a version but fails
        # to sync N projects is not a success.
        ok = False
        exit_code = 1

    if emitter.streamed:
        # A streaming command's stdout is JSON Lines and already carried its last
        # event (`end`); a trailing indented document would be unparseable there.
        return exit_code

    payload = dict(payload)
    # `warn` only reaches stderr, and ADR-0011 makes the desktop app a client of this
    # CLI: a store mutation it cannot observe in the document is a contract gap.
    # `adopted` is None when the relocation was skipped because an incompatible client
    # asked a read-only question — nothing moved, so there is nothing to report.
    if adopted and (adopted["moved"] or adopted["quarantined"]):
        payload["store_relocation"] = adopted
    # `plugin run` answers with a `RunResult`, whose own `ok` says whether the *script*
    # succeeded (ADR-0019 § 3). The command itself did succeed (exit 0), so that field
    # must survive instead of being overwritten with the command's own verdict.
    if not (args.command == "plugin" and "ok" in payload):
        payload["ok"] = ok
    emitter.emit(payload, human)
    return exit_code
