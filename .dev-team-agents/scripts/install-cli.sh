#!/usr/bin/env bash
# install-cli.sh — install the `devteam` CLI on macOS or Linux without Homebrew (ADR-0028).
#
#   curl -fsSL https://raw.githubusercontent.com/Dev-Toolbelt/dev-team-agents/main/scripts/install-cli.sh | bash
#   bash scripts/install-cli.sh --from .          # from a clone, no download
#   bash scripts/install-cli.sh --version v3.0.0  # a specific release
#
# Installs, for the current user only (no sudo):
#   ~/.local/share/devteam/scripts/{cli,lib/devteam}   the CLI, laid out as the Homebrew formula does
#   ~/.local/bin/devteam                               a launcher running it with the verified Python
# then installs that release's framework into the store (`devteam store install`) and the
# pinned helper tools (`devteam tools install`, ADR-0060; DEVTEAM_SKIP_TOOLS=1 skips them). A
# newer framework becomes `current` and projects are synced; never a downgrade. Safe to
# re-run — which is also how the CLI itself is upgraded: `devteam update` moves the
# framework, not the CLI. It replaces only the CLI directory it owns, never the store.
#
# Dependencies: Python 3.9+ and git. On macOS both come with the Command Line Tools; when
# they are missing this starts their installer and asks you to re-run.
#
# Environment: DEVTEAM_CLI_HOME (default ~/.local/share/devteam), DEVTEAM_BIN_DIR (default
# ~/.local/bin).
#
# The whole script is one function called on the last line, so a download cut short by the
# network runs nothing rather than half of it.

set -euo pipefail

main() {
    local owner="Dev-Toolbelt" repo="dev-team-agents"
    # `devteam`'s exit code for "already installed" (errors.EXIT_CONFLICT).
    local exit_conflict=4
    local source="" version="" cli_only=false

    while [ $# -gt 0 ]; do
        case "$1" in
            --from) source="${2:?--from needs a directory}"; shift 2 ;;
            --version) version="${2:?--version needs a tag}"; shift 2 ;;
            --cli-only) cli_only=true; shift ;;
            -h|--help) sed -n '2,20p' "${BASH_SOURCE[0]}" 2>/dev/null | sed 's/^# \{0,1\}//'; return 0 ;;
            *) echo "install-cli: unknown argument: $1" >&2; return 2 ;;
        esac
    done

    # ── Dependencies ──────────────────────────────────────────────────────────
    if [ "$(uname -s)" = "Darwin" ] && ! xcode-select -p >/dev/null 2>&1; then
        say "The Command Line Tools (Python 3 and git) are not installed. Starting their installer..."
        xcode-select --install >/dev/null 2>&1 || true
        die "finish the Command Line Tools installation in the window that opened, then run this again."
    fi

    local python
    python="$(command -v python3 || true)"
    if [ -z "$python" ] || ! python_ok "$python"; then
        die "Python 3.9+ is required and was not found as python3. Install it (macOS: xcode-select --install; Linux: your package manager), then run this again."
    fi
    command -v git >/dev/null 2>&1 || die "git is required — the hooks run it. Install it, then run this again."

    # Absolute, so the launcher never names a path relative to wherever this ran.
    mkdir -p "${DEVTEAM_CLI_HOME:-$HOME/.local/share/devteam}" "${DEVTEAM_BIN_DIR:-$HOME/.local/bin}"
    local cli_home bin_dir
    cli_home="$(cd "${DEVTEAM_CLI_HOME:-$HOME/.local/share/devteam}" && pwd -P)"
    bin_dir="$(cd "${DEVTEAM_BIN_DIR:-$HOME/.local/bin}" && pwd -P)"

    # ── Source tree ───────────────────────────────────────────────────────────
    WORK="$(mktemp -d "${TMPDIR:-/tmp}/devteam-cli.XXXXXX")"
    STAGE=""
    trap 'rm -rf "$WORK" ${STAGE:+"$STAGE"}' EXIT

    if [ -z "$source" ]; then
        command -v curl >/dev/null 2>&1 || die "curl is required to download a release."
        if [ -z "$version" ]; then
            version="$(curl -fsSL "https://api.github.com/repos/$owner/$repo/releases?per_page=50" | newest_release "$python" || true)"
            [ -n "$version" ] || die "could not find a vX.Y.Z release on GitHub. Pass --version, or --from a clone."
        fi
        say "Downloading $version"
        curl -fsSL -o "$WORK/src.tar.gz" "https://github.com/$owner/$repo/archive/refs/tags/$version.tar.gz" \
            || die "could not download $version."
        mkdir "$WORK/src"
        tar -xzf "$WORK/src.tar.gz" -C "$WORK/src" --strip-components 1
        source="$WORK/src"
    fi

    if [ ! -f "$source/scripts/cli/devteam" ] || [ ! -d "$source/scripts/lib/devteam" ]; then
        [ -n "$version" ] && die "release $version predates the devteam CLI, so there is nothing to install from it. Install from a clone of the main branch: bash scripts/install-cli.sh --from ."
        die "$source is not a dev-team-agents tree (no scripts/cli/devteam)."
    fi

    # ── The CLI ───────────────────────────────────────────────────────────────
    # Staged in a fresh directory beside the target and swapped in, so a failed copy never
    # leaves half a CLI and two concurrent runs never share a staging directory.
    # The staging directory is global so the EXIT trap removes it when a copy below fails.
    local stage
    stage="$(mktemp -d "$cli_home/.scripts.XXXXXX")"
    STAGE="$stage"
    mkdir -p "$stage/cli" "$stage/lib"
    cp "$source/scripts/cli/devteam" "$stage/cli/devteam"
    cp -R "$source/scripts/lib/devteam" "$stage/lib/devteam"
    # The compiled account identity (entitlement.py reads it as a sibling of the package).
    cp "$source/scripts/lib/auth-config.json" "$stage/lib/auth-config.json"
    # A release installer knows the executable identity from its immutable tag. A clone
    # install deliberately has no CLI release stamp: the app must not confuse a source
    # checkout with a signed distributable.
    if [[ "$version" =~ ^v[0-9]+\.[0-9]+\.[0-9]+$ ]]; then
        printf '{"version":"%s"}\n' "${version#v}" > "$stage/lib/cli-version.json"
    fi
    # Top-level siblings the package imports, and the layout map they read. An older tree may
    # not have the last two modules.
    cp "$source/scripts/lib/docs_root.py" "$source/scripts/lib/index_lint.py" \
        "$source/scripts/lib/doc-layouts.json" "$stage/lib/"
    [ ! -f "$source/scripts/lib/design_flows.py" ] || cp "$source/scripts/lib/design_flows.py" "$stage/lib/"
    [ ! -f "$source/scripts/lib/recall.py" ] || cp "$source/scripts/lib/recall.py" "$stage/lib/"
    # Data files the package reads as its own siblings (detect, start, the command catalog,
    # skills install, cred local). Keep in step with CLI_LIB_FILES in
    # packaging/windows-cli/build.py and the Homebrew formula.
    for name in command-map.json commands.json credentials-local-legacy-blanks.json credentials-local-template.json first-task.json global-skill-roots.json stack-signals.json; do
        cp "$source/scripts/lib/$name" "$stage/lib/$name"
    done
    # The few core files the CLI reads from a framework tree (the workflow project step's routing
    # template, rule blocks and agent roster), under scripts/core: instruction_setup looks there
    # first, and scripts/ is the one directory this installer owns outright. Keep in step with
    # instruction_setup.packaged_files.
    # Only a CLI that has instruction_setup reads them: a release before that module installs
    # without them. A tree that has the module but lacks a template fails here, loudly.
    if [ -f "$source/scripts/lib/devteam/instruction_setup.py" ]; then
        mkdir -p "$stage/core/skills/shared/auto-routing" "$stage/core/templates/instruction-blocks" "$stage/core/agents"
        cp "$source/skills/shared/auto-routing/SKILL.md" "$stage/core/skills/shared/auto-routing/SKILL.md"
        cp "$source/templates/instruction-blocks/pre-compact-auto-summary.md" "$source/templates/instruction-blocks/commit-rule.md" \
            "$stage/core/templates/instruction-blocks/"
        cp "$source"/agents/*.md "$stage/core/agents/"
    fi
    find "$stage" -name '__pycache__' -type d -prune -exec rm -rf {} +
    rm -rf "$cli_home/scripts"
    mv "$stage" "$cli_home/scripts"

    # A launcher, not a symlink to a script with a rewritten shebang: it names the verified
    # interpreter by absolute path — a GUI app starts the CLI with a minimal PATH, where
    # `env python3` could find another Python — and, unlike a shebang, it survives a space
    # in either path.
    local launcher="$bin_dir/devteam"
    rm -f "$launcher"
    printf '#!/bin/sh\nexec %s %s "$@"\n' "$(shell_quote "$python")" "$(shell_quote "$cli_home/scripts/cli/devteam")" > "$launcher"
    chmod 755 "$launcher"
    say "Installed $launcher"

    # The signed desktop updater owns core sync. Its verified CLI archive must not
    # silently install a core tree or helper tools before that coordinator stage.
    if [ "$cli_only" = true ]; then
        say "CLI installed; core and tools were left unchanged."
        return 0
    fi

    # ── The framework ─────────────────────────────────────────────────────────
    install_framework "$launcher" "$python" "$source" "$exit_conflict"

    # ── The helper tools (ADR-0060) ───────────────────────────────────────────
    # Listed as they install. Never fatal: a tool that cannot be installed is reported as
    # skipped, and DEVTEAM_SKIP_TOOLS=1 turns the step off.
    "$launcher" tools install </dev/null || say "Some tools were not installed; \`devteam tools install\` retries."

    case ":$PATH:" in
        *":$bin_dir:"*) ;;
        *) say "Add $bin_dir to your PATH to run devteam from a terminal (the desktop app also searches ~/.local/bin):"
           # shellcheck disable=SC2016  # `$PATH` is meant literally: the user's shell expands it.
           printf '    echo '\''export PATH="%s:$PATH"'\'' >> ~/.zshrc\n' "$bin_dir" ;;
    esac
    say "Done. Run: devteam doctor"
}

say() { printf '→ %s\n' "$*"; }
die() { printf 'install-cli: %s\n' "$*" >&2; exit 1; }

python_ok() {
    "$1" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)' >/dev/null 2>&1
}

# Single-quoted for /bin/sh, with any single quote inside escaped.
shell_quote() {
    printf "'%s'" "$(printf '%s' "$1" | sed "s/'/'\\\\''/g")"
}

# The newest `vX.Y.Z` release by version, from the releases listing on stdin. Releases only —
# a bare tag has no release, and anyone who can push a tag would otherwise choose what this
# installs. Not `releases/latest`: `app-v*` releases share this repository (ADR-0027).
newest_release() {
    "$1" -I -c '
import json, re, sys
tags = [r.get("tag_name", "") for r in json.load(sys.stdin) if not r.get("draft") and not r.get("prerelease")]
tags = [t for t in tags if re.fullmatch(r"v\d+\.\d+\.\d+", t)]
print(max(tags, key=lambda t: tuple(int(p) for p in t[1:].split("."))) if tags else "")
'
}

# Install the release's framework; activate it and sync projects when it is newer than
# `current` (ADR-0121).
install_framework() {
    local launcher="$1" python="$2" source="$3" exit_conflict="$4"
    local output status=0 help
    # An older release (--version) installs a CLI without the flag; it never moves `current`.
    help="$("$launcher" store install --help 2>/dev/null || true)"
    case "$help" in
        *--activate-if-newer*) ;;
        *)
            output="$("$launcher" store install --from "$source" 2>&1)" || status=$?
            case "$status" in
                0) say "$output" ;;
                "$exit_conflict") say "That framework version is already in the store; left as it is." ;;
                *) printf '%s\n' "$output" >&2; die "devteam store install failed (exit $status)." ;;
            esac
            hint_current "$launcher" "$python" "$source"
            return 0
            ;;
    esac

    output="$("$launcher" store install --from "$source" --activate-if-newer --json 2>"$WORK/install.err")" || status=$?
    if [ "$status" -ne 0 ]; then
        printf '%s\n' "$output" >&2
        cat "$WORK/install.err" >&2
        die "devteam store install failed (exit $status)."
    fi

    cat "$WORK/install.err" >&2

    printf '%s' "$output" | "$python" -I -c '
import json, sys
report = json.load(sys.stdin)
for key in ("version", "current", "activated"):
    print(report.get(key) or "")
print("yes" if report.get("installed_now") else "")
' > "$WORK/install.report"
    local version current activated installed_now
    { read -r version; read -r current; read -r activated; read -r installed_now; } < "$WORK/install.report"

    if [ -n "$installed_now" ]; then
        say "Installed framework $version into the store."
    else
        say "That framework version is already in the store; left as it is."
    fi
    if [ -n "$activated" ]; then
        say "Framework $activated is now active."
        sync_projects "$launcher" "$python"
    elif [ -n "$current" ] && [ "$version" != "$current" ]; then
        say_switch "$current" "$version"
    fi
}

# Never fatal. `sync --all` exits 1 when a project refuses; each one and its hint is a warning
# on stderr, and the JSON gives the counts.
sync_projects() {
    local launcher="$1" python="$2" status=0
    "$launcher" sync --all --json </dev/null >"$WORK/sync.json" 2>"$WORK/sync.err" || status=$?
    cat "$WORK/sync.err" >&2
    "$python" -I -c '
import json, sys
try:
    report = json.load(sys.stdin)
except ValueError:
    sys.exit("devteam sync --all gave no readable report")
if "synced" not in report:
    # A command-level error: {"ok": false, "error": ..., "hint": ...}.
    hint = report.get("hint")
    sys.exit("{}{}".format(report.get("error"), "\n  hint: " + hint if hint else ""))
synced, problems = len(report["synced"]), len(report["problems"])
print("synced {} project(s){}".format(synced, "; {} problem(s)".format(problems) if problems else ""))
sys.exit(1 if problems else 0)
' < "$WORK/sync.json" || status=1
    [ "$status" -eq 0 ] || say "Warning: some projects were not synced. Run \`devteam sync --all\` to retry." >&2
}

say_switch() { say "The store's current framework is $1. To use $2: devteam store use $2 && devteam sync --all"; }

# For a CLI without --activate-if-newer: say how to switch when `current` is not this release.
hint_current() {
    local launcher="$1" python="$2" source="$3" installed current
    installed="$("$python" -I -c 'import sys; sys.path[:] = [entry for entry in sys.path if entry]; import os; sys.path.insert(0, os.path.join(sys.argv[1], "scripts", "lib")); from devteam.versions import version_from_tree; print(version_from_tree(sys.argv[1]) or "")' "$source" 2>/dev/null || true)"
    current="$("$launcher" store list --json 2>/dev/null | "$python" -I -c 'import json, sys; print(json.load(sys.stdin).get("current") or "")' 2>/dev/null || true)"
    if [ -n "$installed" ] && [ -n "$current" ] && [ "$installed" != "$current" ]; then
        say_switch "$current" "$installed"
    fi
}

main "$@"
